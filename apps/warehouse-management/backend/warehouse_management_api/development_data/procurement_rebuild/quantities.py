"""Read-only line-level reconciliation against actual warehouse ledger entries."""

from decimal import Decimal
from django.db.models import Q, Sum
from ...inventory.models import InventoryBalance, InventoryLedgerEntry
from ...operations.models import InboundOrderLine, OutboundOrderLine


def expected_purchases(data):
    execution = [row for row in data["orders"] if row["case"] == "execution"]
    partial = (
        max(execution, key=lambda row: Decimal(row["quantity"])) if execution else None
    )
    return {
        row["lineId"]: (
            Decimal(row["quantity"])
            if row["case"] == "closeout"
            else (
                (Decimal(row["quantity"]) / 2).quantize(Decimal(".0001"))
                if row == partial
                else Decimal(0)
            )
        )
        for row in data["orders"]
    }


def reconcile(data):
    errors, rows = [], []
    expected = expected_purchases(data)
    expected.update(
        {
            row["id"]: Decimal(row["quantity"])
            for row in data["production"]
            if row["case"] == "closeout"
        }
    )
    expected.update({row["id"]: Decimal(row["quantity"]) for row in data["finished"]})
    for source_id, quantity in expected.items():
        actual = InboundOrderLine.objects.filter(
            Q(purchase_order_line__source_line_id=source_id)
            | Q(production_output_line__source_line_id=source_id),
            inbound_order__stock_posted=True,
        ).aggregate(value=Sum("actual_quantity"))["value"] or Decimal(0)
        if actual != quantity:
            errors.append(f"入库 {source_id}: 预期 {quantity}，实际 {actual}")
        rows.append(
            {
                "sourceLineId": source_id,
                "expected": str(quantity),
                "posted": str(actual),
            }
        )
    for row in data["finished"]:
        quantity = OutboundOrderLine.objects.filter(
            sales_request_line__source_line_id=row["id"],
            outbound_order__stock_posted=True,
        ).aggregate(value=Sum("quantity"))["value"] or Decimal(0)
        if quantity != Decimal(row["quantity"]):
            errors.append(
                f"销售出库 {row['id']}: 预期 {row['quantity']}，实际 {quantity}"
            )
    # No opening balances: every current balance must equal the sum of posted movements.
    balances = InventoryBalance.objects.values(
        "material_id", "warehouse_id", "location_id", "lot_id"
    ).annotate(total=Sum("on_hand_quantity"))
    for balance in balances:
        dimensions = {key: value for key, value in balance.items() if key != "total"}
        total = InventoryLedgerEntry.objects.filter(**dimensions).aggregate(
            value=Sum("quantity_delta")
        )["value"] or Decimal(0)
        if total != balance["total"]:
            errors.append(f"库存余额与流水不一致：{dimensions}")
    return errors, rows
