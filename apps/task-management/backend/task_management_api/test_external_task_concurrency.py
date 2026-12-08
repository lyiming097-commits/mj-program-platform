"""Real independent-connection PostgreSQL races for external-task ingestion."""
import copy
import queue
import threading
import time
import uuid
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection
from django.test import RequestFactory, TransactionTestCase, override_settings

from . import external_task_provider as transport, external_tasks as service
from . import test_external_tasks as fixtures
from .models import (ExternalTaskAccess, ExternalTaskBinding, ExternalTaskOperation,
                     ExternalTaskSyncState, TaskItem, TaskWorkspace)
from .task_permissions import TaskDomainError


@skipUnless(connection.vendor == "postgresql", "Requires PostgreSQL row locks and independent connections")
@override_settings(TASK_EXTERNAL_PROVIDERS=fixtures.PROVIDERS)
class ExternalTaskConcurrencyTests(TransactionTestCase):
    def setUp(self):
        TaskWorkspace.objects.create(key="default", name="外来任务并发测试", owner_user_id="admin-1")

    @staticmethod
    def request(user="owner-1", *, marker=""):
        request = RequestFactory().post("/external-tasks")
        request.auth_user_id = request.auth_actor_user_id = user
        request.auth_user_name = request.auth_actor_name = user
        request.auth_can_use_system_admin = False
        request.provider_marker = marker
        return request

    def race(self, *callbacks):
        """Bound DB lock waits and barriers, and always close each thread's DB."""
        results = queue.Queue()
        ready = threading.Barrier(len(callbacks), timeout=8)
        def worker(index, callback):
            close_old_connections()
            backend_id = None
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '12s'")
                    cursor.execute("SET lock_timeout = '8s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    backend_id = cursor.fetchone()[0]
                ready.wait()
                result = ("ok", callback())
            except Exception as exc:
                result = ("error", exc)
            finally:
                connection.close()
            results.put((index, backend_id, result))
        threads = [threading.Thread(target=worker, args=(index, callback), daemon=True)
                   for index, callback in enumerate(callbacks)]
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + 25
        for thread in threads:
            thread.join(max(0, deadline - time.monotonic()))
        self.assertFalse(any(thread.is_alive() for thread in threads), "Concurrent workers exceeded 25 seconds")
        rows = sorted(results.get_nowait() for _ in threads)
        self.assertEqual(len({row[1] for row in rows}), len(callbacks), "Workers must use separate PostgreSQL sessions")
        return [row[2] for row in rows]

    def test_two_users_import_same_key_once_and_latest_source_version_wins(self):
        responses_ready = threading.Barrier(2, timeout=8)
        def provider(request, app_id, endpoint, payload):
            self.assertEqual(endpoint, "sync")
            version = 2 if request.auth_user_id == "owner-1" else 1
            value = fixtures.source_item(version=version, title=f"来源版本{version}")
            responses_ready.wait()  # both requests read their cursors before any DB write
            return {"items": [value], "nextCursor": f"cursor-{version}", "hasMore": False}
        with patch.object(transport, "call", side_effect=provider):
            results = self.race(
                lambda: service.sync(self.request("owner-1"), "source-app"),
                lambda: service.sync(self.request("viewer-1"), "source-app"),
            )
        self.assertTrue(all(kind == "ok" for kind, _ in results), results)
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(ExternalTaskBinding.objects.count(), 1)
        binding = ExternalTaskBinding.objects.select_related("task").get()
        self.assertEqual(binding.source_version, 2)
        self.assertEqual(binding.task.content, "来源版本2")
        self.assertEqual(set(ExternalTaskAccess.objects.values_list("user_id", "actor_id")),
                         {("owner-1", "owner-1"), ("viewer-1", "viewer-1")})
        self.assertEqual(ExternalTaskSyncState.objects.count(), 2)
        self.assertEqual({result["items"][0]["taskId"] for _, result in results}, {str(binding.task_id)})

    def test_same_user_parallel_sync_commits_one_page_and_conflicts_other(self):
        responses_ready = threading.Barrier(2, timeout=8)
        def provider(request, app_id, endpoint, payload):
            self.assertEqual(endpoint, "sync")
            self.assertEqual(payload["cursor"], "")
            responses_ready.wait()
            marker = request.provider_marker
            return {"items": [fixtures.source_item(marker)], "nextCursor": marker, "hasMore": False}
        with patch.object(transport, "call", side_effect=provider):
            results = self.race(
                lambda: service.sync(self.request(marker="page-a"), "source-app"),
                lambda: service.sync(self.request(marker="page-b"), "source-app"),
            )
        successes = [value for kind, value in results if kind == "ok"]
        failures = [value for kind, value in results if kind == "error"]
        self.assertEqual(len(successes), 1, results)
        self.assertEqual(len(failures), 1, results)
        self.assertIsInstance(failures[0], TaskDomainError)
        self.assertEqual(failures[0].code, "EXTERNAL_SYNC_CONFLICT")
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(ExternalTaskBinding.objects.count(), 1)
        self.assertEqual(ExternalTaskAccess.objects.count(), 1)
        state = ExternalTaskSyncState.objects.get()
        self.assertEqual(state.version, 1)
        self.assertEqual(state.cursor, ExternalTaskBinding.objects.get().external_id)
        self.assertEqual(successes[0]["items"][0]["sourceTaskId"], state.cursor)

    def test_same_uuid_concurrent_commands_converge_on_one_receipt_and_one_local_update(self):
        with patch.object(transport, "call", return_value={"items": [fixtures.source_item()],
                                                         "nextCursor": "seed", "hasMore": False}):
            service.sync(self.request(), "source-app")
        binding = ExternalTaskBinding.objects.select_related("task").get()
        initial_task_version = binding.task.version
        workspace = TaskWorkspace.objects.get()
        initial_workspace_revision = workspace.revision
        operation_id = uuid.uuid4()
        command = {"action": "update", "fields": {"title": "并发操作确认标题"}}
        lookups_ready = threading.Barrier(2, timeout=8)
        commands_ready = threading.Barrier(2, timeout=8)
        source_lock = threading.Lock()
        source_receipts, submitted_payloads = {}, []
        source_effects = 0
        def provider(request, app_id, endpoint, payload):
            nonlocal source_effects
            if endpoint == "lookup":
                lookups_ready.wait()
                return {"items": [fixtures.source_item()]}
            self.assertEqual(endpoint, "commands")
            commands_ready.wait()  # both commands exist before either result is reconciled
            with source_lock:
                submitted_payloads.append(copy.deepcopy(payload))
                key = payload["operationId"]
                if key not in source_receipts:
                    source_effects += 1
                    source_receipts[key] = {"operationId": key, "id": binding.external_id, "state": "succeeded",
                        "item": fixtures.source_item(version=2, title="并发操作确认标题")}
                return copy.deepcopy(source_receipts[key])
        with patch.object(transport, "call", side_effect=provider):
            results = self.race(
                lambda: service.execute(self.request(), binding.task_id, operation_id, 1, command),
                lambda: service.execute(self.request(), binding.task_id, operation_id, 1, command),
            )
        self.assertTrue(all(kind == "ok" for kind, _ in results), results)
        self.assertEqual(results[0][1], results[1][1])
        self.assertEqual(results[0][1]["state"], "succeeded")
        self.assertEqual(results[0][1]["sourceVersion"], 2)
        self.assertEqual(len(submitted_payloads), 2)
        self.assertEqual(submitted_payloads[0], submitted_payloads[1])
        self.assertEqual(source_effects, 1)
        self.assertEqual(ExternalTaskOperation.objects.count(), 1)
        self.assertEqual(ExternalTaskOperation.objects.get().result_version, 2)
        binding.refresh_from_db()
        binding.task.refresh_from_db()
        workspace.refresh_from_db()
        self.assertEqual(binding.source_version, 2)
        self.assertEqual(binding.task.content, "并发操作确认标题")
        self.assertEqual(binding.task.version, initial_task_version + 1)
        self.assertEqual(workspace.revision, initial_workspace_revision + 1)
