import csv
import io
import json
from decimal import Decimal

from django.test import TransactionTestCase

from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from . import test_prepurchase as existing
from ..catalogs.models import Supplier, SupplierLedgerProfile
from ..purchases.models import PurchaseOrder
from ..supplier_relations.supply_models import SupplierSupply


class DocumentFilterTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    register = existing.PrePurchaseTests.register
    making = existing.PrePurchaseTests.making
    confirm = existing.PrePurchaseTests.confirm

    def listing(self, filters, *, made=False, **params):
        return self.api('get', 'purchases/made' if made else 'purchases/pre-purchases',
                        {'filters': json.dumps(filters), **params}, user='buyer')

    def test_pending_columns_ranges_pagination_and_full_export(self):
        task, row, _ = self.register(extra='2')
        _, other, _ = self.register()
        row.item_snapshot = {**row.item_snapshot, 'model': '精密规格', 'unit': '件'}
        row.save(update_fields=['item_snapshot'])
        for filters in [
            {'ledgerName': self.ledger.name, 'orderNumber': task['number'], 'productName': self.own.name},
            {'material': self.item.code, 'model': '精密', 'unit': '件'},
            {'registeredQuantity': {'min': '12', 'max': '12'}, 'remainingQuantity': {'min': '12'}},
            {'orderedQuantity': {'min': '0', 'max': '0'}, 'handlerUserId': 'buyer',
             'requiredDate': {'from': self.due, 'to': self.due}, 'model': '精密'},
        ]:
            with self.subTest(filters=filters):
                data = self.listing(filters, pageSize=1)
                self.assertIn(str(row.pk), [item['id'] for item in data['items']])
        self.assertEqual(self.listing({'registeredQuantity': {'max': '10'}})['items'][0]['id'], str(other.pk))
        self.assertEqual(self.listing({'material': '不存在'})['total'], 0)
        self.assertEqual(self.listing({'handlerUserId': 'manager'})['total'], 0)
        self.assertEqual(self.listing({'material': self.item.code}, pageSize=1, page=2)['total'], 2)
        response = self.export({'material': self.item.code})
        self.assertEqual(len(response), 3, '导出应包含两个分页的匹配记录')
        self.assertEqual(len(self.export({'model': '精密'})), 2)

    def export(self, filters, *, made=False):
        from django.urls import resolve
        from .base import PREFIX
        path = PREFIX + ('purchases/made/export' if made else 'purchases/pre-purchases/export')
        request = self.factory.get(path, {'filters': json.dumps(filters)})
        request.auth_user_id = request.auth_actor_user_id = 'buyer'
        request.auth_user_name = 'buyer'
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        match = resolve(path)
        response = match.func(request, **match.kwargs)
        self.assertEqual(response.status_code, 200)
        body = b''.join(response.streaming_content).decode('utf-8-sig')
        return list(csv.reader(io.StringIO(body)))

    def test_supplier_filter_uses_live_candidates_without_duplicate_rows(self):
        _, row, _ = self.register()
        supplier = Supplier.objects.create(code='filter-supplier', name='筛选供应商', created_by_user_id='test')
        profile = SupplierLedgerProfile.objects.create(ledger=self.other, supplier=supplier,
            cooperation_status_key='supplier-status-1', created_by_user_id='test')
        supply = SupplierSupply.objects.create(supplier=supplier, item=self.item, kind='purchase', created_by_user_id='test')
        self.assertEqual(self.listing({'supplier': '供应商'})['total'], 1)
        self.assertEqual(self.listing({'supplier': '筛选供应商'})['items'][0]['id'], str(row.pk))
        profile.cooperation_status_key = 'supplier-status-2'
        profile.save(update_fields=['cooperation_status_key'])
        self.assertEqual(self.listing({'supplier': '筛选供应商'})['total'], 0)
        profile.cooperation_status_key = 'supplier-status-1'
        profile.save(update_fields=['cooperation_status_key'])
        supply.enabled = False
        supply.save(update_fields=['enabled'])
        self.assertEqual(self.listing({'supplier': '筛选供应商'})['total'], 0)
        supply.enabled = True
        supply.save(update_fields=['enabled'])
        row.item_snapshot = {**row.item_snapshot, 'unit': '不匹配单位'}
        row.save(update_fields=['item_snapshot'])
        self.assertEqual(self.listing({'supplier': '筛选供应商'})['total'], 0)

    def test_made_aggregate_filters_do_not_multiply_totals_and_export_match(self):
        task, row, _ = self.register()
        self.confirm(self.making([row], ['2']))
        row.refresh_from_db()
        self.confirm(self.making([row], ['3']))
        orders = list(PurchaseOrder.objects.order_by('created_at'))
        orders[0].contract_number = 'FILTER-合同'
        orders[0].save(update_fields=['contract_number'])
        match = {'supplierName': self.profile.supplier.name, 'ledgerName': self.ledger.name,
                 'status': 'draft', 'totalQuantity': {'min': '2', 'max': '2'},
                 'totalAmount': {'min': '7', 'max': '7'}, 'contractNumber': 'FILTER'}
        data = self.listing(match, made=True, taskId=task['id'])
        self.assertEqual(data['total'], 1)
        self.assertEqual(Decimal(data['items'][0]['totalAmount']), Decimal('7'))
        self.assertEqual(self.listing({'number': orders[1].number}, made=True)['total'], 1)
        self.assertEqual(self.listing({'totalQuantity': {'min': '2.000001'}}, made=True)['total'], 1)
        self.assertEqual(len(self.export(match, made=True)), 2)
        self.assertEqual(self.listing({'totalAmount': {'max': '0'}}, made=True)['total'], 0)

    def test_invalid_filters_and_no_role_are_rejected(self):
        for made, filters in [(False, {'badColumn': 'x'}), (True, {'status': 'unknown'}),
            (False, {'registeredQuantity': {'min': 'NaN'}}), (False, {'remainingQuantity': {'min': '2', 'max': '1'}}),
            (False, {'requiredDate': {'from': '2026-02-30'}}), (False, {'requiredDate': {'from': '2026-02-02', 'to': '2026-02-01'}}),
            (False, {'unit': ['件']}), (True, {'totalAmount': {'max': '1e999'}}),
            (True, {'totalQuantity': {'extra': '1'}})]:
            with self.subTest(filters=filters):
                self.api('get', 'purchases/made' if made else 'purchases/pre-purchases',
                    {'filters': json.dumps(filters)}, user='buyer', status=400)
        self.api('get', 'purchases/pre-purchases', {'filters': '{broken'}, user='buyer', status=400)
        self.api('get', 'purchases/pre-purchases', {'filters': '{}'}, user='outsider', status=403)
        for path in ['access/me', 'bootstrap']:
            data = self.api('get', path, user='buyer')
            self.assertTrue((data['access'] if path == 'bootstrap' else data)['features']['prePurchaseDocumentFilters'])

    def test_candidate_ledgers_exact_units_scope_and_export(self):
        _, row, _ = self.register()
        original_ledger=self.ledger
        self.ledger=self.other
        try:
            _, second, _ = self.register()
        finally:
            self.ledger=original_ledger
        row.item_snapshot = {**row.item_snapshot, 'unit':'米'}
        row.save(update_fields=['item_snapshot'])
        second.item_snapshot = {**second.item_snapshot, 'unit':'毫米'}
        second.save(update_fields=['item_snapshot'])
        self.other.name = self.ledger.name
        self.other.save(update_fields=['name'])
        path='purchases/pre-purchases/filter-options'
        data=self.api('get',path,{'field':'ledgerId','filters':json.dumps({'ledgerId':str(self.ledger.pk)})},user='buyer')
        self.assertEqual({x['value'] for x in data['items']},{str(self.ledger.pk),str(self.other.pk)})
        self.assertEqual(len({x['label'] for x in data['items']}),1)
        units=self.api('get',path,{'field':'unitExact','filters':json.dumps({'unitExact':'不存在'})},user='buyer')
        self.assertEqual({x['value'] for x in units['items']},{'米','毫米'})
        self.assertEqual(self.listing({'unitExact':'米'})['total'],1)
        self.assertEqual(self.listing({'unit':'米'})['total'],2,'旧文字条件仍为包含匹配')
        self.assertEqual(len(self.export({'unitExact':'米'})),2)
        self.assertEqual(self.listing({'ledgerId':str(self.other.pk)})['items'][0]['id'],str(second.pk))
        scoped=self.api('get',path,{'field':'unitExact','ledgerId':str(self.ledger.pk)},user='buyer')
        self.assertEqual([x['value'] for x in scoped['items']],['米'])
        self.assertEqual(self.api('get',path,{'field':'ledgerId','kind':'outsource'},user='buyer')['total'],0)
        self.api('get',path,{'field':'ledgerId'},user='outsider',status=403)
        self.api('get',path,{'field':'unknown'},user='buyer',status=400)
        self.api('get',path,{'field':'unitExact','filters':json.dumps({'ledgerId':'invalid'})},user='buyer',status=400)
        self.warehouse_mock.reset_mock()
        self.api('get',path,{'field':'ledgerId'},user='buyer')
        self.warehouse_mock.assert_not_called()

    def test_made_ledger_candidates_keep_aggregate_filters_and_self_exclusion(self):
        _, row, _ = self.register()
        self.confirm(self.making([row],['2']))
        data=self.api('get','purchases/made/filter-options',{'field':'ledgerId',
            'filters':json.dumps({'ledgerId':str(self.other.pk),'totalAmount':{'min':'7'}})},user='buyer')
        self.assertEqual(data['items'],[{'value':str(self.ledger.pk),'label':self.ledger.name,'description':self.ledger.code}])
        self.assertEqual(self.listing({'ledgerId':str(self.ledger.pk)},made=True)['total'],1)
        self.assertEqual(len(self.export({'ledgerId':str(self.ledger.pk)},made=True)),2)
