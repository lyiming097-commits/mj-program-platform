from decimal import Decimal
from uuid import uuid4
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from django.db import transaction, connection
from django.test.utils import CaptureQueriesContext
from .base import ProcurementMixin
from ..access.models import BusinessRoleRule
from ..access.queries import AccessContext, roles_for
from ..settlement import v3_payments, v3_reads
from ..settlement.models import PaymentRequest, PaymentTransaction, SettlementAccount, PurchaseExpense


class SettlementV3Tests(ProcurementMixin, TestCase):
    def setUp(self):
        super().setUp()
        BusinessRoleRule.objects.filter(target_id='finance').update(role='finance')
        for code,name in [('1123','预付账款'),('2202','应付账款'),('2241','其他应付款')]:
            SettlementAccount.objects.get_or_create(code=code,defaults={'name':name,'kind':'current','created_by_user_id':'test'})

    def cmd(self,**values):
        if 'bankVoucher' in values:values.setdefault('feedbackSource','隔离财务反馈')
        return {'operationId':str(uuid4()),'flowVersion':3,**values}

    def payload(self,**values):
        body=self.cmd(ledgerId=str(self.ledger.pk),kind='non_order',scenario='payable',supplierName='独立收款人',payeeName='独立收款人',bankAccount='62220000',
            amount='10.00',expectedPaymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',supervisorUserId='supervisor',accountingSubject='2241',
            invoiceRequiredLater=True,invoiceLaterReason='隔离测试先付后票',invoiceOwnerUserId='buyer',invoiceDueDate=self.due,lines=[{'subject':'服务','amount':'4.00'},{'subject':'服务二','amount':'6.00'}])
        body.update(values);return body

    def create(self):return self.api('post','settlement/requests',self.payload(),status=201)['item']

    def action(self,row,action,user='manager',status=200,**extra):
        return self.api('post',f"settlement/requests/{row['id']}/transition",self.cmd(action=action,expectedVersion=int(row['version']),**extra),user=user,status=status)

    def test_every_application_supervisor_first_and_no_self_approval(self):
        row=self.create();self.assertEqual(row['status'],'supervisor')
        self.action(row,'accept',user='finance',status=400)
        self.action(row,'approve',user='manager2',status=403)
        row=self.action(row,'approve',user='supervisor')['item'];self.assertEqual(row['status'],'pool')
        self.action(row,'accept',user='manager',status=403)
        row=self.action(row,'confirm-invoice-later',user='finance')['item'];row=self.action(row,'accept',user='finance')['item'];self.assertEqual(row['status'],'running')
        self.api('post','settlement/requests',self.payload(supervisorUserId='manager'),status=400)

    def test_legacy_client_cannot_bypass(self):
        data=self.payload();data.pop('flowVersion')
        self.api('post','settlement/requests',data,status=409)
        self.assertFalse(PaymentRequest.objects.exists())

    def test_legacy_expense_writes_cannot_omit_optimistic_version(self):
        expense = self.expense()
        body = self.cmd(ledgerId=str(self.ledger.pk), category='运输费用', issuerName=expense.issuer_name,
            payeeName=expense.payee_name, amount='99', registeredDate=timezone.localdate().isoformat(),
            occurredDate=timezone.localdate().isoformat(), ownerUserId='buyer', includeInCost=False)
        for version in (None, 999):
            self.api('put', f'settlement/expenses/{expense.pk}', {**body, 'expectedVersion':version}, status=409)
        legacy = {key:value for key,value in body.items() if key != 'flowVersion'}
        self.api('put', f'settlement/expenses/{expense.pk}', legacy, status=409)
        self.api('post', f'settlement/expenses/{expense.pk}/allocations', self.cmd(taskId=str(uuid4()), amount='1'), status=409)
        self.api('post', f'settlement/expenses/{expense.pk}/void', self.cmd(reason='过期客户端'), user='finance', status=409)
        expense.refresh_from_db()
        self.assertEqual(expense.amount, Decimal('100'))
        self.assertFalse(expense.allocations.exists())
        self.assertEqual(expense.status, 'registered')
        self.api('put', f'settlement/expenses/{expense.pk}', {**body, 'expectedVersion':expense.row_version})
        expense.refresh_from_db(); self.assertEqual(expense.amount, Decimal('99'))

    def test_legacy_invoice_writes_cannot_omit_optimistic_version(self):
        invoice = self.invoice('113')
        body = self.cmd(ledgerId=str(self.ledger.pk), invoiceNumber=invoice.invoice_number,
            issuerName=invoice.issuer_name, invoiceType=invoice.invoice_type,
            invoiceDate=timezone.localdate().isoformat(), purpose='expense', totalAmount='113',
            baseAmount='100', taxAmount='13', taxRate='13')
        for version in (None, 999):
            self.api('put', f'settlement/invoices/{invoice.pk}', {**body, 'expectedVersion':version}, status=409)
        self.api('post', f'settlement/invoices/{invoice.pk}/allocations', self.cmd(expenseId=str(self.expense().pk), amount='1'), status=409)
        self.api('post', f'settlement/invoices/{invoice.pk}/void', self.cmd(reason='过期客户端'), user='finance', status=409)
        invoice.refresh_from_db(); self.assertEqual(invoice.face_version, 1)
        self.assertEqual(invoice.row_version, 1); self.assertFalse(invoice.allocations.exists())

    def test_generic_draft_without_supervisor_does_not_create_request(self):
        data=self.payload();data['supervisorUserId']=''
        row=self.api('post','settlement/drafts',data,status=201)['item']
        self.assertEqual(row['flowVersion'],3);self.assertFalse(PaymentRequest.objects.exists())
        self.api('post',f"settlement/drafts/{row['id']}/action",self.cmd(action='submit',expectedVersion=int(row['version'])),status=400)
        result=self.api('post',f"settlement/drafts/{row['id']}/action",self.cmd(action='submit',supervisorUserId='supervisor',expectedVersion=int(row['version'])))['item']
        self.assertEqual(result['status'],'submitted');self.assertEqual(PaymentRequest.objects.get().status,'supervisor')

    def test_withdraw_ownership_and_version(self):
        row=self.create();self.action(row,'withdraw',user='buyer',status=403)
        self.action({**row,'version':'999'},'withdraw',status=409)
        self.action(row,'withdraw')
        self.assertEqual(PaymentRequest.objects.get().status,'withdrawn')

    def test_finance_role_does_not_gain_procurement_editing(self):
        from .base import organization
        departments,employees,_=organization()
        roles=roles_for('finance',departments,employees)
        ctx=AccessContext('finance','manager',True,False,roles,departments,employees,10)
        self.assertTrue(ctx.can_use_finance);self.assertTrue(ctx.can_read_settlement)
        self.assertFalse(ctx.can_use_business);self.assertFalse(ctx.can_approve)
        self.api('get','settlement/requests?flowVersion=3',user='finance')
        self.api('post','settlement/requests',self.payload(),user='finance',status=403)

    def test_split_largest_remainder_preserves_cents_and_stable_order(self):
        shares=v3_payments.split_cents('0.02',[('a',1),('b',1),('c',1)])
        self.assertEqual(shares,{'a':Decimal('.006667'),'b':Decimal('.006667'),'c':Decimal('.006666')})
        self.assertEqual(v3_payments.split_cents('5',[('a',4),('b',6)]),{'a':Decimal('2'),'b':Decimal('3')})

    def test_page_is_readonly_and_full_result_aggregates(self):
        self.create()
        with CaptureQueriesContext(connection) as capture:
            result=self.api('get','settlement/requests?flowVersion=3&page=1&pageSize=20')
        self.assertEqual(result['total'],1);self.assertEqual(result['summary']['amount'],'10.000000')
        mutations=[q['sql'] for q in capture if q['sql'].split()[0] in ('INSERT','UPDATE','DELETE')]
        self.assertEqual(mutations,[])
        self.assertLess(len(capture),16)

    def test_prototype_cards_count_full_result_with_readonly_aggregates(self):
        from ..settlement.models import InvoiceAllocation
        first = self.create()
        second = self.create()
        self.action(second, 'reject', user='supervisor', reason='补充凭据')
        self.action(self.create(), 'withdraw')
        with CaptureQueriesContext(connection) as capture:
            result = self.api('get', 'settlement/v3/sources?pageSize=20')['summary']
        self.assertEqual(result['processingCount'], 1)
        self.assertEqual(result['supervisorCount'], 1)
        self.assertEqual(result['returnedCount'], 1)
        self.assertEqual(Decimal(result['processing']), Decimal('10'))
        self.assertEqual(Decimal(result['returned']), Decimal('10'))
        self.assertFalse(any(q['sql'].split()[0] in ('INSERT', 'UPDATE', 'DELETE') for q in capture))
        invoice = self.invoice(number='CARDS-ATTACHED')
        self.original(invoice)
        InvoiceAllocation.objects.create(ledger=self.ledger, invoice=invoice, expense=self.expense(), amount='25', created_by_user_id='manager')
        self.invoice(number='CARDS-MISSING')
        with CaptureQueriesContext(connection) as capture:
            result = self.api('get', 'settlement/v3/invoices?pageSize=20')['summary']
        self.assertEqual(result['count'], 2)
        self.assertEqual(result['unassociatedCount'], 1)
        self.assertEqual(result['missingOriginalCount'], 1)
        self.assertFalse(any(q['sql'].split()[0] in ('INSERT', 'UPDATE', 'DELETE') for q in capture))
        empty = self.api('get', 'settlement/v3/invoices?search=missing-search')['summary']
        self.assertEqual(empty['unassociatedCount'], 0)
        self.assertEqual(empty['missingOriginalCount'], 0)

    def test_expense_can_be_paid_without_product_allocation(self):
        expense=PurchaseExpense.objects.create(ledger=self.ledger,number='EX-V3',category='运输费用',issuer_name='服务商',payee_name='服务商',amount='100',registered_date=timezone.localdate(),created_by_user_id='manager')
        from ..settlement.services import expense_available
        self.assertEqual(expense_available(expense),Decimal('100'))

    def test_sources_query_compiles_and_empty_result(self):
        result=self.api('get','settlement/purchases?flowVersion=3')
        self.assertEqual(result['flowVersion'],3)

    def test_xml_entities_rejected_and_recognition_not_auto_verified(self):
        from ..settlement.v3_jobs import parse_xml
        from ..shared.errors import DomainError
        with self.assertRaises(DomainError):parse_xml(b'<!DOCTYPE x [<!ENTITY x SYSTEM "file:///etc/passwd">]><x>&x;</x>')
        self.assertEqual(parse_xml(b'<Invoice><InvoiceNumber>12345</InvoiceNumber></Invoice>')['fields']['invoiceNumber'],'12345')

    def accepted(self):
        row=self.create();row=self.action(row,'approve',user='supervisor')['item'];row=self.action(row,'confirm-invoice-later',user='finance')['item']
        return self.action(row,'accept',user='finance')['item']

    def payer(self):
        bank=SettlementAccount.objects.create(ledger=self.ledger,code='BANK-TEST',name='隔离付款银行',kind='bank',details={'bankName':'隔离银行','bankAccount':'123'},created_by_user_id='manager')
        cash=SettlementAccount.objects.create(ledger=self.ledger,code='1002-TEST',name='隔离银行存款',kind='cash',created_by_user_id='manager')
        return {'payerAccountId':str(bank.pk),'cashAccountId':str(cash.pk)}

    def test_actual_payment_requires_maintained_payer_and_proportional_cents(self):
        row=self.accepted();data=self.cmd(expectedVersion=int(row['version']),amount='0.03',paymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',bankVoucher='TX1')
        self.api('post',f"settlement/requests/{row['id']}/transactions",data,user='finance',status=400)
        self.assertEqual(PaymentTransaction.objects.count(),0)
        data.update(self.payer())
        result=self.api('post',f"settlement/requests/{row['id']}/transactions",data,user='finance',status=201)
        tx=PaymentTransaction.objects.get();self.assertEqual([x.amount for x in tx.lines.order_by('request_line__line_no')],[Decimal('.012000'),Decimal('.018000')])
        self.assertEqual(tx.payer_snapshot['payerAccountId']['name'],'隔离付款银行')
        self.api('post',f"settlement/requests/{row['id']}/transactions",data,user='finance',status=201)
        self.assertEqual(PaymentTransaction.objects.count(),1)
        fresh=PaymentRequest.objects.get();self.assertEqual(fresh.status,'partial')
        self.action({**row,'version':str(fresh.row_version)},'return',user='finance',status=400)

    def test_payer_from_other_ledger_rejected(self):
        row=self.accepted();accounts=self.payer();SettlementAccount.objects.filter(pk=accounts['payerAccountId']).update(ledger=self.other)
        self.api('post',f"settlement/requests/{row['id']}/transactions",self.cmd(expectedVersion=int(row['version']),amount='1',paymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',bankVoucher='TX',**accounts),user='finance',status=400)
        self.assertFalse(PaymentTransaction.objects.exists())

    def test_multi_source_page_includes_unallocated_expense_and_missing_invoice(self):
        expense=PurchaseExpense.objects.create(ledger=self.ledger,number='EX-NEW',category='运输费用',issuer_name='服务商',payee_name='实际收款方',amount='100',registered_date=timezone.localdate(),created_by_user_id='manager')
        result=self.api('get','settlement/v3/sources?pageSize=20')
        self.assertEqual(result['total'],1);self.assertEqual(result['items'][0]['sourceType'],'expense');self.assertEqual(Decimal(result['summary']['available']),Decimal(100))
        result=self.api('get','settlement/v3/missing-invoices?pageSize=20')
        self.assertEqual(result['items'][0]['issuerName'],'服务商');self.assertEqual(Decimal(result['items'][0]['missingInvoice']),Decimal(100))

    def test_expense_allocation_seven_methods_and_version_history(self):
        from ..settlement.models import ExpenseBeneficiary,ExpenseCostVersion
        from ..tasks.models import TaskProduct
        from ..settlement.v3_expenses import calculate,confirm
        task=self.approved_task();product=TaskProduct.objects.filter(task_id=task['id']).first()
        expense=PurchaseExpense.objects.create(ledger=self.ledger,number='EX-ALLOC',category='运输费用',issuer_name='服务商',payee_name='服务商',amount=Decimal('100'),registered_date=timezone.localdate(),created_by_user_id='manager')
        ExpenseBeneficiary.objects.create(ledger=self.ledger,expense=expense,task_product=product,quantity=product.quantity,unit=product.unit,weight='2',volume='3',price='5',business_amount='10',source_snapshot={'itemName':product.item_name},created_by_user_id='manager')
        for method in ['amount','quantity','weight','volume','price','manual','equal']:
            body={'method':method,'reason':'隔离验证','items':[{'taskProductId':str(product.pk),'amount':'100'}]}
            result=calculate(expense,body);self.assertEqual(Decimal(result[0]['amount']),Decimal(100))
        first=self.api('post',f'settlement/expenses/{expense.pk}/product-costs',self.cmd(method='equal',reason='首版',expectedVersion=expense.row_version))['item']
        self.api('post',f'settlement/expenses/{expense.pk}/product-costs',self.cmd(method='amount',reason='修订',expectedVersion=int(first['version'])))
        self.assertEqual(ExpenseCostVersion.objects.count(),2)
        history=self.api('get',f'settlement/expenses/{expense.pk}/product-costs')['item'];self.assertEqual(len(history['costVersions']),2)

    def test_missing_product_and_bases_block_automatic_cost(self):
        from ..settlement.v3_expenses import calculate
        from ..shared.errors import DomainError
        expense=PurchaseExpense.objects.create(ledger=self.ledger,number='EX-NONE',category='运输费用',issuer_name='服务商',payee_name='服务商',amount=Decimal('100'),registered_date=timezone.localdate(),created_by_user_id='manager')
        with self.assertRaises(DomainError):calculate(expense,{'method':'equal','reason':'test'})

    def invoice(self,total='100',number='INV-TEST'):
        from ..settlement.models import InputInvoice
        return InputInvoice.objects.create(ledger=self.ledger,invoice_number=number,issuer_name='服务商',buyer_name='本公司',buyer_tax_number='BUYER-TAX',issuer_tax_number='SELLER-TAX',invoice_type='增值税专用发票',invoice_date=timezone.localdate(),purpose='expense',total_amount=total,base_amount=Decimal(total)/Decimal('1.13'),tax_amount=Decimal(total)-Decimal(total)/Decimal('1.13'),created_by_user_id='manager')

    def test_finance_can_review_partial_invoice_without_allocating_all(self):
        from ..attachments.models import Attachment,AttachmentLink
        invoice=self.invoice('113');invoice.base_amount=Decimal(100);invoice.tax_amount=Decimal(13);invoice.save()
        file=Attachment.objects.create(ledger=self.ledger,filename='original.pdf',storage_key='test-original',size=1,sha256='a'*64,created_by_user_id='manager')
        AttachmentLink.objects.create(ledger=self.ledger,attachment=file,object_type='invoice',object_id=invoice.pk,created_by_user_id='manager')
        result=self.api('post',f'settlement/invoices/{invoice.pk}/review',self.cmd(expectedVersion=invoice.row_version,result='verified'),user='finance')['item']
        self.assertEqual(result['verifiedFaceVersion'],1)
        self.api('post',f'settlement/invoices/{invoice.pk}/review',self.cmd(expectedVersion=int(result['version']),result='verified'),user='manager',status=403)

    def test_invoice_multi_tax_rows_are_typed_and_header_reconciles(self):
        from ..settlement.v3_invoices import save_face
        from .base import organization
        from ..access.queries import AccessContext
        departments,employees,_=organization();ctx=AccessContext('manager','manager',False,False,frozenset({'admin'}),departments,employees,10)
        invoice=self.invoice('219');invoice.base_amount=Decimal(200);invoice.tax_amount=Decimal(19)
        save_face(ctx,invoice,{'productLines':[{'name':'产品一','taxRate':'13','netAmount':'100','taxAmount':'13','totalAmount':'113'},{'name':'产品二','taxRate':'6','netAmount':'100','taxAmount':'6','totalAmount':'106'}]})
        invoice.refresh_from_db();self.assertIsNone(invoice.tax_rate);self.assertEqual(invoice.product_lines.count(),2)
        from ..settlement.serializers import InvoiceProductInput
        serializer=InvoiceProductInput(data={'name':'x','taxRate':'NaN','netAmount':'1','taxAmount':'0','totalAmount':'1'});self.assertFalse(serializer.is_valid())

    def test_job_download_permissions_do_not_grant_task_access(self):
        from ..settlement.models import SettlementJob
        job=SettlementJob.objects.create(ledger=self.ledger,kind='export',requester_user_id='manager',created_by_user_id='manager')
        self.api('get',f'settlement/jobs/{job.pk}',user='outsider',status=403)
        self.api('get',f'settlement/jobs/{job.pk}',user='buyer',status=404)
        self.api('get',f'settlement/jobs/{job.pk}',user='finance')

    def test_group_preview_and_submit_are_atomic_and_idempotent(self):
        body=self.payload();body2=self.payload();body2['amount']='20.00';body2['lines']=[{'subject':'另项','amount':'20.00'}]
        command=self.cmd(ledgerId=str(self.ledger.pk),requests=[body,body2])
        result=self.api('post','settlement/requests/group-preview',command)['item'];self.assertEqual(len(result['groups']),1)
        command['previewToken']=result['previewToken']
        self.api('post','settlement/requests/batch',command,status=201)
        self.api('post','settlement/requests/batch',command,status=201)
        self.assertEqual(PaymentRequest.objects.count(),1);self.assertEqual(PaymentRequest.objects.get().amount,Decimal(30))

    def expense(self, amount='100', number='EX-CHECK', issuer='服务商', ledger=None):
        return PurchaseExpense.objects.create(ledger=ledger or self.ledger,number=number,category='运输费用',issuer_name=issuer,payee_name=issuer,
            amount=Decimal(amount),registered_date=timezone.localdate(),bank_account='62220000',created_by_user_id='manager')

    def original(self, obj, kind='invoice', digest=None):
        from ..attachments.models import Attachment, AttachmentLink
        file=Attachment.objects.create(ledger_id=obj.ledger_id,filename='original.pdf',storage_key=f'test/{uuid4()}',size=1,sha256=digest or uuid4().hex*2,created_by_user_id='manager')
        AttachmentLink.objects.create(ledger_id=obj.ledger_id,attachment=file,object_type=kind,object_id=obj.pk,created_by_user_id='manager')
        return file

    def expense_payload(self, expense, amount='10', **extra):
        return self.payload(kind='expense',amount=amount,payeeName=expense.payee_name,supplierName=expense.issuer_name,
            lines=[{'expenseId':str(expense.pk),'expectedVersion':expense.row_version,'amount':amount}],**extra)

    def test_no_implicit_invoice_exemption_for_independent_or_prepay(self):
        self.api('post','settlement/requests',self.payload(invoiceRequiredLater=False),status=400)
        self.api('post','settlement/requests',self.payload(invoiceRequiredLater=False,scenario='prepay',documentType='prepay'),status=400)
        self.assertFalse(PaymentRequest.objects.exists())

    def test_unverified_original_can_apply_but_finance_must_verify_before_payment(self):
        from ..settlement.models import InvoiceAllocation
        invoice=self.invoice();self.original(invoice);expense=self.expense()
        allocation=InvoiceAllocation.objects.create(ledger=self.ledger,invoice=invoice,expense=expense,amount='100',created_by_user_id='manager')
        row=self.api('post','settlement/requests',self.expense_payload(expense,invoiceRequiredLater=False,
            invoiceUsages=[{'invoiceAllocationId':str(allocation.pk),'amount':'10','requestLineNo':1}]),status=201)['item']
        row=self.action(row,'approve',user='supervisor')['item']
        self.action(row,'accept',user='finance',status=400)
        invoice.status='verified';invoice.verified_face_version=invoice.face_version;invoice.save()
        row=self.action(row,'accept',user='finance')['item']
        self.assertEqual(row['status'],'running')

    def test_direct_evidence_cannot_be_allocated_again_or_cross_ledger(self):
        invoice=self.invoice();invoice.issuer_name='独立收款人';invoice.save();self.original(invoice)
        self.api('post','settlement/requests',self.payload(invoiceRequiredLater=False,
            invoiceUsages=[{'invoiceId':str(invoice.pk),'requestLineNo':1,'amount':'4'},{'invoiceId':str(invoice.pk),'requestLineNo':2,'amount':'6'}]),status=201)
        expense=self.expense(issuer='独立收款人')
        self.api('put',f'settlement/invoices/{invoice.pk}/associations',self.cmd(expectedVersion=invoice.row_version,
            items=[{'expenseId':str(expense.pk),'amount':'100'}]),status=400)
        result=self.api('get','settlement/v3/invoices')['items'][0]
        self.assertEqual(Decimal(result['allocationAvailable']),Decimal('90'))
        invoice.ledger=self.other;invoice.save()
        self.api('post','settlement/requests',self.payload(invoiceRequiredLater=False,
            invoiceUsages=[{'invoiceId':str(invoice.pk),'requestLineNo':1,'amount':'4'},{'invoiceId':str(invoice.pk),'requestLineNo':2,'amount':'6'}]),status=400)
        self.assertEqual(PaymentRequest.objects.count(),1)

    def test_invoice_partial_association_keeps_paid_snapshot_and_unused_balance_editable(self):
        from ..settlement.models import InvoiceAllocation,PaymentInvoiceUsage
        invoice=self.invoice();invoice.status='verified';invoice.verified_face_version=1;invoice.save();self.original(invoice)
        expense=self.expense();link=InvoiceAllocation.objects.create(ledger=self.ledger,invoice=invoice,expense=expense,amount='100',created_by_user_id='manager')
        row=self.api('post','settlement/requests',self.expense_payload(expense,invoiceRequiredLater=False,
            invoiceUsages=[{'invoiceAllocationId':str(link.pk),'requestLineNo':1,'amount':'10'}]),status=201)['item']
        row=self.action(row,'approve',user='supervisor')['item'];row=self.action(row,'accept',user='finance')['item']
        self.api('post',f"settlement/requests/{row['id']}/transactions",self.cmd(expectedVersion=int(row['version']),amount='5',paymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',bankVoucher='PARTIAL',**self.payer()),user='finance',status=201)
        frozen=PaymentInvoiceUsage.objects.get().evidence_snapshot
        self.assertEqual(frozen['invoice']['invoiceNumber'],invoice.invoice_number)
        self.api('put',f'settlement/invoices/{invoice.pk}/associations',self.cmd(expectedVersion=invoice.row_version,items=[{'expenseId':str(expense.pk),'amount':'9'}]),status=409)
        self.api('put',f'settlement/invoices/{invoice.pk}/associations',self.cmd(expectedVersion=invoice.row_version,items=[{'expenseId':str(expense.pk),'amount':'10'}]))
        self.assertEqual(PaymentInvoiceUsage.objects.get().evidence_snapshot,frozen)
        self.assertEqual(PaymentTransaction.objects.get().payer_snapshot['invoiceEvidence'][0]['allocation']['amount'],'100.000000')

    def test_partial_invoice_supplement_is_saved_without_faking_completion(self):
        from ..settlement.models import InvoiceAllocation,PaymentInvoiceUsage
        expense=self.expense();invoice=self.invoice();self.original(invoice)
        allocation=InvoiceAllocation.objects.create(ledger=self.ledger,invoice=invoice,expense=expense,amount='100',created_by_user_id='manager')
        row=self.api('post','settlement/requests',self.expense_payload(expense),status=201)['item']
        result=self.api('post',f"settlement/requests/{row['id']}/invoices",self.cmd(expectedVersion=int(row['version']),invoiceUsages=[{'invoiceAllocationId':str(allocation.pk),'requestLineNo':1,'amount':'3'}]))['item']
        self.assertEqual(PaymentInvoiceUsage.objects.get().amount,Decimal('3'))
        self.api('post',f"settlement/requests/{row['id']}/invoices",self.cmd(expectedVersion=int(result['version']),invoiceUsages=[{'invoiceAllocationId':str(allocation.pk),'requestLineNo':1,'amount':'7'}]))
        self.assertEqual(PaymentInvoiceUsage.objects.get().amount,Decimal('10'))

    def test_invoice_issuer_and_currency_are_enforced_on_direct_api(self):
        invoice=self.invoice();expense=self.expense(issuer='另一服务商')
        self.api('put',f'settlement/invoices/{invoice.pk}/associations',self.cmd(expectedVersion=invoice.row_version,items=[{'expenseId':str(expense.pk),'amount':'10'}]),status=400)
        invoice.currency='USD';invoice.save()
        self.api('put',f'settlement/invoices/{invoice.pk}/associations',self.cmd(expectedVersion=invoice.row_version,items=[]),status=400)

    def test_expense_advance_and_reimbursement_do_not_pay_supplier_twice(self):
        from ..settlement.payment_balances import balance
        from ..settlement.models import EmployeeAdvance
        expense=self.expense();file=self.original(expense,'expense')
        advance=self.api('post','settlement/advances',self.cmd(ledgerId=str(self.ledger.pk),expenseId=str(expense.pk),expectedVersion=expense.row_version,
            employeeUserId='buyer',amount='10',paidDate=timezone.localdate().isoformat(),voucher='ADV1',attachmentId=str(file.pk)),status=201)['item']
        self.assertEqual(balance(expense=expense),(Decimal('10'),Decimal('0')))
        row=self.api('post','settlement/requests',self.payload(kind='reimbursement',payeeName='buyer',supplierName='buyer',
            lines=[{'employeeAdvanceId':advance['id'],'expectedVersion':int(advance['version']),'amount':'10'}]),status=201)['item']
        row=self.action(row,'approve',user='supervisor')['item'];row=self.action(row,'confirm-invoice-later',user='finance')['item'];row=self.action(row,'accept',user='finance')['item']
        self.api('post',f"settlement/requests/{row['id']}/transactions",self.cmd(expectedVersion=int(row['version']),amount='10',paymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',bankVoucher='REIMB',**self.payer()),user='finance',status=201)
        self.assertEqual(balance(expense=expense),(Decimal('10'),Decimal('0')))
        self.assertEqual(v3_payments.advance_balance(EmployeeAdvance.objects.get())['available'],'0.000000')

    def test_reimbursement_cannot_use_invoice_from_unrelated_source(self):
        from ..settlement.models import EmployeeAdvance,InvoiceAllocation
        expense=self.expense();other=self.expense(number='EX-OTHER');invoice=self.invoice();self.original(invoice)
        allocation=InvoiceAllocation.objects.create(ledger=self.ledger,invoice=invoice,expense=other,amount='100',created_by_user_id='manager')
        advance=EmployeeAdvance.objects.create(ledger=self.ledger,expense=expense,employee_user_id='buyer',supplier_name='服务商',amount='10',paid_date=timezone.localdate(),voucher='A',created_by_user_id='manager')
        self.api('post','settlement/requests',self.payload(kind='reimbursement',payeeName='buyer',supplierName='buyer',invoiceRequiredLater=False,
            lines=[{'employeeAdvanceId':str(advance.pk),'expectedVersion':1,'amount':'10'}],invoiceUsages=[{'invoiceAllocationId':str(allocation.pk),'amount':'10'}]),status=400)
        self.assertFalse(PaymentRequest.objects.exists())

    def test_closeout_reads_current_product_cost_and_unreimbursed_employee_balance(self):
        from ..tasks.models import ProcurementTask,TaskProduct
        from ..settlement.models import ExpenseBeneficiary,EmployeeAdvance
        from ..tasks.closeout_projection import facts
        from ..tasks.closeout_costs import expense_cost
        from ..tasks.archive_checks import financial_completion
        task_record=self.approved_task();task=ProcurementTask.objects.get(pk=task_record['id']);product=task.products.first();expense=self.expense()
        ExpenseBeneficiary.objects.create(ledger=self.ledger,expense=expense,task_product=product,quantity=product.quantity,unit=product.unit,created_by_user_id='manager')
        data=facts(task);self.assertEqual([x.pk for x in data['expenses']],[expense.pk]);self.assertEqual(expense_cost(task,expense,[]),Decimal(0))
        self.api('post',f'settlement/expenses/{expense.pk}/product-costs',self.cmd(method='equal',reason='计入产品',expectedVersion=expense.row_version))
        expense.refresh_from_db();self.assertEqual(expense_cost(task,expense,[]),Decimal(100))
        advance=EmployeeAdvance.objects.create(ledger=self.ledger,expense=expense,employee_user_id='buyer',supplier_name='服务商',amount='100',paid_date=timezone.localdate(),voucher='ADV-CLOSE',created_by_user_id='manager')
        data=facts(task);self.assertIn(advance.pk,[x.pk for x in data['advances']]);self.assertFalse(financial_completion(data)['payment'])

    def test_mixed_conditions_direct_save_rejected_and_preview_splits(self):
        a=self.expense(number='A');b=self.expense(number='B');b.settlement_text='月结30天';b.save()
        one=self.expense_payload(a);two=self.expense_payload(b)
        combined={**one,'amount':'20','lines':one['lines']+two['lines']}
        self.api('post','settlement/requests',combined,status=400)
        preview=self.api('post','settlement/requests/group-preview',self.cmd(ledgerId=str(self.ledger.pk),requests=[one,two]))['item']
        self.assertEqual(len(preview['groups']),2)

    def test_failed_second_group_rolls_back_first_group(self):
        one=self.payload();two=self.payload(supervisorUserId='outsider',payeeName='另一收款人')
        command=self.cmd(ledgerId=str(self.ledger.pk),requests=[one,two])
        preview=self.api('post','settlement/requests/group-preview',command)['item'];command['previewToken']=preview['previewToken']
        self.api('post','settlement/requests/batch',command,status=400)
        self.assertFalse(PaymentRequest.objects.exists())

    def test_header_filters_use_full_result_and_category_empty_arm_is_valid(self):
        import json
        from urllib.parse import urlencode
        self.expense(amount='10',number='SMALL');self.expense(amount='100',number='LARGE')
        filters=json.dumps({'amount':{'min':'50'},'number':'LARGE'})
        page=self.api('get','settlement/v3/expenses?'+urlencode({'headerFilters':filters}))
        self.assertEqual(page['total'],1);self.assertEqual(Decimal(page['summary']['amount']),Decimal(100))
        source=self.api('get','settlement/v3/sources?'+urlencode({'headerFilters':filters,'category':'运输费用'}))
        self.assertEqual(source['total'],1)
        self.api('get','settlement/v3/sources?'+urlencode({'headerFilters':json.dumps({'number); DROP TABLE x; --':'bad'})}),status=400)

    def test_proxy_uses_effective_user_not_actor_finance_grant(self):
        self.api('post','settlement/requests',self.payload(),user='finance',actor='manager',status=403)
        row=self.create()
        self.api('post',f"settlement/requests/{row['id']}/transition",self.cmd(action='approve',expectedVersion=int(row['version'])),user='buyer',actor='supervisor',status=403)
        self.assertEqual(PaymentRequest.objects.get().status,'supervisor')

    def test_monthly_rules_are_explicit_and_calendar_safe(self):
        from datetime import date
        from ..settlement.v3_terms import due_date
        self.assertEqual(due_date(date(2026,1,20),'occurrence_days',15),date(2026,2,4))
        self.assertEqual(due_date(date(2026,1,20),'month_end_days',15),date(2026,2,15))
        self.assertEqual(due_date(date(2026,1,20),'next_month_day',day=31),date(2026,2,28))
        self.assertEqual(due_date(date(2028,1,20),'next_month_day',day=31),date(2028,2,29))
        self.assertEqual(due_date(date(2026,1,20),'manual',manual=date(2026,3,4)),date(2026,3,4))

    def test_expense_requires_owner_and_real_occurrence_and_can_stay_unassociated(self):
        from datetime import timedelta
        body=self.cmd(ledgerId=str(self.ledger.pk),category='运输费用',issuerName='服务商',payeeName='收款人',amount='100',registeredDate=timezone.localdate().isoformat(),occurredDate=timezone.localdate().isoformat(),ownerUserId='buyer',settlementMode='monthly',monthlyRule='next_month_day',monthlyDay=15)
        self.api('post','settlement/expenses',{**body,'ownerUserId':''},status=400)
        self.api('post','settlement/expenses',{**body,'occurredDate':(timezone.localdate()+timedelta(days=1)).isoformat()},status=400)
        row=self.api('post','settlement/expenses',body,status=201)['item']
        expense=PurchaseExpense.objects.get(pk=row['id'])
        self.assertFalse(expense.beneficiaries.exists());self.assertEqual(expense.planned_date.day,15)
        self.assertEqual(Decimal(self.api('get','settlement/v3/expenses')['items'][0]['available']),Decimal(100))

    def test_expense_periods_and_payer_banks_prevent_incorrect_merge(self):
        a=self.expense(number='PERIOD-A');b=self.expense(number='PERIOD-B');b.settlement_period='2026-10';b.save()
        one=self.expense_payload(a);two=self.expense_payload(b)
        result=self.api('post','settlement/requests/group-preview',self.cmd(ledgerId=str(self.ledger.pk),requests=[one,two]))['item']
        self.assertEqual(len(result['groups']),2)
        two={**one,'bankName':'另一开户行'}
        result=self.api('post','settlement/requests/group-preview',self.cmd(ledgerId=str(self.ledger.pk),requests=[one,two]))['item']
        self.assertEqual(len(result['groups']),2)

    def test_finance_feedback_source_is_required_and_preserved(self):
        row=self.accepted();body=self.cmd(expectedVersion=int(row['version']),amount='1',paymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',bankVoucher='SOURCE',**self.payer())
        body['feedbackSource']='';self.api('post',f"settlement/requests/{row['id']}/transactions",body,user='finance',status=400)
        self.assertFalse(PaymentTransaction.objects.exists())
        body['feedbackSource']='财务系统凭证交接';self.api('post',f"settlement/requests/{row['id']}/transactions",body,user='finance',status=201)
        self.assertEqual(PaymentTransaction.objects.get().feedback_source,'财务系统凭证交接')

    def test_cost_default_rule_requires_admin_and_is_versioned(self):
        from ..settlement.v3_expenses import recommendation
        body=self.cmd(ledgerId=str(self.ledger.pk),category='运输费用',method='quantity')
        self.api('post','settlement/expense-cost-rules',body,user='buyer',status=403)
        row=self.api('post','settlement/expense-cost-rules',body)['item'];self.assertEqual(recommendation('运输费用'),'quantity')
        self.api('post','settlement/expense-cost-rules',self.cmd(ledgerId=str(self.ledger.pk),category='运输费用',method='equal',expectedVersion=999),status=409)
        self.api('post','settlement/expense-cost-rules',self.cmd(ledgerId=str(self.ledger.pk),category='运输费用',method='equal',expectedVersion=int(row['version'])))
        self.assertEqual(recommendation('运输费用'),'equal')

    def test_released_invoice_association_keeps_application_history_and_can_be_changed(self):
        from ..settlement.models import InvoiceAllocation,PaymentInvoiceUsage
        invoice=self.invoice();self.original(invoice);a=self.expense(number='OLD');b=self.expense(number='NEW')
        link=InvoiceAllocation.objects.create(ledger=self.ledger,invoice=invoice,expense=a,amount='100',matched_by_user_id='manager',created_by_user_id='manager')
        row=self.api('post','settlement/requests',self.expense_payload(a,invoiceRequiredLater=False,invoiceUsages=[{'invoiceAllocationId':str(link.pk),'amount':'10'}]),status=201)['item']
        self.action(row,'withdraw');invoice.refresh_from_db()
        self.api('put',f'settlement/invoices/{invoice.pk}/associations',self.cmd(expectedVersion=invoice.row_version,items=[{'expenseId':str(b.pk),'amount':'100'}]))
        usage=PaymentInvoiceUsage.objects.get();self.assertIsNone(usage.invoice_allocation_id)
        self.assertEqual(usage.association_snapshot['id'],str(link.pk));self.assertEqual(PaymentRequest.objects.get().status,'withdrawn')

    def test_paid_expense_can_change_cost_version_without_changing_payment(self):
        from ..tasks.models import TaskProduct
        from ..settlement.models import ExpenseBeneficiary,ExpenseCostVersion
        task=self.approved_task();product=TaskProduct.objects.filter(task_id=task['id']).first();expense=self.expense()
        ExpenseBeneficiary.objects.create(ledger=self.ledger,expense=expense,task_product=product,quantity=product.quantity,unit=product.unit,created_by_user_id='manager')
        row=self.api('post','settlement/requests',self.expense_payload(expense),status=201)['item']
        row=self.action(row,'approve',user='supervisor')['item'];row=self.action(row,'confirm-invoice-later',user='finance')['item'];row=self.action(row,'accept',user='finance')['item']
        self.api('post',f"settlement/requests/{row['id']}/transactions",self.cmd(expectedVersion=int(row['version']),amount='10',paymentDate=timezone.localdate().isoformat(),paymentMethod='银行转账',bankVoucher='COST-PAID',**self.payer()),user='finance',status=201)
        before=PaymentTransaction.objects.values('amount','payee_name','bank_account','payer_snapshot').get()
        first=self.api('post',f'settlement/expenses/{expense.pk}/product-costs',self.cmd(expectedVersion=expense.row_version,method='equal',reason='付款后成本归属'))['item']
        self.api('post',f'settlement/expenses/{expense.pk}/product-costs',self.cmd(expectedVersion=int(first['version']),method='quantity',reason='成本修订'))
        self.assertEqual(ExpenseCostVersion.objects.count(),2);self.assertEqual(before,PaymentTransaction.objects.values('amount','payee_name','bank_account','payer_snapshot').get())

    def test_xml_product_lines_and_mixed_tax_are_suggestions_only(self):
        from ..settlement.v3_jobs import parse_xml
        xml=b'<Invoice><InvoiceNumber>001</InvoiceNumber><TotalAmount>113</TotalAmount><Items><Item><ItemName>Part</ItemName><Quantity>2</Quantity><UnitPrice>50</UnitPrice><TaxRate>0.13</TaxRate><Amount>100</Amount><TaxAmount>13</TaxAmount></Item></Items></Invoice>'
        result=parse_xml(xml);self.assertEqual(result['fields']['totalAmount'],'113');self.assertEqual(result['fields']['productLines'][0]['taxRate'],'13.00')
        self.assertNotIn('verified',result)


    def test_http_month_and_numeric_filters_keep_scalar_query_parameters(self):
        expense=self.expense()
        month=timezone.localdate().strftime('%Y-%m')
        result=self.api('get',f'settlement/v3/sources?month={month}&pageSize=20&sourceType=expense')
        self.assertEqual(result['total'],1)
        self.assertEqual(result['items'][0]['id'],str(expense.pk))
        result=self.api('get',f'settlement/v3/expenses?month={month}&headerFilters={{"amount":{{"min":"101"}}}}')
        self.assertEqual(result['total'],0)

    def test_group_submission_marks_existing_draft_and_cannot_submit_it_twice(self):
        from ..settlement.models import PaymentDraft
        body=self.payload()
        draft=self.api('post','settlement/drafts',body,status=201)['item']
        command=self.cmd(ledgerId=str(self.ledger.pk),draftId=draft['id'],draftVersion=int(draft['version']),requests=[body])
        command['previewToken']=self.api('post','settlement/requests/group-preview',command)['item']['previewToken']
        result=self.api('post','settlement/requests/batch',command,status=201)['item']
        saved=PaymentDraft.objects.get(pk=draft['id']);self.assertEqual(saved.status,'submitted')
        self.assertEqual(saved.payload['submittedRequestIds'],[result['requests'][0]['id']])
        self.api('post','settlement/requests/batch',command,status=201)
        self.api('post','settlement/requests/batch',{**command,'operationId':str(uuid4())},status=403)
        self.assertEqual(PaymentRequest.objects.count(),1)

    def test_cost_methods_distribute_multiple_products_and_reject_mixed_quantity_units(self):
        from ..tasks.models import TaskProduct
        from ..settlement.models import ExpenseBeneficiary
        from ..settlement.v3_expenses import calculate
        from ..shared.serializers import record
        from ..shared.errors import DomainError
        products=[TaskProduct.objects.filter(task_id=self.approved_task()['id']).first() for _ in range(3)]
        expense=self.expense(amount='0.05')
        for index,product in enumerate(sorted(products,key=lambda x:str(x.pk)),1):
            ExpenseBeneficiary.objects.create(ledger=self.ledger,expense=expense,task_product=product,quantity=index,unit='件',weight=index,volume=index,price=index,business_amount=index,source_snapshot=record(product),created_by_user_id='manager')
        for method in ['amount','quantity','weight','volume','price','equal']:
            rows=calculate(expense,{'method':method})
            self.assertEqual(sum(Decimal(x['amount']) for x in rows),Decimal('0.05'))
            self.assertEqual(len({x['taskProductId'] for x in rows}),3)
            self.assertEqual([Decimal(x['amount']) for x in rows],[Decimal('.016667'),Decimal('.016667'),Decimal('.016666')] if method=='equal' else [Decimal('.008333'),Decimal('.016667'),Decimal('.025000')])
        ExpenseBeneficiary.objects.filter(task_product=products[0]).update(unit='台')
        with self.assertRaisesRegex(DomainError,'单位不一致'):calculate(expense,{'method':'quantity'})
        self.assertEqual(sum(Decimal(x['amount']) for x in calculate(expense,{'method':'manual','items':[{'taskProductId':str(p.pk),'amount':str(x)} for p,x in zip(products,['.01','.02','.02'])]})),Decimal('.05'))

    def test_changed_beneficiaries_keep_previous_cost_values_in_new_version(self):
        from ..tasks.models import TaskProduct
        from ..settlement.models import ExpenseCostVersion
        product=TaskProduct.objects.filter(task_id=self.approved_task()['id']).first()
        expense=self.expense()
        saved=self.api('post',f'settlement/expenses/{expense.pk}/beneficiaries',self.cmd(expectedVersion=expense.row_version,reason='首次关联',items=[{'taskProductId':str(product.pk),'weight':'1'}]))['item']
        first=self.api('post',f'settlement/expenses/{expense.pk}/product-costs',self.cmd(expectedVersion=int(saved['version']),reason='首次分摊',method='equal'))['item']
        changed=self.api('post',f'settlement/expenses/{expense.pk}/beneficiaries',self.cmd(expectedVersion=int(first['version']),reason='调整基数',items=[{'taskProductId':str(product.pk),'weight':'2'}]))['item']
        self.api('post',f'settlement/expenses/{expense.pk}/product-costs',self.cmd(expectedVersion=int(changed['version']),reason='重新分摊',method='weight'))
        latest=ExpenseCostVersion.objects.order_by('-version').first()
        self.assertEqual(latest.previous_snapshot[0]['amount'],'100.000000')
        self.assertEqual(latest.version,2)

    def test_prepayment_cannot_bypass_explicit_prepayment_policy(self):
        from .test_settlement import SettlementFixtureMixin
        from ..purchases.models import PurchaseOrder,PurchaseContractVersion
        order=PurchaseOrder.objects.create(ledger=self.ledger,number='PREPAY-GUARD',kind='purchase',purpose='independent',status='ordered',supplier_profile=self.profile,buyer_user_id='buyer',required_date=timezone.localdate(),header={'qualifiedAmount':'100'},created_by_user_id='manager')
        contract=PurchaseContractVersion.objects.create(ledger=self.ledger,order=order,version_no=1,content_signature='guard',header_snapshot={},lines_snapshot=[],total_amount=100,created_by_user_id='manager')
        order.ordered_contract=contract;order.generated_contract=contract;order.save()
        body=self.payload(kind='goods',scenario='prepay',documentType='prepay',payeeName=self.profile.supplier.name,supplierName=self.profile.supplier.name,lines=[{'purchaseOrderId':str(order.pk),'expectedVersion':order.row_version,'amount':'10'}])
        response=self.api('post','settlement/requests',body,status=400)
        self.assertEqual(response['code'],'PREPAY_POLICY_REQUIRED');self.assertFalse(PaymentRequest.objects.exists())

    def test_removed_installments_rejected_by_all_creation_endpoints(self):
        from ..settlement.models import PaymentDraft, SettlementCommand
        for path in ('settlement/requests', 'settlement/drafts', 'settlement/requests/group-preview', 'settlement/requests/batch'):
            for phase in ('deposit', 'balance'):
                with self.subTest(path=path, phase=phase):
                    body = self.payload(scenario='staged', installment=phase)
                    if path.endswith(('group-preview', 'batch')):
                        body = self.cmd(ledgerId=str(self.ledger.pk), requests=[self.payload(), body])
                    self.api('post', path, body, status=400)
        self.assertFalse(PaymentRequest.objects.exists())
        self.assertFalse(PaymentDraft.objects.exists())
        self.assertFalse(SettlementCommand.objects.exists())

    def test_removed_phase_cannot_hide_behind_payable_or_prepay(self):
        for scenario in ('payable', 'prepay'):
            for phase in ('deposit', 'balance'):
                with self.subTest(scenario=scenario, phase=phase):
                    self.api('post', 'settlement/requests', self.payload(scenario=scenario, installment=phase), status=400)
        self.assertFalse(PaymentRequest.objects.exists())

    def test_old_installment_draft_requires_explicit_supported_type(self):
        from ..settlement.models import PaymentDraft
        draft = self.api('post', 'settlement/drafts', self.payload(), status=201)['item']
        row = PaymentDraft.objects.get(pk=draft['id'])
        row.payload = {**row.payload, 'scenario': 'staged', 'installment': 'balance'}
        row.save(update_fields=['payload'])
        self.api('post', f'settlement/drafts/{row.pk}/action', self.cmd(action='submit', expectedVersion=row.row_version), status=400)
        self.api('put', f'settlement/drafts/{row.pk}', self.payload(scenario='staged', installment='balance', expectedVersion=row.row_version), status=400)
        row.refresh_from_db()
        self.assertEqual(row.status, 'draft')
        self.assertEqual(row.payload['scenario'], 'staged')
        self.assertFalse(PaymentRequest.objects.exists())
        saved = self.api('put', f'settlement/drafts/{row.pk}', self.payload(scenario='payable', expectedVersion=row.row_version))['item']
        self.api('post', f'settlement/drafts/{row.pk}/action', self.cmd(action='submit', expectedVersion=int(saved['version'])))
        request = PaymentRequest.objects.get()
        self.assertEqual(request.scenario, 'payable')
        self.assertEqual(request.installment, '')

    def test_historical_installment_application_remains_readable_and_actionable(self):
        request = self.create()
        PaymentRequest.objects.filter(pk=request['id']).update(scenario='staged', installment='balance')
        detail = self.api('get', f"settlement/requests/{request['id']}")['item']
        self.assertEqual(detail['scenario'], 'staged')
        self.assertEqual(detail['installment'], 'balance')
        self.action(detail, 'approve', user='supervisor')
        row = PaymentRequest.objects.get(pk=request['id'])
        self.assertEqual(row.status, 'pool')
        self.assertEqual(row.scenario, 'staged')
        self.assertEqual(row.installment, 'balance')

    def test_invoice_original_upload_replay_and_cross_record_digest_protection(self):
        from tempfile import TemporaryDirectory
        from django.test import override_settings
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.urls import resolve
        from .base import PREFIX
        from ..attachments.models import AttachmentLink
        first=self.invoice();second=self.invoice(number='SECOND-ORIGINAL')
        operation=str(uuid4())
        def upload(invoice,op):
            request=self.factory.post(PREFIX+'attachments',{'operationId':op,'objectType':'invoice','objectId':str(invoice.pk),'expectedVersion':invoice.row_version,'file':SimpleUploadedFile('original.xml',b'<Invoice>fixture</Invoice>','application/xml')},format='multipart')
            request.auth_user_id='manager'
            return resolve(request.path).func(request)
        with TemporaryDirectory() as media,override_settings(MEDIA_ROOT=media):
            one=upload(first,operation);self.assertEqual(one.status_code,201,one.data)
            two=upload(first,operation);self.assertEqual(two.status_code,201,two.data)
            self.assertEqual(one.data,two.data);self.assertEqual(AttachmentLink.objects.filter(object_type='invoice').count(),1)
            conflict=upload(second,str(uuid4()));self.assertEqual(conflict.status_code,409,conflict.data)
            self.assertEqual(conflict.data['code'],'DUPLICATE_INVOICE_ORIGINAL')


    def test_legacy_payments_and_new_lines_have_consistent_list_balances(self):
        from ..settlement.models import PaymentRequestLine
        expense=self.expense()
        for index,with_line in enumerate([False,True]):
            request=PaymentRequest.objects.create(ledger=self.ledger,number=f'LEGACY-{index}',flow_version=2,kind='expense',expense=expense,
                status='partial',amount=20,requested_date=timezone.localdate(),expected_payment_date=timezone.localdate(),requester_user_id='manager',created_by_user_id='manager')
            if with_line:
                PaymentRequestLine.objects.create(ledger=self.ledger,request=request,line_no=1,expense=expense,amount=20,created_by_user_id='manager')
            PaymentTransaction.objects.create(ledger=self.ledger,request=request,number=f'LEGACY-TX-{index}',amount=5,payment_date=timezone.localdate(),payment_method='银行转账',bank_voucher=f'LEGACY-{index}',payee_name=expense.payee_name,bank_account='isolated',registered_by_user_id='finance',created_by_user_id='finance')
        for path in ['settlement/v3/expenses','settlement/v3/sources?sourceType=expense']:
            result=self.api('get',path)
            for values in [result['items'][0],result['summary']]:
                self.assertEqual(Decimal(values['paid']),Decimal('10'))
                self.assertEqual(Decimal(values['reserved']),Decimal('30'))
                self.assertEqual(Decimal(values['available']),Decimal('60'))


class SettlementV3TransactionTests(ProcurementMixin, TransactionTestCase):
    cmd=SettlementV3Tests.cmd
    payload=SettlementV3Tests.payload
    expense=SettlementV3Tests.expense
    expense_payload=SettlementV3Tests.expense_payload

    def setUp(self):
        super().setUp()
        BusinessRoleRule.objects.filter(target_id='finance').update(role='finance')
        SettlementAccount.objects.get_or_create(code='2241',defaults={'name':'其他应付款','kind':'current','created_by_user_id':'test'})

    def ctx(self):
        from .base import organization
        departments,employees,revision=organization()
        return AccessContext('manager','manager',False,False,frozenset({'admin'}),departments,employees,revision)

    def parallel_submit(self, payloads):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections
        from ..settlement.serializers import RequestInput
        from ..settlement.services import execute
        from ..shared.errors import DomainError
        barrier=Barrier(len(payloads))
        def submit(payload):
            close_old_connections()
            try:
                serializer=RequestInput(data=payload);serializer.is_valid(raise_exception=True);data=serializer.validated_data
                barrier.wait(timeout=5)
                return execute(self.ctx(),data['ledgerId'],data['operationId'],data,lambda:v3_payments.create(self.ctx(),data))
            except DomainError as error:
                return {'error':error.code}
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=len(payloads)) as pool:
            return list(pool.map(submit,payloads))

    def test_concurrent_requests_cannot_over_reserve_one_expense(self):
        expense=self.expense()
        results=self.parallel_submit([self.expense_payload(expense,'80'),self.expense_payload(expense,'80')])
        self.assertEqual(sum('id' in row for row in results),1,results)
        self.assertIn({'error':'PAYABLE_EXCEEDED'},results)
        self.assertEqual(PaymentRequest.objects.count(),1)
        from ..settlement.services import expense_available
        self.assertEqual(expense_available(expense),Decimal('20'))

    def test_concurrent_replay_has_one_financial_fact(self):
        body=self.payload()
        results=self.parallel_submit([body,body])
        self.assertEqual(results[0]['id'],results[1]['id'])
        self.assertEqual(PaymentRequest.objects.count(),1)

    def test_database_rejects_v3_total_mismatch(self):
        from django.db import IntegrityError
        with self.assertRaises(IntegrityError), transaction.atomic():
            PaymentRequest.objects.create(ledger=self.ledger,number='BAD-TOTAL',kind='non_order',amount='10',requested_date=timezone.localdate(),
                expected_payment_date=timezone.localdate(),requester_user_id='manager',flow_version=3,created_by_user_id='manager')
        self.assertFalse(PaymentRequest.objects.exists())

    def test_export_matches_all_filtered_rows_and_releases_readonly_transaction(self):
        import csv,io,tempfile
        from unittest.mock import patch
        from django.test import override_settings
        from ..settlement.models import SettlementJob
        from ..settlement.v3_jobs import export, output_path
        for i in range(25):self.expense(number=f'EX-{i}',amount=str(i+1))
        job=SettlementJob.objects.create(ledger=self.ledger,kind='export',requester_user_id='manager',payload={'view':'expenses','filters':{'ledgerId':str(self.ledger.pk),'headerFilters':'{"amount":{"min":"10"}}'}},created_by_user_id='manager')
        with tempfile.TemporaryDirectory(prefix='pm-v3-export-') as directory, override_settings(MEDIA_ROOT=directory),patch('procurement_management_api.settlement.v3_jobs.export_context',return_value=self.ctx()):
            result=export(job)
            self.assertEqual(result['count'],16)
            rows=list(csv.reader(io.StringIO(output_path(result['storageKey']).read_text(encoding='utf-8-sig'))))
            self.assertEqual(len(rows),17)
            self.assertFalse(connection.in_atomic_block)
            self.expense(number='AFTER-EXPORT')
        with connection.cursor() as cursor:
            cursor.execute('SHOW transaction_read_only');self.assertEqual(cursor.fetchone()[0],'off')

    def test_handoff_has_local_files_and_escapes_untrusted_text(self):
        import tempfile,zipfile
        from unittest.mock import patch
        from django.test import override_settings
        from ..settlement.models import SettlementJob
        from ..settlement.v3_jobs import export, output_path
        self.expense(number='EX-HANDOFF',issuer='<script>supplier</script>')
        job=SettlementJob.objects.create(ledger=self.ledger,kind='handoff',requester_user_id='finance',payload={'view':'expenses','filters':{}},created_by_user_id='finance')
        with tempfile.TemporaryDirectory(prefix='pm-v3-handoff-') as directory,override_settings(MEDIA_ROOT=directory),patch('procurement_management_api.settlement.v3_jobs.export_context',return_value=self.ctx()):
            result=export(job)
            with zipfile.ZipFile(output_path(result['storageKey'])) as archive:
                html=archive.read('财务交接.html').decode()
                self.assertNotIn('<script>supplier</script>',html);self.assertIn('&lt;script&gt;',html)
                self.assertIn('结算台账.csv',archive.namelist())

    def test_xml_rejects_external_entities_and_extracts_invoice_fields(self):
        from ..settlement.v3_jobs import parse_xml
        from ..shared.errors import DomainError
        result=parse_xml('<Invoice><InvoiceNumber>001</InvoiceNumber><SellerName>真实开票方</SellerName><TotalAmount>113.00</TotalAmount></Invoice>'.encode())
        self.assertEqual(result['fields']['invoiceNumber'],'001');self.assertEqual(result['fields']['issuerName'],'真实开票方')
        for content in [b'<!DOCTYPE i [<!ENTITY x SYSTEM "file:///etc/passwd">]><i>&x;</i>', '<!DOCTYPE i><i/>'.encode('utf-16')]:
            with self.assertRaises(DomainError):parse_xml(content)

    def test_pdf_text_local_image_ocr_and_ten_page_limit(self):
        import tempfile
        from pathlib import Path
        from django.test import override_settings
        from ..shared.errors import DomainError
        from ..settlement.v3_jobs import run_recognition
        import pymupdf
        with tempfile.TemporaryDirectory(prefix='pm-v3-recognition-') as directory, override_settings(MEDIA_ROOT=directory):
            with pymupdf.open() as document:
                page = document.new_page()
                page.insert_text((72,72), 'InvoiceNumber: 12345678901234567890\nSellerName: Test Supplier\nTotalAmount: 113.00', fontsize=20)
                document.save(Path(directory)/'invoice.pdf')
                page.get_pixmap(matrix=pymupdf.Matrix(2,2)).save(Path(directory)/'invoice.png')
            result = run_recognition({'storageKey':'invoice.pdf', 'filename':'invoice.pdf'})
            self.assertEqual(result['method'], 'pdf-text')
            self.assertEqual(result['fields']['invoiceNumber'], '12345678901234567890')
            self.assertFalse(result['automaticallyVerified']); self.assertTrue(result['requiresManualReview'])
            result = run_recognition({'storageKey':'invoice.png', 'filename':'invoice.png'})
            self.assertEqual(result['method'], 'local-ocr')
            self.assertIn('113.00', result['text'])
            self.assertFalse(result['automaticallyVerified']); self.assertTrue(result['requiresManualReview'])
            with pymupdf.open() as document:
                for _ in range(11):document.new_page()
                document.save(Path(directory)/'too-many.pdf')
            with self.assertRaises(DomainError):
                run_recognition({'storageKey':'too-many.pdf', 'filename':'too-many.pdf'})

    def test_expired_job_lease_resumes_and_old_worker_cannot_publish(self):
        from datetime import timedelta
        from ..settlement.models import SettlementJob
        from ..settlement.v3_jobs import claim
        row=SettlementJob.objects.create(ledger=self.ledger,kind='export',requester_user_id='manager',status='running',lease_until=timezone.now()-timedelta(seconds=1),lease_token=uuid4(),attempts=1,created_by_user_id='manager')
        old=row.lease_token;claimed=claim();self.assertEqual(claimed.pk,row.pk);self.assertNotEqual(claimed.lease_token,old)
        self.assertEqual(SettlementJob.objects.filter(pk=row.pk,lease_token=old).update(status='done'),0)
        self.assertIsNone(claim())
