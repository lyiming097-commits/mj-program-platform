from copy import deepcopy
from copy import copy
from datetime import date
from io import BytesIO
from unittest.mock import patch
from urllib.parse import unquote
from uuid import uuid4

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from openpyxl import load_workbook

from .base import ProcurementTests
from .sheet_fixtures import production_document
from . import test_production_task_sheets as legacy_export_tests
from .test_task_handoff import ReceivedSheetFixture
from .test_workshops import WorkshopFixtures
from ..assembly.models import AssemblySheet, AssemblySheetLine, AssemblyTarget
from ..task_handoff.ingress import dispatch
from ..task_handoff.models import ReceivedProductionLine
from ..workshops.models import Workshop, WorkshopTask
from ..workshops.production_sheets.models import ProductionTaskSheetLine


class ExportAssertions:
    download = legacy_export_tests.ProductionTaskSheetTests.download

    def export(self, sheet, kind='production', **kwargs):
        return self.download(f'workshops/aps/production-sheets/{kind}/{sheet.pk}/export', **kwargs)

    def workbook(self, sheet, kind='production'):
        with CaptureQueriesContext(connection) as queries:
            response = self.export(sheet, kind)
        self.assertFalse(any(q['sql'].lstrip().split()[0].upper() in
                             {'INSERT', 'UPDATE', 'DELETE'} for q in queries), queries.captured_queries)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(response['Content-Type'],
                         'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        return load_workbook(BytesIO(response.content)).active


class LocalSheetExportTests(ExportAssertions, WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()
        self.task, self.product = self.issue()

    def sheet(self, code='sheet', issued=True):
        return production_document('X-EXPORT-' + code, self.task.procurement_task,
            Workshop.objects.get(ledger=self.ledger, code=code), [(self.task.production_line, [])],
            issued_at=timezone.now() if issued else None)

    def test_four_workshop_templates_frozen_values_precision_dates_and_formula_protection(self):
        for code in ('sheet', 'wood', 'assembly', 'electronics'):
            with self.subTest(workshop=code):
                sheet = self.sheet(code)
                sheet.notes = '=说明\n' + '较长生产说明' * 80
                sheet.contract_name = '=合同'
                sheet.save()
                line = sheet.lines.get()
                line.quantity, line.item_name, line.remark = '10.000001', '=冻结品名', '=备注\n多行'
                line.arrival_date, line.due_date = date(2026, 12, 1), date(2026, 12, 10)
                line.save()
                self.task.production_line.item_name = '不应重新读取的现物料'
                self.task.production_line.save()
                page = self.workbook(sheet)
                self.assertEqual(page['D8'].value, '=冻结品名')
                self.assertEqual(page['D8'].data_type, 's')
                self.assertTrue(page['D8'].alignment.wrap_text)
                self.assertEqual(page['G8'].value, 10.000001)
                self.assertEqual(page['G8'].number_format, '0.######')
                self.assertEqual(page['H8'].value.date(), date(2026, 12, 1))
                self.assertEqual(page['J8'].value.date(), date(2026, 12, 10))
                self.assertEqual(page['H8'].number_format, 'yyyy/m/d')
                self.assertTrue(all(cell.data_type != 'f' for row in page for cell in row))
                self.assertIn('生产任务单-', unquote(self.export(sheet)['Content-Disposition']))

    def test_local_assembly_uses_saved_specification_and_blank_arrival(self):
        workshop = Workshop.objects.get(ledger=self.ledger, code='assembly')
        sheet = AssemblySheet.objects.create(ledger=self.ledger, task=self.task.procurement_task,
            group=workshop.resources.first(), number='X-LOCAL-ASSEMBLY', status='issued', issued_at=timezone.now(),
            document_date=date(2026, 11, 24), contract_name='装配合同', order_number='ORDER',
            leader_name='组长', compiler_name='编制人', task_type='custom', purposes=['常规备库'],
            notes='装配说明', created_by_user_id='manager')
        target = AssemblyTarget.objects.create(ledger=self.ledger, task_product=self.product,
            name='之后可变化的目标', unit='件', required_quantity='10.000001', created_by_user_id='manager')
        AssemblySheetLine.objects.create(ledger=self.ledger, sheet=sheet, target=target,
            specification_snapshot={'code':'FROZEN', 'name':'冻结装配品', 'model':'=型号', 'unit':'件'},
            quantity='10.000001', production_number='SCRW-FROZEN', due_date=date(2026, 12, 10),
            created_by_user_id='manager')
        page = self.workbook(sheet, 'assembly')
        self.assertEqual((page['C8'].value, page['D8'].value), ('FROZEN', '冻结装配品'))
        self.assertIsNone(page['H8'].value)
        self.assertEqual(page['I8'].value, 'SCRW-FROZEN')
        self.assertIn('☑', page['H2'].value)

    def test_detail_scope_draft_wrong_kind_and_non_whitelisted_access(self):
        sheet = self.sheet()
        self.export(sheet, user='outsider', status=403)
        self.export(sheet, user='', status=401)
        self.export(sheet, kind='assembly', status=404)
        self.export(self.sheet('wood', issued=False), status=404)
        self.ledger.enabled = False
        self.ledger.save()
        self.export(sheet, status=404)

    def test_export_query_count_is_constant_and_does_not_project_execution_or_stock(self):
        sheet = self.sheet()
        with (patch('production_scheduling_api.workshops.aps.task_list.facts', side_effect=AssertionError('projection')),
              patch('production_scheduling_api.material_availability.requirements_for_tasks', side_effect=AssertionError('materials'))):
            with CaptureQueriesContext(connection) as one:
                self.export(sheet)
            original = sheet.lines.get()
            for n in range(2, 42):
                source = copy(original.production_line)
                source.pk, source.line_no = uuid4(), n
                source.save(force_insert=True)
                ProductionTaskSheetLine.objects.create(ledger=self.ledger, sheet=sheet,
                    production_line=source, line_no=n, item=self.item,
                    item_code=f'LINE-{n}', item_name='冻结明细', unit='件', quantity='0.000001',
                    due_date=original.due_date, created_by_user_id='manager')
            with CaptureQueriesContext(connection) as many:
                page = load_workbook(BytesIO(self.export(sheet).content)).active
        self.assertEqual(len(one), len(many))
        self.assertEqual(page['C48'].value, 'LINE-41')


class ReceivedSheetExportTests(ExportAssertions, ReceivedSheetFixture, TestCase):
    def test_unprepared_received_sheets_all_workshops_and_assembly(self):
        for n, code in enumerate(('sheet', 'wood', 'assembly', 'electronics')):
            data = deepcopy(self.data)
            data.update(sheetId=str(uuid4()), operationId=str(uuid4()), dispatchId=str(uuid4()),
                        kind='assembly' if code=='assembly' else 'production')
            data['header'].update(number='X-RECEIVED-'+code, workshop=code)
            data['lines'][0].update(sheetLineId=str(uuid4()), sourceKey='production:'+str(uuid4()),
                kind=data['kind'], quantity='0.000001', arrivalDate=None)
            data['lines'][0]['item']['name'] = '=未配工艺的冻结物料'
            result = dispatch(data)
            from ..task_handoff.models import ReceivedProductionSheet
            sheet = ReceivedProductionSheet.objects.get(pk=result['sheetId'])
            page = self.workbook(sheet, data['kind'])
            self.assertEqual(page['D8'].value, '=未配工艺的冻结物料')
            self.assertEqual(page['G8'].value, 0.000001)
            self.assertIsNone(page['H8'].value)
            self.assertEqual(page['J8'].value.date().isoformat(), self.due)
            self.export(sheet, data['kind'], user='outsider', status=403)
        self.assertFalse(WorkshopTask.objects.exists())

    def test_multiple_dispatches_export_all_active_received_lines_in_order(self):
        result = self.receive()
        data = deepcopy(self.data)
        data.update(operationId=str(uuid4()), dispatchId=str(uuid4()))
        data['lines'][0].update(sheetLineId=str(uuid4()), sourceKey='production:'+str(uuid4()),
            lineNo=2, productionNumber='SCRW-SECOND', quantity='2.123456', arrivalDate='2026-12-03')
        dispatch(data)
        data.update(operationId=str(uuid4()), dispatchId=str(uuid4()))
        data['lines'][0].update(sheetLineId=str(uuid4()), sourceKey='production:'+str(uuid4()),
                               lineNo=3, productionNumber='SCRW-WITHDRAWN')
        dispatch(data)
        ReceivedProductionLine.objects.filter(line_no=3).update(active=False)
        from ..task_handoff.models import ReceivedProductionSheet
        sheet = ReceivedProductionSheet.objects.get(pk=result['sheetId'])
        page = self.workbook(sheet)
        self.assertEqual(page['I8'].value, 'SCRW-TEST')
        self.assertEqual(page['I9'].value, 'SCRW-SECOND')
        self.assertEqual(page['G9'].value, 2.123456)
        self.assertEqual(page['H9'].value.date(), date(2026, 12, 3))
        self.assertNotIn('SCRW-WITHDRAWN', [cell.value for row in page for cell in row])
        ReceivedProductionLine.objects.update(active=False)
        self.export(sheet, status=404)


class SheetExportTransactionTests(ExportAssertions, ReceivedSheetFixture, TransactionTestCase):
    def test_document_read_uses_repeatable_read_read_only_transaction(self):
        from ..task_handoff.models import ReceivedProductionSheet
        from ..workshops.aps.sheet_export import document
        result = self.receive()
        sheet = ReceivedProductionSheet.objects.get(pk=result['sheetId'])

        def inspect(*args):
            self.assertTrue(connection.in_atomic_block)
            if connection.vendor == 'postgresql':
                with connection.cursor() as cursor:
                    cursor.execute('SHOW transaction_isolation')
                    self.assertEqual(cursor.fetchone()[0], 'repeatable read')
                    cursor.execute('SHOW transaction_read_only')
                    self.assertEqual(cursor.fetchone()[0], 'on')
            return document(*args)

        with patch('production_scheduling_api.workshops.aps.sheet_export.document', side_effect=inspect):
            self.workbook(sheet)
