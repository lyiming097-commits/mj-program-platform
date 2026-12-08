from unittest.mock import patch

from django.test import TestCase

from . import task_permissions as permissions, task_views, tests as helpers
from .models import TaskCompanyTreePermission, TaskItem, TaskTreeNode, TaskUserView


class CompanyTreeAccessTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        task_views._org_snapshot(self.request(), required=True)

    def request(self, user="admin-1", method="get", payload=None, path="/api/task-management/company-tree/permissions", **kwargs):
        return self.fixture.request(method, path, payload, user_id=user, **kwargs)

    def grant(self, user="other-1", level="manage", scope="employee"):
        return TaskCompanyTreePermission.objects.create(scope_type=scope, target_id=user, permission_level=level)

    def acl(self, user="admin-1", method="get", payload=None, **kwargs):
        return task_views.company_tree_permissions(self.request(user, method, payload, **kwargs))

    def create(self, user="other-1", **fields):
        response = task_views.tasks_collection(self.request(user, "post", {
            "content": "公司新任务", "originScope": "company", "treeScope": "company",
            "recipients": [{"type": "employee", "id": "other-1"}], **fields,
        }, path="/api/task-management/tasks"))
        return response

    def test_defaults_and_effective_proxy_identity(self):
        self.assertEqual(self.acl().status_code, 200)
        for user in ("manager-1", "member-1", "other-1"):
            self.assertEqual(self.acl(user).status_code, 403)
        self.assertEqual(self.acl("member-1", proxy=True).status_code, 403)
        self.assertEqual(self.acl("member-1", proxy=True, system_admin=True).status_code, 200)
        self.grant("member-1")
        self.assertEqual(self.acl("member-1", proxy=True).status_code, 200)

    def test_acl_shared_globally_and_manager_can_revoke_self(self):
        response = self.acl(method="patch", payload={"permissions": [{
            "scopeType": "employee", "targetId": "other-1", "targetName": "伪造姓名", "permissionLevel": "manage",
        }]})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TaskCompanyTreePermission.objects.get().target_name, "其他成员")
        delegated = self.acl("other-1")
        self.assertEqual(self.fixture.payload(response)["permissions"], self.fixture.payload(delegated)["permissions"])
        self.assertIn("departments", self.fixture.payload(delegated))
        self.assertEqual(self.acl("other-1", "patch", {"permissions": []}).status_code, 200)
        self.assertEqual(self.acl("other-1").status_code, 403)
        self.assertEqual(self.acl().status_code, 200)
        self.assertFalse(TaskCompanyTreePermission.objects.exists())

    def test_view_access_includes_labels_but_rejects_writes_and_acl(self):
        task = self.fixture.make_task("公司内容")
        node = TaskTreeNode.objects.create(task=task, tree_scope="company")
        label = TaskItem.objects.create(content="公司标签", is_task=False, workflow_stage="", start_date=None)
        TaskTreeNode.objects.create(task=label, display_type="label", tree_scope="company")
        self.grant(level="view")
        response = task_views.workspace(self.request("other-1", path="/api/task-management/workspace?view=company"))
        self.assertEqual(response.status_code, 200, response.content)
        data = self.fixture.payload(response)
        self.assertEqual({row["id"] for row in data["tasks"]}, {str(task.pk), str(label.pk)})
        self.assertFalse(data["capabilities"]["canCreateCompanyTask"])
        self.assertFalse(data["capabilities"]["canManageCompanyPermissions"])
        self.assertFalse(data["projectionRoots"][0]["canCreateTask"])
        request = self.request("other-1")
        self.assertFalse(permissions.can_edit_task(request, task))
        self.assertFalse(permissions.can_move_task_node(request, node))
        self.assertFalse(permissions.can_delete_task(request, task))
        self.assertEqual(self.create().status_code, 403)
        self.assertEqual(self.acl("other-1", "patch", {"permissions": []}).status_code, 403)

    def test_manage_all_company_operations_without_escalating_other_trees(self):
        self.grant()
        response = self.create()
        self.assertEqual(response.status_code, 201, response.content)
        task = TaskItem.objects.get(content="公司新任务")
        node = TaskTreeNode.objects.get(task=task)
        self.assertEqual(task.source_scope, "company")
        request = self.request("other-1")
        self.assertFalse(permissions.is_company_admin(request))
        self.assertTrue(permissions.can_edit_task(request, task))
        self.assertTrue(permissions.can_delete_task(request, task))
        self.assertTrue(permissions.can_move_task_node(request, node))
        self.assertFalse(permissions.can_manage_task_tree_namespace(request, ("department", self.fixture.department.pk, "", None)))
        private = TaskUserView.objects.create(owner_user_id="member-1", name="私人自建图")
        self.assertFalse(permissions.can_manage_task_tree_namespace(request, ("person", None, "member-1", private.pk)))
        workspace = self.fixture.payload(task_views.workspace(self.request("other-1", path="/api/task-management/workspace?view=company")))
        self.assertTrue(workspace["capabilities"]["canCreateCompanyTask"])
        self.assertFalse(workspace["capabilities"]["canManageDepartments"])
        self.assertTrue(workspace["projectionRoots"][0]["canCreateTask"])
        response = task_views.task_item(self.request("other-1", "patch", {"content": "已修改"}, path=f"/api/task-management/tasks/{task.pk}"), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        response = task_views.task_item(self.request("other-1", "delete", path=f"/api/task-management/tasks/{task.pk}"), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.assertTrue(task.is_deleted)

    def test_department_membership_exclusions_and_direct_grants(self):
        self.grant(str(self.fixture.department.pk), "manage", "department")
        self.assertEqual(permissions.company_tree_permission_level(self.request("member-1")), "manage")
        self.grant("member-1", "view", "excludedEmployee")
        self.assertEqual(permissions.company_tree_permission_level(self.request("member-1")), "")
        direct = self.grant("member-1", "view")
        self.assertEqual(permissions.company_tree_permission_level(self.request("member-1")), "view")
        direct.delete()
        self.fixture.department.is_selectable = False
        self.fixture.department.save(update_fields=["is_selectable"])
        self.assertEqual(permissions.company_tree_permission_level(self.request("manager-1")), "")

    def test_references_preserve_source_authority_and_assignee_cannot_manage_company(self):
        self.grant()
        private = self.fixture.make_task("私人任务", origin_scope="person", origin_user_id="member-1")
        TaskTreeNode.objects.create(task=private, tree_scope="person", tree_user_id="member-1")
        reference = TaskTreeNode.objects.create(task=private, tree_scope="company")
        self.assertFalse(permissions.can_view_task_node(self.request("other-1"), reference))
        company = self.fixture.make_task("公司任务", assignee_user_id="member-1")
        source = TaskTreeNode.objects.create(task=company, tree_scope="company")
        self.assertTrue(permissions.can_edit_task(self.request("member-1"), company))
        self.assertFalse(permissions.can_move_task_node(self.request("member-1"), source))
        self.assertFalse(permissions.can_delete_task(self.request("member-1"), company))
        source.tree_scope = "person"
        source.tree_user_id = "member-1"
        source.save()
        company.refresh_from_db()
        self.assertTrue(permissions.can_edit_task(self.request("other-1"), company))
        self.assertFalse(permissions.can_move_task_node(self.request("other-1"), source))
        TaskCompanyTreePermission.objects.all().delete()
        self.assertFalse(permissions.can_edit_task(self.request("other-1"), company))

    def test_version_and_directory_failures_preserve_saved_rules(self):
        self.grant()
        for payload, status in (({"permissions": [], "revision": "0"}, 409),
                                ({"permissions": [], "orgRevision": "0"}, 409),
                                ({"permissions": [{"scopeType": "employee", "targetId": "inactive-1", "permissionLevel": "view"}]}, 400)):
            response = self.acl(method="patch", payload=payload)
            self.assertEqual(response.status_code, status, response.content)
            self.assertEqual(TaskCompanyTreePermission.objects.count(), 1)
        response = self.acl(method="patch", payload={"permissions": []}, include_write_context=False)
        self.assertEqual(response.status_code, 409)
        with patch.object(task_views, "_refresh_org_snapshot", side_effect=permissions.TaskDomainError("组织变化", code="ORG_REVISION_CONFLICT", status=409)):
            self.assertEqual(self.acl(method="patch", payload={"permissions": []}).status_code, 409)
        self.assertEqual(TaskCompanyTreePermission.objects.count(), 1)

    def test_rechecks_company_access_after_lock(self):
        self.grant()
        original_refresh = task_views._refresh_directory_mutation

        def revoke(*args, **kwargs):
            TaskCompanyTreePermission.objects.all().delete()
            return original_refresh(*args, **kwargs)

        with patch.object(task_views, "_refresh_directory_mutation", side_effect=revoke):
            self.assertEqual(self.create().status_code, 403)
        self.assertFalse(TaskItem.objects.filter(content="公司新任务").exists())
