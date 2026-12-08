from __future__ import annotations

from rest_framework import status
from rest_framework.views import exception_handler as drf_exception_handler


class DomainError(Exception):
    def __init__(self, message: str, *, code: str = "DOMAIN_ERROR", status_code: int = status.HTTP_400_BAD_REQUEST):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


def exception_handler(exc, context):
    if isinstance(exc, DomainError):
        from rest_framework.response import Response

        return Response(
            {"ok": False, "error": exc.message, "code": exc.code,
             **({"conflicts": exc.conflicts} if hasattr(exc, "conflicts") else {})},
            status=exc.status_code,
        )

    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    detail = response.data.get("detail") if isinstance(response.data, dict) else response.data
    if isinstance(detail, (dict, list)):
        error = "请求参数校验失败"
    else:
        error = str(detail or "请求处理失败")
    response.data = {
        "ok": False,
        "error": error,
        "code": "VALIDATION_ERROR" if response.status_code == 400 else f"HTTP_{response.status_code}",
        "detail": detail,
    }
    return response
