import json
from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, TransactionTestCase

from . import task_views as api, tests as helpers
from .archive_snapshots import freeze_task
from .management.commands.initialize_company_departments import build_plan, INITIALIZATION_KEY
from .models import AppConfigurationRevision, TaskAssignee, TaskHistoryLog, TaskItem, TaskTreeNode, TaskDepartmentUsageScope
from .node_selection_actions import update_selected_tasks
from .task_assignment import smallest_departments


class DepartmentAssignmentTests(TestCase):
    def setUp(self):
        self.f = helpers.TaskDomainTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)

    def create(self, scope="company", **fields):
        return api.tasks_collection(self.f.request("post", "/tasks", {
            "content": "部门分配", "originScope": scope, "treeScope": scope,
            **({"treeDepartmentId": str(self.f.department.pk), "originDepartmentId": str(self.f.department.pk)}
               if scope == "department" else {}),
            **({"treeUserId": "admin-1"} if scope == "person" else {}),
            "recipients": [{"type": "employee", "id": "admin-1"}], **fields,
        }))

    def edit(self, task, fields, user="admin-1"):
        response = api.task_item(self.f.request("patch", f"/tasks/{task.pk}", fields, user_id=user), task.pk)
        task.refresh_from_db()
        return response

    def company(self):
        response = self.create(assigneeDepartmentId=str(self.f.department.pk))
        self.assertEqual(response.status_code, 201, response.content)
        return TaskItem.objects.get(pk=self.f.payload(response)["item"]["id"])

    def test_company_department_is_a_separate_assignment_not_a_person(self):
        task = self.company()
        item = self.f.payload(api.task_item(self.f.request("get", f"/tasks/{task.pk}"), task.pk))["item"]
        self.assertEqual(item["assigneeDepartmentId"], str(self.f.department.pk))
        self.assertEqual(item["assigneeDepartmentName"], "研发部")
        self.assertEqual(item["assigneeUserIds"], [])
        self.assertFalse(task.assignees.exists())
        self.assertEqual(list(task.recipients.values_list("target_id", flat=True)), ["admin-1"])
        # Department assignment is metadata; it cannot silently grant content ACL.
        denied = api.task_item(self.f.request("get", f"/tasks/{task.pk}", user_id="other-1"), task.pk)
        self.assertIn(denied.status_code, (403, 404))

    def test_detail_save_preserves_existing_absorbed_department_but_new_assignment_is_rejected(self):
        task = self.company()
        TaskDepartmentUsageScope.objects.create(rules=[])
        response = self.edit(task, {"content": "修改内容", "taskVersion": task.version,
            "assigneeDepartmentId": str(self.f.department.pk), "assigneeUserIds": []})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(task.content, "修改内容")
        self.assertEqual(task.assignee_department_id, self.f.department.pk)
        response = self.create(assigneeDepartmentId=str(self.f.department.pk))
        self.assertEqual(response.status_code, 400, response.content)

    def test_company_rejects_people_and_conflicting_types(self):
        for fields in ({"assigneeUserIds": ["member-1"]},
                       {"assigneeUserId": "member-1", "assigneeDepartmentId": str(self.f.department.pk)}):
            with self.subTest(fields=fields):
                response = self.create(**fields)
                self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(TaskItem.objects.count(), 0)

    def test_department_accepts_people_or_another_department_and_person_accepts_people_only(self):
        for scope in ("person", "department"):
            response = self.create(scope, assigneeUserIds=["member-1"])
            self.assertEqual(response.status_code, 201, response.content)
            self.assertEqual(self.f.payload(response)["item"]["assigneeUserIds"], ["member-1"])
            receiver = self.f.make_auth_department("接收" + scope)
            response = self.create(scope, assigneeUserIds=[], assigneeDepartmentId=receiver.pk)
            self.assertEqual(response.status_code, 201 if scope == "department" else 400, response.content)
        response = self.create("person", assigneeUserIds=["member-1", "other-1"])
        self.assertEqual(response.status_code, 400, response.content)

    def test_department_self_assignment_denied_on_create_reference_edit_and_batch(self):
        own = self.f.department.pk
        fields = {"assigneeDepartmentId": own}
        response = self.create("department", **fields)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.f.payload(response)["code"], "DEPARTMENT_SELF_ASSIGNMENT")
        response = self.create("department", assigneeUserIds=["admin-1"])
        task = TaskItem.objects.get(pk=self.f.payload(response)["item"]["id"])
        TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="admin-1")
        response = self.edit(task, {**fields, "sourceDepartmentId": self.f.make_auth_department("其他部门").pk}, user="manager-1")
        self.assertEqual(response.status_code, 400, response.content)
        company = self.company()
        version = company.version
        response = update_selected_tasks(self.f.request("post", "/tasks/batch-update", {
            "tasks": [{"id": row.pk, "version": row.version} for row in (company, task)], "changes": fields}))
        self.assertEqual(response.status_code, 400, response.content)
        company.refresh_from_db()
        self.assertEqual(company.version, version)
        task.refresh_from_db()
        self.assertIsNone(task.assignee_department_id)
        # A legacy selection can be echoed when editing the title, then cleared.
        TaskItem.objects.filter(pk=task.pk).update(assignee_department_id=own, assignee_user_id="")
        task.assignees.all().delete()
        self.assertEqual(self.edit(task, {**fields, "assigneeUserIds": [], "content": "历史任务"}, user="manager-1").status_code, 200)
        self.assertEqual(self.edit(task, {"assigneeDepartmentId": None}, user="manager-1").status_code, 200)
        self.assertEqual(self.edit(task, fields, user="manager-1").status_code, 400)

    def test_absorbed_source_cannot_assign_to_display_department(self):
        child = self.f.make_auth_department("被合并子部门", parent=self.f.department, manager_user_id="admin-1")
        task = self.f.make_task("历史子部门任务", origin_scope="department", origin_department=child)
        TaskItem.objects.filter(pk=task.pk).update(source_scope="department", source_department=child)
        TaskDepartmentUsageScope.objects.create(rules=[{"departmentId": str(self.f.department.auth_department_id),
                                                       "includeDescendants": True}])
        response = self.edit(task, {"assigneeDepartmentId": self.f.department.pk})
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.f.payload(response)["code"], "DEPARTMENT_SELF_ASSIGNMENT")

    def test_invalid_or_disabled_department_rejected_without_changes(self):
        for value in (True, {}, [], "missing", "9999999999999999999999999999999", -1, 0.5):
            response = self.create(assigneeDepartmentId=value)
            self.assertEqual(response.status_code, 400, response.content)
        self.f.department.is_selectable = False
        self.f.department.save(update_fields=["is_selectable"])
        response = self.create(assigneeDepartmentId=self.f.department.pk)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(TaskItem.objects.count(), 0)

    def test_replace_legacy_person_and_clear_preserve_business_fields_and_recipients(self):
        task = self.f.make_task("旧人员任务", assignee_user_id="member-1")
        node = TaskTreeNode.objects.create(task=task, tree_scope="company")
        TaskAssignee.objects.create(task=task, user_id="member-1", user_name="部门成员")
        before = (task.start_date, task.estimated_completion_date, task.workflow_stage,
                  list(task.recipients.values_list("target_id", flat=True)))
        response = self.edit(task, {"assigneeDepartmentId": self.f.department.pk})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(task.assignees.exists())
        self.assertEqual(task.assignee_user_id, "")
        self.assertEqual(task.assignee_department_id, self.f.department.pk)
        self.assertEqual((task.start_date, task.estimated_completion_date, task.workflow_stage,
                          list(task.recipients.values_list("target_id", flat=True))), before)
        node.refresh_from_db()
        self.assertEqual(node.task_id, task.pk)
        self.assertTrue(TaskHistoryLog.objects.filter(target_id=task.pk, summary__contains="研发部").exists())
        self.assertEqual(self.edit(task, {"assigneeDepartmentId": None}).status_code, 200)
        self.assertIsNone(task.assignee_department_id)

    def test_reference_uses_original_source_not_current_view_or_spoofed_scope(self):
        task = self.company()
        TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="admin-1")
        response = self.edit(task, {"assigneeUserIds": ["member-1"], "sourceScope": "person"})
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(task.assignee_department_id, self.f.department.pk)
        response = self.edit(task, {"content": "普通标题编辑仍有效", "assigneeUserName": "非权威显示名"})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(task.assignee_department_id, self.f.department.pk)

    def test_permissions_and_stale_versions_are_not_bypassed(self):
        task = self.company()
        old_request = self.f.request("patch", f"/tasks/{task.pk}", {"assigneeDepartmentId": None})
        self.assertIn(self.edit(task, {"assigneeDepartmentId": None}, "other-1").status_code, (403, 404))
        self.assertEqual(self.edit(task, {"content": "变更"}).status_code, 200)
        response = api.task_item(old_request, task.pk)
        self.assertEqual(response.status_code, 409, response.content)
        task.refresh_from_db()
        self.assertEqual(task.assignee_department_id, self.f.department.pk)

    def test_batch_assignment_is_atomic_across_source_types_and_clear_is_supported(self):
        company = self.company()
        response = self.create("person", assigneeUserIds=["member-1"])
        personal = TaskItem.objects.get(pk=self.f.payload(response)["item"]["id"])
        def batch(changes):
            return update_selected_tasks(self.f.request("post", "/tasks/batch-update", {
                "tasks": [{"id": task.pk, "version": task.version} for task in (company, personal)],
                "changes": changes,
            }))
        response = batch({"assigneeDepartmentId": self.f.department.pk, "startDate": "2026-12-01"})
        self.assertEqual(response.status_code, 400, response.content)
        personal.refresh_from_db()
        self.assertEqual(personal.assignee_user_id, "member-1")
        self.assertNotEqual(personal.start_date, date(2026, 12, 1))
        response = batch({"assigneeUserIds": [], "assigneeDepartmentId": None})
        self.assertEqual(response.status_code, 200, response.content)
        for task in (company, personal):
            task.refresh_from_db()
            self.assertIsNone(task.assignee_department_id)
            self.assertEqual(task.assignee_user_id, "")

    def test_snapshot_keeps_department_and_all_independent_copies_clear_assignment(self):
        company = self.company()
        snapshot = freeze_task(company, "admin-1")
        self.assertEqual(snapshot["assigneeDepartmentName"], "研发部")
        request = self.f.request("post", "/copy")
        copied = TaskItem.objects.get(pk=api._independent_task_copy(company, request, [], destination_scope="person"))
        self.assertIsNone(copied.assignee_department_id)
        self.assertEqual(copied.assignee_user_id, "")
        same = TaskItem.objects.get(pk=api._independent_task_copy(company, request, [], destination_scope="company"))
        self.assertIsNone(same.assignee_department_id)
        personal = self.f.make_task("个人任务", origin_scope="person", assignee_user_id="member-1")
        copied = TaskItem.objects.get(pk=api._independent_task_copy(personal, request, [], destination_scope="company"))
        self.assertFalse(copied.assignees.exists())
        self.assertEqual(copied.assignee_user_id, "")
        self.assertEqual(personal.assignee_user_id, "member-1")
        self.assertEqual(company.assignee_department_id, self.f.department.pk)


class CompanyDepartmentInitializationTests(TransactionTestCase):
    def setUp(self):
        self.f = helpers.TaskDomainTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.leaf = self.f.make_auth_department("研发一组", parent=self.f.department, member_ids=["member-1"])
        self.task = self.f.make_task("旧公司任务", assignee_user_id="member-1")
        TaskAssignee.objects.create(task=self.task, user_id="member-1", user_name="部门成员")
        self.snapshot = self.f.auth_organization_snapshot()

    def command(self, *args, revision=17):
        output = StringIO()
        module = "task_management_api.management.commands.initialize_company_departments"
        with patch(f"{module}.get_auth_organization_snapshot", return_value=self.snapshot), \
             patch(f"{module}.get_auth_organization_revision", return_value=revision):
            call_command("initialize_company_departments", *args, stdout=output)
        return json.loads(output.getvalue())

    def test_lowest_actual_membership_and_unrelated_siblings(self):
        departments, employees, _ = self.snapshot
        member = next(person for person in employees if person["userId"] == "member-1")
        self.assertEqual([row["deptId"] for row in smallest_departments(member, departments)], [self.leaf.auth_department_id])
        sibling = self.f.make_auth_department("另一组", parent=self.f.department, member_ids=["member-1"])
        departments, employees, _ = self.f.auth_organization_snapshot()
        member = next(person for person in employees if person["userId"] == "member-1")
        self.assertEqual({row["deptId"] for row in smallest_departments(member, departments)},
                         {self.leaf.auth_department_id, sibling.auth_department_id})
        self.assertEqual(smallest_departments({"departments": [{"deptId": self.f.department.auth_department_id}]}, departments)[0]["deptId"],
                         self.f.department.auth_department_id, "must not invent membership of a child department")

    def test_dry_run_apply_audit_preservation_and_one_time_marker(self):
        before = (self.task.start_date, self.task.estimated_completion_date, self.task.workflow_stage, self.task.created_at)
        plan = self.command()
        self.assertEqual(plan["taskCount"], 1)
        self.assertEqual(plan["changes"][0]["departmentId"], self.leaf.pk)
        self.task.refresh_from_db()
        self.assertEqual(self.task.assignee_user_id, "member-1")
        self.assertFalse(AppConfigurationRevision.objects.filter(key=INITIALIZATION_KEY).exists())
        applied = self.command("--apply", "--expected-plan", plan["planDigest"])
        self.assertEqual(applied["taskCount"], 1)
        self.task.refresh_from_db()
        self.assertEqual(self.task.assignee_department_id, self.leaf.pk)
        self.assertFalse(self.task.assignees.exists())
        self.assertEqual((self.task.start_date, self.task.estimated_completion_date, self.task.workflow_stage, self.task.created_at), before)
        self.assertTrue(TaskHistoryLog.objects.filter(action="company_department_initialized", target_id=self.task.pk).exists())
        self.assertTrue(self.command("--apply")["alreadyApplied"])

    def test_ambiguous_or_missing_membership_blocks_apply_until_explicit_resolution(self):
        self.f.make_auth_department("另一组", member_ids=["member-1"])
        self.f.make_task("无部门人员", assignee_user_id="other-1")
        self.snapshot = self.f.auth_organization_snapshot()
        plan = self.command()
        self.assertEqual(len(plan["unresolved"]), 2)
        with self.assertRaises(CommandError):
            self.command("--apply", "--expected-plan", plan["planDigest"])
        args = ("--department-for", f"member-1={self.leaf.auth_department_id}", "--clear-user", "other-1")
        plan = self.command(*args)
        self.assertFalse(plan["unresolved"])
        self.command(*args, "--apply", "--expected-plan", plan["planDigest"])
        self.assertEqual(TaskItem.objects.get(content="无部门人员").assignee_user_id, "")

    def test_changed_tasks_or_directory_reject_stale_plan_without_writes(self):
        plan = self.command()
        with self.assertRaises(CommandError):
            self.command("--apply", "--expected-plan", plan["planDigest"], revision=18)
        TaskItem.objects.filter(pk=self.task.pk).update(version=self.task.version + 1)
        with self.assertRaises(CommandError):
            self.command("--apply", "--expected-plan", plan["planDigest"])
        self.task.refresh_from_db()
        self.assertEqual(self.task.assignee_user_id, "member-1")
        self.assertFalse(AppConfigurationRevision.objects.filter(key=INITIALIZATION_KEY).exists())

    def test_plan_excludes_personal_external_deleted_and_unassigned_tasks(self):
        self.f.make_task("个人来源", origin_scope="person", assignee_user_id="member-1")
        for fields in ({"record_origin": "external"}, {"is_deleted": True}):
            task = self.f.make_task("不迁移", assignee_user_id="member-1")
            TaskItem.objects.filter(pk=task.pk).update(**fields)
        self.f.make_task("空分配")
        plan = build_plan(*self.snapshot[:2])
        self.assertEqual([row["taskId"] for row in plan["changes"]], [self.task.pk])
