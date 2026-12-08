from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from django.test import TestCase,RequestFactory
from django.utils import timezone
from .domain.sales_records import SalesOrderRecord,SalesOrderLine
from .procurement_bridge.models import ProcurementPreparation,ProcurementRelease,ProcurementProjection,ProcurementReturn,ProcurementInboundEvent
from .procurement_bridge.protocol import BridgeError,signature,digest,canonical
from .procurement_bridge.preparation import source_rows
from .procurement_bridge.releases import publish,page
from .procurement_bridge.inbound import accept


class ProcurementPublicationTests(TestCase):
    def setUp(self):
        self.request=RequestFactory().post('/')
        self.request.auth_user_id='commercial';self.request.auth_actor_user_id='operator'
        self.request._order_stage_access=('commercial',{'handler'})
        self.order=SalesOrderRecord.objects.create(project_name='项目',customer_name='客户',crm_customer_id='customer',
            owner_user_id='sales',business_user_id='commercial',crm_company_entity_id='company',locked_at=timezone.now(),split_locked_at=timezone.now())
        SalesOrderLine.objects.create(order=self.order,crm_product_line_id='parent',kingdee_code='A',product_name='产品',unit='台',quantity='10.123')
        source=source_rows(self.order)[0]
        original={key:source[key] for key in ('itemCode','itemName','unit','quantity')}
        row={**source,'requiresProcurement':True,'productArchiveId':'1','productArchiveRevision':'r1','requestedDueDate':'2026-12-20',
            'brand':'','customizationContent':'','materialAttribute':'','salesType':'','shippingMethod':'','labelContent':'',
            'productMatch':{'original':original,'final':original,'sourceProductRevision':'r1','explicitSelection':True,'differencesConfirmed':False,
                'quantityConfirmed':False,'obsoleteConfirmed':False,'confirmedByUserId':'commercial','actorUserId':'operator','isProxy':True,'confirmedAt':timezone.now().isoformat()}}
        self.prepared={'documentDate':'2026-11-30','requesterUserId':'sales','companySubjectId':'company','companyName':'我方公司',
            'packagingMethod':'','warrantyPeriod':'','note':'','lines':[row],'attachments':[],'sourceSignature':digest(source_rows(self.order))}
        ProcurementPreparation.objects.create(order=self.order,data=self.prepared)
        self.patches=[patch('production_order_new_api.procurement_bridge.releases.company'),
            patch('production_order_new_api.procurement_bridge.releases.validate_people'),
            patch('production_order_new_api.procurement_bridge.releases.catalog',return_value={'items':[{'productArchiveId':'1','productArchiveRevision':'r1'}]})]
        for item in self.patches:item.start();self.addCleanup(item.stop)

    def command(self,**changes):return {'operationId':str(uuid4()),'expectedUpdatedAt':self.order.updated_at.isoformat(),'action':'upsert','reason':'',**changes}

    def receipt(self,release,version=1,status='applied'):
        return {'operationId':str(uuid4()),'releaseId':str(release.pk),'sourceOrderId':str(self.order.pk),'sourceRevision':str(release.revision),
            'contentSignature':release.content_signature,'status':status,'procurementDocumentId':str(self.document_id),'procurementTaskId':str(self.task_id),
            'procurementTaskNumber':'CG-test','resultVersion':str(version),'processedAt':timezone.now().isoformat(),'issues':[]}

    def returned(self,release,version=2):
        event=str(uuid4())
        return {'operationId':event,'eventId':event,'eventType':'intake_returned','releaseId':str(release.pk),'sourceOrderId':str(self.order.pk),
            'sourceRevision':str(release.revision),'contentSignature':release.content_signature,'procurementDocumentId':str(self.document_id),
            'procurementTaskId':str(self.task_id),'procurementTaskNumber':'CG-test','resultVersion':str(version),'intakeStatus':'returned',
            'reviewId':str(uuid4()),'reviewRound':1,'occurredAt':timezone.now().isoformat(),
            'operator':{'userId':'buyer','actorUserId':'buyer','isProxy':False,'name':'采购'},
            'return':{'returnId':str(uuid4()),'origin':'intake_review','reason':'补充资料','issues':[]}}

    def test_explicit_idempotent_publication_without_contract(self):
        cmd=self.command();release,created=publish(self.request,self.order.pk,cmd)
        self.assertTrue(created);self.assertEqual(release.snapshot['payload']['contractNumber'],'')
        self.assertEqual(release.snapshot['payload']['lines'][0]['quantity'],'10.123000')
        self.assertEqual(publish(self.request,self.order.pk,cmd)[0].pk,release.pk)
        self.assertEqual(publish(self.request,self.order.pk,self.command())[0].pk,release.pk)
        self.assertEqual(ProcurementRelease.objects.count(),1)
        with self.assertRaises(BridgeError):publish(self.request,self.order.pk,{**cmd,'reason':'conflict'})

    def test_split_restart_does_not_block_publication_or_replace_existing_release(self):
        release,_=publish(self.request,self.order.pk,self.command())
        self.order.execution_history=[{'action':'restart_stage','after':{'stage':'split'}}];self.order.save()
        self.assertEqual(publish(self.request,self.order.pk,self.command())[0].pk,release.pk)
        self.assertEqual(ProcurementRelease.objects.get().pk,release.pk)

    def test_unconfirmed_stages_do_not_block_valid_procurement_publication(self):
        self.order.locked_at = None
        self.order.split_locked_at = None
        self.order.save()
        release, created = publish(self.request, self.order.pk, self.command())
        self.assertTrue(created)
        self.assertEqual(release.snapshot['payload']['lines'][0]['quantity'], '10.123000')
        self.order.refresh_from_db()
        self.assertIsNone(self.order.locked_at)
        self.assertIsNone(self.order.split_locked_at)

    def test_late_business_event_is_not_masked_by_technical_watermark(self):
        release,_=publish(self.request,self.order.pk,self.command());self.document_id=uuid4();self.task_id=uuid4()
        technical=self.receipt(release,3);accept(technical,'receipt')
        returned=self.returned(release,2);accept(returned,'intake')
        projection=ProcurementProjection.objects.get(order=self.order)
        self.assertEqual(projection.receipt_version,3);self.assertEqual(projection.intake_version,2)
        self.assertEqual(projection.intake['intakeStatus'],'returned')
        self.assertEqual(ProcurementReturn.objects.get().status,'open')
        self.assertFalse(accept(returned,'intake')[1])
        changed=deepcopy(returned);changed['return']['reason']='changed'
        with self.assertRaises(BridgeError):accept(changed,'intake')

    def test_business_event_waits_for_receipt_then_restarts_split_once(self):
        release,_=publish(self.request,self.order.pk,self.command());self.document_id=uuid4();self.task_id=uuid4()
        returned=self.returned(release);response,_=accept(returned,'intake');self.assertFalse(response['projectionApplied'])
        self.order.refresh_from_db()
        self.assertFalse(self.order.execution_history)
        original_version = self.order.updated_at
        accept(self.receipt(release),'receipt');back=ProcurementReturn.objects.get()
        self.order.refresh_from_db()
        self.assertGreater(self.order.updated_at, original_version)
        self.assertEqual(self.order.execution_history[-1]["after"]["procurementReturnEventId"], returned["eventId"])
        restarted_version = self.order.updated_at
        cmd=self.command(returnResolution={'returnId':str(back.pk),'expectedReturnVersion':str(back.version),'resolutionNote':'核实原资料无需修改'})
        with self.assertRaises(BridgeError) as denied:
            publish(self.request,self.order.pk,cmd)
        self.assertEqual(denied.exception.code, "RETURN_SPLIT_CONFIRMATION_REQUIRED")
        accept(returned, "intake")
        accept(self.receipt(release, 3, "replayed"), "receipt")
        self.order.refresh_from_db()
        self.assertEqual(self.order.updated_at, restarted_version)
        self.assertEqual(ProcurementRelease.objects.count(), 1)

    def test_late_return_is_retained_without_restarting_split_after_newer_intake(self):
        release, _ = publish(self.request, self.order.pk, self.command())
        self.document_id, self.task_id = uuid4(), uuid4()
        accept(self.receipt(release), "receipt")
        returned = self.returned(release)
        later = self.returned(release, 3)
        later.pop("return")
        later.update(eventType="intake_approved", intakeStatus="pending_receive")
        accept(later, "intake")
        accept(returned, "intake")
        self.assertEqual(ProcurementReturn.objects.count(), 1)
        self.assertEqual(ProcurementProjection.objects.get().intake["eventId"], later["eventId"])
        self.order.refresh_from_db()
        self.assertFalse(self.order.execution_history)

    def test_fixed_scan_boundary_and_cursor_query_binding(self):
        release,_=publish(self.request,self.order.pk,self.command())
        result=page(RequestFactory().get('/'), 'releases','procurement-management-backend')
        self.assertEqual(result['snapshotSequence'],str(release.sequence))
        new,_=publish(self.request,self.order.pk,self.command(action='withdraw',reason='分页期间正式撤回'))
        delta=page(RequestFactory().get('/',{'afterSequence':result['snapshotSequence']}),'changes','procurement-management-backend')
        self.assertEqual([r['releaseId'] for r in delta['items']],[str(new.pk)])

    def test_browser_preparation_is_local_read_and_contains_real_attachments(self):
        from .procurement_bridge.views import browser
        with patch('production_order_new_api.procurement_bridge.preparation.catalog',side_effect=AssertionError('GET must be local')):
            self.request.method='GET'
            response=browser(self.request,self.order.pk,'preparation')
        import json
        data=json.loads(response.content)
        self.assertEqual(response.status_code,200,data);self.assertEqual(data['item']['availableAttachments'],[])
        self.assertEqual(data['item']['defaults']['companySubjectId'],'company')

    def test_sales_cannot_publish_even_when_owning_order(self):
        self.request.auth_user_id='sales';self.request._order_stage_access=('sales',{'sales'})
        with self.assertRaises(BridgeError) as error:publish(self.request,self.order.pk,self.command())
        self.assertEqual(error.exception.status,403);self.assertFalse(ProcurementRelease.objects.exists())

    def test_withdraw_pending_does_not_unlock_source(self):
        from .procurement_bridge.guards import protected
        from .services import DomainError
        publish(self.request,self.order.pk,self.command())
        withdrawal,_=publish(self.request,self.order.pk,self.command(action='withdraw',reason='需要修订'))
        self.assertTrue(protected(self.order.pk))
        self.order.project_name='未确认撤回前修改'
        with self.assertRaises(DomainError):self.order.save()
        self.document_id=None;self.task_id=None
        event=self.receipt(withdrawal,1,'withdrawn');event['procurementDocumentId']=None;event['procurementTaskId']=None
        accept(event,'receipt');self.assertFalse(protected(self.order.pk))

    def test_direct_source_line_edit_is_protected(self):
        from .services import DomainError
        publish(self.request,self.order.pk,self.command())
        line=self.order.lines.get();line.quantity=Decimal('50')
        with self.assertRaises(DomainError):line.save()
        line.refresh_from_db();self.assertEqual(line.quantity,Decimal('10.123'))

    def test_invalid_nested_row_and_date_return_validation_error(self):
        from .procurement_bridge.preparation import build_preparation
        data={k:v for k,v in self.prepared.items() if k not in ('companyName','sourceSignature')}
        with patch('production_order_new_api.procurement_bridge.preparation.company',return_value={'id':'company','companyName':'我方公司'}), patch('production_order_new_api.procurement_bridge.preparation.validate_people'):
            data['lines']=[None]
            with self.assertRaises(BridgeError):build_preparation(self.request,self.order,data)
            data['lines']=[{'sourceLineId':source_rows(self.order)[0]['sourceLineId'],'requiresProcurement':True,'requestedDueDate':None}]
            with self.assertRaises(BridgeError):build_preparation(self.request,self.order,data)

    def test_full_scan_does_not_lose_concurrent_change_after_boundary(self):
        from .procurement_bridge.models import ProcurementReleaseClock
        first,_=publish(self.request,self.order.pk,self.command())
        initial={str(self.order.pk):'1'}
        for index in range(20):
            other=SalesOrderRecord.objects.create(project_name='分页订单')
            row=ProcurementRelease.objects.create(order=other,revision=1,sequence=index+2,action='upsert',company_subject_id='company',
                source_order_number=f'DD-{index}',business_signature='b',content_signature='s',snapshot={},canonical_content='{}')
            initial[str(other.pk)]='1'
        ProcurementReleaseClock.objects.filter(pk='v1').update(sequence=21)
        factory=RequestFactory()
        first_page=page(factory.get('/',{'pageSize':20}),'releases','procurement-management-backend')
        newer,_=publish(self.request,self.order.pk,self.command(action='withdraw',reason='分页过程中修改'))
        second=page(factory.get('/',{'pageSize':20,'cursor':first_page['nextCursor']}),'releases','procurement-management-backend')
        self.assertEqual({row['sourceOrderId']:row['sourceRevision'] for row in first_page['items']+second['items']},initial)
        changes=page(factory.get('/',{'afterSequence':first_page['snapshotSequence']}),'changes','procurement-management-backend')
        self.assertEqual([row['releaseId'] for row in changes['items']],[str(newer.pk)])

    def test_saved_procurement_data_starts_stage_without_confirming_it(self):
        from .services.order_stage_restart import stage_progress
        self.order.execution_history=[{'action':'save_procurement_preparation','after':{'stage':'procurement','lineCount':1}}]
        stages=stage_progress(self.order,{})
        self.assertEqual(stages['procurement']['state'],'current')
        self.assertFalse(stages['procurement']['confirmed'])

    def test_close_during_directory_lookup_rechecks_locked_order(self):
        from .procurement_bridge.preparation import save_preparation
        def close_then_prepare(*args):
            SalesOrderRecord.objects.filter(pk=self.order.pk).update(archived_at=timezone.now())
            return deepcopy(self.prepared)
        with patch('production_order_new_api.procurement_bridge.preparation.build_preparation',side_effect=close_then_prepare):
            with self.assertRaises(BridgeError) as error:
                save_preparation(self.request,self.order.pk,{'expectedUpdatedAt':self.order.updated_at.isoformat(),'preparation':{}})
        self.assertEqual(error.exception.code,'ORDER_CLOSED')

    def test_legacy_null_nested_details_do_not_break_independent_saves(self):
        self.order.details={'productLines':None,'sectionOverrides':None,'projectInfo':None}
        self.order.save()
        self.order.details={'productLines':'legacy','sectionOverrides':[],'projectInfo':False}
        self.order.save()
