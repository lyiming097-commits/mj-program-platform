from datetime import timedelta
from uuid import uuid4

from django.utils import timezone

from .base import ProcurementTests
from ..audit.models import BusinessAction
from ..purchases.models import PurchaseAllocation, PurchaseOrderLine
from ..settlement.models import (ExpenseAllocation, InputInvoice, InvoiceAllocation, InvoiceReview,
                                 PaymentRequest, PaymentTransaction, PurchaseExpense)
from ..tasks.models import ProcurementTask, TaskFlowCommand
from ..warehouse.models import WarehouseFeedback


class NodeActivityTests(ProcurementTests):
    def history(self, task, user="manager", node=None):
        rows = self.api("get", f"tasks/{task['id']}/execution-detail", user=user)["item"]["taskFlow"]["activity"]
        return [row for row in rows if row["nodeId"] == node] if node else rows

    def audit(self, task, action, *, ledger=None, object_type="procurementtask", object_id=None, detail=None):
        return BusinessAction.objects.create(ledger_id=(ledger or self.ledger).pk,
            object_type=object_type, object_id=object_id or task["id"], action=action,
            effective_user_id="buyer", actor_user_id="manager", is_proxy=True,
            detail=detail or {}, created_by_user_id="buyer")

    def test_real_approval_and_receipt_are_grouped_and_reads_do_not_create_events(self):
        task = self.received_task()
        rows = self.history(task)
        self.assertEqual([(r["nodeId"], r["action"], r["by"]) for r in rows],
                         [("pending", "receive", "buyer"), ("intake_approval", "intake_approve", "manager")])
        self.assertTrue(all(r["documentNumber"] == task["number"] for r in rows))
        self.assertEqual(self.history(task), rows)
        self.api("get", f"tasks/{task['id']}/execution-detail", user="outsider", status=404)

    def test_audit_scope_excludes_other_tasks_ledgers_unknown_actions_and_chat(self):
        task, other = self.received_task(), self.received_task()
        included = self.audit(task, "task_flow_split")
        for action in ("task_flow_technical", "execution_node_record", "page_opened", "unknown_action"):
            self.audit(task, action)
        excluded = [self.audit(other, "task_flow_split"), self.audit(task, "task_flow_split", ledger=self.other)]
        rows = self.history(task, node="purchase")
        self.assertEqual([r["id"] for r in rows], [f"audit:{included.pk}"])
        self.assertEqual(rows[0]["by"], "buyer", "代理操作按有效业务用户展示")
        self.assertFalse(any(f"audit:{x.pk}" in [r["id"] for r in rows] for x in excluded))

    def test_related_purchase_events_use_document_number_and_require_visibility(self):
        task, other = self.received_task(), self.received_task()
        order, unrelated = self.purchase(), self.purchase()
        PurchaseAllocation.objects.create(ledger=self.ledger, order_id=order["id"],
            order_line_id=order["lines"][0]["id"], task_id=task["id"],
            task_product_id=task["products"][0]["id"], quantity=1, created_by_user_id="buyer")
        event = self.audit(task, "place_order", object_type="purchaseorder", object_id=order["id"])
        self.audit(other, "place_order", object_type="purchaseorder", object_id=unrelated["id"])
        rows = self.history(task, node="purchase")
        self.assertIn((f"audit:{event.pk}", order["number"]), [(r["id"], r["documentNumber"]) for r in rows])
        self.assertNotIn(unrelated["number"], [r["documentNumber"] for r in rows])
        another_line = PurchaseOrderLine.objects.create(ledger=self.ledger, order_id=order["id"],
            line_no=2, item=self.item, item_name="其他任务产品", unit="件", quantity=1, created_by_user_id="buyer")
        relevant = self.audit(task, "arrival_followup", object_type="purchaseorder", object_id=order["id"],
            detail={"lineId": order["lines"][0]["id"]})
        hidden = self.audit(other, "arrival_followup", object_type="purchaseorder", object_id=order["id"],
            detail={"lineId": str(another_line.pk)})
        ids = [r["id"] for r in self.history(task, node="purchase")]
        self.assertIn(f"audit:{relevant.pk}", ids)
        self.assertNotIn(f"audit:{hidden.pk}", ids, "共用采购单仅显示当前任务行的到货跟进")

    def test_warehouse_uses_source_time_and_only_changed_node_cumulative_values(self):
        task = self.received_task()
        source_time = timezone.now() - timedelta(days=20)
        common = dict(ledger=self.ledger, task_product_id=task["products"][0]["id"],
            kind="finished_receipt", source_app="warehouse-management", external_id="finished-receipt",
            received_quantity=10, status="partial", created_by_user_id="service:procurement-warehouse-sync")
        for revision, inspected, stored in [(1, 4, 3), (2, 6, 3), (3, 6, 3), (4, 6, 0)]:
            WarehouseFeedback.objects.create(**common, source_revision=revision,
                inspected_quantity=inspected, qualified_quantity=stored,
                as_of=source_time + timedelta(hours=revision), is_current=revision == 4)
        unrelated = self.received_task()
        WarehouseFeedback.objects.create(**{**common, "task_product_id": unrelated["products"][0]["id"]},
            source_revision=1, inspected_quantity=10, qualified_quantity=10, as_of=timezone.now())
        quality, warehouse = self.history(task, node="quality"), self.history(task, node="warehouse")
        self.assertEqual(len(quality), 2)
        self.assertEqual(len(warehouse), 2, "相同累计量不因刷新/其他指标变化重复生成节点记录，保留撤销为零")
        self.assertIn("累计合格入库净量 0", warehouse[0]["result"])
        self.assertEqual(quality[0]["time"], (source_time + timedelta(hours=2)).isoformat())
        self.assertEqual(quality[0]["timeLabel"], "事实时间")
        self.assertEqual(quality[0]["by"], "来源未提供")
        self.assertEqual(self.history(task, node="shipping"), [])

    def finance_facts(self, task):
        expense = PurchaseExpense.objects.create(ledger=self.ledger, number="FE-001", category="运费",
            issuer_name="运输公司", payee_name="运输公司", amount=20,
            registered_date=timezone.localdate(), created_by_user_id="buyer")
        ExpenseAllocation.objects.create(ledger=self.ledger, expense=expense, task_id=task["id"],
            amount=20, allocated_by_user_id="buyer", created_by_user_id="buyer")
        invoice = InputInvoice.objects.create(ledger=self.ledger, invoice_number="INV-001",
            issuer_name="运输公司", invoice_type="普票", invoice_date=timezone.localdate(),
            purpose="expense", total_amount=20, status="verified", created_by_user_id="buyer")
        InvoiceAllocation.objects.create(ledger=self.ledger, invoice=invoice, expense=expense,
            amount=20, matched_by_user_id="buyer", created_by_user_id="buyer")
        InvoiceReview.objects.create(ledger=self.ledger, invoice=invoice, result="verified",
            reviewed_by_user_id="finance", created_by_user_id="finance")
        request = PaymentRequest.objects.create(ledger=self.ledger, number="PAY-001", expense=expense,
            kind="expense", scenario="payable", supplier_name="运输公司", payee_name="运输公司",
            bank_account="test", amount=20, status="done", requested_date=timezone.localdate(),
            expected_payment_date=timezone.localdate(), payment_method="银行转账", requester_user_id="buyer",
            accepted_at=timezone.now(), accepted_by_user_id="finance", created_by_user_id="buyer")
        tx = PaymentTransaction.objects.create(ledger=self.ledger, number="TX-001", request=request,
            amount=20, payment_date=timezone.localdate() - timedelta(days=2), payment_method="银行转账",
            bank_voucher="V-001", payee_name="运输公司", bank_account="test",
            registered_by_user_id="finance", created_by_user_id="finance")
        return expense, invoice, request, tx

    def test_financial_events_are_scoped_by_node_and_existing_permission(self):
        task = self.received_task()
        expense, invoice, request, tx = self.finance_facts(task)
        self.assertEqual([r["action"] for r in self.history(task, node="expense")], ["expense_registered"])
        self.assertEqual([r["action"] for r in self.history(task, node="invoice")], ["invoice_reviewed", "invoice_registered"])
        payments = self.history(task, node="payment")
        paid = next(r for r in payments if r["action"] == "payment_registered")
        self.assertEqual(paid["documentNumber"], tx.number)
        self.assertEqual(paid["time"], tx.registered_at.isoformat())
        self.assertEqual(paid["result"], f"付款日期：{tx.payment_date}")
        self.assertEqual(paid["by"], "finance")
        self.assertNotIn("amount", paid, "不把合并单据总金额误作本任务金额")
        self.assertTrue(any(r["nodeId"] in {"expense", "invoice", "payment"} for r in self.history(task, user="handler")))
        self.assertEqual(self.history(task, node="assembly"), [])
        unrelated = PurchaseExpense.objects.create(ledger=self.ledger, number="OTHER-FEE", category="运费",
            issuer_name="其他供应商", payee_name="其他供应商", amount=1,
            registered_date=timezone.localdate(), created_by_user_id="buyer")
        self.assertNotIn(unrelated.number, [r["documentNumber"] for r in self.history(task)])

    def test_inspection_command_belongs_to_quality_and_uses_recorded_result_time(self):
        task = self.received_task()
        operation_id, at = uuid4(), timezone.now() - timedelta(hours=1)
        TaskFlowCommand.objects.create(ledger=self.ledger, task_id=task["id"], operation_id=operation_id,
            signature="inspection", result={"inspection": {"decision": "fail", "at": at.isoformat()}}, created_by_user_id="buyer")
        self.audit(task, "task_flow_assembly-inspection", detail={"operationId": str(operation_id)})
        quality = self.history(task, node="quality")
        self.assertEqual([(r["result"], r["time"]) for r in quality], [("检验不合格", at.isoformat())])
        self.assertEqual(self.history(task, node="assembly"), [])

    def test_progress_and_historical_acceptance_do_not_invent_completed_events(self):
        task = self.received_task()
        BusinessAction.objects.filter(object_id=task["id"]).delete()
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())
        self.assertEqual(self.history(task), [], "缺少真实操作记录时不从百分比、交付状态补造历史")
