"""Business flow regression, isolated records and no external writes."""
import uuid
from datetime import date, datetime, timezone as dt_timezone
from unittest.mock import patch
from django.test import RequestFactory, TestCase
from django.db import transaction
from .tests import RequestMixin
from .models import (AppPermissionRule, ServiceProject, ProjectNode, PresalesTask, PresalesTaskDraft,
                     PrivateAttachment, PresalesDeliverableVersion, PresalesDeliverableFile)
from . import presales_tasks as tasks, presales_collaboration as collaboration
from . import presales_deliverables as files, presales_area_performance as area
from .presales_start import start_fields
from .presales_task_policy import urgency_suggestion
from .serializers import serialize_project


class PresalesLogicTests(RequestMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.project = ServiceProject.objects.create(code="LOGIC", name="逻辑隔离项目", service_type="presales",
            status="in_progress", actual_start_date=date(2026, 11, 1), business_data={"projectInfo": {"totalArea": "0"}})
        self.node = ProjectNode.objects.create(project=self.project, node_key="early-plan", name="前期方案", sequence=2, status="active", kind="delivery")
        for uid, role in [("owner", "sales"), ("publisher", "sales"), ("reviewer", "sales"), ("other", "sales"), ("service", "service")]:
            AppPermissionRule.objects.create(permission=role, scope_type="employee", target_id=uid)
        self.task = PresalesTask.objects.create(project=self.project, code="TASK-LOGIC", title="成果任务", node=self.node,
            assignee_user_id="owner", assignee_name="负责人", reviewer_user_id="reviewer", reviewer_name="审核人", created_by="publisher")

    def req(self, method="get", payload=None, uid="owner", query=None):
        return self.request(method, "/", payload, user_id=uid, admin=uid == "system-admin", query=query)

    def transition(self, action, uid="owner", **extra):
        self.task.refresh_from_db()
        return tasks.task_transition(self.req("post", {"action": action, "expectedRevision": self.task.revision, **extra}, uid), self.task.pk)

    def attachment(self, task=None, **extra):
        return PrivateAttachment.objects.create(target_type="presales_task", target_id=(task or self.task).pk,
            original_name="同名成果.pdf", file="isolated/not-a-real-production-file", mime_type="application/pdf", size=0, uploaded_by="owner", **extra)

    def register(self, attachment_ids, uid="owner", **extra):
        payload = {"category": "布局CAD/PDF", "name": "空间布局", "sourceTaskId": self.task.pk,
                   "attachmentIds": attachment_ids, "requestKey": str(uuid.uuid4()), **extra}
        return files.collection(self.req("post", payload, uid), self.project.pk), payload

    def test_authoritative_start_and_missing_never_use_created_date(self):
        self.assertEqual(start_fields("crm", {"schemePenetrationAt": "2026-10-31T16:30:00Z"}, date(2020,1,1))["presalesStartedAt"], "2026-11-01")
        self.assertIsNone(start_fields("crm", {}, date(2020,1,1))["presalesStartedAt"])
        self.assertIsNone(start_fields("", {}, None)["presalesStartedAt"])
        self.assertEqual(start_fields("", {}, date(2026,2,3))["presalesStartedAt"], "2026-02-03")
        for raw in ("bad", {}, "2026-99-99"):
            self.assertIsNone(start_fields("crm", {"schemePenetrationAt":raw}, None)["presalesStartedAt"])

    def test_urgency_shanghai_midnight_and_no_write(self):
        with patch("django.utils.timezone.now", return_value=datetime(2026,11,19,16,0,tzinfo=dt_timezone.utc)):
            for end, expected in [(date(2026,11,19),"非常紧急"), (date(2026,11,20),"非常紧急"), (date(2026,11,21),"紧急"), (date(2026,11,22),"一般"), (None,None)]:
                self.assertEqual(urgency_suggestion(end)["level"], expected)
        self.task.refresh_from_db()
        self.assertEqual(self.task.priority, "normal")

    def test_roles_admin_cannot_start_or_submit_and_owner_cannot_maintain(self):
        for uid in ("system-admin", "service", "publisher", "other"):
            self.assertEqual(self.transition("start", uid).status_code, 403)
        self.assertEqual(self.transition("start").status_code, 200)
        for uid in ("system-admin", "service", "publisher", "other"):
            self.assertEqual(self.transition("submit", uid).status_code, 403)
        self.task.refresh_from_db()
        for uid, status in [("owner",403),("other",403),("publisher",200),("service",200),("system-admin",200)]:
            self.task.refresh_from_db()
            r=tasks.task_item(self.req("patch", {"expectedRevision":self.task.revision,"title":"修改"},uid),self.task.pk)
            self.assertEqual(r.status_code,status,r.content)

    def test_effective_identity_does_not_inherit_actor_role(self):
        request=self.req("post", {"expectedRevision":1,"action":"cancel"}, "other")
        request.auth_actor_user_id="publisher"
        self.assertEqual(tasks.task_transition(request,self.task.pk).status_code,403)
        self.assertEqual(self.transition("cancel","publisher").status_code,200)
        self.assertEqual(self.transition("reopen","service").status_code,200)

    def test_personal_draft_owner_only_legacy_draft_readable_and_reply_unchanged(self):
        PresalesTaskDraft.objects.create(task=self.task,user_id="other",text="他人历史草稿")
        r=collaboration.draft(self.req(query=None,uid="other"),self.task.pk)
        self.assertEqual(self.data(r)["item"]["text"],"他人历史草稿")
        self.assertFalse(self.data(r)["abilities"]["canWrite"])
        r=collaboration.draft(self.req("patch",{"text":"覆盖","expectedRevision":1,"taskRevision":1},"other"),self.task.pk)
        self.assertEqual(r.status_code,403)
        r=collaboration.comments(self.req("post",{"text":"协作回复","requestKey":str(uuid.uuid4()),"expectedRevision":1},"other"),self.task.pk)
        self.assertEqual(r.status_code,201,r.content)
        r=collaboration.draft(self.req("patch",{"text":"本人草稿","expectedRevision":0,"taskRevision":1}),self.task.pk)
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(self.data(collaboration.draft(self.req(uid="system-admin"),self.task.pk))["item"]["text"],"")

    def test_node_counts_exclude_cancelled_deleted_include_paused_and_filter(self):
        for n, status in enumerate(["completed","paused","cancelled","in_progress"]):
            PresalesTask.objects.create(project=self.project, node=self.node, code=f"N{n}",title="节点任务",assignee_user_id="owner",status=status,deleted_at=datetime.now(dt_timezone.utc) if n==3 else None)
        node=serialize_project(self.project,detail=True)["nodes"][0]
        self.assertEqual((node["completedTaskCount"],node["taskCount"]),(1,3))
        r=tasks.tasks(self.req(query={"nodeId":str(self.node.pk)}))
        self.assertEqual(self.data(r)["total"],4) # cancelled is visible in task queries
        self.assertEqual(self.data(tasks.tasks(self.req(query={"nodeId":"__none__"})))["total"],0)
        self.assertEqual(tasks.tasks(self.req(query={"nodeId":"bad"})).status_code,400)

    def test_total_area_known_zero_missing_and_authoritative_period(self):
        ServiceProject.objects.create(code="MISSING",name="缺面积",service_type="presales",status="in_progress",actual_start_date=date(2026,11,1))
        ServiceProject.objects.create(code="UNDATED",name="无日期",service_type="presales",status="in_progress")
        ServiceProject.objects.create(code="EMPTYAREA",name="历史空白面积",service_type="presales",status="in_progress",actual_start_date=date(2026,11,1),business_data={"projectInfo":{"totalArea":""}})
        with patch.object(area,"get_auth_organization_snapshot",return_value=([],[],1)):
            r=area.report(self.req(query={"year":"2026","period":"year","startedAtBasis":"crmSchemePenetration"}))
            data=self.data(r)
            self.assertEqual(data["summary"]["projectCount"],3)
            self.assertEqual(data["summary"]["totalArea"],"0.00")
            self.assertEqual(data["summary"]["knownTotalAreaCount"],1)
            self.assertEqual(data["summary"]["missingTotalAreaCount"],2)
            response=area.report(self.req(query={"year":"2026","period":"year","startedAtBasis":"crmSchemePenetration","export":"area"}))
            self.assertIn('项目汇总,项目数量,3,项目总面积（㎡）,0.00,已填写数量,1,缺失数量,2',response.content.decode('utf-8-sig'))

    def test_multi_file_versions_only_effective_on_approved_submission(self):
        a,b=self.attachment(),self.attachment()
        r,payload=self.register([a.pk,b.pk]);self.assertEqual(r.status_code,201,r.content)
        version=self.data(r)["version"]
        self.assertEqual(version["state"],"prepared")
        self.assertEqual(len(version["attachments"]),2)
        self.assertEqual(files.collection(self.req("post",payload),self.project.pk).status_code,200)
        self.assertEqual(PresalesDeliverableVersion.objects.count(),1)
        self.assertEqual(files.effective_items(self.project),[])
        self.assertEqual(self.transition("start").status_code,200)
        self.assertEqual(self.transition("submit").status_code,200)
        self.assertEqual(files.effective_items(self.project),[])
        self.assertEqual(self.transition("approve","system-admin").status_code,403)
        self.assertEqual(self.transition("approve","reviewer").status_code,200)
        self.assertEqual(files.effective_items(self.project)[0]["latest"]["id"],version["id"])
        self.assertEqual(PresalesDeliverableFile.objects.count(),2)
        self.assertEqual(self.transition("reopen","publisher").status_code,200)
        self.assertEqual(files.effective_items(self.project)[0]["latest"]["id"],version["id"])

    def test_pending_uploads_not_project_unclassified_and_draft_is_private(self):
        a=self.attachment()
        self.assertEqual(self.data(files.collection(self.req(),self.project.pk))["unclassified"],[])
        self.assertEqual(len(self.data(files.collection(self.req(query={"sourceTaskId":str(self.task.pk)}),self.project.pk))["unclassified"]),1)
        r,_=self.register([a.pk]);self.assertEqual(r.status_code,201)
        self.assertEqual(self.data(files.collection(self.req(),self.project.pk))["items"],[])

    def test_late_approval_never_replaces_newer_number(self):
        a=self.attachment();r,_=self.register([a.pk]);old=self.data(r)["version"]
        item=PresalesDeliverableVersion.objects.get(pk=old["id"]).item
        r,_=self.register([a.pk],itemId=item.pk,expectedRevision=item.revision,name="布局改名")
        new=self.data(r)["version"]
        with transaction.atomic():
            files.publish(self.req(),[new["id"]],{"kind":"test"})
            files.publish(self.req(),[old["id"]],{"kind":"test"})
        latest=files.effective_items(self.project)[0]["latest"]
        self.assertEqual((latest["id"],latest["name"]),(new["id"],"布局改名"))

    def test_foreign_attachment_version_conflict_and_atomic_rollback(self):
        a=self.attachment()
        self.assertEqual(self.register([a.pk],uid="system-admin")[0].status_code,403)
        self.assertEqual(self.register([a.pk+100])[0].status_code,400)
        r,_=self.register([a.pk]);item=PresalesDeliverableVersion.objects.get(pk=self.data(r)["version"]["id"]).item
        self.assertEqual(self.register([a.pk],itemId=item.pk,expectedRevision=0)[0].status_code,409)
        self.assertEqual(PresalesDeliverableVersion.objects.count(),1)
        self.transition("start")
        with patch.object(tasks,"save",side_effect=RuntimeError("中途失败")):
            with self.assertRaises(RuntimeError):self.transition("submit")
        self.assertEqual(PresalesDeliverableVersion.objects.get().state,"prepared")
        self.task.refresh_from_db();self.assertEqual(self.task.status,"in_progress")

    def test_history_classification_requires_admin_and_evidence(self):
        a=self.attachment()
        self.assertEqual(self.register([a.pk],classifyHistory=True)[0].status_code,403)
        r,_=self.register([a.pk],uid="service",classifyHistory=True)
        self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(self.data(r)["version"]["state"],"classified")
        self.assertEqual(files.effective_items(self.project),[])
        self.assertEqual(self.data(files.collection(self.req(),self.project.pk))['items'],[])
        self.assertEqual(len(self.data(files.collection(self.req(query={'sourceTaskId':str(self.task.pk)}),self.project.pk))['items']),1)

    def test_registered_files_protected_from_normal_delete(self):
        from .attachment_views import attachment_item
        a=self.attachment();self.register([a.pk])
        response=attachment_item(self.req("delete",uid="system-admin"),a.pk)
        self.assertEqual(response.status_code,409,response.content)
        self.assertTrue(PrivateAttachment.objects.filter(pk=a.pk).exists())

    def test_node_submission_publishes_multi_file_version_once(self):
        from .services import submit_project_node_version
        a=PrivateAttachment.objects.create(target_type='project_node',target_id=self.node.pk,category='scheme_submission',original_name='布局.dwg',file='isolated/node',mime_type='application/octet-stream',size=0,uploaded_by='owner')
        payload={'sourceNodeId':self.node.pk,'category':'布局CAD/PDF','name':'节点布局','attachmentIds':[a.pk],'requestKey':str(uuid.uuid4())}
        response=files.collection(self.req('post',payload),self.project.pk)
        self.assertEqual(response.status_code,201,response.content)
        self.assertEqual(files.effective_items(self.project),[])
        submit_project_node_version(self.req('post'),self.project.pk,node_key=self.node.node_key)
        latest=files.effective_items(self.project)[0]['latest']
        self.assertEqual(latest['state'],'effective')
        self.assertEqual(latest['evidence']['kind'],'node_submission')
        submit_project_node_version(self.req('post'),self.project.pk,node_key=self.node.node_key)
        from .models import ProjectEvent
        self.assertEqual(ProjectEvent.objects.filter(event_type='presales_deliverable_published').count(),1)

    def test_project_requirement_history_and_immutable_version(self):
        from django.core.exceptions import ValidationError
        a=PrivateAttachment.objects.create(target_type='presales_project',target_id=self.project.pk,category='general',original_name='需求.pdf',file='isolated/requirement',mime_type='application/pdf',size=0,uploaded_by='owner')
        payload={'sourceProject':True,'classifyHistory':True,'category':'需求文件','name':'历史需求','attachmentIds':[a.pk],'requestKey':str(uuid.uuid4())}
        response=files.collection(self.req('post',payload,'service'),self.project.pk)
        self.assertEqual(response.status_code,201,response.content)
        row=PresalesDeliverableVersion.objects.get()
        self.assertEqual(row.state,'classified')
        row.name_snapshot='篡改旧版本'
        with self.assertRaises(ValidationError):row.save()

    def test_rejected_withdrawn_versions_can_be_resubmitted_without_premature_publication(self):
        a=self.attachment();self.register([a.pk]);self.transition('start');self.transition('submit')
        self.assertEqual(self.transition('reject','reviewer',opinion='需要修改').status_code,200)
        self.assertEqual(files.effective_items(self.project),[])
        self.assertEqual(self.transition('submit').status_code,200)
        self.assertEqual(self.transition('withdraw','owner').status_code,200)
        self.assertEqual(files.effective_items(self.project),[])
        self.assertEqual(self.transition('submit').status_code,200)
        self.assertEqual(self.transition('approve','reviewer').status_code,200)
        self.assertEqual(len(files.effective_items(self.project)),1)

    def test_no_review_completion_and_handover_share_latest_effective_files(self):
        from . import views
        self.task.requires_review=False;self.task.save(update_fields=['requires_review'])
        a=self.attachment();self.register([a.pk]);self.transition('start')
        self.assertEqual(self.transition('complete').status_code,200)
        downstream=ServiceProject.objects.create(code='DOWNSTREAM',name='售中',service_type='midsales',presales_project=self.project)
        response=views.project_presales_materials(self.req(uid='system-admin'),downstream.pk)
        self.assertEqual(response.status_code,200,response.content)
        data=self.data(response)
        self.assertEqual(data['deliverables'],files.effective_items(self.project))
        self.assertEqual(data['attachmentCount'],1)

    def test_ambiguous_sources_and_oversized_attachment_ids_rejected(self):
        a=self.attachment()
        for extras in [{'sourceNodeId':self.node.pk},{'sourceProject':True},{'sourceProject':'true'},{'attachmentIds':[2**64]}]:
            self.assertEqual(self.register(extras.pop('attachmentIds',[a.pk]),**extras)[0].status_code,400)
        self.assertEqual(PresalesDeliverableVersion.objects.count(),0)


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.db import connection, connections, close_old_connections
from django.test import TransactionTestCase
from unittest import skipUnless


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL locking regression')
class DeliverableConcurrencyTests(RequestMixin, TransactionTestCase):
    setUp = PresalesLogicTests.setUp
    req = PresalesLogicTests.req
    attachment = PresalesLogicTests.attachment

    def race(self, payloads):
        barrier=Barrier(2)
        def write(payload):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return files.collection(self.req('post',payload),self.project.pk).status_code
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(write,payloads))

    def test_concurrent_same_key_publishes_one_prepared_version(self):
        a=self.attachment()
        payload={'category':'方案清单','name':'同一请求','sourceTaskId':self.task.pk,'attachmentIds':[a.pk],'requestKey':str(uuid.uuid4())}
        self.assertEqual(sorted(self.race([payload,payload])),[200,201])
        self.assertEqual(PresalesDeliverableVersion.objects.count(),1)

    def test_concurrent_version_conflict_keeps_one_new_version(self):
        a=self.attachment()
        payload={'category':'方案清单','name':'初版','sourceTaskId':self.task.pk,'attachmentIds':[a.pk],'requestKey':str(uuid.uuid4())}
        files.collection(self.req('post',payload),self.project.pk)
        version=PresalesDeliverableVersion.objects.get()
        updates=[{**payload,'itemId':version.item_id,'expectedRevision':1,'name':name,'requestKey':str(uuid.uuid4())} for name in ['修改A','修改B']]
        self.assertEqual(sorted(self.race(updates)),[201,409])
        self.assertEqual(PresalesDeliverableVersion.objects.count(),2)
