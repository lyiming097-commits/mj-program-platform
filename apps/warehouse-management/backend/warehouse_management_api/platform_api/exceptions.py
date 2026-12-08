from __future__ import annotations

from uuid import uuid4

from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from ..application.errors import DomainError


def exception_handler(exc, context):
    request = context.get("request")
    request_id = str(getattr(request, "headers", {}).get("X-Request-Id", "") or uuid4().hex)[:64]
    if isinstance(exc, DomainError):
        return Response(
            {"ok": False, "error": exc.message, "code": exc.code, "requestId": request_id,
             **({'details': exc.details} if getattr(exc, 'details', None) else {})},
            status=exc.status_code,
        )

    from .org_client import AuthOrgClientError
    if isinstance(exc, AuthOrgClientError):
        return Response({'ok': False, 'error': str(exc), 'code': 'AUTH_ORG_UNAVAILABLE',
                         'requestId': request_id}, status=exc.status_code)

    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    detail = response.data.get("detail") if isinstance(response.data, dict) else response.data
    error = "请求参数校验失败" if isinstance(detail, (dict, list)) else str(detail or "请求处理失败")
    response.data = {
        "ok": False,
        "error": error,
        "code": "VALIDATION_ERROR" if response.status_code == 400 else f"HTTP_{response.status_code}",
        "detail": detail,
        "requestId": request_id,
    }
    return response
