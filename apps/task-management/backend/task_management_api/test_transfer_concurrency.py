"""Position writes tolerate unrelated updates without weakening live authorization."""

from copy import deepcopy
from unittest.mock import patch

from django.test import Client, TestCase, override_settings

from .department_directory import sync_auth_departments
from .models import (
    TaskDepartment, TaskDepartmentTreePermission, TaskDepartmentTreePreference,
    TaskHistoryLog, TaskItem, TaskTreeNode, TaskWorkspace,
)


@override_settings(ALLOWED_HOSTS=["testserver"], CSRF_TRUSTED_ORIGINS=[])
class TransferConcurrencyTests(TestCase):
    endpoint = "/api/task-management/tree-nodes/batch-transfer"

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.client.cookies["mj_auth_token"] = "transfer-test-token"
        self.identity = {"userId": "supervisor", "name": "主管", "canUseSystemAdmin": False}
        self.enterContext(patch("platform_auth.middleware.introspect_auth_token",
                                side_effect=lambda *args, **kwargs: self.identity))
        self.departments = [
            {"deptId": 1, "name": "公司", "managerUserIds": ["supervisor"]},
            # Each application department grants its own manager role.
            {"deptId": 2, "name": "设计部", "parentDeptId": 1, "managerUserIds": ["supervisor"]},
        ]
        self.employees = [
            {"userId": user_id, "name": user_id, "status": "在职", "accountStatus": "启用",
             "departments": [{"deptId": 1}, {"deptId": 2}] if user_id == "supervisor" else []}
            for user_id in ("supervisor", "viewer")
        ]
        sync_auth_departments(self.departments, org_revision=17, employees=self.employees)
        self.org = self.enterContext(patch("task_management_api.task_views.get_auth_organization_snapshot",
                                          return_value=(self.departments, self.employees, 17)))
        self.org_revision = self.enterContext(patch("task_management_api.task_views.get_auth_organization_revision",
                                                  side_effect=lambda: self.org.return_value[2]))
        self.workspace = TaskWorkspace.objects.get(key="default")
        self.department = TaskDepartment.objects.get(auth_department_id=1)
        self.child_department = TaskDepartment.objects.get(auth_department_id=2)
        self.source = self.node("来源任务")
        self.child = self.node("来源的下级标签", parent=self.source, label=True)
        self.target = self.node("目标标签", label=True, sort=1)

    def node(self, title, *, parent=None, label=False, sort=0):
        task = TaskItem.objects.create(
            content=title, is_task=not label, workflow_stage="" if label else "processing",
            start_date=None, origin_scope="department", origin_department=self.department,
            source_scope="department", source_department=self.department,
        )
        return TaskTreeNode.objects.create(
            task=task, display_type="label" if label else "task", parent_node=parent,
            tree_scope="department", tree_department=self.department, sort_order=sort,
        )

    def payload(self, **updates):
        return {
            "mode": "move", "revision": str(self.workspace.revision), "orgRevision": "17",
            "sources": [{"kind": "task", "id": str(self.source.pk), "nodeVersion": self.source.version,
                         "sourceTreeKey": f"department:{self.department.pk}"}],
            "treeScope": "department", "treeDepartmentId": str(self.department.pk),
            "placement": "inside", "parentNodeId": str(self.target.pk),
            "targetType": "task", "targetNodeId": str(self.target.pk),
            "destinationNodeVersions": {str(self.target.pk): self.target.version},
            **updates,
        }

    def submit(self, payload, *, endpoint=None):
        return self.client.post(endpoint or self.endpoint, payload, content_type="application/json", secure=True,
                                HTTP_ORIGIN="https://testserver", HTTP_SEC_FETCH_SITE="same-origin")

    def unrelated_write(self):
        # Equivalent to another task's successful content/workflow commit.
        self.workspace.revision += 1
        self.workspace.save(update_fields=["revision"])

    def assert_rejected(self, payload, code, *, status=409):
        before = list(TaskTreeNode.objects.order_by("pk").values())
        counts = (TaskItem.objects.count(), TaskHistoryLog.objects.count())
        revision = TaskWorkspace.objects.get(pk=self.workspace.pk).revision
        response = self.submit(payload)
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(response.json()["code"], code)
        self.assertEqual(list(TaskTreeNode.objects.order_by("pk").values()), before)
        self.assertEqual((TaskItem.objects.count(), TaskHistoryLog.objects.count()), counts)
        self.assertEqual(TaskWorkspace.objects.get(pk=self.workspace.pk).revision, revision)

    def test_batch_move_with_stale_global_revision_preserves_subtree(self):
        payload = self.payload()
        self.unrelated_write()
        response = self.submit(payload)
        self.assertEqual(response.status_code, 200, response.content)
        self.source.refresh_from_db()
        self.child.refresh_from_db()
        self.assertEqual(self.source.parent_node_id, self.target.pk)
        self.assertEqual(self.child.parent_node_id, self.source.pk)
        self.assertEqual(int(response.json()["revision"]), self.workspace.revision + 1)
        self.assertEqual(self.org.call_count, 1, "full directory is read only before the lock")
        self.assertEqual(self.org_revision.call_count, 1, "commit validates the light revision endpoint")

    def test_single_move_with_stale_global_and_org_revisions(self):
        payload = self.payload(version=self.source.version, orgRevision="16")
        self.unrelated_write()
        response = self.submit(payload, endpoint=f"/api/task-management/task-nodes/{self.source.pk}/move")
        self.assertEqual(response.status_code, 200, response.content)
        self.source.refresh_from_db()
        self.assertEqual(self.source.parent_node_id, self.target.pk)

    def test_copy_to_department_root_uses_latest_content_and_keeps_source(self):
        payload = self.payload(mode="copy", copyBehavior="independent", includeDescendants=True,
                               treeDepartmentId=str(self.child_department.pk), parentNodeId=None,
                               targetType=None, targetNodeId=None, destinationNodeVersions={})
        TaskItem.objects.filter(pk=self.source.task_id).update(content="最新内容", version=2)
        self.unrelated_write()
        response = self.submit(payload)
        self.assertEqual(response.status_code, 200, response.content)
        root = TaskTreeNode.objects.get(pk=response.json()["roots"][0]["id"])
        self.assertEqual(root.tree_department_id, self.child_department.pk)
        self.assertNotEqual(root.task_id, self.source.task_id)
        self.assertEqual(root.task.content, "最新内容")
        self.assertEqual(root.child_nodes.get().task.content, self.child.task.content)
        self.source.refresh_from_db()
        self.assertIsNone(self.source.parent_node_id)
        self.assertEqual(self.source.tree_department_id, self.department.pk)

    def test_unrelated_org_change_and_directory_sync_do_not_block_move(self):
        payload = self.payload()
        updated = deepcopy(self.departments)
        updated[1]["name"] = "设计部新名称"
        self.org.return_value = (updated, self.employees, 18)
        response = self.submit(payload)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["orgRevision"], 18)

    def test_org_change_while_waiting_for_lock_is_still_rejected(self):
        self.org_revision.side_effect = lambda: 18
        self.assert_rejected(self.payload(), "ORG_REVISION_CONFLICT")

    def test_department_membership_removed_in_fresh_directory_denies_move(self):
        updated = deepcopy(self.departments)
        updated[0]["managerUserIds"] = []
        employees = deepcopy(self.employees)
        employees[0]["departments"] = []
        self.org.return_value = (updated, employees, 18)
        before = list(TaskTreeNode.objects.order_by("pk").values())
        response = self.submit(self.payload())
        self.assertEqual(response.status_code, 404, response.content)
        self.assertEqual(response.json()["code"], "TASK_NODE_NOT_FOUND")
        self.assertEqual(list(TaskTreeNode.objects.order_by("pk").values()), before)

    def test_copy_rechecks_target_management_permission(self):
        TaskDepartmentTreePermission.objects.create(
            department=self.department, scope_type="employee", target_id="viewer", permission_level="manage")
        self.identity = {"userId": "viewer", "name": "查看者", "canUseSystemAdmin": False}
        response = self.submit(self.payload(mode="copy", copyBehavior="independent", orgRevision="16",
                                           treeDepartmentId=str(self.child_department.pk), parentNodeId=None,
                                           targetType=None, targetNodeId=None, destinationNodeVersions={}))
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(TaskTreeNode.objects.count(), 3)
        self.assertEqual(TaskHistoryLog.objects.count(), 0)

    def test_revoked_permission_is_rechecked_after_lock(self):
        rule = TaskDepartmentTreePermission.objects.create(
            department=self.department, scope_type="employee", target_id="viewer", permission_level="manage")
        self.identity = {"userId": "viewer", "name": "查看者", "canUseSystemAdmin": False}
        def revision():
            rule.delete()
            return 17

        self.org_revision.side_effect = revision
        self.assert_rejected(self.payload(orgRevision="16"), "TASK_NODE_NOT_FOUND", status=404)

    def test_stale_source_version_rolls_back_all_selected_nodes(self):
        other = self.node("另一个来源", sort=2)
        payload = self.payload()
        payload["sources"].append({"kind": "task", "id": str(other.pk), "nodeVersion": other.version,
                                   "sourceTreeKey": f"department:{self.department.pk}"})
        TaskTreeNode.objects.filter(pk=other.pk).update(version=2)
        self.unrelated_write()
        self.assert_rejected(payload, "TASK_NODE_VERSION_CONFLICT")

    def test_stale_target_version_is_rejected(self):
        payload = self.payload()
        TaskTreeNode.objects.filter(pk=self.target.pk).update(version=2)
        self.unrelated_write()
        self.assert_rejected(payload, "TRANSFER_TARGET_CONFLICT")

    def test_deleted_target_is_rejected(self):
        payload = self.payload()
        TaskTreeNode.objects.filter(pk=self.target.pk).update(is_deleted=True)
        self.assert_rejected(payload, "TASK_NODE_NOT_FOUND", status=404)

    def test_missing_destination_version_cannot_bypass_check(self):
        self.assert_rejected(self.payload(destinationNodeVersions={}), "TRANSFER_TARGET_CONFLICT")

    def test_missing_source_version_cannot_bypass_check(self):
        payload = self.payload()
        del payload["sources"][0]["nodeVersion"]
        self.assert_rejected(payload, "TASK_NODE_VERSION_REQUIRED")

    def test_legacy_client_keeps_strict_revision_check(self):
        payload = self.payload()
        del payload["destinationNodeVersions"]
        self.unrelated_write()
        self.assert_rejected(payload, "REVISION_CONFLICT")

    def test_missing_invalid_and_future_context_versions_are_rejected(self):
        for field, value, code in [
            ("revision", None, "WORKSPACE_REVISION_REQUIRED"),
            ("revision", "future", "REVISION_CONFLICT"),
            ("revision", self.workspace.revision + 10, "REVISION_CONFLICT"),
            ("orgRevision", None, "ORG_REVISION_REQUIRED"),
            ("orgRevision", "future", "ORG_REVISION_CONFLICT"),
            ("orgRevision", 18, "ORG_REVISION_CONFLICT"),
        ]:
            with self.subTest(field=field, value=value):
                self.assert_rejected(self.payload(**{field: value}), code)

    def test_relative_order_checks_parent_and_anchor(self):
        anchor = self.node("插入参照", parent=self.target)
        payload = self.payload(placement="after", targetNodeId=str(anchor.pk),
                               destinationNodeVersions={str(self.target.pk): self.target.version, str(anchor.pk): anchor.version})
        self.unrelated_write()
        response = self.submit(payload)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(list(TaskTreeNode.objects.filter(parent_node=self.target).order_by("sort_order").values_list("pk", flat=True)),
                         [anchor.pk, self.source.pk])

    def test_relative_anchor_in_new_parent_is_rejected(self):
        anchor = self.node("插入参照", parent=self.target)
        payload = self.payload(placement="before", targetNodeId=str(anchor.pk),
                               destinationNodeVersions={str(self.target.pk): self.target.version, str(anchor.pk): anchor.version})
        TaskTreeNode.objects.filter(pk=anchor.pk).update(parent_node=None, version=2)
        self.assert_rejected(payload, "TRANSFER_TARGET_CONFLICT")

    def test_cycle_still_rejected(self):
        self.assert_rejected(self.payload(parentNodeId=str(self.child.pk), targetNodeId=str(self.child.pk),
                                          destinationNodeVersions={str(self.child.pk): self.child.version}),
                             "TASK_NODE_CYCLE", status=400)

    def test_department_layout_conflict_rolls_back_node_move(self):
        preference = TaskDepartmentTreePreference.objects.create(
            department=self.child_department, user_id="supervisor", layout_index=0, layout_version=2)
        self.assert_rejected(self.payload(departmentPositions=[
            {"id": str(self.child_department.pk), "layoutIndex": 1, "layoutVersion": 1},
        ]), "DEPARTMENT_LAYOUT_CONFLICT")
        preference.refresh_from_db()
        self.assertEqual(preference.layout_index, 0)

    def test_proxy_actor_does_not_supply_source_permissions(self):
        self.identity = {"userId": "viewer", "name": "查看者", "canUseSystemAdmin": False,
                         "isProxying": True, "actor": {"userId": "supervisor", "name": "主管"}}
        self.assert_rejected(self.payload(), "TASK_NODE_NOT_FOUND", status=404)
