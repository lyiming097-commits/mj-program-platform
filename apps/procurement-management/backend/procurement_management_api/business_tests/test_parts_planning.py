from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.utils import timezone

from django.test import TransactionTestCase
from .base import ProcurementMixin
from .parts_warehouse import PartsWarehouse
from ..bom.models import MaterialDisposition
from ..bom.product_archive_client import ProductArchiveSnapshot
from ..catalogs.models import Item, SupplierLedgerProfile
from ..inventory.models import InventorySnapshot, InventoryReservation, WarehouseInventoryFact
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..purchases.prepurchase_models import PrePurchase
from ..shared.errors import DomainError
from ..tasks.models import TaskPreparationRegistration
from ..supplier_relations.supply_models import SupplierSupply


class PartsPlanningFixtures:
    def setUp(self):
        super().setUp()
        self.own = Item.objects.create(series=self.item.series, code='OWN', name='自有产品', unit='件',
                                       kind='finished', default_supply='make', created_by_user_id='test')
        self.tree = [{'id': 9001, 'materialId': 101, 'materialCode': self.item.code,
                      'materialName': self.item.name, 'materialSpec': '', 'unit': self.item.unit,
                      'materialCategory': '原材料', 'supplyType': '外购', 'quantity': '1',
                      'extendedQuantity': '1', 'children': []}]
        self.patch('procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_boms',
                   side_effect=lambda **kwargs: ProductArchiveSnapshot({'items': [{'product': {
                       'id': 1001, 'kingdeeCode': self.own.code, 'name': self.own.name, 'unit': '件'},
                       'bom': {'revision': 'parts-v1', 'nodeCount': len(self.tree), 'treeRows': self.tree}}]}, 'fresh'))
        self.patch('procurement_management_api.bom.product_archive_client.ProductArchiveClient.get_materials',
                   side_effect=lambda params: ProductArchiveSnapshot({'ok': True, 'items': [{
                       'id': 101, 'updatedAt': timezone.now().isoformat(), 'materialCode': self.item.code,
                       'materialName': self.item.name, 'materialSpec': '', 'unit': '件', 'materialCategory': '原材料',
                       'supplyType': '外购', 'deleted': False}], 'nextCursor': None,
                       'syncUntil': timezone.now().isoformat()}, 'fresh'))
        self.remote = PartsWarehouse(self.ledger, lambda: [self.item])
        self.reservation_warehouse.stock = self.remote
        self.warehouse_mock = self.patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page',
                                         side_effect=self.remote.page)
        SupplierSupply.objects.create(supplier=self.profile.supplier, item=self.item, kind='purchase',
                                      source='manual', created_by_user_id='test')

    def patch(self, path, **kwargs):
        mocker = patch(path, **kwargs)
        self.addCleanup(mocker.stop)
        return mocker.start()

    def demand_payload(self, **kwargs):
        return super().demand_payload(**{'lines': [{'itemId': str(self.own.pk), 'itemName': self.own.name,
                                                    'unit': '件', 'quantity': '10', 'supply': 'make'}], **kwargs})

    def preview(self, task, *, status=201, user='buyer'):
        result = self.api('post', 'bom-runs', {'taskProductId': task['products'][0]['id'],
            'expectedVersion': task['version'], 'liveInventory': True, 'planningQuantity': '10'}, user=user, status=status)
        return result.get('item', result)

    def payload(self, task, run, *, extra='0', supplier=True):
        profile = SupplierLedgerProfile.objects.filter(supplier=self.profile.supplier).first()
        return {'operationId': str(uuid4()), 'expectedVersion': task['version'],
                'productId': task['products'][0]['id'], 'action': 'parts', 'prePurchase': True, 'quantity': '10',
                'registeredDate': self.due, 'handlerUserId': 'buyer', 'runId': run['id'],
                'runVersion': run['version'], 'inventorySignature': run['inventory']['signature'],
                'items': [{'runLineId': row['id'], 'action': 'purchase',
                           'quantity': str(row['quantity']), 'extraStockQuantity': extra,
                           'supplierProfileId': str(profile.pk) if supplier else None,
                           'requiredDate': self.due, 'unitPrice': '3.5'} for row in run['lines']]}

    def save(self, task, run, *, status=200, data=None, **kwargs):
        return self.api('post', f"tasks/{task['id']}/flow/preparation", data or self.payload(task, run, **kwargs),
                        user='buyer', status=status)

    def received_in_ledger(self, ledger):
        SupplierLedgerProfile.objects.get_or_create(supplier=self.profile.supplier, defaults={'ledger': ledger, 'created_by_user_id': 'test'})
        original = self.ledger
        try:
            self.ledger = ledger
            return self.received_task()
        finally:
            self.ledger = original


class PartsPlanningTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def test_live_stock_replaces_old_facts_and_deducts_warehouse_locks(self):
        task = self.received_task()
        InventorySnapshot.objects.create(ledger=self.ledger, item=self.item, source_app='legacy',
            warehouse_external_id='untrusted', warehouse_name='旧快照', source_revision=1,
            qualified_on_hand='999', as_of=timezone.now(), created_by_user_id='test')
        self.remote.set_stock(self.item, '8', reserved='2')
        run = self.preview(task)
        self.assertEqual(Decimal(run['inventory']['rows'][0]['freeQuantity']), Decimal(6))
        self.save(task, run, extra='2')
        row = PrePurchase.objects.get()
        self.assertEqual((row.task_quantity, row.extra_quantity), (Decimal(4), Decimal(2)))
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertEqual(InventoryReservation.objects.get(status='planned').quantity, Decimal(6))
        self.assertGreaterEqual(len([x for x in self.remote.calls if x[0] == 'inventory-summary']), 2)

    def test_full_coverage_creates_only_inventory_plan_and_idempotent_replay_works_offline(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '12')
        run = self.preview(task)
        data = self.payload(task, run, supplier=False)
        first = self.save(task, run, data=data)
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertEqual(InventoryReservation.objects.get().quantity, Decimal(10))
        self.warehouse_mock.side_effect = DomainError('离线', code='WAREHOUSE_UNAVAILABLE', status=503)
        self.assertEqual(self.save(task, run, data=data), first)
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)

    def test_zero_stock_and_extra_stock_remain_purchase_requirements(self):
        task = self.received_task()
        self.save(task, self.preview(task), extra='2')
        self.assertEqual((PrePurchase.objects.get().task_quantity+PrePurchase.objects.get().extra_quantity), Decimal(12))
        self.assertFalse(InventoryReservation.objects.exists())

    def test_full_coverage_with_extra_still_purchases_extra(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '20')
        self.save(task, self.preview(task), extra='2')
        self.assertEqual((PrePurchase.objects.get().task_quantity+PrePurchase.objects.get().extra_quantity), Decimal(2))
        self.assertEqual(InventoryReservation.objects.get().quantity, Decimal(10))

    def test_multiple_warehouses_keep_six_decimal_facts_without_rounding_stock_up(self):
        task = self.received_task()
        self.remote.warehouses = ['1', '2']
        self.remote.warehouse_companies['2'] = '17'
        self.remote.set_stock(self.item, '2.000099', warehouse='1')
        self.remote.set_stock(self.item, '3.000099', warehouse='2')
        run = self.preview(task)
        self.assertEqual(Decimal(run['inventory']['rows'][0]['warehouseAvailableQuantity']), Decimal('5.000198'))
        self.save(task, run)
        self.assertEqual((PrePurchase.objects.get().task_quantity+PrePurchase.objects.get().extra_quantity), Decimal('4.999802'))
        self.assertEqual(sorted(InventoryReservation.objects.values_list('quantity', flat=True)), [Decimal('2.000099'), Decimal('3.000099')])

    def test_repeated_bom_material_shares_one_stock_budget(self):
        self.tree.append({**self.tree[0], 'id': 9002})
        task = self.received_task()
        self.remote.set_stock(self.item, '15')
        self.save(task, self.preview(task))
        self.assertEqual(sum(InventoryReservation.objects.values_list('quantity', flat=True)), Decimal(15))
        self.assertEqual((PrePurchase.objects.get().task_quantity+PrePurchase.objects.get().extra_quantity), Decimal(5))

    def test_other_tasks_plans_reduce_free_stock_and_current_plan_is_replaceable(self):
        self.remote.set_stock(self.item, '8')
        first = self.received_task()
        self.save(first, self.preview(first))
        second = self.received_task()
        run = self.preview(second)
        self.assertEqual(Decimal(run['inventory']['rows'][0]['freeQuantity']), Decimal(0))
        self.save(second, run)
        self.assertEqual(sorted(PrePurchase.objects.values_list('task_quantity', flat=True)), [Decimal(2), Decimal(10)])
        first = self.task(first['id'])
        run = self.preview(first)
        self.assertEqual(Decimal(run['inventory']['rows'][0]['ownPlannedQuantity']), Decimal(8))
        self.save(first, run)
        self.assertEqual(InventoryReservation.objects.filter(status='planned').count(), 1)
        self.assertEqual(PrePurchase.objects.count(), 2)
        self.assertEqual(sum(InventoryReservation.objects.filter(status='planned').values_list('quantity', flat=True)), Decimal(8))

    def test_stock_changed_before_submit_rejects_and_rolls_back_then_refresh_allows_save(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '6')
        run = self.preview(task)
        self.remote.advance()
        self.remote.set_stock(self.item, '4')
        result = self.save(task, run, status=409)
        self.assertEqual(result['code'], 'WAREHOUSE_STOCK_CHANGED')
        self.assertFalse(TaskPreparationRegistration.objects.exists())
        self.assertFalse(MaterialDisposition.objects.exists())
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertEqual(WarehouseInventoryFact.objects.get(is_current=True).available_quantity, Decimal(4))
        self.save(task, self.preview(task))
        self.assertEqual((PrePurchase.objects.get().task_quantity+PrePurchase.objects.get().extra_quantity), Decimal(6))

    def test_another_local_plan_invalidates_open_form_even_without_remote_revision_change(self):
        self.remote.set_stock(self.item, '8')
        first, second = self.received_task(), self.received_task()
        first_run, second_run = self.preview(first), self.preview(second)
        self.save(second, second_run)
        self.assertEqual(self.save(first, first_run, status=409)['code'], 'WAREHOUSE_STOCK_CHANGED')
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)

    def test_failed_read_missing_binding_and_missing_inventory_never_fall_back_to_zero(self):
        task = self.received_task()
        self.warehouse_mock.side_effect = DomainError('离线', code='WAREHOUSE_UNAVAILABLE', status=503)
        self.assertEqual(self.preview(task, status=503)['code'], 'WAREHOUSE_UNAVAILABLE')
        self.remote.items = lambda: []
        self.warehouse_mock.side_effect = self.remote.page
        self.assertEqual(self.preview(task, status=409)['code'], 'WAREHOUSE_MATERIAL_UNBOUND')
        self.remote.items = lambda: [self.item]
        def missing(resource, *args, **kwargs):
            response = self.remote.page(resource, *args, **kwargs)
            if resource == 'inventory-summary':
                response['items'] = []
            return response
        self.warehouse_mock.side_effect = missing
        self.assertEqual(self.preview(task, status=409)['code'], 'WAREHOUSE_INVENTORY_INCOMPLETE')
        self.assertFalse(InventorySnapshot.objects.exists())

    def test_inconsistent_page_scope_and_invalid_position_are_rejected(self):
        task = self.received_task()
        def changed(resource, *args, **kwargs):
            response = self.remote.page(resource, *args, **kwargs)
            if resource == 'inventory-summary':
                if args[1] is None:
                    response['nextCursor'] = 'second-page'
                else:
                    response['scopeSignature'] = 'changed'
            return response
        self.warehouse_mock.side_effect = changed
        self.assertEqual(self.preview(task, status=409)['code'], 'WAREHOUSE_STOCK_CHANGED')
        def foreign(resource, *args, **kwargs):
            response = self.remote.page(resource, *args, **kwargs)
            if resource == 'inventory-summary':
                response['items'][0]['positions'][0]['warehouseId'] = 'invalid'
            return response
        self.warehouse_mock.side_effect = foreign
        self.preview(task, status=502)
        self.assertFalse(InventorySnapshot.objects.exists())

    def test_duplicate_pages_and_conflicting_stable_material_identity_are_blocked(self):
        task = self.received_task()
        def duplicate(resource, *args, **kwargs):
            response = self.remote.page(resource, *args, **kwargs)
            if resource == 'inventory-summary':
                response['items'] *= 2
            return response
        self.warehouse_mock.side_effect = duplicate
        self.assertEqual(self.preview(task, status=502)['code'], 'WAREHOUSE_INVALID_RESPONSE')
        def conflict(resource, *args, **kwargs):
            response = self.remote.page(resource, *args, **kwargs)
            if resource == 'inventory-summary':
                response['items'][0]['unit'] = '箱'
            return response
        self.warehouse_mock.side_effect = conflict
        self.assertEqual(self.preview(task, status=409)['code'], 'WAREHOUSE_MATERIAL_UNIT_CONFLICT')

    def test_write_authorization_and_quantity_tampering_are_validated(self):
        task = self.received_task()
        self.preview(task, user='outsider', status=404)
        self.warehouse_mock.assert_not_called()
        run = self.preview(task)
        data = self.payload(task, run)
        data['items'][0]['quantity'] = '1'
        self.assertEqual(self.save(task, run, data=data, status=409)['code'], 'BOM_SOURCE_CHANGED')
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_old_client_without_inventory_signature_must_refresh(self):
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run)
        del data['inventorySignature']
        self.assertEqual(self.save(task, run, data=data, status=409)['code'], 'LIVE_INVENTORY_REQUIRED')

    def test_more_stock_cancels_old_purchase_draft_and_replaces_only_local_plan(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '4')
        self.save(task, self.preview(task))
        self.remote.advance()
        self.remote.set_stock(self.item, '12')
        task = self.task(task['id'])
        self.save(task, self.preview(task), supplier=False)
        self.assertEqual(PrePurchase.objects.get().status, 'cancelled')
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertEqual(InventoryReservation.objects.get(status='planned').quantity, Decimal(10))

    def test_submit_read_failure_preserves_old_plan_and_purchase(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '4')
        self.save(task, self.preview(task))
        task = self.task(task['id'])
        run = self.preview(task)
        self.warehouse_mock.side_effect = DomainError('离线', code='WAREHOUSE_UNAVAILABLE', status=503)
        self.assertEqual(self.save(task, run, status=503)['code'], 'WAREHOUSE_UNAVAILABLE')
        self.assertEqual(InventoryReservation.objects.get(status='planned').quantity, Decimal(4))
        self.assertEqual((PrePurchase.objects.get().task_quantity+PrePurchase.objects.get().extra_quantity), Decimal(6))
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)

    def test_new_inventory_revision_reuses_draft_and_preserves_six_decimal_change(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '4.000001')
        self.save(task, self.preview(task))
        original = PrePurchase.objects.get().pk
        self.remote.advance()
        self.remote.set_stock(self.item, '4.000002')
        task = self.task(task['id'])
        run = self.preview(task)
        self.save(task, run)
        self.assertEqual(PrePurchase.objects.get().pk, original)
        row = PrePurchase.objects.get()
        self.assertEqual(row.task_quantity, Decimal('5.999998'))
        self.assertEqual(str(row.disposition.bom_run_line_id), run['lines'][0]['id'])
        self.assertEqual(InventoryReservation.objects.get(status='planned').quantity, Decimal('4.000002'))

    def test_executed_purchase_rejects_recalculation_and_rolls_back_plan_changes(self):
        task = self.received_task()
        self.remote.set_stock(self.item, '4')
        self.save(task, self.preview(task))
        row = PrePurchase.objects.get()
        payload = {'ledgerId': str(self.ledger.pk), 'operationId': str(uuid4()), 'supplierProfileId': str(self.profile.pk),
            'buyerUserId': 'buyer', 'items': [{'prePurchaseId': str(row.pk), 'expectedVersion': row.row_version, 'quantity': '6', 'unitPrice': '3.5', 'requiredDate': self.due}]}
        payload['previewSignature'] = self.api('post', 'purchases/making/preview', payload, user='buyer')['item']['signature']
        self.api('post', 'purchases/making/confirm', payload, user='buyer')
        self.remote.advance()
        self.remote.set_stock(self.item, '12')
        task = self.task(task['id'])
        run = self.preview(task)
        self.assertEqual(self.save(task, run, status=409)['code'], 'PRE_PURCHASE_ORDERED')
        self.assertEqual(InventoryReservation.objects.get(status='planned').quantity, Decimal(4))
        self.assertEqual((PrePurchase.objects.get().task_quantity+PrePurchase.objects.get().extra_quantity), Decimal(6))
        self.assertEqual(TaskPreparationRegistration.objects.count(), 1)
