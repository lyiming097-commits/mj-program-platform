from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.utils import timezone
from platform_auth.client import extract_request_auth_token

from ..crm_client import CrmProjectClientError, get_crm_opportunity, list_crm_opportunities
from ..models import ContractRegister, SalesOrderRecord
from ..org_client import AuthOrgClientError
from ..permissions import APP_PERMISSION_ADMIN, get_request_app_permission
from ..services import DomainError
from ..services.order_execution import sync_contract_total
from .common import actor, api_endpoint, configured_business_roles, body, error, positive_int


FIELDS = {
    "contractNo": "contract_no", "name": "name", "contractType": "contract_type",
    "orderEffect": "order_effect", "adjustmentAmount": "adjustment_amount",
    "status": "status", "partyA": "party_a", "partyB": "party_b", "amount": "amount",
    "signingDate": "signing_date", "startDate": "start_date", "endDate": "end_date",
    "deliveryDate": "delivery_date", "contactName": "contact_name",
    "contactPhone": "contact_phone", "paymentTerms": "payment_terms", "notes": "notes",
}


class ContractForm(forms.Form):
    contractNo = forms.CharField(max_length=128, label="合同编号")
    name = forms.CharField(max_length=255, label="合同名称")
    contractType = forms.ChoiceField(choices=ContractRegister.TYPE_CHOICES, label="合同类型")
    status = forms.ChoiceField(choices=ContractRegister.STATUS_CHOICES, label="合同状态")
    partyA = forms.CharField(max_length=255, label="甲方")
    partyB = forms.CharField(max_length=255, label="乙方")
    amount = forms.DecimalField(max_digits=16, decimal_places=2, min_value=0, label="合同金额")
    signingDate = forms.DateField(required=False, input_formats=["%Y-%m-%d"])
    startDate = forms.DateField(required=False, input_formats=["%Y-%m-%d"])
    endDate = forms.DateField(required=False, input_formats=["%Y-%m-%d"])
    deliveryDate = forms.DateField(required=False, input_formats=["%Y-%m-%d"])
    contactName = forms.CharField(max_length=128, required=False)
    contactPhone = forms.CharField(max_length=64, required=False)
    paymentTerms = forms.CharField(max_length=5000, required=False)
    notes = forms.CharField(max_length=5000, required=False)
    orderEffect = forms.ChoiceField(required=False, choices=ContractRegister._meta.get_field("order_effect").choices)
    adjustmentAmount = forms.DecimalField(required=False, max_digits=16, decimal_places=2)
    orderId = forms.UUIDField(required=False)
    opportunityId = forms.CharField(max_length=128, required=False)

    def clean(self):
        data = super().clean()
        if data.get("startDate") and data.get("endDate") and data["endDate"] < data["startDate"]:
            self.add_error("endDate", "到期日期不能早于生效日期")
        if data.get("status") in {"signed", "executing", "completed"} and not data.get("signingDate"):
            self.add_error("signingDate", "已签署、履行中或已完成的合同须填写签订日期")
        return data


def access(request):
    # Permissions always belong to the effective user, including proxy sessions.
    user_id = str(getattr(request, "auth_user_id", "") or "")
    if not user_id:
        raise DomainError("请先登录", status=401, code="AUTH_REQUIRED")
    try:
        admin = get_request_app_permission(request) == APP_PERMISSION_ADMIN
    except AuthOrgClientError as exc:
        raise DomainError(str(exc), status=503, code="AUTH_ORG_UNAVAILABLE") from exc
    roles = {"manager"} if admin else configured_business_roles(request)
    if not roles.intersection({"sales", "handler", "finance", "manager"}):
        raise DomainError("当前身份没有合同管理权限", status=403, code="CONTRACT_FORBIDDEN")
    return user_id, roles


def visible_records(user_id, roles):
    records = ContractRegister.objects.filter(deleted_at__isnull=True).select_related("order").prefetch_related("attachments")
    if roles.intersection({"manager", "finance"}):
        return records
    return records.filter(
        Q(owner_user_id=user_id)
        | Q(order__deleted_at__isnull=True, order__owner_user_id=user_id)
        | Q(order__deleted_at__isnull=True, order__business_user_id=user_id)
    )


def available_orders(user_id, roles):
    records = SalesOrderRecord.objects.filter(deleted_at__isnull=True)
    if "manager" in roles:
        return records
    return records.filter(Q(owner_user_id=user_id) | Q(business_user_id=user_id) | Q(created_by_id=user_id))


def can_edit(record, user_id, roles):
    return "manager" in roles or (
        bool(roles.intersection({"sales", "handler"})) and record.owner_user_id == user_id
    )


def clean_order_id(value):
    try:
        return forms.UUIDField(required=False).clean(value)
    except ValidationError:
        raise DomainError("请选择有效订单", code="INVALID_ORDER_ID")


def serialize(record, user_id, roles):
    result = {}
    for key, field in FIELDS.items():
        value = getattr(record, field)
        result[key] = value.isoformat() if hasattr(value, "isoformat") else str(value) if value is not None else ""
    result.update({
        "id": str(record.pk), "ownerUserId": record.owner_user_id, "ownerName": record.owner_name,
        "orderId": str(record.order_id or ""),
        "orderLabel": (record.order.business_no + " · " + record.order.project_name) if record.order else "",
        "orderNumber": record.order.business_no if record.order else "",
        "opportunityId": record.crm_opportunity_id,
        "opportunityName": record.crm_opportunity_snapshot.get("name", ""),
        "opportunityCustomerName": record.crm_opportunity_snapshot.get("customerName", ""),
        "createdAt": record.created_at.isoformat(), "updatedAt": record.updated_at.isoformat(),
        "canEdit": can_edit(record, user_id, roles),
    })
    from .contract_register_attachments import serialize_attachment
    result["attachments"] = [serialize_attachment(file) for file in record.attachments.all() if file.deleted_at is None]
    return result


def save_record(request, record, user_id, roles, payload):
    if "projectId" in payload or "projectUpdatedAt" in payload:
        return error("项目管理已移除，请刷新页面后直接关联 CRM 商机", code="PROJECT_REMOVED")
    form = ContractForm(payload)
    if not form.is_valid():
        return error("请检查合同字段", fieldErrors={key: str(messages[0]) for key, messages in form.errors.items()})
    data = form.cleaned_data
    data["orderEffect"] = data.get("orderEffect") or record.order_effect
    data["adjustmentAmount"] = data.get("adjustmentAmount") if data.get("adjustmentAmount") is not None else record.adjustment_amount
    previous_order_id = record.order_id
    if previous_order_id:
        record.order = SalesOrderRecord.objects.select_for_update().get(pk=previous_order_id)
    if record.order_id and record.order.lifecycle in {"completed", "cancelled"}:
        raise DomainError("请先重新打开订单后修改合同", status=409, code="ORDER_CLOSED")
    if ContractRegister.objects.filter(contract_no=data["contractNo"]).exclude(pk=record.pk).exists():
        return error("合同编号已存在（含已删除记录），请使用其他编号", fieldErrors={"contractNo": "合同编号已存在"})
    order_id = data.get("orderId") if "orderId" in payload else record.order_id
    opportunity_id = data.get("opportunityId") if "opportunityId" in payload else record.crm_opportunity_id
    # Existing rows keep an explicit unlink; an ordinary edit must not rebind it.
    if record._state.adding and not order_id and opportunity_id:
        candidate = available_orders(user_id, roles).filter(crm_opportunity_id=opportunity_id).first()
        if candidate:
            order_id = candidate.pk
    order = None
    if order_id:
        order = available_orders(user_id, roles).filter(pk=order_id).first()
        if not order:
            raise DomainError("关联订单不存在或没有访问权限", status=404, code="ORDER_NOT_FOUND")
        order = SalesOrderRecord.objects.select_for_update().get(pk=order.pk)
        if order.lifecycle in {"completed", "cancelled"}:
            raise DomainError("请先重新打开订单后修改合同", status=409, code="ORDER_CLOSED")
        if order.crm_opportunity_id and opportunity_id and order.crm_opportunity_id != opportunity_id:
            raise DomainError("合同商机与订单来源不一致", code="CONTRACT_ORDER_MISMATCH")
        if record.order_id and record.order_id != order.pk:
            raise DomainError("请先解除原订单关联，再绑定其他订单", status=409, code="CONTRACT_ALREADY_BOUND")
        record.order = order
        if order.crm_opportunity_id:
            data["opportunityId"] = order.crm_opportunity_id
            record.crm_opportunity_id = order.crm_opportunity_id
            record.crm_opportunity_snapshot = order.crm_opportunity_snapshot
    elif "orderId" in payload:
        record.order = None
    if "opportunityId" in payload:
        opportunity_id = data["opportunityId"]
        if opportunity_id and opportunity_id != record.crm_opportunity_id:
            try:
                reference = get_crm_opportunity(
                    opportunity_id, extract_request_auth_token(request) or "",
                    request_id=str(request.headers.get("X-Request-Id") or "").strip()[:64],
                )
            except CrmProjectClientError as exc:
                if exc.status_code in {403, 404}:
                    return error("商机不存在或当前账号无权查看", fieldErrors={"opportunityId": "请选择有权访问的 CRM 商机"})
                raise DomainError(str(exc), status=exc.status_code, code=exc.code) from exc
            item = reference.get("item")
            if not isinstance(item, dict) or str(item.get("id") or item.get("opportunityId") or "") != opportunity_id:
                return error("商机信息无效，请重新选择", fieldErrors={"opportunityId": "请选择有效的 CRM 商机"})
            # Only trust the CRM response, never labels or snapshots from the client.
            record.crm_opportunity_id = opportunity_id
            record.crm_opportunity_snapshot = {
                "id": opportunity_id,
                "name": str(item.get("name") or item.get("opportunityName") or "")[:255],
                "customerName": str(item.get("customerName") or "")[:255],
            }
        elif not opportunity_id:
            record.crm_opportunity_id = ""
            record.crm_opportunity_snapshot = {}
    for key, field in FIELDS.items():
        setattr(record, field, data[key])
    audit = actor(request)
    record.updated_by_id = audit["actor_id"]
    record.updated_by_name = audit["actor_name"]
    if record._state.adding:
        record.owner_user_id = user_id
        record.owner_name = str(getattr(request, "auth_user_name", "") or user_id)[:128]
        record.created_by_id = audit["actor_id"]
        record.created_by_name = audit["actor_name"]
    # No writes before all form/CRM validation has succeeded.
    if order and (record._state.adding or previous_order_id != order.pk):
        order.contract_register_mode = True
        order.save(update_fields=["contract_register_mode", "updated_at"])
    record.save()
    for related_id in sorted({value for value in [previous_order_id, record.order_id] if value}, key=str):
        related_order = SalesOrderRecord.objects.select_for_update().get(pk=related_id)
        sync_contract_total(related_order)
    return JsonResponse({"ok": True, "item": serialize(record, user_id, roles)})


@api_endpoint(["GET", "POST"])
def contract_register(request):
    user_id, roles = access(request)
    if request.method == "POST":
        if not roles.intersection({"sales", "handler", "manager"}):
            raise DomainError("当前身份仅可查看合同", status=403, code="CONTRACT_READ_ONLY")
        with transaction.atomic():
            return save_record(request, ContractRegister(), user_id, roles, body(request))
    records = visible_records(user_id, roles)
    if request.GET.get("unbound") == "1":
        records = records.filter(crm_opportunity_id="", order__isnull=True)
    if request.GET.get("unboundOrder") == "1":
        records = records.filter(order__isnull=True)
    if request.GET.get("orderId"):
        records = records.filter(order_id=clean_order_id(request.GET["orderId"]))
    if request.GET.get("editable") == "1" and "manager" not in roles:
        records = records.filter(owner_user_id=user_id) if roles.intersection({"sales", "handler"}) else records.none()
    query = str(request.GET.get("q") or "").strip()
    if query:
        records = records.filter(Q(contract_no__icontains=query) | Q(name__icontains=query) | Q(party_a__icontains=query) | Q(party_b__icontains=query) | Q(owner_name__icontains=query) | Q(crm_opportunity_snapshot__name__icontains=query))
    for key, field in (("status", "status"), ("type", "contract_type")):
        if request.GET.get(key):
            records = records.filter(**{field: request.GET[key]})
    total = records.count()
    size = positive_int(request.GET.get("pageSize"), 20, maximum=100)
    page = min(positive_int(request.GET.get("page"), 1, maximum=1000000), max(1, (total + size - 1) // size))
    return JsonResponse({
        "ok": True, "items": [serialize(row, user_id, roles) for row in records[(page - 1) * size:page * size]],
        "total": total, "page": page, "pageSize": size,
        "totalAmount": str(records.aggregate(total=Sum("amount"))["total"] or 0),
        "canCreate": bool(roles.intersection({"sales", "handler", "manager"})),
    })


@api_endpoint(["GET", "PUT", "DELETE"])
def contract_register_detail(request, record_id):
    user_id, roles = access(request)
    with transaction.atomic():
        records = visible_records(user_id, roles)
        payload = body(request) if request.method != "GET" else {}
        if request.method != "GET":
            existing = records.get(pk=record_id)
            if not can_edit(existing, user_id, roles):
                raise DomainError("只有合同经办人或管理者可以修改合同", status=403, code="CONTRACT_READ_ONLY")
            ids = {value for value in [existing.order_id, clean_order_id(payload.get("orderId"))] if value}
            if ids:
                list(SalesOrderRecord.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
            # Lock only the ledger row: PostgreSQL cannot lock the nullable FK join.
            ContractRegister.objects.select_for_update().filter(pk=record_id).first()
        record = records.get(pk=record_id)
        if request.method == "GET":
            return JsonResponse({"ok": True, "item": serialize(record, user_id, roles)})
        if not can_edit(record, user_id, roles):
            raise DomainError("只有合同经办人或管理者可以修改合同", status=403, code="CONTRACT_READ_ONLY")
        payload = body(request)
        if payload.get("updatedAt") != record.updated_at.isoformat():
            return error("合同已被更新，请关闭后重新打开核对；当前输入仍保留", status=409, code="CONTRACT_CONFLICT")
        if request.method == "DELETE":
            if record.order_id and record.order.lifecycle in {"completed", "cancelled"}:
                raise DomainError("请先重新打开订单后删除合同", status=409, code="ORDER_CLOSED")
            record.deleted_at = timezone.now()
            audit = actor(request)
            record.updated_by_id, record.updated_by_name = audit["actor_id"], audit["actor_name"]
            record.save(update_fields=["deleted_at", "updated_at", "updated_by_id", "updated_by_name"])
            if record.order_id:
                sync_contract_total(record.order)
            return JsonResponse({"ok": True})
        return save_record(request, record, user_id, roles, payload)


@api_endpoint(["GET"])
def contract_register_opportunities(request):
    access(request)
    try:
        payload = list_crm_opportunities(
            {"view": "list-lite", "q": str(request.GET.get("q") or "").strip(), "page": 1, "pageSize": 100},
            extract_request_auth_token(request) or "",
            request_id=str(request.headers.get("X-Request-Id") or "").strip()[:64],
        )
    except CrmProjectClientError as exc:
        raise DomainError(str(exc), status=exc.status_code, code=exc.code) from exc
    return JsonResponse({"ok": True, "items": [{
        "value": str(item.get("id") or item.get("opportunityId") or ""),
        "label": str(item.get("name") or item.get("opportunityName") or "未命名商机"),
        "description": str(item.get("customerName") or ""),
        "searchText": str(item.get("customerName") or ""),
    } for item in payload.get("items", []) if isinstance(item, dict) and (item.get("id") or item.get("opportunityId"))]})


@api_endpoint(["GET"])
def contract_register_orders(request):
    user_id, roles = access(request)
    records = available_orders(user_id, roles)
    query = str(request.GET.get("q") or "").strip()
    if query:
        records = records.filter(Q(business_no__icontains=query) | Q(order_no__icontains=query) | Q(project_name__icontains=query) | Q(customer_name__icontains=query))
    return JsonResponse({"ok": True, "items": [{
        "opportunityId": row.crm_opportunity_id, "opportunityName": row.crm_opportunity_snapshot.get("name", ""),
        "value": str(row.pk), "label": " · ".join(filter(None, [row.business_no, row.project_name, row.customer_name])) or "未命名订单",
    } for row in records[:50]]})


@api_endpoint(["PUT"])
def contract_order_binding(request, record_id):
    user_id, roles = access(request)
    payload = body(request)
    order_id = clean_order_id(payload.get("orderId"))
    with transaction.atomic():
        original = visible_records(user_id, roles).get(pk=record_id)
        if not can_edit(original, user_id, roles):
            raise DomainError("只有合同经办人或管理者可以修改关联", status=403, code="CONTRACT_READ_ONLY")
        ids = {value for value in [original.order_id, order_id] if value}
        locked = {row.pk: row for row in SalesOrderRecord.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
        record = ContractRegister.objects.select_for_update().get(pk=record_id)
        if payload.get("updatedAt") != record.updated_at.isoformat():
            raise DomainError("合同已更新，请重新读取后核对", status=409, code="CONTRACT_CONFLICT")
        if any(row.lifecycle in {"completed", "cancelled"} for row in locked.values()):
            raise DomainError("请先重新打开订单后调整关联", status=409, code="ORDER_CLOSED")
        target = locked.get(order_id)
        if order_id and (not target or not available_orders(user_id, roles).filter(pk=order_id).exists()):
            raise DomainError("订单不存在或没有访问权限", status=404, code="ORDER_NOT_FOUND")
        if target:
            if record.order_id and record.order_id != target.pk:
                raise DomainError("请先解除原订单关联", status=409, code="CONTRACT_ALREADY_BOUND")
            if record.crm_opportunity_id and record.crm_opportunity_id != target.crm_opportunity_id:
                raise DomainError("合同商机与订单来源不一致", code="CONTRACT_ORDER_MISMATCH")
            record.crm_opportunity_id = target.crm_opportunity_id
            record.crm_opportunity_snapshot = target.crm_opportunity_snapshot
            target.contract_register_mode = True
            target.save(update_fields=["contract_register_mode", "updated_at"])
        record.order = target
        audit = actor(request)
        record.updated_by_id, record.updated_by_name = audit["actor_id"], audit["actor_name"]
        record.save()
        for order in locked.values():
            sync_contract_total(order)
        return JsonResponse({"ok": True, "item": serialize(record, user_id, roles)})
