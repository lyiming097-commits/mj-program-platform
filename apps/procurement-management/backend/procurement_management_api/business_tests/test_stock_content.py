from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from unittest.mock import patch
from django.core.management import call_command
from django.db import connection, connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..inventory.stock_refresh import publish
from ..inventory.stock_query import read_stock
from ..inventory.stock_models import WarehouseStockSnapshot, WarehouseStockRow, WarehouseStockPosition
from ..inventory import stock_retention as retention
from ..inventory.warehouse_summary import export_stock, PrefetchedExport
from ..warehouse_sync.summary_reader import read_summary
from ..warehouse_sync.live_inventory import apply_inventory_read
from ..shared.errors import DomainError
from ..management.commands.materialize_stock_content import materialize


class StockContentTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def snapshot(self):
        # Observation time changes while the upstream position stockVersion stays stable.
        self.remote.as_of=timezone.now().isoformat()
        return publish(read_summary())

    def test_identical_refresh_keeps_generation_metadata_and_applies_facts(self):
        root=self.snapshot()
        count=WarehouseStockRow.objects.count(),WarehouseStockPosition.objects.count()
        with patch('procurement_management_api.inventory.stock_refresh.apply_inventory_read',wraps=apply_inventory_read) as facts:
            second=self.snapshot();third=self.snapshot()
        self.assertEqual(facts.call_count,2)
        self.assertEqual(second.content_owner_id,root.pk)
        self.assertEqual(third.content_owner_id,root.pk)
        self.assertNotEqual(root.as_of,second.as_of)
        self.assertEqual(count,(WarehouseStockRow.objects.count(),WarehouseStockPosition.objects.count()))
        self.assertEqual(second.publish_metrics['rowsWritten'],0)
        self.assertEqual(second.publish_metrics['positionsWritten'],0)
        self.assertEqual(second.publish_metrics['reused'],1)
        if connection.vendor=='postgresql':
            data=read_stock({'snapshotId':str(second.pk)})
            self.assertEqual(data['snapshotId'],str(second.pk))
            self.assertEqual(data['asOf'],second.as_of.isoformat())
            self.assertTrue(data['items'])
            self.assertIn(str(second.pk),''.join(export_stock({'snapshotId':str(second.pk)})))

    def test_changes_and_missing_legacy_digest_write_independent_content(self):
        root=self.snapshot()
        WarehouseStockSnapshot.objects.filter(pk=root.pk).update(display_digest='')
        fresh=self.snapshot();self.assertIsNone(fresh.content_owner_id)
        self.remote.set_stock(self.item,'12.123456')
        changed=self.snapshot();self.assertIsNone(changed.content_owner_id)
        self.assertNotEqual(changed.display_digest,fresh.display_digest)
        self.remote.companies[0]['name']+='更名'
        directory=self.snapshot();self.assertIsNone(directory.content_owner_id)
        with patch.dict('os.environ',{'PROCUREMENT_STOCK_CONTENT_REUSE':'0'}):
            self.assertIsNone(self.snapshot().content_owner_id)

    def test_local_material_link_change_invalidates_same_physical_fact_content(self):
        read=read_summary()
        code=self.item.code
        self.item.code='LOCAL-LINK-PENDING';self.item.save()
        root=publish(read)
        original=WarehouseStockPosition.objects.get(row__snapshot=root).fact
        self.assertIsNone(original.item_id)
        self.item.code=code;self.item.save()
        linked=self.snapshot()
        current=WarehouseStockPosition.objects.get(row__snapshot=linked).fact
        self.assertEqual(current.pk,original.pk)
        self.assertEqual(current.item_id,self.item.pk)
        self.assertIsNone(linked.content_owner_id)
        self.assertNotEqual(root.display_digest,linked.display_digest)

    def test_retention_protects_root_but_not_expired_generation(self):
        if connection.vendor!='postgresql':
            self.skipTest('PostgreSQL reader/cleanup')
        root=self.snapshot();ref=self.snapshot();current=self.snapshot()
        old=timezone.now()-timedelta(hours=2)
        WarehouseStockSnapshot.objects.filter(pk=root.pk).update(created_at=old)
        retention._next_scan=0;retention.cleanup()
        self.assertTrue(WarehouseStockRow.objects.filter(snapshot=root).exists())
        self.assertTrue(read_stock({'snapshotId':str(ref.pk)})['items'])
        WarehouseStockSnapshot.objects.filter(pk=ref.pk).update(created_at=old)
        self.remote.set_stock(self.item,'2');self.snapshot()
        for reader in [lambda:read_stock({'snapshotId':str(ref.pk)}),lambda:PrefetchedExport(export_stock({'snapshotId':str(ref.pk)}))]:
            with self.assertRaises(DomainError) as caught:reader()
            self.assertEqual(caught.exception.code,'STOCK_SNAPSHOT_EXPIRED')
        retention._next_scan=0;retention.cleanup()
        self.assertFalse(WarehouseStockSnapshot.objects.filter(pk=ref.pk).exists())
        self.assertTrue(WarehouseStockSnapshot.objects.filter(pk=root.pk).exists())
        WarehouseStockSnapshot.objects.filter(pk=current.pk).update(created_at=old)
        self.remote.set_stock(self.item,'3');self.snapshot()
        retention._next_scan=0;retention.cleanup()
        self.assertFalse(WarehouseStockSnapshot.objects.filter(pk=root.pk).exists())

    def test_rollback_materialization_is_verified_idempotent_and_readable(self):
        root=self.snapshot();ref=self.snapshot()
        expected=WarehouseStockPosition.objects.filter(row__snapshot=root).count()
        with patch.dict('os.environ',{'PROCUREMENT_STOCK_CONTENT_REUSE':'0'}):
            call_command('materialize_stock_content',apply=True,stdout=StringIO())
            call_command('materialize_stock_content',apply=True,stdout=StringIO())
        ref.refresh_from_db();self.assertIsNone(ref.content_owner_id)
        self.assertEqual(WarehouseStockRow.objects.filter(snapshot=ref).count(),ref.material_count)
        self.assertEqual(WarehouseStockPosition.objects.filter(row__snapshot=ref).count(),expected)
        self.assertEqual(list(WarehouseStockRow.objects.filter(snapshot=ref).values_list('payload',flat=True)),list(WarehouseStockRow.objects.filter(snapshot=root).values_list('payload',flat=True)))

    def test_materialization_interruption_rolls_back_then_resumes(self):
        root=self.snapshot();ref=self.snapshot()
        with patch('procurement_management_api.management.commands.materialize_stock_content.copy_positions',side_effect=RuntimeError('中断')):
            with self.assertRaises(RuntimeError):materialize(ref.pk)
        ref.refresh_from_db()
        self.assertEqual(ref.content_owner_id,root.pk)
        self.assertFalse(WarehouseStockRow.objects.filter(snapshot=ref).exists())
        materialize(ref.pk)
        fields=('fact_id','company_id','qualified','occupied','pending','allocatable','payload')
        original=list(WarehouseStockPosition.objects.filter(row__snapshot=root).order_by('fact_id').values(*fields))
        copied=list(WarehouseStockPosition.objects.filter(row__snapshot=ref).order_by('fact_id').values(*fields))
        self.assertEqual(original,copied)

    def test_reference_export_remains_complete_while_publish_and_cleanup_remove_content(self):
        if connection.vendor!='postgresql':
            self.skipTest('PostgreSQL repeatable read and retention mutex')
        root=self.snapshot();ref=self.snapshot()
        self.remote.set_stock(self.item,'12');first=read_summary()
        self.remote.set_stock(self.item,'13');second=read_summary()
        stream=PrefetchedExport(export_stock({'snapshotId':str(ref.pk)}))
        def replace_and_clean():
            try:
                WarehouseStockSnapshot.objects.filter(pk__in=[root.pk,ref.pk]).update(created_at=timezone.now()-timedelta(hours=2))
                publish(first);publish(second)
                retention._next_scan=0;retention.cleanup()
                return WarehouseStockSnapshot.objects.filter(pk=root.pk).exists()
            finally:
                connections.close_all()
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                self.assertFalse(pool.submit(replace_and_clean).result(timeout=30))
            content=''.join(stream)
            self.assertIn(str(ref.pk),content)
            self.assertIn(self.item.code,content)
        finally:
            stream.close()
