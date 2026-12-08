"""Settlement API regression with explicit V3 approval and finance boundaries."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from django.test import TestCase
from django.utils import timezone
from ..access.models import BusinessRoleRule
from ..purchases.models import PurchaseContractVersion, PurchaseOrder
from ..attachments.models import Attachment, AttachmentLink
from ..settlement.models import (InputInvoice, InvoiceAllocation, PaymentDraft, PaymentRequest,
    PaymentTransaction, SettlementAccount)
from ..supplier_relations.models import AgreementReceipt, SupplierAgreement
from .base import ProcurementMixin


class SettlementFixtureMixin(ProcurementMixin):
    def setUp(self):
        super().setUp()
        BusinessRoleRule.objects.filter(target_id='finance').update(role='finance')
        for code,name in [('1123','预付账款'),('2202','应付账款'),('2241','其他应付款')]:
            SettlementAccount.objects.get_or_create(code=code,defaults={'name':name,'kind':'current','created_by_user_id':'test'})
        self.bank=SettlementAccount.objects.create(ledger=self.ledger,code='TEST-BANK',name='隔离银行',kind='bank',details={'bankName':'隔离银行','bankAccount':'100001'},created_by_user_id='manager')
        self.cash=SettlementAccount.objects.create(ledger=self.ledger,code='TEST-CASH',name='隔离银行存款',kind='cash',created_by_user_id='manager')
        self.order=PurchaseOrder.objects.create(ledger=self.ledger,number='PO-SETTLE-1',kind='purchase',purpose='independent',status='ordered',supplier_profile=self.profile,buyer_user_id='buyer',required_date=timezone.localdate()+timedelta(days=5),header={'qualifiedAmount':'1000.00'},created_by_user_id='buyer')
        contract=PurchaseContractVersion.objects.create(ledger=self.ledger,order=self.order,version_no=1,content_signature='settlement-test',header_snapshot={'supplier':'测试供应商'},lines_snapshot=[],total_amount=Decimal('1000'),created_by_user_id='buyer')
        self.order.ordered_contract=contract;self.order.generated_contract=contract
        self.order.save(update_fields=['ordered_contract','generated_contract'])

    def command(self,**values):return {'operationId':str(uuid4()),'flowVersion':3,**values}

    def request_body(self,amount='100',**extra):
        return self.command(ledgerId=str(self.ledger.pk),kind='goods',scenario='payable',documentType='payment',supplierName='测试供应商',payeeName='测试供应商',bankAccount='62220000',amount=amount,expectedPaymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',accountingSubject='2202',supervisorUserId='supervisor',invoiceRequiredLater=True,invoiceLaterReason='隔离测试材料待补',invoiceOwnerUserId='buyer',invoiceDueDate=self.due,lines=[{'purchaseOrderId':str(self.order.pk),'expectedVersion':self.order.row_version,'amount':amount}],**extra)

    def transition(self,row,action,user='finance',**extra):
        current=PaymentRequest.objects.get(pk=row['id'])
        return self.api('post',f"settlement/requests/{row['id']}/transition",self.command(action=action,expectedVersion=current.row_version,**extra),user=user)['item']

    def accepted(self,row):
        row=self.transition(row,'approve',user='supervisor')
        if row['invoiceRequiredLater']:row=self.transition(row,'confirm-invoice-later')
        return self.transition(row,'accept')

    def payment_body(self,row,**extra):
        return self.command(expectedVersion=PaymentRequest.objects.get(pk=row['id']).row_version,amount='50',paymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',bankVoucher=str(uuid4()),feedbackSource='隔离回执',payerAccountId=str(self.bank.pk),cashAccountId=str(self.cash.pk),**extra)

    def invoice_face(self,amount='100',rate='13'):
        base=(Decimal(amount)/(1+Decimal(rate)/100)).quantize(Decimal('.01'))
        return dict(buyerName='采购公司',buyerTaxNumber='BUYER-TAX',issuerTaxNumber='SELLER-TAX',baseAmount=str(base),taxAmount=str(Decimal(amount)-base))


class SettlementApiTests(SettlementFixtureMixin,TestCase):
    def test_legacy_policy_adjustment_and_refund_require_source_version(self):
        policy = self.command(purchaseOrderId=str(self.order.pk), prepayPercent='20', note='明确约定')
        self.api('put', f'settlement/purchases/{self.order.pk}/policy', policy, user='buyer', status=409)
        self.api('post', 'settlement/adjustments', self.command(purchaseOrderId=str(self.order.pk), kind='price_discount', amount='10', reference='VERSION-REJECT', reason='折扣'), user='finance', status=409)
        self.api('post', 'settlement/refunds', self.command(purchaseOrderId=str(self.order.pk), amount='10', receivedDate=timezone.localdate().isoformat(), bankReference='VERSION-REJECT'), user='finance', status=409)
        self.assertFalse(self.order.settlement_policies.exists())
        self.assertFalse(self.order.payable_adjustments.exists())
        self.assertFalse(self.order.supplier_refunds.exists())

    def test_overview_and_partial_payment_keep_remaining_reservation(self):
        row=self.api('post','settlement/requests',self.request_body('600'),user='buyer',status=201)['item']
        self.accepted(row)
        body=self.payment_body(row);body['amount']='200'
        self.api('post',f"settlement/requests/{row['id']}/transactions",body,user='finance',status=201)
        result=self.api('get',f'settlement/overview?ledgerId={self.ledger.pk}')['purchases'][0]
        self.assertEqual((result['paid'],result['reserved'],result['available']),('200.000000','400.000000','400.000000'))

    def test_idempotent_request_submission_returns_same_result(self):
        body=self.request_body()
        first=self.api('post','settlement/requests',body,user='buyer',status=201)['item']
        second=self.api('post','settlement/requests',body,user='buyer',status=201)['item']
        self.assertEqual(first,second);self.assertEqual(PaymentRequest.objects.count(),1)

    def test_independent_draft_does_not_enter_queue_until_explicit_submit(self):
        body=self.request_body();body.update(kind='non_order',lines=[{'subject':'独立服务','amount':'100'}])
        draft=self.api('post','settlement/drafts',body,user='buyer',status=201)['item']
        self.assertFalse(PaymentRequest.objects.exists())
        result=self.api('post',f"settlement/drafts/{draft['id']}/action",self.command(action='submit',expectedVersion=int(draft['version'])),user='buyer')['item']
        self.assertEqual(result['status'],'submitted');self.assertEqual(PaymentRequest.objects.get().status,'supervisor')

    def test_other_purchaser_can_read_but_not_take_ownership_of_request_or_edit_draft(self):
        row=self.api('post','settlement/requests',self.request_body(),user='buyer',status=201)['item']
        self.api('get',f"settlement/requests/{row['id']}",user='buyer2')
        self.api('get',f"settlement/requests/{row['id']}",user='outsider',status=403)
        self.api('post',f"settlement/requests/{row['id']}/transition",self.command(action='withdraw',expectedVersion=int(row['version'])),user='buyer2',status=403)
        draft=self.api('post','settlement/drafts',self.request_body(),user='buyer',status=201)['item']
        self.api('get',f"settlement/drafts/{draft['id']}",user='buyer2')
        self.api('post',f"settlement/drafts/{draft['id']}/action",self.command(action='submit',expectedVersion=int(draft['version'])),user='buyer2',status=403)

    def test_agreement_credit_requires_fulfilled_receipt_and_is_single_use(self):
        agreement=SupplierAgreement.objects.create(ledger=self.ledger,supplier=self.profile.supplier,agreement_type='rebate',metric='amount',threshold_amount=1,effective_from=timezone.localdate(),effective_to=timezone.localdate()+timedelta(days=1),status='fulfilled',created_by_user_id='manager')
        receipt=AgreementReceipt.objects.create(ledger=self.ledger,agreement=agreement,receipt_type='rebate',receipt_date=timezone.localdate(),amount=20,created_by_user_id='manager')
        body=self.command(purchaseOrderId=str(self.order.pk),expectedVersion=self.order.row_version,kind='agreement_credit',agreementReceiptId=str(receipt.pk),amount='10',reference='AG-1',reason='已兑现返利')
        self.api('post','settlement/adjustments',body,user='finance',status=201)
        self.order.refresh_from_db()
        self.api('post','settlement/adjustments',{**body,**self.command(), 'expectedVersion':self.order.row_version,'amount':'5','reference':'AG-2'},user='finance',status=409)

    def test_invoice_needs_original_and_full_face_but_can_be_partially_associated(self):
        invoice=self.api('post','settlement/invoices',self.command(ledgerId=str(self.ledger.pk),invoiceNumber='INV-1',issuerName='测试供应商',invoiceType='增值税专用发票',invoiceDate=timezone.localdate().isoformat(),purpose='goods',totalAmount='1000',taxRate='0',**self.invoice_face('1000','0')),user='buyer',status=201)['item']
        result=self.api('post',f"settlement/invoices/{invoice['id']}/allocations",self.command(expectedVersion=int(invoice['version']),purchaseOrderId=str(self.order.pk),amount='100'),user='buyer',status=201)['item']
        self.api('post',f"settlement/invoices/{invoice['id']}/review",self.command(expectedVersion=int(result['version']),result='verified'),user='finance',status=400)
        attachment=Attachment.objects.create(ledger=self.ledger,storage_key='test/invoice.pdf',filename='invoice.pdf',size=1,sha256='a'*64,created_by_user_id='buyer')
        AttachmentLink.objects.create(ledger=self.ledger,attachment=attachment,object_type='invoice',object_id=invoice['id'],created_by_user_id='buyer')
        row=self.api('post',f"settlement/invoices/{invoice['id']}/review",self.command(expectedVersion=int(result['version']),result='verified'),user='finance')['item']
        self.assertEqual(row['status'],'verified');self.assertEqual(InvoiceAllocation.objects.get().amount,100)

    def test_duplicate_voucher_is_rejected_and_correction_keeps_replacement(self):
        row=self.api('post','settlement/requests',self.request_body('200'),user='buyer',status=201)['item'];self.accepted(row)
        body=self.payment_body(row);tx=self.api('post',f"settlement/requests/{row['id']}/transactions",body,user='finance',status=201)['item']
        duplicate={**body,**self.command(), 'expectedVersion':PaymentRequest.objects.get(pk=row['id']).row_version}
        self.api('post',f"settlement/requests/{row['id']}/transactions",duplicate,user='finance',status=409)
        correction={**body,**self.command(), 'expectedVersion':int(tx['version']),'bankVoucher':'CORRECTED','replacesTransactionId':tx['id'],'correctionReason':'凭证号更正'}
        replacement=self.api('post',f"settlement/transactions/{tx['id']}/correct",correction,user='finance',status=201)['item']
        self.assertTrue(PaymentTransaction.objects.get(pk=tx['id']).is_void)
        self.assertEqual(str(PaymentTransaction.objects.get(pk=replacement['id']).replaces_transaction_id),tx['id'])
