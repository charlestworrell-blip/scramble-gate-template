print(
    """
Scaffolded {{ cookiecutter.project_name }}

Next steps:

  1. Local test:
       docker compose -f docker-compose.local.yml up -d --build
       docker compose -f docker-compose.local.yml exec web python manage.py bootstrap_local_tables

  2. Deploy (needs Node.js + `npm install -g aws-cdk` + configured AWS credentials):
       cd infra
       python -m venv .venv && .venv\\Scripts\\activate   (or source .venv/bin/activate on macOS/Linux)
       pip install -r requirements.txt
       cdk bootstrap   (first time per AWS account/region only)
       cdk deploy

  3. After deploy, from the stack outputs:
       - Put your real Turnstile secret key in the TurnstileSecretArn secret
       - Seed ContentTableName with your real protected content
       - Upload frontend/index.html to FrontendBucketName
       - Update frontend's Turnstile site key + widget domain to match

See README.md for the full walkthrough.
"""
)
