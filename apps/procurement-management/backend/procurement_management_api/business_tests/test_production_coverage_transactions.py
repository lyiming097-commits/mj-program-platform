from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from decimal import Decimal
from unittest.mock import Mock

from django.db import connection, connections, transaction, IntegrityError
from django.test import TransactionTestCase
from django.urls import resolve

from .base import ProcurementMixin, PREFIX
from .test_production_contract_coverage import CoverageFixtures
from ..production.models import ProductionOrder, ProductionLine
from ..workshops.models import WorkshopTask
from ..workshops.feeding_models import ProductionIssueCoverage, ProductionFeedingTaskLine
from ..workshops.contract_coverage import budget
from ..warehouse_sync.reservations.models import WarehouseReservationOwner, WarehouseReservationCommand


class CoverageTransactions(CoverageFixtures, ProcurementMixin, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.setup_workshops()

    def test_release_is_rejected_before_remote_cancel_and_no_command_is_saved(self):
        order, product, material, selection = self.sales_source(held='8')
        self.legacy_issue(order, selection)
        owner = WarehouseReservationOwner.objects.get(pk=selection['ownerId'])
        product.task.refresh_from_db()
        client = Mock()
        from ..warehouse_sync.reservations.cancellation import cancel
        from ..shared.errors import DomainError
        key = str(uuid4())
        with self.assertRaises(DomainError) as error:
            cancel(self.ctx(), product.task, {'operationId':key, 'expectedVersion':str(product.task.row_version),
                'ledgerId':str(self.ledger.pk), 'companyId':'1', 'reason':'测试释放',
                'owners':[{'ownerKey':owner.owner_key, 'version':str(owner.remote_version)}]}, client=client)
        self.assertEqual(error.exception.code, 'PRODUCTION_COVERAGE_IN_USE')
        self.assertIn(str(WorkshopTask.objects.get().pk), error.exception.detail['materials'][0]['taskIds'])
        client.command.assert_not_called()
        self.assertFalse(WarehouseReservationCommand.objects.filter(pk=key).exists())

    def test_concurrent_sources_cannot_overcommit_one_purchase_allocation(self):
        if connection.vendor != 'postgresql':
            self.skipTest('requires PostgreSQL row locking')
        order, product, material, selection = self.sales_source()
        self.contract(material, '6.4')
        material.parent_line = None
        material.save(update_fields=['parent_line'])
        order.lines.update(completed_quantity=10)
        # Two valid assembly batches share one exact BOM purchase allocation.
        # The production quota permits both; contract quantity permits only one.
        sheets = [self.draft(product, '5') for _ in range(2)]
        bodies = [{'operationId':str(uuid4()), 'expectedVersion':sheet['version'],
            'routeSignature':sheet['routeSignature'], 'coverageSignature':sheet['materialAvailability']['coverageSignature'],
            'arrivalDates':[{'targetId':sheet['lines'][0]['id'],'arrivalDate':self.due}],
            'feedingPlan':[{**selection,'targetId':sheet['lines'][0]['id'],'workshopCode':'assembly','totalQuantity':'8'}]}
            for sheet in sheets]
        barrier = Barrier(2)

        def send(index):
            try:
                request = self.factory.post(PREFIX+f"assembly/sheets/{sheets[index]['id']}/dispatch", bodies[index], format='json')
                request.auth_user_id = request.auth_actor_user_id = 'manager'
                request.auth_user_name = 'manager'
                request.auth_is_proxy = request.auth_can_use_system_admin = False
                barrier.wait(timeout=10)
                match = resolve(request.path)
                response = match.func(request, **match.kwargs)
                return response.status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(send, range(2)))
        self.assertEqual(sorted(results), [200,409])
        self.assertEqual(ProductionFeedingTaskLine.objects.count(), 1)
        self.assertEqual(budget(material)['committed'], Decimal('4'))

    def test_coverage_evidence_is_immutable_and_cannot_cross_ledgers(self):
        if connection.vendor != 'postgresql':
            self.skipTest('requires PostgreSQL integrity triggers')
        order, _, material, selection = self.sales_source()
        self.contract(material)
        self.legacy_issue(order, selection)
        record = ProductionIssueCoverage.objects.get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductionIssueCoverage.objects.filter(pk=record.pk).update(quantity=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductionIssueCoverage.objects.create(ledger=self.other, feeding_line=record.feeding_line,
                source_kind='contract', allocation=record.allocation, contract=record.contract,
                quantity=1, revision=2, source_key='invalid', snapshot={}, created_by_user_id='manager')
            with connection.cursor() as cursor:
                cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
