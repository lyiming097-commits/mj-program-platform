"""Workflow membership must use the same saved completion facts as details."""
from uuid import uuid4

from django.test import TestCase
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from .base import ProcurementMixin
from ..tasks.flow_progress import product_completion
from ..tasks.models import IntakeReview, ProcurementTask, TaskArchive, TaskAssignment, TaskFlowState, TaskProduct
from ..warehouse.models import WarehouseFeedback


class WorkbenchClassificationTests(ProcurementMixin, TestCase):
    def partial_issue(self, issue):
        # Warehouse snapshots are immutable on PostgreSQL; publish a new revision.
        issue.is_current = False; issue.save(update_fields=["is_current"])
        return WarehouseFeedback.objects.create(ledger=issue.ledger, task_product=issue.task_product,
            kind=issue.kind, source_app=issue.source_app, external_id=issue.external_id,
            source_revision=issue.source_revision + 1, received_quantity=5, qualified_quantity=5,
            inspection_required=False, status="completed", as_of=timezone.now(),
            source_snapshot={"postedQuantity": "5"}, created_by_user_id="manager")

    def query(self, tab="all", **params):
        return self.api("post", "workbench/query", {
            "ledgerId": str(self.ledger.pk), "mode": "workflow", "workflowTab": tab, **params,
        })

    def complete_operations(self):
        task = self.received_task()
        self.legacy_stock_registration(task, "10")
        product = TaskProduct.objects.select_related("item", "task").get(pk=task["products"][0]["id"])
        for kind in ["finished_receipt", "finished_issue"]:
            WarehouseFeedback.objects.create(ledger=self.ledger, task_product=product,
                kind=kind, source_app="warehouse-management", external_id=str(uuid4()),
                source_revision=1, received_quantity=10, qualified_quantity=10,
                inspection_required=False, status="completed", as_of=timezone.now(),
                source_snapshot={"postedQuantity": "10"}, created_by_user_id="manager")
        self.assertTrue(all(value == 1 for value in product_completion(product)["ratios"].values()))
        return task, product

    def test_completed_operations_leave_preparation_and_reach_archive(self):
        task, product = self.complete_operations()
        TaskFlowState.objects.create(ledger=self.ledger, task_id=task["id"],
            expense_confirmed_at=timezone.now(), no_external_purchase=True, created_by_user_id="buyer")
        nodes = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]["taskFlow"]["nodes"]
        self.assertTrue(all(row["percent"] == 100 for row in nodes if row["id"] != "archive" and not row.get('skipped')))
        self.assertEqual(next(row['status'] for row in nodes if row['id'] == 'assembly'), 'skipped')
        result = self.query()
        counts = {row["id"]: row["count"] for row in result["tabs"]}
        self.assertEqual(counts["purchase"], 0)
        self.assertEqual(counts["archive"], 1)
        self.assertEqual(self.query("purchase")["total"], 0)
        row = self.query("archive")["items"][0]
        self.assertEqual([node["id"] for node in row["activeNodes"]], ["archive"])
        self.assertEqual(row["operation"], "归档完成")
        self.assertEqual(row["executionPercent"], 89, '八个适用节点完成、归档未完成；跳过装配不参与分母')
        self.assertFalse(TaskArchive.objects.filter(task_id=task["id"]).exists())
        self.assertEqual(self.query("completed")["total"], 0)
        TaskArchive.objects.create(ledger=self.ledger, task_id=task["id"], status="completed",
            archived_at=timezone.now(), created_by_user_id="buyer")
        self.assertEqual(self.query("archive")["total"], 0)
        completed = self.query("completed")["items"][0]
        self.assertEqual(completed["executionPercent"], 100)
        self.assertEqual((completed["delivery"], completed["deliveryDays"]), ("已完成", None))

    def test_actual_shipping_finishes_delivery_before_archiving(self):
        task, _ = self.complete_operations()
        row = self.query()["items"][0]
        self.assertEqual((row["delivery"], row["deliveryDays"]), ("已交付", None))
        self.assertEqual(self.query(filters={"delivery": "已交付"})["total"], 1)
        for value in ["正常", "逾期", {"min": -9999, "max": 9999}]:
            with self.subTest(filter=value):
                self.assertEqual(self.query(filters={"delivery": value})["total"], 0)
        self.assertFalse(TaskArchive.objects.filter(task_id=task["id"]).exists())

    def test_partial_shipping_keeps_the_delivery_deadline(self):
        _, product = self.complete_operations()
        self.partial_issue(WarehouseFeedback.objects.get(task_product=product, kind="finished_issue", is_current=True))
        row = self.query()["items"][0]
        self.assertIsNotNone(row["deliveryDays"])
        self.assertTrue(row["delivery"].startswith("剩 "))
        self.assertEqual(self.query(filters={"delivery": "已交付"})["total"], 0)
        self.assertEqual(self.query(filters={"delivery": "正常"})["total"], 1)
        self.assertEqual(self.query("shipping")["total"], 1)

    def test_shipping_without_a_due_date_uses_actual_completion(self):
        task = ProcurementTask.objects.create(ledger=self.ledger, number="CLASSIFY-NO-DUE",
            title="无交期任务", status="running", received_at=timezone.now(),
            owner_user_id="buyer", created_by_user_id="manager")
        product = TaskProduct.objects.create(ledger=self.ledger, task=task, line_no=1,
            item=self.item, item_code=self.item.code, item_name=self.item.name,
            unit="件", quantity=10, created_by_user_id="manager")
        issue = WarehouseFeedback.objects.create(ledger=self.ledger, task_product=product,
            kind="finished_issue", source_app="warehouse-management", external_id=str(uuid4()),
            source_revision=1, received_quantity=10, qualified_quantity=10,
            inspection_required=False, status="completed", as_of=timezone.now(),
            source_snapshot={"postedQuantity": "10"}, created_by_user_id="manager")
        row = self.query()["items"][0]
        self.assertEqual((row["delivery"], row["deliveryDays"]), ("已交付", None))
        self.partial_issue(issue)
        row = self.query()["items"][0]
        self.assertEqual((row["delivery"], row["deliveryDays"]), ("交期待确认", None))

    def test_pending_uses_product_receipts_when_task_status_is_stale(self):
        task = self.received_task()
        TaskAssignment.objects.filter(task_id=task["id"]).update(received_at=None)
        pending = self.query("pending")
        self.assertEqual(pending["total"], 1)
        self.assertEqual(next(tab["count"] for tab in pending["tabs"] if tab["id"] == "pending"), 1)
        self.assertEqual([node["id"] for node in pending["items"][0]["activeNodes"]], ["pending"])

    def test_all_received_products_leave_pending_despite_partial_task_status(self):
        task = self.received_task()
        ProcurementTask.objects.filter(pk=task["id"]).update(status="partially_received")
        pending = self.query("pending")
        self.assertEqual(pending["total"], 0)
        self.assertEqual(next(tab["count"] for tab in pending["tabs"] if tab["id"] == "pending"), 0)
        self.assertEqual(self.query("purchase")["total"], 1)

    def test_one_unreceived_product_keeps_pending_and_preparation_tabs(self):
        task = self.received_task()
        product = TaskProduct.objects.create(ledger=self.ledger, task_id=task["id"], line_no=2,
            item=self.item, item_code=self.item.code, item_name=self.item.name,
            unit="件", quantity=10, created_by_user_id="manager")
        TaskAssignment.objects.create(ledger=self.ledger, task_id=task["id"], task_product=product,
            purchaser_user_id="buyer", purchaser_name="buyer", created_by_user_id="manager")
        pending = self.query("pending")
        self.assertEqual((pending["total"], pending["productTotal"]), (1, 2))
        self.assertEqual({node["id"] for node in pending["items"][0]["activeNodes"]}, {"pending", "purchase"})
        self.assertEqual(self.query("purchase")["total"], 1)

    def test_unapproved_and_returned_tasks_are_not_pending_receipt(self):
        task_id = self.demand()["taskIds"][0]
        self.assertEqual(self.query("pending")["total"], 0)
        self.assertEqual(self.query("review")["total"], 1)
        ProcurementTask.objects.filter(pk=task_id).update(status="returned")
        IntakeReview.objects.filter(task_id=task_id).update(status="returned")
        self.assertEqual(self.query("pending")["total"], 0)
        self.approved_task()
        self.assertEqual(self.query("pending")["total"], 1)

    def test_closeout_stays_at_expense_until_explicit_confirmation(self):
        self.complete_operations()
        self.assertEqual(self.query("purchase")["total"], 0)
        self.assertEqual(self.query("expense")["total"], 1)
        self.assertEqual(self.query("archive")["total"], 0)

    def test_financial_stages_use_verified_invoices_and_actual_payments(self):
        from ..purchases.models import PurchaseAllocation
        from ..settlement.models import InputInvoice, InvoiceAllocation, PaymentRequest, PaymentTransaction
        task, product = self.complete_operations()
        TaskFlowState.objects.create(ledger=self.ledger, task_id=task["id"],
            expense_confirmed_at=timezone.now(), created_by_user_id="buyer")
        order = self.purchase()
        PurchaseAllocation.objects.create(ledger=self.ledger, task_id=task["id"], task_product=product,
            order_id=order["id"], order_line_id=order["lines"][0]["id"], quantity=10, created_by_user_id="buyer")
        from ..purchases.models import PurchaseOrder
        PurchaseOrder.objects.filter(pk=order["id"]).update(status="approved")
        self.assertEqual(self.query("invoice")["total"], 1)
        invoice = InputInvoice.objects.create(ledger=self.ledger, invoice_number="CLASSIFY-INVOICE",
            issuer_name="供应商", invoice_type="增值税发票", invoice_date=self.due, purpose="goods",
            total_amount="123.46", status="pending", created_by_user_id="buyer")
        InvoiceAllocation.objects.create(ledger=self.ledger, invoice=invoice, purchase_order_id=order["id"],
            amount="123.46", matched_by_user_id="buyer", created_by_user_id="buyer")
        self.assertEqual(self.query("invoice")["total"], 1, "待核验发票不能完成节点")
        invoice.status = "verified"
        invoice.save(update_fields=["status"])
        self.assertEqual(self.query("invoice")["total"], 0)
        self.assertEqual(self.query("payment")["total"], 1)
        request = PaymentRequest.objects.create(ledger=self.ledger, number="CLASSIFY-PAYMENT", kind="goods",
            purchase_order_id=order["id"], amount="123.46", status="done", requested_date=self.due,
            expected_payment_date=self.due, requester_user_id="buyer", created_by_user_id="buyer")
        self.assertEqual(self.query("payment")["total"], 1, "付款状态不能代替实际流水")
        PaymentTransaction.objects.create(ledger=self.ledger, request=request, number="CLASSIFY-TX",
            amount="123.46", payment_date=self.due, registered_by_user_id="finance", created_by_user_id="finance")
        self.assertEqual(self.query("payment")["total"], 0)
        self.assertEqual(self.query("archive")["total"], 1)

    def test_list_classification_is_role_independent_and_read_queries_are_bounded(self):
        task, _ = self.complete_operations()
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())
        TaskFlowState.objects.create(ledger=self.ledger, task_id=task["id"],
            expense_confirmed_at=timezone.now(), no_external_purchase=True, created_by_user_id="buyer")
        with CaptureQueriesContext(connection) as small:
            self.query("archive")
        for _ in range(3):
            other, _ = self.complete_operations()
            TaskFlowState.objects.create(ledger=self.ledger, task_id=other["id"],
                expense_confirmed_at=timezone.now(), no_external_purchase=True, created_by_user_id="buyer")
        with CaptureQueriesContext(connection) as large:
            self.assertEqual(self.query("archive")["total"], 4)
        self.assertLessEqual(len(large), len(small) + 1)
        self.assertFalse(any(row["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for row in large))
        for user in ["buyer", "sales", "finance"]:
            rows = self.api("post", "workbench/query", {"mode": "workflow", "workflowTab": "archive"}, user=user)["items"]
            row = next(row for row in rows if row["taskId"] == task["id"])
            self.assertEqual(row["activeNodes"][0]["id"], "archive")

    def test_another_unprepared_product_keeps_order_in_preparation(self):
        task, _ = self.complete_operations()
        TaskProduct.objects.create(ledger=self.ledger, task_id=task["id"], line_no=2,
            item=self.item, item_code=self.item.code, item_name=self.item.name,
            unit="件", quantity=10, created_by_user_id="manager")
        TaskFlowState.objects.create(ledger=self.ledger, task_id=task["id"],
            expense_confirmed_at=timezone.now(), no_external_purchase=True, created_by_user_id="buyer")
        self.assertEqual(self.query("purchase")["total"], 1)
        self.assertEqual(self.query("archive")["total"], 0)
