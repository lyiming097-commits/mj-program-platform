from copy import deepcopy
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from django.test import TestCase
from django.utils import timezone
from ..catalogs.models import Ledger,Item
from ..product_sync.models import ProductSyncBinding
from ..commerce_bridge.protocol import signature,BridgeError,quantity,canonical
from ..commerce_bridge.intake import apply_release
from ..commerce_bridge.models import (
    CommerceDelivery, CommerceInbox, CommerceLedgerMapping, CommerceLineMapping, CommerceSource, CommerceSyncState,
)
from ..tasks.models import TaskAssignment,TaskPreparationRegistration
from ..demands.models import DemandDocument


def release_fixture(order_id=None,revision=1,lines=1):
    now=timezone.now().isoformat();original={'itemCode':'A','itemName':'产品A','unit':'台','quantity':'20.000001'}
    match={'original':original,'final':original,'sourceProductRevision':'revision-1','explicitSelection':True,
        'differencesConfirmed':False,'quantityConfirmed':False,'obsoleteConfirmed':False,'confirmedByUserId':'commercial',
        'actorUserId':'operator','isProxy':True,'confirmedAt':now}
    row={'sourceLineId':'line-1','sourceContractLineId':'parent-1','lineNo':1,'productArchiveId':'1','productArchiveRevision':'revision-1',
        **original,'model':'','brand':'','perUnitQuantity':'2.000000','requestedDueDate':'2026-12-25','isCustom':False,
        'customizationContent':'','materialAttribute':'','salesType':'','shippingMethod':'','labelContent':'','note':'','productMatch':match}
    rows=[{**deepcopy(row),'sourceLineId':f'line-{i}','lineNo':i} for i in range(1,lines+1)]
    payload={'companySubjectId':'subject-A','companyName':'公司A','documentDate':'2026-11-30','title':'采购测试需求',
        'customerId':'customer-A','customerName':'客户A','projectName':'项目A','contractNumber':'','requesterUserId':'sales',
        'salesUserId':'sales','businessUserId':'commercial','packagingMethod':'','orderType':'','warrantyPeriod':'',
        'requestedDueDate':'2026-12-25','deliveryTerms':'预付款后25天','note':'','lines':rows,'attachments':[]}
    release={'contractVersion':'commerce-procurement-v1','releaseId':str(uuid4()),'sourceApp':'production-order-new',
        'sourceOrderId':str(order_id or uuid4()),'sourceOrderNumber':'DD-test','sourceRevision':str(revision),'sourceUpdatedAt':now,
        'action':'upsert','publishedAt':now,'publishedBy':{'userId':'commercial','actorUserId':'operator','isProxy':True},'payload':payload}
    release['contentSignature']=signature(release)
    return release


class CommerceBridgeTests(TestCase):
    def setUp(self):
        self.ledger=Ledger.objects.create(code='A',name='公司A',subject_id='subject-A',created_by_user_id='admin')
        self.item=Item.objects.create(code='A',name='产品A',unit='台',kind='finished',default_supply='buy',created_by_user_id='admin')
        ProductSyncBinding.objects.create(source_product_id=1,item=self.item,observed_revision='revision-1',applied_revision='revision-1',
            observed_at=timezone.now(),status='ready',source_snapshot={'code':'A','name':'产品A','unit':'台'})

    def test_atomic_create_replay_no_contract_no_float_or_double_multiply(self):
        release=release_fixture();first=apply_release(release);again=apply_release(release)
        source=CommerceSource.objects.get();self.assertEqual(source.task.products.count(),1)
        self.assertEqual(source.task.products.get().quantity,Decimal('20.000001'))
        self.assertEqual(source.document.contract_number,'');self.assertEqual(source.document.business_user_id,'commercial')
        self.assertEqual(source.task.reviews.count(),1);self.assertEqual(first.payload['status'],'applied');self.assertEqual(again.payload['status'],'replayed')
        self.assertFalse(source.task.received_at);self.assertEqual(source.task.status,'pending_review')

    def test_reorder_preserves_ids_and_new_review(self):
        release=release_fixture(lines=2);apply_release(release)
        before={x.source_line_id:x.task_product_id for x in CommerceLineMapping.objects.all()}
        newer=deepcopy(release);newer.update(releaseId=str(uuid4()),sourceRevision='2')
        newer['payload']['lines'].reverse()
        for index,row in enumerate(newer['payload']['lines'],1):row['lineNo']=index
        newer['contentSignature']=signature(newer)
        result=apply_release(newer)
        self.assertEqual(result.payload['status'],'applied',result.payload)
        self.assertEqual(before,{x.source_line_id:x.task_product_id for x in CommerceLineMapping.objects.all()})
        self.assertEqual(CommerceSource.objects.get().task.reviews.count(),2)
        self.assertEqual(apply_release(release).payload['status'],'ignored_older')

    def test_one_bad_line_rolls_back_entire_task_and_receipts(self):
        release=release_fixture(lines=2);release['payload']['lines'][1]['productArchiveId']='99';release['contentSignature']=signature(release)
        with self.assertRaises(BridgeError):apply_release(release)
        self.assertEqual(DemandDocument.objects.count(),0);self.assertEqual(CommerceDelivery.objects.count(),0)
        self.assertEqual(CommerceSource.objects.count(),0)

    def test_partial_receipt_blocks_changes_and_withdrawal(self):
        release=release_fixture();apply_release(release);source=CommerceSource.objects.get();product=source.task.products.get()
        TaskAssignment.objects.create(ledger=self.ledger,task=source.task,task_product=product,purchaser_user_id='buyer',
            purchaser_name='采购',received_at=timezone.now(),created_by_user_id='admin')
        newer=deepcopy(release);newer.update(releaseId=str(uuid4()),sourceRevision='2');newer['payload']['note']='changed';newer['contentSignature']=signature(newer)
        self.assertEqual(apply_release(newer).payload['status'],'change_required')
        newer.update(action='withdraw',payload={'companySubjectId':'subject-A','reason':'撤回','effectiveAt':timezone.now().isoformat()});newer['contentSignature']=signature(newer)
        self.assertEqual(apply_release(newer).payload['status'],'change_required')
        source.refresh_from_db();self.assertEqual(source.applied_revision,1)

    def test_ambiguous_disabled_and_other_company_mapping(self):
        other=Ledger.objects.create(code='B',name='公司B',subject_id='subject-B',created_by_user_id='admin')
        release=release_fixture();release['payload']['companySubjectId']='subject-B';release['contentSignature']=signature(release)
        apply_release(release);self.assertEqual(CommerceSource.objects.get().ledger_id,other.pk)
        Ledger.objects.create(code='A2',name='公司A2',subject_id='subject-A',created_by_user_id='admin')
        with self.assertRaises(BridgeError) as caught:apply_release(release_fixture())
        self.assertEqual(caught.exception.code,'LEDGER_MAPPING_REQUIRED')
        CommerceLedgerMapping.objects.create(company_subject_id='subject-A',ledger=self.ledger,updated_by_user_id='admin')
        self.ledger.enabled=False;self.ledger.save()
        with self.assertRaises(BridgeError) as caught:apply_release(release_fixture())
        self.assertEqual(caught.exception.code,'LEDGER_DISABLED')

    def test_signature_unknown_field_and_decimal_boundary(self):
        release=release_fixture();release['payload']['note']='tamper'
        with self.assertRaises(BridgeError):apply_release(release)
        release=release_fixture();release['payload']['lines'][0]['supplierPrice']='10';release['contentSignature']=signature(release)
        with self.assertRaises(BridgeError):apply_release(release)
        self.assertEqual(quantity('9999999999999999.123456000'),'9999999999999999.123456')
        for invalid in (1.2,'1e3','0','1.0000001'):
            with self.assertRaises(BridgeError):quantity(invalid)

    def test_return_resubmission_preserves_task_and_failed_files_keep_returned(self):
        from ..commerce_bridge.events import business_event
        release=release_fixture();apply_release(release);source=CommerceSource.objects.get()
        task_id=source.task_id;line_id=source.task.products.get().pk
        source.task.status='returned';source.task.save()
        review=source.task.reviews.get();review.status='returned';review.save()
        event=business_event(source,'intake_returned',ctx=SimpleNamespace(user_id='buyer',actor_user_id='proxy',is_proxy=True),reason='核实定制')
        newer=deepcopy(release);newer.update(releaseId=str(uuid4()),sourceRevision='2')
        newer['returnResolution']={'returnId':event.payload['return']['returnId'],'returnEventId':str(event.pk),
            'returnedReleaseId':release['releaseId'],'returnedSourceRevision':'1','resolutionNote':'已核实，无需改动'}
        broken=deepcopy(newer);broken['payload']['attachments']=[{'attachmentId':'file','filename':'a.pdf','contentType':'application/pdf','size':'6','sha256':'0'*64,'purpose':'supplement','sourceLineIds':[]}];broken['contentSignature']=signature(broken)
        with self.assertRaises(BridgeError):apply_release(broken)
        source.refresh_from_db();self.assertEqual(source.task.status,'returned');self.assertEqual(source.returns.get().status,'open')
        newer['contentSignature']=signature(newer);apply_release(newer);source.refresh_from_db()
        self.assertEqual(source.task_id,task_id);self.assertEqual(source.task.products.get().pk,line_id)
        self.assertEqual(source.task.status,'pending_review');self.assertEqual(source.task.reviews.count(),2)
        self.assertEqual(source.returns.get().status,'resubmitted')
        apply_release(newer);self.assertEqual(source.task.reviews.count(),2)
        source.refresh_from_db()
        business_event(source,'intake_approved',ctx=SimpleNamespace(user_id='buyer',actor_user_id='buyer',is_proxy=False))
        self.assertEqual(source.returns.get().status,'resolved')

    def test_removal_keeps_tombstone_and_reuse_rejected(self):
        release=release_fixture(lines=2);apply_release(release)
        newer=deepcopy(release);newer.update(releaseId=str(uuid4()),sourceRevision='2');newer['payload']['lines']=newer['payload']['lines'][:1];newer['contentSignature']=signature(newer)
        self.assertEqual(apply_release(newer).payload['status'],'applied')
        self.assertFalse(CommerceLineMapping.objects.get(source_line_id='line-2').active)
        latest=deepcopy(release);latest.update(releaseId=str(uuid4()),sourceRevision='3');latest['contentSignature']=signature(latest)
        with self.assertRaises(BridgeError):apply_release(latest)
        self.assertEqual(CommerceSource.objects.get().applied_revision,2)

    def test_outbox_rolls_back_with_failed_new_round(self):
        release=release_fixture()
        with patch('procurement_management_api.commerce_bridge.intake.business_event',side_effect=RuntimeError('simulated crash')):
            with self.assertRaises(RuntimeError):apply_release(release)
        self.assertFalse(CommerceSource.objects.exists());self.assertFalse(CommerceDelivery.objects.exists());self.assertFalse(DemandDocument.objects.exists())

    def test_service_validation_rejects_missing_spoof_and_wrong_app(self):
        from django.test import RequestFactory
        from ..commerce_bridge.transport import authorize
        request=RequestFactory().get('/')
        with self.assertRaises(BridgeError):authorize(request)
        request=RequestFactory().get('/',HTTP_X_INTERNAL_SERVICE='production-order-new-backend',HTTP_X_INTERNAL_AUTH_SECRET='test')
        with patch('procurement_management_api.commerce_bridge.transport.exchange',return_value={'ok':True,'serviceName':'production-order-new-backend','appId':'wrong'}):
            with self.assertRaises(BridgeError):authorize(request)

    def test_worker_recovers_expired_lease_and_lost_delivery_response(self):
        from datetime import timedelta
        from ..commerce_bridge.models import CommerceInbox
        from ..commerce_bridge.worker import consume,send_pending
        release=release_fixture()
        inbox=CommerceInbox.objects.create(release_id=release['releaseId'],source_order_id=release['sourceOrderId'],revision=1,
            snapshot=release,lease_token=uuid4(),lease_until=timezone.now()-timedelta(seconds=1))
        consume();inbox.refresh_from_db();self.assertEqual(inbox.status,'applied')
        self.assertEqual(CommerceSource.objects.count(),1)
        with patch('procurement_management_api.commerce_bridge.worker.call',side_effect=TimeoutError('response lost')):send_pending()
        self.assertTrue(CommerceDelivery.objects.filter(status='pending',attempts=1).exists())
        CommerceDelivery.objects.update(next_attempt_at=timezone.now())
        with patch('procurement_management_api.commerce_bridge.worker.call',return_value={'item':{'accepted':True}}) as send:
            send_pending();self.assertEqual(send.call_count,CommerceDelivery.objects.count())
        self.assertFalse(CommerceDelivery.objects.exclude(status='sent').exists())
        consume();self.assertEqual(DemandDocument.objects.count(),1)

    def test_worker_imports_snapshot_with_legacy_switch_off_and_resumes_incremental(self):
        from ..commerce_bridge.protocol import FEATURES, VERSION
        from ..commerce_bridge.worker import tick

        state = CommerceSyncState.objects.create(enabled=False)
        release = release_fixture()
        keys = ('releaseId', 'sourceOrderId', 'sourceOrderNumber', 'sourceRevision')
        summary = {key: release[key] for key in keys}
        replies = {
            'capabilities': {'contractVersion': VERSION, 'features': FEATURES},
            'releases?pageSize=100': {'items': [summary], 'hasMore': False, 'snapshotSequence': '1'},
            'releases/' + release['releaseId']: {'item': release},
            'changes?pageSize=100&afterSequence=1': {'items': [], 'hasMore': False, 'upperSequence': '1'},
            'receipts': {'item': {'accepted': True}},
            'intake-events': {'item': {'accepted': True}},
        }
        with patch('procurement_management_api.commerce_bridge.worker.call', side_effect=lambda path, *args: replies[path]) as call:
            tick()
            state.refresh_from_db()
            self.assertTrue(state.initialized)
            self.assertEqual(state.checkpoint, 1)
            self.assertFalse(state.enabled)
            self.assertEqual(CommerceInbox.objects.get().status, 'applied')
            source = CommerceSource.objects.get()
            self.assertEqual(source.ledger, self.ledger)
            self.assertEqual(source.task.status, 'pending_review')
            self.assertGreater(source.progress_version, 0)
            self.assertEqual(source.lines.get().progress['actualKitted'], None)
            CommerceSyncState.objects.update(next_attempt_at=timezone.now())
            tick()
            call.assert_any_call('changes?pageSize=100&afterSequence=1')
            self.assertEqual(CommerceSource.objects.get().task_id, source.task_id)
            self.assertEqual(CommerceSource.objects.get().progress_version, source.progress_version)
            self.assertEqual(DemandDocument.objects.count(), 1)

    def test_expired_worker_cannot_overwrite_takeover_result(self):
        from ..commerce_bridge.models import CommerceInbox
        from ..commerce_bridge.worker import consume
        release=release_fixture()
        inbox=CommerceInbox.objects.create(release_id=release['releaseId'],source_order_id=release['sourceOrderId'],revision=1,snapshot=release)
        def takeover(*args):
            CommerceInbox.objects.filter(pk=inbox.pk).update(status='applied',lease_token=uuid4())
            raise TimeoutError('old worker failed after takeover')
        with patch('procurement_management_api.commerce_bridge.worker.archive_files',side_effect=takeover):consume()
        inbox.refresh_from_db();self.assertEqual(inbox.status,'applied')
        self.assertFalse(CommerceDelivery.objects.exists())

    def test_progress_read_rejects_mixed_versions(self):
        from rest_framework.test import APIRequestFactory
        from ..commerce_bridge.views import Internal
        from ..commerce_bridge.progress import source_progress
        apply_release(release_fixture());source=CommerceSource.objects.get()
        def changed(current):
            result=source_progress(current)
            CommerceSource.objects.filter(pk=source.pk).update(progress_version=current.progress_version+1)
            return result
        with patch('procurement_management_api.commerce_bridge.views.authorize'),patch('procurement_management_api.commerce_bridge.views.source_progress',side_effect=changed):
            response=Internal.as_view()(APIRequestFactory().get('/'),action='progress',source_order_id=source.pk)
        self.assertEqual(response.status_code,409);self.assertEqual(response.data['code'],'VERSION_CONFLICT')

from .base import ProcurementMixin

class CommerceBrowserOperations(ProcurementMixin,TestCase):
    def setUp(self):
        super().setUp()
        self.release=release_fixture()
        self.release['payload']['companySubjectId']=self.ledger.subject_id
        self.release['payload']['requesterUserId']='sales';self.release['payload']['businessUserId']='handler'
        ProductSyncBinding.objects.create(source_product_id=1,item=self.item,observed_revision='revision-1',applied_revision='revision-1',
            observed_at=timezone.now(),status='ready',source_snapshot={'code':self.item.code,'name':self.item.name,'unit':self.item.unit})
        row=self.release['payload']['lines'][0]
        row.update(itemCode=self.item.code,itemName=self.item.name,unit=self.item.unit)
        original={key:row[key] for key in ('itemCode','itemName','unit','quantity')}
        row['productMatch'].update(original=original,final=original)
        self.release['contentSignature']=signature(self.release);apply_release(self.release)
        self.source=CommerceSource.objects.get()

    def command(self,decision='return'):
        task=self.task(self.source.task_id)
        return {'operationId':str(uuid4()),'expectedVersion':task['version'],'sourceSignature':task['sourceSignature'],
            'decision':decision,'note':'请补齐图纸','issues':[],'assignments':[]}

    def test_auto_configuration_accepts_mapping_save_and_preserves_legacy_switch(self):
        state = CommerceSyncState.objects.create(enabled=False, checkpoint=4)
        path = 'commerce-integration'
        self.api('get', path, user='buyer', status=403)
        result = self.api('get', path)['item']
        self.assertTrue(result['automaticIntake'])
        self.assertTrue(result['enabled'])
        self.assertEqual(result['checkpoint'], '4')
        mappings = [{'companySubjectId': self.ledger.subject_id, 'ledgerId': str(self.ledger.pk)}]
        self.api('post', path, {'mappings': mappings}, user='buyer', status=403)
        self.api('post', path, {'mappings': mappings})
        self.api('post', path, {'enabled': True, 'mappings': mappings})
        denied = self.api('post', path, {'enabled': False, 'mappings': []}, status=409)
        self.assertEqual(denied['code'], 'COMMERCE_CLIENT_UPDATE_REQUIRED')
        self.assertEqual(CommerceLedgerMapping.objects.get().ledger_id, self.ledger.pk)
        state.refresh_from_db()
        self.assertFalse(state.enabled)
        self.assertEqual(state.checkpoint, 4)

    def test_unlinked_history_pauses_both_intake_phases_and_keeps_existing_feedback(self):
        from ..commerce_bridge.worker import tick

        legacy = self.source.document
        legacy.pk = uuid4()
        legacy.number = 'HISTORICAL-1'
        legacy.external_document_id = None
        legacy.save(force_insert=True)
        release = {**self.release, 'releaseId': str(uuid4()), 'sourceOrderId': str(uuid4())}
        release['contentSignature'] = signature(release)
        inbox = CommerceInbox.objects.create(release_id=release['releaseId'], source_order_id=release['sourceOrderId'],
            revision=1, snapshot=release)
        with patch('procurement_management_api.commerce_bridge.worker.call', return_value={'item': {'accepted': True}}) as call:
            tick()
            self.assertNotIn('capabilities', [args.args[0] for args in call.call_args_list])
            inbox.refresh_from_db()
            self.assertEqual(inbox.status, 'pending')
            self.assertEqual(CommerceSource.objects.count(), 1)
            self.assertFalse(self.source.deliveries.exclude(status='sent').exists())
            self.source.refresh_from_db()
            self.assertGreater(self.source.progress_version, 0)
            self.assertIn('历史商务来源', self.api('get', 'commerce-integration')['item']['intakeBlockedReason'])
            DemandDocument.objects.filter(pk=legacy.pk).update(source_app='manual-upload')
            tick()
            call.assert_any_call('capabilities')
            inbox.refresh_from_db()
            self.assertEqual(inbox.status, 'applied', inbox.error)
            self.assertEqual(CommerceSource.objects.count(), 2)
            self.assertEqual(self.api('get', 'commerce-integration')['item']['intakeBlockedReason'], '')

    def test_retry_after_mapping_ambiguity_creates_only_one_task(self):
        from ..commerce_bridge.worker import consume

        subject = 'subject-needing-mapping'
        ledger = Ledger.objects.create(code='ALT-A', name='可用账套', subject_id=subject, created_by_user_id='manager')
        Ledger.objects.create(code='ALT-B', name='同主体另一账套', subject_id=subject, created_by_user_id='manager')
        release = deepcopy(self.release)
        release.update(releaseId=str(uuid4()), sourceOrderId=str(uuid4()))
        release['payload']['companySubjectId'] = subject
        release['contentSignature'] = signature(release)
        inbox = CommerceInbox.objects.create(release_id=release['releaseId'], source_order_id=release['sourceOrderId'],
            revision=1, snapshot=release)

        consume()
        inbox.refresh_from_db()
        self.assertEqual(inbox.status, 'blocked')
        self.assertEqual(inbox.error['code'], 'LEDGER_MAPPING_REQUIRED')
        source = CommerceSource.objects.get(pk=inbox.source_order_id)
        self.assertIsNone(source.task_id)

        self.api('post', 'commerce-integration', {'mappings': [{'companySubjectId': subject, 'ledgerId': str(ledger.pk)}]})
        self.api('post', f'commerce-integration/inbox/{inbox.pk}/retry', {})
        consume()
        source.refresh_from_db()
        self.assertIsNotNone(source.task_id)
        self.assertEqual(source.ledger_id, ledger.pk)
        self.assertEqual(CommerceInbox.objects.get(pk=inbox.pk).status, 'applied')
        consume()
        self.assertEqual(CommerceSource.objects.get(pk=source.pk).task_id, source.task_id)
        self.assertEqual(DemandDocument.objects.count(), 2)

    def test_return_api_authority_proxy_audit_and_retry(self):
        command=self.command()
        self.api('post',f'tasks/{self.source.task_id}/review',command,user='buyer',status=403)
        self.api('post',f'tasks/{self.source.task_id}/review',command,user='manager',actor='admin')
        event=self.source.deliveries.filter(kind='intake',payload__eventType='intake_returned').get()
        self.assertEqual(event.payload['operator']['actorUserId'],'admin')
        self.api('post',f'tasks/{self.source.task_id}/review',command,user='manager',actor='admin')
        self.assertEqual(self.source.returns.count(),1)
        data=self.api('get',f'tasks/{self.source.task_id}/commerce-source')
        self.assertEqual(data['returns'][0]['deliveryStatus'],'pending')

    def test_reassignment_sends_no_receipt_and_real_receipts_roll_up(self):
        # Extend the initial release before its first approval.
        release = deepcopy(self.release)
        release.update(sourceOrderId=str(uuid4()), releaseId=str(uuid4()))
        extra = deepcopy(release['payload']['lines'][0])
        extra['sourceLineId'] = str(uuid4())
        extra['lineNo'] = 2
        release['payload']['lines'].append(extra)
        release['contentSignature'] = signature(release)
        apply_release(release)
        self.source = CommerceSource.objects.get(pk=release['sourceOrderId'])
        path = f'tasks/{self.source.task_id}'
        initial = self.task(self.source.task_id)
        first, second = [product['id'] for product in initial['products']]
        task = self.api('post', f'{path}/review', {
            **self.command('approve'),
            'assignments': [{'productId': product, 'purchaserUserId': 'buyer'} for product in (first, second)],
        })['item']
        events = self.source.deliveries.filter(kind='intake')
        before = list(events.order_by('result_version').values_list('pk', flat=True))
        base = {'expectedVersion': task['version'], 'sourceSignature': task['sourceSignature']}
        transfer = {**base, 'operationId': str(uuid4()), 'productIds': [],
                    'reassignments': [{'productId': first, 'purchaserUserId': 'buyer2'}]}
        task = self.api('post', f'{path}/receive', transfer, user='buyer')['item']
        replay = self.api('post', f'{path}/receive', transfer, user='buyer')['item']
        self.assertEqual(replay['version'], task['version'])
        self.source.refresh_from_db()
        self.assertEqual(self.source.intake_status, 'pending_receive')
        self.assertEqual(list(events.order_by('result_version').values_list('pk', flat=True)), before)
        for index, (product, user, status) in enumerate([
            (second, 'buyer', 'partially_received'), (first, 'buyer2', 'received'),
        ], start=1):
            task = self.api('post', f'{path}/receive', {
                'operationId': str(uuid4()), 'expectedVersion': task['version'],
                'sourceSignature': task['sourceSignature'], 'productIds': [product],
            }, user=user)['item']
            self.source.refresh_from_db()
            self.assertEqual(self.source.intake_status, status)
            self.assertEqual(events.count(), len(before) + index)
            event = events.latest('result_version')
            self.assertEqual(event.payload['intakeStatus'], status)
            self.assertEqual(event.payload['operator']['userId'], user)

    def test_blank_reason_and_foreign_line_rejected_atomically(self):
        command=self.command();command['note']=''
        self.api('post',f'tasks/{self.source.task_id}/review',command,status=400)
        command=self.command();command['issues']=[{'code':'CORRECTION','field':'','sourceLineId':'foreign','message':'问题'}]
        self.api('post',f'tasks/{self.source.task_id}/review',command,status=409)
        self.source.task.refresh_from_db();self.assertEqual(self.source.task.status,'pending_review');self.assertFalse(self.source.returns.exists())

    def test_return_and_outbox_are_one_transaction(self):
        command=self.command();before=self.source.deliveries.count()
        with patch('procurement_management_api.commerce_bridge.events.business_event',side_effect=RuntimeError('crash')):
            with self.assertRaises(RuntimeError):self.api('post',f'tasks/{self.source.task_id}/review',command)
        self.source.task.refresh_from_db();self.assertEqual(self.source.task.status,'pending_review')
        self.assertEqual(self.source.deliveries.count(),before);self.assertFalse(self.source.returns.exists())

    def test_missing_operation_id_rejected_without_review(self):
        command=self.command();command.pop('operationId')
        self.api('post',f'tasks/{self.source.task_id}/review',command,status=400)
        self.assertFalse(self.source.returns.exists())


class CommerceExactCatalogTests(TestCase):
    """Exact lookup must return duplicates beyond normal page boundaries."""
    setUp=CommerceBridgeTests.setUp

    def lookup(self, params):
        from rest_framework.test import APIRequestFactory
        from ..commerce_bridge.views import Internal
        request=APIRequestFactory().get('/',params)
        with patch('procurement_management_api.commerce_bridge.views.authorize'):
            return Internal.as_view()(request,action='catalog-products')

    def test_exact_code_returns_all_candidates_and_preserves_legacy_ids(self):
        import json
        for index in range(2,23):
            item=Item.objects.create(code=f'A-{index}',name='另一个',unit='台',kind='finished',default_supply='buy',created_by_user_id='admin')
            ProductSyncBinding.objects.create(source_product_id=index,item=item,observed_revision='r1',applied_revision='r1',
                observed_at=timezone.now(),status='ready',source_snapshot={'code':'A','name':'另一个','unit':'台'})
        response=self.lookup({'codes':json.dumps(['A']),'pageSize':20})
        self.assertEqual(response.status_code,200,response.data)
        self.assertTrue(response.data['exactCodes']);self.assertEqual(len(response.data['items']),22)
        self.assertEqual(len(self.lookup({'ids':'1'}).data['items']),1)
        self.assertEqual(self.lookup({'codes':json.dumps(['AA'])}).data['items'],[])
        self.assertEqual(self.lookup({'codes':'not-json'}).status_code,400)
        self.assertEqual(self.lookup({'codes':json.dumps(['A']*501)}).status_code,400)
