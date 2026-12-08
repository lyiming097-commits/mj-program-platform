from copy import deepcopy
from uuid import uuid4
from django.test import TestCase
from unittest.mock import patch
from .base import ProcurementMixin
from ..task_handoff.ingress import dispatch
from ..task_handoff.models import ReceivedProductionSheet,ReceivedProductionLine
from ..workshops.models import WorkshopTask
from ..shared.errors import DomainError
from ..shared.services import signature


class ReceivedSheetFixture(ProcurementMixin):
    def setUp(self):
        super().setUp()
        self.setup_received_sheet()

    def setup_received_sheet(self):
        # Foundation is installed by migrations; sample directory is explicit in the fixture.
        self.line={'sheetLineId':str(uuid4()),'sourceId':str(uuid4()),'productId':str(uuid4()),'runId':str(uuid4()),
            'sourceKey':'production:'+str(uuid4()),'lineNo':1,'kind':'production','quantity':'10.000000',
            'item':{'code':self.item.code,'name':self.item.name,'model':'','unit':'件'},
            'product':{'code':self.item.code,'name':self.item.name,'model':'','unit':'件','quantity':'10.000000'},
            'productionNumber':'SCRW-TEST','levelPath':'1.2','dueDate':self.due,'remark':'测试','arrivalDate':None,
            'splitKey':'','runVersion':1,'bomSignature':'a'*64,'materials':[]}
        self.data={'protocolVersion':2,'dispatchId':str(uuid4()),'operationId':str(uuid4()),'sourceApp':'procurement-management',
            'sourceLedgerId':str(uuid4()),'sheetId':str(uuid4()),'kind':'production','sourceVersion':1,'sourceSignature':'b'*64,
            'header':{'number':'X-TEST','documentDate':self.due,'contractName':'合同','orderNumber':'ORDER-TEST','taskId':str(uuid4()),
            'workshop':'wood','leaderUserId':'production','leaderName':'组长','compilerUserId':'manager','compilerName':'编制人',
            'taskType':'standard','purposes':['订单生产'],'notes':''},'lines':[self.line],'actor':{'userId':'manager','actorUserId':'manager'}}

    def receive(self):return dispatch(deepcopy(self.data))


class ReceivedSheetTests(ReceivedSheetFixture,TestCase):
    def test_unconfigured_receiving_directory_is_readonly_and_does_not_hide_receipts(self):
        from rest_framework.test import APIRequestFactory
        from ..production_bridge.views import Internal
        from ..workshops.models import Workshop, WorkshopResource
        WorkshopResource.objects.all().delete()
        from ..workshops.process_models import ProcessDefinition
        ProcessDefinition.objects.all().delete()
        Workshop.objects.all().delete()
        request = APIRequestFactory().post('/', {'operationId': str(uuid4())}, format='json')
        with patch('production_scheduling_api.production_bridge.views.authorize'):
            response = Internal.as_view()(request, action='sheet-directory')
        self.assertEqual(response.status_code, 200)
        entries = response.data['item']['items']
        self.assertEqual({row['code'] for row in entries}, {'sheet','wood','assembly','electronics'})
        self.assertTrue(all(not row['configured'] for row in entries))
        self.assertFalse(Workshop.objects.exists())
        self.receive()
        page = self.api('post','workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
        self.assertEqual(page['total'], 1)
        self.assertEqual(page['items'][0]['pendingPreparationCount'], 1)
        self.assertFalse(WorkshopTask.objects.exists())

    def test_no_route_or_stock_immediately_visible_once(self):
        first=self.receive();self.assertEqual(self.receive(),first)
        self.assertEqual(dispatch({**self.data,'operationId':str(uuid4())}),first)
        page=self.api('post','workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
        self.assertEqual(page['total'],1)
        self.assertEqual(page['items'][0]['pendingPreparationCount'],1)
        self.assertEqual(page['items'][0]['taskCount'],0)
        self.assertFalse(WorkshopTask.objects.exists())
        detail=self.api('get','workshops/aps/production-sheets/production/'+first['sheetId'])['item']
        self.assertTrue(detail['lines'][0]['canPrepare'])

    def test_group_merge_and_cross_sheet_source_rejected_atomically(self):
        first=self.receive();data=deepcopy(self.data)
        data.update(dispatchId=str(uuid4()),operationId=str(uuid4()))
        data['lines'][0].update(sheetLineId=str(uuid4()),sourceId=str(uuid4()),sourceKey='production:'+str(uuid4()),lineNo=2)
        self.assertEqual(dispatch(data)['sheetId'],first['sheetId'])
        collision=deepcopy(data);collision.update(sheetId=str(uuid4()),dispatchId=str(uuid4()),operationId=str(uuid4()))
        with self.assertRaises(DomainError):dispatch(collision)
        self.assertEqual(ReceivedProductionSheet.objects.count(),1)
        self.assertEqual(ReceivedProductionLine.objects.count(),2)

    def test_mismatched_frozen_header_rejected(self):
        self.receive();data=deepcopy(self.data);data.update(dispatchId=str(uuid4()),operationId=str(uuid4()))
        data['header']['notes']='changed'
        with self.assertRaises(DomainError):dispatch(data)

    def test_prepare_creates_one_execution_hidden_internal_sheet(self):
        self.receive();line=ReceivedProductionLine.objects.get()
        context=self.api('get',f'received-task-sheets/lines/{line.pk}/prepare')['item']
        self.assertFalse(context['route']['canIssue'])
        body={'operationId':str(uuid4()),'expectedVersion':context['version'],'steps':[{'processCode':'wood'}],'materials':[]}
        result=self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',body)['item']
        self.assertEqual(self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',body)['item'],result)
        self.assertEqual(WorkshopTask.objects.count(),1)
        self.assertFalse(WorkshopTask.objects.get().completed_quantity)
        page=self.api('post','workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
        self.assertEqual(page['total'],1)
        self.assertEqual(page['items'][0]['pendingRegistrationCount'],1)
        from ..production_bridge.execution import refresh
        with patch('production_scheduling_api.production_bridge.delivery.call',side_effect=RuntimeError('offline')):
            with self.assertRaises(DomainError):refresh(WorkshopTask.objects.get(),uuid4())

    def test_failed_prepare_rolls_back_all_execution_and_source(self):
        self.receive();line=ReceivedProductionLine.objects.get()
        body={'operationId':str(uuid4()),'expectedVersion':1,'steps':[],'materials':[]}
        self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',body,status=400)
        self.assertFalse(WorkshopTask.objects.exists())
        self.assertFalse(line.batch_id)

    def test_withdraw_requires_version_and_releases_only_after_finalize(self):
        result=self.receive()
        status=dispatch({'operationId':str(uuid4()),'dispatchId':self.data['dispatchId']},'sheet-status')
        prepare={'operationId':str(uuid4()),'dispatchId':self.data['dispatchId'],'expectedState':status,'reason':'修改','actor':{'userId':'manager'}}
        dispatch(prepare,'sheet-withdraw-prepare')
        self.assertTrue(ReceivedProductionLine.objects.get().active)
        data={'operationId':str(uuid4()),'dispatchId':self.data['dispatchId'],'prepareOperationId':prepare['operationId'],'materialProof':True}
        dispatch(data,'sheet-withdraw-finalize');self.assertFalse(ReceivedProductionLine.objects.get().active)
        page=self.api('post','workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
        self.assertEqual(page['total'],0)

    def test_roles_and_proxy_reauthorized(self):
        result=self.receive()
        self.api('post','workshops/aps/production-sheets/query',{'page':1,'pageSize':20},user='outsider',status=403)
        self.api('post','workshops/aps/production-sheets/query',{'page':1,'pageSize':20},actor='manager2')

    def test_invalid_second_line_rolls_back_receipt(self):
        data=deepcopy(self.data);other=deepcopy(self.line);other['sheetLineId']=str(uuid4());other['quantity']='NaN';data['lines'].append(other)
        with self.assertRaises(DomainError):dispatch(data)
        self.assertFalse(ReceivedProductionSheet.objects.exists())

    def test_assembly_received_without_group_then_prepared_on_production(self):
        from ..workshops.models import Workshop,WorkshopResource
        self.data['kind']='assembly';self.data['header']['workshop']='assembly';self.data['lines'][0]['kind']='assembly'
        self.data['lines'][0]['sourceKey']='assembly:'+str(uuid4())
        self.receive();line=ReceivedProductionLine.objects.get()
        context=self.api('get',f'received-task-sheets/lines/{line.pk}/prepare')['item']
        self.assertFalse(context['route']['canIssue'])  # No implicit assembly route.
        group=WorkshopResource.objects.create(ledger=self.ledger,workshop=Workshop.objects.get(ledger=self.ledger,code='assembly'),
            name='隔离装配小组',staff=1,enabled=True,created_by_user_id='manager')
        body={'operationId':str(uuid4()),'expectedVersion':context['version'],'steps':[{'processCode':'assembly'}],
              'materials':[],'groupId':str(group.pk)}
        self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',body)
        self.assertIsNotNone(WorkshopTask.objects.get().assembly_line_id)
        page=self.api('post','workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
        self.assertEqual(page['total'],1)
        self.assertEqual(page['items'][0]['kind'],'assembly')

    def test_withdraw_prepared_and_resubmit_preserves_original_number(self):
        self.test_prepare_creates_one_execution_hidden_internal_sheet()
        state=dispatch({'operationId':str(uuid4()),'dispatchId':self.data['dispatchId']},'sheet-status')
        prepare={'operationId':str(uuid4()),'dispatchId':self.data['dispatchId'],'expectedState':state,'reason':'重编','actor':{'userId':'manager'}}
        dispatch(prepare,'sheet-withdraw-prepare')
        dispatch({'operationId':str(uuid4()),'dispatchId':self.data['dispatchId'],'prepareOperationId':prepare['operationId'],'materialProof':True},'sheet-withdraw-finalize')
        self.data.update(operationId=str(uuid4()),dispatchId=str(uuid4()),sourceVersion=2)
        self.receive();line=ReceivedProductionLine.objects.get(active=True)
        context=self.api('get',f'received-task-sheets/lines/{line.pk}/prepare')['item']
        self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',{'operationId':str(uuid4()),'expectedVersion':context['version'],
            'steps':[{'processCode':'wood'}],'materials':[]})
        self.assertEqual(WorkshopTask.objects.exclude(status='cancelled').count(),1)
        page=self.api('post','workshops/aps/production-sheets/query',{'page':1,'pageSize':20})
        self.assertEqual(page['items'][0]['number'],'X-TEST')
        self.assertEqual(page['total'],1)

    def test_filters_pagination_and_detail_cover_received_documents(self):
        self.receive()
        for filters,count in [({'q':'ORDER-TEST'},1),({'q':'missing'},0),({'workshop':'sheet'},0),({'dueStart':self.due},1),({'sort':'due'},1)]:
            page=self.api('post','workshops/aps/production-sheets/query',{'page':1,'pageSize':20,**filters})
            self.assertEqual(page['total'],count)
        line=ReceivedProductionLine.objects.get()
        self.api('post',f'received-task-sheets/lines/{line.pk}/prepare',{'operationId':str(uuid4()),'expectedVersion':1,
            'steps':[{'processCode':'wood'}],'materials':[]})
        sheet=ReceivedProductionSheet.objects.get()
        result=self.api('get',f'workshops/aps/production-sheets/production/{sheet.pk}')['item']
        self.assertEqual(len(result['lines'][0]['executions']),1)

    def test_existing_source_only_sync_reuses_product(self):
        from ..task_handoff.preparation import source_payload
        from ..production_bridge.ingress import source_context
        from ..production_bridge.models import ProductionSourceBinding
        from ..tasks.models import SourceProduct
        self.receive();row=ReceivedProductionLine.objects.get();source=source_payload(row)
        source_context({'sourceApp':'procurement-management','externalId':'historical-source-only',
            'sourceRevision':1,'sourceSignature':signature(source),'payload':source})
        product=ProductionSourceBinding.objects.get(external_id='historical-source-only').product_id
        self.api('post',f'received-task-sheets/lines/{row.pk}/prepare',{'operationId':str(uuid4()),
            'expectedVersion':1,'steps':[{'processCode':'wood'}],'materials':[]})
        bindings=ProductionSourceBinding.objects.filter(product_id=product)
        self.assertEqual(bindings.count(),2);self.assertEqual(SourceProduct.objects.count(),1)
        self.assertEqual(WorkshopTask.objects.count(),1)

    def test_withdrawn_source_only_history_is_never_reactivated(self):
        from ..task_handoff.preparation import source_payload
        from ..production_bridge.ingress import source_context
        from ..production_bridge.models import ProductionSourceBinding
        from ..tasks.models import SourceProduct
        self.receive();row=ReceivedProductionLine.objects.get();source=source_payload(row)
        source_context({'sourceApp':'procurement-management','externalId':'withdrawn-source-only',
            'sourceRevision':1,'sourceSignature':signature(source),'payload':source})
        old=ProductionSourceBinding.objects.select_related('product__task').get(external_id='withdrawn-source-only')
        old.product.task.status='cancelled';old.product.task.save()
        self.api('post',f'received-task-sheets/lines/{row.pk}/prepare',{'operationId':str(uuid4()),
            'expectedVersion':1,'steps':[{'processCode':'wood'}],'materials':[]})
        old.product.task.refresh_from_db();self.assertEqual(old.product.task.status,'cancelled')
        self.assertEqual(SourceProduct.objects.count(),2)
