"""Bind the local contract ledger to an independently authorized CRM reference."""
from django.db import transaction
from django.http import JsonResponse
from platform_auth.client import extract_request_auth_token

from ..crm_client import CrmProjectClientError, get_crm_opportunity
from ..models import ContractRegister, SalesOrderRecord
from ..services import DomainError
from ..services.order_execution import sync_contract_total
from .common import actor, api_endpoint, body, error
from .contract_register import access, available_orders, can_edit, serialize, visible_records


def verify_opportunity(request, opportunity_id):
    try:
        response = get_crm_opportunity(opportunity_id, extract_request_auth_token(request) or "", request_id=str(request.headers.get("X-Request-Id") or "")[:64])
    except CrmProjectClientError as exc:
        raise DomainError(str(exc), status=exc.status_code, code=exc.code) from exc
    item = response.get("item")
    if not isinstance(item, dict) or str(item.get("id") or item.get("opportunityId") or "") != opportunity_id:
        raise DomainError("商机不存在或当前账号无权查看", status=404, code="OPPORTUNITY_NOT_FOUND")
    return {**item, "id": opportunity_id, "name": str(item.get("name") or "")[:255], "customerName": str(item.get("customerName") or "")[:255]}


@api_endpoint(["GET"])
def opportunity_contracts(request, opportunity_id):
    user_id, roles = access(request)
    opportunity = verify_opportunity(request, opportunity_id)
    return JsonResponse({
        "ok": True, "opportunity": opportunity,
        "items": [serialize(record, user_id, roles) for record in visible_records(user_id, roles).filter(crm_opportunity_id=opportunity_id)],
        "bindingCount": ContractRegister.objects.filter(crm_opportunity_id=opportunity_id, deleted_at__isnull=True).count(),
        "canCreate": bool(roles.intersection({"sales", "handler", "manager"})),
    })


@api_endpoint(["PUT"])
def contract_opportunity_binding(request, record_id):
    user_id, roles = access(request)
    payload = body(request)
    if "opportunityId" not in payload or not isinstance(payload["opportunityId"], str) or len(payload["opportunityId"]) > 128:
        return error("请选择要绑定的商机", code="OPPORTUNITY_REQUIRED")
    opportunity_id = payload["opportunityId"].strip()
    with transaction.atomic():
        original = visible_records(user_id, roles).get(pk=record_id)
        target = available_orders(user_id, roles).filter(crm_opportunity_id=opportunity_id).first() if opportunity_id else None
        ids = {value for value in [original.order_id, target.pk if target else None] if value}
        locked_orders = {row.pk: row for row in SalesOrderRecord.objects.select_for_update().filter(pk__in=ids).order_by("pk")}
        if any(row.lifecycle in {"completed", "cancelled"} for row in locked_orders.values()):
            raise DomainError("请先重新打开订单后调整合同关联", status=409, code="ORDER_CLOSED")
        ContractRegister.objects.select_for_update().filter(pk=record_id).first()
        record = visible_records(user_id, roles).get(pk=record_id)
        if not can_edit(record, user_id, roles):
            raise DomainError("只有合同经办人或管理者可以修改绑定", status=403, code="CONTRACT_READ_ONLY")
        if payload.get("updatedAt") != record.updated_at.isoformat():
            return error("合同已被更新，请刷新后核对绑定关系", status=409, code="CONTRACT_CONFLICT")
        if opportunity_id and record.crm_opportunity_id and opportunity_id != record.crm_opportunity_id:
            return error("合同已绑定其他商机，请先解除原绑定", status=409, code="CONTRACT_ALREADY_BOUND")
        snapshot = verify_opportunity(request, opportunity_id) if opportunity_id else {}
        if opportunity_id and record.order_id and not target:
            raise DomainError("当前账号无权调整该订单的合同关联", status=403, code="ORDER_FORBIDDEN")
        if target and record.order_id and record.order_id != target.pk:
            raise DomainError("合同已关联其他订单，请先解除原关联", status=409, code="CONTRACT_ALREADY_BOUND")
        record.order = target
        record.crm_opportunity_id, record.crm_opportunity_snapshot = opportunity_id, snapshot
        audit = actor(request)
        record.updated_by_id, record.updated_by_name = audit["actor_id"], audit["actor_name"]
        record.save(update_fields=["order", "crm_opportunity_id", "crm_opportunity_snapshot", "updated_at", "updated_by_id", "updated_by_name"])
        if target:
            locked_orders[target.pk].contract_register_mode = True
            locked_orders[target.pk].save(update_fields=["contract_register_mode", "updated_at"])
        for order in locked_orders.values():
            sync_contract_total(order)
        return JsonResponse({"ok": True, "item": serialize(record, user_id, roles)})
