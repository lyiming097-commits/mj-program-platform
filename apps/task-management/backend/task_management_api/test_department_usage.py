import json
from copy import deepcopy
from unittest.mock import patch

from django.http import JsonResponse
from django.test import TestCase, RequestFactory

from . import department_usage as usage, task_views, task_permissions
from .department_directory import sync_auth_departments
from .models import (TaskDepartment, TaskDepartmentMember, TaskDepartmentUsageScope,
                     TaskDepartmentUsageAudit, TaskItem, TaskWorkspace, AppPermissionRule,
                     TaskCompanyTreePermission, TaskUserView, TaskUserViewPermission,
                     TaskTag, TaskTagPermission, TaskTreeNode, TaskCategory, TaskDepartmentTreePermission)
from .org_client import AuthOrgClientError
from .task_assignment import normalize_assignment


class DepartmentUsageTests(TestCase):
    def setUp(self):
        self.departments = [
            {"deptId": 1, "parentDeptId": None, "name": "中心", "managerUserId": "manager", "managerUserIds": ["manager"]},
            {"deptId": 2, "parentDeptId": 1, "name": "一组"},
            {"deptId": 3, "parentDeptId": 1, "name": "二组"},
            {"deptId": 4, "parentDeptId": 2, "name": "子组"},
            {"deptId": 5, "parentDeptId": None, "name": "外部"},
        ]
        self.employees = [self.person("manager", [1]), self.person("one", [2]), self.person("two", [3]),
                          self.person("deep", [4]), self.person("multi", [2, 3, 5]), self.person("out", [5])]
        sync_auth_departments(self.departments, org_revision=10, employees=self.employees)
        self.local = {row.auth_department_id: row for row in TaskDepartment.objects.all()}
        self.factory = RequestFactory()
        self.addCleanup(patch.stopall)
        patch.object(usage, "get_auth_organization_revision", return_value=10).start()
        patch.object(usage, "get_auth_organization_snapshot", return_value=(self.departments, self.employees, 10)).start()

    def person(self, user_id, ids):
        return {"userId": user_id, "name": user_id, "pinyin": user_id, "pinyinInitials": user_id[0],
                "status": "active", "accountStatus": "enabled",
                "departments": [{"deptId": value, "name": str(value)} for value in ids]}

    def rule(self, key, recursive=False):
        return {"departmentId": str(key), "includeDescendants": recursive}

    def state(self, rules):
        return TaskDepartmentUsageScope.objects.create(rules=rules)

    def request(self, payload=None, *, admin=True, user="admin"):
        request = self.factory.get("/api/task-management/settings/department-scope") if payload is None else self.factory.post(
            "/api/task-management/settings/department-scope", json.dumps(payload), content_type="application/json")
        request.auth_user_id = user
        request.auth_actor_user_id = "operator"
        request.auth_user_name = user
        request.auth_actor_name = "operator"
        request.auth_can_use_system_admin = admin
        request.auth_is_proxy = True
        request.task_org_snapshot = (self.departments, self.employees, 10)
        return request

    def save(self, rules, **kwargs):
        return usage.department_usage_settings(self.request({"items": rules, "revision": "0", "orgRevision": "10", **kwargs}))

    def test_initial_scope_keeps_existing_and_get_does_not_initialize(self):
        response = usage.department_usage_settings(self.request())
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertEqual(len(data["tree"]), 2)
        self.assertEqual(data["preview"]["effectiveCount"], 6)
        self.assertEqual(data["revision"], "0")
        self.assertFalse(TaskDepartmentUsageScope.objects.exists())

    def test_recursive_coverage_nearest_enabled_and_no_duplicate_people(self):
        state = self.state([self.rule(1, True), self.rule(2, True)])
        people = usage.eligible_employees(self.departments, self.employees, state)
        self.assertEqual(len(people), 5)
        self.assertEqual(usage.coverage(self.departments, state.rules), {"1": "1", "2": "2", "3": "1", "4": "2"})
        self.assertEqual(next(row for row in people if row["userId"] == "multi")["taskDepartments"][0]["deptId"], 2)
        result = usage.preview_scope(self.departments, self.employees, state.rules, None)
        self.assertEqual(result["effectiveCount"], 5)

    def test_nonrecursive_child_does_not_cut_recursive_ancestor_coverage(self):
        self.assertEqual(usage.coverage(self.departments, [self.rule(1, True), self.rule(2)])["4"], "1")
        self.assertEqual(usage.coverage(self.departments, [self.rule(2)]), {"2": "2"})

    def test_project_hierarchy_without_reparenting_canonical_department_or_acl(self):
        self.state([self.rule(1, True), self.rule(4)])
        old_members = list(TaskDepartmentMember.objects.values_list("department_id", "user_id", "role"))
        tree = task_views._department_tree(TaskDepartment.objects.prefetch_related("members"))
        self.assertEqual(len(tree), 1)
        self.assertEqual(tree[0]["children"][0]["id"], str(self.local[4].pk))
        self.assertEqual({row["userId"] for row in tree[0]["members"]}, {"manager", "one", "two", "multi"})
        self.local[4].refresh_from_db()
        self.assertEqual(self.local[4].parent_id, self.local[2].pk)
        self.assertEqual(old_members, list(TaskDepartmentMember.objects.values_list("department_id", "user_id", "role")))
        self.assertFalse(task_permissions.is_department_member("one", self.local[1].pk))
        # Their canonical child membership still determines ACL and ancestry.
        self.assertTrue(task_permissions.is_department_member("one", self.local[2].pk))

    def test_disabled_child_manager_does_not_become_ancestor_manager(self):
        TaskDepartmentMember.objects.filter(department=self.local[2], user_id="one").update(role="主管")
        self.state([self.rule(1, True)])
        tree = task_views._department_tree(TaskDepartment.objects.prefetch_related("members"))
        self.assertEqual(next(row for row in tree[0]["members"] if row["userId"] == "one")["role"], "成员")
        self.assertNotIn("one", tree[0]["managerUserIds"])

    def test_save_requires_impact_acknowledgement_and_preserves_tasks(self):
        task = TaskItem.objects.create(content="保留", origin_scope="department", origin_department=self.local[2],
            tree_scope="department", tree_department=self.local[2], origin_user_id="one", created_by_user_id="one")
        response = self.save([self.rule(1, True)])
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)["code"], "SCOPE_IMPACT_CONFIRM_REQUIRED")
        response = self.save([self.rule(1, True)], confirmImpact=True)
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertEqual(task.tree_department_id, self.local[2].pk)
        audit = TaskDepartmentUsageAudit.objects.get()
        self.assertEqual((audit.user_id, audit.actor_user_id, audit.before_rules), ("admin", "operator", None))

    def test_preview_no_config_or_audit_writes(self):
        response = usage.department_usage_preview(self.request({"items": [], "revision": "0", "orgRevision": "10"}))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(TaskDepartmentUsageScope.objects.exists())
        self.assertFalse(TaskDepartmentUsageAudit.objects.exists())

    def test_revision_conflict_and_org_conflict_preserve_config(self):
        self.state([self.rule(1)])
        for extra, code in [({}, "REVISION_CONFLICT"), ({"orgRevision": "9"}, "ORG_REVISION_CONFLICT")]:
            response = self.save([], confirmImpact=True, **extra)
            self.assertEqual(response.status_code, 409, response.content)
            self.assertEqual(json.loads(response.content)["code"], code)
        self.assertEqual(TaskDepartmentUsageScope.objects.get().rules, [self.rule(1)])

    def test_org_changes_while_waiting_for_lock_are_rejected(self):
        with patch.object(usage, "get_auth_organization_revision", return_value=11):
            response = self.save([], confirmImpact=True)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertFalse(TaskDepartmentUsageScope.objects.exists())

    def test_bad_rules_rejected(self):
        for rules in (None, {}, [self.rule(999)], [self.rule(1), self.rule(1)],
                      [{"departmentId": True, "includeDescendants": False}], [{"departmentId": "1", "includeDescendants": "false"}]):
            with self.subTest(rules=rules):
                self.assertEqual(self.save(rules).status_code, 400)

    def test_all_off_admin_recovery_and_proxy_effective_identity(self):
        self.state([])
        request = self.request(admin=True)
        self.assertTrue(usage.can_use_tasks(request))
        self.assertEqual(usage.department_usage_settings(request).status_code, 200)
        request = self.request(admin=False, user="one")
        self.assertFalse(usage.can_use_tasks(request), "actor cannot confer admin access")
        AppPermissionRule.objects.create(permission="admin", scope_type="employee", target_id="one")
        self.assertTrue(usage.can_use_tasks(request), "effective user's own admin role survives proxy")

    def test_non_admin_cannot_read_or_save_settings(self):
        request = self.request(admin=False, user="one")
        self.assertEqual(usage.department_usage_settings(request).status_code, 403)

    def test_all_business_endpoints_are_gated_and_org_outage_fails_closed(self):
        self.state([self.rule(1, True)])
        middleware = usage.TaskUsageScopeMiddleware(lambda request: JsonResponse({"ok": True}))
        request = self.request(admin=False, user="out")
        for path in ("/api/task-management/workspace", "/api/task-management/tasks/1", "/api/task-management/text-mindmaps", "/api/task-management/directory/employees"):
            request.path = path
            self.assertEqual(middleware(request).status_code, 403)
        with patch.object(usage, "get_auth_organization_snapshot", side_effect=AuthOrgClientError("离线")):
            self.assertEqual(middleware(request).status_code, 503)

    def test_covered_users_allowed_through_any_membership(self):
        self.state([self.rule(1, True)])
        self.assertTrue(usage.can_use_tasks(self.request(admin=False, user="multi")))

    def test_new_department_assignment_rejects_disabled_department(self):
        self.state([self.rule(1, True)])
        options = dict(namespace=("company", None, "", None), people=[], employees=self.employees,
                       departments=self.departments, request=self.request())
        with self.assertRaises(task_permissions.TaskDomainError):
            normalize_assignment(department_id=self.local[2].pk, **options)
        _, department = normalize_assignment(department_id=self.local[1].pk, **options)
        self.assertEqual(department.pk, self.local[1].pk)

    def test_scope_filter_never_overwrites_authoritative_memberships(self):
        self.state([self.rule(1, True)])
        request = self.request()
        raw_before = deepcopy(self.employees)
        _departments, scoped, _revision = task_views._org_snapshot(request, required=True)
        self.assertNotIn("out", {row["userId"] for row in scoped})
        self.assertIn("out", {row["userId"] for row in task_views._org_snapshot(request, required=True, scope_employees=False)[1]})
        self.assertEqual(self.employees, raw_before)
        self.assertTrue(TaskDepartmentMember.objects.filter(user_id="out").exists())

    def test_saved_explicit_scope_does_not_enable_new_uncovered_departments(self):
        state = self.state([self.rule(1)])
        self.assertNotIn("4", usage.coverage(self.departments, state.rules))
        self.assertEqual(set(usage.business_departments().values_list("auth_department_id", flat=True)), {1})

    def test_deleted_auth_department_rules_do_not_block_future_edits(self):
        self.state([self.rule(999, True), self.rule(1)])
        response = usage.department_usage_settings(self.request())
        data = json.loads(response.content)
        self.assertEqual(data["items"], [self.rule(1)])
        self.assertEqual(data["unavailableDepartmentCount"], 1)

    def test_globally_disabled_ancestor_in_historical_path_does_not_grant_access(self):
        self.state([self.rule(999, True)])
        self.employees[0]["departments"][0]["departmentPath"] = [{"deptId": 999}]
        self.assertFalse(usage.can_use_tasks(self.request(admin=False, user="manager")))

    def test_scope_does_not_grant_ancestor_management_permission(self):
        before = task_permissions.department_tree_permission_level(self.request(admin=False, user="one"), self.local[1].pk)
        self.state([self.rule(1, True)])
        after = task_permissions.department_tree_permission_level(self.request(admin=False, user="one"), self.local[1].pk)
        self.assertEqual(before, after)
        self.assertNotEqual(after, "manage")

    def test_mutation_rechecks_usage_after_configuration_changes(self):
        state = self.state([self.rule(1, True)])
        request = self.request(admin=False, user="one")
        self.assertTrue(usage.can_use_tasks(request))
        state.rules = []
        state.save(update_fields=["rules"])
        with self.assertRaises(task_permissions.TaskDomainError) as error:
            task_views._refresh_org_snapshot(request, 10, required=True)
        self.assertEqual(error.exception.code, "TASK_USAGE_SCOPE_DENIED")

    def test_workspace_uses_grouped_directory_but_actual_permission_directory(self):
        self.state([self.rule(1, True), self.rule(4)])
        request = self.request()
        request.GET = request.GET.copy()
        request.GET["view"] = "department"
        response = task_views.workspace(request)
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertEqual([row["id"] for row in data["departments"]], [str(self.local[1].pk)])
        self.assertEqual([row["id"] for row in data["departments"][0]["children"]], [str(self.local[4].pk)])
        self.assertEqual(len(data["permissionDepartments"][0]["children"]), 2)
        self.assertEqual({row["id"] for row in data["departmentRoots"]}, {str(self.local[1].pk), str(self.local[4].pk)})

    def test_merged_department_keeps_existing_child_tasks_and_empty_labels_in_original_namespace(self):
        self.state([self.rule(1, True), self.rule(5)])
        task = TaskItem.objects.create(content="结构任务", tree_scope="department", tree_department=self.local[2],
            origin_scope="department", origin_department=self.local[2], created_by_user_id="one")
        node = TaskTreeNode.objects.create(task=task, tree_scope="department", tree_department=self.local[2])
        label = TaskCategory.objects.create(name="原空标签", tree_scope="department", tree_department=self.local[4])
        for selected in (None, self.local[1].pk, self.local[2].pk):
            data = task_views._workspace_payload(self.request(), view="department", department_id=selected)
            self.assertIn(str(node.pk), {row["id"] for row in data["nodes"]})
            self.assertIn(str(label.pk), {row["id"] for row in data["categoryItems"]})
            self.assertNotIn(str(self.local[2].pk), {row["id"] for row in data["departmentRoots"]})
            self.assertEqual(data["departmentDisplayIds"][str(self.local[2].pk)], str(self.local[1].pk))
        node.refresh_from_db()
        self.assertEqual(node.tree_department_id, self.local[2].pk)
        self.assertEqual(TaskTreeNode.objects.count(), 1)

    def test_merged_display_does_not_grant_parent_or_sibling_contents(self):
        self.state([self.rule(1, True)])
        TaskDepartmentTreePermission.objects.create(department=self.local[1], scope_type="excludedDept",
            target_id=str(self.local[2].pk), permission_level="view")
        nodes = {}
        for key in (1, 2, 3):
            task = TaskItem.objects.create(content=f"内容{key}", origin_scope="department", origin_department=self.local[key],
                tree_scope="department", tree_department=self.local[key], created_by_user_id="admin")
            nodes[key] = TaskTreeNode.objects.create(task=task, tree_scope="department", tree_department=self.local[key])
        data = task_views._workspace_payload(self.request(admin=False, user="one"), view="department", department_id=self.local[1].pk)
        self.assertEqual({row["id"] for row in data["nodes"]}, {str(nodes[2].pk)})
        root = next(row for row in data["departmentRoots"] if row["id"] == str(self.local[1].pk))
        self.assertFalse(root["canCreateTask"])
        self.assertFalse(root["canManagePermissions"])

    def test_multi_department_people_never_group_under_uncovered_first_membership(self):
        self.state([self.rule(1, True)])
        self.employees.append(self.person("outside-first", [5, 2]))
        scoped = usage.eligible_employees(self.departments, self.employees, usage.scope_state())
        people = task_views._personal_work_people(self.request(), self.departments, scoped)
        self.assertEqual(next(row for row in people if row["userId"] == "outside-first")["departmentName"], "中心")

    def test_absorbed_tree_can_keep_editing_but_outside_tree_stays_disabled(self):
        self.state([self.rule(1, True)])
        self.assertEqual(set(usage.placement_departments().values_list("auth_department_id", flat=True)), {1, 2, 3, 4})
        self.assertEqual(set(usage.business_departments().values_list("auth_department_id", flat=True)), {1})
        task_views._require_selectable_department_namespace(("department", self.local[2].pk, "", None))
        with self.assertRaises(task_permissions.TaskDomainError):
            task_views._require_selectable_department_namespace(("department", self.local[5].pk, "", None))

    def test_new_subtask_in_absorbed_tree_keeps_its_parent_and_original_namespace(self):
        self.state([self.rule(1, True)])
        workspace = task_views.get_or_create_workspace(self.request())
        task = TaskItem.objects.create(content="原任务", tree_scope="department", tree_department=self.local[2],
            origin_scope="department", origin_department=self.local[2], created_by_user_id="one")
        node = TaskTreeNode.objects.create(task=task, tree_scope="department", tree_department=self.local[2])
        response = task_views.tasks_collection(self.request({
            "content": "新增下级", "originScope": "department", "originDepartmentId": str(self.local[2].pk),
            "treeScope": "department", "treeDepartmentId": str(self.local[2].pk), "parentNodeId": str(node.pk),
            "recipients": [{"type": "employee", "id": "one"}],
            "orgRevision": "10", "revision": str(workspace.revision),
        }))
        self.assertEqual(response.status_code, 201, response.content)
        child = TaskTreeNode.objects.exclude(pk=node.pk).get()
        self.assertEqual(child.parent_node_id, node.pk)
        self.assertEqual(child.tree_department_id, self.local[2].pk)

    def test_employee_search_does_not_restore_excluded_candidates(self):
        from . import views
        self.state([self.rule(1, True)])
        with patch.object(views, "search_auth_employees", return_value=(self.employees, 10)), patch.object(
            views, "get_auth_organization_snapshot", return_value=(self.departments, self.employees, 10)
        ):
            response = views.employee_directory(self.request(admin=False, user="one"))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn("out", {row["userId"] for row in json.loads(response.content)["items"]})

    def test_supervisor_people_grouping_does_not_expand_actual_supervision(self):
        self.state([self.rule(1, True)])
        self.departments[1]["managerUserIds"] = ["one"]
        employees = usage.eligible_employees(self.departments, self.employees, usage.scope_state())
        result = task_views._personal_work_people(self.request(admin=False, user="one"), self.departments, employees)
        self.assertEqual({row["userId"] for row in result}, {"one", "multi"})
        self.assertEqual({row["departmentName"] for row in result}, {"中心"})

    def acl_request(self, permissions):
        workspace, _ = TaskWorkspace.objects.get_or_create(defaults={"owner_user_id": "admin"})
        request = self.request({"permissions": permissions, "revision": str(workspace.revision), "orgRevision": "10"})
        request.method = "PATCH"
        return request

    def test_company_acl_keeps_out_of_scope_grantee_without_granting_usage(self):
        self.state([self.rule(2)])
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="out", permission_level="view")
        response = task_views.company_tree_permissions(self.request())
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("out", {row["userId"] for row in json.loads(response.content)["employees"]})
        response = task_views.company_tree_permissions(self.acl_request([
            {"scopeType": "employee", "targetId": "out", "permissionLevel": "view"},
        ]))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TaskCompanyTreePermission.objects.get().target_id, "out")
        self.assertFalse(usage.can_use_tasks(self.request(admin=False, user="out")))

    def test_department_acl_does_not_inherit_ancestor_supervisor_outside_usage_scope(self):
        self.state([self.rule(2)])
        department_id = self.local[2].pk
        response = task_views.department_tree_permissions(self.request(), department_id)
        self.assertEqual(response.status_code, 200, response.content)
        data = json.loads(response.content)
        self.assertNotIn("manager", {row["targetId"] for row in data["permissions"] if row.get("fixed")})
        response = task_views.department_tree_permissions(self.acl_request(data["permissions"]), department_id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(usage.can_use_tasks(self.request(admin=False, user="manager")))

    def test_custom_view_acl_preserves_out_of_scope_person(self):
        self.state([self.rule(2)])
        view = TaskUserView.objects.create(owner_user_id="admin", name="自定义图")
        TaskUserViewPermission.objects.create(view=view, scope_type="employee", target_id="out", permission_level="view")
        response = task_views.user_view_item(self.acl_request([
            {"scopeType": "employee", "targetId": "out", "permissionLevel": "view"},
        ]), view.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TaskUserViewPermission.objects.get(view=view).target_id, "out")
        self.assertFalse(usage.can_use_tasks(self.request(admin=False, user="out")))

    def test_tag_acl_preserves_out_of_scope_person(self):
        self.state([self.rule(2)])
        tag = TaskTag.objects.create(name="原标签", owner_user_id="admin")
        TaskTagPermission.objects.create(tag=tag, scope_type="employee", target_id="out")
        request = self.acl_request([{"scopeType": "employee", "targetId": "out"}])
        request.method = "POST"
        response = task_views.tag_permissions(request, tag.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TaskTagPermission.objects.get(tag=tag).target_id, "out")
        self.assertFalse(usage.can_use_tasks(self.request(admin=False, user="out")))
