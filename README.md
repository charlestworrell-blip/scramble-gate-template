# scramble-gate-template

A [Cookiecutter](https://cookiecutter.readthedocs.io/) template that scaffolds
a complete, deployable "gate real content behind Turnstile + rate limits +
single-use tokens, watermark every reveal" project: Django app (Lambda Web
Adapter), AWS CDK stack (DynamoDB, Lambda, API Gateway, S3, CloudFront, WAF),
and a static frontend with a DOM-scramble cipher and automation-detection
pre-filter layered on top.

## Use it

```bash
pip install cookiecutter
cookiecutter path/to/scramble-gate-template
```

(or point it at a Git URL once this is pushed somewhere — `cookiecutter
gh:youruser/scramble-gate-template` — no separate install/publish step
needed beyond having the repo somewhere Cookiecutter can clone it)

You'll be prompted for:

| Prompt | What it controls |
|---|---|
| `project_name` | Human-readable name — page `<title>`, derives the folder name and CDK stack name |
| `site_heading` | The `<h1>` on the actual page |
| `decoy_text` | What unverified visitors see instead of the real content |
| `turnstile_site_key` | Public Turnstile site key (safe to set now; the secret key is never part of scaffolding — see the generated README) |
| `allowed_origin` | CORS origin for the API — leave as `*` for initial deploy, tighten once you have a real domain |

That produces a full project directory, ready to `docker compose up` locally
or `cdk deploy` for real — see the generated `README.md` inside it for the
actual walkthrough.

## What's templated vs. reused as-is

`django_app/` and `infra/` are almost entirely generic already — they read
configuration from environment variables and CDK context, not hardcoded
values, so they're copied into every generated project unchanged. Only a
handful of files actually get per-project substitution: `frontend/index.html`
(decoy text, site key, page copy), `infra/app.py` (stack name, default
allowed origin), and `django_app/config/settings.py`'s local-dev fallback
text. Everything else — the DOM-scramble cipher, the automation heuristics,
the Turnstile verification flow, the canary watermarking, the WAF/CloudFront
setup — is the same code for every project this generates.

## What this template does NOT do

It doesn't create the Turnstile widget, register a domain, or deploy
anything for you — those need your own Cloudflare account and AWS
credentials, and are deliberately manual steps (see the generated project's
README). It also doesn't include the original project's build-verification
log — that was specific to proving out the approach once; it's not
something a new project needs to carry around.
