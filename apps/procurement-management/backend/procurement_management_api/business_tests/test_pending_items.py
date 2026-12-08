from decimal import Decimal
from urllib.parse import urlencode
from concurrent.futures import ThreadPoolExecutor
from unittest import skipUnless

from django.db import connection, close_old_connections
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext

from .base import ProcurementTests, ProcurementMixin
from ..access.models import BusinessRoleRule
from ..tasks.models import ProcurementTask, IntakeReview
from ..purchases.models import PurchaseOrder, PurchaseOrderLine
from ..settlement.models import PaymentRequest, PaymentRequestLine, InputInvoice, InvoiceReview
from ..reminders.models import ReminderTask


class PendingItemsTests(ProcurementTests):
    def pending_task(self, ledger=None):
        task = ProcurementTask.objects.create(ledger=ledger or self.ledger, number='TASK', title='接单内容', created_by_user_id='buyer')
        IntakeReview.objects.create(ledger=task.ledger, task=task, round_no=1, source_signature='s',
            submitted_by_user_id='buyer', created_by_user_id='buyer')
        return task

    def contract(self, *, approver='manager', ledger=None, lines=3):
        order = PurchaseOrder.objects.create(ledger=ledger or self.ledger, number='CG-'+str(PurchaseOrder.objects.count()),
            status='pending', approver_user_id=approver, supplier_profile=self.profile, created_by_user_id='buyer')
        for i in range(lines):
            PurchaseOrderLine.objects.create(ledger=order.ledger, order=order, line_no=i+1, item=self.item,
                item_name='物料', unit='件', quantity=1, created_by_user_id='buyer')
        return order

    def payment(self, status='supervisor', supervisor='manager', requester='buyer', ledger=None):
        row = PaymentRequest.objects.create(ledger=ledger or self.ledger, number='PAY-'+str(PaymentRequest.objects.count()),
            flow_version=3, status=status, supervisor_user_id=supervisor, requester_user_id=requester,
            supplier_name='供应商', payee_name='收款方', bank_account='test', amount=Decimal('1.000001'),
            requested_date=self.due, expected_payment_date=self.due, payment_method='银行转账', kind='non_order', created_by_user_id='buyer')
        PaymentRequestLine.objects.create(ledger=row.ledger, request=row, line_no=1, amount=row.amount,
            non_order_subject='隔离款项', created_by_user_id='buyer')
        return row

    def invoice(self, status='pending'):
        return InputInvoice.objects.create(ledger=self.ledger, invoice_number='INV-'+str(InputInvoice.objects.count()),
            issuer_name='开票方', invoice_type='普通发票', invoice_date=self.due, purpose='goods',
            total_amount=1, status=status, created_by_user_id='buyer')

    def finance(self, user='buyer2'):
        BusinessRoleRule.objects.filter(target_id=user).delete()
        BusinessRoleRule.objects.create(role='finance', scope_type='employee', target_id=user, target_name=user, created_by_user_id='manager')
        return user

    def read(self, user='manager', **params):
        return self.api('get', 'pending-items?'+urlencode(params), user=user)

    def summary(self, user='manager', **kwargs):
        return self.api('get', 'pending-items/summary', user=user, **kwargs)

    def test_whole_documents_all_ledgers_and_designated_approver(self):
        self.pending_task(); self.pending_task(self.other)
        self.contract(lines=30); self.contract(approver='manager2'); self.contract(ledger=self.other)
        self.payment(); self.payment(supervisor='manager2'); self.payment(requester='manager')
        result = self.read()
        self.assertEqual(result['total'], 5)
        self.assertEqual(result['summary']['counts'], {'approval':5,'finance':0,'reminder':0})
        self.assertEqual({x['ledgerId'] for x in result['items']}, {str(self.ledger.pk),str(self.other.pk)})
        self.assertEqual(sum(x['kind']=='contract' for x in result['items']), 2)
        self.assertEqual(self.summary('manager2')['total'], 4)
        self.assertEqual(self.summary('buyer')['total'], 0)

    def test_finance_role_is_independent_and_partial_payments_remain(self):
        user=self.finance()
        row=self.payment('pool'); self.payment('supervisor'); self.payment('done'); self.invoice()
        for status in ['pool','running','partial']:
            row.status=status;row.save()
            self.assertEqual(self.summary(user)['counts']['finance'], 2)
        row.status='done';row.save()
        self.assertEqual(self.summary(user)['counts']['finance'],1)
        self.assertEqual(self.summary('manager')['counts']['finance'],0)

    def test_invoice_resubmission_uses_latest_review_and_face_version(self):
        user=self.finance(); invoice=self.invoice('rejected')
        self.assertEqual(self.summary(user)['total'],0)
        InvoiceReview.objects.create(ledger=self.ledger, invoice=invoice, result='submitted', reviewed_by_user_id='buyer',
            invoice_snapshot={'faceVersion':1}, created_by_user_id='buyer')
        self.assertEqual(self.summary(user)['total'],1)
        invoice.face_version=2;invoice.save()
        self.assertEqual(self.summary(user)['total'],0)
        invoice.status='pending';invoice.save()
        self.assertEqual(self.summary(user)['total'],1)
        invoice.status='verified';invoice.save()
        self.assertEqual(self.summary(user)['total'],0)

    def test_reminders_are_received_open_and_independent_of_document(self):
        task=self.pending_task()
        row=ReminderTask.objects.create(ledger=self.ledger, task=task, number='REM', node_key='review',
            sender_user_id='buyer',sender_name='采购人',recipient_user_id='manager',recipient_name='主管',created_by_user_id='buyer')
        self.assertEqual(self.summary()['counts']['reminder'],1)
        self.assertEqual(self.summary('buyer')['counts']['reminder'],0)
        self.read();self.read()
        self.assertEqual(self.summary()['total'],2, 'opening is read-only')
        task.status='pending_receive';task.save()
        self.assertEqual(self.summary()['total'],1, 'business approval does not falsely complete a reminder')
        row.status='done';row.save()
        self.assertEqual(self.summary()['total'],0)

    def test_disabled_ledgers_and_no_role_and_effective_proxy(self):
        self.contract()
        self.assertEqual(self.summary('outsider')['total'],0)
        self.assertEqual(self.summary('buyer',actor='manager')['total'],0)
        self.assertEqual(self.summary('manager',actor='buyer')['total'],1)
        self.ledger.enabled=False;self.ledger.save()
        self.assertEqual(self.summary()['total'],0)
        self.api('get','pending-items/summary',user='',status=401)

    def test_stable_pagination_search_and_global_counts(self):
        self.contract(lines=30)
        for _ in range(24):self.payment()
        first=self.read(page=1);second=self.read(page=2)
        self.assertEqual((first['total'],len(first['items']),len(second['items'])),(25,20,5))
        self.assertFalse({x['id'] for x in first['items']}&{x['id'] for x in second['items']})
        result=self.read(search='CG-')
        self.assertEqual(result['total'],1);self.assertEqual(result['summary']['total'],25)
        self.assertEqual(self.read(category='reminder')['summary']['total'],25)
        self.assertEqual(self.read(page=100)['page'],2)
        for params in [{'page':0},{'pageSize':21},{'category':'unknown'}]:
            self.api('get','pending-items?'+urlencode(params),status=400)

    def test_query_is_bounded_read_only_and_does_not_load_business_payloads(self):
        self.pending_task();self.contract(lines=40);self.payment()
        with CaptureQueriesContext(connection) as small:self.read()
        for _ in range(30):self.payment()
        with CaptureQueriesContext(connection) as large:self.read()
        self.assertLessEqual(len(large),len(small)+1)
        for query in large:
            sql=query['sql'].lower()
            self.assertNotIn('warehouse_',sql);self.assertNotIn('bom_',sql)
            self.assertNotIn('"header"',sql);self.assertNotIn('"target_date_snapshot"',sql)
            self.assertTrue(sql.lstrip(' (').startswith(('select','savepoint','release','set local','set_config')), sql)

    def test_real_approval_is_visible_then_removed(self):
        order=self.submitted()
        self.assertEqual(self.read()['total'],1)
        self.api('post',f"purchases/{order['id']}/review",{'expectedVersion':order['version'],
            'contractId':order['generatedContractId'],'decision':'approve'})
        self.assertEqual(self.summary()['total'],0)

    def test_bootstrap_capability(self):
        self.assertTrue(self.api('get','bootstrap')['access']['features']['floatingPendingInbox'])


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL consistent read')
class PendingSnapshotTests(ProcurementMixin, TransactionTestCase):
    def test_concurrent_completion_keeps_list_and_counts_in_one_read_snapshot(self):
        from ..pending_items import read, snapshot, Filters
        task_id = self.demand()['taskIds'][0]
        ctx = self.ctx()
        params = Filters(data={})
        params.is_valid(raise_exception=True)
        def complete():
            close_old_connections()
            try:
                task = self.task(task_id)
                self.api('post', f'tasks/{task_id}/review', {'expectedVersion':task['version'],
                    'sourceSignature':task['sourceSignature'], 'decision':'return', 'note':'隔离并发核验'})
            finally:
                close_old_connections()
        with snapshot():
            self.assertEqual(read(ctx)['total'], 1)
            with connection.cursor() as cursor:
                cursor.execute('SHOW transaction_read_only')
                self.assertEqual(cursor.fetchone()[0], 'on')
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(complete).result(timeout=20)
            result = read(ctx, params.validated_data)
            self.assertEqual((result['total'], result['summary']['total'], len(result['items'])), (1,1,1))
        self.assertEqual(read(ctx)['total'], 0)
