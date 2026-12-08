from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from django.test import TestCase
from django.utils import timezone
from django.core.files.uploadedfile import SimpleUploadedFile
from unittest.mock import patch
from .base import ProcurementMixin
from ..supplier_relations.models import SupplierAgreement, ReturnControlFollowup, ReturnControlMaterial
from ..purchases.models import PurchaseOrder, PurchaseOrderLine, ReturnRequest
from ..warehouse.models import WarehouseFeedback
from ..catalogs.models import Item
from ..audit.models import BusinessAction

BASE='supplier-relations/return-controls'

class ReturnControlsTests(ProcurementMixin, TestCase):
    def body(self, **changes):
        return {'operationId':str(uuid4()),'supplierId':str(self.profile.supplier_id),'returnCategory':'mould',
            'itemName':'模具费用','quantityLimit':'20','ownerUserId':'buyer','effectiveFrom':timezone.localdate().isoformat(),
            'materialIds':[str(self.item.pk)], **changes}
    def create(self, **changes):
        return self.api('post',BASE,self.body(**changes),user='buyer',status=201)['item']
    def detail(self,row):return self.api('get',f'{BASE}/{row["id"]}',user='buyer')['item']
    def order(self, qty='10', status='ordered', ledger=None, ordered=True, at=None, unit=None):
        order=PurchaseOrder.objects.create(ledger=ledger or self.ledger,number=str(uuid4()),status=status,
            supplier_profile=self.profile,ordered_at=(at or timezone.now()) if ordered else None,created_by_user_id='buyer')
        line=PurchaseOrderLine.objects.create(ledger=ledger or self.ledger,order=order,line_no=1,item=self.item,item_name=self.item.name,
            item_code=self.item.code,unit=unit or self.item.unit,quantity=qty,unit_price='1',line_amount=qty,created_by_user_id='buyer')
        return line
    def fact(self,line,returned='2',revision=1,current=True):
        return WarehouseFeedback.objects.create(ledger=line.ledger,order_line=line,source_app='warehouse-management',
            external_id=str(uuid4()),source_revision=revision,is_current=current,status='已入库',as_of=timezone.now(),
            received_quantity='10',source_snapshot={'returnedPostedQuantity':returned,'returnedUnpostedQuantity':'0'},created_by_user_id='buyer')
    def test_confirmed_only_returns_and_no_allocation_multiplication(self):
        row=self.create(openingQuantity='3.000001',openingBasis='历史签字台账')
        a=self.order('10.000001'); self.order('20',ledger=self.other)
        self.order('99',status='approved');self.order('98',ordered=False);self.order('97',status='cancelled')
        self.order('96',at=timezone.now()-timedelta(days=2));self.order('95',unit='米')
        self.fact(a,'2',1,False);self.fact(a,'4',2,True)
        result=self.detail(row)
        self.assertEqual(Decimal(result['currentQuantity']),Decimal('29.000002'))
        self.assertTrue(result['achieved']);self.assertEqual(result['unit'],'件')
        self.assertEqual(Decimal(result['materials'][0]['returnedQuantity']),Decimal('4'))
    def test_unlinked_not_zero_text_confirmation_and_tracking_not_money(self):
        row=self.create(materialIds=[],quantityLimit=None,conditionText='大货返还')
        detail=self.detail(row);self.assertIsNone(detail['currentQuantity']);self.assertEqual(detail['calculationStatus'],'unlinked')
        data={'operationId':str(uuid4()),'expectedVersion':int(detail['version']),'kind':'eligibility','occurredOn':timezone.localdate().isoformat(),'note':'双方已确认大货条件'}
        first=self.api('post',f'{BASE}/{row["id"]}/followups',data,user='buyer')['item']
        second=self.api('post',f'{BASE}/{row["id"]}/followups',data,user='buyer')['item'];self.assertEqual(first,second)
        self.assertTrue(self.detail(row)['achieved']);self.assertEqual(ReturnControlFollowup.objects.count(),1)
        from ..supplier_relations.models import AgreementReceipt
        self.assertEqual(AgreementReceipt.objects.count(),0)
    def test_unit_conflict_rollback_supplier_contacts_unchanged(self):
        other=Item.objects.create(code='OTHER-U',name='其他单位',unit='米',kind='material',default_supply='buy',created_by_user_id='buyer')
        data=self.body(materialIds=[str(self.item.pk),str(other.pk)])
        self.api('post',BASE,data,user='buyer',status=400)
        self.assertFalse(SupplierAgreement.objects.exists())
        row=self.create(contactName='本约定联系人',contactPhone='123')
        self.profile.supplier.refresh_from_db();self.assertEqual(self.profile.supplier.contact_name,'')
        self.assertEqual(self.detail(row)['contactName'],'本约定联系人')
    def test_version_recalculation_confirmation_and_close(self):
        row=self.create();original=self.detail(row)
        data=self.body(expectedVersion=int(original['version']),openingQuantity='2',openingBasis='历史依据')
        self.api('put',f'{BASE}/{row["id"]}',data,user='buyer',status=409)
        data['recalculationConfirmed']=True
        saved=self.api('put',f'{BASE}/{row["id"]}',data,user='buyer')['item']
        self.api('put',f'{BASE}/{row["id"]}',{**data,'operationId':str(uuid4())},user='buyer',status=409)
        action={'operationId':str(uuid4()),'expectedVersion':int(saved['version']),'kind':'close','occurredOn':timezone.localdate().isoformat(),'note':'约定终止'}
        self.api('post',f'{BASE}/{row["id"]}/close',action,user='buyer')
        self.assertEqual(self.api('get',BASE,user='buyer')['item']['total'],0)
        self.assertEqual(self.api('get',BASE+'?status=all',user='buyer')['item']['total'],1)
        self.assertTrue(BusinessAction.objects.filter(action='return_control_edit').exists())
    def test_legacy_interface_cannot_change_return_record(self):
        row=self.create()
        self.api('patch',f'supplier-relations/agreements/{row["id"]}',{'operationId':str(uuid4()),'expectedVersion':1,'basis':'越界'},user='buyer',status=409)
        rows=self.api('get','supplier-relations/agreements',user='buyer')['item']['items']
        self.assertEqual(rows[0]['returnCategory'],'mould')
    def test_permissions_unknown_identity_and_query_is_local(self):
        self.api('get',BASE,user='outsider',status=403)
        self.api('post',BASE,self.body(),user='outsider',status=403)
        row=self.create();self.item.unit='米';self.item.save(update_fields=['unit'])
        with patch('procurement_management_api.warehouse_sync.client.WarehouseClient.page',side_effect=AssertionError('GET cannot read warehouse')):
            self.assertIsNone(self.detail(row)['currentQuantity'])
    def test_export_all_and_filter_candidates_not_current_page(self):
        for i in range(22):self.create(itemName=f'模具{i:02d}')
        self.order()
        page=self.api('get',BASE+'?pageSize=20&page=1',user='buyer')['item']
        page2=self.api('get',BASE+'?pageSize=20&page=2',user='buyer')['item']
        self.assertEqual(page['total'],22);self.assertEqual(len(page['items']),20);self.assertEqual(len(page2['items']),2)
        self.assertFalse(set(x['id'] for x in page['items']) & set(x['id'] for x in page2['items']))
        candidates=self.api('get',BASE+'/filter-options',user='buyer')['item'];self.assertEqual(candidates['suppliers'][0]['value'],str(self.profile.supplier_id))
    def test_followup_partial_completed_audited(self):
        row=self.create(returnAmount='200')
        for kind,amount in [('partial','60'),('completed','140')]:
            current=self.detail(row)
            self.api('post',f'{BASE}/{row["id"]}/followups',{'operationId':str(uuid4()),'expectedVersion':int(current['version']),
                'kind':kind,'amount':amount,'occurredOn':timezone.localdate().isoformat(),'note':'线下核对已返还'},user='buyer')
        detail=self.detail(row);self.assertEqual(Decimal(detail['returnedAmount']),Decimal('200'));self.assertEqual(detail['summaryStatus'],'completed')
        self.assertEqual(len(detail['followups']),2)

    def test_missing_return_fact_is_unknown_and_pending_not_deducted(self):
        row=self.create();line=self.order();initial=self.fact(line,'0')
        pending=ReturnRequest.objects.create(ledger=self.ledger,order=line.order,order_line=line,
            number='RETURN-TEST',warehouse_feedback=initial,source_snapshot={},quantity='2',reason='退货',warehouse_return_snapshot={'status':'待下推'},created_by_user_id='buyer')
        self.assertEqual(Decimal(self.detail(row)['currentQuantity']),Decimal('10'))
        pending.warehouse_return_snapshot={'status':'已退回'};pending.save(update_fields=['warehouse_return_snapshot'])
        self.assertIsNone(self.detail(row)['currentQuantity'])
        initial.is_current=False;initial.save(update_fields=['is_current'])
        self.fact(line,'2',revision=2)
        self.assertEqual(Decimal(self.detail(row)['currentQuantity']),Decimal('8'))
        # Current cumulative fact is the only subtraction, including replay of return receipt.
        self.api('get',f'{BASE}/{row["id"]}',user='buyer')
        self.assertEqual(Decimal(self.detail(row)['currentQuantity']),Decimal('8'))

    def test_batch_queries_independent_of_number_of_agreements(self):
        from django.test.utils import CaptureQueriesContext
        from django.db import connection
        from ..supplier_relations.return_queries import rows_for
        a=self.create();self.order();now=timezone.now()
        first=list(SupplierAgreement.objects.filter(pk=a['id']).select_related('supplier'))
        with CaptureQueriesContext(connection) as one:rows_for(first,now)
        for n in range(20):self.create(itemName=f'模具{n}')
        all_rows=list(SupplierAgreement.objects.exclude(return_category='').select_related('supplier'))
        with CaptureQueriesContext(connection) as many:rows_for(all_rows,now)
        self.assertEqual(len(one),len(many));self.assertLessEqual(len(many),3)
        self.assertFalse(any(any(word in q['sql'].upper() for word in ['INSERT INTO','UPDATE ','DELETE FROM']) for q in many))

    def test_date_boundary_multi_material_disabled_identity(self):
        today=timezone.localdate();a=self.create(effectiveTo=today.isoformat(),openingQuantity='2',openingBasis='历史净量')
        inside=self.order('11');self.order('19',at=timezone.now()+timedelta(days=2))
        self.item.enabled=False;self.item.save(update_fields=['enabled'])
        self.assertEqual(Decimal(self.detail(a)['currentQuantity']),Decimal('13'))
        # A second identity with the same unit contributes separately.
        other=Item.objects.create(code='SECOND',name=self.item.name,unit=self.item.unit,kind='material',default_supply='buy',created_by_user_id='buyer')
        PurchaseOrderLine.objects.create(ledger=self.ledger,order=inside.order,line_no=2,item=other,item_name=other.name,item_code=other.code,
            unit=other.unit,quantity='4',unit_price='1',line_amount='4',created_by_user_id='buyer')
        data=self.body(materialIds=[str(self.item.pk),str(other.pk)],effectiveTo=today.isoformat(),openingQuantity='2',openingBasis='历史净量',recalculationConfirmed=True)
        self.api('put',f'{BASE}/{a["id"]}',data,user='buyer')
        detail=self.detail(a);self.assertEqual(Decimal(detail['currentQuantity']),Decimal('17'));self.assertEqual(len(detail['materials']),2)

    def test_proxy_audit_and_readable_attachments_shared_scope(self):
        from django.urls import resolve
        from ..attachments.models import Attachment
        from ..attachments.services import upload
        from ..attachments.queries import readable_attachment
        from ..access.queries import context
        from ..shared.errors import DomainError
        row=self.create()
        req=self.factory.get('/');req.auth_user_id='buyer';req.auth_actor_user_id='manager';req.auth_is_proxy=True;req.auth_can_use_system_admin=False
        ctx=context(req)
        operation=uuid4();file=SimpleUploadedFile('contract.pdf',b'%PDF-1.4\nTest contract')
        payload={'objectType':'supplier-agreement','objectId':row['id'],'expectedVersion':1,'operationId':operation,'file':file}
        attachment=upload(ctx,payload)
        replay=upload(ctx,payload)
        self.assertEqual(attachment.pk,replay.pk);self.assertIsNone(attachment.ledger_id);self.assertEqual(attachment.content_type,'application/pdf')
        self.assertEqual(Attachment.objects.count(),1);self.assertEqual(readable_attachment(ctx,attachment.pk),attachment)
        self.assertTrue(BusinessAction.objects.filter(action='upload_attachment',effective_user_id='buyer',actor_user_id='manager',is_proxy=True).exists())
        stranger=self.factory.get('/');stranger.auth_user_id='outsider';stranger.auth_actor_user_id='manager';stranger.auth_is_proxy=True;stranger.auth_can_use_system_admin=False
        with self.assertRaises(DomainError):readable_attachment(context(stranger),attachment.pk)

    def test_export_full_result_and_read_transaction_released(self):
        from django.urls import resolve
        from django.db import connection
        for i in range(23):self.create(itemName=f'模具{i}')
        request=self.factory.get('/api/procurement-management/'+BASE+'/export?pageSize=20')
        request.auth_user_id='buyer';request.auth_actor_user_id='buyer';request.auth_is_proxy=False;request.auth_can_use_system_admin=False
        before=connection.savepoint_ids[:]
        match=resolve(request.path);response=match.func(request,**match.kwargs)
        self.assertEqual(response.status_code,200)
        self.assertEqual(len(response.content.decode('utf-8-sig').splitlines()),24)
        self.assertFalse(response.streaming);self.assertEqual(connection.savepoint_ids,before)


    def test_database_constraints_and_manual_confirmation_invalidation(self):
        from django.db import transaction, IntegrityError
        row=self.create(quantityLimit=None,conditionText='大货返还')
        current=self.detail(row)
        self.api('post',f'{BASE}/{row["id"]}/followups',{'operationId':str(uuid4()),'expectedVersion':int(current['version']),
            'kind':'eligibility','occurredOn':timezone.localdate().isoformat(),'note':'双方确认'},user='buyer')
        current=self.detail(row)
        self.api('put',f'{BASE}/{row["id"]}',self.body(expectedVersion=int(current['version']),quantityLimit=None,conditionText='新条件'),user='buyer')
        self.assertFalse(self.detail(row)['achieved'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            SupplierAgreement.objects.filter(pk=row['id']).update(condition_text='',quantity_limit=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReturnControlMaterial.objects.create(agreement_id=row['id'],item=self.item,unit=self.item.unit,created_by_user_id='buyer')
