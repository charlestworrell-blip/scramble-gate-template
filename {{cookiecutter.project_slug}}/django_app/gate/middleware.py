from django.conf import settings
from django.http import HttpResponse


def OriginVerifyMiddleware(get_response):
    """Rejects any request missing the shared secret CloudFront attaches as
    a custom header on requests to the API origin. Closes the gap where the
    API Gateway's default execute-api URL is otherwise reachable directly,
    bypassing CloudFront (and the WAF WebACL attached to it) entirely.
    A no-op when ORIGIN_VERIFY_SECRET isn't set (local dev, no CloudFront).
    """

    def middleware(request):
        expected = settings.ORIGIN_VERIFY_SECRET
        if expected and request.META.get("HTTP_X_ORIGIN_VERIFY") != expected:
            return HttpResponse(status=403)
        return get_response(request)

    return middleware


def CorsMiddleware(get_response):
    """Minimal CORS handling for the two gate endpoints. The frontend is
    served from a different origin (CloudFront) than the API (API Gateway),
    so cross-origin POSTs with a JSON body trigger a preflight OPTIONS
    request that needs an explicit response.
    """

    def middleware(request):
        if request.method == "OPTIONS":
            response = HttpResponse(status=204)
        else:
            response = get_response(request)
        response["Access-Control-Allow-Origin"] = settings.ALLOWED_ORIGIN
        response["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        response["Access-Control-Allow-Headers"] = "Content-Type"
        response["Access-Control-Max-Age"] = "600"
        return response

    return middleware
