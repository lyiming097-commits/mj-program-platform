"""Write boundaries, compatibility and atomic invalidation of contract versions."""
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from django.db import DatabaseError, close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase
from .base import ProcurementMixin
from .test_parts_planning import PartsPlanningFixtures
from .test_prepurchase import PrePurchaseTests
from ..purchases.models import PurchaseOrder
from ..catalogs.models import Supplier, SupplierLedgerProfile, Item
from ..supplier_relations.supply_models import SupplierSupply
from ..audit.models import BusinessAction
from ..purchases.document_services import purchase_data
from ..shared.serializers import wire


class PurchaseDocumentTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    register = PrePurchaseTests.register
    making = PrePurchaseTests.making
    confirm = PrePurchaseTests.confirm

    def made(self):
        _, source, _ = self.register()
        self.confirm(self.making([source]))
        return PurchaseOrder.objects.get()

    def order_input(self, order):
        return {'expectedVersion': order.row_version, 'supplierProfileId': str(order.supplier_profile_id),
                'buyerUserId': order.buyer_user_id, 'note': order.note,
                'lines': [{'id': str(row.pk), 'unitPrice': str(row.unit_price),
                           'requestedDueDate': row.required_date.isoformat(), 'note': row.note} for row in order.lines.all()]}

    def test_order_document_never_contains_contract_fields(self):
        order = self.made()
        doc = self.api('get', f'purchases/{order.pk}/document', user='buyer')['item']
        for key in ('contractNumber', 'approverUserId', 'header', 'contracts', 'reviews', 'generatedContractId'):
            self.assertNotIn(key, doc)
        self.assertEqual(doc['number'], order.number)
        self.assertEqual(len(doc['lines']), 1)

    def test_order_edit_retains_sources_and_contract_terms_and_invalidates_version(self):
        order = self.made()
        generated = self.generated({'id': str(order.pk), 'version': str(order.row_version)})
        order.refresh_from_db()
        before = {'allocations': list(order.allocations.values()), 'header': deepcopy(order.header),
                  'approver': order.approver_user_id, 'number': order.contract_number}
        data = self.order_input(order)
        data['lines'][0]['unitPrice'] = '4.250000'
        data['note'] = '采购单备注'
        result = self.api('put', f'purchases/{order.pk}/document', data, user='buyer')['item']
        order.refresh_from_db()
        self.assertEqual(result['lines'][0]['unitPrice'], '4.250000')
        self.assertEqual(order.header, before['header'])
        self.assertEqual(order.approver_user_id, before['approver'])
        self.assertEqual(order.contract_number, before['number'])
        self.assertEqual(list(order.allocations.values()), before['allocations'])
        self.assertIsNone(order.generated_contract_id)
        self.assertTrue(order.contract_versions.filter(pk=generated['generatedContractId']).exists())
        self.api('put', f'purchases/{order.pk}/document', data, user='buyer', status=409)

    def test_contract_save_cannot_write_purchase_fields_or_touch_lines(self):
        order = self.made()
        before = wire(purchase_data(order))
        line_versions = list(order.lines.values('id', 'row_version', 'updated_at'))
        self.api('put', f'purchases/{order.pk}/contract-draft', {
            'expectedVersion': order.row_version, 'approverUserId': 'manager',
            'header': {'signedDate': self.due, 'settlementTerms': '分期付款'}}, user='buyer')
        order.refresh_from_db()
        after = wire(purchase_data(order))
        for key in ('supplierProfileId', 'buyerUserId', 'requiredDate', 'note', 'lines'):
            self.assertEqual(before[key], after[key])
        self.assertEqual(line_versions, list(order.lines.values('id', 'row_version', 'updated_at')))
        self.assertEqual(order.header['settlementTerms'], '分期付款')
        for key, value in [('supplierProfileId', str(self.profile.pk)), ('lines', []), ('note', '采购备注')]:
            self.api('put', f'purchases/{order.pk}/contract-draft', {
                'expectedVersion': order.row_version, 'approverUserId': 'manager', 'header': {}, key: value}, user='buyer', status=400)

    def test_order_cannot_write_contract_or_quantities_and_errors_are_atomic(self):
        order = self.made()
        data = self.order_input(order)
        for extra in ({'header': {'settlementTerms': '更改'}}, {'approverUserId': 'manager'},
                      {'lines': [{**data['lines'][0], 'quantity': '1'}]}, {'lines': [data['lines'][0], data['lines'][0]]}):
            self.api('put', f'purchases/{order.pk}/document', {**data, **extra}, user='buyer', status=409 if len(extra.get('lines', [])) == 2 else 400)
        order.refresh_from_db()
        self.assertEqual(order.row_version, data['expectedVersion'])

    def test_legacy_client_cannot_modify_purchase_facts_through_contract(self):
        order = self.made()
        data = wire(purchase_data(order))
        # HeaderInput accepts user fields; snapshots are server-owned.
        data['header'] = {'settlementTerms': '旧客户端合同条款'}
        self.api('put', f'purchases/{order.pk}', data, user='buyer')
        order.refresh_from_db()
        data['expectedVersion'] = order.row_version
        data['lines'][0]['unitPrice'] = '99'
        result = self.api('put', f'purchases/{order.pk}', data, user='buyer', status=409)
        self.assertEqual(result['code'], 'PURCHASE_DOCUMENT_READONLY')
        order.refresh_from_db()
        self.assertEqual(str(order.lines.get().unit_price), '3.500000')

    def test_auth_status_and_inactive_ledger_protect_both_editors(self):
        order = self.made()
        for endpoint, data in [('document', self.order_input(order)), ('contract-draft', {
            'expectedVersion': order.row_version, 'approverUserId': 'manager', 'header': {}})]:
            self.api('put', f'purchases/{order.pk}/{endpoint}', data, user='outsider', status=403)
            order.status = 'pending'; order.save(update_fields=['status'])
            self.api('put', f'purchases/{order.pk}/{endpoint}', data, user='buyer', status=400)
            order.status = 'draft'; order.save(update_fields=['status'])
            order.ledger.enabled = False; order.ledger.save(update_fields=['enabled'])
            self.api('put', f'purchases/{order.pk}/{endpoint}', data, user='buyer', status=409)
            order.ledger.enabled = True; order.ledger.save(update_fields=['enabled'])

    def assert_supply_rejected(self, order, data):
        before = {'order': PurchaseOrder.objects.values().get(pk=order.pk),
                  'lines': list(order.lines.values()), 'allocations': list(order.allocations.values()),
                  'contracts': list(order.contract_versions.values()), 'reviews': list(order.reviews.values()),
                  'audit': BusinessAction.objects.count()}
        result = self.api('put', f'purchases/{order.pk}/document', data, user='buyer', status=409)
        self.assertEqual(result['code'], 'SUPPLIER_ITEM_UNAVAILABLE')
        order.refresh_from_db()
        self.assertEqual(before, {'order': PurchaseOrder.objects.values().get(pk=order.pk),
                  'lines': list(order.lines.values()), 'allocations': list(order.allocations.values()),
                  'contracts': list(order.contract_versions.values()), 'reviews': list(order.reviews.values()),
                  'audit': BusinessAction.objects.count()})
        return result

    def test_unchanged_supplier_rechecked_without_invalidating_existing_contract(self):
        order = self.made()
        self.generated({'id': str(order.pk), 'version': str(order.row_version)})
        order.refresh_from_db()
        relation = SupplierSupply.objects.get(supplier=self.profile.supplier, item=self.item)
        data = self.order_input(order)
        data['lines'][0]['unitPrice'] = '99'
        data['note'] = '不能落库'
        for change in ({'enabled': False}, {'source_unit': '箱'}, {'kind': 'outsource'}):
            with self.subTest(change=change):
                SupplierSupply.objects.filter(pk=relation.pk).update(**change)
                result = self.assert_supply_rejected(order, data)
                self.assertEqual(result['detail']['items'][0]['lineId'], data['lines'][0]['id'])
                SupplierSupply.objects.filter(pk=relation.pk).update(enabled=True, source_unit='', kind='purchase')
        relation.delete()
        self.assert_supply_rejected(order, data)

    def test_changed_supplier_must_cover_every_line_including_unallocated_direct_lines(self):
        from ..purchases.models import PurchaseOrderLine
        # Direct documents are created independently, without weakening the
        # database constraints protecting pre-purchase source allocations.
        order = PurchaseOrder.objects.get(pk=self.purchase()['id'])
        extra = Item.objects.create(code='EDIT-EXTRA', name='额外采购物料', unit='件',
                    kind='material', default_supply='buy', created_by_user_id='buyer')
        line = PurchaseOrderLine.objects.create(order=order, ledger=order.ledger, line_no=2, item=extra,
                    item_code=extra.code, item_name=extra.name, unit=extra.unit, quantity='2',
                    unit_price='3', line_amount='6', required_date=order.required_date, created_by_user_id='buyer')
        supplier = Supplier.objects.create(code='EDIT-OTHER', name='另一供货商', created_by_user_id='buyer')
        profile = SupplierLedgerProfile.objects.create(ledger=order.ledger, supplier=supplier, created_by_user_id='buyer')
        SupplierSupply.objects.create(supplier=supplier, item=self.item, kind='purchase', created_by_user_id='buyer')
        data = self.order_input(order)
        data['supplierProfileId'] = str(profile.pk)
        result = self.assert_supply_rejected(order, data)
        self.assertEqual([row['lineId'] for row in result['detail']['items']], [str(line.pk)])
        SupplierSupply.objects.create(supplier=supplier, item=extra, kind='purchase', created_by_user_id='buyer')
        self.api('put', f'purchases/{order.pk}/document', data, user='buyer')
        order.refresh_from_db()
        self.assertEqual(order.supplier_profile_id, profile.pk)
        self.assertEqual(order.lines.count(), 2)

    def test_inactive_unlinked_or_changed_unit_material_cannot_bypass_coverage(self):
        order = PurchaseOrder.objects.get(pk=self.purchase()['id'])
        data = self.order_input(order)
        Item.objects.filter(pk=self.item.pk).update(enabled=False)
        self.assert_supply_rejected(order, data)
        Item.objects.filter(pk=self.item.pk).update(enabled=True, unit='箱')
        self.assert_supply_rejected(order, data)
        Item.objects.filter(pk=self.item.pk).update(unit='件')
        order.lines.update(item=None)
        self.assert_supply_rejected(order, data)

    def test_resolve_rejects_uuid_with_mismatched_frozen_unit(self):
        result = self.api('post', 'supplier-relations/supplies/resolve', {
            'ledgerId': str(self.ledger.pk), 'kind': 'purchase',
            'items': [{'key': 'line', 'itemId': str(self.item.pk), 'unit': '箱'}]}, user='buyer')['item']
        self.assertEqual(result['items'][0]['candidates'], [])

    def test_supply_check_holds_item_and_relation_locks_until_order_save_commits(self):
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL required')
        from ..purchases.document_services import save_order_document
        from ..purchases.serializers import OrderDocumentUpdate
        from ..supplier_relations.supply_validation import require_supplied_items
        order = self.made()
        parser = OrderDocumentUpdate(data=self.order_input(order))
        parser.is_valid(raise_exception=True)
        ctx = self.ctx('buyer')
        checked, resume = Event(), Event()

        def hold(*args, **kwargs):
            require_supplied_items(*args, **kwargs)
            checked.set()
            if not resume.wait(timeout=15):
                raise RuntimeError('Timed out waiting for lock check')

        def save():
            close_old_connections()
            try:
                save_order_document(ctx, order.pk, parser.validated_data)
            finally:
                connections.close_all()

        with patch('procurement_management_api.supplier_relations.supply_validation.require_supplied_items', side_effect=hold):
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(save)
                try:
                    self.assertTrue(checked.wait(timeout=15))
                    for query in [Item.objects.filter(pk=self.item.pk),
                                  SupplierSupply.objects.filter(item=self.item, supplier=self.profile.supplier)]:
                        with self.assertRaises(DatabaseError):
                            with transaction.atomic():
                                list(query.select_for_update(nowait=True))
                finally:
                    resume.set()
                future.result(timeout=20)
        order.refresh_from_db()
        self.assertEqual(order.row_version, parser.validated_data['expectedVersion'] + 1)
