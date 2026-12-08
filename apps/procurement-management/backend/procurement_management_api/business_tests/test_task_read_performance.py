"""List projections must not issue another set of queries for every task/product."""
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures


class TaskReadPerformanceTests(WorkshopFixtures, ProcurementTests):
    def add_task(self):
        line = {"itemId": str(self.item.pk), "itemName": self.item.name,
                "unit": "件", "quantity": "2"}
        return self.demand(lines=[line, line, line])["taskIds"][0]

    def read_page(self):
        with CaptureQueriesContext(connection) as captured:
            result = self.api("get", "tasks?pageSize=100")
        return result, len(captured)

    def test_page_query_count_does_not_grow_per_task_or_product(self):
        self.add_task()
        _, single_count = self.read_page()
        for _ in range(5):
            self.add_task()
        page, page_count = self.read_page()
        self.assertEqual(len(page["items"]), 6)
        self.assertLessEqual(page_count, single_count + 12)
        self.assertLessEqual(page_count, 65)

    def test_list_matches_fresh_details_and_keeps_role_and_ledger_scope(self):
        task = self.approved_task()
        self.add_task()
        for user in ["manager", "finance", "buyer", "sales"]:
            with self.subTest(user=user):
                page = self.api("get", "tasks?pageSize=100", user=user)
                for row in page["items"]:
                    detail = self.api("get", f"tasks/{row['id']}", user=user)["item"]
                    self.assertEqual(row, detail)
        self.assertEqual(self.api("get", f"tasks?ledgerId={self.other.pk}")["items"], [])
        # Reading a list must never leave approval/receipt signatures stale.
        current = self.task(task["id"])
        received = self.api("post", f"tasks/{task['id']}/receive", {
            "expectedVersion": current["version"], "sourceSignature": current["sourceSignature"],
            "confirmedDeliveryDate": self.due,
        }, user="buyer")["item"]
        listed = next(row for row in self.read_page()[0]["items"] if row["id"] == task["id"])
        self.assertEqual(listed, received)

    def test_batch_projection_preserves_bom_workshop_receipts_inspections_and_attachments(self):
        from uuid import uuid4
        from django.utils import timezone
        from ..attachments.models import Attachment, AttachmentLink
        from ..assembly.models import AssemblyTarget
        from ..bom.models import BomRun, BomRunLine, MaterialDisposition
        from ..purchases.models import PurchaseOrderLine
        from ..tasks.models import ProcurementTask, TaskNodeRecord
        from ..warehouse.models import WarehouseFeedback

        self.setup_workshops()
        workshop, product = self.issue(["sheet", "wood"])
        self.plan(workshop)
        self.finish(workshop)
        self.task_command(workshop, "handoffs", decision="accept", recipientUserId="production")
        task = self.task(product.task_id)
        run = product.bom_runs.get()
        line = BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=2,
            item=self.item, item_name=self.item.name, unit="件", quantity=10,
            source_type="buy", suggested_action="purchase", created_by_user_id="manager")
        disposition = MaterialDisposition.objects.create(ledger=self.ledger, source_key=str(uuid4()),
            bom_run_line=line, action="purchase", quantity=10, created_by_user_id="manager")
        purchase = self.purchase()
        purchase_line = PurchaseOrderLine.objects.get(pk=purchase["lines"][0]["id"])
        purchase_line.disposition = disposition
        purchase_line.save(update_fields=["disposition"])
        AssemblyTarget.objects.create(ledger=self.ledger, task_product=product, name="装配目标",
            unit="件", required_quantity=10, completed_before_first_issue=2, created_by_user_id="manager")
        for revision, current, quantity in [(1, False, 2), (2, True, 4)]:
            for target in [dict(order_line=purchase_line), dict(task_product=product, kind="finished_receipt"),
                           dict(task_id=task["id"], kind="finished_issue")]:
                WarehouseFeedback.objects.create(ledger=self.ledger, source_app="warehouse-management",
                    external_id=str(uuid4()), source_revision=revision, received_quantity=quantity,
                    inspected_quantity=quantity, qualified_quantity=quantity, status="partial", as_of=timezone.now(),
                    is_current=current, created_by_user_id="manager", **target)
        TaskNodeRecord.objects.create(ledger=self.ledger, task_id=task["id"], node_id="assembly",
            kind="assembly-inspection", result_object={"productId": str(product.pk), "decision": "pass"},
            created_by_user_id="manager")
        attachment = Attachment.objects.create(ledger=self.ledger, filename="source.pdf", size=12,
            sha256="a" * 64, storage_key=str(uuid4()), content_type="application/pdf", created_by_user_id="manager")
        AttachmentLink.objects.create(ledger=self.ledger, attachment=attachment, object_type="demand",
            object_id=task["sources"][0]["id"], created_by_user_id="manager")
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())

        for user in ["manager", "finance"]:
            page = self.api("get", "tasks?pageSize=100", user=user)["items"]
            self.assertEqual(page, [self.api("get", f"tasks/{task['id']}", user=user)["item"]])
            projected = page[0]["products"][0]
            self.assertEqual(len(projected["warehouseFacts"]), 1)
            self.assertEqual(len(projected["workshopFacts"]["tasks"]), 2)
            self.assertEqual(len(projected["assemblyInspections"]), 1)
            self.assertEqual(len(page[0]["sources"][0]["attachments"]), 1)
        self.assertLessEqual(self.read_page()[1], 65)
        # A newer unconfirmed BOM must not accidentally reuse an older confirmed run.
        BomRun.objects.create(ledger=self.ledger, task_product=product, run_no=2,
            source_signature="new", product_quantity=10, created_by_user_id="manager")
        listed = self.read_page()[0]["items"][0]
        self.assertEqual(listed, self.task(task["id"]))
        self.assertEqual(listed["products"][0]["workshopFacts"]["ratios"]["purchase"], "0")
