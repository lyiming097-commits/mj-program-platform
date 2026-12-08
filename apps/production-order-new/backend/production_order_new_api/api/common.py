import json
from functools import wraps

from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..services import DomainError
from ..services.crm_customers import customer_reference_present as _customer_reference_present


BUSINESS_ROLES = {"sales", "handler", "production", "finance", "manager"}


def error(message, *, status=400, code="BAD_REQUEST", **extra):
    payload = {"ok": False, "error": str(message), "code": code}
    payload.update(extra)
    return JsonResponse(payload, status=status)


def body(request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DomainError("请求 JSON 格式错误", code="INVALID_JSON") from exc
    if not isinstance(payload, dict):
        raise DomainError("请求体必须是 JSON 对象", code="INVALID_JSON")
    return payload


def crm_customer_reference_present(payload):
    """Whether a payload explicitly selects a CRM customer."""
    return _customer_reference_present(payload)


def verify_crm_customer_request(request, payload, *, required=False):
    """Resolve a request's CRM customer through the authoritative CRM API.

    Legacy/internal records can omit the reference when ``required`` is false;
    an explicit reference is always verified, even in that compatibility mode.
    """
    if not crm_customer_reference_present(payload):
        if required:
            raise DomainError("请选择CRM客户", code="CRM_CUSTOMER_REQUIRED")
        return payload
    from platform_auth.client import extract_request_auth_token

    from ..crm_client import CrmProjectClientError, verify_crm_customer_payload

    try:
        return verify_crm_customer_payload(
            payload,
            extract_request_auth_token(request) or "",
            request_id=str(request.headers.get("X-Request-Id") or "").strip()[:64],
        )
    except CrmProjectClientError as exc:
        raise DomainError(
            str(exc),
            code=exc.code or "CRM_CUSTOMER_VERIFY_FAILED",
            status=exc.status_code,
        ) from exc


def actor(request):
    return {
        "actor_id": str(
            getattr(request, "auth_actor_user_id", "")
            or getattr(request, "auth_user_id", "")
            or ""
        ),
        "actor_name": str(
            getattr(request, "auth_actor_name", "")
            or getattr(request, "auth_user_name", "")
            or ""
        ),
    }


def require_app_admin(request):
    from ..permissions import APP_PERMISSION_ADMIN, get_request_app_permission

    if get_request_app_permission(request) != APP_PERMISSION_ADMIN:
        raise DomainError("只有应用管理员可以维护业务设置", code="SETTING_FORBIDDEN", status=403)


def authenticated_business_roles(request):
    roles = set()
    sources = [
        getattr(request, "auth_token_claims", {}),
        getattr(request, "auth_introspection", {}),
    ]
    for source in sources:
        if not isinstance(source, dict):
            continue
        source_user_id = str(source.get("userId") or source.get("sub") or "").strip()
        if source_user_id and source_user_id != str(getattr(request, "auth_user_id", "") or "").strip():
            continue
        for key in ("productionOrderRoles", "businessRoles", "roles", "roleCodes"):
            values = source.get(key)
            if isinstance(values, str):
                values = values.split(",")
            if isinstance(values, list):
                roles.update(str(value or "").strip() for value in values)
    return {role for role in roles if role in BUSINESS_ROLES}


def configured_business_roles(request):
    """Return only roles explicitly verified for this request."""
    from ..org_client import AuthOrgClientError
    from ..services.business_role_permissions import configured_user_roles

    if not hasattr(request, "_configured_business_roles"):
        try:
            roles = configured_user_roles(getattr(request, "auth_user_id", ""), authenticated_business_roles(request))
        except AuthOrgClientError as exc:
            raise DomainError("权限目录暂不可用，请稍后重试", status=503, code="AUTH_ORG_UNAVAILABLE") from exc
        request._configured_business_roles = roles & BUSINESS_ROLES
    return set(request._configured_business_roles)


def resolved_business_roles(request):
    from ..permissions import APP_PERMISSION_ADMIN, get_request_app_permission

    from ..org_client import AuthOrgClientError
    try:
        is_admin = get_request_app_permission(request) == APP_PERMISSION_ADMIN
    except AuthOrgClientError:
        is_admin = False
    if is_admin:
        return set(BUSINESS_ROLES)
    return configured_business_roles(request)


def can_view_financials(request):
    """Return whether the verified identity may see order financial fields.

    The browser normally omits the legacy ``role`` query parameter, so a
    user assigned both production and finance (or handler/sales) must receive
    the union of those permissions.  Older smoke clients explicitly pass
    ``?role=production`` to exercise a narrow presentation; retain that
    opt-in narrowing without letting an arbitrary role value grant access.
    """
    requested = str(request.GET.get("role") or "").strip()
    if requested == "production":
        return False
    return bool(resolved_business_roles(request).intersection({"sales", "handler", "finance", "manager"}))


def request_business_role(request):
    roles = resolved_business_roles(request)
    requested = str(request.GET.get("role") or "").strip()
    if requested and requested not in roles:
        raise DomainError("当前登录身份没有所选业务角色权限", code="BUSINESS_ROLE_FORBIDDEN", status=403)
    if requested:
        return requested
    for role in ("manager", "handler", "sales", "production", "finance"):
        if role in roles:
            return role
    return ""


def require_business_roles(request, *allowed_roles):
    roles = resolved_business_roles(request)
    if roles.isdisjoint(allowed_roles):
        raise DomainError("当前登录身份不能执行此操作", code="BUSINESS_ACTION_FORBIDDEN", status=403)
    return roles


def authorized_orders(request, queryset=None, *, include_deleted=False, only_deleted=False):
    from ..models import ProductionOrder
    from ..services.orders import filter_orders

    requested_role = str(request.GET.get("role") or "").strip()
    current_actor = {
        "actor_id": str(getattr(request, "auth_user_id", "") or ""),
        "actor_name": str(getattr(request, "auth_user_name", "") or ""),
    }
    base = queryset if queryset is not None else ProductionOrder.objects.all()
    if requested_role:
        return filter_orders(
            base,
            role=request_business_role(request),
            actor=current_actor["actor_name"] or current_actor["actor_id"],
            actor_id=current_actor["actor_id"],
            include_deleted=include_deleted,
            only_deleted=only_deleted,
        )

    if only_deleted:
        base = base.filter(deleted_at__isnull=False)
    elif not include_deleted:
        base = base.filter(deleted_at__isnull=True)
    roles = resolved_business_roles(request)
    if "manager" in roles:
        return base
    scope = Q(pk__in=[])
    actor_id = current_actor["actor_id"]
    actor_name = current_actor["actor_name"] or actor_id
    if "sales" in roles:
        scope |= (
            Q(sales_id=actor_id) | Q(sales_id="", sales=actor_name)
            if actor_id
            else Q(sales=actor_name)
        )
    if "handler" in roles:
        scope |= (
            Q(owner_id=actor_id) | Q(owner_id="", owner=actor_name)
            if actor_id
            else Q(owner=actor_name)
        )
    if "production" in roles:
        scope |= Q(stage="running") | Q(workshop_tasks__isnull=False)
    if "finance" in roles:
        scope |= Q(stage__in=["closing", "done"]) | Q(products__current_step="delivered")
    return base.filter(scope).distinct()


def require_authorized_payload_orders(request, payload, *, items_key="items"):
    order_numbers = {
        str(item.get("orderNo") or "").strip()
        for item in payload.get(items_key, [])
        if isinstance(item, dict) and str(item.get("orderNo") or "").strip()
    }
    direct_order_no = str(payload.get("orderNo") or "").strip()
    if direct_order_no:
        order_numbers.add(direct_order_no)
    return require_authorized_order_numbers(request, order_numbers)


def require_authorized_order_numbers(request, order_numbers):
    order_numbers = {str(value or "").strip() for value in order_numbers if str(value or "").strip()}
    if not order_numbers:
        return set()
    visible = set(authorized_orders(request).filter(order_no__in=order_numbers).values_list("order_no", flat=True))
    if visible != order_numbers:
        raise DomainError("目标订单不存在或不在当前身份的数据范围内", code="ORDER_SCOPE_FORBIDDEN", status=403)
    return order_numbers


def positive_int(value, default, maximum=200):
    try:
        return min(maximum, max(1, int(value)))
    except (TypeError, ValueError):
        return default


def api_endpoint(methods):
    def decorate(func):
        @csrf_exempt
        @require_http_methods(methods)
        @wraps(func)
        def wrapped(request, *args, **kwargs):
            try:
                return func(request, *args, **kwargs)
            except DomainError as exc:
                return error(str(exc), status=exc.status, code=exc.code)
            except ObjectDoesNotExist:
                return error("请求的数据不存在", status=404, code="NOT_FOUND")
            except IntegrityError as exc:
                return error("数据冲突，请检查编号或关联数据", status=409, code="DATA_CONFLICT", detail=str(exc))
        return wrapped
    return decorate
