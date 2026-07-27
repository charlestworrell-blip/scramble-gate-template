# {{ cookiecutter.project_name }}

Content that stays readable to humans but gates behind real verification before
it's served to anyone else — a DOM-order-scrambled cipher plus client-side
automation heuristics (honeypot link, pointer-path shape, browser fingerprint
checks) as a cheap pre-filter, backed by the thing that actually matters:
server-side Cloudflare Turnstile verification, rate limiting, and single-use
reveal tokens, running on AWS via CDK. Every successful reveal is also
invisibly watermarked (a "canary trap") so a leaked copy can be traced back
to exactly which reveal produced it.

## What's here

```
django_app/     Django app: /gate/verify and /gate/reveal, run via
                 AWS Lambda Web Adapter so it works both as a normal
                 gunicorn server (local dev) and as a Lambda container.
infra/          AWS CDK (Python) — one stack: DynamoDB, Lambda, API Gateway,
                 S3, CloudFront, WAF.
frontend/       The static page. Deploys to the S3 bucket the stack creates.
docker-compose.local.yml   Local dev stack: the Django app + dynamodb-local.
```

## Before you deploy

You'll need a [Cloudflare Turnstile](https://developers.cloudflare.com/turnstile/)
widget. Create one in the Cloudflare dashboard (free tier is fine) — you'll
need its **site key** (public, goes in `frontend/index.html`) and **secret
key** (private, goes in Secrets Manager after deploy, never in code). If you
don't have a custom domain yet, register the widget for `localhost` and
`127.0.0.1` for now — you'll add your real CloudFront domain once it exists
(see step 4 below; Turnstile widgets are domain-locked and will fail if the
serving domain isn't registered).

## Local development

Requires Docker.

```bash
docker compose -f docker-compose.local.yml up -d --build
docker compose -f docker-compose.local.yml exec web python manage.py bootstrap_local_tables
```

Serve the frontend and point it at the local API:

```bash
cd frontend && python -m http.server 8090
# open http://localhost:8090/index.html?api=http://localhost:8080
```

Local testing uses Cloudflare's public "always passes" Turnstile test secret
key by default (set in `docker-compose.local.yml`), so the widget succeeds
for any token without needing your real credentials yet.

## Deploying

Requires Node.js + the AWS CDK CLI (`npm install -g aws-cdk`) and the AWS
CLI configured with real credentials.

```bash
cd infra
python -m venv .venv && source .venv/bin/activate   # .venv\Scripts\activate on Windows
pip install -r requirements.txt
cdk bootstrap   # once per AWS account/region
cdk deploy
```

This deploys to `us-east-1` specifically — not configurable, since the WAF
WebACL protecting CloudFront can only be created there.

## After deploying

From the `cdk deploy` output, you'll get five values —
`TurnstileSecretArn`, `ContentTableName`, `FrontendBucketName`,
`DistributionDomainName`, and `ApiEndpoint`. Then:

1. **Put your real Turnstile secret in Secrets Manager** (never in code, never
   pasted anywhere it'll be logged):
   ```bash
   aws secretsmanager put-secret-value --secret-id <TurnstileSecretArn> --secret-string "<your secret key>"
   ```
2. **Seed your real protected content**:
   ```bash
   aws dynamodb put-item --table-name <ContentTableName> --item '{"pk": {"S": "protected_text"}, "text": {"S": "your real content"}}'
   ```
3. **Update the Turnstile widget's registered domain** in the Cloudflare
   dashboard to include `<DistributionDomainName>` — Turnstile will fail with
   a generic "unable to connect" error if the serving domain isn't registered.
4. **Put your real site key in `frontend/index.html`** (the `TURNSTILE_SITE_KEY`
   constant — this one's public, safe to commit) and re-upload:
   ```bash
   aws s3 cp frontend/index.html s3://<FrontendBucketName>/index.html
   ```
5. Visit `https://<DistributionDomainName>` — give CloudFront a few minutes
   after upload to propagate.

Once you have a real custom domain fronting the CloudFront distribution,
redeploy with `cdk deploy -c allowed_origin=https://your-domain.example` so
the API stops accepting cross-origin calls from anywhere, and update the
Turnstile widget's domain list to match.

## Canary trap

Each reveal is watermarked with a unique, invisible marker (32 zero-width
Unicode characters encoding a random ID) and logged server-side against the
requester's IP and timestamp. If a specific copy later turns up somewhere it
shouldn't, trace it back:

```bash
docker compose -f docker-compose.local.yml exec web python manage.py decode_canary "<pasted suspect text>"
```

(In production, run the same command against the deployed environment —
e.g. a local checkout pointed at the real DynamoDB table via
`DYNAMODB_ENDPOINT_URL` unset and real AWS credentials. Not wired up as a
one-liner here since it's an occasional forensic tool, not something you'd
run routinely.)

## Threat model, honestly

This stops unsophisticated bulk scraping and default-configured headless
automation. It does not stop a targeted, well-resourced attacker: Turnstile
itself can be defeated by CAPTCHA-solving services, and nothing here does
IP/TLS fingerprint reputation scoring (AWS WAF supports JA3/JA4 fingerprint
match rules — worth adding once you have real traffic to calibrate against).
Treat this as meaningfully raising the cost of scraping, not as making the
content unreachable.

`cdk deploy -c enable_bot_control=false` skips AWS WAF Bot Control, a paid
add-on billed per request on top of standard WAF pricing — the rate-limit
rule still applies either way. `cdk destroy` from `infra/` tears down
everything except `ContentTable`, which defaults to `RETAIN` so a stray
teardown can't silently lose your data.
