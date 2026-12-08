import json
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile, TemporaryUploadedFile
from django.http import QueryDict
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from django.utils.datastructures import MultiValueDict

from . import video_uploads, views
from .models import AppPermissionRule, FeedbackAttachment, FeedbackItem, FeedbackNotification, FeedbackVideoUpload


class VideoUploadTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.media = Path(tempfile.mkdtemp(prefix="feedback-video-test-"))
        self.override = override_settings(MEDIA_ROOT=self.media)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.addCleanup(shutil.rmtree, self.media, True)
        for user in ("creator", "other"):
            AppPermissionRule.objects.create(permission="user", scope_type="employee", target_id=user, target_name=user)

    def request(self, method="post", data=None, *, user="creator", actor=None):
        request = getattr(self.factory, method)("/api/feedback/video-uploads", data=data or {}, content_type="application/json")
        request.auth_user_id = user
        request.auth_user_name = user
        request.auth_actor_user_id = actor or user
        request.auth_can_use_system_admin = False
        request.auth_is_proxy = actor is not None and actor != user
        return request

    def stage(self, *, size=32, name="演示.mp4", mime="video/mp4", user="creator"):
        # Stream a sparse disk file through Django storage, without constructing
        # a 200 MB multipart body in the test runner's memory.
        with TemporaryUploadedFile(name, mime, size, None) as file:
            file.file.truncate(size)
            file.file.seek(0)
            request = self.request(user=user)
            request._files = MultiValueDict({"file": [file]})
            request._post = QueryDict()
            return video_uploads.video_uploads(request)

    def item(self):
        return FeedbackItem.objects.create(title="视频", creator_user_id="creator", assignee_user_id="creator")

    def bind(self, upload_id, item, **identity):
        return views.feedback_item_attachments(self.request(data={"uploadId": str(upload_id)}, **identity), item.pk)

    def test_upload_at_200_mb_streams_and_larger_is_rejected(self):
        response = self.stage(size=200 * 1024 * 1024)
        self.assertEqual(response.status_code, 201)
        upload = FeedbackVideoUpload.objects.get()
        self.assertEqual(upload.file.size, 200 * 1024 * 1024)
        rejected = self.stage(size=200 * 1024 * 1024 + 1)
        self.assertEqual(json.loads(rejected.content)["code"], "ATTACHMENT_TOO_LARGE")
        self.assertEqual(FeedbackVideoUpload.objects.count(), 1)

    def test_staging_does_not_create_item_attachment_or_notification(self):
        response = self.stage(size=21 * 1024 * 1024)
        self.assertEqual(response.status_code, 201)
        self.assertFalse(FeedbackItem.objects.exists())
        self.assertFalse(FeedbackAttachment.objects.exists())
        self.assertFalse(FeedbackNotification.objects.exists())

    def test_type_empty_and_multiple_files_rejected(self):
        for kwargs in ({"size": 0}, {"name": "a.pdf", "mime": "application/pdf"}, {"mime": "image/png"}):
            self.assertEqual(self.stage(**kwargs).status_code, 400)
        request = self.request()
        request._files = MultiValueDict({"file": [SimpleUploadedFile("a.mp4", b"a"), SimpleUploadedFile("b.mp4", b"b")]})
        request._post = QueryDict()
        self.assertEqual(video_uploads.video_uploads(request).status_code, 400)
        self.assertFalse(FeedbackVideoUpload.objects.exists())

    def test_owner_actor_and_app_access_checked(self):
        self.stage()
        upload = FeedbackVideoUpload.objects.get()
        item = self.item()
        self.assertEqual(self.bind(upload.pk, item, user="other").status_code, 403)
        self.assertEqual(self.bind(upload.pk, item, actor="other").status_code, 404)
        self.assertEqual(video_uploads.video_upload(self.request("delete", user="other"), upload.pk).status_code, 404)
        self.assertEqual(self.stage(user="denied").status_code, 403)
        self.assertFalse(FeedbackAttachment.objects.exists())

    def test_binding_reuses_file_and_response_loss_retry_is_idempotent(self):
        self.stage()
        upload = FeedbackVideoUpload.objects.get()
        item = self.item()
        first = self.bind(upload.pk, item)
        self.assertEqual(first.status_code, 201)
        second = self.bind(upload.pk, item)
        self.assertEqual(json.loads(first.content)["item"]["id"], json.loads(second.content)["item"]["id"])
        attachment = FeedbackAttachment.objects.get()
        self.assertEqual(attachment.file.name, upload.file.name)
        self.assertEqual(len(list(self.media.rglob("*.mp4"))), 1)
        other_item = self.item()
        self.assertEqual(self.bind(upload.pk, other_item).status_code, 409)

    def test_replacement_only_occurs_on_binding_and_cleans_old_file_after_commit(self):
        self.stage()
        first = FeedbackVideoUpload.objects.get()
        item = self.item()
        self.bind(first.pk, item)
        self.stage(name="new.mp4")
        second = FeedbackVideoUpload.objects.exclude(pk=first.pk).get()
        self.assertEqual(FeedbackAttachment.objects.get().file.name, first.file.name)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.bind(second.pk, item)
            self.assertEqual(response.status_code, 201)
            self.assertTrue(first.file.storage.exists(first.file.name))
        self.assertFalse(first.file.storage.exists(first.file.name))
        self.assertTrue(second.file.storage.exists(second.file.name))

    def test_binding_rollback_keeps_original_and_staged_file(self):
        self.stage()
        first = FeedbackVideoUpload.objects.get()
        item = self.item()
        self.bind(first.pk, item)
        self.stage()
        second = FeedbackVideoUpload.objects.exclude(pk=first.pk).get()
        with patch.object(video_uploads, "enqueue_notification", side_effect=RuntimeError("rollback")):
            with self.assertRaises(RuntimeError):
                self.bind(second.pk, item)
        self.assertEqual(FeedbackAttachment.objects.get().file.name, first.file.name)
        second.refresh_from_db()
        self.assertIsNone(second.consumed_at)
        self.assertTrue(second.file.storage.exists(second.file.name))

    def test_expired_missing_and_deleted_item_are_not_bound(self):
        self.stage()
        upload = FeedbackVideoUpload.objects.get()
        item = self.item()
        FeedbackVideoUpload.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(json.loads(self.bind(upload.pk, item).content)["code"], "VIDEO_UPLOAD_EXPIRED")
        FeedbackVideoUpload.objects.update(expires_at=timezone.now() + timedelta(hours=1))
        upload.file.storage.delete(upload.file.name)
        self.assertEqual(json.loads(self.bind(upload.pk, item).content)["code"], "VIDEO_UPLOAD_MISSING")
        item.deleted_at = timezone.now()
        item.save()
        self.assertEqual(self.bind(upload.pk, item).status_code, 404)

    def test_cancel_and_expiry_never_delete_bound_files(self):
        self.stage()
        bound = FeedbackVideoUpload.objects.get()
        self.bind(bound.pk, self.item())
        video_uploads.video_upload(self.request("delete"), bound.pk)
        self.assertTrue(bound.file.storage.exists(bound.file.name))
        self.stage()
        cancelled = FeedbackVideoUpload.objects.exclude(pk=bound.pk).get()
        video_uploads.video_upload(self.request("delete"), cancelled.pk)
        self.assertFalse(cancelled.file.storage.exists(cancelled.file.name))
        self.stage()
        expired = FeedbackVideoUpload.objects.exclude(pk=bound.pk).get()
        FeedbackVideoUpload.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(video_uploads.cleanup_expired_video_uploads(), 2)
        self.assertTrue(bound.file.storage.exists(bound.file.name))
        self.assertFalse(expired.file.storage.exists(expired.file.name))
        self.assertFalse(FeedbackVideoUpload.objects.exists())

    def test_failed_storage_cleanup_can_retry(self):
        self.stage()
        upload = FeedbackVideoUpload.objects.get()
        FeedbackVideoUpload.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        with patch.object(upload.file.storage, "delete", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                video_uploads.cleanup_expired_video_uploads()
        self.assertTrue(FeedbackVideoUpload.objects.filter(pk=upload.pk).exists())
        self.assertEqual(video_uploads.cleanup_expired_video_uploads(), 1)
