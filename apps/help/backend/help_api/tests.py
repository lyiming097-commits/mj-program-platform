from __future__ import annotations

import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from . import permissions, views
from .models import AppPermissionRule, HelpAttachment, HelpCategory, HelpHistory, HelpItem, HelpProcessRecord
from .platform import SameOriginWriteMiddleware


EMPLOYEES = [
    {
        "userId": "requester-1", "name": "求助人甲", "rawName": "求助人甲",
        "avatarUrl": "", "status": "在职", "accountStatus": "启用",
        "departments": [{"deptId": 2, "name": "研发部"}],
    },
    {
        "userId": "helper-1", "name": "帮助人甲", "rawName": "帮助人甲",
        "avatarUrl": "https://example.test/helper-1.png", "status": "在职", "accountStatus": "启用",
        "departments": [{"deptId": 2, "name": "研发部"}],
    },
    {
        "userId": "helper-2", "name": "帮助人乙", "rawName": "帮助人乙",
        "avatarUrl": "", "status": "在职", "accountStatus": "启用",
        "departments": [{"deptId": 3, "name": "运营部"}],
    },
    {
        "userId": "collaborator-1", "name": "协助人甲", "rawName": "协助人甲",
        "avatarUrl": "", "status": "在职", "accountStatus": "启用",
        "departments": [{"deptId": 2, "name": "研发部"}],
    },
    {
        "userId": "other-user", "name": "其他员工", "rawName": "其他员工",
        "avatarUrl": "", "status": "在职", "accountStatus": "启用",
        "departments": [{"deptId": 4, "name": "财务部"}],
    },
]
DEPARTMENTS = [
    {"deptId": 1, "name": "公司", "parentId": None},
    {"deptId": 2, "name": "研发部", "parentId": 1},
    {"deptId": 3, "name": "运营部", "parentId": 1},
    {"deptId": 4, "name": "财务部", "parentId": 1},
]


class RequestMixin:
    factory: RequestFactory

    def request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        params: dict | None = None,
        user_id: str = "requester-1",
        user_name: str = "求助人甲",
        system_admin: bool = False,
    ):
        method = method.lower()
        if method == "get":
            request = self.factory.get(path, data=params or {})
        elif method == "patch":
            request = self.factory.patch(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        elif method == "delete":
            request = self.factory.delete(path)
        else:
            request = self.factory.post(
                path,
                data=json.dumps(payload or {}, ensure_ascii=False),
                content_type="application/json",
            )
        request.auth_user_id = user_id
        request.auth_user_name = user_name
        request.auth_actor_user_id = user_id
        request.auth_actor_name = user_name
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = system_admin
        return request

    def upload_request(
        self,
        path: str,
        upload: SimpleUploadedFile,
        *,
        user_id: str = "requester-1",
        user_name: str = "求助人甲",
    ):
        request = self.factory.post(path, data={"attachmentType": "video", "file": upload})
        request.auth_user_id = user_id
        request.auth_user_name = user_name
        request.auth_actor_user_id = user_id
        request.auth_actor_name = user_name
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        return request

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))


class PlatformContractTests(TestCase):
    def test_health_is_public_and_business_api_requires_login(self):
        for path in (
            "/api/health/", "/api/health/live", "/api/health/ready",
            "/api/help/health/", "/api/help/health/live", "/api/help/health/ready",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)

        response = self.client.get("/api/help/items")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_cross_origin_cookie_write_is_blocked(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/help/items",
            HTTP_HOST="platform.example.test",
            HTTP_ORIGIN="https://other.example.test",
            HTTP_SEC_FETCH_SITE="cross-site",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "CROSS_ORIGIN_WRITE_BLOCKED")

    @override_settings(ALLOWED_HOSTS=["oa.hzmaijie.com"], CSRF_TRUSTED_ORIGINS=["https://oa.hzmaijie.com:4433"])
    def test_trusted_origin_is_allowed_behind_gateway(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/help/items",
            HTTP_HOST="oa.hzmaijie.com:4433",
            HTTP_ORIGIN="https://oa.hzmaijie.com:4433",
        )
        self.assertEqual(middleware(request).status_code, 200)

    def test_removed_cross_app_and_stage_routes_return_404(self):
        identity = {
            "ok": True, "userId": "admin-1", "name": "系统管理员",
            "actorUserId": "admin-1", "canUseSystemAdmin": True,
            "claims": {"sub": "admin-1"},
        }
        with patch("platform_auth.middleware.introspect_auth_token", return_value=identity):
            for path in (
                "/api/help/apps/crm/items",
                "/api/help/apps/crm/source-summaries",
                "/api/help/items/1/stage",
            ):
                with self.subTest(path=path):
                    response = self.client.get(path, HTTP_AUTHORIZATION="Bearer route-test")
                    self.assertEqual(response.status_code, 404)


class PermissionTests(RequestMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_system_admin_has_implicit_admin_permission(self):
        response = views.session(self.request(
            "get", "/api/help/session/", user_id="admin-1", system_admin=True,
        ))
        data = self.payload(response)
        self.assertEqual(data["appPermission"], "admin")
        self.assertTrue(data["canUseApp"])
        self.assertTrue(data["canManageApp"])

    def test_regular_employee_requires_an_explicit_rule(self):
        denied = views.help_items(self.request("get", "/api/help/items"))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.payload(denied)["code"], "APP_ACCESS_REQUIRED")
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_USER,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="requester-1",
            target_name="求助人甲",
        )
        self.assertEqual(views.help_items(self.request("get", "/api/help/items")).status_code, 200)

    def test_department_scope_and_exclusion_are_enforced(self):
        AppPermissionRule.objects.bulk_create([
            AppPermissionRule(
                permission=AppPermissionRule.PERMISSION_USER,
                scope_type=AppPermissionRule.SCOPE_DEPARTMENT_WITH_SUB,
                target_id="1",
            ),
            AppPermissionRule(
                permission=AppPermissionRule.PERMISSION_USER,
                scope_type=AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
                target_id="other-user",
            ),
        ])
        scope = {
            "directDepartmentIds": {"2"},
            "ancestorDepartmentIds": {"1", "2"},
            "orgRevision": 3,
        }
        with patch.object(permissions, "get_auth_user_department_scope", return_value=scope):
            self.assertEqual(permissions.get_user_app_permission("requester-1"), "user")
            self.assertEqual(permissions.get_user_app_permission("other-user"), "")

    def test_permission_configuration_checks_both_revisions(self):
        get_response = views.permissions_collection(self.request(
            "get", "/api/help/permissions", user_id="admin-1", system_admin=True,
        ))
        self.assertEqual(self.payload(get_response)["revision"], "1")
        body = {
            "revision": "1", "orgRevision": "9",
            "items": [{
                "permission": "user", "scopeType": "employee",
                "targetId": "requester-1", "targetName": "客户端伪造名称",
            }],
        }
        with patch.object(views, "get_auth_organization_snapshot", return_value=(DEPARTMENTS, EMPLOYEES, 9)):
            saved = views.permissions_collection(self.request(
                "post", "/api/help/permissions", body, user_id="admin-1", system_admin=True,
            ))
        data = self.payload(saved)
        self.assertEqual(saved.status_code, 200, data)
        self.assertEqual(data["revision"], "2")
        self.assertEqual(data["items"][0]["targetName"], "求助人甲")
        with patch.object(views, "get_auth_organization_snapshot", return_value=(DEPARTMENTS, EMPLOYEES, 10)):
            conflict = views.permissions_collection(self.request(
                "post", "/api/help/permissions", body, user_id="admin-1", system_admin=True,
            ))
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(self.payload(conflict)["code"], "ORG_REVISION_CONFLICT")


class HelpApiTests(RequestMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        AppPermissionRule.objects.bulk_create([
            AppPermissionRule(
                permission=AppPermissionRule.PERMISSION_USER,
                scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
                target_id=employee["userId"],
                target_name=employee["name"],
            )
            for employee in EMPLOYEES
        ])

    @staticmethod
    def org_snapshot(revision: int = 7):
        return DEPARTMENTS, EMPLOYEES, revision

    def create_item(self, **overrides) -> HelpItem:
        values = {
            "title": "需要协助处理合同",
            "detail_html": "<p>请协助确认合同条款</p>",
            "detail_text": "请协助确认合同条款",
            "helper_user_id": "helper-1",
            "helper_name": "帮助人甲",
            "helper_avatar_url": "https://example.test/helper-1.png",
            "collaborator_users": [{
                "userId": "helper-1", "name": "帮助人甲",
                "avatarUrl": "https://example.test/helper-1.png",
            }],
            "requester_user_id": "requester-1",
            "requester_name": "求助人甲",
        }
        values.update(overrides)
        return HelpItem.objects.create(**values)

    def process(
        self,
        item: HelpItem,
        action: str,
        *,
        user_id: str,
        user_name: str,
        content: str = "<p>帮助说明</p>",
        expected_stage: str | None = None,
        expected_cancel_request_id: int | None = None,
        helper_user_id: str | None = None,
        expected_helper_user_id: str | None = None,
        org_revision: str | None = None,
        system_admin: bool = False,
    ):
        item.refresh_from_db()
        payload = {
            "action": action,
            "contentHtml": content,
            "expectedWorkflowStage": expected_stage or item.workflow_stage,
        }
        if expected_cancel_request_id is not None:
            payload["expectedCancelRequestId"] = expected_cancel_request_id
        if helper_user_id is not None:
            payload["helperUserId"] = helper_user_id
        if expected_helper_user_id is not None:
            payload["expectedHelperUserId"] = expected_helper_user_id
        if org_revision is not None:
            payload["orgRevision"] = org_revision
        return views.help_item_process_records(
            self.request(
                "post", f"/api/help/items/{item.pk}/process-records", payload,
                user_id=user_id, user_name=user_name, system_admin=system_admin,
            ),
            item.pk,
        )

    def assert_removed_fields_absent(self, value):
        removed = {
            "appId", "sourceId", "isProcessed", "processingResultHtml", "workflowStatus",
            "videoAttachment", "type", "typeLabel", "url",
        }
        if isinstance(value, dict):
            self.assertTrue(removed.isdisjoint(value.keys()), value)
            for child in value.values():
                self.assert_removed_fields_absent(child)
        elif isinstance(value, list):
            for child in value:
                self.assert_removed_fields_absent(child)

    def test_first_deployment_has_no_seed_categories(self):
        self.assertFalse(HelpCategory.objects.exists())

    def test_create_sanitizes_html_and_uses_canonical_people(self):
        category = HelpCategory.objects.create(name="合同协作", sort_order=1)
        request = self.request("post", "/api/help/items", {
            "title": "  请协助审核合同  ",
            "categoryId": category.pk,
            "helperUserId": "helper-1",
            "collaboratorUserIds": ["collaborator-1", "helper-1"],
            "expectedResolutionDate": "2026-09-20",
            "orgRevision": "7",
            "detailHtml": (
                '<p onclick="bad()">合同<script>alert(1)</script></p>'
                '<a href="javascript:bad()">错误链接</a>'
                '<a href="https://example.test">参考链接</a>'
                '<img src="data:image/png;base64,AAAA" onerror="bad()">'
            ),
        })
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.org_snapshot()):
            response = views.help_items(request)
        data = self.payload(response)
        self.assertEqual(response.status_code, 201, data)
        item = data["item"]
        self.assertEqual(item["title"], "请协助审核合同")
        self.assertEqual(item["requesterUserId"], "requester-1")
        self.assertEqual(item["helperName"], "帮助人甲")
        self.assertEqual(
            [row["userId"] for row in item["collaboratorUsers"]],
            ["helper-1", "collaborator-1"],
        )
        self.assertNotIn("script", item["detailHtml"].lower())
        self.assertNotIn("onclick", item["detailHtml"].lower())
        self.assertNotIn("javascript:", item["detailHtml"].lower())
        self.assertEqual(HelpProcessRecord.objects.get(item_id=item["id"]).action, "created")
        self.assertEqual(HelpHistory.objects.get(item_id=item["id"]).action, "create")
        self.assert_removed_fields_absent(data)

    def test_create_validates_org_revision_people_and_collaborator_limit(self):
        base = {
            "title": "需要帮助", "detailHtml": "<p>求助详情</p>",
            "helperUserId": "helper-1", "collaboratorUserIds": [], "orgRevision": "6",
        }
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.org_snapshot()):
            conflict = views.help_items(self.request("post", "/api/help/items", base))
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(self.payload(conflict)["code"], "ORG_REVISION_CONFLICT")
        invalid_helper = {**base, "helperUserId": "missing", "orgRevision": "7"}
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.org_snapshot()):
            response = views.help_items(self.request("post", "/api/help/items", invalid_helper))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "INVALID_HELPER")
        many_employees = [
            {
                "userId": f"employee-{index}", "name": f"员工{index}", "rawName": f"员工{index}",
                "status": "在职", "accountStatus": "启用", "departments": [],
            }
            for index in range(50)
        ]
        too_many = {
            **base, "orgRevision": "7",
            "collaboratorUserIds": [row["userId"] for row in many_employees],
        }
        with patch.object(
            views, "get_auth_organization_snapshot",
            return_value=(DEPARTMENTS, [*EMPLOYEES, *many_employees], 7),
        ):
            response = views.help_items(self.request("post", "/api/help/items", too_many))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "INVALID_COLLABORATORS")

    def test_requester_can_edit_but_other_employee_cannot(self):
        item = self.create_item()
        payload = {"title": "更新后的求助", "orgRevision": "7"}
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.org_snapshot()):
            denied = views.help_item(
                self.request("patch", f"/api/help/items/{item.pk}", payload, user_id="other-user"), item.pk,
            )
        self.assertEqual(denied.status_code, 403)
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.org_snapshot()):
            updated = views.help_item(
                self.request("patch", f"/api/help/items/{item.pk}", payload), item.pk,
            )
        self.assertEqual(updated.status_code, 200, self.payload(updated))
        item.refresh_from_db()
        self.assertEqual(item.title, "更新后的求助")

    def test_title_suggestions_are_local_and_limited(self):
        for title in ("合同审核一", "合同审核二", "合同审核三", "合同审核四"):
            self.create_item(title=title)
        response = views.help_title_suggestions(self.request(
            "get", "/api/help/items/title-suggestions", params={"keyword": "合同"},
        ))
        data = self.payload(response)
        self.assertEqual(len(data["items"]), 3)
        self.assertTrue(all(set(row) == {"id", "title"} for row in data["items"]))

    def test_category_management_requires_admin_and_protects_used_category(self):
        denied = views.help_categories(self.request(
            "post", "/api/help/categories", {"name": "资源协调"},
        ))
        self.assertEqual(denied.status_code, 403)
        created = views.help_categories(self.request(
            "post", "/api/help/categories", {"name": "资源协调"},
            user_id="admin-1", system_admin=True,
        ))
        category_id = self.payload(created)["item"]["id"]
        self.create_item(category_id=category_id)
        blocked = views.help_category(self.request(
            "delete", f"/api/help/categories/{category_id}", user_id="admin-1", system_admin=True,
        ), category_id)
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(self.payload(blocked)["code"], "CATEGORY_IN_USE")

    def test_list_filters_scopes_dates_states_and_paginates(self):
        category = HelpCategory.objects.create(name="系统支持")
        mine = self.create_item(
            title="我的系统求助", category=category, expected_resolution_date="2026-09-20",
        )
        responsible = self.create_item(
            title="负责的数据求助", requester_user_id="other-user", requester_name="其他员工",
            workflow_stage=HelpItem.WORKFLOW_STAGE_HELPING,
        )
        participating = self.create_item(
            title="参与的合同求助", helper_user_id="helper-2", helper_name="帮助人乙",
            requester_user_id="other-user", requester_name="其他员工",
            collaborator_users=[
                {"userId": "helper-2", "name": "帮助人乙", "avatarUrl": ""},
                {"userId": "helper-1", "name": "帮助人甲", "avatarUrl": ""},
            ],
        )

        def listed(params, user_id="requester-1"):
            response = views.help_items(self.request(
                "get", "/api/help/items", params=params, user_id=user_id,
            ))
            self.assertEqual(response.status_code, 200, self.payload(response))
            return self.payload(response)

        self.assertEqual({row["id"] for row in listed({"scope": "mine"})["items"]}, {mine.pk})
        self.assertEqual(
            {row["id"] for row in listed({"scope": "responsible"}, "helper-1")["items"]},
            {mine.pk, responsible.pk},
        )
        self.assertEqual(
            {row["id"] for row in listed({"scope": "participating"}, "helper-1")["items"]},
            {mine.pk, responsible.pk, participating.pk},
        )
        filtered = listed({
            "scope": "all", "keyword": "系统", "categoryId": category.pk,
            "expectedDateYear": "2026", "expectedDateMonth": "9", "expectedDateDay": "20",
            "workflowState": "requested", "page": 1, "pageSize": 1,
        })
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["id"], mine.pk)
        self.assertEqual(set(filtered["workflowCounts"]), {
            "requested", "helping", "resolution_pending", "cancel_pending", "resolved", "cancelled",
        })

    def test_complete_resolution_workflow_and_participant_permissions(self):
        item = self.create_item(collaborator_users=[
            {"userId": "helper-1", "name": "帮助人甲", "avatarUrl": ""},
            {"userId": "collaborator-1", "name": "协助人甲", "avatarUrl": ""},
        ])
        accepted = self.process(item, "accepted", user_id="helper-1", user_name="帮助人甲", content="")
        self.assertEqual(self.payload(accepted)["item"]["workflowState"], "helping")
        progress = self.process(
            item, "progress", user_id="collaborator-1", user_name="协助人甲",
            content='<p onclick="bad()">已协调<script>bad()</script></p>',
        )
        self.assertEqual(progress.status_code, 201, self.payload(progress))
        self.assertNotIn("script", self.payload(progress)["record"]["contentHtml"].lower())
        denied = self.process(item, "progress", user_id="other-user", user_name="其他员工")
        self.assertEqual(denied.status_code, 403)
        submitted = self.process(
            item, "resolution_submitted", user_id="helper-1", user_name="帮助人甲",
        )
        self.assertEqual(self.payload(submitted)["item"]["workflowState"], "resolution_pending")
        returned = self.process(item, "returned", user_id="requester-1", user_name="求助人甲")
        self.assertEqual(self.payload(returned)["item"]["workflowState"], "helping")
        self.process(item, "resolution_submitted", user_id="helper-1", user_name="帮助人甲")
        confirmed = self.process(
            item, "resolution_confirmed", user_id="requester-1", user_name="求助人甲",
        )
        data = self.payload(confirmed)["item"]
        self.assertEqual(data["workflowState"], "resolved")
        self.assertTrue(data["actualResolutionAt"])
        self.assertEqual(data["availableProcessActions"], [])
        self.assert_removed_fields_absent(data)

    def test_transfer_checks_actor_person_and_concurrency(self):
        item = self.create_item(workflow_stage=HelpItem.WORKFLOW_STAGE_HELPING)
        denied = self.process(
            item, "transferred", user_id="other-user", user_name="其他员工",
            helper_user_id="helper-2", expected_helper_user_id="helper-1", org_revision="7",
        )
        self.assertEqual(denied.status_code, 403)
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.org_snapshot()):
            transferred = self.process(
                item, "transferred", user_id="helper-1", user_name="帮助人甲",
                helper_user_id="helper-2", expected_helper_user_id="helper-1", org_revision="7",
            )
        data = self.payload(transferred)
        self.assertEqual(transferred.status_code, 201, data)
        self.assertEqual(data["item"]["helperUserId"], "helper-2")
        self.assertEqual(data["item"]["collaboratorUsers"][0]["userId"], "helper-2")
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.org_snapshot()):
            stale = self.process(
                item, "transferred", user_id="helper-2", user_name="帮助人乙",
                helper_user_id="helper-1", expected_helper_user_id="helper-1", org_revision="7",
            )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.payload(stale)["code"], "HELPER_CHANGED")

    def test_stale_workflow_state_is_rejected(self):
        item = self.create_item(workflow_stage=HelpItem.WORKFLOW_STAGE_HELPING)
        response = self.process(
            item, "resolution_submitted", user_id="helper-1", user_name="帮助人甲",
            expected_stage="requested",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.payload(response)["code"], "WORKFLOW_STATE_CHANGED")
        item.refresh_from_db()
        self.assertEqual(item.workflow_stage, HelpItem.WORKFLOW_STAGE_HELPING)

    def test_cancel_request_can_be_rejected_then_approved(self):
        item = self.create_item(workflow_stage=HelpItem.WORKFLOW_STAGE_HELPING)
        requested = self.process(
            item, "cancel_requested", user_id="helper-1", user_name="帮助人甲",
            content="<p>资源不足</p>",
        )
        requested_data = self.payload(requested)["item"]
        self.assertEqual(requested_data["workflowState"], "cancel_pending")
        request_id = requested_data["pendingCancelRequest"]["id"]
        rejected = self.process(
            item, "cancel_rejected", user_id="requester-1", user_name="求助人甲",
            expected_cancel_request_id=request_id,
        )
        self.assertEqual(self.payload(rejected)["item"]["workflowState"], "helping")
        requested_again = self.process(
            item, "cancel_requested", user_id="helper-1", user_name="帮助人甲",
            content="<p>仍需取消</p>",
        )
        second_id = self.payload(requested_again)["item"]["pendingCancelRequest"]["id"]
        approved = self.process(
            item, "cancel_approved", user_id="requester-1", user_name="求助人甲",
            expected_cancel_request_id=second_id,
        )
        data = self.payload(approved)["item"]
        self.assertEqual(data["workflowState"], "cancelled")
        self.assertEqual(data["cancellationReason"], "仍需取消")

    def test_requester_can_cancel_directly(self):
        item = self.create_item()
        response = self.process(
            item, "cancelled_by_requester", user_id="requester-1", user_name="求助人甲",
            content="<p>不再需要帮助</p>",
        )
        data = self.payload(response)["item"]
        self.assertEqual(data["workflowStage"], "cancelled")
        self.assertEqual(data["cancellationReason"], "不再需要帮助")

    def test_process_transaction_rolls_back_on_record_failure(self):
        item = self.create_item()
        with patch.object(HelpProcessRecord.objects, "create", side_effect=RuntimeError("write failed")):
            with self.assertRaises(RuntimeError):
                self.process(item, "accepted", user_id="helper-1", user_name="帮助人甲", content="")
        item.refresh_from_db()
        self.assertEqual(item.workflow_stage, HelpItem.WORKFLOW_STAGE_REQUESTED)
        self.assertFalse(HelpProcessRecord.objects.filter(item=item).exists())

    def test_soft_delete_restore_and_admin_purge(self):
        item = self.create_item()
        deleted = views.help_item(self.request("delete", f"/api/help/items/{item.pk}"), item.pk)
        self.assertEqual(deleted.status_code, 200)
        item.refresh_from_db()
        self.assertIsNotNone(item.deleted_at)
        restored = views.restore_help_item(
            self.request("post", f"/api/help/items/{item.pk}/restore", {}), item.pk,
        )
        self.assertFalse(self.payload(restored)["item"]["deleted"])
        item.refresh_from_db()
        self.assertIsNone(item.deleted_at)
        item.deleted_at = timezone.now()
        item.save(update_fields=["deleted_at"])
        purged = views.purge_help_item(self.request(
            "delete", f"/api/help/items/{item.pk}/purge", user_id="admin-1", system_admin=True,
        ), item.pk)
        self.assertEqual(purged.status_code, 200)
        self.assertFalse(HelpItem.objects.filter(pk=item.pk).exists())

    def test_task_summary_counts_help_and_confirmation_work(self):
        self.create_item(helper_user_id="requester-1", helper_name="求助人甲")
        self.create_item(
            helper_user_id="requester-1", helper_name="求助人甲",
            workflow_stage=HelpItem.WORKFLOW_STAGE_HELPING,
        )
        self.create_item(workflow_stage=HelpItem.WORKFLOW_STAGE_RESOLUTION_PENDING)
        response = views.help_task_summary(self.request("get", "/api/help/task-summary"))
        self.assertEqual(self.payload(response), {"awaitingConfirmationCount": 2, "inProgressCount": 1})

    def test_action_values_are_exact(self):
        self.assertEqual(
            [value for value, _label in HelpProcessRecord.ACTION_CHOICES],
            [
                "created", "accepted", "transferred", "progress",
                "resolution_submitted", "returned", "resolution_confirmed",
                "cancel_requested", "cancel_approved", "cancel_rejected",
                "cancelled_by_requester",
            ],
        )


    @classmethod
    def setUpClass(cls):
        cls.media_directory = tempfile.TemporaryDirectory()
        cls.media_override = override_settings(MEDIA_ROOT=cls.media_directory.name)
        cls.media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.media_override.disable()
        cls.media_directory.cleanup()

    def upload(self, item: HelpItem, name: str, content: bytes, content_type: str):
        upload = SimpleUploadedFile(name, content, content_type=content_type)
        return views.help_item_attachments(
            self.upload_request(f"/api/help/items/{item.pk}/attachments", upload), item.pk,
        )

    def test_video_format_size_and_single_file_validation(self):
        item = self.create_item()
        invalid = self.upload(item, "notes.txt", b"text", "text/plain")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.payload(invalid)["code"], "ATTACHMENT_TYPE_NOT_ALLOWED")
        too_large = self.upload(
            item, "large.mp4", b"0" * (views.MAX_VIDEO_ATTACHMENT_SIZE + 1), "video/mp4",
        )
        self.assertEqual(too_large.status_code, 400)
        self.assertEqual(self.payload(too_large)["code"], "ATTACHMENT_TOO_LARGE")
        for name, content_type in (
            ("clip.mp4", "video/mp4"),
            ("clip.mov", "video/quicktime"),
            ("clip.webm", "video/webm"),
        ):
            with self.subTest(name=name):
                response = self.upload(item, name, b"video", content_type)
                self.assertEqual(response.status_code, 201, self.payload(response))

    def test_replace_delete_and_purge_clean_physical_files(self):
        item = self.create_item()
        first = self.upload(item, "first.mp4", b"first", "video/mp4")
        first_attachment = HelpAttachment.objects.get(pk=self.payload(first)["item"]["id"])
        first_path = Path(first_attachment.file.path)
        self.assertTrue(first_path.exists())
        with self.captureOnCommitCallbacks(execute=True):
            second = self.upload(item, "second.webm", b"second", "video/webm")
        self.assertEqual(second.status_code, 201, self.payload(second))
        self.assertFalse(first_path.exists())
        second_attachment = HelpAttachment.objects.get(pk=self.payload(second)["item"]["id"])
        second_path = Path(second_attachment.file.path)
        with self.captureOnCommitCallbacks(execute=True):
            deleted = views.help_attachment_item(
                self.request("delete", f"/api/help/attachments/{second_attachment.pk}"), second_attachment.pk,
            )
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(second_path.exists())
        third = self.upload(item, "third.mov", b"third", "video/quicktime")
        third_path = Path(HelpAttachment.objects.get(pk=self.payload(third)["item"]["id"]).file.path)
        item.deleted_at = timezone.now()
        item.save(update_fields=["deleted_at"])
        with self.captureOnCommitCallbacks(execute=True):
            purged = views.purge_help_item(self.request(
                "delete", f"/api/help/items/{item.pk}/purge", user_id="admin-1", system_admin=True,
            ), item.pk)
        self.assertEqual(purged.status_code, 200)
        self.assertFalse(third_path.exists())

    def test_failed_replacement_rolls_back_row_and_removes_new_file(self):
        item = self.create_item()
        first = self.upload(item, "original.mp4", b"original", "video/mp4")
        first_attachment = HelpAttachment.objects.get(pk=self.payload(first)["item"]["id"])
        first_path = Path(first_attachment.file.path)
        with patch.object(HelpAttachment, "save", side_effect=RuntimeError("database failed")):
            failed = self.upload(item, "replacement.webm", b"replacement", "video/webm")
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(self.payload(failed)["code"], "ATTACHMENT_SAVE_FAILED")
        self.assertEqual(HelpAttachment.objects.get(item=item).pk, first_attachment.pk)
        self.assertTrue(first_path.exists())
        stored_files = [path for path in Path(self.media_directory.name).rglob("*") if path.is_file()]
        self.assertEqual(stored_files, [first_path])
