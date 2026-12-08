"""Independent PostgreSQL sessions verify checkpoint and response idempotency."""
import queue
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone as dt_timezone
from unittest import skipUnless
from unittest.mock import patch

from django.db import close_old_connections, connection
from django.test import TransactionTestCase

from . import task_reminder_schedule as schedule, task_reminders as reminders
from . import test_mixed_text_tree as fixtures
from .models import TaskProcessRecord, TaskReminder


@skipUnless(connection.vendor == "postgresql", "Requires independent PostgreSQL sessions and row locks")
class ReminderConcurrencyTests(TransactionTestCase):
    owner = "owner-1"
    now = datetime(2026, 11, 11, 4, tzinfo=dt_timezone.utc)

    def setUp(self):
        # Freeze before creation: TaskItem defaults its start date to today and
        # rejects a deadline before it. Otherwise this fixture expires Dec 2.
        clock = patch("django.utils.timezone.now", return_value=self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        self.task = self.fixture.make_task("并发提醒任务")
        self.task.estimated_completion_date = self.now.date() + timedelta(days=20)
        self.task.save(update_fields=["estimated_completion_date"])
        self.assertEqual(self.task.start_date, self.now.date())
        self.assertEqual(self.task.estimated_completion_date, self.now.date() + timedelta(days=20))

    def race(self, *callbacks):
        results = queue.Queue()
        ready = threading.Barrier(len(callbacks), timeout=8)

        def worker(index, callback):
            close_old_connections()
            session = None
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET statement_timeout = '12s'")
                    cursor.execute("SET lock_timeout = '8s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    session = cursor.fetchone()[0]
                ready.wait()
                result = ("ok", callback())
            except Exception as exc:
                result = ("error", exc)
            finally:
                connection.close()
            results.put((index, session, result))

        threads = [threading.Thread(target=worker, args=(index, callback), daemon=True)
                   for index, callback in enumerate(callbacks)]
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + 25
        for thread in threads:
            thread.join(max(0, deadline - time.monotonic()))
        self.assertFalse(any(thread.is_alive() for thread in threads), "Concurrent workers exceeded 25 seconds")
        rows = sorted(results.get_nowait() for _ in threads)
        self.assertEqual(len({row[1] for row in rows}), len(callbacks))
        for _, _, result in rows:
            self.assertEqual(result[0], "ok", repr(result))
        return [row[2][1] for row in rows]

    def response_request(self, reminder, request_id):
        return self.fixture.request("post", "/task-reminders", {
            "action": "respond", "id": str(reminder.pk), "requestId": str(request_id),
            "response": "progress", "content": "关键节点已完成，仍可按期完成",
        }, user_id=self.owner, system_admin=False)

    def response(self, request):
        result = reminders.task_reminders(request)
        return result.status_code, self.fixture.payload(result)

    def test_parallel_scans_create_one_checkpoint(self):
        counts = self.race(lambda: schedule.generate_checkpoints(owner=self.owner),
                           lambda: schedule.generate_checkpoints(owner=self.owner))
        self.assertEqual(sorted(counts), [0, 1])
        self.assertEqual(TaskReminder.objects.count(), 1)

    def test_parallel_scans_after_rescheduling_reuse_the_daily_checkpoint(self):
        schedule.generate_checkpoints(owner=self.owner)
        original = TaskReminder.objects.get()
        self.task.estimated_completion_date = self.now.date() + timedelta(days=7)
        self.task.save(update_fields=["estimated_completion_date"])
        counts = self.race(lambda: schedule.generate_checkpoints(owner=self.owner),
                           lambda: schedule.generate_checkpoints(owner=self.owner))
        self.assertEqual(counts, [0, 0])
        self.assertEqual(list(reminders.active_reminders(self.owner).values_list("pk", flat=True)), [original.pk])
        self.assertEqual(TaskReminder.objects.count(), 1)

    def test_same_response_retry_appends_one_record_and_increments_once(self):
        schedule.generate_checkpoints(owner=self.owner)
        row = TaskReminder.objects.get()
        key = uuid.uuid4()
        first, second = self.response_request(row, key), self.response_request(row, key)
        task_version = self.task.version
        workspace_revision = self.fixture.workspace.revision
        results = self.race(lambda: self.response(first), lambda: self.response(second))
        self.assertEqual([status for status, _ in results], [200, 200], results)
        self.assertEqual(sorted(data["changed"] for _, data in results), [False, True])
        self.assertEqual(TaskProcessRecord.objects.filter(task=self.task).count(), 1)
        self.task.refresh_from_db()
        self.fixture.workspace.refresh_from_db()
        self.assertEqual(self.task.version, task_version + 1)
        self.assertEqual(self.fixture.workspace.revision, workspace_revision + 1)

    def test_competing_responses_preserve_first_content_and_conflict_second(self):
        schedule.generate_checkpoints(owner=self.owner)
        row = TaskReminder.objects.get()
        first = self.response_request(row, uuid.uuid4())
        second = self.response_request(row, uuid.uuid4())
        results = self.race(lambda: self.response(first), lambda: self.response(second))
        self.assertEqual(sorted(status for status, _ in results), [200, 409], results)
        self.assertEqual(TaskProcessRecord.objects.filter(task=self.task).count(), 1)
        conflict = next(data for status, data in results if status == 409)
        self.assertEqual(conflict["code"], "REMINDER_ALREADY_RESPONDED")
