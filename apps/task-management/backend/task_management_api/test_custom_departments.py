import json
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import RequestFactory, TestCase

from . import custom_departments as custom
from .department_directory import sync_auth_departments
from .department_usage import business_departments, department_display_ids, eligible_employees, scope_state
from .management.commands.migrate_custom_departments import activate, plan
from .models import (TaskDepartment, TaskDepartmentTreePermission, TaskDepartmentUsageAudit, TaskDepartmentUsageScope,
                     TaskItem, TaskPersonalArchive, TaskPoolState, TaskTodoTimelineVersion, TaskTreeNode)
from .task_permissions import department_tree_permission_level, is_department_manager
from .task_views import _department_tree, _org_snapshot, _personal_work_people


class CustomDepartmentsTests(TestCase):
    def setUp(self):
        self.ds = [{"deptId": 100, "name": "产品部", "managerUserId":"m"},
                   {"deptId": 101, "name":"测试组", "parentDeptId":100},
                   {"deptId": 200, "name":"设计部"}]
        self.people = [{"userId": name, "name": name, "status":"active", "accountStatus":"enabled",
                        "departments":[{"deptId": dept_id}]} for name, dept_id in [("m",100),("a",101),("b",200)]]
        sync_auth_departments(self.ds, employees=self.people, org_revision=9)
        TaskDepartmentUsageScope.objects.create(rules=[{"departmentId":"100","includeDescendants":True},
                                                       {"departmentId":"200","includeDescendants":False}])
        self.root, self.child = [TaskDepartment.objects.get(auth_department_id=i) for i in (100,101)]
        self.task = TaskItem.objects.create(content="验收", origin_department=self.child,
            origin_scope="department", created_by_user_id="a", origin_user_id="a")
        self.node = TaskTreeNode.objects.create(tree_department=self.child, task=self.task, tree_scope="department")
        data, _ = plan(self.ds,self.people,9)
        activate(data,self.people,self.ds)

    def req(self, uid="admin", data=None):
        r = RequestFactory().get("/") if data is None else RequestFactory().post("/", data, content_type="application/json")
        r.auth_user_id = r.auth_actor_user_id = r.auth_user_name = uid
        r.auth_can_use_system_admin = uid == "admin"
        r.task_org_snapshot = (self.ds,self.people,9)
        return r

    def test_task_identity_membership_permissions_and_directory(self):
        self.task.refresh_from_db()
        self.node.refresh_from_db()
        self.assertEqual((self.task.source_department_id,self.node.tree_department_id,self.task.original_node_id),
                         (self.root.pk,self.root.pk,self.node.pk))
        self.assertEqual(self.task.origin_department_id, self.root.pk)
        self.assertEqual(department_display_ids(self.ds)[self.child.pk],self.root.pk)
        self.assertEqual(business_departments().count(),2)
        self.root.refresh_from_db()
        self.assertEqual(self.root.manager_user_id, "")
        self.assertEqual(self.root.members.get(user_id="m").role, "成员")
        r = self.req("a")
        ds,people,_ = _org_snapshot(r,required=True)
        self.assertEqual({str(d["deptId"]) for d in ds},{str(d.pk) for d in business_departments()})
        self.assertEqual(next(p for p in people if p["userId"]=="a")["departments"][0]["name"],"产品部")
        self.assertEqual(department_tree_permission_level(r,self.root.pk),"manage")
        self.assertFalse(is_department_manager("a",TaskDepartment.objects.get(pk=self.root.pk)))
        self.assertFalse(department_tree_permission_level(self.req("b"),self.root.pk))
        TaskDepartmentTreePermission.objects.create(department=self.root,scope_type="excludedMember",target_id="a",permission_level="manage")
        self.assertEqual(department_tree_permission_level(self.req("a"),self.root.pk),"view")
        self.assertEqual(custom.settings_view(self.req("a")).status_code,403)

    def test_application_departments_ignore_stale_nesting_without_losing_system_source_members(self):
        state = scope_state()
        for group in state.rules:
            if group["id"] == str(self.root.pk):
                group["managerUserId"] = "m"
        state.save(update_fields=["rules"])
        custom.materialize(state.rules, self.ds, self.people)
        peer = TaskDepartment.objects.get(name="设计部", directory_source="custom")
        TaskDepartment.objects.filter(pk=peer.pk).update(parent_id=self.root.pk)
        tree = _department_tree(business_departments(), usage_scope=False)
        self.assertEqual({row["id"] for row in tree}, {str(self.root.pk), str(peer.pk)})
        self.assertTrue(all(row["parentId"] == "" and row["children"] == [] for row in tree))
        # The system source's recursive member import remains effective.
        self.assertEqual(set(self.root.members.values_list("user_id", flat=True)), {"m", "a"})
        departments, employees = custom.project(state.rules, self.ds, self.people)
        people = _personal_work_people(self.req("m"), departments, employees)
        self.assertEqual({row["userId"] for row in people}, {"m", "a"})
        self.assertNotIn("b", {row["userId"] for row in people})
        self.assertIn("b", {row["userId"] for row in _personal_work_people(self.req(), departments, employees)})
        self.assertEqual(department_tree_permission_level(self.req("m"), peer.pk), "")
        TaskDepartmentTreePermission.objects.create(department=self.root, scope_type="departmentSub",
                                                   target_id=str(self.root.pk), permission_level="view")
        self.assertEqual(department_tree_permission_level(self.req("b"), self.root.pk), "")

    @patch("task_management_api.custom_departments.get_auth_organization_revision", return_value=9)
    def test_save_rename_create_manager_move_exclusion_and_revision(self, revision):
        received = TaskItem.objects.create(content="待处理", origin_scope="company",
            assignee_department=self.root, assignee_department_name=self.root.name)
        from .archive_snapshots import freeze_task
        snapshot = freeze_task(received, "admin")
        payload = json.loads(custom.settings_view(self.req()).content)
        row = next(g for g in payload["items"] if g["id"]==str(self.root.pk))
        row.update(name="产品交付", excludedIds=["a"],managerUserId="m")
        payload["items"].append({"id":"new-qa","name":"验收组","managerUserId":"a","memberIds":["b"],
                                 "excludedIds":[],"sources":[]})
        result = custom.settings_view(self.req(data=payload))
        self.assertEqual(result.status_code,200,result.content)
        received.refresh_from_db()
        self.assertEqual(received.assignee_department_name, "产品交付")
        self.assertEqual(snapshot["assigneeDepartmentName"], "产品部")
        new = TaskDepartment.objects.get(name="验收组")
        self.assertEqual(new.manager_user_id,"a")
        self.assertEqual(department_display_ids(self.ds)[self.child.pk],self.root.pk)
        self.assertEqual(custom.settings_view(self.req(data=payload)).status_code,409)
        self.assertFalse(department_tree_permission_level(self.req("a"),self.root.pk))
        self.assertTrue(is_department_manager("a",new))
        self.assertEqual(set(new.members.values_list("user_id",flat=True)),{"a","b"})
        self.assertEqual(self.task.pk,TaskItem.objects.get(content="验收").pk)
        self.assertEqual(sync_auth_departments(self.ds,employees=self.people,org_revision=10).changed,False)
        self.assertEqual(TaskDepartment.objects.get(pk=self.root.pk).name,"产品交付")
        departed = [{**p,"status":"离职"} if p["userId"]=="a" else p for p in self.people]
        custom.fresh_directory(scope_state(),(self.ds,departed,10),sync=True)
        self.assertFalse(is_department_manager("a",new))
        self.assertNotIn("a",{p["userId"] for p in eligible_employees(self.ds,departed,scope_state())})

    @patch("task_management_api.custom_departments.get_auth_organization_revision", return_value=9)
    def test_delete_is_rejected_even_with_confirmation(self, revision):
        payload = json.loads(custom.settings_view(self.req()).content)
        key = str(self.root.pk)
        payload["items"] = [g for g in payload["items"] if g["id"] != key]
        self.assertEqual(custom.settings_view(self.req(data=payload)).status_code, 400)
        payload["deletedDepartmentIds"] = [key]
        self.assertEqual(custom.settings_view(self.req(data=payload)).status_code, 400)
        self.assertTrue(TaskDepartment.objects.get(pk=self.root.pk).is_active)

    @patch("task_management_api.custom_departments.get_auth_organization_revision", return_value=9)
    def test_disable_and_reenable_preserve_config_and_tasks_without_grants(self, revision):
        payload = json.loads(custom.settings_view(self.req()).content)
        key = str(self.root.pk)
        row = next(g for g in payload["items"] if g["id"] == key)
        row.update(enabled=False, managerUserId="m", memberIds=["b"], excludedIds=["a"])
        assigned = TaskItem.objects.create(content="交办任务", origin_scope="company", assignee_department=self.root,
                                          assignee_department_name=self.root.name)
        before = list(TaskItem.objects.order_by("pk").values())
        response = custom.settings_view(self.req(data=payload))
        self.assertEqual(response.status_code, 200, response.content)
        self.root.refresh_from_db()
        self.assertFalse(self.root.is_active)
        self.assertFalse(self.root.is_selectable)
        self.assertFalse(self.root.members.exists())
        self.assertFalse(business_departments().filter(pk=self.root.pk).exists())
        self.assertNotIn(self.child.pk, department_display_ids(self.ds))
        projected, people = custom.project(scope_state().rules, self.ds, self.people)
        self.assertNotIn(key, {g["deptId"] for g in projected})
        self.assertEqual(next(p for p in people if p["userId"] == "m")["taskDepartments"], [])
        self.assertTrue(TaskTreeNode.objects.filter(pk=self.node.pk, tree_department=self.root).exists())
        self.assertTrue(TaskItem.objects.filter(pk=assigned.pk, assignee_department=self.root).exists())
        self.assertFalse(department_tree_permission_level(self.req(), self.root.pk))
        self.assertEqual(list(TaskItem.objects.order_by("pk").values()), before)
        self.assertEqual(next(g for g in scope_state().rules if g["id"] == key)["managerUserId"], "m")
        # A legacy client omitting enabled must not silently reactivate it.
        payload = json.loads(custom.settings_view(self.req()).content)
        next(g for g in payload["items"] if g["id"] == key).pop("enabled")
        response = custom.settings_view(self.req(data=payload))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(TaskDepartment.objects.get(pk=key).is_active)
        payload = json.loads(custom.settings_view(self.req()).content)
        next(g for g in payload["items"] if g["id"] == key)["enabled"] = True
        response = custom.settings_view(self.req(data=payload))
        self.assertEqual(response.status_code, 200, response.content)
        self.root.refresh_from_db()
        self.assertTrue(self.root.is_active)
        self.assertEqual(self.root.manager_user_id, "m")
        self.assertEqual(set(self.root.members.values_list("user_id", flat=True)), {"m", "b"})
        self.assertEqual(department_display_ids(self.ds)[self.child.pk], self.root.pk)

    @patch("task_management_api.custom_departments.get_auth_organization_revision", return_value=9)
    def test_enabled_is_boolean_and_conflicts_do_not_apply(self, revision):
        payload = json.loads(custom.settings_view(self.req()).content)
        payload["items"][0]["enabled"] = "false"
        self.assertEqual(custom.settings_view(self.req(data=payload)).status_code, 400)
        payload["items"][0]["enabled"] = False
        payload["orgRevision"] = "8"
        self.assertEqual(custom.settings_view(self.req(data=payload)).status_code, 409)
        self.assertTrue(TaskDepartment.objects.get(pk=payload["items"][0]["id"]).is_active)

    def test_maintenance_requires_exact_plan_and_preserves_other_task_originals(self):
        assigned = TaskItem.objects.create(content="只清空负责人", origin_scope="company", assignee_department=self.root,
                                           assignee_department_name=self.root.name)
        # An external original placed inside this department is not its creation.
        outside = TaskItem.objects.create(content="外来本体", origin_scope="company", source_scope="company")
        outside_node = TaskTreeNode.objects.create(task=outside, tree_scope="department", tree_department=self.root,
                                                 parent_node=self.node)
        source_copy = TaskTreeNode.objects.create(task=self.task, tree_scope="company")
        positions = {str(self.task.pk): {"inDay": True}, str(outside.pk): {"inDay": True, "parentTaskId": str(self.task.pk)}}
        dated = TaskTodoTimelineVersion.objects.create(owner_user_id="a", effective_date="2026-11-18", task_placements=positions)
        historical = TaskTodoTimelineVersion.objects.create(owner_user_id="a", effective_date="2026-11-18",
                                                            task_placements=positions, is_archived=True)
        archive = TaskPersonalArchive.objects.create(owner_user_id="a", records=[{"taskId": str(self.task.pk), "title": "冻结内容"}])
        pool = TaskPoolState.objects.create(owner_user_id="a", categories=[
            {"id": "remove", "contentTaskId": str(self.task.pk)},
            {"id": "keep", "contentTaskId": str(outside.pk), "parentId": "remove"}])
        output = StringIO()
        targets = [f"{self.root.pk}:{self.root.name}"]
        call_command("retire_custom_departments", department=targets, stdout=output)
        preview = json.loads(output.getvalue())
        self.assertEqual(preview["deleteTaskIds"], [self.task.pk])
        self.assertEqual(preview["clearAssigneeTaskIds"], [assigned.pk])
        from django.core.management.base import CommandError
        with self.assertRaises(CommandError):
            call_command("retire_custom_departments", department=targets, apply=True, expected_plan="bad", stdout=StringIO())
        self.assertFalse(TaskItem.objects.get(pk=self.task.pk).is_deleted)
        call_command("retire_custom_departments", department=targets, apply=True,
                     expected_plan=preview["planDigest"], stdout=StringIO())
        self.assertTrue(TaskItem.objects.get(pk=self.task.pk).is_deleted)
        self.assertTrue(TaskTreeNode.objects.get(pk=source_copy.pk).is_deleted)
        self.assertIsNone(TaskItem.objects.get(pk=assigned.pk).assignee_department_id)
        outside.refresh_from_db()
        outside_node.refresh_from_db()
        self.assertFalse(outside.is_deleted)
        self.assertFalse(outside_node.is_deleted)
        self.assertIsNone(outside_node.parent_node_id)
        dated.refresh_from_db()
        historical.refresh_from_db()
        pool.refresh_from_db()
        archive.refresh_from_db()
        self.assertNotIn(str(self.task.pk), dated.task_placements)
        self.assertEqual(dated.task_placements[str(outside.pk)]["parentTaskId"], "")
        self.assertEqual(historical.task_placements, positions)
        self.assertEqual(archive.records, [{"taskId": str(self.task.pk), "title": "冻结内容"}])
        self.assertEqual([row["id"] for row in pool.categories], ["keep"])
        self.assertNotIn(str(self.root.pk), {g["id"] for g in scope_state().rules})

    def test_disabled_source_does_not_shadow_an_enabled_ancestor(self):
        groups = scope_state().rules + [{"id": "disabled", "name": "停用组", "enabled": False,
            "managerUserId": "a", "memberIds": ["a"], "excludedIds": [],
            "sources": [{"departmentId": "101", "includeDescendants": True}]}]
        members = custom.resolve(groups, self.ds, self.people)
        self.assertEqual(members["disabled"], set())
        self.assertIn("a", members[str(self.root.pk)])

    @patch("task_management_api.management.commands.migrate_custom_departments.get_auth_organization_revision", return_value=9)
    @patch("task_management_api.management.commands.migrate_custom_departments.get_auth_organization_snapshot")
    def test_reset_previous_inheritance_preserves_manual_manager(self, org_snapshot, revision):
        org_snapshot.return_value = self.ds, self.people, 9
        state = scope_state()
        root_key = str(self.root.pk)
        baseline = [{**g, "managerUserId": "m" if g["id"] == root_key else "b"} for g in state.rules]
        current = [{**g, "managerUserId": "m"} for g in state.rules]
        TaskDepartmentUsageAudit.objects.filter(user_id=custom.KEY).update(after_rules=baseline)
        TaskDepartmentUsageAudit.objects.create(before_rules=baseline, after_rules=current,
            revision=2, org_revision=9, user_id="admin", actor_user_id="admin")
        state.rules, state.revision = current, 2
        state.save()
        custom.materialize(current, self.ds, self.people)

        output = StringIO()
        call_command("migrate_custom_departments", reset_inherited_managers=True, stdout=output)
        plan_result = json.loads(output.getvalue())
        self.assertEqual(plan_result["departments"], 1)
        self.assertEqual(scope_state().revision, 2)
        call_command("migrate_custom_departments", reset_inherited_managers=True, apply=True,
                     expected_plan=plan_result["digest"], stdout=StringIO())
        self.assertEqual(scope_state().revision, 3)
        self.assertEqual(TaskDepartment.objects.get(pk=self.root.pk).manager_user_id, "")
        self.assertEqual(self.root.members.get(user_id="m").role, "成员")
        self.assertEqual(TaskDepartment.objects.get(name="设计部").manager_user_id, "m")
