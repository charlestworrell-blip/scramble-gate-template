import logging

import requests

from django.conf import settings

logger = logging.getLogger(__name__)

TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def verify_turnstile(token: str, remote_ip: str | None) -> bool:
    if not token:
        return False
    payload = {"secret": settings.TURNSTILE_SECRET_KEY, "response": token}
    if remote_ip:
        payload["remoteip"] = remote_ip
    try:
        resp = requests.post(TURNSTILE_VERIFY_URL, data=payload, timeout=5)
        resp.raise_for_status()
    except requests.RequestException:
        logger.exception("turnstile verification request failed")
        return False

    result = resp.json()
    if not result.get("success"):
        # Cloudflare's error-codes are the actual reason (e.g.
        # "invalid-input-secret" means the configured secret doesn't match
        # any live widget; "timeout-or-duplicate" means the token was
        # already used or expired). Logged here since the frontend only
        # ever sees a generic failure — this is what to check in CloudWatch
        # when siteverify rejects a token the widget itself accepted.
        logger.warning("turnstile siteverify rejected token: %s", result.get("error-codes"))
    return bool(result.get("success"))
