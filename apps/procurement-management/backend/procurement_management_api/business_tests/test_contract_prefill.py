import json
import urllib.error
from unittest.mock import patch

from django.test import TestCase

from .base import ProcurementMixin
from ..purchases.models import PurchaseOrder
from ..purchases.contract_prefill import company_profile, CompanyProfileUnavailable
from ..supplier_relations.models import SupplierSettlementDefault
from ..audit.models import BusinessAction


class ContractPrefillTests(ProcurementMixin, TestCase):
    def setUp(self):
        super().setUp()
        supplier = self.profile.supplier
        supplier.contact_name = '正式供应商联系人'
        supplier.contact_phone = '12345678'
        supplier.tax_number = 'SUP-TAX'
        supplier.save()
        self.profile.settlement_snapshot = {'bankName': '供方银行', 'bankAccount': 'SUP-ACCOUNT',
                                            'fax': '供方传真', 'deliveryTerms': '供方承担运费', 'settlementTerms': '目录约定'}
        self.profile.save()
        self.company = {'id': self.ledger.subject_id, 'companyName': self.ledger.name,
                        'address': '当前公司地址', 'phone': '公司电话',
                        'bankName': '需方银行', 'bankAccount': 'BUY-ACCOUNT', 'taxNumber': 'BUY-TAX'}
        self.company_mock = patch('procurement_management_api.purchases.contract_prefill.company_profile', return_value=self.company)
        self.lookup = self.company_mock.start()
        self.addCleanup(self.company_mock.stop)

    def order(self, **changes):
        data = self.purchase_payload(header={})
        data.update(changes)
        return self.api('post', 'purchases', data, status=201)['item']

    def test_read_uses_persisted_ledger_supplier_and_people_without_writes(self):
        order = self.order()
        before = PurchaseOrder.objects.get(pk=order['id'])
        audit_count = BusinessAction.objects.count()
        item = self.api('get', f"purchases/{order['id']}/contract-prefill?ledgerId={self.other.pk}", user='buyer')['item']
        self.lookup.assert_called_once_with(self.ledger.subject_id)
        self.assertEqual(item['ledgerId'], str(self.ledger.pk))
        for key, value in {'buyerBank': '需方银行', 'buyerTax': 'BUY-TAX', 'address': '当前公司地址',
                           'supplierBank': '供方银行', 'supplierAgent': '正式供应商联系人',
                           'supplierTax': 'SUP-TAX', 'supplierFax': '供方传真', 'buyerAgent': 'buyer',
                           'buyerApproval': 'manager', 'settlement': '目录约定', 'transport': '供方承担运费'}.items():
            self.assertEqual(item['values'][key], value)
        after = PurchaseOrder.objects.get(pk=order['id'])
        self.assertEqual((before.header, before.row_version, before.updated_at), (after.header, after.row_version, after.updated_at))
        self.assertEqual(BusinessAction.objects.count(), audit_count)
        self.assertFalse(after.contract_versions.exists())

    def test_supplier_defaults_take_precedence_and_missing_approver_is_not_invented(self):
        SupplierSettlementDefault.objects.create(supplier=self.profile.supplier, settlement_method='月结',
            settlement_terms='30天', payment_method='银行转账', created_by_user_id='manager')
        order = self.order(approverUserId='')
        item = self.api('get', f"purchases/{order['id']}/contract-prefill")['item']
        self.assertEqual(item['values']['settlement'], '银行转账；月结；30天')
        self.assertNotIn('buyerApproval', item['values'])
        self.assertEqual(item['sources']['settlement'], 'supplier-default')

    def test_company_failure_preserves_other_suggestions_and_never_uses_another_company(self):
        order = self.order()
        self.lookup.side_effect = CompanyProfileUnavailable('采购尚未获准读取主体资料', 'COMPANY_PROFILE_FORBIDDEN')
        item = self.api('get', f"purchases/{order['id']}/contract-prefill")['item']
        self.assertEqual(item['notices'][0]['code'], 'COMPANY_PROFILE_FORBIDDEN')
        self.assertNotIn('buyerBank', item['values'])
        self.assertEqual(item['values']['supplierBank'], '供方银行')
        self.assertEqual(item['values']['buyerCompany'], self.ledger.name)

    def test_active_supplier_profile_is_used_without_copying_old_order_terms(self):
        from ..supplier_relations.import_models import SupplierImportProfile
        supplier = self.profile.supplier
        supplier.contact_name = ''; supplier.contact_phone = ''; supplier.save()
        SupplierImportProfile.objects.create(ledger=self.ledger, supplier=supplier, name=supplier.name,
            name_key='prefill-test-supplier', contact='有效合作联系人', phone='87654321',
            settlement='月结', account_period='30天', created_by_user_id='manager')
        order = self.order()
        item = self.api('get', f"purchases/{order['id']}/contract-prefill")['item']
        self.assertEqual(item['values']['supplierAgent'], '有效合作联系人')
        self.assertEqual(item['values']['supplierPhone'], '87654321')
        self.assertEqual(item['values']['settlement'], '月结；30天')
        self.assertEqual(item['sources']['supplierPhone'], 'supplier-active-profile')

    def test_authorization_disabled_ledger_proxy_and_generated_contract_protection(self):
        order = self.order()
        path = f"purchases/{order['id']}/contract-prefill"
        self.api('get', path, user='outsider', status=403)
        self.assertEqual(self.api('get', path, user='buyer', actor='manager')['item']['values']['buyerAgent'], 'buyer')
        self.api('post', f"purchases/{order['id']}/generate-contract", {'expectedVersion': order['version']})
        self.lookup.reset_mock()
        self.assertFalse(self.api('get', path)['item']['eligible'])
        self.lookup.assert_not_called()
        self.ledger.enabled = False; self.ledger.save()
        self.api('get', path, status=409)


class CompanyProfileClientTests(TestCase):
    def test_official_api_uses_own_service_and_rejects_mismatched_identity(self):
        with patch.dict('os.environ', {'AUTH_SERVICE_INTROSPECTION_SECRET': 'isolated-test-only'}), patch('urllib.request.urlopen') as read:
            read.return_value.__enter__.return_value.read.return_value = json.dumps({'ok': True, 'item': {'id': 18}}).encode()
            with self.assertRaises(CompanyProfileUnavailable): company_profile('17')
            request = read.call_args.args[0]
            self.assertTrue(request.full_url.endswith('/company-entities/profiles/get'))
            self.assertEqual(request.get_header('X-internal-service'), 'procurement-management-backend')
            self.assertEqual(json.loads(request.data), {'id': '17'})
            read.side_effect = urllib.error.HTTPError(request.full_url, 403, 'Forbidden', {}, None)
            with self.assertRaises(CompanyProfileUnavailable) as caught: company_profile('17')
            self.assertEqual(caught.exception.code, 'COMPANY_PROFILE_FORBIDDEN')
