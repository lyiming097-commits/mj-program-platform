"""Homepage reads must batch relations while preserving complete detail payloads."""
from uuid import uuid4

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from ..attachments.models import Attachment, AttachmentLink
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..purchases.models import ArrivalFollowup, PurchaseOrder, PurchaseOrderLine
from ..warehouse.models import WarehouseFeedback
from .base import ProcurementTests


class HomeReadPerformanceTests(ProcurementTests):
    def read_page(self, path, **options):
        with CaptureQueriesContext(connection) as captured:
            page = self.api("get", f"{path}?pageSize=100", **options)
        return page, len(captured)

    def assert_bounded(self, path, create, budget):
        create()
        _, single_count = self.read_page(path)
        for _ in range(5):
            create()
        page, count = self.read_page(path)
        self.assertEqual(len(page["items"]), 6)
        self.assertLessEqual(count, single_count + 5)
        self.assertLessEqual(count, budget)
        for row in page["items"]:
            self.assertEqual(row, self.api("get", f"{path}/{row['id']}")["item"])
        self.assertEqual(self.api("get", f"{path}?ledgerId={self.other.pk}")["items"], [])

    def test_purchase_page_batches_orders_and_lines(self):
        def create():
            line = self.purchase_payload()["lines"][0]
            return self.api("post", "purchases", self.purchase_payload(lines=[line] * 3),
                            user="buyer", status=201)
        self.assert_bounded("purchases", create, 30)

    def test_demand_page_batches_lines_links_and_original_files(self):
        def create():
            doc = self.demand()
            attachment = Attachment.objects.create(ledger=self.ledger, filename="original.pdf",
                content_type="application/pdf", size=10, sha256="a" * 64,
                storage_key=str(uuid4()), created_by_user_id="manager")
            AttachmentLink.objects.create(ledger=self.ledger, attachment=attachment,
                object_type="demand", object_id=doc["id"], created_by_user_id="manager")
        self.assert_bounded("demands", create, 10)
        self.assertEqual(self.read_page("demands")[0]["items"][0]["attachments"][0]["filename"], "original.pdf")

    def add_run(self):
        task = self.demand()["taskIds"][0]
        product = self.task(task)["products"][0]
        run = BomRun.objects.create(ledger=self.ledger, task_product_id=product["id"], run_no=1,
            product_quantity=10, source_signature=str(uuid4()), created_by_user_id="manager")
        for number in range(1, 4):
            BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=number,
                item=self.item, item_name=self.item.name, unit="件", quantity=10,
                source_type="buy", suggested_action="purchase", created_by_user_id="manager")
        return run

    def test_bom_page_batches_products_lines_and_drafts(self):
        self.assert_bounded("bom-runs", self.add_run, 15)

    def test_bom_history_keeps_product_wide_dispositions_and_deduplicated_drafts(self):
        run = self.add_run()
        BomRun.objects.create(ledger=self.ledger, task_product=run.task_product, run_no=2,
            product_quantity=10, source_signature="later", created_by_user_id="manager")
        order = self.purchase()
        for number, line in enumerate(run.lines.all()):
            disposition = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=line,
                source_key=str(uuid4()), action="purchase", quantity=10, created_by_user_id="manager")
            if number == 0:
                PurchaseOrderLine.objects.filter(pk=order["lines"][0]["id"]).update(disposition=disposition)
        for row in self.read_page("bom-runs")[0]["items"]:
            self.assertEqual(row, self.api("get", f"bom-runs/{row['id']}")["item"])
            self.assertEqual(len(row["dispositions"]), 3)
            self.assertEqual([draft["id"] for draft in row["purchaseDrafts"]], [order["id"]])

    def test_bom_workbench_projection_omits_only_unused_source_snapshots(self):
        run = self.add_run()
        run.bom_source_snapshot = {"treeRows": [{"materialName": "完整原始 BOM"}]}
        run.save(update_fields=["bom_source_snapshot"])
        run.lines.update(source_snapshot={"workshopProcess": ["开料", "雕铣"], "rawMaterial": "原始档案"})
        full = self.api("get", f"bom-runs/{run.pk}")["item"]
        compact = self.api("get", "bom-runs?projection=workbench")["items"][0]
        self.assertNotIn("bomSourceSnapshot", compact)
        self.assertTrue(all("sourceSnapshot" not in line for line in compact["lines"]))
        expected = {key: value for key, value in full.items() if key != "bomSourceSnapshot"}
        expected["lines"] = [{key: value for key, value in line.items() if key != "sourceSnapshot"}
                             for line in full["lines"]]
        self.assertEqual(compact, expected)
        self.assertEqual(compact["lines"][0]["workshopProcess"], [])
        self.assertEqual(self.api("get", f"bom-runs/{run.pk}")["item"], full)

    def test_purchase_page_keeps_latest_feedback_and_available_return_quantity(self):
        order = self.purchase()
        line = PurchaseOrderLine.objects.get(pk=order["lines"][0]["id"])
        for revision, current, received in [(1, False, 2), (2, True, 8)]:
            WarehouseFeedback.objects.create(ledger=self.ledger, source_app="warehouse-management",
                external_id=str(uuid4()), order_line=line, source_revision=revision,
                received_quantity=received, abnormal_quantity=min(received, 3), inspected_quantity=received,
                qualified_quantity=0, is_current=current, as_of=timezone.now(),
                created_by_user_id="manager")
        row = self.read_page("purchases")[0]["items"][0]
        self.assertEqual(row, self.api("get", f"purchases/{order['id']}")["item"])
        self.assertEqual(row["lines"][0]["warehouse"]["sourceRevision"], 2)
        self.assertEqual(row["lines"][0]["returnAvailable"], "3.000000")

    def test_purchase_page_preserves_merge_history_and_authorized_visibility(self):
        orders = [self.generated(), self.purchase()]
        payload = {"ledgerId": str(self.ledger.pk), "sources": [
            {"id": row["id"], "expectedVersion": row["version"]} for row in orders], "groups": []}
        preview = self.api("post", "purchases/merge-preview", payload, user="buyer")["item"]
        self.api("post", "purchases/merge", {**payload, "sourceSignature": preview["sourceSignature"],
            "operationId": str(uuid4())}, user="buyer")
        for user in ["manager", "buyer", "sales", "finance"]:
            for row in self.read_page("purchases", user=user)[0]["items"]:
                self.assertEqual(row, self.api("get", f"purchases/{row['id']}", user=user)["item"])
        self.assertEqual(len(self.read_page("purchases", user="sales")[0]["items"]),
                         len(self.read_page("purchases", user="buyer")[0]["items"]))

    def test_purchase_page_preserves_unchanged_prototype_projection(self):
        from ..prototype_seed.common import SOURCE
        order = self.purchase()
        PurchaseOrder.objects.filter(pk=order["id"]).update(row_version=1,
            header={"source": SOURCE, "prototype": {"contractNumber": "原型合同"}})
        ArrivalFollowup.objects.create(ledger=self.ledger, order_id=order["id"],
            order_line_id=order["lines"][0]["id"], created_by_user_id="prototype-seed:v2.3")
        listed = self.read_page("purchases")[0]["items"][0]
        self.assertEqual(listed, self.api("get", f"purchases/{order['id']}")["item"])
        self.assertEqual(listed["prototypeView"]["contractNumber"], "原型合同")
        PurchaseOrderLine.objects.filter(pk=order["lines"][0]["id"]).update(row_version=2)
        self.assertNotIn("prototypeView", self.read_page("purchases")[0]["items"][0])

    def test_published_purchase_still_blocks_legacy_returns(self):
        from ..warehouse.collaboration_models import WarehousePublication
        order = self.purchase()
        WarehousePublication.objects.create(ledger=self.ledger, order_id=order["id"],
            created_by_user_id="manager")
        row = self.read_page("purchases")[0]["items"][0]
        self.assertEqual(row, self.api("get", f"purchases/{order['id']}")["item"])
        self.assertEqual(row["lines"][0]["returnAvailable"], "0")
