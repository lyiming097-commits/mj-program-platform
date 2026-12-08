from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from itertools import count
from time import monotonic
from threading import Thread
from unittest.mock import patch
from django.db import connection, close_old_connections
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from .stock_query_reference import read_stock as reference
from ..inventory.stock_query import read_stock
from ..inventory.stock_refresh import publish
from ..inventory.stock_models import WarehouseStockSnapshot,WarehouseStockRow,WarehouseStockState
from ..inventory import stock_retention as retention
from ..inventory.warehouse_summary import PrefetchedExport,export_stock
from ..warehouse_sync.summary_reader import read_summary
from ..shared.errors import DomainError

class StockLoadingTests(PartsPlanningFixtures,ProcurementMixin,TransactionTestCase):
    def snapshot(self,count_rows=55):
        self.remote.advance();data=read_summary();template=data['rows'][0]
        data['rows']=[{**deepcopy(template),'materialId':str(n),'code':f'READ-{n:05}','positions':[], 'name':f'库存验证 {n}'} for n in range(count_rows)]
        return publish(data)
    def test_single_collection_matches_all_reference_fields_and_out_of_range(self):
        self.snapshot()
        for params in [dict(page=1),dict(page=3),dict(page=99),dict(page=1,companyId='18'),dict(page=1,ledgerId=str(self.ledger.pk)),dict(page=1,filters='{"name":"不存在"}')]:
            with CaptureQueriesContext(connection) as sql:
                actual=read_stock(params)
            self.assertEqual(actual,reference(params))
            self.assertEqual(sum('bindings AS (' in q['sql'] for q in sql),1)
        self.assertEqual(read_stock({},legacy=True),reference({},legacy=True))
        with CaptureQueriesContext(connection) as sql:
            directory=self.api('get','inventory/warehouse-companies')
        self.assertTrue(directory['snapshotId']);self.assertEqual(directory['companies'],self.remote.companies)
        self.assertFalse(any('warehouse_stock_rows' in q['sql'] for q in sql))
    def test_partial_cleanup_resumes_and_list_export_share_expiration(self):
        old=self.snapshot(25)
        WarehouseStockSnapshot.objects.filter(pk=old.pk).update(created_at=timezone.now()-timedelta(hours=2))
        self.snapshot();self.snapshot()
        retention._next_scan=0
        with patch('procurement_management_api.warehouse_sync.history_cleanup.monotonic', side_effect=count(monotonic(), 0.6)):
            self.assertEqual(retention.cleanup(budget=1.5,batch_size=7),7)
        self.assertEqual(WarehouseStockRow.objects.filter(snapshot=old).count(),18)
        for read in [lambda:read_stock({'snapshotId':str(old.pk)}),lambda:PrefetchedExport(export_stock({'snapshotId':str(old.pk)}))]:
            with self.assertRaises(DomainError) as caught:read()
            self.assertEqual(caught.exception.code,'STOCK_SNAPSHOT_EXPIRED')
        retention.cleanup()
        self.assertFalse(WarehouseStockSnapshot.objects.filter(pk=old.pk).exists())
        with CaptureQueriesContext(connection) as sql:
            retention.cleanup()
        self.assertEqual(len(sql),0)
        self.assertEqual(WarehouseStockSnapshot.objects.count(),2)
    def test_started_export_survives_concurrent_publish_and_cleanup_then_releases(self):
        old=self.snapshot(2005)
        WarehouseStockSnapshot.objects.filter(pk=old.pk).update(created_at=timezone.now()-timedelta(hours=2))
        self.snapshot(1)
        stream=PrefetchedExport(export_stock({'snapshotId':str(old.pk)}))
        self.assertTrue(connection.in_atomic_block)
        failures=[]
        def concurrent():
            close_old_connections()
            try:
                self.snapshot(1);retention._next_scan=0;retention.cleanup()
            except BaseException as error:failures.append(error)
            finally:close_old_connections()
        worker=Thread(target=concurrent);worker.start();worker.join(20)
        self.assertFalse(worker.is_alive());self.assertEqual(failures,[])
        content=''.join(stream);stream.close()
        self.assertEqual(len(content.splitlines()),2006)
        self.assertFalse(connection.in_atomic_block)
        self.assertFalse(WarehouseStockSnapshot.objects.filter(pk=old.pk).exists())
        # An early client close must also release the generator-owned transaction.
        stream=PrefetchedExport(export_stock({}));self.assertTrue(connection.in_atomic_block)
        stream.close();self.assertFalse(connection.in_atomic_block)
    def test_cleanup_deletes_positions_and_database_mutex_excludes_other_workers(self):
        from threading import Event
        from ..inventory.stock_models import WarehouseStockPosition
        self.remote.advance();old=publish(read_summary())
        WarehouseStockSnapshot.objects.filter(pk=old.pk).update(created_at=timezone.now()-timedelta(hours=2))
        self.assertTrue(WarehouseStockPosition.objects.filter(row__snapshot=old).exists())
        self.snapshot(1);self.snapshot(1);retention._next_scan=0
        acquired,release=Event(),Event()
        def owner():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT pg_advisory_lock(%s)',[retention.LOCK_ID]);acquired.set();release.wait(10)
                    cursor.execute('SELECT pg_advisory_unlock(%s)',[retention.LOCK_ID])
            finally:close_old_connections()
        worker=Thread(target=owner);worker.start()
        try:
            self.assertTrue(acquired.wait(5));self.assertEqual(retention.cleanup(),0)
            self.assertTrue(WarehouseStockRow.objects.filter(snapshot=old).exists())
        finally:release.set();worker.join(10)
        with CaptureQueriesContext(connection) as sql:
            retention.cleanup()
        self.assertFalse(WarehouseStockSnapshot.objects.filter(pk=old.pk).exists())
        self.assertFalse(any('SELECT' in q['sql'] and 'warehouse_stock_rows' in q['sql'] and '"payload"' in q['sql'] for q in sql))
