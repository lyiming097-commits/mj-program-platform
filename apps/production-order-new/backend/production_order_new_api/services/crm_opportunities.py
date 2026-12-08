from collections import OrderedDict
from decimal import Decimal
import os

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from ..models import CrmOpportunityControl, CrmOpportunityOrderAllocation
from . import DomainError


def _text(value):
    return str(value or "").strip()


def _quantity(value):
    try:
        return Decimal(str(value or 0))
    except (TypeError, ValueError):
        return Decimal("0")


def _number(value):
    value = _quantity(value)
    return int(value) if value == value.to_integral_value() else float(value)


def crm_opportunity_lock_enabled():
    """Keep project locking recoverable while it is temporarily disabled."""
    return str(os.getenv("PRODUCTION_ORDER_CRM_OPPORTUNITY_LOCK_ENABLED", "0")).strip().lower() in {
        "1", "true", "yes", "on",
    }


def ensure_opportunity_control(opportunity_id, *, project_snapshot=None, lock=False):
    opportunity_id = _text(opportunity_id)
    if not opportunity_id:
        raise DomainError("CRM项目编号不能为空", code="CRM_PROJECT_REQUIRED")
    snapshot = project_snapshot if isinstance(project_snapshot, dict) else {}
    defaults = {
        "opportunity_name": _text(snapshot.get("opportunityName") or snapshot.get("name")),
        "customer_name": _text(snapshot.get("customerName") or snapshot.get("customer")),
        "snapshot": snapshot,
    }
    queryset = CrmOpportunityControl.objects.select_for_update() if lock else CrmOpportunityControl.objects
    control, _created = queryset.get_or_create(opportunity_id=opportunity_id, defaults=defaults)
    changed = []
    if defaults["opportunity_name"] and control.opportunity_name != defaults["opportunity_name"]:
        control.opportunity_name = defaults["opportunity_name"]
        changed.append("opportunity_name")
    if defaults["customer_name"] and control.customer_name != defaults["customer_name"]:
        control.customer_name = defaults["customer_name"]
        changed.append("customer_name")
    if snapshot and control.snapshot != snapshot:
        control.snapshot = snapshot
        changed.append("snapshot")
    if changed:
        control.save(update_fields=[*changed, "updated_at"])
    return control


def _active_allocations(control):
    # Recycle-bin orders still consume the CRM allocation.  Only a genuine
    # business void releases it.
    return CrmOpportunityOrderAllocation.objects.select_related("order", "product").filter(
        control=control,
    ).exclude(order__stage="void")


def opportunity_control_snapshot(opportunity_id, *, project_snapshot=None):
    control = ensure_opportunity_control(opportunity_id, project_snapshot=project_snapshot)
    allocations = list(CrmOpportunityOrderAllocation.objects.select_related("order", "product").filter(control=control))
    grouped = OrderedDict()
    for allocation in allocations:
        snapshot = allocation.product_snapshot if isinstance(allocation.product_snapshot, dict) else {}
        item_id = allocation.crm_product_item_id
        row = grouped.setdefault(item_id, {
            "itemId": item_id,
            "label": _text(snapshot.get("label") or allocation.product.name),
            "unit": _text(snapshot.get("unit") or allocation.product.unit) or "件",
            "referenceQuantity": _number(snapshot.get("quantity") or 0),
            "orderedQuantity": Decimal("0"),
            "orders": [],
        })
        is_active = allocation.order.stage != "void"
        if is_active:
            row["orderedQuantity"] += allocation.quantity
        row["referenceQuantity"] = _number(snapshot.get("quantity") or row["referenceQuantity"] or 0)
        if is_active:
            row["orders"].append({
                "orderNo": allocation.order_id,
                "productNo": allocation.product_id,
                "quantity": _number(allocation.quantity),
                "stage": allocation.order.stage,
                "deleted": bool(allocation.order.deleted_at),
                "createdAt": allocation.created_at.isoformat() if allocation.created_at else "",
            })
    products = []
    for row in grouped.values():
        reference = _quantity(row["referenceQuantity"])
        ordered = row["orderedQuantity"]
        products.append({
            **row,
            "referenceQuantity": _number(reference),
            "orderedQuantity": _number(ordered),
            "remainingQuantity": _number(max(Decimal("0"), reference - ordered)),
            "overOrdered": bool(reference > 0 and ordered > reference),
        })
    # The loop above intentionally keeps Decimal arithmetic; normalize the
    # public shape without mutating the allocation history.
    for row in products:
        row["orderedQuantity"] = _number(row["orderedQuantity"])
        row["orders"] = list(row["orders"])
    lock_enabled = crm_opportunity_lock_enabled()
    return {
        "opportunityId": control.opportunity_id,
        "opportunityName": control.opportunity_name,
        "customerName": control.customer_name,
        "lockEnabled": lock_enabled,
        "lockStatus": control.lock_status if lock_enabled else CrmOpportunityControl.LOCK_OPEN,
        "lockStatusLabel": control.get_lock_status_display() if lock_enabled else "可下单",
        "lockedAt": control.locked_at.isoformat() if control.locked_at else "",
        "lockedById": control.locked_by_id,
        "lockedBy": control.locked_by,
        "lockNote": control.lock_note,
        "unlockedAt": control.unlocked_at.isoformat() if control.unlocked_at else "",
        "unlockedById": control.unlocked_by_id,
        "unlockedBy": control.unlocked_by,
        "unlockNote": control.unlock_note,
        "canCreateOrder": not lock_enabled or control.lock_status != CrmOpportunityControl.LOCKED,
        "orderCount": len({row["orderNo"] for item in products for row in item["orders"]}),
        "products": products,
    }


def opportunity_product_ordered_quantity(control, item_id):
    total = _active_allocations(control).filter(crm_product_item_id=_text(item_id)).aggregate(total=Sum("quantity"))["total"]
    return _quantity(total)


@transaction.atomic
def lock_opportunity(opportunity_id, *, note="", actor_id="", actor_name=""):
    control = ensure_opportunity_control(opportunity_id, lock=True)
    if not crm_opportunity_lock_enabled():
        return control
    if control.lock_status == CrmOpportunityControl.LOCKED:
        raise DomainError("该CRM商机已经锁单", code="CRM_OPPORTUNITY_ALREADY_LOCKED", status=409)
    now = timezone.now()
    control.lock_status = CrmOpportunityControl.LOCKED
    control.locked_at = now
    control.locked_by_id = _text(actor_id)
    control.locked_by = _text(actor_name or actor_id)
    control.lock_note = _text(note)
    control.save(update_fields=["lock_status", "locked_at", "locked_by_id", "locked_by", "lock_note", "updated_at"])
    return control


@transaction.atomic
def unlock_opportunity(opportunity_id, *, note="", actor_id="", actor_name=""):
    control = ensure_opportunity_control(opportunity_id, lock=True)
    if not crm_opportunity_lock_enabled():
        return control
    if control.lock_status == CrmOpportunityControl.LOCK_OPEN:
        return control
    now = timezone.now()
    control.lock_status = CrmOpportunityControl.LOCK_OPEN
    control.unlocked_at = now
    control.unlocked_by_id = _text(actor_id)
    control.unlocked_by = _text(actor_name or actor_id)
    control.unlock_note = _text(note)
    control.save(update_fields=["lock_status", "unlocked_at", "unlocked_by_id", "unlocked_by", "unlock_note", "updated_at"])
    return control


def validate_opportunity_can_order(control):
    if not crm_opportunity_lock_enabled():
        return
    if control.lock_status == CrmOpportunityControl.LOCKED:
        raise DomainError(
            "该CRM商机已锁单，解锁后才能创建生产订单",
            code="CRM_OPPORTUNITY_LOCKED",
            status=409,
        )


def create_order_allocations(control, order, products, *, actor_id="", actor_name=""):
    rows = []
    for product in products:
        snapshot = product.custom_requirements.get("crmSolutionProduct") if isinstance(product.custom_requirements, dict) else {}
        if not snapshot and isinstance(product.custom_requirements, dict):
            snapshot = product.custom_requirements.get("crmProjectProduct") or {}
        item_id = _text(snapshot.get("itemId"))
        if not item_id:
            continue
        rows.append(CrmOpportunityOrderAllocation(
            control=control,
            opportunity_id=control.opportunity_id,
            crm_product_item_id=item_id,
            order=order,
            product=product,
            quantity=product.quantity,
            product_snapshot=snapshot,
            created_by_id=_text(actor_id),
            created_by=_text(actor_name or actor_id),
        ))
    if rows:
        CrmOpportunityOrderAllocation.objects.bulk_create(rows)
    return rows
