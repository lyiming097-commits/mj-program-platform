from io import BytesIO
from uuid import uuid4
from unittest.mock import patch
from urllib.parse import urlencode
from openpyxl import load_workbook

from .base import ProcurementTests, ProcurementMixin
from django.test import TransactionTestCase
from .test_workshops import WorkshopFixtures
from . import test_task_handoff as dispatch_fixtures
from . import test_preissue_production_sheets as draft_fixtures
from . import test_production_task_sheets as sheet_fixtures
from ..production.models import ProductionLine
from ..workshops.models import WorkshopTask, WorkshopCommand
from ..workshops.production_sheets.models import ProductionTaskSheet
from ..task_handoff.models import ProductionSheetClaim, ProductionSheetDispatch


class ProductionBatchSheetTests(WorkshopFixtures, ProcurementTests):
    payload = draft_fixtures.PreissueProductionSheetTests.payload
    download = sheet_fixtures.ProductionTaskSheetTests.download
    send = dispatch_fixtures.TaskSheetDispatchTests.send
    register_payload = dispatch_fixtures.TaskSheetDispatchTests.register_payload

    def setUp(self):
        super().setUp()
        self.setup_workshops()
        self.production, self.product = self.source()
        self.order, self.line = self.product.task, self.production.lines.get()

    def body(self, lines=None, **changes):
        return self.payload(selectionOnly=True, lines=[{'productionLineId': str(row.pk),
            'dueDate': self.due} for row in lines or [self.line]], **changes)

    def candidates(self, lines=None, status=200):
        query = urlencode({'taskId': self.order.pk, 'ledgerId': self.ledger.pk, 'workshop': 'wood',
            'selectionOnly': 'true', 'productionLineIds': ','.join(str(row.pk) for row in lines or [self.line])})
        return self.api('get', 'workshops/production-sheet-candidates?' + query, status=status)

    def second(self):
        return ProductionLine.objects.create(ledger=self.ledger, order=self.production, line_no=2,
            item=self.item, item_code=self.item.code, item_name=self.item.name, unit='件',
            quantity='3.123456', created_by_user_id='manager')

    def test_multi_product_sheet_keeps_sources_and_does_not_dispatch_on_save(self):
        other_order, other_product = self.source()
        from ..tasks.models import TaskSource
        TaskSource.objects.filter(task=other_product.task).update(task=self.order)
        other_product.task = self.order
        other_product.line_no = 2
        other_product.save()
        other_product.source_allocations.update(task=self.order)
        from ..tasks.models import TaskAssignment
        TaskAssignment.objects.filter(task_product=other_product).update(task=self.order)
        other_order.task = self.order
        other_order.save()
        other_line = other_order.lines.get()
        rows = [self.line, other_line]
        self.assertEqual(len(self.candidates(rows)['item']['lines']), 2)
        body = self.body(rows)
        sheet = self.api('post', 'workshops/production-sheets', body)['item']
        self.assertEqual(self.api('post', 'workshops/production-sheets', body)['item'], sheet)
        self.assertEqual({row['productionLineId'] for row in sheet['lines']}, {str(row.pk) for row in rows})
        self.assertEqual(ProductionTaskSheet.objects.count(), 1)
        self.assertFalse(ProductionSheetClaim.objects.exists())
        self.assertFalse(WorkshopTask.objects.exists())
        exported = self.download(f"workshops/production-sheets/{sheet['id']}/export")
        page = load_workbook(BytesIO(exported.content)).active
        self.assertEqual({page['I8'].value, page['I9'].value}, {self.production.number, other_order.number})
        self.assertTrue(all(page.cell(index, 7).value == 10 for index in (8, 9)))
        dispatched = self.send(sheet)['item']
        self.assertEqual(dispatched['status'], 'pending')
        self.assertEqual(ProductionSheetClaim.objects.filter(active=True).count(), 2)

    def test_same_code_lines_are_not_coalesced_and_explicit_range_is_required(self):
        second = self.second()
        result = self.candidates([second, self.line])['item']['lines']
        self.assertEqual({row['productionLineId'] for row in result}, {str(second.pk), str(self.line.pk)})
        sheet = self.api('post', 'workshops/production-sheets', self.body([self.line, second]))['item']
        self.assertEqual([row['quantity'] for row in sheet['lines']], ['10.000000', '3.123456'])
        self.api('get', f'workshops/production-sheet-candidates?taskId={self.order.pk}&workshop=wood&selectionOnly=true', status=400)
        self.api('post', 'workshops/production-sheets', self.body([self.line, self.line]), status=400)

    def test_claimed_source_rejects_candidate_and_save_without_partial_writes(self):
        second = self.second()
        saved = self.api('post', 'workshops/production-sheets', self.body())['item']
        dispatched = self.send(saved)['item']
        count = (ProductionTaskSheet.objects.count(), WorkshopCommand.objects.count())
        for state in ('pending', 'received', 'withdrawing'):
            ProductionSheetDispatch.objects.filter(pk=dispatched['id']).update(status=state)
            self.candidates([second, self.line], status=409)
            failure = self.api('post', 'workshops/production-sheets', self.body([second, self.line]), status=409)
            self.assertEqual(failure['code'], 'PRODUCTION_SELECTION_CHANGED')
            self.assertEqual((ProductionTaskSheet.objects.count(), WorkshopCommand.objects.count()), count)
        ProductionSheetClaim.objects.update(active=False)
        ProductionSheetDispatch.objects.update(status='withdrawn')
        self.assertEqual(len(self.candidates()['item']['lines']), 1)
        self.api('post', 'workshops/production-sheets', self.body())

    def test_pending_sibling_remains_compilable_after_other_line_starts_execution(self):
        second = self.second()
        sheet = self.api('post', 'workshops/production-sheets', self.body())['item']
        outgoing = self.send(sheet)['item']
        from ..task_handoff.registration import register
        register(self.register_payload(outgoing))
        self.production.refresh_from_db()
        self.assertEqual(self.production.status, 'issued')
        self.assertEqual(len(self.candidates([second])['item']['lines']), 1)
        self.candidates(status=409)
        remaining = self.api('post', 'workshops/production-sheets', self.body([second]))['item']
        self.send(remaining)
        self.assertEqual(ProductionSheetClaim.objects.filter(active=True).count(), 2)

    def test_foreign_missing_cancelled_and_changed_sources_fail_as_a_whole(self):
        other_order, _ = self.source()
        self.candidates([self.line, other_order.lines.get()], status=409)
        self.api('post', 'workshops/production-sheets', self.body([self.line, other_order.lines.get()]), status=409)
        for changes in ({'status': 'cancelled'}, {'external_revision': 1}, {'progress_authority': 'local'},
                        {'progress_snapshot': {'demandDeliveryId': str(uuid4())}}):
            old = {key: getattr(self.production, key) for key in changes}
            for key, value in changes.items():
                setattr(self.production, key, value)
            self.production.save()
            self.candidates(status=409)
            self.api('post', 'workshops/production-sheets', self.body(), status=409)
            for key, value in old.items():
                setattr(self.production, key, value)
            self.production.save()
        self.assertFalse(ProductionTaskSheet.objects.exists())

    def test_roles_proxy_revocation_versions_and_legacy_command_shape(self):
        for user in ('manager', 'supervisor', 'buyer'):
            self.api('post', 'workshops/production-sheets', self.body(), user=user)
        self.api('post', 'workshops/production-sheets', self.body(), user='outsider', status=404)
        self.api('post', 'workshops/production-sheets', self.body(expectedVersion='9999999'), status=409)
        from ..workshops.production_sheets.serializers import Save
        legacy = Save(data=self.payload())
        self.assertTrue(legacy.is_valid(), legacy.errors)
        self.assertNotIn('selectionOnly', legacy.validated_data)
        self.api('post', 'workshops/production-sheets', self.body(), user='buyer', actor='outsider')
        from ..access.models import BusinessRoleRule
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        self.api('post', 'workshops/production-sheets', self.body(), user='buyer', actor='manager', status=404)
        for endpoint in ('bootstrap', 'access/me'):
            result = self.api('get', endpoint)
            access = result.get('access', result)
            self.assertTrue(access['features']['productionSheetBatchHandling'])


class ProductionBatchConcurrencyTests(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    payload = draft_fixtures.PreissueProductionSheetTests.payload

    def test_two_sheets_cannot_dispatch_the_same_selected_source(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections, connection
        from ..task_handoff.services import sheet_for, dispatch
        from ..workshops.commands import execute
        from ..shared.errors import DomainError
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL concurrency')
        self.setup_workshops()
        production, product = self.source()
        self.order, self.line = product.task, production.lines.get()
        sheets = [self.api('post', 'workshops/production-sheets', self.payload(workshop=workshop,
            selectionOnly=True))['item'] for workshop in ('wood', 'sheet')]
        barrier, ctx = Barrier(2), self.ctx()

        def submit(sheet):
            close_old_connections()
            data = {'operationId': uuid4(), 'expectedVersion': int(sheet['version']), 'lineIds': []}
            try:
                barrier.wait(timeout=10)
                return execute(ctx, self.ledger.pk, 'batch-source-conflict:' + sheet['id'], data,
                    lambda: dispatch(ctx, 'production', sheet_for(ctx, 'production', sheet['id']), data))
            except DomainError as error:
                return error.code
            finally:
                close_old_connections()

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(submit, sheets))
        self.assertEqual(sum(isinstance(result, dict) for result in results), 1, results)
        self.assertEqual(ProductionSheetClaim.objects.filter(active=True).count(), 1)
        self.assertEqual(ProductionSheetDispatch.objects.count(), 1)
        self.assertFalse(WorkshopTask.objects.exists())
        self.line.refresh_from_db()
        self.assertEqual(self.line.completed_quantity, 0)
