"""Temporary planning must not manufacture process or warehouse facts."""
from copy import deepcopy
from uuid import uuid4
from unittest.mock import patch
from django.test import TestCase, TransactionTestCase
from .test_task_handoff import ReceivedSheetFixture
from ..task_handoff.models import ReceivedProductionLine
from ..production_bridge.models import ProductionBridgeDelivery, ProductionIncomingBatch
from ..workshops.models import WorkshopTask, ProductionReport, ProductionHandoff
from ..workshops.process_models import WorkshopExecutionStep


class DeferredPreparationTests(ReceivedSheetFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.material = {'runLineId': str(uuid4()), 'quantity': '1.234567', 'sourcePath': '1.2.1', 'sourceKey': str(uuid4()),
                         'item': {'code': 'RAW', 'name': '板材', 'unit': '张'}}
        self.data['lines'][0]['materials'] = [self.material]
        self.receive()
        self.line = ReceivedProductionLine.objects.get()
        self.path = f'received-task-sheets/lines/{self.line.pk}/prepare'

    def generate(self):
        self.body = {'operationId': str(uuid4()), 'expectedVersion': 1,
                     'deferConfiguration': True, 'steps': [], 'materials': []}
        return self.api('post', self.path, self.body)['item']

    def configure(self, **changes):
        self.line.refresh_from_db()
        body = {'operationId': str(uuid4()), 'expectedVersion': self.line.row_version,
                'steps': [{'processCode': 'wood'}],
                'materials': [{'runLineId': self.material['runLineId'], 'routePosition': 0}], **changes}
        return self.api('post', self.path, body)['item']

    def test_no_route_creates_unmeasured_pending_task_once_and_keeps_materials(self):
        result = self.generate()
        self.assertEqual(self.api('post', self.path, self.body)['item'], result)
        self.api('post', self.path, {**self.body, 'operationId': str(uuid4())}, status=409)
        task = WorkshopTask.objects.get()
        self.assertEqual(task.workshop.code, 'wood')
        self.assertEqual(str(task.quantity), '10.000000')
        self.assertEqual(task.required_date.isoformat(), self.line.payload['dueDate'])
        self.assertEqual(task.operations, [])
        self.assertFalse(WorkshopExecutionStep.objects.exists())
        self.assertFalse(ProductionBridgeDelivery.objects.exists())
        pool = self.api('post', 'workshops/aps/gantt/pool/query', {'workshop': 'wood'})
        self.assertEqual(pool['total'], 1)
        row = pool['items'][0]
        self.assertTrue(row['preparationPending'])
        self.assertIsNone(row['remainingHours'])
        self.assertTrue(row['canSchedule'])
        self.assertIn('工艺／耗料工序待补齐', row['risks'])
        detail = self.api('get', f'workshops/tasks/{task.pk}')['item']
        self.assertEqual(detail['materialRequirements'][0]['requiredQuantity'], '1.234567')
        self.assertIsNone(detail['materialRequirements'][0]['taskId'])
        with patch('production_scheduling_api.material_availability.call') as remote:
            stock = self.api('get', f'workshops/tasks/{task.pk}/material-availability')['item']
        remote.assert_not_called()
        self.assertEqual(stock['state'], 'unlinked')
        self.assertIsNone(stock['items'][0]['consumedQuantity'])
        sheet = self.api('get', f'workshops/aps/production-sheets/production/{self.line.sheet_id}')['item']
        self.assertEqual(sheet['taskCount'], 1)
        self.assertEqual(sheet['pendingPreparationCount'], 1)
        self.assertTrue(sheet['lines'][0]['canPrepare'])
        self.assertEqual(self.api('post', 'workshops/aps/production-sheets/query', {})['total'], 1)

    def test_pending_task_can_be_manually_dated_but_all_execution_commands_are_blocked(self):
        self.generate()
        task = WorkshopTask.objects.get()
        self.api('post', f'workshops/tasks/{task.pk}/plan', {'operationId': str(uuid4()),
            'expectedVersion': task.row_version, 'plannedStart': self.due, 'plannedEnd': self.due})
        calendar = self.api('post', 'workshops/aps/gantt/calendar/query',
            {'workshop': 'wood', 'start': self.due, 'end': self.due})
        self.assertEqual(calendar['total'], 1)
        self.assertIsNone(calendar['items'][0]['remainingHours'])
        self.assertFalse(ProductionBridgeDelivery.objects.exists())
        task.refresh_from_db()
        with patch('production_scheduling_api.production_bridge.execution.call') as remote:
            for action, extra in [('reports', {'operationIndex': 0, 'quantity': '1', 'workerUserId': 'production'}),
                                  ('handoffs', {'decision': 'accept', 'recipientUserId': 'production'}),
                                  ('warehouse-requests', {})]:
                response = self.api('post', f'workshops/tasks/{task.pk}/{action}',
                    {'operationId': str(uuid4()), 'expectedVersion': task.row_version, **extra}, status=409)
                self.assertEqual(response['code'], 'EXECUTION_PREPARATION_REQUIRED')
        remote.assert_not_called()
        self.assertFalse(ProductionReport.objects.exists())
        self.assertFalse(ProductionHandoff.objects.exists())

    def test_later_configuration_archives_pending_without_double_count_and_carries_dates(self):
        self.generate()
        old = WorkshopTask.objects.get()
        self.api('post', f'workshops/tasks/{old.pk}/plan', {'operationId': str(uuid4()),
            'expectedVersion': old.row_version, 'plannedStart': self.due, 'plannedEnd': self.due})
        result = self.configure()
        self.assertEqual(result['replacedTaskIds'], [str(old.pk)])
        self.assertFalse(result['preparationPending'])
        old.refresh_from_db()
        self.assertEqual(old.status, 'cancelled')
        live = WorkshopTask.objects.exclude(status='cancelled').get()
        self.assertEqual(live.operations, ['木作'])
        self.assertEqual(live.plan_details['plannedStart'], self.due)
        self.assertFalse(live.plan_details.get('preparationPending'))
        self.assertEqual(ProductionIncomingBatch.objects.filter(status='active').count(), 1)
        self.assertEqual(ProductionBridgeDelivery.objects.filter(action='execution-register').count(), 1)
        self.assertEqual(self.api('post', 'workshops/aps/production-sheets/query', {})['total'], 1)
        result = self.api('post', 'workshops/aps/gantt/calendar/query',
            {'workshop': 'wood', 'start': self.due, 'end': self.due})
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['items'][0]['id'], str(live.pk))

    def test_failed_configuration_preserves_pending_task_atomically(self):
        self.generate()
        old = WorkshopTask.objects.get()
        self.line.refresh_from_db()
        self.api('post', self.path, {'operationId': str(uuid4()), 'expectedVersion': self.line.row_version,
            'steps': [{'processCode': 'wood'}], 'materials': []}, status=409)
        old.refresh_from_db()
        self.assertEqual(old.status, 'pending')
        self.assertEqual(ProductionIncomingBatch.objects.get().status, 'active')
        self.assertFalse(ProductionBridgeDelivery.objects.exists())

    def test_defer_flag_does_not_relax_unit_permissions_versions_or_regular_validation(self):
        self.api('post', self.path, {'operationId': str(uuid4()), 'expectedVersion': 1,
            'steps': [], 'materials': []}, status=400)
        self.api('post', self.path, {'operationId': str(uuid4()), 'expectedVersion': 1,
            'deferConfiguration': True, 'steps': [{'processCode': 'wood'}], 'materials': []}, status=400)
        data = {'operationId': str(uuid4()), 'expectedVersion': 1, 'deferConfiguration': True, 'steps': [], 'materials': []}
        self.api('post', self.path, data, user='outsider', status=403)
        self.api('post', self.path, {**data, 'expectedVersion': 5}, status=409)
        self.assertFalse(WorkshopTask.objects.exists())

    def test_pending_tasks_support_manual_publish_without_hours_approval(self):
        self.generate()
        task = WorkshopTask.objects.get()
        plan = self.api('post', 'workshops/aps/plans', {'operationId': str(uuid4()), 'name': '人工待配置排程',
            'start': self.due, 'end': self.due, 'items': [{'taskId': str(task.pk), 'start': self.due, 'end': self.due}]})['item']
        result = self.api('post', f"workshops/aps/plans/{plan['id']}/publish", {'operationId': str(uuid4()),
            'expectedVersion': plan['version'], 'reason': ''}, user='buyer')['item']
        self.assertEqual(result['validation'], {})
        self.assertFalse(result['requiresOverride'])
        self.assertEqual(result['status'], 'published')
        self.assertFalse(ProductionBridgeDelivery.objects.exists())

    def test_pending_batch_can_be_withdrawn_without_any_execution_or_stock_mapping(self):
        from ..task_handoff.ingress import dispatch
        self.generate()
        current = dispatch({'operationId': str(uuid4()), 'dispatchId': self.data['dispatchId']}, 'sheet-status')
        operation = str(uuid4())
        dispatch({'operationId': operation, 'dispatchId': self.data['dispatchId'], 'expectedState': current,
                  'reason': '撤回待配置任务', 'actor': {'userId': 'manager'}}, 'sheet-withdraw-prepare')
        dispatch({'operationId': str(uuid4()), 'dispatchId': self.data['dispatchId'],
                  'prepareOperationId': operation, 'materialProof': True}, 'sheet-withdraw-finalize')
        self.assertEqual(WorkshopTask.objects.get().status, 'cancelled')
        self.assertEqual(self.api('post', 'workshops/aps/gantt/pool/query', {})['total'], 0)
        self.assertFalse(ProductionBridgeDelivery.objects.exists())

    def test_electronics_and_assembly_use_received_workshop_without_inventing_steps(self):
        from ..task_handoff.ingress import dispatch
        from ..workshops.models import WorkshopResource
        for code in ('electronics', 'assembly'):
            data = deepcopy(self.data)
            data.update(operationId=str(uuid4()), dispatchId=str(uuid4()), sheetId=str(uuid4()),
                        kind='assembly' if code == 'assembly' else 'production')
            data['header'].update(workshop=code, number='X-'+code)
            data['lines'][0].update(sheetLineId=str(uuid4()), sourceId=str(uuid4()), sourceKey=code+':'+str(uuid4()), kind=data['kind'])
            result = dispatch(data)
            line = ReceivedProductionLine.objects.get(sheet_id=result['sheetId'])
            body = {'operationId': str(uuid4()), 'expectedVersion': 1, 'deferConfiguration': True, 'steps': [], 'materials': []}
            if code == 'assembly':
                group = WorkshopResource.objects.filter(workshop__code='assembly').first()
                group.enabled, group.staff = True, 1
                group.save(update_fields=['enabled', 'staff'])
                body['groupId'] = str(group.pk)
            self.api('post', f'received-task-sheets/lines/{line.pk}/prepare', body)
            pool = self.api('post', 'workshops/aps/gantt/pool/query', {'workshop': code})
            self.assertEqual(pool['total'], 1)
            self.assertTrue(pool['items'][0]['preparationPending'])
        self.assertFalse(WorkshopExecutionStep.objects.exists())


class DeferredPreparationConcurrencyTests(ReceivedSheetFixture, TransactionTestCase):
    def test_simultaneous_generation_keeps_one_pending_execution(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connection, connections
        from ..shared.errors import DomainError
        from ..task_handoff.preparation import prepare
        from ..workshops.aps.services import execute
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL concurrency')
        self.receive()
        line = ReceivedProductionLine.objects.get()
        barrier = Barrier(2)

        def generate(_):
            data = {'operationId': str(uuid4()), 'expectedVersion': 1,
                    'deferConfiguration': True, 'steps': [], 'materials': []}
            try:
                barrier.wait(timeout=10)
                ctx = self.ctx()
                return execute(ctx, 'prepare-received-line:'+str(line.pk), data, lambda: prepare(ctx, line.pk, data))
            except DomainError as error:
                return error.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(generate, range(2)))
        self.assertEqual(sum(isinstance(row, dict) for row in results), 1, results)
        self.assertEqual(WorkshopTask.objects.count(), 1)
        self.assertFalse(ProductionBridgeDelivery.objects.exists())
