"""Surviving detail settlement precedence and agreement date boundaries."""
from datetime import datetime, timedelta, timezone as dt_timezone
from django.test import TestCase
from django.utils import timezone
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseContractVersion
from ..settlement.models import PaymentRequest, PurchaseExpense, ExpenseAllocation
from ..supplier_relations.import_models import SupplierImportProfile
from ..supplier_relations.models import SupplierSettlementDefault, SupplierAgreement
from ..supplier_relations.queries import agreement_row
from ..supplier_relations.settlement_profiles import settlement_profile
from .base import ProcurementMixin


class SupplierSettlementDetailTests(ProcurementMixin, TestCase):
    def assert_effective_source(self, expected_source):
        actual = settlement_profile(self.ctx(), self.profile.supplier_id)['effective']
        self.assertEqual(actual['source'], expected_source)

    def test_priorities_blank_defaults_notes_cross_ledger_and_frozen_orders(self):
        supplier = self.profile.supplier
        self.profile.settlement_snapshot = {'method': '目录', 'terms': '目录账期'}
        self.profile.save()
        self.assert_effective_source('catalog')
        imported = SupplierImportProfile.objects.create(ledger=self.other, supplier=supplier, name=supplier.name, name_key='import', note='仅备注来源也有效', created_by_user_id='manager')
        self.assert_effective_source('import')
        order = PurchaseOrder.objects.create(ledger=self.other, number='PERF-ORDER', supplier_profile=self.profile, status='ordered', created_by_user_id='manager')
        expense = PurchaseExpense.objects.create(ledger=self.other, number='PERF-EXP', category='运费', issuer_name='x', payee_name='x', amount='1', registered_date=timezone.localdate(), settlement_text='费用', created_by_user_id='manager')
        ExpenseAllocation.objects.create(ledger=self.other, expense=expense, purchase_order=order, amount='1', allocated_by_user_id='manager', created_by_user_id='manager')
        self.assert_effective_source('expense')
        PaymentRequest.objects.create(ledger=self.other, purchase_order=order, number='PERF-PAY', kind='goods', amount='1', requested_date=timezone.localdate(), expected_payment_date=timezone.localdate(), settlement_text='付款', monthly_days=30, created_by_user_id='manager')
        self.assert_effective_source('payment')
        order.header = {'paymentTerms': '旧字段条款', 'paymentMethod': '转账'}
        order.save()
        self.assert_effective_source('order')
        # DESC NULL ordering on PostgreSQL must agree with the detail query.
        PurchaseOrder.objects.create(ledger=self.ledger, number='PERF-OLD', supplier_profile=self.profile, status='ordered', ordered_at=timezone.now(), header={'settlementTerms': '带日期条款'}, created_by_user_id='manager')
        self.assert_effective_source('order')
        frozen = PurchaseContractVersion.objects.create(ledger=self.other, order=order, version_no=1, content_signature='perf-frozen', header_snapshot={'settlementTerms': '冻结合同条款'}, lines_snapshot=[], total_amount='0', created_by_user_id='manager')
        order.ordered_contract = frozen
        order.header = {'settlementTerms': '不得覆盖冻结条款'}
        order.save()
        self.assert_effective_source('order')
        self.assertEqual(settlement_profile(self.ctx(), supplier.pk)['effective']['settlementTerms'], '冻结合同条款')
        default = SupplierSettlementDefault.objects.create(supplier=supplier, created_by_user_id='manager')
        self.assert_effective_source('custom')
        default.note = '人工备注'; default.save()
        self.assert_effective_source('custom')

    def test_agreement_progress_uses_original_timezone_dates_and_ignores_display_range(self):
        boundary = datetime(2026, 11, 15, 16, 0, tzinfo=dt_timezone.utc)
        for index, ordered_at in enumerate([boundary - timedelta(microseconds=1), boundary, None]):
            order = PurchaseOrder.objects.create(ledger=self.ledger if index == 0 else self.other, number=f'PERF-TZ-{index}', supplier_profile=self.profile, status='ordered', ordered_at=ordered_at, created_by_user_id='manager')
            PurchaseOrderLine.objects.create(ledger=order.ledger, order=order, line_no=1, item_name='边界物料', unit='件', quantity='1', unit_price='10', line_amount='10', created_by_user_id='manager')
            if ordered_at is None:
                PurchaseOrder.objects.filter(pk=order.pk).update(created_at=boundary)
        agreement = SupplierAgreement.objects.create(supplier=self.profile.supplier, agreement_type='rebate', metric='amount', threshold_amount='20', return_amount='10', effective_from='2026-11-16', effective_to='2026-11-16', created_by_user_id='manager')
        agreement.refresh_from_db()
        from ..supplier_relations.queries import order_queryset_for_agreement
        self.assertEqual(order_queryset_for_agreement(agreement).count(), 2)
        expected = agreement_row(agreement)
        # Display date filtering must not narrow the agreement's own period.
        overview = self.api('get', f'supplier-relations/{self.profile.supplier_id}/overview?startDate=2027-01-01')['item']
        actual = overview['agreements'][0]
        self.assertEqual(actual['achieved'], expected['achieved'])
        self.assertEqual(actual['progressAmount'], expected['progressAmount'])
        self.assertEqual(overview['statistics']['orderCount'], 0)
