import copy
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Barrier, BrokenBarrierError
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone

from . import personal_archive as api
from . import archive_snapshots
from .archive_models import TaskArchiveAsset
from .archive_structure import TRASH_ID
from .models import (ExternalTaskAccess, ExternalTaskBinding, TaskAttachment, TaskCompanyTreePermission,
    TaskItem, TaskPersonalArchive, TaskPersonalArchiveReceipt)
from . import test_personal_archive as archive_fixtures


class ArchiveSnapshotTests(TestCase):
    owner = "owner-1"
    request = archive_fixtures.PersonalArchiveTests.request
    call = archive_fixtures.PersonalArchiveTests.call
    command = archive_fixtures.PersonalArchiveTests.command
    label = archive_fixtures.PersonalArchiveTests.label
    record = archive_fixtures.PersonalArchiveTests.record
    process = archive_fixtures.PersonalArchiveTests.process

    def setUp(self):
        archive_fixtures.PersonalArchiveTests.setUp(self)
        self.files = tempfile.TemporaryDirectory(prefix="task-archive-test-")
        self.addCleanup(self.files.cleanup)
        settings = override_settings(MEDIA_ROOT=self.files.name)
        settings.enable(); self.addCleanup(settings.disable)

    def attachment(self):
        return TaskAttachment.objects.create(task=self.task,
            file=SimpleUploadedFile("成果.txt", b"retained result", content_type="text/plain"),
            original_name="成果.txt", mime_type="text/plain", size=15, uploaded_by_user_id=self.owner)

    def detail(self, record_id, **kwargs):
        response = api.archive_record(self.request(**kwargs), record_id)
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)["record"]

    def test_attachment_is_independent_of_source_deletion_and_owner_permission_is_required(self):
        original = self.attachment()
        result = self.record()
        record_id = result["result"]["recordId"]
        snapshot = self.detail(record_id)["snapshot"]
        asset_id = snapshot["attachments"][0]["assetId"]
        asset = TaskArchiveAsset.objects.get(pk=asset_id)
        self.assertNotEqual(original.file.name, asset.file.name)
        original.file.delete(save=False)
        self.task.delete()
        response = api.archive_attachment(self.request(), record_id, asset_id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), b"retained result")
        # This is a direct view call inside TestCase's outer transaction, so
        # close the stream without emitting Django request_finished here.
        response.file_to_stream.close()
        self.assertEqual(api.archive_attachment(self.request(user="viewer-1"), record_id, asset_id).status_code, 404)
        self.assertEqual(api.archive_attachment(self.request(user="viewer-1", query="?userId=owner-1"), record_id, asset_id).status_code, 403)
        self.assertEqual(self.detail(record_id)["snapshot"], snapshot)

    def test_completion_copies_files_once_and_freezes_process_for_both_recipients(self):
        self.attachment()
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id=self.owner, permission_level="manage")
        TaskItem.objects.filter(pk=self.task.pk).update(workflow_stage="processing", assignee_user_id="viewer-1")
        self.process("completed", "viewer-1")
        snapshots = [row.records[0]["snapshot"] for row in TaskPersonalArchive.objects.all()]
        self.assertEqual(len(snapshots), 2)
        self.assertEqual(TaskArchiveAsset.objects.count(), 1)
        self.assertEqual(snapshots[0]["attachments"], snapshots[1]["attachments"])
        self.assertEqual(snapshots[0]["processRecords"][0]["action"], "completed")
        first = copy.deepcopy(snapshots[0])
        self.process("restarted")
        self.process("completed", "viewer-1")
        self.assertEqual(TaskPersonalArchive.objects.order_by("pk").first().records[0]["snapshot"], first)
        self.assertEqual(TaskArchiveAsset.objects.count(), 1)

    def test_completion_freezes_both_dates_and_acceptance_without_live_actions(self):
        required = timezone.localdate() + timedelta(days=5)
        promised = required + timedelta(days=3)
        accepted_at = timezone.now() - timedelta(days=1)
        TaskItem.objects.filter(pk=self.task.pk).update(workflow_stage="processing",
            estimated_completion_date=required, promised_completion_date=promised,
            acceptance_state="accepted", accepted_at=accepted_at,
            accepted_by_user_id=self.owner, accepted_by_name="接收人")
        self.process("completed_directly")
        record = TaskPersonalArchive.objects.get(owner_user_id=self.owner).records[0]
        frozen = self.detail(record["id"])["snapshot"]
        self.assertEqual(frozen["requiredCompletionDate"], required.isoformat())
        self.assertEqual(frozen["promisedCompletionDate"], promised.isoformat())
        self.assertEqual(frozen["acceptanceState"], "accepted")
        self.assertEqual(frozen["acceptedAt"], accepted_at.isoformat())
        self.assertEqual(frozen["acceptedByName"], "接收人")
        self.assertFalse(frozen["deadlineWorkflowSupported"])
        self.assertFalse(frozen["canEditRequiredCompletionDate"])
        self.assertEqual(frozen["availableProcessActions"], [])
        TaskItem.objects.filter(pk=self.task.pk).update(
            estimated_completion_date=promised, promised_completion_date=promised + timedelta(days=10),
            acceptance_state="pending_acceptance", accepted_at=None)
        self.assertEqual(self.detail(record["id"])["snapshot"], frozen)

    def test_removing_one_recipient_keeps_shared_asset_until_last_snapshot_is_purged(self):
        self.attachment()
        TaskItem.objects.filter(pk=self.task.pk).update(assignee_user_id="viewer-1")
        self.task.refresh_from_db()
        api.on_task_completed(self.task, SimpleNamespace(pk="completion", created_at=timezone.now()), actor=self.owner)
        asset = TaskArchiveAsset.objects.get()
        path = Path(asset.file.path)
        records = list(TaskPersonalArchive.objects.order_by("owner_user_id"))
        for index, archive in enumerate(records):
            self.owner = archive.owner_user_id
            record_id = archive.records[0]["id"]
            self.call(self.command("remove-record", recordId=record_id))
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.call(self.command("purge-record", recordId=record_id))[0], 200)
            self.assertEqual(path.exists(), index == 0)
            self.assertEqual(TaskArchiveAsset.objects.filter(pk=asset.pk).exists(), index == 0)

    def test_failed_request_cleans_uncommitted_file_and_record(self):
        self.attachment()
        label = self.label()
        with patch.object(TaskPersonalArchiveReceipt.objects, "create", side_effect=RuntimeError("fail commit")):
            with self.assertRaises(RuntimeError):
                self.call(self.command("add-record", taskId=str(self.task.pk), labelId=label))
        self.assertFalse(TaskArchiveAsset.objects.exists())
        self.assertEqual(TaskPersonalArchive.objects.get().records, [])
        self.assertEqual(list(Path(self.files.name).rglob("archive-assets/*/*")), [])

    def test_missing_source_file_rolls_back_completion_instead_of_losing_result(self):
        original = self.attachment()
        original.file.delete(save=False)
        TaskItem.objects.filter(pk=self.task.pk).update(workflow_stage="processing")
        self.task.refresh_from_db()
        from . import task_views
        response = task_views.task_process_records(self.fixture.request("post", "/process-records", {
            "action": "completed_directly", "contentHtml": "", "version": self.task.version,
            "expectedWorkflowStage": "processing"}, user_id=self.owner, system_admin=False), self.task.pk)
        self.assertEqual(response.status_code, 409, response.content)
        self.task.refresh_from_db()
        self.assertEqual(self.task.workflow_stage, "processing")
        self.assertFalse(TaskPersonalArchive.objects.exists())

    def test_legacy_reference_requires_explicit_current_time_freeze(self):
        record_id = self.record()["result"]["recordId"]
        archive = TaskPersonalArchive.objects.get()
        archive.records[0].pop("snapshot")
        archive.records[0].pop("snapshotKind")
        archive.save(update_fields=["records"])
        before = copy.deepcopy(archive.records)
        TaskItem.objects.filter(pk=self.task.pk).update(content="当前标题")
        first = self.call()[1]["archive"]["records"][0]
        self.assertEqual(first["status"], "legacy-unfrozen")
        self.assertIsNone(first["task"])
        archive.refresh_from_db(); self.assertEqual(archive.records, before)
        status, result = self.call(self.command("freeze-record", recordId=record_id))
        self.assertEqual(status, 200, result)
        frozen = self.detail(record_id)
        self.assertEqual(frozen["snapshotKind"], "legacy-current")
        self.assertEqual(frozen["snapshot"]["content"], "当前标题")
        self.assertGreater(frozen["snapshot"]["capturedAt"], before[0]["archivedAt"])
        TaskItem.objects.filter(pk=self.task.pk).update(content="再次修改")
        self.call(self.command("freeze-record", recordId=record_id))
        self.assertEqual(self.detail(record_id), frozen)

    def test_source_denial_never_permits_freezing_legacy_content(self):
        record_id = self.record()["result"]["recordId"]
        archive = TaskPersonalArchive.objects.get(); archive.records[0].pop("snapshot"); archive.save()
        TaskItem.objects.filter(pk=self.task.pk).update(is_deleted=True)
        self.assertEqual(self.call(self.command("freeze-record", recordId=record_id))[0], 404)
        self.assertEqual(self.detail(record_id)["status"], "legacy-unfrozen")

    def test_rich_content_preserves_embedded_images_and_rewrites_task_file_links(self):
        original = self.attachment()
        inline = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw=="
        self.task.detail_html = f'<p>归档正文</p><img src="{inline}"><a href="/api/task-management/attachments/{original.pk}/content?download=1">成果</a><script>alert(1)</script>'
        self.task.save()
        record_id = self.record()["result"]["recordId"]
        snapshot = self.detail(record_id)["snapshot"]
        self.assertIn(inline, snapshot["detailHtml"])
        self.assertIn(f'#archive-attachment:{snapshot["attachments"][0]["assetId"]}', snapshot["detailHtml"])
        self.assertNotIn("<script", snapshot["detailHtml"])
        self.assertNotIn("/api/task-management/attachments/", snapshot["detailHtml"])

    def test_truncated_source_file_cannot_be_reported_as_successful_archive(self):
        original = self.attachment()
        TaskAttachment.objects.filter(pk=original.pk).update(size=16)
        status, response = self.call(self.command("add-record", taskId=str(self.task.pk)))
        self.assertEqual(status, 409, response)
        self.assertFalse(TaskArchiveAsset.objects.exists())
        self.assertFalse(TaskPersonalArchive.objects.exists())

    def test_external_snapshot_requires_authorized_recipient_and_blocks_supervisor_disclosure(self):
        TaskItem.objects.filter(pk=self.task.pk).update(record_origin="external", assignee_user_id="viewer-1")
        self.task.refresh_from_db()
        binding = ExternalTaskBinding.objects.create(task=self.task, app_id="source-app", external_id="ext-1",
            source_version=2, source_status="completed")
        ExternalTaskAccess.objects.create(binding=binding, user_id=self.owner, actor_id=self.owner,
            access_version=1, task_version=2, can_view=True, expires_at=timezone.now() + timedelta(minutes=1))
        api.on_task_completed(self.task, SimpleNamespace(pk="source-complete", created_at=timezone.now()), actor=self.owner)
        self.assertEqual(set(TaskPersonalArchive.objects.values_list("owner_user_id", flat=True)), {self.owner})
        record_id = TaskPersonalArchive.objects.get().records[0]["id"]
        ExternalTaskAccess.objects.all().delete()
        self.assertEqual(self.detail(record_id)["snapshot"]["content"], "归档时标题")
        supervised = self.call(user="admin-1", admin=True, query="?userId=owner-1")[1]["archive"]["records"][0]
        self.assertEqual(supervised["status"], "unavailable")
        self.assertIsNone(supervised["task"])
        response = api.archive_record(self.request(user="admin-1", admin=True, query="?userId=owner-1"), record_id)
        self.assertEqual(response.status_code, 404)

    def test_external_stale_or_other_actor_grant_cannot_disclose_new_content(self):
        TaskItem.objects.filter(pk=self.task.pk).update(record_origin="external")
        self.task.refresh_from_db()
        binding = ExternalTaskBinding.objects.create(task=self.task, app_id="source-app", external_id="ext-1", source_version=2)
        ExternalTaskAccess.objects.create(binding=binding, user_id=self.owner, actor_id="unrelated",
            access_version=1, task_version=1, can_view=True, expires_at=timezone.now() + timedelta(minutes=1))
        api.on_task_completed(self.task, SimpleNamespace(pk="source-complete", created_at=timezone.now()), actor=self.owner)
        self.assertFalse(TaskPersonalArchive.objects.exists())

    def test_external_snapshot_cannot_be_read_by_an_actor_impersonating_its_owner(self):
        self.attachment()
        TaskItem.objects.filter(pk=self.task.pk).update(record_origin="external")
        self.task.refresh_from_db()
        binding = ExternalTaskBinding.objects.create(task=self.task, app_id="source-app", external_id="ext-1", source_version=2)
        ExternalTaskAccess.objects.create(binding=binding, user_id=self.owner, actor_id=self.owner,
            access_version=1, task_version=2, can_view=True, expires_at=timezone.now() + timedelta(minutes=1))
        api.on_task_completed(self.task, SimpleNamespace(pk="source-complete", created_at=timezone.now()), actor=self.owner)
        archive = TaskPersonalArchive.objects.get()
        record_id = archive.records[0]["id"]
        asset_id = archive.records[0]["snapshot"]["attachments"][0]["assetId"]
        ExternalTaskAccess.objects.all().delete()
        request = self.request()
        request.auth_actor_user_id = "admin-1"
        request.auth_can_use_system_admin = True
        listed = self.fixture.payload(api.personal_archive(request))["archive"]["records"][0]
        self.assertEqual(listed["status"], "unavailable")
        self.assertIsNone(listed["task"])
        self.assertEqual(api.archive_record(request, record_id).status_code, 404)
        self.assertEqual(api.archive_attachment(request, record_id, asset_id).status_code, 404)
        self.assertEqual(self.detail(record_id)["snapshot"]["content"], "归档时标题")


@skipUnless(connection.vendor == "postgresql", "PostgreSQL shared-asset row-lock contract")
class ArchiveSnapshotConcurrencyTests(TransactionTestCase):
    def test_two_recipients_purging_last_shared_snapshot_remove_asset_and_file(self):
        fixture = archive_fixtures.fixtures.MixedTextTreeTests()
        fixture.setUp()
        with tempfile.TemporaryDirectory(prefix="task-archive-concurrency-") as folder, override_settings(MEDIA_ROOT=folder):
            task = fixture.make_task("并发清理归档")
            task.workflow_stage = "completed"
            task.assignee_user_id = "viewer-1"
            task.save()
            TaskAttachment.objects.create(task=task,
                file=SimpleUploadedFile("成果.txt", b"retained result", content_type="text/plain"),
                original_name="成果.txt", mime_type="text/plain", size=15, uploaded_by_user_id="owner-1")
            with transaction.atomic():
                api.on_task_completed(task, SimpleNamespace(pk="completion", created_at=timezone.now()), actor="owner-1")
            asset = TaskArchiveAsset.objects.get()
            saved_path = Path(asset.file.path)
            archives = list(TaskPersonalArchive.objects.all())
            self.assertEqual(len(archives), 2)
            for archive in archives:
                archive.records[0]["labelId"] = TRASH_ID
                archive.save(update_fields=["records"])

            removals = Barrier(2)
            scans = Barrier(2)
            cleanup = api.cleanup_purged_assets
            collect_ids = archive_snapshots.attachment_ids

            def overlap_removals(ids):
                removals.wait(timeout=10)
                cleanup(ids)

            def overlap_unlocked_scans(records):
                ids = collect_ids(records)
                if str(asset.pk) in ids:
                    # Without the asset lock both scans see the other owner's
                    # uncommitted removal and retain the file. With the lock,
                    # only the first scan sees an old reference; the second
                    # waits for commit, then observes no remaining reference.
                    try:
                        scans.wait(timeout=1)
                    except BrokenBarrierError:
                        pass
                return ids

            def purge(archive):
                close_old_connections()
                try:
                    payload = {"action": "purge-record", "recordId": archive.records[0]["id"],
                        "version": archive.version, "requestId": str(uuid.uuid4())}
                    request = fixture.request("post", "/personal-archive", payload,
                        user_id=archive.owner_user_id, system_admin=False)
                    response = api.personal_archive(request)
                    return response.status_code, fixture.payload(response)
                finally:
                    connection.close()

            with patch.object(api, "cleanup_purged_assets", side_effect=overlap_removals), \
                    patch.object(archive_snapshots, "attachment_ids", side_effect=overlap_unlocked_scans):
                with ThreadPoolExecutor(max_workers=2) as executor:
                    results = list(executor.map(purge, archives))
            self.assertEqual([status for status, _ in results], [200, 200], results)
            self.assertTrue(all(not row.records for row in TaskPersonalArchive.objects.all()))
            self.assertFalse(TaskArchiveAsset.objects.filter(pk=asset.pk).exists())
            self.assertFalse(saved_path.exists())
