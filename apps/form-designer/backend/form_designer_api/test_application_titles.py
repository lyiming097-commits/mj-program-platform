import json
from copy import deepcopy
from unittest.mock import patch

from django.test import TestCase

from . import handlers, services
from .errors import HTTPException
from .models import AuditEvent, Form, Submission, WorkflowRun
from .repositories import utc_now
from .schemas import WorkflowRunPayload
from .titles import application_title, with_application_title


class ApplicationTitleTests(TestCase):
    def setUp(self):
        self.owner = {"username": "owner", "displayName": "刘毅明", "department": "产品组"}
        self.reviewer = {"username": "reviewer", "displayName": "主管"}
        self.form = {"id": "title-form", "name": "测试申请", "fields": [
            {"id": "department", "type": "text", "label": "部门"},
            {"id": "secret", "type": "text", "label": "隐藏字段", "defaultValue": "私密字段值"},
        ]}
        self.workflow = {"id": "title-flow", "name": "草稿流程名称", "publishedSnapshot": {
            "version": 1, "name": "已发布流程名称", "formId": self.form["id"], "formSchema": self.form,
            "applicantFieldPermissions": [{"fieldId": "secret", "permission": "hidden"}],
            "nodes": [{"id": "approval", "type": "approval", "name": "审批", "assignees": ["reviewer"]}],
        }}
        for mock in (
            patch.object(services, "load_workflow", side_effect=lambda _: deepcopy(self.workflow)),
            patch.object(services.UserRepository, "list_active_for_routing", return_value=[("reviewer", "主管", "manager", "产品部", None)]),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def submit(self, user=None):
        result = services.start_workflow_run(self.workflow["id"], WorkflowRunPayload(values={"department": "产品部"}), user or self.owner)
        return json.loads(WorkflowRun.objects.get(pk=result["id"]).result_json)

    def legacy(self):
        run = self.submit()
        run.pop("titleVersion")
        run["title"] = "产品部"
        run["tasks"][0]["decisions"] = [{"username": "reviewer", "action": "save", "createdAt": run["createdAt"]}]
        WorkflowRun.objects.filter(pk=run["id"]).update(result_json=json.dumps(run, ensure_ascii=False))
        Submission.objects.filter(pk=run["submissionId"]).update(title="产品部")
        return run

    def test_default_title_uses_published_form_and_effective_applicant(self):
        run = self.submit({**self.owner, "actorUserId": "admin-actor"})
        self.assertEqual(run["title"], "刘毅明发起的测试申请")
        self.assertEqual(run["titleVersion"], 1)
        self.assertEqual(Submission.objects.get(pk=run["submissionId"]).title, run["title"])
        self.assertEqual(run["values"]["department"], "产品部")
        self.assertEqual(run["submittedByActorId"], "admin-actor")

    def test_default_title_never_uses_first_or_hidden_field(self):
        self.form["fields"].reverse()
        self.form["pageSettings"] = {"titleMode": "default", "customTitle": "不应使用的模板"}
        run = self.submit()
        self.assertEqual(run["title"], "刘毅明发起的测试申请")
        self.assertNotIn("私密字段值", services.list_approval_records(self.owner)[0]["title"])

    def test_empty_custom_title_falls_back(self):
        for template in (None, "", " \n\t "):
            with self.subTest(template=template):
                self.form["pageSettings"] = {"titleMode": "custom", "customTitle": template}
                self.assertEqual(self.submit()["title"], "刘毅明发起的测试申请")

    def test_custom_title_supports_literal_and_documented_placeholders(self):
        for template, expected in (
            ("  {{申请人}}的{{页面名称}}  ", "刘毅明的测试申请"),
            ("{{ 页面名称 }} / {{申请人}}", "测试申请 / 刘毅明"),
            ("固定申请标题", "固定申请标题"),
            ("{{隐藏字段}}", "{{隐藏字段}}"),
        ):
            with self.subTest(template=template):
                self.form["pageSettings"] = {"titleMode": "custom", "customTitle": template}
                self.assertEqual(self.submit()["title"], expected)

    def test_empty_form_name_uses_published_workflow_name(self):
        self.form["name"] = " "
        self.assertEqual(self.submit()["title"], "刘毅明发起的已发布流程名称")
        self.assertEqual(application_title({}, ""), "流程申请")

    def test_titles_fit_database_limit_without_interpreting_inserted_tokens(self):
        self.form["pageSettings"] = {"titleMode": "custom", "customTitle": "申" * 250}
        self.assertEqual(len(self.submit()["title"]), 200)
        self.form["pageSettings"]["customTitle"] = "{{申请人}}的{{页面名称}}"
        self.assertEqual(application_title(self.form, "{{页面名称}}"), "{{页面名称}}的测试申请")

    def test_legacy_list_detail_inbox_history_agree_without_database_writes(self):
        run = self.legacy()
        stored = WorkflowRun.objects.get(pk=run["id"]).result_json
        audit_count = AuditEvent.objects.count()
        # A later rename must not change the title of the submitted snapshot.
        Form.objects.create(id=self.form["id"], schema_json=json.dumps({**self.form, "name": "后来改的名称"}), updated_at=utc_now())
        titles = [
            services.list_all_workflow_runs()[0]["title"],
            services.list_my_workflow_runs(self.owner)[0]["title"],
            services.list_approval_records(self.owner)[0]["title"],
            services.get_approval_record(run["id"], self.owner)["title"],
            services.list_task_inbox(self.reviewer)[0]["title"],
            services.list_task_history(self.reviewer)[0]["title"],
            handlers.list_workflow_runs(run["workflowId"], self.owner)[0]["title"],
        ]
        self.assertEqual(titles, ["刘毅明发起的测试申请"] * len(titles))
        self.assertEqual(WorkflowRun.objects.get(pk=run["id"]).result_json, stored)
        self.assertEqual(Submission.objects.get(pk=run["submissionId"]).title, "产品部")
        self.assertEqual(AuditEvent.objects.count(), audit_count)
        self.assertEqual(services.list_approval_records({"username": "outsider"}), [])
        with self.assertRaises(HTTPException) as raised:
            services.get_approval_record(run["id"], {"username": "outsider"})
        self.assertEqual(raised.exception.status_code, 404)

    def test_legacy_custom_title_uses_its_snapshot(self):
        self.form["pageSettings"] = {"titleMode": "custom", "customTitle": "{{申请人}}的{{页面名称}}"}
        run = self.legacy()
        self.form["pageSettings"]["customTitle"] = "后来的标题"
        self.assertEqual(services.get_approval_record(run["id"], self.owner)["title"], "刘毅明的测试申请")

    def test_snapshot_missing_preserves_history_and_new_title_is_frozen(self):
        incomplete = {"title": "旧标题", "formSchema": {"id": "legacy", "fields": []}}
        self.assertEqual(with_application_title(incomplete), incomplete)
        run = self.submit()
        run["formSchema"]["name"] = "后来的标题"
        self.assertEqual(with_application_title(run)["title"], "刘毅明发起的测试申请")
        run.pop("titleVersion")
        run.pop("formSchema")
        run["title"] = "历史标题"
        WorkflowRun.objects.filter(pk=run["id"]).update(result_json=json.dumps(run))
        Form.objects.create(id=self.form["id"], schema_json=json.dumps({**self.form, "name": "今天的表单名"}), updated_at=utc_now())
        self.assertEqual(services.list_approval_records(self.owner)[0]["title"], "历史标题")
