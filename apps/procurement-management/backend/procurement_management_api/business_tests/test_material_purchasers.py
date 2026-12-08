"""Real registration/commercial APIs; external directories alone are isolated."""
from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.test import TransactionTestCase
from django.db import connection, connections, close_old_connections, transaction
from .base import ProcurementMixin, organization
from .test_parts_planning import PartsPlanningFixtures
from ..catalogs.models import Item
from ..purchases.models import PurchaseOrder, PurchaseAllocation
from ..purchases.prepurchase_models import PrePurchase, PurchaseMakingCommand
from ..purchases.queries import contract_content
from ..settings.models import GlobalProcurementSettings
from ..shared.services import signature


class MaterialPurchaserTests(PartsPlanningFixtures, ProcurementMixin, TransactionTestCase):
    def settings(self):
        return self.api('get', 'settings/global')['item']

    def rule(self, users, *, receiver=None, status=200, use_preview=True):
        value = self.settings()
        data = deepcopy(value['data'])
        data['productRules']['materialPurchasers'] = [] if users is None else [{'itemId':str(self.item.pk), 'userIds':users}]
        payload = {'expectedVersion':value['rowVersion'], 'data':data}
        if use_preview:
            preview = self.api('post', 'settings/material-purchasers/preview', payload)['item']
            payload['materialReassignment'] = {'previewToken':preview['token'], 'receivers':{str(self.item.pk):receiver} if receiver else {}}
        return self.api('put', 'settings/global', payload, status=status)

    def register(self, recipient='', *, status=200, version=None):
        task = self.received_task()
        run = self.preview(task)
        data = self.payload(task, run, supplier=False)
        for row in data['items']:
            if recipient:
                row['purchaserUserId'] = recipient
            if version is not None:
                row['materialRuleVersion'] = version
        response = self.save(task, run, data=data, status=status)
        return PrePurchase.objects.filter(task_id=task['id']).first(), response

    def making(self, row, *, user='buyer2', quantity='2', status=200):
        data = {'ledgerId':str(row.ledger_id), 'operationId':str(uuid4()), 'supplierProfileId':str(self.profile.pk),
                'buyerUserId':user, 'approverUserId':'manager', 'items':[{'prePurchaseId':str(row.pk),
                    'expectedVersion':row.row_version, 'quantity':quantity, 'unitPrice':'3.5', 'requiredDate':self.due}]}
        preview = self.api('post', 'purchases/making/preview', data, user=user, status=status)
        if status == 200:
            data['previewSignature'] = preview['item']['signature']
        return data, preview

    def make(self, row, **kwargs):
        data, _ = self.making(row, **kwargs)
        result = self.api('post', 'purchases/making/confirm', data, user=kwargs.get('user','buyer2'))
        return PurchaseOrder.objects.get(pk=result['item']['purchaseOrderId']), data

    def direct(self, *, user='buyer2', status=201, line=None):
        return self.api('post', 'purchases', {'ledgerId':str(self.ledger.pk), 'kind':'purchase', 'purpose':'stock',
            'buyerUserId':user, 'approverUserId':'manager', 'supplierProfileId':str(self.profile.pk), 'requiredDate':self.due,
            'lines':[line or {'itemId':str(self.item.pk), 'itemName':self.item.name, 'unit':self.item.unit, 'quantity':'2', 'unitPrice':'3.5'}]}, user=user, status=status)

    def test_single_rule_routes_across_products_preserves_registrant_and_filters(self):
        self.rule(['buyer2'])
        first, _ = self.register()
        second, _ = self.register()
        self.assertNotEqual(first.task_product_id, second.task_product_id)
        self.assertEqual((first.handler_user_id, first.purchaser_user_id), ('buyer','buyer2'))
        self.assertEqual(first.purchasing_assignment_snapshot['source'], 'material_rule')
        mine = self.api('get','purchases/pre-purchases?purchaserUserId=me',user='buyer2')
        self.assertEqual(mine['total'],2)
        other = self.api('get','purchases/pre-purchases?handlerUserId=buyer',user='buyer')
        self.assertEqual(other['total'],0)
        self.assertTrue(mine['items'][0]['capabilities']['canMake'])
        self.making(first,user='buyer',status=404)
        self.making(first,user='manager',status=403)
        order, request = self.make(first)
        self.assertEqual(order.buyer_user_id,'buyer2')
        self.api('post','purchases/making/confirm',request,user='buyer2')
        self.assertEqual(PurchaseOrder.objects.count(),1)
        first.refresh_from_db()
        self.assertEqual(first.ordered_task_quantity,2)

    def test_multiple_requires_explicit_selection_and_rejects_outsider(self):
        self.rule(['buyer','buyer2'])
        row, result = self.register(status=409)
        self.assertIsNone(row)
        self.assertEqual(result['code'],'MATERIAL_PURCHASER_REQUIRED')
        row, _ = self.register('manager',status=403)
        self.assertIsNone(row)
        row, _ = self.register('buyer2')
        self.assertEqual(row.purchaser_user_id,'buyer2')

    def test_owner_filter_count_and_export_share_scope(self):
        import csv, io
        from ..purchases.prepurchase_views import PrePurchaseExport
        self.rule(['buyer','buyer2'])
        own,_=self.register('buyer');other,_=self.register('buyer2')
        result=self.api('get','purchases/pre-purchases?purchaserUserId=me',user='buyer2')
        self.assertEqual(result['total'],1)
        self.assertEqual(result['items'][0]['id'],str(other.pk))
        request=self.factory.get('/api/procurement-management/purchases/pre-purchases/export?purchaserUserId=me')
        request.auth_user_id='buyer2';request.auth_actor_user_id='buyer2'
        response=PrePurchaseExport.as_view()(request)
        rows=list(csv.reader(io.StringIO(b''.join(response.streaming_content).decode('utf-8-sig'))))
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[1][1],other.task.number)
        self.assertEqual(rows[1][-3:-1],['buyer','buyer2'])

    def test_direct_task_rule_overrides_product_owner_without_changing_assignment(self):
        from ..tasks.models import TaskAssignment
        self.rule(['buyer2'])
        demand=self.api('post','demands',self.demand_payload(executionMode='direct_purchase',submissionId=str(uuid4()),
            lines=[{'itemId':str(self.item.pk),'itemName':self.item.name,'unit':self.item.unit,
                    'quantity':'10','requestedDueDate':self.due}]),status=201)['item']
        task=self.task(demand['taskIds'][0])
        task=self.api('post',f"tasks/{task['id']}/review",{'expectedVersion':task['version'],
            'sourceSignature':task['sourceSignature'],'decision':'approve',
            'assignments':[{'productId':task['products'][0]['id'],'purchaserUserId':'buyer'}]})['item']
        task=self.api('post',f"tasks/{task['id']}/receive",{'expectedVersion':task['version'],
            'sourceSignature':task['sourceSignature']},user='buyer')['item']
        data={'operationId':str(uuid4()),'expectedVersion':task['version'],
            'supplierProfileId':str(self.profile.pk),'requiredDate':self.due,
            'items':[{'productId':task['products'][0]['id'],'quantity':'2','unitPrice':'1'}]}
        for user in ('buyer','manager'):
            self.api('post',f"tasks/{task['id']}/flow/direct-purchase",data,user=user,status=403)
        result=self.api('post',f"tasks/{task['id']}/flow/direct-purchase",data,user='buyer2')['item']
        self.assertEqual(PurchaseOrder.objects.get(pk=result['purchaseId']).buyer_user_id,'buyer2')
        self.assertEqual(TaskAssignment.objects.get(task_id=task['id']).purchaser_user_id,'buyer')

    def test_inactive_recipient_is_readonly_until_admin_transfer(self):
        self.rule(['buyer','buyer2']);row,_=self.register('buyer2')
        departments, employees, revision=organization()
        with patch('procurement_management_api.access.queries.get_auth_organization_snapshot',
                   return_value=(departments,[p for p in employees if p['userId']!='buyer2'],revision+1)):
            listing=self.api('get','purchases/pre-purchases?purchaserUserId=buyer2')
            self.assertFalse(listing['items'][0]['capabilities']['canMake'])
            self.assertFalse(listing['items'][0]['capabilities']['purchaserValid'])
            self.assertTrue(listing['items'][0]['capabilities']['canTransfer'])
            self.api('post',f'purchases/pre-purchases/{row.pk}/transfer',{'operationId':str(uuid4()),
                'expectedVersion':row.row_version,'purchaserUserId':'buyer','reason':'负责人失效，由管理员移交'})
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'buyer')

    def test_inactive_unconfigured_recipient_requires_admin_transfer(self):
        row,_=self.register()
        departments, employees, revision=organization()
        with patch('procurement_management_api.access.queries.get_auth_organization_snapshot',
                   return_value=(departments,[p for p in employees if p['userId']!='buyer'],revision+1)):
            result=self.api('get','purchases/pre-purchases?purchaserUserId=buyer')['items'][0]
            self.assertFalse(result['capabilities']['canMake'])
            self.assertFalse(result['capabilities']['purchaserValid'])
            self.assertIn('已失效',result['capabilities']['readOnlyReason'])
            self.making(row,user='manager',status=409)

    def test_registration_rejects_stale_rule_version(self):
        self.rule(['buyer2'])
        row, result = self.register(version='stale',status=409)
        self.assertIsNone(row)
        self.assertEqual(result['code'],'MATERIAL_RULE_CHANGED')

    def test_repeat_registration_cannot_replace_explicit_recipient(self):
        from ..purchases.prepurchase_registration import register
        from ..shared.errors import DomainError
        self.rule(['buyer','buyer2']);row,_=self.register('buyer2')
        line=row.disposition.bom_run_line
        with self.assertRaises(DomainError) as failure, transaction.atomic():
            register(self.ctx('buyer'),row.disposition,line,{'requiredDate':self.due,'purchaserUserId':'buyer'})
        self.assertEqual(failure.exception.code,'MATERIAL_TRANSFER_REQUIRED')
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'buyer2')
        with transaction.atomic():
            register(self.ctx('manager'),row.disposition,line,{'requiredDate':self.due,'purchaserUserId':'buyer2'})
        row.refresh_from_db();self.assertEqual(row.handler_user_id,'buyer')

    def test_unconfigured_registration_cannot_assign_another_person(self):
        row,result=self.register('buyer2',status=409)
        self.assertIsNone(row)
        self.assertEqual(result['code'],'MATERIAL_TRANSFER_REQUIRED')

    def test_repeat_registration_preserves_explicit_transfer_provenance(self):
        from ..purchases.prepurchase_registration import register
        row,_=self.register()
        self.api('post',f'purchases/pre-purchases/{row.pk}/transfer',{'operationId':str(uuid4()),
            'expectedVersion':row.row_version,'purchaserUserId':'buyer2','reason':'明确移交测试'},user='buyer')
        row.refresh_from_db()
        with transaction.atomic():
            register(self.ctx('manager'),row.disposition,row.disposition.bom_run_line,{'requiredDate':self.due})
        row.refresh_from_db()
        self.assertEqual((row.handler_user_id,row.purchaser_user_id),('buyer','buyer2'))
        self.assertEqual(row.purchasing_assignment_snapshot['source'],'transfer')
        self.assertEqual(row.purchasing_assignment_snapshot['reason'],'明确移交测试')

    def test_cannot_delete_frozen_restricted_line_to_bypass_edit_check(self):
        self.rule(['buyer2']);order=self.direct()['item']
        other=Item.objects.create(code='UNRESTRICTED',name='其他物料',unit='件',created_by_user_id='test')
        self.api('put',f"purchases/{order['id']}",{'expectedVersion':order['version'],
            'ledgerId':str(self.ledger.pk),'kind':'purchase','purpose':'stock','buyerUserId':'buyer',
            'lines':[{'itemId':str(other.pk),'itemName':other.name,'unit':other.unit,'quantity':'1'}]},user='buyer',status=404)
        model=PurchaseOrder.objects.get(pk=order['id'])
        self.assertEqual(model.lines.get().item_id,self.item.pk)
        self.assertEqual(model.buyer_user_id,'buyer2')

    def test_upgrade_initializes_legacy_assignment_without_changing_contract(self):
        from django.db.migrations.executor import MigrationExecutor
        row,_=self.register();order=self.direct(user='buyer')['item']
        order=self.api('post',f"purchases/{order['id']}/generate-contract",{'expectedVersion':order['version']},user='buyer')['item']
        model=PurchaseOrder.objects.get(pk=order['id']);before=signature(contract_content(model))
        previous=[('procurement_management_api','0086_remove_series_purchaser_rules')]
        executor=MigrationExecutor(connection)
        current=executor.loader.graph.leaf_nodes('procurement_management_api')
        try:
            executor.migrate(previous)
        finally:
            MigrationExecutor(connection).migrate(current)
        row.refresh_from_db();model.refresh_from_db()
        self.assertEqual(row.purchaser_user_id,row.handler_user_id)
        self.assertEqual(row.purchasing_assignment_snapshot,{'source':'legacy_registrant'})
        self.assertEqual(model.material_purchasing_snapshot,{'mode':'legacy'})
        self.assertEqual(signature(contract_content(model)),before)

    def test_rule_validation_and_old_client_preservation(self):
        self.rule(['buyer2'])
        value=self.settings()
        for rules in ([{'itemId':str(self.item.pk),'userIds':[]}],
                      [{'itemId':str(self.item.pk),'userIds':['buyer2','buyer2']}],
                      [{'itemId':str(self.item.pk),'userIds':['outsider']}],
                      [{'itemId':str(self.item.pk),'userIds':['buyer2']}]*2):
            data=deepcopy(value['data']);data['productRules']['materialPurchasers']=rules
            self.api('post','settings/material-purchasers/preview',{'expectedVersion':value['rowVersion'],'data':data},status=400)
        data=deepcopy(value['data']);data['productRules'].pop('materialPurchasers')
        result=self.api('put','settings/global',{'expectedVersion':value['rowVersion'],'data':data})
        self.assertEqual(result['item']['data']['productRules']['materialPurchasers'],value['data']['productRules']['materialPurchasers'])

    def test_rule_add_change_delete_reassigns_only_unmade_balance(self):
        row,_=self.register()
        self.rule(['buyer2'],use_preview=False,status=409)
        self.rule(['buyer2'])
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'buyer2')
        order,_=self.make(row)
        allocation=list(order.allocations.values('id','quantity','pre_purchase_id'))
        snapshot=deepcopy(order.material_purchasing_snapshot)
        self.rule(['buyer','manager'],status=400)
        self.rule(['buyer','manager'],receiver='manager')
        row.refresh_from_db();order.refresh_from_db()
        self.assertEqual((row.purchaser_user_id,row.ordered_task_quantity),('manager',Decimal(2)))
        self.assertEqual(order.material_purchasing_snapshot,snapshot)
        self.assertEqual(list(order.allocations.values('id','quantity','pre_purchase_id')),allocation)
        self.rule(None)
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'buyer')
        self.assertEqual(row.handler_user_id,'buyer')

    def test_eligible_owner_preserved_when_multiname_rule_changes(self):
        self.rule(['buyer2'])
        row,_=self.register()
        self.rule(['buyer','buyer2'])
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'buyer2')

    def test_delete_with_inactive_registrant_requires_effective_receiver(self):
        self.rule(['buyer2']);row,_=self.register()
        departments, employees, revision=organization()
        with patch('procurement_management_api.access.queries.get_auth_organization_snapshot',return_value=(departments,[p for p in employees if p['userId']!='buyer'],revision+1)):
            self.rule(None,status=400)
            self.rule(None,receiver='manager')
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'manager')

    def test_transfer_requires_recipient_or_admin_reason_allowed_list_and_idempotence(self):
        self.rule(['buyer','buyer2']);row,_=self.register('buyer2')
        data={'operationId':str(uuid4()),'expectedVersion':row.row_version,'purchaserUserId':'buyer','reason':'物料采购分工调整'}
        url=f'purchases/pre-purchases/{row.pk}/transfer'
        self.api('post',url,data,user='buyer',status=404)
        self.api('post',url,{**data,'purchaserUserId':'manager'},user='buyer2',status=403)
        self.api('post',url,{**data,'reason':' '},user='buyer2',status=400)
        first=self.api('post',url,data,user='manager')
        self.assertEqual(self.api('post',url,data,user='manager'),first)
        self.api('post',url,{**data,'reason':'不同原因'},user='manager',status=409)
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'buyer')
        self.making(row,user='buyer2',status=404)
        self.make(row,user='buyer')

    def test_stale_preview_rejects_balance_change_and_rolls_back(self):
        row,_=self.register()
        value=self.settings();data=deepcopy(value['data'])
        data['productRules']['materialPurchasers']=[{'itemId':str(self.item.pk),'userIds':['buyer2']}]
        payload={'expectedVersion':value['rowVersion'],'data':data}
        preview=self.api('post','settings/material-purchasers/preview',payload)['item']
        self.make(row,user='buyer')
        result=self.api('put','settings/global',{**payload,'materialReassignment':{'previewToken':preview['token']}},status=409)
        self.assertEqual(result['code'],'MATERIAL_REASSIGNMENT_PREVIEW_CHANGED')
        self.assertEqual(self.settings()['rowVersion'],value['rowVersion'])
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'buyer')

    def test_expired_preview_cannot_save_and_preserves_rule_version(self):
        value=self.settings();data=deepcopy(value['data'])
        data['productRules']['materialPurchasers']=[{'itemId':str(self.item.pk),'userIds':['buyer2']}]
        payload={'expectedVersion':value['rowVersion'],'data':data}
        preview=self.api('post','settings/material-purchasers/preview',payload)['item']
        with patch('django.core.signing.time.time',return_value=time.time()+601):
            self.api('put','settings/global',{**payload,'materialReassignment':{'previewToken':preview['token']}},status=409)
        self.assertEqual(self.settings()['rowVersion'],value['rowVersion'])

    def test_different_assignees_cannot_make_together_even_with_same_supplier(self):
        self.rule(['buyer','buyer2'])
        first,_=self.register('buyer');second,_=self.register('buyer2')
        data,_=self.making(first,user='buyer')
        data['items'].append({'prePurchaseId':str(second.pk),'expectedVersion':second.row_version,
            'quantity':'1','unitPrice':'3.5','requiredDate':self.due})
        self.api('post','purchases/making/preview',data,user='buyer',status=404)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_draft_edit_cannot_bypass_fixed_material_buyer(self):
        self.rule(['buyer2']);order=self.direct()['item']
        line=order['lines'][0]
        payload={'expectedVersion':order['version'],'ledgerId':str(self.ledger.pk),'kind':'purchase','purpose':'stock',
            'buyerUserId':'buyer2','supplierProfileId':str(self.profile.pk),'lines':[{
                'id':line['id'],'itemId':str(self.item.pk),'itemName':self.item.name,'unit':self.item.unit,'quantity':'2'}]}
        self.api('put',f"purchases/{order['id']}",payload,user='manager',status=403)

    @skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL row locks')
    def test_concurrent_rule_change_and_making_have_one_consistent_winner(self):
        from ..settings.services import save_global
        from ..purchases.prepurchase_services import make
        from ..purchases.prepurchase_serializers import MakingInput
        from ..shared.errors import DomainError
        self.rule(['buyer2']);row,_=self.register()
        data,_=self.making(row)
        serializer=MakingInput(data=data);serializer.is_valid(raise_exception=True)
        value=self.settings();changed=deepcopy(value['data'])
        changed['productRules']['materialPurchasers']=[{'itemId':str(self.item.pk),'userIds':['buyer']}]
        payload={'expectedVersion':value['rowVersion'],'data':changed}
        preview=self.api('post','settings/material-purchasers/preview',payload)['item']
        payload['materialReassignment']={'previewToken':preview['token'],'receivers':{}}
        barrier=Barrier(2)
        callbacks=[lambda:save_global(self.ctx('manager'),payload),lambda:make(self.ctx('buyer2'),serializer.validated_data)]
        def run(callback):
            close_old_connections()
            try:
                barrier.wait(timeout=10);callback();return 'ok'
            except DomainError as error:return error.code
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,callbacks))
        self.assertEqual(results.count('ok'),1,results)
        row.refresh_from_db()
        if row.purchaser_user_id=='buyer':
            self.assertFalse(PurchaseOrder.objects.exists());self.assertEqual(row.ordered_task_quantity,0)
        else:
            self.assertEqual(PurchaseOrder.objects.get().buyer_user_id,'buyer2');self.assertEqual(row.ordered_task_quantity,2)

    def test_audit_failure_rolls_back_settings_and_reassignment(self):
        row,_=self.register()
        before=self.settings()
        with patch('procurement_management_api.settings.material_reassignment.log',side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):self.rule(['buyer2'])
        self.assertEqual(self.settings(),before)
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'buyer')

    def test_cancel_release_uses_current_rules_and_requires_receiver(self):
        self.rule(['buyer2']);row,_=self.register()
        order,_=self.make(row,quantity='10')
        self.rule(['buyer','manager'])  # no unmade balances in the preview
        data={'operationId':str(uuid4()),'expectedVersion':order.row_version,'note':'撤销重新办理'}
        url=f'purchases/{order.pk}/cancel-made'
        result=self.api('post',url,data,user='buyer2',status=409)
        self.assertEqual(result['code'],'MATERIAL_PURCHASER_REQUIRED')
        row.refresh_from_db();self.assertEqual(row.ordered_task_quantity,10)
        self.api('post',url,{**data,'receivers':{str(self.item.pk):'buyer'}},user='buyer2')
        row.refresh_from_db();self.assertEqual((row.purchaser_user_id,row.ordered_task_quantity),('buyer',0))
        self.assertEqual(PurchaseAllocation.objects.count(),1)

    def test_direct_uuid_and_manual_identity_cannot_bypass(self):
        self.rule(['buyer2'])
        for user in ('buyer','manager'):
            self.direct(user=user,status=403)
            self.direct(user=user,status=403,line={'itemCode':self.item.code,'itemName':'手填名称','unit':self.item.unit,'quantity':'1'})
        self.direct(status=409,line={'itemCode':self.item.code,'itemName':self.item.name,'unit':'箱','quantity':'1'})
        self.direct(status=409,line={'itemCode':'','itemName':self.item.name,'unit':self.item.unit,'quantity':'1'})
        self.direct()

    def test_same_name_uuid_and_same_code_different_unit_are_independent(self):
        self.rule(['buyer2'])
        other=Item.objects.create(code='OTHER-SAME-NAME',name=self.item.name,unit='件',created_by_user_id='test')
        self.direct(user='buyer',line={'itemId':str(other.pk),'itemName':other.name,'unit':other.unit,'quantity':'1'})
        Item.objects.create(code=self.item.code,name=self.item.name,unit='箱',created_by_user_id='test')
        self.direct(user='buyer',line={'itemCode':self.item.code,'itemName':self.item.name,'unit':'箱','quantity':'1'})

    def test_frozen_order_blocks_edit_contract_submit_order_but_not_approval(self):
        self.rule(['buyer2'])
        order=self.direct()['item']
        self.rule(['buyer'])  # existing order remains buyer2's responsibility
        for action in ('generate-contract','submit','order'):
            result=self.api('post',f"purchases/{order['id']}/{action}",{'expectedVersion':order['version'],**({'contractId':str(uuid4())} if action!='generate-contract' else {})},user='manager',status=403)
            self.assertEqual(result['code'],'MATERIAL_RECIPIENT_REQUIRED')
        for action in ('generate-contract','submit','review','order'):
            payload={'expectedVersion':order['version']}
            if action!='generate-contract':payload['contractId']=order['generatedContractId']
            if action=='review':payload['decision']='approve'
            order=self.api('post',f"purchases/{order['id']}/{action}",payload,user='manager' if action=='review' else 'buyer2')['item']
        self.assertEqual(order['status'],'ordered')

    def test_legacy_order_and_contract_signature_preserved(self):
        order=self.direct(user='buyer')['item']
        order=self.api('post',f"purchases/{order['id']}/generate-contract",{'expectedVersion':order['version']},user='buyer')['item']
        model=PurchaseOrder.objects.get(pk=order['id'])
        model.material_purchasing_snapshot={'mode':'legacy'};model.save(update_fields=['material_purchasing_snapshot'])
        before=signature(contract_content(model))
        self.rule(['buyer2'])
        result=self.api('post',f"purchases/{model.pk}/generate-contract",{'expectedVersion':model.row_version},user='manager')['item']
        model.refresh_from_db()
        self.assertEqual(signature(contract_content(model)),before)
        self.assertEqual(result['generatedContractId'],order['generatedContractId'])
        self.assertTrue(model.material_purchasing_snapshot['lines'][0]['legacy'])
