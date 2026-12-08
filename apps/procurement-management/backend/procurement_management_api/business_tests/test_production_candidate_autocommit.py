"""Candidate GETs run outside TestCase's implicit transaction, as in production."""
from urllib.parse import urlencode
from uuid import uuid4

from django.db import connection, transaction
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

from .base import ProcurementMixin
from . import test_preissue_production_sheets as draft_fixtures
from .test_workshops import WorkshopFixtures
from ..production.models import ProductionLine
from ..tasks.models import TaskArchive
from ..tasks.mutation_guards import require_mutable
from ..warehouse_sync.reservations.models import (
    ACTIVE, WarehouseReservationCommand, WarehouseReservationHistory,
)
from ..workshops.production_sheets.models import ProductionTaskSheet


class ProductionCandidateAutocommitTests(WorkshopFixtures, ProcurementMixin, TransactionTestCase):
    payload = draft_fixtures.PreissueProductionSheetTests.payload

    def setUp(self):
        super().setUp()
        self.setup_workshops()
        self.production, self.product = self.source()
        self.order, self.line = self.product.task, self.production.lines.get()
        self.second = ProductionLine.objects.create(
            ledger=self.ledger, order=self.production, line_no=2, item=self.item,
            item_code=self.item.code, item_name=self.item.name, unit=self.item.unit,
            quantity='3.123456', created_by_user_id='manager',
        )

    def candidates(self, *, workshop='sheet', lines=None, **kwargs):
        query = urlencode({
            'taskId': self.order.pk, 'ledgerId': self.ledger.pk, 'workshop': workshop,
            'selectionOnly': 'true',
            'productionLineIds': ','.join(str(row.pk) for row in lines or [self.line, self.second]),
        })
        return self.api('get', 'workshops/production-sheet-candidates?' + query, **kwargs)

    def archive(self):
        TaskArchive.objects.create(
            ledger=self.ledger, task=self.order, status='completed', created_by_user_id='manager',
        )

    def test_selected_candidates_are_read_only_in_autocommit(self):
        self.assertTrue(connection.get_autocommit())
        self.assertFalse(connection.in_atomic_block)
        self.assertFalse(connection.settings_dict.get('ATOMIC_REQUESTS', False))
        for workshop in ('sheet', 'wood'):
            for lines in ([self.line], [self.second, self.line]):
                with self.subTest(workshop=workshop, count=len(lines)):
                    with CaptureQueriesContext(connection) as queries:
                        result = self.candidates(workshop=workshop, lines=lines)['item']
                    self.assertEqual(
                        {row['productionLineId'] for row in result['lines']},
                        {str(row.pk) for row in lines},
                    )
                    sql = [row['sql'].upper().strip() for row in queries]
                    self.assertFalse(any('FOR UPDATE' in row or 'FOR NO KEY UPDATE' in row for row in sql), sql)
                    self.assertFalse(any(row.startswith(('INSERT ', 'UPDATE ', 'DELETE ', 'BEGIN', 'SAVEPOINT')) for row in sql), sql)
        self.assertFalse(ProductionTaskSheet.objects.exists())

    def test_archived_task_is_still_rejected(self):
        self.archive()
        self.assertEqual(self.candidates(status=409)['code'], 'ARCHIVE_IMMUTABLE')

    def test_warehouse_busy_and_cutover_are_still_rejected(self):
        for state in ACTIVE:
            with self.subTest(state=state):
                command = WarehouseReservationCommand.objects.create(
                    ledger=self.ledger, task=self.order, status=state, operation='test',
                    signature='test', payload={}, operator={}, created_by_user_id='manager',
                )
                self.assertEqual(self.candidates(status=409)['code'], 'WAREHOUSE_RESERVATION_BUSY')
                command.delete()
        WarehouseReservationHistory.objects.update_or_create(
            ledger=self.ledger, defaults={'cutover_key': uuid4(), 'created_by_user_id': 'manager'},
        )
        self.assertEqual(self.candidates(status=409)['code'], 'WAREHOUSE_CUTOVER_BUSY')

    def test_roles_proxy_and_disabled_ledger_keep_existing_rules(self):
        for user in ('manager', 'supervisor', 'buyer'):
            with self.subTest(user=user):
                self.candidates(user=user)
        self.candidates(user='buyer', actor='outsider')
        self.candidates(user='outsider', actor='manager', status=404)
        self.ledger.enabled = False
        self.ledger.save(update_fields=['enabled'])
        # The candidate lookup excludes disabled ledgers before writer checks.
        self.assertEqual(self.candidates(status=404)['error'], '订单不存在或不属于当前账套')

    def test_save_rechecks_state_after_candidates_were_read(self):
        self.candidates()
        self.archive()
        result = self.api('post', 'workshops/production-sheets', self.payload(selectionOnly=True), status=409)
        self.assertEqual(result['code'], 'ARCHIVE_IMMUTABLE')
        self.assertFalse(ProductionTaskSheet.objects.exists())

    def test_write_guard_retains_task_row_lock(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL row locks')
        with transaction.atomic(), CaptureQueriesContext(connection) as queries:
            require_mutable(task=self.order)
        self.assertTrue(any('FOR NO KEY UPDATE' in row['sql'].upper() for row in queries))
