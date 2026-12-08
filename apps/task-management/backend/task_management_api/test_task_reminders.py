from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.db import connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from . import task_reminders as reminders, task_views as api, test_mixed_text_tree as fixtures
from .models import TaskReminder, TaskItem, TaskAssignee, TaskPoolState, TaskProcessRecord


class TaskReminderTests(TestCase):
    now = datetime(2026, 11, 11, 4, tzinfo=dt_timezone.utc)
    owner = "owner-1"

    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        self.clock = patch("django.utils.timezone.now", return_value=self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.task = self.fixture.make_task("提醒对应任务")

    def request(self, method="get", payload=None, *, user=None, admin=False, query=""):
        return self.fixture.request(method, "/task-reminders" + query, payload,
            user_id=user or self.owner, system_admin=admin)

    def call(self, payload=None, **kwargs):
        response = reminders.task_reminders(self.request("post" if payload is not None else "get", payload, **kwargs))
        return response.status_code, self.fixture.payload(response)

    def reminder(self, event="event-1", *, task=None, owner=None):
        return reminders.create_reminder(task or self.task, owner or self.owner, source="test", event=event,
            reason="需要查看", user_id="admin-1", actor_id="admin-1")[0]

    def listed(self, **kwargs):
        status, data = self.call(**kwargs)
        self.assertEqual(status, 200, data)
        return data["reminders"]

    def test_required_message_needs_explicit_confirmation_and_does_not_expire(self):
        row = reminders.create_reminder(self.task, self.owner, source="test", event="required",
            reason="请确认", user_id=self.owner, actor_id=self.owner, kind="required")[0]
        self.assertIsNone(row.expires_at)
        for payload in ({"action": "read", "id": row.pk}, {"action": "read_all", "throughId": row.pk}):
            self.assertEqual(self.call(payload)[1]["changed"], 0)
        self.assertEqual(self.call({"action": "dismiss", "id": row.pk})[0], 409)
        self.assertTrue(self.listed()["items"][0]["canConfirm"])
        self.assertFalse(self.listed()["items"][0]["canDismiss"])
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=4)):
            self.assertEqual(self.listed()["items"][0]["id"], str(row.pk))
            self.assertEqual(self.call({"action": "confirm_read", "id": row.pk}, user="viewer-1")[1]["changed"], 0)
            self.assertEqual(self.call({"action": "confirm_read", "id": row.pk})[1]["changed"], 1)
            self.assertEqual(self.call({"action": "confirm_read", "id": row.pk})[1]["changed"], 0)
        row.refresh_from_db()
        self.assertEqual(row.read_actor_user_id, self.owner)
        self.assertIsNotNone(row.read_at)
        self.assertEqual(self.call({"action": "dismiss", "id": row.pk})[1]["changed"], 1)

    def test_notification_create_validates_confirmation_flag_and_retry_contract(self):
        payload = {"action": "create", "taskId": str(self.task.pk), "recipientUserId": self.owner,
            "source": "test", "eventId": "required-api", "reason": "确认消息", "requiresConfirmation": True}
        status, body = self.call(payload)
        self.assertEqual(status, 201, body)
        self.assertTrue(body["item"]["requiresConfirmation"])
        self.assertEqual(self.call(payload)[0], 200)
        self.assertEqual(self.call({**payload, "requiresConfirmation": False})[0], 409)
        for invalid in ("true", 1, None, [], {}):
            self.assertEqual(self.call({**payload, "requiresConfirmation": invalid})[0], 400)
        ordinary = self.reminder("ordinary-confirm")
        self.assertEqual(self.call({"action": "confirm_read", "id": ordinary.pk})[1]["changed"], 0)

    def test_required_confirmation_rechecks_current_content_permission(self):
        row = reminders.create_reminder(self.task, self.owner, source="test", event="lost-access",
            reason="请确认", user_id=self.owner, actor_id=self.owner, kind="required")[0]
        TaskItem.objects.filter(pk=self.task.pk).update(created_by_user_id="viewer-1", origin_user_id="viewer-1",
            assignee_user_id="viewer-1", source_scope="person", source_user_id="viewer-1")
        self.assertEqual(self.call({"action": "confirm_read", "id": row.pk})[1]["changed"], 0)
        row.refresh_from_db()
        self.assertIsNone(row.read_at)

    def test_default_expiry_exactly_72_hours_and_read_keeps_reminder(self):
        row = self.reminder()
        self.assertEqual(row.expires_at, self.now + timedelta(hours=72))
        self.assertEqual(self.call({"action": "read", "id": str(row.pk)})[0], 200)
        self.assertTrue(self.listed()["items"][0]["readAt"])
        with patch("django.utils.timezone.now", return_value=row.expires_at - timedelta(microseconds=1)):
            self.assertEqual(len(self.listed()["items"]), 1)
        with patch("django.utils.timezone.now", return_value=row.expires_at):
            self.assertEqual(self.listed()["items"], [])
        self.assertTrue(TaskReminder.objects.filter(pk=row.pk).exists())

    def test_oversized_ids_fail_without_reading_or_dismissing_reminders(self):
        row = self.reminder()
        oversized = "9" * 5000
        self.assertEqual(self.call(query="?before=" + oversized)[0], 400)
        for action, field in (("read", "id"), ("dismiss", "id"), ("read_all", "throughId")):
            with self.subTest(action=action):
                status, body = self.call({"action": action, field: oversized})
                self.assertEqual(status, 400, body)
                self.assertEqual(body["code"], "INVALID_REMINDER_ID")
        row.refresh_from_db()
        self.assertIsNone(row.read_at)
        self.assertIsNone(row.dismissed_at)

    def test_retries_never_extend_or_resurrect_event(self):
        row = self.reminder()
        self.call({"action": "dismiss", "id": row.pk})
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=4)):
            duplicate = self.reminder()
        self.assertEqual(duplicate.pk, row.pk)
        self.assertEqual(duplicate.expires_at, row.expires_at)
        self.assertIsNotNone(duplicate.dismissed_at)
        self.assertEqual(self.listed()["items"], [])

    def test_reminder_processing_does_not_change_task_pool_or_workspace(self):
        row = self.reminder()
        pool = TaskPoolState.objects.create(owner_user_id=self.owner, categories=[], version=12)
        before = (self.task.version, self.task.workflow_stage, self.fixture.workspace.revision)
        self.call({"action": "dismiss", "id": row.pk})
        self.task.refresh_from_db(); pool.refresh_from_db(); self.fixture.workspace.refresh_from_db()
        self.assertEqual((self.task.version, self.task.workflow_stage, self.fixture.workspace.revision), before)
        self.assertEqual(pool.version, 12)
        self.assertEqual(self.call({"action": "dismiss", "id": row.pk})[1]["changed"], 0)

    def test_completion_and_scheduling_do_not_remove_reminder(self):
        self.reminder()
        TaskItem.objects.filter(pk=self.task.pk).update(workflow_stage="completed", ended_at=self.now, content="新标题")
        TaskPoolState.objects.create(owner_user_id=self.owner, categories=[{"contentTaskId": str(self.task.pk)}])
        item = self.listed()["items"][0]
        self.assertEqual(item["task"]["workflowStage"], "completed")
        self.assertEqual(item["task"]["content"], "新标题")

    def test_deleted_and_converted_tasks_do_not_leak(self):
        self.reminder()
        TaskItem.objects.filter(pk=self.task.pk).update(is_deleted=True)
        self.assertEqual(self.listed()["items"], [])
        TaskItem.objects.filter(pk=self.task.pk).update(is_deleted=False, is_task=False,
            assignee_user_id="", assignee_user_name="", start_date=None,
            estimated_completion_date=None, completion_confirmation_required=False, workflow_stage="")
        self.assertEqual(self.listed()["items"], [])

    def test_removed_permission_hides_task_and_reason(self):
        private = self.fixture.make_task("不可泄漏", owner_id="admin-1")
        private.source_scope = private.tree_scope = "person"
        private.source_user_id = private.tree_user_id = "admin-1"
        private.save()
        row = self.reminder(task=private)
        self.assertEqual(self.listed()["items"], [])
        self.call({"action": "read", "id": row.pk})
        row.refresh_from_db()
        self.assertIsNone(row.read_at)

    def test_state_only_changes_for_current_recipient(self):
        row = self.reminder()
        self.assertEqual(self.call({"action": "dismiss", "id": row.pk}, user="viewer-1")[1]["changed"], 0)
        self.assertEqual(self.call({"action": "dismiss", "id": row.pk, "userId": self.owner}, user="admin-1", admin=True)[0], 403)
        row.refresh_from_db(); self.assertIsNone(row.dismissed_at)

    def test_read_all_does_not_include_new_arrivals_or_other_people(self):
        first = self.reminder()
        cutoff = self.listed()["throughId"]
        later = self.reminder("later")
        other = self.reminder("other", owner="viewer-1")
        status, data = self.call({"action": "read_all", "throughId": cutoff})
        self.assertEqual(status, 200, data)
        first.refresh_from_db(); later.refresh_from_db(); other.refresh_from_db()
        self.assertIsNotNone(first.read_at)
        self.assertIsNone(later.read_at); self.assertIsNone(other.read_at)

    def test_supervised_read_is_subject_acl_and_read_only(self):
        self.reminder()
        result = self.listed(user="admin-1", admin=True, query="?userId=owner-1")
        self.assertTrue(result["items"][0]["task"]["personalWorkReadOnly"])
        self.assertFalse(result["items"][0]["task"]["canEditTask"])
        self.assertEqual(self.call(user="viewer-1", query="?userId=owner-1")[0], 403)

    def test_pagination_and_search(self):
        for index in range(53):
            self.reminder(str(index))
        page1 = self.listed()
        self.assertEqual(len(page1["items"]), 50)
        page2 = self.listed(query=f'?before={page1["nextCursor"]}')
        self.assertEqual(len(page2["items"]), 3)
        self.assertIsNone(page2["nextCursor"])
        self.assertFalse({row["id"] for row in page1["items"]} & {row["id"] for row in page2["items"]})
        self.assertEqual(self.listed(query="?search=不匹配")["items"], [])
        self.assertEqual(len(self.listed(query="?search=对应任务")["items"]), 50)

    def test_dashboard_reminders_batch_unread_and_skip_graphs_and_details(self):
        for index in range(18):
            task = self.fixture.make_task(f"轻量提醒 {index}")
            TaskItem.objects.filter(pk=task.pk).update(detail_html="<p>正文不要加载</p>", detail_text="正文不要加载")
            self.reminder(f"compact-{index}", task=task)
            TaskProcessRecord.objects.create(task=task, action="progress", from_stage="processing",
                to_stage="processing", content_text="新进展", user_id="viewer-1", task_version=task.version)
        self.listed(query="?presentation=dashboard")
        with CaptureQueriesContext(connection) as captured, patch.object(api, "_serialize_task",
                side_effect=AssertionError("workbench must not use the full graph serializer")):
            data = self.listed(query="?presentation=dashboard")
        self.assertEqual(len(data["items"]), 18)
        self.assertTrue(all(item["task"]["processReadState"]["unreadCount"] == 1 for item in data["items"]))
        sql = "\n".join(row["sql"].lower() for row in captured)
        for field in ('"detail_html"', '"detail_text"', '"timeline_history"', 'task_mind_map_documents', 'task_tree_nodes', 'task_attachments'):
            self.assertNotIn(field, sql)
        self.assertLess(len(captured), 30, f"unbatched reminder queries: {len(captured)}")
        self.assertNotIn("detailText", data["items"][0]["task"])

    def test_dashboard_presentation_preserves_acl_and_read_only_supervision(self):
        self.reminder()
        item = self.listed(query="?presentation=dashboard")["items"][0]
        full = self.listed()["items"][0]
        for key in ("id", "kind", "reason", "canRespond", "canDismiss", "requiresProgress"):
            self.assertEqual(item[key], full[key])
        subject = self.listed(user="admin-1", admin=True, query="?userId=owner-1&presentation=dashboard")["items"][0]
        self.assertTrue(subject["task"]["personalWorkReadOnly"])
        self.assertFalse(subject["task"]["canEditTask"])
        self.assertFalse(subject["canRespond"])
        TaskItem.objects.filter(pk=self.task.pk).update(created_by_user_id="viewer-1", origin_user_id="viewer-1",
            assignee_user_id="viewer-1", source_scope="person", source_user_id="viewer-1")
        self.assertEqual(self.listed(query="?presentation=dashboard")["items"], [])
        for query in ("?presentation=unknown", "?presentation=dashboard&presentation=full"):
            self.assertEqual(self.call(query=query)[0], 400)

    def test_api_create_idempotency_and_audit(self):
        payload = {"action": "create", "taskId": str(self.task.pk), "recipientUserId": self.owner,
            "source": "other-module", "eventId": "ticket-1", "reason": "需要跟进"}
        request = self.request("post", payload)
        request.auth_actor_user_id = "real-operator"
        response = reminders.task_reminders(request)
        self.assertEqual(response.status_code, 201, response.content)
        row = TaskReminder.objects.get()
        self.assertEqual(row.actor_user_id, "real-operator")
        self.assertEqual(row.created_by_user_id, self.owner)
        self.assertEqual(self.call(payload)[0], 200)
        self.assertEqual(self.call({**payload, "reason": "不同内容"})[0], 409)
        self.assertEqual(TaskReminder.objects.count(), 1)

    def test_api_cannot_grant_task_access_to_recipient(self):
        payload = {"action": "create", "taskId": self.task.pk, "recipientUserId": "viewer-1",
            "source": "module", "eventId": "ticket", "reason": "不可强推"}
        self.task.source_scope = "person"; self.task.source_user_id = self.owner; self.task.save()
        self.assertEqual(self.call(payload)[0], 403)
        self.assertFalse(TaskReminder.objects.exists())

    def test_invalid_payloads_and_unauthenticated(self):
        for value in [True, -1, 1.5, "1.5", "9" * 30]:
            self.assertEqual(self.call({"action": "read", "id": value})[0], 400)
        request = self.request(); request.auth_user_id = ""
        self.assertEqual(reminders.task_reminders(request).status_code, 401)

    def assign(self, *ids, new=False):
        api._replace_task_assignees(self.task, [{"id": pk, "name": pk} for pk in ids],
            request=self.request("post"), newly_created=new)
        self.task.save(update_fields=["assignee_user_id", "assignee_user_name"])

    def test_new_assignment_including_self_creates_one_reminder(self):
        self.assign(self.owner, new=True)
        first = TaskReminder.objects.get()
        self.assign(self.owner)
        self.assertEqual(TaskReminder.objects.count(), 1)
        self.assign()
        self.assign(self.owner)
        self.assertEqual(TaskReminder.objects.count(), 2)
        self.assertEqual(first.recipient_user_id, self.owner)

    def test_legacy_materialization_and_reads_do_not_backfill(self):
        self.assertEqual(self.listed()["items"], [])
        self.assign(self.owner)
        self.assertEqual(TaskAssignee.objects.count(), 1)
        self.assertFalse(TaskReminder.objects.exists())

    def test_assignment_failure_rolls_back_reminders(self):
        with self.assertRaises(RuntimeError):
            with transaction.atomic():
                self.assign(self.owner, new=True)
                raise RuntimeError("later task write failed")
        self.assertFalse(TaskReminder.objects.exists())
        self.assertFalse(TaskAssignee.objects.exists())

    def test_actual_create_api_uses_reminder_entry_point(self):
        response = api.tasks_collection(self.fixture.request("post", "/tasks", {
            "content": "新建并交办", "originScope": "person", "treeScope": "person", "treeUserId": self.owner,
            "assigneeUserId": self.owner, "completionConfirmationRequired": False,
            "recipients": [{"type": "employee", "id": self.owner}],
        }, user_id=self.owner, system_admin=False))
        self.assertEqual(response.status_code, 201, response.content)
        row = TaskReminder.objects.get()
        self.assertEqual(row.task_id, int(self.fixture.payload(response)["item"]["id"]))

    def test_independent_copy_never_inherits_assignment_dates_stage_or_assignment_reminder(self):
        for stage in ("processing", "completed"):
            with self.subTest(stage=stage):
                self.task.workflow_stage = stage
                self.task.ended_at = self.now if stage == "completed" else None
                self.task.save()
                copied = TaskItem.objects.get(pk=api._independent_task_copy(self.task, self.request("post"), []))
                self.assertEqual(copied.assignee_user_id, "")
                self.assertIsNone(copied.assignee_department_id)
                self.assertIsNone(copied.start_date)
                self.assertIsNone(copied.estimated_completion_date)
                self.assertIsNone(copied.ended_at)
                self.assertEqual(api._task_workflow_state(copied), "unassigned")
                self.assertEqual(copied.workflow_stage, "processing")
                self.assertFalse(copied.assignees.exists())
                self.assertFalse(TaskReminder.objects.exists())
