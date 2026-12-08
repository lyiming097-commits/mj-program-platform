import json
import uuid
from datetime import timedelta
from statistics import median
from time import perf_counter
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.http import JsonResponse
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from . import task_views as api, todo_timeline
from .models import TaskItem, TaskTreeNode, TaskTreeOperationReceipt, TaskTodoTimelineVersion
from . import test_mixed_text_tree as fixtures
from .tree_operations import tree_operation


class TreeOperationTests(TestCase):
    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        self.node = self.fixture.make_node("来源任务")
        self.child = self.fixture.make_node("下级任务", parent_node=self.node)
        self.operation_id = str(uuid.uuid4())
        self.body = {"operationId": self.operation_id, "route": "tree-nodes/batch-transfer", "payload": {
            "mode": "copy", "copyBehavior": "independent", "includeDescendants": True,
            "sources": [{"kind": "task", "id": str(self.node.pk), "sourceTreeKey": "company", "nodeVersion": 1}],
            "treeScope": "company", "placement": "inside", "destinationNodeVersions": {},
            "revision": str(self.fixture.workspace.revision), "orgRevision": "17"}}

    def send(self, body=None, **identity):
        response = tree_operation(self.fixture.request("post", "/tree-operations", body or self.body, **identity))
        return response, json.loads(response.content)

    def test_lost_response_replay_does_not_duplicate_hard_copy_or_return_task_data(self):
        response, first = self.send()
        self.assertEqual(response.status_code, 200, first)
        self.assertEqual(TaskItem.objects.count(), 4)
        self.assertEqual(TaskTreeNode.objects.count(), 4)
        response, replay = self.send()
        self.assertEqual(response.status_code, 200, replay)
        self.assertEqual(replay, {"ok": True, "replayed": True, "operationId": self.operation_id})
        self.assertEqual(TaskItem.objects.count(), 4)
        self.assertEqual(TaskTreeOperationReceipt.objects.count(), 1)

    def test_same_id_cannot_change_intent(self):
        self.assertEqual(self.send()[0].status_code, 200)
        self.body["payload"]["includeDescendants"] = False
        response, data = self.send()
        self.assertEqual(response.status_code, 409, data)
        self.assertEqual(TaskItem.objects.count(), 4)

    def test_forbidden_command_has_no_receipt_or_mutation(self):
        response, data = self.send(user_id="viewer-1", system_admin=False)
        self.assertEqual(response.status_code, 404, data)
        self.assertFalse(TaskTreeOperationReceipt.objects.exists())
        self.assertEqual(TaskItem.objects.count(), 2)

    def test_conflicting_versions_are_not_silently_rebased(self):
        self.body["payload"]["sources"][0]["nodeVersion"] = 999
        response, data = self.send()
        self.assertEqual(response.status_code, 409, data)
        self.assertFalse(TaskTreeOperationReceipt.objects.exists())

    def test_unrelated_write_endpoint_and_invalid_id_rejected(self):
        self.body["route"] = "tasks"
        self.assertEqual(self.send()[0].status_code, 400)
        self.body["route"] = "tree-nodes/batch-transfer"
        self.body["operationId"] = "not-a-uuid"
        self.assertEqual(self.send()[0].status_code, 400)
        self.assertFalse(TaskTreeOperationReceipt.objects.exists())

    def test_failed_result_rolls_back_receipt_and_domain_writes(self):
        def rejected(request):
            self.fixture.make_node("必须回滚")
            return JsonResponse({"ok": False}, status=409)
        with patch("task_management_api.tree_operations._resolve", return_value=(rejected, "POST", {})):
            self.assertEqual(self.send()[0].status_code, 409)
        self.assertEqual(TaskItem.objects.count(), 2)
        self.assertFalse(TaskTreeOperationReceipt.objects.exists())
        self.assertEqual(self.send()[0].status_code, 200)

    def test_personal_workspace_reads_final_timeline_only_once(self):
        with patch.object(todo_timeline, "workspace_versions", wraps=todo_timeline.workspace_versions) as versions:
            response = api.workspace(self.fixture.request("get",
                "/workspace?view=personal_work&dailyArrangements=1&unifiedPersonalTree=1"))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(versions.call_count, 1)
        self.assertTrue(json.loads(response.content)["queuedTreeOperations"])

    def test_first_load_optimization_preserves_complete_payload_with_many_dates(self):
        nodes = [self.fixture.make_node(f"安排{i}", owner_id="admin-1") for i in range(24)]
        path = "/workspace?view=personal_work&dailyArrangements=1&unifiedPersonalTree=1"
        api.workspace(self.fixture.request("get", path))
        for offset in range(45):
            TaskTodoTimelineVersion.objects.update_or_create(owner_user_id="admin-1",
                effective_date=timezone.localdate() - timedelta(days=offset), defaults={"date_only": True,
                    "task_placements": {str(node.task_id): {"inDay": True, "sortOrder": index, "isOriginal": False}
                        for index, node in enumerate(nodes)}})
        original = api._workspace_payload
        def before(*args, **kwargs):
            kwargs["include_timeline"] = True
            return original(*args, **kwargs)
        timings, counts, payloads = {}, {}, {}
        for label, projection in (("before", before), ("after", original)):
            elapsed, queries = [], []
            for _ in range(3):
                with patch.object(api, "_workspace_payload", projection), CaptureQueriesContext(connection) as captured:
                    started = perf_counter()
                    response = api.workspace(self.fixture.request("get", path))
                    elapsed.append((perf_counter() - started) * 1000)
                self.assertEqual(response.status_code, 200, response.content)
                queries.append(len(captured))
                payloads[label] = json.loads(response.content)
            timings[label], counts[label] = round(median(elapsed), 1), median(queries)
        self.assertEqual(payloads["before"], payloads["after"])
        self.assertLess(counts["after"], counts["before"])
        print(f"Isolated workspace, 24 tasks / 45 dates: median_ms={timings}, SQL={counts}, bytes={len(response.content)}")


@skipUnless(connection.vendor == "postgresql", "row/unique-lock concurrency requires PostgreSQL")
class TreeOperationConcurrencyTests(TransactionTestCase):
    def test_simultaneous_same_operation_commits_once(self):
        fixture = fixtures.MixedTextTreeTests()
        fixture.setUp()
        body = {"operationId": str(uuid.uuid4()), "route": "tree-nodes/batch-transfer", "payload": {}}
        barrier = Barrier(2)
        def mutation(request):
            fixture.make_node("只创建一次")
            return JsonResponse({"ok": True})
        def send():
            try:
                request = fixture.request("post", "/tree-operations", body)
                barrier.wait(timeout=10)
                response = tree_operation(request)
                return response.status_code, json.loads(response.content)
            finally:
                connections.close_all()
        with patch("task_management_api.tree_operations._resolve", return_value=(mutation, "POST", {})):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _: send(), range(2)))
        self.assertEqual([status for status, _ in results], [200, 200])
        self.assertEqual(sum(bool(body.get("replayed")) for _, body in results), 1)
        self.assertEqual(TaskTreeOperationReceipt.objects.count(), 1)
        self.assertEqual(TaskItem.objects.count(), 1)
