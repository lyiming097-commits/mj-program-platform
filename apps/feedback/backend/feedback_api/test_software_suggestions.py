import json
from unittest.mock import patch
from django.test import RequestFactory, TestCase
from django.utils import timezone
from . import suggestion_views, views
from .models import AppPermissionRule, FeedbackItem, FeedbackProcessRecord, SoftwareSuggestion


class SoftwareSuggestionTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        for user_id in ("author", "other", "owner"):
            AppPermissionRule.objects.create(permission="user", scope_type="employee", target_id=user_id)
        self.org_patch = patch.object(views, "get_auth_organization_snapshot", return_value=([], [
            {"userId": "owner", "name": "执行人", "status": "在职", "accountStatus": "启用", "departments": []}
        ], 7))
        self.org_patch.start()
        self.addCleanup(self.org_patch.stop)

    def request(self, method="get", data=None, user="author", admin=False):
        if method == "get":
            request = self.factory.get("/", data=data or {})
        else:
            request = getattr(self.factory, method)("/", data=json.dumps(data or {}), content_type="application/json")
        request.auth_user_id = user
        request.auth_user_name = user
        request.auth_actor_user_id = user
        request.auth_actor_name = user
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = admin
        return request

    def create(self, app="starter-app"):
        response = suggestion_views.suggestions(self.request("post", {"title": "改进筛选", "detail": "记录讨论内容"}), app)
        self.assertEqual(response.status_code, 201)
        return json.loads(response.content)["item"]

    def convert(self, item, **extra):
        return suggestion_views.suggestion_convert(self.request("post", {
            "revision": item["revision"], "assigneeUserId": "owner", "orgRevision": "7", **extra
        }), item["appId"], item["id"])

    def test_numbering_persists_and_lists_are_app_scoped(self):
        first = self.create()
        self.assertEqual(self.create("crm")["number"], 1)
        deleted = suggestion_views.suggestion(self.request("delete", {"revision": first["revision"]}), "starter-app", first["id"])
        self.assertEqual(deleted.status_code, 200)
        self.assertTrue(SoftwareSuggestion.objects.filter(pk=first["id"], deleted_at__isnull=False).exists())
        second = self.create()
        self.assertEqual(second["number"], 2)
        listed = json.loads(suggestion_views.suggestions(self.request(), "starter-app").content)
        self.assertEqual([item["id"] for item in listed["items"]], [second["id"]])
        self.assertEqual(FeedbackItem.objects.count(), 0)

    def test_permissions_apply_to_reads_writes_comments_and_conversion(self):
        item = self.create()
        for view, args in [(suggestion_views.suggestions, ("starter-app",)),
                           (suggestion_views.suggestion, ("starter-app", item["id"])),
                           (suggestion_views.suggestion_comment, ("starter-app", item["id"])),
                           (suggestion_views.suggestion_convert, ("starter-app", item["id"]))]:
            request = self.request("get" if view in (suggestion_views.suggestions, suggestion_views.suggestion) else "post", user="no-access")
            self.assertEqual(view(request, *args).status_code, 403)
        denied = suggestion_views.suggestion(self.request("patch", {"title": "覆盖", "detail": "覆盖", "revision": item["revision"]}, user="other"), "starter-app", item["id"])
        self.assertEqual(denied.status_code, 403)
        denied = suggestion_views.suggestion_convert(self.request("post", {"revision": "1", "assigneeUserId": "owner", "orgRevision": "7"}, user="other"), "starter-app", item["id"])
        self.assertEqual(denied.status_code, 403)
        allowed = suggestion_views.suggestion_comment(self.request("post", {"content": "需要进一步讨论"}, user="other"), "starter-app", item["id"])
        self.assertEqual(allowed.status_code, 201)
        self.assertEqual(suggestion_views.suggestion(self.request(), "crm", item["id"]).status_code, 404)

    def test_edit_conflict_preserves_original_and_keyword_filter(self):
        item = self.create()
        payload = {"title": "新的标题", "detail": "新的内容", "revision": "1"}
        first = suggestion_views.suggestion(self.request("patch", payload), "starter-app", item["id"])
        self.assertEqual(first.status_code, 200)
        stale = suggestion_views.suggestion(self.request("patch", payload), "starter-app", item["id"])
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.convert(item).status_code, 409)
        listed = json.loads(suggestion_views.suggestions(self.request(data={"keyword": "新的"}), "starter-app").content)
        self.assertEqual(listed["total"], 1)

    def test_conversion_is_idempotent_and_contains_discussion(self):
        item = self.create()
        suggestion_views.suggestion_comment(self.request("post", {"content": "<script>不要执行</script>"}), "starter-app", item["id"])
        first = self.convert(item)
        self.assertEqual(first.status_code, 201, first.content)
        second = self.convert(item)
        self.assertEqual(second.status_code, 200)
        data = json.loads(first.content)["item"]
        self.assertEqual(data["task"]["id"], json.loads(second.content)["item"]["task"]["id"])
        self.assertEqual(FeedbackItem.objects.count(), 1)
        task = FeedbackItem.objects.get()
        self.assertEqual(task.app_id, "starter-app")
        self.assertEqual(task.source_id, f"software-suggestion:{item['id']}")
        self.assertNotIn("<script>", task.detail_html)
        self.assertIn("讨论记录", task.detail_text)
        self.assertEqual(task.process_records.get().action, FeedbackProcessRecord.ACTION_CREATED)
        patch_response = suggestion_views.suggestion(self.request("patch", {"title": "改写", "detail": "改写", "revision": "2"}), "starter-app", item["id"])
        self.assertEqual(patch_response.status_code, 403)

    def test_invalid_owner_and_org_revision_create_no_task(self):
        item = self.create()
        self.assertEqual(self.convert(item, assigneeUserId="missing").status_code, 400)
        self.assertEqual(self.convert(item, orgRevision="6").status_code, 409)
        self.assertEqual(FeedbackItem.objects.count(), 0)
        self.assertIsNone(SoftwareSuggestion.objects.get(pk=item["id"]).converted_at)

    def test_converted_task_enters_owner_confirmation_and_processing_then_creator_confirmation(self):
        item = self.create()
        self.assertEqual(self.convert(item).status_code, 201)
        task = FeedbackItem.objects.get()
        def summary(user):
            response = views.feedback_task_summary(self.request(user=user))
            self.assertEqual(response.status_code, 200)
            return json.loads(response.content)
        def listed(user, params):
            response = views.feedback_items(self.request(user=user, data=params))
            self.assertEqual(response.status_code, 200, response.content)
            return [row["id"] for row in json.loads(response.content)["items"]]
        self.assertEqual(summary("owner")["awaitingConfirmationCount"], 1)
        self.assertEqual(summary("author")["awaitingConfirmationCount"], 0)
        self.assertEqual(summary("other")["awaitingConfirmationCount"], 0)
        self.assertEqual(listed("owner", {"scope": "all", "needsConfirmation": "1"}), [task.pk])
        self.assertEqual(listed("author", {"scope": "mine"}), [task.pk])
        accepted = views.feedback_item_process_records(self.request("post", {
            "action": FeedbackProcessRecord.ACTION_ACCEPTED, "contentHtml": "", "expectedWorkflowStage": "review",
        }, user="owner"), task.pk)
        self.assertEqual(accepted.status_code, 201, accepted.content)
        self.assertEqual(summary("owner")["awaitingConfirmationCount"], 0)
        self.assertEqual(summary("owner")["inProgressCount"], 1)
        self.assertEqual(listed("owner", {"scope": "assigned", "workflowState": "processing"}), [task.pk])
        completed = views.feedback_item_process_records(self.request("post", {
            "action": FeedbackProcessRecord.ACTION_COMPLETED, "contentHtml": "<p>已处理建议</p>", "expectedWorkflowStage": "processing",
        }, user="owner"), task.pk)
        self.assertEqual(completed.status_code, 201, completed.content)
        self.assertEqual(summary("owner")["inProgressCount"], 0)
        self.assertEqual(summary("author")["awaitingConfirmationCount"], 1)
        self.assertEqual(listed("author", {"scope": "all", "needsConfirmation": "1"}), [task.pk])

    def test_task_progress_completion_and_removal_appear_on_original_suggestion(self):
        item = self.create()
        self.assertEqual(self.convert(item).status_code, 201)
        task = FeedbackItem.objects.get()
        task.workflow_stage = FeedbackItem.WORKFLOW_STAGE_ARCHIVED
        task.save()
        FeedbackProcessRecord.objects.create(item=task, action=FeedbackProcessRecord.ACTION_COMPLETED,
                                             content_text="筛选功能已完成", actor_user_id="owner", actor_name="执行人")
        detail = json.loads(suggestion_views.suggestion(self.request(), "starter-app", item["id"]).content)["item"]
        self.assertEqual(detail["state"], "archived")
        self.assertEqual(detail["resultText"], "筛选功能已完成")
        filtered = json.loads(suggestion_views.suggestions(self.request(data={"state": "archived"}), "starter-app").content)
        self.assertEqual(filtered["total"], 1)
        task.deleted_at = timezone.now()
        task.save()
        self.assertEqual(json.loads(suggestion_views.suggestion(self.request(), "starter-app", item["id"]).content)["item"]["state"], "unavailable")
        task.delete()
        self.assertEqual(self.convert(item).status_code, 200)
        self.assertEqual(FeedbackItem.objects.count(), 0)
        self.assertIsNotNone(SoftwareSuggestion.objects.get(pk=item["id"]).converted_at)

    def test_soft_delete_permissions_conflict_idempotency_and_proxy_audit(self):
        item = self.create()
        for user in ("other", "no-access"):
            self.assertEqual(suggestion_views.suggestion(self.request("delete", {"revision": "1"}, user=user), "starter-app", item["id"]).status_code, 403)
        self.assertEqual(suggestion_views.suggestion(self.request("delete", {"revision": "1"}), "crm", item["id"]).status_code, 404)
        self.assertEqual(suggestion_views.suggestion(self.request("delete", {"revision": "0"}), "starter-app", item["id"]).status_code, 409)
        self.assertIsNone(SoftwareSuggestion.objects.get(pk=item["id"]).deleted_at)
        request = self.request("delete", {"revision": "1"}, user="other", admin=True)
        request.auth_actor_user_id = "proxy-operator"
        request.auth_actor_name = "代理操作者"
        request.auth_is_proxy = True
        self.assertEqual(suggestion_views.suggestion(request, "starter-app", item["id"]).status_code, 200)
        row = SoftwareSuggestion.objects.get(pk=item["id"])
        self.assertEqual((row.deleted_by_user_id, row.deleted_actor_user_id), ("other", "proxy-operator"))
        self.assertEqual(row.revision, 2)
        self.assertEqual(suggestion_views.suggestion(self.request("delete", {"revision": "1"}), "starter-app", item["id"]).status_code, 200)
        self.assertEqual(suggestion_views.suggestion(self.request("delete", {"revision": "1"}, user="other"), "starter-app", item["id"]).status_code, 403)
        row.refresh_from_db()
        self.assertEqual(row.deleted_actor_name, "代理操作者")
        self.assertEqual(row.revision, 2)

    def test_deleted_suggestion_is_hidden_and_rejects_all_other_operations(self):
        item = self.create()
        suggestion_views.suggestion_comment(self.request("post", {"content": "新讨论"}, user="other"), "starter-app", item["id"])
        self.assertEqual(json.loads(suggestion_views.suggestion_summary(self.request(), "starter-app").content)["unreadCount"], 1)
        self.assertEqual(suggestion_views.suggestion(self.request("delete", {"revision": item["revision"]}), "starter-app", item["id"]).status_code, 200)
        for scope in ("all", "mine", "following", "unread"):
            data = json.loads(suggestion_views.suggestions(self.request(data={"view": scope}), "starter-app").content)
            self.assertEqual((data["items"], data["total"], data["unreadCount"]), ([], 0, 0))
        self.assertEqual(json.loads(suggestion_views.suggestion_summary(self.request(), "starter-app").content), {"unreadCount": 0, "items": []})
        for view, method, payload in (
            (suggestion_views.suggestion, "get", {}),
            (suggestion_views.suggestion, "patch", {"revision": "2", "title": "修改", "detail": "说明"}),
            (suggestion_views.suggestion_comment, "post", {"content": "追加"}),
            (suggestion_views.suggestion_follow, "post", {"follow": True}),
            (suggestion_views.suggestion_read, "post", {"activityVersion": "1"}),
            (suggestion_views.suggestion_attachments, "delete", {"revision": "2"}),
            (suggestion_views.suggestion_convert, "post", {"revision": "2", "assigneeUserId": "owner", "orgRevision": "7"}),
        ):
            with self.subTest(view=view.__name__, method=method):
                self.assertEqual(view(self.request(method, payload), "starter-app", item["id"]).status_code, 404)
        row = SoftwareSuggestion.objects.get(pk=item["id"])
        self.assertEqual((row.title, row.comments.count(), row.follows.count()), (item["title"], 1, 2))
        self.assertEqual(FeedbackItem.objects.count(), 0)


from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row locks required")
class SoftwareSuggestionConcurrencyTests(TransactionTestCase):
    def parallel(self, action):
        barrier = Barrier(2)
        def call():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return action()
            finally:
                connections.close_all()
        with patch.object(views, "_ensure_app_access", return_value=None), \
             patch.object(views, "_request_can_manage_app", return_value=False), \
             patch.object(views, "get_auth_organization_snapshot", return_value=([], [
                 {"userId": "owner", "name": "执行人", "status": "在职", "accountStatus": "启用", "departments": []}
             ], 7)), ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(call) for _ in range(2)]
            return [future.result(timeout=15) for future in futures]

    def request(self, data):
        request = RequestFactory().post("/", data=json.dumps(data), content_type="application/json")
        request.auth_user_id = "author"
        request.auth_user_name = "提出人"
        request.auth_actor_user_id = "author"
        request.auth_actor_name = "提出人"
        return request

    def test_concurrent_first_suggestions_receive_distinct_numbers(self):
        responses = self.parallel(lambda: suggestion_views.suggestions(self.request({"title": "并发建议", "detail": "并发提交"}), "starter-app"))
        self.assertEqual([response.status_code for response in responses], [201, 201])
        self.assertEqual(sorted(SoftwareSuggestion.objects.values_list("number", flat=True)), [1, 2])

    def test_concurrent_conversion_creates_exactly_one_task(self):
        item = SoftwareSuggestion.objects.create(app_id="starter-app", number=1, title="并发转任务", detail="建议说明", creator_user_id="author", creator_name="提出人")
        responses = self.parallel(lambda: suggestion_views.suggestion_convert(self.request({"revision": "1", "assigneeUserId": "owner", "orgRevision": "7"}), "starter-app", item.pk))
        self.assertEqual(sorted(response.status_code for response in responses), [200, 201])
        self.assertEqual(FeedbackItem.objects.count(), 1)
        self.assertEqual(len({json.loads(response.content)["item"]["task"]["id"] for response in responses}), 1)

    def test_concurrent_delete_is_idempotent(self):
        item = SoftwareSuggestion.objects.create(app_id="starter-app", number=1, title="并发删除", detail="说明", creator_user_id="author", creator_name="提出人")
        def remove():
            request = self.request({"revision": "1"})
            request.method = "DELETE"
            return suggestion_views.suggestion(request, "starter-app", item.pk)
        responses = self.parallel(remove)
        self.assertEqual([response.status_code for response in responses], [200, 200])
        item.refresh_from_db()
        self.assertIsNotNone(item.deleted_at)
        self.assertEqual(item.revision, 2)


import tempfile
from pathlib import Path
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from .models import FeedbackAttachment, FeedbackCategory, SoftwareSuggestionAttachment, SoftwareSuggestionFollow


class SoftwareSuggestionContentTests(TestCase):
    request = SoftwareSuggestionTests.request
    create = SoftwareSuggestionTests.create
    convert = SoftwareSuggestionTests.convert

    def setUp(self):
        SoftwareSuggestionTests.setUp(self)
        self.media = tempfile.TemporaryDirectory(prefix="suggestion-tests-")
        self.addCleanup(self.media.cleanup)
        settings = override_settings(MEDIA_ROOT=self.media.name)
        settings.enable()
        self.addCleanup(settings.disable)

    def upload(self, item, *, user="author", name="demo.mp4", content=b"video", revision=None):
        request = self.factory.post("/", {"file": SimpleUploadedFile(name, content, "video/mp4"),
                                          "revision": revision or item["revision"], "attachmentType": "video"})
        request.auth_user_id = user
        request.auth_user_name = user
        request.auth_actor_user_id = user
        request.auth_is_proxy = False
        request.auth_can_use_system_admin = False
        return suggestion_views.suggestion_attachments(request, item["appId"], item["id"])

    def detail(self, item, user="author"):
        return json.loads(suggestion_views.suggestion(self.request(user=user), item["appId"], item["id"]).content)["item"]

    def test_rich_content_has_no_category_or_stage(self):
        category = FeedbackCategory.objects.create(name="界面优化")
        image = "data:image/png;base64,aGVsbG8="
        response = suggestion_views.suggestions(self.request("post", {"title": "插图",
            "detailHtml": f'<p><b>说明</b><img src="{image}" onerror="alert(1)"><script>alert(1)</script></p>',
            "categoryId": str(category.pk)}), "starter-app")
        self.assertEqual(response.status_code, 201, response.content)
        item = json.loads(response.content)["item"]
        self.assertIn("<b>说明</b>", item["detailHtml"])
        self.assertIn(image, item["detailHtml"])
        self.assertNotIn("onerror", item["detailHtml"])
        self.assertNotIn("<script>", item["detailHtml"])
        self.assertNotIn("categoryId", item)
        self.assertNotIn("categoryName", item)
        self.assertIsNone(SoftwareSuggestion.objects.get().category_id)
        # Old stored category values are preserved but do not affect APIs or conversion.
        SoftwareSuggestion.objects.filter(pk=item["id"]).update(category=category)
        listed = json.loads(suggestion_views.suggestions(self.request(data={"categoryId": "invalid"}), "starter-app").content)
        self.assertEqual(listed["total"], 1)
        self.assertNotIn("categoryId", listed["items"][0])
        self.assertEqual(self.convert(item).status_code, 201)
        self.assertIsNone(FeedbackItem.objects.get().category_id)
        self.assertIn(image, FeedbackItem.objects.get().detail_html)
        invalid = suggestion_views.suggestions(self.request("post", {"title": "有阶段", "detail": "说明", "status": "deferred"}), "starter-app")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(views.feedback_category(self.request("delete", admin=True), category.pk).status_code, 200)
        self.assertIsNone(SoftwareSuggestion.objects.get().category_id)

    def test_legacy_plain_text_is_escaped_when_viewed(self):
        item = self.create()
        SoftwareSuggestion.objects.filter(pk=item["id"]).update(detail="<img src=x onerror=x>\n旧内容", detail_html="")
        self.assertIn("&lt;img", self.detail(item)["detailHtml"])

    def test_unread_counts_actor_following_stale_read_and_unfollow(self):
        item = self.create()
        self.assertTrue(item["isFollowed"])
        self.assertFalse(item["followUnread"])
        comment = suggestion_views.suggestion_comment(self.request("post", {"contentHtml": "<b>新意见</b>"}, user="other"), "starter-app", item["id"])
        self.assertEqual(comment.status_code, 201)
        self.assertFalse(json.loads(comment.content)["item"]["followUnread"])
        self.assertTrue(self.detail(item)["followUnread"])
        summary = json.loads(suggestion_views.suggestion_summary(self.request(), "starter-app").content)
        self.assertEqual(summary["unreadCount"], 1)
        self.assertEqual(json.loads(suggestion_views.suggestion_summary(self.request(), "crm").content)["unreadCount"], 0)
        self.assertEqual(json.loads(suggestion_views.suggestions(self.request(data={"view": "unread"}), "starter-app").content)["total"], 1)
        stale = suggestion_views.suggestion_read(self.request("post", {"activityVersion": "1"}), "starter-app", item["id"])
        self.assertTrue(json.loads(stale.content)["item"]["followUnread"])
        current = self.detail(item)
        read = suggestion_views.suggestion_read(self.request("post", {"activityVersion": current["activityVersion"]}), "starter-app", item["id"])
        self.assertFalse(json.loads(read.content)["item"]["followUnread"])
        future = suggestion_views.suggestion_read(self.request("post", {"activityVersion": "999"}), "starter-app", item["id"])
        self.assertEqual(future.status_code, 409)
        suggestion_views.suggestion_follow(self.request("post", {"follow": False}), "starter-app", item["id"])
        suggestion_views.suggestion_comment(self.request("post", {"content": "新讨论"}, user="other"), "starter-app", item["id"])
        self.assertFalse(self.detail(item)["followUnread"])
        self.assertFalse(self.detail(item)["isFollowed"])

    def test_task_updates_remain_unread_until_observed_version_is_read(self):
        item = self.create()
        self.assertEqual(self.convert(item).status_code, 201)
        original = self.detail(item)
        task = FeedbackItem.objects.get()
        task.workflow_stage = "archived"
        task.save()
        self.assertTrue(self.detail(item)["followUnread"])
        self.assertEqual(json.loads(suggestion_views.suggestion_summary(self.request(), "starter-app").content)["unreadCount"], 1)
        stale = suggestion_views.suggestion_read(self.request("post", {"activityVersion": original["activityVersion"], "taskUpdatedAt": original["taskUpdatedAt"]}), "starter-app", item["id"])
        self.assertTrue(json.loads(stale.content)["item"]["followUnread"])
        current = self.detail(item)
        read = suggestion_views.suggestion_read(self.request("post", {"activityVersion": current["activityVersion"], "taskUpdatedAt": current["taskUpdatedAt"]}), "starter-app", item["id"])
        self.assertFalse(json.loads(read.content)["item"]["followUnread"])

    def test_video_permissions_version_replacement_download_and_conversion(self):
        item = self.create()
        self.assertEqual(self.upload(item, user="other").status_code, 403)
        self.assertEqual(self.upload(item, name="bad.html").status_code, 400)
        self.assertEqual(self.upload(item, revision="0").status_code, 409)
        uploaded = self.upload(item)
        self.assertEqual(uploaded.status_code, 201, uploaded.content)
        item = json.loads(uploaded.content)["item"]
        original = SoftwareSuggestionAttachment.objects.get()
        first_file = original.file.name
        with self.captureOnCommitCallbacks(execute=True):
            replacement = self.upload(item, content=b"replacement")
        item = json.loads(replacement.content)["item"]
        self.assertFalse(Path(self.media.name, first_file).exists())
        self.assertEqual(SoftwareSuggestionAttachment.objects.count(), 1)
        attachment = SoftwareSuggestionAttachment.objects.get()
        download = suggestion_views.suggestion_attachment_content(self.request(data={"download": "1"}), "starter-app", attachment.pk)
        self.assertEqual(b"".join(download.streaming_content), b"replacement")
        self.assertEqual(suggestion_views.suggestion_attachment_content(self.request(user="no-access"), "starter-app", attachment.pk).status_code, 403)
        self.assertEqual(suggestion_views.suggestion_attachment_content(self.request(), "crm", attachment.pk).status_code, 404)
        self.assertEqual(self.convert(item).status_code, 201)
        task_attachment = FeedbackAttachment.objects.get()
        self.assertNotEqual(task_attachment.file.name, attachment.file.name)
        self.assertEqual(task_attachment.file.read(), b"replacement")
        task_attachment.file.close()
        self.assertEqual(self.upload(self.detail(item)).status_code, 403)
        # Each side owns its storage object independently.
        task_attachment.file.delete(save=False)
        self.assertTrue(Path(self.media.name, attachment.file.name).exists())
        download.close()

    def test_failed_attachment_database_write_preserves_existing_file_and_revision(self):
        item = json.loads(self.upload(self.create()).content)["item"]
        original = SoftwareSuggestionAttachment.objects.get()
        files = set(Path(self.media.name).rglob("*.mp4"))
        with patch.object(SoftwareSuggestionAttachment, "save", side_effect=RuntimeError("test write failed")):
            self.assertEqual(self.upload(item, content=b"replacement").status_code, 500)
        self.assertEqual(SoftwareSuggestionAttachment.objects.get().pk, original.pk)
        self.assertEqual(self.detail(item)["revision"], item["revision"])
        self.assertEqual(set(Path(self.media.name).rglob("*.mp4")), files)

    def test_failed_video_copy_rolls_back_conversion_without_losing_suggestion(self):
        item = json.loads(self.upload(self.create()).content)["item"]
        with patch.object(FeedbackAttachment, "save", side_effect=RuntimeError("test copy failed")):
            self.assertEqual(self.convert(item).status_code, 500)
        self.assertEqual(FeedbackItem.objects.count(), 0)
        self.assertIsNone(SoftwareSuggestion.objects.get().converted_at)
        self.assertEqual(SoftwareSuggestionAttachment.objects.count(), 1)
        self.assertEqual(len(list(Path(self.media.name).rglob("*.mp4"))), 1)
        self.assertEqual(self.convert(item).status_code, 201)

    def test_soft_delete_retains_suggestion_video_and_independent_task(self):
        item = json.loads(self.upload(self.create()).content)["item"]
        suggestion_views.suggestion_comment(self.request("post", {"content": "保留讨论"}), "starter-app", item["id"])
        self.assertEqual(self.convert(item).status_code, 201)
        item = self.detail(item)
        self.assertTrue(item["canDelete"])
        source = SoftwareSuggestionAttachment.objects.get()
        task = FeedbackItem.objects.get()
        task_video = FeedbackAttachment.objects.get()
        self.assertEqual(suggestion_views.suggestion(self.request("delete", {"revision": item["revision"]}), "starter-app", item["id"]).status_code, 200)
        self.assertEqual(self.upload(item).status_code, 404)
        self.assertEqual(suggestion_views.suggestion_attachment_content(self.request(), "starter-app", source.pk).status_code, 404)
        self.assertEqual(suggestion_views.suggestion_attachment_content(self.request(data={"download": "1"}), "starter-app", source.pk).status_code, 404)
        row = SoftwareSuggestion.objects.get(pk=item["id"])
        self.assertEqual((row.task_id, row.comments.count(), row.attachments.count()), (task.pk, 1, 1))
        task.refresh_from_db()
        self.assertIsNone(task.deleted_at)
        self.assertEqual(FeedbackAttachment.objects.count(), 1)
        self.assertTrue(Path(self.media.name, source.file.name).exists())
        self.assertTrue(Path(self.media.name, task_video.file.name).exists())


from django.db.migrations.executor import MigrationExecutor


class SoftwareSuggestionMigrationTests(TransactionTestCase):
    def test_existing_numbers_plain_content_comments_and_subscriptions_survive_upgrade(self):
        before = [('feedback_api', '0025_softwaresuggestioncounter_softwaresuggestion_and_more')]
        after = [('feedback_api', '0027_suggestion_soft_delete')]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        executor.migrate(before)
        try:
            old_apps = executor.loader.project_state(before).apps
            suggestion = old_apps.get_model('feedback_api', 'SoftwareSuggestion').objects.create(
                app_id='starter-app', number=1, title='旧建议', detail='<示例>\n保留说明', creator_user_id='author', creator_name='提出人')
            old_apps.get_model('feedback_api', 'SoftwareSuggestionComment').objects.create(
                suggestion=suggestion, content='<旧讨论>', creator_user_id='other', creator_name='讨论人')
            old_apps.get_model('feedback_api', 'SoftwareSuggestionCounter').objects.create(app_id='starter-app', next_number=2)
            executor = MigrationExecutor(connection)
            executor.migrate(after)
            new_apps = executor.loader.project_state(after).apps
            updated = new_apps.get_model('feedback_api', 'SoftwareSuggestion').objects.get(pk=suggestion.pk)
            self.assertEqual(updated.number, 1)
            self.assertEqual(updated.detail, '<示例>\n保留说明')
            self.assertEqual(updated.detail_html, '<p>&lt;示例&gt;<br>保留说明</p>')
            self.assertIsNone(updated.deleted_at)
            self.assertEqual(new_apps.get_model('feedback_api', 'SoftwareSuggestionCounter').objects.get().next_number, 2)
            self.assertEqual(new_apps.get_model('feedback_api', 'SoftwareSuggestionComment').objects.get().content_html, '<p>&lt;旧讨论&gt;</p>')
            follows = new_apps.get_model('feedback_api', 'SoftwareSuggestionFollow').objects.all()
            self.assertEqual(set(follows.values_list('user_id', flat=True)), {'author', 'other'})
            self.assertTrue(all(follow.read_version == 1 for follow in follows))
        finally:
            MigrationExecutor(connection).migrate(latest)
