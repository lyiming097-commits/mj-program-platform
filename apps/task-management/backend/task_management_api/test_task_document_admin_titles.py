"""Retired local references keep titles already readable by administrators."""
from types import SimpleNamespace
from unittest.mock import patch
import uuid

from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from . import task_document as graph, task_views
from .department_directory import StaleDepartmentDirectorySnapshot
from .models import (AppPermissionRule, TaskItem, TaskMindMapDocument,
    TaskUserView, TaskUserViewPermission)
from .task_document_conversion import AutomaticTextTitles
from .task_document_service import execute
from .task_document_undo import undo
from .task_document_views import projection
from .test_task_document_safety import DocumentFixture, actor


def person(user, **values):
    return {"userId": user, "status": "active", "accountStatus": "enabled",
        "departments": [], "isSystemAdmin": False, **values}


class AdministratorTitleTests(DocumentFixture, TestCase):
    def rule(self, scope, target):
        return AppPermissionRule.objects.create(permission="admin", scope_type=scope, target_id=target)

    def request(self, *, people=(), departments=(), user="me"):
        request = actor(user)
        request._task_raw_auth_org_snapshot = (list(departments), list(people), 1)
        return request

    def title(self, request, task, *, owner="other", view=None):
        document = TaskMindMapDocument(scope="person", owner_user_id=owner, view=view)
        task = TaskItem.objects.prefetch_related("assignees").get(pk=task.pk)
        return AutomaticTextTitles(request, [document], [task]).title(document, task)

    def test_real_admin_reference_survives_creator_delete_and_convert_with_undo(self):
        task, original = self.task("管理员可读的原始标题")
        admin = actor("other")
        admin.auth_can_use_system_admin = admin._task_company_admin = True
        document = TaskMindMapDocument.objects.create(key="collection:other", kind="collection",
            scope="person", owner_user_id="other", document=graph.new_document())
        created = execute(admin, {"operationId": str(uuid.uuid4()), "orgRevision": 1,
            "action": "create", "type": "reference", "taskId": str(task.pk),
            "mapId": str(document.pk), "mapVersions": {str(document.pk): 0}})
        reference = created["nodeIds"][0]
        document.refresh_from_db()
        self.assertEqual(projection(admin, document, self.workspace)["tasks"][0]["content"], task.content)
        for action in ("delete", "convert"):
            with self.subTest(action=action):
                task.refresh_from_db()
                request = self.request(people=[person("other", isSystemAdmin=True)])
                result = execute(request, self.command(action=action, type="text", nodeIds=[original],
                    taskVersions={str(task.pk): task.version}))
                document.refresh_from_db()
                row = graph.index(document.document)[reference]
                self.assertEqual((row["id"], row["type"], row["text"]),
                    (reference, "text", task.content))
                self.assertNotIn("taskId", row)
                undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
                document.refresh_from_db()
                self.assertEqual(graph.index(document.document)[reference]["type"], "reference")

    def test_direct_app_admin_keeps_title_even_with_department_exclusion(self):
        task, _ = self.task()
        self.rule("employee", "other")
        self.rule("excludedEmployee", "other")
        self.assertEqual(self.title(actor(), task), task.content)

    def test_system_department_admin_rules_follow_auth_ancestry_and_exclusions(self):
        task, _ = self.task()
        departments = [{"deptId": 10, "parentDeptId": None}, {"deptId": 20, "parentDeptId": 10}]
        request = self.request(departments=departments,
            people=[person("other", departments=[{"deptId": 20}])])
        for scope, target, expected in (("department", "10", ""),
                ("department", "20", task.content), ("departmentSub", "10", task.content)):
            with self.subTest(scope=scope, target=target):
                rule = self.rule(scope, target)
                self.assertEqual(self.title(request, task), expected)
                rule.delete()
        self.rule("departmentSub", "10")
        self.rule("excludedEmployee", "other")
        self.assertEqual(self.title(request, task), "")

    def test_app_projected_department_ids_cannot_grant_system_department_role(self):
        task, _ = self.task()
        self.rule("department", "20")
        request = self.request(departments=[{"deptId": 10}],
            people=[person("other", departments=[{"deptId": 10}])])
        request._task_prepared_org_snapshot = ([{"deptId": 20}],
            [person("other", departments=[{"deptId": 20}], taskDepartments=[{"deptId": 20}])], 1)
        self.assertEqual(self.title(request, task), "")
        del request._task_raw_auth_org_snapshot
        self.assertEqual(self.title(request, task), "")

    def test_current_effective_user_requires_introspection_not_directory_or_actor(self):
        task, _ = self.task()
        request = self.request(user="other", people=[person("other", isSystemAdmin=True),
            person("platform-admin", isSystemAdmin=True)])
        request.auth_actor_user_id = "platform-admin"
        self.assertEqual(self.title(request, task), "")
        request.auth_can_use_system_admin = True
        self.assertEqual(self.title(request, task), task.content)
        self.assertEqual(self.title(request, task, owner="unrelated"), "")

    def test_missing_invalid_or_inactive_system_admin_evidence_stays_blank(self):
        task, _ = self.task()
        for value in (None, False, "true", 1, {}):
            with self.subTest(flag=value):
                request = self.request(people=[person("other", isSystemAdmin=value)])
                self.assertEqual(self.title(request, task), "")
        for changes in ({"status": "inactive"}, {"accountStatus": "disabled"}):
            with self.subTest(changes=changes):
                request = self.request(people=[person("other", isSystemAdmin=True, **changes)])
                self.assertEqual(self.title(request, task), "")
        self.assertEqual(self.title(actor(), task), "")

    def test_mismatched_raw_and_prepared_revisions_fail_closed(self):
        task, _ = self.task()
        request = self.request(people=[person("other", isSystemAdmin=True)])
        request._task_prepared_org_snapshot = ([], [], 2)
        self.assertEqual(self.title(request, task), "")

    def test_unrelated_reader_in_admin_shared_view_still_prevents_title_release(self):
        task, _ = self.task()
        view = TaskUserView.objects.create(owner_user_id="other", key="", name="管理员共享视图")
        permission = TaskUserViewPermission.objects.create(view=view, scope_type="employee",
            target_id="unrelated", permission_level="view")
        request = self.request(people=[person("other", isSystemAdmin=True)])
        self.assertEqual(self.title(request, task, view=view), "")
        permission.delete()
        self.assertEqual(self.title(request, task, view=view), task.content)

    def test_local_administrators_cannot_release_external_task_titles(self):
        task, _ = self.task()
        TaskItem.objects.filter(pk=task.pk).update(record_origin="external")
        self.rule("employee", "other")
        request = self.request(people=[person("other", isSystemAdmin=True)])
        self.assertEqual(self.title(request, task), "")

    def test_many_admin_readers_share_one_query_and_no_auth_requests(self):
        task, _ = self.task()
        task = TaskItem.objects.prefetch_related("assignees").get(pk=task.pk)
        self.rule("departmentSub", "10")
        people = [person(f"reader-{number}", departments=[{"deptId": 20}]) for number in range(100)]
        request = self.request(departments=[{"deptId": 10}, {"deptId": 20, "parentDeptId": 10}], people=people)
        documents = [TaskMindMapDocument(scope="person", owner_user_id=row["userId"]) for row in people]
        with patch("task_management_api.org_client._post", side_effect=AssertionError("no Auth inside conversion")):
            policy = AutomaticTextTitles(request, documents, [task])
            with CaptureQueriesContext(connection) as captured:
                for document in documents:
                    self.assertEqual(policy.title(document, task), task.content)
        self.assertEqual(len(captured), 1)


class RawAuthConversionSnapshotTests(SimpleTestCase):
    def test_custom_department_projection_keeps_original_auth_snapshot_for_titles(self):
        request = actor()
        raw = ([{"deptId": 10}], [person("other", departments=[{"deptId": 10}])], 8)
        projected = ([{"deptId": 20}], [person("other", departments=[{"deptId": 20}])], 8)
        state = SimpleNamespace(key="custom-departments", revision=3)
        with patch("task_management_api.department_usage.scope_state", return_value=state), \
                patch.object(task_views, "get_auth_organization_snapshot", return_value=raw) as fetch, \
                patch("task_management_api.custom_departments.fresh_directory", return_value=projected):
            self.assertEqual(task_views._unscoped_org_snapshot(request, required=True), projected)
        self.assertIs(request._task_raw_auth_org_snapshot, raw)
        self.assertIs(request._task_prepared_org_snapshot, projected)
        fetch.assert_called_once_with()

    def test_directory_retry_replaces_raw_snapshot_and_refresh_checks_revision(self):
        request = actor()
        old = ([], [person("other", isSystemAdmin=True)], 8)
        fresh = ([], [person("other", isSystemAdmin=False)], 9)
        with patch("task_management_api.department_usage.scope_state", return_value=None), \
                patch.object(task_views, "get_auth_organization_snapshot", side_effect=[old, fresh]) as fetch, \
                patch.object(task_views, "sync_auth_departments", side_effect=[
                    StaleDepartmentDirectorySnapshot("stale"), SimpleNamespace(changed=False)]), \
                patch.object(task_views, "get_auth_organization_revision", return_value=9):
            self.assertEqual(task_views._unscoped_org_snapshot(request, required=True), fresh)
            self.assertEqual(task_views._refresh_org_snapshot(request, 9, required=True), fresh)
        self.assertEqual(request._task_raw_auth_org_snapshot, fresh)
        self.assertEqual(fetch.call_count, 2)
