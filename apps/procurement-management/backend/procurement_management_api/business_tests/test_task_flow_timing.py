from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch
from uuid import uuid4

from django.db import transaction
from django.core.management import call_command
from django.utils import timezone

from .base import ProcurementTests
from ..settings.models import ProcurementNodePlan
from ..tasks.flow_timing import sync_task
from ..tasks.flow_schedule import DELIVERY_NODES, delivery_dates, schedule_delivery
from ..tasks.models import ProcurementTask, TaskPreparationRegistration
from ..warehouse.models import WarehouseFeedback


class TaskFlowTimingTests(ProcurementTests):
    def configure(self, **days):
        item = self.api("get", "settings/global")["item"]
        item["data"]["workflow"]["nodeDays"].update(days)
        return self.api("put", "settings/global", {
            "expectedVersion": item["rowVersion"], "data": item["data"],
        })["item"]

    def plans(self, task):
        return ProcurementNodePlan.objects.filter(object_type="procurementtask", object_id=task["id"])

    def flow(self, task, operation, **data):
        current = self.task(task["id"])
        return self.api("post", f"tasks/{task['id']}/flow/{operation}", {
            "operationId": str(uuid4()), "expectedVersion": current["version"], **data,
        }, user="buyer")["item"]

    def axis(self, task, user="manager"):
        return {row["id"]: row for row in self.api("get", f"tasks/{task['id']}/execution-detail", user=user)["item"]["taskFlow"]["nodes"]}

    def test_configuration_reaches_receipt_and_preparation_and_freezes_existing_plans(self):
        self.configure(pending=2, purchase=0, assembly=6, quality=2, shipping=4)
        approved = self.approved_task()
        pending = self.plans(approved).get(node_key="pending")
        self.assertEqual(pending.standard_days, 2)
        self.assertIsNone(pending.completed_at)
        self.assertIsNone(self.plans(approved).get(node_key="purchase").started_at)
        task = self.api("post", f"tasks/{approved['id']}/receive", {
            "expectedVersion": approved["version"], "sourceSignature": approved["sourceSignature"],
            "confirmedDeliveryDate": self.due,
        }, user="buyer")["item"]
        pending.refresh_from_db()
        self.assertIsNotNone(pending.completed_at)
        purchase = self.plans(task).get(node_key="purchase")
        self.assertEqual(purchase.standard_days, 0)
        self.assertEqual(purchase.due_date, date.fromisoformat(self.due) - timedelta(days=19))
        self.assertEqual(purchase.planned_start_date, purchase.due_date)
        self.assertEqual(self.axis(task)["purchase"]["axisScheduleDelta"], "+12")
        self.assertIsNone(self.plans(task).get(node_key="assembly").started_at)
        self.configure(purchase=9)
        self.flow(task, "technical", productId=task["products"][0]["id"], field="drawing", value=True)
        purchase.refresh_from_db()
        self.assertEqual(purchase.standard_days, 0)
        self.assertEqual(self.plans(self.received_task()).get(node_key="purchase").standard_days, 9)

    def test_reads_do_not_generate_dates_and_old_settings_accept_missing_new_keys(self):
        common = self.api("get", "settings/global")["item"]
        for key in ("pending", "purchase", "assembly", "quality", "shipping"):
            common["data"]["workflow"]["nodeDays"].pop(key)
        result = self.api("put", "settings/global", {"expectedVersion": common["rowVersion"], "data": common["data"]})
        self.assertEqual(result["item"]["data"]["workflow"]["nodeDays"]["assembly"], 3)
        task = self.received_task()
        self.plans(task).delete()
        for _ in range(2):
            self.assertEqual(self.axis(task)["purchase"]["axisScheduleText"], "未定")
        pending = self.axis(task)["pending"]
        self.assertEqual(pending["percent"], 100)
        self.assertEqual(pending["axisScheduleDelta"], "完成日期缺失")
        self.assertFalse(self.plans(task).exists())

    def test_nearly_complete_product_does_not_finish_node_and_rework_keeps_deadline(self):
        task = self.received_task()
        obj = ProcurementTask.objects.get(pk=task["id"])
        product = obj.products.get()
        product.quantity = 1000
        product.save(update_fields=["quantity"])
        TaskPreparationRegistration.objects.create(ledger=self.ledger, task=obj, task_product=product,
            action="stock", quantity=1000, registered_date=self.due, handler_user_id="buyer", created_by_user_id="test")
        fact = WarehouseFeedback.objects.create(ledger=self.ledger, task_product=product,
            kind="finished_receipt", source_app="warehouse-management", external_id="timing-receipt",
            source_revision=1, received_quantity=999, inspected_quantity=999, qualified_quantity=999,
            status="partial", as_of=timezone.now(), created_by_user_id="test")
        sync_task(self.ctx(), obj)
        purchase = self.plans(task).get(node_key="purchase")
        self.assertIsNone(purchase.completed_at)
        self.assertEqual(self.axis(task)["purchase"]["percent"], 99)
        self.assertEqual(self.plans(task).get(node_key="assembly").standard_days, 3)
        original_due = purchase.due_date
        WarehouseFeedback.objects.filter(pk=fact.pk).update(is_current=False)
        fact = WarehouseFeedback.objects.create(ledger=self.ledger, task_product=product,
            kind="finished_receipt", source_app="warehouse-management", external_id="timing-receipt",
            source_revision=2, received_quantity=1000, inspected_quantity=1000, qualified_quantity=1000,
            status="completed", as_of=timezone.now(), created_by_user_id="test")
        sync_task(self.ctx(), obj)
        purchase.refresh_from_db()
        self.assertIsNotNone(purchase.completed_at)
        WarehouseFeedback.objects.filter(pk=fact.pk).update(is_current=False)
        WarehouseFeedback.objects.create(ledger=self.ledger, task_product=product,
            kind="finished_receipt", source_app="warehouse-management", external_id="timing-receipt",
            source_revision=3, received_quantity=500, inspected_quantity=500, qualified_quantity=500,
            status="partial", as_of=timezone.now(), created_by_user_id="test")
        sync_task(self.ctx(), obj)
        purchase.refresh_from_db()
        self.assertIsNone(purchase.completed_at)
        self.assertEqual(purchase.due_date, original_due)

    def test_completion_delta_stops_changing_and_missing_completion_is_not_zero(self):
        task = self.received_task()
        pending = self.plans(task).get(node_key="pending")
        pending.due_date = timezone.localdate() - timedelta(days=3)
        pending.save(update_fields=["due_date"])
        before = self.axis(task)["pending"]["axisScheduleDelta"]
        self.assertEqual(before, "+3")
        with patch("procurement_management_api.settings.timing.timezone.now", return_value=timezone.now() + timedelta(days=20)):
            # The axis completion delta uses the saved actual date, not today.
            from ..tasks.flow_timeline import timeline
            self.assertEqual(timeline(ProcurementTask.objects.get(pk=task["id"]), "pending", 100)["axisScheduleDelta"], before)
        pending.completed_at = None
        pending.save(update_fields=["completed_at"])
        self.assertEqual(self.axis(task)["pending"]["axisScheduleDelta"], "完成日期缺失")

    def test_invalid_or_failed_business_write_creates_no_plan(self):
        task = self.received_task()
        before = list(self.plans(task).values())
        self.api("post", f"tasks/{task['id']}/flow/technical", {
            "operationId": str(uuid4()), "expectedVersion": task["version"],
            "productId": task["products"][0]["id"], "field": "drawing", "value": True,
        }, user="outsider", status=404)
        self.assertEqual(list(self.plans(task).values()), before)
        with self.assertRaises(RuntimeError), transaction.atomic():
            sync_task(self.ctx(), ProcurementTask.objects.get(pk=task["id"]), entered=("assembly",))
            raise RuntimeError("rollback")
        self.assertEqual(list(self.plans(task).values()), before)

    def test_no_external_purchase_confirmation_and_expense_reset_reopen_financial_plans(self):
        task = self.received_task()
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())
        self.flow(task, "no-external-purchase", confirmed=True)
        self.flow(task, "expense-confirmation", confirmed=True)
        for key in ("expense", "invoice", "payment"):
            self.assertIsNotNone(self.plans(task).get(node_key=key).completed_at)
        self.assertIsNone(self.plans(task).get(node_key="archive").completed_at)
        self.assertEqual(self.axis(task, "sales")["invoice"]["percent"], 100)
        self.flow(task, "expense-confirmation", confirmed=False)
        for key in ("expense", "invoice", "payment"):
            self.assertIsNone(self.plans(task).get(node_key=key).completed_at)

    def test_warehouse_import_finishes_the_linked_preparation_without_changing_other_tasks(self):
        task = self.received_task()
        other = self.received_task()
        saved = self.flow(task, "preparation", productId=task["products"][0]["id"],
            action="finished", quantity="10", registeredDate=self.due, handlerUserId="buyer",
            supplierProfileId=str(self.profile.pk), requiredDate=self.due)
        from ..purchases.models import PurchaseOrder
        order = PurchaseOrder.objects.get(pk=saved["executionRefs"][0]["id"])
        order.status = "ordered"
        order.save(update_fields=["status"])
        self.warehouse(self.api("get", f"purchases/{order.pk}")["item"], qualified="10", abnormal="0")
        self.assertIsNotNone(self.plans(task).get(node_key="purchase").completed_at)
        self.assertEqual(self.axis(task)["purchase"]["percent"], 100)
        self.assertIsNone(self.plans(other).get(node_key="purchase").completed_at)
        self.assertIsNone(self.plans(other).get(node_key="assembly").started_at)

    def test_backfill_is_explicit_idempotent_and_preserves_unknown_completion_dates(self):
        from ..tasks.flow_timing_backfill import backfill
        task = self.received_task()
        obj = ProcurementTask.objects.get(pk=task["id"])
        product = obj.products.get()
        self.legacy_stock_registration(task, '10')
        WarehouseFeedback.objects.create(ledger=self.ledger, task_product=product, kind="finished_receipt",
            source_app="warehouse-management", external_id="backfill", source_revision=1,
            received_quantity=10, inspected_quantity=10, qualified_quantity=10,
            status="completed", as_of=timezone.now(), created_by_user_id="test")
        self.plans(task).delete()
        expected = backfill(self.ctx(), obj)
        self.assertIn("purchase", expected)
        self.assertFalse(self.plans(task).exists())
        self.assertEqual(backfill(self.ctx(), obj, apply=True), expected)
        self.assertEqual(backfill(self.ctx(), obj, apply=True), [])
        purchase = self.plans(task).get(node_key="purchase")
        self.assertEqual(purchase.started_at, obj.received_at)
        self.assertIsNone(purchase.completed_at)
        self.assertTrue(purchase.rules_snapshot["historicalCompletionUnknown"])
        sync_task(self.ctx(), obj)
        purchase.refresh_from_db()
        self.assertIsNone(purchase.completed_at)
        self.assertIsNotNone(self.plans(task).get(node_key="pending").completed_at)

    def test_invoice_verification_and_real_payment_close_task_financial_plans(self):
        from ..attachments.models import Attachment, AttachmentLink
        from ..purchases.models import PurchaseAllocation, PurchaseOrder
        task = self.received_task()
        ProcurementTask.objects.filter(pk=task["id"]).update(delivered_at=timezone.now())
        order = self.purchase()
        PurchaseOrder.objects.filter(pk=order["id"]).update(status="ordered", header={"qualifiedAmount": "123.46"})
        PurchaseAllocation.objects.create(ledger=self.ledger, order_id=order["id"], order_line_id=order["lines"][0]["id"],
            task_id=task["id"], task_product_id=task["products"][0]["id"], quantity=10, created_by_user_id="test")
        self.flow(task, "expense-confirmation", confirmed=True)
        invoice = self.api("post", "settlement/invoices", {
            "operationId": str(uuid4()), "ledgerId": str(self.ledger.pk), "invoiceNumber": "TIMING-INVOICE",
            "issuerSupplierId": str(self.profile.supplier_id), "issuerName": self.profile.supplier.name,
            "invoiceType": "增值税专用发票", "invoiceDate": timezone.localdate().isoformat(),
            "purpose": "goods", "totalAmount": "123.46",
        }, status=201)["item"]
        allocation = self.api("post", f"settlement/invoices/{invoice['id']}/allocations", {
            "operationId": str(uuid4()), "purchaseOrderId": order["id"], "amount": "123.46",
        }, status=201)["item"]
        self.assertIsNone(self.plans(task).get(node_key="invoice").completed_at)
        attachment = Attachment.objects.create(ledger=self.ledger, storage_key=str(uuid4()), filename="invoice.pdf",
            size=1, sha256="b" * 64, created_by_user_id="test")
        AttachmentLink.objects.create(ledger=self.ledger, attachment=attachment, object_type="invoice",
            object_id=invoice["id"], created_by_user_id="test")
        self.api("post", f"settlement/invoices/{invoice['id']}/review", {
            "operationId": str(uuid4()), "result": "verified",
        }, user="finance")
        self.assertIsNotNone(self.plans(task).get(node_key="invoice").completed_at)
        request = self.api("post", "settlement/requests", {
            "operationId": str(uuid4()), "ledgerId": str(self.ledger.pk), "kind": "goods", "scenario": "payable",
            "purchaseOrderId": order["id"], "supplierName": self.profile.supplier.name,
            "payeeName": self.profile.supplier.name, "bankAccount": "TEST", "amount": "123.46",
            "expectedPaymentDate": timezone.localdate().isoformat(), "paymentMethod": "银行转账", "note": "工期测试",
            "lines": [{"purchaseOrderId": order["id"], "amount": "123.46"}],
            "invoiceUsages": [{"invoiceAllocationId": allocation["id"], "amount": "123.46"}],
        }, user="buyer", status=201)["item"]
        self.assertIsNone(self.plans(task).get(node_key="payment").completed_at)
        self.api("post", f"settlement/requests/{request['id']}/transition", {
            "operationId": str(uuid4()), "action": "accept",
        }, user="finance")
        self.api("post", f"settlement/requests/{request['id']}/transactions", {
            "operationId": str(uuid4()), "amount": "123.46", "paymentDate": timezone.localdate().isoformat(),
            "paymentMethod": "银行转账", "bankVoucher": "TIMING-PAID",
        }, user="finance", status=201)
        self.assertIsNotNone(self.plans(task).get(node_key="payment").completed_at)

    def test_delivery_baseline_exists_before_execution_and_late_receipt_never_pushes_it(self):
        task = self.approved_task()
        obj = ProcurementTask.objects.get(pk=task["id"])
        plans = {plan.node_key: plan for plan in self.plans(task)}
        self.assertEqual(set(plans), set(DELIVERY_NODES))
        due = date.fromisoformat(self.due)
        self.assertEqual(plans["archive"].due_date, due)
        self.assertEqual(plans["shipping"].due_date, due - timedelta(days=6))
        self.assertEqual(plans["purchase"].due_date, due - timedelta(days=13))
        self.assertEqual(plans["purchase"].planned_start_date, due - timedelta(days=17))
        self.assertTrue(all(plan.due_date <= due for plan in plans.values()))
        for previous, following in zip(DELIVERY_NODES, DELIVERY_NODES[1:]):
            self.assertEqual(plans[previous].due_date, plans[following].planned_start_date)
        for key in ("expense", "invoice", "payment", "archive"):
            self.assertIsNone(plans[key].started_at)
            self.assertIsNone(plans[key].completed_at)
        self.assertIsNone(plans["assembly"].started_at)
        self.assertEqual(self.axis(task)["assembly"]["status"], "skipped")
        self.assertIsNone(self.axis(task)["assembly"]["plannedStart"], '外购成品不展示装配计划，原始工期基线仍保留')
        self.assertIsNone(self.axis(task)["assembly"]["actualStart"])
        snapshot = {key: (plan.planned_start_date, plan.due_date) for key, plan in plans.items()}
        late = timezone.now() + timedelta(days=20)
        with patch("procurement_management_api.tasks.intake.timezone.now", return_value=late):
            task = self.api("post", f"tasks/{task['id']}/receive", {
                "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"],
            }, user="buyer")["item"]
        self.assertEqual({plan.node_key: (plan.planned_start_date, plan.due_date) for plan in self.plans(task)}, snapshot)
        self.assertEqual(self.plans(task).get(node_key="purchase").started_at, late)
        self.configure(assembly=30, purchase=100, expense=9, invoice=10, payment=20, archive=5)
        sync_task(self.ctx(), obj, entered=("assembly",))
        self.assertEqual({plan.node_key: (plan.planned_start_date, plan.due_date) for plan in self.plans(task)}, snapshot)

    def test_earliest_product_requirement_reanchors_with_frozen_durations(self):
        task = self.received_task()
        obj = ProcurementTask.objects.get(pk=task["id"])
        product = obj.products.get()
        due = date.fromisoformat(self.due)
        product.required_date = due - timedelta(days=3)
        product.save(update_fields=["required_date"])
        self.configure(assembly=99)
        schedule_delivery(self.ctx(), obj)
        shipping = self.plans(task).get(node_key="shipping")
        assembly = self.plans(task).get(node_key="assembly")
        self.assertEqual(self.plans(task).get(node_key="archive").due_date, product.required_date)
        self.assertEqual(shipping.due_date, product.required_date - timedelta(days=6))
        self.assertEqual(assembly.standard_days, 3)
        self.assertEqual(assembly.due_date, product.required_date - timedelta(days=10))
        self.assertIsNone(assembly.started_at)

    def test_undated_delivery_does_not_fall_back_to_forward_plans(self):
        task = self.received_task()
        obj = ProcurementTask.objects.get(pk=task["id"])
        obj.required_delivery_date = obj.confirmed_delivery_date = None
        obj.save(update_fields=["required_delivery_date", "confirmed_delivery_date"])
        obj.products.update(required_date=None)
        self.plans(task).delete()
        sync_task(self.ctx(), obj)
        self.assertFalse(self.plans(task).exists())
        self.assertEqual(self.axis(task)["purchase"]["axisScheduleText"], "未定")

    def test_legacy_replan_is_previewed_audited_and_preserves_actual_events(self):
        from ..audit.models import BusinessAction
        task = self.received_task()
        obj = ProcurementTask.objects.get(pk=task["id"])
        self.plans(task).delete()
        legacy = ProcurementNodePlan.objects.create(ledger=self.ledger, object_type="procurementtask",
            object_id=obj.pk, node_key="purchase", started_at=obj.received_at,
            due_date=date.fromisoformat(self.due) + timedelta(days=10), standard_days=4,
            completed_at=obj.received_at, created_by_user_id="test")
        self.configure(purchase=30)
        plans, changes = schedule_delivery(self.ctx(), obj, apply=False)
        self.assertEqual(len(changes), 11)
        self.assertEqual(self.plans(task).count(), 1)
        old_due = legacy.due_date
        preview = StringIO()
        call_command("replan_task_delivery_dates", task=str(obj.pk), stdout=preview)
        self.assertIn("待倒排 11", preview.getvalue())
        self.assertEqual(self.plans(task).count(), 1)
        call_command("replan_task_delivery_dates", task=str(obj.pk), apply=True, stdout=StringIO())
        legacy.refresh_from_db()
        self.assertLessEqual(legacy.due_date, date.fromisoformat(self.due))
        self.assertEqual(legacy.started_at, obj.received_at)
        self.assertEqual(legacy.standard_days, 4)
        self.assertEqual(legacy.completed_at, obj.received_at)
        self.assertEqual(legacy.rules_snapshot["previousPlan"]["dueDate"], old_due.isoformat())
        self.assertEqual(schedule_delivery(self.ctx(), obj, apply=False)[1], [])
        call_command("replan_task_delivery_dates", task=str(obj.pk), apply=True, stdout=StringIO())
        self.assertEqual(BusinessAction.objects.filter(object_id=obj.pk, action="replan_delivery_schedule").count(), 1)

    def test_replanning_completed_history_does_not_invent_actual_dates(self):
        task = self.received_task()
        obj = ProcurementTask.objects.get(pk=task["id"])
        self.plans(task).delete()
        obj.delivered_at = timezone.now() - timedelta(days=5)
        obj.save(update_fields=["delivered_at"])
        schedule_delivery(self.ctx(), obj)
        shipping = self.plans(task).get(node_key="shipping")
        self.assertTrue(shipping.rules_snapshot["historicalCompletionUnknown"])
        sync_task(self.ctx(), obj)
        shipping.refresh_from_db()
        self.assertIsNone(shipping.completed_at)
        self.assertIsNone(shipping.started_at)
        from ..tasks.flow_timing_backfill import backfill
        backfill(self.ctx(), obj, apply=True)
        shipping.refresh_from_db()
        self.assertEqual(shipping.completed_at, obj.delivered_at)

    def test_natural_day_schedule_includes_weekends_and_zero_duration(self):
        days = dict.fromkeys(DELIVERY_NODES, 0)
        days.update(shipping=2, warehouse=1, quality=1, assembly=3, purchase=4,
                    expense=1, invoice=2, payment=2, archive=1)
        dates = delivery_dates(date(2026, 11, 14), days)
        self.assertEqual(dates["archive"], (date(2026, 11, 13), date(2026, 11, 14)))
        self.assertEqual(dates["payment"], (date(2026, 11, 11), date(2026, 11, 13)))
        self.assertEqual(dates["invoice"], (date(2026, 11, 9), date(2026, 11, 11)))
        self.assertEqual(dates["expense"], (date(2026, 11, 8), date(2026, 11, 9)))
        self.assertEqual(dates["shipping"], (date(2026, 11, 6), date(2026, 11, 8)))
        self.assertEqual(dates["assembly"], (date(2026, 11, 1), date(2026, 11, 4)))
        self.assertEqual(dates["pending"][0], dates["pending"][1])

    def test_seven_node_baseline_upgrades_from_archive_and_stays_frozen_across_review_rounds(self):
        task = self.received_task()
        obj = ProcurementTask.objects.get(pk=task["id"])
        due = date.fromisoformat(self.due)
        financial = {"expense", "invoice", "payment", "archive"}
        old_days = {plan.node_key: plan.standard_days for plan in self.plans(task) if plan.node_key not in financial}
        # Reproduce the prior baseline, whose endpoint was shipping.
        for plan in self.plans(task).exclude(node_key__in=financial):
            plan.due_date += timedelta(days=6)
            plan.planned_start_date += timedelta(days=6)
            plan.rules_snapshot = {"scheduleDirection": "backward", "deliveryAnchor": self.due,
                                   "deliveryNodeDays": old_days, "globalVersion": 1}
            plan.save()
        self.plans(task).filter(node_key__in=financial).delete()
        old_approval = self.plans(task).get(node_key="approval")
        old_round = ProcurementNodePlan.objects.create(ledger=self.ledger, object_type="procurementtask", object_id=obj.pk,
            node_key="approval", cycle_key="old", due_date=old_approval.due_date, standard_days=1,
            rules_snapshot=old_approval.rules_snapshot, created_by_user_id="test")
        ProcurementNodePlan.objects.filter(pk=old_round.pk).update(created_at=old_approval.created_at - timedelta(days=1))
        # Finance already started under the former forward scheduling policy.
        actual = timezone.now() - timedelta(days=3)
        invoice = ProcurementNodePlan.objects.create(ledger=self.ledger, object_type="procurementtask",
            object_id=obj.pk, node_key="invoice", started_at=actual, completed_at=actual,
            due_date=due + timedelta(days=2), standard_days=7, rules_snapshot={"globalVersion": 1},
            created_by_user_id="test")
        self.configure(purchase=99, expense=2, invoice=99, payment=3, archive=4)
        saved = list(self.plans(task).values())
        self.assertEqual(len(schedule_delivery(self.ctx(), obj, apply=False)[1]), 11)
        self.assertEqual(list(self.plans(task).values()), saved)
        plans, _ = schedule_delivery(self.ctx(), obj)
        self.assertEqual(plans["archive"].due_date, due)
        self.assertEqual(plans["archive"].planned_start_date, due - timedelta(days=4))
        self.assertEqual(plans["shipping"].due_date, due - timedelta(days=16))
        self.assertEqual(plans["purchase"].standard_days, 4)
        self.assertEqual(plans["invoice"].standard_days, 7)
        invoice.refresh_from_db()
        self.assertEqual((invoice.started_at, invoice.completed_at), (actual, actual))
        self.assertEqual(invoice.rules_snapshot["previousPlan"]["dueDate"], (due + timedelta(days=2)).isoformat())
        self.assertEqual(invoice.rules_snapshot["scheduleEnd"], "archive")
        self.assertEqual(set(invoice.rules_snapshot["deliveryNodeDays"]), set(DELIVERY_NODES))
        snapshot = list(self.plans(task).values())
        self.configure(expense=30, invoice=30, payment=30, archive=30)
        self.assertEqual(schedule_delivery(self.ctx(), obj)[1], [])
        self.assertEqual(list(self.plans(task).values()), snapshot)
        # A new review uses the complete frozen baseline despite an old-round snapshot.
        plans, changed = schedule_delivery(self.ctx(), obj, cycle="2")
        self.assertEqual(changed, ["approval", "pending"])
        self.assertEqual(plans["approval"].due_date, old_approval.due_date - timedelta(days=16))
        self.assertEqual(plans["archive"].standard_days, 4)
