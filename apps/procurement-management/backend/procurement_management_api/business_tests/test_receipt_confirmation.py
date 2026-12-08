from datetime import date, timedelta

from ..settings.models import ProcurementNodePlan
from ..tasks.models import ProcurementTask, TaskAssignment, TaskProduct
from .base import ProcurementTests


class ReceiptConfirmationTests(ProcurementTests):
    def approved_dates(self, dates):
        lines = [dict(itemId=str(self.item.pk), itemName=self.item.name, unit="件", quantity="1",
                      requestedDueDate=value) for value in dates]
        task = self.task(self.demand(lines=lines)["taskIds"][0])
        return self.api("post", f"tasks/{task['id']}/review", {
            "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"],
            "decision": "approve", "ownerUserId": "handler",
            "assignments": [{"productId": row["id"], "purchaserUserId": "buyer"} for row in task["products"]],
        })["item"]

    def receive(self, task, status=200, **data):
        return self.api("post", f"tasks/{task['id']}/receive", {
            "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"], **data,
        }, user="buyer", status=status)

    def test_receipt_derives_each_product_date_without_moving_the_baseline(self):
        later = (date.fromisoformat(self.due) + timedelta(days=3)).isoformat()
        task = self.approved_dates([self.due, later])
        before = list(ProcurementNodePlan.objects.filter(object_id=task["id"]).order_by("id").values_list(
            "id", "planned_start_date", "due_date"))
        current = self.receive(task)["item"]
        self.assertEqual(current["status"], "running")
        assignments = {row["taskProductId"]: row for row in current["assignments"]}
        self.assertEqual([assignments[row["id"]]["confirmedDeliveryDate"] for row in task["products"]], [self.due, later])
        self.assertEqual(current["confirmedDeliveryDate"], self.due)
        self.assertEqual([row["requestedDueDate"] for row in current["sources"][0]["lines"]], [self.due, later])
        self.assertEqual(list(ProcurementNodePlan.objects.filter(object_id=task["id"]).order_by("id").values_list(
            "id", "planned_start_date", "due_date")), before)

    def test_receipt_rejects_earlier_or_later_dates_without_writing(self):
        task = self.approved_dates([self.due])
        before = list(ProcurementNodePlan.objects.filter(object_id=task["id"]).order_by("id").values())
        for offset in [-2, 2]:
            with self.subTest(offset=offset):
                changed = (date.fromisoformat(self.due) + timedelta(days=offset)).isoformat()
                result = self.receive(task, status=409, confirmedDeliveryDate=changed)
                self.assertEqual(result["code"], "DELIVERY_DATE_CHANGE_REQUIRES_REVIEW")
                current = self.task(task["id"])
                self.assertEqual(current["version"], task["version"])
                self.assertEqual(current["status"], "pending_receive")
                self.assertIsNone(current["receivedAt"])
                self.assertFalse(TaskAssignment.objects.filter(task_id=task["id"], received_at__isnull=False).exists())
                self.assertEqual(list(ProcurementNodePlan.objects.filter(object_id=task["id"]).order_by("id").values()), before)

    def test_legacy_client_can_only_echo_the_existing_product_date(self):
        task = self.approved_dates([self.due])
        current = self.receive(task, confirmedDeliveryDate=self.due)["item"]
        self.assertEqual(current["assignments"][0]["confirmedDeliveryDate"], self.due)

    def test_one_legacy_date_cannot_overwrite_products_with_different_dates(self):
        later = (date.fromisoformat(self.due) + timedelta(days=3)).isoformat()
        task = self.approved_dates([self.due, later])
        result = self.receive(task, status=409, confirmedDeliveryDate=self.due)
        self.assertEqual(result["code"], "DELIVERY_DATE_CHANGE_REQUIRES_REVIEW")
        self.assertFalse(TaskAssignment.objects.filter(task_id=task["id"], received_at__isnull=False).exists())

    def test_product_without_own_date_uses_task_requirement(self):
        task = self.approved_dates([None])
        TaskProduct.objects.filter(task_id=task["id"]).update(required_date=None)
        current = self.receive(task)["item"]
        self.assertEqual(current["assignments"][0]["confirmedDeliveryDate"], self.due)

    def test_missing_product_and_task_dates_cannot_be_invented_during_receipt(self):
        task = self.approved_dates([None])
        TaskProduct.objects.filter(task_id=task["id"]).update(required_date=None)
        ProcurementTask.objects.filter(pk=task["id"]).update(required_delivery_date=None)
        result = self.receive(task, status=409)
        self.assertEqual(result["code"], "RECEIPT_DELIVERY_DATE_REQUIRED")
        self.assertFalse(TaskAssignment.objects.filter(task_id=task["id"], received_at__isnull=False).exists())
        self.assertEqual(self.task(task["id"])["version"], task["version"])
