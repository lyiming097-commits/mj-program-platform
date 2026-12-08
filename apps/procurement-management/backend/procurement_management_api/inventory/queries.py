from decimal import Decimal
from django.db.models import Sum
from ..shared.serializers import record
from ..purchases.models import PurchaseOrderLine
from ..production.models import ProductionLine
from .models import InventorySnapshot, InventoryReservation, InventoryTransferRequest, WarehouseInventoryFact
from .warehouse_thresholds import warehouse_threshold


def current_stock(item_id, ledger_id=None):
    return WarehouseInventoryFact.objects.filter(item_id=item_id, is_current=True)


def available(snapshot):
    # qualified_on_hand already excludes pending inspection.
    if isinstance(snapshot, WarehouseInventoryFact) and (not snapshot.allocatable or not snapshot.is_current):
        return Decimal(0)
    if snapshot.available_quantity is not None:
        return Decimal(snapshot.available_quantity)
    return max(Decimal(0), snapshot.qualified_on_hand - snapshot.reserved_quantity - snapshot.business_reserved_quantity)


def planned(snapshot, *, exclude_disposition=None):
    if isinstance(snapshot, WarehouseInventoryFact):
        from .warehouse_plans import planned as global_planned
        return global_planned(snapshot, exclude_disposition=exclude_disposition)
    # Match stable warehouse identity, not just historical snapshot UUID.
    keys = {
        "item_id": snapshot.item_id,
        "ledger_id": snapshot.ledger_id,
        "source_app": snapshot.source_app,
        "warehouse_external_id": snapshot.warehouse_external_id,
    }
    snapshots = InventorySnapshot.objects.filter(**keys)
    reserves = InventoryReservation.objects.filter(
        inventory_snapshot__in=snapshots, status="planned"
    )
    transfers = InventoryTransferRequest.objects.filter(
        source_snapshot__in=snapshots, status="planned"
    )
    if exclude_disposition:
        reserves = reserves.exclude(disposition=exclude_disposition)
        transfers = transfers.exclude(disposition=exclude_disposition)
    return (reserves.aggregate(v=Sum("quantity"))["v"] or Decimal(0)) + (
        transfers.aggregate(v=Sum("quantity"))["v"] or Decimal(0)
    )


def policy_projection(policy):
    rows = list(current_stock(policy.item_id, policy.ledger_id))
    on_hand = sum((available(x) for x in rows), Decimal(0))
    # Cumulative receipts are projected per line, never summed across versions.
    from ..purchases.queries import warehouse_fact

    purchases = PurchaseOrderLine.objects.filter(
        order__ledger_id=policy.ledger_id, item=policy.item, order__status="ordered"
    )
    incoming = sum(
        (
            max(
                Decimal(0),
                x.quantity
                - (
                    warehouse_fact(x).qualified_quantity
                    if warehouse_fact(x)
                    else Decimal(0)
                ),
            )
            for x in purchases
        ),
        Decimal(0),
    )
    production = sum(
        (
            max(Decimal(0), x.quantity - x.qualified_quantity)
            for x in ProductionLine.objects.filter(
                order__ledger_id=policy.ledger_id, item=policy.item
            ).exclude(order__status__in=["draft", "cancelled", "completed"])
        ),
        Decimal(0),
    )
    local_plans = sum((planned(x) for x in rows), Decimal(0))
    free = sum((max(Decimal(0), available(x)-planned(x)) for x in rows), Decimal(0))
    from .warehouse_plans import unresolved_items
    if unresolved_items([policy.item_id]):
        free = Decimal(0)
    projected = (
        free
        + incoming
        + production
        - policy.daily_consumption * policy.replenishment_days
    )
    threshold = warehouse_threshold(policy.item)
    safety = threshold.safety_quantity if threshold else None
    target = max(safety, policy.target_quantity if policy.target_quantity is not None else safety) if safety is not None else None
    return {
        **record(policy),
        'safetyQuantity': format(safety, '.6f') if safety is not None else None,
        'safetySource': 'warehouse-management',
        'safetyAsOf': threshold.as_of.isoformat() if threshold else None,
        'effectiveTargetQuantity': str(target) if target is not None else None,
        "availableQuantity": str(free),
        "plannedQuantity": str(local_plans),
        "purchaseIncoming": str(incoming),
        "productionIncoming": str(production),
        "projectedQuantity": str(projected),
        "suggestedQuantity": str(max(Decimal(0), target - projected)) if target is not None else None,
    }
