from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
import shutil
import tempfile
from threading import Barrier, Event, Thread
from unittest import skipUnless
from unittest.mock import patch

from django.db import IntegrityError, close_old_connections, connection, transaction
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import JsonResponse
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from . import org_client, permissions, views
from .models import (
    AppConfigurationRevision,
    AppPermissionRule,
    FeedbackCategory,
    FeedbackAttachment,
    FeedbackFollow,
    FeedbackHistory,
    FeedbackItem,
    FeedbackProcessRecord,
    FeedbackRecentSelection,
)
from .org_client import AuthOrgClientError, AuthOrgRevisionChanged
from .platform import SameOriginWriteMiddleware


class AppPlatformTests(TestCase):
    def test_health_endpoints_are_public(self):
        for path in (
            "/api/health/",
            "/api/health/live",
            "/api/health/ready",
            "/api/feedback/health/",
            "/api/feedback/health/live",
            "/api/feedback/health/ready",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["ok"])

    def test_readiness_reports_database_failure(self):
        for path in ("/api/health/ready", "/api/feedback/health/ready"):
            with self.subTest(path=path):
                with patch(
                    "feedback_api.views.connection.cursor",
                    side_effect=RuntimeError("database unavailable"),
                ):
                    response = self.client.get(path)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "DATABASE_UNAVAILABLE")

    def test_app_health_public_paths_are_exact(self):
        response = self.client.get("/api/feedback/health/ready/extra")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_feedback_items_require_login(self):
        response = self.client.get("/api/feedback/items")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "MISSING_AUTH_TOKEN")

    def test_cross_origin_write_is_blocked(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        request = RequestFactory().post(
            "/api/feedback/session/",
            HTTP_HOST="platform.example.test",
            HTTP_ORIGIN="https://other.example.test",
            HTTP_SEC_FETCH_SITE="cross-site",
        )
        response = middleware(request)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.loads(response.content)["code"], "CROSS_ORIGIN_WRITE_BLOCKED")

    @override_settings(
        ALLOWED_HOSTS=["oa.hzmaijie.com"],
        CSRF_TRUSTED_ORIGINS=["https://oa.hzmaijie.com:4433"],
    )
    def test_trusted_https_origin_is_allowed_behind_http_gateway(self):
        middleware = SameOriginWriteMiddleware(lambda _request: JsonResponse({"ok": True}))
        for headers in (
            {"HTTP_SEC_FETCH_SITE": "same-origin"},
            {},
        ):
            with self.subTest(headers=headers):
                request = RequestFactory().post(
                    "/api/feedback/items",
                    HTTP_HOST="oa.hzmaijie.com:4433",
                    HTTP_ORIGIN="https://oa.hzmaijie.com:4433",
                    **headers,
                )

                response = middleware(request)

                self.assertEqual(response.status_code, 200)


class FeedbackItemTests(TestCase):
    employees = [
        {
            "userId": "owner-1",
            "name": "负责人甲",
            "rawName": "负责人甲",
            "avatarUrl": "https://example.test/owner-1.png",
            "pinyinInitials": "fzrj",
            "status": "在职",
            "accountStatus": "启用",
            "departments": [{"deptId": 2, "name": "研发部", "pinyinInitials": "yfb"}],
        },
        {
            "userId": "owner-2",
            "name": "负责人乙",
            "rawName": "负责人乙",
            "avatarUrl": "",
            "pinyinInitials": "fzry",
            "status": "在职",
            "accountStatus": "启用",
            "departments": [{"deptId": 3, "name": "运营部", "pinyinInitials": "yyb"}],
        },
    ]

    def setUp(self):
        self.factory = RequestFactory()
        AppPermissionRule.objects.bulk_create([
            AppPermissionRule(
                permission=AppPermissionRule.PERMISSION_USER,
                scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
                target_id=user_id,
                target_name=user_id,
            )
            for user_id in ("creator-1", "creator-2", "owner-1", "owner-2", "other-user")
        ])

    def request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        user_id: str = "creator-1",
        user_name: str = "创建人甲",
        system_admin: bool = False,
        params: dict | None = None,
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

    @staticmethod
    def payload(response) -> dict:
        return json.loads(response.content.decode("utf-8"))

    def create_item(self, **overrides) -> FeedbackItem:
        values = {
            "title": "需要改进的流程",
            "detail_html": "<p>审批步骤太多</p>",
            "detail_text": "审批步骤太多",
            "assignee_user_id": "owner-1",
            "assignee_name": "负责人甲",
            "assignee_avatar_url": "https://example.test/owner-1.png",
            "creator_user_id": "creator-1",
            "creator_name": "创建人甲",
        }
        values.update(overrides)
        return FeedbackItem.objects.create(**values)

    def snapshot(self, revision: int = 7):
        return ([{"deptId": 2, "name": "研发部"}], self.employees, revision)

    def process(
        self,
        item: FeedbackItem,
        action: str,
        *,
        user_id: str,
        user_name: str,
        content: str = "<p>处理说明</p>",
        expected_stage: str | None = None,
        expected_abort_request_id: int | None = None,
        assignee_user_id: str | None = None,
        expected_assignee_user_id: str | None = None,
        org_revision: str | None = None,
        follow_after_transfer: bool | None = None,
        system_admin: bool = False,
    ):
        payload = {
            "action": action,
            "contentHtml": content,
            "expectedWorkflowStage": expected_stage or item.workflow_stage,
        }
        if expected_abort_request_id is not None:
            payload["expectedAbortRequestId"] = expected_abort_request_id
        if assignee_user_id is not None:
            payload["assigneeUserId"] = assignee_user_id
        if expected_assignee_user_id is not None:
            payload["expectedAssigneeUserId"] = expected_assignee_user_id
        if org_revision is not None:
            payload["orgRevision"] = org_revision
        if follow_after_transfer is not None:
            payload["followAfterTransfer"] = follow_after_transfer
        return views.feedback_item_process_records(
            self.request(
                "post",
                f"/api/feedback/items/{item.pk}/process-records",
                payload,
                user_id=user_id,
                user_name=user_name,
                system_admin=system_admin,
            ),
            item.pk,
        )

    def test_create_sanitizes_rich_text_and_uses_canonical_identity_snapshots(self):
        category = FeedbackCategory.objects.create(name="流程优化", sort_order=1)
        request = self.request("post", "/api/feedback/items", {
            "title": "  食堂排队建议  ",
            "detailHtml": (
                '<p onclick="steal()">前半段<script>alert(1)</script></p>'
                '<meta charset="utf-8"><p>后半段 '
                '<a href="javascript:alert(2)">坏链接</a> '
                '<a href="https://example.test/a?q=1" target="_blank">好链接</a> '
                '<img src="data:image/png;base64,AAAA" onerror="steal()"></p>'
            ),
            "assigneeUserId": "owner-1",
            "executorUserIds": ["owner-2"],
            "categoryId": category.pk,
            "expectedCompletionDate": "2026-09-15",
            "orgRevision": "7",
        })
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = views.feedback_items(request)

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)["item"]
        self.assertEqual(data["appId"], "")
        self.assertEqual(data["sourceId"], "")
        self.assertEqual(data["title"], "食堂排队建议")
        self.assertEqual(data["categoryId"], category.pk)
        self.assertEqual(data["categoryName"], "流程优化")
        self.assertEqual(data["assigneeName"], "负责人甲")
        self.assertEqual(data["executorUsers"], [
            {
                "userId": "owner-1",
                "name": "负责人甲",
                "avatarUrl": "https://example.test/owner-1.png",
            },
            {
                "userId": "owner-2",
                "name": "负责人乙",
                "avatarUrl": "",
            },
        ])
        self.assertEqual(data["expectedCompletionDate"], "2026-09-15")
        self.assertEqual(data["creatorUserId"], "creator-1")
        self.assertTrue(data["canEdit"])
        self.assertFalse(data["isProcessed"])
        self.assertEqual(data["workflowStage"], FeedbackItem.WORKFLOW_STAGE_REVIEW)
        self.assertEqual(data["workflowStateLabel"], "任务池")
        self.assertEqual(data["workflowStatusReason"], "")
        self.assertEqual(data["processingResultHtml"], "")
        self.assertEqual(data["actualCompletionAt"], "")
        self.assertFalse(data["canProcess"])
        self.assertIn("前半段", data["detailText"])
        self.assertIn("后半段", data["detailText"])
        self.assertNotIn("script", data["detailHtml"].lower())
        self.assertNotIn("onclick", data["detailHtml"].lower())
        self.assertNotIn("javascript:", data["detailHtml"].lower())
        self.assertIn('href="https://example.test/a?q=1"', data["detailHtml"])
        self.assertIn('rel="noopener noreferrer"', data["detailHtml"])
        self.assertIn('src="data:image/png;base64,AAAA"', data["detailHtml"])
        item = FeedbackItem.objects.get(pk=data["id"])
        self.assertEqual(item.executor_users, data["executorUsers"])
        self.assertEqual(
            item.history_entries.get(action=FeedbackHistory.ACTION_CREATE).after_values["executorNames"],
            "负责人甲、负责人乙",
        )
        self.assertNotIn("onerror", data["detailHtml"].lower())

        item = FeedbackItem.objects.get()
        self.assertEqual(item.detail_text, data["detailText"])
        self.assertEqual(item.assignee_avatar_url, "https://example.test/owner-1.png")
        self.assertEqual(item.expected_completion_date.isoformat(), "2026-09-15")
        self.assertFalse(item.is_processed)
        self.assertEqual(item.processing_result_html, "")
        self.assertEqual(item.category_id, category.pk)
        created_record = FeedbackProcessRecord.objects.get(item=item)
        self.assertEqual(created_record.action, FeedbackProcessRecord.ACTION_CREATED)
        self.assertEqual(created_record.actor_user_id, "creator-1")

    def test_create_accepts_direct_app_and_page_source_associations(self):
        category = FeedbackCategory.objects.create(name="来源分类", sort_order=1)
        cases = [
            ({}, "", ""),
            ({"appId": "crm"}, "crm", ""),
            (
                {"appId": " product-archive ", "sourceId": " product:128:price:sales "},
                "product-archive",
                "product:128:price:sales",
            ),
        ]
        for index, (source_payload, expected_app_id, expected_source_id) in enumerate(cases):
            with self.subTest(source_payload=source_payload):
                request = self.request("post", "/api/feedback/items", {
                    "title": f"来源关联 {index}",
                    "detailHtml": "<p>来源关联详情</p>",
                    "assigneeUserId": "owner-1",
                    "categoryId": category.pk,
                    "orgRevision": "7",
                    **source_payload,
                })
                with patch.object(
                    views,
                    "get_auth_organization_snapshot",
                    return_value=self.snapshot(),
                ):
                    response = views.feedback_items(request)

                self.assertEqual(response.status_code, 201, self.payload(response))
                data = self.payload(response)["item"]
                self.assertEqual(data["appId"], expected_app_id)
                self.assertEqual(data["sourceId"], expected_source_id)
                item = FeedbackItem.objects.get(pk=data["id"])
                self.assertEqual(item.app_id, expected_app_id)
                self.assertEqual(item.source_id, expected_source_id)

    def test_create_rejects_invalid_source_associations_before_org_lookup(self):
        category = FeedbackCategory.objects.create(name="来源分类", sort_order=1)
        cases = [
            (
                {"sourceId": "row:1:price"},
                "填写来源位置标识时必须同时填写应用标识",
            ),
            ({"appId": "CRM"}, "应用标识格式无效"),
            ({"appId": 12}, "应用标识格式无效"),
            (
                {"appId": "crm", "sourceId": "x" * 256},
                "来源位置标识不能超过 255 个字符",
            ),
        ]
        for source_payload, expected_error in cases:
            with self.subTest(source_payload=source_payload):
                request = self.request("post", "/api/feedback/items", {
                    "title": "无效来源",
                    "detailHtml": "<p>不应保存</p>",
                    "assigneeUserId": "owner-1",
                    "categoryId": category.pk,
                    "orgRevision": "7",
                    **source_payload,
                })
                with patch.object(
                    views,
                    "get_auth_organization_snapshot",
                    side_effect=AssertionError("来源校验失败时不应读取组织目录"),
                ):
                    response = views.feedback_items(request)

                self.assertEqual(response.status_code, 400, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "INVALID_FEEDBACK_ITEM")
                self.assertEqual(self.payload(response)["error"], expected_error)
        self.assertFalse(FeedbackItem.objects.exists())

    def test_patch_cannot_rebind_feedback_source(self):
        item = self.create_item(app_id="crm", source_id="opportunity:42:amount")
        for payload in (
            {"appId": "product-archive"},
            {"sourceId": "product:128:price:sales"},
        ):
            with self.subTest(payload=payload):
                response = views.feedback_item(
                    self.request("patch", f"/api/feedback/items/{item.pk}", payload),
                    item.pk,
                )
                self.assertEqual(response.status_code, 400, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "INVALID_FEEDBACK_ITEM")
                self.assertEqual(self.payload(response)["error"], "提议来源创建后不能修改")

        item.refresh_from_db()
        self.assertEqual(item.app_id, "crm")
        self.assertEqual(item.source_id, "opportunity:42:amount")

    def test_database_requires_app_for_source_and_allows_repeated_source(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_item(source_id="opportunity:42:amount")

        first = self.create_item(
            app_id="crm",
            source_id="opportunity:42:amount",
        )
        second = self.create_item(
            app_id="crm",
            source_id="opportunity:42:amount",
        )
        self.assertNotEqual(first.pk, second.pk)

    def test_create_preserves_large_inline_image_data(self):
        category = FeedbackCategory.objects.create(name="图片分类", sort_order=1)
        image_source = f'data:image/png;base64,{"A" * 120_000}'
        request = self.request("post", "/api/feedback/items", {
            "title": "保留原图",
            "detailHtml": f'<p>原图内容</p><img src="{image_source}">',
            "assigneeUserId": "owner-1",
            "categoryId": category.pk,
            "orgRevision": "7",
        })
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = views.feedback_items(request)

        self.assertEqual(response.status_code, 201, self.payload(response))
        self.assertIn(f'src="{image_source}"', self.payload(response)["item"]["detailHtml"])

    def test_accept_preserves_existing_time_and_rejects_stale_retries(self):
        original = datetime.fromisoformat("2026-10-01T02:03:04+00:00")
        item = self.create_item(accepted_at=original)
        response = self.process(item, FeedbackProcessRecord.ACTION_ACCEPTED,
                                user_id="owner-1", user_name="负责人甲", content="")
        self.assertEqual(response.status_code, 201, self.payload(response))
        self.assertEqual(self.payload(response)["item"]["acceptedAt"], original.isoformat())
        retry = self.process(item, FeedbackProcessRecord.ACTION_ACCEPTED,
                             user_id="owner-1", user_name="负责人甲", content="")
        self.assertEqual(retry.status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.accepted_at, original)
        self.assertEqual(item.process_records.filter(action=FeedbackProcessRecord.ACTION_ACCEPTED).count(), 1)

    def test_accepted_time_is_read_only_and_transfer_preserves_it(self):
        original = datetime.fromisoformat("2026-10-01T02:03:04+00:00")
        for accepted_at in (None, original):
            with self.subTest(accepted_at=accepted_at):
                item = self.create_item(accepted_at=accepted_at)
                with patch("feedback_api.views.get_auth_organization_snapshot", return_value=self.snapshot()):
                    response = views.feedback_item(self.request(
                        "patch", f"/api/feedback/items/{item.pk}",
                        {"title": "更新标题", "orgRevision": "7", "acceptedAt": "2030-01-01T00:00:00Z", "accepted_at": None},
                    ), item.pk)
                self.assertEqual(response.status_code, 200, self.payload(response))
                item.refresh_from_db()
                self.assertEqual(item.accepted_at, accepted_at)
                with patch("feedback_api.views.get_auth_organization_snapshot", return_value=self.snapshot()):
                    transferred = self.process(
                        item, FeedbackProcessRecord.ACTION_TRANSFERRED,
                        user_id="owner-1", user_name="负责人甲", assignee_user_id="owner-2",
                        expected_assignee_user_id="owner-1", org_revision="7", content="",
                    )
                self.assertEqual(transferred.status_code, 201, self.payload(transferred))
                item.refresh_from_db()
                self.assertEqual(item.accepted_at, accepted_at)
                listed = self.payload(views.feedback_items(self.request("get", "/api/feedback/items")))
                row = next(row for row in listed["items"] if row["id"] == item.pk)
                self.assertEqual(row["acceptedAt"], accepted_at.isoformat() if accepted_at else "")

    def test_accept_failure_rolls_back_timestamp_and_stage(self):
        item = self.create_item()
        with patch("feedback_api.views.enqueue_process_notification", side_effect=RuntimeError("queue failure")):
            with self.assertRaises(RuntimeError):
                self.process(item, FeedbackProcessRecord.ACTION_ACCEPTED,
                             user_id="owner-1", user_name="负责人甲", content="")
        item.refresh_from_db()
        self.assertIsNone(item.accepted_at)
        self.assertEqual(item.workflow_stage, "review")
        self.assertFalse(item.process_records.exists())

    def test_accepted_date_filter_uses_shanghai_calendar_and_excludes_empty_values(self):
        timestamps = ["2026-09-30T15:59:59+00:00", "2026-09-30T16:00:00+00:00",
                      "2026-10-01T15:59:59+00:00", "2026-10-01T16:00:00+00:00",
                      "2026-12-31T16:00:00+00:00", "2024-02-28T16:00:00+00:00"]
        items = [self.create_item(accepted_at=datetime.fromisoformat(value)) for value in timestamps]
        self.create_item()
        for parts, expected in [(('2026', '', ''), items[:4]), (('2026', '10', ''), items[1:4]),
                                (('2026', '10', '1'), items[1:3]), (('2027', '', ''), items[4:5]),
                                (('2024', '2', '29'), items[5:])]:
            params = dict(zip(("acceptedDateYear", "acceptedDateMonth", "acceptedDateDay"), parts))
            with self.subTest(params=params):
                response = views.feedback_items(self.request("get", "/api/feedback/items", params=params))
                self.assertEqual(response.status_code, 200, self.payload(response))
                data = self.payload(response)
                self.assertEqual({row["id"] for row in data["items"]}, {item.pk for item in expected})
                self.assertEqual(data["workflowCounts"]["review"], len(expected))
        params = {"acceptedDateYear": "2026", "acceptedDateMonth": "10", "acceptedDateDay": "1",
                  "page": 2, "pageSize": 1, "scope": "mine", "workflowState": "review"}
        data = self.payload(views.feedback_items(self.request("get", "/api/feedback/items", params=params)))
        self.assertEqual((data["total"], data["totalPages"], data["page"], len(data["items"])), (2, 2, 2, 1))
        for parts in [("", "10", ""), ("", "", "1"), ("2026", "", "1"), ("bad", "", ""),
                      ("0", "", ""), ("10000", "", ""), ("2026", "13", ""), ("2026", "2", "29")]:
            params = dict(zip(("acceptedDateYear", "acceptedDateMonth", "acceptedDateDay"), parts))
            with self.subTest(params=params):
                response = views.feedback_items(self.request("get", "/api/feedback/items", params=params))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["error"], "接受时间筛选格式无效")

    def test_process_workflow_accept_complete_return_and_archive(self):
        item = self.create_item()

        denied = self.process(
            item,
            FeedbackProcessRecord.ACTION_ACCEPTED,
            user_id="creator-1",
            user_name="创建人甲",
        )
        self.assertEqual(denied.status_code, 409)
        self.assertEqual(self.payload(denied)["code"], "PROCESS_ACTION_NOT_AVAILABLE")
        item.refresh_from_db()
        self.assertIsNone(item.accepted_at)

        accepted = self.process(
            item,
            FeedbackProcessRecord.ACTION_ACCEPTED,
            user_id="owner-1",
            user_name="负责人甲",
            content="",
        )
        self.assertEqual(accepted.status_code, 201, self.payload(accepted))
        self.assertEqual(self.payload(accepted)["item"]["workflowState"], "processing")
        self.assertEqual(self.payload(accepted)["record"]["contentHtml"], "")

        item.refresh_from_db()
        accepted_at = item.accepted_at
        self.assertIsNotNone(accepted_at)
        self.assertEqual(self.payload(accepted)["item"]["acceptedAt"], accepted_at.isoformat())
        empty_progress = self.process(
            item,
            FeedbackProcessRecord.ACTION_PROGRESS,
            user_id="owner-1",
            user_name="负责人甲",
            content="",
        )
        self.assertEqual(empty_progress.status_code, 400)
        self.assertEqual(self.payload(empty_progress)["code"], "INVALID_PROCESS_CONTENT")

        stale = self.process(
            item,
            FeedbackProcessRecord.ACTION_COMPLETED,
            user_id="owner-1",
            user_name="负责人甲",
            expected_stage="review",
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.payload(stale)["code"], "WORKFLOW_STATE_CHANGED")

        item.refresh_from_db()
        completed = self.process(
            item,
            FeedbackProcessRecord.ACTION_COMPLETED,
            user_id="owner-1",
            user_name="负责人甲",
            content="<p>修改已完成，请确认</p>",
        )
        self.assertEqual(self.payload(completed)["item"]["workflowState"], "completed")

        item.refresh_from_db()
        returned = self.process(
            item,
            FeedbackProcessRecord.ACTION_RETURNED,
            user_id="creator-1",
            user_name="创建人甲",
            content="<p>验收未通过，请继续处理</p>",
        )
        self.assertEqual(self.payload(returned)["item"]["workflowState"], "processing")

        item.refresh_from_db()
        self.process(
            item,
            FeedbackProcessRecord.ACTION_COMPLETED,
            user_id="owner-1",
            user_name="负责人甲",
        )
        item.refresh_from_db()
        archived = self.process(
            item,
            FeedbackProcessRecord.ACTION_ARCHIVED,
            user_id="creator-1",
            user_name="创建人甲",
            content="<p>确认完成并归档</p>",
        )
        archived_item = self.payload(archived)["item"]
        self.assertEqual(archived_item["acceptedAt"], accepted_at.isoformat())
        self.assertEqual(archived_item["workflowState"], "archived")
        self.assertEqual(archived_item["workflowStateLabel"], "已完成")
        self.assertTrue(archived_item["isProcessed"])
        self.assertEqual(archived_item["availableProcessActions"], [])
        archive_record = FeedbackProcessRecord.objects.get(
            item=item,
            action=FeedbackProcessRecord.ACTION_ARCHIVED,
        )
        self.assertEqual(
            archived_item["actualCompletionAt"],
            archive_record.created_at.isoformat(),
        )

        detail = views.feedback_item(
            self.request("get", f"/api/feedback/items/{item.pk}"),
            item.pk,
        )
        self.assertEqual(
            self.payload(detail)["item"]["actualCompletionAt"],
            archive_record.created_at.isoformat(),
        )

    def test_last_action_time_ignores_edits_follows_and_recycle_operations(self):
        item = self.create_item(workflow_stage="processing")
        created_at = timezone.now() - timedelta(days=10)
        action_at = created_at + timedelta(days=4)
        FeedbackItem.objects.filter(pk=item.pk).update(created_at=created_at)
        item.refresh_from_db()
        detail = views.feedback_item(self.request("get", f"/api/feedback/items/{item.pk}"), item.pk)
        self.assertEqual(self.payload(detail)["item"]["lastActionAt"], created_at.isoformat())

        with patch.object(views.timezone, "now", return_value=action_at):
            progressed = self.process(item, FeedbackProcessRecord.ACTION_PROGRESS,
                                      user_id="owner-1", user_name="负责人甲")
        self.assertEqual(progressed.status_code, 201)
        self.assertEqual(self.payload(progressed)["item"]["lastActionAt"], action_at.isoformat())

        category = FeedbackCategory.objects.create(name="产品问题")
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            edited = views.feedback_item(self.request("patch", f"/api/feedback/items/{item.pk}", {
                "title": "修改标题和分类不重置操作时间", "categoryId": category.pk, "orgRevision": "7",
            }), item.pk)
        self.assertEqual(edited.status_code, 200)
        self.assertEqual(self.payload(edited)["item"]["lastActionAt"], action_at.isoformat())
        self.assertNotEqual(self.payload(edited)["item"]["updatedAt"], action_at.isoformat())

        followed = views.feedback_item_follow(self.request("post", f"/api/feedback/items/{item.pk}/follow"), item.pk)
        self.assertEqual(followed.status_code, 201)
        removed = views.feedback_item(self.request("delete", f"/api/feedback/items/{item.pk}"), item.pk)
        self.assertEqual(removed.status_code, 200)
        restored = views.restore_feedback_item(self.request("post", f"/api/feedback/items/{item.pk}/restore"), item.pk)
        self.assertEqual(self.payload(restored)["item"]["lastActionAt"], action_at.isoformat())
        listed = views.feedback_items(self.request("get", "/api/feedback/items"))
        self.assertEqual(self.payload(listed)["items"][0]["lastActionAt"], action_at.isoformat())
        self.assertIn("serverTime", self.payload(listed))

        invalid = self.process(item, FeedbackProcessRecord.ACTION_PROGRESS,
                               user_id="owner-1", user_name="负责人甲", content="")
        self.assertEqual(invalid.status_code, 400)
        detail = views.feedback_item(self.request("get", f"/api/feedback/items/{item.pk}"), item.pk)
        self.assertEqual(self.payload(detail)["item"]["lastActionAt"], action_at.isoformat())

        # Another valid action resets the timestamp, even when the stage stays the same.
        progressed = self.process(item, FeedbackProcessRecord.ACTION_PROGRESS,
                                  user_id="owner-1", user_name="负责人甲")
        self.assertEqual(progressed.status_code, 201)
        self.assertEqual(self.payload(progressed)["item"]["lastActionAt"], self.payload(progressed)["record"]["createdAt"])
        self.assertNotEqual(self.payload(progressed)["item"]["lastActionAt"], action_at.isoformat())

    def test_list_last_action_time_uses_latest_timestamp_without_per_row_queries(self):
        expected = {}
        for index in range(20):
            item = self.create_item(title=f"任务 {index}")
            if index == 0:
                expected[item.pk] = item.created_at.isoformat()
                continue
            latest_at = timezone.now() - timedelta(days=2)
            with patch.object(views.timezone, "now", return_value=latest_at):
                FeedbackProcessRecord.objects.create(item=item, action="progress", from_stage="processing", to_stage="processing")
            # Importing an older record later must not replace the most recent action time.
            with patch.object(views.timezone, "now", return_value=latest_at - timedelta(days=1)):
                FeedbackProcessRecord.objects.create(item=item, action="accepted", from_stage="review", to_stage="processing")
            expected[item.pk] = latest_at.isoformat()
        with CaptureQueriesContext(connection) as single_queries:
            single = views.feedback_items(self.request("get", "/api/feedback/items", params={"pageSize": 1}))
        with CaptureQueriesContext(connection) as page_queries:
            page = views.feedback_items(self.request("get", "/api/feedback/items", params={"pageSize": 20}))
        self.assertEqual(single.status_code, 200)
        self.assertEqual(page.status_code, 200)
        self.assertEqual(len(page_queries), len(single_queries))
        self.assertEqual({item["id"]: item["lastActionAt"] for item in self.payload(page)["items"]}, expected)

    def test_action_time_sort_is_global_stable_and_uses_unrounded_days(self):
        now = timezone.now()
        category = FeedbackCategory.objects.create(name="操作时间排序")
        durations = [5.61, 5.64, 2.3, 2.3] + list(range(4, 25))
        entries = []
        for index, days in enumerate(durations):
            item = self.create_item(category=category if index % 2 == 0 else None,
                                    workflow_stage="processing")
            last_action_at = now - timedelta(days=days)
            created_at = last_action_at if index == 2 else now - timedelta(days=100 - index)
            FeedbackItem.objects.filter(pk=item.pk).update(created_at=created_at, updated_at=now)
            if index != 2:
                with patch.object(views.timezone, "now", return_value=last_action_at):
                    FeedbackProcessRecord.objects.create(item=item, action="progress",
                                                         from_stage="processing", to_stage="processing")
            entries.append((item.pk, days, created_at, item.category_id))
        deleted = self.create_item(deleted_at=now)

        def get_page(**params):
            response = views.feedback_items(self.request("get", "/api/feedback/items", params=params))
            self.assertEqual(response.status_code, 200)
            return self.payload(response)

        default = get_page(pageSize=100)
        self.assertEqual([item["id"] for item in default["items"]],
                         [entry[0] for entry in sorted(entries, key=lambda entry: (entry[2], entry[0]), reverse=True)])
        for direction in ("asc", "desc"):
            with self.subTest(direction=direction):
                expected = sorted(entries, key=lambda entry: (entry[1] if direction == "asc" else -entry[1], -entry[0]))
                first = get_page(actionSort=direction, pageSize=20)
                second = get_page(actionSort=direction, pageSize=20, page=2)
                self.assertEqual(first["total"], 25)
                self.assertEqual(first["totalPages"], 2)
                ids = [item["id"] for item in first["items"] + second["items"]]
                self.assertEqual(ids, [entry[0] for entry in expected])
                self.assertNotIn(deleted.pk, ids)
                filtered = get_page(actionSort=direction, categoryId=category.pk,
                                    workflowState="processing", pageSize=100)
                self.assertEqual([item["id"] for item in filtered["items"]],
                                 [entry[0] for entry in expected if entry[3] == category.pk])
                self.assertEqual(first["workflowCounts"], default["workflowCounts"])

    def test_action_time_sort_rejects_unknown_directions(self):
        for direction in ("sideways", "-updated_at", "asc,desc"):
            with self.subTest(direction=direction):
                response = views.feedback_items(self.request("get", "/api/feedback/items",
                                                            params={"actionSort": direction}))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_LIST_QUERY")

    def test_completion_date_sort_is_global_nulls_last_and_stable(self):
        category = FeedbackCategory.objects.create(name="完成日期排序")
        now = timezone.now()
        entries = []
        for index in range(25):
            # Deliberately mix dates and empty values across both pages.
            day = None if index % 7 == 0 else datetime(2026, 11, 1 + index % 4).date()
            item = self.create_item(category=category, workflow_stage="processing",
                                    expected_completion_date=day,
                                    estimated_completion_date=day)
            FeedbackItem.objects.filter(pk=item.pk).update(created_at=now)
            entries.append((item.pk, day))
        self.create_item(category=category, deleted_at=now)
        self.create_item(workflow_stage="processing")

        for field in ("expected", "estimated"):
            for direction in ("asc", "desc"):
                with self.subTest(field=field, direction=direction):
                    results = []
                    for page in (1, 2):
                        response = views.feedback_items(self.request("get", "/api/feedback/items", params={
                            "dateSort": f"{field}-{direction}", "page": page, "pageSize": 20,
                            "categoryId": category.pk, "workflowState": "processing",
                        }))
                        self.assertEqual(response.status_code, 200)
                        data = self.payload(response)
                        self.assertEqual(data["dateSort"], f"{field}-{direction}")
                        self.assertEqual(data["total"], 25)
                        self.assertEqual(data["totalPages"], 2)
                        results.extend(row["id"] for row in data["items"])
                    dated = sorted((entry for entry in entries if entry[1] is not None),
                                   key=lambda entry: (entry[1].toordinal() * (1 if direction == "asc" else -1), -entry[0]))
                    empty = sorted((entry for entry in entries if entry[1] is None), reverse=True)
                    self.assertEqual(results, [entry[0] for entry in dated + empty])

    def test_completion_date_sort_rejects_invalid_or_conflicting_sort(self):
        for params in ({"dateSort": "expected-sideways"}, {"dateSort": "created-asc"},
                       {"dateSort": "-expected_completion_date"},
                       {"dateSort": "estimated-asc", "actionSort": "desc"}):
            with self.subTest(params=params):
                response = views.feedback_items(self.request("get", "/api/feedback/items", params=params))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_LIST_QUERY")

    def test_follow_is_user_scoped_listed_and_idempotent(self):
        item = self.create_item(title="需要持续关注")
        self.create_item(title="没有关注")

        first = views.feedback_item_follow(
            self.request("post", f"/api/feedback/items/{item.pk}/follow"),
            item.pk,
        )
        duplicate = views.feedback_item_follow(
            self.request("post", f"/api/feedback/items/{item.pk}/follow"),
            item.pk,
        )
        self.assertEqual(first.status_code, 201, self.payload(first))
        self.assertTrue(self.payload(first)["changed"])
        self.assertFalse(self.payload(first)["follow"]["followUnread"])
        self.assertEqual(duplicate.status_code, 200, self.payload(duplicate))
        self.assertFalse(self.payload(duplicate)["changed"])
        self.assertEqual(
            FeedbackFollow.objects.filter(item=item, user_id="creator-1").count(),
            1,
        )

        other_user = views.feedback_item_follow(
            self.request(
                "post",
                f"/api/feedback/items/{item.pk}/follow",
                user_id="other-user",
                user_name="其他用户",
            ),
            item.pk,
        )
        self.assertEqual(other_user.status_code, 201, self.payload(other_user))
        self.assertEqual(FeedbackFollow.objects.filter(item=item).count(), 2)

        following = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"scope": "following"},
        ))
        following_data = self.payload(following)
        self.assertEqual(following_data["total"], 1)
        self.assertEqual(following_data["items"][0]["id"], item.pk)
        self.assertTrue(following_data["items"][0]["isFollowed"])
        self.assertTrue(following_data["items"][0]["followedAt"])
        self.assertEqual(following_data["items"][0]["followReadAt"], "")

        detail_for_follower = views.feedback_item(
            self.request("get", f"/api/feedback/items/{item.pk}"),
            item.pk,
        )
        detail_for_non_follower = views.feedback_item(
            self.request(
                "get",
                f"/api/feedback/items/{item.pk}",
                user_id="owner-2",
                user_name="负责人乙",
            ),
            item.pk,
        )
        self.assertTrue(self.payload(detail_for_follower)["item"]["isFollowed"])
        self.assertFalse(self.payload(detail_for_non_follower)["item"]["isFollowed"])

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                FeedbackFollow.objects.create(item=item, user_id="creator-1")

        removed = views.feedback_item_follow(
            self.request("delete", f"/api/feedback/items/{item.pk}/follow"),
            item.pk,
        )
        removed_again = views.feedback_item_follow(
            self.request("delete", f"/api/feedback/items/{item.pk}/follow"),
            item.pk,
        )
        self.assertTrue(self.payload(removed)["changed"])
        self.assertFalse(self.payload(removed_again)["changed"])
        self.assertFalse(self.payload(removed)["follow"]["isFollowed"])
        self.assertFalse(
            FeedbackFollow.objects.filter(item=item, user_id="creator-1").exists()
        )
        self.assertTrue(
            FeedbackFollow.objects.filter(item=item, user_id="other-user").exists()
        )

    def test_archive_creates_unread_and_only_explicit_read_clears_it(self):
        item = self.create_item(
            title="办结后提醒关注人",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_COMPLETED,
        )
        creator_follow = FeedbackFollow.objects.create(
            item=item,
            user_id="creator-1",
            read_at=timezone.now(),
        )
        other_follow = FeedbackFollow.objects.create(
            item=item,
            user_id="other-user",
            read_at=timezone.now(),
        )

        premature = views.feedback_item_follow_read(
            self.request("post", f"/api/feedback/items/{item.pk}/follow/read"),
            item.pk,
        )
        self.assertEqual(premature.status_code, 409, self.payload(premature))
        self.assertEqual(self.payload(premature)["code"], "FOLLOW_NOT_COMPLETED")

        archived = self.process(
            item,
            FeedbackProcessRecord.ACTION_ARCHIVED,
            user_id="creator-1",
            user_name="创建人甲",
            content="<p>确认完成并归档</p>",
        )
        self.assertEqual(archived.status_code, 201, self.payload(archived))
        creator_follow.refresh_from_db()
        other_follow.refresh_from_db()
        self.assertIsNone(creator_follow.read_at)
        self.assertIsNone(other_follow.read_at)
        self.assertTrue(self.payload(archived)["item"]["followUnread"])

        summary = views.feedback_task_summary(self.request(
            "get",
            "/api/feedback/task-summary",
        ))
        self.assertEqual(self.payload(summary)["followingUnreadCount"], 1)

        detail = views.feedback_item(
            self.request("get", f"/api/feedback/items/{item.pk}"),
            item.pk,
        )
        self.assertTrue(self.payload(detail)["item"]["followUnread"])
        creator_follow.refresh_from_db()
        self.assertIsNone(creator_follow.read_at)

        marked = views.feedback_item_follow_read(
            self.request("post", f"/api/feedback/items/{item.pk}/follow/read"),
            item.pk,
        )
        marked_again = views.feedback_item_follow_read(
            self.request("post", f"/api/feedback/items/{item.pk}/follow/read"),
            item.pk,
        )
        self.assertTrue(self.payload(marked)["changed"])
        self.assertFalse(self.payload(marked)["follow"]["followUnread"])
        self.assertTrue(self.payload(marked)["follow"]["followReadAt"])
        self.assertFalse(self.payload(marked_again)["changed"])

        creator_summary = views.feedback_task_summary(self.request(
            "get",
            "/api/feedback/task-summary",
        ))
        other_summary = views.feedback_task_summary(self.request(
            "get",
            "/api/feedback/task-summary",
            user_id="other-user",
            user_name="其他用户",
        ))
        self.assertEqual(self.payload(creator_summary)["followingUnreadCount"], 0)
        self.assertEqual(self.payload(other_summary)["followingUnreadCount"], 1)

    def test_follow_read_requires_follow_and_ignores_aborted_or_deleted_tasks(self):
        completed = self.create_item(
            title="已完成且未阅",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ARCHIVED,
        )
        aborted = self.create_item(
            title="终止放弃不提醒",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ABORTED,
            workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED,
        )
        legacy_aborted = self.create_item(
            title="旧状态终止不提醒",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ARCHIVED,
            workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED,
        )
        deleted = self.create_item(
            title="已删除不提醒",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ARCHIVED,
            deleted_at=timezone.now(),
        )
        for item in (completed, aborted, legacy_aborted, deleted):
            FeedbackFollow.objects.create(item=item, user_id="creator-1")

        summary = views.feedback_task_summary(self.request(
            "get",
            "/api/feedback/task-summary",
        ))
        self.assertEqual(self.payload(summary)["followingUnreadCount"], 1)

        not_followed = views.feedback_item_follow_read(
            self.request(
                "post",
                f"/api/feedback/items/{completed.pk}/follow/read",
                user_id="owner-2",
                user_name="负责人乙",
            ),
            completed.pk,
        )
        self.assertEqual(not_followed.status_code, 409, self.payload(not_followed))
        self.assertEqual(self.payload(not_followed)["code"], "ITEM_NOT_FOLLOWED")

        removed = views.feedback_item_follow(
            self.request("delete", f"/api/feedback/items/{completed.pk}/follow"),
            completed.pk,
        )
        self.assertTrue(self.payload(removed)["changed"])
        summary_after_remove = views.feedback_task_summary(self.request(
            "get",
            "/api/feedback/task-summary",
        ))
        self.assertEqual(
            self.payload(summary_after_remove)["followingUnreadCount"],
            0,
        )

    def test_assignee_can_transfer_and_sync_new_assignee_as_first_executor(self):
        item = self.create_item(executor_users=[
            {
                "userId": "owner-1",
                "name": "负责人甲",
                "avatarUrl": "https://example.test/owner-1.png",
            },
            {
                "userId": "participant-1",
                "name": "执行人丙",
                "avatarUrl": "",
            },
            {
                "userId": "owner-2",
                "name": "负责人乙",
                "avatarUrl": "",
            },
        ])

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            response = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                content="",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
            )

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["item"]["workflowStage"], FeedbackItem.WORKFLOW_STAGE_REVIEW)
        self.assertEqual(data["item"]["assigneeUserId"], "owner-2")
        self.assertEqual(data["item"]["assigneeName"], "负责人乙")
        self.assertEqual(
            [executor["userId"] for executor in data["item"]["executorUsers"]],
            ["owner-2", "participant-1"],
        )
        self.assertNotIn(
            FeedbackProcessRecord.ACTION_TRANSFERRED,
            data["item"]["availableProcessActions"],
        )

        record = FeedbackProcessRecord.objects.get(item=item)
        self.assertEqual(record.action, FeedbackProcessRecord.ACTION_TRANSFERRED)
        self.assertEqual(record.from_stage, FeedbackItem.WORKFLOW_STAGE_REVIEW)
        self.assertEqual(record.to_stage, FeedbackItem.WORKFLOW_STAGE_REVIEW)
        self.assertEqual(record.actor_user_id, "owner-1")
        self.assertEqual(record.content_text, "负责人由 负责人甲 转交给 负责人乙")
        self.assertEqual(record.content_html, "<p>负责人由 负责人甲 转交给 负责人乙</p>")

        history = FeedbackHistory.objects.get(item=item)
        self.assertEqual(history.action, FeedbackHistory.ACTION_UPDATE)
        self.assertEqual(history.before_values["assigneeName"], "负责人甲")
        self.assertEqual(history.after_values["assigneeName"], "负责人乙")
        self.assertEqual(history.after_values["executorNames"], "负责人乙、执行人丙")

        item.refresh_from_db()
        self.assertEqual(item.assignee_user_id, "owner-2")
        self.assertEqual(
            [executor["userId"] for executor in item.executor_users],
            ["owner-2", "participant-1"],
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            duplicate = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
            )
        self.assertEqual(duplicate.status_code, 409, self.payload(duplicate))
        self.assertEqual(self.payload(duplicate)["code"], "ASSIGNEE_CHANGED")
        self.assertEqual(self.payload(duplicate)["item"]["assigneeUserId"], "owner-2")
        self.assertEqual(FeedbackProcessRecord.objects.filter(item=item).count(), 1)
        self.assertEqual(FeedbackHistory.objects.filter(item=item).count(), 1)
        self.assertFalse(
            FeedbackFollow.objects.filter(item=item, user_id="owner-1").exists()
        )

        new_assignee_detail = views.feedback_item(
            self.request(
                "get",
                f"/api/feedback/items/{item.pk}",
                user_id="owner-2",
                user_name="负责人乙",
            ),
            item.pk,
        )
        self.assertIn(
            FeedbackProcessRecord.ACTION_TRANSFERRED,
            self.payload(new_assignee_detail)["item"]["availableProcessActions"],
        )

    def test_transfer_saves_sanitized_rich_note_with_assignment_summary(self):
        image = "data:image/png;base64,aGVsbG8="
        for follow in (False, True):
            with self.subTest(follow=follow):
                item = self.create_item()
                with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
                    response = self.process(
                        item, FeedbackProcessRecord.ACTION_TRANSFERRED,
                        user_id="owner-1", user_name="负责人甲",
                        assignee_user_id="owner-2", expected_assignee_user_id="owner-1",
                        org_revision="7", follow_after_transfer=follow,
                        content=f'<p onclick="bad()">请接手<strong>后续图纸确认</strong></p>'
                                f'<img src="{image}" onerror="bad()"><script>bad()</script>',
                    )
                self.assertEqual(response.status_code, 201, self.payload(response))
                item.refresh_from_db()
                self.assertEqual(item.assignee_user_id, "owner-2")
                self.assertEqual(item.workflow_stage, FeedbackItem.WORKFLOW_STAGE_REVIEW)
                record = FeedbackProcessRecord.objects.get(item=item)
                self.assertEqual(record.content_text, "负责人由 负责人甲 转交给 负责人乙\n请接手后续图纸确认\n[图片]")
                self.assertEqual(record.content_html, '<p>负责人由 负责人甲 转交给 负责人乙</p>'
                                 '<p>请接手<strong>后续图纸确认</strong></p>'
                                 f'<img src="{image}" alt="" loading="lazy">')
                self.assertEqual(self.payload(response)["record"]["contentHtml"], record.content_html)
                history_response = views.feedback_item_process_records(self.request(
                    "get", f"/api/feedback/items/{item.pk}/process-records",
                    user_id="owner-2", user_name="负责人乙",
                ), item.pk)
                self.assertEqual(self.payload(history_response)["items"][0]["contentHtml"], record.content_html)
                self.assertEqual(FeedbackFollow.objects.filter(item=item, user_id="owner-1").exists(), follow)

    def test_transfer_rejects_invalid_note_without_changing_assignment(self):
        for content in (None, {"text": "说明"}, "x" * (views.MAX_DETAIL_HTML_LENGTH + 1)):
            with self.subTest(content_type=type(content).__name__):
                item = self.create_item()
                with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
                    response = self.process(
                        item, FeedbackProcessRecord.ACTION_TRANSFERRED,
                        user_id="owner-1", user_name="负责人甲",
                        assignee_user_id="owner-2", expected_assignee_user_id="owner-1",
                        org_revision="7", follow_after_transfer=True, content=content,
                    )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_PROCESS_CONTENT")
                item.refresh_from_db()
                self.assertEqual(item.assignee_user_id, "owner-1")
                self.assertFalse(FeedbackProcessRecord.objects.filter(item=item).exists())
                self.assertFalse(FeedbackHistory.objects.filter(item=item).exists())
                self.assertFalse(FeedbackFollow.objects.filter(item=item).exists())

    def test_transfer_and_follow_follows_the_actor_in_the_same_transaction(self):
        item = self.create_item()

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            response = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
                follow_after_transfer=True,
            )

        self.assertEqual(response.status_code, 201, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["item"]["assigneeUserId"], "owner-2")
        self.assertTrue(data["item"]["isFollowed"])
        self.assertFalse(data["item"]["followUnread"])
        self.assertTrue(data["item"]["followedAt"])
        self.assertEqual(data["item"]["followReadAt"], "")
        self.assertTrue(
            FeedbackFollow.objects.filter(item=item, user_id="owner-1").exists()
        )
        self.assertFalse(
            FeedbackFollow.objects.filter(item=item, user_id="owner-2").exists()
        )
        self.assertEqual(FeedbackProcessRecord.objects.filter(item=item).count(), 1)
        self.assertEqual(FeedbackHistory.objects.filter(item=item).count(), 1)

    def test_transfer_rejects_non_boolean_follow_option_before_directory_lookup(self):
        item = self.create_item()

        with patch.object(
            views,
            "get_auth_organization_snapshot",
        ) as organization_snapshot:
            response = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
                follow_after_transfer="true",
            )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(
            self.payload(response)["code"],
            "INVALID_FOLLOW_AFTER_TRANSFER",
        )
        organization_snapshot.assert_not_called()
        item.refresh_from_db()
        self.assertEqual(item.assignee_user_id, "owner-1")
        self.assertFalse(FeedbackProcessRecord.objects.filter(item=item).exists())
        self.assertFalse(FeedbackHistory.objects.filter(item=item).exists())
        self.assertFalse(FeedbackFollow.objects.filter(item=item).exists())

    def test_transfer_and_follow_preserves_an_existing_follow(self):
        item = self.create_item()
        existing_follow = FeedbackFollow.objects.create(
            item=item,
            user_id="owner-1",
            read_at=timezone.now(),
        )
        followed_at = existing_follow.followed_at
        read_at = existing_follow.read_at

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            response = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
                follow_after_transfer=True,
            )

        self.assertEqual(response.status_code, 201, self.payload(response))
        self.assertEqual(
            FeedbackFollow.objects.filter(item=item, user_id="owner-1").count(),
            1,
        )
        existing_follow.refresh_from_db()
        self.assertEqual(existing_follow.followed_at, followed_at)
        self.assertEqual(existing_follow.read_at, read_at)
        self.assertTrue(self.payload(response)["item"]["isFollowed"])
        self.assertTrue(self.payload(response)["item"]["followReadAt"])

    def test_transfer_rolls_back_when_follow_creation_fails(self):
        item = self.create_item(executor_users=[{
            "userId": "owner-1",
            "name": "负责人甲",
            "avatarUrl": "https://example.test/owner-1.png",
        }])

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ), patch.object(
            FeedbackFollow.objects,
            "get_or_create",
            side_effect=RuntimeError("follow write failed"),
        ), self.assertRaisesRegex(RuntimeError, "follow write failed"):
            self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
                follow_after_transfer=True,
            )

        item.refresh_from_db()
        self.assertEqual(item.assignee_user_id, "owner-1")
        self.assertEqual(
            [executor["userId"] for executor in item.executor_users],
            ["owner-1"],
        )
        self.assertFalse(FeedbackProcessRecord.objects.filter(item=item).exists())
        self.assertFalse(FeedbackHistory.objects.filter(item=item).exists())
        self.assertFalse(FeedbackFollow.objects.filter(item=item).exists())

    def test_transfer_permissions_and_stage_availability(self):
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="app-admin",
            target_name="应用管理员",
        )
        item = self.create_item()

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            forbidden = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="creator-1",
                user_name="创建人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
            )
        self.assertEqual(forbidden.status_code, 403, self.payload(forbidden))
        self.assertEqual(self.payload(forbidden)["code"], "PROCESS_ACTION_FORBIDDEN")

        admin_detail = views.feedback_item(
            self.request(
                "get",
                f"/api/feedback/items/{item.pk}",
                user_id="app-admin",
                user_name="应用管理员",
            ),
            item.pk,
        )
        self.assertIn(
            FeedbackProcessRecord.ACTION_TRANSFERRED,
            self.payload(admin_detail)["item"]["availableProcessActions"],
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            transferred = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="app-admin",
                user_name="应用管理员",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
            )
        self.assertEqual(transferred.status_code, 201, self.payload(transferred))
        self.assertEqual(self.payload(transferred)["item"]["assigneeUserId"], "owner-2")

        completed = self.create_item(workflow_stage=FeedbackItem.WORKFLOW_STAGE_COMPLETED)
        completed_detail = views.feedback_item(
            self.request(
                "get",
                f"/api/feedback/items/{completed.pk}",
                user_id="owner-1",
                user_name="负责人甲",
            ),
            completed.pk,
        )
        self.assertNotIn(
            FeedbackProcessRecord.ACTION_TRANSFERRED,
            self.payload(completed_detail)["item"]["availableProcessActions"],
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            unavailable = self.process(
                completed,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
            )
        self.assertEqual(unavailable.status_code, 409, self.payload(unavailable))
        self.assertEqual(self.payload(unavailable)["code"], "PROCESS_ACTION_NOT_AVAILABLE")

        processing = self.create_item(workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING)
        processing_detail = views.feedback_item(
            self.request(
                "get",
                f"/api/feedback/items/{processing.pk}",
                user_id="owner-1",
                user_name="负责人甲",
            ),
            processing.pk,
        )
        self.assertIn(
            FeedbackProcessRecord.ACTION_TRANSFERRED,
            self.payload(processing_detail)["item"]["availableProcessActions"],
        )

        pending = self.create_item(workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING)
        pending_record = FeedbackProcessRecord.objects.create(
            item=pending,
            action=FeedbackProcessRecord.ACTION_ABORT_REQUESTED,
            from_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
            to_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
            content_html="<p>申请终止</p>",
            content_text="申请终止",
            actor_user_id="owner-1",
            actor_name="负责人甲",
        )
        pending.pending_abort_record = pending_record
        pending.pending_abort_from_stage = FeedbackItem.WORKFLOW_STAGE_PROCESSING
        pending.save(update_fields=[
            "pending_abort_record",
            "pending_abort_from_stage",
            "updated_at",
        ])
        pending_detail = views.feedback_item(
            self.request(
                "get",
                f"/api/feedback/items/{pending.pk}",
                user_id="owner-1",
                user_name="负责人甲",
            ),
            pending.pk,
        )
        self.assertNotIn(
            FeedbackProcessRecord.ACTION_TRANSFERRED,
            self.payload(pending_detail)["item"]["availableProcessActions"],
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            pending_transfer = self.process(
                pending,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
            )
        self.assertEqual(pending_transfer.status_code, 409, self.payload(pending_transfer))

        for stage, status in (
            (FeedbackItem.WORKFLOW_STAGE_ARCHIVED, FeedbackItem.WORKFLOW_STATUS_ACTIVE),
            (FeedbackItem.WORKFLOW_STAGE_ABORTED, FeedbackItem.WORKFLOW_STATUS_ABORTED),
        ):
            terminal = self.create_item(workflow_stage=stage, workflow_status=status)
            with self.subTest(stage=stage), patch.object(
                views,
                "get_auth_organization_snapshot",
                return_value=self.snapshot(),
            ):
                terminal_transfer = self.process(
                    terminal,
                    FeedbackProcessRecord.ACTION_TRANSFERRED,
                    user_id="owner-1",
                    user_name="负责人甲",
                    assignee_user_id="owner-2",
                    expected_assignee_user_id="owner-1",
                    org_revision="7",
                )
                self.assertEqual(
                    terminal_transfer.status_code,
                    409,
                    self.payload(terminal_transfer),
                )
                self.assertEqual(
                    self.payload(terminal_transfer)["code"],
                    "PROCESS_ACTION_NOT_AVAILABLE",
                )

        deleted = self.create_item(deleted_at=timezone.now())
        deleted_transfer = self.process(
            deleted,
            FeedbackProcessRecord.ACTION_TRANSFERRED,
            user_id="owner-1",
            user_name="负责人甲",
            assignee_user_id="owner-2",
            expected_assignee_user_id="owner-1",
            org_revision="7",
        )
        self.assertEqual(deleted_transfer.status_code, 409, self.payload(deleted_transfer))
        self.assertEqual(self.payload(deleted_transfer)["code"], "ITEM_DELETED")

    def test_transfer_rejects_stale_assignee_and_org_revision(self):
        item = self.create_item()
        for assignee_user_id, expected_assignee_user_id, expected_code in (
            ("", "owner-1", "INVALID_ASSIGNEE"),
            ("owner-2", None, "EXPECTED_ASSIGNEE_REQUIRED"),
        ):
            with self.subTest(expected_code=expected_code), patch.object(
                views,
                "get_auth_organization_snapshot",
                side_effect=AssertionError("基础参数无效时不应读取组织目录"),
            ):
                invalid = self.process(
                    item,
                    FeedbackProcessRecord.ACTION_TRANSFERRED,
                    user_id="owner-1",
                    user_name="负责人甲",
                    assignee_user_id=assignee_user_id,
                    expected_assignee_user_id=expected_assignee_user_id,
                    org_revision="7",
                )
                self.assertEqual(invalid.status_code, 400, self.payload(invalid))
                self.assertEqual(self.payload(invalid)["code"], expected_code)

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            unchanged = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-1",
                expected_assignee_user_id="owner-1",
                org_revision="7",
            )
            invalid_target = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="missing",
                expected_assignee_user_id="owner-1",
                org_revision="7",
            )
            stale_stage = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                expected_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
                org_revision="7",
            )
        self.assertEqual(unchanged.status_code, 400, self.payload(unchanged))
        self.assertEqual(self.payload(unchanged)["code"], "ASSIGNEE_UNCHANGED")
        self.assertEqual(invalid_target.status_code, 400, self.payload(invalid_target))
        self.assertEqual(self.payload(invalid_target)["code"], "INVALID_ASSIGNEE")
        self.assertEqual(stale_stage.status_code, 409, self.payload(stale_stage))
        self.assertEqual(self.payload(stale_stage)["code"], "WORKFLOW_STATE_CHANGED")

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            stale_assignee = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="someone-else",
                org_revision="7",
            )
        self.assertEqual(stale_assignee.status_code, 409, self.payload(stale_assignee))
        self.assertEqual(self.payload(stale_assignee)["code"], "ASSIGNEE_CHANGED")
        self.assertEqual(
            self.payload(stale_assignee)["item"]["assigneeUserId"],
            "owner-1",
        )

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            stale_org = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="6",
            )
        self.assertEqual(stale_org.status_code, 409, self.payload(stale_org))
        self.assertEqual(self.payload(stale_org)["code"], "ORG_REVISION_CONFLICT")

        item.refresh_from_db()
        self.assertEqual(item.assignee_user_id, "owner-1")
        self.assertFalse(FeedbackProcessRecord.objects.filter(item=item).exists())
        self.assertFalse(FeedbackHistory.objects.filter(item=item).exists())

    def test_transfer_updates_assigned_participating_and_summary_ownership(self):
        item = self.create_item(workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING)

        def listed_ids(user_id: str, scope: str) -> list[int]:
            response = views.feedback_items(self.request(
                "get",
                "/api/feedback/items",
                user_id=user_id,
                user_name=user_id,
                params={"scope": scope},
            ))
            self.assertEqual(response.status_code, 200, self.payload(response))
            return [row["id"] for row in self.payload(response)["items"]]

        def in_progress_count(user_id: str) -> int:
            response = views.feedback_task_summary(self.request(
                "get",
                "/api/feedback/task-summary",
                user_id=user_id,
                user_name=user_id,
            ))
            self.assertEqual(response.status_code, 200, self.payload(response))
            return self.payload(response)["inProgressCount"]

        self.assertEqual(listed_ids("owner-1", "assigned"), [item.pk])
        self.assertEqual(listed_ids("owner-2", "assigned"), [])
        self.assertEqual(listed_ids("owner-1", "participating"), [item.pk])
        self.assertEqual(listed_ids("owner-2", "participating"), [])
        self.assertEqual(in_progress_count("owner-1"), 1)
        self.assertEqual(in_progress_count("owner-2"), 0)

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ):
            response = self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
            )
        self.assertEqual(response.status_code, 201, self.payload(response))

        self.assertEqual(listed_ids("owner-1", "assigned"), [])
        self.assertEqual(listed_ids("owner-2", "assigned"), [item.pk])
        self.assertEqual(listed_ids("owner-1", "participating"), [])
        self.assertEqual(listed_ids("owner-2", "participating"), [item.pk])
        self.assertEqual(in_progress_count("owner-1"), 0)
        self.assertEqual(in_progress_count("owner-2"), 1)

    def test_transfer_rolls_back_item_and_process_record_when_history_fails(self):
        item = self.create_item(executor_users=[{
            "userId": "owner-1",
            "name": "负责人甲",
            "avatarUrl": "https://example.test/owner-1.png",
        }])
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=self.snapshot(),
        ), patch.object(
            views,
            "_create_feedback_history",
            side_effect=RuntimeError("history write failed"),
        ), self.assertRaisesRegex(RuntimeError, "history write failed"):
            self.process(
                item,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
                user_id="owner-1",
                user_name="负责人甲",
                assignee_user_id="owner-2",
                expected_assignee_user_id="owner-1",
                org_revision="7",
                follow_after_transfer=True,
            )

        item.refresh_from_db()
        self.assertEqual(item.assignee_user_id, "owner-1")
        self.assertEqual(
            [executor["userId"] for executor in item.executor_users],
            ["owner-1"],
        )
        self.assertFalse(FeedbackProcessRecord.objects.filter(item=item).exists())
        self.assertFalse(FeedbackHistory.objects.filter(item=item).exists())
        self.assertFalse(FeedbackFollow.objects.filter(item=item).exists())

    def test_only_creator_assignee_and_executor_can_add_progress(self):
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="app-admin",
            target_name="应用管理员",
        )
        item = self.create_item(executor_users=[{
            "userId": "owner-2",
            "name": "负责人乙",
            "avatarUrl": "",
        }])

        for user_id, user_name in (
            ("creator-1", "创建人甲"),
            ("owner-1", "负责人甲"),
            ("owner-2", "负责人乙"),
        ):
            with self.subTest(role="participant", user_id=user_id):
                detail = views.feedback_item(
                    self.request(
                        "get",
                        f"/api/feedback/items/{item.pk}",
                        user_id=user_id,
                        user_name=user_name,
                    ),
                    item.pk,
                )
                self.assertIn(
                    FeedbackProcessRecord.ACTION_PROGRESS,
                    self.payload(detail)["item"]["availableProcessActions"],
                )

                progress = self.process(
                    item,
                    FeedbackProcessRecord.ACTION_PROGRESS,
                    user_id=user_id,
                    user_name=user_name,
                    content=f"<p>{user_name}补充处理情况</p>",
                )
                self.assertEqual(progress.status_code, 201, self.payload(progress))
                self.assertEqual(self.payload(progress)["record"]["actorUserId"], user_id)

        for user_id, user_name, system_admin in (
            ("other-user", "普通旁观者", False),
            ("app-admin", "应用管理员", False),
            ("system-admin", "系统管理员", True),
        ):
            with self.subTest(role="outsider", user_id=user_id):
                detail = views.feedback_item(
                    self.request(
                        "get",
                        f"/api/feedback/items/{item.pk}",
                        user_id=user_id,
                        user_name=user_name,
                        system_admin=system_admin,
                    ),
                    item.pk,
                )
                self.assertNotIn(
                    FeedbackProcessRecord.ACTION_PROGRESS,
                    self.payload(detail)["item"]["availableProcessActions"],
                )

                forbidden = self.process(
                    item,
                    FeedbackProcessRecord.ACTION_PROGRESS,
                    user_id=user_id,
                    user_name=user_name,
                    content="<p>不应允许登记</p>",
                    system_admin=system_admin,
                )
                self.assertEqual(forbidden.status_code, 403)
                self.assertEqual(self.payload(forbidden)["code"], "PROCESS_ACTION_FORBIDDEN")

        executor_workflow_action = self.process(
            item,
            FeedbackProcessRecord.ACTION_ACCEPTED,
            user_id="owner-2",
            user_name="负责人乙",
            content="",
        )
        self.assertEqual(executor_workflow_action.status_code, 409)
        self.assertEqual(
            self.payload(executor_workflow_action)["code"],
            "PROCESS_ACTION_NOT_AVAILABLE",
        )

    def test_pending_abort_progress_is_limited_to_task_participants(self):
        item = self.create_item(
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
            executor_users=[{
                "userId": "owner-2",
                "name": "负责人乙",
                "avatarUrl": "",
            }],
        )
        requested = self.process(
            item,
            FeedbackProcessRecord.ACTION_ABORT_REQUESTED,
            user_id="owner-1",
            user_name="负责人甲",
            content="<p>申请终止</p>",
        )
        self.assertEqual(requested.status_code, 201, self.payload(requested))
        item.refresh_from_db()

        executor_detail = views.feedback_item(
            self.request(
                "get",
                f"/api/feedback/items/{item.pk}",
                user_id="owner-2",
                user_name="负责人乙",
            ),
            item.pk,
        )
        self.assertIn(
            FeedbackProcessRecord.ACTION_PROGRESS,
            self.payload(executor_detail)["item"]["availableProcessActions"],
        )
        executor_progress = self.process(
            item,
            FeedbackProcessRecord.ACTION_PROGRESS,
            user_id="owner-2",
            user_name="负责人乙",
            content="<p>补充终止申请期间的处理情况</p>",
        )
        self.assertEqual(executor_progress.status_code, 201, self.payload(executor_progress))

        outsider_detail = views.feedback_item(
            self.request(
                "get",
                f"/api/feedback/items/{item.pk}",
                user_id="other-user",
                user_name="普通旁观者",
            ),
            item.pk,
        )
        self.assertNotIn(
            FeedbackProcessRecord.ACTION_PROGRESS,
            self.payload(outsider_detail)["item"]["availableProcessActions"],
        )
        outsider_progress = self.process(
            item,
            FeedbackProcessRecord.ACTION_PROGRESS,
            user_id="other-user",
            user_name="普通旁观者",
            content="<p>不应允许登记</p>",
        )
        self.assertEqual(outsider_progress.status_code, 403)
        self.assertEqual(
            self.payload(outsider_progress)["code"],
            "PROCESS_ACTION_FORBIDDEN",
        )

    def test_assignee_abort_requires_creator_approval_and_can_be_rejected(self):
        item = self.create_item(workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING)
        requested = self.process(
            item,
            FeedbackProcessRecord.ACTION_ABORT_REQUESTED,
            user_id="owner-1",
            user_name="负责人甲",
            content="<p>外部条件不具备，申请终止</p>",
        )
        request_data = self.payload(requested)
        request_id = request_data["record"]["id"]
        self.assertEqual(request_data["item"]["workflowStage"], "processing")
        self.assertEqual(request_data["item"]["workflowState"], "pending_abort")
        self.assertEqual(request_data["item"]["workflowStateLabel"], "放弃待确认")
        self.assertTrue(request_data["item"]["hasPendingAbortRequest"])
        self.assertNotIn("abort_approved", request_data["item"]["availableProcessActions"])
        creator_detail = views.feedback_item(
            self.request("get", f"/api/feedback/items/{item.pk}"),
            item.pk,
        )
        self.assertIn(
            "abort_approved",
            self.payload(creator_detail)["item"]["availableProcessActions"],
        )

        blocked = self.process(
            item,
            FeedbackProcessRecord.ACTION_COMPLETED,
            user_id="owner-1",
            user_name="负责人甲",
        )
        self.assertEqual(blocked.status_code, 409)

        item.refresh_from_db()
        rejected = self.process(
            item,
            FeedbackProcessRecord.ACTION_ABORT_REJECTED,
            user_id="creator-1",
            user_name="创建人甲",
            content="<p>不同意终止，请继续推进</p>",
            expected_abort_request_id=request_id,
        )
        rejected_item = self.payload(rejected)["item"]
        self.assertEqual(rejected_item["workflowState"], "processing")
        self.assertFalse(rejected_item["hasPendingAbortRequest"])

        item.refresh_from_db()
        requested_again = self.process(
            item,
            FeedbackProcessRecord.ACTION_ABORT_REQUESTED,
            user_id="owner-1",
            user_name="负责人甲",
            content="<p>仍无法继续处理</p>",
        )
        second_request_id = self.payload(requested_again)["record"]["id"]
        item.refresh_from_db()
        approved = self.process(
            item,
            FeedbackProcessRecord.ACTION_ABORT_APPROVED,
            user_id="creator-1",
            user_name="创建人甲",
            content="<p>同意终止</p>",
            expected_abort_request_id=second_request_id,
        )
        approved_item = self.payload(approved)["item"]
        self.assertEqual(approved_item["workflowState"], "aborted")
        self.assertEqual(approved_item["workflowStatusReason"], "仍无法继续处理")
        self.assertFalse(approved_item["hasPendingAbortRequest"])

    def test_creator_can_abort_directly_and_process_records_are_newest_first(self):
        item = self.create_item()
        direct = self.process(
            item,
            FeedbackProcessRecord.ACTION_ABORTED_BY_CREATOR,
            user_id="creator-1",
            user_name="创建人甲",
            content='<p onclick="bad()">需求取消<script>bad()</script></p>',
        )
        self.assertEqual(direct.status_code, 201, self.payload(direct))
        direct_data = self.payload(direct)
        self.assertEqual(direct_data["item"]["workflowState"], "aborted")
        self.assertNotIn("script", direct_data["record"]["contentHtml"].lower())
        self.assertNotIn("onclick", direct_data["record"]["contentHtml"].lower())

        records = views.feedback_item_process_records(
            self.request("get", f"/api/feedback/items/{item.pk}/process-records"),
            item.pk,
        )
        rows = self.payload(records)["items"]
        self.assertEqual(rows[0]["action"], "aborted_by_creator")

    def test_legacy_stage_endpoint_is_closed(self):
        item = self.create_item()
        response = views.feedback_item_stage(
            self.request(
                "post",
                f"/api/feedback/items/{item.pk}/stage",
                {"state": FeedbackItem.WORKFLOW_STAGE_PROCESSING},
                user_id="owner-1",
                user_name="负责人甲",
            ),
            item.pk,
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.payload(response)["code"], "WORKFLOW_ACTION_REQUIRED")

    def test_category_management_and_category_filter_contract(self):
        denied = views.feedback_categories(self.request(
            "post",
            "/api/feedback/categories",
            {"name": "产品建议"},
        ))
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.payload(denied)["code"], "APP_ADMIN_REQUIRED")

        created = views.feedback_categories(self.request(
            "post",
            "/api/feedback/categories",
            {"name": " 产品建议 "},
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ))
        self.assertEqual(created.status_code, 201, self.payload(created))
        category_id = self.payload(created)["item"]["id"]

        duplicate = views.feedback_categories(self.request(
            "post",
            "/api/feedback/categories",
            {"name": "产品建议"},
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ))
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(self.payload(duplicate)["code"], "CATEGORY_NAME_CONFLICT")

        renamed = views.feedback_category(self.request(
            "patch",
            f"/api/feedback/categories/{category_id}",
            {"name": "体验建议"},
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ), category_id)
        self.assertEqual(renamed.status_code, 200, self.payload(renamed))
        self.assertEqual(self.payload(renamed)["item"]["name"], "体验建议")

        request = self.request("post", "/api/feedback/items", {
            "title": "分类筛选记录",
            "detailHtml": "<p>分类应保存并参与筛选</p>",
            "categoryId": category_id,
            "assigneeUserId": "owner-1",
            "orgRevision": "7",
        })
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = views.feedback_items(request)
        self.assertEqual(response.status_code, 201, self.payload(response))

        listed = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"categoryId": category_id},
        ))
        self.assertEqual(self.payload(listed)["total"], 1)
        self.assertEqual(self.payload(listed)["items"][0]["categoryName"], "体验建议")

        categories = views.feedback_categories(self.request("get", "/api/feedback/categories"))
        self.assertEqual(self.payload(categories)["items"][0]["usageCount"], 1)
        self.assertFalse(self.payload(categories)["canManage"])

        blocked = views.feedback_category(self.request(
            "delete",
            f"/api/feedback/categories/{category_id}",
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ), category_id)
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(self.payload(blocked)["code"], "CATEGORY_IN_USE")

    def test_multiple_category_filter_combines_with_scope_stage_counts_and_pagination(self):
        first = FeedbackCategory.objects.create(name="内部软件问题")
        second = FeedbackCategory.objects.create(name="产品问题")
        third = FeedbackCategory.objects.create(name="其他问题")
        first_item = self.create_item(category=first, workflow_stage="review")
        second_item = self.create_item(category=second, workflow_stage="processing")
        self.create_item(category=third, workflow_stage="review")
        self.create_item(category=first, creator_user_id="creator-2", workflow_stage="review")
        self.create_item(category=None, workflow_stage="review")
        deleted = self.create_item(category=second, deleted_at=timezone.now())

        for selection in (
            f"{first.pk},{second.pk}",
            [str(first.pk), f"{second.pk},{first.pk}"],
        ):
            with self.subTest(selection=selection):
                params = {"categoryId": selection, "scope": "mine", "pageSize": 1}
                response = views.feedback_items(self.request("get", "/api/feedback/items", params=params))
                self.assertEqual(response.status_code, 200)
                data = self.payload(response)
                self.assertEqual(data["total"], 2)
                self.assertEqual(data["totalPages"], 2)
                self.assertEqual(data["workflowCounts"]["review"], 1)
                self.assertEqual(data["workflowCounts"]["processing"], 1)
                next_page = views.feedback_items(self.request(
                    "get", "/api/feedback/items", params={**params, "page": 2},
                ))
                self.assertEqual(
                    {data["items"][0]["id"], self.payload(next_page)["items"][0]["id"]},
                    {first_item.pk, second_item.pk},
                )
                filtered = views.feedback_items(self.request(
                    "get", "/api/feedback/items", params={**params, "workflowState": "processing"},
                ))
                self.assertEqual(self.payload(filtered)["total"], 1)
                self.assertEqual(self.payload(filtered)["items"][0]["id"], second_item.pk)
                self.assertEqual(self.payload(filtered)["workflowCounts"], data["workflowCounts"])
                recycled = views.feedback_items(self.request(
                    "get", "/api/feedback/items", params={**params, "onlyDeleted": "1"},
                ))
                self.assertEqual(self.payload(recycled)["total"], 1)
                self.assertEqual(self.payload(recycled)["items"][0]["id"], deleted.pk)

        unfiltered = views.feedback_items(self.request("get", "/api/feedback/items", params={"categoryId": ""}))
        self.assertEqual(self.payload(unfiltered)["total"], 5)
        unknown = views.feedback_items(self.request("get", "/api/feedback/items", params={"categoryId": "9223372036854775807"}))
        self.assertEqual(self.payload(unknown)["total"], 0)

    def test_multiple_category_filter_rejects_invalid_ids_and_too_many_categories(self):
        for selection in ("1,nope", "1,0", "1,-2", "1,2.5", "9223372036854775808", ",".join(map(str, range(1, 102)))):
            with self.subTest(selection=selection):
                response = views.feedback_items(self.request(
                    "get", "/api/feedback/items", params={"categoryId": selection},
                ))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_LIST_QUERY")

    def test_category_reorder_contract(self):
        first = FeedbackCategory.objects.create(name="产品问题", sort_order=10)
        second = FeedbackCategory.objects.create(name="内部软件问题", sort_order=20)
        third = FeedbackCategory.objects.create(name="其他问题", sort_order=30)

        denied = views.feedback_category_move(self.request(
            "post",
            f"/api/feedback/categories/{second.pk}/move",
            {"direction": "up"},
        ), second.pk)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.payload(denied)["code"], "APP_ADMIN_REQUIRED")

        invalid = views.feedback_category_move(self.request(
            "post",
            f"/api/feedback/categories/{second.pk}/move",
            {"direction": "left"},
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ), second.pk)
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.payload(invalid)["code"], "INVALID_CATEGORY_MOVE_DIRECTION")

        moved = views.feedback_category_move(self.request(
            "post",
            f"/api/feedback/categories/{second.pk}/move",
            {"direction": "up"},
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ), second.pk)
        self.assertEqual(moved.status_code, 200, self.payload(moved))
        moved_payload = self.payload(moved)
        self.assertTrue(moved_payload["changed"])
        self.assertEqual(
            [item["id"] for item in moved_payload["items"]],
            [second.pk, first.pk, third.pk],
        )
        self.assertEqual(
            [item["sortOrder"] for item in moved_payload["items"]],
            [1, 2, 3],
        )

        boundary = views.feedback_category_move(self.request(
            "post",
            f"/api/feedback/categories/{second.pk}/move",
            {"direction": "up"},
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ), second.pk)
        self.assertEqual(boundary.status_code, 200, self.payload(boundary))
        self.assertFalse(self.payload(boundary)["changed"])

        listed = views.feedback_categories(self.request("get", "/api/feedback/categories"))
        self.assertEqual(
            [item["id"] for item in self.payload(listed)["items"]],
            [second.pk, first.pk, third.pk],
        )

    def test_create_requires_explicit_assignee(self):
        category = FeedbackCategory.objects.create(name="负责人校验分类", sort_order=1)
        base_payload = {
            "title": "负责人必填",
            "detailHtml": "<p>不能由服务端自动指定负责人</p>",
            "categoryId": category.pk,
            "orgRevision": "7",
        }
        for payload in (
            base_payload,
            {**base_payload, "assigneeUserId": ""},
            {**base_payload, "assigneeUserId": "   "},
        ):
            with self.subTest(payload=payload), patch.object(
                views,
                "get_auth_organization_snapshot",
                side_effect=AssertionError("缺少负责人时不应读取组织目录"),
            ):
                response = views.feedback_items(
                    self.request("post", "/api/feedback/items", payload),
                )
            self.assertEqual(response.status_code, 400, self.payload(response))
            self.assertEqual(self.payload(response)["code"], "INVALID_FEEDBACK_ITEM")
            self.assertEqual(self.payload(response)["error"], "请选择负责人")
        self.assertFalse(FeedbackItem.objects.exists())

    def test_create_rejects_invalid_values_assignee_and_org_revision(self):
        category = FeedbackCategory.objects.create(name="字段校验分类", sort_order=1)
        base_payload = {
            "title": "有效标题",
            "detailHtml": "<p>有效详情</p>",
            "categoryId": category.pk,
            "assigneeUserId": "owner-1",
            "orgRevision": "7",
        }
        cases = [
            ({**base_payload, "title": "x" * 201}, 400, "INVALID_FEEDBACK_ITEM"),
            ({**base_payload, "detailHtml": "<p><br></p>"}, 400, "INVALID_FEEDBACK_ITEM"),
            ({**base_payload, "assigneeUserId": "missing"}, 400, "INVALID_ASSIGNEE"),
            ({**base_payload, "executorUserIds": "owner-2"}, 400, "INVALID_FEEDBACK_ITEM"),
            ({**base_payload, "executorUserIds": ["missing"]}, 400, "INVALID_EXECUTORS"),
            ({**base_payload, "executorUserIds": ["x" * 65]}, 400, "INVALID_FEEDBACK_ITEM"),
            ({**base_payload, "expectedCompletionDate": "2026/09/15"}, 400, "INVALID_FEEDBACK_ITEM"),
            ({**base_payload, "expectedCompletionDate": "2026-02-30"}, 400, "INVALID_FEEDBACK_ITEM"),
            ({**base_payload, "orgRevision": "6"}, 409, "ORG_REVISION_CONFLICT"),
            ({key: value for key, value in base_payload.items() if key != "orgRevision"}, 400, "ORG_REVISION_REQUIRED"),
        ]
        for payload, status, code in cases:
            with self.subTest(code=code, payload=payload), patch.object(
                views,
                "get_auth_organization_snapshot",
                return_value=self.snapshot(),
            ):
                response = views.feedback_items(self.request("post", "/api/feedback/items", payload))
            self.assertEqual(response.status_code, status)
            self.assertEqual(self.payload(response)["code"], code)
        self.assertEqual(FeedbackItem.objects.count(), 0)

    def test_create_requires_category_and_patch_cannot_clear_category(self):
        base_payload = {
            "title": "分类必填",
            "detailHtml": "<p>新建必须选择分类</p>",
            "assigneeUserId": "owner-1",
            "orgRevision": "7",
        }
        for payload in (
            base_payload,
            {**base_payload, "categoryId": ""},
            {**base_payload, "categoryId": "   "},
            {**base_payload, "categoryId": None},
        ):
            with self.subTest(operation="create", payload=payload), patch.object(
                views,
                "get_auth_organization_snapshot",
                side_effect=AssertionError("缺少分类时不应读取组织目录"),
            ):
                response = views.feedback_items(
                    self.request("post", "/api/feedback/items", payload),
                )
            self.assertEqual(response.status_code, 400, self.payload(response))
            self.assertEqual(self.payload(response)["code"], "INVALID_FEEDBACK_ITEM")
            self.assertEqual(self.payload(response)["error"], "请选择分类")
        self.assertFalse(FeedbackItem.objects.exists())

        item = self.create_item()
        for category_id in ("", "   ", None):
            with self.subTest(operation="patch", category_id=category_id), patch.object(
                views,
                "get_auth_organization_snapshot",
                side_effect=AssertionError("清空分类时不应读取组织目录"),
            ):
                response = views.feedback_item(
                    self.request(
                        "patch",
                        f"/api/feedback/items/{item.pk}",
                        {"categoryId": category_id},
                    ),
                    item.pk,
                )
            self.assertEqual(response.status_code, 400, self.payload(response))
            self.assertEqual(self.payload(response)["code"], "INVALID_FEEDBACK_ITEM")
            self.assertEqual(self.payload(response)["error"], "请选择分类")

        item.refresh_from_db()
        self.assertIsNone(item.category_id)

    def recent_selections(self, **request_options):
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            return views.feedback_recent_selections(self.request(
                "get", "/api/feedback/recent-selections", **request_options,
            ))

    def test_recent_selections_are_latest_three_distinct_saved_values_for_each_user(self):
        categories = [FeedbackCategory.objects.create(name=f"分类{index}") for index in range(4)]
        for index in [0, 1, 2, 3, 1]:
            with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
                response = views.feedback_items(self.request("post", "/api/feedback/items", {
                    "title": "已保存的提议", "categoryId": categories[index].pk,
                    "assigneeUserId": f"owner-{1 + index % 2}",
                    "detailHtml": "<p>填写记录</p>", "orgRevision": "7",
                }))
            self.assertEqual(response.status_code, 201, self.payload(response))
        response = self.recent_selections(params={"userId": "creator-2"})
        self.assertEqual(response["Cache-Control"], "private, no-store")
        data = self.payload(response)
        self.assertEqual([row["id"] for row in data["categories"]], [categories[i].pk for i in [1, 3, 2]])
        self.assertEqual([row["userId"] for row in data["assignees"]], ["owner-2", "owner-1"])
        self.assertEqual(FeedbackRecentSelection.objects.filter(user_id="creator-1", field="category").count(), 4)
        other = self.payload(self.recent_selections(user_id="creator-2"))
        self.assertEqual(other["categories"], [])
        self.assertEqual(other["assignees"], [])

    def test_recent_selections_bootstrap_existing_proposals_and_filter_invalid_options(self):
        categories = [FeedbackCategory.objects.create(name=f"已有分类{i}") for i in range(4)]
        for category in categories:
            self.create_item(category=category)
        self.create_item(category=categories[0], assignee_user_id="unavailable")
        self.create_item(category=categories[1], creator_user_id="creator-2", assignee_user_id="owner-2")
        self.create_item(category=categories[2], deleted_at=timezone.now(), assignee_user_id="owner-2")
        FeedbackRecentSelection.objects.create(user_id="creator-1", field="category", value="999999")
        FeedbackRecentSelection.objects.create(user_id="creator-1", field="assignee", value="unavailable")
        data = self.payload(self.recent_selections())
        self.assertEqual([row["id"] for row in data["categories"]], [categories[i].pk for i in [0, 3, 2]])
        self.assertEqual([row["userId"] for row in data["assignees"]], ["owner-1"])
        self.assertEqual(FeedbackRecentSelection.objects.count(), 2, "GET must not write history")

    def test_recent_selections_updates_belong_to_editor_and_failed_saves_do_not_record(self):
        category = FeedbackCategory.objects.create(name="我的选择")
        item = self.create_item(category=category)
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            failed = views.feedback_item(self.request("patch", f"/api/feedback/items/{item.pk}", {
                "categoryId": category.pk, "assigneeUserId": "owner-2", "orgRevision": "6",
            }), item.pk)
            self.assertEqual(failed.status_code, 409)
            self.assertFalse(FeedbackRecentSelection.objects.exists())
            saved = views.feedback_item(self.request("patch", f"/api/feedback/items/{item.pk}", {
                "categoryId": category.pk, "assigneeUserId": "owner-2", "orgRevision": "7",
            }, user_id="creator-2", system_admin=True), item.pk)
            self.assertEqual(saved.status_code, 200)
        self.assertEqual(set(FeedbackRecentSelection.objects.values_list("user_id", flat=True)), {"creator-2"})
        # Further transfers do not rewrite the editor's saved selection.
        FeedbackItem.objects.filter(pk=item.pk).update(assignee_user_id="owner-1")
        data = self.payload(self.recent_selections(user_id="creator-2"))
        self.assertEqual([row["userId"] for row in data["assignees"]], ["owner-2"])

    def test_recent_selections_use_effective_proxy_identity_and_require_app_access(self):
        category = FeedbackCategory.objects.create(name="个人记录")
        self.create_item(category=category, creator_user_id="creator-2")
        request = self.request("get", "/api/feedback/recent-selections", user_id="creator-1", system_admin=True)
        request.auth_actor_user_id = "creator-2"
        request.auth_is_proxy = True
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = views.feedback_recent_selections(request)
        self.assertEqual(self.payload(response)["categories"], [])
        denied = self.recent_selections(user_id="no-app-access")
        self.assertEqual(denied.status_code, 403)

    def test_directory_proxies_auth_employee_search(self):
        request = self.request(
            "get",
            "/api/feedback/directory/employees",
            params={"keyword": "fzry", "limit": 5, "offset": 10},
        )
        with patch.object(
            views,
            "search_auth_employees",
            return_value=([self.employees[1]], 13, 12),
        ) as search:
            response = views.employee_directory(request)
        data = self.payload(response)
        search.assert_called_once_with("fzry", limit=5, offset=10)
        self.assertEqual(data["orgRevision"], 12)
        self.assertEqual(data["total"], 13)
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["limit"], 5)
        self.assertEqual(data["offset"], 10)
        self.assertEqual(data["items"][0]["userId"], "owner-2")

    def test_list_search_pagination_and_detail_contract(self):
        first = self.create_item(title="食堂排队", detail_text="午餐高峰拥堵")
        self.create_item(
            title="会议室设备",
            detail_html="<p>投影仪损坏</p>",
            detail_text="投影仪损坏",
            assignee_user_id="owner-2",
            assignee_name="负责人乙",
            creator_user_id="creator-2",
            creator_name="创建人乙",
        )
        self.create_item(title="已删除", deleted_at=timezone.now())

        response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"keyword": "午餐", "page": 1, "pageSize": 1},
        ))
        data = self.payload(response)
        self.assertEqual((data["total"], data["totalPages"]), (1, 1))
        self.assertEqual(data["items"][0]["id"], first.pk)
        self.assertTrue(data["items"][0]["canEdit"])
        self.assertFalse(data["items"][0]["isProcessed"])
        self.assertNotIn("processingResultHtml", data["items"][0])
        self.assertFalse(data["items"][0]["canProcess"])
        self.assertNotIn("detailHtml", data["items"][0])

        response = views.feedback_item(self.request(
            "get", f"/api/feedback/items/{first.pk}",
        ), first.pk)
        detail = self.payload(response)["item"]
        self.assertEqual(detail["detailHtml"], "<p>审批步骤太多</p>")
        self.assertFalse(detail["isProcessed"])
        self.assertEqual(detail["processingResultHtml"], "")
        self.assertTrue(detail["canDelete"])

        response = views.feedback_item(self.request(
            "get",
            f"/api/feedback/items/{first.pk}",
            user_id="owner-1",
            user_name="负责人甲",
        ), first.pk)
        assignee_detail = self.payload(response)["item"]
        self.assertFalse(assignee_detail["canEdit"])
        self.assertTrue(assignee_detail["canProcess"])

    def test_list_filters_by_creator_user_id(self):
        self.create_item(title="创建人甲发起")
        creator_two = self.create_item(
            title="创建人乙发起",
            creator_user_id="creator-2",
            creator_name="创建人乙",
        )

        response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"creatorUserId": " creator-2 "},
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["total"], 1)
        self.assertEqual([row["id"] for row in data["items"]], [creator_two.pk])
        self.assertEqual(data["items"][0]["creatorUserId"], "creator-2")

    def test_title_suggestions_match_only_active_titles_and_return_latest_three(self):
        matching_items = [
            self.create_item(title=f"重复流程建议 {index}")
            for index in range(4)
        ]
        self.create_item(title="其他建议", detail_text="详情中提到重复流程建议")
        self.create_item(title="已删除的重复流程建议", deleted_at=timezone.now())

        response = views.feedback_title_suggestions(self.request(
            "get",
            "/api/feedback/items/title-suggestions",
            params={"keyword": "重复流程"},
        ))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response), {
            "items": [
                {"id": item.pk, "title": item.title}
                for item in reversed(matching_items[1:])
            ],
        })

    def test_title_suggestions_empty_and_oversized_keyword_contract(self):
        self.create_item(title="空关键字不应返回最近记录")

        empty_response = views.feedback_title_suggestions(self.request(
            "get",
            "/api/feedback/items/title-suggestions",
            params={"keyword": "   "},
        ))
        self.assertEqual(self.payload(empty_response), {"items": []})

        oversized_response = views.feedback_title_suggestions(self.request(
            "get",
            "/api/feedback/items/title-suggestions",
            params={"keyword": "x" * 201},
        ))
        self.assertEqual(oversized_response.status_code, 400)
        self.assertEqual(self.payload(oversized_response)["code"], "INVALID_LIST_QUERY")

    def test_app_items_return_latest_app_feedback_and_support_exact_source_filter(self):
        source_old = self.create_item(
            title="同位置旧提议",
            detail_text="旧内容",
            app_id="crm",
            source_id="opportunity:42:amount",
        )
        app_level = self.create_item(
            title="CRM 应用提议",
            detail_text="应用级内容",
            app_id="crm",
        )
        source_latest = self.create_item(
            title="同位置新提议",
            detail_text="新内容",
            app_id="crm",
            source_id="opportunity:42:amount",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        )
        self.create_item(title="其他应用", app_id="product-archive", source_id="product:1")
        self.create_item(
            title="已删除的 CRM 提议",
            app_id="crm",
            source_id="opportunity:42:amount",
            deleted_at=timezone.now(),
        )
        self.create_item(title="直接提议")

        response = views.feedback_app_items(self.request(
            "get",
            "/api/feedback/apps/crm/items",
            params={"limit": 2},
        ), "crm")
        self.assertEqual(response.status_code, 200, self.payload(response))
        data = self.payload(response)
        self.assertEqual(data["appId"], "crm")
        self.assertEqual(data["limit"], 2)
        self.assertEqual(data["offset"], 0)
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["openTotal"], 3)
        self.assertTrue(data["hasMore"])
        self.assertEqual(
            [item["id"] for item in data["items"]],
            [source_latest.pk, app_level.pk],
        )
        latest = data["items"][0]
        self.assertEqual(latest["sourceId"], "opportunity:42:amount")
        self.assertEqual(latest["detailExcerpt"], "新内容")
        self.assertFalse(latest["detailTruncated"])
        self.assertEqual(latest["workflowState"], FeedbackItem.WORKFLOW_STAGE_PROCESSING)
        self.assertEqual(latest["workflowStateLabel"], "处理中")
        self.assertNotIn("detailHtml", latest)
        self.assertNotIn("executorUsers", latest)
        self.assertNotIn("canEdit", latest)

        source_response = views.feedback_app_items(self.request(
            "get",
            "/api/feedback/apps/crm/items",
            params={"sourceId": "opportunity:42:amount", "limit": 10},
        ), "crm")
        self.assertEqual(
            [item["id"] for item in self.payload(source_response)["items"]],
            [source_latest.pk, source_old.pk],
        )
        self.assertEqual(self.payload(source_response)["total"], 2)
        self.assertEqual(self.payload(source_response)["openTotal"], 2)
        self.assertFalse(self.payload(source_response)["hasMore"])

        paged_response = views.feedback_app_items(self.request(
            "get",
            "/api/feedback/apps/crm/items",
            params={"limit": 1, "offset": 1},
        ), "crm")
        paged_data = self.payload(paged_response)
        self.assertEqual(paged_data["offset"], 1)
        self.assertEqual(paged_data["total"], 3)
        self.assertTrue(paged_data["hasMore"])
        self.assertEqual([item["id"] for item in paged_data["items"]], [app_level.pk])

        app_level_response = views.feedback_app_items(self.request(
            "get",
            "/api/feedback/apps/crm/items",
            params={"sourceId": ""},
        ), "crm")
        self.assertEqual(
            [item["id"] for item in self.payload(app_level_response)["items"]],
            [app_level.pk],
        )

    def test_app_items_bound_plain_text_excerpt_size(self):
        item = self.create_item(
            app_id="crm",
            source_id="opportunity:42:amount",
            detail_text="x" * (views.MAX_FEEDBACK_APP_DETAIL_EXCERPT_LENGTH + 1),
        )
        response = views.feedback_app_items(self.request(
            "get",
            "/api/feedback/apps/crm/items",
        ), "crm")
        data = self.payload(response)["items"]

        self.assertEqual([row["id"] for row in data], [item.pk])
        self.assertEqual(
            len(data[0]["detailExcerpt"]),
            views.MAX_FEEDBACK_APP_DETAIL_EXCERPT_LENGTH,
        )
        self.assertTrue(data[0]["detailTruncated"])
        self.assertNotIn("detailText", data[0])

    def test_app_items_default_and_invalid_limit_contract(self):
        self.create_item(title="CRM 应用提议", app_id="crm")
        default_response = views.feedback_app_items(self.request(
            "get",
            "/api/feedback/apps/crm/items",
        ), "crm")
        self.assertEqual(default_response.status_code, 200)
        self.assertEqual(self.payload(default_response)["limit"], 20)

        for limit in ("bad", 0, 101):
            with self.subTest(limit=limit):
                response = views.feedback_app_items(self.request(
                    "get",
                    "/api/feedback/apps/crm/items",
                    params={"limit": limit},
                ), "crm")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_LIST_QUERY")
                self.assertEqual(
                    self.payload(response)["error"],
                    "limit 必须是 1 到 100 的整数",
                )

        for offset in ("bad", -1, views.MAX_FEEDBACK_APP_ITEMS_OFFSET + 1):
            with self.subTest(offset=offset):
                response = views.feedback_app_items(self.request(
                    "get",
                    "/api/feedback/apps/crm/items",
                    params={"offset": offset},
                ), "crm")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_LIST_QUERY")

        invalid_app_response = views.feedback_app_items(self.request(
            "get",
            "/api/feedback/apps/CRM/items",
        ), "CRM")
        self.assertEqual(invalid_app_response.status_code, 400)
        self.assertEqual(self.payload(invalid_app_response)["error"], "应用标识格式无效")

        invalid_source_response = views.feedback_app_items(self.request(
            "get",
            "/api/feedback/apps/crm/items",
            params={"sourceId": "x" * 256},
        ), "crm")
        self.assertEqual(invalid_source_response.status_code, 400)
        self.assertEqual(
            self.payload(invalid_source_response)["error"],
            "来源位置标识不能超过 255 个字符",
        )

    def test_app_source_summaries_return_exact_non_deleted_counts_in_request_order(self):
        first_source = "price-review:product:7:priceInfo.a1Approved"
        second_source = "price-review:product:8:priceInfo.a1Approved"
        self.create_item(app_id="product-archive", source_id=first_source)
        self.create_item(app_id="product-archive", source_id=first_source)
        self.create_item(
            app_id="product-archive",
            source_id=first_source,
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_COMPLETED,
        )
        self.create_item(
            app_id="product-archive",
            source_id=first_source,
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ARCHIVED,
        )
        self.create_item(
            app_id="product-archive",
            source_id=first_source,
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ABORTED,
            workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED,
        )
        self.create_item(app_id="product-archive", source_id=second_source)
        self.create_item(app_id="crm", source_id=first_source)
        self.create_item(
            app_id="product-archive",
            source_id=second_source,
            deleted_at=timezone.now(),
        )

        response = views.feedback_app_source_summaries(self.request(
            "get",
            "/api/feedback/apps/product-archive/source-summaries",
            params={"sourceId": [second_source, first_source, second_source]},
        ), "product-archive")

        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(self.payload(response), {
            "appId": "product-archive",
            "items": [
                {"sourceId": second_source, "count": 1, "openCount": 1},
                {"sourceId": first_source, "count": 5, "openCount": 3},
            ],
        })

    def test_app_source_summaries_validate_required_bounded_source_ids(self):
        cases = [
            ({}, "sourceId 必须提供 1 到 100 个"),
            ({"sourceId": [""]}, "来源位置标识不能为空"),
            ({"sourceId": ["x"] * 101}, "sourceId 必须提供 1 到 100 个"),
        ]
        for params, expected_error in cases:
            with self.subTest(params=params):
                response = views.feedback_app_source_summaries(self.request(
                    "get",
                    "/api/feedback/apps/product-archive/source-summaries",
                    params=params,
                ), "product-archive")
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_LIST_QUERY")
                self.assertEqual(self.payload(response)["error"], expected_error)

    def test_app_items_route_runs_through_authentication_middleware(self):
        item = self.create_item(
            title="真实路由来源记录",
            app_id="crm",
            source_id="opportunity:42:amount",
        )
        identity = {
            "userId": "system-admin",
            "actorUserId": "system-admin",
            "name": "系统管理员",
            "canUseSystemAdmin": True,
            "claims": {},
        }
        with patch(
            "platform_auth.middleware.introspect_auth_token",
            return_value=identity,
        ):
            response = self.client.get(
                "/api/feedback/apps/crm/items?limit=1",
                HTTP_AUTHORIZATION="Bearer feedback-source-route-test",
            )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(
            [row["id"] for row in response.json()["items"]],
            [item.pk],
        )

    def test_list_scopes_recycle_restore_and_purge_contract(self):
        mine = self.create_item(title="我提议的", creator_user_id="creator-1", creator_name="创建人甲")
        assigned = self.create_item(
            title="我负责的",
            creator_user_id="creator-2",
            creator_name="创建人乙",
            assignee_user_id="creator-1",
            assignee_name="创建人甲",
        )
        participated = self.create_item(
            title="我参与的",
            creator_user_id="creator-3",
            creator_name="创建人丙",
            assignee_user_id="owner-3",
            assignee_name="负责人丙",
            executor_users=[
                {"userId": "owner-3", "name": "负责人丙", "avatarUrl": ""},
                {"userId": "creator-1", "name": "创建人甲", "avatarUrl": ""},
            ],
        )
        other = self.create_item(title="其他提议", creator_user_id="other-user", creator_name="其他人")
        deleted = self.create_item(title="已删除提议", deleted_at=timezone.now())

        for scope, expected_ids in (
            ("mine", {mine.pk}),
            ("assigned", {assigned.pk}),
            ("participating", {assigned.pk, participated.pk}),
            ("all", {mine.pk, assigned.pk, participated.pk}),
        ):
            with self.subTest(scope=scope):
                response = views.feedback_items(self.request(
                    "get",
                    "/api/feedback/items",
                    params={"scope": scope},
                ))
                self.assertEqual(
                    {row["id"] for row in self.payload(response)["items"]},
                    expected_ids | ({other.pk} if scope == "all" else set()),
                )

        response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"onlyDeleted": 1},
        ))
        data = self.payload(response)
        self.assertEqual([row["id"] for row in data["items"]], [deleted.pk])
        self.assertTrue(data["items"][0]["canRestore"])
        self.assertFalse(data["items"][0]["canPurge"])

        response = views.feedback_item(self.request(
            "get",
            f"/api/feedback/items/{deleted.pk}",
            params={"includeDeleted": 1},
        ), deleted.pk)
        self.assertTrue(self.payload(response)["item"]["deleted"])

        response = views.restore_feedback_item(self.request(
            "post",
            f"/api/feedback/items/{deleted.pk}/restore",
        ), deleted.pk)
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertFalse(self.payload(response)["item"]["deleted"])

        deleted.refresh_from_db()
        deleted.deleted_at = timezone.now()
        deleted.save(update_fields=["deleted_at", "updated_at"])
        response = views.purge_feedback_item(self.request(
            "delete",
            f"/api/feedback/items/{deleted.pk}/purge",
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ), deleted.pk)
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertFalse(FeedbackItem.objects.filter(pk=deleted.pk).exists())

    def test_list_needs_confirmation_only_returns_my_actionable_proposals(self):
        completed = self.create_item(
            title="办结待确认",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_COMPLETED,
        )
        pending_abort = self.create_item(
            title="终止申请待确认",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        )
        pending_record = FeedbackProcessRecord.objects.create(
            item=pending_abort,
            action=FeedbackProcessRecord.ACTION_ABORT_REQUESTED,
            from_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
            to_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
            content_html="<p>申请终止</p>",
            content_text="申请终止",
            actor_user_id="owner-1",
            actor_name="负责人甲",
        )
        pending_abort.pending_abort_record = pending_record
        pending_abort.pending_abort_from_stage = FeedbackItem.WORKFLOW_STAGE_PROCESSING
        pending_abort.save(update_fields=["pending_abort_record", "pending_abort_from_stage", "updated_at"])

        self.create_item(
            title="普通进行中",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        )
        self.create_item(
            title="已归档",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ARCHIVED,
        )
        self.create_item(
            title="已终止",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ABORTED,
        )
        self.create_item(
            title="他人的办结任务",
            creator_user_id="creator-2",
            creator_name="创建人乙",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_COMPLETED,
        )

        response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"scope": "all", "needsConfirmation": 1},
        ))

        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual(
            {row["id"] for row in self.payload(response)["items"]},
            {completed.pk, pending_abort.pk},
        )
        self.assertEqual(self.payload(response)["workflowCounts"], {
            "review": 0,
            "processing": 0,
            "completed": 1,
            "archived": 0,
            "pending_abort": 1,
            "leader_intervention": 0,
            "aborted": 0,
        })

    def test_task_summary_and_confirmation_scopes_use_actionable_roles(self):
        assigned_review = self.create_item(
            title="待我接收",
            creator_user_id="creator-2",
            creator_name="创建人乙",
            assignee_user_id="creator-1",
            assignee_name="创建人甲",
        )
        creator_completed = self.create_item(
            title="我发起的办结待归档",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_COMPLETED,
        )
        creator_completed_pending = self.create_item(
            title="办结后申请放弃",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_COMPLETED,
        )
        creator_pending = self.create_item(
            title="我发起的放弃待确认",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        )
        assigned_processing = self.create_item(
            title="我负责的进行中",
            creator_user_id="creator-2",
            creator_name="创建人乙",
            assignee_user_id="creator-1",
            assignee_name="创建人甲",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        )

        def mark_pending_abort(item: FeedbackItem) -> None:
            record = FeedbackProcessRecord.objects.create(
                item=item,
                action=FeedbackProcessRecord.ACTION_ABORT_REQUESTED,
                from_stage=item.workflow_stage,
                to_stage=item.workflow_stage,
                actor_user_id=item.assignee_user_id,
                actor_name=item.assignee_name,
            )
            item.pending_abort_record = record
            item.pending_abort_from_stage = item.workflow_stage
            item.save(update_fields=[
                "pending_abort_record",
                "pending_abort_from_stage",
                "updated_at",
            ])

        mark_pending_abort(creator_completed_pending)
        mark_pending_abort(creator_pending)

        assigned_review_pending = self.create_item(
            title="待接收但正在申请放弃",
            creator_user_id="creator-2",
            creator_name="创建人乙",
            assignee_user_id="creator-1",
            assignee_name="创建人甲",
        )
        assigned_processing_pending = self.create_item(
            title="进行中但正在申请放弃",
            creator_user_id="creator-2",
            creator_name="创建人乙",
            assignee_user_id="creator-1",
            assignee_name="创建人甲",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        )
        mark_pending_abort(assigned_review_pending)
        mark_pending_abort(assigned_processing_pending)

        self.create_item(
            title="已删除的待接收",
            creator_user_id="creator-2",
            creator_name="创建人乙",
            assignee_user_id="creator-1",
            assignee_name="创建人甲",
            deleted_at=timezone.now(),
        )
        self.create_item(
            title="已终止的任务",
            creator_user_id="creator-2",
            creator_name="创建人乙",
            assignee_user_id="creator-1",
            assignee_name="创建人甲",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ABORTED,
            workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED,
        )
        self.create_item(
            title="旧数据终止状态",
            creator_user_id="creator-2",
            creator_name="创建人乙",
            assignee_user_id="creator-1",
            assignee_name="创建人甲",
            workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED,
        )

        summary_response = views.feedback_task_summary(self.request(
            "get",
            "/api/feedback/task-summary",
        ))
        self.assertEqual(summary_response.status_code, 200, self.payload(summary_response))
        self.assertEqual(self.payload(summary_response), {
            "awaitingConfirmationCount": 4,
            "inProgressCount": 1,
            "followingUnreadCount": 0,
        })

        mine_response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"scope": "mine", "needsConfirmation": 1},
        ))
        mine_ids = [row["id"] for row in self.payload(mine_response)["items"]]
        self.assertEqual(set(mine_ids), {
            creator_completed.pk,
            creator_completed_pending.pk,
            creator_pending.pk,
        })
        self.assertEqual(len(mine_ids), len(set(mine_ids)))

        all_response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"scope": "all", "needsConfirmation": 1},
        ))
        all_data = self.payload(all_response)
        all_ids = [row["id"] for row in all_data["items"]]
        self.assertEqual(set(all_ids), {
            assigned_review.pk,
            creator_completed.pk,
            creator_completed_pending.pk,
            creator_pending.pk,
        })
        self.assertEqual(len(all_ids), len(set(all_ids)))
        self.assertEqual(all_data["total"], 4)

        multi_stage_response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={
                "scope": "all",
                "needsConfirmation": 1,
                "workflowState": "review,pending_abort",
            },
        ))
        multi_stage_data = self.payload(multi_stage_response)
        multi_stage_ids = [row["id"] for row in multi_stage_data["items"]]
        self.assertEqual(set(multi_stage_ids), {
            assigned_review.pk,
            creator_completed_pending.pk,
            creator_pending.pk,
        })
        self.assertEqual(len(multi_stage_ids), len(set(multi_stage_ids)))
        self.assertEqual(multi_stage_data["total"], 3)
        self.assertEqual(multi_stage_data["workflowCounts"], all_data["workflowCounts"])

    def test_list_workflow_states_are_mutually_exclusive_and_counted_per_scope(self):
        review = self.create_item(title="待接收")
        processing = self.create_item(
            title="进行中",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        )
        self.create_item(
            title="待归档",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_COMPLETED,
        )
        self.create_item(
            title="已归档",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ARCHIVED,
        )
        self.create_item(
            title="已终止",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_ABORTED,
            workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED,
        )
        pending_abort = self.create_item(
            title="放弃待确认",
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        )
        pending_record = FeedbackProcessRecord.objects.create(
            item=pending_abort,
            action=FeedbackProcessRecord.ACTION_ABORT_REQUESTED,
            from_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
            to_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
            actor_user_id="owner-1",
            actor_name="负责人甲",
        )
        pending_abort.pending_abort_record = pending_record
        pending_abort.pending_abort_from_stage = FeedbackItem.WORKFLOW_STAGE_PROCESSING
        pending_abort.save(update_fields=[
            "pending_abort_record",
            "pending_abort_from_stage",
            "updated_at",
        ])
        other_review = self.create_item(
            title="他人的待接收",
            creator_user_id="creator-2",
            creator_name="创建人乙",
        )

        mine_response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"scope": "mine", "workflowState": "processing"},
        ))
        mine_data = self.payload(mine_response)
        self.assertEqual([row["id"] for row in mine_data["items"]], [processing.pk])
        self.assertEqual(mine_data["workflowCounts"], {
            "review": 1,
            "processing": 1,
            "completed": 1,
            "archived": 1,
            "pending_abort": 1,
            "leader_intervention": 0,
            "aborted": 1,
        })

        pending_response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"scope": "mine", "workflowState": "pending_abort"},
        ))
        pending_data = self.payload(pending_response)
        self.assertEqual([row["id"] for row in pending_data["items"]], [pending_abort.pk])
        self.assertEqual(pending_data["items"][0]["workflowStage"], "processing")
        self.assertEqual(pending_data["items"][0]["workflowState"], "pending_abort")

        multi_response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"scope": "mine", "workflowState": "processing,pending_abort"},
        ))
        multi_data = self.payload(multi_response)
        self.assertEqual(
            {row["id"] for row in multi_data["items"]},
            {processing.pk, pending_abort.pk},
        )
        self.assertEqual(multi_data["total"], 2)
        self.assertEqual(multi_data["workflowCounts"], mine_data["workflowCounts"])

        all_response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"scope": "all"},
        ))
        self.assertEqual(self.payload(all_response)["workflowCounts"]["review"], 2)

        assigned_response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            user_id="owner-1",
            user_name="负责人甲",
            params={"scope": "assigned"},
        ))
        assigned_data = self.payload(assigned_response)
        self.assertEqual(assigned_data["total"], 7)
        self.assertEqual(assigned_data["workflowCounts"], {
            "review": 2,
            "processing": 1,
            "completed": 1,
            "archived": 1,
            "pending_abort": 1,
            "leader_intervention": 0,
            "aborted": 1,
        })

    def test_patch_processing_fields_sanitizes_result_and_marks_processed(self):
        item = self.create_item()
        payload = {
            "isProcessed": True,
            "processingResultHtml": (
                '<p onclick="steal()">已优化<script>alert(1)</script>审批流程 '
                '<a href="javascript:alert(2)">坏链接</a></p>'
            ),
        }
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            side_effect=AssertionError("纯处理更新不应访问组织目录"),
        ):
            response = views.feedback_item(
                self.request(
                    "patch",
                    f"/api/feedback/items/{item.pk}",
                    payload,
                    user_id="owner-1",
                    user_name="负责人甲",
                ),
                item.pk,
            )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["error"], "请在处理过程中登记任务操作")
        item.refresh_from_db()
        self.assertFalse(item.is_processed)
        self.assertEqual(item.processing_result_html, "")

    def test_patch_requires_boolean_state_and_result_when_processed(self):
        item = self.create_item()
        cases = [
            ({"isProcessed": "true"}, "请在处理过程中登记任务操作"),
            ({"isProcessed": True}, "请在处理过程中登记任务操作"),
            ({
                "isProcessed": True,
                "processingResultHtml": "<p><br></p>",
            }, "请在处理过程中登记任务操作"),
        ]
        for payload, message in cases:
            with self.subTest(payload=payload), patch.object(
                views,
                "get_auth_organization_snapshot",
                return_value=self.snapshot(),
            ):
                response = views.feedback_item(
                    self.request(
                        "patch",
                        f"/api/feedback/items/{item.pk}",
                        payload,
                        user_id="owner-1",
                        user_name="负责人甲",
                    ),
                    item.pk,
                )
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.payload(response)["code"], "INVALID_FEEDBACK_ITEM")
            self.assertEqual(self.payload(response)["error"], message)

        item.refresh_from_db()
        self.assertFalse(item.is_processed)
        self.assertEqual(item.processing_result_html, "")

    def test_patch_can_return_item_to_unprocessed_and_clear_result(self):
        item = self.create_item(
            is_processed=True,
            processing_result_html="<p>已经处理</p>",
        )
        payload = {
            "isProcessed": False,
            "processingResultHtml": "<p><br></p>",
        }
        response = views.feedback_item(
            self.request(
                "patch",
                f"/api/feedback/items/{item.pk}",
                payload,
                user_id="owner-1",
                user_name="负责人甲",
            ),
            item.pk,
        )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["error"], "请在处理过程中登记任务操作")
        item.refresh_from_db()
        self.assertTrue(item.is_processed)
        self.assertEqual(item.processing_result_html, "<p>已经处理</p>")

    def test_patch_unprocessed_state_can_retain_existing_result(self):
        item = self.create_item(
            is_processed=True,
            processing_result_html="<p>保留这次处理记录</p>",
        )
        response = views.feedback_item(
            self.request(
                "patch",
                f"/api/feedback/items/{item.pk}",
                {"isProcessed": False},
                user_id="owner-1",
                user_name="负责人甲",
            ),
            item.pk,
        )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["error"], "请在处理过程中登记任务操作")

    def test_processing_and_content_permissions_are_independent(self):
        item = self.create_item()

        creator_processing = views.feedback_item(
            self.request(
                "patch",
                f"/api/feedback/items/{item.pk}",
                {
                    "isProcessed": True,
                    "processingResultHtml": "<p>创建人不能代替负责人处理</p>",
                },
            ),
            item.pk,
        )
        self.assertEqual(creator_processing.status_code, 400)
        self.assertEqual(self.payload(creator_processing)["code"], "INVALID_FEEDBACK_ITEM")

        assignee_content = views.feedback_item(
            self.request(
                "patch",
                f"/api/feedback/items/{item.pk}",
                {"title": "负责人不能改标题", "orgRevision": "7"},
                user_id="owner-1",
                user_name="负责人甲",
            ),
            item.pk,
        )
        self.assertEqual(assignee_content.status_code, 403)
        self.assertEqual(self.payload(assignee_content)["code"], "ITEM_WRITE_FORBIDDEN")

        mixed_update = views.feedback_item(
            self.request(
                "patch",
                f"/api/feedback/items/{item.pk}",
                {
                    "title": "负责人仍不能改标题",
                    "isProcessed": True,
                    "processingResultHtml": "<p>有效处理结果</p>",
                    "orgRevision": "7",
                },
                user_id="owner-1",
                user_name="负责人甲",
            ),
            item.pk,
        )
        self.assertEqual(mixed_update.status_code, 400)
        self.assertEqual(self.payload(mixed_update)["code"], "INVALID_FEEDBACK_ITEM")

    def test_app_admin_can_process_without_org_revision_or_directory(self):
        item = self.create_item()
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            side_effect=AssertionError("纯处理更新不应访问组织目录"),
        ):
            response = views.feedback_item(
                self.request(
                    "patch",
                    f"/api/feedback/items/{item.pk}",
                    {
                        "isProcessed": True,
                        "processingResultHtml": "<p>管理员已协调完成</p>",
                    },
                    user_id="admin-user",
                    user_name="管理员",
                    system_admin=True,
                ),
                item.pk,
            )

        self.assertEqual(response.status_code, 400, self.payload(response))
        self.assertEqual(self.payload(response)["error"], "请在处理过程中登记任务操作")

    def test_processing_result_rejects_invalid_type_and_oversized_html(self):
        item = self.create_item()
        cases = [
            ({"processingResultHtml": None}, "请在处理过程中登记任务操作"),
            ({"processingResultHtml": "x" * 100_001}, "请在处理过程中登记任务操作"),
        ]
        for payload, message in cases:
            with self.subTest(message=message):
                response = views.feedback_item(
                    self.request(
                        "patch",
                        f"/api/feedback/items/{item.pk}",
                        payload,
                        user_id="owner-1",
                        user_name="负责人甲",
                    ),
                    item.pk,
                )
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.payload(response)["code"], "INVALID_FEEDBACK_ITEM")
            self.assertEqual(self.payload(response)["error"], message)

    def test_list_created_date_uses_shanghai_calendar_before_counts_and_pagination(self):
        timestamps = [
            "2026-09-30T15:59:59+00:00",  # September 30 in Shanghai.
            "2026-09-30T16:00:00+00:00",  # October 1, inclusive start.
            "2026-10-01T15:59:59+00:00",  # October 1, inclusive end.
            "2026-10-01T16:00:00+00:00",  # October 2, excluded by day.
            "2026-12-31T16:00:00+00:00",  # January 1, 2027.
            "2024-02-28T16:00:00+00:00",  # Leap day.
        ]
        items = []
        for timestamp in timestamps:
            item = self.create_item()
            FeedbackItem.objects.filter(pk=item.pk).update(created_at=datetime.fromisoformat(timestamp))
            items.append(item)
        cases = [
            ({"createdDateYear": "2026"}, items[:4]),
            ({"createdDateYear": "2026", "createdDateMonth": "10"}, items[1:4]),
            ({"createdDateYear": "2026", "createdDateMonth": "10", "createdDateDay": "1"}, items[1:3]),
            ({"createdDateYear": "2027"}, [items[4]]),
            ({"createdDateYear": "2024", "createdDateMonth": "2", "createdDateDay": "29"}, [items[5]]),
        ]
        for params, expected in cases:
            with self.subTest(params=params):
                response = views.feedback_items(self.request("get", "/api/feedback/items", params=params))
                self.assertEqual(response.status_code, 200, self.payload(response))
                data = self.payload(response)
                self.assertEqual({item["id"] for item in data["items"]}, {item.pk for item in expected})
                self.assertEqual(data["total"], len(expected))
                self.assertEqual(data["workflowCounts"]["review"], len(expected))
        response = views.feedback_items(self.request("get", "/api/feedback/items", params={
            "createdDateYear": "2026", "createdDateMonth": "10", "createdDateDay": "1",
            "page": 2, "pageSize": 1,
        }))
        data = self.payload(response)
        self.assertEqual((data["total"], data["totalPages"], data["page"], len(data["items"])), (2, 2, 2, 1))

    def test_list_created_date_combines_with_existing_filters(self):
        matching = self.create_item(title="日期筛选目标", expected_completion_date="2026-11-02")
        different_expected = self.create_item(title="日期筛选其他", expected_completion_date="2026-11-03")
        outside_date = self.create_item(title="日期筛选旧任务", expected_completion_date="2026-11-02")
        FeedbackItem.objects.filter(pk__in=[matching.pk, different_expected.pk]).update(
            created_at=datetime.fromisoformat("2026-10-01T02:00:00+00:00"),
        )
        FeedbackItem.objects.filter(pk=outside_date.pk).update(
            created_at=datetime.fromisoformat("2026-09-01T02:00:00+00:00"),
        )
        response = views.feedback_items(self.request("get", "/api/feedback/items", params={
            "createdDateYear": "2026", "createdDateMonth": "10", "createdDateDay": "1",
            "expectedDateYear": "2026", "expectedDateMonth": "11", "expectedDateDay": "2",
            "scope": "mine", "keyword": "日期筛选", "workflowState": "review",
        }))
        self.assertEqual(response.status_code, 200, self.payload(response))
        self.assertEqual([item["id"] for item in self.payload(response)["items"]], [matching.pk])

    def test_list_rejects_invalid_created_date_filters(self):
        for params in (
            {"createdDateMonth": "10"},
            {"createdDateDay": "1"},
            {"createdDateYear": "2026", "createdDateDay": "1"},
            {"createdDateYear": "bad"},
            {"createdDateYear": "0"},
            {"createdDateYear": "10000"},
            {"createdDateYear": "99999999999999999999"},
            {"createdDateYear": "2026", "createdDateMonth": "0"},
            {"createdDateYear": "2026", "createdDateMonth": "13"},
            {"createdDateYear": "2026", "createdDateMonth": "2", "createdDateDay": "29"},
            {"createdDateYear": "2026", "createdDateMonth": "10", "createdDateDay": "0"},
        ):
            with self.subTest(params=params):
                response = views.feedback_items(self.request("get", "/api/feedback/items", params=params))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_LIST_QUERY")
                self.assertEqual(self.payload(response)["error"], "创建时间筛选格式无效")

    def test_list_pagination_defaults_clamps_and_moves_to_last_page(self):
        for index in range(3):
            self.create_item(title=f"第 {index + 1} 条")

        response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"page": "bad", "pageSize": 0},
        ))
        data = self.payload(response)
        self.assertEqual(data["page"], 1)
        self.assertEqual(data["pageSize"], 20)
        self.assertEqual(data["totalPages"], 1)
        self.assertEqual(len(data["items"]), 3)

        response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"page": 999, "pageSize": 2},
        ))
        data = self.payload(response)
        self.assertEqual(data["page"], 2)
        self.assertEqual(data["pageSize"], 2)
        self.assertEqual(data["totalPages"], 2)
        self.assertEqual(len(data["items"]), 1)

        response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"pageSize": 1000},
        ))
        self.assertEqual(self.payload(response)["pageSize"], 100)

    def test_feedback_apis_reject_users_without_app_permission(self):
        item = self.create_item()
        denied_options = {
            "user_id": "no-app-access",
            "user_name": "无权限用户",
        }
        requests = [
            (views.feedback_task_summary, self.request(
                "get",
                "/api/feedback/task-summary",
                **denied_options,
            ), ()),
            (views.feedback_items, self.request(
                "get",
                "/api/feedback/items",
                **denied_options,
            ), ()),
            (views.feedback_app_items, self.request(
                "get",
                "/api/feedback/apps/crm/items",
                **denied_options,
            ), ("crm",)),
            (views.feedback_app_source_summaries, self.request(
                "get",
                "/api/feedback/apps/crm/source-summaries",
                params={"sourceId": "row:1"},
                **denied_options,
            ), ("crm",)),
            (views.feedback_title_suggestions, self.request(
                "get",
                "/api/feedback/items/title-suggestions",
                params={"keyword": "流程"},
                **denied_options,
            ), ()),
            (views.feedback_items, self.request(
                "post",
                "/api/feedback/items",
                {
                    "title": "不能创建",
                    "detailHtml": "<p>无权限</p>",
                    "assigneeUserId": "owner-1",
                    "orgRevision": "7",
                },
                **denied_options,
            ), ()),
            (views.feedback_item, self.request(
                "get",
                f"/api/feedback/items/{item.pk}",
                **denied_options,
            ), (item.pk,)),
            (views.feedback_item, self.request(
                "patch",
                f"/api/feedback/items/{item.pk}",
                {"title": "不能修改", "orgRevision": "7"},
                **denied_options,
            ), (item.pk,)),
            (views.feedback_item, self.request(
                "delete",
                f"/api/feedback/items/{item.pk}",
                **denied_options,
            ), (item.pk,)),
            (views.employee_directory, self.request(
                "get",
                "/api/feedback/directory/employees",
                **denied_options,
            ), ()),
        ]
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            side_effect=AssertionError("拒绝访问时不应读取组织目录"),
        ), patch.object(
            views,
            "search_auth_employees",
            side_effect=AssertionError("拒绝访问时不应搜索员工"),
        ):
            for view, request, args in requests:
                with self.subTest(path=request.path, method=request.method):
                    response = view(request, *args)
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(self.payload(response)["code"], "APP_ACCESS_REQUIRED")

        item.refresh_from_db()
        self.assertIsNone(item.deleted_at)
        self.assertEqual(item.title, "需要改进的流程")

    def test_list_rejects_oversized_search_filters(self):
        cases = [
            ({"keyword": "x" * 201}, "搜索关键字不能超过 200 个字符"),
            ({"assigneeUserId": "x" * 65}, "负责人标识无效"),
            ({"creatorUserId": "x" * 65}, "发起人标识无效"),
        ]
        for params, message in cases:
            with self.subTest(params=params):
                response = views.feedback_items(self.request(
                    "get",
                    "/api/feedback/items",
                    params=params,
                ))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.payload(response)["code"], "INVALID_LIST_QUERY")
                self.assertEqual(self.payload(response)["error"], message)

    def test_list_rejects_unknown_workflow_state_in_multi_value_filter(self):
        response = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            params={"workflowState": "processing,unknown"},
        ))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "INVALID_LIST_QUERY")
        self.assertEqual(self.payload(response)["error"], "任务阶段筛选无效")

    def test_creator_can_patch_and_stale_revision_does_not_change_item(self):
        item = self.create_item()
        payload = {
            "title": "更新后的标题",
            "detailHtml": "<p>更新后的详情</p>",
            "assigneeUserId": "owner-2",
            "executorUserIds": ["owner-1", "owner-1"],
            "expectedCompletionDate": "2026-10-01",
            "orgRevision": "7",
        }
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = views.feedback_item(
                self.request("patch", f"/api/feedback/items/{item.pk}", payload),
                item.pk,
            )
        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertTrue(data["changed"])
        self.assertEqual(data["item"]["assigneeName"], "负责人乙")
        self.assertEqual(data["item"]["executorUsers"], [
            {
                "userId": "owner-2",
                "name": "负责人乙",
                "avatarUrl": "",
            },
            {
                "userId": "owner-1",
                "name": "负责人甲",
                "avatarUrl": "https://example.test/owner-1.png",
            },
        ])
        self.assertEqual(data["item"]["expectedCompletionDate"], "2026-10-01")
        item.refresh_from_db()
        self.assertEqual(item.executor_users, data["item"]["executorUsers"])
        update_history = item.history_entries.get(action=FeedbackHistory.ACTION_UPDATE)
        self.assertEqual(update_history.after_values["executorNames"], "负责人乙、负责人甲")

        stale_payload = {**payload, "title": "不应保存", "orgRevision": "6"}
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            response = views.feedback_item(
                self.request("patch", f"/api/feedback/items/{item.pk}", stale_payload),
                item.pk,
            )
        self.assertEqual(response.status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.title, "更新后的标题")

    def test_assignee_is_always_first_executor_and_cannot_be_removed_by_payload(self):
        item = self.create_item(executor_users=[
            {"userId": "owner-1", "name": "负责人甲", "avatarUrl": ""},
            {"userId": "owner-2", "name": "负责人乙", "avatarUrl": ""},
        ])
        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            changed_assignee = views.feedback_item(
                self.request("patch", f"/api/feedback/items/{item.pk}", {
                    "assigneeUserId": "owner-2",
                    "orgRevision": "7",
                }),
                item.pk,
            )
        self.assertEqual(changed_assignee.status_code, 200, self.payload(changed_assignee))
        self.assertEqual(
            [executor["userId"] for executor in self.payload(changed_assignee)["item"]["executorUsers"]],
            ["owner-2"],
        )

        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            cleared = views.feedback_item(
                self.request("patch", f"/api/feedback/items/{item.pk}", {
                    "executorUserIds": [],
                    "orgRevision": "7",
                }),
                item.pk,
            )
        self.assertEqual(cleared.status_code, 200, self.payload(cleared))
        self.assertEqual(
            [executor["userId"] for executor in self.payload(cleared)["item"]["executorUsers"]],
            ["owner-2"],
        )

    def test_non_creator_is_denied_but_system_admin_can_patch_and_delete(self):
        item = self.create_item()
        payload = {"title": "管理员更新", "orgRevision": "7"}
        denied = views.feedback_item(self.request(
            "patch",
            f"/api/feedback/items/{item.pk}",
            payload,
            user_id="other-user",
            user_name="其他人",
        ), item.pk)
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.payload(denied)["code"], "ITEM_WRITE_FORBIDDEN")

        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            updated = views.feedback_item(self.request(
                "patch",
                f"/api/feedback/items/{item.pk}",
                payload,
                user_id="admin-user",
                user_name="管理员",
                system_admin=True,
            ), item.pk)
        self.assertEqual(updated.status_code, 200)
        self.assertTrue(self.payload(updated)["item"]["canDelete"])

        deleted = views.feedback_item(self.request(
            "delete",
            f"/api/feedback/items/{item.pk}",
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ), item.pk)
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(self.payload(deleted)["item"]["deleted"])
        item.refresh_from_db()
        self.assertEqual(item.deleted_by_user_id, "admin-user")

        repeated = views.feedback_item(self.request(
            "delete",
            f"/api/feedback/items/{item.pk}",
            user_id="admin-user",
            user_name="管理员",
            system_admin=True,
        ), item.pk)
        self.assertEqual(repeated.status_code, 200)
        self.assertEqual(
            views.feedback_item(self.request("get", f"/api/feedback/items/{item.pk}"), item.pk).status_code,
            404,
        )

    def test_assigned_app_admin_can_read_write_and_delete_any_item(self):
        item = self.create_item()
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="app-admin",
            target_name="应用管理员",
        )
        admin_request_options = {
            "user_id": "app-admin",
            "user_name": "应用管理员",
            "system_admin": False,
        }

        listed = views.feedback_items(self.request(
            "get",
            "/api/feedback/items",
            **admin_request_options,
        ))
        listed_item = self.payload(listed)["items"][0]
        self.assertTrue(listed_item["canEdit"])
        self.assertTrue(listed_item["canProcess"])

        with patch.object(
            views,
            "get_auth_organization_snapshot",
            side_effect=AssertionError("纯处理更新不应访问组织目录"),
        ):
            processed = views.feedback_item(self.request(
                "patch",
                f"/api/feedback/items/{item.pk}",
                {
                    "isProcessed": True,
                    "processingResultHtml": "<p>应用管理员处理完成</p>",
                },
                **admin_request_options,
            ), item.pk)
        self.assertEqual(processed.status_code, 400)
        self.assertEqual(self.payload(processed)["code"], "INVALID_FEEDBACK_ITEM")

        with patch.object(views, "get_auth_organization_snapshot", return_value=self.snapshot()):
            updated = views.feedback_item(self.request(
                "patch",
                f"/api/feedback/items/{item.pk}",
                {"title": "应用管理员更新", "orgRevision": "7"},
                **admin_request_options,
            ), item.pk)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(self.payload(updated)["item"]["title"], "应用管理员更新")

        deleted = views.feedback_item(self.request(
            "delete",
            f"/api/feedback/items/{item.pk}",
            **admin_request_options,
        ), item.pk)
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(self.payload(deleted)["item"]["deleted"])

    def test_employee_directory_rejects_oversized_search(self):
        search = patch.object(views, "search_auth_employees")
        with search as mocked_search:
            response = views.employee_directory(self.request(
                "get",
                "/api/feedback/directory/employees",
                params={"keyword": "x" * 101},
            ))
            mocked_search.assert_not_called()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.payload(response)["code"], "INVALID_DIRECTORY_QUERY")

    def test_employee_directory_defaults_non_positive_pagination(self):
        with patch.object(
            views,
            "search_auth_employees",
            return_value=([], 0, 7),
        ) as mocked_search:
            response = views.employee_directory(self.request(
                "get",
                "/api/feedback/directory/employees",
                params={"limit": 0, "offset": -3},
            ))
        mocked_search.assert_called_once_with("", limit=20, offset=0)
        self.assertEqual(self.payload(response)["limit"], 20)
        self.assertEqual(self.payload(response)["offset"], 0)

    def test_employee_directory_maps_internal_auth_denials_to_service_unavailable(self):
        for upstream_status in (401, 403):
            with self.subTest(upstream_status=upstream_status), patch.object(
                views,
                "search_auth_employees",
                side_effect=AuthOrgClientError("Auth 内部接口拒绝请求", upstream_status),
            ):
                response = views.employee_directory(self.request(
                    "get",
                    "/api/feedback/directory/employees",
                ))
            self.assertEqual(response.status_code, 503)
            self.assertEqual(self.payload(response)["code"], "AUTH_ORG_UNAVAILABLE")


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
        permission: str = AppPermissionRule.PERMISSION_ADMIN,
        scope_type: str = AppPermissionRule.SCOPE_EMPLOYEE,
        target_id: str = "user-1",
        target_name: str = "管理员甲",
    ) -> AppPermissionRule:
        return AppPermissionRule.objects.create(
            permission=permission,
            scope_type=scope_type,
            target_id=target_id,
            target_name=target_name,
        )

    def test_session_exposes_system_and_assigned_admin_permissions(self):
        response = views.session(self.request("get", "/api/feedback/session/"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canUseApp"])
        self.assertTrue(self.payload(response)["canManageApp"])

        self.create_rule()
        response = views.session(self.request(
            "get",
            "/api/feedback/session/",
            user_id="user-1",
            system_admin=False,
        ))
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canUseApp"])
        self.assertTrue(self.payload(response)["canManageApp"])

        self.create_rule(
            permission=AppPermissionRule.PERMISSION_USER,
            target_id="user-2",
            target_name="成员乙",
        )
        response = views.session(self.request(
            "get",
            "/api/feedback/session/",
            user_id="user-2",
            system_admin=False,
        ))
        self.assertEqual(self.payload(response)["appPermission"], "user")
        self.assertTrue(self.payload(response)["canUseApp"])
        self.assertFalse(self.payload(response)["canManageApp"])

    def test_proxy_does_not_inherit_system_admin_but_can_use_assigned_permission(self):
        request = self.request(
            "get",
            "/api/feedback/session/",
            user_id="user-1",
            system_admin=False,
            proxy=True,
        )
        response = views.session(request)
        self.assertEqual(self.payload(response)["appPermission"], "")
        self.assertFalse(self.payload(response)["canUseApp"])
        self.assertFalse(self.payload(response)["canManageApp"])

        self.create_rule()
        response = views.session(request)
        self.assertEqual(self.payload(response)["appPermission"], "admin")
        self.assertTrue(self.payload(response)["canUseApp"])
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

    def test_admin_priority_and_exclusions_are_independent_per_permission(self):
        self.create_rule(target_id="user-2", target_name="成员乙")
        self.create_rule(
            permission=AppPermissionRule.PERMISSION_USER,
            target_id="user-2",
            target_name="成员乙",
        )
        self.create_rule(
            permission=AppPermissionRule.PERMISSION_USER,
            scope_type=AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
            target_id="user-2",
            target_name="成员乙",
        )
        self.assertEqual(permissions.get_user_app_permission("user-2"), "admin")

        AppPermissionRule.objects.all().delete()
        self.create_rule(
            scope_type=AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
            target_id="user-2",
            target_name="成员乙",
        )
        self.create_rule(
            permission=AppPermissionRule.PERMISSION_USER,
            target_id="user-2",
            target_name="成员乙",
        )
        self.assertEqual(permissions.get_user_app_permission("user-2"), "user")

        self.create_rule(
            permission=AppPermissionRule.PERMISSION_USER,
            scope_type=AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE,
            target_id="user-2",
            target_name="成员乙",
        )
        self.assertEqual(permissions.get_user_app_permission("user-2"), "")

    def test_regular_user_cannot_read_or_write_permission_configuration(self):
        self.create_rule(
            permission=AppPermissionRule.PERMISSION_USER,
            target_id="regular",
            target_name="普通用户",
        )
        requests = [
            (views.permissions_collection, self.request(
                "get",
                "/api/feedback/permissions",
                user_id="regular",
                system_admin=False,
            )),
            (views.permissions_collection, self.request(
                "post",
                "/api/feedback/permissions",
                {"items": [], "revision": "1", "orgRevision": "1"},
                user_id="regular",
                system_admin=False,
            )),
            (views.permission_directory, self.request(
                "get",
                "/api/feedback/permissions/directory",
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
            "/api/feedback/permissions",
        ))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.payload(response), {"items": [], "revision": "1"})

        self.create_rule()
        response = views.permissions_collection(self.request(
            "get",
            "/api/feedback/permissions",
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
                "/api/feedback/permissions/directory",
            ))

        self.assertEqual(response.status_code, 200)
        data = self.payload(response)
        self.assertEqual(data["directorySource"], "auth")
        self.assertEqual(data["orgRevision"], 11)
        self.assertEqual(data["roles"], [])
        self.assertEqual(data["departments"][0]["deptId"], 1)
        self.assertEqual(data["departments"][0]["children"][0]["deptId"], 2)
        self.assertEqual([item["userId"] for item in data["employees"]], ["user-1", "user-2"])

    def test_post_atomically_replaces_rules_and_advances_revision(self):
        AppConfigurationRevision.objects.create(key="permissions", revision=1)
        request = self.request(
            "post",
            "/api/feedback/permissions",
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

    def test_post_accepts_user_rules_and_serializes_permission_label(self):
        request = self.request(
            "post",
            "/api/feedback/permissions",
            {
                "revision": "1",
                "orgRevision": "11",
                "items": [
                    {
                        "permission": "admin",
                        "scopeType": "employee",
                        "targetId": "user-1",
                    },
                    {
                        "permission": "user",
                        "scopeType": "employee",
                        "targetId": "user-1",
                    },
                ],
            },
        )
        with patch.object(
            views,
            "get_auth_organization_snapshot",
            return_value=(self.departments, self.employees, 11),
        ):
            response = views.permissions_collection(request)

        self.assertEqual(response.status_code, 200, self.payload(response))
        items_by_permission = {
            item["permission"]: item
            for item in self.payload(response)["items"]
        }
        self.assertEqual(set(items_by_permission), {"admin", "user"})
        self.assertEqual(items_by_permission["admin"]["permissionLabel"], "管理员权限")
        self.assertEqual(items_by_permission["user"]["permissionLabel"], "普通用户权限")
        self.assertEqual(permissions.get_user_app_permission("user-1"), "admin")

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
                    "/api/feedback/permissions",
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
            [{"permission": "viewer", "scopeType": "employee", "targetId": "user-2"}],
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
                    "/api/feedback/permissions",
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
                "/api/feedback/permissions/directory",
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
                "/api/feedback/session/",
                user_id="user-2",
                system_admin=False,
            ))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.payload(response)["canManageApp"])
        self.assertFalse(self.payload(response)["canUseApp"])
        self.assertEqual(self.payload(response)["appPermission"], "")


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row-lock regression requires PostgreSQL")
class FeedbackProcessPostgresTests(TransactionTestCase):
    def test_simultaneous_accepts_record_only_the_first_acceptance(self):
        item = FeedbackItem.objects.create(
            title="并发接受任务", detail_html="<p>详情</p>", detail_text="详情",
            assignee_user_id="owner-1", assignee_name="负责人",
            creator_user_id="creator-1", creator_name="发起人",
        )
        barrier = Barrier(2)

        def accept():
            close_old_connections()
            try:
                request = RequestFactory().post(
                    f"/api/feedback/items/{item.pk}/process-records",
                    data=json.dumps({"action": "accepted", "contentHtml": "", "expectedWorkflowStage": "review", "estimatedCompletionDate": "2026-12-01"}),
                    content_type="application/json",
                )
                request.auth_user_id = request.auth_actor_user_id = "owner-1"
                request.auth_user_name = request.auth_actor_name = "负责人"
                request.auth_is_proxy = False
                request.auth_can_use_system_admin = True
                barrier.wait(timeout=10)
                response = views.feedback_item_process_records(request, item.pk)
                return response.status_code, json.loads(response.content)
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(accept) for _ in range(2)]
            results = [future.result(timeout=20) for future in futures]
        self.assertEqual(sorted(status for status, _data in results), [201, 409])
        item.refresh_from_db()
        self.assertIsNotNone(item.accepted_at)
        self.assertEqual(item.workflow_stage, "processing")
        self.assertEqual(item.process_records.filter(action="accepted").count(), 1)
        for _status, data in results:
            self.assertEqual(data["item"]["acceptedAt"], item.accepted_at.isoformat())
            self.assertEqual(data["item"]["estimatedCompletionDate"], "2026-12-01")

    def test_progress_locks_only_feedback_item_with_nullable_relations(self):
        item = FeedbackItem.objects.create(
            title="PostgreSQL 锁回归",
            detail_html="<p>详情</p>",
            detail_text="详情",
            assignee_user_id="owner-1",
            assignee_name="负责人",
            creator_user_id="creator-1",
            creator_name="发起人",
        )
        request = RequestFactory().post(
            f"/api/feedback/items/{item.pk}/process-records",
            data=json.dumps({
                "action": FeedbackProcessRecord.ACTION_PROGRESS,
                "contentHtml": "<p>参与补充</p>",
                "expectedWorkflowStage": item.workflow_stage,
            }, ensure_ascii=False),
            content_type="application/json",
        )
        request.auth_user_id = "creator-1"
        request.auth_user_name = "发起人"
        request.auth_actor_user_id = "creator-1"
        request.auth_actor_name = "发起人"
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = True

        response = views.feedback_item_process_records(request, item.pk)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            FeedbackProcessRecord.objects.get(item=item).action,
            FeedbackProcessRecord.ACTION_PROGRESS,
        )


@skipUnless(connection.vendor == "postgresql", "row-lock regression requires PostgreSQL")
class AppPermissionConcurrencyTests(TransactionTestCase):
    def request(self, method: str, payload: dict | None = None):
        factory = RequestFactory()
        if method == "get":
            request = factory.get("/api/feedback/permissions")
        else:
            request = factory.post(
                "/api/feedback/permissions",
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
                close_old_connections()

        def run_post():
            close_old_connections()
            try:
                responses["post"] = views.permissions_collection(self.request("post", post_payload))
            except BaseException as exc:
                errors.append(exc)
            finally:
                post_done.set()
                close_old_connections()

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
    def test_employee_search_uses_auth_search_contract(self):
        employees = [{"userId": "owner-1", "name": "负责人甲"}]
        with patch.object(org_client, "_post", return_value={
            "ok": True,
            "orgRevision": 14,
            "total": 8,
            "items": employees,
        }) as post:
            result = org_client.search_auth_employees("FZR", limit=5, offset=10)

        self.assertEqual(result, (employees, 8, 14))
        post.assert_called_once_with("users/search", {
            "keyword": "FZR",
            "limit": 5,
            "offset": 10,
            "status": "active",
            "accountStatus": "enabled",
            "includeDepartments": True,
        })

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


class FeedbackAttachmentTests(TestCase):
    """Persistence and access-contract coverage for optional video uploads."""

    def setUp(self):
        self.factory = RequestFactory()
        self.media_root = Path(tempfile.mkdtemp(prefix="feedback-attachments-"))
        self.media_override = override_settings(MEDIA_ROOT=self.media_root)
        self.media_override.enable()
        AppPermissionRule.objects.bulk_create([
            AppPermissionRule(
                permission=AppPermissionRule.PERMISSION_USER,
                scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
                target_id=user_id,
                target_name=user_id,
            )
            for user_id in ("creator-1", "owner-1", "other-user")
        ])
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_EMPLOYEE,
            target_id="admin-1",
            target_name="admin-1",
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)
        super().tearDown()

    def request(self, method, path, data=None, *, user_id="creator-1", user_name="创建人甲", params=None):
        method = method.lower()
        if method == "get":
            request = self.factory.get(path, data=params or data or {})
        elif method == "delete":
            request = self.factory.delete(path)
        else:
            request = self.factory.post(path, data=data or {})
        request.auth_user_id = user_id
        request.auth_user_name = user_name
        request.auth_actor_user_id = user_id
        request.auth_actor_name = user_name
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        return request

    def create_item(self, **overrides):
        values = {
            "title": "附件测试",
            "detail_html": "<p>视频说明</p>",
            "detail_text": "视频说明",
            "assignee_user_id": "owner-1",
            "assignee_name": "负责人甲",
            "creator_user_id": "creator-1",
            "creator_name": "创建人甲",
        }
        values.update(overrides)
        return FeedbackItem.objects.create(**values)

    def upload(self, item, name="演示.mp4", content=b"video-data", content_type="video/mp4", *, user_id="creator-1"):
        upload = SimpleUploadedFile(name, content, content_type=content_type)
        return views.feedback_item_attachments(
            self.request(
                "post",
                f"/api/feedback/items/{item.pk}/attachments",
                {"attachmentType": "video", "file": upload},
                user_id=user_id,
            ),
            item.pk,
        )

    @staticmethod
    def response_json(response):
        return json.loads(response.content.decode("utf-8"))

    def test_upload_is_returned_in_detail_and_can_be_streamed(self):
        item = self.create_item()
        response = self.upload(item)
        self.assertEqual(response.status_code, 201, self.response_json(response))
        attachment = FeedbackAttachment.objects.get(item=item)
        self.assertTrue((self.media_root / attachment.file.name).is_file())

        detail = views.feedback_item(
            self.request("get", f"/api/feedback/items/{item.pk}"),
            item.pk,
        )
        data = self.response_json(detail)["item"]
        self.assertEqual(len(data["attachments"]), 1)
        self.assertEqual(data["videoAttachment"]["originalName"], "演示.mp4")
        self.assertEqual(data["videoAttachment"]["mimeType"], "video/mp4")

        streamed = views.feedback_attachment_content(
            self.request("get", f"/api/feedback/attachments/{attachment.pk}/content"),
            attachment.pk,
        )
        self.assertEqual(streamed.status_code, 200)
        self.assertEqual(streamed["Content-Type"], "video/mp4")
        self.assertIn("inline", streamed["Content-Disposition"])
        self.assertEqual(b"".join(streamed.streaming_content), b"video-data")
        # Closing the response itself emits request_finished, which can close
        # the test runner's database connection when this is called outside a
        # Django client request.  Closing the underlying file is sufficient.
        file_to_stream = getattr(streamed, "file_to_stream", None)
        if file_to_stream is not None:
            file_to_stream.close()

    def test_upload_replaces_existing_video_and_cleans_old_file_after_commit(self):
        item = self.create_item()
        first = self.upload(item, content=b"first")
        self.assertEqual(first.status_code, 201)
        old_attachment = FeedbackAttachment.objects.get(item=item)
        old_path = self.media_root / old_attachment.file.name
        self.assertTrue(old_path.exists())

        with self.captureOnCommitCallbacks(execute=True):
            second = self.upload(item, name="第二个.webm", content=b"second", content_type="video/webm")
        self.assertEqual(second.status_code, 201, self.response_json(second))
        self.assertEqual(FeedbackAttachment.objects.filter(item=item).count(), 1)
        current = FeedbackAttachment.objects.get(item=item)
        self.assertNotEqual(current.pk, old_attachment.pk)
        self.assertFalse(old_path.exists())
        self.assertEqual(current.file.read(), b"second")
        current.file.close()

    def test_failed_replacement_cleans_new_file_and_restores_old_row(self):
        item = self.create_item()
        self.upload(item, content=b"original")
        old_attachment = FeedbackAttachment.objects.get(item=item)
        old_path = self.media_root / old_attachment.file.name

        with patch.object(FeedbackAttachment, "save", side_effect=RuntimeError("db write failed")):
            failed = self.upload(item, name="failed.mp4", content=b"replacement")
        self.assertEqual(failed.status_code, 500)
        self.assertEqual(self.response_json(failed)["code"], "ATTACHMENT_SAVE_FAILED")
        self.assertEqual(FeedbackAttachment.objects.filter(item=item).count(), 1)
        self.assertTrue(old_path.exists())
        stored_files = [path for path in self.media_root.rglob("*") if path.is_file()]
        self.assertEqual(stored_files, [old_path])

    def test_upload_rejects_invalid_video_and_non_participant_cannot_write(self):
        inferred_item = self.create_item()
        inferred = self.upload(inferred_item, content=b"inferred", content_type="")
        self.assertEqual(inferred.status_code, 201, self.response_json(inferred))
        item = self.create_item(title="附件校验")
        invalid = self.upload(item, name="说明.pdf", content=b"pdf", content_type="application/pdf")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.response_json(invalid)["code"], "ATTACHMENT_TYPE_NOT_ALLOWED")

        denied = self.upload(item, user_id="other-user")
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.response_json(denied)["code"], "ITEM_WRITE_FORBIDDEN")

        too_large = self.upload(
            item,
            content=b"x" * (views.MAX_VIDEO_ATTACHMENT_SIZE + 1),
        )
        self.assertEqual(too_large.status_code, 400)
        self.assertEqual(self.response_json(too_large)["code"], "ATTACHMENT_TOO_LARGE")

        first = SimpleUploadedFile("a.mp4", b"a", content_type="video/mp4")
        second = SimpleUploadedFile("b.mp4", b"b", content_type="video/mp4")
        multiple = views.feedback_item_attachments(
            self.request(
                "post",
                f"/api/feedback/items/{item.pk}/attachments",
                {"attachment": [first, second]},
            ),
            item.pk,
        )
        self.assertEqual(multiple.status_code, 400)
        self.assertEqual(self.response_json(multiple)["code"], "ATTACHMENT_TOO_MANY")

    def test_delete_and_purge_remove_physical_files(self):
        item = self.create_item()
        self.upload(item)
        attachment = FeedbackAttachment.objects.get(item=item)
        path = self.media_root / attachment.file.name
        with self.captureOnCommitCallbacks(execute=True):
            deleted = views.feedback_attachment_item(
                self.request("delete", f"/api/feedback/attachments/{attachment.pk}"),
                attachment.pk,
            )
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(path.exists())
        repeated = views.feedback_attachment_item(
            self.request("delete", f"/api/feedback/attachments/{attachment.pk}"),
            attachment.pk,
        )
        self.assertEqual(repeated.status_code, 200)
        self.assertFalse(self.response_json(repeated)["deleted"])

        self.upload(item, name="purge.mp4", content=b"purge")
        purge_attachment = FeedbackAttachment.objects.get(item=item)
        purge_path = self.media_root / purge_attachment.file.name
        item.deleted_at = timezone.now()
        item.save(update_fields=["deleted_at"])
        hidden = views.feedback_attachment_content(
            self.request("get", f"/api/feedback/attachments/{purge_attachment.pk}/content"),
            purge_attachment.pk,
        )
        self.assertEqual(hidden.status_code, 404)
        included = views.feedback_attachment_content(
            self.request(
                "get",
                f"/api/feedback/attachments/{purge_attachment.pk}/content",
                params={"includeDeleted": "1"},
            ),
            purge_attachment.pk,
        )
        self.assertEqual(included.status_code, 200)
        self.assertEqual(b"".join(included.streaming_content), b"purge")
        included_file = getattr(included, "file_to_stream", None)
        if included_file is not None:
            included_file.close()
        with self.captureOnCommitCallbacks(execute=True):
            purged = views.purge_feedback_item(
                self.request("delete", f"/api/feedback/items/{item.pk}/purge", user_id="admin-1"),
                item.pk,
            )
        self.assertEqual(purged.status_code, 200)
        self.assertFalse(purge_path.exists())
        self.assertFalse(FeedbackItem.objects.filter(pk=item.pk).exists())
