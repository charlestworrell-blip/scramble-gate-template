import logging
import time

import boto3

from django.conf import settings

logger = logging.getLogger(__name__)

_dynamo_resource = None


def _resource():
    global _dynamo_resource
    if _dynamo_resource is None:
        kwargs = {"region_name": settings.AWS_REGION}
        if settings.DYNAMODB_ENDPOINT_URL:
            kwargs["endpoint_url"] = settings.DYNAMODB_ENDPOINT_URL
        _dynamo_resource = boto3.resource("dynamodb", **kwargs)
    return _dynamo_resource


def _state_table():
    return _resource().Table(settings.GATE_STATE_TABLE_NAME)


def _content_table():
    return _resource().Table(settings.CONTENT_TABLE_NAME)


def check_rate_limit(client_ip: str) -> bool:
    """True if this request is within the rate limit, False if over it.

    Uses a fixed window keyed by IP + window index, incremented atomically
    via a conditional update expression so concurrent Lambda invocations
    for the same IP can't race past the limit.
    """
    window = int(time.time()) // settings.RATE_LIMIT_WINDOW_SECONDS
    pk = f"ratelimit#{client_ip}#{window}"
    ttl = int(time.time()) + settings.RATE_LIMIT_WINDOW_SECONDS * 2

    try:
        resp = _state_table().update_item(
            Key={"pk": pk},
            UpdateExpression="SET #c = if_not_exists(#c, :zero) + :one, #ttl = :ttl",
            ExpressionAttributeNames={"#c": "count", "#ttl": "ttl"},
            ExpressionAttributeValues={":zero": 0, ":one": 1, ":ttl": ttl},
            ReturnValues="UPDATED_NEW",
        )
    except Exception:
        logger.exception("dynamodb error while checking rate limit; failing closed")
        return False
    return int(resp["Attributes"]["count"]) <= settings.RATE_LIMIT_MAX_REQUESTS


def claim_nonce_once(token: str) -> bool:
    """True the first time this token is claimed, False on every call after
    (or on any DynamoDB error — fail closed rather than allow a replay).
    """
    ttl = int(time.time()) + settings.REVEAL_TOKEN_MAX_AGE_SECONDS + 60
    try:
        _state_table().put_item(
            Item={"pk": f"nonce#{token}", "ttl": ttl},
            ConditionExpression="attribute_not_exists(pk)",
        )
        return True
    except _resource().meta.client.exceptions.ConditionalCheckFailedException:
        return False
    except Exception:
        logger.exception("dynamodb error while claiming nonce; failing closed")
        return False


def log_canary(marker_id: str, client_ip: str) -> None:
    """Records which reveal produced a given canary marker. Deliberately no
    TTL — unlike rate-limit/nonce entries, these are meant to be kept
    indefinitely for later leak tracing."""
    try:
        _state_table().put_item(
            Item={
                "pk": f"canary#{marker_id}",
                "ip": client_ip,
                "revealed_at": int(time.time()),
            }
        )
    except Exception:
        logger.exception("dynamodb error while logging canary marker")


def lookup_canary(marker_id: str) -> dict | None:
    try:
        resp = _state_table().get_item(Key={"pk": f"canary#{marker_id}"})
    except Exception:
        logger.exception("dynamodb error while looking up canary marker")
        return None
    return resp.get("Item")


def get_protected_content() -> str:
    try:
        resp = _content_table().get_item(Key={"pk": "protected_text"})
    except Exception:
        logger.exception("dynamodb error while fetching protected content; using fallback")
        return settings.PROTECTED_CONTENT_FALLBACK
    item = resp.get("Item")
    if not item:
        return settings.PROTECTED_CONTENT_FALLBACK
    return item.get("text", settings.PROTECTED_CONTENT_FALLBACK)
