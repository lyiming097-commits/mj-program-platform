import json
from datetime import datetime, timedelta, timezone as dt_timezone
from urllib.parse import urlencode
from unittest.mock import patch

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from . import task_dashboard as dashboard, task_views as api, test_mixed_text_tree as fixtures
from .models import (ExternalTaskAccess, ExternalTaskBinding, TaskAssignee, TaskFollow, TaskItem,
    TaskParticipant, TaskProcessReadState, TaskProcessRecord, TaskReminder, TaskHistoryLog)


class TaskDashboardTests(TestCase):
    now = datetime(2026, 11, 16, 16, 5, tzinfo=dt_timezone.utc)  # November 17 in Shanghai.
    owner = "owner-1"

    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        clock = patch("django.utils.timezone.now", return_value=self.now)
        clock.start(); self.addCleanup(clock.stop)

    def make(self, title, **changes):
        task = self.fixture.make_task(title)
        if changes:
            TaskItem.objects.filter(pk=task.pk).update(**changes)
            task.refresh_from_db()
        return task

    def request(self, *, user=None, actor=None, admin=False, **query):
        request = self.fixture.request("get", "/dashboard?" + urlencode(query),
            user_id=user or self.owner, system_admin=admin)
        if actor:
            request.auth_actor_user_id = actor
            request.auth_is_proxy = actor != request.auth_user_id
        return request

    def call(self, **kwargs):
        response = dashboard.task_dashboard(self.request(**kwargs))
        return response.status_code, json.loads(response.content)

    def data(self, **kwargs):
        status, body = self.call(**kwargs)
        self.assertEqual(status, 200, body)
        return body["dashboard"]

    @staticmethod
    def ids(data):
        return [row["task"]["id"] for row in data["items"]]

    def process(self, task, content="进展", *, action="progress"):
        return TaskProcessRecord.objects.create(task=task, action=action,
            from_stage="processing", to_stage="processing", content_text=content, content_html=f"<p>{content}</p>",
            user_id="viewer-1", task_version=task.version)

    def test_five_modules_keep_unassigned_initiated_and_unfinished_handled_tasks(self):
        unassigned = self.make("我发起的未分配", assignee_user_id="", source_scope="person", source_user_id=self.owner)
        ended = self.make("我发起的已结束", workflow_stage="completed")
        handled = self.make("我已办理仍在进行", created_by_user_id="viewer-1", origin_user_id="viewer-1")
        record = self.process(handled)
        TaskProcessRecord.objects.filter(pk=record.pk).update(user_id=self.owner)
        self.process(ended)  # Someone else's action is not mine.
        self.process(unassigned, action="created")
        self.assertEqual(set(self.ids(self.data(section="initiated"))), {str(unassigned.pk), str(ended.pk)})
        data = self.data(section="handled")
        self.assertEqual(self.ids(data), [str(handled.pk)])
        self.assertEqual(data["items"][0]["task"]["workflowState"], "processing")
        self.assertTrue(data["items"][0]["handledAt"])
        self.assertEqual(data["modulesVersion"], 1)
        self.assertEqual(set(data["moduleCounts"]), {"todo", "required", "initiated", "handled", "notifications"})

    def test_handling_deduplicates_transfer_and_process_sorts_by_handling_and_checks_current_acl(self):
        transfer = self.make("我转交过仍可见", created_by_user_id="viewer-1", origin_user_id="viewer-1",
            assignee_user_id="viewer-1", source_scope="person", source_user_id=self.owner)
        earlier = self.make("较早办理但任务后来更新")
        hidden = self.make("曾办理现在失权", created_by_user_id="viewer-1", origin_user_id="viewer-1",
            assignee_user_id="viewer-1", source_scope="person", source_user_id="viewer-1")
        for task in (earlier, hidden):
            record = self.process(task)
            TaskProcessRecord.objects.filter(pk=record.pk).update(user_id=self.owner, created_at=self.now - timedelta(days=2))
        for target in (str(transfer.pk), str(transfer.pk), "legacy-node", "9" * 19):
            TaskHistoryLog.objects.create(target_type="task", target_id=target, action="updated", actor_user_id=self.owner)
        # Neither reads nor creation nor a proxy's audit edit is handling by the effective user.
        only_read = self.make("只看过", created_by_user_id="viewer-1")
        TaskProcessReadState.objects.create(task=only_read, user_id=self.owner, process_id=0)
        TaskHistoryLog.objects.create(target_type="task", target_id=str(only_read.pk), action="updated", actor_user_id="admin-1")
        self.assertEqual(self.ids(self.data(section="handled")), [str(transfer.pk), str(earlier.pk)])
        self.assertEqual(self.ids(self.data(section="handled", actor="admin-1")), [str(transfer.pk), str(earlier.pk)])

    def test_notifications_are_events_required_is_explicit_and_confirmed_history_is_retained(self):
        from .task_reminders import create_reminder
        task = self.make("消息对应任务", created_by_user_id="viewer-1", origin_user_id="viewer-1",
            assignee_user_id="viewer-1", source_scope="person", source_user_id=self.owner)
        notices = []
        for kind, event, reason in (("notice", "n1", "第一条通知"), ("notice", "n2", "第二条通知"),
                                   ("required", "r1", "需要明确确认")):
            notices.append(create_reminder(task, self.owner, source="test", event=event, reason=reason,
                user_id="viewer-1", actor_id="viewer-1", kind=kind)[0])
        unread = self.make("只有未读处理记录")
        self.process(unread)
        data = self.data(section="notifications")
        self.assertEqual([row["notification"]["id"] for row in data["items"]], [str(notices[1].pk), str(notices[0].pk)])
        self.assertEqual(data["moduleCounts"]["required"], 1)
        self.assertEqual(data["moduleCounts"]["notifications"], 2)
        required = self.data(section="required")
        self.assertTrue(required["items"][0]["notification"]["canConfirm"])
        TaskReminder.objects.filter(pk=notices[2].pk).update(read_at=self.now, read_actor_user_id=self.owner)
        confirmed = self.data(section="required")
        self.assertEqual(confirmed["moduleCounts"]["required"], 0)
        self.assertEqual(confirmed["total"], 1)
        self.assertFalse(confirmed["items"][0]["notification"]["canConfirm"])
        self.assertEqual(self.data(section="notifications", search="第二条")["total"], 1)
        # Notification history is never an access grant.
        TaskItem.objects.filter(pk=task.pk).update(source_user_id="viewer-1")
        self.assertEqual(self.data(section="required")["total"], 0)
        self.assertEqual(self.data(section="notifications")["moduleCounts"]["notifications"], 0)

    def test_todo_includes_own_work_and_current_review_actions_without_duplicates(self):
        mine = self.make("自己负责")
        review = self.make("需要我审批", created_by_user_id=self.owner, origin_user_id="viewer-1",
            source_scope="person", source_user_id=self.owner, assignee_user_id="viewer-1",
            workflow_stage="pending_confirmation", pending_action="complete")
        self.make("只是我发起的", assignee_user_id="viewer-1")
        self.make("已结束", workflow_stage="terminated")
        self.assertEqual(set(self.ids(self.data(section="todo"))), {str(mine.pk), str(review.pk)})

    def test_sections_use_task_identity_and_shanghai_due_date_not_layout_or_horizon(self):
        overdue = self.make("逾期", estimated_completion_date="2026-11-16", planning_horizon="long")
        due = self.make("今日到期", estimated_completion_date="2026-11-17")
        later = self.make("未开始", start_date="2026-11-18", estimated_completion_date="2026-11-19")
        no_due = self.make("未定日期")
        self.make("已完成", workflow_stage="completed", estimated_completion_date="2026-11-16")
        self.make("已终止", workflow_stage="terminated")
        self.make("已删除", is_deleted=True)
        self.make("标签", is_task=False, assignee_user_id="", assignee_user_name="", start_date=None,
            estimated_completion_date=None, workflow_stage="", completion_confirmation_required=False)
        self.make("未分配", assignee_user_id="", source_scope="person", source_user_id=self.owner)
        outgoing = self.make("交办给同事", assignee_user_id="viewer-1", source_scope="person", source_user_id=self.owner)
        # An assignment relation supersedes the obsolete single-column value.
        replaced = self.make("旧负责人列不再有效")
        TaskAssignee.objects.create(task=replaced, user_id="viewer-1", user_name="同事")
        TaskAssignee.objects.create(task=due, user_id=self.owner, user_name="本人")
        TaskParticipant.objects.create(task=due, user_id=self.owner)
        TaskFollow.objects.create(task=due, user_id=self.owner)
        data = self.data()
        self.assertEqual(data["today"], "2026-11-17")
        self.assertEqual(self.ids(data), list(map(str, [overdue.pk, due.pk, later.pk, no_due.pk])))
        self.assertEqual(data["counts"], {"mine": 4, "overdue": 1, "due_today": 1, "confirmation": 0, "extension": 0, "unread": 0, "outgoing": 1})
        self.assertEqual(self.ids(self.data(section="overdue")), [str(overdue.pk)])
        self.assertEqual(self.ids(self.data(section="due_today")), [str(due.pk)])
        self.assertEqual(self.ids(self.data(section="outgoing")), [str(outgoing.pk)])
        self.assertEqual(next(row["task"] for row in data["items"] if row["task"]["id"] == str(later.pk))["workflowState"], "not_started")

    def test_confirmation_means_current_user_can_review_not_waiting_for_someone_else(self):
        mine_waiting = self.make("我提交后等别人确认", created_by_user_id="viewer-1",
            workflow_stage="pending_confirmation", pending_action="complete")
        review = self.make("由我发起的任务待确认", created_by_user_id=self.owner, assignee_user_id="viewer-1",
            origin_user_id="viewer-1", source_scope="person", source_user_id=self.owner,
            workflow_stage="pending_confirmation", pending_action="complete")
        terminate = self.make("待我确认终止", created_by_user_id=self.owner, assignee_user_id="viewer-1",
            origin_user_id="viewer-1", source_scope="person", source_user_id=self.owner,
            workflow_stage="pending_confirmation", pending_action="terminate")
        self.make("另一个人的私人审批", created_by_user_id="viewer-1", assignee_user_id="viewer-1",
            origin_user_id="viewer-1", source_scope="person", source_user_id="viewer-1",
            workflow_stage="pending_confirmation", pending_action="complete")
        self.make("只是来源图管理者不能审批", created_by_user_id="viewer-1", assignee_user_id="viewer-1",
            origin_user_id="viewer-1", source_scope="person", source_user_id=self.owner,
            workflow_stage="pending_confirmation", pending_action="complete")
        data = self.data(section="confirmation")
        self.assertEqual(set(self.ids(data)), {str(review.pk), str(terminate.pk)})
        self.assertNotIn(str(mine_waiting.pk), self.ids(data))
        self.assertEqual(data["counts"]["confirmation"], 2)
        self.assertEqual(data["counts"]["mine"], 1)
        actions = next(row["task"]["availableProcessActions"] for row in data["items"] if row["task"]["id"] == str(review.pk))
        self.assertIn("archived", actions)

    def test_unread_counts_tasks_and_keeps_completed_items_without_granting_participant_or_follow_access(self):
        finished = self.make("完成后仍有未读", workflow_stage="completed")
        first = self.process(finished)
        self.process(finished, "又一条说明")
        participant = self.make("参与且有查看权限", origin_user_id="viewer-1", created_by_user_id="viewer-1",
            assignee_user_id="viewer-1", source_scope="person", source_user_id=self.owner)
        TaskParticipant.objects.create(task=participant, user_id=self.owner)
        self.process(participant)
        followed = self.make("关注且有查看权限", origin_user_id="viewer-1", created_by_user_id="viewer-1",
            assignee_user_id="viewer-1", source_scope="person", source_user_id=self.owner)
        TaskFollow.objects.create(task=followed, user_id=self.owner)
        self.process(followed)
        hidden = self.make("关注不授予私人任务权限", origin_user_id="viewer-1", created_by_user_id="viewer-1",
            assignee_user_id="viewer-1", source_scope="person", source_user_id="viewer-1")
        TaskParticipant.objects.create(task=hidden, user_id=self.owner)
        TaskFollow.objects.create(task=hidden, user_id=self.owner)
        self.process(hidden)
        silent = self.make("空说明与自动历史")
        self.process(silent, "")
        self.process(silent, "自动创建", action="created")
        data = self.data(section="unread")
        self.assertEqual(set(self.ids(data)), {str(finished.pk), str(participant.pk), str(followed.pk)})
        self.assertEqual(data["counts"]["unread"], 3)
        task = next(row["task"] for row in data["items"] if row["task"]["id"] == str(finished.pk))
        self.assertEqual(task["processReadState"]["unreadCount"], 2)
        TaskProcessReadState.objects.create(task=finished, user_id=self.owner, process_id=first.pk + 1)
        self.assertEqual(self.data(section="unread")["counts"]["unread"], 2)

    def test_archived_unread_summaries_preserve_terminal_outcome_and_follow_unarchive(self):
        for stage in ("completed", "terminated"):
            with self.subTest(stage=stage):
                task = self.make("归档后仍有处理说明", workflow_stage=stage, is_archived=True)
                self.process(task, "归档后补充说明")
                summary = next(row["task"] for row in self.data(section="unread")["items"]
                    if row["task"]["id"] == str(task.pk))
                self.assertTrue(summary["isArchived"])
                self.assertEqual(summary["workflowStateLabel"], "归档")
                self.assertEqual((summary["workflowStage"], summary["workflowState"]), (stage, stage))
                self.assertNotIn(str(task.pk), self.ids(self.data(section="mine")))
                TaskItem.objects.filter(pk=task.pk).update(is_archived=False)
                restored = next(row["task"] for row in self.data(section="unread")["items"]
                    if row["task"]["id"] == str(task.pk))
                self.assertFalse(restored["isArchived"])
                self.assertEqual(restored["workflowStateLabel"], api._task_workflow_state_label(stage))

    def test_search_and_stable_pagination_do_not_change_summary_counts(self):
        tasks = [self.make(f"任务 {index:02d}", updated_at=self.now, estimated_completion_date="2026-11-18") for index in range(35)]
        tagged = tasks[0]
        TaskItem.objects.filter(pk=tagged.pk).update(task_labels=["采购"])
        first, second = self.data(), self.data(page=2)
        self.assertEqual(len(first["items"]), 30)
        self.assertEqual(len(second["items"]), 5)
        self.assertEqual(self.ids(first) + self.ids(second), [str(row.pk) for row in tasks])
        self.assertTrue(first["hasMore"]); self.assertFalse(second["hasMore"])
        selected = self.data(search="  采购  ")
        self.assertEqual(self.ids(selected), [str(tagged.pk)])
        self.assertEqual(selected["total"], 1)
        self.assertEqual(selected["counts"], first["counts"])
        self.assertEqual(self.data(page=9)["items"], [])
        self.assertEqual(self.data(search="no match")["counts"]["mine"], 35)

    def test_identity_is_effective_logged_in_user_and_query_cannot_select_another_person(self):
        owner = self.make("被代理人的任务")
        self.make("操作人自己的任务", created_by_user_id="admin-1", assignee_user_id="admin-1", origin_user_id="admin-1")
        self.assertEqual(self.ids(self.data(actor="admin-1")), [str(owner.pk)])
        self.assertEqual(self.call(userId="admin-1")[0], 403)
        self.assertEqual(self.call(user="admin-1", admin=True, userId=self.owner)[0], 403)
        request = self.request(); request.auth_user_id = ""
        self.assertEqual(dashboard.task_dashboard(request).status_code, 401)

    @override_settings(TASK_EXTERNAL_PROVIDERS={"source-app": {"name": "来源业务系统", "baseUrl": "https://provider.invalid"}})
    def test_external_source_permissions_and_actor_lease_apply_to_items_and_counts(self):
        task = self.make("来源机密", record_origin="external")
        binding = ExternalTaskBinding.objects.create(task=task, app_id="source-app", external_id="e-1",
            source_version=2, source_status="processing")
        grant = ExternalTaskAccess.objects.create(binding=binding, user_id=self.owner, actor_id=self.owner,
            can_view=True, access_version=2, task_version=2, expires_at=self.now + timedelta(minutes=5))
        data = self.data()
        self.assertEqual(data["counts"]["mine"], 1)
        self.assertEqual(data["items"][0]["source"]["name"], "来源业务系统")
        self.assertEqual(self.data(actor="admin-1", admin=True)["counts"]["mine"], 0)
        grant.expires_at = self.now; grant.save()
        self.assertEqual(self.data()["items"], [])
        self.assertEqual(self.data()["counts"]["mine"], 0)

    def test_validation_is_explicit_and_dependency_failure_is_not_reported_as_zero(self):
        for query in [{"section": "all"}, {"page": "0"}, {"page": "-1"}, {"page": "1.5"},
                      {"page": "١"}, {"page": "1000001"}, {"search": "x" * 201}, {"search": "x\ny"}]:
            with self.subTest(query=query):
                self.assertEqual(self.call(**query)[0], 400)
        request = self.request()
        request.GET = request.GET.copy(); request.GET.setlist("section", ["mine", "outgoing"])
        self.assertEqual(dashboard.task_dashboard(request).status_code, 400)
        with patch.object(api, "_org_snapshot", side_effect=api.AuthOrgClientError("组织服务不可用", status_code=503)):
            status, body = self.call()
        self.assertEqual(status, 503)
        self.assertNotIn("dashboard", body)

    def test_bulk_summary_does_not_read_or_write_layouts_attachments_or_rich_details(self):
        for index in range(40):
            task = self.make(f"批量 {index}", detail_text="正文不应加载", detail_html="<p>正文</p>")
            self.process(task)
        # Warm the organization mirror before measuring this endpoint's read
        # path. It must not initialize plans or roll over any existing dates.
        self.data()
        with CaptureQueriesContext(connection) as captured:
            data = self.data()
        sql = "\n".join(row["sql"].lower() for row in captured)
        for table in ["task_tree_nodes", "task_todo", "task_attachments", "taskpersonalarchive", "taskpoolstate"]:
            self.assertNotIn(table, sql)
        self.assertNotIn('"detail_html"', sql)
        self.assertNotIn('"detail_text"', sql)
        self.assertNotIn('"timeline_history"', sql)
        # The existing mandatory organization authorization refresh records
        # its freshness timestamp. No task, inbox or layout state may change.
        writes = [row["sql"] for row in captured if row["sql"].lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE"))
                  and not row["sql"].startswith('UPDATE "task_department_directory_state"')]
        self.assertEqual(writes, [])
        # Two bounded reads now scan today's checkpoints and business department
        # membership. This ceiling still rejects per-task query growth.
        self.assertLess(len(captured), 28, f"expected batched reads, got {len(captured)} queries")
        self.assertEqual(data["counts"]["mine"], 40)
        self.assertEqual(data["counts"]["unread"], 40)
        self.assertEqual(len(data["items"]), 30)
        self.assertNotIn("detailHtml", data["items"][0]["task"])
        self.assertNotIn("attachments", data["items"][0]["task"])
