from __future__ import annotations

import json
import uuid
from importlib import import_module
from datetime import date, timedelta
from pathlib import Path
import tempfile
from threading import Event, Thread
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection, connections
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.urls import Resolver404, resolve

from . import org_client, permissions, task_permissions, task_views, views
from .models import (
    AppConfigurationRevision,
    AppExampleHistory,
    AppExampleRecord,
    AppPermissionRule,
    TaskAssignee,
    TaskCategory,
    TaskCategoryPermission,
    TaskCompanyTreePermission,
    TaskAttachment,
    TaskDepartment,
    TaskDepartmentMember,
    TaskDepartmentTreePermission,
    TaskHistoryLog,
    TaskItem,
    TaskProcessRecord,
    TaskRecipient,
    TaskTag,
    TaskTagPermission,
    TaskTreeNode,
    TaskTodoTimelineVersion,
    TaskUserView,
    TaskUserViewPermission,
    TaskUserViewPreference,
    TaskWorkspace,
)
from .org_client import AuthOrgClientError, AuthOrgRevisionChanged
from .platform import SameOriginWriteMiddleware


class AppPlatformTests(TestCase):
    def test_health_endpoints_are_public(self):
        for path in (
            "/api/health/",
            "/api/health/live",
            "/api/health/ready",
            "/api/task-management/health/",
            "/api/task-management/health/live",
            "/api/task-management/health/ready",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["ok"])

    def test_readiness_reports_database_failure(self):
        for path in ("/api/health/ready", "/api/task-management/health/ready"):
            with self.subTest(path=path):
                with patch(
                    "task_management_api.views.connection.cursor",
                    side_effect=RuntimeError("database unavailable"),
                ):
                    response = self.client.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "DATABASE_UNAVAILABLE")

    def test_app_health_public_paths_are_exact(self):
        response = self.client.get("/api/task-management/health/ready/extra")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_example_crud_routes_are_not_exposed(self):
        for path in (
            "/api/task-management/examples/table",
            "/api/task-management/examples/table/history",
            "/api/task-management/examples/table/1",
            "/api/task-management/examples/table/1/restore",
        ):
            with self.subTest(path=path), self.assertRaises(Resolver404):
                resolve(path)

    def test_cross_origin_write_is_blocked(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/task-management/session/",
            HTTP_HOST="platform.example.test",
            HTTP_ORIGIN="https://other.example.test",
            HTTP_SEC_FETCH_SITE="cross-site",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "CROSS_ORIGIN_WRITE_BLOCKED")

    @override_settings(CSRF_TRUSTED_ORIGINS=["https://oa.hzmaijie.com:4433"])
    def test_configured_public_origin_write_is_allowed_behind_http_gateway(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/task-management/settings/departments",
            HTTP_HOST="oa.hzmaijie.com:4433",
            HTTP_ORIGIN="https://oa.hzmaijie.com:4433",
            HTTP_SEC_FETCH_SITE="same-origin",
        )

        response = middleware(request)

        self.assertEqual(response.status_code, 200)


class AppExampleTableTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        AppExampleRecord.objects.all().delete()
        AppExampleRecord.objects.bulk_create([
            AppExampleRecord(
                searchable_choice="华东区域",
                single_choice="启用",
                search_text="重点客户跟进",
                date_field=date(2026, 7, 21),
                multi_choices=["重点", "待跟进"],
            ),
            AppExampleRecord(
                searchable_choice="华南区域",
                single_choice="草稿",
                search_text="渠道资料整理",
                date_field=date(2026, 7, 22),
                multi_choices=["普通", "进行中"],
            ),
            AppExampleRecord(
                searchable_choice="华东区域",
                single_choice="启用",
                search_text="合同资料复核",
                date_field=date(2026, 7, 23),
                multi_choices=["重点", "已完成"],
            ),
            AppExampleRecord(
                searchable_choice="华北区域",
                single_choice="停用",
                search_text="历史资料归档",
                date_field=date(2026, 7, 24),
                multi_choices=["普通", "已完成"],
            ),
        ])

    def get(self, **params):
        return views.example_table(self.factory.get(
            "/api/task-management/examples/table",
            data=params,
        ))

    def request(self, method: str, path: str, payload: dict | None = None):
        if method.lower() == "patch":
            request = self.factory.patch(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        elif method.lower() == "delete":
            request = self.factory.delete(path)
        else:
            request = self.factory.post(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = "user-1"
        request.auth_user_name = "测试用户"
        return request

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))

    def test_list_is_paginated_and_exposes_filter_options(self):
        response = self.get(page=2, pageSize=2)
        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertEqual(data["page"], 2)
        self.assertEqual(data["pageSize"], 2)
        self.assertEqual(data["total"], 4)
        self.assertEqual(data["totalPages"], 2)
        self.assertEqual(
            [item["searchText"] for item in data["items"]],
            ["合同资料复核", "历史资料归档"],
        )
        self.assertEqual(
            data["filterOptions"]["searchableChoices"],
            ["华东区域", "华北区域", "华南区域"],
        )
        self.assertEqual(
            data["filterOptions"]["singleChoices"],
            ["停用", "启用", "草稿"],
        )
        self.assertEqual(
            data["filterOptions"]["multiChoices"],
            ["已完成", "待跟进", "普通", "进行中", "重点"],
        )
        self.assertEqual(data["filterOptions"]["dateYears"], ["2026"])

    def test_all_four_filters_are_applied(self):
        response = self.get(
            searchableChoice="华东区域",
            singleChoice="启用",
            searchText="合同",
            multiChoices="已完成,普通",
        )
        data = self.payload(response)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["searchText"], "合同资料复核")
        self.assertEqual(data["items"][0]["multiChoices"], ["重点", "已完成"])

    def test_date_filters_are_applied_by_year_month_and_day(self):
        response = self.get(dateYear="2026")
        data = self.payload(response)
        self.assertEqual(data["total"], 4)

        response = self.get(dateYear="2026", dateMonth="7")
        data = self.payload(response)
        self.assertEqual(data["total"], 4)

        response = self.get(dateYear="2026", dateMonth="7", dateDay="23")
        data = self.payload(response)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["searchText"], "合同资料复核")

        response = self.get(dateYear="2025")
        data = self.payload(response)
        self.assertEqual(data["total"], 0)

    def test_multi_choice_filter_matches_any_selected_value(self):
        response = self.get(multiChoices="待跟进,进行中")
        data = self.payload(response)
        self.assertEqual(data["total"], 2)
        self.assertEqual(
            {item["searchText"] for item in data["items"]},
            {"重点客户跟进", "渠道资料整理"},
        )

    def test_invalid_pagination_values_fall_back_and_clamp(self):
        response = self.get(page="bad", pageSize=1000)
        data = self.payload(response)
        self.assertEqual(data["page"], 1)
        self.assertEqual(data["pageSize"], 100)
        self.assertEqual(len(data["items"]), 4)

    def test_create_record_from_collection(self):
        response = views.example_table(self.request(
            "post",
            "/api/task-management/examples/table",
            {
                "searchableChoice": "西南区域",
                "singleChoice": "启用",
                "searchText": "新增客户资料",
                "dateField": "2026-07-26",
                "multiChoices": ["重点", "进行中"],
            },
        ))
        self.assertEqual(response.status_code, 201)
        data = self.payload(response)
        self.assertTrue(data["created"])
        self.assertEqual(data["item"]["searchableChoice"], "西南区域")
        self.assertEqual(data["item"]["dateField"], "2026-07-26")
        self.assertEqual(data["item"]["multiChoices"], ["重点", "进行中"])
        self.assertTrue(AppExampleRecord.objects.filter(search_text="新增客户资料").exists())

    def test_date_field_must_use_iso_date_format(self):
        response = views.example_table(self.request(
            "post",
            "/api/task-management/examples/table",
            {
                "searchableChoice": "西南区域",
                "singleChoice": "启用",
                "searchText": "新增客户资料",
                "dateField": "2026/07/26",
            },
        ))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "INVALID_EXAMPLE_RECORD")

    def test_update_record_saves_history(self):
        record = AppExampleRecord.objects.get(search_text="重点客户跟进")
        response = views.example_table_item(self.request(
            "patch",
            f"/api/task-management/examples/table/{record.pk}",
            {
                "searchableChoice": "华东区域",
                "singleChoice": "草稿",
                "searchText": "重点客户跟进更新",
                "dateField": "2026-08-01",
                "multiChoices": ["重点", "进行中"],
            },
        ), record.pk)
        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertTrue(data["changed"])
        self.assertEqual(data["item"]["singleChoice"], "草稿")

        record.refresh_from_db()
        self.assertEqual(record.search_text, "重点客户跟进更新")
        self.assertEqual(record.date_field, date(2026, 8, 1))
        history = AppExampleHistory.objects.get(action=AppExampleHistory.ACTION_UPDATE)
        self.assertEqual(history.actor, "测试用户")
        self.assertEqual(history.before_values["searchText"], "重点客户跟进")
        self.assertEqual(history.after_values["searchText"], "重点客户跟进更新")
        self.assertEqual(history.after_values["dateField"], "2026-08-01")

        response = views.example_table_history(self.factory.get(
            "/api/task-management/examples/table/history",
            data={"recordId": record.pk},
        ))
        data = self.payload(response)
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["changes"][0]["label"], "单选框")

    def test_delete_moves_record_to_recycle_bin_and_restore_returns_it(self):
        record = AppExampleRecord.objects.get(search_text="渠道资料整理")
        response = views.example_table_item(self.request(
            "delete",
            f"/api/task-management/examples/table/{record.pk}",
        ), record.pk)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.payload(response)["item"]["deleted"])

        data = self.payload(self.get())
        self.assertEqual(data["total"], 3)
        self.assertNotIn("渠道资料整理", {item["searchText"] for item in data["items"]})

        data = self.payload(self.get(deleted="1"))
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["searchText"], "渠道资料整理")

        response = views.example_table_restore(self.request(
            "post",
            f"/api/task-management/examples/table/{record.pk}/restore",
        ), record.pk)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.payload(response)["item"]["deleted"])
        self.assertEqual(self.payload(self.get())["total"], 4)
        self.assertEqual(
            list(AppExampleHistory.objects.values_list("action", flat=True)),
            [
                AppExampleHistory.ACTION_RESTORE,
                AppExampleHistory.ACTION_DELETE,
            ],
        )


class AppPermissionTests(TestCase):
    departments = [
        {"deptId": 1, "name": "总部", "parentDeptId": None},
        {"deptId": 2, "name": "研发部", "parentDeptId": 1},
    ]
    employees = [
        {
            "userId": "user-1",
            "name": "管理员甲",
            "rawName": "管理员甲",
            "status": "在职",
            "accountStatus": "启用",
            "departments": [{"deptId": 2, "name": "研发部"}],
        },
        {
            "userId": "user-2",
            "name": "成员乙",
            "rawName": "成员乙",
            "status": "在职",
            "accountStatus": "启用",
            "departments": [{"deptId": 2, "name": "研发部"}],
        },
    ]

    def setUp(self):
        self.factory = RequestFactory()

    def request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        user_id: str = "system-admin",
        system_admin: bool = True,
        proxy: bool = False,
    ):
        if method.lower() == "get":
            request = self.factory.get(path)
        else:
            request = self.factory.post(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = user_id
        request.auth_user_name = user_id
        request.auth_actor_user_id = "actor-admin" if proxy else user_id
        request.auth_actor_name = "实际操作人" if proxy else user_id
        request.auth_is_proxy = proxy
        request.auth_can_use_system_admin = system_admin
        return request

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))

    def create_rule(
        self,
        *,
        scope_type: str = AppPermissionRule.SCOPE_EMPLOYEE,
        target_id: str = "user-1",
        target_name: str = "管理员甲",
    ) -> AppPermissionRule:
        return AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=scope_type,
            target_id=target_id,
            target_name=target_name,
        )

    def test_session_exposes_system_and_assigned_admin_permissions(self):
        response = views.session(self.request("get", "/api/task-management/session/"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canManageApp"])

        self.create_rule()
        response = views.session(self.request(
            "get",
            "/api/task-management/session/",
            user_id="user-1",
            system_admin=False,
        ))
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canManageApp"])

    def test_proxy_does_not_inherit_system_admin_but_can_use_assigned_permission(self):
        request = self.request(
            "get",
            "/api/task-management/session/",
            user_id="user-1",
            system_admin=False,
            proxy=True,
        )
        response = views.session(request)
        self.assertEqual(self.payload(response)["appPermission"], "")
        self.assertFalse(self.payload(response)["canManageApp"])

        self.create_rule()
        response = views.session(request)
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canManageApp"])

    def test_department_and_exclusion_rules_are_enforced(self):
        self.create_rule(
            scope_type=AppPermissionRule.SCOPE_DEPARTMENT_WITH_SUB,
            target_id="1",
            target_name="总部",
        )
        with patch.object(
            permissions,
            "get_auth_user_department_scope",
            return_value={
                "directDepartmentIds": {"2"},
                "ancestorDepartmentIds": {"1", "2"},
                "orgRevision": 7,
            },
        ):
            self.assertEqual(permissions.get_user_app_permission("user-2"), "admin")

        self.create_rule(
            scope_type=AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
            target_id="user-2",
            target_name="成员乙",
        )
        with patch.object(permissions, "get_auth_user_department_scope") as get_scope:
            self.assertEqual(permissions.get_user_app_permission("user-2"), "")
        get_scope.assert_not_called()

    def test_direct_employee_grant_wins_exclusion_and_revoke_is_immediate(self):
        department_rule = self.create_rule(
            scope_type=AppPermissionRule.SCOPE_DEPARTMENT,
            target_id="2",
            target_name="研发部",
        )
        exclusion = self.create_rule(
            scope_type=AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
            target_id="user-2",
            target_name="成员乙",
        )
        with patch.object(
            permissions,
            "get_auth_user_department_scope",
            return_value={
                "directDepartmentIds": {"2"},
                "ancestorDepartmentIds": {"1", "2"},
                "orgRevision": 7,
            },
        ) as get_scope:
            # The exclusion suppresses the department grant.
            self.assertEqual(permissions.get_user_app_permission("user-2"), "")
            get_scope.assert_not_called()

            self.create_rule(target_id="user-2", target_name="成员乙")
            # A direct employee assignment is more specific and therefore
            # remains effective even while an exclusion row is present.
            self.assertEqual(permissions.get_user_app_permission("user-2"), "admin")

        AppPermissionRule.objects.filter(pk__in=[exclusion.pk, department_rule.pk]).delete()
        AppPermissionRule.objects.filter(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="user-2",
        ).delete()
        self.assertEqual(permissions.get_user_app_permission("user-2"), "")

    def test_regular_user_cannot_read_or_write_permission_configuration(self):
        requests = [
            (views.permissions_collection, self.request(
                "get",
                "/api/task-management/permissions",
                user_id="regular",
                system_admin=False,
            )),
            (views.permissions_collection, self.request(
                "post",
                "/api/task-management/permissions",
                {"items": [], "revision": "1", "orgRevision": "1"},
                user_id="regular",
                system_admin=False,
            )),
            (views.permission_directory, self.request(
                "get",
                "/api/task-management/permissions/directory",
                user_id="regular",
                system_admin=False,
            )),
        ]
        for view, request in requests:
            with self.subTest(path=request.path, method=request.method):
                response = view(request)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(self.payload(response)["code"], "APP_ADMIN_REQUIRED")

    def test_system_admin_can_read_empty_rules_without_bootstrapping_default_rule(self):
        response = views.permissions_collection(self.request(
            "get",
            "/api/task-management/permissions",
        ))
        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertEqual(data["revision"], "1")
        self.assertEqual(data["items"], [])
        self.assertNotIn("defaultAdmin", data)
        self.assertFalse(AppPermissionRule.objects.exists())

        self.create_rule()
        response = views.permissions_collection(self.request(
            "get",
            "/api/task-management/permissions",
            user_id="user-1",
            system_admin=False,
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response)["items"][0]["permission"], "admin")

    def test_proxy_without_effective_system_admin_does_not_bootstrap_default_rule(self):
        response = views.permissions_collection(self.request(
            "get",
            "/api/task-management/permissions",
            user_id="proxy-user",
            system_admin=False,
            proxy=True,
        ))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.payload(response)["code"], "APP_ADMIN_REQUIRED")
        self.assertFalse(AppPermissionRule.objects.exists())

    def test_bootstrap_does_not_rewrite_existing_permission_configuration(self):
        existing = self.create_rule(target_id="user-1", target_name="管理员甲")
        response = views.permissions_collection(self.request(
            "get",
            "/api/task-management/permissions",
            user_id="system-admin",
            system_admin=True,
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            list(AppPermissionRule.objects.values_list("id", flat=True)),
            [existing.id],
        )

    def test_permission_replacement_does_not_inject_workspace_owner_rule(self):
        # Workspace ownership is metadata and must not make an implicit app
        # administrator rule non-removable.
        workspace = TaskWorkspace.objects.create(
            key="default",
            owner_user_id="owner-1",
            owner_name="公司负责人",
        )
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        request = self.request(
            "post",
            "/api/task-management/permissions",
            {
                "revision": "1",
                "orgRevision": "11",
                "items": [{
                    "permission": "admin",
                    "scopeType": "employee",
                    "targetId": "user-1",
                }],
            },
            user_id="owner-1",
            system_admin=True,
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.permissions_collection(request)
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(
            set(AppPermissionRule.objects.values_list("target_id", flat=True)),
            {"user-1"},
        )
        self.assertNotIn("defaultAdmin", self.payload(response))
        self.assertEqual(permissions.get_user_app_permission("owner-1"), "")
        workspace.refresh_from_db()
        self.assertEqual(workspace.owner_user_id, "owner-1")

    def test_directory_uses_auth_snapshot_contract(self):
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.permission_directory(self.request(
                "get",
                "/api/task-management/permissions/directory",
            ))

        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertEqual(data["directorySource"], "auth")
        self.assertEqual(data["orgRevision"], 11)
        self.assertEqual(data["roles"], [])
        self.assertEqual(data["departments"][0]["deptId"], 1)
        self.assertEqual(data["departments"][0]["children"][0]["deptId"], 2)
        self.assertEqual([item["userId"] for item in data["employees"]], ["user-1", "user-2"])

    def test_employee_directory_uses_auth_search_contract(self):
        with patch.object(
            views,
            "search_auth_employees",
            return_value=(self.employees, 11),
        ):
            response = views.employee_directory(self.request(
                "get",
                "/api/task-management/directory/employees",
                user_id="regular",
                system_admin=False,
            ))

        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertEqual(data["directorySource"], "auth")
        self.assertEqual(data["orgRevision"], 11)
        self.assertEqual(data["count"], 2)
        self.assertEqual([item["userId"] for item in data["items"]], ["user-1", "user-2"])

    def test_post_atomically_replaces_rules_and_advances_revision(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        request = self.request(
            "post",
            "/api/task-management/permissions",
            {
                "revision": "1",
                "orgRevision": "11",
                "items": [{
                    "permission": "admin",
                    "scopeType": "employee",
                    "targetId": "user-1",
                    "targetName": "伪造名称",
                    "sortOrder": 3,
                }],
            },
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.permissions_collection(request)

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertTrue(data["ok"])
        self.assertEqual(data["revision"], "2")
        self.assertEqual(data["orgRevision"], 11)
        self.assertNotIn("defaultAdmin", data)
        self.assertEqual(data["items"][0]["targetId"], "user-1")
        self.assertEqual(data["items"][0]["targetName"], "管理员甲")
        rule = AppPermissionRule.objects.get(target_id="user-1")
        self.assertEqual(rule.created_by, "system-admin")
        self.assertEqual(rule.sort_order, 3)
        self.assertEqual(AppPermissionRule.objects.count(), 1)
        self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 2)

    def test_permission_update_audits_real_proxy_actor(self):
        # A proxied account may be an app administrator, but the audit trail
        # must identify the system administrator who performed the write.
        TaskWorkspace.objects.create(
            key="default",
            owner_user_id="user-1",
            owner_name="管理员甲",
        )
        self.create_rule(target_id="user-1", target_name="管理员甲")
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        request = self.request(
            "post",
            "/api/task-management/permissions",
            {
                "revision": "1",
                "orgRevision": "11",
                "items": [{
                    "permission": "admin",
                    "scopeType": "employee",
                    "targetId": "user-2",
                }],
            },
            user_id="user-1",
            system_admin=False,
            proxy=True,
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.permissions_collection(request)

        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(
            AppPermissionRule.objects.get(target_id="user-2").created_by,
            "actor-admin",
        )

    def test_permission_department_ids_are_canonicalized(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        request = self.request(
            "post",
            "/api/task-management/permissions",
            {
                "revision": "1",
                "orgRevision": "11",
                "items": [{
                    "permission": "admin",
                    "scopeType": "department",
                    "targetId": "01",
                }],
            },
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.permissions_collection(request)

        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(
            AppPermissionRule.objects.get(scope_type=AppPermissionRule.SCOPE_DEPARTMENT).target_id,
            "1",
        )

    def test_post_rejects_missing_and_conflicting_revisions_without_changes(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=3)
        original = self.create_rule()
        cases = [
            ({"revision": "3", "items": []}, 400, "ORG_REVISION_REQUIRED"),
            ({"revision": "3", "orgRevision": "10", "items": []}, 409, "ORG_REVISION_CONFLICT"),
            ({"orgRevision": "11", "items": []}, 400, "REVISION_REQUIRED"),
            ({"revision": "2", "orgRevision": "11", "items": []}, 409, "REVISION_CONFLICT"),
        ]
        for payload, status, code in cases:
            with self.subTest(code=code), patch.object(
                views,
                "get_auth_organization_snapshot",
                return_value=(self.departments, self.employees, 11),
            ):
                response = views.permissions_collection(self.request(
                    "post",
                    "/api/task-management/permissions",
                    payload,
                ))
            self.assertEqual(response.status_code, status)
            self.assertEqual(self.payload(response)["code"], code)
            self.assertEqual(list(AppPermissionRule.objects.values_list("id", flat=True)), [original.id])
            self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 3)

    def test_permission_post_accepts_initial_zero_org_revision(self):
        """Revision zero is a valid first Auth organization snapshot."""
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        request = self.request(
            "post",
            "/api/task-management/permissions",
            {
                "revision": "1",
                "orgRevision": 0,
                "items": [],
            },
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 0),
        ):
            response = views.permissions_collection(request)

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["orgRevision"], 0)
        self.assertEqual(data["revision"], "2")

    def test_invalid_rules_do_not_partially_replace_existing_configuration(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        original = self.create_rule()
        inactive_employee = {
            "userId": "inactive-user",
            "name": "离职人员",
            "status": "离职",
            "accountStatus": "停用",
        }
        cases = [
            [{"permission": "user", "scopeType": "employee", "targetId": "user-2"}],
            [{"permission": "admin", "scopeType": "role", "targetId": "1"}],
            [{"permission": "admin", "scopeType": "employee", "targetId": "x" * 65}],
            [{"permission": "admin", "scopeType": "employee", "targetId": "user-2", "targetName": "x" * 256}],
            [{"permission": "admin", "scopeType": "department", "targetId": "not-a-number"}],
            [{"permission": "admin", "scopeType": "employee", "targetId": "missing-user"}],
            [{"permission": "admin", "scopeType": "employee", "targetId": "inactive-user"}],
            [
                {"permission": "admin", "scopeType": "employee", "targetId": "user-2"},
                {"permission": "admin", "scopeType": "employee", "targetId": "user-2"},
            ],
            [{"permission": "admin", "scopeType": "employee", "targetId": "user-2", "sortOrder": -1}],
        ]
        for items in cases:
            with self.subTest(items=items), patch.object(
                views,
                "get_auth_organization_snapshot",
                return_value=(self.departments, [*self.employees, inactive_employee], 11),
            ):
                response = views.permissions_collection(self.request(
                    "post",
                    "/api/task-management/permissions",
                    {"revision": "1", "orgRevision": "11", "items": items},
                ))
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.payload(response)["code"], "INVALID_PERMISSION_RULE")
            self.assertEqual(list(AppPermissionRule.objects.values_list("id", flat=True)), [original.id])
            self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 1)

    def test_auth_org_failure_is_reported_for_admin_endpoints_and_fails_closed_in_session(self):
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            side_effect=AuthOrgClientError("组织服务不可用", 503),
        ):
            response = views.permission_directory(self.request(
                "get",
                "/api/task-management/permissions/directory",
            ))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.payload(response)["code"], "AUTH_ORG_UNAVAILABLE")

        self.create_rule(
            scope_type=AppPermissionRule.SCOPE_DEPARTMENT,
            target_id="2",
            target_name="研发部",
        )
        with patch.object(
            permissions,
            "get_auth_user_department_scope",
            side_effect=AuthOrgClientError("组织服务不可用", 503),
        ):
            response = views.session(self.request(
                "get",
                "/api/task-management/session/",
                user_id="user-2",
                system_admin=False,
            ))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.payload(response)["canManageApp"])
        self.assertEqual(self.payload(response)["appPermission"], "")


@skipUnless(connection.vendor == "postgresql", "row-lock regression requires PostgreSQL")
class AppPermissionConcurrencyTests(TransactionTestCase):
    def request(self, method: str, payload: dict | None = None):
        factory = RequestFactory()
        if method == "get":
            request = factory.get("/api/task-management/permissions")
        else:
            request = factory.post(
                "/api/task-management/permissions",
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = "system-admin"
        request.auth_user_name = "system-admin"
        request.auth_actor_user_id = "system-admin"
        request.auth_actor_name = "system-admin"
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def test_get_rules_and_revision_are_one_locked_snapshot(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        AppPermissionRule.objects.create(
            permission="admin",
            scope_type="employee",
            target_id="old-admin",
            target_name="旧管理员",
        )
        departments = [{"deptId": 1, "name": "总部", "parentDeptId": None}]
        employees = [
            {
                "userId": "old-admin",
                "name": "旧管理员",
                "status": "在职",
                "accountStatus": "启用",
            },
            {
                "userId": "new-admin",
                "name": "新管理员",
                "status": "在职",
                "accountStatus": "启用",
            },
        ]
        post_payload = {
            "revision": "1",
            "orgRevision": "8",
            "items": [{
                "permission": "admin",
                "scopeType": "employee",
                "targetId": "new-admin",
                "targetName": "新管理员",
                "sortOrder": 0,
            }],
        }

        read_started = Event()
        release_read = Event()
        post_lock_attempted = Event()
        post_done = Event()
        responses = {}
        errors = []
        original_list = views.list_app_permission_rules
        original_lock = views._lock_configuration_revision

        def delayed_list():
            items = original_list()
            read_started.set()
            if not release_read.wait(5):
                raise TimeoutError("permission snapshot read was not released")
            return items

        def observed_lock(payload):
            post_lock_attempted.set()
            return original_lock(payload)

        def run_get():
            close_old_connections()
            try:
                responses["get"] = views.permissions_collection(self.request("get"))
            except BaseException as exc:
                errors.append(exc)
            finally:
                # Worker-local persistent connections otherwise survive the
                # thread and prevent PostgreSQL from dropping the test DB.
                connections.close_all()

        def run_post():
            close_old_connections()
            try:
                responses["post"] = views.permissions_collection(self.request("post", post_payload))
            except BaseException as exc:
                errors.append(exc)
            finally:
                post_done.set()
                connections.close_all()

        get_thread = Thread(target=run_get)
        post_thread = Thread(target=run_post)
        post_started = False
        with (
            patch.object(views, "list_app_permission_rules", side_effect=delayed_list),
            patch.object(views, "_lock_configuration_revision", side_effect=observed_lock),
            patch.object(
                views,
                "get_auth_organization_snapshot",
                return_value=(departments, employees, 8),
            ),
        ):
            get_thread.start()
            read_reached = read_started.wait(5)
            if read_reached:
                post_thread.start()
                post_started = True
            lock_reached = post_lock_attempted.wait(5) if post_started else False
            post_completed_before_release = post_done.wait(1) if lock_reached else False
            release_read.set()
            get_thread.join(5)
            if post_started:
                post_thread.join(5)

        self.assertTrue(read_reached)
        self.assertTrue(lock_reached)
        self.assertFalse(post_completed_before_release)
        self.assertFalse(get_thread.is_alive())
        self.assertFalse(post_thread.is_alive())
        self.assertEqual(errors, [])

        get_data = json.loads(responses["get"].content)
        post_data = json.loads(responses["post"].content)
        self.assertEqual(get_data["revision"], "1")
        self.assertEqual([item["targetId"] for item in get_data["items"]], ["old-admin"])
        self.assertEqual(responses["post"].status_code, 200)
        self.assertEqual(post_data["revision"], "2")
        self.assertEqual(
            list(AppPermissionRule.objects.values_list("target_id", flat=True)),
            ["new-admin"],
        )


class AppOrgClientTests(TestCase):
    def test_user_department_scope_includes_department_ancestors(self):
        with patch.object(org_client, "_post", return_value={
            "ok": True,
            "orgRevision": 9,
            "items": [{
                "userId": "user-1",
                "found": True,
                "matchesFilters": True,
                "departmentIds": [2],
                "departments": [{
                    "deptId": 2,
                    "departmentPath": [{"deptId": 1}, {"deptId": 2}],
                }],
            }],
        }) as post:
            scope = org_client.get_auth_user_department_scope("user-1")

        self.assertEqual(scope["directDepartmentIds"], {"2"})
        self.assertEqual(scope["ancestorDepartmentIds"], {"1", "2"})
        self.assertEqual(scope["orgRevision"], 9)
        post.assert_called_once_with("users/departments", {
            "userIds": ["user-1"],
            "status": "active",
            "accountStatus": "enabled",
            "includeDepartmentPath": True,
            "includeEmployeeProfiles": False,
        })

    def test_snapshot_retries_when_auth_revision_changes(self):
        departments = [{"deptId": 1, "name": "总部"}]
        employees = [{"userId": "user-1", "status": "在职", "accountStatus": "启用"}]
        with patch.object(org_client, "_search_all", side_effect=[
            (departments, 7),
            AuthOrgRevisionChanged("changed", 409),
            (departments, 8),
            (employees, 8),
        ]) as search_all:
            result = org_client.get_auth_organization_snapshot()

        self.assertEqual(result, (departments, employees, 8))
        self.assertEqual(search_all.call_count, 4)

    def test_snapshot_rejects_malformed_pagination_total(self):
        with patch.object(
            org_client,
            "_post",
            return_value={
                "ok": True,
                "orgRevision": 0,
                "items": [],
                "total": "not-a-number",
            },
        ):
            with self.assertRaises(AuthOrgClientError) as raised:
                org_client._search_all("departments/search", {})

        self.assertEqual(raised.exception.status_code, 503)


class TaskDomainTests(TestCase):
    """Regression coverage for the task workspace's local domain rules.

    Auth is deliberately represented by an injected, immutable snapshot here;
    these tests exercise task authorization and persistence without requiring a
    running Auth service.
    """

    employees = [
        {
            "userId": "admin-1",
            "name": "公司负责人",
            "rawName": "公司负责人",
            "status": "在职",
            "accountStatus": "启用",
        },
        {
            "userId": "manager-1",
            "name": "部门负责人",
            "rawName": "部门负责人",
            "status": "在职",
            "accountStatus": "启用",
        },
        {
            "userId": "member-1",
            "name": "部门成员",
            "rawName": "部门成员",
            "status": "在职",
            "accountStatus": "启用",
        },
        {
            "userId": "other-1",
            "name": "其他成员",
            "rawName": "其他成员",
            "status": "在职",
            "accountStatus": "启用",
        },
        {
            "userId": "inactive-1",
            "name": "离职人员",
            "rawName": "离职人员",
            "status": "离职",
            "accountStatus": "停用",
        },
    ]

    def setUp(self):
        self.factory = RequestFactory()
        self._auth_department_fixture_sequence = 2
        self.workspace = TaskWorkspace.objects.create(
            key="default",
            name="测试任务空间",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        self.department = TaskDepartment.objects.create(
            name="研发部",
            auth_department_id=1,
            directory_source=TaskDepartment.DIRECTORY_DINGTALK,
            is_selectable=True,
            manager_user_id="manager-1",
            manager_name="部门负责人",
            updated_by="auth-directory",
        )
        TaskDepartmentMember.objects.bulk_create([
            TaskDepartmentMember(
                department=self.department,
                user_id="manager-1",
                user_name="部门负责人",
                role="主管",
            ),
            TaskDepartmentMember(
                department=self.department,
                user_id="member-1",
                user_name="部门成员",
            ),
        ])
        # App administrators are explicit configuration.  The workspace owner
        # is only business metadata and must not silently grant this permission.
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="admin-1",
            target_name="公司负责人",
        )

    def make_auth_department(
        self,
        name: str,
        *,
        manager_user_id: str = "",
        manager_name: str = "",
        member_ids=(),
        parent: TaskDepartment | None = None,
    ) -> TaskDepartment:
        sequence = self._auth_department_fixture_sequence
        self._auth_department_fixture_sequence += 1
        department = TaskDepartment.objects.create(
            name=name,
            auth_department_id=sequence,
            directory_source=TaskDepartment.DIRECTORY_DINGTALK,
            is_selectable=True,
            manager_user_id=manager_user_id,
            manager_name=manager_name,
            parent=parent,
            sort_order=sequence - 1,
            updated_by="auth-directory",
        )
        ordered_member_ids = list(dict.fromkeys([
            *([manager_user_id] if manager_user_id else []),
            *member_ids,
        ]))
        names = {
            row["userId"]: row.get("name") or row["userId"]
            for row in self.employees
        }
        TaskDepartmentMember.objects.bulk_create([
            TaskDepartmentMember(
                department=department,
                user_id=user_id,
                user_name=names.get(user_id, user_id),
                role="主管" if user_id == manager_user_id else "成员",
            )
            for user_id in ordered_member_ids
        ])
        return department

    def auth_organization_snapshot(self):
        departments = list(
            TaskDepartment.objects.filter(
                directory_source=TaskDepartment.DIRECTORY_DINGTALK,
                auth_department_id__isnull=False,
                is_active=True,
                is_selectable=True,
            ).select_related("parent").order_by("sort_order", "id")
        )
        department_rows = [
            {
                "deptId": department.auth_department_id,
                "name": department.name,
                "parentDeptId": (
                    department.parent.auth_department_id
                    if department.parent_id and department.parent
                    else None
                ),
                "managerUserId": department.manager_user_id,
                "managerUserIds": (
                    [department.manager_user_id]
                    if department.manager_user_id
                    else []
                ),
                "sortOrder": department.sort_order,
            }
            for department in departments
        ]
        memberships: dict[str, list[dict]] = {}
        for membership in TaskDepartmentMember.objects.filter(
            department__in=departments,
        ).select_related("department"):
            memberships.setdefault(membership.user_id, []).append({
                "deptId": membership.department.auth_department_id,
                "name": membership.department.name,
            })
        employees = [
            {**row, "departments": memberships.get(row["userId"], [])}
            for row in self.employees
        ]
        return department_rows, employees, 17

    def request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        user_id: str = "admin-1",
        system_admin: bool = False,
        proxy: bool = False,
        include_write_context: bool = True,
    ):
        normalized_method = method.lower()
        submitted_payload = dict(payload or {})
        if normalized_method != "get" and include_write_context:
            current_workspace_revision = TaskWorkspace.objects.only("revision").get(
                pk=self.workspace.pk,
            ).revision
            submitted_payload.setdefault("revision", str(current_workspace_revision))
            submitted_payload.setdefault("orgRevision", "17")
            if "/tasks/" in path:
                task_id = path.split("/tasks/", 1)[1].split("/", 1)[0]
                if task_id.isdigit():
                    task_version = TaskItem.objects.filter(pk=int(task_id)).values_list(
                        "version",
                        flat=True,
                    ).first()
                    if task_version is not None:
                        submitted_payload.setdefault("version", str(task_version))
        body = json.dumps(submitted_payload, ensure_ascii=False)
        if normalized_method == "get":
            request = self.factory.get(path)
        elif normalized_method == "patch":
            request = self.factory.patch(path, data=body, content_type="application/json")
        elif normalized_method == "delete":
            if submitted_payload:
                request = self.factory.delete(path, data=body, content_type="application/json")
            else:
                request = self.factory.delete(path)
        elif normalized_method == "put":
            request = self.factory.put(path, data=body, content_type="application/json")
        else:
            request = self.factory.post(path, data=body, content_type="application/json")
        request.auth_user_id = user_id
        request.auth_user_name = next(
            (
                row["name"]
                for row in self.employees
                if row.get("userId") == user_id
            ),
            user_id,
        )
        request.auth_actor_user_id = "actor-1" if proxy else user_id
        request.auth_actor_name = "代理操作人" if proxy else request.auth_user_name
        request.auth_is_proxy = proxy
        request.auth_can_use_system_admin = system_admin
        request.task_org_snapshot = self.auth_organization_snapshot()
        return request

    def attachment_upload_request(
        self,
        task: TaskItem,
        uploads,
        *,
        user_id: str = "admin-1",
        revision: str | None = None,
        version: str | None = None,
    ):
        current_workspace_revision = TaskWorkspace.objects.only("revision").get(
            pk=self.workspace.pk,
        ).revision
        current_task_version = TaskItem.objects.only("version").get(pk=task.pk).version
        upload_values = uploads if isinstance(uploads, list) else [uploads]
        request = self.factory.post(
            f"/api/task-management/tasks/{task.pk}/attachments",
            data={
                "revision": str(current_workspace_revision) if revision is None else revision,
                "version": str(current_task_version) if version is None else version,
                "orgRevision": "17",
                "files": upload_values,
            },
        )
        request.auth_user_id = user_id
        request.auth_user_name = next(
            (
                row["name"]
                for row in self.employees
                if row.get("userId") == user_id
            ),
            user_id,
        )
        request.auth_actor_user_id = user_id
        request.auth_actor_name = request.auth_user_name
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        request.task_org_snapshot = self.auth_organization_snapshot()
        return request

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))

    def make_task(
        self,
        content: str,
        *,
        origin_scope: str = TaskItem.ORIGIN_COMPANY,
        origin_user_id: str = "admin-1",
        origin_department: TaskDepartment | None = None,
        tree_scope: str = TaskItem.ORIGIN_COMPANY,
        tree_department: TaskDepartment | None = None,
        tree_user_id: str = "",
        recipient_type: str = TaskRecipient.TYPE_EMPLOYEE,
        recipient_id: str = "member-1",
        completion_confirmation_required: bool = True,
        personal_work_owner_id: str = "",
        assignee_user_id: str = "",
    ) -> TaskItem:
        # Existing workflow fixtures explicitly exercise the confirmation mode;
        # creation-default coverage goes through the production API below.
        task = TaskItem.objects.create(
            content=content,
            personal_work_owner_id=personal_work_owner_id,
            assignee_user_id=assignee_user_id,
            completion_confirmation_required=completion_confirmation_required,
            origin_scope=origin_scope,
            origin_department=origin_department,
            tree_scope=tree_scope,
            tree_department=tree_department,
            tree_user_id=tree_user_id,
            origin_user_id=origin_user_id,
            origin_user_name=origin_user_id,
            created_by_user_id=origin_user_id,
            created_by_name=origin_user_id,
        )
        TaskRecipient.objects.create(
            task=task,
            recipient_type=recipient_type,
            department=(
                origin_department
                if recipient_type == TaskRecipient.TYPE_DEPARTMENT and origin_department is not None
                else (
                    TaskDepartment.objects.filter(pk=recipient_id, is_active=True).first()
                    if recipient_type == TaskRecipient.TYPE_DEPARTMENT
                    else None
                )
            ),
            target_id=recipient_id,
            target_name=recipient_id,
        )
        return task

    def place_task_fixtures(self, *tasks: TaskItem) -> dict[int, TaskTreeNode]:
        """Materialize the intended placements of older projection fixtures.

        Keep this opt-in: node-contract tests construct multiple occurrences
        themselves and must not gain an implicit extra node from make_task.
        """
        nodes: dict[int, TaskTreeNode] = {}

        def place(task):
            if task.pk in nodes:
                return nodes[task.pk]
            task.refresh_from_db()
            parent_node = place(task.parent) if task.parent_id else None
            node = TaskTreeNode.objects.create(
                task=task,
                parent_node=parent_node,
                category=task.category,
                tree_scope=task.tree_scope,
                tree_department=task.tree_department,
                tree_user_id=task.tree_user_id,
                sort_order=task.sort_order,
            )
            nodes[task.pk] = node
            return node

        for task in tasks:
            place(task)
        return nodes

    def process_task(
        self,
        task: TaskItem,
        action: str,
        *,
        content: str | None = None,
        user_id: str = "member-1",
        expected_stage: str | None = None,
        extra: dict | None = None,
    ):
        task.refresh_from_db()
        payload = {
            "action": action,
            "contentHtml": "<p>处理说明</p>" if content is None else content,
            "expectedWorkflowStage": expected_stage or task.workflow_stage,
        }
        payload.update(extra or {})
        return task_views.task_process_records(
            self.request(
                "post",
                f"/api/task-management/tasks/{task.pk}/process-records",
                payload,
                user_id=user_id,
            ),
            task.pk,
        )

    def accept_task(self, task, *, user_id="member-1"):
        """Seed accepted state for legacy workflow tests; document API has its own suite."""
        from django.db import transaction
        from .pool_acceptance import accept
        task.refresh_from_db()
        due = (task.start_date or task_views.timezone.localdate()) + timedelta(days=10)
        request = self.request("post", "/fixture-acceptance", {}, user_id=user_id)
        with transaction.atomic():
            accept(request, task, {"estimatedCompletionDate": due.isoformat(), "contentHtml": (
                "<p>等待前置工作，申请延期</p>"
                if task.estimated_completion_date and due > task.estimated_completion_date else "")})
            task_views.bump_workspace_revision(self.workspace, actor_id=user_id)
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")
        self.workspace.refresh_from_db()

    def make_category(
        self,
        name: str,
        *,
        parent: TaskCategory | None = None,
        level: str | None = None,
        scope_type: str = TaskCategoryPermission.SCOPE_EMPLOYEE,
        target_id: str = "member-1",
        tree_scope: str = TaskCategory.TREE_COMPANY,
        tree_department: TaskDepartment | None = None,
        tree_user_id: str = "",
    ) -> TaskCategory:
        category = TaskCategory.objects.create(
            name=name,
            parent=parent,
            tree_scope=tree_scope,
            tree_department=tree_department,
            tree_user_id=tree_user_id,
        )
        if level:
            TaskCategoryPermission.objects.create(
                category=category,
                permission_level=level,
                scope_type=scope_type,
                target_id=target_id,
                target_name=(
                    self.department.name
                    if scope_type == TaskCategoryPermission.SCOPE_DEPARTMENT
                    else target_id
                ),
            )
        return category

    def test_tasks_collection_get_includes_workspace_and_org_revisions(self):
        response = task_views.tasks_collection(
            self.request("get", "/api/task-management/tasks", user_id="member-1"),
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["revision"], str(self.workspace.revision))
        self.assertEqual(data["orgRevision"], 17)
        self.assertEqual(data["count"], len(data["items"]))
        self.assertEqual(data["items"], data["tasks"])

    def test_tasks_collection_respects_requested_personal_tree(self):
        own_task = self.make_task("当前个人树任务", origin_user_id="admin-1")
        other_task = self.make_task("目标个人树任务", origin_user_id="other-1")
        TaskTreeNode.objects.create(
            task=own_task,
            tree_scope=TaskTreeNode.TREE_PERSON,
            tree_user_id="admin-1",
        )
        other_node = TaskTreeNode.objects.create(
            task=other_task,
            tree_scope=TaskTreeNode.TREE_PERSON,
            tree_user_id="other-1",
        )

        for query_key in ("userId", "treeUserId"):
            with self.subTest(query_key=query_key):
                response = task_views.tasks_collection(self.request(
                    "get",
                    f"/api/task-management/tasks?view=person&{query_key}=other-1",
                ))
                self.assertEqual(response.status_code, 200, self.payload(response))
                data = self.payload(response)
                self.assertEqual(data["treeUserId"], "other-1")
                self.assertEqual(data["userId"], "other-1")
                self.assertEqual([row["id"] for row in data["tasks"]], [str(other_task.pk)])
                self.assertEqual([row["id"] for row in data["nodes"]], [str(other_node.pk)])

        denied = task_views.tasks_collection(self.request(
            "get",
            "/api/task-management/tasks?view=person&userId=other-1",
            user_id="manager-1",
        ))
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        self.assertEqual(self.payload(denied)["code"], "PERSON_VIEW_FORBIDDEN")

    def test_department_initiator_loses_management_after_leaving_source_department(self):
        task = self.make_task(
            "部门发起任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_user_id="member-1",
            origin_department=self.department,
            recipient_id="other-1",
        )
        TaskDepartmentMember.objects.filter(
            department=self.department,
            user_id="member-1",
        ).delete()
        request = self.request("get", "/api/task-management/tasks", user_id="member-1")

        self.assertFalse(task_permissions.can_view_task(request, task, self.workspace))
        self.assertFalse(task_permissions.can_edit_task(request, task, self.workspace))

        response = task_views.task_item(self.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}",
            {"content": "离开部门后继续维护任务"},
            user_id="member-1",
        ), task.pk)
        self.assertEqual(response.status_code, 403, self.payload(response))
        task.refresh_from_db()
        self.assertEqual(task.content, "部门发起任务")

    def test_all_task_domain_writes_require_workspace_revision(self):
        task = self.make_task("版本校验任务")
        parent = self.make_task("版本校验父任务")
        tag = TaskTag.objects.create(
            name="版本校验标签",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        cases = [
            (
                "task create",
                lambda: task_views.tasks_collection(self.request(
                    "post",
                    "/api/task-management/tasks",
                    {
                        "content": "缺少工作区版本的新任务",
                        "originScope": TaskItem.ORIGIN_COMPANY,
                        "orgRevision": "17",
                        "recipients": [{"type": "employee", "id": "member-1"}],
                    },
                    include_write_context=False,
                )),
            ),
            (
                "task patch",
                lambda: task_views.task_item(self.request(
                    "patch",
                    f"/api/task-management/tasks/{task.pk}",
                    {"content": "不应更新", "version": str(task.version)},
                    include_write_context=False,
                ), task.pk),
            ),
            (
                "task delete",
                lambda: task_views.task_item(self.request(
                    "delete",
                    f"/api/task-management/tasks/{task.pk}",
                    {"version": str(task.version)},
                    include_write_context=False,
                ), task.pk),
            ),
            (
                "task move",
                lambda: task_views.task_move(self.request(
                    "post",
                    f"/api/task-management/tasks/{task.pk}/move",
                    {"parentId": str(parent.pk), "version": str(task.version)},
                    include_write_context=False,
                ), task.pk),
            ),
            (
                "tag create",
                lambda: task_views.tags_collection(self.request(
                    "post",
                    "/api/task-management/settings/tags",
                    {"name": "不应创建的标签", "orgRevision": "17"},
                    include_write_context=False,
                )),
            ),
            (
                "tag patch",
                lambda: task_views.tag_item(self.request(
                    "patch",
                    f"/api/task-management/settings/tags/{tag.pk}",
                    {"name": "不应更新的标签"},
                    include_write_context=False,
                ), tag.pk),
            ),
            (
                "tag delete",
                lambda: task_views.tag_item(self.request(
                    "delete",
                    f"/api/task-management/settings/tags/{tag.pk}",
                    {},
                    include_write_context=False,
                ), tag.pk),
            ),
            (
                "tag permissions",
                lambda: task_views.tag_permissions(self.request(
                    "post",
                    f"/api/task-management/settings/tags/{tag.pk}/permissions",
                    {"orgRevision": "17", "managers": []},
                    include_write_context=False,
                ), tag.pk),
            ),
        ]

        for label, invoke in cases:
            with self.subTest(label=label):
                response = invoke()
                self.assertEqual(response.status_code, 409, self.payload(response))
                self.assertEqual(
                    self.payload(response)["code"],
                    "WORKSPACE_REVISION_REQUIRED",
                )

    def test_task_patch_delete_and_move_require_task_version(self):
        task = self.make_task("必须携带任务版本")
        parent = self.make_task("任务版本移动目标")
        revision = str(self.workspace.revision)
        cases = [
            task_views.task_item(
                self.request(
                    "patch",
                    f"/api/task-management/tasks/{task.pk}",
                    {
                        "revision": revision,
                        "orgRevision": "17",
                        "content": "不应更新",
                    },
                    include_write_context=False,
                ),
                task.pk,
            ),
            task_views.task_item(
                self.request(
                    "delete",
                    f"/api/task-management/tasks/{task.pk}",
                    {"revision": revision, "orgRevision": "17"},
                    include_write_context=False,
                ),
                task.pk,
            ),
            task_views.task_move(
                self.request(
                    "post",
                    f"/api/task-management/tasks/{task.pk}/move",
                    {
                        "revision": revision,
                        "orgRevision": "17",
                        "parentId": str(parent.pk),
                    },
                    include_write_context=False,
                ),
                task.pk,
            ),
        ]

        for response in cases:
            self.assertEqual(response.status_code, 409, self.payload(response))
            self.assertEqual(self.payload(response)["code"], "TASK_VERSION_REQUIRED")

    def test_auth_directory_writes_require_org_revision(self):
        task = self.make_task("组织版本校验任务")
        tag = TaskTag.objects.create(
            name="组织版本校验标签",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        revision = str(self.workspace.revision)
        cases = [
            task_views.tasks_collection(self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "revision": revision,
                    "content": "缺少组织版本的新任务",
                    "originScope": TaskItem.ORIGIN_COMPANY,
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
                include_write_context=False,
            )),
            task_views.task_item(
                self.request(
                    "patch",
                    f"/api/task-management/tasks/{task.pk}",
                    {
                        "revision": revision,
                        "version": str(task.version),
                        "recipients": [{"type": "employee", "id": "other-1"}],
                    },
                    include_write_context=False,
                ),
                task.pk,
            ),
            task_views.task_item(
                self.request(
                    "patch",
                    f"/api/task-management/tasks/{task.pk}",
                    {
                        "revision": revision,
                        "version": str(task.version),
                        "assigneeUserId": "other-1",
                    },
                    include_write_context=False,
                ),
                task.pk,
            ),
            task_views.tags_collection(self.request(
                "post",
                "/api/task-management/settings/tags",
                {"revision": revision, "name": "缺少组织版本的新标签"},
                include_write_context=False,
            )),
            task_views.tag_permissions(
                self.request(
                    "post",
                    f"/api/task-management/settings/tags/{tag.pk}/permissions",
                    {"revision": revision, "managers": []},
                    include_write_context=False,
                ),
                tag.pk,
            ),
        ]

        for response in cases:
            self.assertEqual(response.status_code, 409, self.payload(response))
            self.assertEqual(self.payload(response)["code"], "ORG_REVISION_REQUIRED")

    def test_workspace_and_settings_get_fail_when_auth_org_is_unavailable(self):
        error = AuthOrgClientError("组织服务不可用", 503)
        with patch.object(task_views, "_org_snapshot", side_effect=error):
            responses = [
                task_views.workspace(self.request("get", "/api/task-management/workspace")),
                task_views.tasks_collection(self.request("get", "/api/task-management/tasks")),
                task_views.departments_collection(self.request(
                    "get",
                    "/api/task-management/settings/departments",
                )),
                task_views.tags_collection(self.request(
                    "get",
                    "/api/task-management/settings/tags",
                )),
            ]

        for response in responses:
            self.assertEqual(response.status_code, 503, self.payload(response))
            self.assertEqual(self.payload(response)["code"], "AUTH_ORG_UNAVAILABLE")

    def test_company_department_and_person_views_follow_source_and_assignee_scope(self):
        company_task = self.make_task("公司发给成员", assignee_user_id="member-1")
        colleague_task = self.make_task("公司发给同部门同事", recipient_id="manager-1")
        department_task = self.make_task(
            "公司发给部门",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=self.department,
            recipient_id="member-1",
        )
        personal_task = self.make_task(
            "其他人发给成员",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="other-1",
        )
        private_task = self.make_task(
            "发给其他人",
            assignee_user_id="other-1",
            recipient_id="other-1",
        )
        self.place_task_fixtures(company_task, colleague_task, department_task, personal_task, private_task)

        member_request = self.request("get", "/api/task-management/workspace", user_id="member-1")
        visible = {
            task.pk
            for task in (company_task, colleague_task, department_task, personal_task, private_task)
            if task_permissions.can_view_task(member_request, task, self.workspace)
        }
        self.assertEqual(visible, {company_task.pk, department_task.pk, personal_task.pk})

        person_view = task_permissions.tasks_for_view(
            [company_task, colleague_task, department_task, personal_task, private_task],
            member_request,
            "person",
            workspace=self.workspace,
        )
        self.assertEqual({task.pk for task in person_view}, {company_task.pk, department_task.pk, personal_task.pk})

        department_view = task_permissions.tasks_for_view(
            [company_task, colleague_task, department_task, personal_task, private_task],
            member_request,
            "department",
            department_id=self.department.pk,
            workspace=self.workspace,
        )
        self.assertEqual(
            {task.pk for task in department_view},
            {department_task.pk},
        )

        # Employee recipients are point-to-point. They must not fan out to a
        # department tree merely because the recipient belongs to it.
        department_projection = task_permissions.tasks_for_view(
            [company_task, colleague_task, department_task, personal_task, private_task],
            member_request,
            "department",
            workspace=self.workspace,
        )
        self.assertEqual(
            {task.pk for task in department_projection},
            {department_task.pk},
        )

        all_projection = task_permissions.tasks_for_view(
            [company_task, colleague_task, department_task, personal_task, private_task],
            member_request,
            "all",
            workspace=self.workspace,
        )
        self.assertEqual(
            {task.pk for task in all_projection},
            {company_task.pk, department_task.pk, personal_task.pk},
        )

        # ``view=all`` serves the collection. Its scope labels describe the
        # physical occurrence tree, not every view that could project it.
        workspace_payload = self.payload(task_views.workspace(member_request))
        self.assertEqual(
            {int(row["id"]) for row in workspace_payload["tasks"]},
            {company_task.pk, department_task.pk, personal_task.pk},
        )
        view_scopes = {
            int(row["id"]): row["viewScopes"]
            for row in workspace_payload["tasks"]
        }
        self.assertEqual(view_scopes[company_task.pk], ["company"])
        self.assertEqual(view_scopes[department_task.pk], ["department"])
        self.assertEqual(view_scopes[personal_task.pk], ["personal"])

        company_view = task_permissions.tasks_for_view(
            [company_task, colleague_task, department_task, personal_task, private_task],
            member_request,
            "company",
            workspace=self.workspace,
        )
        self.assertEqual({task.pk for task in company_view}, {company_task.pk})

        # Administrators can now manage all enabled department roots.
        admin_department_view = task_permissions.tasks_for_view(
            [company_task, colleague_task, department_task, personal_task, private_task],
            self.request("get", "/api/task-management/workspace"),
            "department",
            workspace=self.workspace,
        )
        self.assertEqual(
            {task.pk for task in admin_department_view},
            {department_task.pk},
        )

        outsider_request = self.request("get", "/api/task-management/workspace", user_id="other-1")
        self.assertTrue(task_permissions.can_view_task(outsider_request, private_task, self.workspace))
        self.assertFalse(task_permissions.can_view_task(outsider_request, company_task, self.workspace))

        other_department = self.make_auth_department(
            "其他任务部门",
            member_ids=("other-1",),
        )
        other_department_task = self.make_task(
            "公司发给其他部门",
            recipient_id="other-1",
        )
        unauthorized_projection = task_permissions.tasks_for_view(
            [other_department_task],
            member_request,
            "all",
            department_id=other_department.pk,
            workspace=self.workspace,
        )
        self.assertEqual(unauthorized_projection, [])

    def test_department_recipient_does_not_bypass_company_source_permission(self):
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "公司发给研发部",
                    "originScope": TaskItem.ORIGIN_COMPANY,
                    "recipients": [{
                        "type": TaskRecipient.TYPE_DEPARTMENT,
                        "id": str(self.department.pk),
                    }],
                },
            ),
        )
        self.assertEqual(response.status_code, 201, self.payload(response))
        task = TaskItem.objects.prefetch_related("recipients").get(content="公司发给研发部")

        member_request = self.request(
            "get",
            "/api/task-management/workspace",
            user_id="member-1",
        )
        self.assertFalse(task_permissions.can_view_task(member_request, task, self.workspace))
        self.assertEqual(
            task_permissions.task_view_scopes(task, member_request, self.workspace),
            {"department"},
        )

        outsider_request = self.request(
            "get",
            "/api/task-management/workspace",
            user_id="other-1",
        )
        self.assertFalse(task_permissions.can_view_task(outsider_request, task, self.workspace))
        self.assertEqual(
            task_permissions.tasks_for_view(
                [task],
                outsider_request,
                "all",
                workspace=self.workspace,
            ),
            [],
        )

    def test_task_create_persists_assignee_and_dates_from_canonical_sources(self):
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "带负责人和日期的任务",
                    "originScope": TaskItem.ORIGIN_PERSON,
                    "treeScope": "person", "treeUserId": "admin-1",
                    "assigneeUserId": "member-1",
                    "assigneeUserName": "不可信姓名",
                    "startDate": "2026-09-20",
                    "estimatedCompletionDate": "2026-09-30",
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
            ),
        )

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["item"]["assigneeUserId"], "member-1")
        self.assertEqual(data["item"]["assigneeUserName"], "部门成员")
        self.assertEqual(data["item"]["assigneeUserIds"], ["member-1"])
        self.assertEqual(data["item"]["assigneeUserNames"], ["部门成员"])
        self.assertEqual(data["item"]["startDate"], "2026-09-20")
        self.assertEqual(data["item"]["estimatedCompletionDate"], "2026-09-30")
        self.assertNotIn("dueDate", data["item"])
        task = TaskItem.objects.get(content="带负责人和日期的任务")
        self.assertEqual(task.assignee_user_id, "member-1")
        self.assertEqual(task.assignee_user_name, "部门成员")
        self.assertEqual(task.start_date, date(2026, 9, 20))
        self.assertEqual(task.estimated_completion_date, date(2026, 9, 30))
        self.assertEqual(
            list(task.assignees.values_list("user_id", "user_name", "sort_order")),
            [("member-1", "部门成员", 0)],
        )

    def test_company_task_create_defaults_start_but_leaves_assignee_and_estimated_date_empty(self):
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "使用创建默认值的任务",
                    "originScope": TaskItem.ORIGIN_COMPANY,
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
            ),
        )

        self.assertEqual(response.status_code, 201, self.payload(response))
        item = self.payload(response)["item"]
        task = TaskItem.objects.get(content="使用创建默认值的任务")
        created_date = task_views.timezone.localtime(task.created_at).date()
        self.assertEqual(item["startDate"], created_date.isoformat())
        self.assertEqual(item["estimatedCompletionDate"], "")
        self.assertNotIn("dueDate", item)
        self.assertEqual(item["assigneeUserIds"], [])
        self.assertEqual(item["assigneeUserId"], "")
        self.assertEqual(task.assignee_user_id, "")
        self.assertEqual(task.assignee_user_name, "")
        self.assertEqual(task.start_date, created_date)
        self.assertIsNone(task.estimated_completion_date)
        self.assertIsNone(TaskItem().estimated_completion_date)
        self.assertFalse(TaskItem().completion_confirmation_required)
        self.assertFalse(task.completion_confirmation_required)
        self.assertFalse(item["completionConfirmationRequired"])
        self.assertEqual(
            list(task.assignees.values_list("user_id", "user_name")),
            [],
        )

    def test_new_task_assignee_defaults_follow_destination_tree_and_keep_explicit_choices(self):
        for scope in ("company", "department", "person"):
            namespace = {"treeScope": scope, "parentNodeId": None}
            if scope == "department":
                namespace["treeDepartmentId"] = str(self.department.pk)
            elif scope == "person":
                namespace["treeUserId"] = "admin-1"
            for fields, expected in (
                ({}, ["admin-1"] if scope == "person" else []),
                ({"assigneeUserIds": ["member-1"]}, ["member-1"]),
                ({"assigneeUserIds": []}, []),
            ):
                with self.subTest(scope=scope, fields=fields):
                    response = task_views.tasks_collection(self.request("post", "/tasks", {
                        "content": "按视图设置默认负责人", "originScope": "person",
                        "recipients": [{"type": "employee", "id": "admin-1"}],
                        **namespace, **fields,
                    }))
                    if scope == "company" and fields.get("assigneeUserIds"):
                        self.assertEqual(response.status_code, 400, self.payload(response))
                        self.assertEqual(self.payload(response)["code"], "COMPANY_ASSIGNMENT_REQUIRES_DEPARTMENT")
                        continue
                    self.assertEqual(response.status_code, 201, self.payload(response))
                    item = self.payload(response)["item"]
                    self.assertEqual(item["assigneeUserIds"], expected)
                    task = TaskItem.objects.get(pk=item["id"])
                    self.assertEqual(list(task.assignees.values_list("user_id", flat=True)), expected)
                    self.assertEqual(task.assignee_user_id, expected[0] if expected else "")

            label = task_views.tasks_collection(self.request("post", "/tasks", {
                "content": "首次启用任务字段", "displayType": "label", "originScope": "person", **namespace,
            }))
            self.assertEqual(label.status_code, 201, self.payload(label))
            node = TaskTreeNode.objects.get(pk=self.payload(label)["node"]["id"])
            converted = task_views.task_node_presentation(self.request("patch", f"/task-nodes/{node.pk}/presentation", {
                "displayType": "task", "nodeVersion": node.version,
            }), node.pk)
            self.assertEqual(converted.status_code, 200, self.payload(converted))
            node.refresh_from_db()
            node.task.refresh_from_db()
            self.assertEqual(node.task.assignee_user_id, "admin-1" if scope == "person" else "")

    def test_task_create_deduplicates_single_assignee_and_canonicalizes_name(self):
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "单人负责的任务",
                    "originScope": TaskItem.ORIGIN_PERSON,
                    "treeScope": "person", "treeUserId": "admin-1",
                    "assignees": [
                        {"userId": "other-1", "name": "伪造姓名"},
                        {"id": "other-1"},
                    ],
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
            ),
        )

        self.assertEqual(response.status_code, 201, self.payload(response))
        item = self.payload(response)["item"]
        self.assertEqual(item["assigneeUserIds"], ["other-1"])
        self.assertEqual(item["assigneeUserNames"], ["其他成员"])
        self.assertEqual(item["assigneeUserId"], "other-1")
        self.assertEqual(item["assigneeUserName"], "其他成员")
        self.assertEqual(
            [(row["id"], row["name"]) for row in item["assignees"]],
            [("other-1", "其他成员")],
        )
        task = TaskItem.objects.get(content="单人负责的任务")
        self.assertEqual(task.assignee_user_id, "other-1")
        self.assertEqual(task.assignee_user_name, "其他成员")
        self.assertEqual(
            list(task.assignees.values_list("user_id", "user_name", "sort_order")),
            [
                ("other-1", "其他成员", 0),
            ],
        )

    def test_task_create_rejects_invalid_assignee_and_non_iso_dates(self):
        cases = [
            ({"assigneeUserId": "missing-user"}, "ASSIGNEE_NOT_FOUND"),
            ({"assigneeUserId": "inactive-1"}, "ASSIGNEE_NOT_FOUND"),
            ({"assigneeUserId": "x" * 65}, "ASSIGNEE_NOT_FOUND"),
            ({"assignees": ["member-1", "inactive-1"]}, "ASSIGNEE_NOT_FOUND"),
            ({"assignees": "member-1"}, "INVALID_ASSIGNEE"),
            ({"startDate": "2026/09/30"}, "INVALID_START_DATE"),
            ({"startDate": "2026-9-30"}, "INVALID_START_DATE"),
            ({"estimatedCompletionDate": "20260930"}, "INVALID_ESTIMATED_COMPLETION_DATE"),
            ({"estimatedCompletionDate": "2026-02-30"}, "INVALID_ESTIMATED_COMPLETION_DATE"),
            ({"estimatedCompletionDate": "2026-09-30T12:00:00"}, "INVALID_ESTIMATED_COMPLETION_DATE"),
        ]
        original_revision = self.workspace.revision

        for index, (fields, code) in enumerate(cases):
            content = f"无效负责人或日期 {index}"
            with self.subTest(fields=fields):
                response = task_views.tasks_collection(
                    self.request(
                        "post",
                        "/api/task-management/tasks",
                        {
                            "content": content,
                            "originScope": TaskItem.ORIGIN_COMPANY,
                            "recipients": [{"type": "employee", "id": "member-1"}],
                            **fields,
                        },
                    ),
                )
                self.assertEqual(response.status_code, 400, self.payload(response))
                self.assertEqual(self.payload(response)["code"], code)
                self.assertFalse(TaskItem.objects.filter(content=content).exists())

        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.revision, original_revision)

    def test_context_parent_keeps_tree_link_but_rejects_child_creation(self):
        shared_parent = self.make_task(
            "同部门共享父任务",
            recipient_id="manager-1",
        )
        direct_child = self.make_task(
            "同部门直接子任务",
            assignee_user_id="member-1",
            recipient_id="member-1",
        )
        direct_child.parent = shared_parent
        direct_child.save(update_fields=["parent"])
        fixture_nodes = self.place_task_fixtures(shared_parent, direct_child)

        member_request = self.request(
            "get",
            "/api/task-management/workspace",
            user_id="member-1",
        )
        workspace_payload = self.payload(task_views.workspace(member_request))
        rows = {int(row["id"]): row for row in workspace_payload["tasks"]}
        self.assertIn(shared_parent.pk, rows)
        nodes = {row["id"]: row for row in workspace_payload["nodes"]}
        self.assertEqual(nodes[str(fixture_nodes[direct_child.pk].pk)]["parentNodeId"], str(fixture_nodes[shared_parent.pk].pk))
        self.assertEqual(rows[shared_parent.pk]["projectionRole"], "context")
        self.assertFalse(rows[shared_parent.pk]["canEdit"])

        create_response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "挂到共享父任务下",
                    "originScope": TaskItem.ORIGIN_PERSON,
                    "parentId": str(shared_parent.pk),
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
                user_id="member-1",
            ),
        )
        self.assertEqual(create_response.status_code, 403, self.payload(create_response))
        self.assertEqual(self.payload(create_response)["code"], "TASK_FORBIDDEN")
        self.assertFalse(TaskItem.objects.filter(content="挂到共享父任务下").exists())

    def test_context_parent_rejects_move(self):
        shared_parent = self.make_task(
            "可见共享父任务",
            recipient_id="manager-1",
        )
        moving = self.make_task(
            "成员自己的任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            recipient_id="member-1",
        )
        response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {"parentId": str(shared_parent.pk)},
                user_id="member-1",
            ),
            moving.pk,
        )
        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_FORBIDDEN")
        moving.refresh_from_db()
        self.assertIsNone(moving.parent_id)

    def test_department_workspace_is_scoped_and_preserves_full_context_paths(self):
        other = self.make_auth_department("交付部", member_ids=("other-1",))
        root = self.make_category("部门根标签", tree_scope="department", tree_department=self.department)
        branch = self.make_category("部门子标签", parent=root, tree_scope="department", tree_department=self.department)
        parent = self.make_task("部门父任务", origin_scope="department", origin_department=self.department,
                                tree_scope="department", tree_department=self.department)
        child = self.make_task("部门子任务", origin_scope="department", origin_department=self.department,
                               tree_scope="department", tree_department=self.department)
        parent.category = branch
        parent.save(update_fields=["category"])
        child.category, child.parent = branch, parent
        child.save(update_fields=["category", "parent"])
        nodes = self.place_task_fixtures(parent, child)
        external = self.make_task("公司收件不授予来源权限", recipient_type="department", recipient_id=str(self.department.pk))
        self.place_task_fixtures(external)
        response = task_views.workspace(self.request("get",
            f"/api/task-management/workspace?view=department&departmentId={self.department.pk}", user_id="member-1"))
        self.assertEqual(response.status_code, 200, response.content)
        data = self.payload(response)
        self.assertEqual({row["id"] for row in data["tasks"]}, {str(parent.pk), str(child.pk)})
        children = {row["taskId"]: row for row in data["nodes"]}
        self.assertEqual(children[str(child.pk)]["parentNodeId"], str(nodes[parent.pk].pk))
        self.assertTrue(all(row["canEditTask"] for row in data["tasks"]))
        labels = {row["id"]: row for row in data["categoryItems"]}
        self.assertEqual(set(labels), {str(root.pk), str(branch.pk)})
        self.assertEqual(labels[str(branch.pk)]["parentId"], str(root.pk))
        self.assertTrue(all(row["canManage"] for row in labels.values()))
        denied = task_views.workspace(self.request("get",
            f"/api/task-management/workspace?view=department&departmentId={other.pk}", user_id="member-1"))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.payload(denied)["code"], "DEPARTMENT_VIEW_FORBIDDEN")

    def test_department_workspace_aggregates_without_id_and_rejects_unauthorized_explicit_id(self):
        aggregate = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=department",
            user_id="member-1",
        ))
        self.assertEqual(aggregate.status_code, 200, self.payload(aggregate))
        self.assertEqual(self.payload(aggregate)["departmentId"], "")
        roots = self.payload(aggregate)["departmentRoots"]
        self.assertEqual(len(roots), 1)
        self.assertEqual(roots[0]["id"], str(self.department.pk))
        self.assertEqual(roots[0]["permissionLevel"], "manage")
        self.assertTrue(roots[0]["canManagePermissions"])
        self.assertTrue(roots[0]["canCreateTask"])
        self.assertFalse(roots[0]["hidden"])

        manager_aggregate = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=department",
            user_id="manager-1",
        ))
        self.assertEqual(manager_aggregate.status_code, 200, self.payload(manager_aggregate))
        self.assertTrue(self.payload(manager_aggregate)["departmentRoots"][0]["canCreateTask"])

        forbidden = task_views.workspace(self.request(
            "get",
            (
                "/api/task-management/workspace?view=department"
                f"&departmentId={self.department.pk}"
            ),
            user_id="other-1",
        ))
        self.assertEqual(forbidden.status_code, 403, self.payload(forbidden))
        self.assertEqual(self.payload(forbidden)["code"], "DEPARTMENT_VIEW_FORBIDDEN")

        invalid_view = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=unknown",
            user_id="member-1",
        ))
        self.assertEqual(invalid_view.status_code, 400, self.payload(invalid_view))
        self.assertEqual(self.payload(invalid_view)["code"], "INVALID_VIEW")

        misplaced_department = task_views.workspace(self.request(
            "get",
            (
                "/api/task-management/workspace?view=company"
                f"&departmentId={self.department.pk}"
            ),
            user_id="member-1",
        ))
        self.assertEqual(
            misplaced_department.status_code,
            400,
            self.payload(misplaced_department),
        )
        self.assertEqual(
            self.payload(misplaced_department)["code"],
            "INVALID_VIEW_SCOPE",
        )
        misplaced_user = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=others&userId=other-1",
            user_id="member-1",
        ))
        self.assertEqual(misplaced_user.status_code, 400, self.payload(misplaced_user))
        self.assertEqual(self.payload(misplaced_user)["code"], "INVALID_VIEW_SCOPE")

    def test_department_workspace_grants_system_admin_all_enabled_roots(self):
        other_department = self.make_auth_department(
            "非本人部门",
            manager_user_id="other-1",
            member_ids=("other-1",),
        )
        TaskDepartmentMember.objects.create(
            department=self.department,
            user_id="admin-1",
            user_name="公司负责人",
            role="成员",
        )
        own_category = self.make_category(
            "本人部门标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        other_category = self.make_category(
            "其他部门标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=other_department,
        )

        response = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=department",
            user_id="admin-1",
            system_admin=True,
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(
            {row["id"] for row in data["departmentRoots"]},
            {str(self.department.pk), str(other_department.pk)},
        )
        self.assertEqual(
            {row["id"] for row in data["categoryItems"]},
            {str(own_category.pk), str(other_category.pk)},
        )
        self.assertIn(
            str(other_category.pk),
            {row["id"] for row in data["categoryItems"]},
        )
        root = data["departmentRoots"][0]
        self.assertTrue(root["canCreateCategory"])
        self.assertTrue(root["canCreateTask"])
        self.assertTrue(root["canAcceptDrop"])

    def test_department_aggregate_keeps_multiple_received_departments_and_individual_root_permissions(self):
        self.revoke_department_member_management()
        external_a = self.make_auth_department("外部甲部门")
        external_b = self.make_auth_department("外部乙部门")
        private_department = self.make_auth_department("无关部门")
        first = self.make_task(
            "外部甲部门给当前用户",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=external_a,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=external_a,
        )
        second = self.make_task(
            "外部乙部门给当前用户",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=external_b,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=external_b,
        )
        private = self.make_task(
            "没有授予当前用户的部门任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=private_department,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=private_department,
            recipient_id="other-1",
        )
        company_task = self.make_task("公司树中的任务")
        own_empty_category = self.make_category(
            "本人所属部门的空标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        external_empty_category = self.make_category(
            "外部部门授权的空标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=external_b,
            level=TaskCategoryPermission.LEVEL_VIEW,
        )
        self.place_task_fixtures(first, second, private, company_task)

        response = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=department", user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["tasks"], [])
        self.assertEqual(data["nodes"], [])
        self.assertEqual(
            {row["id"] for row in data["categoryItems"]},
            {str(own_empty_category.pk)},
        )
        roots = {row["id"]: row for row in data["departmentRoots"]}
        self.assertEqual(set(roots), {str(self.department.pk)})
        self.assertFalse(roots[str(self.department.pk)]["canCreateTask"])
        self.assertFalse(roots[str(self.department.pk)]["canDrop"])
        self.assertFalse(data["projectionRoots"][0]["canCreateTask"])

    def test_department_aggregate_keeps_visible_historical_department_read_only(self):
        historical = self.make_auth_department("已停用的旧部门")
        historical.is_active = False
        historical.is_selectable = False
        historical.save(update_fields=["is_active", "is_selectable"])
        old_task = self.make_task(
            "旧部门中本人发起的任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=historical,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=historical,
            recipient_id="other-1",
        )
        self.place_task_fixtures(old_task)

        response = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=department", user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["tasks"], [])
        roots = {row["id"]: row for row in data["departmentRoots"]}
        self.assertNotIn(str(historical.pk), roots)

    def test_personal_workspace_only_contains_own_person_tree(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")
        context_parent = self.make_task(
            "个人投影上下文父任务",
            recipient_id="other-1",
        )
        company_assignment = self.make_task("公司直接发给我")
        company_assignment.parent = context_parent
        company_assignment.save(update_fields=["parent"])
        department_assignment = self.make_task(
            "部门直接发给我",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=self.department,
        )
        other_person_assignment = self.make_task(
            "其他人直接发给我",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="other-1",
        )
        own_personal = self.make_task(
            "本人发起的个人任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="member-1",
            recipient_id="other-1",
        )
        own_company_unassigned = self.make_task(
            "本人代发但未指派给自己的公司任务",
            origin_user_id="member-1",
            recipient_id="other-1",
        )
        department_recipient = self.make_task(
            "公司只发给所在部门",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        employee_acl_category = self.make_category(
            "人员授权标签",
            level=TaskCategoryPermission.LEVEL_VIEW,
            target_id="member-1",
        )
        employee_acl_task = self.make_task(
            "人员标签授权任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="other-1",
        )
        employee_acl_task.category = employee_acl_category
        employee_acl_task.save(update_fields=["category"])
        self.place_task_fixtures(
            context_parent, company_assignment, department_assignment,
            other_person_assignment, own_personal, own_company_unassigned,
            department_recipient, employee_acl_task,
        )

        response = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=personal",
            user_id="member-1",
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["view"], "person")
        tasks = {row["id"]: row for row in data["tasks"]}
        self.assertEqual(set(tasks), {str(own_personal.pk)})
        self.assertEqual(tasks[str(own_personal.pk)]["directViewScopes"], ["personal"])
        self.assertEqual({row["treeScope"] for row in data["nodes"]}, {TaskItem.ORIGIN_PERSON})
        self.assertEqual(data["projectionRoots"][0]["id"], "scope-root:personal")

        others = self.payload(task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=others", user_id="member-1",
        )))
        self.assertEqual(others["nodes"], [])
        personal_work = self.payload(task_views.workspace(self.request("get", "/workspace?view=personal_work", user_id="member-1")))
        self.assertIn(str(other_person_assignment.pk), personal_work["todoTaskIds"])
        department = self.payload(task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=department", user_id="member-1",
        )))
        self.assertIn(str(department_assignment.pk), {row["id"] for row in department["tasks"]})
        company = self.payload(task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=company", user_id="member-1",
        )))
        company_task_ids = {row["id"] for row in company["tasks"]}
        self.assertIn(str(company_assignment.pk), company_task_ids)
        self.assertIn(str(employee_acl_task.pk), company_task_ids, "company source permission covers the whole company tree")
        self.assertIn(str(department_recipient.pk), company_task_ids)
        self.assertNotIn(str(other_person_assignment.pk), company_task_ids)

    def test_legacy_department_category_acl_does_not_project_tasks(self):
        other_department = self.make_auth_department(
            "市场部",
            member_ids=("member-1",),
        )
        category = self.make_category(
            "只授权研发部的标签",
            level=TaskCategoryPermission.LEVEL_VIEW,
            scope_type=TaskCategoryPermission.SCOPE_DEPARTMENT,
            target_id=str(self.department.pk),
        )
        task = self.make_task(
            "标签授权进入研发部",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="other-1",
        )
        task.category = category
        task.save(update_fields=["category"])
        self.place_task_fixtures(task)

        first = task_views.workspace(self.request(
            "get",
            (
                "/api/task-management/workspace?view=department"
                f"&departmentId={self.department.pk}"
            ),
            user_id="member-1",
        ))
        second = task_views.workspace(self.request(
            "get",
            (
                "/api/task-management/workspace?view=department"
                f"&departmentId={other_department.pk}"
            ),
            user_id="member-1",
        ))

        first_data = self.payload(first)
        second_data = self.payload(second)
        self.assertEqual(first_data["tasks"], [])
        self.assertEqual(second_data["tasks"], [])
        self.assertNotIn(
            str(category.pk),
            {row["id"] for row in first_data["categoryItems"]},
        )
        self.assertNotIn(
            str(category.pk),
            {row["id"] for row in second_data["categoryItems"]},
        )

    def test_company_admin_company_workspace_contains_every_task(self):
        company_task = self.make_task("管理员公司任务")
        department_task = self.make_task(
            "管理员部门任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
        )
        personal_task = self.make_task(
            "管理员个人任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
        )
        self.place_task_fixtures(company_task, department_task, personal_task)

        response = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=company",
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["view"], "company")
        self.assertEqual(
            {row["id"] for row in data["tasks"]},
            {str(company_task.pk), str(department_task.pk), str(personal_task.pk)},
        )
        for task in data["tasks"]:
            self.assertEqual(task["projectionRole"], "direct")
            self.assertEqual(task["directViewScopes"], ["company"])

    def test_department_membership_ignores_stale_parent_links(self):
        parent = self.make_auth_department("祖先部门")
        child = self.make_auth_department("子部门", parent=parent)
        grandchild = self.make_auth_department("孙部门", parent=child, member_ids=("other-1",))
        request = self.request("get", "/", user_id="other-1")
        self.assertEqual(task_permissions.user_department_scope_ids(request), {str(grandchild.pk)})
        self.assertFalse(task_permissions.is_department_member("other-1", parent.pk, include_children=True))
        self.assertFalse(task_permissions.is_department_member("other-1", child.pk))
        self.assertTrue(task_permissions.is_department_member("other-1", grandchild.pk))

    def test_serialized_task_hides_parent_id_when_parent_is_not_visible(self):
        private_parent = self.make_task(
            "不可见父任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="other-1",
        )
        visible_child = self.make_task(
            "可见子任务",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="member-1",
        )
        visible_child.parent = private_parent
        visible_child.save(update_fields=["parent"])

        member_request = self.request(
            "get",
            "/api/task-management/workspace",
            user_id="member-1",
        )
        serialized = task_views._serialize_task(
            TaskItem.objects.select_related("parent").prefetch_related("recipients").get(pk=visible_child.pk),
            member_request,
            self.workspace,
        )
        self.assertIsNone(serialized["parentId"])
        self.assertFalse(task_permissions.can_view_task(member_request, private_parent, self.workspace))

        visible_parent = self.make_task(
            "可见父任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="member-1",
        )
        visible_child.parent = visible_parent
        visible_child.save(update_fields=["parent"])
        serialized = task_views._serialize_task(
            TaskItem.objects.select_related("parent").prefetch_related("recipients").get(pk=visible_child.pk),
            member_request,
            self.workspace,
        )
        self.assertEqual(serialized["parentId"], str(visible_parent.pk))

    def test_workspace_projection_includes_context_parent_and_preserves_link(self):
        private_parent = self.make_task(
            "不可见父任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="other-1",
        )
        private_parent.assignee_user_id = "other-1"
        private_parent.assignee_user_name = "其他成员"
        private_parent.estimated_completion_date = date(2026, 10, 8)
        private_parent.save(update_fields=[
            "assignee_user_id",
            "assignee_user_name",
            "estimated_completion_date",
        ])
        visible_child = self.make_task(
            "可见子任务",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="member-1",
        )
        visible_child.parent = private_parent
        visible_child.save(update_fields=["parent"])
        fixture_nodes = self.place_task_fixtures(private_parent, visible_child)

        member_request = self.request(
            "get",
            "/api/task-management/workspace",
            user_id="member-1",
        )
        response = task_views.workspace(member_request)
        self.assertEqual(response.status_code, 200)
        payload = self.payload(response)
        item = next(row for row in payload["tasks"] if row["id"] == str(visible_child.pk))
        parent_item = next(row for row in payload["tasks"] if row["id"] == str(private_parent.pk))
        nodes = {row["taskId"]: row for row in payload["nodes"]}
        self.assertEqual(nodes[str(visible_child.pk)]["parentNodeId"], str(fixture_nodes[private_parent.pk].pk))
        self.assertEqual(parent_item["projectionRole"], "context")
        self.assertTrue(parent_item["detailsRedacted"])
        self.assertFalse(parent_item["canViewDetails"])
        self.assertEqual(parent_item["recipients"], [])
        self.assertEqual(parent_item["originUserId"], "")
        self.assertEqual(parent_item["assigneeUserId"], "")
        self.assertEqual(parent_item["assigneeUserName"], "")
        self.assertEqual(parent_item["assignees"], [])
        self.assertEqual(parent_item["assigneeUserIds"], [])
        self.assertEqual(parent_item["assigneeUserNames"], [])
        self.assertEqual(parent_item["startDate"], "")
        self.assertEqual(parent_item["estimatedCompletionDate"], "")
        self.assertEqual(
            [row["taskId"] for row in payload["nodes"] if row["parentNodeId"] is None],
            [str(private_parent.pk)],
        )

    def test_tag_permissions_are_inherited_by_descendants(self):
        root = TaskTag.objects.create(
            name="项目",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        child = TaskTag.objects.create(
            name="研发",
            parent=root,
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        TaskTagPermission.objects.create(
            tag=root,
            scope_type=TaskTagPermission.SCOPE_EMPLOYEE,
            target_id="member-1",
            target_name="部门成员",
        )

        member_request = self.request("get", "/api/task-management/workspace", user_id="member-1")
        outsider_request = self.request("get", "/api/task-management/workspace", user_id="other-1")
        self.assertTrue(task_permissions.can_manage_tag(member_request, root, self.workspace))
        self.assertTrue(task_permissions.can_manage_tag(member_request, child, self.workspace))
        self.assertFalse(task_permissions.can_manage_tag(outsider_request, child, self.workspace))
        self.assertFalse(task_permissions.can_manage_tag_acl(member_request, child, self.workspace))
        self.assertFalse(task_permissions.can_manage_tag_acl(outsider_request, child, self.workspace))

    def test_department_tag_permission_is_inherited_by_descendants(self):
        root = TaskTag.objects.create(
            name="部门授权根标签",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        child = TaskTag.objects.create(
            name="部门授权子标签",
            parent=root,
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        TaskTagPermission.objects.create(
            tag=root,
            scope_type=TaskTagPermission.SCOPE_DEPARTMENT,
            target_id=str(self.department.pk),
            target_name=self.department.name,
        )

        for user_id in ("manager-1", "member-1"):
            with self.subTest(user_id=user_id):
                request = self.request(
                    "get",
                    "/api/task-management/workspace",
                    user_id=user_id,
                )
                self.assertTrue(task_permissions.can_manage_tag(request, child, self.workspace))

        outsider_request = self.request(
            "get",
            "/api/task-management/workspace",
            user_id="other-1",
        )
        self.assertFalse(task_permissions.can_manage_tag(outsider_request, child, self.workspace))

    def test_inactive_tag_ancestor_does_not_grant_descendant_management(self):
        # Older data may contain an active child attached to a deactivated
        # parent.  ACLs on that broken branch must not survive the parent's
        # deactivation.
        root = TaskTag.objects.create(
            name="已停用权限根",
            owner_user_id="admin-1",
            owner_name="公司负责人",
            is_active=False,
        )
        child = TaskTag.objects.create(
            name="历史活动子标签",
            parent=root,
            owner_user_id="other-1",
            owner_name="其他成员",
        )
        TaskTagPermission.objects.create(
            tag=root,
            scope_type=TaskTagPermission.SCOPE_EMPLOYEE,
            target_id="member-1",
            target_name="部门成员",
        )

        member_request = self.request("get", "/api/task-management/workspace", user_id="member-1")
        self.assertFalse(task_permissions.can_manage_tag(member_request, child, self.workspace))

    def test_delegated_app_admin_cannot_claim_empty_workspace_or_create_root_tag(self):
        """A delegated app admin must not become the company/root-tag owner."""
        self.workspace.owner_user_id = ""
        self.workspace.owner_name = ""
        self.workspace.save(update_fields=["owner_user_id", "owner_name"])
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="manager-1",
            target_name="部门负责人",
        )

        delegated_request = self.request(
            "get",
            "/api/task-management/workspace",
            user_id="manager-1",
        )
        workspace = task_permissions.get_or_create_workspace(delegated_request)
        self.assertEqual(workspace.owner_user_id, "")
        self.assertTrue(task_permissions.is_company_admin(delegated_request, workspace))

        response = task_views.tags_collection(
            self.request(
                "post",
                "/api/task-management/settings/tags",
                {"name": "不应被委派管理员创建的根标签"},
                user_id="manager-1",
            ),
        )
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "WORKSPACE_OWNER_REQUIRED")
        self.assertFalse(TaskTag.objects.filter(name="不应被委派管理员创建的根标签").exists())
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.owner_user_id, "")

    def test_trusted_non_proxy_system_admin_initializes_owner_metadata_without_rule(self):
        self.workspace.owner_user_id = ""
        self.workspace.owner_name = ""
        self.workspace.save(update_fields=["owner_user_id", "owner_name"])
        AppPermissionRule.objects.all().delete()

        request = self.request(
            "get",
            "/api/task-management/workspace",
            user_id="admin-1",
            system_admin=True,
        )
        workspace = task_permissions.get_or_create_workspace(request)

        self.assertEqual(workspace.owner_user_id, "admin-1")
        self.assertEqual(workspace.owner_name, "公司负责人")
        self.assertFalse(AppPermissionRule.objects.exists())
        self.assertEqual(permissions.get_user_app_permission("admin-1"), "")

    def test_tag_permission_endpoint_hides_acl_from_inherited_managers(self):
        tag = TaskTag.objects.create(
            name="仅管理员可读",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        TaskTagPermission.objects.create(
            tag=tag,
            scope_type=TaskTagPermission.SCOPE_EMPLOYEE,
            target_id="member-1",
            target_name="部门成员",
        )

        response = task_views.tag_permissions(
            self.request("get", f"/api/task-management/settings/tags/{tag.pk}/permissions", user_id="member-1"),
            tag.pk,
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.payload(response)["code"], "TAG_ACL_FORBIDDEN")

        response = task_views.tag_permissions(
            self.request("get", f"/api/task-management/settings/tags/{tag.pk}/permissions"),
            tag.pk,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.payload(response)["items"]), 1)

    def test_workspace_redacts_tag_acl_for_non_admin_members(self):
        tag = TaskTag.objects.create(
            name="工作区 ACL",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        TaskTagPermission.objects.create(
            tag=tag,
            scope_type=TaskTagPermission.SCOPE_EMPLOYEE,
            target_id="other-1",
            target_name="其他成员",
        )

        member_payload = self.payload(task_views.workspace(
            self.request("get", "/api/task-management/workspace", user_id="member-1"),
        ))
        member_tag = next(item for item in member_payload["tags"] if item["id"] == str(tag.pk))
        self.assertFalse(member_tag["aclVisible"])
        self.assertEqual(member_tag["permissions"], [])
        self.assertEqual(member_tag["managers"], [])
        self.assertEqual(member_tag["ownerUserId"], "")
        self.assertEqual(member_tag["ownerName"], "")

        admin_payload = self.payload(task_views.workspace(
            self.request("get", "/api/task-management/workspace"),
        ))
        admin_tag = next(item for item in admin_payload["tags"] if item["id"] == str(tag.pk))
        self.assertTrue(admin_tag["aclVisible"])
        self.assertEqual(admin_tag["permissions"][0]["targetId"], "other-1")

    def test_task_owner_can_edit_content_when_existing_tag_is_unchanged(self):
        tag = TaskTag.objects.create(
            name="受限标签",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        task = self.make_task(
            "原内容",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
        )
        task.tag = tag
        task.save(update_fields=["tag"])

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "更新内容", "tagId": str(tag.pk), "version": "1"},
                user_id="other-1",
            ),
            task.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        task.refresh_from_db()
        self.assertEqual(task.content, "更新内容")

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"tagId": None, "version": str(task.version)},
                user_id="other-1",
            ),
            task.pk,
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.payload(response)["code"], "TAG_MANAGE_FORBIDDEN")
        task.refresh_from_db()
        self.assertEqual(task.tag_id, tag.pk)

    def test_task_owner_can_clear_soft_deleted_tag(self):
        """A deleted tag must not leave its existing tasks permanently stuck."""
        tag = TaskTag.objects.create(
            name="即将失效标签",
            owner_user_id="admin-1",
            owner_name="公司负责人",
            is_active=False,
        )
        task = self.make_task(
            "清理失效标签",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="other-1",
        )
        task.tag = tag
        task.save(update_fields=["tag"])

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"tagId": None, "version": str(task.version)},
                user_id="other-1",
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        task.refresh_from_db()
        self.assertIsNone(task.tag_id)

    def test_soft_deleted_tag_is_atomically_detached_from_tasks(self):
        tag = TaskTag.objects.create(
            name="删除时解绑标签",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        task = self.make_task("待解绑标签任务")
        task.tag = tag
        task.save(update_fields=["tag"])
        original_version = task.version

        response = task_views.tag_item(
            self.request(
                "delete",
                f"/api/task-management/settings/tags/{tag.pk}",
            ),
            tag.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        tag.refresh_from_db()
        task.refresh_from_db()
        self.assertFalse(tag.is_active)
        self.assertIsNone(task.tag_id)
        self.assertEqual(task.version, original_version + 1)

    def test_soft_deleted_tag_name_can_be_reused(self):
        tag = TaskTag.objects.create(
            name="可复用标签名称",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        tag_delete = task_views.tag_item(
            self.request(
                "delete",
                f"/api/task-management/settings/tags/{tag.pk}",
            ),
            tag.pk,
        )
        self.assertEqual(tag_delete.status_code, 200, self.payload(tag_delete))
        replacement_tag = task_views.tags_collection(
            self.request(
                "post",
                "/api/task-management/settings/tags",
                {"name": tag.name},
            ),
        )
        self.assertEqual(replacement_tag.status_code, 201, self.payload(replacement_tag))

    def test_deleting_parent_reparents_and_versions_direct_children(self):
        grandparent = self.make_task("祖任务")
        parent = self.make_task("待删除父任务")
        child = self.make_task("被提升的子任务")
        parent.parent = grandparent
        parent.save(update_fields=["parent"])
        child.parent = parent
        child.save(update_fields=["parent"])

        original_child_version = child.version
        response = task_views.task_item(
            self.request(
                "delete",
                f"/api/task-management/tasks/{parent.pk}",
                {"version": str(parent.version)},
            ),
            parent.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        child.refresh_from_db()
        self.assertEqual(child.parent_id, grandparent.pk)
        self.assertEqual(child.version, original_child_version + 1)
        self.assertEqual(child.actor_user_id, "admin-1")

    def test_company_task_initiator_loses_management_after_app_admin_revoked(self):
        # Authorship is metadata; authority comes from the current source view.
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="manager-1",
            target_name="部门负责人",
        )
        task = self.make_task(
            "公司任务由委派管理员发出",
            origin_scope=TaskItem.ORIGIN_COMPANY,
            origin_user_id="manager-1",
        )
        AppPermissionRule.objects.all().delete()

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "撤权后仍可修改"},
                user_id="manager-1",
            ),
            task.pk,
        )
        self.assertEqual(response.status_code, 403, self.payload(response))
        task.refresh_from_db()
        self.assertEqual(task.content, "公司任务由委派管理员发出")

    def test_inactive_department_revokes_member_and_initiator_authority(self):
        task = self.make_task(
            "部门任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_user_id="other-1",
            origin_department=self.department,
        )
        self.department.is_active = False
        self.department.is_selectable = False
        self.department.save(update_fields=["is_active", "is_selectable"])
        self.department.members.all().delete()

        manager_request = self.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}",
            {"content": "不应修改"},
            user_id="manager-1",
        )
        response = task_views.task_item(manager_request, task.pk)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.payload(response)["code"], "TASK_EDIT_FORBIDDEN")

        former_sender_response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "原发起人仍可维护任务"},
                user_id="other-1",
            ),
            task.pk,
        )
        self.assertEqual(former_sender_response.status_code, 403, self.payload(former_sender_response))

    def revoke_department_member_management(self, department=None):
        """Read-only scenarios explicitly revoke the new default member management."""
        TaskDepartmentTreePermission.objects.get_or_create(department=department or self.department,
            scope_type="excludedMember", target_id="member-1", permission_level="manage")

    def test_revoked_department_member_is_read_only_while_manager_can_edit_department_task(self):
        self.revoke_department_member_management()
        task = self.make_task(
            "部门成员共同维护",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_user_id="manager-1",
            origin_department=self.department,
        )

        member_response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "普通成员不应修改"},
                user_id="member-1",
            ),
            task.pk,
        )
        self.assertEqual(member_response.status_code, 403, self.payload(member_response))
        self.assertEqual(self.payload(member_response)["code"], "TASK_EDIT_FORBIDDEN")

        manager_response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "负责人也可修改"},
                user_id="manager-1",
            ),
            task.pk,
        )
        self.assertEqual(manager_response.status_code, 200, self.payload(manager_response))
        task.refresh_from_db()
        self.assertEqual(task.content, "负责人也可修改")

    def test_removed_department_member_loses_department_task_edit_authority(self):
        task = self.make_task(
            "部门成员退出后不可修改",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_user_id="manager-1",
            origin_department=self.department,
        )
        TaskDepartmentMember.objects.filter(
            department=self.department,
            user_id="member-1",
        ).delete()

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "退出后不应修改"},
                user_id="member-1",
            ),
            task.pk,
        )
        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_EDIT_FORBIDDEN")

    def test_revoked_department_member_cannot_dispatch_department_task(self):
        department = self.make_auth_department(
            "主管负责部门",
            manager_user_id="manager-1",
            member_ids=("member-1",),
        )

        self.revoke_department_member_management()
        self.revoke_department_member_management(department)

        member_workspace = self.payload(task_views.workspace(
            self.request("get", "/api/task-management/workspace", user_id="member-1"),
        ))
        self.assertFalse(member_workspace["capabilities"]["canCreateDepartmentTask"])

        member_response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "普通成员不应代表部门发出",
                    "originScope": TaskItem.ORIGIN_DEPARTMENT,
                    "originDepartmentId": str(department.pk),
                    "recipients": [{"type": "employee", "id": "other-1"}],
                },
                user_id="member-1",
            ),
        )
        self.assertEqual(member_response.status_code, 403, self.payload(member_response))
        self.assertEqual(self.payload(member_response)["code"], "DEPARTMENT_SEND_FORBIDDEN")

        manager_workspace = self.payload(task_views.workspace(
            self.request("get", "/api/task-management/workspace", user_id="manager-1"),
        ))
        self.assertTrue(manager_workspace["capabilities"]["canCreateDepartmentTask"])
        manager_response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "主管代表部门发出",
                    "originScope": TaskItem.ORIGIN_DEPARTMENT,
                    "originDepartmentId": str(department.pk),
                    "recipients": [{"type": "employee", "id": "other-1"}],
                },
                user_id="manager-1",
            ),
        )
        self.assertEqual(manager_response.status_code, 201, self.payload(manager_response))

    def test_non_member_cannot_dispatch_for_department(self):
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "非成员不应代表部门发出",
                    "originScope": TaskItem.ORIGIN_DEPARTMENT,
                    "originDepartmentId": str(self.department.pk),
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
                user_id="other-1",
            ),
        )
        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "DEPARTMENT_SEND_FORBIDDEN")
        self.assertFalse(TaskItem.objects.filter(content="非成员不应代表部门发出").exists())

    def test_tag_parent_cycle_and_depth_are_rejected_by_api(self):
        parent = None
        for index in range(task_permissions.MAX_TAG_DEPTH + 1):
            parent = TaskTag.objects.create(
                name=f"层级标签-{index}",
                owner_user_id="admin-1",
                owner_name="公司负责人",
                parent=parent,
            )
        response = task_views.tags_collection(
            self.request(
                "post",
                "/api/task-management/settings/tags",
                {"name": "超深标签", "parentId": str(parent.pk)},
            ),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "TAG_DEPTH_EXCEEDED")
        self.assertFalse(TaskTag.objects.filter(name="超深标签").exists())

        root = TaskTag.objects.create(
            name="标签循环根",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        child = TaskTag.objects.create(
            name="标签循环子",
            owner_user_id="admin-1",
            owner_name="公司负责人",
            parent=root,
        )
        response = task_views.tag_item(
            self.request(
                "patch",
                f"/api/task-management/settings/tags/{root.pk}",
                {"parentId": str(child.pk)},
            ),
            root.pk,
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "TAG_CYCLE")
        root.refresh_from_db()
        self.assertIsNone(root.parent_id)

    def test_tag_move_rejects_subtree_that_would_exceed_depth(self):
        with patch.object(task_permissions, "MAX_TAG_DEPTH", 4):
            destination_root = TaskTag.objects.create(
                name="移动目标标签根",
                owner_user_id="admin-1",
                owner_name="公司负责人",
            )
            destination_middle = TaskTag.objects.create(
                name="移动目标标签中层",
                parent=destination_root,
                owner_user_id="admin-1",
                owner_name="公司负责人",
            )
            destination = TaskTag.objects.create(
                name="移动目标父标签",
                parent=destination_middle,
                owner_user_id="admin-1",
                owner_name="公司负责人",
            )
            moving = TaskTag.objects.create(
                name="待移动标签",
                owner_user_id="admin-1",
                owner_name="公司负责人",
            )
            moving_child = TaskTag.objects.create(
                name="待移动标签子级",
                parent=moving,
                owner_user_id="admin-1",
                owner_name="公司负责人",
            )

            response = task_views.tag_item(
                self.request(
                    "patch",
                    f"/api/task-management/settings/tags/{moving.pk}",
                    {"parentId": str(destination.pk)},
                ),
                moving.pk,
            )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TAG_DEPTH_EXCEEDED")
        moving.refresh_from_db()
        moving_child.refresh_from_db()
        self.assertIsNone(moving.parent_id)
        self.assertEqual(moving_child.parent_id, moving.pk)

    def test_task_parent_cycle_and_depth_are_rejected(self):
        first = self.make_task("根任务")
        second = self.make_task("子任务")
        second.parent = first
        second.save(update_fields=["parent"])
        with self.assertRaises(task_permissions.TaskDomainError) as cycle:
            task_permissions.validate_parent(first, second)
        self.assertEqual(cycle.exception.code, "TASK_CYCLE")

        parent = None
        for index in range(task_permissions.MAX_TASK_DEPTH + 1):
            parent = TaskItem.objects.create(
                content=f"深度任务 {index}",
                parent=parent,
                origin_scope=TaskItem.ORIGIN_COMPANY,
                origin_user_id="admin-1",
            )
        with self.assertRaises(task_permissions.TaskDomainError) as depth:
            task_permissions.validate_parent(None, parent)
        self.assertEqual(depth.exception.code, "TASK_DEPTH_EXCEEDED")

    def test_task_move_rejects_subtree_that_would_exceed_depth(self):
        with patch.object(task_permissions, "MAX_TASK_DEPTH", 4):
            destination_root = self.make_task("移动目标任务根")
            destination_middle = self.make_task("移动目标任务中层")
            destination_middle.parent = destination_root
            destination_middle.save(update_fields=["parent"])
            destination = self.make_task("移动目标父任务")
            destination.parent = destination_middle
            destination.save(update_fields=["parent"])

            moving = self.make_task("待移动任务根")
            moving_child = self.make_task("待移动任务子级")
            moving_child.parent = moving
            moving_child.save(update_fields=["parent"])

            response = task_views.task_move(
                self.request(
                    "post",
                    f"/api/task-management/tasks/{moving.pk}/move",
                    {"parentId": str(destination.pk)},
                ),
                moving.pk,
            )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_DEPTH_EXCEEDED")
        moving.refresh_from_db()
        moving_child.refresh_from_db()
        self.assertIsNone(moving.parent_id)
        self.assertEqual(moving_child.parent_id, moving.pk)

    def test_stale_version_and_soft_deleted_task_are_rejected(self):
        task = self.make_task("待修改")
        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "不应保存", "version": "0"},
            ),
            task.pk,
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.payload(response)["code"], "TASK_VERSION_CONFLICT")
        task.refresh_from_db()
        self.assertEqual(task.content, "待修改")
        self.assertEqual(task.version, 1)

        response = task_views.task_item(
            self.request("delete", f"/api/task-management/tasks/{task.pk}"),
            task.pk,
        )
        self.assertEqual(response.status_code, 200)
        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "已删除任务"},
            ),
            task.pk,
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.payload(response)["code"], "TASK_NOT_FOUND")

    def test_move_accepts_target_id_alias(self):
        parent = self.make_task("目标父任务")
        child = self.make_task("待移动任务")
        response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{child.pk}/move",
                {"targetId": str(parent.pk)},
            ),
            child.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        child.refresh_from_db()
        self.assertEqual(child.parent_id, parent.pk)

    def test_stale_version_cannot_soft_delete_task(self):
        task = self.make_task("并发删除")
        response = task_views.task_item(
            self.request(
                "delete",
                f"/api/task-management/tasks/{task.pk}",
                {"version": "0"},
            ),
            task.pk,
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.payload(response)["code"], "TASK_VERSION_CONFLICT")
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertEqual(task.version, 1)

    def test_inactive_recipient_is_rejected_before_task_creation(self):
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "不应发送",
                    "originScope": TaskItem.ORIGIN_PERSON,
                    "recipients": [{"type": "employee", "id": "inactive-1"}],
                },
            ),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "RECIPIENT_NOT_FOUND")
        self.assertFalse(TaskItem.objects.filter(content="不应发送").exists())

    def test_task_creation_requires_an_attributable_sender_identity(self):
        # A trusted system-admin flag must not turn an identity-less request
        # into a task whose sender cannot be audited or managed later.
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "没有发送人的任务",
                    "originScope": TaskItem.ORIGIN_COMPANY,
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
                user_id="",
                system_admin=True,
            ),
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.payload(response)["code"], "UNAUTHORIZED")
        self.assertFalse(TaskItem.objects.filter(content="没有发送人的任务").exists())

    def test_task_id_fields_reject_fractional_json_numbers(self):
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "浮点父任务ID不应被截断",
                    "originScope": TaskItem.ORIGIN_PERSON,
                    "parentId": 1.9,
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
                user_id="member-1",
            ),
        )
        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "INVALID_REQUEST")
        self.assertFalse(TaskItem.objects.filter(content="浮点父任务ID不应被截断").exists())

    def test_department_dispatch_can_only_target_named_people(self):
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "部门不应再转发到部门",
                    "originScope": TaskItem.ORIGIN_DEPARTMENT,
                    "originDepartmentId": str(self.department.pk),
                    "recipients": [{
                        "type": "department",
                        "id": str(self.department.pk),
                    }],
                },
                user_id="manager-1",
            ),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "INVALID_RECIPIENT")
        self.assertFalse(TaskItem.objects.filter(content="部门不应再转发到部门").exists())

    def test_legacy_personal_department_recipient_is_not_visible(self):
        # New writes reject this shape, but an old row must not turn a
        # personal task into a department-wide disclosure after a migration.
        malformed = TaskItem.objects.create(
            content="历史个人部门收件任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            origin_user_name="其他成员",
            created_by_user_id="other-1",
            created_by_name="其他成员",
        )
        TaskRecipient.objects.create(
            task=malformed,
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            department=self.department,
            target_id=str(self.department.pk),
            target_name=self.department.name,
        )
        member_request = self.request("get", "/api/task-management/workspace", user_id="member-1")
        self.assertFalse(task_permissions.can_view_task(member_request, malformed, self.workspace))
        self.assertEqual(
            task_permissions.tasks_for_view(
                [malformed],
                member_request,
                "department",
                workspace=self.workspace,
            ),
            [],
        )
        self.assertEqual(
            task_permissions.tasks_for_view(
                [malformed],
                member_request,
                "all",
                workspace=self.workspace,
            ),
            [],
        )

    def test_tag_delete_rejects_inactive_child_edge(self):
        parent = TaskTag.objects.create(
            name="含停用子标签",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        child = TaskTag.objects.create(
            name="已停用子标签",
            parent=parent,
            owner_user_id="admin-1",
            owner_name="公司负责人",
            is_active=False,
        )
        response = task_views.tag_item(
            self.request(
                "delete",
                f"/api/task-management/settings/tags/{parent.pk}",
            ),
            parent.pk,
        )
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TAG_HAS_CHILDREN")
        parent.refresh_from_db()
        child.refresh_from_db()
        self.assertTrue(parent.is_active)
        self.assertFalse(child.is_active)

    def test_tag_create_rechecks_parent_after_workspace_lock(self):
        parent = TaskTag.objects.create(
            name="即将停用的父标签",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        request = self.request(
            "post",
            "/api/task-management/settings/tags",
            {"name": "不应挂到失效标签", "parentId": str(parent.pk)},
        )
        request.task_org_snapshot = None

        def snapshot(_request, *, required=False, sync_departments=True, scope_employees=True):
            parent.is_active = False
            parent.save(update_fields=["is_active"])
            return [], list(self.employees), 17

        with patch.object(task_views, "_org_snapshot", side_effect=snapshot):
            response = task_views.tags_collection(request)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.payload(response)["code"], "TAG_NOT_FOUND")
        self.assertFalse(TaskTag.objects.filter(name="不应挂到失效标签").exists())

    def test_create_rechecks_parent_after_workspace_lock(self):
        parent = self.make_task("即将失效的父任务")
        request = self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "不应挂到失效父任务",
                "originScope": TaskItem.ORIGIN_COMPANY,
                "parentId": str(parent.pk),
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
        )
        request.task_org_snapshot = None

        def snapshot(_request, *, required=False, sync_departments=True, scope_employees=True):
            parent.is_deleted = True
            parent.save(update_fields=["is_deleted"])
            return [], list(self.employees), 17

        with patch.object(task_views, "_org_snapshot", side_effect=snapshot):
            response = task_views.tasks_collection(request)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "PARENT_NOT_FOUND")
        self.assertFalse(TaskItem.objects.filter(content="不应挂到失效父任务").exists())

    def test_tag_owner_inherits_management_to_descendant_and_is_serialized(self):
        # Keep the root owner deliberately different from the workspace owner
        # to exercise the ancestor-owner path independently of company-admin
        # privileges (legacy trees may contain such owner snapshots).
        root = TaskTag.objects.create(
            name="祖先负责人标签",
            owner_user_id="manager-1",
            owner_name="部门负责人",
        )
        child = TaskTag.objects.create(
            name="后代标签",
            parent=root,
            owner_user_id="other-1",
            owner_name="其他成员",
        )
        manager_request = self.request(
            "get",
            "/api/task-management/workspace",
            user_id="manager-1",
        )
        self.assertTrue(task_permissions.can_manage_tag(manager_request, child, self.workspace))

        loaded_child = TaskTag.objects.select_related("parent").prefetch_related(
            "permissions",
            "parent__permissions",
        ).get(pk=child.pk)
        serialized = task_views._serialize_tag(loaded_child)
        managers = {item["targetId"]: item for item in serialized["managers"]}
        self.assertTrue(managers["manager-1"]["owner"])
        self.assertTrue(managers["manager-1"]["inherited"])
        self.assertEqual(managers["manager-1"]["sourceTagId"], str(root.pk))
        self.assertTrue(managers["other-1"]["owner"])
        self.assertFalse(managers["other-1"]["inherited"])

    def test_task_create_rejects_auth_revision_changed_after_workspace_lock(self):
        request = self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "组织版本变化时不应创建",
                "originScope": TaskItem.ORIGIN_PERSON,
                "orgRevision": "17",
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
        )
        request.task_org_snapshot = None
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 17), ([], list(self.employees), 18)],
        ):
            response = task_views.tasks_collection(request)
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORG_REVISION_CONFLICT")
        self.assertFalse(TaskItem.objects.filter(content="组织版本变化时不应创建").exists())

    def test_zero_auth_revision_is_checked_when_organization_has_advanced(self):
        request = self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "初始组织版本过期时不应创建",
                "originScope": TaskItem.ORIGIN_PERSON,
                "orgRevision": "0",
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
        )
        request.task_org_snapshot = None
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 0), ([], list(self.employees), 1)],
        ):
            response = task_views.tasks_collection(request)
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORG_REVISION_CONFLICT")
        self.assertFalse(TaskItem.objects.filter(content="初始组织版本过期时不应创建").exists())

    def test_task_create_uses_fresh_auth_employee_snapshot(self):
        request = self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "收件人刚离职时不应创建",
                "originScope": TaskItem.ORIGIN_PERSON,
                "orgRevision": "17",
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
        )
        request.task_org_snapshot = None
        fresh_employees = [row for row in self.employees if row["userId"] != "member-1"]
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 17), ([], fresh_employees, 17)],
        ):
            response = task_views.tasks_collection(request)
        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "RECIPIENT_NOT_FOUND")
        self.assertFalse(TaskItem.objects.filter(content="收件人刚离职时不应创建").exists())

    def test_task_dates_patch_uses_directory_revision_contract(self):
        task = self.make_task("只更新任务日期")
        request = self.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}",
            {
                "revision": str(self.workspace.revision),
                "version": str(task.version),
                "orgRevision": "17",
                "startDate": "2026-10-01",
                "estimatedCompletionDate": "2026-10-12",
            },
            include_write_context=False,
        )
        response = task_views.task_item(request, task.pk)

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["item"]["startDate"], "2026-10-01")
        self.assertEqual(data["item"]["estimatedCompletionDate"], "2026-10-12")
        self.assertEqual(data["orgRevision"], 17)
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.start_date, date(2026, 10, 1))
        self.assertEqual(task.estimated_completion_date, date(2026, 10, 12))
        self.assertEqual(task.version, 2)
        self.assertEqual(self.workspace.revision, 2)

        clear_response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"startDate": None, "estimatedCompletionDate": None},
            ),
            task.pk,
        )
        self.assertEqual(clear_response.status_code, 200, self.payload(clear_response))
        self.assertEqual(self.payload(clear_response)["item"]["startDate"], "")
        self.assertEqual(
            self.payload(clear_response)["item"]["estimatedCompletionDate"],
            "",
        )
        task.refresh_from_db()
        self.assertIsNone(task.start_date)
        self.assertIsNone(task.estimated_completion_date)

    def test_expected_date_over_fifteen_days_never_auto_sets_long(self):
        task = self.make_task("远期预计日期不自动长期")
        today = task_views.timezone.localdate()
        first_due = (today + timedelta(days=16)).isoformat()
        response = task_views.task_item(
            self.request("patch", f"/api/task-management/tasks/{task.pk}", {
                "startDate": today.isoformat(),
                "estimatedCompletionDate": first_due,
            }), task.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        item = self.payload(response)["item"]
        self.assertEqual(item["planningHorizon"], "short")
        self.assertFalse(item["planningHorizonManual"])
        self.assertFalse(item["planningHorizonChangedAt"])
        task.refresh_from_db()
        self.assertFalse(task.planning_horizon_first_due_checked)

        # Later deadline edits also preserve the selected label.
        response = task_views.task_item(
            self.request("patch", f"/api/task-management/tasks/{task.pk}", {
                "estimatedCompletionDate": (today + timedelta(days=2)).isoformat(),
            }), task.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(self.payload(response)["item"]["planningHorizon"], "short")

    def test_explicit_and_default_short_are_preserved_with_far_deadlines(self):
        today = task_views.timezone.localdate()
        manual = self.make_task("手动短期优先")
        response = task_views.task_item(
            self.request("patch", f"/api/task-management/tasks/{manual.pk}", {
                "planningHorizon": "short",
                "estimatedCompletionDate": (today + timedelta(days=30)).isoformat(),
            }), manual.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(self.payload(response)["item"]["planningHorizon"], "short")
        self.assertTrue(self.payload(response)["item"]["planningHorizonManual"])

        automatic = self.make_task("首次预计日期十五天以内")
        for delta in (15, 30):
            response = task_views.task_item(
                self.request("patch", f"/api/task-management/tasks/{automatic.pk}", {
                    "estimatedCompletionDate": (today + timedelta(days=delta)).isoformat(),
                }), automatic.pk,
            )
            self.assertEqual(response.status_code, 200, self.payload(response))
            self.assertEqual(self.payload(response)["item"]["planningHorizon"], "short")
            self.assertFalse(self.payload(response)["item"]["planningHorizonAutoApplied"])

    def test_invalid_planning_horizon_is_rejected(self):
        task = self.make_task("拒绝错误期限类型")
        response = task_views.task_item(
            self.request("patch", f"/api/task-management/tasks/{task.pk}", {
                "planningHorizon": "urgent",
            }), task.pk,
        )
        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "INVALID_PLANNING_HORIZON")

    def test_manual_long_transition_keeps_change_metadata(self):
        task = self.make_task("手动长期标记")
        first = task_views.task_item(
            self.request("patch", f"/api/task-management/tasks/{task.pk}", {
                "planningHorizon": "long",
            }), task.pk,
        )
        self.assertEqual(first.status_code, 200, self.payload(first))
        first_marker = self.payload(first)["item"]["planningHorizonChangedAt"]
        self.assertTrue(first_marker)
        self.assertTrue(self.payload(first)["item"]["planningHorizonManual"])

        same = task_views.task_item(
            self.request("patch", f"/api/task-management/tasks/{task.pk}", {
                "planningHorizon": "long",
            }), task.pk,
        )
        self.assertEqual(same.status_code, 200, self.payload(same))
        self.assertEqual(self.payload(same)["item"]["planningHorizonChangedAt"], first_marker)

    def test_create_with_far_deadline_preserves_the_explicit_or_default_label(self):
        today = task_views.timezone.localdate()
        base_payload = {
            "originScope": TaskItem.ORIGIN_COMPANY,
            "startDate": today.isoformat(),
            "estimatedCompletionDate": (today + timedelta(days=16)).isoformat(),
            "recipients": [{"type": "employee", "id": "member-1"}],
        }
        for selected_horizon in (None, "short", "long"):
            payload = {**base_payload, "content": f"创建期限类型{selected_horizon}"}
            if selected_horizon:
                payload["planningHorizon"] = selected_horizon
            response = task_views.tasks_collection(
                self.request("post", "/api/task-management/tasks", payload),
            )
            self.assertEqual(response.status_code, 201, self.payload(response))
            item = self.payload(response)["item"]
            self.assertEqual(item["planningHorizon"], selected_horizon or "short")
            self.assertEqual(item["planningHorizonManual"], selected_horizon is not None)
            self.assertEqual(bool(item["planningHorizonChangedAt"]), selected_horizon == "long")
            self.assertFalse(item["planningHorizonAutoApplied"])

    def test_assignee_patch_canonicalizes_name_and_supports_clearing(self):
        task = self.make_task("更新负责人", origin_scope="person")
        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {
                    "assigneeUserId": "other-1",
                    "assigneeUserName": "伪造姓名",
                },
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["orgRevision"], 17)
        self.assertEqual(data["item"]["assigneeUserId"], "other-1")
        self.assertEqual(data["item"]["assigneeUserName"], "其他成员")
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "other-1")
        self.assertEqual(task.assignee_user_name, "其他成员")
        self.assertEqual(
            list(task.assignees.values_list("user_id", "user_name")),
            [("other-1", "其他成员")],
        )

        clear_response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"assigneeUserId": None},
            ),
            task.pk,
        )
        self.assertEqual(clear_response.status_code, 200, self.payload(clear_response))
        cleared = self.payload(clear_response)["item"]
        self.assertEqual(cleared["assigneeUserId"], "")
        self.assertEqual(cleared["assigneeUserName"], "")
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "")
        self.assertEqual(task.assignee_user_name, "")
        self.assertFalse(task.assignees.exists())

    def test_multi_assignee_patch_is_rejected_atomically_and_clearing_is_supported(self):
        task = self.make_task("限制一位负责人", origin_scope="person")
        TaskAssignee.objects.create(
            task=task,
            user_id="admin-1",
            user_name="公司负责人",
        )
        task.assignee_user_id = "admin-1"
        task.assignee_user_name = "公司负责人"
        task.save(update_fields=["assignee_user_id", "assignee_user_name"])

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {
                    "assigneeUserIds": ["member-1", "other-1", "member-1"],
                },
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "INVALID_ASSIGNEES")
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "admin-1")
        self.assertEqual(task.assignee_user_name, "公司负责人")
        self.assertEqual(
            list(task.assignees.values_list("user_id", "sort_order")),
            [("admin-1", 0)],
        )

        clear_response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"assignees": []},
            ),
            task.pk,
        )
        self.assertEqual(clear_response.status_code, 200, self.payload(clear_response))
        cleared = self.payload(clear_response)["item"]
        self.assertEqual(cleared["assignees"], [])
        self.assertEqual(cleared["assigneeUserIds"], [])
        self.assertEqual(cleared["assigneeUserId"], "")
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "")
        self.assertEqual(task.assignee_user_name, "")
        self.assertFalse(task.assignees.exists())

    def test_multi_assignee_patch_rejects_invalid_member_without_partial_update(self):
        task = self.make_task("多人负责人更新前")
        TaskAssignee.objects.create(
            task=task,
            user_id="member-1",
            user_name="部门成员",
        )
        task.assignee_user_id = "member-1"
        task.assignee_user_name = "部门成员"
        task.save(update_fields=["assignee_user_id", "assignee_user_name"])

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {
                    "content": "不应部分更新",
                    "assignees": ["other-1", "inactive-1"],
                },
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ASSIGNEE_NOT_FOUND")
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.content, "多人负责人更新前")
        self.assertEqual(task.assignee_user_id, "member-1")
        self.assertEqual(
            list(task.assignees.values_list("user_id", "user_name")),
            [("member-1", "部门成员")],
        )
        self.assertEqual(task.version, 1)
        self.assertEqual(self.workspace.revision, 1)

    def test_assignee_patch_rejects_auth_revision_race_without_partial_update(self):
        task = self.make_task("负责人更新前")
        task.start_date = date(2026, 9, 1)
        task.assignee_user_id = "member-1"
        task.assignee_user_name = "部门成员"
        task.estimated_completion_date = date(2026, 9, 20)
        task.save(update_fields=[
            "start_date",
            "assignee_user_id",
            "assignee_user_name",
            "estimated_completion_date",
        ])
        request = self.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}",
            {
                "content": "不应部分更新",
                "assigneeUserId": "other-1",
                "estimatedCompletionDate": "2026-10-01",
                "orgRevision": "17",
            },
        )
        request.task_org_snapshot = None
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 17), ([], list(self.employees), 18)],
        ):
            response = task_views.task_item(request, task.pk)

        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORG_REVISION_CONFLICT")
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.content, "负责人更新前")
        self.assertEqual(task.assignee_user_id, "member-1")
        self.assertEqual(task.assignee_user_name, "部门成员")
        self.assertEqual(task.estimated_completion_date, date(2026, 9, 20))
        self.assertEqual(task.version, 1)
        self.assertEqual(self.workspace.revision, 1)

    def test_assignee_patch_rejects_inactive_employee_without_mutation(self):
        task = self.make_task("无效负责人更新前")
        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {
                    "content": "不应保存的新内容",
                    "assigneeUserId": "inactive-1",
                    "estimatedCompletionDate": "2026-10-02",
                },
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ASSIGNEE_NOT_FOUND")
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.content, "无效负责人更新前")
        self.assertEqual(task.assignee_user_id, "")
        self.assertEqual(task.assignee_user_name, "")
        self.assertIsNone(task.estimated_completion_date)
        self.assertEqual(task.version, 1)
        self.assertEqual(self.workspace.revision, 1)

    def test_assignee_and_estimated_date_patch_allows_unchanged_task_with_older_workspace_revision(self):
        task = self.make_task("工作区版本冲突前", origin_scope="person")
        task.start_date = date(2026, 9, 1)
        task.assignee_user_id = "member-1"
        task.assignee_user_name = "部门成员"
        task.estimated_completion_date = date(2026, 9, 20)
        task.save(update_fields=[
            "start_date",
            "assignee_user_id",
            "assignee_user_name",
            "estimated_completion_date",
        ])

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {
                    "revision": "0",
                    "version": str(task.version),
                    "content": "任务自身未变可以保存",
                    "assigneeUserId": "other-1",
                    "estimatedCompletionDate": "2026-10-01",
                },
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.content, "任务自身未变可以保存")
        self.assertEqual(task.assignee_user_id, "other-1")
        self.assertEqual(task.assignee_user_name, "其他成员")
        self.assertEqual(task.estimated_completion_date, date(2026, 10, 1))
        self.assertEqual(task.version, 2)
        self.assertEqual(self.workspace.revision, 2)

    def test_assignee_and_estimated_date_patch_rejects_stale_task_version_without_mutation(self):
        task = self.make_task("任务版本冲突前")
        task.start_date = date(2026, 9, 1)
        task.assignee_user_id = "member-1"
        task.assignee_user_name = "部门成员"
        task.estimated_completion_date = date(2026, 9, 20)
        task.save(update_fields=[
            "start_date",
            "assignee_user_id",
            "assignee_user_name",
            "estimated_completion_date",
        ])

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {
                    "version": "0",
                    "content": "任务版本冲突后不应保存",
                    "assigneeUserId": "other-1",
                    "estimatedCompletionDate": "2026-10-01",
                },
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_VERSION_CONFLICT")
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.content, "任务版本冲突前")
        self.assertEqual(task.assignee_user_id, "member-1")
        self.assertEqual(task.assignee_user_name, "部门成员")
        self.assertEqual(task.estimated_completion_date, date(2026, 9, 20))
        self.assertEqual(task.version, 1)
        self.assertEqual(self.workspace.revision, 1)

    def test_unauthorized_editor_cannot_change_assignee_or_estimated_date(self):
        task = self.make_task(
            "无编辑权限的任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
        )
        task.assignee_user_id = "other-1"
        task.start_date = date(2026, 9, 1)
        task.assignee_user_name = "其他成员"
        task.estimated_completion_date = date(2026, 9, 20)
        task.save(update_fields=[
            "start_date",
            "assignee_user_id",
            "assignee_user_name",
            "estimated_completion_date",
        ])
        TaskAssignee.objects.create(
            task=task,
            user_id="other-1",
            user_name="其他成员",
        )

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {
                    "assignees": ["member-1", "manager-1"],
                    "estimatedCompletionDate": "2026-10-01",
                },
                user_id="member-1",
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_EDIT_FORBIDDEN")
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "other-1")
        self.assertEqual(task.assignee_user_name, "其他成员")
        self.assertEqual(
            list(task.assignees.values_list("user_id", "user_name")),
            [("other-1", "其他成员")],
        )
        self.assertEqual(task.estimated_completion_date, date(2026, 9, 20))
        self.assertEqual(task.version, 1)
        self.assertEqual(self.workspace.revision, 1)

    def test_task_detail_is_sanitized_and_workspace_exposes_only_searchable_plain_text(self):
        image_source = "data:image/png;base64,AAAA"
        response = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "title": "带图任务详情",
                    "detailHtml": (
                        '<p onclick="steal()">任务说明'
                        '<script>secret()</script>'
                        '<a href="javascript:steal()">危险链接</a>'
                        f'<img src="{image_source}" onerror="steal()"></p>'
                    ),
                    "originScope": TaskItem.ORIGIN_COMPANY,
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
            ),
        )

        self.assertEqual(response.status_code, 201, self.payload(response))
        created = self.payload(response)["item"]
        self.assertEqual(created["content"], "带图任务详情")
        self.assertEqual(created["title"], "带图任务详情")
        self.assertIn("任务说明", created["detailHtml"])
        self.assertIn(f'src="{image_source}"', created["detailHtml"])
        self.assertIn("[图片]", created["detailText"])
        self.assertNotIn("script", created["detailHtml"].lower())
        self.assertNotIn("onclick", created["detailHtml"].lower())
        self.assertNotIn("javascript:", created["detailHtml"].lower())
        self.assertNotIn("onerror", created["detailHtml"].lower())
        self.assertEqual(created["attachments"], [])

        task = TaskItem.objects.get(content="带图任务详情")
        detail = task_views.task_item(
            self.request("get", f"/api/task-management/tasks/{task.pk}"),
            task.pk,
        )
        self.assertEqual(detail.status_code, 200, self.payload(detail))
        self.assertEqual(
            self.payload(detail)["item"]["detailHtml"],
            task.detail_html,
        )

        workspace = task_views.workspace(
            self.request("get", "/api/task-management/workspace?view=company"),
        )
        workspace_task = next(
            row
            for row in self.payload(workspace)["tasks"]
            if row["id"] == str(task.pk)
        )
        self.assertNotIn("detailHtml", workspace_task)
        self.assertEqual(workspace_task["detailText"], task.detail_text)
        self.assertNotIn("attachments", workspace_task)

        denied = task_views.task_item(
            self.request(
                "get",
                f"/api/task-management/tasks/{task.pk}",
                user_id="other-1",
            ),
            task.pk,
        )
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(self.payload(denied)["code"], "TASK_NOT_FOUND")

    def test_task_detail_patch_supports_clearing_and_rejects_invalid_values_atomically(self):
        task = self.make_task("详情编辑任务")
        update = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"detailHtml": "<p>更新后的详情</p>"},
            ),
            task.pk,
        )
        self.assertEqual(update.status_code, 200, self.payload(update))
        self.assertEqual(
            self.payload(update)["item"]["detailText"],
            "更新后的详情",
        )
        task.refresh_from_db()
        updated_version = task.version
        updated_revision = TaskWorkspace.objects.get(pk=self.workspace.pk).revision

        invalid = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "不应部分更新", "detailHtml": {"bad": True}},
            ),
            task.pk,
        )
        self.assertEqual(invalid.status_code, 400, self.payload(invalid))
        self.assertEqual(self.payload(invalid)["code"], "INVALID_TASK_DETAIL")
        task.refresh_from_db()
        self.assertEqual(task.content, "详情编辑任务")
        self.assertEqual(task.detail_text, "更新后的详情")
        self.assertEqual(task.version, updated_version)
        self.assertEqual(
            TaskWorkspace.objects.get(pk=self.workspace.pk).revision,
            updated_revision,
        )

        cleared = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"detailHtml": None},
            ),
            task.pk,
        )
        self.assertEqual(cleared.status_code, 200, self.payload(cleared))
        self.assertEqual(self.payload(cleared)["item"]["detailHtml"], "")
        self.assertEqual(self.payload(cleared)["item"]["detailText"], "")

    def test_task_history_detects_format_only_detail_change_without_storing_html(self):
        task = self.make_task("详情格式历史任务")
        task.detail_html = "<p><strong>相同内容</strong></p>"
        task.detail_text = "相同内容"
        task.save(update_fields=["detail_html", "detail_text"])

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"detailHtml": "<p><em>相同内容</em></p>"},
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        history_item = TaskHistoryLog.objects.get(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(task.pk),
            action="updated",
        )
        self.assertIn("【详情格式或图片】修改前 > 修改后", history_item.summary)
        self.assertIn(
            "detailHtml",
            {change["field"] for change in history_item.details["changes"]},
        )
        serialized_history = json.dumps(history_item.details, ensure_ascii=False)
        self.assertNotIn("<strong>", serialized_history)
        self.assertNotIn("<em>", serialized_history)
        self.assertNotIn("detailText", history_item.details["before"])
        self.assertNotIn("detailText", history_item.details["after"])

    def test_projection_context_cannot_read_task_detail_or_attachments(self):
        private_parent = self.make_task(
            "仅作为投影路径的任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="other-1",
            recipient_id="other-1",
        )
        private_parent.detail_html = "<p>不可泄露详情</p>"
        private_parent.detail_text = "不可泄露详情"
        private_parent.save(update_fields=["detail_html", "detail_text"])
        child = self.make_task(
            "投影中可见的子任务",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="other-1",
            recipient_id="member-1",
        )
        child.parent = private_parent
        child.save(update_fields=["parent"])
        self.place_task_fixtures(private_parent, child)
        attachment = TaskAttachment.objects.create(
            task=private_parent,
            file="task_attachments/private.txt",
            original_name="private.txt",
            mime_type="text/plain",
            size=7,
            uploaded_by_user_id="other-1",
        )

        member_request = self.request(
            "get",
            "/api/task-management/workspace?view=others",
            user_id="member-1",
        )
        workspace = self.payload(task_views.workspace(member_request))
        self.assertEqual(workspace["nodes"], [], "the external private tree is not projected")
        personal_work = self.payload(task_views.workspace(self.request("get", "/workspace?view=personal_work", user_id="member-1")))
        self.assertIn(str(child.pk), personal_work["todoTaskIds"])
        self.assertNotIn(str(private_parent.pk), {row["id"] for row in personal_work["tasks"]})
        self.assertNotIn("不可泄露详情", json.dumps(workspace, ensure_ascii=False))

        detail = task_views.task_item(
            self.request(
                "get",
                f"/api/task-management/tasks/{private_parent.pk}",
                user_id="member-1",
            ),
            private_parent.pk,
        )
        attachments = task_views.task_attachments(
            self.request(
                "get",
                f"/api/task-management/tasks/{private_parent.pk}/attachments",
                user_id="member-1",
            ),
            private_parent.pk,
        )
        content = task_views.task_attachment_content(
            self.request(
                "get",
                f"/api/task-management/attachments/{attachment.pk}/content",
                user_id="member-1",
            ),
            attachment.pk,
        )
        self.assertEqual(detail.status_code, 404)
        self.assertEqual(attachments.status_code, 404)
        self.assertEqual(content.status_code, 404)

    def test_task_attachment_upload_list_stream_and_delete_lifecycle(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")
        task = self.make_task("带附件任务")
        with tempfile.TemporaryDirectory(prefix="task-attachments-") as media_root:
            with override_settings(MEDIA_ROOT=Path(media_root)):
                upload = SimpleUploadedFile(
                    "任务说明.pdf",
                    b"%PDF-task-attachment",
                    content_type="application/pdf",
                )
                created = task_views.task_attachments(
                    self.attachment_upload_request(task, upload),
                    task.pk,
                )
                self.assertEqual(created.status_code, 201, self.payload(created))
                created_payload = self.payload(created)
                self.assertEqual(len(created_payload["items"]), 1)
                self.assertEqual(created_payload["item"]["originalName"], "任务说明.pdf")
                self.assertNotIn("file", created_payload["item"])
                attachment = TaskAttachment.objects.get(task=task)
                stored_path = Path(media_root) / attachment.file.name
                self.assertTrue(stored_path.is_file())

                task.refresh_from_db()
                self.workspace.refresh_from_db()
                self.assertEqual(task.version, 2)
                self.assertEqual(self.workspace.revision, 2)
                self.assertEqual(created_payload["version"], task.version)
                self.assertEqual(created_payload["revision"], str(self.workspace.revision))

                member_list = task_views.task_attachments(
                    self.request(
                        "get",
                        f"/api/task-management/tasks/{task.pk}/attachments",
                        user_id="member-1",
                    ),
                    task.pk,
                )
                listed = self.payload(member_list)["items"]
                self.assertEqual(len(listed), 1)
                self.assertFalse(listed[0]["canDelete"])

                detail = task_views.task_item(
                    self.request("get", f"/api/task-management/tasks/{task.pk}"),
                    task.pk,
                )
                self.assertEqual(
                    self.payload(detail)["item"]["attachments"][0]["id"],
                    str(attachment.pk),
                )

                streamed = task_views.task_attachment_content(
                    self.request(
                        "get",
                        f"/api/task-management/attachments/{attachment.pk}/content?download=1",
                        user_id="member-1",
                    ),
                    attachment.pk,
                )
                self.assertEqual(streamed.status_code, 200)
                self.assertEqual(
                    b"".join(streamed.streaming_content),
                    b"%PDF-task-attachment",
                )
                # The view is invoked directly inside TestCase's transaction.
                # HttpResponse.close() emits request_finished, which closes the
                # transaction's database connection; only the file stream needs
                # to be released here.
                streamed.file_to_stream.close()
                self.assertIn("attachment", streamed["Content-Disposition"])
                self.assertEqual(streamed["Cache-Control"], "private, no-store")

                denied_upload = task_views.task_attachments(
                    self.attachment_upload_request(
                        task,
                        SimpleUploadedFile(
                            "无权新增.txt",
                            b"denied",
                            content_type="text/plain",
                        ),
                        user_id="member-1",
                    ),
                    task.pk,
                )
                self.assertEqual(denied_upload.status_code, 403)
                self.assertEqual(
                    self.payload(denied_upload)["code"],
                    "TASK_EDIT_FORBIDDEN",
                )
                denied_delete = task_views.task_attachment_item(
                    self.request(
                        "delete",
                        f"/api/task-management/attachments/{attachment.pk}",
                        {"version": str(task.version)},
                        user_id="member-1",
                    ),
                    attachment.pk,
                )
                self.assertEqual(denied_delete.status_code, 403)
                self.assertTrue(TaskAttachment.objects.filter(pk=attachment.pk).exists())

                with self.captureOnCommitCallbacks(execute=True):
                    deleted = task_views.task_attachment_item(
                        self.request(
                            "delete",
                            f"/api/task-management/attachments/{attachment.pk}",
                            {"version": str(task.version)},
                        ),
                        attachment.pk,
                    )
                self.assertEqual(deleted.status_code, 200, self.payload(deleted))
                self.assertFalse(TaskAttachment.objects.filter(pk=attachment.pk).exists())
                self.assertFalse(stored_path.exists())
                task.refresh_from_db()
                self.workspace.refresh_from_db()
                self.assertEqual(task.version, 3)
                self.assertEqual(self.workspace.revision, 3)

    def test_task_attachment_batch_upload_bumps_versions_once(self):
        task = self.make_task("批量附件任务")
        with tempfile.TemporaryDirectory(prefix="task-attachments-batch-") as media_root:
            with override_settings(MEDIA_ROOT=Path(media_root)):
                response = task_views.task_attachments(
                    self.attachment_upload_request(
                        task,
                        [
                            SimpleUploadedFile(
                                "第一份.txt",
                                b"first",
                                content_type="text/plain",
                            ),
                            SimpleUploadedFile(
                                "第二份.png",
                                b"png",
                                content_type="image/png",
                            ),
                        ],
                    ),
                    task.pk,
                )

                self.assertEqual(response.status_code, 201, self.payload(response))
                data = self.payload(response)
                self.assertEqual(len(data["items"]), 2)
                self.assertIsNone(data["item"])
                self.assertEqual(TaskAttachment.objects.filter(task=task).count(), 2)
                task.refresh_from_db()
                self.workspace.refresh_from_db()
                self.assertEqual(task.version, 2)
                self.assertEqual(self.workspace.revision, 2)
                self.assertEqual(data["version"], 2)
                self.assertEqual(data["revision"], "2")

    def test_task_attachment_validation_limit_and_version_conflicts_do_not_write_files(self):
        task = self.make_task("附件校验任务")
        with tempfile.TemporaryDirectory(prefix="task-attachments-invalid-") as media_root:
            with override_settings(MEDIA_ROOT=Path(media_root)):
                invalid_type = task_views.task_attachments(
                    self.attachment_upload_request(
                        task,
                        SimpleUploadedFile(
                            "脚本.html",
                            b"<script></script>",
                            content_type="text/html",
                        ),
                    ),
                    task.pk,
                )
                self.assertEqual(invalid_type.status_code, 400)
                self.assertEqual(
                    self.payload(invalid_type)["code"],
                    "ATTACHMENT_TYPE_NOT_ALLOWED",
                )

                with patch.object(task_views, "MAX_TASK_ATTACHMENT_SIZE", 3):
                    too_large = task_views.task_attachments(
                        self.attachment_upload_request(
                            task,
                            SimpleUploadedFile(
                                "过大.txt",
                                b"four",
                                content_type="text/plain",
                            ),
                        ),
                        task.pk,
                    )
                self.assertEqual(too_large.status_code, 400)
                self.assertEqual(self.payload(too_large)["code"], "ATTACHMENT_TOO_LARGE")

                stale = task_views.task_attachments(
                    self.attachment_upload_request(
                        task,
                        SimpleUploadedFile(
                            "过期.txt",
                            b"stale",
                            content_type="text/plain",
                        ),
                        version="0",
                    ),
                    task.pk,
                )
                self.assertEqual(stale.status_code, 409)
                self.assertEqual(self.payload(stale)["code"], "TASK_VERSION_CONFLICT")
                self.assertEqual(TaskAttachment.objects.filter(task=task).count(), 0)

                with patch.object(
                    TaskAttachment,
                    "save",
                    side_effect=RuntimeError("database insert failed"),
                ):
                    failed = task_views.task_attachments(
                        self.attachment_upload_request(
                            task,
                            SimpleUploadedFile(
                                "失败清理.txt",
                                b"cleanup",
                                content_type="text/plain",
                            ),
                        ),
                        task.pk,
                    )
                self.assertEqual(failed.status_code, 500)
                self.assertEqual(
                    self.payload(failed)["code"],
                    "ATTACHMENT_SAVE_FAILED",
                )
                self.assertEqual(TaskAttachment.objects.filter(task=task).count(), 0)
                self.assertEqual(
                    [path for path in Path(media_root).rglob("*") if path.is_file()],
                    [],
                )

                TaskAttachment.objects.bulk_create([
                    TaskAttachment(
                        task=task,
                        file=f"task_attachments/existing-{index}.txt",
                        original_name=f"existing-{index}.txt",
                        mime_type="text/plain",
                        size=1,
                        uploaded_by_user_id="admin-1",
                    )
                    for index in range(task_views.MAX_TASK_ATTACHMENTS)
                ])
                limited = task_views.task_attachments(
                    self.attachment_upload_request(
                        task,
                        SimpleUploadedFile(
                            "超限.txt",
                            b"limit",
                            content_type="text/plain",
                        ),
                    ),
                    task.pk,
                )
                self.assertEqual(limited.status_code, 400)
                self.assertEqual(self.payload(limited)["code"], "ATTACHMENT_LIMIT")
                self.assertEqual(
                    TaskAttachment.objects.filter(task=task).count(),
                    task_views.MAX_TASK_ATTACHMENTS,
                )
                self.assertEqual(
                    [path for path in Path(media_root).rglob("*") if path.is_file()],
                    [],
                )

    def test_soft_deleted_task_blocks_all_attachment_operations_without_removing_file(self):
        task = self.make_task("即将删除的附件任务")
        with tempfile.TemporaryDirectory(prefix="task-attachments-deleted-") as media_root:
            with override_settings(MEDIA_ROOT=Path(media_root)):
                created = task_views.task_attachments(
                    self.attachment_upload_request(
                        task,
                        SimpleUploadedFile(
                            "保留.txt",
                            b"retained",
                            content_type="text/plain",
                        ),
                    ),
                    task.pk,
                )
                self.assertEqual(created.status_code, 201, self.payload(created))
                attachment = TaskAttachment.objects.get(task=task)
                stored_path = Path(media_root) / attachment.file.name
                task.refresh_from_db()
                deleted_task = task_views.task_item(
                    self.request(
                        "delete",
                        f"/api/task-management/tasks/{task.pk}",
                        {"version": str(task.version)},
                    ),
                    task.pk,
                )
                self.assertEqual(deleted_task.status_code, 200)
                self.assertTrue(stored_path.exists())

                content = task_views.task_attachment_content(
                    self.request(
                        "get",
                        f"/api/task-management/attachments/{attachment.pk}/content",
                    ),
                    attachment.pk,
                )
                listing = task_views.task_attachments(
                    self.request(
                        "get",
                        f"/api/task-management/tasks/{task.pk}/attachments",
                    ),
                    task.pk,
                )
                remove = task_views.task_attachment_item(
                    self.request(
                        "delete",
                        f"/api/task-management/attachments/{attachment.pk}",
                        {"version": str(task.version + 1)},
                    ),
                    attachment.pk,
                )
                upload = task_views.task_attachments(
                    self.attachment_upload_request(
                        task,
                        SimpleUploadedFile(
                            "新增.txt",
                            b"blocked",
                            content_type="text/plain",
                        ),
                    ),
                    task.pk,
                )
                self.assertEqual(content.status_code, 404)
                self.assertEqual(listing.status_code, 404)
                self.assertEqual(remove.status_code, 404)
                self.assertEqual(upload.status_code, 404)
                self.assertTrue(TaskAttachment.objects.filter(pk=attachment.pk).exists())
                self.assertTrue(stored_path.exists())

    def test_task_recipient_update_rejects_auth_revision_changed_after_workspace_lock(self):
        task = self.make_task("组织版本变化前的任务")
        request = self.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}",
            {
                "content": "不应在组织版本变化后保存",
                "version": str(task.version),
                "orgRevision": "17",
                "recipients": [{"type": "employee", "id": "other-1"}],
            },
        )
        request.task_org_snapshot = None
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 17), ([], list(self.employees), 18)],
        ):
            response = task_views.task_item(request, task.pk)

        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORG_REVISION_CONFLICT")
        task.refresh_from_db()
        self.assertEqual(task.content, "组织版本变化前的任务")
        self.assertEqual(task.version, 1)
        self.assertEqual(
            list(task.recipients.values_list("target_id", flat=True)),
            ["member-1"],
        )

    def test_task_recipient_update_uses_fresh_auth_employee_snapshot(self):
        task = self.make_task("收件人变化前的任务")
        request = self.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}",
            {
                "content": "不应发给已离职人员",
                "version": str(task.version),
                "orgRevision": "17",
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
        )
        request.task_org_snapshot = None
        fresh_employees = [row for row in self.employees if row["userId"] != "member-1"]
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 17), ([], fresh_employees, 17)],
        ):
            response = task_views.task_item(request, task.pk)

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "RECIPIENT_NOT_FOUND")
        task.refresh_from_db()
        self.assertEqual(task.content, "收件人变化前的任务")
        self.assertEqual(task.version, 1)
        self.assertEqual(
            list(task.recipients.values_list("target_id", flat=True)),
            ["member-1"],
        )

    def test_task_recipient_update_returns_fresh_org_revision(self):
        task = self.make_task("收件人更新成功")
        request = self.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}",
            {
                "version": str(task.version),
                "orgRevision": "17",
                "recipients": [{"type": "employee", "id": "other-1"}],
            },
        )
        request.task_org_snapshot = None
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 17), ([], list(self.employees), 17)],
        ):
            response = task_views.task_item(request, task.pk)

        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(self.payload(response)["orgRevision"], 17)
        self.assertEqual(
            list(TaskRecipient.objects.filter(task=task).values_list("target_id", flat=True)),
            ["other-1"],
        )

    def test_task_move_rejects_auth_revision_changed_after_workspace_lock(self):
        destination = self.make_task("组织版本移动目标")
        moving = self.make_task("组织版本移动任务")
        original_revision = self.workspace.revision
        request = self.request(
            "post",
            f"/api/task-management/tasks/{moving.pk}/move",
            {
                "parentId": str(destination.pk),
                "version": str(moving.version),
                "orgRevision": "17",
            },
        )
        # Force the endpoint through its two-snapshot path: the Auth
        # organization changes while the request waits for the workspace lock.
        request.task_org_snapshot = None
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 17), ([], list(self.employees), 18)],
        ):
            response = task_views.task_move(request, moving.pk)

        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORG_REVISION_CONFLICT")
        moving.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertIsNone(moving.parent_id)
        self.assertEqual(moving.version, 1)
        self.assertEqual(self.workspace.revision, original_revision)

    def test_tag_acl_write_rechecks_auth_snapshot_after_workspace_lock(self):
        tag = TaskTag.objects.create(
            name="ACL 组织版本标签",
            owner_user_id="admin-1",
            owner_name="公司负责人",
        )
        existing = TaskTagPermission.objects.create(
            tag=tag,
            scope_type=TaskTagPermission.SCOPE_EMPLOYEE,
            target_id="other-1",
            target_name="其他成员",
        )
        request = self.request(
            "post",
            f"/api/task-management/settings/tags/{tag.pk}/permissions",
            {
                "revision": "1",
                "orgRevision": "17",
                "managers": [{"type": "employee", "id": "member-1"}],
            },
        )
        request.task_org_snapshot = None
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 17), ([], list(self.employees), 18)],
        ):
            response = task_views.tag_permissions(request, tag.pk)
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORG_REVISION_CONFLICT")
        self.assertTrue(TaskTagPermission.objects.filter(pk=existing.pk).exists())

    def test_legacy_category_acl_does_not_grant_structure_or_task_visibility(self):
        category = self.make_category(
            "历史标签授权",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            target_id="other-1",
        )
        task = self.make_task("标签内任务", recipient_id="member-1")
        task.category = category
        task.save(update_fields=["category"])
        self.place_task_fixtures(task)
        request = self.request(
            "get", "/api/task-management/workspace?view=company", user_id="other-1",
        )

        self.assertEqual(
            task_permissions.category_permission_level(request, category, self.workspace),
            "",
        )
        response = task_views.workspace(request)
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertNotIn(str(task.pk), {row["id"] for row in data["tasks"]})
        self.assertNotIn(str(category.pk), {row["id"] for row in data["categoryItems"]})

    def test_department_tree_gives_manager_write_and_revoked_member_read_only(self):
        self.revoke_department_member_management()
        category = self.make_category(
            "部门纯文本标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        member_request = self.request(
            "get", "/api/task-management/workspace?view=department", user_id="member-1",
        )

        self.assertEqual(
            task_permissions.category_permission_level(member_request, category, self.workspace),
            TaskCategoryPermission.LEVEL_VIEW,
        )
        member_serialized = task_views._serialize_category(
            category,
            member_request,
            self.workspace,
        )
        self.assertTrue(member_serialized["canView"])
        self.assertFalse(member_serialized["canManage"])

        manager_request = self.request(
            "get", "/api/task-management/workspace?view=department", user_id="manager-1",
        )
        self.assertEqual(
            task_permissions.category_permission_level(manager_request, category, self.workspace),
            TaskCategoryPermission.LEVEL_MANAGE,
        )
        manager_serialized = task_views._serialize_category(
            category,
            manager_request,
            self.workspace,
        )
        self.assertTrue(manager_serialized["canManage"])
        for removed_field in (
            "permissionLevel", "aclVisible", "permissions", "effectivePermissions",
        ):
            self.assertNotIn(removed_field, member_serialized)
            self.assertNotIn(removed_field, manager_serialized)

    def test_system_admin_is_implicit_and_not_serialized_as_category_acl(self):
        category = self.make_category("系统管理员标签")
        response = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace",
            user_id="admin-1",
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        item = next(
            row
            for row in self.payload(response)["categoryItems"]
            if row["id"] == str(category.pk)
        )
        self.assertTrue(item["canManage"])
        for removed_field in (
            "permissionLevel", "aclVisible", "permissions", "effectivePermissions",
        ):
            self.assertNotIn(removed_field, item)

    def test_visible_task_includes_plain_category_ancestor_path(self):
        parent = self.make_category("路径父标签")
        child = self.make_category("路径子标签", parent=parent)
        task = self.make_task(
            "路径内可见任务",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_COMPANY,
            recipient_id="member-1",
        )
        task.category = child
        task.save(update_fields=["category"])
        self.place_task_fixtures(task)
        response = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=company",
            user_id="member-1",
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        items = {item["id"]: item for item in data["categoryItems"]}
        self.assertEqual(set(items), {str(parent.pk), str(child.pk)})
        self.assertEqual(items[str(child.pk)]["parentId"], str(parent.pk))
        self.assertFalse(items[str(child.pk)]["parentHidden"])
        self.assertEqual(items[str(parent.pk)]["projectionRole"], "context")
        self.assertFalse(items[str(parent.pk)]["canManage"])
        self.assertNotIn("permissionLevel", items[str(parent.pk)])
        self.assertNotIn("permissions", items[str(parent.pk)])
        self.assertEqual(data["categories"][0]["id"], str(parent.pk))
        self.assertEqual(data["categories"][0]["children"][0]["id"], str(child.pk))

    def test_visible_task_includes_its_category_as_structure_only_context(self):
        category = self.make_category("任务所属的不可见标签")
        task = self.make_task(
            "本人可见但标签不可见的任务",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            recipient_id="member-1",
        )
        task.category = category
        task.save(update_fields=["category"])
        fixture_nodes = self.place_task_fixtures(task)

        response = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace",
            user_id="member-1",
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        row = next(item for item in data["nodes"] if item["id"] == str(fixture_nodes[task.pk].pk))
        self.assertEqual(row["categoryId"], str(category.pk))
        category_row = next(
            item for item in data["categoryItems"]
            if item["id"] == str(category.pk)
        )
        self.assertEqual(category_row["projectionRole"], "context")
        self.assertTrue(category_row["structureOnly"])
        self.assertNotIn("permissionLevel", category_row)

    def test_nonempty_category_delete_is_rejected_for_children_and_tasks(self):
        category = self.make_category("不可删除标签")
        child = self.make_category("标签子节点", parent=category)
        response = task_views.category_item(
            self.request(
                "delete",
                f"/api/task-management/categories/{category.pk}",
            ),
            category.pk,
        )
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "CATEGORY_HAS_CHILDREN")

        child.is_active = False
        child.save(update_fields=["is_active"])
        task = self.make_task("标签内任务")
        task.category = category
        task.save(update_fields=["category"])
        response = task_views.category_item(
            self.request(
                "delete",
                f"/api/task-management/categories/{category.pk}",
            ),
            category.pk,
        )
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "CATEGORY_HAS_TASKS")

    def test_categorized_parent_requires_effective_task_edit_for_child_creation(self):
        grant = TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")
        category = self.make_category("共享标签")
        parent = self.make_task("共享标签父任务", recipient_id="member-1")
        parent.category = category
        parent.save(update_fields=["category"])
        fixture_nodes = self.place_task_fixtures(parent)

        denied = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "只读标签下不应创建",
                    "originScope": TaskItem.ORIGIN_PERSON,
                    "parentNodeId": str(fixture_nodes[parent.pk].pk),
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
                user_id="member-1",
            ),
        )
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        self.assertEqual(self.payload(denied)["code"], "TASK_NODE_CREATE_FORBIDDEN")

        TaskAssignee.objects.create(
            task=parent,
            user_id="member-1",
            user_name="部门成员",
        )
        grant.permission_level = "manage"
        grant.save(update_fields=["permission_level"])
        managed = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "管理标签下的新子任务",
                    "originScope": TaskItem.ORIGIN_PERSON,
                    "parentNodeId": str(fixture_nodes[parent.pk].pk),
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
                user_id="member-1",
            ),
        )
        self.assertEqual(managed.status_code, 201, self.payload(managed))
        created = TaskItem.objects.get(content="管理标签下的新子任务")
        created_node = TaskTreeNode.objects.get(task=created)
        self.assertEqual(created_node.parent_node_id, fixture_nodes[parent.pk].pk)
        self.assertEqual(created_node.category_id, category.pk)

        locally_owned_parent = self.make_task(
            "标签内本人发起的父任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            recipient_id="member-1",
        )
        locally_owned_parent.category = category
        locally_owned_parent.save(update_fields=["category"])
        own_fixture_nodes = self.place_task_fixtures(locally_owned_parent)
        local_edit = task_views.tasks_collection(
            self.request(
                "post",
                "/api/task-management/tasks",
                {
                    "content": "任务本地编辑权创建的子任务",
                    "originScope": TaskItem.ORIGIN_PERSON,
                    "parentNodeId": str(own_fixture_nodes[locally_owned_parent.pk].pk),
                    "recipients": [{"type": "employee", "id": "member-1"}],
                },
                user_id="member-1",
            ),
        )
        self.assertEqual(local_edit.status_code, 201, self.payload(local_edit))
        local_child = TaskItem.objects.get(content="任务本地编辑权创建的子任务")
        self.assertEqual(TaskTreeNode.objects.get(task=local_child).category_id, category.pk)

    def test_task_move_rejects_view_only_categorized_parent(self):
        category = self.make_category("移动父任务标签")
        parent = self.make_task("只读标签父任务", recipient_id="member-1")
        parent.category = category
        parent.save(update_fields=["category"])
        moving = self.make_task(
            "尝试挂入只读标签",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            recipient_id="member-1",
        )

        response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {"parentId": str(parent.pk)},
                user_id="member-1",
            ),
            moving.pk,
        )
        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_PARENT_EDIT_FORBIDDEN")
        moving.refresh_from_db()
        self.assertIsNone(moving.parent_id)
        self.assertIsNone(moving.category_id)

    def test_task_move_to_category_updates_entire_subtree_and_versions(self):
        source = self.make_category("移动来源标签")
        target = self.make_category("移动目标标签")
        root = self.make_task(
            "被移动任务树",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            recipient_id="member-1",
        )
        child = self.make_task(
            "被移动子任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="other-1",
        )
        grandchild = self.make_task(
            "被移动孙任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="other-1",
        )
        root.category = source
        child.parent = root
        child.category = source
        grandchild.parent = child
        grandchild.category = source
        root.save(update_fields=["category"])
        child.save(update_fields=["parent", "category"])
        grandchild.save(update_fields=["parent", "category"])

        response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{root.pk}/move",
                {
                    "targetType": "category",
                    "targetId": str(target.pk),
                },
            ),
            root.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        root.refresh_from_db()
        child.refresh_from_db()
        grandchild.refresh_from_db()
        self.assertIsNone(root.parent_id)
        self.assertEqual(
            {root.category_id, child.category_id, grandchild.category_id},
            {target.pk},
        )
        self.assertEqual(root.version, 2)
        self.assertEqual(child.version, 2)
        self.assertEqual(grandchild.version, 2)

    def test_task_move_to_view_only_category_is_rejected(self):
        target = self.make_category(
            "不可写目标标签",
            level=TaskCategoryPermission.LEVEL_VIEW,
        )
        task = self.make_task(
            "不能移入只读标签",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            recipient_id="member-1",
        )
        response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{task.pk}/move",
                {
                    "targetType": "category",
                    "targetId": str(target.pk),
                },
                user_id="member-1",
            ),
            task.pk,
        )
        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "CATEGORY_MANAGE_FORBIDDEN")
        task.refresh_from_db()
        self.assertIsNone(task.category_id)

    def test_category_create_ignores_legacy_permissions_payload(self):
        response = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {
                "name": "接口创建标签",
                "sortOrder": 3,
                "permissions": [
                    {
                        "permissionLevel": "view",
                        "scopeType": "employee",
                        "targetId": "member-1",
                    },
                    {
                        "permissionLevel": "manage",
                        "scopeType": "employee",
                        "targetId": "member-1",
                    },
                ],
            },
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        category = TaskCategory.objects.get(name="接口创建标签")
        # Explicit positions are clamped to the current sibling range.
        self.assertEqual(category.sort_order, 0)
        self.assertFalse(TaskCategoryPermission.objects.filter(category=category).exists())
        item = self.payload(response)["item"]
        self.assertNotIn("permissions", item)
        self.assertNotIn("effectivePermissions", item)

    def test_category_create_preserves_name_beyond_previous_limit(self):
        long_name = "不截断的纯标签节点" * 1500

        response = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {"name": long_name},
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        category = TaskCategory.objects.get(pk=int(self.payload(response)["item"]["id"]))
        self.assertEqual(category.name, long_name)
        self.assertEqual(self.payload(response)["item"]["name"], long_name)

    def test_category_patch_same_parent_uses_tree_structure_permission(self):
        parent = self.make_category(
            "部门现有父标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        child = self.make_category(
            "部门子标签",
            parent=parent,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{child.pk}",
                {
                    "name": "已重命名子标签",
                    "parentId": str(parent.pk),
                },
                user_id="member-1",
            ),
            child.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        child.refresh_from_db()
        self.assertEqual(child.name, "已重命名子标签")
        self.assertEqual(child.parent_id, parent.pk)

    def test_category_patch_updates_details_and_preserves_legacy_acl_rows(self):
        source_parent = self.make_category("组合更新原父标签")
        target_parent = self.make_category("组合更新目标父标签")
        category = self.make_category("组合更新前标签", parent=source_parent)
        TaskCategoryPermission.objects.create(
            category=category,
            permission_level=TaskCategoryPermission.LEVEL_VIEW,
            scope_type=TaskCategoryPermission.SCOPE_EMPLOYEE,
            target_id="other-1",
            target_name="其他成员",
        )

        response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{category.pk}",
                {
                    "name": "组合更新后标签",
                    "parentId": str(target_parent.pk),
                    "permissions": [
                        {
                            "permissionLevel": "view",
                            "scopeType": "employee",
                            "targetId": "member-1",
                        },
                        {
                            "permissionLevel": "manage",
                            "scopeType": "employee",
                            "targetId": "member-1",
                        },
                    ],
                },
            ),
            category.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["revision"], "2")
        self.assertEqual(data["orgRevision"], 17)
        self.assertEqual(data["item"]["name"], "组合更新后标签")
        self.assertEqual(data["item"]["parentId"], str(target_parent.pk))
        self.assertNotIn("permissions", data["item"])
        self.assertNotIn("effectivePermissions", data["item"])

        category.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(category.name, "组合更新后标签")
        self.assertEqual(category.parent_id, target_parent.pk)
        self.assertEqual(self.workspace.revision, 2)
        permission = TaskCategoryPermission.objects.get(category=category)
        self.assertEqual(permission.target_id, "other-1")
        self.assertEqual(permission.permission_level, TaskCategoryPermission.LEVEL_VIEW)

    def test_category_patch_ignores_invalid_legacy_permissions_payload(self):
        source_parent = self.make_category("失败更新原父标签")
        target_parent = self.make_category("失败更新目标父标签")
        category = self.make_category("失败更新前标签", parent=source_parent)
        existing = TaskCategoryPermission.objects.create(
            category=category,
            permission_level=TaskCategoryPermission.LEVEL_VIEW,
            scope_type=TaskCategoryPermission.SCOPE_EMPLOYEE,
            target_id="other-1",
            target_name="其他成员",
        )

        response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{category.pk}",
                {
                    "name": "忽略旧权限后的标签名",
                    "parentId": str(target_parent.pk),
                    "permissions": [{
                        "permissionLevel": "manage",
                        "scopeType": "employee",
                        "targetId": "inactive-1",
                    }],
                },
            ),
            category.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        category.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(category.name, "忽略旧权限后的标签名")
        self.assertEqual(category.parent_id, target_parent.pk)
        self.assertEqual(self.workspace.revision, 2)
        self.assertEqual(
            list(TaskCategoryPermission.objects.filter(category=category).values_list("pk", flat=True)),
            [existing.pk],
        )

    def test_category_patch_with_legacy_payload_still_requires_write_context(self):
        category = self.make_category("缺少组织版本的标签")
        response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{category.pk}",
                {
                    "revision": "1",
                    "name": "不应保存的标签名",
                    "permissions": [],
                },
                include_write_context=False,
            ),
            category.pk,
        )

        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORG_REVISION_REQUIRED")
        category.refresh_from_db()
        self.assertEqual(category.name, "缺少组织版本的标签")

    def test_category_patch_org_revision_race_rolls_back_details(self):
        source_parent = self.make_category("组织变化原父标签")
        target_parent = self.make_category("组织变化目标父标签")
        category = self.make_category("组织变化前标签", parent=source_parent)
        existing = TaskCategoryPermission.objects.create(
            category=category,
            permission_level=TaskCategoryPermission.LEVEL_VIEW,
            scope_type=TaskCategoryPermission.SCOPE_EMPLOYEE,
            target_id="other-1",
            target_name="其他成员",
        )
        request = self.request(
            "patch",
            f"/api/task-management/categories/{category.pk}",
            {
                "name": "组织变化后不应保存",
                "parentId": str(target_parent.pk),
                "permissions": [{
                    "permissionLevel": "manage",
                    "scopeType": "employee",
                    "targetId": "member-1",
                }],
            },
        )
        request.task_org_snapshot = None
        with patch.object(
            task_views,
            "_org_snapshot",
            side_effect=[([], list(self.employees), 17), ([], list(self.employees), 18)],
        ):
            response = task_views.category_item(request, category.pk)

        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORG_REVISION_CONFLICT")
        category.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(category.name, "组织变化前标签")
        self.assertEqual(category.parent_id, source_parent.pk)
        self.assertEqual(self.workspace.revision, 1)
        self.assertEqual(
            list(TaskCategoryPermission.objects.filter(category=category).values_list("pk", flat=True)),
            [existing.pk],
        )

    def test_category_patch_without_permissions_still_requires_org_revision(self):
        category = self.make_category("旧版更新标签")
        existing = TaskCategoryPermission.objects.create(
            category=category,
            permission_level=TaskCategoryPermission.LEVEL_VIEW,
            scope_type=TaskCategoryPermission.SCOPE_EMPLOYEE,
            target_id="other-1",
            target_name="其他成员",
        )
        response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{category.pk}",
                {"revision": "1", "name": "旧版更新后的标签"},
                include_write_context=False,
            ),
            category.pk,
        )

        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "ORG_REVISION_REQUIRED")
        category.refresh_from_db()
        self.assertEqual(category.name, "旧版更新标签")
        self.assertTrue(TaskCategoryPermission.objects.filter(pk=existing.pk).exists())

    def test_category_move_uses_tree_permission_not_legacy_acl(self):
        source_parent = self.make_category("标签移动来源父级")
        moving = self.make_category(
            "待移动标签",
            parent=source_parent,
            level=TaskCategoryPermission.LEVEL_MANAGE,
        )
        destination = self.make_category(
            "标签移动只读目标",
            level=TaskCategoryPermission.LEVEL_VIEW,
        )
        response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving.pk}",
                {"parentId": str(destination.pk)},
                user_id="member-1",
            ),
            moving.pk,
        )
        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "CATEGORY_MANAGE_FORBIDDEN")
        moving.refresh_from_db()
        self.assertEqual(moving.parent_id, source_parent.pk)

        response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving.pk}",
                {"parentId": str(destination.pk)},
            ),
            moving.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        moving.refresh_from_db()
        self.assertEqual(moving.parent_id, destination.pk)

    def test_category_permission_routes_are_removed(self):
        for path in (
            "/api/task-management/categories/1/permissions",
            "/api/task-management/settings/categories/1/permissions",
        ):
            with self.subTest(path=path), self.assertRaises(Resolver404):
                resolve(path)

    def test_direct_task_create_requires_manage_but_subtask_mismatch_is_rejected(self):
        readonly = self.make_category("任务创建只读标签")
        denied = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "不应直接创建",
                "originScope": TaskItem.ORIGIN_PERSON,
                "categoryId": str(readonly.pk),
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
            user_id="member-1",
        ))
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        self.assertEqual(self.payload(denied)["code"], "CATEGORY_MANAGE_FORBIDDEN")

        writable = self.make_category(
            "部门可写标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        created = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "允许直接创建",
                "originScope": TaskItem.ORIGIN_PERSON,
                "categoryId": str(writable.pk),
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
            user_id="member-1",
        ))
        self.assertEqual(created.status_code, 201, self.payload(created))
        parent = TaskItem.objects.get(content="允许直接创建")

        other_category = self.make_category(
            "不匹配标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        mismatch = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "标签不匹配子任务",
                "originScope": TaskItem.ORIGIN_PERSON,
                "parentId": str(parent.pk),
                "categoryId": str(other_category.pk),
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
            user_id="member-1",
        ))
        self.assertEqual(mismatch.status_code, 400, self.payload(mismatch))
        self.assertEqual(self.payload(mismatch)["code"], "TASK_CATEGORY_MISMATCH")

    def test_task_patch_category_updates_descendants(self):
        target = self.make_category("编辑移入目标标签")
        root = self.make_task(
            "编辑移动根任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            recipient_id="member-1",
        )
        child = self.make_task("编辑移动子任务")
        child.parent = root
        child.save(update_fields=["parent"])

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{root.pk}",
                {"categoryId": str(target.pk)},
            ),
            root.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        root.refresh_from_db()
        child.refresh_from_db()
        self.assertEqual(root.category_id, target.pk)
        self.assertEqual(child.category_id, target.pk)
        self.assertEqual(root.version, 2)
        self.assertEqual(child.version, 2)

    def test_task_patch_rejects_non_admin_move_to_company_fixed_root(self):
        company_parent = self.make_task(
            "公司树上级任务",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        moving = self.make_task(
            "部门在公司树内拆出的待提升任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_COMPANY,
            recipient_id="other-1",
        )
        moving.parent = company_parent
        moving.save(update_fields=["parent"])

        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{moving.pk}",
                {"parentId": None, "categoryId": None},
                user_id="member-1",
            ),
            moving.pk,
        )

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TREE_ROOT_FORBIDDEN")
        moving.refresh_from_db()
        self.assertEqual(moving.parent_id, company_parent.pk)

    def test_task_move_rejects_non_admin_move_to_company_fixed_root(self):
        company_parent = self.make_task(
            "公司树拖拽上级任务",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        moving = self.make_task(
            "部门在公司树内拖拽的待提升任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_COMPANY,
            recipient_id="other-1",
        )
        moving.parent = company_parent
        moving.save(update_fields=["parent"])

        response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {"parentId": None, "categoryId": None},
                user_id="member-1",
            ),
            moving.pk,
        )

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TREE_ROOT_FORBIDDEN")
        moving.refresh_from_db()
        self.assertEqual(moving.parent_id, company_parent.pk)

    def test_task_move_to_plain_category_requires_department_manager(self):
        self.revoke_department_member_management()
        category = self.make_category(
            "部门主管可管理的部门标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        parent = self.make_task(
            "标签内上级任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=self.department,
            recipient_id="member-1",
        )
        moving = self.make_task(
            "提升为标签根任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=self.department,
            recipient_id="member-1",
        )
        parent.category = category
        parent.save(update_fields=["category"])
        moving.parent = parent
        moving.category = category
        moving.save(update_fields=["parent", "category"])
        TaskAssignee.objects.create(
            task=moving,
            user_id="manager-1",
            user_name="部门负责人",
        )

        rejected_member_patch = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{moving.pk}",
                {"parentId": None},
                user_id="member-1",
            ),
            moving.pk,
        )
        self.assertEqual(
            rejected_member_patch.status_code,
            403,
            self.payload(rejected_member_patch),
        )
        self.assertEqual(
            self.payload(rejected_member_patch)["code"],
            "TASK_MOVE_FORBIDDEN",
        )

        rejected_member = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {"parentId": None},
                user_id="member-1",
            ),
            moving.pk,
        )
        self.assertEqual(
            rejected_member.status_code,
            403,
            self.payload(rejected_member),
        )
        self.assertEqual(
            self.payload(rejected_member)["code"],
            "TASK_MOVE_FORBIDDEN",
        )
        moving.refresh_from_db()
        self.assertEqual(moving.parent_id, parent.pk)

        response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {"parentId": None},
                user_id="manager-1",
            ),
            moving.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        moving.refresh_from_db()
        self.assertIsNone(moving.parent_id)
        self.assertEqual(moving.category_id, category.pk)

    def test_task_delete_rejects_unauthorized_child_promotion_to_company_root(self):
        parent = self.make_task(
            "公司根下的部门来源父任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_COMPANY,
            recipient_id="other-1",
        )
        child = self.make_task(
            "不能被间接提升到公司根的子任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_COMPANY,
            recipient_id="other-1",
        )
        child.parent = parent
        child.save(update_fields=["parent"])

        response = task_views.task_item(
            self.request(
                "delete",
                f"/api/task-management/tasks/{parent.pk}",
                user_id="member-1",
            ),
            parent.pk,
        )

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TREE_ROOT_FORBIDDEN")
        parent.refresh_from_db()
        child.refresh_from_db()
        self.assertFalse(parent.is_deleted)
        self.assertEqual(child.parent_id, parent.pk)

    def test_workspace_exposes_fixed_projection_roots_even_when_empty(self):
        company = self.payload(task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=company",
        )))
        department = self.payload(task_views.workspace(self.request(
            "get",
            (
                "/api/task-management/workspace?view=department"
                f"&departmentId={self.department.pk}"
            ),
            user_id="member-1",
        )))
        personal = self.payload(task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=person",
            user_id="member-1",
        )))

        self.assertEqual(
            [row["id"] for row in company["projectionRoots"]],
            ["scope-root:company"],
        )
        self.assertEqual(
            [row["id"] for row in department["projectionRoots"]],
            ["scope-root:company", "scope-root:department"],
        )
        self.assertEqual(
            [row["id"] for row in personal["projectionRoots"]],
            ["scope-root:personal"],
        )
        department_root = department["projectionRoots"][1]
        self.assertEqual(department_root["treeDepartmentId"], str(self.department.pk))
        self.assertEqual(department_root["subjectName"], self.department.name)
        self.assertTrue(department_root["canCreateCategory"])
        self.assertTrue(department_root["canAcceptDrop"])
        self.assertFalse(department["projectionRoots"][0]["canAcceptDrop"])
        self.assertTrue(personal["projectionRoots"][0]["canCreateTask"])

    def test_legacy_category_acl_does_not_make_company_nodes_writable(self):
        managed_category = self.make_category(
            "部门可管理的公司标签",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            scope_type=TaskCategoryPermission.SCOPE_DEPARTMENT,
            target_id=str(self.department.pk),
        )
        viewed_category = self.make_category(
            "部门只读的公司标签",
            level=TaskCategoryPermission.LEVEL_VIEW,
            scope_type=TaskCategoryPermission.SCOPE_DEPARTMENT,
            target_id=str(self.department.pk),
        )
        managed_task = self.make_task(
            "历史管理授权位置",
            assignee_user_id="member-1",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        viewed_task = self.make_task(
            "历史查看授权位置",
            assignee_user_id="member-1",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        managed_node = TaskTreeNode.objects.create(
            task=managed_task,
            category=managed_category,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        viewed_node = TaskTreeNode.objects.create(
            task=viewed_task,
            category=viewed_category,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        response = task_views.workspace(self.request(
            "get",
            (
                "/api/task-management/workspace?view=department"
                f"&departmentId={self.department.pk}"
            ),
            user_id="member-1",
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        nodes = {row["id"]: row for row in self.payload(response)["nodes"]}
        for node in (nodes[str(managed_node.pk)], nodes[str(viewed_node.pk)]):
            self.assertFalse(node["canMoveNode"])
            self.assertFalse(node["canRemoveNode"])
            self.assertFalse(node["canCreateNode"])
            self.assertTrue(node["isTreeProjection"])

    def test_department_projection_separates_company_and_local_department_trees(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")
        company_acl_category = self.make_category(
            "共用计划",
            level=TaskCategoryPermission.LEVEL_VIEW,
            scope_type=TaskCategoryPermission.SCOPE_DEPARTMENT,
            target_id=str(self.department.pk),
        )
        self.make_category("无关公司标签")
        local_category = self.make_category(
            "共用计划",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        company_parent = self.make_task(
            "公司下发",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        company_parent.category = company_acl_category
        company_parent.save(update_fields=["category"])
        department_child = self.make_task(
            "部门在公司树内拆出的子任务",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_COMPANY,
            recipient_id="other-1",
        )
        department_child.parent = company_parent
        department_child.save(update_fields=["parent"])
        local_task = self.make_task(
            "部门本地任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=self.department,
            recipient_id="other-1",
        )
        self.make_task("未发给研发部", recipient_id="other-1")
        fixture_nodes = self.place_task_fixtures(company_parent, department_child, local_task)

        response = task_views.workspace(self.request(
            "get",
            (
                "/api/task-management/workspace?view=department"
                f"&departmentId={self.department.pk}"
            ),
            user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        tasks = {row["id"]: row for row in data["tasks"]}
        self.assertEqual(
            set(tasks),
            {str(company_parent.pk), str(department_child.pk), str(local_task.pk)},
        )
        nodes = {row["taskId"]: row for row in data["nodes"]}
        self.assertEqual(
            nodes[str(department_child.pk)]["parentNodeId"],
            str(fixture_nodes[company_parent.pk].pk),
        )
        self.assertEqual(
            nodes[str(company_parent.pk)]["projectionRootId"],
            "scope-root:company",
        )
        self.assertEqual(
            nodes[str(department_child.pk)]["projectionRootId"],
            "scope-root:company",
        )
        self.assertTrue(nodes[str(department_child.pk)]["canEditTask"])
        self.assertFalse(nodes[str(department_child.pk)]["canMoveNode"])
        self.assertEqual(
            nodes[str(local_task.pk)]["projectionRootId"],
            "scope-root:department",
        )
        categories = {row["id"]: row for row in data["categoryItems"]}
        self.assertEqual(
            set(categories),
            {str(company_acl_category.pk), str(local_category.pk)},
        )
        self.assertEqual(
            categories[str(company_acl_category.pk)]["projectionRootId"],
            "scope-root:company",
        )
        self.assertEqual(categories[str(company_acl_category.pk)]["projectionRole"], "context")
        self.assertFalse(categories[str(company_acl_category.pk)]["canManage"])
        self.assertEqual(
            categories[str(local_category.pk)]["projectionRootId"],
            "scope-root:department",
        )
        self.assertTrue(categories[str(local_category.pk)]["canManage"])
        self.assertNotIn("permissionLevel", categories[str(local_category.pk)])

    def test_four_views_partition_company_department_others_and_personal_trees(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")
        company_task = self.make_task("公司给我")
        department_task = self.make_task(
            "部门给我",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=self.department,
        )
        person_task = self.make_task(
            "其他人给我",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="other-1",
        )
        own_personal_task = self.make_task(
            "我的个人树任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="member-1",
            recipient_id="other-1",
        )
        department_only = self.make_task(
            "公司只给部门",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        own_empty_category = self.make_category(
            "个人空标签",
            tree_scope=TaskCategory.TREE_PERSON,
            tree_user_id="member-1",
        )
        self.place_task_fixtures(company_task, department_task, person_task, own_personal_task, department_only)

        response = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=personal",
            user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        tasks = {row["id"]: row for row in data["tasks"]}
        self.assertEqual(set(tasks), {str(own_personal_task.pk)})
        category = next(
            row for row in data["categoryItems"]
            if row["id"] == str(own_empty_category.pk)
        )
        self.assertEqual(category["projectionRootId"], "scope-root:personal")
        self.assertTrue(category["canManage"])
        self.assertNotIn("permissionLevel", category)

        expectations = (
            ("company", {company_task.pk, department_only.pk}, "scope-root:company"),
            ("department", {department_task.pk}, "scope-root:department"),
            ("others", set(), "scope-root:personal"),
        )
        for view, task_ids, root_id in expectations:
            with self.subTest(view=view):
                result = self.payload(task_views.workspace(self.request(
                    "get", f"/api/task-management/workspace?view={view}", user_id="member-1",
                )))
                self.assertEqual({int(row["id"]) for row in result["tasks"]}, task_ids)
                self.assertEqual({row["projectionRootId"] for row in result["nodes"]}, {root_id} if task_ids else set())
                self.assertEqual([row["id"] for row in result["projectionRoots"]], [root_id])
        others = self.payload(task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=others", user_id="member-1",
        )))
        self.assertEqual(others["nodes"], [], "another user's private layout is never exposed")
        personal = self.payload(task_views.workspace(self.request("get", "/workspace?view=personal_work", user_id="member-1")))
        self.assertIn(str(person_task.pk), personal["todoTaskIds"])

    def test_personal_work_returns_only_authorized_outgoing_task_ids(self):
        issued = self.make_task("我交办的公司任务", origin_user_id="admin-1", assignee_user_id="member-1")
        self.place_task_fixtures(issued)
        self_only = self.make_task("自己负责", origin_user_id="admin-1", assignee_user_id="admin-1")
        self.place_task_fixtures(self_only)
        hidden = self.make_task(
            "无权查看的创建任务", origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="manager-1", tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="manager-1", assignee_user_id="manager-1",
        )
        hidden.created_by_user_id = "member-1"
        hidden.save(update_fields=["created_by_user_id"])
        self.place_task_fixtures(hidden)

        admin = self.payload(task_views.workspace(self.request(
            "get", "/workspace?view=personal_work", user_id="admin-1",
        )))
        self.assertIn(str(issued.pk), admin["outgoingTaskIds"])
        self.assertNotIn(str(self_only.pk), admin["outgoingTaskIds"])
        self.assertIn(str(issued.pk), admin["todoTaskIds"])
        member = self.payload(task_views.workspace(self.request(
            "get", "/workspace?view=personal_work", user_id="member-1",
        )))
        self.assertNotIn(str(hidden.pk), member["outgoingTaskIds"])
        self.assertNotIn(str(hidden.pk), {row["id"] for row in member["tasks"]})

    def test_others_view_keeps_external_person_tree_structure_read_only(self):
        delegated_category = self.make_category(
            "另一个人的人员树标签",
            tree_scope=TaskCategory.TREE_PERSON,
            tree_user_id="other-1",
            level=TaskCategoryPermission.LEVEL_MANAGE,
        )
        delegated_task = self.make_task(
            "其他人发给本人且已授权管理位置",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="other-1",
        )
        delegated_node = TaskTreeNode.objects.create(
            task=delegated_task,
            tree_scope=TaskTreeNode.TREE_PERSON,
            tree_user_id="other-1",
            category=delegated_category,
        )
        second_owner_task = self.make_task(
            "另一棵他人树的任务",
            assignee_user_id="member-1",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="admin-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="admin-1",
        )
        private_task = self.make_task(
            "无权查看的他人任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="other-1",
            recipient_id="other-1",
        )
        own_task = self.make_task(
            "当前用户的个人树任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="member-1",
            recipient_id="other-1",
        )
        self.place_task_fixtures(second_owner_task, private_task, own_task)

        response = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=others", user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["nodes"], [], "legacy category grants cannot reveal a private tree")
        self.assertEqual(data["categoryItems"], [])
        personal = self.payload(task_views.workspace(self.request("get", "/workspace?view=personal_work", user_id="member-1")))
        self.assertTrue({str(delegated_task.pk), str(second_owner_task.pk)}.issubset(set(personal["todoTaskIds"])))
        self.assertFalse(any(row["treeUserId"] != "member-1" for row in personal["nodes"]))

    def test_department_aggregate_ignores_external_recipient_and_legacy_category_acl(self):
        external_department = self.make_auth_department("外部部门")
        source = self.make_category(
            "个人投影的部门来源标签",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        destination = self.make_category(
            "个人投影的部门目标标签",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        task = self.make_task(
            "投给本人的部门任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=external_department,
            origin_user_id="manager-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=external_department,
        )
        node = TaskTreeNode.objects.create(
            task=task,
            category=source,
            tree_scope=TaskTreeNode.TREE_DEPARTMENT,
            tree_department=external_department,
        )

        response = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=department", user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        categories = {row["id"]: row for row in data["categoryItems"]}
        self.assertNotIn(str(source.pk), categories)
        self.assertNotIn(str(destination.pk), categories)
        self.assertEqual(data["tasks"], [])
        self.assertEqual(data["nodes"], [])
        self.assertNotIn(
            str(external_department.pk),
            {row["id"] for row in data["departmentRoots"]},
        )
        self.assertFalse(data["projectionRoots"][0]["canAcceptDrop"])

        move = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{node.pk}/move",
                {
                    "targetType": "category",
                    "targetId": str(destination.pk),
                    "treeScope": "department",
                    "treeDepartmentId": str(external_department.pk),
                    "nodeVersion": str(node.version),
                },
                user_id="member-1",
            ),
            node.pk,
        )
        self.assertEqual(move.status_code, 404, self.payload(move))
        self.assertEqual(self.payload(move)["code"], "TASK_NODE_NOT_FOUND")
        node.refresh_from_db()
        self.assertEqual(node.category_id, source.pk)
        self.assertEqual(node.tree_department_id, external_department.pk)

    def test_department_aggregate_category_update_requires_department_manager(self):
        external_department = self.make_auth_department(
            "外部标签部门",
            manager_user_id="manager-1",
            member_ids=("member-1",),
        )
        self.revoke_department_member_management(external_department)
        source_parent = self.make_category(
            "部门标签来源父级",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        moving = self.make_category(
            "需要改动的部门标签",
            parent=source_parent,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        destination = self.make_category(
            "部门标签目标父级",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        readonly = self.make_category(
            "无管理权限的同级标签",
            level=TaskCategoryPermission.LEVEL_VIEW,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        response = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=department", user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, self.payload(response))
        categories = {row["id"]: row for row in self.payload(response)["categoryItems"]}
        for category in (source_parent, moving, destination, readonly):
            self.assertEqual(categories[str(category.pk)]["projectionRole"], "direct")
            self.assertFalse(categories[str(category.pk)]["canManage"])

        rejected_member_rename = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving.pk}",
                {"name": "普通成员不应修改"},
                user_id="member-1",
            ),
            moving.pk,
        )
        self.assertEqual(
            rejected_member_rename.status_code,
            403,
            self.payload(rejected_member_rename),
        )
        self.assertEqual(
            self.payload(rejected_member_rename)["code"],
            "CATEGORY_MANAGE_FORBIDDEN",
        )
        rejected_member_move = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving.pk}",
                {"parentId": str(destination.pk)},
                user_id="member-1",
            ),
            moving.pk,
        )
        self.assertEqual(
            rejected_member_move.status_code,
            403,
            self.payload(rejected_member_move),
        )

        manager_response = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=department", user_id="manager-1",
        ))
        self.assertEqual(manager_response.status_code, 200, self.payload(manager_response))
        manager_categories = {
            row["id"]: row for row in self.payload(manager_response)["categoryItems"]
        }
        for category in (source_parent, moving, destination, readonly):
            self.assertTrue(manager_categories[str(category.pk)]["canManage"])

        rename = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving.pk}",
                {"name": "已修改的部门标签"},
                user_id="manager-1",
            ),
            moving.pk,
        )
        self.assertEqual(rename.status_code, 200, self.payload(rename))
        move = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving.pk}",
                {"parentId": str(destination.pk)},
                user_id="manager-1",
            ),
            moving.pk,
        )
        self.assertEqual(move.status_code, 200, self.payload(move))
        moving.refresh_from_db()
        self.assertEqual(moving.name, "已修改的部门标签")
        self.assertEqual(moving.parent_id, destination.pk)
        self.assertEqual(moving.tree_department_id, external_department.pk)

        renamed_legacy_view = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{readonly.pk}",
                {"name": "部门主管可修改"},
                user_id="manager-1",
            ),
            readonly.pk,
        )
        self.assertEqual(renamed_legacy_view.status_code, 200, self.payload(renamed_legacy_view))
        moved_to_legacy_view = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving.pk}",
                {"parentId": str(readonly.pk)},
                user_id="manager-1",
            ),
            moving.pk,
        )
        self.assertEqual(moved_to_legacy_view.status_code, 200, self.payload(moved_to_legacy_view))
        rejected_outsider = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{readonly.pk}",
                {"name": "外部人员不能修改"},
                user_id="other-1",
            ),
            readonly.pk,
        )
        self.assertEqual(rejected_outsider.status_code, 403, self.payload(rejected_outsider))
        self.assertEqual(self.payload(rejected_outsider)["code"], "CATEGORY_MANAGE_FORBIDDEN")
        moving.refresh_from_db()
        readonly.refresh_from_db()
        self.assertEqual(moving.parent_id, readonly.pk)
        self.assertEqual(readonly.name, "部门主管可修改")

    def test_department_manager_moves_between_plain_categories_but_revoked_member_is_read_only(self):
        external_department = self.make_auth_department(
            "外部部门",
            manager_user_id="manager-1",
            member_ids=("member-1",),
        )
        self.revoke_department_member_management(external_department)
        managed = self.make_category(
            "可管理标签",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        viewed = self.make_category(
            "只读标签",
            level=TaskCategoryPermission.LEVEL_VIEW,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        managed_task = self.make_task("可移动任务")
        viewed_task = self.make_task("只读位置任务")
        TaskAssignee.objects.bulk_create([
            TaskAssignee(
                task=task,
                user_id="manager-1",
                user_name="部门负责人",
            )
            for task in (managed_task, viewed_task)
        ])
        managed_node = TaskTreeNode.objects.create(
            task=managed_task,
            category=managed,
            tree_scope=TaskTreeNode.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        viewed_node = TaskTreeNode.objects.create(
            task=viewed_task,
            category=viewed,
            tree_scope=TaskTreeNode.TREE_DEPARTMENT,
            tree_department=external_department,
        )
        response = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=department", user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        categories = {row["id"]: row for row in data["categoryItems"]}
        nodes = {row["id"]: row for row in data["nodes"]}
        self.assertFalse(categories[str(managed.pk)]["canManage"])
        self.assertFalse(categories[str(viewed.pk)]["canManage"])
        self.assertFalse(nodes[str(managed_node.pk)]["canMoveNode"])
        self.assertFalse(nodes[str(viewed_node.pk)]["canMoveNode"])

        rejected_member_move = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{managed_node.pk}/move",
                {"categoryId": str(viewed.pk), "nodeVersion": str(managed_node.version)},
                user_id="member-1",
            ),
            managed_node.pk,
        )
        self.assertEqual(
            rejected_member_move.status_code,
            403,
            self.payload(rejected_member_move),
        )
        self.assertEqual(
            self.payload(rejected_member_move)["code"],
            "TASK_NODE_MOVE_FORBIDDEN",
        )

        manager_response = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=department", user_id="manager-1",
        ))
        self.assertEqual(manager_response.status_code, 200, self.payload(manager_response))
        manager_data = self.payload(manager_response)
        manager_categories = {row["id"]: row for row in manager_data["categoryItems"]}
        manager_nodes = {row["id"]: row for row in manager_data["nodes"]}
        self.assertTrue(manager_categories[str(managed.pk)]["canManage"])
        self.assertTrue(manager_categories[str(viewed.pk)]["canManage"])
        self.assertTrue(manager_nodes[str(managed_node.pk)]["canMoveNode"])
        self.assertTrue(manager_nodes[str(viewed_node.pk)]["canMoveNode"])

        moved = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{managed_node.pk}/move",
                {"categoryId": str(viewed.pk), "nodeVersion": str(managed_node.version)},
                user_id="manager-1",
            ),
            managed_node.pk,
        )
        self.assertEqual(moved.status_code, 200, self.payload(moved))
        managed_node.refresh_from_db()
        self.assertEqual(managed_node.category_id, viewed.pk)
        successful_version = managed_node.version

        rejected_root = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{managed_node.pk}/move",
                {"treeScope": "company", "nodeVersion": str(managed_node.version)},
                user_id="manager-1",
            ),
            managed_node.pk,
        )
        self.assertEqual(rejected_root.status_code, 403, self.payload(rejected_root))
        self.assertEqual(self.payload(rejected_root)["code"], "TREE_ROOT_FORBIDDEN")
        rejected_mismatch = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{viewed_node.pk}/move",
                {
                    "categoryId": str(managed.pk),
                    "treeScope": "company",
                    "nodeVersion": str(viewed_node.version),
                },
                user_id="manager-1",
            ),
            viewed_node.pk,
        )
        self.assertEqual(rejected_mismatch.status_code, 400, self.payload(rejected_mismatch))
        self.assertEqual(self.payload(rejected_mismatch)["code"], "TREE_SCOPE_MISMATCH")
        managed_node.refresh_from_db()
        viewed_node.refresh_from_db()
        self.assertEqual(managed_node.category_id, viewed.pk)
        self.assertEqual(viewed_node.category_id, viewed.pk)
        self.assertGreater(successful_version, 1)
        self.assertEqual(managed_node.version, successful_version)
        self.assertEqual(viewed_node.version, 1)

    def test_personal_work_supervisor_initializes_subject_dates_only_after_authorization(self):
        self.make_auth_department("产品组", parent=self.department, member_ids=("other-1",))
        path = "/api/task-management/workspace?view=personal_work&userId=other-1"
        denied = task_views.workspace(self.request("get", path, user_id="member-1"))
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        self.assertFalse(TaskTodoTimelineVersion.objects.filter(owner_user_id="other-1").exists())
        denied_manager = task_views.workspace(self.request("get", path, user_id="manager-1"))
        self.assertEqual(denied_manager.status_code, 403, self.payload(denied_manager))
        self.assertFalse(TaskTodoTimelineVersion.objects.filter(owner_user_id="other-1").exists())
        TaskDepartmentMember.objects.create(department=self.department, user_id="other-1", user_name="其他成员")
        result = task_views.workspace(self.request("get", path, user_id="manager-1"))
        self.assertEqual(result.status_code, 200, self.payload(result))
        self.assertTrue(TaskTodoTimelineVersion.objects.filter(owner_user_id="other-1").exists())
        self.assertFalse(TaskTodoTimelineVersion.objects.filter(owner_user_id="manager-1").exists())
        self.assertTrue(self.payload(result)["personalWorkReadOnly"])

    def test_personal_work_people_follow_own_department_with_read_only_subject_projection(self):
        child = self.make_auth_department("产品组", parent=self.department)
        grandchild = self.make_auth_department("测试小组", parent=child, member_ids=("other-1",))
        path = "/api/task-management/workspace?view=personal_work&userId=other-1"
        denied = task_views.workspace(self.request("get", path, user_id="manager-1"))
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        TaskDepartmentMember.objects.create(department=self.department, user_id="other-1", user_name="其他成员")
        visible = self.make_task(
            "下级部门任务", origin_scope="department", origin_department=grandchild,
            tree_scope="department", tree_department=grandchild, assignee_user_id="other-1",
            recipient_id="other-1",
        )
        private = self.make_task(
            "私人任务", origin_scope="person", origin_user_id="other-1",
            tree_scope="person", tree_user_id="other-1", assignee_user_id="other-1",
            recipient_id="other-1",
        )
        custom_view = TaskUserView.objects.create(owner_user_id="other-1", name="未共享的自定义视图")
        custom_only = self.make_task(
            "只在自定义视图", origin_scope="person", origin_user_id="other-1",
            tree_scope="person", tree_user_id="other-1", recipient_id="other-1",
        )
        TaskTreeNode.objects.create(
            task=custom_only, tree_scope="person", tree_user_id="other-1", tree_view=custom_view,
        )
        attachment = TaskAttachment.objects.create(
            task=private, file="task_attachments/personal-work.txt",
            original_name="personal-work.txt", mime_type="text/plain", size=4,
            uploaded_by_user_id="other-1",
        )
        TaskTodoTimelineVersion.objects.create(
            owner_user_id="other-1", effective_date=date(1, 1, 1), version=1,
            categories=[
                {"id": "100", "name": "必要父路径", "parentId": ""},
                {"id": "101", "name": "可见任务标签", "parentId": "100"},
                {"id": "102", "name": "私人任务标签", "parentId": "100"},
                {"id": "103", "name": "无关标签", "parentId": ""},
            ],
            task_placements={
                str(visible.pk): {"categoryId": "101", "parentTaskId": "", "sortOrder": 0},
                str(private.pk): {"categoryId": "102", "parentTaskId": "", "sortOrder": 1},
            },
        )
        path = "/api/task-management/workspace?view=personal_work&userId=other-1"
        response = task_views.workspace(self.request("get", path, user_id="manager-1"))
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertTrue(data["personalWorkReadOnly"])
        self.assertEqual(data["userId"], "other-1")
        self.assertIn("other-1", {row["userId"] for row in data["personalWorkPeople"]})
        self.assertIn(str(visible.pk), {row["id"] for row in data["tasks"]})
        owner = self.payload(task_views.workspace(self.request("get", path, user_id="other-1")))
        self.assertEqual({row["id"] for row in data["tasks"]}, {row["id"] for row in owner["tasks"]})
        self.assertEqual(data["todoTaskIds"], owner["todoTaskIds"])
        self.assertEqual(data["todoTimelineVersions"], owner["todoTimelineVersions"])
        self.assertIn(str(private.pk), data["todoTaskIds"])
        self.assertEqual(data["nodes"], [])
        self.assertEqual(data["categories"], [])
        self.assertFalse(data["capabilities"]["canCreateTask"])
        self.assertTrue(all(not row["canEditTask"] and not row["canProcessTask"] for row in data["tasks"]))
        detail_path = f"/api/task-management/tasks/{private.pk}?personalWorkUserId=other-1"
        detail = task_views.task_item(self.request("get", detail_path, user_id="manager-1"), private.pk)
        self.assertEqual(detail.status_code, 200, self.payload(detail))
        self.assertFalse(self.payload(detail)["item"]["canEditTask"])
        detail_attachment = self.payload(detail)["item"]["attachments"][0]
        self.assertIn("personalWorkUserId=other-1", detail_attachment["contentUrl"])
        listing_path = f"/api/task-management/tasks/{private.pk}/attachments?personalWorkUserId=other-1"
        listing = task_views.task_attachments(self.request("get", listing_path, user_id="manager-1"), private.pk)
        self.assertEqual(listing.status_code, 200, self.payload(listing))
        self.assertFalse(self.payload(listing)["items"][0]["canDelete"])
        self.assertIn("personalWorkUserId=other-1", self.payload(listing)["items"][0]["downloadUrl"])
        denied_attachment = task_views.task_attachments(self.request("get", listing_path, user_id="member-1"), private.pk)
        self.assertEqual(denied_attachment.status_code, 403, self.payload(denied_attachment))
        denied_content = task_views.task_attachment_content(self.request(
            "get", f"/api/task-management/attachments/{attachment.pk}/content?personalWorkUserId=other-1",
            user_id="member-1",
        ), attachment.pk)
        self.assertEqual(denied_content.status_code, 403, self.payload(denied_content))
        custom_detail = task_views.task_item(self.request(
            "get", f"/api/task-management/tasks/{custom_only.pk}?personalWorkUserId=other-1",
            user_id="manager-1",
        ), custom_only.pk)
        # Creator-owned unassigned work now belongs to both My Tasks and
        # Outgoing, including tasks originally created in a custom view.
        self.assertEqual(custom_detail.status_code, 200, self.payload(custom_detail))
        self.assertFalse(self.payload(custom_detail)["item"]["canEditTask"])
        self.assertFalse(self.payload(custom_detail)["item"]["canDeleteTask"])
        TaskItem.objects.filter(pk=custom_only.pk).update(created_by_user_id="admin-1")
        unrelated_detail = task_views.task_item(self.request(
            "get", f"/api/task-management/tasks/{custom_only.pk}?personalWorkUserId=other-1",
            user_id="manager-1",
        ), custom_only.pk)
        self.assertEqual(unrelated_detail.status_code, 404, self.payload(unrelated_detail))
        write = task_views.task_item(self.request(
            "patch", detail_path, {"content": "越权修改"}, user_id="manager-1",
        ), private.pk)
        self.assertEqual(write.status_code, 403, self.payload(write))
        private.refresh_from_db()
        self.assertEqual(private.content, "私人任务")
        without_subject = task_views.task_item(self.request(
            "get", f"/api/task-management/tasks/{private.pk}", user_id="manager-1",
        ), private.pk)
        self.assertEqual(without_subject.status_code, 404)
        records = task_views.task_process_records(self.request(
            "get", f"/api/task-management/tasks/{private.pk}/process-records?personalWorkUserId=other-1",
            user_id="manager-1",
        ), private.pk)
        self.assertEqual(records.status_code, 200, self.payload(records))
        history = task_views.history(self.request(
            "get", f"/api/task-management/history/task/{private.pk}?personalWorkUserId=other-1",
            user_id="manager-1",
        ), "task", str(private.pk))
        self.assertEqual(history.status_code, 200, self.payload(history))

        for user_id in ("member-1",):
            denied = task_views.workspace(self.request("get", path, user_id=user_id))
            self.assertEqual(denied.status_code, 403, self.payload(denied))
            denied_detail = task_views.task_item(self.request("get", detail_path, user_id=user_id), private.pk)
            self.assertEqual(denied_detail.status_code, 403, self.payload(denied_detail))

        TaskDepartmentMember.objects.filter(department=self.department, user_id="other-1").delete()
        moved = task_views.workspace(self.request("get", path, user_id="manager-1"))
        self.assertEqual(moved.status_code, 403, self.payload(moved))

        TaskDepartmentMember.objects.create(department=self.department, user_id="other-1", user_name="其他成员")
        self.employees = [
            {**row, "status": "离职", "accountStatus": "停用"} if row["userId"] == "other-1" else row
            for row in self.employees
        ]
        inactive = task_views.workspace(self.request("get", path, user_id="manager-1"))
        self.assertEqual(inactive.status_code, 403, self.payload(inactive))

    def test_department_scope_grants_all_local_contents_without_node_acl(self):
        category = self.make_category("部门标签", tree_scope="department", tree_department=self.department)
        parent = self.make_task("部门父任务", recipient_id="other-1")
        parent_node = TaskTreeNode.objects.create(task=parent, category=category,
            tree_scope="department", tree_department=self.department)
        children = [self.make_task(title, recipient_id=recipient) for title, recipient in
                    (("发给本人的任务", "member-1"), ("发给他人的任务", "other-1"))]
        for task in children:
            TaskTreeNode.objects.create(task=task, parent_node=parent_node, category=category,
                tree_scope="department", tree_department=self.department)
        response = task_views.workspace(self.request("get", "/workspace?view=department", user_id="member-1"))
        self.assertEqual(response.status_code, 200, response.content)
        data = self.payload(response)
        self.assertEqual({row["id"] for row in data["tasks"]}, {str(task.pk) for task in [parent, *children]})
        self.assertTrue(all(row["canEditTask"] for row in data["tasks"]))
        self.assertTrue(all(row["canCreateNode"] and row["canMoveNode"] for row in data["nodes"]))
        self.assertTrue(data["categoryItems"][0]["canManage"])
        self.revoke_department_member_management()
        readonly = self.payload(task_views.workspace(self.request("get", "/workspace?view=department", user_id="member-1")))
        self.assertEqual({row["id"] for row in readonly["tasks"]}, {row["id"] for row in data["tasks"]})
        self.assertTrue(all(not row["canEditTask"] for row in readonly["tasks"]))

    def test_others_projection_ignores_legacy_category_manage_acl(self):
        managed_category = self.make_category(
            "仅管理一个任务位置的标签",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            tree_scope=TaskCategory.TREE_PERSON,
            tree_user_id="other-1",
        )
        shared = self.make_task(
            "两个位置的共享任务",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        managed_node = TaskTreeNode.objects.create(
            task=shared,
            category=managed_category,
            tree_scope=TaskTreeNode.TREE_PERSON,
            tree_user_id="other-1",
        )
        contextual_node = TaskTreeNode.objects.create(
            task=shared,
            tree_scope=TaskTreeNode.TREE_PERSON,
            tree_user_id="other-1",
        )
        child_task = self.make_task("只通过第二个位置收到的子任务", assignee_user_id="member-1")
        TaskTreeNode.objects.create(
            task=child_task,
            parent_node=contextual_node,
            tree_scope=TaskTreeNode.TREE_PERSON,
            tree_user_id="other-1",
        )

        response = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=others", user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["nodes"], [], "legacy category grants cannot reveal a private tree")
        self.assertEqual(data["categoryItems"], [])
        personal = self.payload(task_views.workspace(self.request("get", "/workspace?view=personal_work", user_id="member-1")))
        self.assertIn(str(child_task.pk), personal["todoTaskIds"])
        self.assertFalse(any(row["treeUserId"] != "member-1" for row in personal["nodes"]))

    def test_task_create_inherits_parent_tree_independently_of_sender_origin(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="manager-1", permission_level="manage")
        parent = self.make_task(
            "公司树父任务",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        fixture_nodes = self.place_task_fixtures(parent)
        response = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "部门发送但仍在公司树",
                "originScope": "department",
                "originDepartmentId": str(self.department.pk),
                "parentNodeId": str(fixture_nodes[parent.pk].pk),
                "recipients": [{"type": "employee", "id": "other-1"}],
            },
            user_id="manager-1",
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        task = TaskItem.objects.get(content="部门发送但仍在公司树")
        self.assertEqual(task.origin_scope, TaskItem.ORIGIN_DEPARTMENT)
        node = TaskTreeNode.objects.get(task=task)
        self.assertEqual(node.tree_scope, TaskItem.ORIGIN_COMPANY)
        self.assertIsNone(node.tree_department_id)
        self.assertEqual(node.parent_node_id, fixture_nodes[parent.pk].pk)

    def test_task_and_category_moves_reject_cross_tree_targets(self):
        moving = self.make_task(
            "个人树待移动任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="member-1",
        )
        department_parent = self.make_task(
            "部门树目标任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            origin_user_id="member-1",
            tree_scope=TaskItem.ORIGIN_DEPARTMENT,
            tree_department=self.department,
        )
        task_response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {"parentId": str(department_parent.pk)},
                user_id="member-1",
            ),
            moving.pk,
        )
        self.assertEqual(task_response.status_code, 400, self.payload(task_response))
        self.assertEqual(self.payload(task_response)["code"], "TREE_SCOPE_MISMATCH")

        department_category = self.make_category(
            "部门树标签",
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        personal_category = self.make_category(
            "个人树标签",
            tree_scope=TaskCategory.TREE_PERSON,
            tree_user_id="member-1",
        )
        category_response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{personal_category.pk}",
                {"parentId": str(department_category.pk)},
                user_id="member-1",
            ),
            personal_category.pk,
        )
        self.assertEqual(category_response.status_code, 400, self.payload(category_response))
        self.assertEqual(self.payload(category_response)["code"], "TREE_SCOPE_MISMATCH")

    def test_department_manager_and_person_owner_create_root_categories(self):
        self.revoke_department_member_management()
        rejected_member = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {
                "name": "部门根标签",
                "treeScope": "department",
                "treeDepartmentId": str(self.department.pk),
                "permissions": [],
            },
            user_id="member-1",
        ))
        self.assertEqual(
            rejected_member.status_code,
            403,
            self.payload(rejected_member),
        )
        self.assertEqual(
            self.payload(rejected_member)["code"],
            "TREE_ROOT_FORBIDDEN",
        )

        department_response = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {
                "name": "部门根标签",
                "treeScope": "department",
                "treeDepartmentId": str(self.department.pk),
                "permissions": [],
            },
            user_id="manager-1",
        ))
        self.assertEqual(
            department_response.status_code,
            201,
            self.payload(department_response),
        )
        department_category = TaskCategory.objects.get(name="部门根标签")
        self.assertEqual(department_category.tree_scope, TaskCategory.TREE_DEPARTMENT)
        self.assertEqual(department_category.tree_department_id, self.department.pk)

        child_response = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {
                "name": "部门子标签",
                "parentId": str(department_category.pk),
                "permissions": [],
            },
            user_id="manager-1",
        ))
        self.assertEqual(child_response.status_code, 201, self.payload(child_response))
        child = TaskCategory.objects.get(name="部门子标签")
        self.assertEqual(child.tree_department_id, self.department.pk)

        personal_response = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {
                "name": "个人根标签",
                "treeScope": "person",
                "treeUserId": "member-1",
                "permissions": [],
            },
            user_id="member-1",
        ))
        self.assertEqual(personal_response.status_code, 201, self.payload(personal_response))
        personal_category = TaskCategory.objects.get(name="个人根标签")
        self.assertEqual(personal_category.tree_scope, TaskCategory.TREE_PERSON)
        self.assertEqual(personal_category.tree_user_id, "member-1")

    def test_task_and_category_creation_append_and_serialize_sort_order(self):
        category = self.make_category("已有根标签")
        category.sort_order = 2
        category.save(update_fields=["sort_order"])
        existing_task = self.make_task("已有根任务")
        existing_task.sort_order = 3
        existing_task.save(update_fields=["sort_order"])
        TaskTreeNode.objects.create(task=existing_task, sort_order=3)

        task_response = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "追加根任务",
                "originScope": TaskItem.ORIGIN_COMPANY,
                "treeScope": "company",
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
        ))
        self.assertEqual(task_response.status_code, 201, self.payload(task_response))
        self.assertEqual(self.payload(task_response)["node"]["sortOrder"], 4)

        category_response = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {"name": "追加根标签", "permissions": []},
        ))
        self.assertEqual(
            category_response.status_code,
            201,
            self.payload(category_response),
        )
        self.assertEqual(self.payload(category_response)["item"]["sortOrder"], 5)
        self.assertEqual(TaskTreeNode.objects.get(task__content="追加根任务").sort_order, 4)
        self.assertEqual(TaskCategory.objects.get(name="追加根标签").sort_order, 5)

    def test_task_and_category_creation_can_insert_after_mixed_anchors(self):
        category_anchor = self.make_category("标签锚点")
        trailing_task = self.make_task("末尾任务")
        category_anchor.sort_order = 0
        trailing_task.sort_order = 1
        category_anchor.save(update_fields=["sort_order"])
        trailing_task.save(update_fields=["sort_order"])
        trailing_node = TaskTreeNode.objects.create(task=trailing_task, sort_order=1)

        task_response = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "标签后的任务",
                "originScope": TaskItem.ORIGIN_COMPANY,
                "parentNodeId": None,
                "recipients": [{"type": "employee", "id": "member-1"}],
                "placement": "after",
                "targetType": "category",
                "targetId": str(category_anchor.pk),
            },
        ))
        self.assertEqual(task_response.status_code, 201, self.payload(task_response))
        created_task = TaskItem.objects.get(content="标签后的任务")
        created_node = TaskTreeNode.objects.get(task=created_task)
        self.assertEqual(self.payload(task_response)["node"]["sortOrder"], 1)

        category_response = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {
                "name": "任务后的标签",
                "permissions": [],
                "placement": "after",
                "targetType": "task",
                "targetNodeId": str(created_node.pk),
            },
        ))
        self.assertEqual(
            category_response.status_code,
            201,
            self.payload(category_response),
        )
        created_category = TaskCategory.objects.get(name="任务后的标签")
        self.assertEqual(self.payload(category_response)["item"]["sortOrder"], 2)

        for row in (category_anchor, created_node, created_category, trailing_node):
            row.refresh_from_db()
        self.assertEqual(
            [
                category_anchor.sort_order,
                created_node.sort_order,
                created_category.sort_order,
                trailing_node.sort_order,
            ],
            [0, 1, 2, 3],
        )

    def test_task_relative_creation_rolls_back_for_missing_anchor(self):
        initial_revision = self.workspace.revision

        response = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "不应保存的任务",
                "originScope": TaskItem.ORIGIN_COMPANY,
                "recipients": [{"type": "employee", "id": "member-1"}],
                "placement": "after",
                "targetType": "task",
                "targetId": "999999",
            },
        ))

        self.assertEqual(response.status_code, 404, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_NOT_FOUND")
        self.assertFalse(TaskItem.objects.filter(content="不应保存的任务").exists())
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.revision, initial_revision)

    def test_category_relative_creation_rolls_back_when_anchor_is_outside_container(self):
        parent = self.make_category("目标父标签")
        existing_child = self.make_category("原有子标签", parent=parent)
        root_anchor = self.make_task("根级锚点任务")
        existing_child.sort_order = 4
        root_anchor.sort_order = 2
        existing_child.save(update_fields=["sort_order"])
        root_anchor.save(update_fields=["sort_order"])
        initial_revision = self.workspace.revision

        response = task_views.categories_collection(self.request(
            "post",
            "/api/task-management/categories",
            {
                "name": "不应保存的标签",
                "parentId": str(parent.pk),
                "permissions": [],
                "placement": "after",
                "targetType": "task",
                "targetId": str(root_anchor.pk),
            },
        ))

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "INVALID_CATEGORY_PARENT")
        self.assertFalse(TaskCategory.objects.filter(name="不应保存的标签").exists())
        existing_child.refresh_from_db()
        root_anchor.refresh_from_db()
        self.assertEqual(existing_child.sort_order, 4)
        self.assertEqual(root_anchor.sort_order, 2)
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.revision, initial_revision)

    def test_relative_moves_persist_mixed_task_and_category_order(self):
        first_category = self.make_category("首个标签")
        second_category = self.make_category("第二标签")
        first_task = TaskTreeNode.objects.create(task=self.make_task("首个任务"))
        moving_task = TaskTreeNode.objects.create(task=self.make_task("待排序任务"))
        for order, row in enumerate((first_category, second_category, first_task, moving_task)):
            row.sort_order = order
            row.save(update_fields=["sort_order"])

        task_response = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{moving_task.pk}/move",
                {
                    "placement": "before",
                    "targetType": "category",
                    "targetId": str(second_category.pk),
                    "nodeVersion": moving_task.version,
                },
            ),
            moving_task.pk,
        )
        self.assertEqual(task_response.status_code, 200, self.payload(task_response))
        self.assertEqual(self.payload(task_response)["node"]["sortOrder"], 1)

        first_category.refresh_from_db()
        second_category.refresh_from_db()
        first_task.refresh_from_db()
        moving_task.refresh_from_db()
        self.assertEqual(
            [
                first_category.sort_order,
                moving_task.sort_order,
                second_category.sort_order,
                first_task.sort_order,
            ],
            [0, 1, 2, 3],
        )

        category_response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{first_category.pk}",
                {
                    "placement": "after",
                    "targetType": "task",
                    "targetNodeId": str(first_task.pk),
                },
            ),
            first_category.pk,
        )
        self.assertEqual(
            category_response.status_code,
            200,
            self.payload(category_response),
        )
        self.assertEqual(self.payload(category_response)["item"]["sortOrder"], 3)

        workspace_response = task_views.workspace(self.request(
            "get",
            "/api/task-management/workspace?view=company",
        ))
        data = self.payload(workspace_response)
        task_orders = {row["id"]: row["sortOrder"] for row in data["nodes"]}
        category_orders = {row["id"]: row["sortOrder"] for row in data["categoryItems"]}
        self.assertEqual(task_orders[str(moving_task.pk)], 0)
        self.assertEqual(category_orders[str(second_category.pk)], 1)
        self.assertEqual(task_orders[str(first_task.pk)], 2)
        self.assertEqual(category_orders[str(first_category.pk)], 3)

    def test_batch_move_preserves_visual_order_and_undo_restores_whole_group(self):
        first_task = TaskTreeNode.objects.create(
            task=self.make_task("批量移动首任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=0,
        )
        retained_category = self.make_category("批量移动保留标签")
        retained_category.sort_order = 1
        retained_category.save(update_fields=["sort_order"])
        moving_category = self.make_category("批量移动标签")
        moving_category.sort_order = 2
        moving_category.save(update_fields=["sort_order"])
        anchor_task = TaskTreeNode.objects.create(
            task=self.make_task("批量移动锚点任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=3,
        )

        response = task_views.tree_nodes_batch_transfer(self.request(
            "post",
            "/api/task-management/tree-nodes/batch-transfer",
            {
                "mode": "move",
                "sources": [
                    {
                        "kind": "task",
                        "id": str(first_task.pk),
                        "nodeVersion": first_task.version,
                        "sourceTreeKey": "company",
                    },
                    {
                        "kind": "category",
                        "id": str(moving_category.pk),
                        "sourceTreeKey": "company",
                    },
                ],
                "placement": "before",
                "targetType": "task",
                "targetNodeId": str(anchor_task.pk),
                "targetId": str(anchor_task.pk),
                "treeScope": "company",
            },
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["sourceCount"], 2)
        self.assertIn("undo", data)
        root_container = task_views._root_container(("company", None, "", None))
        self.assertEqual(
            [
                (kind, row.pk)
                for kind, row in task_views._task_node_container_members(root_container)
            ],
            [
                ("category", retained_category.pk),
                ("node", first_task.pk),
                ("category", moving_category.pk),
                ("node", anchor_task.pk),
            ],
        )

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": data["undo"]["token"],
                "revision": data["revision"],
            },
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        self.assertEqual(
            [
                (kind, row.pk)
                for kind, row in task_views._task_node_container_members(root_container)
            ],
            [
                ("node", first_task.pk),
                ("category", retained_category.pk),
                ("category", moving_category.pk),
                ("node", anchor_task.pk),
            ],
        )

    def test_batch_copy_clones_category_and_task_subtrees_then_undoes_as_one_action(self):
        source_category = self.make_category("批量复制来源标签")
        category_task = TaskTreeNode.objects.create(
            task=self.make_task("标签内关联任务"),
            category=source_category,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        source_task = TaskTreeNode.objects.create(
            task=self.make_task("批量复制来源任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        source_child = TaskTreeNode.objects.create(
            task=self.make_task("批量复制来源子任务"),
            parent_node=source_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        destination = self.make_category("批量复制目标标签")

        response = task_views.tree_nodes_batch_transfer(self.request(
            "post",
            "/api/task-management/tree-nodes/batch-transfer",
            {
                "mode": "copy",
                "sources": [
                    {
                        "kind": "category",
                        "id": str(source_category.pk),
                        "sourceTreeKey": "company",
                    },
                    {
                        "kind": "task",
                        "id": str(source_task.pk),
                        "nodeVersion": source_task.version,
                        "sourceTreeKey": "company",
                    },
                ],
                "placement": "inside",
                "targetType": "category",
                "targetCategoryId": str(destination.pk),
                "targetId": str(destination.pk),
                "treeScope": "company",
            },
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual([root["kind"] for root in data["roots"]], ["category", "task"])
        copied_category_id = int(data["roots"][0]["id"])
        copied_task_id = int(data["roots"][1]["id"])
        self.assertTrue(TaskCategory.objects.filter(
            pk=copied_category_id,
            parent=destination,
            is_active=True,
        ).exists())
        self.assertTrue(TaskTreeNode.objects.filter(
            category_id=copied_category_id,
            task_id=category_task.task_id,
            is_deleted=False,
        ).exists())
        copied_task = TaskTreeNode.objects.get(pk=copied_task_id)
        self.assertEqual(copied_task.task_id, source_task.task_id)
        self.assertEqual(copied_task.category_id, destination.pk)
        self.assertTrue(TaskTreeNode.objects.filter(
            parent_node=copied_task,
            task_id=source_child.task_id,
            is_deleted=False,
        ).exists())

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": data["undo"]["token"],
                "revision": data["revision"],
            },
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        self.assertFalse(TaskCategory.objects.filter(
            pk=copied_category_id,
            is_active=True,
        ).exists())
        copied_task.refresh_from_db()
        self.assertTrue(copied_task.is_deleted)
        source_task.refresh_from_db()
        source_child.refresh_from_db()
        self.assertFalse(source_task.is_deleted)
        self.assertFalse(source_child.is_deleted)

    def test_batch_move_rejects_stale_source_without_partial_changes(self):
        first = TaskTreeNode.objects.create(
            task=self.make_task("批量原子性第一任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        second = TaskTreeNode.objects.create(
            task=self.make_task("批量原子性第二任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        target = TaskTreeNode.objects.create(
            task=self.make_task("批量原子性目标任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=2,
        )
        initial_revision = self.workspace.revision

        response = task_views.tree_nodes_batch_transfer(self.request(
            "post",
            "/api/task-management/tree-nodes/batch-transfer",
            {
                "mode": "move",
                "sources": [
                    {
                        "kind": "task",
                        "id": str(first.pk),
                        "nodeVersion": first.version,
                        "sourceTreeKey": "company",
                    },
                    {
                        "kind": "task",
                        "id": str(second.pk),
                        "nodeVersion": second.version + 1,
                        "sourceTreeKey": "company",
                    },
                ],
                "placement": "inside",
                "targetType": "task",
                "targetNodeId": str(target.pk),
                "targetId": str(target.pk),
                "treeScope": "company",
            },
        ))

        self.assertEqual(response.status_code, 409, self.payload(response))
        first.refresh_from_db()
        second.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertIsNone(first.parent_node_id)
        self.assertIsNone(second.parent_node_id)
        self.assertEqual(self.workspace.revision, initial_revision)

    def test_task_relative_move_supports_before_and_after_task_anchors(self):
        first = self.make_task("第一任务")
        second = self.make_task("第二任务")
        moving = self.make_task("移动任务")
        for order, task in enumerate((first, second, moving)):
            task.sort_order = order
            task.save(update_fields=["sort_order"])

        before = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {
                    "placement": "before",
                    "targetType": "task",
                    "targetId": str(first.pk),
                },
            ),
            moving.pk,
        )
        self.assertEqual(before.status_code, 200, self.payload(before))
        self.assertEqual(
            list(
                TaskItem.objects.filter(pk__in=[first.pk, second.pk, moving.pk])
                .order_by("sort_order")
                .values_list("content", flat=True)
            ),
            ["移动任务", "第一任务", "第二任务"],
        )

        after = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {
                    "placement": "after",
                    "targetType": "task",
                    "targetId": str(second.pk),
                },
            ),
            moving.pk,
        )
        self.assertEqual(after.status_code, 200, self.payload(after))
        self.assertEqual(
            list(
                TaskItem.objects.filter(pk__in=[first.pk, second.pk, moving.pk])
                .order_by("sort_order")
                .values_list("content", flat=True)
            ),
            ["第一任务", "第二任务", "移动任务"],
        )

    def test_category_relative_move_supports_before_and_after_category_anchors(self):
        first = self.make_category("第一标签")
        second = self.make_category("第二标签")
        moving = self.make_category("移动标签")
        for order, category in enumerate((first, second, moving)):
            category.sort_order = order
            category.save(update_fields=["sort_order"])

        before = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving.pk}",
                {
                    "placement": "before",
                    "targetType": "category",
                    "targetId": str(first.pk),
                },
            ),
            moving.pk,
        )
        self.assertEqual(before.status_code, 200, self.payload(before))
        self.assertEqual(
            list(
                TaskCategory.objects.filter(pk__in=[first.pk, second.pk, moving.pk])
                .order_by("sort_order")
                .values_list("name", flat=True)
            ),
            ["移动标签", "第一标签", "第二标签"],
        )

        after = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving.pk}",
                {
                    "placement": "after",
                    "targetType": "category",
                    "targetId": str(second.pk),
                },
            ),
            moving.pk,
        )
        self.assertEqual(after.status_code, 200, self.payload(after))
        self.assertEqual(
            list(
                TaskCategory.objects.filter(pk__in=[first.pk, second.pk, moving.pk])
                .order_by("sort_order")
                .values_list("name", flat=True)
            ),
            ["第一标签", "第二标签", "移动标签"],
        )

    def test_same_container_relative_reorder_only_requires_source_edit_permission(self):
        parent_category = self.make_category(
            "只读父标签",
            level=TaskCategoryPermission.LEVEL_VIEW,
        )
        anchor = self.make_task(
            "同标签锚点",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="other-1",
            recipient_id="member-1",
        )
        moving = self.make_task(
            "本人发起的同标签任务",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
            recipient_id="other-1",
        )
        anchor.category = parent_category
        anchor.sort_order = 0
        moving.category = parent_category
        moving.sort_order = 1
        anchor.save(update_fields=["category", "sort_order"])
        moving.save(update_fields=["category", "sort_order"])

        response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {
                    "placement": "before",
                    "targetType": "task",
                    "targetId": str(anchor.pk),
                },
                user_id="member-1",
            ),
            moving.pk,
        )
        self.assertEqual(response.status_code, 200, self.payload(response))
        anchor.refresh_from_db()
        moving.refresh_from_db()
        self.assertEqual([moving.sort_order, anchor.sort_order], [0, 1])

    def test_relative_moves_derive_destination_container_from_anchor(self):
        destination = self.make_category("目标标签")
        child_category = self.make_category("目标子标签", parent=destination)
        anchor_task = TaskTreeNode.objects.create(task=self.make_task("目标直属任务"))
        anchor_task.category = destination
        anchor_task.sort_order = 1
        anchor_task.save(update_fields=["category", "sort_order"])
        moving_task = TaskTreeNode.objects.create(task=self.make_task("跨容器任务"))
        moving_category = self.make_category("跨容器标签")

        task_response = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{moving_task.pk}/move",
                {
                    "placement": "before",
                    "targetType": "category",
                    "targetId": str(child_category.pk),
                    "nodeVersion": moving_task.version,
                },
            ),
            moving_task.pk,
        )
        self.assertEqual(task_response.status_code, 200, self.payload(task_response))
        moving_task.refresh_from_db()
        child_category.refresh_from_db()
        anchor_task.refresh_from_db()
        self.assertIsNone(moving_task.parent_node_id)
        self.assertEqual(moving_task.category_id, destination.pk)
        self.assertEqual(
            [moving_task.sort_order, child_category.sort_order, anchor_task.sort_order],
            [0, 1, 2],
        )

        category_response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving_category.pk}",
                {
                    "placement": "after",
                    "targetType": "task",
                    "targetNodeId": str(anchor_task.pk),
                },
            ),
            moving_category.pk,
        )
        self.assertEqual(
            category_response.status_code,
            200,
            self.payload(category_response),
        )
        moving_category.refresh_from_db()
        self.assertEqual(moving_category.parent_id, destination.pk)
        self.assertEqual(moving_category.sort_order, 3)

    def test_category_relative_to_nested_task_uses_the_same_task_parent(self):
        parent = TaskTreeNode.objects.create(task=self.make_task("任务父级"), tree_scope="company")
        anchor = TaskTreeNode.objects.create(task=self.make_task("嵌套锚点"), parent_node=parent, tree_scope="company")
        label = self.make_category("可以放到任务下的标签")
        response = task_views.category_item(self.request("patch", f"/categories/{label.pk}",
            {"placement": "before", "targetType": "task", "targetNodeId": str(anchor.pk)}), label.pk)
        self.assertEqual(response.status_code, 200, response.content)
        label.refresh_from_db()
        anchor.refresh_from_db()
        self.assertEqual(label.parent_node_id, parent.pk)
        self.assertIsNone(label.parent_id)
        self.assertLess(label.sort_order, anchor.sort_order)

    def test_relative_move_conflicts_leave_structure_and_order_unchanged(self):
        anchor = self.make_task("排序锚点")
        moving = self.make_task("并发待移动")
        anchor.sort_order = 0
        moving.sort_order = 1
        anchor.save(update_fields=["sort_order"])
        moving.save(update_fields=["sort_order"])

        stale_revision = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {
                    "revision": "0",
                    "version": str(moving.version),
                    "orgRevision": "17",
                    "placement": "before",
                    "targetType": "task",
                    "targetId": str(anchor.pk),
                },
                include_write_context=False,
            ),
            moving.pk,
        )
        self.assertEqual(stale_revision.status_code, 409, self.payload(stale_revision))
        self.assertEqual(self.payload(stale_revision)["code"], "REVISION_CONFLICT")

        stale_version = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving.pk}/move",
                {
                    "revision": str(self.workspace.revision),
                    "version": "0",
                    "orgRevision": "17",
                    "placement": "before",
                    "targetType": "task",
                    "targetId": str(anchor.pk),
                },
                include_write_context=False,
            ),
            moving.pk,
        )
        self.assertEqual(stale_version.status_code, 409, self.payload(stale_version))
        self.assertEqual(self.payload(stale_version)["code"], "TASK_VERSION_CONFLICT")
        anchor.refresh_from_db()
        moving.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertIsNone(moving.parent_id)
        self.assertEqual([anchor.sort_order, moving.sort_order], [0, 1])
        self.assertEqual(moving.version, 1)
        self.assertEqual(self.workspace.revision, 1)

    def test_legacy_inside_moves_append_to_destination_container(self):
        parent_task = self.make_task("旧版目标任务")
        existing_child = self.make_task("已有子任务")
        existing_child.parent = parent_task
        existing_child.sort_order = 0
        existing_child.save(update_fields=["parent", "sort_order"])
        moving_task = self.make_task("旧版移动任务")

        task_response = task_views.task_move(
            self.request(
                "post",
                f"/api/task-management/tasks/{moving_task.pk}/move",
                {"parentId": str(parent_task.pk)},
            ),
            moving_task.pk,
        )
        self.assertEqual(task_response.status_code, 200, self.payload(task_response))
        moving_task.refresh_from_db()
        self.assertEqual(moving_task.parent_id, parent_task.pk)
        self.assertEqual(moving_task.sort_order, 1)

        parent_category = self.make_category("旧版目标标签")
        existing_category = self.make_category("已有子标签", parent=parent_category)
        existing_category.sort_order = 0
        existing_category.save(update_fields=["sort_order"])
        direct_task = self.make_task("标签直属任务")
        direct_task.category = parent_category
        direct_task.sort_order = 1
        direct_task.save(update_fields=["category", "sort_order"])
        TaskTreeNode.objects.create(task=direct_task, category=parent_category, sort_order=1)
        moving_category = self.make_category("旧版移动标签")

        category_response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{moving_category.pk}",
                {"parentId": str(parent_category.pk)},
            ),
            moving_category.pk,
        )
        self.assertEqual(
            category_response.status_code,
            200,
            self.payload(category_response),
        )
        moving_category.refresh_from_db()
        self.assertEqual(moving_category.parent_id, parent_category.pk)
        self.assertEqual(moving_category.sort_order, 2)

    def test_sort_order_migration_preserves_prior_order_deterministically(self):
        second_by_name = self.make_category("乙标签")
        first_by_name = self.make_category("甲标签")
        second_by_name.sort_order = 3
        first_by_name.sort_order = 3
        second_by_name.save(update_fields=["sort_order"])
        first_by_name.save(update_fields=["sort_order"])
        older_task = self.make_task("较早任务")
        newer_task = self.make_task("较新任务")

        parent_task = self.make_task("子任务容器")
        older_child = self.make_task("较早子任务")
        newer_child = self.make_task("较新子任务")
        older_child.parent = parent_task
        newer_child.parent = parent_task
        older_child.save(update_fields=["parent"])
        newer_child.save(update_fields=["parent"])

        migration = import_module(
            "task_management_api.migrations.0012_taskitem_sort_order"
        )

        class CurrentApps:
            @staticmethod
            def get_model(_app_label, model_name):
                return {"TaskCategory": TaskCategory, "TaskItem": TaskItem}[model_name]

        class SchemaEditor:
            connection = connection

        migration.backfill_task_sort_orders(CurrentApps(), SchemaEditor())
        first_pass = {
            "categories": list(
                TaskCategory.objects.filter(pk__in=[first_by_name.pk, second_by_name.pk])
                .order_by("sort_order")
                .values_list("name", "sort_order")
            ),
            "rootTasks": list(
                TaskItem.objects.filter(pk__in=[parent_task.pk, older_task.pk, newer_task.pk])
                .order_by("sort_order")
                .values_list("content", "sort_order")
            ),
            "children": list(
                TaskItem.objects.filter(pk__in=[older_child.pk, newer_child.pk])
                .order_by("sort_order")
                .values_list("content", "sort_order")
            ),
        }
        self.assertEqual(first_pass["categories"], [("乙标签", 0), ("甲标签", 1)])
        self.assertEqual(
            first_pass["rootTasks"],
            [("子任务容器", 2), ("较新任务", 3), ("较早任务", 4)],
        )
        self.assertEqual(first_pass["children"], [("较新子任务", 0), ("较早子任务", 1)])

        migration.backfill_task_sort_orders(CurrentApps(), SchemaEditor())
        self.assertEqual(
            list(
                TaskCategory.objects.filter(pk__in=[first_by_name.pk, second_by_name.pk])
                .order_by("sort_order")
                .values_list("name", "sort_order")
            ),
            first_pass["categories"],
        )
        self.assertEqual(
            list(
                TaskItem.objects.filter(pk__in=[parent_task.pk, older_task.pk, newer_task.pk])
                .order_by("sort_order")
                .values_list("content", "sort_order")
            ),
            first_pass["rootTasks"],
        )

    def test_tree_namespace_migration_preserves_existing_cross_origin_components(self):
        category = self.make_category("旧公司标签")
        categorized_root = self.make_task(
            "旧标签个人来源根",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
        )
        categorized_child = self.make_task(
            "旧标签公司来源子任务",
            origin_scope=TaskItem.ORIGIN_COMPANY,
        )
        categorized_child.parent = categorized_root
        categorized_child.category = category
        categorized_child.save(update_fields=["parent", "category"])

        department_root = self.make_task(
            "旧部门来源根",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
            origin_user_id="member-1",
        )
        department_child = self.make_task("旧部门树公司来源子任务")
        department_child.parent = department_root
        department_child.save(update_fields=["parent"])

        personal_root = self.make_task(
            "旧个人来源根",
            origin_scope=TaskItem.ORIGIN_PERSON,
            origin_user_id="member-1",
        )
        personal_child = self.make_task(
            "旧个人树部门来源子任务",
            origin_scope=TaskItem.ORIGIN_DEPARTMENT,
            origin_department=self.department,
        )
        personal_child.parent = personal_root
        personal_child.save(update_fields=["parent"])

        migration = import_module(
            "task_management_api.migrations.0011_task_tree_namespaces"
        )

        class CurrentApps:
            @staticmethod
            def get_model(_app_label, model_name):
                return {"TaskCategory": TaskCategory, "TaskItem": TaskItem}[model_name]

        class SchemaEditor:
            connection = connection

        migration.backfill_tree_namespaces(CurrentApps(), SchemaEditor())

        for task in (categorized_root, categorized_child):
            task.refresh_from_db()
            self.assertEqual(task.tree_scope, TaskItem.ORIGIN_COMPANY)
        for task in (department_root, department_child):
            task.refresh_from_db()
            self.assertEqual(task.tree_scope, TaskItem.ORIGIN_DEPARTMENT)
            self.assertEqual(task.tree_department_id, self.department.pk)
        for task in (personal_root, personal_child):
            task.refresh_from_db()
            self.assertEqual(task.tree_scope, TaskItem.ORIGIN_PERSON)
            self.assertEqual(task.tree_user_id, "member-1")


    def test_task_tree_node_migration_preserves_legacy_structure(self):
        parent = self.make_task("迁移父任务")
        child = self.make_task("迁移子任务")
        child.parent = parent
        child.sort_order = 7
        child.save(update_fields=["parent", "sort_order"])
        migration = import_module(
            "task_management_api.migrations.0016_tasktreenode"
        )

        class CurrentApps:
            @staticmethod
            def get_model(_app_label, model_name):
                return {
                    "TaskItem": TaskItem,
                    "TaskCategory": TaskCategory,
                    "TaskTreeNode": TaskTreeNode,
                }[model_name]

        class SchemaEditor:
            connection = connection

        migration.backfill_task_tree_nodes(CurrentApps(), SchemaEditor())

        parent_node = TaskTreeNode.objects.get(task=parent)
        child_node = TaskTreeNode.objects.get(task=child)
        self.assertEqual(child_node.parent_node_id, parent_node.pk)
        self.assertEqual(child_node.sort_order, 7)
        self.assertEqual(child_node.tree_scope, child.tree_scope)

    def test_leaf_category_converts_to_task_and_keeps_existing_task_subtree(self):
        parent_category = self.make_category("转换目标上级")
        long_name = "很长的纯标签节点" * 1500
        category = self.make_category(long_name, parent=parent_category)
        category.sort_order = 7
        category.save(update_fields=["sort_order"])
        existing_task = self.make_task("原直属任务")
        existing_node = TaskTreeNode.objects.create(
            task=existing_task,
            category=category,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=3,
        )
        nested_task = self.make_task("原任务下级")
        nested_node = TaskTreeNode.objects.create(
            task=nested_task,
            parent_node=existing_node,
            category=category,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=2,
        )

        response = task_views.category_convert_to_task(
            self.request(
                "post",
                f"/api/task-management/categories/{category.pk}/convert-to-task",
            ),
            category.pk,
        )

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        converted_task = TaskItem.objects.get(pk=int(data["task"]["id"]))
        converted_node = TaskTreeNode.objects.get(pk=int(data["node"]["id"]))
        category.refresh_from_db()
        existing_node.refresh_from_db()
        nested_node.refresh_from_db()
        self.assertFalse(category.is_active)
        self.assertEqual(converted_task.content, long_name)
        self.assertEqual(converted_node.category_id, parent_category.pk)
        self.assertIsNone(converted_node.parent_node_id)
        self.assertEqual(converted_node.sort_order, 7)
        self.assertEqual(existing_node.parent_node_id, converted_node.pk)
        self.assertEqual(existing_node.category_id, parent_category.pk)
        self.assertEqual(nested_node.parent_node_id, existing_node.pk)
        self.assertEqual(nested_node.category_id, parent_category.pk)
        self.assertEqual(converted_task.assignee_user_id, "")
        self.assertEqual(converted_task.start_date, task_views.timezone.localdate())
        self.assertIsNone(converted_task.estimated_completion_date)
        self.assertFalse(converted_task.completion_confirmation_required)
        self.assertTrue(converted_task.recipients.filter(
            recipient_type=TaskRecipient.TYPE_EMPLOYEE,
            target_id="admin-1",
        ).exists())
        self.assertTrue(TaskHistoryLog.objects.filter(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(converted_task.pk),
            action="created_from_category",
        ).exists())
        self.assertTrue(TaskHistoryLog.objects.filter(
            target_type=TaskHistoryLog.TARGET_CATEGORY,
            target_id=str(category.pk),
            action="converted_to_task",
        ).exists())

    def test_category_conversion_reparents_direct_child_text_to_new_task(self):
        category = self.make_category("转为任务的父文本")
        child = self.make_category("继续保留的子文本", parent=category)
        original_task_count = TaskItem.objects.count()
        original_node_count = TaskTreeNode.objects.count()

        response = task_views.category_convert_to_task(
            self.request(
                "post",
                f"/api/task-management/categories/{category.pk}/convert-to-task",
            ),
            category.pk,
        )

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        converted_node = TaskTreeNode.objects.get(pk=int(data["node"]["id"]))
        category.refresh_from_db()
        child.refresh_from_db()
        self.assertFalse(category.is_active)
        self.assertTrue(child.is_active)
        self.assertIsNone(child.parent_id)
        self.assertEqual(child.parent_node_id, converted_node.pk)
        self.assertEqual(TaskItem.objects.count(), original_task_count + 1)
        self.assertEqual(TaskTreeNode.objects.count(), original_node_count + 1)

    def test_category_conversion_requires_tree_management_permission(self):
        category = self.make_category("公司只读文本")

        response = task_views.category_convert_to_task(
            self.request(
                "post",
                f"/api/task-management/categories/{category.pk}/convert-to-task",
                user_id="member-1",
            ),
            category.pk,
        )

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "CATEGORY_CONVERT_FORBIDDEN")
        category.refresh_from_db()
        self.assertTrue(category.is_active)
        self.assertFalse(TaskItem.objects.filter(content=category.name).exists())

    def test_category_current_copy_omits_legacy_acl_and_uses_safe_name(self):
        source = self.make_category(
            "待复制标签",
            level=TaskCategoryPermission.LEVEL_VIEW,
            target_id="member-1",
        )
        child = self.make_category("不应复制的子标签", parent=source)
        task = self.make_task("不应复制的标签任务")
        source_node = TaskTreeNode.objects.create(
            task=task,
            category=source,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        first_response = task_views.category_copy(
            self.request(
                "post",
                f"/api/task-management/categories/{source.pk}/copy",
                {
                    "sourceTreeKey": "company",
                    "copyMode": "current-only",
                    "treeScope": "company",
                },
            ),
            source.pk,
        )
        second_response = task_views.category_copy(
            self.request(
                "post",
                f"/api/task-management/categories/{source.pk}/copy",
                {
                    "sourceTreeKey": "company",
                    "includeDescendants": False,
                    "treeScope": "company",
                },
            ),
            source.pk,
        )

        self.assertEqual(first_response.status_code, 201, self.payload(first_response))
        self.assertEqual(second_response.status_code, 201, self.payload(second_response))
        first_data = self.payload(first_response)
        second_data = self.payload(second_response)
        self.assertEqual(first_data["createdCategoryCount"], 1)
        self.assertEqual(first_data["createdNodeCount"], 0)
        self.assertEqual(first_data["createdNodeIds"], [])
        self.assertEqual(first_data["item"]["name"], "待复制标签（副本）")
        self.assertEqual(second_data["item"]["name"], "待复制标签（副本2）")
        copied = TaskCategory.objects.get(pk=int(first_data["item"]["id"]))
        self.assertFalse(TaskCategory.objects.filter(parent=copied).exists())
        self.assertFalse(TaskTreeNode.objects.filter(category=copied).exists())
        self.assertFalse(copied.permissions.exists())
        self.assertTrue(source.permissions.filter(target_id="member-1").exists())
        self.assertTrue(TaskCategory.objects.filter(pk=child.pk, parent=source).exists())
        self.assertTrue(TaskTreeNode.objects.filter(pk=source_node.pk, category=source).exists())

    def test_category_subtree_copy_crosses_tree_and_preserves_mixed_order(self):
        source = self.make_category("跨树复制标签")
        source.sort_order = 3
        source.save(update_fields=["sort_order"])
        TaskCategoryPermission.objects.create(
            category=source,
            permission_level=TaskCategoryPermission.LEVEL_MANAGE,
            scope_type=TaskCategoryPermission.SCOPE_EMPLOYEE,
            target_id="manager-1",
            target_name="部门负责人",
        )
        child_category = self.make_category("标签下级", parent=source)
        child_category.sort_order = 4
        child_category.save(update_fields=["sort_order"])
        TaskCategoryPermission.objects.create(
            category=child_category,
            permission_level=TaskCategoryPermission.LEVEL_VIEW,
            scope_type=TaskCategoryPermission.SCOPE_EMPLOYEE,
            target_id="other-1",
            target_name="其他成员",
        )
        root_task = self.make_task("标签直属任务")
        root_node = TaskTreeNode.objects.create(
            task=root_task,
            category=source,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        child_task = self.make_task("任务下级")
        child_node = TaskTreeNode.objects.create(
            task=child_task,
            parent_node=root_node,
            category=source,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=6,
        )
        nested_task = self.make_task("子标签直属任务")
        nested_node = TaskTreeNode.objects.create(
            task=nested_task,
            category=child_category,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=2,
        )
        destination = self.make_category(
            "个人树目标",
            tree_scope=TaskCategory.TREE_PERSON,
            tree_user_id="admin-1",
        )
        original_task_count = TaskItem.objects.count()

        response = task_views.category_copy(
            self.request(
                "post",
                f"/api/task-management/categories/{source.pk}/copy",
                {
                    "sourceTreeKey": "company",
                    "copyMode": "subtree",
                    "parentId": str(destination.pk),
                    "treeScope": "person",
                    "treeUserId": "admin-1",
                },
            ),
            source.pk,
        )

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["createdCategoryCount"], 2)
        self.assertEqual(data["createdNodeCount"], 3)
        self.assertEqual(len(data["createdCategoryIds"]), 2)
        self.assertEqual(len(data["createdNodeIds"]), 3)
        copied_root = TaskCategory.objects.get(pk=int(data["item"]["id"]))
        copied_child = TaskCategory.objects.get(parent=copied_root)
        self.assertEqual(copied_root.parent_id, destination.pk)
        self.assertEqual(copied_child.name, child_category.name)
        self.assertEqual(copied_child.sort_order, child_category.sort_order)
        self.assertEqual(copied_root.tree_scope, TaskCategory.TREE_PERSON)
        self.assertEqual(copied_root.tree_user_id, "admin-1")
        self.assertEqual(copied_child.tree_scope, TaskCategory.TREE_PERSON)
        copied_root_node = TaskTreeNode.objects.get(
            category=copied_root,
            parent_node__isnull=True,
            task=root_task,
        )
        copied_child_node = TaskTreeNode.objects.get(parent_node=copied_root_node)
        copied_nested_node = TaskTreeNode.objects.get(
            category=copied_child,
            parent_node__isnull=True,
            task=nested_task,
        )
        self.assertEqual(copied_root_node.sort_order, root_node.sort_order)
        self.assertEqual(copied_child_node.sort_order, child_node.sort_order)
        self.assertEqual(copied_nested_node.sort_order, nested_node.sort_order)
        self.assertEqual(copied_child_node.category_id, copied_root.pk)
        for copied_node in (copied_root_node, copied_child_node, copied_nested_node):
            self.assertEqual(copied_node.tree_scope, TaskTreeNode.TREE_PERSON)
            self.assertEqual(copied_node.tree_user_id, "admin-1")
        self.assertEqual(TaskItem.objects.count(), original_task_count)
        self.assertFalse(copied_root.permissions.exists())
        self.assertFalse(copied_child.permissions.exists())
        self.assertTrue(TaskHistoryLog.objects.filter(
            target_type=TaskHistoryLog.TARGET_CATEGORY,
            target_id=str(copied_child.pk),
            action="created_from_copy",
        ).exists())
        self.assertEqual(
            TaskHistoryLog.objects.filter(
                target_type=TaskHistoryLog.TARGET_TASK,
                node_id__in=[
                    str(copied_root_node.pk),
                    str(copied_child_node.pk),
                    str(copied_nested_node.pk),
                ],
                action="node_created_from_category_copy",
            ).count(),
            3,
        )

    def test_category_subtree_copy_rejects_tasks_visible_only_through_legacy_acl(self):
        source = self.make_category(
            "成员管理的来源标签",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            target_id="member-1",
        )
        hidden_task = self.make_task(
            "通过标签权限可见的任务",
            recipient_id="other-1",
        )
        TaskTreeNode.objects.create(
            task=hidden_task,
            category=source,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        original_category_count = TaskCategory.objects.count()
        original_node_count = TaskTreeNode.objects.count()

        response = task_views.category_copy(
            self.request(
                "post",
                f"/api/task-management/categories/{source.pk}/copy",
                {
                    "sourceTreeKey": "company",
                    "includeDescendants": True,
                    "treeScope": "person",
                    "treeUserId": "member-1",
                },
                user_id="member-1",
            ),
            source.pk,
        )

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "CATEGORY_FORBIDDEN")
        self.assertEqual(TaskCategory.objects.count(), original_category_count)
        self.assertEqual(TaskTreeNode.objects.count(), original_node_count)
        self.assertEqual(TaskTreeNode.objects.filter(task=hidden_task).count(), 1)

    @patch.object(task_views, "MAX_CATEGORY_DEPTH", 2)
    def test_category_subtree_copy_checks_combined_destination_depth_atomically(self):
        source = self.make_category("深度来源")
        self.make_category("深度来源子标签", parent=source)
        destination_parent = self.make_category("目标父标签")
        original_category_count = TaskCategory.objects.count()

        response = task_views.category_copy(
            self.request(
                "post",
                f"/api/task-management/categories/{source.pk}/copy",
                {
                    "sourceTreeKey": "company",
                    "includeDescendants": True,
                    "parentId": str(destination_parent.pk),
                    "treeScope": "company",
                },
            ),
            source.pk,
        )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "CATEGORY_DEPTH_EXCEEDED")
        self.assertEqual(TaskCategory.objects.count(), original_category_count)

    def test_workspace_keeps_duplicate_occurrences_and_deduplicates_tasks(self):
        task = self.make_task("共享任务")
        first = TaskTreeNode.objects.create(
            task=task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        second = TaskTreeNode.objects.create(
            task=task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )

        response = task_views.workspace(
            self.request("get", "/api/task-management/workspace?view=company")
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(
            [row["id"] for row in data["tasks"]].count(str(task.pk)),
            1,
        )
        self.assertEqual(
            {row["id"] for row in data["nodes"] if row["taskId"] == str(task.pk)},
            {str(first.pk), str(second.pk)},
        )

    def test_task_node_copy_and_move_change_only_one_occurrence(self):
        shared_task = self.make_task("被引用任务")
        original = TaskTreeNode.objects.create(
            task=shared_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        target_task = self.make_task("目标父任务")
        target = TaskTreeNode.objects.create(
            task=target_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        copy_response = task_views.task_nodes_collection(
            self.request(
                "post",
                "/api/task-management/task-nodes",
                {
                    "taskId": str(shared_task.pk),
                    "treeScope": "company",
                },
            )
        )
        self.assertEqual(copy_response.status_code, 201, self.payload(copy_response))
        self.assertEqual(self.payload(copy_response)["createdCount"], 1)
        self.assertEqual(
            self.payload(copy_response)["createdNodeIds"],
            [self.payload(copy_response)["node"]["id"]],
        )
        copied = TaskTreeNode.objects.get(
            pk=int(self.payload(copy_response)["node"]["id"])
        )

        move_response = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{original.pk}/move",
                {
                    "parentNodeId": str(target.pk),
                    "nodeVersion": str(original.version),
                },
            ),
            original.pk,
        )

        self.assertEqual(move_response.status_code, 200, self.payload(move_response))
        original.refresh_from_db()
        copied.refresh_from_db()
        self.assertEqual(original.parent_node_id, target.pk)
        self.assertIsNone(copied.parent_node_id)
        self.assertEqual(original.task_id, copied.task_id)

        edit_response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{shared_task.pk}",
                {"content": "所有位置同步后的标题"},
            ),
            shared_task.pk,
        )
        self.assertEqual(edit_response.status_code, 200, self.payload(edit_response))
        original.refresh_from_db()
        copied.refresh_from_db()
        self.assertEqual(original.task.content, "所有位置同步后的标题")
        self.assertEqual(copied.task.content, "所有位置同步后的标题")

    def test_task_node_subtree_copy_preserves_topology_order_and_shared_tasks(self):
        root_task = self.make_task("待复制根任务")
        root = TaskTreeNode.objects.create(
            task=root_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        shared_child_task = self.make_task("重复引用的下级任务")
        first_shared_child = TaskTreeNode.objects.create(
            task=shared_child_task,
            parent_node=root,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=2,
        )
        second_shared_child = TaskTreeNode.objects.create(
            task=shared_child_task,
            parent_node=root,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=6,
        )
        later_task = self.make_task("排序靠后的下级任务")
        later_child = TaskTreeNode.objects.create(
            task=later_task,
            parent_node=root,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=9,
        )
        grandchild_task = self.make_task("下级任务的子任务")
        TaskTreeNode.objects.create(
            task=grandchild_task,
            parent_node=later_child,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=4,
        )
        destination = self.make_category(
            "个人树复制目标标签",
            tree_scope=TaskCategory.TREE_PERSON,
            tree_user_id="admin-1",
        )
        task_count = TaskItem.objects.count()

        response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            {
                "taskId": str(root_task.pk),
                "sourceNodeId": str(root.pk),
                "sourceNodeVersion": str(root.version),
                "sourceTreeKey": "company",
                "includeDescendants": True,
                "categoryId": str(destination.pk),
                "treeScope": "person",
                "treeUserId": "admin-1",
            },
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["createdCount"], 5)
        self.assertEqual(len(data["createdNodeIds"]), 5)
        self.assertEqual(data["node"]["id"], data["createdNodeIds"][0])
        copied_nodes = list(
            TaskTreeNode.objects.filter(pk__in=data["createdNodeIds"])
            .select_related("task")
        )
        copied_by_id = {str(node.pk): node for node in copied_nodes}
        copied_root = copied_by_id[data["node"]["id"]]
        copied_children = list(
            TaskTreeNode.objects.filter(parent_node=copied_root)
            .order_by("sort_order", "id")
        )
        self.assertEqual(
            [node.task_id for node in copied_children],
            [
                first_shared_child.task_id,
                second_shared_child.task_id,
                later_child.task_id,
            ],
        )
        self.assertEqual(
            [node.sort_order for node in copied_children],
            [2, 6, 9],
        )
        copied_later_child = copied_children[-1]
        copied_grandchild = TaskTreeNode.objects.get(
            parent_node=copied_later_child,
            task=grandchild_task,
        )
        self.assertEqual(copied_grandchild.sort_order, 4)
        self.assertEqual(TaskItem.objects.count(), task_count)
        for copied_node in copied_nodes:
            self.assertEqual(copied_node.category_id, destination.pk)
            self.assertEqual(copied_node.tree_scope, TaskTreeNode.TREE_PERSON)
            self.assertIsNone(copied_node.tree_department_id)
            self.assertEqual(copied_node.tree_user_id, "admin-1")
        copied_descendant_ids = [
            str(copied_node.pk)
            for copied_node in copied_nodes
            if copied_node.pk != copied_root.pk
        ]
        self.assertEqual(
            TaskHistoryLog.objects.filter(
                target_type=TaskHistoryLog.TARGET_TASK,
                node_id__in=copied_descendant_ids,
                action="node_created_from_copy",
            ).count(),
            4,
        )
        source_history = TaskHistoryLog.objects.get(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(root_task.pk),
            node_id=str(root.pk),
            action="node_copy_source",
        )
        self.assertEqual(source_history.details["targetNodeId"], str(copied_root.pk))
        self.assertEqual(
            source_history.details["targetLocation"]["nodeId"],
            str(copied_root.pk),
        )
        self.assertIn("目标位置：", source_history.summary)

    def test_task_node_subtree_copy_can_repeat_without_changing_source(self):
        root_task = self.make_task("可连续复制根任务")
        source_root = TaskTreeNode.objects.create(
            task=root_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        child_task = self.make_task("可连续复制子任务")
        source_child = TaskTreeNode.objects.create(
            task=child_task,
            parent_node=source_root,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        copy_payload = {
            "taskId": str(root_task.pk),
            "sourceNodeId": str(source_root.pk),
            "sourceNodeVersion": str(source_root.version),
            "sourceTreeKey": "company",
            "includeDescendants": True,
            "treeScope": "company",
        }

        first_response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            copy_payload,
        ))
        second_response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            copy_payload,
        ))

        self.assertEqual(first_response.status_code, 201, self.payload(first_response))
        self.assertEqual(second_response.status_code, 201, self.payload(second_response))
        first_root = TaskTreeNode.objects.get(
            pk=int(self.payload(first_response)["node"]["id"])
        )
        second_root = TaskTreeNode.objects.get(
            pk=int(self.payload(second_response)["node"]["id"])
        )
        first_child = TaskTreeNode.objects.get(parent_node=first_root)
        second_child = TaskTreeNode.objects.get(parent_node=second_root)
        self.assertNotEqual(first_root.pk, second_root.pk)
        self.assertNotEqual(first_child.pk, second_child.pk)
        self.assertEqual(first_root.task_id, second_root.task_id)
        self.assertEqual(first_root.task_id, source_root.task_id)
        self.assertEqual(first_child.task_id, second_child.task_id)
        self.assertEqual(first_child.task_id, source_child.task_id)
        source_root.refresh_from_db()
        source_child.refresh_from_db()
        self.assertEqual(source_root.version, int(copy_payload["sourceNodeVersion"]))
        self.assertEqual(source_child.parent_node_id, source_root.pk)

    def test_task_node_subtree_copy_rejects_original_descendant_target_atomically(self):
        root_task = self.make_task("不能复制进自身下级的根任务")
        source_root = TaskTreeNode.objects.create(
            task=root_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        child_task = self.make_task("不能接收原子树的下级任务")
        source_child = TaskTreeNode.objects.create(
            task=child_task,
            parent_node=source_root,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        original_node_count = TaskTreeNode.objects.count()

        response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            {
                "taskId": str(root_task.pk),
                "sourceNodeId": str(source_root.pk),
                "sourceNodeVersion": str(source_root.version),
                "sourceTreeKey": "company",
                "includeDescendants": True,
                "parentNodeId": str(source_child.pk),
                "treeScope": "company",
            },
        ))

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_NODE_CYCLE")
        self.assertEqual(TaskTreeNode.objects.count(), original_node_count)
        source_child.refresh_from_db()
        self.assertEqual(source_child.parent_node_id, source_root.pk)

    def test_task_node_subtree_copy_validates_source_contract_before_writing(self):
        task = self.make_task("来源校验任务")
        source = TaskTreeNode.objects.create(
            task=task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        other_task = self.make_task("不匹配的请求任务")
        original_node_count = TaskTreeNode.objects.count()
        valid_payload = {
            "taskId": str(task.pk),
            "sourceNodeId": str(source.pk),
            "sourceNodeVersion": str(source.version),
            "sourceTreeKey": "company",
            "includeDescendants": True,
            "treeScope": "company",
        }
        cases = [
            (
                "strict boolean",
                {**valid_payload, "includeDescendants": "true"},
                400,
                "INVALID_REQUEST",
            ),
            (
                "task mismatch",
                {**valid_payload, "taskId": str(other_task.pk)},
                409,
                "TASK_NODE_SOURCE_TASK_MISMATCH",
            ),
            (
                "stale source version",
                {**valid_payload, "sourceNodeVersion": str(source.version + 1)},
                409,
                "TASK_NODE_VERSION_CONFLICT",
            ),
            (
                "source tree mismatch",
                {**valid_payload, "sourceTreeKey": "person:admin-1"},
                409,
                "TASK_NODE_SOURCE_TREE_CONFLICT",
            ),
        ]

        for label, request_payload, status, code in cases:
            with self.subTest(label=label):
                response = task_views.task_nodes_collection(self.request(
                    "post",
                    "/api/task-management/task-nodes",
                    request_payload,
                ))
                self.assertEqual(response.status_code, status, self.payload(response))
                self.assertEqual(self.payload(response)["code"], code)
                self.assertEqual(TaskTreeNode.objects.count(), original_node_count)

    def test_task_node_subtree_copy_rejects_hidden_descendant_atomically(self):
        source_task = self.make_task("成员可见的复制根", recipient_id="member-1", assignee_user_id="member-1")
        source = TaskTreeNode.objects.create(
            task=source_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        hidden_task = self.make_task("成员不可见的复制下级", recipient_id="other-1")
        TaskTreeNode.objects.create(
            task=hidden_task,
            parent_node=source,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        destination = self.make_category(
            "成员可管理的复制目标",
            tree_scope="person", tree_user_id="member-1",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            target_id="member-1",
        )
        original_node_count = TaskTreeNode.objects.count()

        response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            {
                "taskId": str(source_task.pk),
                "sourceNodeId": str(source.pk),
                "sourceNodeVersion": str(source.version),
                "sourceTreeKey": "company",
                "includeDescendants": True,
                "categoryId": str(destination.pk),
                "treeScope": "person", "treeUserId": "member-1",
            },
            user_id="member-1",
        ))

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(
            self.payload(response)["code"],
            "TASK_NODE_SUBTREE_FORBIDDEN",
        )
        self.assertEqual(TaskTreeNode.objects.count(), original_node_count)

    @patch.object(task_views, "MAX_TASK_NODE_COPY_COUNT", 3)
    def test_task_node_subtree_copy_rejects_over_limit_before_writing(self):
        source_task = self.make_task("超限复制根")
        source = TaskTreeNode.objects.create(
            task=source_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        for index in range(3):
            child_task = self.make_task(f"超限复制下级 {index}")
            TaskTreeNode.objects.create(
                task=child_task,
                parent_node=source,
                tree_scope=TaskTreeNode.TREE_COMPANY,
                sort_order=index,
            )
        original_node_count = TaskTreeNode.objects.count()

        response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            {
                "taskId": str(source_task.pk),
                "sourceNodeId": str(source.pk),
                "sourceNodeVersion": str(source.version),
                "sourceTreeKey": "company",
                "includeDescendants": True,
                "treeScope": "company",
            },
        ))

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(
            self.payload(response)["code"],
            "TASK_NODE_COPY_LIMIT_EXCEEDED",
        )
        self.assertEqual(TaskTreeNode.objects.count(), original_node_count)

    def test_task_node_subtree_copy_allows_same_task_in_target_ancestry(self):
        source_task = self.make_task("祖先重复复制根")
        source = TaskTreeNode.objects.create(
            task=source_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        repeated_task = self.make_task("会在目标祖先重复的任务")
        TaskTreeNode.objects.create(
            task=repeated_task,
            parent_node=source,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        destination_parent = TaskTreeNode.objects.create(
            task=repeated_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        original_node_count = TaskTreeNode.objects.count()

        response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            {
                "taskId": str(source_task.pk),
                "sourceNodeId": str(source.pk),
                "sourceNodeVersion": str(source.version),
                "sourceTreeKey": "company",
                "includeDescendants": True,
                "parentNodeId": str(destination_parent.pk),
                "treeScope": "company",
            },
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        self.assertEqual(TaskTreeNode.objects.count(), original_node_count + 2)
        copied = TaskTreeNode.objects.get(parent_node=destination_parent)
        self.assertEqual(copied.task_id, source_task.pk)
        self.assertEqual(copied.child_nodes.get().task_id, repeated_task.pk)

    def test_removing_occurrence_promotes_children_and_keeps_shared_task(self):
        shared_task = self.make_task("多位置任务")
        removed = TaskTreeNode.objects.create(
            task=shared_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        retained = TaskTreeNode.objects.create(
            task=shared_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        TaskItem.objects.filter(pk=shared_task.pk).update(original_node=retained)
        child_task = self.make_task("待提升子任务")
        child = TaskTreeNode.objects.create(
            task=child_task,
            parent_node=removed,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        response = task_views.task_node_item(
            self.request(
                "delete",
                f"/api/task-management/task-nodes/{removed.pk}",
                {"nodeVersion": str(removed.version)},
            ),
            removed.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        removed.refresh_from_db()
        retained.refresh_from_db()
        child.refresh_from_db()
        shared_task.refresh_from_db()
        self.assertTrue(removed.is_deleted)
        self.assertFalse(retained.is_deleted)
        self.assertFalse(shared_task.is_deleted)
        self.assertIsNone(child.parent_node_id)
        self.assertEqual(
            self.payload(response)["promotedNodeIds"],
            [str(child.pk)],
        )

    def test_removing_only_task_occurrence_requires_global_task_delete(self):
        task = self.make_task("唯一位置的任务")
        node = TaskTreeNode.objects.create(
            task=task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        response = task_views.task_node_item(
            self.request(
                "delete",
                f"/api/task-management/task-nodes/{node.pk}",
                {"nodeVersion": str(node.version)},
            ),
            node.pk,
        )

        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_ORIGINAL_REMOVE_FORBIDDEN")
        node.refresh_from_db()
        task.refresh_from_db()
        self.assertFalse(node.is_deleted)
        self.assertFalse(task.is_deleted)

    def test_undo_task_node_move_restores_original_parent(self):
        first_parent = TaskTreeNode.objects.create(
            task=self.make_task("移动撤销原父任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        second_parent = TaskTreeNode.objects.create(
            task=self.make_task("移动撤销目标父任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        moving_node = TaskTreeNode.objects.create(
            task=self.make_task("需要撤销移动的任务"),
            parent_node=first_parent,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        move_response = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{moving_node.pk}/move",
                {
                    "parentNodeId": str(second_parent.pk),
                    "nodeVersion": str(moving_node.version),
                },
            ),
            moving_node.pk,
        )
        self.assertEqual(move_response.status_code, 200, self.payload(move_response))
        move_data = self.payload(move_response)
        self.assertIn("undo", move_data)

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": move_data["undo"]["token"],
                "revision": move_data["revision"],
            },
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        undo_data = self.payload(undo_response)
        self.assertTrue(undo_data["undone"])
        self.assertEqual(undo_data["focusNodeId"], str(moving_node.pk))
        moving_node.refresh_from_db()
        self.assertEqual(moving_node.parent_node_id, first_parent.pk)

    def test_undo_category_move_with_rename_restores_parent_and_keeps_name(self):
        original_parent = self.make_category("标签撤销原父级")
        destination_parent = self.make_category("标签撤销目标父级")
        category = self.make_category("标签移动前名称", parent=original_parent)

        update_response = task_views.category_item(
            self.request(
                "patch",
                f"/api/task-management/categories/{category.pk}",
                {
                    "name": "标签移动后名称",
                    "parentId": str(destination_parent.pk),
                },
            ),
            category.pk,
        )

        self.assertEqual(
            update_response.status_code,
            200,
            self.payload(update_response),
        )
        update_data = self.payload(update_response)
        self.assertIn("undo", update_data)
        category.refresh_from_db()
        self.assertEqual(category.name, "标签移动后名称")
        self.assertEqual(category.parent_id, destination_parent.pk)

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": update_data["undo"]["token"],
                "revision": update_data["revision"],
            },
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        undo_data = self.payload(undo_response)
        category.refresh_from_db()
        self.assertEqual(category.name, "标签移动后名称")
        self.assertEqual(category.parent_id, original_parent.pk)

        repeated_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": update_data["undo"]["token"],
                "revision": undo_data["revision"],
            },
        ))

        self.assertEqual(
            repeated_response.status_code,
            409,
            self.payload(repeated_response),
        )
        self.assertEqual(self.payload(repeated_response)["code"], "UNDO_STALE")
        category.refresh_from_db()
        self.assertEqual(category.name, "标签移动后名称")
        self.assertEqual(category.parent_id, original_parent.pk)

    def test_undo_task_node_subtree_copy_removes_all_copies_and_keeps_source(self):
        source_root = TaskTreeNode.objects.create(
            task=self.make_task("子树复制撤销根任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        source_child = TaskTreeNode.objects.create(
            task=self.make_task("子树复制撤销子任务"),
            parent_node=source_root,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        copy_response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            {
                "taskId": str(source_root.task_id),
                "sourceNodeId": str(source_root.pk),
                "sourceNodeVersion": str(source_root.version),
                "sourceTreeKey": "company",
                "includeDescendants": True,
                "treeScope": "company",
            },
        ))
        self.assertEqual(copy_response.status_code, 201, self.payload(copy_response))
        copy_data = self.payload(copy_response)
        self.assertEqual(len(copy_data["createdNodeIds"]), 2)
        self.assertIn("undo", copy_data)

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": copy_data["undo"]["token"],
                "revision": copy_data["revision"],
            },
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        self.assertFalse(TaskTreeNode.objects.filter(
            pk__in=copy_data["createdNodeIds"],
            is_deleted=False,
        ).exists())
        source_root.refresh_from_db()
        source_child.refresh_from_db()
        self.assertFalse(source_root.is_deleted)
        self.assertFalse(source_child.is_deleted)
        self.assertEqual(source_child.parent_node_id, source_root.pk)

    def test_undo_view_only_source_copy_from_managed_personal_root(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")
        source_root = TaskTreeNode.objects.create(
            task=self.make_task("仅查看来源复制根", recipient_id="member-1"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        source_child = TaskTreeNode.objects.create(
            task=self.make_task("仅查看来源复制子任务", recipient_id="member-1"),
            parent_node=source_root,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        copy_response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            {
                "taskId": str(source_root.task_id),
                "sourceNodeId": str(source_root.pk),
                "sourceNodeVersion": str(source_root.version),
                "sourceTreeKey": "company",
                "includeDescendants": True,
                "treeScope": "person",
                "treeUserId": "member-1",
            },
            user_id="member-1",
        ))
        self.assertEqual(copy_response.status_code, 201, self.payload(copy_response))
        copy_data = self.payload(copy_response)

        copied_root = TaskTreeNode.objects.get(pk=int(copy_data["createdNodeIds"][0]))
        copied_child = TaskTreeNode.objects.get(pk=int(copy_data["createdNodeIds"][1]))
        self.assertTrue(task_permissions.can_remove_task_node(
            self.request("get", "/", user_id="member-1"),
            copied_root,
            self.workspace,
        ))
        self.assertTrue(task_permissions.can_remove_task_node(
            self.request("get", "/", user_id="member-1"),
            copied_child,
            self.workspace,
        ))

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": copy_data["undo"]["token"],
                "revision": copy_data["revision"],
            },
            user_id="member-1",
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        self.assertFalse(TaskTreeNode.objects.filter(
            pk__in=copy_data["createdNodeIds"],
            is_deleted=False,
        ).exists())
        source_root.refresh_from_db()
        source_child.refresh_from_db()
        self.assertFalse(source_root.is_deleted)
        self.assertFalse(source_child.is_deleted)

    def test_undo_task_node_remove_restores_node_and_promoted_children(self):
        original_parent = TaskTreeNode.objects.create(
            task=self.make_task("移除撤销上级任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        removed_node = TaskTreeNode.objects.create(
            task=self.make_task("需要撤销移除的任务"),
            parent_node=original_parent,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        retained = TaskTreeNode.objects.create(task=removed_node.task, tree_scope="company")
        TaskItem.objects.filter(pk=removed_node.task_id).update(original_node=retained)
        promoted_child = TaskTreeNode.objects.create(
            task=self.make_task("移除时被提升的任务"),
            parent_node=removed_node,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        remove_response = task_views.task_node_item(
            self.request(
                "delete",
                f"/api/task-management/task-nodes/{removed_node.pk}",
                {"nodeVersion": str(removed_node.version)},
            ),
            removed_node.pk,
        )
        self.assertEqual(remove_response.status_code, 200, self.payload(remove_response))
        remove_data = self.payload(remove_response)
        promoted_child.refresh_from_db()
        self.assertEqual(promoted_child.parent_node_id, original_parent.pk)
        self.assertIn("undo", remove_data)

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": remove_data["undo"]["token"],
                "revision": remove_data["revision"],
            },
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        removed_node.refresh_from_db()
        promoted_child.refresh_from_db()
        self.assertFalse(removed_node.is_deleted)
        self.assertEqual(removed_node.parent_node_id, original_parent.pk)
        self.assertEqual(promoted_child.parent_node_id, removed_node.pk)

    def test_undo_rejects_token_after_a_later_workspace_revision(self):
        first_parent = TaskTreeNode.objects.create(
            task=self.make_task("过期撤销原父任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        second_parent = TaskTreeNode.objects.create(
            task=self.make_task("过期撤销目标父任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        first_node = TaskTreeNode.objects.create(
            task=self.make_task("持有过期撤销令牌的任务"),
            parent_node=first_parent,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        second_node = TaskTreeNode.objects.create(
            task=self.make_task("触发后续版本的任务"),
            parent_node=first_parent,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        first_move = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{first_node.pk}/move",
                {
                    "parentNodeId": str(second_parent.pk),
                    "nodeVersion": str(first_node.version),
                },
            ),
            first_node.pk,
        )
        self.assertEqual(first_move.status_code, 200, self.payload(first_move))
        first_move_data = self.payload(first_move)
        second_node.refresh_from_db()
        second_move = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{second_node.pk}/move",
                {
                    "parentNodeId": str(second_parent.pk),
                    "nodeVersion": str(second_node.version),
                },
            ),
            second_node.pk,
        )
        self.assertEqual(second_move.status_code, 200, self.payload(second_move))
        latest_revision = self.payload(second_move)["revision"]

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": first_move_data["undo"]["token"],
                "revision": latest_revision,
            },
        ))

        self.assertEqual(undo_response.status_code, 409, self.payload(undo_response))
        self.assertEqual(self.payload(undo_response)["code"], "UNDO_STALE")
        first_node.refresh_from_db()
        self.assertEqual(first_node.parent_node_id, second_parent.pk)

    def test_undo_rejects_another_users_token(self):
        first_parent = TaskTreeNode.objects.create(
            task=self.make_task("跨用户撤销原父任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        second_parent = TaskTreeNode.objects.create(
            task=self.make_task("跨用户撤销目标父任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        moving_node = TaskTreeNode.objects.create(
            task=self.make_task("不允许他人撤销的任务"),
            parent_node=first_parent,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        move_response = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{moving_node.pk}/move",
                {
                    "parentNodeId": str(second_parent.pk),
                    "nodeVersion": str(moving_node.version),
                },
            ),
            moving_node.pk,
        )
        self.assertEqual(move_response.status_code, 200, self.payload(move_response))
        move_data = self.payload(move_response)

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": move_data["undo"]["token"],
                "revision": move_data["revision"],
            },
            user_id="member-1",
        ))

        self.assertEqual(undo_response.status_code, 403, self.payload(undo_response))
        self.assertEqual(self.payload(undo_response)["code"], "UNDO_FORBIDDEN")
        moving_node.refresh_from_db()
        self.assertEqual(moving_node.parent_node_id, second_parent.pk)

    def test_undo_global_delete_restores_same_container_occurrence_order(self):
        shared_task = self.make_task("同容器多位置删除撤销")
        first = TaskTreeNode.objects.create(
            task=shared_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=0,
        )
        middle = TaskTreeNode.objects.create(
            task=self.make_task("同容器中间任务"),
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        second = TaskTreeNode.objects.create(
            task=shared_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=2,
        )

        delete_response = task_views.task_item(
            self.request(
                "delete",
                f"/api/task-management/tasks/{shared_task.pk}",
            ),
            shared_task.pk,
        )
        self.assertEqual(delete_response.status_code, 200, self.payload(delete_response))
        delete_data = self.payload(delete_response)
        self.assertIn("undo", delete_data)

        undo_response = task_views.undo_last_operation(self.request(
            "post",
            "/api/task-management/undo",
            {
                "token": delete_data["undo"]["token"],
                "revision": delete_data["revision"],
            },
        ))

        self.assertEqual(undo_response.status_code, 200, self.payload(undo_response))
        shared_task.refresh_from_db()
        self.assertFalse(shared_task.is_deleted)
        active_root_ids = list(
            TaskTreeNode.objects.filter(
                tree_scope=TaskTreeNode.TREE_COMPANY,
                parent_node__isnull=True,
                category__isnull=True,
                is_deleted=False,
            )
            .order_by("sort_order", "id")
            .values_list("id", flat=True)
        )
        self.assertEqual(active_root_ids, [first.pk, middle.pk, second.pk])

    def test_global_task_delete_soft_deletes_every_occurrence(self):
        task = self.make_task("全局删除任务")
        task.detail_html = "<p>不应进入删除历史的完整正文</p>"
        task.detail_text = "不应进入删除历史的完整正文"
        task.save(update_fields=["detail_html", "detail_text"])
        first = TaskTreeNode.objects.create(
            task=task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        second = TaskTreeNode.objects.create(
            task=task,
            tree_scope=TaskTreeNode.TREE_PERSON,
            tree_user_id="admin-1",
        )

        response = task_views.task_item(
            self.request(
                "delete",
                f"/api/task-management/tasks/{task.pk}",
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        task.refresh_from_db()
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertTrue(task.is_deleted)
        self.assertTrue(first.is_deleted)
        self.assertTrue(second.is_deleted)
        self.assertEqual(self.payload(response)["affectedLocationCount"], 2)
        delete_history = TaskHistoryLog.objects.get(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(task.pk),
            action="deleted",
        )
        self.assertNotIn("detailText", delete_history.details["before"])

    def test_task_node_parent_allows_repeated_task_but_rejects_node_cycles(self):
        shared_task = self.make_task("祖先重复任务")
        ancestor = TaskTreeNode.objects.create(
            task=shared_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        other_task = self.make_task("中间任务")
        descendant = TaskTreeNode.objects.create(
            task=other_task,
            parent_node=ancestor,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        duplicate = TaskTreeNode.objects.create(
            task=shared_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        task_permissions.validate_task_node_parent(duplicate, descendant)
        with self.assertRaises(task_permissions.TaskDomainError) as cycle_error:
            task_permissions.validate_task_node_parent(ancestor, descendant)
        self.assertEqual(cycle_error.exception.code, "TASK_NODE_CYCLE")

    def test_cross_view_reference_does_not_expand_tree_permissions(self):
        task = self.make_task("成员可见但不能放入公司根的任务")

        response = task_views.task_nodes_collection(
            self.request(
                "post",
                "/api/task-management/task-nodes",
                {
                    "taskId": str(task.pk),
                    "treeScope": "company",
                },
                user_id="member-1",
            )
        )

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertFalse(TaskTreeNode.objects.filter(task=task).exists())

    def test_explicit_root_tree_contract_keeps_task_structure_neutral(self):
        category = self.make_category(
            "个人树节点协议标签",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            tree_scope=TaskCategory.TREE_PERSON,
            tree_user_id="member-1",
        )

        response = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "节点协议个人根任务",
                "originScope": "person",
                "treeScope": "person",
                "treeUserId": "member-1",
                "categoryId": str(category.pk),
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
            user_id="member-1",
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        task = TaskItem.objects.get(content="节点协议个人根任务")
        node = TaskTreeNode.objects.get(task=task)
        self.assertIsNone(task.parent_id)
        self.assertIsNone(task.category_id)
        self.assertEqual(task.tree_scope, TaskItem.ORIGIN_COMPANY)
        self.assertIsNone(task.tree_department_id)
        self.assertEqual(task.tree_user_id, "")
        self.assertEqual(task.sort_order, 0)
        self.assertIsNone(node.parent_node_id)
        self.assertEqual(node.category_id, category.pk)
        self.assertEqual(node.tree_scope, TaskTreeNode.TREE_PERSON)
        self.assertEqual(node.tree_user_id, "member-1")

    def test_legacy_parent_contract_still_writes_compatible_structure(self):
        category = self.make_category("旧协议父任务标签")
        parent = self.make_task("旧协议父任务")
        parent.category = category
        parent.save(update_fields=["category"])
        parent_node = TaskTreeNode.objects.create(
            task=parent,
            category=category,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        response = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "旧协议子任务",
                "originScope": "company",
                "treeScope": "company",
                "parentId": str(parent.pk),
                "recipients": [{"type": "employee", "id": "member-1"}],
            },
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        task = TaskItem.objects.get(content="旧协议子任务")
        node = TaskTreeNode.objects.get(task=task)
        self.assertEqual(task.parent_id, parent.pk)
        self.assertEqual(task.category_id, category.pk)
        self.assertEqual(task.tree_scope, TaskItem.ORIGIN_COMPANY)
        self.assertEqual(node.parent_node_id, parent_node.pk)
        self.assertEqual(node.category_id, category.pk)

    def test_task_node_reference_rejects_hidden_target_parent(self):
        category = self.make_category(
            "成员不可见的目标标签",
        )
        hidden_parent = self.make_task(
            "成员不可见的目标父任务",
            recipient_id="other-1",
        )
        hidden_parent_node = TaskTreeNode.objects.create(
            task=hidden_parent,
            category=category,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        referenced_task = self.make_task("成员可引用的任务", assignee_user_id="member-1")

        response = task_views.task_nodes_collection(self.request(
            "post",
            "/api/task-management/task-nodes",
            {
                "taskId": str(referenced_task.pk),
                "parentNodeId": str(hidden_parent_node.pk),
                "treeScope": "company",
            },
            user_id="member-1",
        ))

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_NODE_FORBIDDEN")
        self.assertFalse(TaskTreeNode.objects.filter(task=referenced_task).exists())

    def test_task_node_move_rejects_inaccessible_target_tree_without_moving_source(self):
        # Structure access belongs to the whole department tree now. A legacy
        # category ACL inside the member's own department is no longer a denial.
        target_department = self.make_auth_department("仅其他人管理的部门", manager_user_id="other-1")
        task_views._org_snapshot(self.request("get", "/api/task-management/workspace"), required=True)
        category = self.make_category(
            "成员可管理的移动标签",
            level=TaskCategoryPermission.LEVEL_MANAGE,
            tree_scope=TaskCategory.TREE_DEPARTMENT,
            tree_department=self.department,
        )
        hidden_parent = self.make_task(
            "成员不可见的移动目标父任务",
            recipient_id="other-1",
        )
        hidden_parent_node = TaskTreeNode.objects.create(
            task=hidden_parent,
            category=self.make_category(
                "成员不可见的移动目标标签",
                tree_scope=TaskCategory.TREE_DEPARTMENT,
                tree_department=target_department,
            ),
            tree_scope=TaskTreeNode.TREE_DEPARTMENT,
            tree_department=target_department,
        )
        moving_task = self.make_task("成员可移动的任务")
        moving_node = TaskTreeNode.objects.create(
            task=moving_task,
            category=category,
            tree_scope=TaskTreeNode.TREE_DEPARTMENT,
            tree_department=self.department,
            sort_order=1,
        )

        response = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{moving_node.pk}/move",
                {
                    "parentNodeId": str(hidden_parent_node.pk),
                    "treeScope": "department",
                    "treeDepartmentId": str(target_department.pk),
                    "nodeVersion": str(moving_node.version),
                },
                user_id="member-1",
            ),
            moving_node.pk,
        )

        self.assertEqual(response.status_code, 403, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_NODE_FORBIDDEN")
        moving_node.refresh_from_db()
        self.assertIsNone(moving_node.parent_node_id)
        self.assertEqual(moving_node.category_id, category.pk)
        self.assertEqual(moving_node.version, 1)

    def test_task_node_move_between_same_named_parents_records_stable_locations(self):
        first_parent_task = self.make_task("同名父任务")
        first_parent = TaskTreeNode.objects.create(
            task=first_parent_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        second_parent_task = self.make_task("同名父任务")
        second_parent = TaskTreeNode.objects.create(
            task=second_parent_task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        moving_task = self.make_task("需要移动的任务")
        moving_node = TaskTreeNode.objects.create(
            task=moving_task,
            parent_node=first_parent,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )

        response = task_views.task_node_move(
            self.request(
                "post",
                f"/api/task-management/task-nodes/{moving_node.pk}/move",
                {
                    "parentNodeId": str(second_parent.pk),
                    "nodeVersion": str(moving_node.version),
                },
            ),
            moving_node.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        history_item = TaskHistoryLog.objects.get(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(moving_task.pk),
            node_id=str(moving_node.pk),
            action="node_moved",
        )
        self.assertIn(f"节点{first_parent.pk}", history_item.summary)
        self.assertIn(f"节点{second_parent.pk}", history_item.summary)

    def test_task_history_filters_structural_events_by_node_id(self):
        task = self.make_task("多位置历史任务")
        first_node = TaskTreeNode.objects.create(
            task=task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
        )
        second_node = TaskTreeNode.objects.create(
            task=task,
            tree_scope=TaskTreeNode.TREE_COMPANY,
            sort_order=1,
        )
        TaskHistoryLog.objects.create(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(task.pk),
            target_name=task.content,
            action="updated",
            action_label="编辑任务",
            summary="编辑任务内容",
            actor_user_id="admin-1",
            actor_name="公司负责人",
        )
        TaskHistoryLog.objects.create(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(task.pk),
            target_name=task.content,
            node_id=str(first_node.pk),
            action="moved_first",
            action_label="移动任务节点",
            summary="移动第一个任务位置",
            actor_user_id="admin-1",
            actor_name="公司负责人",
        )
        TaskHistoryLog.objects.create(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(task.pk),
            target_name=task.content,
            node_id=str(second_node.pk),
            action="moved_second",
            action_label="移动任务节点",
            summary="移动第二个任务位置",
            actor_user_id="admin-1",
            actor_name="公司负责人",
        )

        response = task_views.history(
            self.request(
                "get",
                f"/api/task-management/history/task/{task.pk}?nodeId={first_node.pk}",
            ),
            TaskHistoryLog.TARGET_TASK,
            str(task.pk),
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["nodeId"], str(first_node.pk))
        self.assertEqual(data["total"], 2)
        self.assertEqual(
            {item["action"] for item in data["items"]},
            {"updated", "moved_first"},
        )

        paged_response = task_views.history(
            self.request(
                "get",
                f"/api/task-management/history/task/{task.pk}"
                f"?nodeId={first_node.pk}&page=2&pageSize=1",
            ),
            TaskHistoryLog.TARGET_TASK,
            str(task.pk),
        )
        self.assertEqual(paged_response.status_code, 200, self.payload(paged_response))
        paged_data = self.payload(paged_response)
        self.assertEqual(paged_data["page"], 2)
        self.assertEqual(paged_data["pageSize"], 1)
        self.assertEqual(paged_data["total"], 2)
        self.assertEqual(len(paged_data["items"]), 1)
        self.assertFalse(paged_data["hasMore"])

        global_response = task_views.history(
            self.request(
                "get",
                f"/api/task-management/history/task/{task.pk}",
            ),
            TaskHistoryLog.TARGET_TASK,
            str(task.pk),
        )
        self.assertEqual(global_response.status_code, 200, self.payload(global_response))
        self.assertEqual(
            [item["action"] for item in self.payload(global_response)["items"]],
            ["updated"],
        )

    def test_category_history_redacts_permission_details_for_viewer(self):
        category = self.make_category(
            "仅查看标签",
            level=TaskCategoryPermission.LEVEL_VIEW,
            target_id="member-1",
            tree_scope=TaskCategory.TREE_PERSON,
            tree_user_id="member-1",
        )
        TaskHistoryLog.objects.create(
            target_type=TaskHistoryLog.TARGET_CATEGORY,
            target_id=str(category.pk),
            target_name=category.name,
            action="permissions_updated",
            action_label="修改标签权限",
            summary="修改标签权限\n【权限】部门成员 > 其他成员",
            details={
                "changes": [
                    {
                        "field": "permissions",
                        "label": "权限",
                        "before": "部门成员",
                        "after": "其他成员",
                    }
                ],
                "before": {"permissions": [{"targetName": "部门成员"}]},
                "after": {"permissions": [{"targetName": "其他成员"}]},
            },
            actor_user_id="admin-1",
            actor_name="公司负责人",
        )

        response = task_views.history(
            self.request(
                "get",
                f"/api/task-management/history/category/{category.pk}",
                user_id="member-1",
            ),
            TaskHistoryLog.TARGET_CATEGORY,
            str(category.pk),
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        history_item = self.payload(response)["items"][0]
        self.assertEqual(history_item["summary"], "修改标签权限")
        self.assertEqual(history_item["changes"], [])
        serialized_details = json.dumps(history_item["details"], ensure_ascii=False)
        self.assertNotIn("permissions", serialized_details)
        self.assertNotIn("部门成员", serialized_details)
        self.assertNotIn("其他成员", serialized_details)

    def test_task_edit_history_records_real_proxy_actor(self):
        task = self.make_task("编辑前任务")
        response = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"content": "编辑后任务"},
                proxy=True,
            ),
            task.pk,
        )

        self.assertEqual(response.status_code, 200, self.payload(response))
        history_item = TaskHistoryLog.objects.get(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(task.pk),
            action="updated",
        )
        self.assertEqual(history_item.actor_user_id, "actor-1")
        self.assertEqual(history_item.actor_name, "代理操作人")
        self.assertIn("【任务】编辑前任务 > 编辑后任务", history_item.summary)
        self.assertNotIn("detailText", history_item.details["before"])
        self.assertNotIn("detailText", history_item.details["after"])

    def test_task_workflow_records_creation_and_main_transition_path(self):
        created_response = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "状态流转任务",
                "completionConfirmationRequired": True,
                "originScope": TaskItem.ORIGIN_PERSON,
                "treeScope": "person", "treeUserId": "admin-1",
                "recipients": [{"type": "employee", "id": "member-1"}],
                "assigneeUserIds": ["member-1"],
            },
        ))
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created_data = self.payload(created_response)
        task = TaskItem.objects.get(pk=created_data["task"]["id"])
        self.assertEqual(
            created_data["task"]["workflowStage"],
            TaskItem.WORKFLOW_STAGE_PROCESSING,
        )
        self.assertEqual(
            created_data["task"]["workflowState"],
            "pending_acceptance",
        )
        self.assertEqual(created_data["task"]["scheduleState"], "processing")
        self.assertEqual(created_data["task"]["pendingAction"], "")
        self.assertTrue(created_data["task"]["completionConfirmationRequired"])
        created_record = TaskProcessRecord.objects.get(task=task)
        self.assertEqual(created_record.action, TaskProcessRecord.ACTION_CREATED)
        self.assertEqual(created_record.from_stage, "pending_acceptance")
        self.assertEqual(created_record.to_stage, "pending_acceptance")
        self.assertEqual(created_record.task_version, task.version)
        created_history = TaskHistoryLog.objects.get(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(task.pk),
            action="created",
        )
        self.assertNotIn("detailText", created_history.details["after"])

        records_response = task_views.task_process_records(
            self.request(
                "get",
                f"/api/task-management/tasks/{task.pk}/process-records?pageSize=1",
                user_id="member-1",
            ),
            task.pk,
        )
        self.assertEqual(records_response.status_code, 200, self.payload(records_response))
        self.assertEqual(self.payload(records_response)["total"], 1)

        progress_response = task_views.task_process_records(
            self.request(
                "post",
                f"/api/task-management/tasks/{task.pk}/process-records",
                {
                    "action": TaskProcessRecord.ACTION_PROGRESS,
                    "expectedWorkflowStage": task.workflow_stage,
                },
                user_id="member-1",
            ),
            task.pk,
        )
        self.assertEqual(
            progress_response.status_code,
            201,
            self.payload(progress_response),
        )
        self.assertEqual(self.payload(progress_response)["record"]["contentText"], "")
        self.assertEqual(self.payload(progress_response)["task"]["acceptanceState"], "pending_acceptance")
        self.accept_task(task)

        transitions = [
            (
                TaskProcessRecord.ACTION_COMPLETED,
                TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
                TaskItem.PENDING_ACTION_COMPLETE,
                "member-1",
            ),
            (
                TaskProcessRecord.ACTION_RETURNED,
                TaskItem.WORKFLOW_STAGE_PROCESSING,
                "",
                "admin-1",
            ),
            (
                TaskProcessRecord.ACTION_COMPLETED,
                TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
                TaskItem.PENDING_ACTION_COMPLETE,
                "member-1",
            ),
            (
                TaskProcessRecord.ACTION_ARCHIVED,
                TaskItem.WORKFLOW_STAGE_COMPLETED,
                "",
                "admin-1",
            ),
        ]
        for action, expected_stage, expected_pending_action, user_id in transitions:
            with self.subTest(action=action):
                response = self.process_task(task, action, content="", user_id=user_id)
                self.assertEqual(response.status_code, 201, self.payload(response))
                data = self.payload(response)
                self.assertEqual(data["task"]["workflowStage"], expected_stage)
                self.assertEqual(
                    data["task"]["pendingAction"],
                    expected_pending_action,
                )
                self.assertEqual(data["record"]["toStage"], expected_stage)
                self.assertEqual(data["record"]["contentText"], "")
                if action == TaskProcessRecord.ACTION_COMPLETED:
                    self.assertTrue(data["task"]["completionRequiresReview"])
                task.refresh_from_db()
                self.assertEqual(task.pending_action, expected_pending_action)

        self.assertEqual(
            self.payload(response)["task"]["availableProcessActions"],
            [TaskProcessRecord.ACTION_RESTARTED, TaskProcessRecord.ACTION_TASK_ARCHIVED, TaskProcessRecord.ACTION_PROGRESS],
        )
        self.assertEqual(TaskProcessRecord.objects.filter(task=task).count(), 7)

    def test_task_defaults_to_direct_completion_and_manual_confirmation_is_retained(self):
        response = task_views.tasks_collection(self.request("post", "/tasks", {
            "content": "默认不需要确认", "originScope": "person",
            "treeScope": "person", "treeUserId": "admin-1",
            "recipients": [{"type": "employee", "id": "member-1"}],
            "assigneeUserIds": ["member-1"],
        }))
        self.assertEqual(response.status_code, 201, self.payload(response))
        task = TaskItem.objects.get(pk=self.payload(response)["task"]["id"])
        self.assertFalse(task.completion_confirmation_required)
        self.accept_task(task)
        completed = self.process_task(task, TaskProcessRecord.ACTION_COMPLETED, user_id="member-1")
        self.assertEqual(completed.status_code, 201, self.payload(completed))
        self.assertEqual(self.payload(completed)["task"]["workflowStage"], "completed")

        manual = self.make_task("用户主动开启确认", completion_confirmation_required=False)
        TaskAssignee.objects.create(task=manual, user_id="member-1", user_name="部门成员")
        self.accept_task(manual)
        for payload in ({"completionConfirmationRequired": True}, {"content": "开启确认后修改标题"}):
            edited = task_views.task_item(self.request("patch", f"/tasks/{manual.pk}", payload), manual.pk)
            self.assertEqual(edited.status_code, 200, self.payload(edited))
            manual.refresh_from_db()
            self.assertTrue(manual.completion_confirmation_required)
        pending = self.process_task(manual, TaskProcessRecord.ACTION_COMPLETED, user_id="member-1")
        self.assertEqual(pending.status_code, 201, self.payload(pending))
        self.assertEqual(self.payload(pending)["task"]["pendingAction"], "complete")
        self.assertEqual(self.payload(pending)["task"]["workflowStage"], "pending_confirmation")

    def test_task_without_completion_confirmation_finishes_immediately(self):
        created_response = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "无需确认任务",
                "originScope": TaskItem.ORIGIN_PERSON,
                "treeScope": "person", "treeUserId": "admin-1",
                "recipients": [{"type": "employee", "id": "member-1"}],
                "assigneeUserIds": ["member-1"],
                "completionConfirmationRequired": False,
            },
        ))
        self.assertEqual(created_response.status_code, 201, self.payload(created_response))
        created_task = self.payload(created_response)["task"]
        self.assertFalse(created_task["completionConfirmationRequired"])
        task = TaskItem.objects.get(pk=created_task["id"])
        self.assertFalse(task.completion_confirmation_required)
        self.accept_task(task)

        completed = self.process_task(
            task,
            TaskProcessRecord.ACTION_COMPLETED,
            user_id="member-1",
        )

        self.assertEqual(completed.status_code, 201, self.payload(completed))
        data = self.payload(completed)
        self.assertEqual(
            data["task"]["workflowStage"],
            TaskItem.WORKFLOW_STAGE_COMPLETED,
        )
        self.assertEqual(data["task"]["pendingAction"], "")
        self.assertFalse(data["task"]["completionRequiresReview"])
        self.assertEqual(
            data["task"]["availableProcessActions"],
            [TaskProcessRecord.ACTION_RESTARTED, TaskProcessRecord.ACTION_TASK_ARCHIVED, TaskProcessRecord.ACTION_PROGRESS],
        )
        self.assertEqual(
            data["record"]["toStage"],
            TaskItem.WORKFLOW_STAGE_COMPLETED,
        )
        self.assertEqual(
            data["record"]["toState"],
            TaskItem.WORKFLOW_STAGE_COMPLETED,
        )
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_COMPLETED)
        self.assertEqual(task.pending_action, "")

    def test_initiator_finishes_confirmation_task_without_self_review(self):
        task = self.make_task("发起人本人提交完成", assignee_user_id="admin-1")
        TaskAssignee.objects.create(
            task=task,
            user_id="admin-1",
            user_name="公司负责人",
        )
        self.assertTrue(task.completion_confirmation_required)

        completed = self.process_task(
            task,
            TaskProcessRecord.ACTION_COMPLETED_DIRECTLY,
            user_id="admin-1",
        )

        self.assertEqual(completed.status_code, 201, self.payload(completed))
        data = self.payload(completed)
        self.assertTrue(data["task"]["completionConfirmationRequired"])
        self.assertFalse(data["task"]["completionRequiresReview"])
        self.assertEqual(
            data["task"]["workflowStage"],
            TaskItem.WORKFLOW_STAGE_COMPLETED,
        )
        self.assertEqual(data["task"]["pendingAction"], "")
        self.assertEqual(
            data["task"]["availableProcessActions"],
            [TaskProcessRecord.ACTION_RESTARTED, TaskProcessRecord.ACTION_TASK_ARCHIVED, TaskProcessRecord.ACTION_PROGRESS],
        )
        self.assertEqual(
            data["record"]["toStage"],
            TaskItem.WORKFLOW_STAGE_COMPLETED,
        )
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_COMPLETED)
        self.assertEqual(task.pending_action, "")

    def test_receiver_completion_requires_review_and_sender_can_complete_directly(self):
        task = self.make_task("负责人提交需要确认，发起人可以直接完成")
        TaskAssignee.objects.create(
            task=task,
            user_id="member-1",
            user_name="部门成员",
        )
        self.accept_task(task)

        completed = self.process_task(
            task,
            TaskProcessRecord.ACTION_COMPLETED,
            user_id="member-1",
        )

        self.assertEqual(completed.status_code, 201, self.payload(completed))
        data = self.payload(completed)
        self.assertTrue(data["task"]["completionRequiresReview"])
        self.assertEqual(
            data["task"]["workflowStage"],
            TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
        )
        self.assertEqual(
            data["task"]["pendingAction"],
            TaskItem.PENDING_ACTION_COMPLETE,
        )

        returned = self.process_task(task, TaskProcessRecord.ACTION_RETURNED, user_id="admin-1")
        self.assertEqual(returned.status_code, 201, self.payload(returned))
        direct = self.process_task(task, TaskProcessRecord.ACTION_COMPLETED_DIRECTLY, user_id="admin-1")
        self.assertEqual(direct.status_code, 201, self.payload(direct))
        self.assertEqual(self.payload(direct)["task"]["workflowStage"], "completed")

    def test_task_without_completion_confirmation_keeps_termination_review(self):
        task = self.make_task("无需完成确认但终止仍需审核")
        task.completion_confirmation_required = False
        task.save(update_fields=["completion_confirmation_required"])
        TaskAssignee.objects.create(
            task=task,
            user_id="member-1",
            user_name="部门成员",
        )

        requested = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_REQUESTED,
            user_id="member-1",
        )

        self.assertEqual(requested.status_code, 201, self.payload(requested))
        requested_task = self.payload(requested)["task"]
        self.assertEqual(
            requested_task["workflowStage"],
            TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
        )
        self.assertEqual(
            requested_task["pendingAction"],
            TaskItem.PENDING_ACTION_TERMINATE,
        )

    def test_completion_confirmation_contract_is_strict_and_initiator_controlled(self):
        invalid = task_views.tasks_collection(self.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "错误完成确认配置",
                "originScope": TaskItem.ORIGIN_COMPANY,
                "recipients": [{"type": "employee", "id": "member-1"}],
                "assigneeUserIds": ["member-1"],
                "completionConfirmationRequired": "false",
            },
        ))
        self.assertEqual(invalid.status_code, 400, self.payload(invalid))
        self.assertEqual(self.payload(invalid)["code"], "INVALID_REQUEST")

        task = self.make_task("完成确认配置权限")
        TaskAssignee.objects.create(
            task=task,
            user_id="member-1",
            user_name="部门成员",
        )
        denied = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"completionConfirmationRequired": False},
                user_id="member-1",
            ),
            task.pk,
        )
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        self.assertEqual(
            self.payload(denied)["code"],
            "COMPLETION_CONFIRMATION_EDIT_FORBIDDEN",
        )

        task.refresh_from_db()
        previous_version = task.version
        self.workspace.refresh_from_db()
        previous_revision = self.workspace.revision
        allowed = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"completionConfirmationRequired": False},
                user_id="admin-1",
            ),
            task.pk,
        )
        self.assertEqual(allowed.status_code, 200, self.payload(allowed))
        allowed_data = self.payload(allowed)
        self.assertFalse(allowed_data["task"]["completionConfirmationRequired"])
        self.assertTrue(allowed_data["task"]["canEditCompletionConfirmation"])
        self.assertEqual(allowed_data["task"]["version"], previous_version + 1)
        self.assertEqual(int(allowed_data["revision"]), previous_revision + 1)
        history = TaskHistoryLog.objects.get(
            target_type=TaskHistoryLog.TARGET_TASK,
            target_id=str(task.pk),
            action="updated",
        )
        confirmation_change = next(
            change
            for change in history.details["changes"]
            if change["field"] == "completionConfirmation"
        )
        self.assertEqual(confirmation_change["before"], "需要确认")
        self.assertEqual(confirmation_change["after"], "无需确认")

    def test_only_initiator_reviews_completion_and_pending_review_mode_is_locked(self):
        task = self.make_task("发起人审核完成")
        TaskAssignee.objects.create(
            task=task,
            user_id="member-1",
            user_name="部门成员",
        )
        self.accept_task(task)
        requested = self.process_task(
            task,
            TaskProcessRecord.ACTION_COMPLETED,
            user_id="member-1",
        )
        self.assertEqual(requested.status_code, 201, self.payload(requested))

        task.refresh_from_db()
        member_request = self.request(
            "get",
            "/api/task-management/tasks",
            user_id="member-1",
        )
        member_actions = task_views._available_task_process_actions(
            task,
            member_request,
        )
        self.assertNotIn(TaskProcessRecord.ACTION_RETURNED, member_actions)
        self.assertNotIn(TaskProcessRecord.ACTION_ARCHIVED, member_actions)
        denied_review = self.process_task(
            task,
            TaskProcessRecord.ACTION_ARCHIVED,
            user_id="member-1",
        )
        self.assertEqual(denied_review.status_code, 403, self.payload(denied_review))
        self.assertEqual(self.payload(denied_review)["code"], "PROCESS_ACTION_FORBIDDEN")

        locked = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {"completionConfirmationRequired": False},
                user_id="admin-1",
            ),
            task.pk,
        )
        self.assertEqual(locked.status_code, 409, self.payload(locked))
        self.assertEqual(
            self.payload(locked)["code"],
            "COMPLETION_CONFIRMATION_IN_PROGRESS",
        )
        task.refresh_from_db()
        self.assertTrue(task.completion_confirmation_required)
        self.assertEqual(
            task.workflow_stage,
            TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
        )

    def test_future_start_date_is_serialized_as_derived_not_started_state(self):
        task = self.make_task("未来开始的任务", assignee_user_id="admin-1")
        task.start_date = date(2026, 9, 19)
        task.save(update_fields=["start_date"])

        with patch(
            "task_management_api.task_views.timezone.localdate",
            return_value=date(2026, 9, 18),
        ):
            response = task_views.task_item(
                self.request("get", f"/api/task-management/tasks/{task.pk}"),
                task.pk,
            )

        self.assertEqual(response.status_code, 200, self.payload(response))
        serialized_task = self.payload(response)["item"]
        self.assertEqual(
            serialized_task["workflowStage"],
            TaskItem.WORKFLOW_STAGE_PROCESSING,
        )
        self.assertEqual(serialized_task["workflowState"], "not_started")
        self.assertEqual(serialized_task["workflowStateLabel"], "待开始")
        self.assertEqual(serialized_task["acceptanceState"], "accepted")
        self.assertEqual(serialized_task["scheduleState"], "not_started")

    def test_missing_start_date_and_date_edits_derive_workflow_state(self):
        task = self.make_task("未安排开始日期的任务", assignee_user_id="admin-1")
        task.start_date = None
        task.save(update_fields=["start_date"])
        path = f"/api/task-management/tasks/{task.pk}"
        with patch("task_management_api.task_views.timezone.localdate", return_value=date(2026, 11, 17)):
            version = task.version
            response = task_views.task_item(self.request("get", path), task.pk)
            self.assertEqual(response.status_code, 200, self.payload(response))
            self.assertEqual(self.payload(response)["item"]["workflowState"], "not_started")
            self.assertEqual(self.payload(response)["item"]["workflowStateLabel"], "待开始")
            self.assertEqual(self.payload(response)["item"]["scheduleState"], "not_started")
            task.refresh_from_db()
            self.assertEqual(task.version, version, "reading derived state must not write the task")
            for start_date, expected in [
                ("2026-11-17", "processing"),
                (None, "not_started"),
                ("2026-11-18", "not_started"),
                ("2026-11-16", "processing"),
            ]:
                with self.subTest(start_date=start_date):
                    response = task_views.task_item(self.request("patch", path, {"startDate": start_date}), task.pk)
                    self.assertEqual(response.status_code, 200, self.payload(response))
                    self.assertEqual(self.payload(response)["item"]["workflowStage"], TaskItem.WORKFLOW_STAGE_PROCESSING)
                    self.assertEqual(self.payload(response)["item"]["workflowState"], expected)
                    self.assertEqual(self.payload(response)["item"]["scheduleState"], expected)
                    self.assertEqual(self.payload(response)["item"]["acceptanceState"], "accepted")
                    refreshed = task_views.task_item(self.request("get", path), task.pk)
                    self.assertEqual(self.payload(refreshed)["item"]["workflowState"], expected)

    def test_missing_start_date_preserves_review_and_terminal_states(self):
        task = self.make_task("无日期的确认与终态任务")
        task.start_date = None
        path = f"/api/task-management/tasks/{task.pk}"
        for stage in [TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
                      TaskItem.WORKFLOW_STAGE_COMPLETED, TaskItem.WORKFLOW_STAGE_TERMINATED]:
            with self.subTest(stage=stage):
                task.workflow_stage = stage
                task.pending_action = "complete" if stage == TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION else ""
                task.save(update_fields=["workflow_stage", "pending_action", "start_date"])
                response = task_views.task_item(self.request("get", path), task.pk)
                self.assertEqual(response.status_code, 200, self.payload(response))
                self.assertEqual(self.payload(response)["item"]["workflowState"], stage)

    def test_completed_and_terminated_tasks_can_restart_with_content(self):
        cases = (
            (
                TaskItem.WORKFLOW_STAGE_COMPLETED,
                "member-1",
                [
                    TaskProcessRecord.ACTION_PROGRESS,
                    TaskProcessRecord.ACTION_COMPLETED,
                    TaskProcessRecord.ACTION_ABORT_REQUESTED,
                ],
            ),
            (
                TaskItem.WORKFLOW_STAGE_TERMINATED,
                "admin-1",
                [
                    TaskProcessRecord.ACTION_PROGRESS,
                    TaskProcessRecord.ACTION_COMPLETED_DIRECTLY,
                    TaskProcessRecord.ACTION_ABORTED_BY_CREATOR,
                ],
            ),
        )
        for index, (stage, user_id, processing_actions) in enumerate(cases):
            with self.subTest(stage=stage, user_id=user_id):
                independent_actions = (["extension_requested"] if user_id == "member-1" else []) + ["intervention_requested"]
                task = self.make_task(f"终态任务重启 {index}")
                TaskAssignee.objects.create(
                    task=task,
                    user_id="member-1",
                    user_name="部门成员",
                )
                self.accept_task(task)
                task.workflow_stage = stage
                task.save(update_fields=["workflow_stage"])
                initial_version = task.version
                self.workspace.refresh_from_db()
                initial_revision = self.workspace.revision

                request = self.request(
                    "get",
                    "/api/task-management/tasks",
                    user_id=user_id,
                )
                self.assertEqual(
                    task_views._available_task_process_actions(task, request),
                    [TaskProcessRecord.ACTION_RESTARTED, TaskProcessRecord.ACTION_TASK_ARCHIVED, TaskProcessRecord.ACTION_PROGRESS],
                )

                response = self.process_task(
                    task,
                    TaskProcessRecord.ACTION_RESTARTED,
                    content="<p>重新安排处理</p>",
                    user_id=user_id,
                )

                self.assertEqual(response.status_code, 201, self.payload(response))
                data = self.payload(response)
                self.assertEqual(
                    data["task"]["workflowStage"],
                    TaskItem.WORKFLOW_STAGE_PROCESSING,
                )
                self.assertEqual(data["task"]["pendingAction"], "")
                self.assertEqual(
                    data["task"]["availableProcessActions"],
                    [*processing_actions, *independent_actions],
                )
                self.assertEqual(data["version"], initial_version + 1)
                self.assertEqual(int(data["revision"]), initial_revision + 1)
                self.assertEqual(data["record"]["action"], "restarted")
                self.assertEqual(data["record"]["actionLabel"], "重启任务")
                self.assertEqual(data["record"]["fromStage"], stage)
                self.assertEqual(
                    data["record"]["toStage"],
                    TaskItem.WORKFLOW_STAGE_PROCESSING,
                )
                self.assertEqual(data["record"]["contentText"], "重新安排处理")
                task.refresh_from_db()
                self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_PROCESSING)
                self.assertEqual(task.pending_action, "")
                self.assertEqual(task.version, initial_version + 1)
                history = TaskHistoryLog.objects.get(
                    target_type=TaskHistoryLog.TARGET_TASK,
                    target_id=str(task.pk),
                    action=TaskProcessRecord.ACTION_RESTARTED,
                )
                self.assertEqual(history.action_label, "重启任务")
                self.assertIn("重启任务", history.summary)
                self.assertIn("重新安排处理", history.summary)

    def test_restart_allows_empty_content_and_records_the_operation(self):
        task = self.make_task("重启任务无需填写说明")
        TaskAssignee.objects.create(
            task=task,
            user_id="member-1",
            user_name="部门成员",
        )
        task.workflow_stage = TaskItem.WORKFLOW_STAGE_COMPLETED
        task.save(update_fields=["workflow_stage"])
        initial_version = task.version
        self.workspace.refresh_from_db()
        initial_revision = self.workspace.revision

        response = self.process_task(
            task,
            TaskProcessRecord.ACTION_RESTARTED,
            content="",
        )

        self.assertEqual(response.status_code, 201, self.payload(response))
        self.assertEqual(self.payload(response)["record"]["contentHtml"], "")
        self.assertEqual(self.payload(response)["record"]["contentText"], "")
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_PROCESSING)
        self.assertEqual(task.version, initial_version + 1)
        self.assertEqual(self.workspace.revision, initial_revision + 1)
        self.assertTrue(
            TaskHistoryLog.objects.filter(
                target_type=TaskHistoryLog.TARGET_TASK,
                target_id=str(task.pk),
                action=TaskProcessRecord.ACTION_RESTARTED,
            ).exists()
        )

    def test_restart_clears_stale_pending_abandon_reference(self):
        task = self.make_task("终态任务清理残留放弃申请")
        TaskAssignee.objects.create(
            task=task,
            user_id="member-1",
            user_name="部门成员",
        )
        stale_record = TaskProcessRecord.objects.create(
            task=task,
            action=TaskProcessRecord.ACTION_ABORT_REQUESTED,
            from_stage=TaskItem.WORKFLOW_STAGE_PROCESSING,
            to_stage=TaskItem.WORKFLOW_STAGE_PROCESSING,
            user_id="member-1",
            user_name="部门成员",
            actor_user_id="member-1",
            actor_name="部门成员",
            task_version=task.version,
        )
        task.workflow_stage = TaskItem.WORKFLOW_STAGE_TERMINATED
        task.pending_abandon_record = stale_record
        task.save(update_fields=["workflow_stage", "pending_abandon_record"])

        response = self.process_task(task, TaskProcessRecord.ACTION_RESTARTED)

        self.assertEqual(response.status_code, 201, self.payload(response))
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_PROCESSING)
        self.assertEqual(task.pending_action, "")
        self.assertIsNone(task.pending_abandon_record_id)
        self.assertFalse(self.payload(response)["task"]["hasPendingAbandonRequest"])

    def test_restart_rejects_nonterminal_stage_and_viewer(self):
        task = self.make_task("非终态不能重启")
        TaskAssignee.objects.create(
            task=task,
            user_id="member-1",
            user_name="部门成员",
        )
        initial_version = task.version
        self.workspace.refresh_from_db()
        initial_revision = self.workspace.revision

        unavailable = self.process_task(task, TaskProcessRecord.ACTION_RESTARTED)
        self.assertEqual(unavailable.status_code, 409, self.payload(unavailable))
        self.assertEqual(
            self.payload(unavailable)["code"],
            "PROCESS_ACTION_NOT_AVAILABLE",
        )
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.version, initial_version)
        self.assertEqual(self.workspace.revision, initial_revision)
        self.assertFalse(task.process_records.exists())

        task.workflow_stage = TaskItem.WORKFLOW_STAGE_COMPLETED
        task.save(update_fields=["workflow_stage"])
        task.assignees.all().delete()
        # A read-only viewer must have source-view access; merely being an
        # old recipient no longer grants visibility under the current ACL.
        view = TaskUserView.objects.create(owner_user_id="admin-1", name="只读来源视图")
        TaskUserViewPermission.objects.create(
            view=view, permission_level="view", scope_type="employee",
            target_id="member-1", target_name="部门成员",
        )
        TaskTreeNode.objects.create(
            task=task, tree_scope="person", tree_user_id="admin-1", tree_view=view,
        )
        task.refresh_from_db()
        viewer_request = self.request(
            "get",
            "/api/task-management/tasks",
            user_id="member-1",
        )
        self.assertNotIn(
            TaskProcessRecord.ACTION_RESTARTED,
            task_views._available_task_process_actions(task, viewer_request),
        )

        denied = self.process_task(task, TaskProcessRecord.ACTION_RESTARTED)
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        self.assertEqual(
            self.payload(denied)["code"],
            "PROCESS_ACTION_FORBIDDEN",
        )
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_COMPLETED)
        self.assertEqual(task.version, initial_version)
        self.assertEqual(self.workspace.revision, initial_revision)
        self.assertFalse(task.process_records.exists())

    def test_direct_accept_requires_atomic_pool_command_without_failed_mutation(self):
        task = self.make_task("负责人填写预计日期接收任务", assignee_user_id="member-1")
        TaskAssignee.objects.create(task=task, user_id="member-1", user_name="部门成员")
        initial_version = task.version
        self.workspace.refresh_from_db()
        initial_revision = self.workspace.revision

        denied = self.process_task(task, TaskProcessRecord.ACTION_ACCEPTED, user_id="admin-1",
            extra={"expectedCompletionDate": "2099-12-31"})
        self.assertEqual(denied.status_code, 409, self.payload(denied))
        self.assertEqual(self.payload(denied)["code"], "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        response = self.process_task(task, TaskProcessRecord.ACTION_ACCEPTED)

        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_PROCESSING)
        self.assertEqual(task.pending_action, "")
        self.assertEqual(task.version, initial_version)
        self.assertEqual(self.workspace.revision, initial_revision)
        self.assertFalse(task.process_records.exists())
        start = task.start_date
        self.accept_task(task)
        self.workspace.refresh_from_db()
        self.assertEqual(task.version, initial_version + 1)
        self.assertEqual(self.workspace.revision, initial_revision + 1)
        self.assertEqual(task.start_date, start)
        self.assertEqual(task.accepted_by_user_id, "member-1")
        self.assertEqual(task.process_records.filter(action="accepted").count(), 1)

    def test_task_workflow_actions_reject_viewer_and_allow_assignee(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")
        task = self.make_task("仅查看者不能办理任务")
        viewer_request = self.request(
            "get",
            "/api/task-management/tasks",
            user_id="member-1",
        )
        self.assertNotIn(
            TaskProcessRecord.ACTION_COMPLETED,
            task_views._available_task_process_actions(task, viewer_request),
        )

        denied = self.process_task(task, TaskProcessRecord.ACTION_COMPLETED)
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        self.assertEqual(self.payload(denied)["code"], "PROCESS_ACTION_FORBIDDEN")
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_PROCESSING)
        self.assertEqual(task.pending_action, "")
        self.assertEqual(task.version, 1)
        self.assertEqual(self.workspace.revision, 1)
        self.assertFalse(task.process_records.exists())

        TaskAssignee.objects.create(task=task, user_id="member-1", user_name="部门成员")
        self.accept_task(task)
        submitted = self.process_task(task, TaskProcessRecord.ACTION_COMPLETED)
        self.assertEqual(submitted.status_code, 201, self.payload(submitted))
        self.assertEqual(
            self.payload(submitted)["task"]["workflowStage"],
            TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
        )
        self.assertEqual(
            self.payload(submitted)["task"]["pendingAction"],
            TaskItem.PENDING_ACTION_COMPLETE,
        )

    def test_task_workflow_abandon_rejection_always_returns_to_processing(self):
        task = self.make_task("放弃审批任务")
        TaskAssignee.objects.create(task=task, user_id="member-1", user_name="部门成员")
        self.accept_task(task)

        completion_requested = self.process_task(
            task,
            TaskProcessRecord.ACTION_COMPLETED,
        )
        self.assertEqual(
            completion_requested.status_code,
            201,
            self.payload(completion_requested),
        )
        self.assertEqual(
            self.payload(completion_requested)["task"]["pendingAction"],
            TaskItem.PENDING_ACTION_COMPLETE,
        )

        blocked = self.process_task(task, TaskProcessRecord.ACTION_ABORT_REQUESTED)
        self.assertEqual(blocked.status_code, 409, self.payload(blocked))
        task.refresh_from_db()
        withdrawn = self.process_task(task, "withdrawn", extra={
            "expectedSubmissionId": task.workflow_withdrawal["id"], "operationId": str(uuid.uuid4())})
        self.assertEqual(withdrawn.status_code, 201, self.payload(withdrawn))

        requested = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_REQUESTED,
            content="",
        )
        self.assertEqual(requested.status_code, 201, self.payload(requested))
        requested_data = self.payload(requested)
        self.assertEqual(requested_data["record"]["contentText"], "")
        self.assertEqual(
            requested_data["task"]["workflowState"],
            TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
        )
        self.assertEqual(
            requested_data["task"]["pendingAction"],
            TaskItem.PENDING_ACTION_TERMINATE,
        )
        request_id = requested_data["task"]["pendingAbandonRequest"]["id"]
        self.assertEqual(
            requested_data["task"]["pendingAbortRequest"]["id"],
            request_id,
        )

        stale = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_REJECTED,
            user_id="admin-1",
            extra={"expectedAbortRequestId": "999999"},
        )
        self.assertEqual(stale.status_code, 409, self.payload(stale))
        self.assertEqual(self.payload(stale)["code"], "ABANDON_REQUEST_CHANGED")

        rejected = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_REJECTED,
            content="",
            user_id="admin-1",
            extra={"expectedAbortRequestId": request_id},
        )
        self.assertEqual(rejected.status_code, 201, self.payload(rejected))
        rejected_task = self.payload(rejected)["task"]
        self.assertEqual(self.payload(rejected)["record"]["contentText"], "")
        self.assertEqual(rejected_task["workflowStage"], TaskItem.WORKFLOW_STAGE_PROCESSING)
        self.assertEqual(rejected_task["pendingAction"], "")
        self.assertFalse(rejected_task["hasPendingAbandonRequest"])
        task.refresh_from_db()
        self.assertEqual(task.pending_action, "")
        self.assertIsNone(task.pending_abandon_record_id)

        requested_again = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_REQUESTED,
            content="",
        )
        next_request_id = self.payload(requested_again)["task"]["pendingAbandonRequest"]["id"]
        approved = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_APPROVED,
            content="",
            user_id="admin-1",
            extra={"expectedAbandonRequestId": next_request_id},
        )
        self.assertEqual(approved.status_code, 201, self.payload(approved))
        self.assertEqual(self.payload(approved)["record"]["contentText"], "")
        self.assertEqual(
            self.payload(approved)["task"]["workflowStage"],
            TaskItem.WORKFLOW_STAGE_TERMINATED,
        )
        self.assertEqual(self.payload(approved)["task"]["pendingAction"], "")
        task.refresh_from_db()
        self.assertEqual(task.pending_action, "")
        self.assertIsNone(task.pending_abandon_record_id)

    def test_task_termination_actions_reject_viewer_and_allow_initiator(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")
        task = self.make_task("仅查看者不能终止")
        for action in (
            TaskProcessRecord.ACTION_ABORT_REQUESTED,
            TaskProcessRecord.ACTION_ABORTED_BY_CREATOR,
            TaskProcessRecord.ACTION_ABORT_APPROVED,
            TaskProcessRecord.ACTION_ABORT_REJECTED,
        ):
            with self.subTest(action=action):
                response = self.process_task(task, action)
                self.assertEqual(response.status_code, 403, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "PROCESS_ACTION_FORBIDDEN")
        self.assertFalse(TaskProcessRecord.objects.filter(task=task).exists())
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.revision, 1)

        response = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORTED_BY_CREATOR,
            content="",
            user_id="admin-1",
        )
        self.assertEqual(response.status_code, 201, self.payload(response))
        self.assertEqual(self.payload(response)["record"]["contentText"], "")
        self.assertEqual(self.payload(response)["task"]["workflowStage"], TaskItem.WORKFLOW_STAGE_TERMINATED)
        self.assertEqual(self.payload(response)["task"]["pendingAction"], "")

    def test_task_assignee_can_request_but_cannot_approve_own_termination(self):
        task = self.make_task("负责人申请终止")
        TaskAssignee.objects.create(task=task, user_id="member-1", user_name="部门成员")
        request = self.request("get", "/api/task-management/tasks", user_id="member-1")
        available = task_views._available_task_process_actions(task, request)
        self.assertIn(TaskProcessRecord.ACTION_ABORT_REQUESTED, available)
        self.assertNotIn(TaskProcessRecord.ACTION_ABORTED_BY_CREATOR, available)
        response = self.process_task(task, TaskProcessRecord.ACTION_ABORT_REQUESTED)
        self.assertEqual(response.status_code, 201, self.payload(response))
        self.assertEqual(
            self.payload(response)["task"]["pendingAction"],
            TaskItem.PENDING_ACTION_TERMINATE,
        )
        request_id = self.payload(response)["task"]["pendingAbandonRequest"]["id"]
        denied = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_APPROVED,
            extra={"expectedAbandonRequestId": request_id},
        )
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        approved = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_APPROVED,
            user_id="admin-1",
            extra={"expectedAbandonRequestId": request_id},
        )
        self.assertEqual(approved.status_code, 201, self.payload(approved))
        self.assertEqual(self.payload(approved)["task"]["workflowStage"], TaskItem.WORKFLOW_STAGE_TERMINATED)
        self.assertEqual(self.payload(approved)["task"]["pendingAction"], "")

    def test_department_recipient_manager_and_members_are_not_task_assignees(self):
        task = self.make_task(
            "接收部门不代表负责人",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        denied = self.process_task(task, TaskProcessRecord.ACTION_ABORT_REQUESTED)
        self.assertEqual(denied.status_code, 404, self.payload(denied))
        requested = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_REQUESTED,
            user_id="manager-1",
        )
        self.assertEqual(requested.status_code, 404, self.payload(requested))
        self.assertFalse(task.process_records.exists())
        self.assertEqual(task_permissions.task_direct_permissions(task), [])

    def test_additional_department_recipient_cannot_request_termination(self):
        task = self.make_task(
            "历史接收部门均不作为负责人",
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            recipient_id=str(self.department.pk),
        )
        extra_department = self.make_auth_department(
            "销售部",
            manager_user_id="other-1",
            manager_name="其他成员",
        )
        TaskRecipient.objects.create(
            task=task,
            recipient_type=TaskRecipient.TYPE_DEPARTMENT,
            department=extra_department,
            target_id=str(extra_department.pk),
            target_name=extra_department.name,
        )
        self.assertEqual(task.recipients.first().department_id, self.department.pk)
        extra_manager = self.request("get", "/api/task-management/tasks", user_id="other-1")
        self.assertFalse(task_permissions.can_view_task(extra_manager, task, self.workspace))
        self.assertNotIn(
            TaskProcessRecord.ACTION_ABORT_REQUESTED,
            task_views._available_task_process_actions(task, extra_manager),
        )
        denied = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_REQUESTED,
            user_id="other-1",
        )
        self.assertEqual(denied.status_code, 404, self.payload(denied))
        self.assertFalse(task.process_records.exists())

        denied_first_manager = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_REQUESTED,
            user_id="manager-1",
        )
        self.assertEqual(denied_first_manager.status_code, 404, self.payload(denied_first_manager))
        TaskAssignee.objects.create(task=task, user_id="manager-1", user_name="明确分配的人员")
        allowed = self.process_task(
            task,
            TaskProcessRecord.ACTION_ABORT_REQUESTED,
            user_id="manager-1",
        )
        self.assertEqual(allowed.status_code, 201, self.payload(allowed))
        self.assertEqual(
            self.payload(allowed)["task"]["pendingAction"],
            TaskItem.PENDING_ACTION_TERMINATE,
        )

    def test_task_workflow_requires_expected_stage_and_rejects_direct_patch(self):
        task = self.make_task("状态并发任务")
        TaskAssignee.objects.create(task=task, user_id="member-1", user_name="部门成员")
        missing_stage = task_views.task_process_records(
            self.request(
                "post",
                f"/api/task-management/tasks/{task.pk}/process-records",
                {
                    "action": TaskProcessRecord.ACTION_COMPLETED,
                    "contentHtml": "<p>完成说明</p>",
                },
                user_id="member-1",
            ),
            task.pk,
        )
        self.assertEqual(missing_stage.status_code, 409, self.payload(missing_stage))
        missing_data = self.payload(missing_stage)
        self.assertEqual(missing_data["code"], "WORKFLOW_STATE_CHANGED")
        self.assertEqual(missing_data["task"]["id"], str(task.pk))

        direct_patch = task_views.task_item(
            self.request(
                "patch",
                f"/api/task-management/tasks/{task.pk}",
                {
                    "workflowStage": TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
                    "pendingAction": TaskItem.PENDING_ACTION_COMPLETE,
                },
            ),
            task.pk,
        )
        self.assertEqual(direct_patch.status_code, 409, self.payload(direct_patch))
        self.assertEqual(self.payload(direct_patch)["code"], "WORKFLOW_ACTION_REQUIRED")
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, TaskItem.WORKFLOW_STAGE_PROCESSING)
        self.assertEqual(task.pending_action, "")
        self.assertFalse(TaskProcessRecord.objects.filter(task=task).exists())


    def test_personal_view_management_is_private_and_ordered(self):
        TaskUserView.objects.create(owner_user_id="member-1", key="todo_timeline", name="待办时间图")
        TaskUserView.objects.create(owner_user_id="member-1", key="others", name="他人交办")
        listing = self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="member-1",
        )))
        self.assertEqual([row["id"] for row in listing["items"]], [
            "personal", "department", "company",
        ])
        self.assertEqual(
            [row["name"] for row in listing["items"]],
            ["个人工作", "部门任务", "公司任务"],
        )
        self.assertEqual(listing["items"][0]["rootName"], "个人工作")
        self.assertFalse(listing["items"][0]["canDeleteView"])
        timeline = listing["items"][1]
        self.assertTrue(timeline["fixed"])
        self.assertFalse(timeline["canEditView"])
        self.assertFalse(timeline["canDeleteView"])
        created = task_views.user_views(self.request(
            "post", "/api/task-management/views", {"name": "专项任务"}, user_id="member-1",
        ))
        self.assertEqual(created.status_code, 201, self.payload(created))
        view_id = self.payload(created)["item"]["viewId"]
        self.assertEqual([row["id"] for row in self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="other-1",
        )))["items"]], ["personal", "department", "company"])
        denied = task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{view_id}",
            {"name": "他人改名"}, user_id="other-1",
        ), int(view_id))
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{view_id}",
            {"name": "新版专项"}, user_id="member-1",
        ), int(view_id)).status_code, 200)
        ordered = task_views.user_views(self.request(
            "patch", "/api/task-management/views",
            {"ids": [f"custom:{view_id}", "personal", "company", "department"]},
            user_id="member-1",
        ))
        self.assertEqual(ordered.status_code, 200, self.payload(ordered))
        self.assertEqual(self.payload(ordered)["items"][0]["name"], "新版专项")
        fixed_id = TaskUserView.objects.get(owner_user_id="member-1", key="company").pk
        self.assertEqual(task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{fixed_id}",
            {"hidden": True}, user_id="member-1",
        ), fixed_id).status_code, 200)
        self.assertEqual(task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{fixed_id}",
            {"name": "改公司"}, user_id="member-1",
        ), fixed_id).status_code, 403)
        timeline_id = TaskUserView.objects.get(owner_user_id="member-1", key="todo_timeline").pk
        self.assertEqual(task_views.user_view_item(self.request(
            "delete", f"/api/task-management/views/{timeline_id}", user_id="member-1",
        ), timeline_id).status_code, 403)

    def test_empty_custom_view_skips_full_task_scans_only_when_truly_empty(self):
        view = TaskUserView.objects.create(owner_user_id="member-1", name="空视图")
        self.make_task("其他位置的任务")
        path = f"/api/task-management/workspace?view=person&treeViewId={view.pk}"

        with patch.object(task_views, "_task_queryset", side_effect=AssertionError("full task scan")), \
             patch.object(task_views, "_task_node_queryset", side_effect=AssertionError("full node scan")):
            empty = task_views.workspace(self.request("get", path, user_id="member-1"))
        self.assertEqual(empty.status_code, 200, self.payload(empty))
        self.assertEqual(self.payload(empty)["tasks"], [])
        self.assertEqual(self.payload(empty)["nodes"], [])
        self.assertEqual(self.payload(empty)["categories"], [])

        category = TaskCategory.objects.create(
            name="暂存标签", tree_scope=TaskCategory.TREE_PERSON,
            tree_user_id="member-1", tree_view=view,
        )
        with patch.object(task_views, "_task_queryset", wraps=task_views._task_queryset) as scan:
            with_category = task_views.workspace(self.request("get", path, user_id="member-1"))
        self.assertEqual(with_category.status_code, 200, self.payload(with_category))
        self.assertTrue(scan.called)
        self.assertEqual(self.payload(with_category)["categoryItems"][0]["id"], str(category.pk))

        category.is_active = False
        category.save(update_fields=["is_active"])
        task = self.make_task("当前图中的任务", origin_scope=TaskItem.ORIGIN_PERSON,
                              origin_user_id="member-1", tree_scope=TaskItem.ORIGIN_PERSON,
                              tree_user_id="member-1")
        TaskTreeNode.objects.create(
            task=task, tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id="member-1", tree_view=view,
        )
        with patch.object(task_views, "_task_node_queryset", wraps=task_views._task_node_queryset) as scan:
            with_node = task_views.workspace(self.request("get", path, user_id="member-1"))
        self.assertEqual(with_node.status_code, 200, self.payload(with_node))
        self.assertTrue(scan.called)
        self.assertEqual(self.payload(with_node)["tasks"][0]["id"], str(task.pk))

    def test_private_personal_view_ignores_legacy_grants_without_per_node_queries(self):
        view = TaskUserView.objects.create(
            owner_user_id="other-1", key="personal", name="个人工作",
        )
        TaskUserViewPermission.objects.create(
            view=view, permission_level="view", scope_type="employee",
            target_id="member-1", target_name="部门成员",
        )
        request = self.request("get", "/api/task-management/workspace", user_id="member-1")
        task_permissions.prime_task_node_permission_context(request, [], complete=True)
        self.assertEqual(
            task_permissions.personal_view_permission_level(request, "other-1"),
            "",
        )
        self.assertEqual(task_permissions.personal_view_permission_level(request, "missing-user"), "")

        with self.assertNumQueries(0):
            for _ in range(12):
                self.assertEqual(
                    task_permissions.personal_view_permission_level(request, "other-1"),
                    "",
                )
                self.assertEqual(
                    task_permissions.personal_view_permission_level(request, "missing-user"),
                    "",
                )

        view.is_deleted = True
        view.save(update_fields=["is_deleted"])
        next_request = self.request("get", "/api/task-management/workspace", user_id="member-1")
        task_permissions.prime_task_node_permission_context(next_request, [], complete=True)
        self.assertEqual(
            task_permissions.personal_view_permission_level(next_request, "other-1"),
            "",
        )

    def test_view_permissions_share_source_contents_and_keep_viewer_read_only(self):
        view = TaskUserView.objects.create(owner_user_id="member-1", name="协作视图")
        hidden_task = self.make_task("不得因视图授权泄露", recipient_id="member-1")
        visible_task = self.make_task("已授权的任务", recipient_id="other-1")
        TaskAssignee.objects.create(task=visible_task, user_id="manager-1", user_name="部门负责人")
        hidden_node = TaskTreeNode.objects.create(
            task=hidden_task, tree_scope="person", tree_user_id="member-1", tree_view=view,
        )
        visible_node = TaskTreeNode.objects.create(
            task=visible_task, tree_scope="person", tree_user_id="member-1", tree_view=view,
        )
        acl = [
            {"scopeType": "employee", "targetId": "other-1", "permissionLevel": "view"},
            {"scopeType": "employee", "targetId": "manager-1", "permissionLevel": "manage"},
        ]
        saved = task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{view.pk}",
            {"name": "共享进度", "permissions": acl}, user_id="member-1",
        ), view.pk)
        self.assertEqual(saved.status_code, 200, self.payload(saved))
        self.assertEqual(TaskUserViewPermission.objects.filter(view=view).count(), 2)
        self.assertEqual(self.payload(saved)["item"]["name"], "共享进度")
        listing = self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="other-1",
        )))["items"]
        shared = next(item for item in listing if item["viewId"] == str(view.pk))
        self.assertEqual(shared["id"], f"custom:{view.pk}")
        self.assertFalse(shared["canEditView"])
        self.assertFalse(shared["permissions"])
        projected = task_views.workspace(self.request(
            "get", f"/api/task-management/workspace?view=person&userId=member-1&treeViewId={view.pk}",
            user_id="other-1",
        ))
        self.assertEqual(projected.status_code, 200, self.payload(projected))
        self.assertEqual({row["id"] for row in self.payload(projected)["nodes"]}, {str(visible_node.pk), str(hidden_node.pk)})
        viewer = self.request("get", "/api/task-management/workspace", user_id="other-1")
        manager = self.request("get", "/api/task-management/workspace", user_id="manager-1")
        visible_node.refresh_from_db()
        self.assertFalse(task_permissions.can_move_task_node(viewer, visible_node, self.workspace))
        self.assertTrue(task_permissions.can_move_task_node(manager, visible_node, self.workspace))
        hidden_task.refresh_from_db()
        self.assertTrue(task_permissions.can_view_task(viewer, hidden_task, self.workspace))
        self.assertFalse(task_permissions.can_edit_task(viewer, hidden_task, self.workspace))
        self.assertTrue(task_permissions.can_edit_task(manager, hidden_task, self.workspace))
        self.assertEqual(task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{view.pk}",
            {"name": "越权改名"}, user_id="manager-1",
        ), view.pk).status_code, 404)

        concealed = task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{view.pk}",
            {"hidden": True}, user_id="other-1",
        ), view.pk)
        self.assertEqual(concealed.status_code, 200, self.payload(concealed))
        self.assertTrue(TaskUserViewPreference.objects.get(view=view, user_id="other-1").is_hidden)
        view.refresh_from_db()
        self.assertFalse(view.is_hidden)

    def test_view_acl_rejects_stale_versions_and_inactive_staff(self):
        view = TaskUserView.objects.create(owner_user_id="member-1", name="授权核对")
        path = f"/api/task-management/views/{view.pk}"
        invalid = task_views.user_view_item(self.request(
            "patch", path, {"permissions": [
                {"scopeType": "employee", "targetId": "inactive-1", "permissionLevel": "view"},
            ]}, user_id="member-1",
        ), view.pk)
        self.assertEqual(invalid.status_code, 400, self.payload(invalid))
        stale = task_views.user_view_item(self.request(
            "patch", path, {"permissions": [], "orgRevision": "0"}, user_id="member-1",
        ), view.pk)
        self.assertEqual(stale.status_code, 409, self.payload(stale))
        self.assertFalse(TaskUserViewPermission.objects.filter(view=view).exists())

    def test_shared_custom_view_and_reader_order_keep_tree(self):
        personal = TaskUserView.objects.create(owner_user_id="member-1", name="共享工作")
        personal_id = str(personal.pk)
        TaskUserViewPermission.objects.create(
            view=personal, permission_level="view", scope_type="employee",
            target_id="other-1", target_name="其他成员",
        )
        category = TaskCategory.objects.create(
            name="沿用旧个人树", tree_scope="person", tree_user_id="member-1", tree_view=personal,
        )
        task = self.make_task("旧个人任务", recipient_id="other-1")
        TaskTreeNode.objects.create(
            task=task, category=category, tree_scope="person", tree_user_id="member-1", tree_view=personal,
        )
        reader_views = self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="other-1",
        )))["items"]
        shared_id = f"custom:{personal_id}"
        self.assertIn(shared_id, [row["id"] for row in reader_views])
        projected = task_views.workspace(self.request(
            "get", f"/api/task-management/workspace?view=person&userId=member-1&treeViewId={personal_id}",
            user_id="other-1",
        ))
        self.assertEqual(projected.status_code, 200, self.payload(projected))
        data = self.payload(projected)
        self.assertEqual(data["treeViewId"], personal_id)
        self.assertEqual([row["name"] for row in data["categoryItems"]], ["沿用旧个人树"])
        self.assertEqual([row["id"] for row in data["tasks"]], [str(task.pk)])
        self.assertFalse(data["projectionRoots"][0]["canCreateTask"])
        reordered = task_views.user_views(self.request(
            "patch", "/api/task-management/views",
            {"ids": [shared_id] + [row["id"] for row in reader_views if row["id"] != shared_id]},
            user_id="other-1",
        ))
        self.assertEqual(reordered.status_code, 200, self.payload(reordered))
        self.assertEqual(self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="other-1",
        )))["items"][0]["id"], shared_id)
        own_personal = task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=person", user_id="other-1",
        ))
        self.assertEqual(self.payload(own_personal)["projectionRoots"][0]["title"], "个人工作")

    def test_view_department_grant_follows_active_membership(self):
        view = TaskUserView.objects.create(owner_user_id="other-1", name="部门共享")
        TaskUserViewPermission.objects.create(
            view=view, permission_level="view", scope_type="department",
            target_id=str(self.department.pk), target_name=self.department.name,
        )
        for user_id in ("member-1", "manager-1"):
            response = task_views.user_views(self.request(
                "get", "/api/task-management/views", user_id=user_id,
            ))
            self.assertEqual(response.status_code, 200, self.payload(response))
            self.assertIn(f"custom:{view.pk}", [row["id"] for row in self.payload(response)["items"]])
        TaskDepartmentMember.objects.filter(department=self.department, user_id="member-1").delete()
        response = task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="member-1",
        ))
        self.assertNotIn(f"custom:{view.pk}", [row["id"] for row in self.payload(response)["items"]])

    def test_empty_custom_view_delete_ignores_renamed_virtual_root(self):
        view = TaskUserView.objects.create(owner_user_id="member-1", name="阶段计划")
        path = f"/api/task-management/views/{view.pk}"
        renamed = task_views.user_view_item(self.request(
            "patch", path, {"rootName": "重新命名的总目录"}, user_id="member-1",
        ), view.pk)
        self.assertEqual(renamed.status_code, 200, self.payload(renamed))
        self.assertEqual(self.payload(renamed)["item"]["contentCount"], 0)

        deleted = task_views.user_view_item(self.request(
            "delete", path, user_id="member-1",
        ), view.pk)
        self.assertEqual(deleted.status_code, 200, self.payload(deleted))
        self.assertEqual(self.payload(deleted)["contentCount"], 0)
        view.refresh_from_db()
        self.assertTrue(view.is_deleted)
        self.assertFalse(any(
            row["viewId"] == str(view.pk)
            for row in self.payload(task_views.user_views(self.request(
                "get", "/api/task-management/views", user_id="member-1",
            )))["items"]
        ))
        recreated = task_views.user_views(self.request(
            "post", "/api/task-management/views", {"name": "阶段计划"}, user_id="member-1",
        ))
        self.assertEqual(recreated.status_code, 201, self.payload(recreated))
        self.assertNotEqual(self.payload(recreated)["item"]["viewId"], str(view.pk))
        self.assertEqual(task_views.workspace(self.request(
            "get", f"/api/task-management/workspace?view=person&treeViewId={view.pk}",
            user_id="member-1",
        )).status_code, 404)

    def test_nonempty_custom_view_delete_requires_confirmation_and_keeps_shared_task(self):
        view = TaskUserView.objects.create(owner_user_id="member-1", name="待删除视图")
        path = f"/api/task-management/views/{view.pk}"
        category = TaskCategory.objects.create(
            name="归档标签", tree_scope="person", tree_user_id="member-1", tree_view=view,
        )
        task = self.make_task("共享任务", origin_scope="person", origin_user_id="member-1")
        original = TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="member-1")
        copied = TaskTreeNode.objects.create(
            task=task, category=category, tree_scope="person", tree_user_id="member-1", tree_view=view,
        )
        listing = self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="member-1",
        )))
        self.assertEqual(next(item for item in listing["items"] if item["viewId"] == str(view.pk))["contentCount"], 2)
        needs_confirmation = task_views.user_view_item(self.request(
            "delete", path, user_id="member-1",
        ), view.pk)
        self.assertEqual(needs_confirmation.status_code, 409, self.payload(needs_confirmation))
        self.assertEqual(self.payload(needs_confirmation)["code"], "VIEW_DELETE_CONFIRM_REQUIRED")
        self.assertEqual(self.payload(needs_confirmation)["contentCount"], 2)
        view.refresh_from_db()
        self.assertFalse(view.is_deleted)

        stale = task_views.user_view_item(self.request(
            "delete", path, {"confirmContent": True, "revision": "old"}, user_id="member-1",
        ), view.pk)
        self.assertEqual(self.payload(stale)["code"], "REVISION_CONFLICT")
        changed_org = task_views.user_view_item(self.request(
            "delete", path, {"confirmContent": True, "orgRevision": "old"}, user_id="member-1",
        ), view.pk)
        self.assertEqual(self.payload(changed_org)["code"], "ORG_REVISION_CONFLICT")
        view.refresh_from_db()
        self.assertFalse(view.is_deleted)
        self.assertTrue(category.is_active)
        self.assertFalse(copied.is_deleted)

        from .view_deletion import view_deletion_preview
        preview = self.payload(view_deletion_preview(self.request("get", path, user_id="member-1"), view.pk))
        deleted = task_views.user_view_item(self.request(
            "delete", path, {"confirmContent": True, "previewDigest": preview["previewDigest"]}, user_id="member-1",
        ), view.pk)
        self.assertEqual(deleted.status_code, 200, self.payload(deleted))
        self.assertEqual(self.payload(deleted)["contentCount"], 2)
        view.refresh_from_db()
        category.refresh_from_db()
        copied.refresh_from_db()
        task.refresh_from_db()
        original.refresh_from_db()
        self.assertTrue(view.is_deleted)
        self.assertFalse(category.is_active)
        self.assertTrue(copied.is_deleted)
        self.assertFalse(original.is_deleted)
        self.assertFalse(task.is_deleted)
        self.assertTrue(TaskHistoryLog.objects.filter(target_id=task.pk, action="view_deleted").exists())
        self.assertEqual(task_views.workspace(self.request(
            "get", f"/api/task-management/workspace?view=person&treeViewId={view.pk}",
            user_id="member-1",
        )).status_code, 404)
        denied_create = task_views.categories_collection(self.request(
            "post", "/api/task-management/categories",
            {"name": "新标签", "treeScope": "person", "treeUserId": "member-1", "treeViewId": str(view.pk)},
            user_id="member-1",
        ))
        self.assertNotEqual(denied_create.status_code, 201)

    def test_custom_view_delete_rejects_fixed_and_other_users_views(self):
        own = TaskUserView.objects.create(owner_user_id="member-1", name="只有本人可删")
        self.assertEqual(task_views.user_view_item(self.request(
            "delete", f"/api/task-management/views/{own.pk}",
            {"confirmContent": True}, user_id="other-1",
        ), own.pk).status_code, 404)
        fixed_id = TaskUserView.objects.create(
            owner_user_id="member-1", key="company", name="公司",
        ).pk
        self.assertEqual(task_views.user_view_item(self.request(
            "delete", f"/api/task-management/views/{fixed_id}",
            {"confirmContent": True}, user_id="member-1",
        ), fixed_id).status_code, 403)
        self.assertFalse(TaskUserView.objects.get(pk=own.pk).is_deleted)

    def test_initial_personal_view_has_fixed_name_and_cannot_be_shared(self):
        listing = self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="member-1",
        )))
        personal = next(view for view in listing["items"] if view["id"] == "personal")
        self.assertFalse(personal["fixed"])
        self.assertFalse(personal["canEditView"])
        self.assertFalse(personal["canRenameView"])
        self.assertFalse(personal["canDeleteView"])
        self.assertEqual(personal["contentCount"], 0)
        view_id = int(personal["viewId"])
        path = f"/api/task-management/views/{view_id}"
        renamed = task_views.user_view_item(self.request(
            "patch", path, {"name": "我的计划"},
            user_id="member-1",
        ), view_id)
        self.assertEqual(renamed.status_code, 403, self.payload(renamed))
        self.assertEqual(self.payload(renamed)["code"], "FIXED_VIEW")
        TaskUserView.objects.filter(pk=view_id).update(name="1", root_name="旧名称")
        refreshed = next(view for view in self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="member-1",
        )))["items"] if view["id"] == "personal")
        self.assertEqual(refreshed["name"], "个人工作")
        self.assertEqual(refreshed["rootName"], "个人工作")
        from importlib import import_module
        from types import SimpleNamespace
        from django.apps import apps
        from django.db import connection
        custom = TaskUserView.objects.create(owner_user_id="member-1", name="1", root_name="自建目录")
        import_module("task_management_api.migrations.0048_fixed_personal_work_name").restore_personal_work_name(
            apps, SimpleNamespace(connection=connection),
        )
        restored = TaskUserView.objects.get(pk=view_id)
        self.assertEqual((restored.name, restored.root_name), ("个人工作", "个人工作"))
        custom.refresh_from_db()
        self.assertEqual((custom.name, custom.root_name), ("1", "自建目录"))
        permissions = [{"scopeType": "employee", "targetId": "other-1", "permissionLevel": "view"}]
        saved = task_views.user_view_item(self.request(
            "patch", path, {"permissions": permissions}, user_id="member-1",
        ), view_id)
        self.assertEqual(saved.status_code, 403, self.payload(saved))
        self.assertEqual(self.payload(saved)["code"], "FIXED_VIEW")
        self.assertEqual(TaskUserViewPermission.objects.filter(view_id=view_id).count(), 0)
        denied = task_views.user_view_item(self.request(
            "delete", path, user_id="member-1",
        ), view_id)
        self.assertEqual(denied.status_code, 403, self.payload(denied))
        self.assertEqual(self.payload(denied)["code"], "FIXED_VIEW")
        self.assertFalse(TaskUserView.objects.get(pk=view_id).is_deleted)
        self.assertIn("personal", [
            view["id"] for view in self.payload(task_views.user_views(self.request(
                "get", "/api/task-management/views", user_id="member-1",
            )))["items"]
        ])
        self.assertEqual(task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=personal", user_id="member-1",
        )).status_code, 200)

    def test_nonempty_initial_personal_view_cannot_be_deleted(self):
        personal = next(row for row in self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="member-1",
        )))["items"] if row["id"] == "personal")
        view_id = int(personal["viewId"])
        path = f"/api/task-management/views/{view_id}"
        category = TaskCategory.objects.create(
            name="个人标签", tree_scope="person", tree_user_id="member-1",
        )
        task = self.make_task("共享项目", origin_scope="person", origin_user_id="member-1")
        own_node = TaskTreeNode.objects.create(
            task=task, category=category, tree_scope="person", tree_user_id="member-1",
        )
        other_node = TaskTreeNode.objects.create(
            task=task, tree_scope="person", tree_user_id="other-1",
        )
        custom_view = TaskUserView.objects.create(owner_user_id="member-1", name="继续使用的视图")
        custom_node = TaskTreeNode.objects.create(
            task=task, tree_scope="person", tree_user_id="member-1", tree_view=custom_view,
        )
        count = next(row["contentCount"] for row in self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="member-1",
        )))["items"] if row["id"] == "personal")
        self.assertEqual(count, 2)
        unconfirmed = task_views.user_view_item(self.request(
            "delete", path, user_id="member-1",
        ), view_id)
        self.assertEqual(unconfirmed.status_code, 403, self.payload(unconfirmed))
        self.assertEqual(self.payload(unconfirmed)["code"], "FIXED_VIEW")
        denied = task_views.user_view_item(self.request(
            "delete", path, {"confirmContent": True}, user_id="other-1",
        ), view_id)
        self.assertEqual(denied.status_code, 404)
        confirmed = task_views.user_view_item(self.request(
            "delete", path, {"confirmContent": True}, user_id="member-1",
        ), view_id)
        self.assertEqual(confirmed.status_code, 403, self.payload(confirmed))
        self.assertEqual(self.payload(confirmed)["code"], "FIXED_VIEW")
        category.refresh_from_db()
        own_node.refresh_from_db()
        other_node.refresh_from_db()
        custom_node.refresh_from_db()
        task.refresh_from_db()
        self.assertTrue(category.is_active)
        self.assertFalse(own_node.is_deleted)
        self.assertFalse(other_node.is_deleted)
        self.assertFalse(custom_node.is_deleted)
        self.assertFalse(task.is_deleted)
        self.assertEqual(task_views.workspace(self.request(
            "get", f"/api/task-management/workspace?view=person&treeViewId={custom_view.pk}",
            user_id="member-1",
        )).status_code, 200)

    def test_personal_root_title_is_fixed_and_custom_roots_remain_editable(self):
        listing = self.payload(task_views.user_views(self.request(
            "get", "/api/task-management/views", user_id="member-1",
        )))
        personal = next(row for row in listing["items"] if row["id"] == "personal")
        TaskUserView.objects.filter(pk=int(personal["viewId"])).update(root_name="旧个人目录")
        initial = self.payload(task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=personal", user_id="member-1",
        )))["projectionRoots"][0]
        self.assertEqual(initial["title"], "个人工作")
        self.assertEqual(initial["renameViewId"], "")
        self.assertFalse(initial["canRenameRoot"])

        changed = task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{personal['viewId']}",
            {"rootName": "私人总览"}, user_id="member-1",
        ), int(personal["viewId"]))
        self.assertEqual(changed.status_code, 403, self.payload(changed))
        self.assertEqual(self.payload(changed)["code"], "FIXED_ROOT")
        self.assertEqual(self.payload(task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=personal", user_id="member-1",
        )))["projectionRoots"][0]["title"], "个人工作")

        custom = task_views.user_views(self.request(
            "post", "/api/task-management/views", {"name": "项目视图"}, user_id="member-1",
        ))
        self.assertEqual(custom.status_code, 201, self.payload(custom))
        custom_id = int(self.payload(custom)["item"]["viewId"])
        own_custom = self.payload(task_views.workspace(self.request(
            "get", f"/api/task-management/workspace?view=person&treeViewId={custom_id}",
            user_id="member-1",
        )))["projectionRoots"][0]
        self.assertEqual(own_custom["title"], "总目录")
        self.assertEqual(own_custom["renameViewId"], str(custom_id))
        self.assertEqual(task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{custom_id}",
            {"rootName": "项目总览"}, user_id="member-1",
        ), custom_id).status_code, 200)
        self.assertEqual(self.payload(task_views.workspace(self.request(
            "get", f"/api/task-management/workspace?view=person&treeViewId={custom_id}",
            user_id="member-1",
        )))["projectionRoots"][0]["title"], "项目总览")
        self.assertEqual(self.payload(task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=personal", user_id="member-1",
        )))["projectionRoots"][0]["title"], "个人工作")

        denied = task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{custom_id}",
            {"rootName": "越权改名"}, user_id="other-1",
        ), custom_id)
        self.assertEqual(denied.status_code, 404)
        company_id = next(row["viewId"] for row in listing["items"] if row["id"] == "company")
        fixed = task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{company_id}",
            {"rootName": "改公司根"}, user_id="member-1",
        ), int(company_id))
        self.assertEqual(fixed.status_code, 403)
        empty = task_views.user_view_item(self.request(
            "patch", f"/api/task-management/views/{custom_id}",
            {"rootName": "  "}, user_id="member-1",
        ), custom_id)
        self.assertEqual(empty.status_code, 400)
        self.assertEqual(self.payload(task_views.workspace(self.request(
            "get", "/api/task-management/workspace?view=others", user_id="member-1",
        )))["projectionRoots"][0]["title"], "他人")

    def test_custom_view_tree_is_separate_and_rejects_cross_owner_writes(self):
        owner_id = "member-1"
        first = TaskUserView.objects.create(owner_user_id=owner_id, name="项目一")
        second = TaskUserView.objects.create(owner_user_id=owner_id, name="项目二")
        default = task_views.categories_collection(self.request(
            "post", "/api/task-management/categories",
            {"name": "同名标签", "treeScope": "person", "treeUserId": owner_id},
            user_id=owner_id,
        ))
        self.assertEqual(default.status_code, 201, self.payload(default))
        first_category = task_views.categories_collection(self.request(
            "post", "/api/task-management/categories",
            {"name": "同名标签", "treeScope": "person", "treeUserId": owner_id,
             "treeViewId": str(first.pk)}, user_id=owner_id,
        ))
        self.assertEqual(first_category.status_code, 201, self.payload(first_category))
        custom_category_id = self.payload(first_category)["item"]["id"]
        second_category = task_views.categories_collection(self.request(
            "post", "/api/task-management/categories",
            {"name": "同名标签", "treeScope": "person", "treeUserId": owner_id,
             "treeViewId": str(second.pk)}, user_id=owner_id,
        ))
        self.assertEqual(second_category.status_code, 201, self.payload(second_category))
        denied = task_views.categories_collection(self.request(
            "post", "/api/task-management/categories",
            {"name": "越权标签", "treeScope": "person", "treeUserId": owner_id,
             "treeViewId": str(first.pk)}, user_id="other-1",
        ))
        self.assertEqual(denied.status_code, 403)
        task = self.make_task("共同任务", origin_scope="person", origin_user_id=owner_id)
        TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id=owner_id)
        reference = task_views.task_nodes_collection(self.request(
            "post", "/api/task-management/task-nodes",
            {"taskId": str(task.pk), "categoryId": custom_category_id,
             "treeScope": "person", "treeUserId": owner_id, "treeViewId": str(first.pk)},
            user_id=owner_id,
        ))
        self.assertEqual(reference.status_code, 201, self.payload(reference))
        self.assertEqual(task.tree_nodes.filter(is_deleted=False).count(), 2)
        self.assertEqual(task.tree_nodes.filter(tree_view=first).count(), 1)
        for view_id, expected_category in ((None, self.payload(default)["item"]["id"]),
                                            (first.pk, custom_category_id),
                                            (second.pk, self.payload(second_category)["item"]["id"])):
            query = "/api/task-management/workspace?view=person&userId=member-1"
            if view_id is not None:
                query += f"&treeViewId={view_id}"
            response = task_views.workspace(self.request("get", query, user_id=owner_id))
            self.assertEqual(response.status_code, 200, self.payload(response))
            data = self.payload(response)
            self.assertEqual([row["id"] for row in data["categoryItems"]], [expected_category])
            self.assertEqual(len(data["nodes"]), 1 if view_id in (None, first.pk) else 0)
        denied_read = task_views.workspace(self.request(
            "get", f"/api/task-management/workspace?view=person&treeViewId={first.pk}",
            user_id="other-1",
        ))
        self.assertEqual(denied_read.status_code, 404)

        created = task_views.tasks_collection(self.request(
            "post", "/api/task-management/tasks",
            {"content": "独立位置", "originScope": "person", "treeScope": "person",
             "treeUserId": owner_id, "treeViewId": str(first.pk),
             "recipients": [{"type": "employee", "id": owner_id}]}, user_id=owner_id,
        ))
        self.assertEqual(created.status_code, 201, self.payload(created))
        own_node = TaskTreeNode.objects.get(task_id=int(self.payload(created)["item"]["id"]))
        self.assertEqual(own_node.tree_view_id, first.pk)
        moved = task_views.task_node_move(self.request(
            "post", f"/api/task-management/task-nodes/{own_node.pk}/move",
            {"categoryId": self.payload(second_category)["item"]["id"],
             "treeScope": "person", "treeUserId": owner_id,
             "treeViewId": str(second.pk), "nodeVersion": str(own_node.version)},
            user_id=owner_id,
        ), own_node.pk)
        self.assertEqual(moved.status_code, 200, self.payload(moved))
        own_node.refresh_from_db()
        self.assertEqual(own_node.tree_view_id, second.pk)
        self.assertEqual(task.tree_nodes.filter(tree_view=first, is_deleted=False).count(), 1)

    def test_custom_view_reference_does_not_grant_shared_task_editing(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="view")
        view = TaskUserView.objects.create(owner_user_id="member-1", name="跟进")
        source_category = self.make_category("仅查看的来源")
        task = self.make_task("共享只读内容", recipient_id="member-1")
        TaskTreeNode.objects.create(task=task, category=source_category)
        destination = TaskCategory.objects.create(
            name="自己的标签", tree_scope="person", tree_user_id="member-1", tree_view=view,
        )
        response = task_views.task_nodes_collection(self.request(
            "post", "/api/task-management/task-nodes",
            {"taskId": str(task.pk), "categoryId": str(destination.pk),
             "treeScope": "person", "treeUserId": "member-1", "treeViewId": str(view.pk)},
            user_id="member-1",
        ))
        self.assertEqual(response.status_code, 201, self.payload(response))
        copied = task.tree_nodes.get(tree_view=view)
        owner_request = self.request("get", "/api/task-management/workspace", user_id="member-1")
        self.assertTrue(task_permissions.can_view_task_node(owner_request, copied, self.workspace))
        self.assertTrue(task_permissions.can_move_task_node(owner_request, copied, self.workspace))
        self.assertFalse(task_permissions.can_edit_task(owner_request, task, self.workspace))
        TaskCompanyTreePermission.objects.filter(target_id="member-1").delete()
        owner_request = self.request("get", "/api/task-management/workspace", user_id="member-1")
        self.assertFalse(task_permissions.can_view_task_node(owner_request, copied, self.workspace))

    def test_category_subtree_copy_between_custom_views_creates_independent_categories(self):
        source_view = TaskUserView.objects.create(owner_user_id="member-1", name="来源视图")
        destination_view = TaskUserView.objects.create(owner_user_id="member-1", name="目标视图")
        source = TaskCategory.objects.create(
            name="来源标签", tree_scope="person", tree_user_id="member-1",
            tree_view=source_view,
        )
        child = TaskCategory.objects.create(
            name="下级标签", parent=source, tree_scope="person",
            tree_user_id="member-1", tree_view=source_view,
        )
        task = self.make_task(
            "标签下的共享任务", origin_scope="person", origin_user_id="member-1",
        )
        source_node = TaskTreeNode.objects.create(
            task=task, category=child, tree_scope="person",
            tree_user_id="member-1", tree_view=source_view,
        )
        original_task_count = TaskItem.objects.count()

        response = task_views.category_copy(self.request(
            "post", f"/api/task-management/categories/{source.pk}/copy",
            {
                "sourceTreeKey": f"person:member-1:view:{source_view.pk}",
                "copyMode": "subtree",
                "treeScope": "person",
                "treeUserId": "member-1",
                "treeViewId": str(destination_view.pk),
            },
            user_id="member-1",
        ), source.pk)

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["createdCategoryCount"], 2)
        self.assertEqual(data["createdNodeCount"], 1)
        copied = TaskCategory.objects.get(pk=int(data["item"]["id"]))
        copied_child = TaskCategory.objects.get(parent=copied)
        copied_node = TaskTreeNode.objects.get(pk=int(data["createdNodeIds"][0]))
        self.assertNotEqual(copied.pk, source.pk)
        self.assertNotEqual(copied_child.pk, child.pk)
        self.assertEqual((copied.tree_view_id, copied_child.tree_view_id),
                         (destination_view.pk, destination_view.pk))
        self.assertEqual(copied_node.category_id, copied_child.pk)
        self.assertEqual(copied_node.tree_view_id, destination_view.pk)
        self.assertEqual(copied_node.task_id, source_node.task_id)
        self.assertEqual(TaskItem.objects.count(), original_task_count)
        copied.name = "目标视图独立命名"
        copied.save(update_fields=["name"])
        source.refresh_from_db()
        self.assertEqual(source.name, "来源标签")

    def test_task_subtree_copy_between_custom_views_shares_task_items(self):
        source_view = TaskUserView.objects.create(owner_user_id="member-1", name="来源视图")
        destination_view = TaskUserView.objects.create(owner_user_id="member-1", name="目标视图")
        parent_task = self.make_task(
            "关联父任务", origin_scope="person", origin_user_id="member-1",
        )
        child_task = self.make_task(
            "关联子任务", origin_scope="person", origin_user_id="member-1",
        )
        source_node = TaskTreeNode.objects.create(
            task=parent_task, tree_scope="person", tree_user_id="member-1",
            tree_view=source_view,
        )
        source_child = TaskTreeNode.objects.create(
            task=child_task, parent_node=source_node, tree_scope="person",
            tree_user_id="member-1", tree_view=source_view,
        )
        original_task_count = TaskItem.objects.count()

        response = task_views.task_nodes_collection(self.request(
            "post", "/api/task-management/task-nodes",
            {
                "taskId": str(parent_task.pk),
                "sourceNodeId": str(source_node.pk),
                "sourceNodeVersion": str(source_node.version),
                "sourceTreeKey": f"person:member-1:view:{source_view.pk}",
                "includeDescendants": True,
                "treeScope": "person",
                "treeUserId": "member-1",
                "treeViewId": str(destination_view.pk),
            },
            user_id="member-1",
        ))

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["createdCount"], 2)
        copied = TaskTreeNode.objects.get(pk=int(data["node"]["id"]))
        copied_child = TaskTreeNode.objects.get(parent_node=copied)
        self.assertEqual((copied.task_id, copied_child.task_id),
                         (parent_task.pk, child_task.pk))
        self.assertEqual((copied.tree_view_id, copied_child.tree_view_id),
                         (destination_view.pk, destination_view.pk))
        self.assertEqual(TaskItem.objects.count(), original_task_count)
        self.assertTrue(TaskTreeNode.objects.filter(
            pk=source_child.pk, parent_node=source_node, tree_view=source_view,
        ).exists())


class AppPermissionOrgSnapshotRaceTests(TestCase):
    departments = [{"deptId": 1, "name": "总部", "parentDeptId": None}]
    employees = [
        {
            "userId": "admin-race",
            "name": "管理员",
            "status": "在职",
            "accountStatus": "启用",
        },
        {
            "userId": "employee-race",
            "name": "成员",
            "status": "在职",
            "accountStatus": "启用",
        },
    ]

    def request(self):
        request = RequestFactory().post(
            "/api/task-management/permissions",
            data=json.dumps({
                "revision": "1",
                "orgRevision": "11",
                "items": [{
                    "permission": "admin",
                    "scopeType": "employee",
                    "targetId": "employee-race",
                }],
            }),
            content_type="application/json",
        )
        request.auth_user_id = "admin-race"
        request.auth_user_name = "管理员"
        request.auth_actor_user_id = "admin-race"
        request.auth_actor_name = "管理员"
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True
        return request

    def test_permission_write_rechecks_auth_revision_after_configuration_lock(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            side_effect=[
                (self.departments, self.employees, 11),
                (self.departments, self.employees, 12),
            ],
        ):
            response = views.permissions_collection(self.request())
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)["code"], "ORG_REVISION_CONFLICT")
        self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 1)
        self.assertFalse(AppPermissionRule.objects.filter(target_id="employee-race").exists())
