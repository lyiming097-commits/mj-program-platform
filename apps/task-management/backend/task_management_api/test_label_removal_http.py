"""Exercise label removal through authentication, same-origin and CSRF middleware."""

from unittest.mock import patch

from django.test import Client, TestCase, override_settings

from .department_directory import sync_auth_departments
from .models import (
    AppPermissionRule,
    TaskDepartment,
    TaskDepartmentTreePermission,
    TaskItem,
    TaskTreeNode,
    TaskWorkspace,
)


@override_settings(ALLOWED_HOSTS=["testserver"], CSRF_TRUSTED_ORIGINS=[])
class LabelRemovalHttpTests(TestCase):
    endpoint = "/api/task-management/task-nodes/batch-remove"

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["mj_auth_token"] = "label-removal-test-token"
        self.identity = {
            "userId": "supervisor", "name": "本部门主管",
            "canUseSystemAdmin": False,
        }
        self.auth = self.enterContext(patch(
            "platform_auth.middleware.introspect_auth_token", side_effect=lambda *args, **kwargs: self.identity,
        ))
        departments = [
            {"deptId": 1, "name": "公司", "managerUserIds": ["supervisor"]},
            # Application departments are flat; authority must be explicit here.
            {"deptId": 2, "name": "产品部", "parentDeptId": 1, "managerUserIds": ["supervisor"]},
        ]
        employees = [
            {"userId": user_id, "name": user_id, "status": "在职", "accountStatus": "启用",
             "departments": [{"deptId": 1}, {"deptId": 2}] if user_id == "supervisor" else []}
            for user_id in ("supervisor", "app-admin", "viewer")
        ]
        sync_auth_departments(departments, org_revision=17, employees=employees)
        self.enterContext(patch(
            "task_management_api.task_views.get_auth_organization_snapshot",
            return_value=(departments, employees, 17),
        ))
        self.workspace = TaskWorkspace.objects.get(key="default")
        self.enterContext(patch("task_management_api.task_views.get_auth_organization_revision", return_value=17))
        self.department = TaskDepartment.objects.get(auth_department_id=2)
        AppPermissionRule.objects.create(permission="admin", scope_type="employee", target_id="app-admin")
        TaskDepartmentTreePermission.objects.create(
            department=self.department, permission_level="view", scope_type="employee", target_id="viewer",
        )
        self.label = self.make_label("要删除的标签")
        self.child = self.make_label("保留的下级", parent_node=self.label)

    def make_label(self, title, **fields):
        task = TaskItem.objects.create(content=title, is_task=False, workflow_stage="", start_date=None)
        return TaskTreeNode.objects.create(
            task=task, display_type="label", tree_scope="department", tree_department=self.department, **fields,
        )

    def submit(self, nodes=None, **headers):
        self.workspace.refresh_from_db()
        return self.client.post(self.endpoint, {
            "revision": str(self.workspace.revision), "orgRevision": "17",
            "sources": [
                {"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                 "sourceTreeKey": f"department:{self.department.pk}"}
                for node in (nodes or [self.label])
            ],
        }, content_type="application/json", secure=True, **{
            "HTTP_ORIGIN": "https://testserver", "HTTP_SEC_FETCH_SITE": "same-origin", **headers,
        })

    def test_supervisor_can_remove_label_without_django_csrf_cookie(self):
        response = self.submit()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["removedNodeIds"], [str(self.label.pk)])
        self.label.refresh_from_db()
        self.child.refresh_from_db()
        self.assertTrue(self.label.is_deleted)
        self.assertFalse(self.child.is_deleted)
        self.assertIsNone(self.child.parent_node_id)
        self.label.task.refresh_from_db()
        self.child.task.refresh_from_db()
        self.assertTrue(self.label.task.is_deleted, "the last removed label position retires its label content")
        self.assertFalse(self.child.task.is_deleted)
        self.assertFalse(TaskItem.objects.filter(is_task=True, is_deleted=True).exists())

    def test_app_admin_proxy_can_remove_multiple_labels(self):
        self.identity.update(userId="app-admin", actorUserId="supervisor", isProxying=True)
        second = self.make_label("第二个标签")
        response = self.submit([self.label, second])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(set(response.json()["removedNodeIds"]), {str(self.label.pk), str(second.pk)})
        self.assertEqual(TaskTreeNode.objects.filter(is_deleted=True).count(), 2)

    def test_viewer_proxy_still_cannot_remove_labels(self):
        self.identity.update(userId="viewer", actorUserId="supervisor", isProxying=True)
        response = self.submit()
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(response.json()["code"], "TASK_NODE_REMOVE_FORBIDDEN")
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())

    def test_cross_origin_cookie_request_is_rejected_before_authentication(self):
        response = self.submit(HTTP_ORIGIN="https://untrusted.example", HTTP_SEC_FETCH_SITE="cross-site")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "CROSS_ORIGIN_WRITE_BLOCKED")
        self.auth.assert_not_called()
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())

    def test_anonymous_request_is_rejected(self):
        self.client.cookies.clear()
        response = self.submit()
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())

    def test_non_post_methods_cannot_remove_labels(self):
        for method in ("GET", "PATCH", "DELETE"):
            with self.subTest(method=method):
                response = self.client.generic(
                    method, self.endpoint, data="{}", content_type="application/json", secure=True,
                    HTTP_ORIGIN="https://testserver", HTTP_SEC_FETCH_SITE="same-origin",
                )
                self.assertEqual(response.status_code, 405, response.content)
                self.assertEqual(response.headers["Allow"], "POST")
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=True).exists())
