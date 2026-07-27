import json
import logging

from django.conf import settings
from django.core import signing
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from . import canary, dynamo
from .turnstile import verify_turnstile

logger = logging.getLogger(__name__)
signer = signing.TimestampSigner(salt="scramble-gate-reveal")


def _client_ip(request):
    # API Gateway/CloudFront sit in front of this app, so the real client
    # IP arrives via X-Forwarded-For rather than REMOTE_ADDR.
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def _json_body(request):
    try:
        return json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return {}


@require_POST
def verify(request):
    """Step 1: spend a rate-limit slot and check the Turnstile challenge.
    Returns a short-lived signed token good for one call to /reveal."""
    ip = _client_ip(request)

    if not dynamo.check_rate_limit(ip):
        return JsonResponse({"error": "rate_limited"}, status=429)

    token = _json_body(request).get("turnstile_token", "")
    if not verify_turnstile(token, ip):
        return JsonResponse({"error": "challenge_failed"}, status=403)

    reveal_token = signer.sign(ip)
    return JsonResponse({"reveal_token": reveal_token})


@require_POST
def reveal(request):
    """Step 2: spend the token from /verify, exactly once, for the actual
    protected content. This is the only response that ever contains it."""
    raw_token = _json_body(request).get("reveal_token", "")

    try:
        signer.unsign(raw_token, max_age=settings.REVEAL_TOKEN_MAX_AGE_SECONDS)
    except signing.SignatureExpired:
        return JsonResponse({"error": "expired"}, status=403)
    except signing.BadSignature:
        return JsonResponse({"error": "invalid"}, status=403)

    if not dynamo.claim_nonce_once(raw_token):
        return JsonResponse({"error": "already_used"}, status=403)

    content = dynamo.get_protected_content()

    # Every successful reveal gets its own invisible marker, logged against
    # the requesting IP, so a leaked copy can later be traced to exactly
    # which reveal produced it. Sent as a separate field, not spliced into
    # `content` here — the frontend keeps it out of the DOM-scramble cipher,
    # whose per-character shuffle would otherwise corrupt the marker's bit
    # order (see gate/canary.py).
    marker_id = canary.generate_marker_id()
    dynamo.log_canary(marker_id, _client_ip(request))

    return JsonResponse({"content": content, "marker": canary.encode_marker(marker_id)})
