import json
from importlib import import_module
from types import SimpleNamespace

from django.apps import apps as django_apps
from django.db import connection
from django.db.migrations.exceptions import IrreversibleError
from django.test import RequestFactory, TestCase

from . import task_views, task_permissions
from .department_directory import (
    StaleDepartmentDirectorySnapshot,
    sync_auth_departments,
)
from .models import (
    TaskDepartment,
    TaskDepartmentDirectoryState,
    TaskDepartmentMember,
    TaskDepartmentTreePermission,
    TaskWorkspace,
)
from .org_client import AuthOrgClientError


PRODUCT_DEPARTMENT_ID = 1001
DESIGN_DEPARTMENT_ID = 1002
PRODUCT_MANAGER = "manager-product"
DESIGN_MANAGER = "manager-design"


def department(
    department_id,
    name,
    manager_user_id="",
    *,
    parent_id=None,
):
    return {
        "deptId": department_id,
        "name": name,
        "parentDeptId": parent_id,
        "managerUserId": manager_user_id,
        "managerUserIds": [manager_user_id] if manager_user_id else [],
    }


def employee(user_id, name, department_ids=()):
    return {
        "userId": user_id,
        "name": name,
        "status": "active",
        "accountStatus": "enabled",
        "departments": [{"deptId": value} for value in department_ids],
    }


class DingTalkDepartmentDirectorySyncTests(TestCase):
    def setUp(self):
        self.workspace = TaskWorkspace.objects.create(key="default", revision=1)
        self.product = TaskDepartment.objects.create(name="产品部")
        self.design = TaskDepartment.objects.create(
            name="设计部",
            parent=self.product,
        )
        TaskDepartmentMember.objects.create(
            department=self.product,
            user_id="old-member",
            user_name="旧成员",
        )
        self.departments = [
            department(PRODUCT_DEPARTMENT_ID, "产品部", PRODUCT_MANAGER),
            department(
                DESIGN_DEPARTMENT_ID,
                "设计部",
                DESIGN_MANAGER,
                parent_id=PRODUCT_DEPARTMENT_ID,
            ),
        ]
        self.employees = [
            employee(PRODUCT_MANAGER, "产品主管", [PRODUCT_DEPARTMENT_ID]),
            employee("product-member", "产品成员", [PRODUCT_DEPARTMENT_ID]),
            employee(DESIGN_MANAGER, "设计主管", [DESIGN_DEPARTMENT_ID]),
        ]

    def test_sync_reuses_legacy_paths_and_materializes_members(self):
        product_pk = self.product.pk
        design_pk = self.design.pk

        result = sync_auth_departments(
            self.departments,
            org_revision=7,
            employees=self.employees,
        )

        self.assertTrue(result.changed)
        self.assertEqual(result.org_revision, 7)
        self.product.refresh_from_db()
        self.design.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(self.product.pk, product_pk)
        self.assertEqual(self.design.pk, design_pk)
        self.assertEqual(self.product.auth_department_id, PRODUCT_DEPARTMENT_ID)
        self.assertEqual(self.design.auth_department_id, DESIGN_DEPARTMENT_ID)
        self.assertEqual(self.design.parent_id, self.product.pk)
        self.assertEqual(
            self.product.directory_source,
            TaskDepartment.DIRECTORY_DINGTALK,
        )
        self.assertTrue(self.product.is_selectable)
        self.assertEqual(self.product.manager_user_id, PRODUCT_MANAGER)
        self.assertEqual(
            set(self.product.members.values_list("user_id", "role")),
            {(PRODUCT_MANAGER, "主管"), ("product-member", "成员")},
        )
        self.assertEqual(self.workspace.revision, 2)
        state = TaskDepartmentDirectoryState.objects.get(state_id=1)
        self.assertEqual(state.org_revision, 7)

    def test_sync_materializes_all_department_managers(self):
        second_manager = "manager-product-2"
        product = department(PRODUCT_DEPARTMENT_ID, "产品部", PRODUCT_MANAGER)
        product["managerUserIds"] = [PRODUCT_MANAGER, second_manager]

        result = sync_auth_departments(
            [product],
            org_revision=7,
            employees=[
                employee(PRODUCT_MANAGER, "产品主管", [PRODUCT_DEPARTMENT_ID]),
                employee(second_manager, "产品副主管", [PRODUCT_DEPARTMENT_ID]),
                employee("product-member", "产品成员", [PRODUCT_DEPARTMENT_ID]),
            ],
        )

        self.assertTrue(result.changed)
        self.product.refresh_from_db()
        self.assertEqual(self.product.manager_user_id, PRODUCT_MANAGER)
        self.assertEqual(self.product.manager_name, "产品主管")
        self.assertEqual(
            set(self.product.members.values_list("user_id", "role")),
            {
                (PRODUCT_MANAGER, "主管"),
                (second_manager, "主管"),
                ("product-member", "成员"),
            },
        )

    def test_identical_snapshot_is_idempotent(self):
        first = sync_auth_departments(
            self.departments,
            org_revision=7,
            employees=self.employees,
        )
        second = sync_auth_departments(
            self.departments,
            org_revision=7,
            employees=self.employees,
        )

        self.assertTrue(first.changed)
        self.assertFalse(second.changed)
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.revision, 2)

    def test_member_revocations_survive_refresh_and_reset_only_on_membership_change(self):
        sync_auth_departments(self.departments, org_revision=7, employees=self.employees)
        for level in ("manage", "view"):
            TaskDepartmentTreePermission.objects.create(department=self.product, scope_type="excludedMember",
                target_id="product-member", permission_level=level)
        TaskDepartmentTreePermission.objects.create(department=self.product, scope_type="excludedEmployee",
            target_id="product-member", permission_level="view")
        unrelated = TaskDepartmentTreePermission.objects.create(department=self.design, scope_type="excludedEmployee",
            target_id="product-member", permission_level="view")
        level = lambda: task_permissions.department_tree_permission_level(
            SimpleNamespace(auth_user_id="product-member", auth_can_use_system_admin=False), self.product.pk)
        self.assertEqual(level(), "")
        for revision, rows in [(7, self.employees), (8, [dict(row, name="新姓名") if row["userId"] == "product-member" else row for row in self.employees]),
                               (9, [*self.employees, employee("new-member", "新同事", [PRODUCT_DEPARTMENT_ID])])]:
            sync_auth_departments(self.departments, org_revision=revision, employees=rows)
            self.assertEqual(level(), "")
            self.assertEqual(TaskDepartmentTreePermission.objects.filter(department=self.product, target_id="product-member").count(), 3)
        moved = [dict(row, departments=[]) if row["userId"] == "product-member" else row for row in self.employees]
        sync_auth_departments(self.departments, org_revision=10, employees=moved)
        self.assertFalse(TaskDepartmentTreePermission.objects.filter(department=self.product, target_id="product-member").exists())
        self.assertTrue(TaskDepartmentTreePermission.objects.filter(pk=unrelated.pk).exists())
        self.assertEqual(level(), "")
        sync_auth_departments(self.departments, org_revision=11, employees=self.employees)
        self.assertEqual(level(), "manage")
        rules = task_permissions.department_tree_effective_rules(None, self.product.pk)
        self.assertEqual({row["permissionLevel"] for row in rules if row["targetId"] == "product-member"}, {"view", "manage"})

    def test_supervisor_authority_stays_local_across_role_and_parent_changes(self):
        sync_auth_departments(self.departments, org_revision=7, employees=self.employees)
        request = lambda: SimpleNamespace(auth_user_id=PRODUCT_MANAGER, auth_can_use_system_admin=False)
        self.assertEqual(task_permissions.department_tree_permission_level(request(), self.design.pk), "")
        changed = [dict(self.departments[0], managerUserId="", managerUserIds=[]), self.departments[1]]
        sync_auth_departments(changed, org_revision=8, employees=self.employees)
        self.assertEqual(task_permissions.department_tree_permission_level(request(), self.design.pk), "")
        # Still a member of the parent: loses the fixed role but keeps member defaults there.
        self.assertEqual(task_permissions.department_tree_permission_level(request(), self.product.pk), "manage")
        self.assertFalse(any(row.get("fixed") and row["targetId"] == PRODUCT_MANAGER
                             for row in task_permissions.department_tree_effective_rules(request(), self.product.pk)))
        sync_auth_departments(self.departments, org_revision=9, employees=self.employees)
        self.assertEqual(task_permissions.department_tree_permission_level(request(), self.design.pk), "")
        self.assertTrue(any(row.get("fixed") and row["targetId"] == PRODUCT_MANAGER
                            for row in task_permissions.department_tree_effective_rules(request(), self.product.pk)))
        changed = [self.departments[0], dict(self.departments[1], parentDeptId=None)]
        sync_auth_departments(changed, org_revision=10, employees=self.employees)
        self.assertEqual(task_permissions.department_tree_permission_level(request(), self.design.pk), "")

    def test_disabled_department_resets_member_revocations_but_keeps_explicit_grants(self):
        sync_auth_departments(self.departments, org_revision=7, employees=self.employees)
        revoked = TaskDepartmentTreePermission.objects.create(department=self.design, scope_type="excludedMember",
            target_id=DESIGN_MANAGER, permission_level="view")
        explicit = TaskDepartmentTreePermission.objects.create(department=self.design, scope_type="employee",
            target_id="product-member", permission_level="view")
        sync_auth_departments([self.departments[0]], org_revision=8, employees=self.employees)
        self.assertFalse(TaskDepartmentTreePermission.objects.filter(pk=revoked.pk).exists())
        self.assertTrue(TaskDepartmentTreePermission.objects.filter(pk=explicit.pk).exists())

    def test_department_removed_from_enabled_snapshot_stops_granting_access(self):
        sync_auth_departments(
            self.departments,
            org_revision=7,
            employees=self.employees,
        )

        result = sync_auth_departments(
            [self.departments[0]],
            org_revision=8,
            employees=self.employees,
        )

        self.assertTrue(result.changed)
        self.design.refresh_from_db()
        self.assertFalse(self.design.is_active)
        self.assertFalse(self.design.is_selectable)
        self.assertFalse(self.design.members.exists())

    def test_older_snapshot_is_rejected(self):
        TaskDepartmentDirectoryState.objects.create(state_id=1, org_revision=9)

        with self.assertRaises(StaleDepartmentDirectorySnapshot):
            sync_auth_departments(
                self.departments,
                org_revision=8,
                employees=self.employees,
            )

    def test_missing_enabled_parent_is_rejected(self):
        with self.assertRaisesRegex(
            AuthOrgClientError,
            "缺少必要的上级路径",
        ):
            sync_auth_departments(
                [self.departments[1]],
                org_revision=7,
                employees=self.employees,
            )

    def test_enabled_child_with_normalized_root_parent_syncs_independently(self):
        detached_design = department(
            DESIGN_DEPARTMENT_ID,
            "设计部",
            DESIGN_MANAGER,
            parent_id=None,
        )

        result = sync_auth_departments(
            [detached_design],
            org_revision=7,
            employees=self.employees,
        )

        self.assertTrue(result.changed)
        synced_design = TaskDepartment.objects.get(auth_department_id=DESIGN_DEPARTMENT_ID)
        self.assertIsNone(synced_design.parent_id)
        self.assertTrue(synced_design.is_active)
        self.assertTrue(synced_design.is_selectable)


class DingTalkDepartmentEndpointTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.workspace = TaskWorkspace.objects.create(
            key="default",
            owner_user_id=PRODUCT_MANAGER,
            owner_name="产品主管",
        )
        self.legacy_product = TaskDepartment.objects.create(name="产品部")
        self.departments = [
            department(PRODUCT_DEPARTMENT_ID, "产品部", PRODUCT_MANAGER),
        ]
        self.employees = [
            employee(PRODUCT_MANAGER, "产品主管", [PRODUCT_DEPARTMENT_ID]),
        ]

    def request(self, method, path, payload=None):
        body = json.dumps(payload or {}, ensure_ascii=False)
        request = getattr(self.factory, method)(
            path,
            data=body if method != "get" else None,
            content_type="application/json",
        )
        request.auth_user_id = PRODUCT_MANAGER
        request.auth_user_name = "产品主管"
        request.auth_actor_user_id = PRODUCT_MANAGER
        request.auth_actor_name = "产品主管"
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        request.task_org_snapshot = (self.departments, self.employees, 7)
        return request

    def test_department_get_returns_enabled_dingtalk_departments(self):
        response = task_views.departments_collection(
            self.request("get", "/api/task-management/settings/departments")
        )
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["readOnly"])
        self.assertEqual(payload["directorySource"], "dingtalk")
        self.assertEqual(payload["orgRevision"], 7)
        self.assertEqual([row["name"] for row in payload["items"]], ["产品部"])
        self.assertEqual(payload["items"][0]["id"], str(self.legacy_product.pk))
        self.assertEqual(
            payload["items"][0]["authDepartmentId"],
            str(PRODUCT_DEPARTMENT_ID),
        )

    def test_department_writes_are_read_only(self):
        responses = [
            task_views.departments_collection(
                self.request(
                    "post",
                    "/api/task-management/settings/departments",
                    {"name": "新部门"},
                )
            ),
            task_views.department_item(
                self.request(
                    "patch",
                    f"/api/task-management/settings/departments/{self.legacy_product.pk}",
                    {"name": "改名"},
                ),
                self.legacy_product.pk,
            ),
            task_views.department_item(
                self.request(
                    "delete",
                    f"/api/task-management/settings/departments/{self.legacy_product.pk}",
                ),
                self.legacy_product.pk,
            ),
        ]

        for response in responses:
            self.assertEqual(response.status_code, 405)
            self.assertEqual(
                json.loads(response.content)["code"],
                "DINGTALK_DEPARTMENT_READ_ONLY",
            )


class LegacyDepartmentMigrationGuardTests(TestCase):
    def test_reverse_guard_rejects_active_sibling_name_collisions(self):
        TaskDepartment.objects.create(name="重名部门")
        TaskDepartment.objects.create(
            name="重名部门",
            auth_department_id=PRODUCT_DEPARTMENT_ID,
            directory_source=TaskDepartment.DIRECTORY_DINGTALK,
            is_selectable=True,
        )
        migration = import_module(
            "task_management_api.migrations.0021_system_department_directory"
        )

        with self.assertRaises(IrreversibleError):
            migration.ensure_legacy_name_constraints_can_be_restored(
                django_apps,
                SimpleNamespace(connection=connection),
            )
