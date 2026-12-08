"""Batching, snapshot fallback and lock-set regressions for large BOM reads."""
from copy import deepcopy
import os
from unittest.mock import patch
from django.db import connection, transaction
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from .base import ProcurementTests
from .test_material_sync import material
from .test_parts_planning import PartsPlanningFixtures
from ..material_sync.writer import apply_materials
from ..warehouse_sync.live_inventory import apply_inventory_read, read_inventory
from ..warehouse_sync.inventory_preparation import prepare_inventory_read
from ..warehouse_sync.summary_reader import read_summary
from ..warehouse_sync.history_cleanup import cleanup_history
from ..shared.errors import DomainError
from ..catalogs.models import Item


class PartsLoadOptimizationTests(PartsPlanningFixtures, ProcurementTests):
    def test_289_unchanged_materials_have_bounded_queries(self):
        rows = [material(i+8000, materialCode=f'BATCH-{i}') for i in range(289)]
        apply_materials(rows)
        with CaptureQueriesContext(connection) as queries:
            result = apply_materials(rows)
        self.assertEqual(result['unchanged'], 289)
        self.assertLessEqual(len(queries), 12)
        self.assertFalse(any('FROM "items"' in q['sql'] and 'FOR UPDATE' in q['sql'] for q in queries))

    def test_unchanged_refresh_does_not_lock_all_items_and_revalidates_change(self):
        read = read_inventory(None, [self.item.pk])
        apply_inventory_read(deepcopy(read))
        prepared = prepare_inventory_read(read)
        self.assertEqual(prepared['itemLocks'], set())
        changed = deepcopy(read)
        changed['rows'][0]['safetyQuantity'] = '999.000000'
        # Simulate content changing after preparation. The stale lock set must
        # be discarded and rebuilt, never silently applied without Item locks.
        with patch('procurement_management_api.warehouse_sync.live_inventory.lock_items', wraps=__import__(
                'procurement_management_api.inventory.warehouse_plans', fromlist=['lock_items']).lock_items) as locks:
            apply_inventory_read(changed, prepared=prepared)
        self.assertIn({self.item.pk}, [set(call.args[0]) for call in locks.call_args_list])

    def test_workbench_projection_keeps_inventory_and_full_source_is_available(self):
        task = self.received_task()
        from ..tasks.parts_planning import preview
        data = {'taskProductId': task['products'][0]['id'], 'expectedVersion': task['version'], 'liveInventory': True}
        full = preview(self.ctx('buyer'), data)
        compact = preview(self.ctx('buyer'), {**data, 'projection': 'workbench'})
        self.assertEqual(compact['id'], full['id'])
        self.assertNotIn('bomSourceSnapshot', compact)
        self.assertNotIn('sourceSnapshot', compact['lines'][0])
        self.assertIn('bomSourceSnapshot', full)
        self.assertEqual(compact['inventory']['signature'], full['inventory']['signature'])

    def test_targeted_post_is_one_snapshot_and_only_405_falls_back(self):
        # The real adapter still validates identities/totals; this test isolates
        # selection of transport and its downgrade policy.
        from ..warehouse_sync.client import WarehouseClient
        codes = [f'TARGET-{i}' for i in range(201)]
        Item.objects.bulk_create([Item(code=c, name=c, unit='件', created_by_user_id='test') for c in codes])
        ids = list(Item.objects.filter(code__in=codes).values_list('pk', flat=True))
        page = {'ok':True, 'scope':'all-companies', 'scopeSignature':'scope', 'contentSignature':'same',
            'snapshotId':'same', 'asOf':'2026-11-18T01:00:00Z', 'companies':[], 'nextCursor':None,
            'items':[{'code':c, 'matched':False, 'positions':[]} for c in codes]}
        with patch.object(WarehouseClient, 'page', return_value=page) as request:
            result = read_summary(ids)
        self.assertEqual(len(result['rows']), 201)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.kwargs['method'], 'POST')
        for status in (403, 502, 503):
            with patch.object(WarehouseClient, 'page', side_effect=DomainError('rejected', status=status)) as request:
                with self.assertRaises(DomainError): read_summary(ids)
                self.assertEqual(request.call_count, 1)
        with patch.object(WarehouseClient, 'page', side_effect=[DomainError('old', status=405),
                {**page, 'items':[]}]) as request:
            result = read_summary(ids)
        self.assertEqual(len(result['rows']),201)
        self.assertEqual(request.call_count, 2)
        self.assertNotIn('method',request.call_args.kwargs)
        with patch.object(WarehouseClient, 'page', return_value={}) as request:
            with self.assertRaises(DomainError): read_summary(ids)
            self.assertEqual(request.call_count, 1)
        first = {**page, 'items':page['items'][:100], 'nextCursor':'page-2'}
        second = {**page, 'items':page['items'][100:]}
        with patch.object(WarehouseClient, 'page', side_effect=[first,second]) as request:
            self.assertEqual(len(read_summary(ids)['rows']),201)
            self.assertEqual([c.kwargs['method'] for c in request.call_args_list],['POST','POST'])
        for field in ('snapshotId','contentSignature','asOf'):
            with patch.object(WarehouseClient, 'page', side_effect=[first,{**second,field:'changed'}]) as request:
                with self.assertRaises(DomainError): read_summary(ids)
                self.assertEqual(request.call_count,2)
        # Downgrading after a snapshot has started would mix observations.
        for status in (405,409):
            with patch.object(WarehouseClient, 'page', side_effect=[first,DomainError('expired',status=status)]) as request:
                with self.assertRaises(DomainError): read_summary(ids)
                self.assertEqual(request.call_count,2)


class CleanupPauseTests(TransactionTestCase):
    def test_pause_is_fail_closed_for_auto_and_manual_entry(self):
        for value in ('1', 'invalid', ''):
            with patch.dict(os.environ, {'PROCUREMENT_HISTORY_CLEANUP_PAUSED': value}), CaptureQueriesContext(connection) as queries:
                result = cleanup_history()
            self.assertEqual(result['skips'], {'cleanup_paused': 1})
            self.assertEqual(result['batches'], 0)
            self.assertEqual(len(queries), 0)
