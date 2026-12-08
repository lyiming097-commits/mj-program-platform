import json
import uuid
from datetime import date
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, TestCase

from . import task_document as graph
from .models import TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskTreeNode, TaskWorkspace
from .task_document_service import execute
from .task_document_views import projection
from .task_permissions import TaskDomainError


def request(user="me"):
    req = RequestFactory().post("/api/task-management/task-maps/operations")
    req.auth_user_id = req.auth_actor_user_id = user
    req.auth_user_name = user
    req.auth_can_use_system_admin = False
    req._task_company_admin = False
    return req


class TaskDocumentStructureTests(SimpleTestCase):
    def test_personal_plan_scope_uses_a_bounded_calendar_and_selected_week(self):
        from django.http import QueryDict
        from .task_document_workspace import personal_plan_scope

        scope = personal_plan_scope(QueryDict(
            "personalPlan=calendar&calendarStart=2026-11-30&planDay=2026-12-02"))
        self.assertEqual(scope, {"mode": "calendar",
            "ranges": [["2026-11-30", "2027-01-10"], ["2026-11-30", "2026-12-06"]],
            "selectedDate": "2026-12-02", "history": False, "collection": False})
        self.assertIsNone(personal_plan_scope(QueryDict("view=personal_work")))
        with self.assertRaises(TaskDomainError):
            personal_plan_scope(QueryDict(
                "personalPlan=calendar&calendarStart=2026-11-29&planDay=2026-12-02"))

    def test_references_can_repeat_on_sibling_and_ancestor_paths(self):
        doc = graph.new_document()
        doc = graph.insert(doc, [{"id": "a", "parentId": "", "type": "task", "taskId": "1"},
            {"id": "b", "parentId": "", "type": "reference", "taskId": "1"}], target_id="root")
        self.assertEqual(graph.task_ids(doc), ["1"])
        self.assertEqual(len(doc["nodes"]), 3)
        nested = graph.move(doc, ["b"], target_id="a")
        copied = graph.copy_branch(nested, ["a"])
        nested = graph.insert(nested, copied, target_id="b")
        self.assertEqual(graph.index(nested)["b"]["parentId"], "a")
        self.assertEqual(graph.task_ids(nested), ["1"])
        self.assertEqual(len(nested["nodes"]), 5)
        with self.assertRaises(graph.DocumentError):
            graph.move(nested, ["a"], target_id="b")
        self.assertEqual(doc["nodes"][2]["parentId"], "root")

    def test_cycle_disconnected_duplicate_and_business_fields_rejected(self):
        invalid = [
            [{"id": "a", "parentId": "root", "type": "task", "taskId": "1"},
             {"id": "b", "parentId": "a", "type": "task", "taskId": "1"}],
            [{"id": "a", "parentId": "root", "type": "text", "text": "a"},
             {"id": "a", "parentId": "root", "type": "text", "text": "duplicate node"}],
            [{"id": "a", "parentId": "b", "type": "text", "text": "a"},
             {"id": "b", "parentId": "a", "type": "text", "text": "b"}],
            [{"id": "a", "parentId": "root", "type": "text", "text": "a", "taskId": "1"}],
            [{"id": "a", "parentId": "root", "type": "task", "taskId": "1", "text": "标题"}],
            [{"id": "a", "parentId": "root", "type": "reference", "taskId": "1", "startDate": "2026-01-01"}],
        ]
        for rows in invalid:
            with self.subTest(rows=rows), self.assertRaises(graph.DocumentError):
                doc = graph.new_document()
                doc["nodes"].extend(rows)
                graph.validate(doc)

    def test_repeated_references_still_obey_node_depth_limit(self):
        doc = graph.new_document()
        parent = "root"
        for depth in range(graph.MAX_DEPTH + 1):
            key = f"ref-{depth}"
            doc["nodes"].append({"id": key, "parentId": parent, "type": "reference", "taskId": "1"})
            parent = key
        with self.assertRaises(graph.DocumentError):
            graph.validate(doc)
        doc["nodes"].pop()
        graph.validate(doc)

    def test_move_preserves_subtree_and_remove_promotes_unselected_children(self):
        doc = graph.new_document()
        doc = graph.insert(doc, [
            {"id": "a", "parentId": "", "type": "text", "text": "A"},
            {"id": "b", "parentId": "a", "type": "reference", "taskId": "1"},
            {"id": "c", "parentId": "", "type": "text", "text": "C"},
        ], target_id="root")
        moved = graph.move(doc, ["a", "b"], target_id="c")
        self.assertEqual(graph.index(moved)["a"]["parentId"], "c")
        self.assertEqual(graph.index(moved)["b"]["parentId"], "a")
        deleted = graph.remove(moved, ["a"])
        self.assertEqual(graph.index(deleted)["b"]["parentId"], "c")
        self.assertEqual(graph.index(doc)["a"]["parentId"], "root")

    def test_copy_uses_new_node_ids_and_existing_task_ids(self):
        doc = graph.insert(graph.new_document(), [
            {"id": "a", "parentId": "", "type": "text", "text": "A"},
            {"id": "b", "parentId": "a", "type": "task", "taskId": "1"},
        ], target_id="root")
        copied = graph.copy_branch(doc, ["a", "b"])
        self.assertEqual(len(copied), 2)
        self.assertEqual(copied[1]["type"], "reference")
        self.assertEqual(copied[1]["taskId"], "1")
        self.assertEqual(copied[1]["parentId"], copied[0]["id"])
        self.assertFalse({"a", "b"} & {row["id"] for row in copied})


class TaskDocumentServiceTests(TestCase):
    def setUp(self):
        self.workspace = TaskWorkspace.objects.create(key="default", owner_user_id="me", revision=1, document_storage_version=1)
        self.map = TaskMindMapDocument.objects.create(key="tree:me", scope="person", owner_user_id="me",
            document=graph.new_document())
        self.directory = ([], [{"userId": user, "name": user, "status": "active", "accountStatus": "enabled"}
            for user in ("me", "other")], 1)
        for name in ("_preflight_directory_mutation", "_refresh_directory_mutation"):
            patcher = patch("task_management_api.task_views." + name, return_value=self.directory)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch("task_management_api.task_views._org_snapshot", return_value=self.directory)
        patcher.start()
        self.addCleanup(patcher.stop)

    def command(self, **values):
        self.map.refresh_from_db()
        return {"operationId": str(uuid.uuid4()), "mapId": str(self.map.pk),
            "mapVersions": {str(self.map.pk): self.map.revision}, "orgRevision": 1, **values}

    def test_text_create_and_edit_never_create_business_records(self):
        saved = execute(request(), self.command(action="create", type="text", text="普通文字"))
        self.assertFalse(TaskItem.objects.exists())
        self.assertFalse(TaskTreeNode.objects.exists())
        execute(request(), self.command(action="rename", nodeIds=saved["nodeIds"], text=""))
        self.map.refresh_from_db()
        self.assertEqual(self.map.document["nodes"][-1]["text"], "")
        self.assertEqual(TaskMindMapOperation.objects.count(), 2)

    def test_task_create_is_atomic_and_shares_one_id_with_references(self):
        saved = execute(request(), self.command(action="create", type="task", task={"content": "业务任务"}))
        task = TaskItem.objects.get()
        self.assertEqual(str(task.pk), saved["taskId"])
        self.assertEqual(task.original_document_id, self.map.pk)
        self.assertFalse(TaskTreeNode.objects.exists())
        reference = execute(request(), self.command(action="create", type="reference", taskId=str(task.pk),
            targetId=saved["nodeIds"][0]))
        nested = execute(request(), self.command(action="create", type="reference", taskId=str(task.pk),
            targetId=reference["nodeIds"][0]))
        self.map.refresh_from_db()
        self.assertEqual(self.map.task_ids, [str(task.pk)])
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertNotEqual(reference["nodeIds"], saved["nodeIds"])
        self.assertEqual(graph.index(self.map.document)[nested["nodeIds"][0]]["parentId"], reference["nodeIds"][0])
        data = projection(request(), self.map, self.workspace)
        self.assertEqual(len(data["tasks"]), 1)
        self.assertNotIn("text", self.map.document["nodes"][-1])

    def test_retry_is_idempotent_and_old_revision_does_not_overwrite(self):
        body = self.command(action="create", type="text", text="唯一")
        first = execute(request(), body)
        replay = execute(request(), body)
        self.assertTrue(replay["replayed"])
        self.assertEqual(first["nodeIds"], replay["nodeIds"])
        with self.assertRaises(TaskDomainError) as error:
            execute(request(), {**body, "text": "偷换内容"})
        self.assertEqual(error.exception.code, "MAP_OPERATION_REUSED")
        with self.assertRaises(TaskDomainError) as error:
            execute(request(), {**body, "operationId": str(uuid.uuid4())})
        self.assertEqual(error.exception.code, "MAP_REVISION_CONFLICT")
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 2)

    def test_failed_parent_rolls_back_created_task_and_receipt(self):
        with self.assertRaises(graph.DocumentError):
            execute(request(), self.command(action="create", type="task", task={"content": "不该留下"},
                targetId="root", placement="before"))
        self.assertFalse(TaskItem.objects.exists())
        self.assertFalse(TaskMindMapOperation.objects.exists())

    def test_cross_map_transfer_keeps_task_and_moves_canonical_pointer(self):
        created = execute(request(), self.command(action="create", type="task", task={"content": "同一任务"}))
        other = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person",
            owner_user_id="me", document=graph.new_document("备忘录"))
        body = self.command(action="transfer", nodeIds=created["nodeIds"], destinationMapId=str(other.pk))
        body["mapVersions"][str(other.pk)] = 0
        execute(request(), body)
        task = TaskItem.objects.get()
        self.assertEqual(task.original_document_id, other.pk)
        self.assertEqual(task.source_user_id, "me")
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 1)

    def test_position_authority_does_not_grant_source_content_access(self):
        task = TaskItem.objects.create(content="不能泄露", source_scope="person", source_user_id="other",
            created_by_user_id="other", origin_scope="person", origin_user_id="other")
        self.map.document = graph.insert(self.map.document, [{"id": "secret", "parentId": "",
            "type": "reference", "taskId": str(task.pk)}], target_id="root")
        self.map.save()
        data = projection(request(), self.map, self.workspace)
        self.assertEqual(len(data["document"]["nodes"]), 1)
        self.assertFalse(data["tasks"])
        with self.assertRaises(TaskDomainError):
            execute(request(), self.command(action="reference", nodeIds=["secret"]))

    def test_conversion_detaches_all_references_and_cannot_restore_old_link(self):
        saved = execute(request(), self.command(action="create", type="task", task={"content": "只有标题保留"}))
        task = TaskItem.objects.get()
        ref = execute(request(), self.command(action="create", type="reference", taskId=str(task.pk)))
        execute(request(), self.command(action="convert", nodeIds=saved["nodeIds"], type="text",
            taskVersions={str(task.pk): task.version}))
        task.refresh_from_db()
        self.map.refresh_from_db()
        self.assertTrue(task.is_deleted)
        self.assertIsNone(task.original_document_id)
        self.assertTrue(all(row["type"] == "text" for row in self.map.document["nodes"]))
        execute(request(), self.command(action="convert", nodeIds=ref["nodeIds"], type="task"))
        created = TaskItem.objects.get(is_deleted=False)
        self.assertNotEqual(created.pk, task.pk)
        self.assertEqual(created.content, task.content)
        self.assertFalse(TaskTreeNode.objects.exists())

    def test_deleting_original_detaches_other_map_refs_and_keeps_their_children(self):
        saved = execute(request(), self.command(action="create", type="task", task={"content": "删除本体"}))
        task = TaskItem.objects.get()
        other = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person", owner_user_id="me",
            task_ids=[str(task.pk)],
            document=graph.insert(graph.new_document(), [
                {"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk)},
                {"id": "note", "parentId": "ref", "type": "text", "text": "仍保留"}], target_id="root"))
        execute(request(), self.command(action="delete", nodeIds=saved["nodeIds"], taskVersions={str(task.pk): task.version}))
        other.refresh_from_db()
        self.assertEqual(graph.index(other.document)["note"]["parentId"], "ref")
        self.assertEqual(graph.index(other.document)["ref"]["type"], "text")
        self.assertEqual(graph.index(other.document)["ref"]["text"], task.content)
        self.assertNotIn("taskId", graph.index(other.document)["ref"])

    def test_malformed_destination_is_domain_error_and_rolls_back(self):
        saved = execute(request(), self.command(action="create", type="text", text="留下"))
        with self.assertRaises(TaskDomainError):
            execute(request(), self.command(action="transfer", nodeIds=saved["nodeIds"], destinationMapId="not-uuid"))
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 2)

    def test_legacy_ui_intents_write_only_document_text(self):
        self.map.key, self.map.kind = "collection:me", "collection"
        self.map.save()
        envelope = {"operationId": str(uuid.uuid4()), "method": "createTask",
            "args": [{"displayType": "label", "content": "文档内文字", "treeScope": "person", "treeUserId": "me"}],
            "orgRevision": 1, "context": {"mapVersions": {str(self.map.pk): 0}}}
        created = execute(request(), envelope)
        self.assertFalse(TaskItem.objects.exists())
        self.map.refresh_from_db()
        edited = {**envelope, "operationId": str(uuid.uuid4()), "method": "updateTask",
            "args": [f"text:{self.map.pk}:{created['nodeIds'][0]}", {"content": "已修改"}],
            "context": {"mapVersions": {str(self.map.pk): self.map.revision}}}
        execute(request(), edited)
        self.map.refresh_from_db()
        self.assertEqual(self.map.document["nodes"][-1]["text"], "已修改")

    def test_rollover_moves_original_and_preserves_existing_duplicate_reference(self):
        from .models import TaskTodoTimelineCursor
        from .task_document_daily import ensure_current, day_document
        self.map.kind = "daily"
        self.map.effective_date = date(2026, 11, 18)
        self.map.key = "daily:me:2026-11-18"
        self.map.save()
        with patch("task_management_api.task_views.todo_timeline.require_task_creation_date"), patch(
                "django.utils.timezone.localdate", return_value=date(2026, 11, 18)):
            original = execute(request(), self.command(action="create", type="task", task={"content": "顺延"}))
        task = TaskItem.objects.get()
        target = day_document("me", date(2026, 11, 19))
        target.document = graph.insert(target.document, [{"id": "already", "parentId": "", "type": "reference",
            "taskId": str(task.pk)}], target_id="root")
        target.save()
        TaskTodoTimelineCursor.objects.create(owner_user_id="me", started_on=date(2026, 11, 18),
            rolled_through=date(2026, 11, 18), arrangements_enabled=True)
        ensure_current("me", today=date(2026, 11, 19))
        task.refresh_from_db()
        target.refresh_from_db()
        self.map.refresh_from_db()
        self.assertEqual(task.original_document_id, target.pk)
        self.assertEqual(len(self.map.document["nodes"]), 1)
        self.assertEqual([row["type"] for row in target.document["nodes"]], ["text", "reference", "task"])
        self.assertEqual(task.original_document_node_id, original["nodeIds"][0])
        self.assertFalse(TaskTreeNode.objects.exists())
        # A repeated initialization must not append a third occurrence.
        ensure_current("me", today=date(2026, 11, 19))
        target.refresh_from_db()
        self.assertEqual(len(target.document["nodes"]), 3)

    def test_copy_clears_completed_state_and_dates_and_has_independent_identity(self):
        saved = execute(request(), self.command(action="create", type="task", task={"content": "完成任务",
            "startDate": "2026-11-01", "estimatedCompletionDate": "2026-11-12"}))
        task = TaskItem.objects.get()
        task.workflow_stage = "completed"
        task.save()
        result = execute(request(), self.command(action="copy", nodeIds=saved["nodeIds"],
            taskVersions={str(task.pk): task.version}))
        clone = TaskItem.objects.exclude(pk=task.pk).get()
        self.assertEqual(clone.workflow_stage, "processing")
        self.assertEqual(clone.assignee_user_id, "")
        self.assertIsNone(clone.start_date)
        self.assertIsNone(clone.estimated_completion_date)
        self.assertIsNone(clone.ended_at)
        self.assertEqual(clone.content, task.content)
        self.assertEqual(clone.original_document_id, self.map.pk)
        self.assertNotEqual(clone.original_document_node_id, task.original_document_node_id)
        self.assertFalse(TaskTreeNode.objects.exists())

    def test_undo_original_conversion_restores_shared_identity_and_rejects_stale_graph(self):
        from .task_document_undo import undo
        saved = execute(request(), self.command(action="create", type="task", task={"content": "可撤销"}))
        task = TaskItem.objects.get()
        ref = execute(request(), self.command(action="create", type="reference", taskId=str(task.pk)))
        converted = execute(request(), self.command(action="convert", type="text", nodeIds=saved["nodeIds"],
            taskVersions={str(task.pk): task.version}))
        undone = undo(request(), {"token": converted["undo"]["token"], "orgRevision": 1})
        self.map.refresh_from_db()
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertEqual(graph.index(self.map.document)[saved["nodeIds"][0]]["type"], "task")
        self.assertEqual(graph.index(self.map.document)[ref["nodeIds"][0]]["type"], "reference")
        self.assertEqual(task.original_document_id, self.map.pk)
        self.assertTrue(undo(request(), {"token": converted["undo"]["token"], "orgRevision": 1})["replayed"])
        with self.assertRaises(TaskDomainError) as caught:
            undo(request(), {"token": ref["undo"]["token"], "orgRevision": 1})
        self.assertEqual(caught.exception.code, "UNDO_STATE_CONFLICT")

    def test_document_workspace_loads_without_legacy_positions(self):
        from .task_document_workspace import payload
        from .models import TaskUserView
        view = TaskUserView.objects.create(owner_user_id="me", name="项目", root_name="项目")
        self.map.view = view
        self.map.key = f"view:{view.pk}"
        self.map.save()
        execute(request(), self.command(action="create", type="task", task={"content": "独立内容"}))
        execute(request(), self.command(action="create", type="text", text="文档内文本"))
        self.workspace.document_storage_version = 1
        self.workspace.save()
        result = payload(request(), view="person", tree_view_id=view.pk)
        self.assertEqual(result["documentStorageVersion"], 1)
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(len(result["taskMapDocuments"][0]["document"]["nodes"]), 3)
        self.assertEqual(result["nodes"], [])
        self.assertFalse(TaskTreeNode.objects.exists())

    def test_old_pool_roundtrip_cannot_remove_receiver_position_or_reaccept_task(self):
        from .task_document_daily import day_document
        from .task_pool import scheduled_counts
        from django.utils import timezone
        self.workspace.document_storage_version = 1
        self.workspace.save()
        self.map = day_document("me", timezone.localdate())
        saved = execute(request(), self.command(action="create", type="task", task={"content": "返回任务池"}))
        execute(request(), self.command(action="create", type="text", text="子级笔记", targetId=saved["nodeIds"][0]))
        task = TaskItem.objects.get()
        def pool_command(action, pool_version, sources):
            self.map.refresh_from_db()
            spec = {"effectiveDate": timezone.localdate().isoformat(), "dailyArrangement": True,
                "baseVersion": self.map.revision, "target": {"kind": "day"}}
            return {"operationId": str(uuid.uuid4()), "method": "changeTaskPool", "orgRevision": 1,
                "context": {"mapVersions": {str(self.map.pk): self.map.revision}},
                "args": [{"action": action, "poolVersion": pool_version, "sources": sources,
                    "targetTimeline" if action == "arrange" else "sourceTimeline": spec}]}
        for action, sources in (("return", [{"kind": "category", "id": f"map:{self.map.pk}:{saved['nodeIds'][0]}"}]),
                ("arrange", [{"kind": "task", "id": str(task.pk)}])):
            with self.subTest(action=action), self.assertRaises(TaskDomainError) as error:
                execute(request(), pool_command(action, 0, sources))
            self.assertEqual(error.exception.code, "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        task.refresh_from_db()
        self.map.refresh_from_db()
        self.assertEqual(task.original_document_id, self.map.pk)
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="pool").exists())
        self.assertEqual(len(self.map.document["nodes"]), 3)
        self.assertEqual(scheduled_counts("me")[task.pk], 2)
        collection = TaskMindMapDocument.objects.get(key="collection:me")
        self.assertEqual(collection.task_ids, [str(task.pk)])

    def test_inactive_storage_cannot_create_a_second_authority(self):
        self.workspace.document_storage_version = 0
        self.workspace.save()
        with self.assertRaises(TaskDomainError) as caught:
            execute(request(), self.command(action="create", type="text", text="拒绝"))
        self.assertEqual(caught.exception.code, "DOCUMENT_STORAGE_DISABLED")
        self.assertFalse(TaskMindMapOperation.objects.exists())

    def test_collection_arranged_into_date_creates_reference_and_preserves_dates(self):
        from .task_document_daily import day_document
        from django.utils import timezone
        self.map.kind, self.map.key = "collection", "collection:me"
        self.map.save()
        saved = execute(request(), self.command(action="create", type="task", task={"content": "安排",
            "startDate": "2026-11-01", "estimatedCompletionDate": "2026-12-01", "assigneeUserIds": []}))
        target = day_document("me", timezone.localdate())
        self.map.refresh_from_db()
        result = execute(request(), {"operationId": str(uuid.uuid4()), "method": "moveTodoTimelineNodes",
            "orgRevision": 1, "context": {"mapVersions": {str(self.map.pk): self.map.revision, str(target.pk): 0}},
            "args": [{"effectiveDate": target.effective_date.isoformat(), "dailyArrangement": True,
                "sources": [{"kind": "category", "id": f"map:{self.map.pk}:{saved['nodeIds'][0]}"}],
                "target": {"kind": "day"}}]})
        task = TaskItem.objects.get()
        self.map.refresh_from_db()
        target.refresh_from_db()
        self.assertEqual(task.original_document_id, self.map.pk)
        self.assertEqual(len(self.map.document["nodes"]), 2)
        self.assertEqual(target.document["nodes"][1]["type"], "reference")
        self.assertEqual(task.start_date, date(2026, 11, 1))
        self.assertEqual(task.estimated_completion_date, date(2026, 12, 1))

    def test_cross_document_transfer_preserves_both_colliding_node_positions(self):
        saved = execute(request(), self.command(action="create", type="task", task={"content": "移动本体"}))
        original_id = saved["nodeIds"][0]
        target = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person", owner_user_id="me",
            document=graph.insert(graph.new_document(), [{"id": original_id, "parentId": "", "type": "text", "text": "保留"}], target_id="root"))
        self.map.refresh_from_db()
        result = execute(request(), self.command(action="transfer", nodeIds=[original_id], destinationMapId=str(target.pk),
            mapVersions={str(self.map.pk): self.map.revision, str(target.pk): 0}))
        target.refresh_from_db()
        task = TaskItem.objects.get()
        self.assertNotEqual(result["nodeIds"][0], original_id)
        self.assertEqual(len(target.document["nodes"]), 3)
        self.assertEqual(task.original_document_node_id, result["nodeIds"][0])
        self.assertEqual(task.original_document_id, target.pk)

    def test_cross_pane_relative_reference_uses_source_revision_and_destination_anchor(self):
        saved = execute(request(), self.command(action="create", type="task", task={"content": "原任务"}))
        target = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person", owner_user_id="me",
            document=graph.insert(graph.new_document(), [{"id": "anchor", "parentId": "", "type": "text", "text": "末尾"}], target_id="root"))
        self.map.refresh_from_db()
        command = {"operationId": str(uuid.uuid4()), "method": "referenceAcrossViews", "orgRevision": 1,
            "context": {"mapVersions": {str(self.map.pk): self.map.revision, str(target.pk): 0}},
            "args": [{"sources": [{"kind": "task", "id": f"map:{self.map.pk}:{saved['nodeIds'][0]}"}],
                "targetTimeline": {"target": {"kind": "category", "id": f"map:{target.pk}:anchor"}}, "placement": "before"}]}
        execute(request(), command)
        target.refresh_from_db()
        self.assertEqual(target.document["nodes"][-1]["id"], "anchor")
        self.assertEqual(target.document["nodes"][1]["type"], "reference")
        with self.assertRaises(TaskDomainError) as caught:
            execute(request(), {**command, "operationId": str(uuid.uuid4())})
        self.assertEqual(caught.exception.code, "MAP_REVISION_CONFLICT")

    def test_direct_reference_is_authorized_and_does_not_create_task_body(self):
        saved = execute(request(), self.command(action="create", type="task", task={"content": "被引用"}))
        self.map.refresh_from_db()
        execute(request(), {"operationId": str(uuid.uuid4()), "method": "createTaskNode", "orgRevision": 1,
            "context": {"mapVersions": {str(self.map.pk): self.map.revision}},
            "args": [{"taskId": saved["taskId"], "targetNodeId": f"map:{self.map.pk}:root"}]})
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 3)
        self.assertEqual(TaskItem.objects.count(), 1)

    def test_delete_selection_intent_deletes_instead_of_moving(self):
        saved = execute(request(), self.command(action="create", type="task", task={"content": "删除"}))
        task = TaskItem.objects.get()
        self.map.refresh_from_db()
        execute(request(), {"operationId": str(uuid.uuid4()), "method": "actOnTodoTimelineNodes", "orgRevision": 1,
            "context": {"mapVersions": {str(self.map.pk): self.map.revision}},
            "args": [{"action": "delete-selection", "sources": [{"kind": "category",
                "id": f"map:{self.map.pk}:{saved['nodeIds'][0]}", "taskVersion": task.version}]}]})
        self.map.refresh_from_db()
        task.refresh_from_db()
        self.assertTrue(task.is_deleted)
        self.assertEqual(len(self.map.document["nodes"]), 1)

    def test_supervised_document_read_uses_subject_permissions_and_is_readonly(self):
        from .task_document_views import document_item
        self.map.kind, self.map.key = "collection", "collection:me"
        self.map.save()
        execute(request(), self.command(action="create", type="task", task={"content": "本人私有"}))
        viewer = request("other")
        viewer.method = "GET"
        with patch("task_management_api.task_views._personal_work_people", return_value=[{"userId": "me"}, {"userId": "other"}]):
            response = document_item(viewer, self.map.pk)
        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content)["item"]
        self.assertEqual(body["tasks"][0]["content"], "本人私有")
        self.assertFalse(body["canManage"])
        self.assertTrue(all(not row["canMoveNode"] for row in body["nodeCapabilities"].values()))

    def test_old_structure_writes_and_undo_are_guarded_but_business_edit_is_allowed(self):
        from .task_document_guard import obsolete_write
        for path, method, body in [("tasks", "POST", {}), ("tasks/1", "DELETE", {}),
                ("tasks/1", "PATCH", {"parentId": 2}), ("task-nodes/1/move", "POST", {}),
                ("undo", "POST", {"token": "old"})]:
            self.assertTrue(obsolete_write("/api/task-management/" + path, method, body))
        self.assertFalse(obsolete_write("/api/task-management/tasks/1", "PATCH", {"content": "改标题"}))
        self.assertFalse(obsolete_write("/api/task-management/undo", "POST", {"token": "map:123"}))


class TaskDocumentMigrationTests(TestCase):
    def test_migration_embeds_text_preserves_task_ids_and_retires_old_authorities(self):
        from .task_document_migration import build_plan, apply_plan
        workspace = TaskWorkspace.objects.create(key="default", owner_user_id="me")
        label = TaskItem.objects.create(content="普通文本", is_task=False, workflow_stage="", start_date=None, created_by_user_id="me", origin_scope="company")
        parent = TaskTreeNode.objects.create(task=label, tree_scope="company", display_type="label")
        task = TaskItem.objects.create(content="独立任务", created_by_user_id="me", origin_scope="company")
        node = TaskTreeNode.objects.create(task=task, tree_scope="company", parent_node=parent)
        plan = build_plan()
        self.assertEqual(plan["problems"], [])
        apply_plan(plan["fingerprint"], activate=True)
        document = TaskMindMapDocument.objects.get(key="company")
        task.refresh_from_db()
        label.refresh_from_db()
        workspace.refresh_from_db()
        self.assertEqual(graph.index(document.document)[str(parent.pk)]["type"], "text")
        self.assertEqual(graph.index(document.document)[str(node.pk)]["taskId"], str(task.pk))
        self.assertEqual(task.original_document_id, document.pk)
        self.assertTrue(label.is_deleted)
        self.assertFalse(TaskTreeNode.objects.filter(is_deleted=False).exists())
        self.assertEqual(workspace.document_storage_version, 1)
        with self.assertRaises(graph.DocumentError):
            apply_plan(plan["fingerprint"], activate=True)

    def test_daily_original_replaces_backing_node_and_memo_is_separate(self):
        from .models import TaskTodoTimelineVersion
        from .task_document_migration import build_plan
        TaskWorkspace.objects.create(key="default", owner_user_id="me")
        task = TaskItem.objects.create(content="日期本体", created_by_user_id="me", origin_scope="person", personal_work_owner_id="me")
        backing = TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="me")
        TaskTodoTimelineVersion.objects.create(owner_user_id="me", effective_date=date(2026, 11, 18), date_only=True,
            categories=[{"id": "12", "name": "日期本体", "contentTaskId": str(task.pk), "isOriginal": True, "displayType": "task"}])
        TaskTodoTimelineVersion.objects.create(owner_user_id="me", effective_date=date(1, 1, 1), categories=[
            {"id": "13", "name": "备忘录", "defaultRole": "memo"}, {"id": "14", "parentId": "13", "name": "笔记"}])
        plan = build_plan()
        self.assertEqual(plan["problems"], [])
        docs = {entry["key"]: entry for entry in plan["documents"]}
        self.assertEqual(len(docs["collection:me"]["document"]["nodes"]), 1)
        self.assertEqual(docs["memo:me"]["document"]["nodes"][1]["text"], "笔记")
        self.assertEqual(plan["originals"][str(task.pk)][0], docs["daily:me:2026-11-18"]["id"])
        self.assertNotIn("tree:me", docs)
