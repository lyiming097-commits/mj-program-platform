from ..purchases.models import PurchaseOrder, PurchaseOrderLine, ArrivalFollowup, ReturnRequest
from ..warehouse.models import WarehouseFeedback
from ..shared.services import line_total
from .common import SOURCE, day, instant, person, decimal


def seed_purchases(seed):
    for row in seed.fixture["records"]["purchases"]:
        key = row["number"]
        ledger = seed.ledger(row["accountId"])
        profile = seed.profile(ledger, row.get("supplier"))
        order = seed.create(PurchaseOrder, key, ledger=ledger, number=key,
            purpose={"任务采购": "task", "滚动备库": "stock", "独立采购": "independent"}[row["purpose"]],
            status=row["status"], supplier_profile=profile, buyer_user_id=person(row.get("buyer")),
            required_date=day(row.get("due")),
            header={"source": SOURCE, "prototype": row,
                "supplierSnapshot": {"name": row.get("supplier") or ""}}, note=row.get("note") or "")
        # Sample plan task IDs do not correspond to real execution tasks in V2.3.
        # Preserve those labels in the source snapshot; never fabricate allocations.
        fields = seed.line_fields(row)
        line = seed.create(PurchaseOrderLine, key, ledger=ledger, order=order, line_no=1,
            **fields, unit_price=decimal(row.get("price")),
            line_amount=line_total(fields["quantity"], decimal(row.get("price"))), required_date=day(row.get("due")))
        seed.create(ArrivalFollowup, key, ledger=ledger, order=order, order_line=line,
            expected_arrival_date=day(row.get("expectedDate")), delay_reason=row.get("delayReason") or "", note=row.get("note") or "")
        fact = seed.create(WarehouseFeedback, key, ledger=ledger, order_line=line,
            source_app=SOURCE, external_id=key, source_revision=1,
            received_quantity=decimal(row["received"]),
            inspected_quantity=decimal(row["received"]) - decimal(row["pendingInspection"]),
            qualified_quantity=decimal(row["stored"]), abnormal_quantity=decimal(row["abnormalQty"]),
            status=row["inspection"], as_of=instant(row.get("actualDate")) or seed.as_of,
            source_snapshot={"source": SOURCE, "prototype": row})
        for entry in row["returns"]:
            logistics = entry.get("logistics") or {}
            seed.create(ReturnRequest, entry["id"], ledger=ledger, number=entry["id"],
                order=order, order_line=line, warehouse_feedback=fact,
                quantity=decimal(entry["quantity"]), reason=entry["reason"],
                issue_description=entry.get("note") or "", source_snapshot={"source": SOURCE, "prototype": entry},
                status={"pending": "requested", "completed": "closed"}.get(entry["status"], entry["status"]),
                transport=logistics.get("transportMode") or "")
