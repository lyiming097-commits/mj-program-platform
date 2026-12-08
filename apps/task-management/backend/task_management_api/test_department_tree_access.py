from unittest.mock import patch

from django.test import TestCase

from . import task_permissions as permissions, task_views, tests as helpers
from .models import TaskDepartmentMember, TaskDepartmentTreePermission, TaskDepartmentTreePreference, TaskItem, TaskTreeNode


class DepartmentTreeAccessTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.department = self.fixture.department
        self.other = self.fixture.make_auth_department("销售部", manager_user_id="other-1")
        task_views._org_snapshot(self.request(), required=True)

    def request(self, user="manager-1", method="get", payload=None, path="/api/task-management/workspace?view=department", **kwargs):
        return self.fixture.request(method, path, payload, user_id=user, **kwargs)

    def grant(self, level="manage", scope="employee", target="other-1"):
        return TaskDepartmentTreePermission.objects.create(
            department=self.department, permission_level=level, scope_type=scope, target_id=target,
        )

    def workspace(self, user="manager-1"):
        response = task_views.workspace(self.request(user))
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def acl(self, user="manager-1", method="get", payload=None, *, complete=False, **kwargs):
        if method == "patch" and not complete:
            payload = {**payload, "permissions": [
                *permissions.department_tree_default_rules(self.request(), self.department.pk),
                *payload.get("permissions", []),
            ]}
        return task_views.department_tree_permissions(self.request(user, method, payload, **kwargs), self.department.pk)

    def test_default_membership_supervisors_and_effective_admin(self):
        self.assertEqual(permissions.department_tree_permission_levels(self.request()), {self.department.pk: "manage"})
        self.assertEqual(permissions.department_tree_permission_levels(self.request("member-1")), {self.department.pk: "manage"})
        self.assertEqual(permissions.department_tree_permission_levels(self.request("admin-1")), {self.department.pk: "manage", self.other.pk: "manage"})
        # Proxy identity must use the effective user's capability, not actor privileges.
        self.assertEqual(permissions.department_tree_permission_levels(self.request("member-1", proxy=True)), {self.department.pk: "manage"})
        self.assertEqual(len(permissions.department_tree_permission_levels(self.request("member-1", proxy=True, system_admin=True))), 2)

    def test_employee_grant_and_department_grant_take_maximum(self):
        self.grant("view")
        self.grant("manage", "department", str(self.other.pk))
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "manage")
        TaskDepartmentMember.objects.filter(department=self.other, user_id="other-1").delete()
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "view")
        TaskDepartmentTreePermission.objects.filter(department=self.department).delete()
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "")

    def test_inactive_department_never_gains_access_from_stale_grants(self):
        self.grant()
        self.department.is_selectable = False
        self.department.is_active = False
        self.department.save(update_fields=["is_selectable", "is_active"])
        for user in ("admin-1", "manager-1", "member-1", "other-1"):
            self.assertFalse(permissions.department_tree_permission_level(self.request(user), self.department.pk))

    def test_workspace_contains_authorized_empty_roots_only(self):
        self.assertEqual([row["id"] for row in self.workspace("member-1")["departmentRoots"]], [str(self.department.pk)])
        self.grant("view")
        roots = {row["id"]: row for row in self.workspace("other-1")["departmentRoots"]}
        self.assertEqual(set(roots), {str(self.department.pk), str(self.other.pk)})
        self.assertFalse(roots[str(self.department.pk)]["canManagePermissions"])
        self.assertTrue(roots[str(self.other.pk)]["canManagePermissions"])
        self.assertEqual(self.acl("member-1").status_code, 200)
        self.assertEqual(self.acl("other-1").status_code, 403)

    def test_default_visibility_uses_membership_not_admin_or_extra_grants(self):
        for user in ("manager-1", "member-1"):
            self.assertFalse(self.workspace(user)["departmentRoots"][0]["hidden"])
        self.grant("manage")
        roots = {row["id"]: row for row in self.workspace("other-1")["departmentRoots"]}
        self.assertTrue(roots[str(self.department.pk)]["hidden"])
        self.assertTrue(roots[str(self.department.pk)]["canManagePermissions"])
        self.assertFalse(roots[str(self.other.pk)]["hidden"])
        self.assertTrue(all(row["hidden"] for row in self.workspace("admin-1")["departmentRoots"]))
        # The effective proxy user keeps only their own department visible,
        # even when Auth grants that user system-admin access to every root.
        response = task_views.workspace(self.request("member-1", proxy=True, system_admin=True))
        roots = {row["id"]: row for row in self.fixture.payload(response)["departmentRoots"]}
        self.assertFalse(roots[str(self.department.pk)]["hidden"])
        self.assertTrue(roots[str(self.other.pk)]["hidden"])

    def test_manager_saves_authoritative_acl_and_delegate_can_manage(self):
        payload = {"permissions": [{"scopeType": "employee", "targetId": "other-1", "targetName": "伪造姓名", "permissionLevel": "manage"}]}
        response = self.acl(method="patch", payload=payload)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TaskDepartmentTreePermission.objects.get().target_name, "其他成员")
        self.assertEqual(self.acl("other-1").status_code, 200)
        response = self.acl("other-1", "patch", {"permissions": []})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.acl("other-1").status_code, 403)
        self.assertEqual(self.acl().status_code, 200)

    def test_stale_revision_invalid_directory_and_org_change_preserve_rules(self):
        self.grant()
        for payload, status in (({"permissions": [], "revision": "0"}, 409), ({"permissions": [], "orgRevision": "0"}, 409), ({"permissions": [{"scopeType": "employee", "targetId": "inactive-1", "permissionLevel": "manage"}]}, 400)):
            response = self.acl(method="patch", payload=payload)
            self.assertEqual(response.status_code, status, response.content)
            self.assertEqual(TaskDepartmentTreePermission.objects.count(), 1)
        with patch.object(task_views, "_refresh_org_snapshot", side_effect=permissions.TaskDomainError("组织变化", code="ORG_REVISION_CONFLICT", status=409)):
            response = self.acl(method="patch", payload={"permissions": []})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(TaskDepartmentTreePermission.objects.count(), 1)

    def test_structure_management_does_not_grant_task_content_or_other_positions(self):
        self.grant()
        label = TaskItem.objects.create(content="部门标签", is_task=False, workflow_stage="", start_date=None, origin_user_id="manager-1")
        parent = TaskTreeNode.objects.create(task=label, display_type="label", tree_scope="department", tree_department=self.department)
        task = self.fixture.make_task("不公开的共享任务", origin_scope="person", origin_user_id="admin-1", recipient_id="member-1")
        from .models import TaskUserView, TaskUserViewPermission
        source = TaskUserView.objects.create(owner_user_id="admin-1", name="任务来源图")
        TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="admin-1", tree_view=source)
        node = TaskTreeNode.objects.create(task=task, parent_node=parent, tree_scope="department", tree_department=self.department)
        reader = self.request("other-1")
        self.assertTrue(permissions.can_move_task_node(reader, parent, self.fixture.workspace))
        self.assertFalse(permissions.can_view_task(reader, task, self.fixture.workspace))
        self.assertFalse(permissions.can_view_task_node(reader, node, self.fixture.workspace))
        self.assertFalse(permissions.can_edit_task(reader, task, self.fixture.workspace))
        # View the shared content through its source; target-tree management
        # alone must not grant content editing.
        TaskUserViewPermission.objects.create(view=source, scope_type="employee", target_id="other-1", permission_level="view")
        reader = self.request("other-1")
        self.assertTrue(permissions.can_view_task_node(reader, node, self.fixture.workspace))
        self.assertTrue(permissions.can_move_task_node(reader, node, self.fixture.workspace))
        self.assertFalse(permissions.can_edit_task(reader, task, self.fixture.workspace))
        self.assertTrue(permissions.can_move_task_node(self.request("member-1"), parent, self.fixture.workspace))
        node.tree_department = self.other
        node.parent_node = None
        node.save()
        self.assertFalse(permissions.can_view_task_node(self.request("member-1"), node, self.fixture.workspace))

    def test_department_source_acl_controls_content_and_follows_live_manager_grants(self):
        task = self.fixture.make_task("部门来源", origin_scope="department", origin_department=self.department,
            origin_user_id="member-1")
        original = TaskTreeNode.objects.create(task=task, tree_scope="department", tree_department=self.department)
        self.assertTrue(permissions.can_edit_task(self.request("manager-1"), task))
        self.assertTrue(permissions.can_edit_task(self.request("member-1"), task), "members now manage their own department by default")
        rule = self.grant("manage")
        self.assertFalse(permissions.can_delete_task(self.request("other-1"), task))
        self.assertTrue(permissions.can_delete_task(self.request("member-1"), task))
        original.tree_department = self.other
        original.save()
        task.refresh_from_db()
        self.assertEqual(task.source_department_id, self.department.pk)
        rule.delete()
        self.assertFalse(permissions.can_edit_task(self.request("other-1"), task))
        self.assertTrue(permissions.can_edit_task(self.request("manager-1"), task))

    def test_personal_preferences_persist_without_affecting_authority_or_others(self):
        self.grant()
        items = [{"id": str(self.other.pk), "hidden": True}, {"id": str(self.department.pk), "hidden": False}]
        response = task_views.department_tree_preferences(self.request("other-1", "patch", {"items": items}))
        self.assertEqual(response.status_code, 200, response.content)
        own = {row["id"]: row for row in self.workspace("other-1")["departmentRoots"]}
        self.assertTrue(own[str(self.other.pk)]["hidden"])
        self.assertEqual(own[str(self.other.pk)]["sortOrder"], 0)
        self.assertEqual(own[str(self.department.pk)]["sortOrder"], 1)
        self.assertTrue(own[str(self.other.pk)]["canDrop"])
        self.assertTrue(all(row["hidden"] for row in self.workspace("admin-1")["departmentRoots"]))
        self.assertFalse(own[str(self.department.pk)]["hidden"], "explicitly showing another department overrides the default")
        repeated = {row["id"]: row for row in self.workspace("other-1")["departmentRoots"]}
        self.assertTrue(repeated[str(self.other.pk)]["hidden"])
        self.assertFalse(repeated[str(self.department.pk)]["hidden"])
        # A mixed authorized/unauthorized write must be atomic and cannot grant access.
        response = task_views.department_tree_preferences(self.request("member-1", "patch", {"items": list(reversed(items))}))
        self.assertEqual(response.status_code, 403)
        self.assertFalse(TaskDepartmentTreePreference.objects.filter(user_id="member-1").exists())
        self.assertFalse(permissions.department_tree_permission_level(self.request("member-1"), self.other.pk))

    def test_delegate_can_create_and_rename_labels_but_viewer_cannot(self):
        self.grant()
        payload = {"content": "授权创建", "displayType": "label", "originScope": "person", "treeScope": "department", "treeDepartmentId": str(self.department.pk)}
        response = task_views.tasks_collection(self.request("other-1", "post", payload, path="/api/task-management/tasks"))
        self.assertEqual(response.status_code, 201, response.content)
        created = self.fixture.payload(response)
        task_id = int(created["item"]["id"])
        self.assertEqual(TaskTreeNode.objects.get(pk=int(created["node"]["id"])).tree_department_id, self.department.pk)
        response = task_views.task_item(self.request("other-1", "patch", {"content": "授权改名"}, path=f"/api/task-management/tasks/{task_id}"), task_id)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TaskItem.objects.get(pk=task_id).content, "授权改名")
        TaskDepartmentTreePermission.objects.filter(department=self.department).update(permission_level="view")
        response = task_views.tasks_collection(self.request("other-1", "post", payload, path="/api/task-management/tasks"))
        self.assertEqual(response.status_code, 403, response.content)
        response = task_views.task_item(self.request("other-1", "patch", {"content": "拒绝改名"}, path=f"/api/task-management/tasks/{task_id}"), task_id)
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(TaskItem.objects.get(pk=task_id).content, "授权改名")

    def test_excluded_member_loses_root_access_and_can_be_restored(self):
        payload = {"permissions": [{"scopeType": "excludedEmployee", "targetId": "member-1", "targetName": "伪造", "permissionLevel": "view"}]}
        response = self.acl(method="patch", payload=payload)
        self.assertEqual(response.status_code, 200, response.content)
        exclusion = TaskDepartmentTreePermission.objects.get()
        self.assertEqual(exclusion.target_name, "部门成员")
        self.assertEqual(exclusion.scope_type, "excludedEmployee")
        self.assertFalse(permissions.department_tree_permission_level(self.request("member-1"), self.department.pk))
        self.assertEqual(self.workspace("member-1")["departmentRoots"], [])
        self.assertEqual(self.acl("member-1").status_code, 403)
        returned = self.fixture.payload(self.acl())["permissions"]
        self.assertTrue(any(row["scopeType"] == "excludedEmployee" for row in returned))
        response = self.acl(method="patch", payload={"permissions": []})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(permissions.department_tree_permission_level(self.request("member-1"), self.department.pk), "manage")

    def test_exclusion_blocks_all_department_sources_but_direct_grant_wins(self):
        self.grant("manage", "department", str(self.other.pk))
        exclusion = self.grant("view", "excludedEmployee", "other-1")
        self.assertFalse(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk))
        # Exclusion is scoped to this root, not to other departments.
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.other.pk), "manage")
        direct = self.grant("view", "employee", "other-1")
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "view")
        direct.permission_level = "manage"
        direct.save()
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "manage")
        direct.delete()
        exclusion.delete()
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "manage")

    def test_admins_keep_management_and_invalid_exclusions_are_atomic(self):
        self.grant("view", "excludedEmployee", "admin-1")
        self.grant("view", "excludedEmployee", "manager-1")
        for user in ("admin-1", "manager-1"):
            self.assertEqual(permissions.department_tree_permission_level(self.request(user), self.department.pk), "manage")
        self.grant("view", "excludedEmployee", "member-1")
        self.assertEqual(permissions.department_tree_permission_level(self.request("member-1", proxy=True, system_admin=True), self.department.pk), "manage")
        self.assertFalse(permissions.department_tree_permission_level(self.request("member-1", proxy=True), self.department.pk))
        before = list(TaskDepartmentTreePermission.objects.order_by("pk").values())
        for target in ("inactive-1", "unknown-user"):
            response = self.acl(method="patch", payload={"permissions": [{"scopeType": "excludedEmployee", "targetId": target, "permissionLevel": "view"}]})
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(list(TaskDepartmentTreePermission.objects.order_by("pk").values()), before)

    def test_peer_departments_require_explicit_grants_and_revoke_independently(self):
        child = self.fixture.make_auth_department("子部门", parent=self.department, member_ids=["other-1"])
        grandchild = self.fixture.make_auth_department("孙部门", parent=child, member_ids=["member-1"])
        response = self.fixture.payload(self.acl())
        rules = response["permissions"]
        self.assertEqual(rules[0]["targetId"], "manager-1")
        self.assertTrue(rules[0]["fixed"])
        self.assertEqual([row["targetId"] for row in rules if row["scopeType"] == "department"], [])
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "")
        rules.append({"scopeType": "department", "targetId": str(grandchild.pk), "permissionLevel": "view"})
        response = self.acl(method="patch", payload={"permissions": rules}, complete=True)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "")
        self.assertEqual(permissions.department_tree_permission_level(self.request("member-1"), self.department.pk), "manage")
        self.assertFalse(TaskDepartmentTreePermission.objects.filter(scope_type="excludedDept").exists())
        reopened = self.fixture.payload(self.acl())["permissions"]
        self.assertFalse(any(row["scopeType"] == "department" and row["targetId"] == str(child.pk) for row in reopened))
        # Direct membership in another selected department still grants access.
        TaskDepartmentMember.objects.create(department=grandchild, user_id="other-1", user_name="其他成员")
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "view")
        reopened.append({"scopeType": "department", "targetId": str(child.pk), "permissionLevel": "view"})
        self.assertEqual(self.acl(method="patch", payload={"permissions": reopened}, complete=True).status_code, 200)
        self.assertFalse(TaskDepartmentTreePermission.objects.filter(scope_type="excludedDept").exists())

    def test_supervisor_cannot_be_removed_even_by_admin(self):
        self.grant()
        before = list(TaskDepartmentTreePermission.objects.values())
        response = self.acl("admin-1", "patch", {"permissions": []}, complete=True)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.fixture.payload(response)["code"], "DEPARTMENT_SUPERVISOR_REQUIRED")
        self.assertEqual(list(TaskDepartmentTreePermission.objects.values()), before)

    def test_member_manage_and_view_can_be_revoked_separately(self):
        current = self.fixture.payload(self.acl())["permissions"]
        self.assertEqual({row["permissionLevel"] for row in current if row["targetId"] == "member-1"}, {"manage", "view"})
        current = [row for row in current if not (row["targetId"] == "member-1" and row["permissionLevel"] == "manage")]
        self.assertEqual(self.acl(method="patch", payload={"permissions": current}, complete=True).status_code, 200)
        self.assertEqual(permissions.department_tree_permission_level(self.request("member-1"), self.department.pk), "view")
        self.assertEqual(self.acl("member-1").status_code, 403)
        self.workspace("admin-1")
        current = self.fixture.payload(self.acl())["permissions"]
        self.assertEqual(self.acl(method="patch", payload={"permissions": current}, complete=True).status_code, 200)
        self.assertEqual(permissions.department_tree_permission_level(self.request("member-1"), self.department.pk), "view")
        current = [row for row in current if row["targetId"] != "member-1"]
        self.assertEqual(self.acl(method="patch", payload={"permissions": current}, complete=True).status_code, 200)
        self.assertEqual(permissions.department_tree_permission_level(self.request("member-1"), self.department.pk), "")
        self.assertEqual(TaskDepartmentTreePermission.objects.filter(scope_type="excludedMember", target_id="member-1").count(), 2)

    def test_explicit_member_grant_keeps_priority_and_survives_roundtrip(self):
        self.grant("manage", "employee", "member-1")
        self.grant("view", "excludedEmployee", "member-1")
        current = self.fixture.payload(self.acl())["permissions"]
        rule = next(row for row in current if row["scopeType"] == "employee" and row["targetId"] == "member-1")
        self.assertEqual(rule["sourceKind"], "direct")
        self.assertEqual(self.acl(method="patch", payload={"permissions": current}, complete=True).status_code, 200)
        self.assertEqual(permissions.department_tree_permission_level(self.request("member-1"), self.department.pk), "manage")
        self.assertTrue(TaskDepartmentTreePermission.objects.filter(scope_type="employee", target_id="member-1").exists())

    def test_supervisor_cannot_be_excluded_and_legacy_opt_outs_do_not_override_role(self):
        self.grant("manage", "excludedManager", "manager-1")
        self.grant("view", "excludedEmployee", "manager-1")
        self.assertEqual(permissions.department_tree_permission_level(self.request(), self.department.pk), "manage")
        current = self.fixture.payload(self.acl())["permissions"]
        self.assertEqual(self.acl(method="patch", payload={"permissions": current}, complete=True).status_code, 400)
        current = [row for row in current if row["scopeType"] != "excludedEmployee"]
        self.assertEqual(self.acl(method="patch", payload={"permissions": current}, complete=True).status_code, 200)
        self.assertTrue(self.fixture.payload(self.acl())["permissions"][0]["fixed"])

    def test_stale_parent_links_never_inherit_supervisor_or_member_authority(self):
        child = self.fixture.make_auth_department("子部门", parent=self.department, manager_user_id="other-1")
        grandchild = self.fixture.make_auth_department("孙部门", parent=child)
        self.workspace("admin-1")
        for target in (child, grandchild):
            self.assertEqual(permissions.department_tree_permission_level(self.request(), target.pk), "")
            self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), target.pk), "manage" if target == child else "")
            rules = permissions.department_tree_effective_rules(self.request(), target.pk)
            fixed = [row for row in rules if row.get("fixed")]
            self.assertFalse(any(row["targetId"] == "manager-1" for row in fixed))
            self.assertTrue(all(source["kind"] == "supervisor" for row in fixed for source in row["sources"]))
        self.assertEqual(permissions.department_tree_permission_level(self.request(), self.other.pk), "")
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "")
        before = list(TaskDepartmentTreePermission.objects.values())
        rules = permissions.department_tree_effective_rules(self.request(), grandchild.pk)
        rules = [row for row in rules if row["targetId"] != "manager-1"]
        response = task_views.department_tree_permissions(self.request(method="patch", payload={"permissions": rules}), grandchild.pk)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(list(TaskDepartmentTreePermission.objects.values()), before)

    def test_saved_defaults_follow_organization_without_restoring_opt_outs(self):
        child = self.fixture.make_auth_department("临时子部门", parent=self.department, member_ids=["other-1"])
        rules = self.fixture.payload(self.acl())["permissions"]
        rules = [row for row in rules if row["targetId"] != str(child.pk)]
        self.assertEqual(self.acl(method="patch", payload={"permissions": rules}, complete=True).status_code, 200)
        child.parent = self.other
        child.save()
        rules = self.fixture.payload(self.acl())["permissions"]
        self.assertEqual(self.acl(method="patch", payload={"permissions": rules}, complete=True).status_code, 200)
        child.parent = self.department
        child.save()
        self.assertEqual(permissions.department_tree_permission_level(self.request("other-1"), self.department.pk), "")
        # Former supervisors must not keep a grant materialized from a default.
        self.department.manager_user_id = "member-1"
        self.department.save()
        self.workspace("admin-1")
        self.assertEqual(permissions.department_tree_permission_level(self.request(), self.department.pk), "manage")
        self.assertFalse(any(row.get("fixed") and row["targetId"] == "manager-1" for row in self.fixture.payload(self.acl())["permissions"]))
        self.assertEqual(permissions.department_tree_permission_level(self.request("member-1"), self.department.pk), "manage")

    def test_department_exclusions_do_not_enable_exclusions_on_regular_views(self):
        with self.assertRaises(permissions.TaskDomainError):
            task_views._normalize_user_view_permissions([
                {"scopeType": "excludedEmployee", "targetId": "member-1", "permissionLevel": "view"},
            ], employees=[])
