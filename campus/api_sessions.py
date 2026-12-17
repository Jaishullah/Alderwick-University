"""Safe cache defaults and stable error codes for client session decisions."""

from django.http import JsonResponse
from django.utils.cache import add_never_cache_headers
from django.views.csrf import csrf_failure as html_csrf_failure
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated
from rest_framework.views import exception_handler as drf_exception_handler


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None or not isinstance(response.data, dict) or "detail" not in response.data:
        return response
    if isinstance(exc, (AuthenticationFailed, NotAuthenticated)):
        response.data["code"] = "session_expired"
    else:
        code = getattr(response.data["detail"], "code", None)
        if code:
            response.data["code"] = code
    return response


def csrf_failure(request, reason=""):
    if request.path_info.startswith("/api/v1/"):
        return JsonResponse({"detail": "Refresh the page and try again.", "code": "csrf_failed"}, status=403)
    return html_csrf_failure(request, reason=reason)


def prevent_private_api_caching(get_response):
    def middleware(request):
        response = get_response(request)
        if request.path_info.startswith("/api/v1/"):
            add_never_cache_headers(response)
        return response
    return middleware
