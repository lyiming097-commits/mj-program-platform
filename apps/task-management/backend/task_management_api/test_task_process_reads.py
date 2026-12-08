from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from . import task_views as api
from .models import TaskFollow, TaskHistoryLog, TaskParticipant, TaskProcessReadState, TaskProcessRecord, TaskTreeNode
from .rich_text import sanitize_task_detail_html
from .task_process_reads import prime_read_summaries, read_summary
from . import test_task_people as people


@override_settings(ALLOWED_HOSTS=["testserver"], CSRF_TRUSTED_ORIGINS=[])
class TaskProcessReadTests(TestCase):
    setUp = people.TaskPeopleTests.setUp
    write = people.TaskPeopleTests.write
    read = people.TaskPeopleTests.read

    def prepare(self):
        self.task.origin_user_id = "manager"
        self.task.save(update_fields=["origin_user_id"])
        self.first = self.record("manager")
        self.last = self.record("reader")
        self.audit = TaskHistoryLog.objects.create(target_type="task", target_id=str(self.task.pk), action="updated",
            details={"changes": [{"field": "assignees"}, {"field": "estimatedCompletionDate"}]})
        TaskHistoryLog.objects.create(target_type="task", target_id=str(self.task.pk), action="renamed",
            details={"changes": [{"field": "content"}]})
        TaskHistoryLog.objects.create(target_type="task", target_id=str(self.task.pk), action="moved", node_id="timeline:private",
            details={"changes": [{"field": "estimatedCompletionDate"}]})

    def record(self, user="reader", *, action="progress", content="<p>手动填写的处理说明</p>"):
        content_html, content_text = sanitize_task_detail_html(content)
        return TaskProcessRecord.objects.create(task=self.task, action=action, from_stage="processing",
            to_stage="processing", user_id=user, task_version=self.task.version,
            content_html=content_html, content_text=content_text)

    def summary(self):
        response = self.read()
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["item"]["processReadState"]

    def mark(self, summary=None, **extra):
        summary = summary or self.summary()
        return self.write({"processId": summary["latestProcessId"], "historyId": summary["latestHistoryId"], **extra},
            endpoint=self.endpoint + "/process-read")

    def test_existing_records_are_unread_and_get_never_marks_read(self):
        self.prepare()
        self.assertEqual(self.summary()["unreadCount"], 2)
        for _ in range(2):
            result = self.client.get(self.endpoint + "/process-records", secure=True)
            self.assertEqual(result.status_code, 200, result.content)
            self.assertEqual(result.json()["processReadState"]["unreadCount"], 2)
        self.assertFalse(TaskProcessReadState.objects.exists())

    def test_oversized_and_nondecimal_cursors_do_not_advance_read_state(self):
        for field in ("processId", "historyId"):
            for value in ("9" * 5000, "²", str(2**63)):
                with self.subTest(field=field, length=len(value)):
                    response = self.write({"processId": "0", "historyId": "0", field: value},
                        endpoint=self.endpoint + "/process-read")
                    self.assertEqual(response.status_code, 400, response.content)
                    self.assertEqual(response.json()["code"], "INVALID_PROCESS_READ")
        self.assertFalse(TaskProcessReadState.objects.exists())

    def test_roles_deduplicate_and_reading_is_private_shared_and_idempotent(self):
        self.prepare()
        TaskParticipant.objects.create(task=self.task, user_id="manager")
        TaskFollow.objects.create(task=self.task, user_id="manager")
        TaskFollow.objects.create(task=self.task, user_id="reader")
        TaskTreeNode.objects.create(task=self.task, tree_scope="person", tree_user_id="reader")
        before = self.task.version, self.workspace.revision, TaskHistoryLog.objects.count()
        self.assertEqual(self.summary()["unreadCount"], 2)
        for _ in range(2):
            response = self.mark()
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["processReadState"]["unreadCount"], 0)
        self.assertEqual(TaskProcessReadState.objects.count(), 1)
        self.identity["userId"] = "reader"
        self.assertEqual(self.summary()["unreadCount"], 2)
        self.task.refresh_from_db(); self.workspace.refresh_from_db()
        self.assertEqual((self.task.version, self.workspace.revision, TaskHistoryLog.objects.count()), before)

    def test_inflight_updates_survive_and_older_ack_cannot_move_backwards(self):
        self.prepare()
        snapshot = self.summary()
        self.record()
        TaskHistoryLog.objects.create(target_type="task", target_id=str(self.task.pk), action="updated",
            details={"changes": [{"field": "dueDate"}]})
        response = self.mark(snapshot)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["processReadState"]["unreadCount"], 1)
        self.assertEqual(self.mark().json()["processReadState"]["unreadCount"], 0)
        self.assertEqual(self.mark(snapshot).json()["processReadState"]["unreadCount"], 0)

    def test_only_current_roles_receive_counts_not_every_viewer(self):
        self.prepare()
        self.identity["userId"] = "reader"
        self.assertFalse(self.summary()["eligible"])
        self.assertEqual(self.mark().status_code, 403)
        TaskParticipant.objects.create(task=self.task, user_id="reader")
        self.assertEqual(self.summary()["unreadCount"], 2)
        self.task.participants.all().delete()
        self.task.assignee_user_id = "reader"; self.task.save(update_fields=["assignee_user_id"])
        self.assertEqual(self.summary()["unreadCount"], 2)

    def test_participation_following_never_grants_visibility(self):
        self.prepare()
        TaskParticipant.objects.create(task=self.task, user_id="other")
        TaskFollow.objects.create(task=self.task, user_id="other")
        snapshot = self.summary()
        self.identity["userId"] = "other"
        self.assertEqual(self.read().status_code, 404)
        self.assertEqual(self.mark(snapshot).status_code, 404)
        self.assertFalse(TaskProcessReadState.objects.exists())

    def test_forged_users_and_foreign_or_future_cursors_are_rejected(self):
        self.prepare()
        snapshot = self.summary()
        self.assertEqual(self.mark(snapshot, userId="reader").status_code, 400)
        for value in [-1, True, "1.2", 9223372036854775808, 99999999]:
            result = self.write({"processId": value, "historyId": "0"}, endpoint=self.endpoint + "/process-read")
            self.assertEqual(result.status_code, 400, result.content)
        other = api.TaskItem.objects.create(content="其他任务")
        foreign = TaskProcessRecord.objects.create(task=other, action="progress", from_stage="processing", to_stage="processing", task_version=1)
        self.assertEqual(self.mark({**snapshot, "latestProcessId": str(foreign.pk)}).status_code, 400)
        self.assertFalse(TaskProcessReadState.objects.exists())

    def test_proxy_marks_effective_user_and_cross_origin_is_rejected(self):
        self.prepare()
        self.identity.update(actorUserId="other", isProxying=True)
        self.assertEqual(self.mark().status_code, 200)
        self.assertEqual(TaskProcessReadState.objects.get().user_id, "manager")
        result = self.client.patch(self.endpoint + "/process-read", {}, content_type="application/json", secure=True,
            HTTP_ORIGIN="https://untrusted.example", HTTP_SEC_FETCH_SITE="cross-site")
        self.assertEqual(result.status_code, 403)

    def test_labels_deleted_tasks_and_unavailable_auth_fail_closed(self):
        self.prepare()
        snapshot = self.summary()
        self.task.is_task = False; self.task.workflow_stage = ""; self.task.start_date = None
        self.task.save(update_fields=["is_task", "workflow_stage", "start_date"])
        self.assertEqual(self.mark(snapshot).status_code, 404)
        self.task.is_task = True; self.task.is_deleted = True; self.task.save(update_fields=["is_task", "is_deleted"])
        self.assertEqual(self.mark(snapshot).status_code, 404)
        self.org.side_effect = api.AuthOrgClientError("unavailable")
        self.assertGreaterEqual(self.mark(snapshot).status_code, 500)

    def test_bulk_summary_has_constant_query_count(self):
        self.prepare()
        for _ in range(25):
            api.TaskItem.objects.create(content="批量计数", origin_user_id="manager")
        request = self.read().wsgi_request
        tasks = list(api._task_queryset())
        with CaptureQueriesContext(connection) as queries:
            prime_read_summaries(request, tasks)
            for task in tasks:
                read_summary(task, request)
        self.assertLessEqual(len(queries), 3, [row["sql"] for row in queries])

    def test_process_and_history_expose_only_current_snapshot_cutoffs(self):
        self.prepare()
        process = self.client.get(self.endpoint + "/process-records", secure=True).json()
        history = self.client.get(f"/api/task-management/history/task/{self.task.pk}", secure=True).json()
        self.assertEqual(process["processThroughId"], str(self.last.pk))
        self.assertEqual(int(history["processHistoryThroughId"]), max(int(row["id"]) for row in history["items"]))
        self.assertNotIn("readers", process)

    def test_all_workflow_actions_require_notes_and_creation_never_counts(self):
        self.prepare()
        expected = 2
        for action, _label in TaskProcessRecord.ACTION_CHOICES:
            with self.subTest(action=action):
                self.record(action=action, content="")
                self.assertEqual(self.summary()["unreadCount"], expected)
                self.record(action=action, content="<p>填写说明</p><p>第二段</p>")
                if action != TaskProcessRecord.ACTION_CREATED:
                    expected += 1
                self.assertEqual(self.summary()["unreadCount"], expected)
        self.record(action="unknown_automatic_action", content="自动生成内容")
        self.assertEqual(self.summary()["unreadCount"], expected)

    def test_automatic_logs_stay_visible_but_have_zero_unread(self):
        self.prepare()
        self.mark()
        actions = ("created", "accepted", "completed", "archived", "restarted", "aborted_by_creator")
        for action in actions:
            self.record(action=action, content="")
        TaskHistoryLog.objects.create(target_type="task", target_id=str(self.task.pk), action="updated",
            details={"changes": [{"field": "assignees"}, {"field": "dueDate"}]})
        before_records = list(TaskProcessRecord.objects.values())
        before_history = list(TaskHistoryLog.objects.values())
        process = self.client.get(self.endpoint + "/process-records", secure=True).json()
        self.assertEqual(process["processReadState"]["unreadCount"], 0)
        self.assertEqual(process["total"], 2 + len(actions))
        history = self.client.get(f"/api/task-management/history/task/{self.task.pk}", secure=True).json()
        self.assertTrue(any(row["action"] == "updated" for row in history["items"]))
        self.assertEqual(list(TaskProcessRecord.objects.values()), before_records)
        self.assertEqual(list(TaskHistoryLog.objects.values()), before_history)

    def test_posted_blank_rich_text_is_ignored_and_multiple_images_count_once(self):
        self.prepare()
        self.mark()
        image = '<img src="data:image/png;base64,aGVsbG8=">'
        cases = [
            ("", 0), ("<p><br></p>", 0), ("<div> &nbsp; \t </div>", 0),
            ("<p>&#8203;&#65279;</p>", 0),
            ("<p>第一段</p><p>第二段</p>", 1),
            (image + image, 2), ("<p>文字</p>" + image, 3),
        ]
        for content, expected in cases:
            with self.subTest(content=content):
                self.task.refresh_from_db()
                self.workspace.refresh_from_db()
                response = self.write({"action": "progress", "contentHtml": content,
                    "version": self.task.version, "expectedWorkflowStage": self.task.workflow_stage,
                    "revision": self.workspace.revision, "orgRevision": 17},
                    endpoint=self.endpoint + "/process-records", method="post")
                self.assertEqual(response.status_code, 201, response.content)
                self.assertEqual(response.json()["task"]["processReadState"]["unreadCount"], expected)
                self.assertEqual(self.summary()["unreadCount"], expected)

    def test_legacy_blank_text_and_editor_placeholders_do_not_count(self):
        self.prepare()
        whitespace = " \t\r\n\v\f\u0085\u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u200b\u200c\u200d\u200e\u200f\u2028\u2029\u202f\u205f\u2060\u3000\ufeff"
        record = self.record()
        TaskProcessRecord.objects.filter(pk=record.pk).update(content_text=whitespace)
        self.assertEqual(self.summary()["unreadCount"], 2)
        TaskProcessRecord.objects.filter(pk=record.pk).update(content_text=whitespace + "处理")
        self.assertEqual(self.summary()["unreadCount"], 3)

    def test_existing_read_cursors_are_kept_when_recounting_historical_notes(self):
        self.prepare()
        state = TaskProcessReadState.objects.create(task=self.task, user_id="manager",
            process_id=self.first.pk, history_id=self.audit.pk)
        before = (state.process_id, state.history_id, state.updated_at)
        summary = self.summary()
        self.assertEqual(summary["unreadCount"], 1)
        self.assertEqual(summary["readProcessId"], str(self.first.pk))
        self.assertEqual(summary["readHistoryId"], str(self.audit.pk))
        state.refresh_from_db()
        self.assertEqual((state.process_id, state.history_id, state.updated_at), before)
        self.assertEqual(self.mark(summary).json()["processReadState"]["unreadCount"], 0)
        self.record(action="restarted", content="")
        self.assertEqual(self.summary()["unreadCount"], 0)
        self.record(action="completed", content="<p>已完成说明</p>")
        self.assertEqual(self.summary()["unreadCount"], 1)

    def test_unread_is_independent_of_process_pagination_and_audit_duplicates(self):
        self.prepare()
        for _ in range(3):
            record = self.record(content="<p>新的登记</p>")
            TaskHistoryLog.objects.create(target_type="task", target_id=str(self.task.pk), action="progress",
                details={"processRecordId": str(record.pk), "contentText": record.content_text})
        process = self.client.get(self.endpoint + "/process-records?pageSize=1", secure=True).json()
        self.assertEqual(len(process["items"]), 1)
        self.assertEqual(process["total"], 5)
        self.assertEqual(process["processReadState"]["unreadCount"], 5)
        response = self.write({"processId": process["processThroughId"], "historyId": "0"},
            endpoint=self.endpoint + "/process-read")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["processReadState"]["unreadCount"], 0)
