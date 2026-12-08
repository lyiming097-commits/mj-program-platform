from copy import copy
from datetime import timedelta
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4

from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from . import test_workshop_aps as aps_fixture
from .base import ProcurementTests
from .sheet_fixtures import production_document
from .test_workshops import WorkshopFixtures
from ..assembly.models import AssemblySheet, AssemblySheetLine, AssemblyTarget
from ..workshops.aps.models import APSResource, APSMutex
from ..workshops.models import Workshop, WorkshopCommand, WorkshopTask
from ..workshops.process_models import MaterialProcessRoute, MaterialProcessStep, WorkshopExecutionStep
from ..workshops.process_routes import issue_context
from ..workshops.production_sheets.models import ProductionSheetExecution


class APSProductionSheetTests(WorkshopFixtures, ProcurementTests):
    create_plan = aps_fixture.APSTests.create_plan
    action = aps_fixture.APSTests.action

    def setUp(self):
        super().setUp()
        APSMutex.objects.get_or_create(key='shared')
        from ..workshops.aps.queries import CODES
        for code, name in CODES.items():
            APSResource.objects.get_or_create(code=code, defaults={'name': name, 'created_by_user_id': 'test'})
        self.setup_workshops()
        self.today = timezone.localdate()
        self.end = self.today + timedelta(days=14)

    def query(self, **data):
        return self.api('post', 'workshops/aps/production-sheets/query', data)

    def document_detail(self, sheet, kind='production', data=None):
        return self.api('get', f'workshops/aps/production-sheets/{kind}/{sheet.pk}', data)['item']

    def test_one_row_per_sheet_search_matches_whole_sheet_and_overlays_each_execution(self):
        first, _ = self.issue(['sheet', 'wood'])
        first.production_line.order.number = 'SCRW-SHARED'
        first.production_line.order.save()
        wood = WorkshopTask.objects.get(production_line=first.production_line, workshop__code='wood')
        line = copy(first.production_line)
        line.pk, line.line_no, line.item_code, line.quantity = uuid4(), 2, 'DETAIL-MATCH', Decimal('1.000001')
        line.save(force_insert=True)
        second = copy(first)
        second.pk, second.production_line, second.item_code = uuid4(), line, line.item_code
        second.quantity, second.scheduling_mode = line.quantity, 'operation'
        second.save(force_insert=True)
        WorkshopExecutionStep.objects.create(ledger=self.ledger, task=second, position=0, route_position=0,
            process_code='sheet_cut', name='下料', unit_hours='0.123456', created_by_user_id='manager')
        source = first.procurement_task
        sheet = production_document('X-MULTI', source, first.workshop,
            [(first.production_line, [first]), (line, [second])], issued_at=timezone.now())
        wood_sheet = production_document('X-WOOD', source, wood.workshop,
            [(wood.production_line, [wood])], issued_at=timezone.now())
        production_document('X-DRAFT', source, first.workshop, [(line, [])])
        legacy, _ = self.issue()
        waiting = copy(legacy.production_line)
        waiting.pk, waiting.line_no = uuid4(), 2
        waiting.save(force_insert=True)
        production_document('X-PARTIAL', legacy.procurement_task, first.workshop,
            [(legacy.production_line, [legacy]), (waiting, [])])

        self.assertEqual(self.query()['total'], 2)
        self.assertEqual({row['number'] for row in self.query(q='SCRW-SHARED')['items']}, {'X-MULTI', 'X-WOOD'})
        matched = self.query(q='DETAIL-MATCH')['items'][0]
        self.assertEqual((matched['id'], matched['lineCount']), (str(sheet.pk), 2))
        detail = self.document_detail(sheet)
        self.assertEqual(detail['lines'][1]['quantity'], '1.000001')
        self.assertEqual(detail['source']['sourceApp'], 'production-scheduling')
        self.assertEqual(self.document_detail(wood_sheet)['lines'][0]['executions'][0]['id'], str(wood.pk))

        plan = self.create_plan([{'taskId': second.pk, 'start': self.today, 'end': self.today,
                                  'priority': 2, 'locked': True}])
        self.assertEqual(self.query(q=sheet.number)['items'][0]['scheduleState'], 'none')
        row = self.query(q=sheet.number, planId=plan['id'], scheduleState='partial', locked='partial')['items'][0]
        self.assertEqual(row['priority'], 2)
        self.assertIsNone(row['remainingHours'])
        second.status = 'done'
        second.save(update_fields=['status'])
        row = self.query(q=sheet.number)['items'][0]
        self.assertEqual((row['completedLineCount'], row['executionState']), (1, 'running'))

    def test_assembly_and_cross_page_group_counts(self):
        first, product = self.issue()
        source = first.procurement_task
        when = timezone.now()
        for index in range(24):
            production_document(f'X-PAGE-{index}', source, first.workshop, [(first.production_line, [])], issued_at=when)
        workshop = Workshop.objects.get(code='assembly', ledger=self.ledger)
        assembly = AssemblySheet.objects.create(ledger=self.ledger, task=source, group=workshop.resources.first(),
            number='X-ASSEMBLY', status='issued', issued_at=when, document_date=self.today, task_type='standard',
            order_number=source.number, created_by_user_id='manager')
        target = AssemblyTarget.objects.create(ledger=self.ledger, task_product=product, name='隔离成品',
            unit='件', required_quantity=Decimal('10.000001'), created_by_user_id='manager')
        line = AssemblySheetLine.objects.create(ledger=self.ledger, sheet=assembly, target=target, due_date=self.end,
            quantity='10.000001', production_number='SCRW-ASSEMBLY',
            specification_snapshot={'code': 'ASSEMBLY-LOOKUP', 'name': '隔离成品', 'unit': '件'}, created_by_user_id='manager')
        task = WorkshopTask.objects.create(ledger=self.ledger, workshop=workshop, procurement_task=source,
            assembly_line=line, item_name='隔离成品', quantity='10.000001', unit='件', issued_at=when, created_by_user_id='manager')
        with CaptureQueriesContext(connection) as captured:
            page = self.query(page=2, group='order')
        self.assertLess(len(captured), 20)
        self.assertEqual((page['total'], page['groupMeta'][0]['total'], len(page['items'])), (25, 25, 5))
        self.assertEqual(self.query(q='ASSEMBLY-LOOKUP')['items'][0]['kind'], 'assembly')
        detail = self.document_detail(assembly, 'assembly')
        self.assertEqual(detail['lines'][0]['executions'][0]['id'], str(task.pk))
        self.api('get', f'workshops/aps/production-sheets/assembly/{assembly.pk}', user='outsider', status=403)


    def test_backfill_uses_verified_issue_records_and_can_rerun(self):
        first, _ = self.issue()
        line, source = first.production_line, first.procurement_task
        verified = production_document('X-VERIFIED', source, first.workshop, [(line, [])])
        changed = production_document('X-EDITED', source, first.workshop, [(line, [])])
        unproven = production_document('X-UNPROVEN', source, first.workshop, [(line, [])])
        task_id = str(first.pk)
        for sheet in (verified, changed, unproven):
            WorkshopCommand.objects.create(ledger=self.ledger, operation_id=uuid4(), signature='isolated',
                result={'sheetId': str(sheet.pk), 'taskIds': [task_id],
                        'sources': [{'id': str(line.order_id if sheet != unproven else uuid4()), 'taskIds': [task_id]}]},
                created_by_user_id='manager')
        changed.save()
        migration = import_module('production_scheduling_api.migrations.0005_production_sheet_execution')
        from django.db.migrations.executor import MigrationExecutor
        historical_apps = MigrationExecutor(connection).loader.project_state([('production_scheduling_api', '0005_production_sheet_execution')]).apps
        # The old operation only creates templates for enabled workshops. Avoid recreating
        # a dropped template table while testing its unrelated document recovery logic.
        self.ledger.enabled = False; self.ledger.save()
        for _ in range(2):
            migration.seed_and_recover_documents(historical_apps, SimpleNamespace(connection=connection))
        self.ledger.enabled = True; self.ledger.save()
        self.assertEqual(self.query()['total'], 1)
        self.assertEqual(self.query()['items'][0]['id'], str(verified.pk))
        self.assertEqual(ProductionSheetExecution.objects.count(), 1)

    def test_real_electronics_issuance_replay_capacity_report_and_handoff(self):
        order, product = self.source()
        route = MaterialProcessRoute.objects.create(item=self.item, unit='件', created_by_user_id='manager')
        MaterialProcessStep.objects.create(route=route, position=0, process_code='electronics',
            piece_work_hours='0.5', created_by_user_id='manager')
        source, line = product.task, order.lines.get()
        # Both rows must be associated before the document becomes visible.
        sibling = copy(line)
        sibling.pk, sibling.line_no = uuid4(), 2
        sibling.save(force_insert=True)
        electronics = Workshop.objects.get(code='electronics', ledger=self.ledger)
        sheet = production_document('X-ELECTRONICS', source, electronics, [(line, []), (sibling, [])])
        self.assertEqual(self.query()['total'], 0)
        routes = issue_context(order)
        payload = self.cmd(sheet, productionLineIds=[line.pk], sources=[{
            'sourceId': order.pk, 'expectedVersion': str(order.row_version), 'routeSignature': routes['routeSignature'],
            'routes': [{'lineId': row['lineId'], 'steps': [{'processCode': 'electronics'}]} for row in routes['routes']],
        }])
        path = f'workshops/production-sheets/{sheet.pk}/issue'
        issued = self.api('post', path, payload)['item']
        self.assertEqual(self.api('post', path, payload)['item'], issued)
        self.assertEqual(ProductionSheetExecution.objects.count(), 2)
        self.assertEqual(self.query(workshop='electronics')['items'][0]['remainingHours'], '10.000000')

        APSResource.objects.exclude(code='electronics').update(confirmed=True, staff=10, daily_hours=8, weekdays=list(range(7)))
        draft = self.create_plan()
        with self.settings(APS_AUTO_SCHEDULING_ENABLED=True):
            automatic = self.action(draft, 'auto')['item']
        self.assertEqual(len(automatic['items']), 0)
        self.assertTrue(all(row['reason'] == '车间产能尚未确认' for row in automatic['skipped']))
        task = WorkshopTask.objects.get(pk=issued['taskIds'][0])
        draft = self.create_plan([{'taskId': task.pk, 'start': self.today, 'end': self.today}])
        self.assertEqual(draft['validation'], {})
        resource = APSResource.objects.get(code='electronics')
        self.api('post', f'workshops/aps/resources/{resource.pk}', self.cmd(resource,
            staff=10, dailyHours='8', weekdays=list(range(7)), confirmed=True))
        draft = self.create_plan([{'taskId': task.pk, 'start': self.today, 'end': self.today}])
        self.assertEqual(self.action(draft, 'publish')['item']['status'], 'published')
        self.task_command(task, 'reports', operationIndex=0, quantity='10', workerUserId='production')
        self.task_command(task, 'handoffs', decision='accept', recipientUserId='production')
        self.assertEqual(self.document_detail(sheet)['completedLineCount'], 1)
