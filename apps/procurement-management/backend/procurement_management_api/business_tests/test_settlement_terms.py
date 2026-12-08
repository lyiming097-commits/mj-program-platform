"""Contract/supplier/manual wording must agree without applying payment rules."""
import json

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext

from .test_settlement import SettlementFixtureMixin
from ..purchases.models import PurchaseContractVersion, PurchaseOrder
from ..settlement.models import PaymentRequest, SettlementPolicy
from ..settlement.services import policy_for, policy_result, summary
from ..settlement.terms import annotate_terms, effective_terms
from ..settlement.v3_payments import source_conditions
from ..settlement.v3_source_reads import iterate, page
from ..supplier_relations.import_models import SupplierImportProfile
from ..supplier_relations.models import SupplierSettlementDefault


class SettlementTermsTests(SettlementFixtureMixin, TestCase):
    def contract_terms(self, text):
        # Published contract snapshots are immutable, including in PostgreSQL
        # fixtures. Create a version and move the order pointer instead.
        latest = self.order.contract_versions.order_by('-version_no').first()
        contract = PurchaseContractVersion.objects.create(ledger=self.ledger, order=self.order,
            version_no=latest.version_no + 1, content_signature=f'terms-version-{latest.version_no + 1}',
            header_snapshot={'header': {'settlement': text}}, lines_snapshot=[],
            total_amount='1000', created_by_user_id='buyer')
        self.order.ordered_contract = self.order.generated_contract = contract
        self.order.save(update_fields=['ordered_contract', 'generated_contract'])

    def supplier_terms(self, **fields):
        return SupplierSettlementDefault.objects.create(supplier=self.profile.supplier,
            created_by_user_id='manager', **fields)

    def imported_terms(self, **fields):
        return SupplierImportProfile.objects.create(supplier=self.profile.supplier,
            ledger=fields.pop('ledger', self.ledger), name='测试供应商', name_key='test-supplier',
            created_by_user_id='manager', **fields)

    def manual_terms(self, text):
        return SettlementPolicy.objects.create(ledger=self.ledger, purchase_order=self.order,
            settlement_text=text, created_by_user_id='buyer')

    def assert_terms(self, text, source):
        expected = {'effectiveSettlementText': text, 'settlementSource': source}
        self.assertEqual(effective_terms(self.order), expected)
        row = annotate_terms(PurchaseOrder.objects.all()).get(pk=self.order.pk)
        with self.assertNumQueries(0):
            self.assertEqual(effective_terms(row), expected)
        policy = policy_for(row)
        with self.assertNumQueries(0):
            result = policy_result(policy)
            self.assertEqual({key:result[key] for key in expected}, expected)

    def test_contract_wins_over_supplier_manual_and_mutable_header(self):
        self.contract_terms(' 合同月结30天 ')
        self.supplier_terms(settlement_terms='供应商月结60天')
        policy = self.manual_terms('本单手填约定')
        self.order.header['settlement'] = '尚未签订的草稿内容'
        self.order.save(update_fields=['header'])
        self.assert_terms('合同月结30天', 'contract')
        result = self.api('get', f'settlement/purchases/{self.order.pk}/policy')['item']
        self.assertEqual(result['settlementText'], '本单手填约定')
        self.assertEqual(result['effectiveSettlementText'], '合同月结30天')
        self.assertEqual(result['settlementSource'], 'contract')
        policy.refresh_from_db()
        self.assertEqual(policy.settlement_text, '本单手填约定')

    def test_ordered_version_wins_over_newer_generated_and_other_contracts(self):
        self.contract_terms('下单版本约定')
        newer = PurchaseContractVersion.objects.create(ledger=self.ledger, order=self.order,
            version_no=3, content_signature='newer', header_snapshot={'header':{'settlement':'新草稿约定'}},
            lines_snapshot=[], total_amount='1000', created_by_user_id='buyer')
        self.order.generated_contract = newer
        self.order.save(update_fields=['generated_contract'])
        self.assert_terms('下单版本约定', 'contract')
        self.contract_terms(' ')
        self.order.generated_contract = newer
        self.order.save(update_fields=['generated_contract'])
        self.supplier_terms(settlement_terms='供应商维护值')
        self.assert_terms('供应商维护值', 'supplier')

    def test_unordered_view_reads_generated_contract(self):
        self.contract_terms('已生成合同约定')
        self.order.ordered_contract = None
        self.order.save(update_fields=['ordered_contract'])
        self.assert_terms('已生成合同约定', 'contract')

    def test_supplier_fallback_sequence_and_ordered_distinct_fields(self):
        self.contract_terms('\t\n\u3000')
        default = self.supplier_terms(payment_method=' 银行转账 ', settlement_method='银行转账', settlement_terms='月结30天')
        imported = self.imported_terms(payment_method='现金', settlement='到货付清', account_period='当日')
        self.profile.settlement_snapshot = {'paymentMethod':'转账', 'settlementMethod':'货到付款', 'settlementTerms':'15天'}
        self.profile.save(update_fields=['settlement_snapshot'])
        self.manual_terms('手动兜底')
        self.assert_terms('银行转账；月结30天', 'supplier')
        default.payment_method = '\t'; default.settlement_method = '\n'; default.settlement_terms = '\u3000'
        default.save()
        self.assert_terms('现金；到货付清；当日', 'supplier')
        imported.active = False; imported.save(update_fields=['active'])
        self.assert_terms('转账；货到付款；15天', 'supplier')

    def test_import_from_other_ledger_or_inactive_profile_is_not_used(self):
        imported = self.imported_terms(ledger=self.other, settlement='另一账套的约定')
        self.manual_terms('本单手动约定')
        self.assert_terms('本单手动约定', 'manual')
        imported.ledger = self.ledger; imported.active = False; imported.save()
        self.assert_terms('本单手动约定', 'manual')
        imported.active = True; imported.save()
        self.assert_terms('另一账套的约定', 'supplier')

    def test_blank_and_json_null_are_absent_and_get_never_creates_policy(self):
        for value in (None, '', ' \t\n\r\u3000'):
            with self.subTest(value=value):
                self.contract_terms(value)
                self.assert_terms('', 'none')
        with CaptureQueriesContext(connection) as queries:
            result = self.api('get', f'settlement/purchases/{self.order.pk}/policy')['item']
        self.assertEqual(result['effectiveSettlementText'], '')
        self.assertEqual(result['settlementSource'], 'none')
        self.assertFalse(SettlementPolicy.objects.exists())
        self.assertFalse(any(q['sql'].lstrip().split()[0].upper() in ('INSERT','UPDATE','DELETE') for q in queries))
        policy = self.manual_terms('  手填备用\t')
        self.assert_terms('手填备用', 'manual')
        policy.settlement_text = '\t'; policy.save()
        self.assert_terms('', 'none')

    def test_other_supplier_data_is_never_used(self):
        from ..catalogs.models import Supplier
        other = Supplier.objects.create(code='OTHER-SUP', name='其他供应商', created_by_user_id='manager')
        SupplierSettlementDefault.objects.create(supplier=other, settlement_terms='不得读取', created_by_user_id='manager')
        self.assert_terms('', 'none')

    def test_detail_suggestions_and_conditions_agree_without_changing_amounts(self):
        self.contract_terms('预付30%，月结30天')
        before = summary(self.order)
        for path in (f'settlement/purchases/{self.order.pk}', f'settlement/sources/goods/{self.order.pk}'):
            result = self.api('get', path)['item']
            result = result.get('source', result.get('summary', result))
            self.assertEqual(result['settlementText'], '预付30%，月结30天')
            self.assertEqual(result['settlementSource'], 'contract')
        suggestions = self.api('get', f'settlement/purchases/{self.order.pk}/terms-suggestions')['item']
        self.assertEqual(suggestions['sourceText'], '预付30%，月结30天')
        self.assertTrue(suggestions['requiresConfirmation']); self.assertFalse(suggestions['applied'])
        self.assertEqual(source_conditions(self.order)['settlementText'], suggestions['sourceText'])
        self.assertFalse(SettlementPolicy.objects.exists())
        self.assertEqual(summary(self.order), before)
        self.assertEqual(policy_result(policy_for(self.order))['prepayPercent'], '0')

    def test_policy_write_preserves_manual_text_and_requires_explicit_confirmation(self):
        self.contract_terms('预付30%')
        policy = self.manual_terms('保留的原手填值')
        body = self.command(purchaseOrderId=str(self.order.pk), expectedVersion=policy.row_version,
            settlementText=policy.settlement_text, prepayPercent='10', retentionPercent='0',
            maturityBasis='accepted', note='人工核对后确认比例')
        result = self.api('put', f'settlement/purchases/{self.order.pk}/policy', body, user='buyer')['item']
        self.assertEqual(result['settlementText'], '保留的原手填值')
        self.assertEqual(result['effectiveSettlementText'], '预付30%')
        self.assertEqual(result['prepayPercent'], '10.00')
        policy.refresh_from_db()
        self.assertIsNotNone(policy.terms_confirmed_at)
        self.assertEqual(policy.settlement_text, '保留的原手填值')
        self.api('put', f'settlement/purchases/{self.order.pk}/policy', {**body, **self.command()}, user='buyer', status=409)
        self.api('get', f'settlement/purchases/{self.order.pk}/policy', user='outsider', status=403)

    def test_new_payment_freezes_effective_text_and_does_not_rewrite_saved_requests(self):
        default = self.supplier_terms(settlement_terms='供应商约定甲')
        self.api('post', 'settlement/requests', self.request_body(settlementText='旧客户端手填不得覆盖'), user='buyer', status=201)
        row = PaymentRequest.objects.get()
        self.assertEqual(row.settlement_text, '供应商约定甲')
        default.settlement_terms = '供应商约定乙'; default.save()
        self.assert_terms('供应商约定乙', 'supplier')
        row.refresh_from_db(); self.assertEqual(row.settlement_text, '供应商约定甲')

    def test_changed_supplier_wording_invalidates_group_preview(self):
        default = self.supplier_terms(settlement_terms='约定甲')
        body = self.command(ledgerId=str(self.ledger.pk), requests=[self.request_body()])
        preview = self.api('post', 'settlement/requests/group-preview', body)['item']
        self.assertEqual(preview['groups'][0]['settlementText'], '约定甲')
        default.settlement_terms = '约定乙'; default.save()
        self.api('post', 'settlement/requests/batch', {**body, 'previewToken':preview['previewToken']}, status=409)
        self.assertFalse(PaymentRequest.objects.exists())

    def test_list_filter_and_full_export_share_terms_across_pages_without_n_plus_one(self):
        self.supplier_terms(settlement_terms='统一月结45天')
        ctx = self.ctx()
        params = {'ledgerId':str(self.ledger.pk), 'pageSize':20, 'showAll':'1',
                  'headerFilters':json.dumps({'terms':'45天'})}
        with CaptureQueriesContext(connection) as baseline:
            first = page(ctx, params).data
        self.assertEqual(first['total'], 1)
        for index in range(24):
            order = PurchaseOrder.objects.create(ledger=self.ledger, number=f'PO-TERMS-{index:02}',
                kind='outsource' if index % 2 else 'purchase', purpose='independent', status='ordered',
                supplier_profile=self.profile, buyer_user_id='buyer', required_date=self.order.required_date,
                created_by_user_id='buyer')
            contract = PurchaseContractVersion.objects.create(ledger=self.ledger, order=order, version_no=1,
                content_signature=f'terms-{index}', header_snapshot={}, lines_snapshot=[], total_amount='100', created_by_user_id='buyer')
            order.ordered_contract = order.generated_contract = contract; order.save()
        with CaptureQueriesContext(connection) as expanded:
            result = page(ctx, params).data
        self.assertEqual(len(expanded), len(baseline))
        self.assertEqual(result['total'], 25); self.assertEqual(len(result['items']), 20)
        second = page(ctx, {**params, 'page':2}).data
        with CaptureQueriesContext(connection) as export_queries:
            exported = list(iterate(ctx, params))
        self.assertEqual(len(export_queries), 1)
        self.assertEqual(len(exported), 25)
        self.assertEqual({x['id'] for x in exported}, {x['id'] for x in result['items'] + second['items']})
        self.assertTrue(all(x['terms'] == '统一月结45天' and x['settlementSource'] == 'supplier' for x in exported))
        self.assertEqual(page(ctx, {**params, 'headerFilters':json.dumps({'terms':'不匹配'})}).data['total'], 0)
        self.assertFalse(any('warehouse_stock' in q['sql'] for q in expanded))


class SettlementTermsExportTests(SettlementFixtureMixin, TransactionTestCase):
    def test_csv_includes_filtered_effective_terms_and_releases_transaction(self):
        import csv
        import io
        import tempfile
        from unittest.mock import patch
        from django.test import override_settings
        from ..settlement.models import SettlementJob
        from ..settlement.v3_jobs import export, output_path
        SupplierSettlementDefault.objects.create(supplier=self.profile.supplier,
            settlement_terms='月结45天', created_by_user_id='manager')
        job = SettlementJob.objects.create(ledger=self.ledger, kind='export', requester_user_id='manager',
            payload={'view':'sources','filters':{'ledgerId':str(self.ledger.pk),'headerFilters':'{"terms":"45天"}'}},
            created_by_user_id='manager')
        with tempfile.TemporaryDirectory(prefix='pm-terms-export-') as directory, override_settings(MEDIA_ROOT=directory), \
                patch('procurement_management_api.settlement.v3_jobs.export_context', return_value=self.ctx()):
            result = export(job)
            rows = list(csv.DictReader(io.StringIO(output_path(result['storageKey']).read_text(encoding='utf-8-sig'))))
            self.assertEqual(result['count'], 1)
            self.assertEqual(rows[0]['结算约定'], '月结45天')
            self.assertFalse(connection.in_atomic_block)
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute('SHOW transaction_read_only')
                self.assertEqual(cursor.fetchone()[0], 'off')
