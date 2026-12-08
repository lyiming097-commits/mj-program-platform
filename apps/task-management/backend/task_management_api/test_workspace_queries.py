"""Workspace loading must not query department membership for every card."""

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from . import task_views, tests as domain_test_helpers
from .models import TaskDepartmentMember, TaskRecipient, TaskTreeNode, TaskCompanyTreePermission
from .task_permissions import can_send_from_department, task_recipient_matches_user


class WorkspaceQueryTests(TestCase):
    def setUp(self):
        self.fixture = domain_test_helpers.TaskDomainTests()
        self.fixture.setUp()
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")

    def make_department_task(self, content):
        task = self.fixture.make_task(
            content,
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.fixture.department.pk),
        )
        TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_COMPANY)
        return task

    def workspace_queries(self):
        request = self.fixture.request(
            "get", "/api/task-management/workspace?view=company", user_id="member-1",
        )
        with CaptureQueriesContext(connection) as queries:
            response = task_views.workspace(request)
        self.assertEqual(response.status_code, 200, response.content)
        return len(queries), self.fixture.payload(response)

    def test_task_and_department_growth_does_not_add_queries_per_row(self):
        self.make_department_task("初始任务")
        initial_count, initial = self.workspace_queries()
        self.assertEqual(len(initial["tasks"]), 1)
        self.assertTrue(initial["tasks"][0]["isRecipient"])

        for index in range(30):
            self.make_department_task(f"部门任务 {index}")
        task_count, expanded = self.workspace_queries()
        self.assertEqual(len(expanded["tasks"]), 31)
        self.assertTrue(all(task["isRecipient"] for task in expanded["tasks"]))
        self.assertLessEqual(task_count, initial_count + 2)

        for index in range(20):
            self.fixture.make_auth_department(f"其他部门 {index}")
        department_count, expanded = self.workspace_queries()
        self.assertEqual(len(expanded["departmentItems"]), 21)
        self.assertLessEqual(department_count, task_count + 2)

    def test_recipient_membership_cache_expires_with_request(self):
        task = self.make_department_task("部门收件任务")
        # Nullable legacy FK must use the same active-membership rules.
        task.recipients.update(department=None)
        request = self.fixture.request("get", "/workspace", user_id="member-1")
        self.assertTrue(task_recipient_matches_user(task, "member-1", request=request))
        # Passing another identity must not borrow the request user's cache.
        self.assertFalse(task_recipient_matches_user(task, "other-1", request=request))
        TaskDepartmentMember.objects.filter(
            department=self.fixture.department, user_id="member-1",
        ).delete()
        next_request = self.fixture.request("get", "/workspace", user_id="member-1")
        self.assertFalse(task_recipient_matches_user(task, "member-1", request=next_request))

        TaskDepartmentMember.objects.create(
            department=self.fixture.department, user_id="member-1",
        )
        self.fixture.department.is_active = False
        self.fixture.department.is_selectable = False
        self.fixture.department.save(update_fields=["is_active", "is_selectable"])
        next_request = self.fixture.request("get", "/workspace", user_id="member-1")
        self.assertFalse(task_recipient_matches_user(task, "member-1", request=next_request))

    def test_supervisor_checks_are_batched_and_revalidated_on_next_request(self):
        departments = [self.fixture.department] + [
            self.fixture.make_auth_department(f"查询测试部门 {index}") for index in range(20)
        ]
        for department in departments:
            TaskDepartmentMember.objects.update_or_create(
                department=department, user_id="member-1", defaults={"role": "主管"},
            )
        request = self.fixture.request("get", "/workspace", user_id="member-1")
        with CaptureQueriesContext(connection) as queries:
            self.assertTrue(all(can_send_from_department(request, department) for department in departments))
        # Directory, membership, app-admin, root ACL and departmentSub ancestor
        # reads are request-wide; the 21 departments must not cause per-row IO.
        self.assertLessEqual(len(queries), 6)
        with CaptureQueriesContext(connection) as repeated:
            self.assertTrue(all(can_send_from_department(request, department) for department in departments))
        self.assertEqual(len(repeated), 0)
        # Cached manager records must never authorize another identity.
        other = self.fixture.request("get", "/workspace", user_id="other-1")
        self.assertFalse(can_send_from_department(other, self.fixture.department))
        TaskDepartmentMember.objects.filter(
            department=self.fixture.department, user_id="member-1",
        ).delete()
        next_request = self.fixture.request("get", "/workspace", user_id="member-1")
        self.assertFalse(can_send_from_department(next_request, self.fixture.department))
