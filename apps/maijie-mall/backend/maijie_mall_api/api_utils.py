import json
import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from .models import AppUser, AuditLog, Permission, Role


logger = logging.getLogger(__name__)


class ApiError(Exception):
    def __init__(self, message, status=400, code="INVALID_REQUEST"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def ok(data=None, message="操作成功", status=200):
    return JsonResponse({"success": True, "data": data, "message": message}, status=status, safe=False)


def fail(message, status=400, code="INVALID_REQUEST", details=None):
    payload = {"success": False, "message": message, "detail": message, "code": code}
    if details is not None:
        payload["details"] = details
    return JsonResponse(payload, status=status)


def api_view(view):
    def wrapped(request, *args, **kwargs):
        try:
            response = view(request, *args, **kwargs)
            return _protect_admin_prices(request, response)
        except ApiError as exc:
            logger.warning(
                "Mall API rejected request: method=%s path=%s code=%s status=%s user=%s message=%s",
                request.method,
                request.path,
                exc.code,
                exc.status,
                getattr(request, "auth_user_id", ""),
                exc.message,
            )
            return fail(exc.message, exc.status, exc.code)
        except ObjectDoesNotExist:
            return fail("请求的资源不存在", 404, "NOT_FOUND")
        except (ValueError, TypeError, InvalidOperation, ValidationError) as exc:
            return fail(str(exc) or "请求数据无效", 422, "VALIDATION_ERROR")
        except Exception:
            logger.exception("Unhandled mall API error: %s %s", request.method, request.path)
            return fail("服务器处理请求失败，请稍后重试", 500, "SERVER_ERROR")
    wrapped.__name__ = view.__name__
    return csrf_exempt(wrapped)


def body(request):
    if not request.body:
        return {}
    try:
        value = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ApiError("请求体必须是有效 JSON", 400) from exc
    if not isinstance(value, dict):
        raise ApiError("请求体必须是 JSON 对象", 400)
    return value


def _protect_admin_prices(request, response):
    # Apply the same field boundary to catalog, archive proxy, drafts, templates
    # and audit snapshots, rather than relying on individual UI consumers.
    from .solution_admin_prices import PRIVATE_KEYS, without_admin_prices

    if getattr(response, "_fallback_prices_authorized", False):
        return response

    if not isinstance(response, JsonResponse) or not any(
        key.encode() in response.content for key in PRIVATE_KEYS
    ):
        return response
    user = AppUser.objects.filter(auth_user_id=getattr(request, "auth_user_id", "")).first()
    if user is not None:
        user.can_use_system_admin = bool(getattr(request, "auth_can_use_system_admin", False))
    if user is None or not can_manage(user):
        response.content = json.dumps(without_admin_prices(json.loads(response.content)), ensure_ascii=False)
        if response.has_header("Content-Length"):
            del response["Content-Length"]
    response["Cache-Control"] = "private, no-store"
    return response


def method(request, *allowed):
    if request.method not in allowed:
        raise ApiError("请求方法不受支持", 405, "METHOD_NOT_ALLOWED")


def current_user(request):
    auth_user_id = str(getattr(request, "auth_user_id", "") or "").strip()
    if not auth_user_id:
        raise ApiError("登录已失效", 401, "UNAUTHORIZED")
    defaults = {
        "name": str(getattr(request, "auth_user_name", "") or auth_user_id),
        "can_use_system_admin": bool(getattr(request, "auth_can_use_system_admin", False)),
        "last_seen_at": timezone.now(),
    }
    user, created = AppUser.objects.update_or_create(auth_user_id=auth_user_id, defaults=defaults)
    if created and not user.can_use_system_admin:
        from .role_assignments import assignment_config
        if not assignment_config().configured:
            from .models import Role
            default_role = Role.objects.filter(code="salesperson", status="active").first()
            if default_role:
                user.roles.add(default_role)
    return user


def permission_codes(user):
    if user.can_use_system_admin:
        return ["*"]
    from .role_assignments import effective_role_codes
    roles = effective_role_codes(user)
    if "admin" in roles:
        return ["*", *list(Permission.objects.values_list("code", flat=True))]
    return list(Role.objects.filter(
        code__in=roles, status="active",
    ).values_list("permissions__code", flat=True).distinct())


def require_permission(request, code):
    user = current_user(request)
    codes = permission_codes(user)
    if "*" in codes or code in codes:
        return user
    raise ApiError("无权限执行此操作", 403, "FORBIDDEN")


def require_any_permission(request, *codes):
    user = current_user(request)
    granted = set(permission_codes(user))
    if "*" in granted or set(codes) & granted:
        return user
    raise ApiError("无权限执行此操作", 403, "FORBIDDEN")


def can_manage(user):
    from .role_assignments import effective_role_codes
    return user.can_use_system_admin or bool(
        {"admin"} & set(effective_role_codes(user))
    )


def can_access_all_temp_products(user, codes=None):
    """Return whether the user may view and maintain other users' temp products."""
    effective_codes = permission_codes(user) if codes is None else codes
    return user.can_use_system_admin or "product.admin" in effective_codes


def can_access_owner(user, owner_id):
    return can_manage(user) or int(owner_id or 0) == user.id


def clean_text(value, max_length=None):
    text = str(value or "").strip()
    if max_length and len(text) > max_length:
        raise ApiError(f"文本长度不能超过 {max_length} 个字符", 422)
    return text


def decimal_or_none(value):
    if value in (None, ""):
        return None
    return Decimal(str(value))


QUANTITY_QUANTUM = Decimal("0.001")


def quantity_or_default(value, default=Decimal("1"), *, allow_zero=False):
    """Normalize a product quantity without truncating decimals."""
    raw = default if value in (None, "") else value
    try:
        quantity = Decimal(str(raw))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ApiError("数量格式无效", 422, "VALIDATION_ERROR") from exc
    if not quantity.is_finite() or quantity < 0 or (quantity == 0 and not allow_zero):
        message = "数量不能小于 0" if allow_zero else "数量必须大于 0"
        raise ApiError(message, 422, "VALIDATION_ERROR")
    return quantity.quantize(QUANTITY_QUANTUM)


def int_or_none(value):
    if value in (None, ""):
        return None
    return int(value)


def date_or_none(value):
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def json_value(value, default):
    if value in (None, ""):
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def audit(request, *, object_type, object_id, action, before=None, after=None, summary=""):
    user = current_user(request)
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
    ip = forwarded or request.META.get("REMOTE_ADDR") or None
    AuditLog.objects.create(
        object_type=object_type,
        object_id=object_id,
        action=action,
        operator=user,
        operator_name=user.name,
        before_json=before,
        after_json=after,
        change_summary=summary,
        ip_address=ip,
        user_agent=str(request.META.get("HTTP_USER_AGENT", ""))[:500],
    )


def scalar(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def model_dict(instance, fields):
    return {name: scalar(getattr(instance, name)) for name in fields}
