import csv
import io
from django.test import TestCase, SimpleTestCase
from django.urls import resolve
from django.utils import timezone

from .base import ProcurementMixin, PREFIX, configure_category_purchaser
from ..tasks.models import ProcurementTask, TaskProduct, TaskAssignment, IntakeReview
from ..workbench.list_grouping import node_product


class WorkflowGroupsTests(ProcurementMixin, TestCase):
    def task(self, number, received=False):
        task = ProcurementTask.objects.create(ledger=self.ledger, number=number, title=number,
            status="partially_received" if received else "approved", received_at=timezone.now() if received else None,
            created_by_user_id="manager")
        IntakeReview.objects.create(ledger=self.ledger, task=task, round_no=1, status="approved",
            source_signature="test", submitted_by_user_id="manager", created_by_user_id="manager")
        return task

    def product(self, task, owner="manager", received=False, **values):
        product = TaskProduct.objects.create(ledger=self.ledger, task=task,
            line_no=task.products.count()+1, **{"item": self.item, "item_code": "SKU", "item_name": "同名产品",
            "unit": "件", "model": "A", "quantity": 3, "created_by_user_id": "manager", **values})
        if owner:
            TaskAssignment.objects.create(ledger=self.ledger, task=task, task_product=product,
                purchaser_user_id=owner, purchaser_name="同名负责人", received_at=timezone.now() if received else None,
                created_by_user_id="manager")
        return product

    def query(self, **params):
        return self.api("post", "workbench/query", {"ledgerId": str(self.ledger.pk), "mode": "workflow",
            "workflowTab": "pending", "workflowGrouping": "owner_product", **params})

    def test_frozen_assignments_and_distinct_people_with_same_name(self):
        task = self.task("OWNER")
        for owner in ["buyer", "manager", "buyer2", None]:
            self.product(task, owner)
        # Neither this deprecated order owner nor a changed category default may reassign rows.
        task.owner_user_id = "buyer2"
        task.save()
        configure_category_purchaser(self.item.series, "buyer2")
        result = self.query()
        self.assertEqual((result["total"], result["orderTotal"], result["productTotal"]), (4, 1, 4))
        self.assertEqual([r["buyerUserId"] for r in result["items"]], ["manager", "buyer", "buyer2", ""])
        self.assertEqual(len({r["ownerGroupKey"] for r in result["items"]}), 4)
        self.assertEqual(result["items"][-1]["buyer"], "未分配负责人")
        own = self.api("post", "workbench/query", {"mode": "workflow", "workflowTab": "pending",
            "workflowGrouping": "owner_product"}, user="buyer2")
        self.assertEqual(own["items"][0]["buyerUserId"], "buyer2")

    def test_complete_product_groups_across_orders_and_owner_page_metadata(self):
        task = self.task("FIRST")
        for i in range(22):
            self.product(task, model=f"规格{i:02}")
        other = self.task("SECOND")
        duplicate = self.product(other, model="规格00", quantity=7)
        first, second = self.query(), self.query(page=2)
        self.assertEqual((first["total"], first["orderTotal"], first["productTotal"], first["totalPages"]), (22, 2, 23, 2))
        self.assertEqual(len(first["items"]), 21)
        self.assertIn(str(duplicate.pk), {r["productId"] for r in first["items"]})
        self.assertFalse({r["productGroupKey"] for r in first["items"]} & {r["productGroupKey"] for r in second["items"]})
        owner = next(meta for meta in second["groupMeta"].values() if meta["depth"] == 0)
        self.assertEqual((owner["count"], owner["pageCount"], owner["groupTotal"], owner["pageGroupTotal"]), (23, 2, 22, 2))
        self.assertEqual(self.query(page=99)["page"], 2)
        self.assertEqual(self.query(pageSize=50)["totalPages"], 1)
        self.assertEqual(next(t["count"] for t in first["tabs"] if t["id"] == "pending"), 2)

    def test_one_owner_stays_contiguous_after_snapshot_name_changes(self):
        task = self.task("RENAMED")
        for owner, name, model in [("buyer", "A", "规格1"), ("buyer2", "M", "规格1"), ("buyer", "Z", "规格2")]:
            product = self.product(task, owner, model=model)
            TaskAssignment.objects.filter(task_product=product).update(purchaser_name=name)
        self.assertEqual([row["buyerUserId"] for row in self.query()["items"]], ["buyer", "buyer", "buyer2"])

    def test_product_identity_missing_codes_and_variants(self):
        task = self.task("IDENTITY")
        for values in [
            {"source_product_id": 100, "item_code": ""},
            {"source_product_id": 100, "item_code": "", "quantity": 8},
            {"source_product_id": 101, "item_code": ""},
            {"source_product_id": 100, "model": "B"},
            {"source_product_id": 100, "unit": "套"},
            {"source_product_id": 100, "brand": "另一品牌"},
            {"item": None, "item_code": ""}, {"item": None, "item_code": ""},
        ]:
            self.product(task, **values)
        result = self.query()
        self.assertEqual((result["total"], result["productTotal"]), (7, 8))
        same = [r for r in result["items"] if r["code"] == "" and r["quantityValue"] in ["3.000000", "8.000000"]]
        self.assertTrue(same)
        self.assertEqual(sum(meta["count"] == 2 for meta in result["groupMeta"].values() if meta["depth"] == 1), 1)

    def test_partial_receipts_only_show_current_products_and_direct_bypasses_preparation(self):
        from ..bom.models import BomRun, BomRunLine
        task = self.task("MIXED", received=True)
        pending = self.product(task, "buyer")
        preparing = self.product(task, received=True)
        self.product(task, "buyer2", received=True, execution_mode="direct_purchase")
        run = BomRun.objects.create(ledger=self.ledger, task_product=preparing, run_no=1,
            product_quantity=preparing.quantity, source_signature="groups", confirmed_at=timezone.now(), created_by_user_id="manager")
        BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=1, item_name="待采购材料",
            unit="件", quantity=3, source_type="buy", suggested_action="purchase", created_by_user_id="manager")
        self.assertEqual([r["productId"] for r in self.query()["items"]], [str(pending.pk)])
        self.assertEqual([r["productId"] for r in self.query(workflowTab="purchase")["items"]], [str(preparing.pk)])
        legacy = self.query(workflowGrouping="")
        self.assertEqual(len(legacy["items"]), 3)
        self.assertNotIn("paginationUnit", legacy)

    def test_filter_options_and_export_use_node_scope_and_all_groups(self):
        for i in range(23):
            self.product(self.task(f"EXPORT-{i}"), owner="buyer", model=f"规格{i:02}")
        hidden = self.task("UNAPPROVED")
        hidden.reviews.update(status="pending")
        self.product(hidden, owner="buyer2", item_code="SHOULD-NOT-APPEAR")
        params = {"ledgerId": str(self.ledger.pk), "mode": "workflow", "workflowTab": "pending", "workflowGrouping": "owner_product"}
        options = self.api("post", "workbench/filter-options", {**params, "field": "buyer"})
        self.assertEqual([r["value"] for r in options["items"]], ["同名负责人"])
        self.assertEqual(self.query(filters={"buyer": "同名负责人"})["productTotal"], 23)
        self.assertEqual(self.query(q="SHOULD-NOT-APPEAR")["productTotal"], 0)
        request = self.factory.post(PREFIX+"workbench/export", {**params, "columns": ["name", "buyer"]}, format="json")
        request.auth_user_id = request.auth_actor_user_id = "manager"
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200)
        rows = list(csv.reader(io.StringIO(b"".join(response.streaming_content).decode("utf-8-sig"))))
        self.assertEqual(len(rows), 24)

    def test_protocol_is_opt_in_and_ledger_scoped(self):
        task = self.task("EMPTY")
        self.product(task)
        self.assertEqual(self.query(ledgerId=str(self.other.pk))["items"], [])
        for override in [{"workflowTab": "all"}, {"mode": "progress"}, {"workflowGrouping": "invalid"}]:
            self.api("post", "workbench/query", {"mode": "workflow", "workflowTab": "pending", "workflowGrouping": "owner_product", **override}, status=400)
        self.api("post", "workbench/query", {"workflowGrouping": "owner_product", "workflowTab": "pending", "mode": "workflow"}, user="outsider", status=403)


class HistoricalNodeProductTests(SimpleTestCase):
    def test_historical_partial_preparation_and_unreceived_lines(self):
        task = {"cancelled": False, "stage": "purchase", "historical": True, "pending": 1,
            "receivedAt": "2026-11-17", "review": "received", "products": []}
        product = {"received": True, "executionMode": "product_flow", "ratios": {"purchase": .6}}
        task["products"] = [product]
        self.assertTrue(node_product(task, product, "purchase"))
        product["received"] = False
        self.assertTrue(node_product(task, product, "pending"))
        self.assertFalse(node_product(task, product, "purchase"))
        product["received"] = True
        product["ratios"]["purchase"] = 1
        self.assertFalse(node_product(task, product, "purchase"))
