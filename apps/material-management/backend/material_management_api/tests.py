from __future__ import annotations

import json
from datetime import date
from threading import Event, Thread
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection, connections
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings

from . import org_client, permissions, views
from .models import (
    AppConfigurationRevision,
    AppExampleHistory,
    AppExampleRecord,
    AppPermissionRule,
)
from .org_client import AuthOrgClientError, AuthOrgRevisionChanged
from .platform import SameOriginWriteMiddleware


class AppPlatformTests(TestCase):
    def test_health_endpoints_are_public(self):
        for path in (
            "/api/health/",
            "/api/health/live",
            "/api/health/ready",
            "/api/material-management/health/",
            "/api/material-management/health/live",
            "/api/material-management/health/ready",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["ok"])

    def test_readiness_reports_database_failure(self):
        for path in ("/api/health/ready", "/api/material-management/health/ready"):
            with self.subTest(path=path):
                with patch(
                    "material_management_api.views.connection.cursor",
                    side_effect=RuntimeError("database unavailable"),
                ):
                    response = self.client.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "DATABASE_UNAVAILABLE")

    def test_app_health_public_paths_are_exact(self):
        response = self.client.get("/api/material-management/health/ready/extra")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_example_table_requires_login(self):
        response = self.client.get("/api/material-management/examples/table")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_cross_origin_write_is_blocked(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/material-management/session/",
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
            "/api/material-management/examples/table",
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
            "/api/material-management/examples/table",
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
            "/api/material-management/examples/table",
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

    def test_create_record_requires_every_editable_field(self):
        valid_payload = {
            "searchableChoice": "西南区域",
            "singleChoice": "启用",
            "searchText": "新增客户资料",
            "dateField": "2026-07-26",
            "multiChoices": ["重点"],
        }
        for field, label in (
            ("searchableChoice", "搜索单选框"),
            ("singleChoice", "单选框"),
            ("searchText", "搜索框"),
            ("dateField", "日期字段"),
            ("multiChoices", "多选框"),
        ):
            with self.subTest(field=field):
                payload = {key: value for key, value in valid_payload.items() if key != field}
                response = views.example_table(self.request(
                    "post",
                    "/api/material-management/examples/table",
                    payload,
                ))
                self.assertEqual(response.status_code, 400)
                self.assertIn(label, self.payload(response)["error"])

    def test_date_and_multi_choice_fields_reject_empty_values(self):
        valid_payload = {
            "searchableChoice": "西南区域",
            "singleChoice": "启用",
            "searchText": "新增客户资料",
            "dateField": "2026-07-26",
            "multiChoices": ["重点"],
        }
        for field, empty_value in (("dateField", ""), ("multiChoices", [])):
            with self.subTest(field=field):
                response = views.example_table(self.request(
                    "post",
                    "/api/material-management/examples/table",
                    {**valid_payload, field: empty_value},
                ))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_EXAMPLE_RECORD")

    def test_date_field_must_use_iso_date_format(self):
        response = views.example_table(self.request(
            "post",
            "/api/material-management/examples/table",
            {
                "searchableChoice": "西南区域",
                "singleChoice": "启用",
                "searchText": "新增客户资料",
                "dateField": "2026/07/26",
                "multiChoices": ["重点"],
            },
        ))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "INVALID_EXAMPLE_RECORD")

    def test_update_record_saves_history(self):
        record = AppExampleRecord.objects.get(search_text="重点客户跟进")
        response = views.example_table_item(self.request(
            "patch",
            f"/api/material-management/examples/table/{record.pk}",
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
            "/api/material-management/examples/table/history",
            data={"recordId": record.pk},
        ))
        data = self.payload(response)
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["items"][0]["changes"][0]["label"], "单选框")

    def test_update_rejects_empty_required_fields(self):
        record = AppExampleRecord.objects.get(search_text="重点客户跟进")
        for field, empty_value in (("dateField", ""), ("multiChoices", [])):
            with self.subTest(field=field):
                response = views.example_table_item(self.request(
                    "patch",
                    f"/api/material-management/examples/table/{record.pk}",
                    {field: empty_value},
                ), record.pk)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_EXAMPLE_RECORD")

    def test_delete_moves_record_to_recycle_bin_and_restore_returns_it(self):
        record = AppExampleRecord.objects.get(search_text="渠道资料整理")
        response = views.example_table_item(self.request(
            "delete",
            f"/api/material-management/examples/table/{record.pk}",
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
            f"/api/material-management/examples/table/{record.pk}/restore",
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
        response = views.session(self.request("get", "/api/material-management/session/"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canManageApp"])

        self.create_rule()
        response = views.session(self.request(
            "get",
            "/api/material-management/session/",
            user_id="user-1",
            system_admin=False,
        ))
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canManageApp"])

    def test_proxy_uses_effective_system_admin_and_assigned_permission(self):
        request = self.request(
            "get",
            "/api/material-management/session/",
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

        whitelist_target = views.session(self.request(
            "get",
            "/api/material-management/session/",
            user_id="whitelist-target",
            system_admin=True,
            proxy=True,
        ))
        self.assertEqual(self.payload(whitelist_target)["appPermission"], "admin")
        self.assertTrue(self.payload(whitelist_target)["canManageApp"])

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

    def test_regular_user_cannot_read_or_write_permission_configuration(self):
        requests = [
            (views.permissions_collection, self.request(
                "get",
                "/api/material-management/permissions",
                user_id="regular",
                system_admin=False,
            )),
            (views.permissions_collection, self.request(
                "post",
                "/api/material-management/permissions",
                {"items": [], "revision": "1", "orgRevision": "1"},
                user_id="regular",
                system_admin=False,
            )),
            (views.permission_directory, self.request(
                "get",
                "/api/material-management/permissions/directory",
                user_id="regular",
                system_admin=False,
            )),
        ]
        for view, request in requests:
            with self.subTest(path=request.path, method=request.method):
                response = view(request)
                self.assertEqual(response.status_code, 403)
                self.assertEqual(self.payload(response)["code"], "APP_ADMIN_REQUIRED")

    def test_system_admin_can_bootstrap_and_assigned_admin_can_read_rules(self):
        response = views.permissions_collection(self.request(
            "get",
            "/api/material-management/permissions",
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response), {"items": [], "revision": "1"})

        self.create_rule()
        response = views.permissions_collection(self.request(
            "get",
            "/api/material-management/permissions",
            user_id="user-1",
            system_admin=False,
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response)["items"][0]["permission"], "admin")

    def test_directory_uses_auth_snapshot_contract(self):
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.permission_directory(self.request(
                "get",
                "/api/material-management/permissions/directory",
            ))

        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertEqual(data["directorySource"], "auth")
        self.assertEqual(data["orgRevision"], 11)
        self.assertEqual(data["roles"], [])
        self.assertEqual(data["departments"][0]["deptId"], 1)
        self.assertEqual(data["departments"][0]["children"][0]["deptId"], 2)
        self.assertEqual([item["userId"] for item in data["employees"]], ["user-1", "user-2"])

    def test_employee_directory_uses_auth_snapshot_contract(self):
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.employee_directory(self.request(
                "get",
                "/api/material-management/directory/employees",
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
            "/api/material-management/permissions",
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
        self.assertEqual(data["items"][0]["targetName"], "管理员甲")
        rule = AppPermissionRule.objects.get()
        self.assertEqual(rule.created_by, "system-admin")
        self.assertEqual(rule.sort_order, 3)
        self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 2)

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
                    "/api/material-management/permissions",
                    payload,
                ))
            self.assertEqual(response.status_code, status)
            self.assertEqual(self.payload(response)["code"], code)
            self.assertEqual(list(AppPermissionRule.objects.values_list("id", flat=True)), [original.id])
            self.assertEqual(AppConfigurationRevision.objects.get(key="permissions").revision, 3)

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
                    "/api/material-management/permissions",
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
                "/api/material-management/permissions/directory",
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
                "/api/material-management/session/",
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
            request = factory.get("/api/material-management/permissions")
        else:
            request = factory.post(
                "/api/material-management/permissions",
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
