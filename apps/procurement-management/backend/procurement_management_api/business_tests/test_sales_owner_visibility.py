from uuid import uuid4
import json

from django.test import TransactionTestCase
from django.urls import resolve

from .base import PREFIX, ProcurementMixin
from .commerce_fixtures import CommerceSalesFixtures
from ..bom.models import BomRun, BomRunLine
from ..catalogs.models import Item, ProductSeries
from ..demands.models import DemandDocument
from ..tasks.models import TaskAssignment


class SalesOwnerVisibilityTests(CommerceSalesFixtures, ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.item.name = "本人负责产品"
        self.item.save(update_fields=["name"])
        series = ProductSeries.objects.create(code="OWNER-2", name="第二系列", created_by_user_id="manager")
        second = Item.objects.create(series=series, code="OWNER-OTHER", name="他人负责产品",
            unit="件", kind="finished", default_supply="buy", created_by_user_id="manager")
        self.source = self.create_source(self.payload(projectName="销售分工测试", lines=[
            {"itemId": str(item.pk), "itemName": item.name, "itemCode": item.code, "unit": "件",
             "quantity": "10", "requestedDueDate": self.due}
            for item in [self.item, second]
        ]))["item"]
        DemandDocument.objects.filter(pk=self.source["id"]).update(
            detail_template_snapshot={"product": second.name})
        self.order = self.task(self.source["taskId"])
        self.task_path = f"tasks/{self.order['id']}"
        self.own, self.other_product = [row["id"] for row in self.order["products"]]

    def approve(self):
        self.order = self.api("post", self.task_path + "/review", {
            "operationId": str(uuid4()), "expectedVersion": self.order["version"], "sourceSignature": self.order["sourceSignature"],
            "decision": "approve",
            "assignments": [
                {"productId": product, "purchaserUserId": user}
                for product, user in [(self.own, "buyer"), (self.other_product, "buyer2")]
            ],
        })["item"]

    def receive(self, product, user):
        return self.api("post", self.task_path + "/receive", {
            "operationId": str(uuid4()), "expectedVersion": self.order["version"], "sourceSignature": self.order["sourceSignature"],
            "productIds": [product],
        }, user=user)["item"]

    def workflow_params(self, tab):
        return {"mode": "workflow", "workflowTab": tab, "workflowGrouping": "owner_product"}

    def assert_workflow(self, tab):
        params = self.workflow_params(tab)
        for grouping in ["owner_product", ""]:
            result = self.api("post", "workbench/query", {**params, "workflowGrouping": grouping}, user="buyer")
            self.assertEqual([row["productId"] for row in result["items"]], [self.own])
            self.assertEqual(result["productTotal"], 1)
            self.assertEqual(next(row["count"] for row in result["tabs"] if row["id"] == tab), 1)
            self.assertNotIn("他人负责产品", json.dumps(result, ensure_ascii=False))
        options = self.api("post", "workbench/filter-options", {**params, "field": "buyer"}, user="buyer")
        self.assertEqual([row["value"] for row in options["items"]], ["buyer"])
        filtered = self.api("post", "workbench/query", {**params, "q": "OWNER-OTHER"}, user="buyer")
        self.assertEqual(filtered["total"], 0)

        request = self.factory.post(PREFIX + "workbench/export", {**params, "columns": ["name", "buyer"]}, format="json")
        request.auth_user_id = "buyer"
        request.auth_actor_user_id = "manager"
        request.auth_is_proxy = True
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200)
        try:
            content = b"".join(response.streaming_content).decode("utf-8-sig")
        finally:
            response.close()
        self.assertIn("本人负责产品", content)
        self.assertNotIn("他人负责产品", content)

    def test_pending_and_preparation_use_current_product_assignment(self):
        self.approve()
        self.assert_workflow("pending")
        for user in ["manager", "supervisor"]:
            result = self.api("post", "workbench/query", self.workflow_params("pending"), user=user)
            self.assertEqual({row["productId"] for row in result["items"]}, {self.own, self.other_product})
        self.api("post", "workbench/query", self.workflow_params("pending"), user="outsider", status=403)
        self.receive(self.own, "buyer")
        self.order = self.task(self.order["id"])
        self.receive(self.other_product, "buyer2")
        self.assert_workflow("purchase")
        TaskAssignment.objects.filter(task_product_id=self.own).update(purchaser_user_id="buyer2")
        self.assertEqual(self.api("post", "workbench/query", self.workflow_params("purchase"), user="buyer")["total"], 0)
        result = self.api("post", "workbench/query", self.workflow_params("purchase"), user="buyer2")
        self.assertEqual({row["productId"] for row in result["items"]}, {self.own, self.other_product})

    def test_pending_transfer_moves_list_details_and_preparation_to_new_owner(self):
        self.approve()
        result = self.api("post", self.task_path + "/receive", {
            "operationId": str(uuid4()), "expectedVersion": self.order["version"], "sourceSignature": self.order["sourceSignature"],
            "productIds": [], "reassignments": [{"productId": self.own, "purchaserUserId": "buyer2"}],
        }, user="buyer")
        self.assertIsNone(result["item"])
        self.api("get", self.task_path, user="buyer", status=404)
        current = self.api("get", self.task_path, user="buyer2")["item"]
        self.assertEqual(set(current["receiptSummary"]["myPendingProductIds"]), {self.own, self.other_product})
        self.assertEqual(current["receiptSummary"]["received"], 0)
        self.assertEqual(self.api("post", "workbench/query", self.workflow_params("pending"), user="buyer")["productTotal"], 0)
        self.assertEqual(self.api("post", "workbench/query", self.workflow_params("purchase"), user="buyer2")["productTotal"], 0)
        self.api("post", "bom-runs/preview", {
            "taskProductId": self.own, "expectedVersion": current["version"],
        }, user="buyer2", status=409)
        self.api("post", self.task_path + "/receive", {
            "operationId": str(uuid4()), "expectedVersion": current["version"], "sourceSignature": current["sourceSignature"],
            "productIds": [self.own],
        }, user="buyer", status=404)
        self.order = current
        received = self.receive(self.own, "buyer2")
        self.assertEqual(received["receiptSummary"]["received"], 1)
        self.assertEqual(self.api("post", "workbench/query", self.workflow_params("purchase"), user="buyer2")["productTotal"], 1)

    def test_direct_reads_and_files_respect_effective_proxy_owner(self):
        source_path = f"demands/{self.source['id']}"
        # Sources are still available for approval before assignments become effective.
        self.assertEqual(len(self.api("get", self.task_path, user="buyer")["item"]["products"]), 2)
        self.approve()
        mine = self.api("get", self.task_path, user="buyer", actor="manager")["item"]
        self.assertEqual([row["id"] for row in mine["products"]], [self.own])
        self.assertEqual(mine["receiptSummary"]["total"], 1)
        self.assertEqual(mine["sourceSignature"], self.order["sourceSignature"])
        self.assertNotIn("他人负责产品", json.dumps(mine, ensure_ascii=False))

        source = self.api("get", source_path, user="buyer")["item"]
        self.assertEqual([row["itemName"] for row in source["lines"]], ["本人负责产品"])
        self.assertEqual(source["sourceSnapshot"], {})
        self.assertEqual(source["detailTemplateSnapshot"], {})
        for kind, pk in [("task", self.order["id"]), ("demand", self.source["id"])]:
            path = f"attachments?objectType={kind}&objectId={pk}"
            self.api("get", path, user="buyer", status=404)
            self.api("get", path, user="manager", actor="buyer")

        detail = self.api("get", self.task_path + "/execution-detail", user="buyer")["item"]
        self.assertEqual([row["id"] for row in detail["taskFlow"]["products"]], [self.own])
        self.assertNotIn("他人负责产品", json.dumps(detail, ensure_ascii=False))

        run = BomRun.objects.create(ledger=self.ledger, task_product_id=self.other_product, run_no=1,
            product_quantity=10, source_signature="owner-test", created_by_user_id="manager")
        BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=1, item_name="他人负责物料",
            unit="件", quantity=10, source_type="buy", suggested_action="purchase", created_by_user_id="manager")
        self.api("get", f"bom-runs/{run.pk}", user="buyer", status=404)
        self.api("get", f"bom-runs/{run.pk}", user="buyer2")
        self.api("get", self.task_path + f"/execution-detail?projection=preparation&productId={self.other_product}&splitKey=",
            user="buyer", status=404)

        TaskAssignment.objects.filter(task_product_id=self.own).update(purchaser_user_id="buyer2")
        for path in [self.task_path, source_path, self.task_path + "/execution-detail"]:
            self.api("get", path, user="buyer", status=404)

    def test_return_does_not_expose_sibling_products(self):
        self.approve()
        self.api("post", self.task_path + "/assignments", {
            "expectedVersion": self.order["version"],
            "assignments": [
                {"productId": product, "purchaserUserId": "buyer"}
                for product in [self.own, self.other_product]
            ],
        }, user="buyer", status=404)
        returned = self.api("post", self.task_path + "/source-change", {
            "operationId": str(uuid4()), "expectedVersion": self.order["version"], "sourceSignature": self.order["sourceSignature"],
            "note": "请核对交期",
        }, user="buyer")["item"]
        self.assertEqual(returned["status"], "returned")
        self.assertEqual([row["id"] for row in returned["products"]], [self.own])
        self.assertNotIn("他人负责产品", json.dumps(returned, ensure_ascii=False))
        self.assertEqual(len(self.task(self.order["id"])["products"]), 2)
