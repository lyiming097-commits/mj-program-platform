"""Issued assembly receipts keep their own identity, quota and posted progress."""
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.utils import timezone

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_assembly as assembly_cases
from ..assembly.models import AssemblySheet
from ..assembly.services import totals
from ..shared.errors import DomainError
from ..workshops.models import WarehouseCollaboration, WorkshopCommand, WorkshopTask
from ..workshops.production_feedback import receive
from ..workshops.production_publications import payload
from ..workshops.progress import product_progress


class AssemblyWarehouseTests(WorkshopFixtures, ProcurementTests):
    draft = assembly_cases.AssemblyTests.draft
    dispatch_sheet = assembly_cases.AssemblyTests.dispatch

    def setUp(self):
        super().setUp()
        self.setup_workshops()
        part, self.product = self.issue(['wood'])
        self.finish(part)
        self.task_command(part, 'handoffs', decision='accept', recipientUserId='production')
        self.binding = {'ledgerId':str(self.ledger.pk), 'companyId':'17',
            'materials':{str(self.item.pk):{'unit':self.item.unit, 'materialId':'1'}}}

    def issued(self, quantity='10'):
        return self.dispatch_sheet(self.draft(self.product, quantity))['item']

    def publish(self, sheet, data=None, *, status=200, user='manager'):
        with patch('procurement_management_api.warehouse_sync.reservations.bindings.read_binding', return_value=self.binding):
            return self.api('post', f"assembly/sheets/{sheet['id']}/warehouse-dispatch",
                data or {'operationId':str(uuid4()), 'expectedVersion':sheet['version']}, status=status, user=user)

    def fact(self, row, *, posted='0', registered='10', revision=1, **overrides):
        return {'kind':'production_fact', 'key':str(row.task_id), 'revision':revision,
            'payload':{'taskId':str(row.task_id), 'companyId':'17', 'ledgerId':str(self.ledger.pk),
                'splitKey':row.task.assembly_line.target.split_key,
                'registeredQuantity':registered, 'receivedQuantity':registered, 'postedQuantity':posted,
                'asOf':timezone.now().isoformat(), 'documents':[], **overrides}}

    def test_issued_source_needs_no_schedule_report_or_handoff_and_replays_without_network(self):
        sheet = self.issued()
        data = {'operationId':str(uuid4()), 'expectedVersion':sheet['version']}
        result = self.publish(sheet, data)['item']
        with patch('procurement_management_api.assembly.warehouse_dispatch.prepare', side_effect=AssertionError('replay called remote binding')):
            self.assertEqual(self.publish(sheet, data)['item'], result)
        task = WorkshopTask.objects.get(assembly_line__sheet_id=sheet['id'])
        self.assertEqual(task.plan_details, {})
        self.assertEqual((task.completed_quantity, task.handed_quantity), (0, 0))
        self.assertFalse(task.reports.exists())
        self.assertFalse(task.handoffs.exists())
        source = payload(task.warehouse_requests.get())
        self.assertEqual(source['receiptBasis'], 'assembly_issued')
        self.assertEqual(Decimal(source['receivableQuantity']), 10)
        self.assertEqual(Decimal(source['qualifiedQuantity']), 0)
        self.assertEqual(WarehouseCollaboration.objects.count(), 1)
        self.assertFalse(result['warehouseDispatch']['canDispatch'])

    def test_only_posted_facts_advance_all_assembly_projections_and_timing(self):
        sheet = self.issued()
        self.publish(sheet)
        row = WarehouseCollaboration.objects.get()
        for revision, posted, ratio in [(1, '0', '0'), (2, '4', '0.4'), (3, '10', '1')]:
            message = self.fact(row, posted=posted, revision=revision)
            receive(message)
            receive(message)
            facts = product_progress(self.product)
            self.assertEqual(Decimal(facts['assemblyQuantity']), Decimal(posted))
            self.assertEqual(Decimal(facts['ratios']['assembly']), Decimal(ratio))
            self.assertEqual(Decimal(totals(row.task.assembly_line.target)['assembled']), Decimal(posted))
            detail = self.api('get', f'tasks/{self.product.task_id}/execution-detail')['item']['taskFlow']
            self.assertEqual(Decimal(detail['assemblyExecutions'][0]['completedQuantity']), Decimal(posted))
            self.assertEqual(bool(detail['assemblyExecutions'][0]['actualDeliveryAt']), Decimal(posted) > 0)
            self.assertEqual(Decimal(detail['assemblySheets'][0]['warehouseDispatch']['lines'][0]['postedQuantity']), Decimal(posted))
        row.task.refresh_from_db()
        self.assertEqual(row.task.completed_quantity, 0)
        self.assertEqual(row.task.handed_quantity, 0)
        self.assertFalse(row.task.reports.exists())
        from ..settings.models import ProcurementNodePlan
        plan = ProcurementNodePlan.objects.get(object_id=self.product.task_id, node_key='assembly')
        self.assertEqual(plan.completed_at, timezone.datetime.fromisoformat(message['payload']['asOf']))

    def test_distinct_sheets_do_not_share_posted_quantity(self):
        first, second = self.issued('4'), self.issued('6')
        self.publish(first)
        self.publish(second)
        rows = list(WarehouseCollaboration.objects.select_related('task__assembly_line__target').order_by('quantity'))
        receive(self.fact(rows[0], posted='4', registered='4'))
        from ..workshops.receipt_progress import completed_quantity
        self.assertEqual(completed_quantity(rows[0].task), 4)
        self.assertEqual(completed_quantity(rows[1].task), 0)
        self.assertEqual(Decimal(product_progress(self.product)['assemblyQuantity']), 4)
        receive(self.fact(rows[1], posted='6', registered='6'))
        self.assertEqual(Decimal(product_progress(self.product)['assemblyQuantity']), 10)

    def test_permissions_status_version_mapping_and_ledger_are_checked(self):
        draft = self.draft(self.product)
        self.publish(draft, status=409)
        sheet = self.dispatch_sheet(draft)['item']
        self.publish(sheet, user='outsider', status=403)
        self.publish(sheet, {'operationId':str(uuid4()), 'expectedVersion':'999'}, status=409)
        self.binding['materials'] = {}
        self.assertEqual(self.publish(sheet, status=409)['code'], 'WAREHOUSE_MATERIAL_UNBOUND')
        self.assertFalse(WarehouseCollaboration.objects.exists())
        self.binding['ledgerId'] = str(self.other.pk)
        self.publish(sheet, status=409)
        self.assertFalse(WarehouseCollaboration.objects.exists())
        self.binding['ledgerId'] = str(self.ledger.pk)
        self.binding['materials'] = {str(self.item.pk):{'unit':self.item.unit}}
        self.publish(sheet, user='production')

    def test_direct_receipt_blocks_local_report_and_handoff(self):
        sheet = self.issued()
        self.publish(sheet)
        task = WorkshopTask.objects.get(assembly_line__sheet_id=sheet['id'])
        for action, values in [('reports', {'operationIndex':0, 'quantity':'1', 'workerUserId':'production', 'wageMode':'piece'}),
                               ('handoffs', {'decision':'accept', 'recipientUserId':'production'})]:
            result = self.api('post', f'workshops/tasks/{task.pk}/{action}', self.cmd(task, **values), status=409)
            self.assertEqual(result['code'], 'ASSEMBLY_WAREHOUSE_EXECUTION')

    def test_existing_workshop_execution_is_not_converted(self):
        sheet = self.issued()
        task = WorkshopTask.objects.get(assembly_line__sheet_id=sheet['id'])
        self.task_command(task, 'reports', operationIndex=0, quantity='1', workerUserId='production', wageMode='piece')
        self.publish(sheet, status=409)
        self.assertFalse(WarehouseCollaboration.objects.exists())

    def test_failed_multi_line_publication_rolls_back_every_source_and_command(self):
        sheet = self.issued()
        from ..assembly.models import AssemblyTarget, AssemblySheetLine
        first = WorkshopTask.objects.get(assembly_line__sheet_id=sheet['id'])
        target = AssemblyTarget.objects.create(ledger=self.ledger, task_product=self.product, split_key='second',
            name=self.item.name, item_code=self.item.code, unit='件', required_quantity=10, created_by_user_id='manager')
        line = AssemblySheetLine.objects.create(ledger=self.ledger, sheet_id=sheet['id'], target=target,
            quantity=10, due_date=self.due, created_by_user_id='manager')
        WorkshopTask.objects.create(ledger=self.ledger, workshop=first.workshop, procurement_task=self.product.task,
            assembly_line=line, quantity=10, item_name=self.item.name, item_code=self.item.code, unit='件',
            operations=['装配'], operation_totals=['0'], issued_at=timezone.now(), created_by_user_id='manager')
        from ..workshops.production_publications import require_assembly_quota
        calls = []
        def quota(task):
            calls.append(task.pk)
            if len(calls) == 2:
                raise DomainError('额度不足', status=409)
            require_assembly_quota(task)
        operation = {'operationId':str(uuid4()), 'expectedVersion':sheet['version']}
        with patch('procurement_management_api.workshops.production_publications.require_assembly_quota', side_effect=quota):
            self.publish(sheet, operation, status=409)
        self.assertEqual(len(calls), 2)
        self.assertFalse(WarehouseCollaboration.objects.exists())
        self.assertFalse(WorkshopCommand.objects.filter(operation_id=operation['operationId']).exists())
        self.assertEqual(str(AssemblySheet.objects.get(pk=sheet['id']).row_version), sheet['version'])

    def test_over_receipt_or_wrong_company_cannot_change_progress(self):
        self.publish(self.issued())
        row = WarehouseCollaboration.objects.get()
        for message in [self.fact(row, registered='11'), self.fact(row, companyId='other'), self.fact(row, splitKey='other')]:
            with self.assertRaises(DomainError):
                receive(message)
        row.refresh_from_db()
        self.assertNotIn('facts', row.warehouse_snapshot)
