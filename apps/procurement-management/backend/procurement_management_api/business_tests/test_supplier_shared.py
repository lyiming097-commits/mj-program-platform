"""Shared directory and configuration; original business facts keep their ledger."""
from datetime import timedelta
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.utils import timezone

from ..catalogs.models import SupplierLedgerProfile
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..settings.policy import require_supplier
from ..supplier_relations.models import SupplierAgreement, SupplierSettlementDefault
from .supplier_history_fixture import SupplierHistoryMixin
from .test_supplier_relations import SupplierRelationsApiTests


class SharedSupplierTests(SupplierHistoryMixin, SupplierRelationsApiTests):
    def other_order(self):
        order = PurchaseOrder.objects.create(ledger=self.other, supplier_profile=self.profile,
            number='OTHER-SHARED', status='ordered', ordered_at=timezone.now(), created_by_user_id='buyer')
        PurchaseOrderLine.objects.create(ledger=self.other, order=order, line_no=1, item=self.item,
            item_code=self.item.code, item_name=self.item.name, model='M-1', unit='件', quantity=5,
            unit_price=12, line_amount=60, created_by_user_id='buyer')
        return order

    def test_overview_orders_and_matching_are_shared_but_sources_stay_separate(self):
        other = self.other_order()
        for ledger in (self.ledger, self.other):
            overview = self.api('get', f'supplier-relations/{self.profile.supplier_id}/overview?ledgerId={ledger.pk}')['item']
            self.assertEqual(overview['capabilities']['sharedSupplierRelations'], 1)
            self.assertEqual(overview['statistics']['purchaseTotal'], '180.00')
            self.assertEqual(overview['statistics']['orderCount'], 2)
            rows = self.api('get', f'supplier-relations/{self.profile.supplier_id}/orders?ledgerId={ledger.pk}')['item']['items']
            self.assertEqual({r['ledgerId'] for r in rows}, {str(self.ledger.pk), str(self.other.pk)})
            self.assertTrue(all(r['ledgerName'] and r['ledgerCode'] for r in rows))
            match = self.api('get', f'catalogs/suppliers?match=exact&ledgerId={ledger.pk}&name={self.profile.supplier.name}')
            self.assertEqual(match['matchStatus'], 'matched')
        self.assertEqual(require_supplier(self.other.pk, self.profile.supplier_id).pk, self.profile.pk)
        other.refresh_from_db()
        self.assertEqual(other.ledger_id, self.other.pk)

    def test_shared_defaults_without_ledger_and_cross_ledger_version_conflict(self):
        path = f'supplier-relations/{self.profile.supplier_id}/settlement-default'
        self.api('put', path, {'operationId':str(uuid4()), 'expectedVersion':1, 'settlementMethod':'月结'})
        self.api('put', path, {'operationId':str(uuid4()), 'ledgerId':str(self.other.pk), 'expectedVersion':1, 'settlementMethod':'现结'})
        self.api('put', path, {'operationId':str(uuid4()), 'ledgerId':str(self.ledger.pk), 'expectedVersion':1}, status=409)
        self.assertEqual(SupplierSettlementDefault.objects.count(), 1)
        self.assertEqual(self.api('get', path)['item']['custom']['settlementMethod'], '现结')

    def test_agreement_accumulates_all_ledgers_and_excludes_imported_history(self):
        self.other_order()
        self.historical_record(amount='9999.00')
        today = timezone.localdate()
        data = {'operationId':str(uuid4()), 'supplierId':str(self.profile.supplier_id),
            'agreementType':'rebate','metric':'amount','thresholdAmount':'180.00',
            'effectiveFrom':today.isoformat(),'effectiveTo':(today+timedelta(days=1)).isoformat()}
        row = self.api('post','supplier-relations/agreements',data,status=201)['item']
        result = self.api('get',f'supplier-relations/agreements?supplierId={self.profile.supplier_id}&ledgerId={self.other.pk}')['item']['items'][0]
        self.assertEqual(result['progressAmount'], '180.00')
        self.assertTrue(result['achieved'])
        self.assertIsNone(SupplierAgreement.objects.get(pk=row['id']).ledger_id)

    def test_global_uniqueness_and_revoked_access(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            SupplierLedgerProfile.objects.create(ledger=self.other,supplier=self.profile.supplier,created_by_user_id='buyer')
        body={'operationId':str(uuid4()),'expectedVersion':1,'settlementMethod':'月结'}
        path=f'supplier-relations/{self.profile.supplier_id}/settlement-default'
        self.api('put',path,body,user='buyer')
        from ..access.models import BusinessRoleRule
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        self.api('put',path,body,user='buyer',status=403)
        self.assertEqual(SupplierSettlementDefault.objects.count(),1)

    def test_cross_ledger_agreement_receipt_is_single_use_and_adjustment_keeps_order_source(self):
        from ..supplier_relations.models import AgreementReceipt
        from ..settlement.models import PayableAdjustment
        agreement = SupplierAgreement.objects.create(ledger=self.other, supplier=self.profile.supplier,
            agreement_type='rebate', metric='amount', threshold_amount=1, effective_from=timezone.localdate(),
            effective_to=timezone.localdate()+timedelta(days=1), status='fulfilled', created_by_user_id='manager')
        receipt = AgreementReceipt.objects.create(ledger=self.other, agreement=agreement, receipt_date=timezone.localdate(),
            amount=20, created_by_user_id='manager')
        data = {'operationId':str(uuid4()), 'purchaseOrderId':str(self.order.pk), 'kind':'agreement_credit',
            'agreementReceiptId':str(receipt.pk), 'amount':'10.00', 'reference':'SHARED-CREDIT', 'reason':'全账套返利'}
        row = self.api('post','settlement/adjustments',data,user='finance',status=201)['item']
        self.assertEqual(PayableAdjustment.objects.get(pk=row['id']).ledger_id, self.ledger.pk)
        self.api('post','settlement/adjustments',{**data,'operationId':str(uuid4())},user='finance',status=409)

