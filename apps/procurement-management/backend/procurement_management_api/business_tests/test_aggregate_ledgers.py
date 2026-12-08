import csv
import io
from django.test import TestCase
from .base import ProcurementMixin
from ..tasks.models import ProcurementTask, TaskProduct
from ..catalogs.models import Ledger


class AggregateLedgerTests(ProcurementMixin, TestCase):
    def seed(self):
        tasks=[]
        for ledger in [self.ledger,self.other]:
            task=ProcurementTask.objects.create(ledger=ledger,number='TOTAL-'+ledger.code,title='总账套核验',owner_user_id='buyer',created_by_user_id='manager')
            for line in [1,2]:
                TaskProduct.objects.create(ledger=ledger,task=task,line_no=line,item=self.item,item_code=self.item.code,item_name=self.item.name,unit='件',quantity=1,supply='make',created_by_user_id='manager')
            tasks.append(task)
        return tasks

    def test_workflow_ledger_identity_filter_search_options_and_export(self):
        self.seed()
        body={'mode':'workflow'}
        data=self.api('post','workbench/query',body)
        self.assertEqual(data['total'],2)
        self.assertEqual({row['ledgerId'] for row in data['items']},{str(self.ledger.pk),str(self.other.pk)})
        for row in data['items']:
            self.assertTrue(row['ledgerName'])
            self.assertEqual(row['task']['ledgerId'],row['ledgerId'])
        filtered=self.api('post','workbench/query',{**body,'filters':{'ledgerId':[str(self.other.pk)]}})
        self.assertEqual(filtered['total'],1)
        self.assertEqual(filtered['items'][0]['ledgerName'],self.other.name)
        found=self.api('post','workbench/query',{**body,'q':self.other.name})
        self.assertEqual(found['total'],1)
        options=self.api('post','workbench/filter-options',{**body,'field':'ledgerId'})
        self.assertEqual({row['value']:row['label'] for row in options['items']},{str(self.ledger.pk):self.ledger.name,str(self.other.pk):self.other.name})
        from .base import PREFIX
        request=self.factory.post(PREFIX+'workbench/export',{**body,'columns':['ledgerName','taskId']},format='json')
        request.auth_user_id=request.auth_actor_user_id='manager'
        from django.urls import resolve
        match=resolve(request.path)
        response=match.func(request,**match.kwargs)
        content=b''.join(response.streaming_content).decode('utf-8-sig')
        exported=list(csv.reader(io.StringIO(content)))
        self.assertEqual(exported[0],['公司账套','订单编号'])
        self.assertEqual(len(exported),5)

    def test_aggregate_workshop_read_and_disabled_writer_guards(self):
        tasks=self.seed()
        from django.utils import timezone
        ProcurementTask.objects.filter(pk__in=[row.pk for row in tasks]).update(status='received',received_at=timezone.now())
        self.other.enabled=False;self.other.save(update_fields=['enabled'])
        from ..access.permissions import require_task_writer
        from ..shared.errors import DomainError
        class Context:
            def require_business(self): pass
        with self.assertRaises(DomainError) as raised:
            require_task_writer(Context(),tasks[1])
        self.assertIn('停用',str(raised.exception))


    def test_disabled_ledgers_reject_new_writes_but_allow_committed_command_retry(self):
        from types import SimpleNamespace
        from uuid import uuid4
        from ..shared.errors import DomainError
        from ..workshops.commands import execute as workshop_execute
        from ..settlement.services import execute as settlement_execute
        context=SimpleNamespace(user_id='buyer')
        called=[]
        def work():
            called.append(True)
            return {'saved':True}
        workshop_data={'operationId':str(uuid4())}
        settlement_id=uuid4()
        self.assertEqual(workshop_execute(context,self.ledger.pk,'aggregate-check',workshop_data,work),{'saved':True})
        self.assertEqual(settlement_execute(context,self.ledger.pk,settlement_id,{},work),{'saved':True})
        self.ledger.enabled=False;self.ledger.save(update_fields=['enabled'])
        self.assertEqual(workshop_execute(context,self.ledger.pk,'aggregate-check',workshop_data,work),{'saved':True})
        self.assertEqual(settlement_execute(context,self.ledger.pk,settlement_id,{},work),{'saved':True})
        with self.assertRaises(DomainError):
            workshop_execute(context,self.ledger.pk,'aggregate-check',{'operationId':str(uuid4())},work)
        with self.assertRaises(DomainError):
            settlement_execute(context,self.ledger.pk,uuid4(),{},work)
        self.assertEqual(len(called),2)
