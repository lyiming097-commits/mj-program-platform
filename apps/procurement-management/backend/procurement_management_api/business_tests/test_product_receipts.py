from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.apps import apps
from django.db import connection, transaction

from ..settings.models import ProcurementNodePlan
from ..tasks.models import ProcurementTask, TaskAssignment, TaskProduct
from .base import ProcurementTests, organization
from .receipt_fixtures import approved_multi


class ProductReceiptTests(ProcurementTests):
    def approved_multi(self):
        return approved_multi(self)

    def receive(self, task, user="buyer", status=200, **overrides):
        # Partial-flow scenarios explicitly select the designated person's products.
        # Legacy omitted-selection behavior is covered by the own-product receipt tests.
        if "productIds" not in overrides:
            overrides["productIds"] = [row["taskProductId"] for row in task["assignments"]
                if row["purchaserUserId"] == user and not row["receivedAt"]]
        return self.api("post", f"tasks/{task['id']}/receive", {
            "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"],
            "confirmedDeliveryDate": self.due, "note": user + "确认接收", **overrides,
        }, user=user, status=status)

    def test_independent_receipt_rollup_and_product_execution_before_everyone_receives(self):
        task = self.approved_multi()
        self.assertEqual(task["ownerUserId"], "")
        mine = self.api("get", f"tasks/{task['id']}", user="buyer")["item"]
        self.assertEqual(len(mine["receiptSummary"]["myPendingProductIds"]), 2)
        original_signature = task["sourceSignature"]
        task = self.receive(task)["item"]
        self.assertEqual(task["status"], "partially_received")
        self.assertEqual(task["sourceSignature"], original_signature)
        self.assertEqual((task["receiptSummary"]["received"], task["receiptSummary"]["pending"]), (2, 1))
        self.assertIsNone(task["receiptSummary"]["completedAt"])
        assignments = {a["taskProductId"]: a for a in task["assignments"]}
        first, _, last = task["products"]
        self.assertEqual(assignments[first["id"]]["receivedByUserId"], "buyer")
        self.assertIsNone(assignments[last["id"]]["receivedAt"])
        execution = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        request = next(n for n in execution["nodes"] if n["id"] == "request")
        self.assertEqual((request["status"], request["percent"]), ("processing", 67))
        detail = execution["taskFlow"]
        self.assertEqual(next(n for n in detail["nodes"] if n["id"] == "pending")["percent"], 67)
        self.assertIsNone(ProcurementNodePlan.objects.filter(object_id=task["id"], node_key="pending").latest("created_at").completed_at)
        for product, status in [(last, 409), (first, 200)]:
            response = self.api("post", f"tasks/{task['id']}/flow/technical", {
                "expectedVersion": task["version"], "operationId": str(uuid4()), "productId": product["id"],
                "field": "drawing", "value": True,
            }, user="buyer", status=status)
            if status == 409:
                self.assertEqual(response["code"], "PRODUCT_NOT_RECEIVED")
        task = self.task(task["id"])
        with patch("procurement_management_api.bom.calculation_services._find_product_bom") as source:
            self.api("post", "bom-runs/preview", {"taskProductId": last["id"], "expectedVersion": task["version"]}, user="buyer2", status=409)
            source.assert_not_called()
        self.api("post", f"tasks/{task['id']}/source-change", {
            "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"], "note": "不能再整单退回",
        }, status=400)
        task = self.receive(task, user="buyer2")["item"]
        self.assertEqual((task["status"], task["ownerUserId"]), ("running", ""))
        self.assertEqual(task["confirmedDeliveryDate"], self.due)
        self.assertEqual(task["receiptSummary"]["received"], 3)
        self.assertTrue(task["receiptSummary"]["completedAt"])
        self.assertEqual(task["sources"][0]["status"], "accepted")
        self.assertIsNotNone(ProcurementNodePlan.objects.filter(object_id=task["id"], node_key="pending").latest("created_at").completed_at)
        self.assertEqual({a["receivedByUserId"] for a in task["assignments"]}, {"buyer", "buyer2"})

    def test_each_app_level_cannot_receive_others_products_and_invalid_ids_are_rejected(self):
        for user in ["manager", "supervisor", "buyer2"]:
            with self.subTest(user=user), transaction.atomic():
                task = self.approved_multi()
                product_id = task["products"][0]["id"]
                result = self.receive(task, user=user, productIds=[product_id], status=403)
                self.assertEqual(result['code'], 'RECEIPT_NOT_ASSIGNED')
                self.assertEqual(self.task(task['id'])['version'], task['version'])
                transaction.set_rollback(True)
        task = self.approved_multi()
        ids = [p["id"] for p in task["products"]]
        self.receive(task, user="outsider", productIds=ids, status=404)
        self.receive(task, productIds=[str(uuid4())], status=400)
        self.receive(task, productIds=[ids[0], ids[0]], status=400)
        self.assertFalse(TaskAssignment.objects.filter(task_id=task["id"], received_at__isnull=False).exists())
        self.assertEqual(self.task(task["id"])["version"], task["version"])

    def test_partial_receipt_only_exposes_received_assembly_targets_and_purchase_allocations(self):
        task = self.receive(self.approved_multi())["item"]
        first, _, last = task["products"]
        TaskProduct.objects.filter(task_id=task["id"]).update(supply="make")
        targets = self.api("get", f"assembly/targets?taskId={task['id']}", user="buyer")["items"]
        self.assertEqual({row["id"] for row in targets}, {p["id"] for p in task["products"][:2]})
        order = self.purchase()
        data = {"expectedVersion": order["version"], "items": [{
            "orderLineId": order["lines"][0]["id"], "taskId": task["id"],
            "taskProductId": last["id"], "quantity": "1",
        }]}
        result = self.api("post", f"purchases/{order['id']}/allocations", data, user="buyer", status=409)
        self.assertEqual(result["code"], "PRODUCT_NOT_RECEIVED")
        data["items"][0]["taskProductId"] = first["id"]
        self.api("post", f"purchases/{order['id']}/allocations", data, user="buyer")

    def test_subset_duplicate_stale_version_and_remaining_receipt(self):
        task = self.approved_multi()
        ids = [p["id"] for p in task["products"]]
        initial = task
        task = self.receive(task, productIds=ids[:1])["item"]
        result = self.receive(initial, user="buyer2", status=409)
        self.assertEqual(result["code"], "VERSION_CONFLICT")
        self.receive(task, productIds=ids[:1], status=409)
        task = self.receive(task, productIds=ids[1:2])["item"]
        self.assertEqual(task["receiptSummary"]["received"], 2)
        self.receive(task, status=400)
        task = self.receive(task, user="buyer2")["item"]
        self.assertEqual(task["receiptSummary"]["status"], "received")
        self.receive(task, status=400)

    def test_receipt_failure_rolls_back_product_facts_and_summary(self):
        task = self.approved_multi()
        with patch("procurement_management_api.tasks.intake.log", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                self.receive(task)
        current = self.task(task["id"])
        self.assertEqual(current["status"], "pending_receive")
        self.assertEqual(current["receiptSummary"]["received"], 0)
        self.assertIsNone(current["receivedAt"])

    def test_other_purchaser_disabled_does_not_block_personal_receipt(self):
        task = self.approved_multi()
        departments, employees, revision = organization()
        next(row for row in employees if row["userId"] == "buyer2")["accountStatus"] = "disabled"
        with patch("procurement_management_api.access.queries.get_auth_organization_snapshot", return_value=(departments, employees, revision)):
            task = self.receive(task)["item"]
        self.assertEqual((task["status"], task["receiptSummary"]["received"]), ("partially_received", 2))

    def test_archive_cannot_close_while_other_products_are_pending_receipt(self):
        task = self.receive(self.approved_multi())["item"]
        with patch("procurement_management_api.tasks.archive_checks.evaluate", return_value=[{"done": True}]):
            result = self.api("post", f"tasks/{task['id']}/archive", {"expectedVersion": task["version"], "status": "completed"}, user="buyer", status=409)
        self.assertEqual(result["code"], "PRODUCTS_NOT_RECEIVED")

    def test_historical_migration_preserves_actual_actor_instead_of_inventing_personal_acceptance(self):
        task = self.received_task()
        TaskAssignment.objects.filter(task_id=task["id"]).update(received_at=None, received_by_user_id="", confirmed_delivery_date=None, received_note="")
        Task = ProcurementTask.objects.get(pk=task["id"])
        Task.received_by_user_id, Task.received_note = "manager", "历史整单接收"
        Task.save()
        pending = self.approved_task()
        migration = import_module("procurement_management_api.migrations.0033_product_receipts")
        migration.preserve_historical_receipts(apps, SimpleNamespace(connection=connection))
        row = TaskAssignment.objects.get(task_id=task["id"])
        self.assertEqual((row.received_at, row.received_by_user_id, row.received_note), (Task.received_at, "manager", "历史整单接收"))
        self.assertIsNone(TaskAssignment.objects.get(task_id=pending["id"]).received_at)
