"""Reconcile imported warehouse facts against the seeded line-level expectations."""

from decimal import Decimal
from django.core.management.base import CommandError
from ...warehouse.models import WarehouseFeedback


def verify(data):
    execution = [row for row in data["orders"] if row["case"] == "execution"]
    partial = max(execution, key=lambda row: Decimal(row["quantity"]))
    targets = []
    for row in data["orders"]:
        expected = (
            Decimal(row["quantity"])
            if row["case"] == "closeout"
            else (
                (Decimal(row["quantity"]) / 2).quantize(Decimal(".0001"))
                if row == partial
                else Decimal(0)
            )
        )
        targets.append(
            ({"order_line_id": row["lineId"], "kind": "purchase_receipt"}, expected)
        )
    for row in data["production"]:
        targets.append(
            (
                {"production_line_id": row["id"], "kind": "production_receipt"},
                Decimal(row["quantity"]) if row["case"] == "closeout" else Decimal(0),
            )
        )
    for row in data["finished"]:
        for kind in ("finished_receipt", "finished_issue"):
            targets.append(
                ({"task_product_id": row["id"], "kind": kind}, Decimal(row["quantity"]))
            )
    checked = []
    for fields, expected in targets:
        receipt = WarehouseFeedback.objects.filter(**fields, is_current=True).first()
        actual = (
            (receipt.received_quantity, receipt.qualified_quantity)
            if receipt
            else (Decimal(0), Decimal(0))
        )
        if actual != (expected, expected):
            raise CommandError(
                f"采购接收事实数量不一致：{fields}，预期 {expected}，实际 {actual}"
            )
        checked.append(
            {
                "target": fields,
                "expected": str(expected),
                "received": str(actual[0]),
                "qualified": str(actual[1]),
            }
        )
    return checked
