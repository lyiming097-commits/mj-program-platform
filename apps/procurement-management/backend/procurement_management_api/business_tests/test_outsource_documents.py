"""Outsource order/contract boundaries, with the real registration and allocation chain."""
from django.test import TransactionTestCase
from uuid import uuid4
from .base import ProcurementMixin
from .test_outsourcing_supply import OutsourcingFixtures
from .test_preoutsource import PreOutsourceTests
from .test_purchase_documents import PurchaseDocumentTests
from ..purchases.models import PurchaseOrder
from ..supplier_relations.supply_models import SupplierSupply


class OutsourceDocumentTests(OutsourcingFixtures, ProcurementMixin, TransactionTestCase):
    register = PreOutsourceTests.register
    relation = PreOutsourceTests.relation
    making = PreOutsourceTests.making
    confirm = PreOutsourceTests.confirm
    order_input = PurchaseDocumentTests.order_input
    assert_supply_rejected = PurchaseDocumentTests.assert_supply_rejected
    test_order_document_never_contains_contract_fields = PurchaseDocumentTests.test_order_document_never_contains_contract_fields
    test_order_edit_retains_sources_and_contract_terms_and_invalidates_version = PurchaseDocumentTests.test_order_edit_retains_sources_and_contract_terms_and_invalidates_version
    test_contract_save_cannot_write_purchase_fields_or_touch_lines = PurchaseDocumentTests.test_contract_save_cannot_write_purchase_fields_or_touch_lines
    test_order_cannot_write_contract_or_quantities_and_errors_are_atomic = PurchaseDocumentTests.test_order_cannot_write_contract_or_quantities_and_errors_are_atomic
    test_legacy_client_cannot_modify_purchase_facts_through_contract = PurchaseDocumentTests.test_legacy_client_cannot_modify_purchase_facts_through_contract
    test_auth_status_and_inactive_ledger_protect_both_editors = PurchaseDocumentTests.test_auth_status_and_inactive_ledger_protect_both_editors
    test_supply_check_holds_item_and_relation_locks_until_order_save_commits = PurchaseDocumentTests.test_supply_check_holds_item_and_relation_locks_until_order_save_commits

    def made(self):
        _, source, _ = self.register()
        self.relation()
        self.confirm(self.making(source))
        return PurchaseOrder.objects.get()

    def test_only_outsource_relationship_covers_edit_and_failure_is_atomic(self):
        order = self.made()
        self.generated({'id': str(order.pk), 'version': str(order.row_version)})
        order.refresh_from_db()
        relation = SupplierSupply.objects.get(item=self.item, kind='outsource')
        data = self.order_input(order)
        data['lines'][0]['unitPrice'] = '99'
        SupplierSupply.objects.filter(item=self.item, kind='purchase').delete()
        for values in ({'enabled': False}, {'kind': 'purchase'}, {'source_unit': '箱'}):
            SupplierSupply.objects.filter(pk=relation.pk).update(**values)
            self.assert_supply_rejected(order, data)
            SupplierSupply.objects.filter(pk=relation.pk).update(enabled=True, kind='outsource', source_unit='')

    def test_making_needs_no_approver_and_contract_can_choose_later(self):
        _, source, _ = self.register()
        self.relation()
        data = self.making(source)
        data.pop('previewSignature')
        data.pop('approverUserId')
        data['previewSignature'] = self.api('post', 'purchases/making/preview', data, user='buyer')['item']['signature']
        self.confirm(data)
        order = PurchaseOrder.objects.get()
        self.assertFalse(order.approver_user_id)
        self.assertFalse(order.contract_number)
        self.assertFalse(order.contract_versions.exists())
        self.api('put', f'purchases/{order.pk}/contract-draft', {
            'expectedVersion': order.row_version, 'approverUserId': 'manager',
            'header': {'settlementTerms': '加工完成后结算'}}, user='buyer')
        order.refresh_from_db()
        self.assertEqual(order.approver_user_id, 'manager')
        self.assertTrue(order.number.startswith('WW-'))

    def test_proxy_and_frozen_statuses_preserve_separate_write_boundaries(self):
        order = self.made()
        data = self.order_input(order)
        self.api('put', f'purchases/{order.pk}/document', data, user='buyer', actor='manager')
        order.refresh_from_db()
        data = self.order_input(order)
        self.api('put', f'purchases/{order.pk}/document', data, user='outsider', actor='manager', status=403)
        for state in ('pending', 'approved', 'ordered'):
            order.status = state
            order.save(update_fields=['status'])
            self.api('put', f'purchases/{order.pk}/document', data, user='buyer', status=400)
            self.api('put', f'purchases/{order.pk}/contract-draft', {
                'expectedVersion': order.row_version, 'approverUserId': 'manager', 'header': {}}, user='buyer', status=400)
        order.status = 'draft'
        order.save(update_fields=['status'])
        self.api('post', f'purchases/{order.pk}/cancel-made', {
            'operationId': str(uuid4()), 'expectedVersion': order.row_version, 'note': '校验撤销后禁止编辑'}, user='buyer')
        order.refresh_from_db()
        data = self.order_input(order)
        self.api('put', f'purchases/{order.pk}/document', data, user='buyer', status=400)
        self.api('put', f'purchases/{order.pk}/contract-draft', {
            'expectedVersion': order.row_version, 'approverUserId': 'manager', 'header': {}}, user='buyer', status=400)
        order.refresh_from_db()
        self.assertEqual(order.row_version, data['expectedVersion'])
