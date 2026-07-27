import secrets
from pathlib import Path

from aws_cdk import (
    CfnOutput,
    Duration,
    Fn,
    RemovalPolicy,
    Stack,
    aws_apigatewayv2 as apigwv2,
    aws_apigatewayv2_integrations as apigwv2_integrations,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_dynamodb as dynamodb,
    aws_lambda as _lambda,
    aws_s3 as s3,
    aws_secretsmanager as secretsmanager,
    aws_wafv2 as wafv2,
)
from constructs import Construct

DJANGO_APP_DIR = Path(__file__).resolve().parents[2] / "django_app"


class ScrambleGateStack(Stack):
    """Everything for the Scramble Cipher headless-agent gate: the two
    ephemeral DynamoDB tables, the Django/Lambda API behind API Gateway,
    and the CloudFront + WAF edge that fronts both the static site and
    the API. Deliberately one stack, one region (us-east-1) — a WAF
    WebACL scoped to CloudFront can only be created in us-east-1, and
    keeping everything together avoids cross-stack references turning
    the CloudFront-domain-into-Lambda-env-var wiring into a circular
    dependency.
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        allowed_origin: str = "*",
        enable_bot_control: bool = True,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # --- Data ------------------------------------------------------

        gate_state_table = dynamodb.Table(
            self,
            "GateStateTable",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            # Rate-limit counters and reveal nonces are pure cache data —
            # safe to lose, so no reason to block stack teardown on them.
            removal_policy=RemovalPolicy.DESTROY,
        )

        content_table = dynamodb.Table(
            self,
            "ContentTable",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            # This holds the actual protected content — don't let a
            # `cdk destroy` silently take it out.
            removal_policy=RemovalPolicy.RETAIN,
        )

        turnstile_secret = secretsmanager.Secret(
            self,
            "TurnstileSecret",
            description="Cloudflare Turnstile secret key — replace the generated "
            "placeholder with your real secret key after deploying.",
        )

        # Shared secret CloudFront attaches as a custom header on every
        # request to the API origin. Without this, the API Gateway's
        # default execute-api URL is reachable directly, bypassing
        # CloudFront (and the WAF WebACL attached to it) entirely.
        origin_verify_secret = secrets.token_urlsafe(32)

        # --- Compute -----------------------------------------------------

        gate_function = _lambda.DockerImageFunction(
            self,
            "GateFunction",
            code=_lambda.DockerImageCode.from_image_asset(str(DJANGO_APP_DIR)),
            memory_size=512,
            timeout=Duration.seconds(10),
            architecture=_lambda.Architecture.X86_64,
            environment={
                "DJANGO_ALLOWED_HOSTS": "*",
                "ALLOWED_ORIGIN": allowed_origin,
                "GATE_STATE_TABLE_NAME": gate_state_table.table_name,
                "CONTENT_TABLE_NAME": content_table.table_name,
                "TURNSTILE_SECRET_ARN": turnstile_secret.secret_arn,
                "ORIGIN_VERIFY_SECRET": origin_verify_secret,
            },
        )
        gate_state_table.grant_read_write_data(gate_function)
        content_table.grant_read_data(gate_function)
        turnstile_secret.grant_read(gate_function)

        http_api = apigwv2.HttpApi(self, "GateHttpApi")
        http_api.add_routes(
            path="/gate/{proxy+}",
            methods=[apigwv2.HttpMethod.ANY],
            integration=apigwv2_integrations.HttpLambdaIntegration("GateIntegration", handler=gate_function),
        )
        # HttpApi.api_endpoint is a full "https://<id>.execute-api...." URL;
        # HttpOrigin needs just the host. Fn.select/split is the standard
        # CDK workaround for extracting it from a token we can't parse in
        # plain Python (the id isn't known until deploy time).
        api_domain = Fn.select(2, Fn.split("/", http_api.api_endpoint))

        # --- Edge: static frontend + API, both behind one distribution ---

        frontend_bucket = s3.Bucket(
            self,
            "FrontendBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            removal_policy=RemovalPolicy.DESTROY,
            auto_delete_objects=True,
        )

        web_acl = self._build_web_acl(enable_bot_control=enable_bot_control)

        distribution = cloudfront.Distribution(
            self,
            "Distribution",
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(frontend_bucket),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
            ),
            additional_behaviors={
                "/gate/*": cloudfront.BehaviorOptions(
                    origin=origins.HttpOrigin(
                        api_domain,
                        custom_headers={"X-Origin-Verify": origin_verify_secret},
                        protocol_policy=cloudfront.OriginProtocolPolicy.HTTPS_ONLY,
                    ),
                    viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.HTTPS_ONLY,
                    allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
                    cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,
                    # ALL_VIEWER (not this) forwards the Host header
                    # unchanged, which means API Gateway would see
                    # "Host: <cloudfront-domain>" instead of its own
                    # execute-api domain and reject the request outright —
                    # this is the fix for exactly that failure mode.
                    origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                )
            },
            web_acl_id=web_acl.attr_arn,
            default_root_object="index.html",
        )

        # --- Outputs -------------------------------------------------------

        CfnOutput(self, "DistributionDomainName", value=distribution.distribution_domain_name)
        CfnOutput(self, "ApiEndpoint", value=http_api.api_endpoint)
        CfnOutput(self, "FrontendBucketName", value=frontend_bucket.bucket_name)
        CfnOutput(
            self,
            "TurnstileSecretArn",
            value=turnstile_secret.secret_arn,
            description="Update this secret's value with your real Cloudflare Turnstile secret key.",
        )
        CfnOutput(self, "ContentTableName", value=content_table.table_name)

    def _build_web_acl(self, *, enable_bot_control: bool) -> wafv2.CfnWebACL:
        rules: list[wafv2.CfnWebACL.RuleProperty] = [
            wafv2.CfnWebACL.RuleProperty(
                name="RateLimit",
                priority=0,
                action=wafv2.CfnWebACL.RuleActionProperty(block=wafv2.CfnWebACL.BlockActionProperty()),
                statement=wafv2.CfnWebACL.StatementProperty(
                    rate_based_statement=wafv2.CfnWebACL.RateBasedStatementProperty(
                        limit=2000,  # requests per 5-minute window, per IP — tune to real traffic
                        aggregate_key_type="IP",
                    )
                ),
                visibility_config=wafv2.CfnWebACL.VisibilityConfigProperty(
                    sampled_requests_enabled=True,
                    cloud_watch_metrics_enabled=True,
                    metric_name="RateLimit",
                ),
            ),
        ]

        if enable_bot_control:
            # AWS Managed Rules Bot Control is a paid add-on (charged per
            # request in addition to standard WAF pricing) — this is the
            # AWS-native equivalent of the client-side heuristics in the
            # artifact, applied before traffic even reaches CloudFront's
            # origins. Set enable_bot_control=False to skip it and its cost.
            rules.append(
                wafv2.CfnWebACL.RuleProperty(
                    name="BotControl",
                    priority=1,
                    override_action=wafv2.CfnWebACL.OverrideActionProperty(none={}),
                    statement=wafv2.CfnWebACL.StatementProperty(
                        managed_rule_group_statement=wafv2.CfnWebACL.ManagedRuleGroupStatementProperty(
                            vendor_name="AWS",
                            name="AWSManagedRulesBotControlRuleSet",
                        )
                    ),
                    visibility_config=wafv2.CfnWebACL.VisibilityConfigProperty(
                        sampled_requests_enabled=True,
                        cloud_watch_metrics_enabled=True,
                        metric_name="BotControl",
                    ),
                )
            )

        # JA3/JA4 fingerprint matching is worth adding once you have real
        # traffic to calibrate against — AWS WAF supports it as a
        # JA3Fingerprint / JA4Fingerprint match statement, but there's no
        # sensible default fingerprint list to ship here.

        return wafv2.CfnWebACL(
            self,
            "WebAcl",
            default_action=wafv2.CfnWebACL.DefaultActionProperty(allow=wafv2.CfnWebACL.AllowActionProperty()),
            scope="CLOUDFRONT",  # must be created in us-east-1
            visibility_config=wafv2.CfnWebACL.VisibilityConfigProperty(
                sampled_requests_enabled=True,
                cloud_watch_metrics_enabled=True,
                metric_name="ScrambleGateWebAcl",
            ),
            rules=rules,
        )
