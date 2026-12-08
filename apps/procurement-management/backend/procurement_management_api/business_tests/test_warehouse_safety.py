from .stock_snapshot_fixtures import RefreshedStockFixture
from decimal import Decimal
from .base import ProcurementTests
from ..inventory.models import InventoryPolicy, WarehouseInventoryFact, WarehouseMaterialThreshold
from ..inventory.queries import policy_projection
from ..shared.errors import DomainError


class WarehouseSafetyTests(RefreshedStockFixture, ProcurementTests):
    def setUp(self):
        super().setUp()
        self.remote = self.default_warehouse
        self.remote.safety[str(self.item.pk)] = '5.123456'

    def policy_payload(self, **changes):
        return {'ledgerId': str(self.ledger.pk), 'itemId': str(self.item.pk),
                'targetQuantity': '20', 'replenishmentDays': 7, 'dailyConsumption': '1', **changes}

    def test_empty_unit_and_zero_safety_directory_is_readable(self):
        self.item.unit=''
        self.item.save(update_fields=['unit'])
        self.remote.safety[str(self.item.pk)]='0.000000'
        from ..warehouse_sync.summary_reader import read_summary
        read=read_summary()
        row=next(row for row in read['rows'] if row['code']==self.item.code)
        self.assertEqual((row['unit'],row['safetyQuantity']),('','0.000000'))
        self.assertTrue(read['full'])

    def test_zero_stock_threshold_is_shared_across_ledgers_and_not_summed_by_warehouse(self):
        self.remote.warehouses = []
        row = self.refreshed_summary('inventory/warehouse-summary')['items'][0]
        self.assertEqual(row['safetyQuantity'], '5.123456')
        self.assertFalse(WarehouseInventoryFact.objects.exists())
        for ledger in (self.ledger, self.other):
            policy = InventoryPolicy.objects.create(ledger=ledger, item=self.item,
                safety_quantity=99, created_by_user_id='test')
            result = policy_projection(policy)
            self.assertEqual(result['safetyQuantity'], '5.123456')
            self.assertEqual(Decimal(result['suggestedQuantity']), Decimal('5.123456'))
            self.assertEqual(result['safetySource'], 'warehouse-management')
        self.assertEqual(WarehouseMaterialThreshold.objects.count(), 1)

    def test_save_ignores_legacy_safety_input_and_validates_target_against_warehouse(self):
        policy = self.api('post', 'inventory/policies', self.policy_payload(safetyQuantity='999'),
                          user='buyer', status=201)['item']
        self.assertEqual(policy['safetyQuantity'], '5.123456')
        self.assertEqual(InventoryPolicy.objects.get().safety_quantity, 0)
        legacy = InventoryPolicy.objects.get()
        legacy.safety_quantity = 99
        legacy.save()
        self.api('put', f"inventory/policies/{policy['id']}", self.policy_payload(
            targetQuantity='5.123455', safetyQuantity='0', expectedVersion=policy['version']), user='buyer', status=400)
        result = self.api('put', f"inventory/policies/{policy['id']}", self.policy_payload(
            targetQuantity='5.123456', expectedVersion=policy['version']), user='buyer')['item']
        self.assertEqual(result['targetQuantity'], '5.123456')
        self.assertEqual(InventoryPolicy.objects.get().safety_quantity, 99)

    def test_refresh_changes_forecast_without_overwriting_purchase_target(self):
        policy = self.api('post', 'inventory/policies', self.policy_payload(targetQuantity='6'), status=201)['item']
        self.remote.safety[str(self.item.pk)] = '12.000001'
        self.remote.advance()
        self.refreshed_summary('inventory/warehouse-summary')
        result = self.api('get', f"inventory/policies/{policy['id']}")['item']
        self.assertEqual(result['safetyQuantity'], '12.000001')
        self.assertEqual(Decimal(result['effectiveTargetQuantity']), Decimal('12.000001'))
        self.assertEqual(Decimal(result['suggestedQuantity']), Decimal('19.000001'))
        self.assertEqual(Decimal(result['targetQuantity']), Decimal(6))

    def test_missing_or_invalid_threshold_fails_complete_read_and_preserves_cache(self):
        self.refreshed_summary('inventory/warehouse-summary')
        original = self.remote.page
        from unittest.mock import patch
        for value in (None, '-1.000000', 'NaN', '1.1234567'):
            def invalid(*args, **kwargs):
                result = original(*args, **kwargs)
                result['items'][0]['safetyQuantity'] = value
                return result
            with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page', side_effect=invalid):
                self.refreshed_summary('inventory/warehouse-summary', status=502)
            self.assertEqual(WarehouseMaterialThreshold.objects.get().safety_quantity, Decimal('5.123456'))

    def test_unmatched_material_never_falls_back_to_local_threshold(self):
        policy = InventoryPolicy.objects.create(ledger=self.ledger, item=self.item,
            safety_quantity=99, target_quantity=100, created_by_user_id='test')
        self.refreshed_summary('inventory/warehouse-summary')
        self.remote.items = lambda: []
        self.remote.advance()
        self.refreshed_summary('inventory/warehouse-summary')
        result = policy_projection(policy)
        self.assertIsNone(result['safetyQuantity'])
        self.assertIsNone(result['suggestedQuantity'])

    def test_read_failure_rolls_back_parameter_save(self):
        from unittest.mock import patch
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page',
                   side_effect=DomainError('仓储读取失败', status=503)):
            self.api('post', 'inventory/policies', self.policy_payload(), user='buyer', status=503)
        self.assertFalse(InventoryPolicy.objects.exists())
        self.assertFalse(WarehouseMaterialThreshold.objects.exists())

    def test_confirmation_remains_idempotent_across_read_times(self):
        policy = self.api('post', 'inventory/policies', self.policy_payload(), status=201)['item']
        payload = {'expectedVersion': policy['version'], 'quantity': '20',
                   'requestedDueDate': self.due, 'note': '补充安全库存'}
        path = f"inventory/policies/{policy['id']}/confirm-stock"
        first = self.api('post', path, payload)['item']
        self.remote.advance()
        second = self.api('post', path, payload)['item']
        self.assertEqual(first['id'], second['id'])
