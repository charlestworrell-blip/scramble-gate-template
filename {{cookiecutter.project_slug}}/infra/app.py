#!/usr/bin/env python
import os

import aws_cdk as cdk

from stacks.gate_stack import ScrambleGateStack

app = cdk.App()

# A WAF WebACL scoped to CloudFront must be created in us-east-1 regardless
# of where you'd otherwise put this — see ScrambleGateStack's docstring.
env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region="us-east-1")

ScrambleGateStack(
    app,
    "{{ cookiecutter.stack_name }}",
    env=env,
    # "*" works for initial deploy but should be tightened to your real
    # CloudFront/custom domain once you have one — see the README.
    allowed_origin=app.node.try_get_context("allowed_origin") or "{{ cookiecutter.allowed_origin }}",
    enable_bot_control=app.node.try_get_context("enable_bot_control") != "false",
)

app.synth()
