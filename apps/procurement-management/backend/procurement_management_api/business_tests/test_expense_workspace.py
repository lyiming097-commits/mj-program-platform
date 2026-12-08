from decimal import Decimal
from uuid import uuid4
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.test import TestCase, TransactionTestCase
from .base import ProcurementMixin
from ..access.models import BusinessRoleRule
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseAllocation
from ..tasks.models import TaskProduct
from ..settlement.models import PurchaseExpense, ExpenseBusinessLink, ExpenseCostVersion, ExpenseCostLine
from ..settlement.expense_workspace import cost_complete


class ExpenseWorkspaceTests(ProcurementMixin, TestCase):
    def setUp(self):
        super().setUp()
        BusinessRoleRule.objects.filter(target_id='finance').update(role='finance')

    def cmd(self, **values):
        return {'operationId':str(uuid4()), 'flowVersion':3, **values}

    def source(self, product=None, kind='purchase', value='30.000001'):
        product = product or TaskProduct.objects.filter(task_id=self.approved_task()['id']).first()
        order = PurchaseOrder.objects.create(ledger=self.ledger, number=f'DOC-{uuid4()}', kind=kind,
            purpose='task', status='draft', supplier_profile=self.profile, buyer_user_id='buyer',
            required_date=timezone.localdate(), created_by_user_id='manager')
        line = PurchaseOrderLine.objects.create(ledger=self.ledger, order=order, line_no=1, item=self.item,
            item_code=self.item.code, item_name=self.item.name, unit=self.item.unit, quantity='3',
            unit_price='10', line_amount=value, required_date=timezone.localdate(), created_by_user_id='manager')
        PurchaseAllocation.objects.create(ledger=self.ledger, order=order, order_line=line, task=product.task,
            task_product=product, quantity='3', allocation_kind='task', created_by_user_id='manager')
        return order, product

    def expense_body(self, **extra):
        return self.cmd(ledgerId=str(self.ledger.pk), category='运输费用', issuerName='', payeeName='实际收款方',
            amount='10.000001', registeredDate=timezone.localdate().isoformat(), occurredDate=timezone.localdate().isoformat(),
            ownerUserId='buyer', invoiceRegistrationStatus='received', businessLinks=[], **extra)

    def test_task_candidates_filter_shared_document_by_real_product_allocation(self):
        order, one = self.source()
        _, two = self.source()
        # The same purchase document has formal allocations to two tasks.
        PurchaseAllocation.objects.create(ledger=self.ledger, order=order, order_line=order.lines.get(),
            task=two.task, task_product=two, quantity='1', allocation_kind='task', created_by_user_id='manager')
        result = self.api('get', f'settlement/expense-business-products?ledgerId={self.ledger.pk}&taskId={one.task_id}&pageSize=20')
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['items'][0]['taskProductId'], str(one.pk))
        self.assertEqual(result['items'][0]['purchaseOrderId'], str(order.pk))
        all_rows = self.api('get', f'settlement/expense-business-products?ledgerId={self.ledger.pk}&pageSize=20')
        self.assertEqual(all_rows['total'], 3)

    def test_task_candidate_filter_empty_and_invalid_do_not_expand_scope(self):
        self.source()
        result = self.api('get', f'settlement/expense-business-products?ledgerId={self.ledger.pk}&taskId={uuid4()}&pageSize=20')
        self.assertEqual(result['total'], 0)
        self.api('get', 'settlement/expense-business-products?taskId=all', status=400)

    def test_atomic_sources_deduplicate_products_and_allow_unordered_documents(self):
        one, product = self.source(); two, _ = self.source(product, kind='outsource', value='60.000002')
        body = self.expense_body();body['businessLinks']=[{'purchaseOrderId':str(o.pk), 'taskProductId':str(product.pk)} for o in (one,two)]
        created = self.api('post','settlement/expenses',body,status=201)['item']
        repeated = self.api('post','settlement/expenses',body,status=201)['item']
        self.assertEqual(created,repeated); self.assertEqual(PurchaseExpense.objects.count(),1)
        row = PurchaseExpense.objects.get(pk=created['id'])
        self.assertEqual(row.business_links.count(),2);self.assertEqual(row.beneficiaries.count(),1)
        self.assertEqual(row.beneficiaries.get().business_amount,Decimal('90.000003'))
        result=self.api('get',f'settlement/expense-business-products?ledgerId={self.ledger.pk}&pageSize=20')
        self.assertEqual(result['total'],2);self.assertEqual({x['businessType'] for x in result['items']},{'purchase','outsource'})
        detail=self.api('get',f'settlement/v3-details/expenses/{row.pk}')['item']
        self.assertEqual(detail['invoiceRegistrationStatus'],'received');self.assertEqual(detail['invoiceStatus'],'待补原件')
        body=self.cmd(method='equal',targetAmount='0.000007',taskProductIds=[str(product.pk)],reason='部分确认',expectedVersion=int(created['version']))
        self.api('post',f'settlement/expenses/{row.pk}/product-costs',body)
        row.refresh_from_db();self.assertFalse(cost_complete(row))
        from ..tasks.models import TaskFlowState
        from ..tasks.archive_checks import evaluate
        from ..tasks.closeout_costs import expense_cost
        flow, _ = TaskFlowState.objects.get_or_create(task=product.task,
            defaults={'ledger':self.ledger, 'created_by_user_id':'manager'})
        flow.expense_confirmed_at=timezone.now();flow.save()
        self.assertFalse(next(x for x in evaluate(product.task) if x['key']=='采购辅助费用')['done'])
        self.assertEqual(expense_cost(product.task,row,[]),Decimal('.000007'))
        line=ExpenseCostLine.objects.get(cost_version__expense=row)
        business=line.source_snapshot['businessAllocations']
        self.assertEqual(sum((Decimal(x['amount']) for x in business),Decimal(0)),Decimal('.000007'))
        self.assertEqual(sorted(Decimal(x['amount']) for x in business),[Decimal('.000002'),Decimal('.000005')])
        page=self.api('get','settlement/v3/expenses?pageSize=20')
        self.assertEqual(page['items'][0]['costStatus'],'partial')
        self.assertEqual(page['summary']['pendingCost'],'9.999994')
        self.assertIn(one.number,page['items'][0]['sourceNumbers'])
        second=self.cmd(method='equal',targetAmount='10.000001',reason='完整替换',expectedVersion=row.row_version)
        self.api('post',f'settlement/expenses/{row.pk}/product-costs',second)
        row.refresh_from_db();self.assertTrue(cost_complete(row))
        self.assertTrue(next(x for x in evaluate(product.task) if x['key']=='采购辅助费用')['done'])
        self.assertEqual(expense_cost(product.task,row,[]),Decimal('10.000001'))
        self.assertEqual(ExpenseCostVersion.objects.filter(expense=row).count(),2)
        self.assertEqual(sum((x.amount for x in ExpenseCostLine.objects.filter(cost_version__expense=row,cost_version__version=row.cost_version)),Decimal(0)),row.amount)

    def test_zero_business_values_split_equally_without_duplicating_product_basis(self):
        one,product=self.source(value='0');two,_=self.source(product,kind='outsource',value='0')
        body=self.expense_body();body['businessLinks']=[{'purchaseOrderId':str(o.pk),'taskProductId':str(product.pk)} for o in (one,two)]
        created=self.api('post','settlement/expenses',body,status=201)['item'];row=PurchaseExpense.objects.get(pk=created['id'])
        self.api('post',f'settlement/expenses/{row.pk}/product-costs',self.cmd(method='quantity',targetAmount='0.000007',reason='零货值平均业务份额',expectedVersion=row.row_version))
        line=ExpenseCostLine.objects.get(cost_version__expense=row)
        self.assertEqual(line.basis,product.quantity)
        shares=line.source_snapshot['businessAllocations']
        self.assertEqual(sorted(Decimal(x['amount']) for x in shares),[Decimal('.000003'),Decimal('.000004')])
        self.assertEqual(sum((Decimal(x['amount']) for x in shares),Decimal(0)),line.amount)

    def test_pending_source_invalid_source_rolls_back_and_permissions(self):
        body=self.expense_body();self.api('post','settlement/expenses',body,user='finance',status=403)
        self.api('get','settlement/expense-business-products',user='unassigned',status=403)
        self.api('post','settlement/expenses',body,user='unassigned',status=403)
        body['businessLinks']=[{'purchaseOrderId':str(uuid4()),'taskProductId':str(uuid4())}]
        self.api('post','settlement/expenses',body,status=400);self.assertFalse(PurchaseExpense.objects.exists())
        body=self.expense_body();created=self.api('post','settlement/expenses',body,status=201)['item']
        self.assertEqual(ExpenseBusinessLink.objects.count(),0)
        row=PurchaseExpense.objects.get(pk=created['id']);self.assertFalse(row.beneficiaries.exists())
        self.api('post',f'settlement/expenses/{row.pk}/product-costs',self.cmd(method='equal',reason='无来源',expectedVersion=row.row_version),status=400)
        self.assertFalse(row.cost_versions.exists())

    def test_partial_product_version_replaces_previous_and_old_client_preserves_links(self):
        one,p1=self.source();two,p2=self.source()
        body=self.expense_body();body['businessLinks']=[{'purchaseOrderId':str(o.pk),'taskProductId':str(p.pk)} for o,p in [(one,p1),(two,p2)]]
        created=self.api('post','settlement/expenses',body,status=201)['item'];row=PurchaseExpense.objects.get(pk=created['id'])
        for product,target in [(p1,'2.000001'),(p2,'3.000001')]:
            self.api('post',f'settlement/expenses/{row.pk}/product-costs',self.cmd(method='equal',reason='替换分摊',targetAmount=target,taskProductIds=[str(product.pk)],expectedVersion=row.row_version))
            row.refresh_from_db()
        current=row.cost_versions.get(version=row.cost_version)
        self.assertEqual(current.lines.get().task_product_id,p2.pk);self.assertEqual(current.lines.get().amount,Decimal('3.000001'))
        body.pop('businessLinks');body.pop('invoiceRegistrationStatus');body.update(expectedVersion=row.row_version,operationId=str(uuid4()))
        self.api('put',f'settlement/expenses/{row.pk}',body);row.refresh_from_db()
        self.assertEqual(row.invoice_registration_status,'received');self.assertEqual(row.business_links.count(),2)
        self.assertEqual(row.cost_version,2)
        body.update(operationId=str(uuid4()),expectedVersion=row.row_version,businessLinks=[])
        self.api('put',f'settlement/expenses/{row.pk}',body,status=400)
        self.assertEqual(row.business_links.count(),2)

    def test_list_readonly_queries_do_not_grow_per_row_and_manual_date(self):
        order,product=self.source()
        for _ in range(3):
            body=self.expense_body();body.update(businessLinks=[{'purchaseOrderId':str(order.pk),'taskProductId':str(product.pk)}],plannedDate=self.due,plannedDateManual=True)
            self.api('post','settlement/expenses',body,status=201)
        with CaptureQueriesContext(connection) as capture:
            result=self.api('get','settlement/v3/expenses?pageSize=20')
        self.assertFalse(any(q['sql'].lstrip().startswith(('INSERT','UPDATE','DELETE')) for q in capture))
        self.assertLess(len(capture),25)
        self.assertEqual(result['items'][0]['plannedDate'],self.due)

    def test_manual_business_amounts_sum_to_product_and_historical_versions_remain(self):
        one,product=self.source();two,_=self.source(product,kind='outsource')
        body=self.expense_body();body['businessLinks']=[{'purchaseOrderId':str(o.pk),'taskProductId':str(product.pk)} for o in (one,two)]
        result=self.api('post','settlement/expenses',body,status=201)['item'];row=PurchaseExpense.objects.get(pk=result['id'])
        payload=self.cmd(method='manual',targetAmount='0.000007',taskProductIds=[str(product.pk)],reason='手动业务金额',expectedVersion=row.row_version,
            businessItems=[{'purchaseOrderId':str(one.pk),'taskProductId':str(product.pk),'amount':'0.000001'},
                {'purchaseOrderId':str(two.pk),'taskProductId':str(product.pk),'amount':'0.000006'}])
        self.api('post',f'settlement/expenses/{row.pk}/product-costs',payload)
        line=ExpenseCostLine.objects.get(cost_version__expense=row)
        shares={x['purchaseOrderId']:x['amount'] for x in line.source_snapshot['businessAllocations']}
        self.assertEqual(shares[str(one.pk)],'0.000001');self.assertEqual(shares[str(two.pk)],'0.000006')
        row.refresh_from_db();payload.update(expectedVersion=row.row_version,operationId=str(uuid4()),targetAmount='0.000008')
        self.api('post',f'settlement/expenses/{row.pk}/product-costs',payload,status=400)
        self.assertEqual(ExpenseCostVersion.objects.filter(expense=row).count(),1)

    def test_paged_candidates_no_overlap_and_cross_ledger_rejected(self):
        from ..models import Ledger
        one,product=self.source()
        for _ in range(21):self.source(product)
        first=self.api('get',f'settlement/expense-business-products?ledgerId={self.ledger.pk}&pageSize=20&page=1')
        second=self.api('get',f'settlement/expense-business-products?ledgerId={self.ledger.pk}&pageSize=20&page=2')
        self.assertEqual(first['total'],22);self.assertEqual(len(first['items']),20);self.assertEqual(len(second['items']),2)
        self.assertFalse({x['key'] for x in first['items']}&{x['key'] for x in second['items']})
        other=Ledger.objects.create(name='另一个隔离账套',code='EXP-OTHER',created_by_user_id='manager')
        body=self.expense_body();body['ledgerId']=str(other.pk);body['businessLinks']=[{'purchaseOrderId':str(one.pk),'taskProductId':str(product.pk)}]
        self.api('post','settlement/expenses',body,status=400);self.assertFalse(PurchaseExpense.objects.exists())

    def test_invoice_declaration_does_not_waive_evidence_and_protected_payment_fields(self):
        body=self.expense_body();body['invoiceRegistrationStatus']='unneeded'
        result=self.api('post','settlement/expenses',body,status=201)['item'];row=PurchaseExpense.objects.get(pk=result['id'])
        self.assertEqual(self.api('get',f'settlement/v3-details/expenses/{row.pk}')['item']['missingInvoice'],'10.000001')
        body.update(expectedVersion=row.row_version,operationId=str(uuid4()),invoiceLater=True,invoiceDueDate=None,invoiceLaterReason='',invoiceOwnerUserId='')
        self.api('put',f'settlement/expenses/{row.pk}',body,status=400)
        row.refresh_from_db();self.assertFalse(row.invoice_later)


class ExpenseWorkspaceConcurrencyTests(ProcurementMixin, TransactionTestCase):
    cmd=ExpenseWorkspaceTests.cmd
    source=ExpenseWorkspaceTests.source
    expense_body=ExpenseWorkspaceTests.expense_body

    def ctx(self):
        from .base import organization
        from ..access.queries import AccessContext
        departments,employees,revision=organization()
        return AccessContext('manager','manager',False,False,frozenset({'admin'}),departments,employees,revision)

    def parallel(self, row, bodies):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import close_old_connections
        from ..settlement.v3_inputs import CostInput
        from ..settlement.services import execute, expense_for
        from ..settlement.v3_expenses import confirm
        from ..shared.errors import DomainError
        barrier=Barrier(len(bodies))
        def work(body):
            close_old_connections()
            try:
                serializer=CostInput(data=body);serializer.is_valid(raise_exception=True);data=serializer.validated_data
                barrier.wait(timeout=5)
                return execute(self.ctx(), row.ledger_id, data['operationId'], data,
                    lambda:confirm(self.ctx(),expense_for(self.ctx(),row.pk,lock=True),data))
            except DomainError as error:
                return {'error':error.code}
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=len(bodies)) as pool:
            return list(pool.map(work,bodies))

    def test_concurrent_cost_versions_reject_stale_writer_and_replay_once(self):
        one,product=self.source()
        body=self.expense_body();body['businessLinks']=[{'purchaseOrderId':str(one.pk),'taskProductId':str(product.pk)}]
        result=self.api('post','settlement/expenses',body,status=201)['item'];row=PurchaseExpense.objects.get(pk=result['id'])
        first=self.cmd(method='equal',targetAmount='1.000001',reason='并发一',expectedVersion=row.row_version)
        second=self.cmd(method='equal',targetAmount='2.000001',reason='并发二',expectedVersion=row.row_version)
        results=self.parallel(row,[first,second]);self.assertEqual(sum('id' in x for x in results),1,results)
        self.assertEqual(row.cost_versions.count(),1)
        row.refresh_from_db();repeat=self.cmd(method='equal',targetAmount='3.000001',reason='同一操作重试',expectedVersion=row.row_version)
        results=self.parallel(row,[repeat,repeat]);self.assertEqual(results[0]['id'],results[1]['id'])
        self.assertEqual(row.cost_versions.count(),2)

    def test_cost_history_export_is_expense_scoped_and_preserves_source_breakdown(self):
        import tempfile,csv,io
        from unittest.mock import patch
        from django.test import override_settings
        from ..settlement.models import SettlementJob
        from ..settlement.v3_jobs import export,output_path
        one,product=self.source()
        body=self.expense_body();body['businessLinks']=[{'purchaseOrderId':str(one.pk),'taskProductId':str(product.pk)}]
        result=self.api('post','settlement/expenses',body,status=201)['item'];row=PurchaseExpense.objects.get(pk=result['id'])
        self.parallel(row,[self.cmd(method='equal',reason='导出记录',expectedVersion=row.row_version)])
        job=SettlementJob.objects.create(ledger=self.ledger,kind='export',requester_user_id='manager',
            payload={'view':'cost-history','filters':{'expenseId':str(row.pk)}},created_by_user_id='manager')
        with tempfile.TemporaryDirectory(prefix='expense-export-') as directory,override_settings(MEDIA_ROOT=directory),patch('procurement_management_api.settlement.v3_jobs.export_context',return_value=self.ctx()):
            result=export(job)
            content=output_path(result['storageKey']).read_text(encoding='utf-8-sig')
            self.assertIn(one.number,content);self.assertIn('FP-',content)
            self.assertEqual(len(list(csv.reader(io.StringIO(content)))),2)
        self.assertFalse(connection.in_atomic_block)
