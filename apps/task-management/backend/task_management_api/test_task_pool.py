"""Task pool contracts using real domain writes and isolated database state."""
from datetime import date, timedelta
import uuid
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from . import daily_arrangements as daily, todo_timeline, task_pool as pool_api, task_views as api
from . import test_mixed_text_tree as fixtures
from .models import TaskAssignee, TaskDepartment, TaskItem, TaskPoolState, TaskTodoCategory, TaskTodoTimelineVersion, TaskTreeNode, TaskUserView
from .tree_operations import tree_operation


class TaskPoolTests(TestCase):
    owner = "owner-1"
    day = date(2026, 11, 10)

    def setUp(self):
        self.fixture = fixtures.MixedTextTreeTests()
        self.fixture.setUp()
        clock = patch("django.utils.timezone.localdate", return_value=self.day)
        clock.start()
        self.addCleanup(clock.stop)
        daily.ensure_current(self.owner, today=self.day, enable=True)

    def task(self, title="待办", *, creator="admin-1", assignee=None, stage="processing"):
        task = self.fixture.make_task(title, owner_id=creator)
        task.assignee_user_id = assignee if assignee is not None else self.owner
        task.workflow_stage = stage
        task.save()
        # Historical normalization/reassignment can make a creator's own task pending too.
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="pending_acceptance", accepted_at=None,
            accepted_by_user_id="", accepted_by_name="")
        task.refresh_from_db()
        return task

    def request(self, method="get", payload=None, path="/task-pool"):
        return self.fixture.request(method, path, payload, user_id=self.owner, system_admin=False)

    def call(self, payload=None):
        response = pool_api.task_pool(self.request("post" if payload is not None else "get", payload))
        return response, self.fixture.payload(response)

    def pool(self):
        response, data = self.call()
        self.assertEqual(response.status_code, 200, data)
        return data["pool"]

    def ids(self):
        return {int(item["task"]["id"]) for item in self.pool()["items"]}

    def spec(self, day=None, target=None):
        day = day or self.day
        _, state = todo_timeline.state_for_date(self.owner, day, daily=True)
        return {"effectiveDate": day.isoformat(), "dailyArrangement": True, **state.revision,
                **({"target": target} if target else {})}

    def arrange(self, *tasks, day=None, target=None):
        return self.call({"action": "arrange", "poolVersion": self.pool()["version"],
            "sources": [{"kind": "task", "id": str(task.pk)} for task in tasks],
            "targetTimeline": self.spec(day, target or {"kind": "day"})})

    def withdraw(self, sources, day=None):
        return self.call({"action": "return", "poolVersion": self.pool()["version"],
            "sources": sources, "sourceTimeline": self.spec(day)})

    def state(self, day=None):
        return todo_timeline.state_for_date(self.owner, day or self.day, daily=True)

    def position(self, task, *, day=None, original=False, parent=None):
        rows, state = self.state(day)
        state.placements[task.pk] = {"inDay": parent is None, "sortOrder": len(state.placements),
            "isOriginal": original, "categoryId": parent.pk if parent else None}
        todo_timeline.save_state(self.owner, day or self.day, rows, state, self.owner)

    def label(self, name, *, parent=None, task=None, original=False):
        rows, state = self.state()
        row = TaskTodoCategory.objects.create(owner_user_id=self.owner, name=name)
        row.parent_id = parent.pk if parent else None
        if task:
            row.content_task_id, row.display_type, row.is_original = task.pk, "task", original
        rows.append(row)
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        return row

    def collection_label(self, name, *, parent=None, task=None, role="", owner=None):
        owner = owner or self.owner
        rows, state = todo_timeline.state_for_date(owner, self.day)
        row = TaskTodoCategory.objects.create(owner_user_id=owner, name=name)
        row.parent_id, row.default_role = parent.pk if parent else None, role
        if task:
            row.content_task_id, row.display_type, row.is_original = task.pk, "task", False
        rows.append(row)
        todo_timeline.save_state(owner, self.day, rows, state, owner)
        return row

    def move_collection(self, row, target=None):
        _, state = todo_timeline.state_for_date(self.owner, self.day)
        response = api.todo_timeline_nodes_move(self.request("post", {
            "effectiveDate": self.day.isoformat(), **state.revision, "fullTree": True,
            "sources": [{"kind": "category", "id": str(row.pk)}],
            "target": {"kind": "category", "id": str(target.pk)} if target else {"kind": "day"},
            "placement": "inside",
        }))
        self.assertEqual(response.status_code, 200, response.content)

    def test_pending_inbox_ignores_creator_dates_and_existing_positions(self):
        incoming, own = self.task(), self.task("自己重新分配", creator=self.owner)
        for task in (incoming, own):
            task.start_date = self.day + timedelta(days=40)
            task.save()
        self.position(incoming, day=self.day - timedelta(days=8))
        self.position(incoming, day=date(2027, 3, 1))
        memo = self.collection_label("备忘录", role="memo")
        self.collection_label(incoming.content, parent=memo, task=incoming)
        self.collection_label(incoming.content, task=incoming)
        own.refresh_from_db()
        self.assertEqual(own.acceptance_state, "accepted")
        self.assertEqual(self.ids(), {incoming.pk})
        self.assertEqual((self.pool()["total"], len(self.pool()["items"])), (1, 1))
        self.assertFalse(self.pool()["acceptanceSupported"])

    def test_pool_excludes_accepted_unassigned_other_receivers_and_terminal_or_confirmation(self):
        expected = self.task()
        accepted = self.task("已经接受")
        TaskItem.objects.filter(pk=accepted.pk).update(acceptance_state="accepted")
        self.task("未分配", assignee="")
        self.task("其他人", assignee="viewer-1")
        for stage in ("completed", "terminated"):
            self.task(stage, stage=stage)
        awaiting = self.task("审批")
        TaskItem.objects.filter(pk=awaiting.pk).update(workflow_stage="pending_confirmation", pending_action="complete")
        department_task = self.task("部门接收")
        department_task.assignee_department = TaskDepartment.objects.create(name="接收部门")
        department_task.save()
        api._new_label_content("标签", ("company", None, "", None), self.owner)
        self.assertEqual(self.ids(), {expected.pk})

    def test_canonical_assignee_overrides_stale_legacy_column(self):
        task = self.task()
        TaskAssignee.objects.create(task=task, user_id="viewer-1", user_name="其他人")
        self.assertEqual(self.ids(), set())
        task.assignee_user_id = "viewer-1"
        task.save()
        task.assignees.all().delete()
        TaskAssignee.objects.create(task=task, user_id=self.owner, user_name="本人")
        self.assertEqual(self.ids(), {task.pk})

    def test_sources_follow_creation_authority_and_not_existing_position(self):
        company = self.task("公司任务")
        department = TaskDepartment.objects.create(name="产品部")
        dept_task = self.task("部门任务")
        dept_task.source_scope, dept_task.source_department = "department", department
        dept_task.save()
        view = TaskUserView.objects.create(owner_user_id=self.owner, key="custom", name="项目视图")
        custom = self.task("自定义视图")
        custom.source_scope, custom.source_view = "person", view
        custom.save()
        own = self.task("自己创建", creator=self.owner)
        own.origin_scope, own.source_scope = "person", "person"
        own.save()
        sources = {int(row["task"]["id"]): row["source"]["name"] for row in self.pool()["items"]}
        self.assertEqual(sources, {company.pk: "公司任务", dept_task.pk: "产品部", custom.pk: "项目视图"})
        self.assertEqual(own.acceptance_state, "accepted")

    def test_legacy_actions_cannot_write_even_with_valid_dates_or_receipt_retries(self):
        task = self.task()
        before = TaskItem.objects.values().get(pk=task.pk)
        state = self.state()[1]
        for action in ("accept", "arrange", "return"):
            payload = {"action": action, "taskId": str(task.pk), "taskVersion": task.version,
                "sources": [{"kind": "task", "id": str(task.pk)}], "poolVersion": 0,
                "targetTimeline": self.spec(target={"kind": "day"}), "estimatedCompletionDate": "2099-01-01"}
            with self.subTest(action=action):
                response, data = self.call(payload)
                self.assertEqual(response.status_code, 409, data)
                self.assertEqual(data["code"], "POOL_ACCEPTANCE_COMMAND_REQUIRED")
            command = {"operationId": str(uuid.uuid4()), "route": "task-pool", "payload": payload}
            for _ in range(2):
                response = tree_operation(self.request("post", command, "/tree-operations"))
                self.assertEqual(response.status_code, 400 if action == "accept" else 409, response.content)
        self.assertEqual(before, TaskItem.objects.values().get(pk=task.pk))
        self.assertFalse(TaskPoolState.objects.exists())
        self.assertEqual(self.state()[1].revision, state.revision)

    def test_retired_classification_is_rejected_and_stored_terms_do_not_filter(self):
        first, second = self.task(), self.task("相同标题")
        saved = TaskPoolState.objects.create(owner_user_id=self.owner, task_terms={str(first.pk): "long"})
        self.assertFalse(self.pool()["supportsTerms"])
        self.assertEqual(self.ids(), {first.pk, second.pk})
        for value in ("medium", [], None):
            response, data = self.call({"action": "classify", "taskId": str(first.pk), "term": value})
            self.assertEqual(response.status_code, 400, data)
            self.assertEqual(data["code"], "POOL_TERMS_UNSUPPORTED")
        saved.refresh_from_db()
        self.assertEqual(saved.task_terms, {str(first.pk): "long"})
        self.assertEqual(saved.version, 0)

    def test_malformed_actions_are_client_errors_and_never_create_pool_state(self):
        for action in ([], {}, True, None, "unknown"):
            with self.subTest(action=action):
                response, data = self.call({"action": action})
                self.assertEqual(response.status_code, 400, data)
                self.assertFalse(TaskPoolState.objects.exists())

    def test_supervised_pool_is_read_only_and_uses_subjects_pending_state(self):
        planned, available = self.task("已放图内"), self.task("尚未放图")
        self.position(planned)
        response = pool_api.task_pool(self.fixture.request("get", f"/task-pool?userId={self.owner}"))
        data = self.fixture.payload(response)
        self.assertEqual(response.status_code, 200, data)
        self.assertTrue(data["readOnly"])
        self.assertEqual({int(row["task"]["id"]) for row in data["pool"]["items"]}, {planned.pk, available.pk})
        self.assertTrue(all(not row["task"]["canEditTask"] for row in data["pool"]["items"]))
        self.assertFalse(TaskPoolState.objects.exists())
        denied = self.fixture.request("get", f"/task-pool?userId={self.owner}", user_id="viewer-1", system_admin=False)
        self.assertEqual(pool_api.task_pool(denied).status_code, 403)
        self.assertEqual(self.call({"action": "seen", "userId": "admin-1", "assignments": {}})[0].status_code, 403)

    def test_seen_receipts_survive_edits_but_cannot_consume_new_assignment(self):
        task = self.task()
        stamp = self.pool()["items"][0]["assignedAt"]
        self.assertEqual(self.call({"action": "seen", "assignments": {str(task.pk): stamp}})[0].status_code, 200)
        task.content = "改标题"
        task.save()
        self.assertEqual(self.pool()["newCount"], 0)
        TaskAssignee.objects.create(task=task, user_id=self.owner, user_name="本人")
        self.assertEqual(self.pool()["newCount"], 1)
        self.call({"action": "seen", "assignments": {str(task.pk): stamp}})
        self.assertEqual(self.pool()["newCount"], 1)

    def test_membership_count_queries_remain_bounded_and_empty_reads_do_not_initialize_pool(self):
        self.pool()
        self.assertFalse(TaskPoolState.objects.exists())
        task = self.task()
        self.collection_label(task.content, task=task)
        for offset in range(-12, 13):
            self.position(task, day=self.day + timedelta(days=offset))
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(pool_api.scheduled_counts(self.owner, workspace=self.fixture.workspace), {task.pk: 26})
        self.assertLessEqual(len(queries), 3)
        self.assertTrue(all(row["sql"].lstrip().upper().startswith(("SELECT", "DECLARE")) for row in queries))
        self.assertEqual(self.ids(), {task.pk})
