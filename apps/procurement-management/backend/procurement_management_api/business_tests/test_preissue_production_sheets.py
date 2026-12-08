"""Printable production drafts are independent of formal workshop issuance."""
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

from openpyxl import load_workbook

from .base import ProcurementTests
from .test_workshops import WorkshopFixtures
from . import test_production_task_sheets as sheets_fixtures
from . import test_production_material_gate as material_fixtures
from .legacy_workshops import historical_order
from ..production.models import ProductionLine
from ..workshops.models import WorkshopTask
from ..workshops.feeding_models import ProductionFeedingPlan, ProductionFeedingPublication
from ..workshops.process_routes import issue_context
from ..workshops.production_sheets.models import ProductionTaskSheet


class PreissueProductionSheetTests(WorkshopFixtures, ProcurementTests):
    download = sheets_fixtures.ProductionTaskSheetTests.download
    candidate_path = sheets_fixtures.ProductionTaskSheetTests.candidate_path
    material = material_fixtures.ProductionMaterialGateTests.material
    inputs = material_fixtures.ProductionMaterialGateTests.inputs
    issue_body = material_fixtures.ProductionMaterialGateTests.issue_body

    def setUp(self):
        super().setUp()
        self.setup_workshops()
        self.production, self.product = self.source()
        self.order = self.product.task
        self.line = self.production.lines.get()

    def payload(self, **changes):
        self.order.refresh_from_db()
        return {**self.cmd(self.order), 'ledgerId': str(self.ledger.pk), 'taskId': str(self.order.pk),
            'workshop': 'sheet', 'documentDate': '2026-11-13', 'contractName': '草稿生产合同',
            'orderNumber': self.order.number, 'leaderUserId': 'production', 'compilerUserId': 'manager',
            'taskType': 'standard', 'purposes': ['发货生产'], 'notes': '',
            'lines': [{'productionLineId': str(self.line.pk), 'dueDate': self.due}], **changes}

    def test_unconfigured_draft_can_save_and_export_in_either_workshop_without_execution(self):
        self.assertFalse(issue_context(self.production)['routes'][0]['canIssue'])
        before = (self.production.row_version, self.order.row_version, self.line.quantity,
                  self.line.completed_quantity, self.line.qualified_quantity)
        for workshop in ('sheet', 'wood'):
            with self.subTest(workshop=workshop):
                candidates = self.api('get', self.candidate_path(workshop=workshop))['item']['lines']
                self.assertEqual([row['productionLineId'] for row in candidates], [str(self.line.pk)])
                body = self.payload(workshop=workshop)
                sheet = self.api('post', 'workshops/production-sheets', body)['item']
                self.assertEqual(self.api('post', 'workshops/production-sheets', body)['item'], sheet)
                for _ in range(2):
                    response = self.download(f"workshops/production-sheets/{sheet['id']}/export")
                    page = load_workbook(BytesIO(response.content)).active
                    self.assertEqual(page['C8'].value, self.item.code)
                    self.assertEqual(page['I8'].value, self.production.number)
                    self.assertEqual(page['G8'].value, 10)
        self.production.refresh_from_db(); self.order.refresh_from_db(); self.line.refresh_from_db()
        self.assertEqual(self.production.status, 'draft')
        self.assertEqual((self.production.row_version, self.order.row_version, self.line.quantity,
                          self.line.completed_quantity, self.line.qualified_quantity), before)
        self.assertFalse(WorkshopTask.objects.exists())
        self.assertFalse(ProductionFeedingPlan.objects.exists())
        self.assertFalse(ProductionFeedingPublication.objects.exists())
        result = self.issue_via_sheet(self.production.pk,
            self.cmd(self.production, routeSignature=issue_context(self.production)['routeSignature']), status=400)
        self.assertEqual(result['code'], 'VALIDATION_ERROR')
        self.assertIn('routes', result['detail']['sources'][0])
        self.assertFalse(WorkshopTask.objects.exists())

    def test_material_shortage_does_not_block_printing_or_formal_issue(self):
        order, selection, _ = self.inputs(held='0')
        self.order = order.task
        self.line = order.lines.get()
        sheet = self.api('post', 'workshops/production-sheets', self.payload(workshop='wood'))['item']
        self.download(f"workshops/production-sheets/{sheet['id']}/export")
        self.issue_via_sheet(order.pk,self.issue_body(order,feedingPlan=[selection]))
        self.assertTrue(WorkshopTask.objects.exists())
        self.assertTrue(ProductionFeedingPlan.objects.exists())

    def test_same_code_lines_keep_source_identity_and_quantity(self):
        second = ProductionLine.objects.create(ledger=self.ledger, order=self.production, line_no=2,
            item=self.item, item_code=self.item.code, item_name=self.item.name, unit='件',
            quantity='3.123456', created_by_user_id='manager')
        rows = self.api('get', self.candidate_path())['item']['lines']
        self.assertEqual([row['productionLineId'] for row in rows], [str(self.line.pk), str(second.pk)])
        data = self.payload(lines=[{'productionLineId': row['productionLineId'], 'dueDate': self.due} for row in rows])
        sheet = self.api('post', 'workshops/production-sheets', data)['item']
        self.assertEqual([row['quantity'] for row in sheet['lines']], ['10.000000', '3.123456'])

    def test_saved_snapshot_survives_issuance_but_edit_uses_current_workshop_sources(self):
        sheet = self.api('post', 'workshops/production-sheets', self.payload())['item']
        self.line.item_name = '修改后的名称'
        self.line.save()
        historical_order(self.production, self.product, ['wood'])
        self.assertEqual(self.api('get', self.candidate_path())['item']['lines'], [])
        self.assertEqual(len(self.api('get', self.candidate_path(workshop='wood'))['item']['lines']), 1)
        response = self.download(f"workshops/production-sheets/{sheet['id']}/export")
        self.assertEqual(load_workbook(BytesIO(response.content)).active['D8'].value, self.item.name)
        self.api('post', f"workshops/production-sheets/{sheet['id']}",
            self.payload(expectedVersion=sheet['version']), status=409)
        current = self.api('get', f"workshops/production-sheets/{sheet['id']}")['item']
        self.assertEqual(current['lines'][0].pop('productionStatus'), 'issued')
        self.assertEqual(sheet['lines'][0].pop('productionStatus'), 'draft')
        for before,after in zip(sheet['lines'],current['lines']):
            self.assertEqual({key:after[key] for key in before},before)
        self.assertTrue(current['lines'][0]['automaticArrival'])  # Projection is additive; saved evidence stays frozen.

    def test_cancelled_and_external_execution_cannot_masquerade_as_unissued_drafts(self):
        for changes in ({'status': 'cancelled'}, {'external_revision': 1}, {'progress_authority': 'local'}):
            with self.subTest(changes=changes):
                for key, value in changes.items():
                    setattr(self.production, key, value)
                self.production.save()
                self.assertEqual(self.api('get', self.candidate_path())['item']['lines'], [])
                self.api('post', 'workshops/production-sheets', self.payload(), status=409)
                self.production.status, self.production.external_revision, self.production.progress_authority = 'draft', None, 'external'
        execution = historical_order(self.production, self.product, ['wood'])
        WorkshopTask.objects.filter(pk__in=execution['taskIds']).update(status='cancelled')
        self.production.status = 'draft'; self.production.progress_authority = 'external'; self.production.save()
        self.assertEqual(self.api('get', self.candidate_path())['item']['lines'], [])
        self.assertEqual(self.api('get', self.candidate_path(workshop='wood'))['item']['lines'], [])

    def test_order_ledger_permissions_versions_and_failed_create_are_protected(self):
        other_source, _ = WorkshopFixtures.source(self)
        foreign = other_source.lines.get()
        self.api('post', 'workshops/production-sheets',
            self.payload(lines=[{'productionLineId': str(foreign.pk), 'dueDate': self.due}]), status=409)
        self.api('get', self.candidate_path(ledgerId=self.other.pk), status=404)
        self.api('post', 'workshops/production-sheets', self.payload(ledgerId=str(self.other.pk)), status=404)
        for user in ('outsider',):
            self.api('post', 'workshops/production-sheets', self.payload(), user=user,
                     status=404)
        self.api('post', 'workshops/production-sheets',
            self.payload(expectedVersion=str(self.order.row_version + 1)), status=409)
        body = self.payload()
        with patch('procurement_management_api.workshops.production_sheets.services.log', side_effect=RuntimeError('audit failed')):
            with self.assertRaises(RuntimeError):
                self.api('post', 'workshops/production-sheets', body)
        self.assertFalse(ProductionTaskSheet.objects.exists())
        sheet = self.api('post', 'workshops/production-sheets', body)['item']
        self.api('post', f"workshops/production-sheets/{sheet['id']}",
            self.payload(expectedVersion=sheet['version'], notes='修订'), status=200)
        self.api('post', f"workshops/production-sheets/{sheet['id']}",
            self.payload(expectedVersion=sheet['version'], operationId=str(uuid4())), status=409)
