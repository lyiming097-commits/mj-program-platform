"""Isolated outbox lifecycle, transaction fences and exact identity matching."""
import copy
import json
from datetime import timedelta
from io import StringIO
from uuid import uuid4
from unittest.mock import patch
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import transaction
from django.test import TestCase, RequestFactory
from django.utils import timezone
from .domain.sales_records import SalesOrderRecord, SalesOrderLine
from .procurement_bridge import automatic as auto
from .procurement_bridge.models import ProcurementPreparation, ProcurementPublicationJob as Job, ProcurementRelease
from .procurement_bridge.preparation import actor, save_preparation, source_rows
from .procurement_bridge.protocol import BridgeError
from .procurement_bridge.views import browser


class AutomaticPublicationTests(TestCase):
    def setUp(self):
        self.request=RequestFactory().post('/')
        self.request.auth_user_id='commercial';self.request.auth_actor_user_id='operator'
        self.request._order_stage_access=('commercial',{'handler'})
        self.order=SalesOrderRecord.objects.create(project_name='隔离测试',customer_name='客户',crm_customer_id='customer',
            owner_user_id='sales',business_user_id='commercial',crm_company_entity_id='company',split_locked_at=timezone.now(),
            details={'delivery':{'date':'2026-12-20'}})
        SalesOrderLine.objects.create(order=self.order,crm_product_line_id='parent',kingdee_code='A',product_name='产品',unit='台',quantity='10.123')
        self.product={'productArchiveId':'1','productArchiveRevision':'r1','itemCode':'A','itemName':'产品','model':'','brand':'','unit':'台','obsolete':False}
        def products(params):
            return {'ok':True,'items':[copy.deepcopy(self.product)],'exactCodes':True}
        for path,kwargs in [('automatic.catalog',{'side_effect':products}),('preparation.catalog',{'side_effect':products}),
                ('releases.catalog',{'side_effect':products}),('preparation.company',{'return_value':{'id':'company','companyName':'公司'}}),
                ('releases.company',{}),('automatic.validate_people',{}),('preparation.validate_people',{}),('releases.validate_people',{})]:
            self.enterContext(patch('production_order_new_api.procurement_bridge.'+path,**kwargs))

    def enqueue(self):
        self.order.refresh_from_db()
        with transaction.atomic(): return auto.enqueue(self.order,actor(self.request),reason='confirmation')

    def current(self): return Job.objects.filter(order=self.order).latest('generation')

    def test_confirmed_queue_publishes_without_http_inside_confirmation(self):
        job=self.enqueue()
        self.assertEqual(ProcurementRelease.objects.count(),0)
        self.assertEqual(job.operator,{'userId':'commercial','actorUserId':'operator','isProxy':True})
        auto.tick()
        self.assertEqual(self.current().status,'published',self.current().issues)
        release=ProcurementRelease.objects.get()
        self.assertEqual(release.snapshot['publishedBy'],job.operator)
        self.assertEqual(release.snapshot['payload']['lines'][0]['quantity'],'10.123000')
        self.assertEqual(release.snapshot['payload']['lines'][0]['productArchiveId'],'1')
        self.assertEqual(auto.tick(),0)
        self.assertEqual(self.enqueue().pk,job.pk)

    def test_missing_dates_wait_and_partial_save_automatically_resumes(self):
        self.order.details={};self.order.save()
        self.enqueue();auto.tick()
        job=self.current();self.assertEqual(job.status,'waiting_data')
        self.assertTrue(any(i['field']=='requestedDueDate' for i in job.issues))
        self.assertFalse(ProcurementRelease.objects.exists())
        self.order.refresh_from_db()
        draft=auto.bootstrap(self.order)[0]
        draft.pop('sourceSignature');draft['lines'][0]['requestedDueDate']='2026-12-22'
        save_preparation(self.request,self.order.pk,{'expectedUpdatedAt':self.order.updated_at.isoformat(),'allowIncomplete':True,'preparation':draft})
        auto.tick();self.assertEqual(self.current().status,'published',self.current().issues)

    def test_unconfirmed_save_does_not_enqueue(self):
        self.order.split_locked_at=None;self.order.save()
        self.assertIsNone(self.enqueue());self.assertFalse(Job.objects.exists())

    def test_all_excluded_never_publishes_empty(self):
        self.order.execution_history=[{'action':'record_stage_disposition','after':{'stage':'procurement','disposition':'not_required'}}]
        self.order.save();self.enqueue();auto.tick()
        self.assertEqual(self.current().status,'not_required');self.assertFalse(ProcurementRelease.objects.exists())

    def test_explicit_line_exclusion_retained(self):
        prep=auto.bootstrap(self.order)[0];prep['lines'][0]['requiresProcurement']=False
        ProcurementPreparation.objects.create(order=self.order,data=prep)
        self.enqueue();auto.tick();self.assertEqual(self.current().status,'not_required')

    def test_product_id_is_not_crm_id_and_strict_matching(self):
        for mismatch in ({'itemCode':'B'},{'itemName':'不同产品'},{'model':'不同规格'},{'unit':'件'},{'obsolete':True}):
            with self.subTest(mismatch=mismatch):
                self.product.update(mismatch)
                draft,issues=auto.bootstrap(self.order)
                self.assertEqual(draft['lines'][0]['productArchiveId'],'')
                self.assertTrue(any(i['field']=='productArchiveId' for i in issues))
                self.product.update(itemCode='A',itemName='产品',model='',unit='台',obsolete=False)

    def test_duplicate_code_is_not_unique_even_if_one_candidate_matches(self):
        with patch.object(auto,'catalog',return_value={'exactCodes':True,'items':[self.product,{**self.product,'productArchiveId':'2','itemName':'另一个'}]}):
            draft,issues=auto.bootstrap(self.order)
        self.assertEqual(draft['lines'][0]['productArchiveId'],'');self.assertTrue(issues)

    def test_old_catalog_cannot_silently_auto_match(self):
        with patch.object(auto,'catalog',return_value={'items':[self.product]}):
            with self.assertRaises(BridgeError): auto.bootstrap(self.order)

    def test_restart_cancels_and_reconfirm_generates_new_job(self):
        old=self.enqueue()
        self.order.execution_history=[{'action':'restart_stage','after':{'stage':'split'}}];self.order.save()
        old.refresh_from_db();self.assertEqual(old.status,'cancelled');self.assertEqual(auto.tick(),0)
        self.order.execution_history.append({'action':'confirm_stage','after':{'stage':'split','confirmed':True}});self.order.save()
        self.assertNotEqual(self.current().pk,old.pk);auto.tick();self.assertEqual(self.current().status,'published')

    def test_source_changed_during_remote_call_cannot_publish(self):
        self.enqueue();job=auto.claim()
        def mutate(_):
            self.order.project_name='更新项目';self.order.save()
        with patch.object(auto,'validate_people',side_effect=mutate):auto.process(job)
        job.refresh_from_db();self.assertEqual(job.status,'superseded');self.assertFalse(ProcurementRelease.objects.exists())
        auto.tick();self.assertEqual(self.current().status,'published')

    def test_lease_recovery_and_old_worker_fenced(self):
        self.enqueue();stale=auto.claim()
        Job.objects.filter(pk=stale.pk).update(lease_until=timezone.now()-timedelta(seconds=1))
        recovered=auto.claim();self.assertNotEqual(stale.lease_token,recovered.lease_token)
        auto.process(stale);self.assertFalse(ProcurementRelease.objects.exists())
        auto.process(recovered);self.assertEqual(self.current().status,'published')

    def test_timeout_retry_uses_same_job_then_succeeds(self):
        job=self.enqueue()
        with patch.object(auto,'catalog',side_effect=BridgeError('超时','SOURCE_UNAVAILABLE',503)):
            auto.tick()
        self.assertEqual(self.current().status,'retry')
        Job.objects.filter(pk=job.pk).update(next_attempt_at=timezone.now())
        auto.tick();self.assertEqual(self.current().status,'published')
        self.assertEqual(ProcurementRelease.objects.count(),1)

    def test_commit_after_release_then_worker_crash_replays(self):
        self.enqueue();job=auto.claim()
        with patch.object(auto,'finish') as finished:auto.process(job)
        self.assertEqual(ProcurementRelease.objects.count(),1);self.assertTrue(finished.called)
        Job.objects.filter(pk=job.pk).update(lease_until=timezone.now()-timedelta(seconds=1))
        auto.tick();self.assertEqual(self.current().status,'published');self.assertEqual(ProcurementRelease.objects.count(),1)

    def test_enqueue_rollback_has_no_job(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():self.enqueue();raise RuntimeError('rollback')
        self.assertFalse(Job.objects.exists())

    def test_cancellation_and_archiving_invalidate(self):
        for field,value in [('archived_at',timezone.now()),('lifecycle','cancelled')]:
            with self.subTest(field=field):
                self.order.archived_at=None;self.order.lifecycle='confirmed';self.order.save()
                job=self.enqueue();setattr(self.order,field,value);self.order.save()
                job.refresh_from_db();self.assertEqual(job.status,'cancelled')
        self.assertEqual(auto.tick(),0)

    def test_get_does_not_enqueue_and_published_is_not_integrated(self):
        self.request.method='GET'
        before=Job.objects.count();response=browser(self.request,self.order.pk,'preparation')
        self.assertEqual(response.status_code,200);self.assertEqual(Job.objects.count(),before)
        self.enqueue();auto.tick()
        release=ProcurementRelease.objects.get()
        self.assertEqual(auto.status(self.order,release,None)['state'],'published')
        from .procurement_bridge.models import ProcurementProjection
        projection=ProcurementProjection.objects.get(order=self.order)
        projection.receipt={'releaseId':str(release.pk),'status':'applied'}
        self.assertEqual(auto.status(self.order,release,projection)['state'],'integrated')

    def test_retry_permission_revision_and_idempotence(self):
        self.enqueue();job=auto.claim();auto.finish(job,'waiting_data')
        command={'expectedUpdatedAt':self.order.updated_at.isoformat(),'operationId':str(uuid4())}
        queued=auto.retry(self.request,self.order.pk,command)
        self.assertEqual(str(auto.retry(self.request,self.order.pk,command).pk),str(queued.pk))
        with self.assertRaises(BridgeError):auto.retry(self.request,self.order.pk,{**command,'operationId':str(uuid4()),'expectedUpdatedAt':'stale'})
        outsider=RequestFactory().post('/');outsider.auth_user_id='outsider';outsider._order_stage_access=('outsider',set())
        with self.assertRaises(BridgeError):auto.retry(outsider,self.order.pk,command)

    def test_historical_default_readonly_digest_and_apply_idempotence(self):
        self.order.split_locked_by_id='commercial';self.order.save()
        out=StringIO();call_command('backfill_procurement_publications',stdout=out)
        manifest=json.loads(out.getvalue());self.assertEqual(manifest['orderCount'],1);self.assertFalse(Job.objects.exists())
        with self.assertRaises(CommandError):call_command('backfill_procurement_publications',apply=True,expected_digest='stale',operation_id=str(uuid4()),stdout=StringIO())
        from tempfile import TemporaryDirectory
        from pathlib import Path
        directory=self.enterContext(TemporaryDirectory())
        reviewed=Path(directory)/'reviewed.json';reviewed.write_text(json.dumps(manifest))
        options={'apply':True,'manifest':reviewed,'expected_digest':manifest['digest'],'operation_id':str(uuid4()),'stdout':StringIO()}
        call_command('backfill_procurement_publications',**options);auto.tick()
        call_command('backfill_procurement_publications',**options)
        self.assertEqual(Job.objects.count(),1)
        self.assertEqual(ProcurementRelease.objects.count(),1)

    def test_background_return_requires_explicit_resolution(self):
        self.enqueue();auto.tick()
        from .procurement_bridge.models import ProcurementReturn, ProcurementInboundEvent
        release=ProcurementRelease.objects.get()
        event=ProcurementInboundEvent.objects.create(operation_id=uuid4(),order=self.order,release=release,
            result_version=1,kind='intake',signature='test',payload={})
        ProcurementReturn.objects.create(id=uuid4(),order=self.order,event=event,original={},occurred_at=timezone.now())
        self.order.refresh_from_db()
        auto.retry(self.request,self.order.pk,{'expectedUpdatedAt':self.order.updated_at.isoformat(),'operationId':str(uuid4())})
        auto.tick()
        self.assertEqual(self.current().status,'waiting_return');self.assertEqual(ProcurementRelease.objects.count(),1)

    def receive_return(self):
        from .procurement_bridge.inbound import accept
        from .test_procurement_bridge import ProcurementPublicationTests
        self.enqueue()
        auto.tick()
        release = ProcurementRelease.objects.get()
        self.order.refresh_from_db()
        auto.retry(self.request, self.order.pk, {
            "expectedUpdatedAt": self.order.updated_at.isoformat(), "operationId": str(uuid4()),
        })
        self.document_id, self.task_id = uuid4(), uuid4()
        accept(ProcurementPublicationTests.receipt(self, release), "receipt")
        returned = ProcurementPublicationTests.returned(self, release)
        returned["return"]["origin"] = "before_receipt"
        accept(returned, "intake")
        self.order.refresh_from_db()
        return release, returned

    def confirm_split(self, resolution=None, *, action="confirm_stage", user="commercial", revision=None):
        from .api.sales_records import _contract_item
        data = {"action": action, "stage": "split", "updatedAt": revision or self.order.updated_at.isoformat()}
        if resolution is not None:
            data["returnResolution"] = resolution
        request = RequestFactory().put("/", json.dumps(data), content_type="application/json")
        request.auth_user_id, request.auth_actor_user_id = user, "operator"
        request._order_stage_access = (user, {"handler" if user == "commercial" else "sales"})
        with patch("production_order_new_api.api.sales_records.get_request_app_permission", return_value=""):
            response = _contract_item(request, str(self.order.pk))
        return response.status_code, json.loads(response.content)

    def test_returned_split_reconfirmation_fences_resubmission_and_recovers_after_commit(self):
        from .procurement_bridge.inbound import accept
        from .procurement_bridge.models import ProcurementReturn, ProcurementProjection
        from .services.order_stage_restart import is_restarted
        release, returned = self.receive_return()
        back = ProcurementReturn.objects.get()
        self.assertTrue(is_restarted(self.order, "split"))
        self.assertEqual(self.current().status, "cancelled")
        self.assertEqual(auto.status(self.order, release, ProcurementProjection.objects.get(), back)["state"],
                         "waiting_split_confirmation")
        resolution = {"returnId": str(back.pk), "expectedReturnVersion": str(back.version), "resolutionNote": "已核对交期"}
        self.assertEqual(self.confirm_split()[1]["code"], "RETURN_RESOLUTION_REQUIRED")
        self.assertEqual(self.confirm_split({**resolution, "expectedReturnVersion": "999"})[1]["code"], "RETURN_VERSION_CONFLICT")
        self.assertEqual(self.confirm_split(resolution, user="sales")[0], 403)
        self.assertEqual(self.confirm_split({**resolution, "resolutionNote": " "})[0], 400)
        with patch.object(auto, "enqueue", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                self.confirm_split(resolution)
        self.order.refresh_from_db()
        self.assertTrue(is_restarted(self.order, "split"))
        version = self.order.updated_at.isoformat()
        status, response = self.confirm_split(resolution)
        self.assertEqual(status, 200, response)
        self.assertTrue(response["item"]["stageWorkflow"]["stages"]["split"]["confirmed"])
        self.assertEqual(self.confirm_split(resolution, revision=version)[0], 409)
        self.assertEqual(ProcurementRelease.objects.count(), 1)
        pending = self.current()
        with patch.object(auto, "bootstrap", side_effect=BridgeError("暂时超时", "SOURCE_UNAVAILABLE", 503)):
            auto.tick()
        self.assertEqual(self.current().status, "retry")
        self.order.refresh_from_db()
        retry = {"expectedUpdatedAt": self.order.updated_at.isoformat(), "operationId": str(uuid4())}
        self.assertEqual(auto.retry(self.request, self.order.pk, retry).pk, pending.pk)
        self.assertEqual(auto.retry(self.request, self.order.pk, retry).pk, pending.pk)
        job = auto.claim()
        with patch.object(auto, "finish") as finished:
            auto.process(job)
        self.assertTrue(finished.called)
        revised = ProcurementRelease.objects.get(revision=2)
        self.assertEqual(revised.snapshot["returnResolution"]["resolutionNote"], "已核对交期")
        self.assertEqual(revised.snapshot["publishedBy"], {"userId": "commercial", "actorUserId": "operator", "isProxy": True})
        Job.objects.filter(pk=job.pk).update(lease_until=timezone.now() - timedelta(seconds=1))
        auto.tick()
        self.assertEqual(self.current().status, "published")
        self.assertEqual(ProcurementRelease.objects.count(), 2)
        accept(returned, "intake")
        self.order.refresh_from_db()
        self.assertFalse(is_restarted(self.order, "split"))

    def test_returned_split_legacy_confirmation_waits_for_data_then_uses_original_operator(self):
        from .procurement_bridge.models import ProcurementReturn
        self.receive_return()
        back = ProcurementReturn.objects.get()
        saved = ProcurementPreparation.objects.get(order=self.order)
        saved.data["lines"][0]["productArchiveRevision"] = "stale"
        saved.save()
        resolution = {"returnId": str(back.pk), "expectedReturnVersion": str(back.version), "resolutionNote": "补齐档案"}
        status, response = self.confirm_split(resolution, action="lock_split_products")
        self.assertEqual(status, 200, response)
        auto.tick()
        self.assertEqual(self.current().status, "waiting_data")
        self.order.refresh_from_db()
        draft, _ = auto.bootstrap(self.order)
        draft.pop("sourceSignature")
        draft["lines"][0]["productArchiveRevision"] = self.product["productArchiveRevision"]
        self.request.auth_actor_user_id = "second-operator"
        save_preparation(self.request, self.order.pk, {
            "expectedUpdatedAt": self.order.updated_at.isoformat(), "allowIncomplete": True, "preparation": draft,
        })
        auto.tick()
        revised = ProcurementRelease.objects.get(revision=2)
        self.assertEqual(revised.snapshot["publishedBy"]["actorUserId"], "operator")

    def test_history_manifest_restarts_only_unmodified_open_return(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from .services.order_stage_restart import is_restarted
        with patch("production_order_new_api.procurement_bridge.split_return.restart_split"):
            self.receive_return()
        output = StringIO()
        call_command("reset_returned_procurement_splits", stdout=output)
        manifest = json.loads(output.getvalue())
        self.assertEqual(len(manifest["items"]), 1)
        self.assertFalse(is_restarted(self.order, "split"))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "manifest.json"
            path.write_text(json.dumps(manifest))
            args = {"apply": True, "manifest": path, "expected_digest": manifest["digest"]}
            with self.assertRaises(CommandError):
                call_command("reset_returned_procurement_splits", **{**args, "expected_digest": "bad"})
            with transaction.atomic():
                SalesOrderRecord.objects.filter(pk=self.order.pk).update(updated_at=timezone.now())
                output = StringIO()
                call_command("reset_returned_procurement_splits", **args, stdout=output)
                self.assertEqual(json.loads(output.getvalue())["results"][0]["result"], "订单或退回版本已变化")
                transaction.set_rollback(True)
            output = StringIO()
            call_command("reset_returned_procurement_splits", **args, stdout=output)
            self.assertEqual(json.loads(output.getvalue())["results"][0]["result"], "本次重置")
            output = StringIO()
            call_command("reset_returned_procurement_splits", **args, stdout=output)
            self.assertEqual(json.loads(output.getvalue())["results"][0]["result"], "已重置")
        self.order.refresh_from_db()
        self.assertTrue(is_restarted(self.order, "split"))
        self.assertEqual(ProcurementRelease.objects.count(), 1)


    def test_worker_defaults_advance_browser_version_and_retry_replay(self):
        original_version=self.order.updated_at
        self.enqueue();auto.tick();self.order.refresh_from_db()
        self.assertGreater(self.order.updated_at,original_version)
        command={'operationId':str(uuid4()),'expectedUpdatedAt':self.order.updated_at.isoformat()}
        job=auto.retry(self.request,self.order.pk,command)
        auto.tick()
        self.assertEqual(str(auto.retry(self.request,self.order.pk,command).pk),str(job.pk))
        self.assertEqual(ProcurementRelease.objects.count(),1)

    def test_release_content_changes_require_formal_withdrawal_or_return(self):
        self.enqueue();auto.tick();self.order.refresh_from_db()
        prep=ProcurementPreparation.objects.get(order=self.order);prep.data['note']='修改已发布资料';prep.save()
        auto.retry(self.request,self.order.pk,{'operationId':str(uuid4()),'expectedUpdatedAt':self.order.updated_at.isoformat()})
        auto.tick()
        self.assertEqual(self.current().status,'waiting_data')
        self.assertEqual(ProcurementRelease.objects.count(),1)
        self.assertIn('正式撤回',self.current().issues[0]['message'])

    def test_missing_attachment_original_does_not_publish(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        directory=self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(FINANCE_ATTACHMENT_ROOT=Path(directory)))
        from .domain.sales_records import SalesRecordAttachment
        SalesRecordAttachment.objects.create(order=self.order,owner_type='order',name='缺失原件.pdf',storage_key='does-not-exist.pdf')
        self.enqueue();auto.tick()
        self.assertEqual(self.current().status,'waiting_data')
        self.assertFalse(ProcurementRelease.objects.exists())


    def test_background_reuses_only_server_verified_legacy_company_mapping(self):
        from .procurement_bridge.preparation import build_preparation
        self.order.crm_company_entity_id='legacy-company';self.order.save()
        draft=auto.bootstrap(self.order)[0];draft.pop('sourceSignature');draft['companySubjectId']='company'
        with patch('production_order_new_api.procurement_bridge.preparation.company',return_value={'id':'company','companyName':'公司','taxNumber':'TAX'}), \
                patch('production_order_new_api.api.sales_records._crm_reference_json',return_value={'items':[{'id':'legacy-company','taxNumber':'TAX'}]}):
            verified=build_preparation(self.request,self.order,draft)
            ProcurementPreparation.objects.create(order=self.order,data=verified)
            self.enqueue();auto.tick()
        self.assertEqual(self.current().status,'published',self.current().issues)
        self.assertEqual(ProcurementRelease.objects.get().company_subject_id,'company')

    def test_missing_legacy_mapping_is_actionable_instead_of_background_attribute_error(self):
        self.order.crm_company_entity_id='legacy-company';self.order.save()
        draft=auto.bootstrap(self.order)[0];draft['companySubjectId']='company'
        ProcurementPreparation.objects.create(order=self.order,data=draft)
        self.enqueue();auto.tick()
        self.assertEqual(self.current().status,'waiting_data')
        self.assertIn('公司主体映射',self.current().issues[0]['message'])
        self.assertFalse(ProcurementRelease.objects.exists())


from django.test import TransactionTestCase, skipUnlessDBFeature
from django.db import close_old_connections, connections
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier


class AutomaticConcurrencyTests(TransactionTestCase):
    setUp=AutomaticPublicationTests.setUp

    @skipUnlessDBFeature('has_select_for_update')
    def test_simultaneous_confirmation_and_claim_produce_one_release(self):
        barrier=Barrier(2)
        order_id=self.order.pk
        def confirm():
            close_old_connections();barrier.wait()
            try:
                with transaction.atomic():
                    order=SalesOrderRecord.objects.select_for_update().get(pk=order_id)
                    return auto.enqueue(order,{'userId':'commercial','actorUserId':'operator','isProxy':True}).pk
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool: identities=list(pool.map(lambda _:confirm(),range(2)))
        self.assertEqual(identities[0],identities[1]);self.assertEqual(Job.objects.count(),1)
        barrier=Barrier(2)
        def worker():
            close_old_connections();barrier.wait()
            try: return auto.tick(limit=1)
            finally: connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool: list(pool.map(lambda _:worker(),range(2)))
        self.assertEqual(ProcurementRelease.objects.count(),1)
        self.assertEqual(Job.objects.get().status,'published')
