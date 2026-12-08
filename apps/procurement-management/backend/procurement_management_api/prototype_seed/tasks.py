from ..demands.models import DemandDocument, DemandLine
from ..tasks.models import (
    ProcurementTask, TaskSource, TaskProduct, TaskProductSource, TaskAssignment, IntakeReview,
)
from ..tasks.queries import task_signature
from ..shared.services import signature, line_total
from .common import SOURCE, day, instant, person, supply, decimal


def seed_tasks(seed):
    for row in seed.fixture["records"]["tasks"]:
        key = row["id"]
        ledger = seed.ledger(row["accountId"])
        original_date = day(row.get("date"))
        due = day(row.get("due"))
        kind = "stock" if row["sourceType"] == "备库需求" else "purchase" if row.get("sourcingOnly") else row["source"]["type"]
        received = instant(row.get("receivedAt"))
        if row.get("receivedAt") and received is None:
            received = seed.as_of
        task = seed.create(
            ProcurementTask, key, ledger=ledger, number=key, title=row["name"],
            status="completed" if row["stage"] == "completed" else "received" if received else "pending_review",
            handler_user_id=person(row.get("owner")),
            required_delivery_date=due, confirmed_delivery_date=day(row.get("confirmedDate")),
            note=row.get("note") or "", received_at=received,
            received_by_user_id=person(row.get("buyer")) if received else "",
        )
        document = seed.create(
            DemandDocument, key, ledger=ledger, number=row["source"].get("number") or key,
            kind=kind, title=row["name"], status="submitted", source_app=SOURCE,
            external_document_id=key, external_revision=1,
            source_snapshot={"source": SOURCE, "prototype": row,
                "mapping": {"documentDateFallback": original_date is None,
                    "requestedDueDateFallback": due is None,
                    "receivedAtFallback": bool(row.get("receivedAt")) and instant(row.get("receivedAt")) is None}},
            document_date=original_date or seed.reference, requested_due_date=due or seed.reference,
            department_id=person(row.get("department")), department_name=row.get("department") or "",
            requester_user_id=person(row.get("requester")), requester_name=row.get("requester") or "",
            sales_user_id=person(row["source"].get("sales")), business_user_id=person(row["source"].get("maker")),
            handler_user_id=person(row.get("owner")), customer_name=row.get("customer") or "",
            demand_type=row.get("demandType") or "", material_type=row.get("type") or "",
            intended_supplier=row.get("supplier") or "", requested_buyer_user_id=person(row.get("buyer")),
            detail_mode=row.get("detailMode") or "table", detail_remark=row.get("note") or "", note=row.get("note") or "",
        )
        seed.create(TaskSource, key, ledger=ledger, task=task, document=document, source_signature=signature(row["source"]))
        for no, product in enumerate(row["products"], 1):
            line_key = f"{key}:{product['id']}"
            fields = seed.line_fields(product)
            item = fields["item"]
            custom = product.get("customDetails") or {}
            price = decimal(product.get("price"))
            line = seed.create(
                DemandLine, line_key, ledger=ledger, document=document, line_no=no, **fields,
                is_custom=product.get("custom", False), custom_requirements=custom,
                unit_price=price, line_amount=line_total(fields["quantity"], price),
                requested_due_date=day(product.get("due")), supply=supply(product.get("category")),
                item_category=item.kind if item else "finished", note=product.get("requirement") or "",
            )
            task_product = seed.create(
                TaskProduct, line_key, ledger=ledger, task=task, line_no=no, **fields,
                series=item.series if item else None, supply=supply(product.get("category")),
                is_custom=product.get("custom", False), custom_requirements=custom,
                required_date=day(product.get("due")), note=product.get("requirement") or "",
            )
            seed.create(TaskProductSource, line_key, ledger=ledger, task=task,
                task_product=task_product, document=document, demand_line=line, quantity=fields["quantity"])
            buyer = product.get("purchaser") or row.get("buyer")
            if buyer:
                seed.create(TaskAssignment, line_key, ledger=ledger, task=task,
                    task_product=task_product, purchaser_user_id=person(buyer), purchaser_name=buyer,
                    received_at=received, received_by_user_id=task.received_by_user_id,
                    confirmed_delivery_date=task.confirmed_delivery_date, received_note=task.received_note)
        review = row["review"]
        seed.create(IntakeReview, key, ledger=ledger, task=task, round_no=1,
            status=review["status"], source_signature=task_signature(task),
            submitted_by_user_id=person(row.get("requester")), reviewer_user_id=person(review.get("by")),
            reviewed_at=instant(review.get("at")), reason=review.get("note") or "")
