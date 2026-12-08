import copy
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone as dt_timezone
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import resolve

from . import personal_archive as archive_api, test_mixed_text_tree as fixtures
from .models import TaskItem, TaskPersonalArchive, TaskPersonalArchiveReceipt, TaskTreeNode, TaskCompanyTreePermission
from .archive_structure import PENDING_ID, TRASH_ID, system_labels


class PersonalArchiveTests(TestCase):
    owner = "owner-1"

    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        self.task = self.fixture.make_task("归档时标题")
        self.task.detail_text = "归档时详情"
        self.task.detail_html = '<p>归档时详情</p><img src="/private/attachment">'
        self.task.start_date = date(2026, 11, 1)
        self.task.estimated_completion_date = date(2026, 11, 30)
        self.task.task_labels = ["记录"]
        self.task.workflow_stage = "completed"
        self.task.save()
        self.node = TaskTreeNode.objects.create(task=self.task, tree_scope="company",
            created_by=self.owner, updated_by=self.owner)

    def request(self, method="get", payload=None, *, user=None, admin=False, query=""):
        query += ("&" if query else "?") + "liveReferences=1"
        return self.fixture.request(method, "/personal-archive" + query, payload,
            user_id=user or self.owner, system_admin=admin)

    def call(self, payload=None, **kwargs):
        response = archive_api.personal_archive(self.request("post" if payload is not None else "get", payload, **kwargs))
        return response.status_code, self.fixture.payload(response)

    def command(self, action, **values):
        row = TaskPersonalArchive.objects.filter(owner_user_id=self.owner).first()
        return {"action": action, "version": row.version if row else 0, "requestId": str(uuid.uuid4()), **values}

    def label(self, name="归档分类", **values):
        status, data = self.call(self.command("create-label", title=name, **values))
        self.assertEqual(status, 200, data)
        return data["result"]["labelId"]

    def record(self, label=None, **values):
        status, data = self.call(self.command("add-record", taskId=str(self.task.pk),
            labelId=label or self.label(), **values))
        self.assertEqual(status, 200, data)
        return data

    def test_empty_read_does_not_create_or_automatically_archive_tasks(self):
        TaskItem.objects.filter(pk=self.task.pk).update(workflow_stage="completed")
        status, data = self.call()
        self.assertEqual(status, 200, data)
        self.assertEqual(data["archive"], {"ownerUserId": self.owner, "version": 0,
            "readOnly": False, "labels": system_labels(), "records": [], "liveReferences": False, "immutableSnapshots": True,
            "archiveWorkflow": 2, "counts": {"pending": 0, "archived": 0, "trash": 0},
            "workspaceRevision": self.fixture.workspace.revision})
        self.assertFalse(TaskPersonalArchive.objects.exists())
        self.assertFalse(TaskPersonalArchiveReceipt.objects.exists())

    def test_labels_hierarchy_client_ids_and_rename(self):
        root = self.label(clientId=str(uuid.uuid4()))
        child = self.label(" 下级 ", parentId=root)
        status, data = self.call(self.command("rename-label", labelId=child, title="新名称"))
        self.assertEqual(status, 200, data)
        self.assertEqual(data["archive"]["labels"][3], {"id": child, "parentId": root, "title": "新名称", "sortOrder": 0, "trashed": False})
        self.assertEqual(self.call(self.command("create-label", title="重用", clientId=root))[0], 409)
        self.assertEqual(self.call(self.command("create-label", title="未知父级", parentId=str(uuid.uuid4())))[0], 404)
        self.assertEqual(self.call(self.command("create-label", title="记录做父级", parentId=str(self.task.pk)))[0], 400)

    def test_snapshot_survives_original_changes_and_deletion(self):
        before = (self.task.version, self.node.version, self.fixture.workspace.revision)
        result = self.record()
        record = result["archive"]["records"][0]
        self.task.refresh_from_db(); self.node.refresh_from_db(); self.fixture.workspace.refresh_from_db()
        self.assertEqual((self.task.version, self.node.version, self.fixture.workspace.revision), before)
        self.assertFalse(self.task.is_deleted); self.assertFalse(self.node.is_deleted)
        TaskItem.objects.filter(pk=self.task.pk).update(content="后来标题", detail_text="后来详情",
            workflow_stage="completed", task_labels=["后来标签"])
        current = self.call()[1]["archive"]["records"][0]
        self.assertEqual(current["id"], record["id"])
        self.assertEqual(current["archivedAt"], record["archivedAt"])
        self.assertEqual(current["task"]["content"], "归档时标题")
        details = self.fixture.payload(archive_api.archive_record(self.request(), record["id"]))["record"]["snapshot"]
        self.assertEqual(details["detailText"], "归档时详情")
        self.assertEqual(current["task"]["workflowState"], "completed")
        self.assertEqual(current["task"]["taskLabels"], ["记录"])
        self.assertEqual(current["task"]["startDate"], "2026-11-01")
        self.assertEqual(current["task"]["estimatedCompletionDate"], "2026-11-30")
        TaskItem.objects.filter(pk=self.task.pk).update(is_deleted=True)
        deleted = self.call()[1]["archive"]["records"][0]
        self.assertEqual(deleted, current)
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(TaskTreeNode.objects.count(), 1)

    def test_snapshot_persists_content_independent_of_later_source_permission(self):
        record = self.record()["archive"]["records"][0]
        data = record["task"]
        self.assertFalse({"isFollowed", "followers", "detailHtml", "nodeIds", "permissions"} & data.keys())
        self.assertNotIn("/private/attachment", json.dumps(data))
        stored = TaskPersonalArchive.objects.get().records[0]
        self.assertEqual(set(stored), {"id", "labelId", "taskId", "archivedAt", "snapshotKind", "snapshot"})
        TaskItem.objects.filter(pk=self.task.pk).update(source_scope="person", tree_scope="person",
            source_user_id="admin-1", tree_user_id="admin-1", created_by_user_id="admin-1",
            assignee_user_id="admin-1")
        unavailable = self.call()[1]["archive"]["records"][0]
        self.assertEqual(unavailable["status"], "available")
        self.assertEqual(unavailable["task"]["content"], "归档时标题")
        self.assertFalse(unavailable["task"]["canEditTask"])
        # Approved supervision sees the owner's retained local snapshots, read-only.
        supervised = self.call(user="admin-1", admin=True, query="?userId=owner-1")[1]
        self.assertEqual(supervised["archive"]["records"][0]["status"], "available")
        self.assertEqual(self.call(self.command("remove-record", recordId=record["id"]))[0], 200)

    def test_legacy_snapshot_stays_frozen_without_read_time_database_rewrite(self):
        self.record()
        archive = TaskPersonalArchive.objects.get()
        archive.records[0]["snapshot"] = {"content": "过时标题", "detailText": "不应泄露的旧详情"}
        archive.save(update_fields=["records"])
        result = self.call()[1]["archive"]["records"][0]
        self.assertEqual(result["task"]["content"], "过时标题")
        self.assertNotIn("snapshot", result)
        self.assertNotIn("不应泄露", json.dumps(result, ensure_ascii=False))
        archive.refresh_from_db()
        self.assertEqual(archive.records[0]["snapshot"]["content"], "过时标题")

    def test_list_never_returns_full_snapshot_or_reloads_current_task(self):
        self.record()
        TaskItem.objects.filter(pk=self.task.pk).update(content="新的内容")
        request = self.fixture.request("get", "/personal-archive", user_id=self.owner, system_admin=False)
        data = self.fixture.payload(archive_api.personal_archive(request))
        self.assertNotIn("snapshot", data["archive"]["records"][0])
        self.assertEqual(data["archive"]["records"][0]["task"]["content"], "归档时标题")
        TaskItem.objects.filter(pk=self.task.pk).update(is_deleted=True)
        request = self.fixture.request("get", "/personal-archive", user_id=self.owner, system_admin=False)
        data = self.fixture.payload(archive_api.personal_archive(request))
        self.assertEqual(data["archive"]["records"][0]["task"]["content"], "归档时标题")

    def test_converted_original_does_not_change_snapshot(self):
        self.record()
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id=self.owner, permission_level="view")
        TaskItem.objects.filter(pk=self.task.pk).update(is_task=False, assignee_user_id="",
            assignee_user_name="", start_date=None, estimated_completion_date=None,
            workflow_stage="", completion_confirmation_required=False)
        record = self.call()[1]["archive"]["records"][0]
        self.assertEqual(record["status"], "available")
        self.assertEqual(record["task"]["workflowState"], "completed")

    def test_supervised_archive_details_use_subject_permission_and_stay_read_only(self):
        from . import task_views
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id=self.owner, permission_level="view")
        self.record()
        # This task is readable in company but neither created nor assigned to
        # owner; the archive alone places it in the subject's personal context.
        TaskItem.objects.filter(pk=self.task.pk).update(created_by_user_id="admin-1",
            assignee_user_id="admin-1", personal_work_owner_id="")
        request = self.fixture.request("get", f"/tasks/{self.task.pk}?personalWorkUserId={self.owner}",
            user_id="admin-1", system_admin=True)
        response = task_views.task_item(request, self.task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        item = self.fixture.payload(response)["item"]
        self.assertTrue(item["personalWorkReadOnly"])
        self.assertFalse(item["canEditTask"])
        self.assertEqual(item["availableProcessActions"], [])

    def test_new_label_and_record_are_atomic(self):
        status, data = self.call(self.command("add-record", taskId=str(self.task.pk),
            newLabel={"title": "新归档", "clientId": str(uuid.uuid4())}))
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data["archive"]["labels"]), 3)
        self.assertEqual(len(data["archive"]["records"]), 1)
        self.assertEqual(data["archive"]["version"], 1)
        before = copy.deepcopy(data["archive"])
        status, data = self.call(self.command("add-record", taskId="99999999", newLabel={"title": "不能残留"}))
        self.assertEqual(status, 404, data)
        self.assertEqual(self.call()[1]["archive"], before)

    def test_retry_is_idempotent_and_returns_current_document(self):
        label = self.label()
        command = self.command("add-record", taskId=str(self.task.pk), labelId=label)
        status, first = self.call(command)
        self.assertEqual(status, 200, first)
        self.label("后续操作")
        status, second = self.call(command)
        self.assertEqual(status, 200, second)
        self.assertTrue(second["replayed"])
        self.assertEqual(first["result"], second["result"])
        self.assertEqual(len(second["archive"]["records"]), 1)
        self.assertEqual(second["archive"]["version"], 3)
        self.assertEqual(self.call({**command, "taskId": "999"})[0], 409)
        self.assertEqual(self.call(self.command("rename-label", labelId=label, title="冲突", version=0))[0], 409)

    def test_separate_manual_archive_requests_keep_first_snapshot_and_folder(self):
        label = self.label()
        first = self.record(label)
        second = self.record(label)
        self.assertEqual(first["result"]["recordId"], second["result"]["recordId"])
        self.assertEqual(len(second["archive"]["records"]), 1)

    def test_delete_label_removes_only_its_subtree_and_records(self):
        root = self.label()
        child = self.label("孩子", parentId=root)
        other = self.label("保留")
        self.record(child)
        self.task = self.fixture.make_task("另一条任务")
        self.task.workflow_stage = "completed"; self.task.save()
        kept = self.record(other)["result"]["recordId"]
        status, data = self.call(self.command("delete-label", labelId=root))
        self.assertEqual(status, 200, data)
        self.assertEqual(len(data["archive"]["labels"]), 5)
        self.assertEqual(next(row for row in data["archive"]["labels"] if row["id"] == root)["parentId"], TRASH_ID)
        self.assertEqual([row["id"] for row in data["archive"]["records"] if not row["trashed"]], [kept])
        self.assertEqual(data["archive"]["counts"], {"pending": 0, "archived": 1, "trash": 1})
        self.task.refresh_from_db(); self.assertFalse(self.task.is_deleted)

    def test_remove_record_keeps_label_task_and_location(self):
        result = self.record()
        status, data = self.call(self.command("remove-record", recordId=result["result"]["recordId"]))
        self.assertEqual(status, 200, data)
        self.assertEqual(data["archive"]["records"][0]["labelId"], TRASH_ID)
        self.assertEqual(len(data["archive"]["labels"]), 3)
        self.task.refresh_from_db(); self.node.refresh_from_db()
        self.assertFalse(self.task.is_deleted); self.assertFalse(self.node.is_deleted)

    def test_archive_cannot_take_root_tasks_or_task_drag_payload(self):
        self.assertEqual(self.call(self.command("add-record", taskId=str(self.task.pk)))[0], 200)
        self.assertEqual(self.call(self.command("move", taskId=str(self.task.pk)))[0], 400)
        self.assertEqual(TaskPersonalArchive.objects.get().records[0]["labelId"], PENDING_ID)

    def test_only_owner_can_write_and_authorized_supervisor_can_read(self):
        self.record()
        status, data = self.call(user="admin-1", admin=True, query="?userId=owner-1")
        self.assertEqual(status, 200, data)
        self.assertTrue(data["archive"]["readOnly"])
        self.assertEqual(len(data["archive"]["records"]), 1)
        self.assertEqual(self.call(user="viewer-1", query="?userId=owner-1")[0], 403)
        command = self.command("create-label", title="代写", userId=self.owner)
        self.assertEqual(self.call(command, user="admin-1", admin=True)[0], 403)
        command.pop("userId")
        self.assertEqual(self.call(command, user="admin-1", admin=True, query="?userId=owner-1")[0], 403)
        self.assertEqual(self.call(user="admin-1", query="?userId=owner-1")[0], 403)

    def test_private_task_acl_and_deleted_or_label_task_rejected(self):
        self.task.source_scope = self.task.tree_scope = "person"
        self.task.source_user_id = self.task.tree_user_id = "admin-1"
        self.task.created_by_user_id = "admin-1"
        self.task.assignee_user_id = "admin-1"
        self.task.save()
        label = self.label()
        self.assertEqual(self.call(self.command("add-record", taskId=str(self.task.pk), labelId=label))[0], 404)
        self.assertEqual(TaskPersonalArchive.objects.get().records, [])
        TaskItem.objects.filter(pk=self.task.pk).update(is_deleted=True)
        self.assertEqual(self.call(self.command("add-record", taskId=str(self.task.pk), labelId=label), admin=True)[0], 404)
        TaskItem.objects.filter(pk=self.task.pk).update(is_deleted=False, is_task=False,
            assignee_user_id="", assignee_user_name="", start_date=None,
            estimated_completion_date=None, workflow_stage="", completion_confirmation_required=False)
        self.assertEqual(self.call(self.command("add-record", taskId=str(self.task.pk), labelId=label), admin=True)[0], 404)

    def test_actor_is_audited_without_inheriting_permissions(self):
        command = self.command("create-label", title="代理身份")
        request = self.request("post", command)
        request.auth_actor_user_id = "real-operator"
        request.auth_is_proxy = True
        response = archive_api.personal_archive(request)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(TaskPersonalArchive.objects.get().owner_user_id, self.owner)
        self.assertEqual(TaskPersonalArchiveReceipt.objects.get().actor_user_id, "real-operator")
        self.assertEqual(self.call(command)[0], 409)

    def test_validation_limits_and_no_partial_mutations(self):
        for value in [None, True, "0", -1, 2**63]:
            self.assertEqual(self.call(self.command("create-label", title="错误版本", version=value))[0], 400)
        for value in ["", " ", None, 12, "x" * 201]:
            self.assertEqual(self.call(self.command("create-label", title=value))[0], 400)
        self.assertEqual(self.call(self.command("create-label", title="无效请求号", requestId="bad"))[0], 400)
        self.assertFalse(TaskPersonalArchive.objects.exists())
        root = self.label()
        with patch.object(archive_api, "MAX_DEPTH", 1):
            self.assertEqual(self.call(self.command("create-label", title="过深", parentId=root))[0], 400)
        with patch.object(archive_api, "MAX_RECORDS", 0):
            self.assertEqual(self.call(self.command("add-record", taskId=str(self.task.pk), labelId=root))[0], 400)
        self.assertEqual(TaskPersonalArchive.objects.get().version, 1)

    def test_unauthenticated_and_routes(self):
        request = self.request(); request.auth_user_id = ""
        self.assertEqual(archive_api.personal_archive(request).status_code, 401)
        self.assertEqual(resolve("/api/task-management/personal-archive").func, archive_api.personal_archive)
        self.assertEqual(resolve("/api/task-management/personal-archive/").func, archive_api.personal_archive)

    def test_terminal_date_and_state_are_resolved_from_current_task(self):
        end = datetime(2026, 11, 12, 1, tzinfo=dt_timezone.utc)
        TaskItem.objects.filter(pk=self.task.pk).update(workflow_stage="terminated", ended_at=end)
        data = self.record()["archive"]["records"][0]["task"]
        self.assertEqual(data["workflowState"], "terminated")
        self.assertEqual(data["timelineEndDate"], "2026-11-12")

    def test_fixed_folders_are_immutable_and_pending_requires_task_references(self):
        for label_id in (PENDING_ID, TRASH_ID):
            for action in ("delete-label", "rename-label", "purge-label", "restore-label"):
                self.assertEqual(self.call(self.command(action, labelId=label_id, title="改名"))[0], 400)
            self.assertEqual(self.call(self.command("create-label", parentId=label_id, title="不允许"))[0], 400)
        self.assertFalse(TaskPersonalArchive.objects.exists())

    def test_move_and_restore_preserve_the_task_and_classification(self):
        initial = self.record()
        record_id, label_id = initial["result"]["recordId"], initial["result"]["labelId"]
        before = (self.task.version, self.node.version, self.fixture.workspace.revision)
        move = {"entries": [{"kind": "record", "id": record_id}], "target": {"kind": "label", "id": PENDING_ID}}
        status, result = self.call(self.command("move-entries", **move))
        self.assertEqual(status, 200, result)
        self.assertEqual(result["archive"]["counts"], {"pending": 1, "archived": 0, "trash": 0})
        move["target"]["id"] = label_id
        self.assertEqual(self.call(self.command("move-entries", **move))[0], 200)
        self.assertEqual(self.call(self.command("remove-record", recordId=record_id))[0], 200)
        trashed = self.call()[1]["archive"]
        self.assertEqual(trashed["counts"]["trash"], 1)
        self.assertEqual(trashed["records"][0]["trashedFrom"], label_id,
            "a refreshed client must know the restore destination before the save completes")
        restored = self.call(self.command("restore-record", recordId=record_id))[1]["archive"]
        self.assertEqual(restored["records"][0]["labelId"], label_id)
        self.assertEqual(restored["counts"]["archived"], 1)
        self.assertEqual(self.call(self.command("purge-record", recordId=record_id))[0], 400)
        self.call(self.command("remove-record", recordId=record_id))
        self.call(self.command("purge-record", recordId=record_id))
        self.assertEqual(self.call()[1]["archive"]["records"], [])
        self.task.refresh_from_db(); self.node.refresh_from_db(); self.fixture.workspace.refresh_from_db()
        self.assertEqual((self.task.version, self.node.version, self.fixture.workspace.revision), before)
        self.assertFalse(self.task.is_deleted)

    def test_new_category_appends_after_existing_records_in_the_same_parent(self):
        initial = self.record()
        parent = initial["result"]["labelId"]
        child = self.label("后建分类", parentId=parent)
        result = self.call()[1]["archive"]
        label = next(row for row in result["labels"] if row["id"] == child)
        self.assertGreater(label["sortOrder"], result["records"][0]["sortOrder"] or 0)

    def test_nested_recycling_cycle_checks_and_lost_destination_restore(self):
        parent = self.label("父类")
        child = self.label("子类", parentId=parent)
        record = self.record(child)["result"]["recordId"]
        move = {"entries": [{"kind": "label", "id": parent}], "target": {"kind": "label", "id": child}}
        self.assertEqual(self.call(self.command("move-entries", **move))[0], 400)
        self.assertEqual(self.call(self.command("delete-label", labelId=parent))[0], 200)
        self.assertTrue(self.call()[1]["archive"]["records"][0]["trashed"])
        self.assertEqual(self.call(self.command("restore-label", labelId=parent))[0], 200)
        self.assertEqual(self.call()[1]["archive"]["records"][0]["labelId"], child)
        self.call(self.command("remove-record", recordId=record))
        self.call(self.command("delete-label", labelId=parent))
        self.call(self.command("purge-label", labelId=parent))
        self.assertEqual(len(self.call()[1]["archive"]["records"]), 1)
        restored = self.call(self.command("restore-record", recordId=record))[1]["archive"]
        self.assertEqual(restored["records"][0]["labelId"], PENDING_ID)

    def process(self, action, user=None):
        from . import task_views
        self.task.refresh_from_db()
        response = task_views.task_process_records(self.fixture.request("post", "/process-records", {
            "action": action, "contentHtml": "", "version": self.task.version,
            "expectedWorkflowStage": self.task.workflow_stage,
        }, user_id=user or self.owner, system_admin=False), self.task.pk)
        self.assertEqual(response.status_code, 201, response.content)
        return self.fixture.payload(response)

    def test_completion_intake_is_per_person_and_once_even_after_restart_and_recycle(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id=self.owner, permission_level="manage")
        TaskItem.objects.filter(pk=self.task.pk).update(workflow_stage="processing", assignee_user_id="viewer-1")
        self.process("completed", "viewer-1")
        self.assertEqual(set(TaskPersonalArchive.objects.values_list("owner_user_id", flat=True)), {self.owner, "viewer-1"})
        document = self.call()[1]["archive"]
        self.assertEqual(document["counts"]["pending"], 1)
        record_id = document["records"][0]["id"]
        label = self.label("已整理")
        self.call(self.command("move-entries", entries=[{"kind": "record", "id": record_id}], target={"kind": "label", "id": label}))
        self.process("restarted")
        restarted = self.call()[1]["archive"]["records"][0]
        self.assertEqual(restarted["labelId"], label)
        self.assertEqual(restarted["task"]["workflowState"], "completed")
        self.process("completed", "viewer-1")
        self.assertEqual(len(self.call()[1]["archive"]["records"]), 1)
        self.call(self.command("remove-record", recordId=record_id))
        self.process("restarted")
        self.process("completed", "viewer-1")
        self.assertEqual(self.call()[1]["archive"]["counts"], {"pending": 0, "archived": 0, "trash": 1})

    def test_self_assigned_completion_intake_and_confirmation_wait(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id=self.owner, permission_level="manage")
        TaskItem.objects.filter(pk=self.task.pk).update(workflow_stage="processing")
        self.process("completed_directly")
        self.assertEqual(TaskPersonalArchive.objects.count(), 1)
        self.assertEqual(len(TaskPersonalArchive.objects.get().records), 1)
        other = self.fixture.make_task("待确认任务")
        self.task = other
        TaskItem.objects.filter(pk=other.pk).update(assignee_user_id="viewer-1", completion_confirmation_required=True)
        self.process("completed", "viewer-1")
        self.assertEqual(sum(len(row.records) for row in TaskPersonalArchive.objects.all()), 1)
        self.process("archived")
        self.assertEqual(sum(len(row.records) for row in TaskPersonalArchive.objects.all()), 3)


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row-lock contract")
class PersonalArchiveConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()

    def parallel_commands(self, same_request):
        barrier = Barrier(2)
        common = str(uuid.uuid4())

        def run(index):
            close_old_connections()
            try:
                payload = {"action": "create-label", "title": "并发归档标签", "version": 0,
                    "requestId": common if same_request else str(uuid.uuid4())}
                request = self.fixture.request("post", "/personal-archive", payload,
                    user_id="owner-1", system_admin=False)
                barrier.wait(timeout=10)
                return archive_api.personal_archive(request).status_code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            return list(executor.map(run, range(2)))

    def test_concurrent_retries_create_one_label(self):
        self.assertEqual(self.parallel_commands(True), [200, 200])
        archive = TaskPersonalArchive.objects.get()
        self.assertEqual(archive.version, 1)
        self.assertEqual(len(archive.labels), 1)
        self.assertEqual(archive.receipts.count(), 1)

    def test_concurrent_distinct_commands_preserve_first_and_report_conflict(self):
        self.assertEqual(sorted(self.parallel_commands(False)), [200, 409])
        archive = TaskPersonalArchive.objects.get()
        self.assertEqual(archive.version, 1)
        self.assertEqual(len(archive.labels), 1)
        self.assertEqual(archive.receipts.count(), 1)

    def test_simultaneous_completions_keep_both_tasks_for_both_people(self):
        from types import SimpleNamespace
        from django.utils import timezone
        tasks = [self.fixture.make_task(f"完成任务{i}") for i in range(2)]
        TaskItem.objects.filter(pk__in=[task.pk for task in tasks]).update(assignee_user_id="viewer-1", workflow_stage="completed")
        barrier = Barrier(2)

        def finish(task_id):
            close_old_connections()
            try:
                with transaction.atomic():
                    task = TaskItem.objects.select_for_update().get(pk=task_id)
                    barrier.wait(timeout=10)
                    archive_api.on_task_completed(task, SimpleNamespace(pk=task_id, created_at=timezone.now()), actor="owner-1")
                return True
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            self.assertEqual(list(executor.map(finish, [task.pk for task in tasks])), [True, True])
        self.assertEqual(TaskPersonalArchive.objects.count(), 2)
        for archive in TaskPersonalArchive.objects.all():
            self.assertEqual({row["taskId"] for row in archive.records}, {str(task.pk) for task in tasks})
            self.assertEqual(archive.version, 2)
