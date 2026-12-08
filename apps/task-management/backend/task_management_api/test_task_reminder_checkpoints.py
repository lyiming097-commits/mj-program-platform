import uuid
from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command

from . import task_reminder_schedule as schedule
from .models import ExternalTaskBinding, TaskItem, TaskProcessRecord, TaskReminder, TaskTodoTimelineCursor
from .test_task_reminders import TaskReminderTests


class TaskCheckpointTests(TaskReminderTests):
    def deadline(self, days, **changes):
        TaskItem.objects.filter(pk=self.task.pk).update(
            estimated_completion_date=self.now.date() + timedelta(days=days),
            assignee_user_id=self.owner, **changes)
        self.task.refresh_from_db()

    def checkpoint(self, days=20):
        self.deadline(days)
        schedule.generate_checkpoints(owner=self.owner)
        return TaskReminder.objects.get(task=self.task, source_key="ten-day-checkpoint", recipient_user_id=self.owner)

    def reply(self, row, **changes):
        return {"action": "respond", "id": str(row.pk), "requestId": str(uuid.uuid4()),
                "response": "progress", "content": "方案已确认，预计按时交付", **changes}

    def test_only_positive_ten_day_multiples_and_near_deadline_days_trigger(self):
        for days in (6, 8, 9, 11, 13, 19, 21, 29):
            with self.subTest(days=days):
                self.deadline(days)
                self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 0)
        for days in (-5, -1, 0, 1, 2, 3, 4, 5, 7, 10, 20, 30, 50, 100):
            with self.subTest(days=days):
                self.task = self.fixture.make_task(f"剩余 {days} 天")
                self.deadline(days)
                self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 1)
                self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 0)

    def test_longer_checkpoint_requires_progress(self):
        row = self.checkpoint(20)
        item = self.listed()["items"][0]
        self.assertTrue(item["canRespond"])
        self.assertTrue(item["needsResponse"])
        self.assertTrue(item["requiresProgress"])
        status, result = self.call(self.reply(row, response="on_time", content=""))
        self.assertEqual((status, result["code"]), (400, "REMINDER_PROGRESS_REQUIRED"))

    def test_workbench_summary_keeps_fired_requirement_after_deadline_edit(self):
        row = self.checkpoint(30)
        self.deadline(34)
        item = self.listed(query="?presentation=dashboard")["items"][0]
        self.assertEqual(item["id"], str(row.pk))
        self.assertEqual(item["remainingDays"], 30)
        self.assertTrue(item["requiresProgress"])
        self.assertTrue(item["canRespond"])
        self.assertTrue(item["deadlineChanged"])
        self.assertEqual(self.call(self.reply(row, content=""))[1]["code"], "REMINDER_PROGRESS_REQUIRED")
        self.assertEqual(self.call(self.reply(row))[0], 200)

    def test_creator_followup_cannot_be_submitted_as_assignee_progress(self):
        self.deadline(30, created_by_user_id="admin-1")
        schedule.generate_checkpoints()
        creator = TaskReminder.objects.get(recipient_user_id="admin-1")
        items = self.listed(user="admin-1", admin=True)["items"]
        item = next(row for row in items if row["id"] == str(creator.pk))
        self.assertFalse(item["canRespond"])
        self.assertFalse(item["requiresProgress"])
        self.assertIn("关注", item["reason"])
        self.assertEqual(self.call(self.reply(creator), user="admin-1", admin=True)[0], 403)

    def test_due_and_overdue_attention_reuses_the_daily_event_without_becoming_mandatory(self):
        row = self.checkpoint(0)
        for _ in range(3):
            self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 0)
        self.assertFalse(self.listed()["items"][0]["requiresProgress"])
        self.assertEqual(self.call(self.reply(row, content=""))[0], 200)
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 1)
            items = self.listed()["items"]
            self.assertEqual(len(items), 1)
            self.assertIn("逾期 1 天", items[0]["reason"])
            self.assertFalse(items[0]["requiresProgress"])

    def test_unhandled_overdue_attention_is_reused_across_days_with_live_countdown(self):
        row = self.checkpoint(0)
        for days in (1, 2, 10):
            with self.subTest(days=days), patch("django.utils.timezone.now", return_value=self.now + timedelta(days=days)):
                self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 0)
                items = self.listed()["items"]
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0]["id"], str(row.pk))
                self.assertIn(f"逾期 {days} 天", items[0]["reason"])
                self.assertFalse(items[0]["requiresProgress"])
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=10)):
            status, result = self.call(self.reply(row, content=""))
            self.assertEqual(status, 200, result)
            self.assertIn("确认当前进展", result["record"]["contentText"])
            self.assertNotIn("可按时完成", result["record"]["contentText"])

    def test_supervised_read_preserves_response_priority_without_response_authority(self):
        self.checkpoint(20)
        item = self.listed(user="admin-1", admin=True, query="?userId=owner-1")["items"][0]
        self.assertTrue(item["needsResponse"])
        self.assertFalse(item["canRespond"])
        self.assertFalse(item["canDismiss"])
        with patch("task_management_api.task_reminder_responses.can_respond", return_value=False):
            self.assertFalse(self.listed()["items"][0]["needsResponse"])

    def test_near_deadline_checkpoints_allow_empty_unified_progress_and_legacy_confirmation(self):
        for days, response in ((7, "progress"), (5, "on_time"), (3, "progress"), (2, "on_time"), (1, "progress")):
            with self.subTest(days=days):
                self.task = self.fixture.make_task(f"短节点 {days}")
                row = self.checkpoint(days)
                item = self.listed()["items"][0]
                self.assertEqual(item["id"], str(row.pk))
                self.assertEqual(item["kind"], "deadline")
                self.assertFalse(item["requiresProgress"])
                before_stage = self.task.workflow_stage
                payload = self.reply(row, response=response, content="  ")
                status, result = self.call(payload)
                self.assertEqual(status, 200, result)
                self.assertIn(f"{days} 天节点：确认可按时完成", result["record"]["contentText"])
                self.assertEqual(self.call(payload)[1]["changed"], False)
                row.refresh_from_db()
                self.task.refresh_from_db()
                self.assertEqual(row.response_data["response"], "on_time")
                self.assertEqual(self.task.workflow_stage, before_stage)

    def test_ten_days_require_content_including_legacy_deadline_kind(self):
        for kind in ("progress", "deadline"):
            with self.subTest(kind=kind):
                self.task = self.fixture.make_task(f"十天必填 {kind}")
                row = self.checkpoint(10)
                TaskReminder.objects.filter(pk=row.pk).update(kind=kind)
                item = self.listed()["items"][0]
                self.assertTrue(item["requiresProgress"])
                for response in ("progress", "on_time"):
                    status, data = self.call(self.reply(row, response=response, content=" \n "))
                    self.assertEqual((status, data["code"]), (400, "REMINDER_PROGRESS_REQUIRED"))
                row.refresh_from_db()
                self.assertFalse(row.response_data)
                self.assertIsNone(row.dismissed_at)
                self.assertFalse(TaskProcessRecord.objects.filter(task=self.task).exists())
                self.assertEqual(self.call(self.reply(row, response="on_time"))[0], 200)

    def test_frozen_thirty_day_checkpoint_still_requires_progress_at_thirty_four(self):
        row = self.checkpoint(30)
        self.deadline(34)
        item = self.listed()["items"][0]
        self.assertEqual(item["remainingDays"], 30)
        self.assertTrue(item["requiresProgress"])
        self.assertTrue(item["canRespond"])
        self.assertEqual(self.call(self.reply(row, content=""))[1]["code"], "REMINDER_PROGRESS_REQUIRED")
        status, data = self.call(self.reply(row))
        self.assertEqual(status, 200, data)
        self.assertIn("30 天节点：登记进展", data["record"]["contentText"])
        self.assertIn(self.task.estimated_completion_date.isoformat(), data["record"]["contentText"])

    def test_optional_checkpoint_does_not_become_required_after_same_day_deadline_edit(self):
        row = self.checkpoint(7)
        self.deadline(30)
        self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 0)
        item = self.listed()["items"][0]
        self.assertEqual(item["remainingDays"], 7)
        self.assertFalse(item["requiresProgress"])
        status, data = self.call(self.reply(row, content=""))
        self.assertEqual(status, 200, data)
        self.assertIn("7 天节点：确认可按时完成", data["record"]["contentText"])

    def test_plain_empty_process_record_does_not_consume_required_reminder(self):
        from . import task_views as api
        row = self.checkpoint(30)
        request = self.fixture.request("post", f"/tasks/{self.task.pk}/process-records", {
            "action": "progress", "contentHtml": "", "version": self.task.version,
            "expectedWorkflowStage": self.task.workflow_stage,
        }, user_id=self.owner, system_admin=False)
        response = api.task_process_records(request, self.task.pk)
        self.assertEqual(response.status_code, 201, response.content)
        row.refresh_from_db()
        self.assertIsNone(row.dismissed_at)
        self.assertFalse(row.response_data)
        self.assertTrue(self.listed()["items"][0]["requiresProgress"])

    def test_legacy_recorded_on_time_request_replays_after_unifying_dialog(self):
        import hashlib
        import json
        row = self.checkpoint(7)
        payload = self.reply(row, response="on_time", content="确认依据")
        record = TaskProcessRecord.objects.create(task=self.task, action="progress",
            content_html="<p>原有确认内容</p>", content_text="原有确认内容", task_version=self.task.version)
        row.response_data = {"requestId": payload["requestId"], "actorId": self.owner,
            "recordId": str(record.pk), "response": "on_time", "fingerprint": hashlib.sha256(
                json.dumps([payload["response"], payload["content"]], ensure_ascii=False).encode()).hexdigest()}
        row.dismissed_at = self.now
        row.save(update_fields=["response_data", "dismissed_at"])
        status, data = self.call(payload)
        self.assertEqual(status, 200, data)
        self.assertFalse(data["changed"])
        self.assertTrue(data["replayed"])
        self.assertEqual(TaskProcessRecord.objects.filter(task=self.task).count(), 1)

    def test_response_is_idempotent_append_without_completing_or_rearranging_task(self):
        row = self.checkpoint()
        before = (self.task.workflow_stage, self.task.start_date, self.task.estimated_completion_date)
        payload = self.reply(row)
        status, data = self.call(payload)
        self.assertEqual(status, 200, data)
        self.assertTrue(data["changed"])
        record_id = data["record"]["id"]
        status, data = self.call(payload)
        self.assertEqual(status, 200, data)
        self.assertFalse(data["changed"])
        self.assertEqual(data["recordId"], record_id)
        self.assertEqual(TaskProcessRecord.objects.filter(task=self.task, action="progress").count(), 1)
        self.task.refresh_from_db()
        self.assertEqual((self.task.workflow_stage, self.task.start_date, self.task.estimated_completion_date), before)
        self.assertEqual(self.call({**payload, "content": "另一个内容"})[0], 409)
        self.assertEqual(self.listed()["items"], [])
        self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 0)

    def test_progress_reply_persists_current_schedule_and_acceptance_state(self):
        for acceptance, state in (("accepted", "not_started"), ("pending_acceptance", "pending_acceptance")):
            with self.subTest(state=state):
                self.task = self.fixture.make_task(f"尚未开始 {state}")
                row = self.checkpoint()
                TaskItem.objects.filter(pk=self.task.pk).update(start_date=None, acceptance_state=acceptance)
                status, body = self.call(self.reply(row))
                self.assertEqual(status, 200, body)
                record = TaskProcessRecord.objects.get(pk=body["record"]["id"])
                self.assertEqual((record.from_stage, record.to_stage), (state, state))
                self.assertEqual((body["record"]["fromState"], body["record"]["toState"]), (state, state))

    def test_pending_checkpoint_does_not_expire_after_three_days(self):
        row = self.checkpoint()
        self.assertIsNone(row.expires_at)
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=4)):
            self.assertEqual(self.listed()["items"][0]["id"], str(row.pk))
        status, data = self.call({"action": "dismiss", "id": row.pk})
        self.assertEqual((status, data["code"]), (409, "REMINDER_RESPONSE_REQUIRED"))

    def test_assignment_and_terminal_status_still_invalidate_rescheduled_event(self):
        row = self.checkpoint()
        self.deadline(23)
        for update in ({"workflow_stage": "completed", "ended_at": self.now},
                       {"workflow_stage": "terminated", "ended_at": self.now},
                       {"is_deleted": True}):
            with self.subTest(update=update):
                TaskItem.objects.filter(pk=self.task.pk).update(**update)
                self.assertEqual(self.listed()["items"], [])
                TaskItem.objects.filter(pk=self.task.pk).update(is_deleted=False, workflow_stage="processing", ended_at=None,
                    estimated_completion_date=self.now.date() + timedelta(days=23))
        TaskItem.objects.filter(pk=self.task.pk).update(assignee_user_id="viewer-1", created_by_user_id="admin-1")
        self.assertEqual(self.listed()["items"], [])
        self.assertIn(self.call(self.reply(row))[0], (403, 404, 409))

    def test_rescheduling_preserves_trigger_day_across_reads_but_expires_at_shanghai_midnight(self):
        row = self.checkpoint(10)
        self.deadline(13)
        for moment in (self.now, self.now.replace(hour=15, minute=59, second=59)):
            with patch("django.utils.timezone.now", return_value=moment):
                for _ in range(2):
                    items = self.listed()["items"]
                    self.assertEqual([item["id"] for item in items], [str(row.pk)])
                    self.assertTrue(items[0]["deadlineChanged"])
                    self.assertEqual(items[0]["remainingDays"], 10)
                    self.assertEqual(items[0]["dueDate"], row.deadline_date.isoformat())
                    self.assertEqual(items[0]["task"]["estimatedCompletionDate"], self.task.estimated_completion_date.isoformat())
                    self.assertIn("今日已提醒", items[0]["reason"])
                    self.assertTrue(items[0]["canRespond"])
        with patch("django.utils.timezone.now", return_value=self.now.replace(hour=16)):
            self.assertEqual(self.listed()["items"], [])
            status, data = self.call(self.reply(row))
            self.assertEqual((status, data["code"]), (409, "REMINDER_STALE"))
        self.assertFalse(TaskProcessRecord.objects.filter(task=self.task).exists())
        self.assertEqual(TaskReminder.objects.filter(task=self.task).count(), 1)

    def test_near_deadline_event_also_survives_clearing_deadline_on_trigger_day(self):
        row = self.checkpoint(7)
        TaskItem.objects.filter(pk=self.task.pk).update(estimated_completion_date=None)
        items = self.listed()["items"]
        self.assertEqual([item["id"] for item in items], [str(row.pk)])
        self.assertEqual(items[0]["remainingDays"], 7)
        self.assertTrue(items[0]["deadlineChanged"])
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            self.assertEqual(self.listed()["items"], [])

    def test_task_edit_api_preserves_the_existing_reminder_and_current_date(self):
        from . import task_views as api
        row = self.checkpoint(10)
        new_deadline = (self.now.date() + timedelta(days=13)).isoformat()
        request = self.fixture.request("patch", f"/tasks/{self.task.pk}",
            {"estimatedCompletionDate": new_deadline, "version": self.task.version},
            user_id=self.owner, system_admin=False)
        response = api.task_item(request, self.task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        items = self.listed()["items"]
        self.assertEqual([item["id"] for item in items], [str(row.pk)])
        self.assertEqual(items[0]["task"]["estimatedCompletionDate"], new_deadline)
        self.assertTrue(items[0]["deadlineChanged"])

    def test_date_edits_reuse_first_daily_trigger_and_do_not_resurrect_a_response(self):
        row = self.checkpoint(20)
        original_reason = row.reason
        for days in (10, 7, 13, 20, 5):
            self.deadline(days)
            self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 0)
            items = self.listed()["items"]
            self.assertEqual([item["id"] for item in items], [str(row.pk)])
            self.assertTrue(items[0]["requiresProgress"], "the original progress checkpoint is not downgraded by editing dates")
        row.refresh_from_db()
        self.assertEqual(row.reason, original_reason)
        self.assertEqual((row.deadline_date - row.milestone_date).days, 20)
        payload = self.reply(row)
        status, data = self.call(payload)
        self.assertEqual(status, 200, data)
        self.assertIn("触发时要求完成日期", data["record"]["contentText"])
        self.assertIn(self.task.estimated_completion_date.isoformat(), data["record"]["contentText"])
        self.assertEqual(self.call(payload)[1]["changed"], False)
        self.deadline(3)
        self.assertEqual(self.listed()["items"], [])
        self.assertEqual(TaskReminder.objects.filter(task=self.task).count(), 1)
        self.assertEqual(TaskProcessRecord.objects.filter(task=self.task).count(), 1)

    def test_next_days_follow_the_new_deadline_without_backfilling(self):
        row = self.checkpoint(10)
        self.deadline(11)
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            items = self.listed()["items"]
            self.assertEqual(len(items), 1)
            self.assertNotEqual(items[0]["id"], str(row.pk))
            self.assertEqual(items[0]["remainingDays"], 10)
            self.assertFalse(items[0]["deadlineChanged"])
            self.assertEqual(items[0]["dueDate"], self.task.estimated_completion_date.isoformat())

    def test_older_trigger_does_not_get_today_retention_when_deadline_is_edited(self):
        self.checkpoint(20)
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            self.deadline(14)
            self.assertEqual(self.listed()["items"], [])

    def test_creator_and_assignee_each_get_one_without_duplicate_for_self(self):
        self.deadline(20, created_by_user_id="admin-1")
        self.assertEqual(schedule.generate_checkpoints(), 2)
        self.assertEqual(set(TaskReminder.objects.values_list("recipient_user_id", "kind")),
                         {(self.owner, "progress"), ("admin-1", "deadline")})
        self.assertEqual(set(TaskReminder.objects.values_list("actor_user_id", flat=True)),
                         {"system:ten-day-checkpoint"})
        TaskReminder.objects.all().delete()
        self.deadline(20, created_by_user_id=self.owner)
        self.assertEqual(schedule.generate_checkpoints(), 1)

    def test_same_day_role_changes_reuse_event_and_do_not_resurrect_response(self):
        self.deadline(20, created_by_user_id=self.owner)
        TaskItem.objects.filter(pk=self.task.pk).update(assignee_user_id="viewer-1")
        self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 1)
        original = TaskReminder.objects.get(recipient_user_id=self.owner)
        self.assertEqual(original.kind, "deadline")
        TaskItem.objects.filter(pk=self.task.pk).update(assignee_user_id=self.owner)
        self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 0)
        original.refresh_from_db()
        self.assertEqual(original.kind, "progress")
        self.assertEqual(len(self.listed()["items"]), 1)
        self.assertEqual(self.call(self.reply(original))[0], 200)
        TaskItem.objects.filter(pk=self.task.pk).update(assignee_user_id="viewer-1")
        self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 0)
        self.assertEqual(self.listed()["items"], [])
        self.assertEqual(TaskReminder.objects.filter(recipient_user_id=self.owner).count(), 1)

    def test_supervision_cannot_reply_or_create_missing_events(self):
        self.deadline(20)
        self.assertEqual(self.listed(user="admin-1", admin=True, query="?userId=owner-1")["items"], [])
        self.assertFalse(TaskReminder.objects.exists())
        row = self.checkpoint()
        data = self.listed(user="admin-1", admin=True, query="?userId=owner-1")
        self.assertFalse(data["items"][0]["canRespond"])
        self.assertFalse(data["items"][0]["canDismiss"])
        self.assertEqual(self.call({**self.reply(row), "userId": self.owner}, user="admin-1", admin=True)[0], 403)

    def test_uneditable_checkpoint_can_be_removed_without_task_process_write(self):
        from . import task_views as api
        row = self.checkpoint()
        with patch.object(api, "_task_process_action_authorized", return_value=False):
            item = self.listed()["items"][0]
            self.assertFalse(item["canRespond"])
            self.assertTrue(item["canDismiss"])
            self.assertEqual(self.call(self.reply(row))[0], 403)
            status, data = self.call({"action": "dismiss", "id": str(row.pk)})
            self.assertEqual((status, data["changed"]), (200, 1))
        self.assertFalse(TaskProcessRecord.objects.filter(task=self.task).exists())
        self.assertEqual(self.listed()["items"], [])

    def test_external_checkpoint_removal_does_not_fabricate_local_progress(self):
        from . import task_views as api
        row = self.checkpoint()
        TaskItem.objects.filter(pk=self.task.pk).update(record_origin="external")
        ExternalTaskBinding.objects.create(task=self.task, app_id="source-app", external_id="reminder-read-only")
        with patch.object(api, "can_view_task", return_value=True):
            item = self.listed()["items"][0]
            self.assertFalse(item["canRespond"])
            self.assertTrue(item["canDismiss"])
            self.assertEqual(self.call(self.reply(row))[0], 403)
            status, data = self.call({"action": "dismiss", "id": str(row.pk)})
            self.assertEqual((status, data["changed"]), (200, 1))
        self.assertFalse(TaskProcessRecord.objects.filter(task=self.task).exists())

    def test_dismiss_permission_rechecks_after_client_observed_read_only_event(self):
        from . import task_views as api
        row = self.checkpoint()
        with patch.object(api, "_task_process_action_authorized", return_value=False):
            self.assertTrue(self.listed()["items"][0]["canDismiss"])
        self.assertEqual(self.call({"action": "dismiss", "id": str(row.pk)})[0], 409)
        row.refresh_from_db()
        self.assertIsNone(row.dismissed_at)

    def test_worker_command_is_safe_to_repeat_and_does_not_backfill(self):
        self.deadline(21)
        call_command("generate_task_reminders", verbosity=0)
        self.assertFalse(TaskReminder.objects.exists())
        self.deadline(20)
        call_command("generate_task_reminders", verbosity=0)
        call_command("generate_task_reminders", verbosity=0)
        self.assertEqual(TaskReminder.objects.filter(recipient_user_id=self.owner).count(), 1)

    def test_reply_rejects_markup_injection_and_preserves_actor(self):
        row = self.checkpoint()
        TaskItem.objects.filter(pk=self.task.pk).update(actor_user_id="previous-operator")
        status, data = self.call(self.reply(row, content="<script>alert(1)</script> 已完成需求核对"))
        self.assertEqual(status, 200, data)
        self.assertNotIn("<script>", data["record"]["contentHtml"])
        self.assertIn("&lt;script&gt;", data["record"]["contentHtml"])
        row.refresh_from_db()
        self.assertEqual(row.response_data["actorId"], self.owner)
        self.task.refresh_from_db()
        self.assertEqual(self.task.actor_user_id, self.owner)

    def test_response_authorization_and_actor_are_rechecked(self):
        from . import task_views as api, task_reminders as reminders
        row = self.checkpoint()
        payload = self.reply(row)
        with patch.object(api, "_task_process_action_authorized", return_value=False):
            self.assertEqual(self.call(payload)[0], 403)
        self.assertEqual(TaskProcessRecord.objects.filter(task=self.task).count(), 0)
        self.assertEqual(self.call(payload)[0], 200)
        request = self.request("post", payload)
        request.auth_actor_user_id = "different-operator"
        self.assertEqual(reminders.task_reminders(request).status_code, 409)
        self.assertEqual(TaskProcessRecord.objects.filter(task=self.task).count(), 1)

    def test_api_events_cannot_reserve_internal_checkpoint_identity(self):
        self.deadline(20)
        event = f"{self.task.pk}:{self.task.estimated_completion_date}:{self.now.date()}"
        payload = {"action": "create", "taskId": str(self.task.pk), "recipientUserId": self.owner,
            "source": "ten-day-checkpoint", "eventId": event, "reason": "API 普通提醒", "kind": "progress"}
        status, result = self.call(payload)
        self.assertEqual(status, 201, result)
        custom = TaskReminder.objects.get(event_key=event)
        self.assertEqual(custom.source_key, f"api:{self.owner}:ten-day-checkpoint")
        self.assertEqual(custom.kind, "notice")
        self.assertEqual(schedule.generate_checkpoints(owner=self.owner), 1)
        self.assertEqual(TaskReminder.objects.filter(event_key=event).count(), 2)
        self.assertEqual(TaskReminder.objects.get(source_key="ten-day-checkpoint").kind, "progress")

    def test_one_task_failure_rolls_back_its_events_and_continues_other_tasks(self):
        from . import task_reminders as reminders
        self.deadline(20, created_by_user_id="admin-1")
        second = self.fixture.make_task("独立任务仍须提醒")
        second.estimated_completion_date = self.task.estimated_completion_date
        second.save(update_fields=["estimated_completion_date"])
        create = reminders.create_reminder
        failed_calls = [0]

        def inject_failure(task, *args, **kwargs):
            if task.pk == self.task.pk:
                failed_calls[0] += 1
                if failed_calls[0] == 2:
                    raise RuntimeError("one task event failed")
            return create(task, *args, **kwargs)

        with patch.object(reminders, "create_reminder", side_effect=inject_failure), \
             self.assertLogs(schedule.logger, level="ERROR"):
            self.assertEqual(schedule.generate_checkpoints(), 1)
        self.assertFalse(TaskReminder.objects.filter(task=self.task).exists())
        self.assertEqual(TaskReminder.objects.get().task_id, second.pk)

    def test_watch_rescans_same_day_after_new_deadline_and_keeps_interval(self):
        from .management.commands import rollover_todo_timeline as worker
        self.deadline(21)
        clock, waits = [0], [0]
        outer = self
        class SimulatedStop:
            def is_set(self):
                return waits[0] >= 11

            def wait(self, _seconds):
                waits[0] += 1
                clock[0] += 30
                if waits[0] == 1:
                    outer.deadline(20)

        with patch.object(worker, "Event", return_value=SimulatedStop()), \
             patch.object(worker, "monotonic", side_effect=lambda: clock[0]), \
             patch.object(worker.signal, "signal"), patch.object(worker, "HEARTBEAT") as heartbeat, \
             patch.object(schedule, "generate_checkpoints", wraps=schedule.generate_checkpoints) as generate:
            call_command("rollover_todo_timeline", watch=True, verbosity=0)
        self.assertEqual(generate.call_count, 2)
        self.assertEqual(heartbeat.touch.call_count, 11)
        self.assertEqual(TaskReminder.objects.filter(source_key="ten-day-checkpoint", recipient_user_id=self.owner).count(), 1)

    def test_reminder_scan_failure_does_not_skip_daily_rollover(self):
        from django.core.management.base import CommandError
        from .management.commands import rollover_todo_timeline as worker
        TaskTodoTimelineCursor.objects.create(owner_user_id=self.owner,
            started_on=self.now.date() - timedelta(days=1),
            arrangements_enabled=True, rolled_through=self.now.date() - timedelta(days=1))
        with patch.object(schedule, "generate_checkpoints", side_effect=RuntimeError("temporary reminder failure")), \
             patch("task_management_api.daily_arrangements.ensure_current") as rollover, \
             patch.object(worker, "HEARTBEAT") as heartbeat, self.assertLogs(worker.logger, level="ERROR"):
            with self.assertRaises(CommandError):
                call_command("rollover_todo_timeline", verbosity=0)
        rollover.assert_called_once_with(self.owner, max_days=None)
        heartbeat.touch.assert_called_once()
