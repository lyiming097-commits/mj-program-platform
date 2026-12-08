from io import BytesIO
from uuid import uuid4
from datetime import date
from zipfile import ZipFile
from unittest.mock import patch
from django.db import transaction
from django.urls import resolve
from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from .base import ProcurementTests, PREFIX
from .test_workshops import WorkshopFixtures
from ..documents.production_excel import render
from ..production.models import ProductionLine
from ..shared.errors import DomainError
from ..tasks.models import ProductionSource
from ..workshops.models import WorkshopTask
from ..workshops.production_sheets.models import ProductionTaskSheet
from ..workshops.production_sheets.services import save
from ..workshops.production_sheets.serializers import Save


class ProductionTaskSheetTests(WorkshopFixtures, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.setup_workshops()
        self.execution, self.product = self.issue(['sheet'])
        self.order = self.product.task

    def payload(self, **changes):
        self.order.refresh_from_db()
        result = {**self.cmd(self.order), 'ledgerId': str(self.ledger.pk), 'taskId': str(self.order.pk),
            'workshop': 'sheet', 'documentDate': '2026-11-10', 'contractName': '=合同-001',
            'orderNumber': self.order.number, 'leaderUserId': 'production', 'compilerUserId': 'manager',
            'taskType': 'custom', 'purposes': ['发货生产'], 'notes': '补充说明',
            'lines': [{'productionLineId': str(self.execution.production_line_id), 'levelPath': '1.1',
                       'dueDate': self.due, 'arrivalDate': None, 'remark': '生产备注'}]}
        return {**result, **changes}

    def candidate_path(self, **changes):
        data = {'ledgerId': self.ledger.pk, 'taskId': self.order.pk, 'workshop': 'sheet', **changes}
        return 'workshops/production-sheet-candidates?' + '&'.join(f'{key}={value}' for key, value in data.items())

    def download(self, path, user='manager', status=200):
        request = self.factory.get(PREFIX + path)
        request.auth_user_id = user
        request.auth_can_use_system_admin = user != 'outsider'
        match = resolve(request.path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, status)
        return response

    def test_save_replay_snapshot_edit_and_export_do_not_advance_execution(self):
        data = self.payload()
        before = (self.execution.status, self.execution.row_version, self.order.row_version)
        sheet = self.api('post', 'workshops/production-sheets', data)['item']
        self.assertEqual(sheet, self.api('post', 'workshops/production-sheets', data)['item'])
        self.assertEqual(ProductionTaskSheet.objects.count(), 1)
        self.assertEqual(sheet['lines'][0]['quantity'], '10.000000')
        self.assertEqual(sheet['lines'][0]['levelPath'], '1.1')
        source = self.execution.production_line
        source.item_name = '后续物料名称'
        source.save()
        response = self.download(f"workshops/production-sheets/{sheet['id']}/export")
        book = load_workbook(BytesIO(response.content))
        page = book.active
        self.assertEqual(page['D8'].value, self.item.name)
        self.assertEqual(page['A4'].data_type, 's')
        self.assertEqual(page['A4'].value, '合同名称：=合同-001')
        self.assertEqual(page['C3'].value.date(), date(2026, 11, 10))
        self.assertIn('☑', page['H2'].value)
        self.assertIsNone(page['H8'].value)
        self.assertEqual(page['I8'].value, self.execution.production_line.order.number)
        self.assertIn("filename*=UTF-8''", response['Content-Disposition'])
        changed = self.payload(expectedVersion=sheet['version'], notes='修改后的说明')
        edited = self.api('post', f"workshops/production-sheets/{sheet['id']}", changed)['item']
        self.assertEqual(edited['number'], sheet['number'])
        self.assertEqual(edited['notes'], '修改后的说明')
        self.assertEqual(edited['lines'][0]['itemName'], '后续物料名称')
        self.api('post', f"workshops/production-sheets/{sheet['id']}", {**changed, 'operationId': str(uuid4())}, status=409)
        self.execution.refresh_from_db(); self.order.refresh_from_db()
        self.assertEqual((self.execution.status, self.execution.row_version, self.order.row_version), before)

    def test_saved_arrival_date_is_preserved_in_export(self):
        data = self.payload()
        data['lines'][0]['arrivalDate'] = '2026-11-11'
        sheet = self.api('post', 'workshops/production-sheets', data)['item']
        self.assertEqual(sheet['lines'][0]['arrivalDate'], '2026-11-11')
        response = self.download(f"workshops/production-sheets/{sheet['id']}/export")
        page = load_workbook(BytesIO(response.content)).active
        self.assertEqual(page['H8'].value.date(), date(2026, 11, 11))
        self.assertTrue(page['H8'].alignment.shrinkToFit)
        self.assertFalse(page['H8'].alignment.wrapText)

    def test_candidates_deduplicate_segments_and_ignore_cancelled_history(self):
        for segment, status in [(1, 'pending'), (2, 'cancelled')]:
            WorkshopTask.objects.create(ledger=self.ledger, workshop=self.execution.workshop,
                procurement_task=self.order, production_line=self.execution.production_line,
                item_name=self.item.name, unit='件', quantity=10, issued_at=self.execution.issued_at,
                scheduling_mode='operation', route_segment=segment, status=status, created_by_user_id='manager')
        result = self.api('get', self.candidate_path())['item']
        self.assertEqual(len(result['lines']), 1)
        self.assertEqual(result['lines'][0]['quantity'], '10.000000')
        self.assertEqual(self.api('get', self.candidate_path(workshop='wood'))['item']['lines'], [])
        second = ProductionLine.objects.create(ledger=self.ledger,
            order=self.execution.production_line.order, line_no=2, item=self.item,
            item_code=self.item.code, item_name=self.item.name, unit='件', quantity=3,
            created_by_user_id='manager')
        WorkshopTask.objects.create(ledger=self.ledger, workshop=self.execution.workshop,
            procurement_task=self.order, production_line=second, item_name=self.item.name,
            unit='件', quantity=3, issued_at=self.execution.issued_at,
            scheduling_mode='operation', created_by_user_id='manager')
        rows = self.api('get', self.candidate_path())['item']['lines']
        self.assertEqual([row['quantity'] for row in rows], ['10.000000', '3.000000'])
        data = self.payload(lines=[{'productionLineId': row['productionLineId'],
            'dueDate': self.due} for row in rows])
        saved = self.api('post', 'workshops/production-sheets', data)['item']
        self.assertEqual([row['quantity'] for row in saved['lines']], ['10.000000', '3.000000'])

    def test_create_uses_locked_order_version_instead_of_stale_request_object(self):
        serializer = Save(data=self.payload())
        serializer.is_valid(raise_exception=True)
        ProductionSource.objects.filter(pk=self.order.pk).update(row_version=self.order.row_version + 1)
        with transaction.atomic():
            with self.assertRaises(DomainError) as error:
                save(self.ctx(), self.order, serializer.validated_data)
        self.assertEqual(error.exception.status, 409)
        self.assertEqual(ProductionTaskSheet.objects.count(), 0)

    def test_permissions_ledger_personnel_sources_and_required_fields(self):
        self.api('get', self.candidate_path(ledgerId=self.other.pk))
        self.api('post', 'workshops/production-sheets', self.payload(ledgerId=str(self.other.pk)), status=404)
        self.api('post', 'workshops/production-sheets', self.payload(), user='outsider', status=403)
        self.api('post', 'workshops/production-sheets', self.payload(leaderUserId='missing'), status=400)
        self.api('post', 'workshops/production-sheets', self.payload(workshop='wood'), status=409)
        self.api('post', 'workshops/production-sheets', self.payload(documentDate=''), status=400)
        data = self.payload(); data['lines'].append(data['lines'][0].copy())
        self.api('post', 'workshops/production-sheets', data, status=400)
        sheet = self.api('post', 'workshops/production-sheets', self.payload(), user='production')['item']
        self.download(f"workshops/production-sheets/{sheet['id']}/export", user='outsider', status=403)
        self.assertEqual(ProductionTaskSheet.objects.count(), 1)

    def test_sheet_save_derives_workspace_from_task_without_ledger_input(self):
        payload=self.payload()
        payload.pop('ledgerId')
        sheet=self.api('post','workshops/production-sheets',payload)['item']
        self.assertEqual(sheet['taskId'],str(self.order.pk))
        self.assertEqual(sheet['ledgerId'],str(self.ledger.pk))

    def test_failed_edit_rolls_back_header_lines_and_idempotency_record(self):
        sheet = self.api('post', 'workshops/production-sheets', self.payload())['item']
        payload = self.payload(expectedVersion=sheet['version'], notes='不应保存')
        with patch('production_scheduling_api.workshops.production_sheets.services.log', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):
                self.api('post', f"workshops/production-sheets/{sheet['id']}", payload)
        self.assertEqual(self.api('get', f"workshops/production-sheets/{sheet['id']}")['item'], sheet)
        self.assertEqual(self.api('post', f"workshops/production-sheets/{sheet['id']}", payload)['item']['notes'], '不应保存')


class ProductionExcelTests(WorkshopFixtures, ProcurementTests):
    def document(self, workshop, count=1):
        return {'number':'X-TEST', 'workshop':workshop, 'documentDate':'2026-11-10',
            'contractName':'测试合同', 'orderNumber':'ORDER-1', 'leaderName':'组长', 'compilerName':'制单人',
            'taskType':'standard', 'purposes':['常规备库'], 'notes':'其他说明\n第二行',
            'lines':[{'itemCode':f'CODE-{index}', 'itemName':'长产品名称' * 10, 'model':'=SUM(1,2)',
                'unit':'件', 'quantity':'1234567890123456.123456', 'levelPath':'1.1',
                'arrivalDate':None, 'dueDate':'2026-11-20', 'productionNumber':'SC-1', 'remark':f'备注{index}'} for index in range(count)]}

    def test_assembly_standard_fields_and_legacy_order_purpose(self):
        document = self.document('assembly')
        document.update(taskType='sample', purposes=['订单生产', '销售预订单'])
        sheet = load_workbook(BytesIO(render(document))).active
        self.assertEqual([sheet.cell(7, column).value for column in range(1, 12)],
            ['序', '层次', '货品编码', '品名', '型号', '单位', '订单数量', '到料时间', '生产任务单号', '纳期', '备注'])
        self.assertEqual(sheet['A5'].value, '☑ 发货生产')
        self.assertEqual(sheet['F5'].value, '☐ 常规备库')
        self.assertEqual(sheet['J5'].value, '☑ 销售预订单')
        self.assertEqual(sheet['K2'].value, '☑ 样品')
        self.assertEqual(sheet['A12'].value, '其他说明')
        self.assertEqual(sheet['D12'].value, document['notes'])
        self.assertEqual(sheet.max_row, 14)
        self.assertEqual(sheet['A9'].value, 2)
        self.assertEqual(sheet['A11'].value, 4)
        self.assertEqual(sheet.column_dimensions['D'].width, 30.1083333333333)
        self.assertIn('A12:C14', sheet.merged_cells)
        self.assertIn('D12:K14', sheet.merged_cells)

    def test_filled_dates_fit_standard_columns_and_unfilled_arrivals_stay_blank(self):
        for code in ['sheet', 'wood', 'assembly']:
            with self.subTest(code=code):
                document = self.document(code, 30)
                for index, line in enumerate(document['lines']):
                    line['arrivalDate'] = '2026-11-11' if index % 2 == 0 else None
                    line['dueDate'] = '2026-12-31'
                sheet = load_workbook(BytesIO(render(document))).active
                for index in range(30):
                    arrival, due = sheet.cell(8 + index, 8), sheet.cell(8 + index, 10)
                    if index % 2 == 0:
                        self.assertEqual(arrival.value.date(), date(2026, 11, 11))
                    else:
                        self.assertIsNone(arrival.value)
                    self.assertEqual(due.value.date(), date(2026, 12, 31))
                    for cell in (arrival, due):
                        self.assertEqual(cell.number_format, 'yyyy/m/d')
                        self.assertTrue(cell.alignment.shrinkToFit, cell.coordinate)
                        self.assertFalse(cell.alignment.wrapText, cell.coordinate)

    def test_three_standard_layouts_expand_print_and_clean_template(self):
        for code in ['sheet','wood','assembly']:
            with self.subTest(code=code):
                content = render(self.document(code, 30))
                book = load_workbook(BytesIO(content), rich_text=True)
                self.assertEqual(len(book.worksheets), 1)
                sheet = book.active
                self.assertIsInstance(sheet['A1'].value, CellRichText)
                self.assertTrue(str(sheet['A1'].value).startswith('                       生  产  任  务  单'))
                number = next(part for part in sheet['A1'].value if isinstance(part, TextBlock) and '任务单编号' in part.text)
                self.assertEqual(number.text, '任务单编号：X-TEST')
                self.assertEqual(number.font.sz, 12)
                self.assertEqual(sheet['A1'].font.sz, 20)
                self.assertEqual(sheet['D8'].alignment.horizontal, 'left' if code == 'sheet' else None)
                self.assertEqual(sheet['G8'].alignment.horizontal, 'left' if code != 'assembly' else None)
                self.assertEqual(sheet['J8'].number_format, 'yyyy/m/d')
                self.assertEqual(sheet.row_dimensions[3].height, sheet.sheet_format.defaultRowHeight)
                self.assertEqual(sheet.row_dimensions[4].height, sheet.sheet_format.defaultRowHeight)
                self.assertEqual(len(sheet._images), 1)
                self.assertEqual(sheet['G8'].value, '1234567890123456.123456')
                self.assertEqual(sheet['E8'].data_type, 's')
                self.assertEqual(sheet['H8'].value, None)
                self.assertEqual(sheet['C37'].value, 'CODE-29')
                self.assertIn('A4:E4', sheet.merged_cells)
                self.assertIn('F4:K4', sheet.merged_cells)
                self.assertIn('F3:I3', sheet.merged_cells)
                self.assertEqual(sheet.page_setup.orientation, 'landscape')
                self.assertEqual(str(sheet.page_setup.paperSize), sheet.PAPERSIZE_A4)
                self.assertEqual(sheet.page_setup.fitToWidth, 1)
                self.assertEqual(sheet.page_setup.fitToHeight, 0)
                self.assertEqual(sheet.print_title_rows, '$1:$7')
                self.assertIn('☑', sheet['F2'].value)
                self.assertIn('☑', sheet['F5'].value)
                self.assertEqual(sheet['K8'].value.startswith('1：备注0'), code=='wood')
                self.assertTrue(any(cell.value=='其他说明\n第二行' for row in sheet for cell in row))
                self.assertFalse(any(cell.data_type=='f' for row in sheet for cell in row))
                with ZipFile(BytesIO(content)) as archive:
                    self.assertFalse(any('externalLink' in name for name in archive.namelist()))
                    self.assertNotIn(b'#REF!', archive.read('xl/workbook.xml'))

    def test_existing_assembly_sheet_export_and_legacy_optional_level(self):
        from .assembly_fixtures import AssemblyFixtures as AssemblyTests
        from ..assembly.models import AssemblySheetLine
        from ..workshops.models import Workshop
        from ..tasks.models import SourceProduct
        task = self.received_task()
        product = SourceProduct.objects.get(task_id=task['id'])
        product.supply = 'make'; product.save()
        # Foundation workshops are installed by migrations.
        group = Workshop.objects.get(ledger=self.ledger, code='assembly').resources.first()
        group.staff=1; group.enabled=True; group.save()
        sheet = AssemblyTests.draft(self, product)
        self.assertEqual(AssemblySheetLine.objects.get(sheet_id=sheet['id']).level_path, '')
        response = ProductionTaskSheetTests.download(self, f"assembly/sheets/{sheet['id']}/export")
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.active['D8'].value, product.item_name)
        self.assertIsNone(book.active['B8'].value)
