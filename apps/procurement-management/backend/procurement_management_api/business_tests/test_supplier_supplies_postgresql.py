from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase

from .base import ProcurementMixin
from .material_archive_fixture import MaterialArchiveFixtureMixin
from ..catalogs.models import Supplier
from ..supplier_relations.supply_models import SupplierSupply
from ..supplier_relations.supply_services import create, delete, patch


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL")
class SupplierSupplyPostgreSQLTests(MaterialArchiveFixtureMixin, ProcurementMixin, TransactionTestCase):
    def race(self, callbacks):
        barrier = Barrier(len(callbacks))
        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return callback()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(callbacks)) as pool:
            return list(pool.map(run, callbacks))

    def test_concurrent_preference_switch_has_one_preferred(self):
        second = Supplier.objects.create(code="SECOND", name="另一供应商", created_by_user_id="buyer")
        rows = [SupplierSupply.objects.create(supplier_id=supplier, item=self.item, kind="purchase", created_by_user_id="buyer") for supplier in [self.profile.supplier_id, second.pk]]
        ctx = self.ctx("buyer")
        callbacks = [lambda row=row: patch(ctx, row.pk, {"operationId":uuid4(), "expectedVersion":1, "isPreferred":True}) for row in rows]
        # A concurrent demotion increments the other row's version; a stale request may correctly conflict.
        from ..shared.errors import DomainError
        def accept_conflict(callback):
            def run():
                try:
                    return callback()
                except DomainError as exc:
                    self.assertEqual(exc.code, "VERSION_CONFLICT")
            return run
        self.race([accept_conflict(callback) for callback in callbacks])
        self.assertEqual(SupplierSupply.objects.filter(is_preferred=True).count(), 1)

    def test_concurrent_same_command_is_applied_once(self):
        ctx = self.ctx("buyer")
        data = {"operationId":uuid4(), "supplierId":self.profile.supplier_id, "itemIds":[self.item.pk], "kind":"purchase", "enabled":True, "isPreferred":True, "note":""}
        results = self.race([lambda:create(ctx,data),lambda:create(ctx,data)])
        self.assertEqual(results[0], results[1])
        self.assertEqual(SupplierSupply.objects.count(), 1)

    def test_concurrent_delete_replays_once(self):
        row = SupplierSupply.objects.create(supplier=self.profile.supplier, item=self.item, kind="purchase", created_by_user_id="buyer")
        ctx = self.ctx("buyer")
        data = {"operationId":uuid4(), "expectedVersion":1, "itemId":self.item.pk}
        result = self.race([lambda:delete(ctx,row.pk,data), lambda:delete(ctx,row.pk,data)])
        self.assertEqual(result[0], result[1])
        self.assertFalse(SupplierSupply.objects.exists())

    def test_concurrent_delete_and_edit_conflict_without_server_error(self):
        from ..shared.errors import DomainError
        row = SupplierSupply.objects.create(supplier=self.profile.supplier, item=self.item, kind="purchase", created_by_user_id="buyer")
        ctx = self.ctx("buyer")
        def accepted(callback):
            try:
                return callback()
            except DomainError as exc:
                self.assertIn(exc.code, ["NOT_FOUND", "VERSION_CONFLICT"])
                return exc.code
        self.race([
            lambda:accepted(lambda:delete(ctx,row.pk,{"operationId":uuid4(),"expectedVersion":1,"itemId":self.item.pk})),
            lambda:accepted(lambda:patch(ctx,row.pk,{"operationId":uuid4(),"expectedVersion":1,"note":"并发维护"})),
        ])
