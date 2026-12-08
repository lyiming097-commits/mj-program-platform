"""Lock the saved customer identity without freezing other business details."""
import json

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ..models import CrmCustomer, CrmCustomerRegistryProfile
from .customer_registry import RegistryError, serialize_profile
from .customer_aliases import resolve_customer_id


LOCK_FIELDS = (
    "business_info_locked", "business_info_locked_at",
    "business_info_locked_by", "business_info_locked_by_name",
)
PROTECTED_FIELDS = {"name": "name"}


class BusinessInfoLockedError(RegistryError):
    code = "CUSTOMER_BUSINESS_INFO_LOCKED"

    def __init__(self):
        super().__init__("客户名称和统一社会信用代码已锁定，请联系 CRM 管理员解锁后再修改", 409)


def lock_payload(customer):
    return {
        "businessInfoLocked": customer.business_info_locked,
        "businessInfoLockedAt": customer.business_info_locked_at.isoformat() if customer.business_info_locked_at else "",
        "businessInfoLockedBy": customer.business_info_locked_by,
        "businessInfoLockedByName": customer.business_info_locked_by_name,
    }


def assert_business_info_unchanged(customer, data, *, previous_name=None):
    """Call while holding the customer row lock, before applying a write.

    Unchanged echoes and omitted fields allow unrelated customer updates,
    including older/mobile clients. Identity changes are never silently ignored.
    """
    if not customer.business_info_locked:
        return
    if previous_name is not None and previous_name != customer.name:
        raise BusinessInfoLockedError()
    for key, attr in PROTECTED_FIELDS.items():
        if key in data:
            value = data[key] if data[key] is not None else ""
            if str(value).strip() != str(getattr(customer, attr) or "").strip():
                raise BusinessInfoLockedError()
    raw = data.get("registryProfile")
    if raw is None:
        return
    if not isinstance(raw, dict):
        raise RegistryError("客户规范信息格式不正确")
    profile = CrmCustomerRegistryProfile.objects.filter(customer=customer).first()
    if profile is None:
        raise BusinessInfoLockedError()
    expected = {"source": profile.source, "creditNo": profile.credit_no}
    for key, value in expected.items():
        if key in raw and str(raw[key] or "").strip() != value:
            raise BusinessInfoLockedError()


@csrf_exempt
@require_POST
@transaction.atomic
def customer_business_lock(request, customer_id):
    from . import views
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = views._ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    resolved_id = resolve_customer_id(customer_id)
    visible = views._filter_customer_management_queryset_for_crm(
        request, CrmCustomer.objects.filter(pk=resolved_id, deleted_at__isnull=True),
    )
    customer = CrmCustomer.objects.select_for_update().filter(pk__in=visible.values("pk")).first()
    if customer is None:
        return JsonResponse({"error": "客户不存在"}, status=404)
    if resolved_id != customer_id:
        return JsonResponse({"error": "该客户已合并，请刷新后操作", "code": "CUSTOMER_MERGED"}, status=409)
    if not views._can_edit_customer(request, customer):
        return views._crm_record_forbidden()
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeDecodeError):
        data = None
    if not isinstance(data, dict) or type(data.get("locked")) is not bool or set(data) - {"locked", "updatedAt"}:
        return JsonResponse({"error": "请提交锁定状态和当前客户版本"}, status=400)
    if not data["locked"] and not views._crm_request_context(request)["is_admin"]:
        return JsonResponse({"error": "只有 CRM 管理员可以解锁客户名称和统一社会信用代码"}, status=403)
    if not data.get("updatedAt"):
        return JsonResponse({"error": "缺少客户版本，请刷新后操作", "code": "REVISION_CONFLICT"}, status=409)
    conflict = views._record_revision_conflict(data, customer, "客户")
    if conflict is not None:
        return conflict
    if data["locked"] != customer.business_info_locked:
        if data["locked"]:
            profile = CrmCustomerRegistryProfile.objects.filter(customer=customer).first()
            if not customer.name.strip() or profile is None or profile.source not in {"registry", "manual"}:
                return JsonResponse({"error": "请先完善客户类型、客户名称并保存，再确认锁定"}, status=400)
        actor_id, actor_name = views._actor_profile(request)
        customer.business_info_locked = data["locked"]
        customer.business_info_locked_at = timezone.now() if data["locked"] else None
        customer.business_info_locked_by = actor_id if data["locked"] else ""
        customer.business_info_locked_by_name = actor_name if data["locked"] else ""
        customer.save(update_fields=[*LOCK_FIELDS, "updated_at"])
        action = "锁定" if data["locked"] else "解锁"
        views._record_crm_history(
            request, "customer", customer.pk, customer.name, "business_lock" if data["locked"] else "business_unlock",
            f"{action}客户「{customer.name}」名称和统一社会信用代码\n范围：客户类型、客户名称、统一社会信用代码",
        )
        transaction.on_commit(views._bump_crm_default_cache_versions)
    return JsonResponse({"item": {**views.serialize_customer_for_request(customer, request), "registryProfile": serialize_profile(customer)}})
