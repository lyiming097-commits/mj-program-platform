"""The real registration/order boundary, including PostgreSQL deferred invariants."""
from decimal import Decimal
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connection, connections, close_old_connections, transaction, IntegrityError
from django.test import TransactionTestCase
from django.utils import timezone
from unittest import skipUnless
from .base import ProcurementMixin
from .test_outsourcing_supply import OutsourcingFixtures
from ..purchases.prepurchase_models import PrePurchase, PurchaseMakingCommand
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, PurchaseAllocation
from ..supplier_relations.supply_models import SupplierSupply
from ..production.models import ProductionOrder
from ..inventory.models import InventoryReservation
from ..bom.models import MaterialDisposition
from ..tasks.flow_preparation import preparation_summary
from ..tasks.models import TaskProduct, TaskPreparationRegistration
from ..shared.errors import DomainError


class PreOutsourceTests(OutsourcingFixtures, ProcurementMixin, TransactionTestCase):
    def register(self, *, stock='0', extra='0'):
        task=self.received_task()
        self.remote.set_stock(self.item,stock)
        run=self.scoped_preview(task)
        data=self.production_payload(task,run,extra=extra)
        data['items'][0].update(supplierProfileId=None,unitPrice='0')
        result=self.save(task,run,data=data)
        return self.task(task['id']), PrePurchase.objects.filter(task_id=task['id']).first(), result

    def relation(self):
        return SupplierSupply.objects.create(supplier=self.profile.supplier,item=self.item,kind='outsource',source='manual',created_by_user_id='test')

    def making(self,row,quantity='1',*,kind='outsource',status=200):
        data={'kind':kind,'ledgerId':str(self.ledger.pk),'operationId':str(uuid4()),'supplierProfileId':str(self.profile.pk),
              'buyerUserId':row.purchaser_user_id,'approverUserId':'manager','items':[{'prePurchaseId':str(row.pk),
              'expectedVersion':row.row_version,'quantity':quantity,'unitPrice':'3.5000','requiredDate':self.due}]}
        result=self.api('post','purchases/making/preview',data,user='buyer',status=status)
        return {**data,'previewSignature':result['item']['signature']} if status==200 else result

    def confirm(self,data,status=200):
        return self.api('post','purchases/making/confirm',data,user='buyer',status=status)

    def test_register_without_supplier_is_intent_only_and_lists_are_separate(self):
        task,row,result=self.register(extra='2')
        self.assertEqual((row.kind,row.task_quantity,row.extra_quantity),('outsource',10,2))
        self.assertEqual(row.handler_user_id,'buyer')
        self.assertEqual(row.registration.registered_date,timezone.localdate())
        self.assertEqual(result['item']['executionRefs'][0]['type'],'pre-purchase')
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertFalse(PurchaseAllocation.objects.exists())
        self.assertEqual(preparation_summary(row.task_product)['kitRatio'],0)
        self.assertEqual(self.api('get','purchases/pre-purchases',user='buyer')['total'],0)
        self.assertEqual(self.api('get','purchases/pre-purchases?kind=outsource',user='buyer')['total'],1)
        self.assertEqual(self.api('get',f'purchases/pre-purchases/{row.pk}?kind=outsource',user='buyer')['item']['kind'],'outsource')
        run=self.scoped_preview(task,'parts')
        raw=next(value for value in run['inventory']['rows'] if value['itemId']==str(self.raw.pk))
        self.assertEqual(Decimal(raw['quantity']),24,'待制单的额外加工也必须保留我方供料需求')
        self.making(row,status=409)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_full_stock_creates_no_intent_or_order(self):
        task,row,_=self.register(stock='10')
        self.assertIsNone(row)
        self.assertFalse(PurchaseOrder.objects.exists())
        self.assertEqual(sum(InventoryReservation.objects.filter(status='planned').values_list('quantity',flat=True)),10)

    def test_unrelated_input_change_does_not_block_unchanged_outsource_balance(self):
        _, row, _ = self.register(); self.relation()
        original = (row.source_signature, row.disposition_id, row.task_quantity, row.required_date)
        self.tree[0]['children'][0]['supplyType'] = '自制'
        data = self.making(row, '2')
        self.confirm(data)
        row.refresh_from_db()
        self.assertEqual(row.bom_verification['status'], 'verified')
        self.assertEqual((row.source_signature, row.disposition_id, row.task_quantity, row.required_date), original)

    def test_changed_outsource_demand_blocks_remaining_balance_preserving_made_order(self):
        _, row, _ = self.register(); self.relation()
        self.confirm(self.making(row, '2'))
        order = PurchaseOrder.objects.get()
        original = (order.row_version, list(order.allocations.values_list('quantity', flat=True)))
        row.refresh_from_db()
        self.tree[0].update(quantity='2', extendedQuantity='2')
        response = self.making(row, '2', status=409)
        self.assertEqual(response['code'], 'BOM_SOURCE_CHANGED')
        self.assertTrue(response['detail']['items'][0]['differences'])
        row.refresh_from_db(); order.refresh_from_db()
        self.assertEqual(row.ordered_task_quantity, 2)
        self.assertEqual((order.row_version, list(order.allocations.values_list('quantity', flat=True))), original)

    def test_partial_make_append_extra_and_cancel_release_only_own_source(self):
        task,row,_=self.register(extra='2')
        self.relation()
        data=self.making(row,'4');first=self.confirm(data)
        self.assertEqual(first,self.confirm(data))
        order=PurchaseOrder.objects.get()
        self.assertEqual(order.kind,'outsource');self.assertTrue(order.number.startswith('WW-'))
        self.assertFalse(order.contract_number)
        self.assertEqual(self.api('get','purchases/made',user='buyer')['total'],0)
        self.assertEqual(self.api('get','purchases/made?kind=outsource',user='buyer')['total'],1)
        task=self.task(task['id']);run=self.scoped_preview(task)
        self.save(task,run,data=self.production_payload(task,run,extra='3'))
        row.refresh_from_db()
        self.assertEqual((row.task_quantity,row.extra_quantity,row.ordered_task_quantity),(10,3,4))
        self.confirm(self.making(row,'9'))
        row.refresh_from_db();self.assertEqual((row.ordered_task_quantity,row.ordered_extra_quantity),(10,3))
        self.api('post',f'purchases/{order.pk}/cancel-made',{'operationId':str(uuid4()),'expectedVersion':order.row_version,'note':'测试撤销'},user='buyer')
        row.refresh_from_db();self.assertEqual(row.ordered_task_quantity,6)
        self.assertEqual(PurchaseOrder.objects.exclude(status='cancelled').count(),1)
        self.assertEqual(self.api('get',f'purchases/pre-purchases/{row.pk}?kind=outsource',user='buyer')['item']['remainingQuantity'],'4.000000')

    def test_supplier_changes_and_wrong_unit_kind_pending_fail_without_consumption(self):
        _,row,_=self.register();relation=self.relation()
        for changes in [{'enabled':False},{'source_unit':'箱'},{'kind':'purchase'},{'item':None,'source_item_code':'PENDING','source_item_name':'待关联加工件','source_unit':'件'}]:
            with transaction.atomic():
                # The fixture's ordinary relation is removed to exercise the wrong kind.
                SupplierSupply.objects.filter(item=self.item,kind='purchase').delete()
                for key,value in changes.items():setattr(relation,key,value)
                relation.save()
                response=self.making(row,status=409)
                self.assertEqual(response['code'],'SUPPLIER_ITEM_UNAVAILABLE')
                transaction.set_rollback(True)
            relation.refresh_from_db()
        data=self.making(row);relation.enabled=False;relation.save(update_fields=['enabled'])
        self.assertEqual(self.confirm(data,status=409)['code'],'SUPPLIER_ITEM_UNAVAILABLE')
        row.refresh_from_db();self.assertEqual(row.ordered_task_quantity,0)
        self.assertFalse(PurchaseOrder.objects.exists());self.assertFalse(PurchaseAllocation.objects.exists())

    def test_type_mismatch_and_removed_creation_paths_reject(self):
        task,row,_=self.register();self.relation()
        self.assertEqual(self.making(row,kind='purchase',status=409)['code'],'MAKING_KIND_MISMATCH')
        run=self.scoped_preview(task)
        data=self.production_payload(task,run);data['preOutsource']=False
        self.assertEqual(self.save(task,run,data=data,status=409)['code'],'PRE_OUTSOURCE_REQUIRED')
        data={'ledgerId':str(self.ledger.pk),'kind':'outsource','purpose':'task','buyerUserId':'buyer','lines':[{
            'itemId':str(self.item.pk),'itemName':self.item.name,'unit':self.item.unit,'quantity':'1','unitPrice':'1'}]}
        self.assertEqual(self.api('post','purchases',data,user='buyer',status=409)['code'],'PRE_OUTSOURCE_REQUIRED')
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_duplicate_registration_and_cancel_adjust_transfer(self):
        task,row,_=self.register(extra='2');run=self.scoped_preview(task)
        self.assertEqual(self.save(task,run,data=self.production_payload(task,run,extra='2'),status=409)['code'],'PREPARATION_UNCHANGED')
        self.api('post',f'purchases/pre-purchases/{row.pk}/transfer',{'operationId':str(uuid4()),'expectedVersion':row.row_version,'purchaserUserId':'buyer2','reason':'移交加工余额'},user='buyer')
        row.refresh_from_db();self.assertEqual(row.purchaser_user_id,'buyer2')
        self.api('post',f'purchases/pre-purchases/{row.pk}',{'operationId':str(uuid4()),'expectedVersion':row.row_version,'taskQuantity':'9','extraQuantity':'1','note':'调减'},user='buyer2')
        row.refresh_from_db();self.assertEqual((row.task_quantity,row.extra_quantity),(9,1))
        self.api('post',f'purchases/pre-purchases/{row.pk}',{'operationId':str(uuid4()),'expectedVersion':row.row_version,'taskQuantity':'0','extraQuantity':'0','cancel':True,'note':'取消余额'},user='buyer2')
        row.refresh_from_db();self.assertEqual(row.status,'cancelled')

    def test_no_permission_or_revoked_identity_cannot_make(self):
        _,row,_=self.register();self.relation();data=self.making(row)
        self.api('post','purchases/making/confirm',data,user='outsider',status=403)
        from ..access.models import BusinessRoleRule
        BusinessRoleRule.objects.filter(target_id='buyer').delete()
        self.api('post','purchases/making/confirm',data,user='buyer',status=403)
        self.assertFalse(PurchaseOrder.objects.exists())

    def test_legacy_purchase_digest_replays_after_kind_default_added(self):
        from ..purchases.prepurchase_serializers import MakingInput
        from ..purchases.prepurchase_services import previous
        from ..shared.services import signature
        _,row,_=self.register();self.relation();data=self.making(row)
        data.pop('kind');parsed=MakingInput(data=data);parsed.is_valid(raise_exception=True)
        old_data={key:value for key,value in parsed.validated_data.items() if key!='kind'}
        PurchaseMakingCommand.objects.create(ledger=self.ledger,operation_id=data['operationId'],operation='make',
            signature=signature({'operation':'make','data':old_data,'operator':'buyer'}),result={'legacy':True},created_by_user_id='buyer')
        old,_=previous(self.ctx('buyer'),parsed.validated_data,'make');self.assertEqual(old.result,{'legacy':True})

    def test_mixed_self_made_and_outsourcing_preserves_both_references(self):
        self.tree[0]['children'][0]['supplyType']='自制'
        task=self.received_task();run=self.scoped_preview(task)
        data=self.production_payload(task,run,extra='2')
        child=next(row for row in run['lines'] if row['sourceType']=='make')
        data['items'].append({'runLineId':child['id'],'action':'production','quantity':'20'})
        # The selected child retains the quantity confirmed in this preview.
        # Extra parent processing expands its supply demand on the next preview.
        result=self.save(task,run,data=data)
        self.assertEqual(PrePurchase.objects.get().extra_quantity,2)
        self.assertEqual(ProductionOrder.objects.get().lines.get().quantity,20)
        self.assertEqual({row['type'] for row in result['item']['executionRefs']},{'pre-purchase','production'})
        self.assertFalse(PurchaseOrder.objects.exists())
        current=self.scoped_preview(self.task(task['id']))
        child=next(row for row in current['lines'] if row['sourceType']=='make')
        self.assertEqual(Decimal(current['inventory']['demands'][child['id']]),24)

    def test_filter_and_export_use_outsource_relationship_only(self):
        import json
        _,row,_=self.register()
        params='kind=outsource&filters='+json.dumps({'supplier':self.profile.supplier.name})
        self.assertEqual(self.api('get','purchases/pre-purchases?'+params,user='buyer')['total'],0)
        self.relation()
        self.assertEqual(self.api('get','purchases/pre-purchases?'+params,user='buyer')['total'],1)
        # Catalog/list assertions above exercise the same unpaginated export query.
        self.assertEqual(PrePurchase.objects.get().kind,'outsource')

    def test_two_task_sources_merge_contract_order_and_partial_receipt(self):
        from ..warehouse.collaboration_models import WarehousePublication
        from ..warehouse.publications import source_payload
        from ..warehouse.models import WarehouseFeedback
        from ..purchases.source_quantities import assigned
        from ..bom.supply_facts import purchase_supply
        _, first, _ = self.register(extra='2')
        _, second, _ = self.register()
        self.relation()
        data=self.making(first,'12')
        data['items'].append({'prePurchaseId':str(second.pk),'expectedVersion':second.row_version,
            'quantity':'10','unitPrice':'3.5000','requiredDate':self.due})
        data.pop('previewSignature')
        preview=self.api('post','purchases/making/preview',data,user='buyer')['item']
        data['previewSignature']=preview['signature']
        self.confirm(data)
        order=PurchaseOrder.objects.get();line=order.lines.get()
        self.assertEqual(line.quantity,22);self.assertIsNone(line.disposition_id)
        self.assertFalse(WarehousePublication.objects.exists())
        self.assertEqual(purchase_supply(first.disposition,first.task_product_id)[0]['received'],0)
        doc=self.api('post',f'purchases/{order.pk}/generate-contract',{'expectedVersion':order.row_version},user='buyer')['item']
        self.assertTrue(doc['contractNumber'].startswith('CGHT-'))
        self.assertNotEqual(doc['contractNumber'],doc['number'])
        for action in ('submit','review','order'):
            payload={'expectedVersion':doc['version'],'contractId':doc['generatedContractId']}
            if action=='review':payload['decision']='approve'
            doc=self.api('post',f'purchases/{order.pk}/{action}',payload,user='manager' if action=='review' else 'buyer')['item']
        self.assertEqual(doc['status'],'ordered')
        publication=WarehousePublication.objects.get()
        self.assertEqual(source_payload(publication)['kind'],'outsource')
        self.assertTrue(source_payload(publication)['active'])
        self.api('post',f'purchases/{order.pk}/cancel-made',{'operationId':str(uuid4()),'expectedVersion':doc['version'],'note':'有审批仓储引用'},user='buyer',status=409)
        WarehouseFeedback.objects.create(ledger=self.ledger,order_line=line,kind='purchase_receipt',source_revision=1,
            received_quantity=12,inspected_quantity=12,qualified_quantity=12,abnormal_quantity=0,
            as_of=timezone.now(),created_by_user_id='test')
        receipts=assigned(line)
        self.assertEqual(sum(receipts.values()),12)
        self.assertEqual(purchase_supply(first.disposition,first.task_product_id)[0]['received'],10)
        self.assertEqual(purchase_supply(second.disposition,second.task_product_id)[0]['received'],2)
        self.assertEqual(self.api('post','purchase-followup/query',{'ledgerId':str(self.ledger.pk),'status':'all','kind':'purchase'},user='buyer')['total'],0)
        self.assertEqual(self.api('post','purchase-followup/query',{'ledgerId':str(self.ledger.pk),'status':'all','kind':'outsource'},user='buyer')['total'],1)

    def test_fixed_material_purchaser_and_proxy_identity_apply_to_outsource(self):
        from copy import deepcopy
        settings=self.api('get','settings/global')['item'];rules=deepcopy(settings['data'])
        rules['productRules']['materialPurchasers']=[{'itemId':str(self.item.pk),'userIds':['buyer2']}]
        payload={'expectedVersion':settings['rowVersion'],'data':rules}
        change=self.api('post','settings/material-purchasers/preview',payload)['item']
        payload['materialReassignment']={'previewToken':change['token'],'receivers':{}}
        self.api('put','settings/global',payload)
        _,row,_=self.register();self.relation()
        self.assertEqual((row.handler_user_id,row.purchaser_user_id),('buyer','buyer2'))
        data={'kind':'outsource','ledgerId':str(self.ledger.pk),'operationId':str(uuid4()),
            'supplierProfileId':str(self.profile.pk),'buyerUserId':'buyer2','approverUserId':'manager',
            'items':[{'prePurchaseId':str(row.pk),'expectedVersion':row.row_version,'quantity':'1','unitPrice':'1','requiredDate':self.due}]}
        self.api('post','purchases/making/preview',data,user='buyer',status=403)
        from ..purchases.prepurchase_services import preview, make
        from ..purchases.prepurchase_serializers import MakingInput
        parsed=MakingInput(data=data);parsed.is_valid(raise_exception=True)
        ctx=self.ctx('buyer2',actor='manager')
        data['previewSignature']=preview(ctx,parsed.validated_data)['signature']
        parsed=MakingInput(data=data);parsed.is_valid(raise_exception=True)
        make(ctx,parsed.validated_data)
        self.assertEqual(PurchaseOrder.objects.get().buyer_user_id,'buyer2')

    @skipUnless(connection.vendor=='postgresql','PostgreSQL deferred constraints')
    def test_database_types_cannot_be_changed_independently(self):
        _,row,_=self.register();self.relation();self.confirm(self.making(row))
        for model,pk,values in [(PrePurchase,row.pk,{'kind':'purchase'}),(MaterialDisposition,row.disposition_id,{'action':'purchase'}),
                                (PurchaseOrder,PurchaseOrder.objects.get().pk,{'kind':'purchase'}),
                                (TaskPreparationRegistration,row.registration_id,{'action':'parts'})]:
            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    model.objects.filter(pk=pk).update(**values)
                    with connection.cursor() as cursor:cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')

    @skipUnless(connection.vendor=='postgresql','PostgreSQL concurrency')
    def test_concurrent_same_command_returns_one_order(self):
        from ..purchases.prepurchase_serializers import MakingInput
        from ..purchases.prepurchase_services import make
        _,row,_=self.register();self.relation();data=MakingInput(data=self.making(row,'8'));data.is_valid(raise_exception=True)
        barrier=Barrier(2)
        def call(_):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return make(self.ctx('buyer'),data.validated_data)['purchaseOrderId']
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(call,range(2)))
        self.assertEqual(len(set(results)),1);self.assertEqual(PurchaseOrder.objects.count(),1)


@skipUnless(connection.vendor=='postgresql','PostgreSQL upgrade')
class PreOutsourceMigrationTests(OutsourcingFixtures, ProcurementMixin, TransactionTestCase):
    def test_upgrade_keeps_existing_purchase_and_balance(self):
        from django.db.migrations.executor import MigrationExecutor
        self.tree[0].update(supplyType='外购',children=[])
        task=self.received_task();run=self.scoped_preview(task,'parts')
        self.save(task,run,data=self.payload(task,run))
        source=PrePurchase.objects.get();before=(source.task_quantity,source.item_id,source.registration_id)
        app='procurement_management_api'
        leaves=MigrationExecutor(connection).loader.graph.leaf_nodes(app)
        try:
            MigrationExecutor(connection).migrate([(app,'0089_remove_material_process_configuration')])
            with connection.cursor() as cursor:
                cursor.execute('SELECT task_quantity FROM pre_purchases WHERE id=%s',[source.pk])
                self.assertEqual(cursor.fetchone()[0],10)
            MigrationExecutor(connection).migrate([(app,'0090_pre_outsource_document_making')])
            historical=MigrationExecutor(connection).loader.project_state([(app,'0090_pre_outsource_document_making')]).apps.get_model(app,'PrePurchase')
            source=historical.objects.get(pk=source.pk)
            self.assertEqual(source.kind,'purchase')
            self.assertEqual((source.task_quantity,source.item_id,source.registration_id),before)
        finally:
            MigrationExecutor(connection).migrate(leaves)

    def test_reverse_is_blocked_when_new_outsource_data_exists(self):
        from django.db.migrations.executor import MigrationExecutor
        from django.db.migrations.exceptions import IrreversibleError
        task=self.received_task();run=self.scoped_preview(task)
        self.save(task,run,data=self.production_payload(task,run))
        leaves=MigrationExecutor(connection).loader.graph.leaf_nodes('procurement_management_api')
        try:
            with self.assertRaises(IrreversibleError):
                MigrationExecutor(connection).migrate([('procurement_management_api','0089_remove_material_process_configuration')])
        finally:
            MigrationExecutor(connection).migrate(leaves)
        self.assertEqual(PrePurchase.objects.get().kind,'outsource')
