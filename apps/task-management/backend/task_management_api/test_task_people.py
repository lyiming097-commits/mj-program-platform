"""Participants are shared data; follows remain private and never grant access."""

from unittest.mock import patch

from django.test import Client, TestCase, override_settings
from django.db import connection
from django.test.utils import CaptureQueriesContext

from .department_directory import sync_auth_departments
from .models import (TaskDepartment, TaskDepartmentTreePermission, TaskFollow, TaskHistoryLog,
                     TaskItem, TaskParticipant, TaskTreeNode, TaskWorkspace)
from . import task_views as api


@override_settings(ALLOWED_HOSTS=["testserver"], CSRF_TRUSTED_ORIGINS=[])
class TaskPeopleTests(TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["mj_auth_token"] = "task-people-test"
        self.identity = {"userId": "manager", "name": "主管", "canUseSystemAdmin": False}
        self.enterContext(patch("platform_auth.middleware.introspect_auth_token", side_effect=lambda *a, **k: self.identity))
        departments = [{"deptId": 1, "name": "产品部", "managerUserIds": ["manager"]}]
        employees = [{"userId": user, "name": name, "status": "在职", "accountStatus": "启用",
                      "departments": [{"deptId": 1}] if user == "manager" else []}
                     for user, name in [("manager", "主管"), ("reader", "查看者"), ("other", "参与人员")]]
        employees.append({"userId": "departed", "name": "离职人员", "status": "离职", "accountStatus": "启用"})
        sync_auth_departments(departments, org_revision=17, employees=employees)
        self.org = self.enterContext(patch("task_management_api.task_views.get_auth_organization_snapshot",
                                         return_value=(departments, employees, 17)))
        self.org_revision = self.enterContext(patch("task_management_api.task_views.get_auth_organization_revision",
                                                  return_value=17))
        self.department = TaskDepartment.objects.get(auth_department_id=1)
        self.workspace = TaskWorkspace.objects.get(key="default")
        TaskDepartmentTreePermission.objects.create(department=self.department, permission_level="view",
                                                   scope_type="employee", target_id="reader")
        self.task = TaskItem.objects.create(content="参与与关注测试", origin_scope="department",
            origin_department=self.department, source_scope="department", source_department=self.department)
        self.node = TaskTreeNode.objects.create(task=self.task, tree_scope="department", tree_department=self.department)
        self.task.original_node = self.node
        self.task.save(update_fields=["original_node"])
        self.endpoint = f"/api/task-management/tasks/{self.task.pk}"

    def write(self, payload, *, follow=False, endpoint=None, method="patch"):
        return getattr(self.client, method)(endpoint or self.endpoint + ("/follow" if follow else ""), payload,
            content_type="application/json", secure=True,
            HTTP_ORIGIN="https://testserver", HTTP_SEC_FETCH_SITE="same-origin")

    def edit(self, ids, **updates):
        self.task.refresh_from_db()
        self.workspace.refresh_from_db()
        return self.write({"participantUserIds": ids, "version": self.task.version,
                           "revision": self.workspace.revision, "orgRevision": 17, **updates})

    def read(self):
        return self.client.get(self.endpoint, secure=True)

    def test_edit_multiple_deduplicates_uses_auth_names_and_can_clear(self):
        result = self.edit(["other", "reader", "other"])
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()["item"]["participants"], [
            {"userId": "other", "userName": "参与人员"}, {"userId": "reader", "userName": "查看者"}])
        self.assertIn("参与人", TaskHistoryLog.objects.latest("id").summary)
        self.assertEqual(self.read().json()["item"]["participantUserIds"], ["other", "reader"])
        result = self.edit([])
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(result.json()["item"]["participants"], [])

    def test_invalid_ids_and_forged_names_roll_back(self):
        self.assertEqual(self.edit(["reader"]).status_code, 200)
        for ids in [["unknown"], ["departed"], [True], [{"id": "other", "name": "伪造"}], None, "reader"]:
            result = self.edit(ids)
            self.assertEqual(result.status_code, 400, result.content)
            self.assertEqual(list(self.task.participants.values_list("user_id", flat=True)), ["reader"])

    def test_reader_cannot_edit_and_stale_version_cannot_overwrite(self):
        self.identity["userId"] = "reader"
        self.assertEqual(self.edit(["other"]).status_code, 403)
        self.identity["userId"] = "manager"
        self.assertEqual(self.edit(["other"], version=0).status_code, 409)
        self.assertFalse(TaskParticipant.objects.exists())

    def test_participant_does_not_gain_visibility_or_personal_work(self):
        self.assertEqual(self.edit(["other"]).status_code, 200)
        self.identity["userId"] = "other"
        self.assertEqual(self.read().status_code, 404)
        self.assertEqual(self.write({"followed": True}, follow=True).status_code, 404)
        self.task.refresh_from_db()
        self.assertEqual(self.task.personal_work_owner_id, "")
        self.assertEqual(self.task.assignee_user_id, "")

    def test_follow_is_private_idempotent_and_does_not_change_shared_versions_or_history(self):
        before = (self.task.version, self.workspace.revision, TaskHistoryLog.objects.count())
        self.identity["userId"] = "reader"
        for _ in range(2):
            result = self.write({"followed": True}, follow=True)
            self.assertEqual(result.status_code, 200, result.content)
            self.assertEqual(result.json(), {"ok": True, "taskId": str(self.task.pk), "isFollowed": True})
        self.assertEqual(TaskFollow.objects.count(), 1)
        self.assertTrue(self.read().json()["item"]["isFollowed"])
        self.identity["userId"] = "manager"
        item = self.read().json()["item"]
        self.assertFalse(item["isFollowed"])
        self.assertFalse({"followers", "followerCount", "followUserIds"}.intersection(item))
        self.task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual((self.task.version, self.workspace.revision, TaskHistoryLog.objects.count()), before)
        self.identity["userId"] = "reader"
        for _ in range(2):
            self.assertEqual(self.write({"followed": False}, follow=True).status_code, 200)
        self.assertFalse(TaskFollow.objects.exists())

    def test_follow_rejects_other_user_fields_and_invalid_state(self):
        for payload in [{"followed": True, "userId": "reader"}, {"followed": "true"}, {}, {"followed": 1}]:
            self.assertEqual(self.write(payload, follow=True).status_code, 400)
        self.assertFalse(TaskFollow.objects.exists())

    def test_proxy_follow_belongs_to_effective_user_not_actor(self):
        self.identity.update(userId="reader", actorUserId="manager", isProxying=True)
        self.assertEqual(self.write({"followed": True}, follow=True).status_code, 200)
        self.assertEqual(TaskFollow.objects.get().user_id, "reader")

    def test_follow_requires_current_permission_and_live_task(self):
        self.identity["userId"] = "reader"
        self.assertEqual(self.write({"followed": True}, follow=True).status_code, 200)
        TaskDepartmentTreePermission.objects.filter(target_id="reader").delete()
        self.assertEqual(self.read().status_code, 404)
        self.assertEqual(self.write({"followed": False}, follow=True).status_code, 404)
        self.identity["userId"] = "manager"
        self.task.is_deleted = True
        self.task.save(update_fields=["is_deleted"])
        self.assertEqual(self.write({"followed": True}, follow=True).status_code, 404)

    def test_label_cannot_have_participants_or_be_followed(self):
        self.task.is_task = False
        self.task.workflow_stage = ""
        self.task.start_date = None
        self.task.save(update_fields=["is_task", "workflow_stage", "start_date"])
        self.assertEqual(self.edit(["reader"]).status_code, 400)
        self.assertEqual(self.write({"followed": True}, follow=True).status_code, 404)

    def test_create_validates_and_persists_participants(self):
        response = self.write({"content": "新任务", "originScope": "department",
            "originDepartmentId": str(self.department.pk), "treeScope": "department",
            "treeDepartmentId": str(self.department.pk), "participantUserIds": ["reader", "other"],
            "recipients": [{"type": "employee", "id": "manager"}],
            "revision": self.workspace.revision, "orgRevision": 17},
            endpoint="/api/task-management/tasks", method="post")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["item"]["participantUserIds"], ["reader", "other"])
        self.assertFalse(response.json()["item"]["isFollowed"])

    def test_independent_copy_clears_participants_and_follows_without_mutating_source(self):
        self.assertEqual(self.edit(["reader", "other"]).status_code, 200)
        self.assertEqual(self.write({"followed": True}, follow=True).status_code, 200)
        request = self.read().wsgi_request
        copied = TaskItem.objects.get(pk=api._independent_task_copy(self.task, request, []))
        self.assertFalse(copied.participants.exists())
        self.assertFalse(copied.follows.exists())
        self.assertEqual(list(self.task.participants.values_list("user_id", flat=True)), ["reader", "other"])
        self.assertTrue(self.task.follows.exists())
        TaskParticipant.objects.create(task=copied, user_id="reader", user_name="查看者")
        self.assertEqual(self.edit(["other"]).status_code, 200)
        self.assertEqual(list(copied.participants.values_list("user_id", flat=True)), ["reader"])
        self.assertEqual(list(self.task.participants.values_list("user_id", flat=True)), ["other"])

    def test_auth_unavailable_fails_closed(self):
        self.org.side_effect = api.AuthOrgClientError("unavailable")
        self.assertGreaterEqual(self.write({"followed": True}, follow=True).status_code, 500)
        self.assertFalse(TaskFollow.objects.exists())

    def test_prefetched_participants_and_follow_state_do_not_query_per_task(self):
        self.assertEqual(self.edit(["reader"]).status_code, 200)
        request = self.read().wsgi_request
        del request._task_follow_ids
        with CaptureQueriesContext(connection) as queries:
            tasks = list(api._task_queryset())
            for _ in range(5):
                for task in tasks:
                    api._serialize_task(task, request, self.workspace)
        self.assertEqual(sum('FROM "task_follows"' in row["sql"] for row in queries), 1)
        self.assertEqual(sum('FROM "task_participants"' in row["sql"] for row in queries), 1)
