from django.db import IntegrityError, DataError
from django.core.exceptions import ValidationError as DjangoValidationError, RequestDataTooBig
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler
from ..org_client import AuthOrgClientError


class DomainError(Exception):
    def __init__(self, message, *, code="VALIDATION_ERROR", status=400, detail=None):
        super().__init__(message)
        self.code, self.status, self.detail = code, status, detail


def require(condition, message, *, code="VALIDATION_ERROR", status=400):
    if not condition:
        raise DomainError(message, code=code, status=status)


def exception_handler(exc, context):
    if isinstance(exc, RequestDataTooBig):
        exc = DomainError("单据资料超过上传大小限制，请拆分附页后重试", code="SOURCE_EVIDENCE_TOO_LARGE")
    if isinstance(exc, DjangoValidationError):
        exc = DomainError("请求中的标识或字段格式无效", detail=exc.messages)
    if isinstance(exc, AuthOrgClientError):
        exc = DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status=exc.status_code)
    if exc.__class__.__name__ == "ProductArchiveClientError":
        exc = DomainError(
            str(exc),
            code=getattr(exc, "code", "PRODUCT_ARCHIVE_UNAVAILABLE"),
            status=getattr(exc, "status", 503),
        )
    if isinstance(exc, DataError):
        exc = DomainError("输入数据超出存储范围", code="VALIDATION_ERROR")
    if isinstance(exc, IntegrityError):
        exc = DomainError(
            "数据约束冲突，请重新核对引用及版本", code="CONSTRAINT_CONFLICT", status=409
        )
    if isinstance(exc, DomainError):
        return Response(
            {"ok": False, "code": exc.code, "error": str(exc), "detail": exc.detail},
            status=exc.status,
        )
    response = drf_handler(exc, context)
    if response is not None:
        detail = response.data
        response.data = {
            "ok": False,
            "code": "VALIDATION_ERROR"
            if response.status_code == 400
            else f"HTTP_{response.status_code}",
            "error": "请求未通过校验或授权",
            "detail": detail,
        }
    return response
