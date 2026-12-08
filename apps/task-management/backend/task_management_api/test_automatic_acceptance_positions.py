"""Automatic acceptance commits its calendar positions with the assignment."""
import json
import uuid
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from . import task_document as graph, task_views as api
from .models import TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskWorkspace
from .task_document_service import execute
from .task_document_undo import undo
from .task_document_views import operations
from .task_permissions import TaskDomainError
from .test_task_document_safety import DocumentFixture, actor


class AutomaticAcceptancePositionTests(DocumentFixture, TestCase):
    def create(self, **fields):
        command = self.command(action="create", type="task", task={"content": "自动接收任务",
            "assigneeUserIds": ["me"], **fields})
        response = operations(actor(data=command))
        self.assertEqual(response.status_code, 200, response.content)
        result = json.loads(response.content)
        return TaskItem.objects.get(pk=result["taskId"]), result, command

    def edit(self, task, *, user="me", operation=None, **fields):
        task.refresh_from_db()
        self.workspace.refresh_from_db()
        payload = {"version": task.version, "revision": self.workspace.revision, "orgRevision": 1,
            "operationId": operation or str(uuid.uuid4()), **fields}
        req = actor(user, method="patch", data=payload)
        if user != "me":
            req.auth_can_use_system_admin = req._task_company_admin = True
            req.META["HTTP_X_TASK_ADMINISTRATOR_MODE"] = "1"
        response = api.task_item(req, task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        return json.loads(response.content)

    def dates(self, task):
        return {doc.effective_date: (doc, [node for node in doc.document["nodes"]
            if node.get("taskId") == str(task.pk)]) for doc in TaskMindMapDocument.objects.filter(
                owner_user_id="me", kind="daily") if str(task.pk) in doc.task_ids}

    def collection(self, task):
        document = TaskMindMapDocument.objects.get(owner_user_id="me", kind="collection", view_id=None)
        return document, [node for node in document.document["nodes"] if node.get("taskId") == str(task.pk)]

    def test_creation_writes_today_and_start_once_and_returns_today(self):
        today = timezone.localdate()
        for offset in (None, 0, -2, 2):
            with self.subTest(offset=offset):
                start = today + timedelta(days=offset) if offset is not None else None
                task, result, command = self.create(startDate=start.isoformat() if start else "")
                self.assertEqual(task.acceptance_state, "accepted")
                dates = self.dates(task)
                self.assertEqual(set(dates), {today, start} if start else {today})
                self.assertTrue(all(len(nodes) == 1 and nodes[0]["type"] == "reference" for _, nodes in dates.values()))
                receipt = result["automaticAcceptances"][0]
                self.assertEqual(receipt["placement"]["mapContext"]["effectiveDate"], today.isoformat())
                self.assertEqual(receipt["placement"]["nodeIds"], [dates[today][1][0]["id"]])
                self.assertEqual(task.original_document_id, self.map.pk)
                self.assertEqual(task.start_date, start)
                collection, nodes = self.collection(task)
                self.assertEqual(len(nodes), 1)
                self.assertEqual(nodes[0]["type"], "task")
                self.assertEqual(receipt["placement"]["mapVersions"][str(collection.pk)], collection.revision)
                revisions = {doc.pk: doc.revision for doc, _ in dates.values()}
                replay = json.loads(operations(actor(data=command)).content)
                self.assertEqual(replay["automaticAcceptances"], result["automaticAcceptances"])
                self.assertEqual(revisions, {doc.pk: doc.revision for doc, _ in self.dates(task).values()})

    def test_new_daily_body_is_the_today_position_without_extra_reference(self):
        from .task_document_workspace import context_document, locked_document
        context = {"scope": "person", "ownerUserId": "me", "kind": "daily",
            "effectiveDate": timezone.localdate().isoformat()}
        document = context_document(actor(), context, self.workspace, write=True)
        document = locked_document(actor(), str(document.pk), context, self.workspace, write=True)
        result = execute(actor(), self.command(mapId=str(document.pk), mapVersions={str(document.pk): document.revision},
            action="create", type="task", task={"content": "当日本体", "assigneeUserIds": ["me"]}))
        task = TaskItem.objects.get(pk=result["taskId"])
        doc, nodes = self.dates(task)[timezone.localdate()]
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["type"], "task")
        self.assertEqual(result["automaticAcceptances"][0]["placement"]["changed"], False)
        self.assertEqual(nodes[0]["id"], task.original_document_node_id)
        collection, nodes = self.collection(task)
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["type"], "reference")
        self.assertEqual(nodes[0]["parentId"], collection.document["rootId"])

    def test_reassignment_back_to_sender_completes_dates_and_keeps_original(self):
        today = timezone.localdate()
        task, _, _ = self.create(assigneeUserIds=["other"], startDate=(today - timedelta(days=2)).isoformat())
        self.assertEqual(self.dates(task), {})
        original = (task.original_document_id, task.original_document_node_id)
        result = self.edit(task, assigneeUserIds=["me"])
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(set(self.dates(task)), {today, today - timedelta(days=2)})
        self.assertEqual(result["automaticAcceptances"][0]["placement"]["mapContext"]["effectiveDate"], today.isoformat())
        self.assertEqual((task.original_document_id, task.original_document_node_id), original)
        before = list(TaskMindMapDocument.objects.order_by("pk").values("id", "document", "revision"))
        result = self.edit(task, assigneeUserIds=["me"], content="普通编辑不重新接收")
        self.assertNotIn("automaticAcceptances", result)
        self.assertEqual(list(TaskMindMapDocument.objects.order_by("pk").values("id", "document", "revision")), before)

    def test_legacy_pending_self_reselect_reuses_existing_nested_position(self):
        task, result, _ = self.create(startDate="")
        doc, nodes = self.dates(task)[timezone.localdate()]
        existing = nodes[0]["id"]
        doc.document["nodes"].insert(1, {"id": "folder", "parentId": doc.document["rootId"], "type": "text", "text": "已整理"})
        nodes[0]["parentId"] = "folder"
        doc.save(update_fields=["document"])
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="pending_acceptance", accepted_at=None)
        result = self.edit(task, assigneeUserIds=["me"])
        placement = result["automaticAcceptances"][0]["placement"]
        self.assertFalse(placement["changed"])
        self.assertEqual(placement["nodeIds"], [existing])
        self.assertEqual(self.dates(task)[timezone.localdate()][1][0]["parentId"], "folder")

    def test_collection_reuses_nested_reference_without_reordering_and_appends_missing_at_end(self):
        from .task_acceptance_positions import personal_collection_position
        task, _, _ = self.create(assigneeUserIds=["other"])
        target = "other"
        first = personal_collection_position(task, target, "me")
        doc = TaskMindMapDocument.objects.get(pk=first["mapId"])
        doc.document["nodes"].insert(1, {"id": "folder", "parentId": doc.document["rootId"], "type": "text", "text": "已整理"})
        doc.document["nodes"][-1]["parentId"] = "folder"
        doc.save(update_fields=["document"])
        before, revision = deepcopy(doc.document), doc.revision
        reused = personal_collection_position(task, target, "me")
        doc.refresh_from_db()
        self.assertFalse(reused["changed"])
        self.assertEqual(reused["nodeIds"], first["nodeIds"])
        self.assertEqual((doc.document, doc.revision), (before, revision))
        second, _, _ = self.create(assigneeUserIds=["other"])
        added = personal_collection_position(second, target, "me")
        doc.refresh_from_db()
        self.assertEqual(doc.document["nodes"][:-1], before["nodes"])
        self.assertEqual(doc.document["nodes"][-1]["id"], added["nodeIds"][0])
        self.assertEqual(doc.document["nodes"][-1]["parentId"], doc.document["rootId"])

    def test_admin_edit_writes_to_receiver_without_disclosing_private_position(self):
        task, _, _ = self.create(assigneeUserIds=["other"], startDate="")
        result = self.edit(task, user="other", assigneeUserIds=["me"])
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(set(self.dates(task)), {timezone.localdate()})
        self.assertNotIn("automaticAcceptances", result)
        self.assertFalse(TaskMindMapDocument.objects.filter(owner_user_id="other", kind="daily").exists())

    def test_edit_receipt_recovery_rechecks_receiver_and_position(self):
        task, _, _ = self.create(assigneeUserIds=["other"], startDate="")
        operation = str(uuid.uuid4())
        result = self.edit(task, operation=operation, assigneeUserIds=["me"])
        from .task_edit_receipts import recover
        replay = recover(actor(), task.pk, operation)
        self.assertEqual(replay["automaticAcceptances"], result["automaticAcceptances"])
        self.edit(task, assigneeUserIds=["other"])
        self.assertNotIn("automaticAcceptances", recover(actor(), task.pk, operation))

    def test_replayed_creation_does_not_disclose_old_receiver_target(self):
        task, _, command = self.create(startDate="")
        self.edit(task, assigneeUserIds=["other"])
        response = operations(actor(data=command))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["automaticAcceptances"], [])

    def test_failed_calendar_write_rolls_back_task_assignment_and_receipt(self):
        task, _, _ = self.create(assigneeUserIds=["other"], startDate="")
        before = list(TaskMindMapDocument.objects.values("id", "document", "revision"))
        version, receipts = task.version, TaskMindMapOperation.objects.count()
        self.workspace.refresh_from_db()
        req = actor(method="patch", data={"version": version, "revision": self.workspace.revision,
            "orgRevision": 1, "operationId": str(uuid.uuid4()), "assigneeUserIds": ["me"]})
        with patch("task_management_api.task_acceptance_positions.personal_positions", side_effect=TaskDomainError("目标不可写", code="RECEIVER_MAP_UNAVAILABLE", status=409)):
            response = api.task_item(req, task.pk)
        self.assertEqual(response.status_code, 409)
        task.refresh_from_db()
        self.assertEqual((task.assignee_user_id, task.acceptance_state, task.version), ("other", "pending_acceptance", version))
        self.assertEqual(list(task.assignees.values_list("user_id", flat=True)), ["other"])
        self.assertEqual(TaskMindMapOperation.objects.count(), receipts)
        self.assertEqual(list(TaskMindMapDocument.objects.values("id", "document", "revision")), before)

    def test_batch_reassignment_also_completes_each_automatic_acceptance(self):
        from .node_selection_actions import update_selected_tasks
        tasks = [self.create(assigneeUserIds=["other"], startDate="")[0] for _ in range(2)]
        self.workspace.refresh_from_db()
        response = update_selected_tasks(actor(data={"tasks": [{"id": task.pk, "version": task.version} for task in tasks],
            "changes": {"assigneeUserIds": ["me"]}, "revision": self.workspace.revision, "orgRevision": 1}))
        self.assertEqual(response.status_code, 200, response.content)
        result = json.loads(response.content)
        self.assertEqual({row["taskId"] for row in result["automaticAcceptances"]}, {str(task.pk) for task in tasks})
        for task in tasks:
            task.refresh_from_db()
            self.assertEqual(task.acceptance_state, "accepted")
            self.assertEqual(set(self.dates(task)), {timezone.localdate()})

    def test_creation_undo_and_redo_include_automatic_positions(self):
        task, result, _ = self.create(startDate=(timezone.localdate() + timedelta(days=2)).isoformat())
        inverse = undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        task.refresh_from_db()
        self.assertTrue(task.is_deleted)
        self.assertEqual(self.dates(task), {})
        self.assertEqual(self.collection(task)[1], [])
        undo(actor(), {"token": inverse["inverse"]["token"], "orgRevision": 1})
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertEqual(len(self.dates(task)), 2)
        self.assertEqual(len(self.collection(task)[1]), 1)

    def test_creation_failure_leaves_no_task_or_partial_date_position(self):
        from .task_acceptance_positions import personal_positions
        def write_then_fail(*args, **kwargs):
            personal_positions(*args, **kwargs)
            raise TaskDomainError("补位失败", code="RECEIVER_MAP_UNAVAILABLE", status=409)
        with patch("task_management_api.task_acceptance_positions.personal_positions", side_effect=write_then_fail):
            response = operations(actor(data=self.command(action="create", type="task",
                task={"content": "失败创建", "assigneeUserIds": ["me"]})))
        self.assertEqual(response.status_code, 409)
        self.assertFalse(TaskItem.objects.exists())
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="daily").exists())
        self.assertFalse(TaskMindMapOperation.objects.exists())


class HistoricalAcceptancePositionRepairTests(TestCase):
    def setUp(self):
        from scripts import repair_self_acceptance_positions_20261130 as repair
        self.repair = repair
        self.workspace = TaskWorkspace.objects.create(document_storage_version=1)
        self.tasks = [TaskItem.objects.create(content="待补位", created_by_user_id="me", assignee_user_id="me",
            origin_scope="person", source_scope="person", start_date=timezone.localdate() - timedelta(days=1)) for _ in range(2)]
        for name, value in (("TASK_IDS", [task.pk for task in self.tasks]), ("OWNER", "me")):
            mocked = patch.object(repair, name, value)
            mocked.start()
            self.addCleanup(mocked.stop)

    def test_repair_adds_today_only_and_is_idempotent(self):
        before = list(TaskItem.objects.order_by("pk").values())
        result = self.repair.run(expected_digest=self.repair.run()["digest"])
        self.assertEqual(result["changed"], 2)
        document = TaskMindMapDocument.objects.get()
        self.assertEqual(document.effective_date, timezone.localdate())
        self.assertEqual([row["type"] for row in document.document["nodes"]], ["text", "reference", "reference"])
        self.assertEqual(list(TaskItem.objects.order_by("pk").values()), before)
        self.assertEqual(TaskHistoryLog.objects.count(), 2)
        self.assertEqual(self.repair.run(expected_digest=self.repair.run()["digest"]), {"changed": 0, "alreadyCompleted": True})

    def test_task_change_invalidates_reviewed_plan(self):
        plan = self.repair.run()
        TaskItem.objects.filter(pk=self.tasks[0].pk).update(content="后续编辑")
        with self.assertRaisesRegex(RuntimeError, "Data changed"):
            self.repair.run(expected_digest=plan["digest"])
        self.assertFalse(TaskMindMapDocument.objects.exists())

    def test_reassignment_blocks_repair(self):
        TaskItem.objects.filter(pk=self.tasks[0].pk).update(assignee_user_id="other")
        with self.assertRaisesRegex(RuntimeError, "eligible"):
            self.repair.run()
        self.assertFalse(TaskMindMapDocument.objects.exists())

    def test_audit_failure_rolls_back_documents_and_marker(self):
        plan = self.repair.run()
        with patch.object(TaskHistoryLog.objects, "create", side_effect=RuntimeError("audit failed")):
            with self.assertRaisesRegex(RuntimeError, "audit failed"):
                self.repair.run(expected_digest=plan["digest"])
        self.assertFalse(TaskMindMapDocument.objects.exists())
        self.assertFalse(TaskMindMapOperation.objects.exists())
        self.workspace.refresh_from_db()
        self.assertEqual(self.workspace.revision, plan["workspaceRevision"])
