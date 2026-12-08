"""Order identity, contract totals and independent execution state."""
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from ..models import ContractRegister, SalesInvoiceAllocation, SalesPaymentAllocation
from . import DomainError

SIGNED = {"signed", "executing", "completed"}
REVENUE_TYPES = {"sales", "service"}
LIFECYCLE_LABELS = {"preorder": "预订单", "confirmed": "正式订单", "completed": "已结单", "cancelled": "已取消"}
PRODUCTION_LABELS = {"pending": "未开始", "preparing": "准备中", "producing": "生产中", "completed": "已完成", "not_required": "无需生产"}


def effective_contracts(order):
    return ContractRegister.objects.filter(order=order, deleted_at__isnull=True, status__in=SIGNED, contract_type__in=REVENUE_TYPES)


def contract_total(order):
    total = Decimal("0")
    for contract in effective_contracts(order):
        if contract.order_effect == "base":
            total += contract.amount
        elif contract.order_effect == "adjustment":
            total += contract.adjustment_amount
    return total


def sync_contract_total(order):
    """Caller holds the order lock; contract writes and allocations serialize here."""
    if not order.contract_register_mode:
        return
    contracts = effective_contracts(order)
    parties = set(contracts.exclude(order_effect="reference").values_list("party_a", "party_b"))
    if len(parties) > 1:
        raise DomainError("同一订单的有效合同须使用相同签约双方，请核对合同归属", code="CONTRACT_PARTIES_CONFLICT")
    if order.lifecycle == "confirmed" and not contracts.filter(order_effect="base").exists():
        raise DomainError("正式订单须保留已签署的销售或服务主合同", status=409, code="ORDER_BASE_CONTRACT_REQUIRED")
    total = contract_total(order)
    invoiced = SalesInvoiceAllocation.objects.filter(order=order).exclude(invoice__status="已作废").aggregate(value=Sum("amount"))["value"] or Decimal("0")
    received = SalesPaymentAllocation.objects.filter(order=order, payment__status="已收款").aggregate(value=Sum("amount"))["value"] or Decimal("0")
    if total < max(Decimal("0"), invoiced, received):
        raise DomainError("变更后的合同金额不能低于已申请/已开票金额或已收款金额，请先处理相关业务记录", status=409, code="CONTRACT_AMOUNT_IN_USE")
    order.contract_amount = total
    order.save(update_fields=["contract_amount", "updated_at"])


def execution_history(order, request, action, before, after):
    from ..api.common import actor
    audit = actor(request)
    order.execution_history = [*(order.execution_history or []), {
        "action": action, "before": before, "after": after,
        "actorId": audit["actor_id"], "actorName": audit["actor_name"],
        "effectiveUserId": str(getattr(request, "auth_user_id", "") or ""),
        "createdAt": timezone.now().isoformat(),
    }]
    order.updated_by_id, order.updated_by_name = audit["actor_id"], audit["actor_name"]


def order_stage(order):
    return {"preorder": "preorder", "confirmed": "formal_order", "completed": "completed", "cancelled": "cancelled"}[order.lifecycle]


def order_link(order):
    return {
        "id": str(order.pk), "publicId": str(order.pk), "orderNumber": order.business_no,
        "name": order.project_name, "lifecycle": order.lifecycle,
        "lifecycleLabel": LIFECYCLE_LABELS[order.lifecycle],
        "productionStatus": order.production_status, "productionLabel": PRODUCTION_LABELS[order.production_status],
        "updatedAt": order.updated_at.isoformat(),
    }
