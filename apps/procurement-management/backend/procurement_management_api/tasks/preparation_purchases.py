"""Commercial fields are applied once per order, preserving every other line."""
from collections import defaultdict
from ..shared.errors import require
from ..purchases.models import PurchaseOrderLine
from ..purchases.draft_services import save_purchase


def creation_groups(data, items):
    if data.get("purchaseOrderMode", "separate") != "by_supplier":
        return None
    groups, counts = {}, defaultdict(int)
    for row in items:
        if row["action"] not in {"purchase"}:
            continue
        key = f"group:{row['action']}:{row['supplierProfileId']}"
        counts[key] += 1
        require(counts[key] <= 500, "按供应商合单每张最多 500 条明细")
        groups[str(row["runLineId"])] = {"key": key}
    return groups


def save_commercial(ctx, task, items, note):
    grouped = defaultdict(list)
    for row in items:
        if row["action"] in {"purchase"}:
            query = PurchaseOrderLine.objects.select_related("order").exclude(order__status='cancelled')
            line = (query.get(pk=row['_purchaseLineId']) if row.get('_purchaseLineId') else query.get(
                disposition__bom_run_line_id=row["runLineId"], disposition__action=row["action"]))
            grouped[line.order].append((line, row))
    for order, selected in grouped.items():
        require(not order.merge_sources.exists(), "已合并的采购单请通过合同窗口维护", code="MERGED_EXECUTION_LOCKED", status=409)
        commercial = {str(line.pk): row for line, row in selected}
        suppliers = {row["supplierProfileId"] for _, row in selected}
        require(len(suppliers) == 1, "同一采购单不能设置多个供应商")
        lines = []
        for line in order.lines.order_by("line_no"):
            row = commercial.get(str(line.pk))
            lines.append({"id": line.pk, "itemId": line.item_id, "itemCode": line.item_code,
                "itemName": line.item_name, "model": line.model, "brand": line.brand, "unit": line.unit,
                "quantity": line.quantity, "extraStockQuantity": line.extra_stock_quantity,
                "unitPrice": row["unitPrice"] if row else line.unit_price,
                "requestedDueDate": row["requiredDate"] if row else line.required_date,
                "note": row.get("note", note) if row else line.note})
        dates = [row["requestedDueDate"] for row in lines if row["requestedDueDate"]]
        save_purchase(ctx, {"expectedVersion": order.row_version, "ledgerId": task.ledger_id,
            "kind": order.kind, "purpose": order.purpose, "buyerUserId": order.buyer_user_id,
            "approverUserId": order.approver_user_id, "supplierProfileId": next(iter(suppliers)),
            "requiredDate": min(dates) if dates else None, "header": order.header, "note": note, "lines": lines}, order.pk)
