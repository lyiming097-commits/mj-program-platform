from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.db import close_old_connections, connection, connections, transaction, IntegrityError
from django.test import TransactionTestCase
from .base import ProcurementMixin
from .material_archive_fixture import MaterialArchiveFixtureMixin
from ..audit.models import BusinessAction
from ..catalogs.models import Supplier
from ..catalogs.supplier_locks import lock_payment_supplier
from ..settlement.models import PaymentDraft
from ..shared.errors import DomainError
from ..supplier_relations.supplier_deletion import delete_supplier
from ..supplier_relations.supply_models import SupplierSupply
from ..supplier_relations.supply_services import create


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL")
class SupplierDeletionPostgreSQLTests(MaterialArchiveFixtureMixin, ProcurementMixin, TransactionTestCase):
    def race(self, callbacks):
        barrier = Barrier(len(callbacks))
        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    return callback()
                except DomainError as error:
                    return error.code
                except IntegrityError:
                    return "CONSTRAINT_CONFLICT"
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:
            return list(pool.map(run, callbacks))

    def test_concurrent_same_delete_commits_once(self):
        ctx = self.ctx("buyer")
        body = {"operationId": uuid4(), "expectedVersion": 1}
        pk = self.profile.supplier_id
        results = self.race([lambda: delete_supplier(ctx, pk, body), lambda: delete_supplier(ctx, pk, body)])
        self.assertEqual(results[0], results[1])
        self.assertIsInstance(results[0], dict)
        self.assertEqual(BusinessAction.objects.filter(action="supplier.deleted").count(), 1)

    def test_concurrent_supply_reference_or_delete_never_leaves_orphan(self):
        ctx = self.ctx("buyer")
        pk = self.profile.supplier_id
        data = {"operationId":uuid4(), "supplierId":pk, "itemIds":[self.item.pk],
                "kind":"purchase", "enabled":True, "isPreferred":False, "note":""}
        results = self.race([lambda: delete_supplier(ctx, pk, {"operationId":uuid4(), "expectedVersion":1}),
                             lambda: create(ctx, data)])
        for result in results:
            self.assertTrue(isinstance(result, dict) or result in {"SUPPLIER_REFERENCED", "NOT_FOUND", "CONSTRAINT_CONFLICT"}, result)
        self.assertEqual(Supplier.objects.filter(pk=pk).exists(), SupplierSupply.objects.filter(supplier_id=pk).exists())

    def test_concurrent_text_payment_or_delete_never_leaves_orphan(self):
        ctx = self.ctx("buyer")
        supplier = self.profile.supplier
        def payment():
            with transaction.atomic():
                lock_payment_supplier({"supplierId": str(supplier.pk), "supplierName": supplier.name})
                PaymentDraft.objects.create(ledger=self.ledger, number="RACE", supplier_id=str(supplier.pk),
                    supplier_name=supplier.name, payee_name=supplier.name, bank_account="123", amount="1",
                    expected_payment_date=self.due, payment_method="银行转账", requester_user_id="buyer", created_by_user_id="buyer")
                return {"created": True}
        results = self.race([lambda: delete_supplier(ctx, supplier.pk, {"operationId":uuid4(), "expectedVersion":1}), payment])
        for result in results:
            self.assertTrue(isinstance(result, dict) or result in {"SUPPLIER_REFERENCED", "SUPPLIER_NOT_FOUND"}, result)
        self.assertEqual(Supplier.objects.filter(pk=supplier.pk).exists(), PaymentDraft.objects.filter(supplier_id=str(supplier.pk)).exists())
