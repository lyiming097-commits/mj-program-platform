from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase

from ..catalogs.models import Item
from ..material_sync.models import MaterialSyncBinding
from ..material_sync.writer import apply_materials
from ..bom.calculation_services import calculate
from ..bom.product_archive_client import ProductArchiveSnapshot
from .base import ProcurementMixin
from .test_material_sync import material, page


@skipUnless(connection.vendor == "postgresql", "Requires isolated PostgreSQL")
class MaterialSyncPostgreSQLTests(ProcurementMixin, TransactionTestCase):
    def test_concurrent_upserts_keep_one_uuid_and_newest_revision(self):
        barrier = Barrier(2)
        from datetime import timedelta
        from django.utils import timezone
        new = material(materialName="较新版本")
        old = material(updatedAt=(timezone.now() - timedelta(hours=1)).isoformat())

        def run(row):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                apply_materials([row])
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(run, [old, new]))
        self.assertEqual(Item.objects.filter(code="MAT-1").count(), 1)
        self.assertEqual(MaterialSyncBinding.objects.get(pk=1).item.name, "较新版本")

    def test_bom_remote_reads_are_outside_business_transaction(self):
        task = self.received_task()
        row = material(materialCode=self.item.code)
        source = {"ok": True, "items": [{"product": {"id": 1, "kingdeeCode": self.item.code}, "bom": {"revision": "r1", "treeRows": [{"id": 1, "materialId": 1, "materialCode": self.item.code, "materialName": row["materialName"], "unit": "件", "quantity": "1", "supplyType": "外购"}]}}]}

        def remote_bom(**kwargs):
            self.assertFalse(connection.in_atomic_block)
            return ProductArchiveSnapshot(source, "fresh")

        def remote_materials(params):
            self.assertFalse(connection.in_atomic_block)
            return page([row])

        with patch("procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_boms", side_effect=remote_bom), patch("procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_materials", side_effect=remote_materials):
            preview = calculate(self.ctx("buyer"), {"taskProductId": task["products"][0]["id"], "expectedVersion": task["version"]}, preview=True)
        self.assertTrue(preview["canConfirm"])
