from .stock_snapshot_fixtures import RefreshedStockFixture
"""The real inventory-summary read must not query once per cached position."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal

from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils.dateparse import parse_datetime

from .base import ProcurementTests
from ..catalogs.models import Item
from ..inventory.models import WarehouseInventoryFact, WarehouseMaterialThreshold
from ..shared.errors import DomainError
from ..warehouse_sync.live_inventory import apply_inventory_read
from ..warehouse_sync.summary_reader import read_summary


class WarehouseReadPerformanceTests(RefreshedStockFixture, ProcurementTests):
    def test_repeated_summary_has_bounded_queries_as_materials_grow(self):
        self.refreshed_summary('inventory/warehouse-summary')
        with CaptureQueriesContext(connection) as single:
            self.refreshed_summary('inventory/warehouse-summary')
        Item.objects.bulk_create([Item(code=f'PERF-{index}', name=f'性能物料 {index}',
            unit='件', kind='material', default_supply='buy', created_by_user_id='test')
            for index in range(24)])
        self.refreshed_summary('inventory/warehouse-summary')
        with CaptureQueriesContext(connection) as many:
            result = self.refreshed_summary('inventory/warehouse-summary')
        self.assertEqual(len(result['items']), 25)
        self.assertLessEqual(len(many), len(single) + 5)
        self.assertLessEqual(len(many), 40)

    def test_read_time_advances_without_changing_versions_and_changed_stock_advances_once(self):
        self.default_warehouse.set_stock(self.item, '8.123456', reserved='2.000001')
        self.default_warehouse.safety[str(self.item.pk)] = '5.123456'
        self.refreshed_summary('inventory/warehouse-summary')
        fact = WarehouseInventoryFact.objects.get()
        threshold = WarehouseMaterialThreshold.objects.get()
        before = (fact.row_version, threshold.row_version)
        updated = fact.updated_at
        # Keep the physical content/version identical; only the observation time changes.
        self.default_warehouse.as_of = (fact.as_of + timedelta(seconds=1)).isoformat()
        self.refreshed_summary('inventory/warehouse-summary')
        fact.refresh_from_db()
        threshold.refresh_from_db()
        self.assertEqual((fact.row_version, threshold.row_version), before)
        self.assertEqual(fact.as_of, parse_datetime(self.default_warehouse.as_of))
        self.assertEqual(threshold.as_of, fact.as_of)
        self.assertGreater(fact.updated_at, updated)
        self.default_warehouse.set_stock(self.item, '9.123456', reserved='2.000001')
        self.default_warehouse.safety[str(self.item.pk)] = '6.123456'
        self.refreshed_summary('inventory/warehouse-summary')
        fact.refresh_from_db()
        threshold.refresh_from_db()
        self.assertEqual((fact.row_version, threshold.row_version), (before[0]+1, before[1]+1))
        self.assertEqual(fact.qualified_on_hand, Decimal('9.123456'))
        self.assertEqual(threshold.safety_quantity, Decimal('6.123456'))

    def test_older_stock_read_rolls_back_threshold_and_other_position_updates(self):
        self.default_warehouse.warehouses = ['1', '2']
        self.refreshed_summary('inventory/warehouse-summary')
        read = read_summary()
        future = parse_datetime(read['checkedAt']) + timedelta(seconds=1)
        WarehouseInventoryFact.objects.filter(warehouse_external_id='2').update(as_of=future)
        original = list(WarehouseInventoryFact.objects.order_by('pk').values())
        thresholds = list(WarehouseMaterialThreshold.objects.values())
        read['rows'][0]['safetyQuantity'] = '100.000000'
        with self.assertRaises(DomainError) as caught:
            with transaction.atomic():
                apply_inventory_read(deepcopy(read))
        self.assertEqual(caught.exception.code, 'WAREHOUSE_STOCK_CHANGED')
        self.assertEqual(list(WarehouseInventoryFact.objects.order_by('pk').values()), original)
        self.assertEqual(list(WarehouseMaterialThreshold.objects.values()), thresholds)

    def test_partial_read_keeps_other_material_current_and_full_read_invalidates_missing(self):
        other = Item.objects.create(code='OTHER-MATERIAL', name='其他物料', unit='件',
            kind='material', created_by_user_id='test')
        self.refreshed_summary('inventory/warehouse-summary')
        read = read_summary([self.item.pk])
        apply_inventory_read(read)
        self.assertTrue(WarehouseInventoryFact.objects.get(item=other).is_current)
        self.assertTrue(WarehouseMaterialThreshold.objects.get(item=other).is_current)
        self.default_warehouse.items = lambda: [self.item]
        self.refreshed_summary('inventory/warehouse-summary')
        self.assertFalse(WarehouseInventoryFact.objects.get(item=other).is_current)
        self.assertFalse(WarehouseMaterialThreshold.objects.get(item=other).is_current)
