from copy import deepcopy
from uuid import uuid4
from unittest.mock import Mock, patch
from datetime import timedelta
from django.utils import timezone

from .base import ProcurementTests
from ..warehouse.collaboration_models import WarehousePublication, WarehouseMessage
from ..warehouse.feedback import receive_feedback
from ..warehouse.publications import source_payload
from ..warehouse.models import WarehouseFeedback
from ..purchases.models import ReturnRequest
from ..shared.errors import DomainError


class WarehouseCollaborationTests(ProcurementTests):
    def dispatch(self, order, **overrides):
        payload = {'key':str(uuid4()), 'items':[{'orderId':order['id'], 'expectedVersion':order['version'],
            'contractId':order['orderedContractId'], 'lineIds':[order['lines'][0]['id']]}]}
        payload.update(overrides)
        return self.api('post', 'purchases/warehouse-dispatches', payload, user='buyer'), payload

    def test_real_approval_and_order_required_then_idempotent_dispatch(self):
        order = self.purchase()
        payload = {'key':str(uuid4()), 'items':[{'orderId':order['id'], 'expectedVersion':order['version'],
            'contractId':None, 'lineIds':[order['lines'][0]['id']]}]}
        self.api('post', 'purchases/warehouse-dispatches', payload, user='buyer', status=409)
        self.assertFalse(WarehousePublication.objects.exists())
        order = self.ordered()
        first, payload = self.dispatch(order)
        replay = self.api('post', 'purchases/warehouse-dispatches', payload, user='buyer')
        self.assertEqual(first, replay)
        changed = deepcopy(payload); changed['items'][0]['lineIds'] = []
        self.api('post', 'purchases/warehouse-dispatches', changed, user='buyer', status=409)
        self.assertEqual(WarehousePublication.objects.count(), 1)
        source = source_payload(WarehousePublication.objects.get())
        self.assertTrue(source['active'])
        self.assertEqual([x['id'] for x in source['lines']], payload['items'][0]['lineIds'])
        self.assertEqual(source['supplierName'], self.profile.supplier.name)

    def test_receipt_versions_precision_qc_vs_posting_and_return_deduplication(self):
        from django.utils import timezone
        order = self.ordered(); self.dispatch(order)
        line_id = order['lines'][0]['id']
        common = {'orderId':order['id'], 'ledgerId':str(self.ledger.pk), 'companyId':'1'}
        receive_feedback({'kind':'ack', 'key':order['id'], 'revision':1, 'payload':{**common, 'status':'ready'}})
        payload = {**common, 'orderLineId':line_id, 'asOf':timezone.now().isoformat(),
            'registeredQuantity':'5.123456', 'receivedQuantity':'5.123456', 'inspectedQuantity':'5.123456',
            'acceptedQuantity':'4.123456', 'rejectedQuantity':'1.000000', 'postedQuantity':'0.000000',
            'returnedPostedQuantity':'0.000000', 'returnedUnpostedQuantity':'0.000000'}
        msg = {'kind':'receipt', 'key':line_id, 'revision':1, 'payload':payload}
        receive_feedback(msg); receive_feedback(msg)
        self.assertEqual(WarehouseFeedback.objects.count(), 1)
        self.assertEqual(str(WarehouseFeedback.objects.get().qualified_quantity), '0.000000')
        next_payload = {**payload, 'postedQuantity':'4.123456'}
        receive_feedback({**msg, 'revision':2, 'payload':next_payload})
        self.assertEqual(receive_feedback(msg)['result'], 'replayed')
        ret = {**common, 'orderLineId':line_id, 'returnLineId':'wh-return-1', 'returnType':'入库后退货',
               'status':'已下推', 'quantity':'2.123456'}
        receive_feedback({'kind':'return', 'key':'wh-return-1', 'revision':1, 'payload':ret})
        receive_feedback({'kind':'return', 'key':'wh-return-1', 'revision':2, 'payload':{**ret, 'status':'已退回'}})
        self.assertEqual(ReturnRequest.objects.count(), 1)
        self.assertEqual(ReturnRequest.objects.get().status, 'requested')
        self.assertEqual(ReturnRequest.objects.get().warehouse_return_snapshot['status'], '已退回')
        self.assertEqual(WarehouseMessage.objects.filter(kind='return').count(), 2)

    def test_batch_failure_rolls_back_publications(self):
        order = self.ordered(); bad = self.purchase()
        rows = [{'orderId':x['id'], 'expectedVersion':x['version'], 'contractId':x.get('orderedContractId'),
            'lineIds':[x['lines'][0]['id']]} for x in [order,bad]]
        self.api('post', 'purchases/warehouse-dispatches', {'key':str(uuid4()), 'items':rows}, user='buyer', status=409)
        self.assertFalse(WarehousePublication.objects.exists())

    def fact(self,kind='purchase'):
        if kind=='purchase':
            order=self.ordered();self.dispatch(order)
        else:
            order=self.api('post','purchases',self.purchase_payload(kind='outsource'),user='buyer',status=201)['item']
            order=self.submitted(order)
            order=self.api('post',f"purchases/{order['id']}/review",{'expectedVersion':order['version'],'contractId':order['generatedContractId'],'decision':'approve'})['item']
            order=self.api('post',f"purchases/{order['id']}/order",{'expectedVersion':order['version'],'contractId':order['generatedContractId']},user='buyer')['item']
        common={'orderId':order['id'],'ledgerId':str(self.ledger.pk),'companyId':'1'}
        receive_feedback({'kind':'ack','key':order['id'],'revision':1,'payload':{**common,'status':'ready'}})
        payload={**common,'orderLineId':order['lines'][0]['id'],'asOf':timezone.now().isoformat(),
            **{key:'0.000000' for key in ('registeredQuantity','receivedQuantity','inspectedQuantity','acceptedQuantity','rejectedQuantity','postedQuantity','returnedPostedQuantity','returnedUnpostedQuantity')}}
        return order,{'kind':'receipt','key':payload['orderLineId'],'revision':1,'payload':payload}

    def test_outsource_publishes_only_after_real_approval_and_order_without_quality(self):
        order,msg=self.fact('outsource')
        publication=WarehousePublication.objects.get(order_id=order['id'])
        self.assertTrue(source_payload(publication)['active'])
        self.assertEqual(publication.line_ids,[order['lines'][0]['id']])
        msg['payload'].update(registeredQuantity='2.123456',receivedQuantity='2.123456',postedQuantity='2.123456')
        receive_feedback(msg)
        current=WarehouseFeedback.objects.get(is_current=True)
        self.assertFalse(current.inspection_required);self.assertEqual(str(current.qualified_quantity),'2.123456')
        invalid=deepcopy(msg);invalid['revision']=2;invalid['payload']['acceptedQuantity']='2.123456'
        with self.assertRaises(DomainError):receive_feedback(invalid)

    def test_receipt_conflicts_old_versions_company_and_decimal_bounds(self):
        _,msg=self.fact()
        msg['revision']=3;msg['payload'].update(registeredQuantity='5.000001',receivedQuantity='5.000001')
        receive_feedback(msg)
        changed=deepcopy(msg);changed['payload']['registeredQuantity']='6.000001'
        with self.assertRaisesRegex(DomainError,'同版本'):receive_feedback(changed)
        older=deepcopy(msg);older['revision']=2
        self.assertEqual(receive_feedback(older)['result'],'ignoredOlder')
        invalid=deepcopy(msg);invalid['revision']=4;invalid['payload']['companyId']='59'
        with self.assertRaises(DomainError):receive_feedback(invalid)
        for amount in ('0.0000001','NaN','10000000000000000','-1'):
            invalid=deepcopy(msg);invalid['revision']=4;invalid['payload']['receivedQuantity']=amount
            with self.assertRaises(DomainError):receive_feedback(invalid)
        self.assertEqual(WarehouseFeedback.objects.count(),1)

    def test_integrated_return_cannot_be_recreated_or_cancelled_in_procurement(self):
        order,msg=self.fact();msg['payload'].update(registeredQuantity='5',receivedQuantity='5',
            inspectedQuantity='5',acceptedQuantity='4',rejectedQuantity='1',postedQuantity='4')
        receive_feedback(msg)
        common={k:msg['payload'][k] for k in ('orderId','ledgerId','companyId','orderLineId')}
        ret={**common,'returnLineId':'ret-unique','returnType':'入库后退货','status':'已下推','quantity':'2.123456'}
        receive_feedback({'kind':'return','key':'ret-unique','revision':1,'payload':ret})
        request=ReturnRequest.objects.get()
        self.api('post',f"purchases/{order['id']}/returns",{'expectedVersion':order['version'],
            'orderLineId':order['lines'][0]['id'],'quantity':'0.1','reason':'不得手工重复申请'},user='buyer',status=409)
        self.api('post',f'purchase-returns/{request.pk}/cancel',{'expectedVersion':request.row_version,'note':'不可撤销仓储依据'},user='buyer',status=409)
        request.refresh_from_db();self.assertEqual(request.status,'requested')

    def test_return_draft_does_not_create_a_supplier_followup_before_handoff(self):
        order,msg=self.fact();msg['payload'].update(registeredQuantity='5',receivedQuantity='5',
            inspectedQuantity='5',acceptedQuantity='4',rejectedQuantity='1',postedQuantity='4')
        receive_feedback(msg)
        common={key:msg['payload'][key] for key in ('orderId','ledgerId','companyId','orderLineId')}
        ret={**common,'returnLineId':'unreleased','returnType':'入库后退货','status':'待下推','quantity':'1.000001'}
        with self.assertRaisesRegex(DomainError,'尚未下推'):
            receive_feedback({'kind':'return','key':'unreleased','revision':1,'payload':ret})
        self.assertFalse(ReturnRequest.objects.exists())
        self.assertFalse(WarehouseMessage.objects.filter(kind='return').exists())

    def test_unselected_lines_and_malformed_dispatch_do_not_publish(self):
        order=self.ordered()
        for rows in ([None],[{'orderId':'bad'}]):
            self.api('post','purchases/warehouse-dispatches',{'key':str(uuid4()),'items':rows},user='buyer',status=400)
        self.assertFalse(WarehousePublication.objects.exists())
        self.dispatch(order)
        changed=source_payload(WarehousePublication.objects.get())
        self.item.enabled=False;self.item.save()
        self.assertFalse(source_payload(WarehousePublication.objects.get())['active'])
        self.assertTrue(changed['active'])

    def test_service_endpoints_reject_employee_or_other_service_credentials(self):
        from types import SimpleNamespace
        from ..warehouse.service_auth import authorize
        for headers in ({},{'X-Internal-Service':'procurement-management-backend','X-Internal-Auth-Secret':'test-not-a-secret'}):
            with self.assertRaises(DomainError):authorize(SimpleNamespace(headers=headers))
        response=Mock();response.__enter__=Mock(return_value=response);response.__exit__=Mock(return_value=False)
        response.read.return_value=b'{"ok":true,"serviceName":"warehouse-management-backend","appId":"warehouse-management"}'
        with patch('urllib.request.urlopen',return_value=response):
            self.assertEqual(authorize(SimpleNamespace(headers={'X-Internal-Service':'warehouse-management-backend','X-Internal-Auth-Secret':'test-not-a-secret'})),'warehouse-management-backend')

    def test_item_deactivation_is_visible_to_incremental_source_feed(self):
        from django.urls import resolve
        from ..purchases.models import PurchaseOrder
        order=self.ordered();self.dispatch(order)
        old=timezone.now()-timedelta(days=2)
        PurchaseOrder.objects.filter(pk=order['id']).update(updated_at=old)
        WarehousePublication.objects.update(updated_at=old)
        self.item.enabled=False;self.item.save()
        request=self.factory.get('/api/internal/warehouse-collaboration/sources',{
            'ledgerId':str(self.ledger.pk),'updatedSince':(timezone.now()-timedelta(minutes=5)).isoformat(),
            'syncUntil':timezone.now().isoformat(),'limit':1})
        match=resolve(request.path)
        with patch('procurement_management_api.warehouse.collaboration_views.authorize'):
            response=match.func(request,**match.kwargs)
        self.assertEqual(response.status_code,200,response.data)
        self.assertEqual(len(response.data['items']),1)
        self.assertFalse(response.data['items'][0]['active'])
