from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless

from django.db import connection, connections, close_old_connections
from django.test import TransactionTestCase

from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..inventory.models import InventoryReservation, InventoryTransferRequest, WarehouseInventoryFact
from ..purchases.prepurchase_models import PrePurchase
from ..shared.errors import DomainError
from ..tasks.flow_inputs import PreparationInput
from ..tasks.flow_services import execute


@skipUnless(connection.vendor == 'postgresql', 'Requires isolated PostgreSQL')
class PartsPlanningConcurrencyTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.remote.ledgers.add(str(self.other.pk))

    def test_two_ledgers_cannot_both_use_the_same_inventory(self):
        self.remote.set_stock(self.item, '8')
        tasks = [self.received_task(), self.received_in_ledger(self.other)]
        inputs = []
        for task in tasks:
            parser = PreparationInput(data=self.payload(task, self.preview(task)))
            parser.is_valid(raise_exception=True)
            inputs.append((task, parser.validated_data))
        barrier = Barrier(2)
        def save(pair):
            close_old_connections()
            try:
                ctx = self.ctx('buyer')
                barrier.wait(timeout=10)
                execute(ctx, pair[0]['id'], 'preparation', pair[1])
                return 'ok'
            except DomainError as exc:
                return exc.code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(save, inputs))
        self.assertEqual(outcomes.count('ok'), 1, outcomes)
        self.assertTrue(set(outcomes) <= {'ok', 'WAREHOUSE_STOCK_CHANGED', 'INSUFFICIENT_STOCK'}, outcomes)
        self.assertEqual(InventoryReservation.objects.get(status='planned').quantity, Decimal(8))
        self.assertEqual(PrePurchase.objects.get().task_quantity, Decimal(2))

    def test_bom_reserve_and_transfer_compete_for_one_global_budget(self):
        from ..bom.disposition_services import confirm
        from ..bom.serializers import ConfirmInput
        self.remote.set_stock(self.item, '8')
        tasks = [self.received_task(), self.received_in_ledger(self.other)]
        runs = [self.preview(task) for task in tasks]
        fact = WarehouseInventoryFact.objects.get()
        inputs = []
        for index, run in enumerate(runs):
            row = {'runLineId': run['lines'][0]['id'], 'action': 'reserve' if index else 'transfer',
                'quantity': '8', 'sourceSnapshotId': str(fact.pk)}
            if index == 0:
                row['sourceLedgerId'] = str(self.other.pk)
            parser = ConfirmInput(data={'expectedVersion': run['version'], 'items': [row]})
            parser.is_valid(raise_exception=True)
            inputs.append((run['id'], parser.validated_data))
        barrier = Barrier(2)
        def save(pair):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                confirm(self.ctx('buyer'), pair[0], pair[1])
                return 'ok'
            except DomainError as exc:
                return exc.code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(save, inputs))
        self.assertEqual(outcomes.count('ok'), 1, outcomes)
        self.assertTrue(set(outcomes) <= {'ok', 'BOM_SOURCE_CHANGED', 'INSUFFICIENT_STOCK'}, outcomes)
        used = sum(InventoryReservation.objects.filter(status='planned').values_list('quantity', flat=True), Decimal(0))
        used += sum(InventoryTransferRequest.objects.filter(status='planned').values_list('quantity', flat=True), Decimal(0))
        self.assertEqual(used, Decimal(8))
