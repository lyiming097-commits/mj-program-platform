from decimal import Decimal
from uuid import uuid4
from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_production_feeding as feeding_fixtures
from ..workshops.models import WorkshopTask, ProductionReport
from ..warehouse_sync.reservations.models import WarehouseReservationOwner
from ..bom.models import BomRunLine
from ..bom.disposition_services import disposition_source


class WorkshopMaterialReadinessTests(WorkshopFixtures, ProcurementTests):
    material = feeding_fixtures.ProductionFeedingTests.material
    issue_body = feeding_fixtures.ProductionFeedingTests.issue_body

    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def assigned(self, codes=('sheet_cut',), quantity='8'):
        order, product = self.source()
        selection = self.material(order, product, quantity)
        result = self.issue_via_sheet(order.pk,
            self.issue_body(order, codes, feedingPlan=[selection]))['item']
        task = WorkshopTask.objects.get(pk=result['taskIds'][0])
        self.plan(task)
        return task, task.feeding_lines.get()

    def consume(self, line, quantity, *, rows=None, **overrides):
        owner = line.plan.owner
        owner.refresh_from_db()
        owner.facts = {**owner.facts, 'consumedQuantity': quantity,
            'productionConsumptions': rows if rows is not None else [{
                'taskId': str(line.task_id), 'feedingLineId': str(line.pk),
                'consumedQuantity': quantity}], **overrides}
        owner.save(update_fields=['facts'])

    def report(self, task, quantity=None, index=0, status=200):
        task.refresh_from_db()
        data = {'operationIndex': index, 'workerUserId': 'production'}
        if quantity is not None:
            data['quantity'] = quantity
        return self.api('post', f'workshops/tasks/{task.pk}/reports', self.cmd(task, **data), status=status)

    def test_historical_materials_without_assignment_still_block_reporting(self):
        order, product = self.source()
        self.material(order, product)
        from .legacy_workshops import historical_order
        issued = historical_order(order, product, ['sheet'])
        task = WorkshopTask.objects.get(pk=issued['taskIds'][0])
        self.plan(task)
        response = self.api('post', f'workshops/tasks/{task.pk}/reports',
            self.cmd(task, operationIndex=0, quantity='1', workerUserId='production'), status=409)
        self.assertEqual(response['code'], 'MATERIAL_NOT_READY')
        self.assertEqual(ProductionReport.objects.count(), 0)
        task.refresh_from_db()
        self.assertEqual(task.completed_quantity, 0)

    def test_reserved_or_ready_publication_is_not_actual_issue(self):
        task, line = self.assigned()
        task.feeding_publications.update(status='ready')
        self.consume(line, '0')
        response = self.report(task, '1', status=409)
        self.assertEqual(response['code'], 'MATERIAL_NOT_READY')
        detail = self.api('get', f'workshops/tasks/{task.pk}')['item']['materialReadiness']
        self.assertEqual(detail['state'], 'waiting')
        self.assertEqual(Decimal(detail['readyQuantity']), 0)
        self.assertEqual(task.reports.count(), 0)

    def test_other_task_or_other_feeding_line_cannot_supply_current_task(self):
        task, line = self.assigned()
        for task_id, line_id in ((str(uuid4()), str(line.pk)), (str(task.pk), str(uuid4()))):
            with self.subTest(task_id=task_id, line_id=line_id):
                self.consume(line, '8', rows=[{'taskId': task_id, 'feedingLineId': line_id, 'consumedQuantity': '8'}])
                self.assertEqual(self.report(task, '1', status=409)['code'], 'MATERIAL_NOT_READY')
        self.assertEqual(task.reports.count(), 0)

    def test_partial_actual_issues_limit_each_operation_and_default_quantity(self):
        task, line = self.assigned(('sheet_cut', 'sheet_weld'))
        self.consume(line, '3.2')
        self.assertEqual(self.report(task, '4.000001', status=409)['code'], 'MATERIAL_NOT_READY')
        first = self.report(task)['item']
        self.assertEqual(Decimal(first['report']['quantity']), 4)
        self.assertEqual(self.report(task, status=409)['code'], 'MATERIAL_NOT_READY')
        self.report(task, index=1)
        task.refresh_from_db()
        self.assertEqual(task.completed_quantity, 4)
        self.assertEqual(task.status, 'running')
        self.consume(line, '8')
        self.report(task)
        self.report(task, index=1)
        task.refresh_from_db()
        self.assertEqual(task.completed_quantity, 10)
        self.assertEqual(task.status, 'done')
        self.assertEqual(list(task.reports.values_list('quantity', flat=True)), [Decimal(4), Decimal(4), Decimal(6), Decimal(6)])

    def test_partial_actual_report_replay_does_not_spend_quota_twice(self):
        task, line = self.assigned()
        self.consume(line, '4')
        task.refresh_from_db()
        body = self.cmd(task, operationIndex=0, quantity='3', workerUserId='production')
        endpoint = f'workshops/tasks/{task.pk}/reports'
        first = self.api('post', endpoint, body)
        self.assertEqual(self.api('post', endpoint, body), first)
        self.assertEqual(task.reports.count(), 1)
        self.report(task, '3', status=409)
        self.assertEqual(task.reports.count(), 1)
        self.report(task, '2')
        self.assertEqual(task.reports.count(), 2)

    def test_multi_material_capacity_uses_least_available_input(self):
        order, product = self.source()
        first = self.material(order, product, '8')
        line = BomRunLine.objects.get(pk=first['runLineId'])
        line.pk, line.line_no, line.source_level_path, line.quantity = None, 3, '3', 5
        line.save()
        owner = WarehouseReservationOwner.objects.get(pk=first['ownerId'])
        owner.pk, owner.owner_key = None, 'bom:' + disposition_source(line)
        owner.save()
        second = {**first, 'ownerId': str(owner.pk), 'runLineId': str(line.pk), 'totalQuantity': '5'}
        result = self.issue_via_sheet(order.pk,
            self.issue_body(order, feedingPlan=[first, second]))['item']
        task = WorkshopTask.objects.get(pk=result['taskIds'][0])
        lines = list(task.feeding_lines.order_by('quantity'))
        self.consume(lines[0], '1')  # 1 / 5 * 10 = 2 products.
        self.consume(lines[1], '8')
        self.report(task, '2.000001', status=409)
        self.report(task)
        task.refresh_from_db()
        self.assertEqual(task.completed_quantity, 2)

    def test_missing_invalid_or_stale_facts_fail_closed(self):
        task, line = self.assigned()
        row = {'taskId': str(task.pk), 'feedingLineId': str(line.pk), 'consumedQuantity': '8'}
        invalid_rows = [None, {}, [{'taskId': str(task.pk)}], [row, row],
            *[[{**row, 'consumedQuantity': value}] for value in ('NaN', 'Infinity', '-1', '8.0000001', '9')]]
        for rows in invalid_rows:
            with self.subTest(rows=rows):
                self.consume(line, '8', productionConsumptions=rows)
                self.assertEqual(self.report(task, '1', status=409)['code'], 'MATERIAL_NOT_READY')
        WarehouseReservationOwner.objects.filter(pk=line.plan.owner_id).update(source_signature='changed')
        self.consume(line, '8')
        self.assertEqual(self.report(task, '1', status=409)['code'], 'MATERIAL_NOT_READY')
        self.assertFalse(task.reports.exists())

    def test_non_consuming_successor_obeys_predecessor_without_second_material_issue(self):
        task, line = self.assigned(('sheet_cut', 'wood'))
        successor = task.successors.get()
        self.consume(line, '8')
        self.report(successor, '1', status=409)
        self.report(task)
        self.task_command(task, 'handoffs', decision='accept', recipientUserId='production')
        self.report(successor)
        successor.refresh_from_db()
        self.assertEqual(successor.completed_quantity, 10)
        self.assertEqual(successor.feeding_lines.count(), 0)

    def test_material_assigned_to_another_production_object_cannot_unlock_empty_task(self):
        task, _ = self.assigned()
        order = task.production_line.order
        from ..production.models import ProductionLine
        from .legacy_workshops import historical_order
        ProductionLine.objects.create(ledger=self.ledger, order=order, line_no=2,
            item=self.item, item_name='其他生产部件', unit='件', quantity=10, created_by_user_id='manager')
        historical_order(order, order.disposition.bom_run_line.run.task_product, ['sheet'])
        other = WorkshopTask.objects.filter(production_line__order=order).exclude(production_line_id=task.production_line_id).get()
        self.assertEqual(self.report(other, '1', status=409)['code'], 'MATERIAL_NOT_READY')

    def test_six_decimal_capacity_rounds_down(self):
        task, line = self.assigned()
        self.consume(line, '0.000001')
        self.report(task, '0.000002', status=409)
        self.report(task, '0.000001')

    def test_historical_integer_task_defaults_to_whole_available_quantity(self):
        task, product = self.issue()
        selection = self.material(task.production_line.order, product)
        self.api('post', f'workshops/tasks/{task.pk}/feeding-plan', self.cmd(task, feedingPlan=[selection]))
        line = task.feeding_lines.get()
        self.consume(line, '3')
        result = self.report(task)['item']
        self.assertEqual(Decimal(result['report']['quantity']), 3)
        self.assertEqual(self.report(task, status=409)['code'], 'MATERIAL_NOT_READY')
