"""Document daily/pool boundaries against real isolated persistence."""
import json
import uuid
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone as datetime_timezone
from unittest.mock import patch

from django.db import connection, transaction
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from . import task_document as graph, task_document_daily as daily
from . import task_document_pool as pool, task_document_positions as positions
from . import task_document_service as service, task_document_views as views, task_document_lifecycle as lifecycle
from .models import (TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskPersonalArchive,
    TaskTodoTimelineCursor, TaskUserView, TaskWorkspace)
from .task_document_workspace import context_document
from .task_permissions import TaskDomainError


class TaskDocumentDeepLifecycleTests(TestCase):
    today = date(2026, 11, 19)

    def setUp(self):
        self.workspace = TaskWorkspace.objects.create(key="default", owner_user_id="me", revision=1,
            document_storage_version=1)
        self.directory = ([], [{"userId": user, "name": user, "status": "active", "accountStatus": "enabled"}
            for user in ("me", "other")], 1)
        for name in ("_preflight_directory_mutation", "_refresh_directory_mutation", "_org_snapshot"):
            patcher = patch("task_management_api.task_views." + name, return_value=self.directory)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch("django.utils.timezone.localdate", return_value=self.today)
        patcher.start()
        self.addCleanup(patcher.stop)

    def request(self, user="me"):
        request = RequestFactory().post("/api/task-management/task-maps/operations")
        request.auth_user_id = request.auth_actor_user_id = user
        request.auth_user_name = user
        request.auth_can_use_system_admin = False
        request._task_company_admin = False
        return request

    def document(self, kind="daily", day=None, owner="me"):
        document = context_document(self.request(owner), {"scope": "person", "ownerUserId": owner,
            "kind": kind, "effectiveDate": (day or self.today).isoformat()}, self.workspace)
        if document._state.adding:
            document.save()
        return document

    def append(self, document, rows, parent="root"):
        document.document = graph.insert(document.document, rows, target_id=parent)
        document.task_ids = graph.task_ids(document.document)
        document.save(update_fields=["document", "task_ids"])

    def task(self, document, key, parent="root", **fields):
        values = {"content": key, "created_by_user_id": "me", "assignee_user_id": "me",
            "origin_scope": "person", "origin_user_id": "me", "source_scope": "person",
            "source_user_id": "me", "workflow_stage": "processing",
            "original_document": document, "original_document_node_id": key, **fields}
        task = TaskItem.objects.create(**values)
        self.append(document, [{"id": key, "parentId": "", "type": "task", "taskId": str(task.pk)}], parent)
        return task

    def snapshot(self):
        return (list(TaskMindMapDocument.objects.order_by("pk").values()),
            list(TaskItem.objects.order_by("pk").values()),
            list(TaskMindMapOperation.objects.order_by("pk").values()),
            list(TaskWorkspace.objects.values()))

    def pool_command(self, day, *, action, sources, **changes):
        parked = self.document("pool")
        day.refresh_from_db()
        timeline = {"effectiveDate": day.effective_date.isoformat(), "dailyArrangement": True,
            "baseVersion": day.revision}
        spec = {"action": action, "poolVersion": parked.revision, "sources": sources,
            "targetTimeline" if action == "arrange" else "sourceTimeline": timeline, **changes}
        return {"operationId": str(uuid.uuid4()), "method": "changeTaskPool", "args": [spec],
            "orgRevision": 1, "context": {"mapVersions": {str(day.pk): day.revision}}}

    def return_nodes(self, day, *keys):
        return service.execute(self.request(), self.pool_command(day, action="return",
            sources=[{"id": f"map:{day.pk}:{key}"} for key in keys]))

    def receive(self, day, task):
        day.refresh_from_db()
        task.refresh_from_db()
        return service.execute(self.request(), {"operationId": str(uuid.uuid4()),
            "method": "changeTaskPool", "orgRevision": 1,
            "context": {"mapVersions": {str(day.pk): day.revision}}, "args": [{"action": "reference",
                "taskId": str(task.pk), "taskVersion": task.version,
                "recipient": {"kind": "person", "id": "me"}, "estimatedCompletionDate": "2099-12-31",
                "targetTimeline": {"effectiveDate": day.effective_date.isoformat(),
                    "dailyArrangement": True, "baseVersion": day.revision}}]})

    def test_rollover_carries_child_path_without_terminal_siblings_and_keeps_duplicates(self):
        yesterday = self.document(day=self.today - timedelta(days=1))
        today = self.document()
        ended = datetime(2026, 11, 18, 1, tzinfo=datetime_timezone.utc)
        parent = self.task(yesterday, "finished-parent", workflow_stage="completed", ended_at=ended)
        child = self.task(yesterday, "unfinished", parent="finished-parent")
        sibling = self.task(yesterday, "finished-sibling", parent="finished-parent",
            workflow_stage="terminated", ended_at=ended)
        self.append(today, [{"id": "already", "parentId": "", "type": "reference", "taskId": str(child.pk)}])
        daily.ensure_current("me", today=self.today)
        child.refresh_from_db()
        parent.refresh_from_db()
        yesterday.refresh_from_db()
        today.refresh_from_db()
        self.assertEqual(child.original_document_id, today.pk)
        self.assertEqual(parent.original_document_id, yesterday.pk)
        self.assertEqual(set(graph.index(yesterday.document)), {"root", "finished-parent", "finished-sibling"})
        rows = today.document["nodes"]
        self.assertEqual(sum(row.get("taskId") == str(child.pk) for row in rows), 2)
        self.assertNotIn(str(sibling.pk), today.task_ids)
        path = next(row for row in rows if row.get("taskId") == str(parent.pk))
        self.assertEqual(path["type"], "reference")
        self.assertEqual(graph.index(today.document)["unfinished"]["parentId"], path["id"])
        before = self.snapshot()
        daily.ensure_current("me", today=self.today)
        self.assertEqual(self.snapshot(), before)

    def test_text_only_history_stays_put_and_cursor_skips_empty_days(self):
        old = self.document(day=self.today - timedelta(days=30))
        self.append(old, [{"id": "note", "parentId": "", "type": "text", "text": "历史笔记"}])
        before = deepcopy(old.document)
        daily.ensure_current("me", today=self.today)
        old.refresh_from_db()
        self.assertEqual(old.document, before)
        self.assertEqual(TaskTodoTimelineCursor.objects.get().rolled_through, self.today)
        self.assertEqual(TaskMindMapDocument.objects.count(), 1)

    def test_restarted_task_locks_only_dates_containing_it_and_keeps_future_references(self):
        original = self.document(day=self.today - timedelta(days=2))
        task = self.task(original, "restart")
        future = self.document(day=self.today + timedelta(days=3))
        self.append(future, [{"id": "future", "parentId": "", "type": "reference", "taskId": str(task.pk)}])
        unrelated = self.document(day=self.today - timedelta(days=1), owner="other")
        self.task(unrelated, "unrelated", created_by_user_id="other", source_user_id="other", assignee_user_id="other")
        before = deepcopy(unrelated.document)
        with transaction.atomic(), CaptureQueriesContext(connection) as queries:
            self.assertTrue(daily.on_restart(task, actor="me"))
        task.refresh_from_db()
        future.refresh_from_db()
        unrelated.refresh_from_db()
        self.assertEqual(task.original_document.effective_date, self.today)
        self.assertIn("future", graph.index(future.document))
        self.assertEqual(unrelated.document, before)
        if connection.vendor == "postgresql":
            candidate_queries = [row["sql"] for row in queries if "FOR UPDATE" in row["sql"]
                and TaskMindMapDocument._meta.db_table in row["sql"] and "'daily'" in row["sql"]]
            self.assertEqual(len(candidate_queries), 1)
            self.assertIn('"task_ids" ? ', candidate_queries[0])

    def test_accepted_occurrences_cannot_return_to_the_pending_inbox(self):
        day = self.document()
        task = self.task(day, "original")
        self.append(day, [{"id": "duplicate", "parentId": "", "type": "reference", "taskId": str(task.pk)}])
        self.document("pool")
        before = self.snapshot()
        for key in ("duplicate", "original"):
            with self.subTest(key=key), self.assertRaises(TaskDomainError) as caught:
                self.return_nodes(day, key)
            self.assertEqual(caught.exception.code, "POOL_ACCEPTANCE_COMMAND_REQUIRED")
            self.assertEqual(self.snapshot(), before)

    def test_receiving_parked_tasks_creates_only_selected_references_and_keeps_originals(self):
        parked, day = self.document("pool"), self.document()
        parent = self.task(parked, "parent", assignee_user_id="other")
        first = self.task(parked, "first", parent="parent", created_by_user_id="other")
        second = self.task(parked, "second", parent="parent", created_by_user_id="other")
        original = deepcopy(parked.document)
        self.receive(day, first)
        parked.refresh_from_db()
        day.refresh_from_db()
        parent.refresh_from_db()
        self.assertEqual(parent.original_document_id, parked.pk)
        self.assertEqual(parked.document, original)
        self.assertEqual([row["taskId"] for row in day.document["nodes"] if row["type"] == "reference"], [str(first.pk)])
        self.receive(day, second)
        parked.refresh_from_db()
        day.refresh_from_db()
        parent.refresh_from_db()
        self.assertEqual(parent.original_document_id, parked.pk)
        self.assertEqual(parked.document, original)
        self.assertEqual({row["taskId"] for row in day.document["nodes"] if row["type"] == "reference"},
            {str(first.pk), str(second.pk)})

    def test_receiving_leaf_does_not_copy_deep_parked_ancestor_path(self):
        parked, day = self.document("pool"), self.document()
        rows = [{"id": f"level-{index}", "parentId": f"level-{index - 1}" if index else "",
            "type": "text", "text": str(index)} for index in range(100)]
        self.append(parked, rows)
        task = self.task(parked, "leaf", parent="level-99", created_by_user_id="other")
        before = deepcopy(parked.document)
        with patch.object(graph, "descendants", wraps=graph.descendants) as descendants:
            self.receive(day, task)
        self.assertLessEqual(descendants.call_count, 4)
        parked.refresh_from_db()
        day.refresh_from_db()
        self.assertEqual(parked.document, before)
        self.assertEqual(len(day.document["nodes"]), 2)
        self.assertEqual(day.document["nodes"][-1]["parentId"], "root")

    def test_malformed_pool_inputs_fail_atomically_instead_of_falling_back_to_root(self):
        parked, day = self.document("pool"), self.document()
        task = self.task(parked, "original")
        for change in ({"sources": [None]}, {"sources": ["invalid"]}, {"poolVersion": False},
                {"target": []}, {"target": {"id": "map:broken:node"}}, {"target": {"id": "unknown"}},
                {"target": {"id": ["invalid"]}}):
            with self.subTest(change=change):
                command = self.pool_command(day, action="arrange", sources=[{"kind": "task", "id": str(task.pk)}])
                if "target" in change:
                    command["args"][0]["targetTimeline"]["target"] = change["target"]
                else:
                    command["args"][0].update(change)
                before = self.snapshot()
                with self.assertRaises(TaskDomainError):
                    service.execute(self.request(), command)
                self.assertEqual(self.snapshot(), before)

    @override_settings(TASK_EXTERNAL_PROVIDERS={"source-app": {"name": "来源系统", "baseUrl": "https://provider.invalid"}})
    def test_external_tombstone_and_revocation_keep_rollover_paths_without_revealing_titles(self):
        from . import external_tasks, external_task_contract
        from .test_external_tasks import source_item
        for kind in ("deleted", "revoked"):
            with self.subTest(kind=kind):
                owner = "me" if kind == "deleted" else "other"
                request = self.request(owner)
                value = source_item(external_id=kind, title=f"不可泄露-{kind}",
                    assignee={"userId": owner, "name": owner})
                with transaction.atomic():
                    binding, _ = external_tasks.apply_item(request, "source-app", external_task_contract.item(value))
                source = self.document(day=self.today - timedelta(days=1), owner=owner)
                self.append(source, [{"id": "external", "parentId": "", "type": "reference", "taskId": str(binding.task_id)}])
                child = self.task(source, "readable-child", parent="external", created_by_user_id=owner,
                    source_user_id=owner, origin_user_id=owner, assignee_user_id=owner)
                changed = {"id": kind, "kind": kind, "version": 2} if kind == "deleted" else {
                    "id": kind, "kind": kind, "access": {"version": 2, "ttlSeconds": 300, "canView": False}}
                with transaction.atomic():
                    external_tasks.apply_item(request, "source-app", external_task_contract.item(changed))
                daily.ensure_current(owner, today=self.today)
                target = self.document(owner=owner)
                child.refresh_from_db()
                self.assertEqual(child.original_document_id, target.pk)
                self.assertTrue(TaskItem.objects.filter(pk=binding.task_id, is_deleted=False).exists())
                data = views.projection(self.request(owner), target, self.workspace)
                self.assertNotIn(f"不可泄露-{kind}", json.dumps(data, ensure_ascii=False))
                self.assertIn(str(child.pk), {row["id"] for row in data["tasks"]})
                self.assertIn("external", graph.index(data["document"]))

    def test_receiving_task_does_not_copy_its_revoked_child_or_leak_position_metadata(self):
        parked, day = self.document("pool"), self.document()
        task = self.task(parked, "mine", created_by_user_id="other")
        secret = TaskItem.objects.create(content="已撤权内容", created_by_user_id="other", source_scope="person",
            source_user_id="other", origin_scope="person", origin_user_id="other", assignee_user_id="other")
        self.append(parked, [{"id": "secret", "parentId": "", "type": "reference", "taskId": str(secret.pk)}], "mine")
        before = deepcopy(parked.document)
        self.receive(day, task)
        parked.refresh_from_db()
        day.refresh_from_db()
        self.assertEqual(parked.document, before)
        self.assertNotIn(str(secret.pk), day.task_ids)
        located = positions.prime(self.request(), [task.pk, secret.pk], self.workspace)
        self.assertEqual(located[str(secret.pk)]["visible"], [])
        self.assertIsNone(located[str(secret.pk)]["original"])

    def test_original_conversion_preserves_archive_snapshot_and_foreign_child(self):
        day, memo = self.document(), self.document("memo")
        task = self.task(day, "source")
        foreign = self.task(memo, "independent")
        self.append(memo, [{"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk)}])
        memo.document = graph.move(memo.document, ["independent"], target_id="ref")
        memo.save(update_fields=["document"])
        archive = TaskPersonalArchive.objects.create(owner_user_id="me", records=[
            {"id": "saved", "taskId": str(task.pk), "snapshot": {"content": "完成时的标题"}}])
        archived = TaskPersonalArchive.objects.values().get(pk=archive.pk)
        service.execute(self.request(), {"operationId": str(uuid.uuid4()), "action": "convert", "type": "text",
            "mapId": str(day.pk), "mapVersions": {str(day.pk): day.revision}, "orgRevision": 1,
            "nodeIds": ["source"], "taskVersions": {str(task.pk): task.version}})
        memo.refresh_from_db()
        foreign.refresh_from_db()
        self.assertEqual(graph.index(memo.document)["ref"]["type"], "text")
        self.assertEqual(graph.index(memo.document)["independent"]["parentId"], "ref")
        self.assertEqual(foreign.original_document_id, memo.pk)
        self.assertEqual(TaskPersonalArchive.objects.values().get(pk=archive.pk), archived)

    def test_view_lifecycle_queries_only_source_and_linked_documents(self):
        from . import task_views as api
        view = TaskUserView.objects.create(owner_user_id="me", name="来源视图")
        source = TaskMindMapDocument.objects.create(key=f"view:{view.pk}", view=view, scope="person",
            owner_user_id="me", document=graph.new_document())
        task = self.task(source, "source", source_view=view)
        day = self.document()
        self.append(day, [{"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk)}])
        unrelated = self.document("memo", owner="other")
        self.task(unrelated, "unrelated", created_by_user_id="other", source_user_id="other", assignee_user_id="other")
        before = deepcopy(unrelated.document)
        with transaction.atomic(), CaptureQueriesContext(connection) as queries:
            plan, contents, _, _ = lifecycle.deletion_plan(api, self.request(), view, self.workspace)
            self.assertEqual(plan["counts"]["tasks"], 1)
            self.assertEqual(plan["counts"]["otherPositions"], 1)
            lifecycle.clear_view(api, self.request(), view, contents)
            self.assertFalse(lifecycle.has_remaining_positions(view, contents))
        unrelated.refresh_from_db()
        self.assertEqual(unrelated.document, before)
        if connection.vendor == "postgresql":
            reads = [row["sql"] for row in queries if row["sql"].startswith("SELECT")
                and f'FROM "{TaskMindMapDocument._meta.db_table}"' in row["sql"]]
            self.assertEqual(len(reads), 3)
            self.assertTrue(all('"task_ids" ?|' in sql for sql in reads))
