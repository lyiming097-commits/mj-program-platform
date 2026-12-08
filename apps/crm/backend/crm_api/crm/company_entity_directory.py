"""Compatibility endpoints; Auth owns all company entity data."""
import json

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ..auth.service_auth import InternalServiceAuthError, validate_internal_service_request
from .company_entity_client import PlatformCompanyDirectoryError, error_response, query_platform_companies


def _forward(request, action):
    try:
        validate_internal_service_request(request)
    except InternalServiceAuthError as exc:
        return JsonResponse({"ok": False, "code": exc.code, "error": str(exc)}, status=exc.status_code)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object")
    except (UnicodeDecodeError, ValueError):
        return JsonResponse({"ok": False, "code": "INVALID_REQUEST", "error": "请求数据格式错误"}, status=400)
    try:
        return JsonResponse(query_platform_companies(action, payload))
    except PlatformCompanyDirectoryError as exc:
        return error_response(exc)


@csrf_exempt
@require_POST
def internal_company_entity_search(request):
    return _forward(request, "search")


@csrf_exempt
@require_POST
def internal_company_entity_get(request):
    return _forward(request, "get")
