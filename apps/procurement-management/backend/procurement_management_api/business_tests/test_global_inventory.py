from .stock_snapshot_fixtures import RefreshedStockFixture
from copy import deepcopy
from decimal import Decimal
from importlib import import_module
from types import SimpleNamespace
from django.apps import apps
from django.db import connection
from django.utils import timezone

from django.test import TransactionTestCase
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from ..bom.disposition_services import disposition_source
from ..bom.models import BomRun, MaterialDisposition
from ..inventory.models import InventorySnapshot, InventoryReservation, InventoryTransferRequest, WarehouseInventoryFact
from ..purchases.models import PurchaseOrderLine
from ..warehouse_sync.models import WarehouseObjectBinding, WarehouseSyncBinding
from ..warehouse_sync.live_inventory import read_inventory, apply_inventory_read


class GlobalInventoryTests(RefreshedStockFixture, PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def test_summary_retains_complete_company_directory_without_stock(self):
        self.remote.warehouses = []
        response = self.refreshed_summary('inventory/warehouse-summary')
        self.assertEqual(response['companies'], self.remote.companies)
        self.assertFalse(response['items'][0]['positions'])
        self.assertEqual(response['scope'], 'all-companies')

    def test_missing_or_inconsistent_company_directory_is_rejected(self):
        original = self.remote.page
        for invalid in ('missing', 'duplicate', 'identity', 'page'):
            def page(resource, ledger, cursor=None, **kwargs):
                from copy import deepcopy
                response = deepcopy(original(resource, ledger, cursor, **kwargs))
                if invalid == 'missing':
                    response.pop('companies')
                elif invalid == 'duplicate':
                    response['companies'].append(response['companies'][0])
                elif invalid == 'identity':
                    response['companies'][0]['name'] = '不一致的公司'
                elif cursor:
                    response['companies'][0]['name'] = '翻页时改变公司'
                else:
                    response.update(items=[], nextCursor='second')
                return response
            self.warehouse_mock.side_effect = page
            self.refreshed_summary('inventory/warehouse-summary', status=502)

    def test_summary_without_bindings_is_global_deduplicated_and_retains_unmatched(self):
        self.remote.warehouses = ['1', '2']
        self.remote.set_stock(self.item, '8.123456', reserved='2.000001')
        self.remote.set_stock(self.item, '4', warehouse='2')
        unknown = SimpleNamespace(pk='unmatched', code='UNMATCHED', name='未匹配物料', unit='米')
        self.remote.items = lambda: [self.item, unknown]
        first = self.refreshed_summary('inventory/warehouse-summary')['items']
        second = self.refreshed_summary('inventory/warehouse-summary?ledgerId='+str(self.other.pk))['items']
        self.assertEqual(first, second)
        self.assertFalse(WarehouseSyncBinding.objects.exists())
        row = next(value for value in first if value['code'] == self.item.code)
        self.assertEqual(row['qualifiedOnHand'], '12.123456')
        self.assertEqual(row['freeQuantity'], '10.123455')
        self.assertEqual(len(row['positions']), 2)
        self.assertEqual(len({p['companyId'] for p in row['positions']}), 2)
        self.assertIsNone(next(value for value in first if value['code'] == 'UNMATCHED')['itemId'])
        self.assertEqual(WarehouseInventoryFact.objects.count(), 4)

    def test_other_ledger_cannot_silently_reserve_unbound_company_stock(self):
        self.remote.warehouses = ['1', '2']
        self.remote.set_stock(self.item, '18')
        task = self.received_task()
        run = self.preview(task)
        self.save(task, run)
        other = self.received_in_ledger(self.other)
        run = self.preview(other)
        self.assertEqual(Decimal(run['inventory']['rows'][0]['freeQuantity']), Decimal(8))
        original = self.remote.page
        def page(resource, ledger_id, *args, **kwargs):
            response = original(resource, self.ledger.pk if resource == 'bindings' else ledger_id, *args, **kwargs)
            if resource == 'bindings' and str(ledger_id) == str(self.other.pk):
                for row in response['items']:
                    row['payload'].update(ledgerId=str(self.other.pk), companyId='18')
                    if row['payload']['type'] == 'connection':
                        row['payload']['warehouseIds'] = ['2']
            return response
        self.warehouse_mock.side_effect = page
        self.assertEqual(self.save(other, run, status=409)['code'], 'TRANSFER_SOURCE_REQUIRED')
        self.assertEqual(sum(InventoryReservation.objects.filter(status='planned').values_list('quantity', flat=True)), Decimal(10))
        self.assertFalse(PurchaseOrderLine.objects.exists())
        self.assertEqual(InventoryReservation.objects.values('warehouse_fact').distinct().count(), 1)

    def legacy_plan(self, run, *, source='warehouse-management', warehouse='1'):
        line = BomRun.objects.get(pk=run['id']).lines.get()
        disposition = MaterialDisposition.objects.create(ledger=self.ledger, bom_run_line=line,
            source_key=disposition_source(line), action='reserve', quantity=3, confirmed_at=timezone.now(), created_by_user_id='test')
        old = InventorySnapshot.objects.create(ledger=self.ledger, item=self.item, source_app=source,
            warehouse_external_id=warehouse, warehouse_name='旧仓', source_revision=1,
            qualified_on_hand=999, as_of=timezone.now(), created_by_user_id='test')
        return InventoryReservation.objects.create(ledger=self.ledger, disposition=disposition,
            inventory_snapshot=old, quantity=3, created_by_user_id='test')

    def test_known_legacy_real_plan_links_once_and_preserves_snapshot(self):
        self.remote.set_stock(self.item, '10')
        task = self.received_task()
        plan = self.legacy_plan(self.preview(task))
        second = self.received_in_ledger(self.other)
        run = self.preview(second)
        plan.refresh_from_db()
        self.assertIsNotNone(plan.inventory_snapshot_id)
        self.assertIsNotNone(plan.warehouse_fact_id)
        self.assertEqual(Decimal(run['inventory']['rows'][0]['freeQuantity']), Decimal(7))
        self.assertEqual(self.refreshed_summary('inventory/warehouse-summary')['items'][0]['plannedQuantity'], '3.000000')

    def test_unresolved_prototype_plan_blocks_material_instead_of_inflating_stock(self):
        self.remote.set_stock(self.item, '10')
        task = self.received_task()
        plan = self.legacy_plan(self.preview(task), source='prototype', warehouse='unknown')
        result = self.preview(task, status=409)
        self.assertEqual(result['code'], 'WAREHOUSE_LEGACY_PLAN_UNRESOLVED')
        row = self.refreshed_summary('inventory/warehouse-summary')['items'][0]
        self.assertEqual(row['freeQuantity'], '0.000000')
        self.assertTrue(row['planningBlockedReason'])
        plan.refresh_from_db()
        self.assertIsNone(plan.warehouse_fact_id)
        self.assertEqual(plan.quantity, 3)

    def test_replacing_plan_preserves_released_history_and_original_snapshot_reference(self):
        self.remote.set_stock(self.item, '10')
        task = self.received_task()
        old = self.legacy_plan(self.preview(task))
        snapshot_id = old.inventory_snapshot_id
        self.save(task, self.preview(task), supplier=False)
        old.refresh_from_db()
        self.assertEqual(old.status, 'released')
        self.assertEqual(old.inventory_snapshot_id, snapshot_id)
        self.assertEqual(old.quantity, Decimal(3))
        self.assertEqual(InventoryReservation.objects.get(status='planned').quantity, Decimal(10))
        self.assertEqual(InventoryReservation.objects.count(), 2)

    def test_disabled_positions_visible_but_not_allocatable(self):
        self.remote.warehouses = ['1', '2']
        self.remote.set_stock(self.item, '4')
        self.remote.set_stock(self.item, '100', warehouse='2')
        original = self.remote.page
        def page(*args, **kwargs):
            response = original(*args, **kwargs)
            for row in response['items'] if args[0] == 'inventory-summary' else []:
                row['positions'][1].update(warehouseStatus='停用', allocatable=False, allocatableQuantity='0.000000')
                row['positions'][1]['availableQuantity'] = '0.000000'
                row['availableQuantity'] = '4.000000'
                row['allocatableQuantity'] = '4.000000'
            return response
        self.warehouse_mock.side_effect = page
        row = self.refreshed_summary('inventory/warehouse-summary')['items'][0]
        self.assertEqual(row['qualifiedOnHand'], '104.000000')
        self.assertEqual(row['freeQuantity'], '4.000000')
        task = self.received_task()
        self.save(task, self.preview(task))
        from ..purchases.prepurchase_models import PrePurchase
        self.assertEqual(PrePurchase.objects.get().task_quantity, Decimal(6))
        self.assertFalse(PurchaseOrderLine.objects.exists())

    def test_no_warehouses_is_valid_zero_not_missing_material(self):
        self.remote.warehouses = []
        task = self.received_task()
        self.save(task, self.preview(task))
        from ..purchases.prepurchase_models import PrePurchase
        self.assertEqual(PrePurchase.objects.get().task_quantity, Decimal(10))
        self.assertFalse(PurchaseOrderLine.objects.exists())
        self.assertFalse(InventoryReservation.objects.exists())

    def test_full_pagination_and_signature_validation(self):
        original = self.remote.page
        def pages(resource, ledger, cursor=None, **kwargs):
            data = original(resource, ledger, cursor, **kwargs)
            if cursor:
                data['nextCursor'] = None
            else:
                data['items'] = []
                data['nextCursor'] = 'last'
            return data
        self.warehouse_mock.side_effect = pages
        task = self.received_task()
        self.preview(task)
        self.assertEqual(WarehouseInventoryFact.objects.count(), 1)
        def invalid(*args, **kwargs):
            data = pages(*args, **kwargs)
            if len(args) > 2 and args[2]:
                data['contentSignature'] = 'other'
            return data
        self.warehouse_mock.side_effect = invalid
        self.assertEqual(self.preview(task, status=502)['code'], 'WAREHOUSE_INVALID_RESPONSE')

    def test_summary_permission_and_read_failure(self):
        self.refreshed_summary('inventory/warehouse-summary', user='outsider', status=403)
        self.warehouse_mock.assert_not_called()
        self.remote.set_stock(self.item, '6')
        self.refreshed_summary('inventory/warehouse-summary')
        original = self.remote.page
        def invalid(*args, **kwargs):
            data = original(*args, **kwargs)
            del data['items'][0]['positions'][0]['companyName']
            return data
        self.warehouse_mock.side_effect = invalid
        self.refreshed_summary('inventory/warehouse-summary', status=502)
        self.assertEqual(WarehouseInventoryFact.objects.get().qualified_on_hand, 6)

    def test_material_binding_conflict_blocks_bom(self):
        WarehouseObjectBinding.objects.create(ledger=self.other, company_id='18', kind='material', external_id='1',
            target_id=self.own.pk, unit='件', created_by_user_id='test')
        self.assertEqual(self.preview(self.received_task(), status=409)['code'], 'WAREHOUSE_MATERIAL_BINDING_CONFLICT')

    def test_migration_links_only_authoritative_identity_without_copying_quantity(self):
        task = self.received_task()
        plan = self.legacy_plan(self.preview(task))
        fact = WarehouseInventoryFact.objects.get()
        WarehouseSyncBinding.objects.create(ledger=self.ledger, company_id='17', warehouse_ids=['1'], scope_signature='old', created_by_user_id='test')
        WarehouseObjectBinding.objects.create(ledger=self.ledger, company_id='17', kind='material', external_id='1',
            target_id=self.item.pk, unit='件', created_by_user_id='test')
        fact.delete()
        module = import_module('procurement_management_api.migrations.0036_link_shared_inventory_plans')
        module.link_plans(apps, SimpleNamespace(connection=connection))
        plan.refresh_from_db()
        self.assertIsNotNone(plan.warehouse_fact_id)
        self.assertIsNotNone(plan.inventory_snapshot_id)
        fact = plan.warehouse_fact
        self.assertFalse(fact.is_current)
        self.assertEqual(fact.qualified_on_hand, 0)
        self.remote.advance()
        self.remote.set_stock(self.item, '10')
        self.refreshed_summary('inventory/warehouse-summary')
        self.assertEqual(WarehouseInventoryFact.objects.get().qualified_on_hand, 10)
