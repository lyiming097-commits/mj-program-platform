from django.test import TestCase

from . import task_permissions as permissions, task_views, tests as helpers
from .models import TaskUserView, TaskUserViewPermission, TaskCompanyTreePermission, TaskDepartmentTreePermission, TaskDepartmentMember, TaskItem, TaskTreeNode


class ViewPermissionDepartmentTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.parent = self.fixture.department
        self.child = self.fixture.make_auth_department("子部门", parent=self.parent)
        self.grandchild = self.fixture.make_auth_department("孙部门", parent=self.child, member_ids=["other-1"])
        self.view = TaskUserView.objects.create(owner_user_id="admin-1", name="共享图")

    def request(self, user="admin-1", method="get", payload=None):
        return self.fixture.request(method, "/api/task-management/views", payload, user_id=user)

    def save(self, rules, **context):
        return task_views.user_view_item(self.request(method="patch", payload={"permissions": rules, **context}), self.view.pk)

    def rule(self, scope="departmentSub", department=None, level="manage"):
        return {"scopeType": scope, "targetId": str((department or self.parent).pk), "permissionLevel": level}

    def test_save_round_trip_shared_listing_and_flat_authority(self):
        response = self.save([self.rule()])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TaskUserViewPermission.objects.get(view=self.view).scope_type, "department")
        listing = self.fixture.payload(task_views.user_views(self.request("other-1")))
        self.assertNotIn(str(self.view.pk), {row["viewId"] for row in listing["items"]})
        self.assertEqual(permissions.user_view_permission_level(self.request("other-1"), self.view.pk), "")
        self.assertEqual(permissions.user_view_permission_level(self.request("member-1"), self.view.pk), "manage")
        task = TaskItem.objects.create(content="递归授权可见内容", origin_scope="person", origin_user_id="admin-1",
                                       source_scope="person", source_user_id="admin-1", source_view=self.view)
        TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="admin-1", tree_view=self.view)
        request = self.fixture.request("get", f"/api/task-management/workspace?view=person&treeViewId={self.view.pk}", user_id="member-1")
        response = task_views.workspace(request)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn(str(task.pk), {row["id"] for row in self.fixture.payload(response)["tasks"]})
        owner_listing = self.fixture.payload(task_views.user_views(self.request()))
        saved = next(row for row in owner_listing["items"] if row["viewId"] == str(self.view.pk))
        self.assertEqual(saved["permissions"][0]["scopeType"], "department")
        self.assertEqual(self.save([self.rule("department")]).status_code, 200)
        self.assertEqual(permissions.user_view_permission_level(self.request("other-1"), self.view.pk), "")
        listing = self.fixture.payload(task_views.user_views(self.request("other-1")))
        self.assertNotIn(str(self.view.pk), {row["viewId"] for row in listing["items"]})

    def test_only_own_live_memberships_apply_regardless_of_stale_parent_links(self):
        self.assertEqual(self.save([self.rule()]).status_code, 200)
        self.fixture.make_auth_department("新下级", parent=self.grandchild, member_ids=["new-person"])
        self.assertEqual(permissions.user_view_permission_level(self.request("new-person"), self.view.pk), "")
        membership = TaskDepartmentMember.objects.create(department=self.parent, user_id="new-person", user_name="新成员")
        self.assertEqual(permissions.user_view_permission_level(self.request("new-person"), self.view.pk), "manage")
        membership.delete()
        self.assertEqual(permissions.user_view_permission_level(self.request("new-person"), self.view.pk), "")
        self.child.parent = None
        self.child.save(update_fields=["parent"])
        self.assertEqual(permissions.user_view_permission_level(self.request("other-1"), self.view.pk), "")
        self.child.parent = self.parent
        self.child.is_selectable = False
        self.child.save(update_fields=["parent", "is_selectable"])
        self.assertEqual(permissions.user_view_permission_level(self.request("other-1"), self.view.pk), "")

    def test_same_level_duplicates_compacted_but_other_level_and_people_preserved(self):
        self.assertEqual(self.save([
            self.rule(level="view"), self.rule("department", self.child, "view"),
            self.rule("departmentSub", self.grandchild, "manage"),
            {"scopeType": "employee", "targetId": "member-1", "permissionLevel": "manage"},
        ]).status_code, 200)
        self.assertEqual(TaskUserViewPermission.objects.filter(view=self.view).count(), 4)
        self.assertTrue(TaskUserViewPermission.objects.filter(view=self.view, target_id=str(self.child.pk)).exists())
        self.assertEqual(permissions.user_view_permission_level(self.request("other-1"), self.view.pk), "manage")

    def test_invalid_sources_versions_and_non_owner_do_not_replace_acl(self):
        self.assertEqual(self.save([self.rule()]).status_code, 200)
        for context in ({"revision": "0"}, {"orgRevision": "0"}):
            response = self.save([], **context)
            self.assertEqual(response.status_code, 409, response.content)
        invalid = {**self.rule(), "targetId": "9999999"}
        self.assertEqual(self.save([invalid]).status_code, 400)
        response = task_views.user_view_item(self.request("other-1", "patch", {"permissions": []}), self.view.pk)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(TaskUserViewPermission.objects.filter(view=self.view).count(), 1)

    def test_legacy_company_and_department_sources_are_flat_with_direct_priority(self):
        target = self.fixture.make_auth_department("独立目标")
        for model, extra, resolve in (
            (TaskCompanyTreePermission, {}, lambda req: permissions.company_tree_permission_level(req)),
            (TaskDepartmentTreePermission, {"department": target},
             lambda req: permissions.department_tree_permission_level(req, target.pk)),
        ):
            with self.subTest(model=model.__name__):
                model.objects.create(**extra, scope_type="departmentSub", target_id=str(self.parent.pk), permission_level="manage")
                self.assertEqual(resolve(self.request("other-1")), "")
                self.assertEqual(resolve(self.request("member-1")), "manage")
                model.objects.create(**extra, scope_type="excludedEmployee", target_id="member-1", permission_level="view")
                self.assertEqual(resolve(self.request("member-1")), "")
                model.objects.create(**extra, scope_type="employee", target_id="member-1", permission_level="view")
                self.assertEqual(resolve(self.request("member-1")), "view")

    def test_company_and_department_endpoints_normalize_legacy_sources(self):
        response = task_views.company_tree_permissions(self.request(method="patch", payload={"permissions": [self.rule()]}))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.fixture.payload(response)["permissions"][0]["scopeType"], "department")
        defaults = permissions.department_tree_default_rules(self.request(), self.parent.pk)
        response = task_views.department_tree_permissions(self.request(method="patch", payload={
            "permissions": [*defaults, self.rule(department=self.child)],
        }), self.parent.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(any(row["scopeType"] == "departmentSub" for row in self.fixture.payload(response)["permissions"]))
        self.assertTrue(any(row["scopeType"] == "department" and row["targetId"] == str(self.child.pk)
                            for row in self.fixture.payload(response)["permissions"]))

    def test_stored_legacy_user_view_rule_does_not_leak_to_another_department(self):
        TaskUserViewPermission.objects.create(view=self.view, scope_type="departmentSub",
                                             target_id=str(self.parent.pk), permission_level="view")
        for user, expected in (("member-1", "view"), ("other-1", "")):
            self.assertEqual(permissions.user_view_permission_level(self.request(user), self.view.pk), expected)
            listing = self.fixture.payload(task_views.user_views(self.request(user)))
            self.assertEqual(str(self.view.pk) in {row["viewId"] for row in listing["items"]}, bool(expected))

    def test_legacy_and_flat_duplicate_targets_keep_highest_level(self):
        self.assertEqual(self.save([self.rule(level="view"), self.rule("department", level="manage")]).status_code, 200)
        saved = TaskUserViewPermission.objects.get(view=self.view)
        self.assertEqual((saved.scope_type, saved.permission_level), ("department", "manage"))
