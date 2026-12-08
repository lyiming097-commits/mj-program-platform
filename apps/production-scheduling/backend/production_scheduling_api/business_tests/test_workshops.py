from unittest.mock import patch
from uuid import uuid4
from decimal import Decimal
from datetime import timedelta
from django.utils import timezone
from .base import ProcurementTests
from ..bom.models import BomRun, BomRunLine, MaterialDisposition
from ..production.models import ProductionOrder, ProductionLine
from ..tasks.models import SourceProduct
from ..workshops.models import Workshop, WorkshopResource, WorkshopTask, ProductionReport


class WorkshopFixtures:
    def setup_workshops(self):
        # Base workshops are automatically installed.
        WorkshopResource.objects.filter(ledger=self.ledger).update(staff=1,enabled=True)

    def source(self):
        task = self.received_task()
        product = SourceProduct.objects.get(task_id=task["id"])
        product.supply = "make"
        product.save()
        run = BomRun.objects.create(ledger=self.ledger, task_product=product, run_no=1, source_signature="test", product_quantity=10, confirmed_at=timezone.now(), created_by_user_id="manager")
        line = BomRunLine.objects.create(ledger=self.ledger, run=run, line_no=1, item=self.item, item_name=self.item.name, unit="件", quantity=10, source_type="make", suggested_action="production", created_by_user_id="manager")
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
        self.task_command(task, 'plan', plannedStart=begin.isoformat(),
            plannedEnd=(begin + timedelta(days=1)).isoformat())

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

    def test_plan_permissions_versions_clear_dates_and_retired_endpoints(self):
        from django.urls import resolve, Resolver404
        task, _ = self.issue()
        path = f'workshops/tasks/{task.pk}/plan'
        data = self.cmd(task, plannedStart='2026-11-12', plannedEnd='2026-11-13')
        self.api('post', path, data, user='outsider', status=403)
        self.api('post', path, data)
        self.api('post', path, {**data, 'operationId':str(uuid4())}, status=409)
        task.refresh_from_db()
        self.assertEqual(task.status, 'scheduled')
        self.task_command(task, 'plan', plannedEnd=None)
        self.assertEqual(task.status, 'pending')
        self.assertEqual(task.plan_details['plannedStart'], '2026-11-12')
        detail = self.api('get', f'workshops/tasks/{task.pk}')['item']
        self.assertNotIn('schedules', detail)
        for endpoint in ('schedule', 'schedule-preview', 'lock', 'release'):
            with self.assertRaises(Resolver404):
                resolve(f'/api/production-scheduling/workshops/tasks/{task.pk}/{endpoint}')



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



    def test_extra_stock_only_source_and_filtered_reorder_keep_global_slots(self):
        first, _ = self.issue()
        order, product = self.source()
        disposition = order.disposition
        disposition.quantity, disposition.extra_stock_quantity = 0, 10
        disposition.save()
        from .legacy_workshops import historical_order
        result = historical_order(order, order.disposition.bom_run_line.run.task_product, ['sheet'])
        middle = WorkshopTask.objects.get(pk=result["taskIds"][0])
        last, _ = self.issue()
        self.assertEqual(middle.allocations.get().quantity, 10)
        self.assertEqual([first.sequence, middle.sequence, last.sequence], [0, 1, 2])
        workshop = first.workshop
        self.api("post", f"workshops/configurations/{workshop.pk}/reorder", self.cmd(workshop, taskIds=[str(last.pk), str(middle.pk)]))
        first.refresh_from_db()
        middle.refresh_from_db()
        last.refresh_from_db()
        self.assertEqual([first.sequence, middle.sequence, last.sequence], [0, 2, 1])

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

