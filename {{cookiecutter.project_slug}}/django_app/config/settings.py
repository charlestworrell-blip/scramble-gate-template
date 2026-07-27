import environ

env = environ.Env()

SECRET_KEY = env.str("DJANGO_SECRET_KEY", default="dev-only-insecure-key-do-not-deploy")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["*"])

INSTALLED_APPS = [
    "gate",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "gate.middleware.OriginVerifyMiddleware",
    "gate.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": False,
        "OPTIONS": {},
    },
]

# No models/ORM usage in this project — protected content and rate-limit
# state live in DynamoDB, accessed directly via boto3. A throwaway in-memory
# sqlite DB is configured only because Django's checks expect DATABASES to
# resolve; nothing ever queries it.
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    }
}

USE_TZ = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env.str("LOG_LEVEL", default="INFO")},
}

# --- Gate-specific configuration -------------------------------------------

AWS_REGION = env.str("AWS_REGION", default="us-east-1")


def _resolve_turnstile_secret() -> str:
    """In deployed environments, TURNSTILE_SECRET_ARN points at the Secrets
    Manager secret the CDK stack created — fetched once at cold start, not
    per-request. Locally, TURNSTILE_SECRET_KEY defaults to Cloudflare's
    public "always passes" Turnstile test secret key (documented at
    https://developers.cloudflare.com/turnstile/troubleshooting/testing/).
    """
    arn = env.str("TURNSTILE_SECRET_ARN", default=None)
    if not arn:
        return env.str("TURNSTILE_SECRET_KEY", default="1x0000000000000000000000000000000AA")
    import boto3

    client = boto3.client("secretsmanager", region_name=AWS_REGION)
    return client.get_secret_value(SecretId=arn)["SecretString"]


TURNSTILE_SECRET_KEY = _resolve_turnstile_secret()

# Shared secret CloudFront attaches as a custom header on requests to the
# API origin. When set, OriginVerifyMiddleware rejects any request that
# doesn't carry it — i.e. anything that reached this Lambda by calling the
# API Gateway URL directly instead of going through CloudFront (and its
# WAF WebACL). Unset locally, where there's no CloudFront in front of us.
ORIGIN_VERIFY_SECRET = env.str("ORIGIN_VERIFY_SECRET", default=None)
DYNAMODB_ENDPOINT_URL = env.str("DYNAMODB_ENDPOINT_URL", default=None)  # set for local dynamodb-local

# Single table for both rate-limit counters and reveal nonces — both are
# ephemeral, TTL-expired items, so they share one table rather than two.
GATE_STATE_TABLE_NAME = env.str("GATE_STATE_TABLE_NAME", default="scramble-gate-state")
CONTENT_TABLE_NAME = env.str("CONTENT_TABLE_NAME", default="scramble-gate-content")

REVEAL_TOKEN_MAX_AGE_SECONDS = env.int("REVEAL_TOKEN_MAX_AGE_SECONDS", default=300)
RATE_LIMIT_MAX_REQUESTS = env.int("RATE_LIMIT_MAX_REQUESTS", default=5)
RATE_LIMIT_WINDOW_SECONDS = env.int("RATE_LIMIT_WINDOW_SECONDS", default=60)

# Origin allowed to call this API cross-origin (your CloudFront domain).
# "*" is fine for local testing but should be a specific origin in production.
ALLOWED_ORIGIN = env.str("ALLOWED_ORIGIN", default="*")

# Fallback content used only if CONTENT_TABLE_NAME has no matching item yet —
# convenient for local testing, not meant to be relied on in production.
PROTECTED_CONTENT_FALLBACK = env.str(
    "PROTECTED_CONTENT_FALLBACK",
    default="{{ cookiecutter.decoy_text }}",
)
