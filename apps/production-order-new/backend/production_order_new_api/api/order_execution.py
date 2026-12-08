from decimal import Decimal

from django.db import transaction
from django.http import JsonResponse

from ..models import ContractRegister, SalesOrderRecord
from ..services import DomainError
from ..services.order_execution import (
    LIFECYCLE_LABELS, PRODUCTION_LABELS, effective_contracts, execution_history,
    order_link, order_stage, sync_contract_total,
)
from .common import api_endpoint, body
from .contract_register import access, available_orders, serialize as serialize_contract, visible_records


def summary(order, request, user_id, roles):
    from .sales_records import _shipment_contract_summary
    business = _shipment_contract_summary(order, request)
    contracts = visible_records(user_id, roles).filter(order=order)
    return {
        **order_link(order), "contractRegisterMode": order.contract_register_mode,
        "opportunityId": order.crm_opportunity_id, "opportunityName": order.crm_opportunity_snapshot.get("name", ""),
        "contracts": [serialize_contract(record, user_id, roles) for record in contracts],
        "contractCount": ContractRegister.objects.filter(order=order, deleted_at__isnull=True).count(),
        "canManage": bool(roles.intersection({"sales", "handler", "manager"})),
        "business": {key: business.get(key, 0) for key in (
            "contractAmount", "totalProductQuantity", "shippedProductQuantity", "shipmentCount",
            "invoiceCompletedAmount", "invoicePendingAmount", "paymentCompletedAmount", "expenseCompletedAmount",
        )},
        "history": list(reversed(order.execution_history or []))[:100],
        "completionBlockers": completion_blockers(order, business),
    }


def completion_blockers(order, business):
    blockers = []
    if business.get("requiresShipmentReconciliation"):
        blockers.append("历史发货尚未完成对账")
    if any(float(row.get("remainingQuantity") or 0) > 0 for row in business.get("shipmentProducts", [])):
        blockers.append("存在未发货产品")
    if order.production_status not in {"completed", "not_required"}:
        blockers.append("生产尚未完成")
    if float(business.get("totalProductQuantity") or 0) <= 0:
        blockers.append("请补齐产品及交付数量")
    elif float(business.get("shippedProductQuantity") or 0) < float(business["totalProductQuantity"]):
        blockers.append("存在未发货产品")
    amount = Decimal(str(business.get("contractAmount") or 0))
    if amount <= 0:
        blockers.append("请确认有效订单金额")
    if Decimal(str(business.get("invoiceCompletedAmount") or 0)) < amount or Decimal(str(business.get("invoicePendingAmount") or 0)) > 0:
        blockers.append("开票尚未结清")
    if Decimal(str(business.get("paymentCompletedAmount") or 0)) < amount:
        blockers.append("收款尚未结清")
    return list(dict.fromkeys(blockers))


def change_execution(order, request, action, payload):
    from .sales_records import _shipment_contract_summary
    before = {"lifecycle": order.lifecycle, "productionStatus": order.production_status}
    if action == "confirm":
        if order.lifecycle != "preorder":
            raise DomainError("只有预订单可以确认为正式订单", code="ORDER_STATE_CONFLICT", status=409)
        if not effective_contracts(order).filter(order_effect="base").exists():
            raise DomainError("请先关联已签署的销售或服务主合同", code="WORKFLOW_SIGNED_CONTRACT_REQUIRED")
        parties = set(effective_contracts(order).exclude(order_effect="reference").values_list("party_a", "party_b"))
        if len(parties) > 1:
            raise DomainError("同一订单的有效合同须使用相同签约双方，请先核对合同归属", code="CONTRACT_PARTIES_CONFLICT")
        order.contract_register_mode = True
        sync_contract_total(order)
        order.lifecycle = "confirmed"
    elif action == "production":
        value = payload.get("productionStatus")
        if value not in PRODUCTION_LABELS:
            raise DomainError("请选择有效生产状态", code="INVALID_PRODUCTION_STATUS")
        if order.lifecycle in {"completed", "cancelled"}:
            raise DomainError("请先重新打开订单", status=409, code="ORDER_CLOSED")
        order.production_status = value
    elif action == "complete":
        if order.lifecycle != "confirmed":
            raise DomainError("只有正式订单可以结单", code="ORDER_NOT_CONFIRMED")
        blockers = completion_blockers(order, _shipment_contract_summary(order, request))
        if blockers:
            raise DomainError("；".join(blockers), status=409, code="ORDER_NOT_COMPLETE")
        order.lifecycle = "completed"
    elif action == "cancel":
        business = _shipment_contract_summary(order, request)
        if order.lifecycle != "preorder" or any(float(business.get(key) or 0) > 0 for key in ("shipmentCount", "invoiceCompletedAmount", "invoicePendingAmount", "paymentCompletedAmount", "expenseCompletedAmount")):
            raise DomainError("仅无发货、票款及费用记录的预订单可以取消；已有业务须先处理相关记录", status=409, code="ORDER_HAS_BUSINESS")
        if not str(payload.get("reason") or "").strip():
            raise DomainError("请填写取消原因", code="REASON_REQUIRED")
        order.lifecycle = "cancelled"
    elif action == "reopen":
        if order.lifecycle not in {"completed", "cancelled"}:
            raise DomainError("订单当前未关闭", code="ORDER_STATE_CONFLICT", status=409)
        if not str(payload.get("reason") or "").strip():
            raise DomainError("请填写重新打开的原因", code="REASON_REQUIRED")
        order.lifecycle = "confirmed" if order.lifecycle == "completed" else "preorder"
    else:
        raise DomainError("未知订单操作", code="INVALID_ORDER_ACTION")
    execution_history(order, request, action, before, {"lifecycle": order.lifecycle, "productionStatus": order.production_status, "reason": str(payload.get("reason") or "")[:1000]})
    if action == "cancel" and order.procurement_releases.exists():
        from ..procurement_bridge.protocol import BridgeError
        from ..procurement_bridge.releases import publish
        from ..services.order_stage_access import can_enter_order
        from uuid import uuid4
        if not can_enter_order(request, order):
            raise DomainError("已有采购发布的订单须由负责商务取消", code="ORDER_FORBIDDEN", status=403)
        order._procurement_cancellation = True
        order.save()
        try:
            publish(request, order.pk, {"operationId": str(uuid4()), "expectedUpdatedAt": order.updated_at.isoformat(),
                "action": "cancel", "reason": str(payload.get("reason") or "")})
        except BridgeError as exc:
            raise DomainError(str(exc), code=exc.code, status=exc.status) from exc
    else:
        order.save()
    if hasattr(order, "opportunity_workflow"):
        from ..services.opportunity_workflow import record_stage
        from .common import actor
        # Keep only commercial state here. Production/finance are independent.
        stage = "formal_order" if order.lifecycle in {"confirmed", "completed"} else "preorder"
        record_stage(order.opportunity_workflow, stage, actor(request), str(request.auth_user_id))


@api_endpoint(["GET", "PUT"])
def order_execution(request, order_id):
    user_id, roles = access(request)
    # Match existing order object visibility; no permission is gained via CRM visibility.
    order = available_orders(user_id, roles).filter(pk=order_id).first()
    if not order:
        raise DomainError("订单不存在或没有访问权限", status=404, code="ORDER_NOT_FOUND")
    if request.method == "GET":
        return JsonResponse({"ok": True, "item": summary(order, request, user_id, roles)})
    if not roles.intersection({"sales", "handler", "manager"}):
        raise DomainError("当前身份仅可查看订单", status=403, code="ORDER_READ_ONLY")
    payload = body(request)
    with transaction.atomic():
        # The opportunity row is always locked before its order by conversion.
        from ..models import OpportunityWorkflow
        list(OpportunityWorkflow.objects.select_for_update().filter(order=order))
        order = SalesOrderRecord.objects.select_for_update().get(pk=order.pk)
        if payload.get("updatedAt") != order.updated_at.isoformat():
            raise DomainError("订单已更新，请刷新后核对；当前输入仍保留", status=409, code="ORDER_CONFLICT")
        change_execution(order, request, payload.get("action"), payload)
        return JsonResponse({"ok": True, "item": summary(order, request, user_id, roles)})
