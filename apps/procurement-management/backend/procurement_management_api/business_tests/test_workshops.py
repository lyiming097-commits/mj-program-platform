from unittest.mock import patch
from uuid import uuid4
from decimal import Decimal
from datetime import timedelta
from django.utils import timezone
from .base import ProcurementTests
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..production.models import ProductionOrder, ProductionLine
from ..tasks.models import TaskProduct
from ..workshops.models import Workshop, WorkshopResource, WorkshopTask, ProductionReport


from .production_sheet_fixtures import ProductionSheetIssueFixtures


class WorkshopFixtures(ProductionSheetIssueFixtures):
    def setup_workshops(self):
        from .legacy_workshops import historical_references
        historical_references(self.ledger)
        WorkshopResource.objects.filter(ledger=self.ledger).update(enabled=True)

    def source(self):
        task = self.received_task()
        product = TaskProduct.objects.get(task_id=task["id"])
        product.supply = "make"
        product.save()
        run = BomRun.objects.create(ledger=self.ledger, task_product=product, run_no=1, source_signature="test", product_quantity=10, confirmed_at=timezone.now(), created_by_user_id="manager")
        line = BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=1, item=self.item, item_code=self.item.code, item_name=self.item.name, unit="件", quantity=10, source_type="make", suggested_action="production", created_by_user_id="manager")
        disposition = MaterialDisposition.objects.create(ledger=self.ledger, source_key=str(uuid4()), bom_run_line=line, action="production", quantity=10, created_by_user_id="manager")
        order = ProductionOrder.objects.create(ledger=self.ledger, disposition=disposition, task_id=task["id"], number=str(uuid4()), required_date=self.due, created_by_user_id="manager")
        ProductionLine.objects.create(ledger=self.ledger, order=order, item=self.item, item_code=self.item.code, item_name=self.item.name, unit="件", quantity=10, created_by_user_id="manager")
        return order, product

    def issue(self, codes=None):
        order, product = self.source()
        from .legacy_workshops import historical_order
        result = historical_order(order, product, codes or ['sheet'])
        return WorkshopTask.objects.get(pk=result["taskIds"][0]), product

    def cmd(self, obj, **kwargs):
        return {"operationId": str(uuid4()), "expectedVersion": str(obj.row_version), **kwargs}

    def task_command(self, task, action, **kwargs):
        task.refresh_from_db()
        result = self.api("post", f"workshops/tasks/{task.pk}/{action}", self.cmd(task, **kwargs))["item"]
        task.refresh_from_db()
        return result

    def plan(self, task, start=None):
        begin = timezone.localdate(start) if start else timezone.localdate()
        # Historical dates are a read-only compatibility fixture, not a runtime command.
        task.plan_details = {'plannedStart': begin.isoformat(), 'plannedEnd': (begin + timedelta(days=1)).isoformat()}
        task.status = 'scheduled'
        task.save(update_fields=['plan_details', 'status'])

    def finish(self, task):
        for index in range(len(task.operations)):
            self.task_command(task, "reports", operationIndex=index, quantity="10", workerUserId="production")


class WorkshopTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def test_report_without_plan_still_enforces_operation_quantities(self):
        task, _ = self.issue()
        self.assertEqual(task.plan_details, {})
        self.api('post', f'workshops/tasks/{task.pk}/reports',
            self.cmd(task, operationIndex=1, quantity='1', workerUserId='production'), status=409)
        self.task_command(task, 'reports', operationIndex=0, quantity='4', workerUserId='production')
        self.api('post', f'workshops/tasks/{task.pk}/reports',
            self.cmd(task, operationIndex=1, quantity='5', workerUserId='production'), status=409)
        self.task_command(task, 'reports', operationIndex=1, quantity='4', workerUserId='production')
        self.assertEqual(task.status, 'running')
        self.assertEqual(task.plan_details, {})
        self.assertEqual(ProductionReport.objects.count(), 2)


    def test_full_chain_partial_and_idempotent_report(self):
        task, _ = self.issue()
        self.plan(task)
        detail = self.api("get", f"workshops/tasks/{task.pk}")["item"]
        self.assertEqual(detail["scheduleState"], "full")
        self.api("post", f"workshops/tasks/{task.pk}/reports", self.cmd(task, operationIndex=1, quantity="1", workerUserId="production"), status=409)
        data = self.cmd(task, operationIndex=0, quantity="4", workerUserId="production")
        first = self.api("post", f"workshops/tasks/{task.pk}/reports", data)["item"]
        again = self.api("post", f"workshops/tasks/{task.pk}/reports", data)["item"]
        self.assertEqual(first, again)
        self.assertEqual(ProductionReport.objects.count(), 1)
        task.refresh_from_db()
        self.task_command(task, "reports", operationIndex=0, quantity="6", workerUserId="production")
        for index in range(1, len(task.operations)):
            self.task_command(task, "reports", operationIndex=index, workerUserId="production")
        self.assertEqual(task.status, "done")
        result = self.task_command(task, "handoffs", decision="accept", recipientUserId="production")
        self.assertEqual(result["task"]["status"], "handed_off")
        line = ProductionLine.objects.get()
        self.assertEqual(line.completed_quantity, Decimal(10))
        self.assertEqual(line.qualified_quantity, Decimal(0))
        with patch("procurement_management_api.workshops.warehouse.prepare_publication", return_value={"ledgerId":str(self.ledger.pk), "companyId":"1"}):
            request = self.task_command(task, "warehouse-requests")
        self.assertEqual(request["status"], "pending_send")
        self.assertEqual(self.api("get", f"workshops/tasks/{task.pk}")["item"]["warehouseRequests"][0]["id"], request["id"])


    def test_cross_workshop_not_double_counted_and_rework_keeps_history(self):
        task, _ = self.issue(["sheet", "wood"])
        self.plan(task)
        successor = task.successors.get()
        self.finish(task)
        self.task_command(task, "handoffs", decision="rework", recipientUserId="production", reworkFrom=5, note="喷塑不合格")
        self.assertEqual(task.cycle, 2)
        self.assertEqual(task.reports.count(), 6)
        self.task_command(task, "reports", operationIndex=5, quantity="10", workerUserId="production")
        self.task_command(task, "handoffs", decision="accept", recipientUserId="production")
        self.assertEqual(task.handoffs.count(), 2)
        self.assertEqual(ProductionLine.objects.get().completed_quantity, 0)
        self.plan(successor)
        self.finish(successor)
        self.assertEqual(ProductionLine.objects.get().completed_quantity, 10)


    def test_external_authority_guard(self):
        from ..production.import_services import import_production
        from ..shared.errors import DomainError
        task, _ = self.issue()
        with self.assertRaises(DomainError) as exc:
            import_production(self.ctx(), {"id": task.production_line.order_id}, 1)
        self.assertEqual(exc.exception.code, "LOCAL_EXECUTION_AUTHORITY")


    def test_partial_order_stays_pending_until_all_its_parts_have_dates(self):
        order, _ = self.source()
        ProductionLine.objects.create(ledger=self.ledger, order=order, line_no=2, item=self.item, item_name="第二个部件", unit="件", quantity=10, created_by_user_id="manager")
        from .legacy_workshops import historical_order
        historical_order(order, order.disposition.bom_run_line.run.task_product, ['sheet'])
        first, second = WorkshopTask.objects.filter(procurement_task_id=order.task_id).order_by("sequence")
        self.plan(first)
        detail = self.api("get", f"workshops/tasks/{first.pk}")["item"]
        self.assertEqual(detail["scheduleState"], "full")
        self.assertEqual(detail["orderScheduleState"], "partial")
        self.assertEqual(detail["scope"], "current_pending")
        self.assertEqual(self.api("get", "workshops/board?workshop=sheet&scope=current_pending")["total"], 2)
        self.plan(second, start=timezone.now()+timedelta(days=2))
        detail = self.api("get", f"workshops/tasks/{first.pk}")["item"]
        self.assertEqual(detail["orderScheduleState"], "full")
        self.assertIsNotNone(detail["orderEstimatedFinish"])
        self.assertEqual(self.api("get", "workshops/board?workshop=sheet&scope=current_pending")["total"], 0)
        self.assertEqual(self.api("get", "workshops/board?workshop=sheet&scope=current_running")["total"], 2)


    def test_replay_cannot_reuse_operation_id_with_different_payload(self):
        task, _ = self.issue()
        self.plan(task)
        data = self.cmd(task, operationIndex=0, quantity="1", workerUserId="production")
        self.api("post", f"workshops/tasks/{task.pk}/reports", data)
        self.api("post", f"workshops/tasks/{task.pk}/reports", {**data, "quantity": "2"}, status=409)

    def test_warehouse_qualified_quantity_only_changes_from_valid_receipt(self):
        from ..shared.imports import import_snapshots
        from ..warehouse.models import WarehouseFeedback
        task, _ = self.issue(["wood"])
        self.plan(task)
        self.finish(task)
        self.task_command(task, "handoffs", decision="accept", recipientUserId="production")
        with patch("procurement_management_api.workshops.warehouse.prepare_publication", return_value={"ledgerId":str(self.ledger.pk), "companyId":"1"}):
            request = self.task_command(task, "warehouse-requests")
        self.assertEqual(ProductionLine.objects.get().qualified_quantity, 0)
        def receive(revision, qty):
            import_snapshots(self.ctx(), [{"kind": "warehouse", "key": "production:" + str(task.production_line_id), "revision": revision, "payload": {"ledgerId": str(self.ledger.pk), "kind": "production_receipt", "productionLineId": str(task.production_line_id), "sourceApp": "warehouse-management", "externalId": "WH-LOCAL", "receivedQuantity": "10", "inspectedQuantity": "10", "qualifiedQuantity": qty, "abnormalQuantity": "0", "status": "partial" if qty != "10" else "completed", "asOf": timezone.now().isoformat()}}], apply=True)
            return WarehouseFeedback.objects.get(is_current=True)
        old = receive(1, "4")
        new = receive(2, "10")
        self.api("post", f"workshops/warehouse-requests/{request['id']}/receipt", {"expectedVersion": request["version"], "operationId": str(uuid4()), "receiptId": str(old.pk)}, status=400)
        result = self.api("post", f"workshops/warehouse-requests/{request['id']}/receipt", {"expectedVersion": request["version"], "operationId": str(uuid4()), "receiptId": str(new.pk)})["item"]
        self.assertEqual(result["status"], "received")
        self.assertEqual(ProductionLine.objects.get().qualified_quantity, 10)
        receive(3, "4")
        request = self.api("get", f"workshops/tasks/{task.pk}")["item"]["warehouseRequests"][0]
        self.assertEqual(request["status"], "pending_receipt")
        self.assertTrue(request["receiptInvalidated"])
