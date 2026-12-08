"""Behavior at day boundaries and bounded document membership reads."""
from datetime import date, datetime, timedelta, timezone as datetime_timezone
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from . import task_document as graph, task_pool, task_views as api
from .models import TaskItem, TaskMindMapDocument, TaskPoolState, TaskTodoTimelineCursor
from .task_document_daily import day_document, ensure_current
from .task_document_service import execute
from . import test_task_documents as fixtures


class TaskDocumentRuntimeTests(TestCase):
    setUp = fixtures.TaskDocumentServiceTests.setUp
    command = fixtures.TaskDocumentServiceTests.command

    def create_task(self, title, **extra):
        # Simulate creation on the real source day, then advance the clock.
        with patch("django.utils.timezone.localdate", return_value=self.map.effective_date or timezone.localdate()):
            result = execute(fixtures.request(), self.command(action="create", type="task",
                task={"content": title, "assigneeUserId": "me", **extra}))
        return TaskItem.objects.get(pk=result["taskId"]), result["nodeIds"][0]

    def test_pool_membership_uses_one_document_query_for_many_days(self):
        task, _ = self.create_task("未结束")
        initial_count = task_pool.scheduled_counts("me", workspace=self.workspace).get(task.pk, 0)
        for offset in range(25):
            document = day_document("me", date(2026, 10, 1) + timedelta(days=offset))
            document.document = graph.insert(document.document, [
                {"id": "position", "parentId": "", "type": "reference", "taskId": str(task.pk)}
            ], target_id="root")
            document.task_ids = [str(task.pk)]
            document.save()
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(task_pool.scheduled_counts("me", workspace=self.workspace), {task.pk: initial_count + 25})
        self.assertEqual(len(queries), 1)

    def test_pool_summary_position_queries_do_not_grow_per_task(self):
        self.create_task("任务1")
        TaskItem.objects.update(acceptance_state="pending_acceptance")

        def document_reads():
            with CaptureQueriesContext(connection) as queries:
                result = task_pool.payload_for(api, fixtures.request(), self.workspace,
                    TaskPoolState(owner_user_id="me"))
            return len(result["items"]), sum('FROM "task_mindmap_documents"' in row["sql"] for row in queries)

        count, reads = document_reads()
        self.assertEqual(count, 1)
        for index in range(2, 10):
            self.create_task(f"任务{index}")
        TaskItem.objects.update(acceptance_state="pending_acceptance")
        count, more_reads = document_reads()
        self.assertEqual(count, 9)
        self.assertEqual(more_reads, reads)

    def test_pending_pool_ignores_existing_plan_positions_and_deduplicates_tasks(self):
        from django.http import QueryDict
        planned, _ = self.create_task("同名任务")
        available, _ = self.create_task("同名任务")
        TaskItem.objects.update(acceptance_state="pending_acceptance")

        def pool_ids():
            req = fixtures.request()
            req.method = "GET"
            req.GET = QueryDict("includeScheduled=1")  # Retired clients cannot bypass membership.
            response = task_pool.task_pool(req)
            self.assertEqual(response.status_code, 200, response.content)
            import json
            rows = json.loads(response.content)["pool"]["items"]
            self.assertEqual(len(rows), len({row["task"]["id"] for row in rows}))
            return {row["task"]["id"] for row in rows}

        self.assertEqual(pool_ids(), {str(planned.pk), str(available.pk)})
        for kind in ("daily", "collection", "memo"):
            with self.subTest(kind=kind):
                doc = (day_document("me", timezone.localdate()) if kind == "daily" else
                    TaskMindMapDocument.objects.get_or_create(key=f"{kind}:me", defaults={"kind": kind,
                        "scope": "person", "owner_user_id": "me", "document": graph.new_document()})[0])
                doc.document = graph.insert(doc.document, [
                    {"id": str(i), "parentId": "", "type": "reference", "taskId": str(planned.pk)}
                    for i in (1, 2)], target_id="root")
                doc.task_ids = graph.task_ids(doc.document)
                doc.save()
                self.assertEqual(pool_ids(), {str(planned.pk), str(available.pk)})
                doc.document = graph.remove(doc.document, ["1"])
                doc.save()
                self.assertEqual(pool_ids(), {str(planned.pk), str(available.pk)})
                doc.document = graph.remove(doc.document, ["2"])
                doc.task_ids = graph.task_ids(doc.document)
                doc.save()
                self.assertEqual(pool_ids(), {str(planned.pk), str(available.pk)})
        TaskItem.objects.filter(pk=planned.pk).update(acceptance_state="accepted")
        self.assertEqual(pool_ids(), {str(available.pk)})

    def test_missing_cursor_carries_old_unfinished_work_without_deduplicating_today(self):
        today = date(2026, 11, 19)
        yesterday = today - timedelta(days=1)
        self.map = day_document("me", yesterday)
        task, original_id = self.create_task("连续安排", startDate="2026-12-01", estimatedCompletionDate="2026-12-10")
        target = day_document("me", today)
        target.document = graph.insert(target.document, [
            {"id": "already-there", "parentId": "", "type": "reference", "taskId": str(task.pk)}
        ], target_id="root")
        target.task_ids = [str(task.pk)]
        target.save()
        self.assertFalse(TaskTodoTimelineCursor.objects.filter(owner_user_id="me").exists())
        ensure_current("me", today=today)
        task.refresh_from_db()
        self.map.refresh_from_db()
        target.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 1)
        positions = [row for row in target.document["nodes"] if row.get("taskId") == str(task.pk)]
        self.assertEqual(len(positions), 2)
        self.assertEqual([row["id"] for row in positions if row["type"] == "task"], [original_id])
        self.assertEqual(task.original_document_id, target.pk)
        self.assertEqual(task.start_date, date(2026, 12, 1))
        self.assertEqual(task.estimated_completion_date, date(2026, 12, 10))
        before = target.document
        ensure_current("me", today=today)
        target.refresh_from_db()
        self.assertEqual(target.document, before)

    def test_finished_parent_is_only_carried_as_context_and_siblings_stay_behind(self):
        today = date(2026, 11, 19)
        yesterday = today - timedelta(days=1)
        self.map = day_document("me", yesterday)
        parent, parent_id = self.create_task("已结束父任务")
        child, child_id = self.create_task("未完成子任务")
        sibling, sibling_id = self.create_task("无关的已结束兄弟")
        execute(fixtures.request(), self.command(action="move", nodeIds=[child_id], targetId=parent_id))
        for task in (parent, sibling):
            task.workflow_stage = "completed"
            task.ended_at = datetime(2026, 11, 18, 8, tzinfo=datetime_timezone.utc)
            task.save()
        ensure_current("me", today=today)
        target = day_document("me", today)
        self.map.refresh_from_db()
        source_ids = {row["id"] for row in self.map.document["nodes"]}
        self.assertIn(parent_id, source_ids)
        self.assertIn(sibling_id, source_ids)
        self.assertNotIn(child_id, source_ids)
        positions = {row.get("taskId"): row for row in target.document["nodes"] if row["type"] != "text"}
        self.assertEqual(set(positions), {str(parent.pk), str(child.pk)})
        self.assertEqual(positions[str(parent.pk)]["type"], "reference")
        self.assertEqual(positions[str(child.pk)]["parentId"], positions[str(parent.pk)]["id"])
        parent.refresh_from_db()
        child.refresh_from_db()
        self.assertEqual(parent.original_document_id, self.map.pk)
        self.assertEqual(child.original_document_id, target.pk)

    def test_tasks_delegated_to_other_people_do_not_seed_next_day(self):
        today = date(2026, 11, 19)
        self.map = day_document("me", today - timedelta(days=1))
        task, original_id = self.create_task("交办他人", assigneeUserId="other")
        ensure_current("me", today=today)
        self.map.refresh_from_db()
        task.refresh_from_db()
        self.assertIn(original_id, graph.index(self.map.document))
        self.assertEqual(task.original_document_id, self.map.pk)
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="daily", effective_date=today).exists())

    def test_delayed_rollover_stops_at_actual_completion_date(self):
        today = date(2026, 11, 19)
        self.map = day_document("me", today - timedelta(days=3))
        task, _ = self.create_task("昨天完成")
        task.workflow_stage = "completed"
        task.ended_at = datetime(2026, 11, 18, 8, tzinfo=datetime_timezone.utc)
        task.save()
        ensure_current("me", today=today)
        task.refresh_from_db()
        self.assertEqual(task.original_document.effective_date, date(2026, 11, 18))
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="daily", effective_date=today).exists())

    def test_personal_workspace_has_deduplicated_summaries_and_no_legacy_structure_reads(self):
        from .task_document_workspace import payload
        self.map.kind, self.map.key = "collection", "collection:me"
        self.map.save()
        task, _ = self.create_task("唯一内容")
        execute(fixtures.request(), self.command(action="create", type="reference", taskId=str(task.pk)))
        with CaptureQueriesContext(connection) as queries:
            result = payload(fixtures.request(), view="personal_work")
        self.assertEqual(result["documentStorageVersion"], 1)
        self.assertEqual([row["id"] for row in result["tasks"]], [str(task.pk)])
        collection = next(row for row in result["taskMapDocuments"] if row["kind"] == "collection")
        self.assertEqual(len(collection["document"]["nodes"]), 3)
        self.assertTrue(all(not row["tasks"] for row in result["taskMapDocuments"]))
        retired = ('FROM "task_tree_nodes"', 'FROM "task_categories"', 'FROM "task_todo_timeline_versions"')
        self.assertEqual([row["sql"] for row in queries if any(table in row["sql"] for table in retired)], [])

    def test_scoped_personal_workspace_reads_only_requested_dates_and_collection(self):
        from .task_document_workspace import payload
        self.map.kind, self.map.key = "collection", "collection:me"
        self.map.save()
        today = timezone.localdate()
        visible, _ = self.create_task("今天计划")
        old, _ = self.create_task("历史计划")
        collected, _ = self.create_task("全部任务集合")

        def set_reference(document, task):
            document.refresh_from_db()
            document.document = graph.new_document()
            document.document = graph.insert(document.document, [
                {"id": str(task.pk), "parentId": "", "type": "reference", "taskId": str(task.pk)}
            ], target_id="root")
            document.save()

        current_document = day_document("me", today)
        set_reference(current_document, visible)
        history_document = day_document("me", today - timedelta(days=120))
        set_reference(history_document, old)
        self.map.refresh_from_db()
        self.map.document = graph.insert(self.map.document, [
            {"id": "collection-reference", "parentId": "", "type": "reference", "taskId": str(collected.pk)}
        ], target_id="root")
        self.map.save()
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=41)
        plan = {"mode": "calendar", "ranges": [[start.isoformat(), end.isoformat()],
            [start.isoformat(), (start + timedelta(days=6)).isoformat()]],
            "selectedDate": today.isoformat(),
            "history": False, "collection": False}

        with patch("task_management_api.task_document_daily.ensure_current"):
            calendar = payload(fixtures.request(), view="personal_work", plan=plan)
            full = payload(fixtures.request(), view="personal_work", plan={**plan,
                "mode": "collection", "collection": True})

        self.assertEqual({task["id"] for task in calendar["tasks"]}, {str(visible.pk)})
        self.assertEqual({row["kind"] for row in calendar["taskMapDocuments"]}, {"daily"})
        self.assertEqual({task["id"] for task in full["tasks"]},
            {str(visible.pk), str(old.pk), str(collected.pk)})
        self.assertIn("collection", {row["kind"] for row in full["taskMapDocuments"]})
