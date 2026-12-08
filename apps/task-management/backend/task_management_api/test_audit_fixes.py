from datetime import date, datetime, timezone as utc
from unittest.mock import patch

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase

from . import task_views as api, task_timeline_periods as periods, tests as helpers
from .migration_test_case import IsolatedMigrationTestCase
from .models import TaskItem, TaskTreeNode, TaskTodoTimelineVersion
from .task_workspace_candidates import workspace_candidate_ids
from .task_identity import prime_deletion_positions


class AuditFixTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()

    def request(self, method="get", path="/workspace", payload=None, user="member-1"):
        return self.fixture.request(method, path, payload, user_id=user)

    def test_all_date_writes_normalize_reversed_plan_and_keep_equal_or_missing_dates(self):
        task = self.fixture.make_task("日期规则", assignee_user_id="member-1")
        for fields, expected in [
            ({"startDate": "2026-10-24", "estimatedCompletionDate": "2026-10-23"}, None),
            ({"estimatedCompletionDate": "2026-10-24"}, date(2026, 10, 24)),
            ({"startDate": "2026-10-25"}, None),
            ({"startDate": None, "estimatedCompletionDate": "2026-10-23"}, date(2026, 10, 23)),
        ]:
            # Required dates belong to the initiator; this test exercises
            # normalization, while the receiver-forbidden path has its own suite.
            response = api.task_item(self.request("patch", f"/tasks/{task.pk}", fields, user="admin-1"), task.pk)
            self.assertEqual(response.status_code, 200, response.content)
            task.refresh_from_db()
            self.assertEqual(task.estimated_completion_date, expected)
            self.assertEqual(self.fixture.payload(response)["item"]["estimatedCompletionDate"], expected.isoformat() if expected else "")
        # ORM callers may supply ISO strings alongside Python dates.
        task.start_date = "2026-10-26"
        task.estimated_completion_date = date(2026, 10, 23)
        task.save()
        self.assertIsNone(task.estimated_completion_date)

    def test_completion_is_stable_under_edits_and_restart_starts_a_new_end(self):
        task = self.fixture.make_task("结束日", assignee_user_id="member-1", completion_confirmation_required=False)
        self.fixture.accept_task(task)
        old_end = datetime(2026, 10, 22, 4, tzinfo=utc.utc)
        with patch("django.utils.timezone.now", return_value=old_end):
            completed = self.fixture.process_task(task, "completed")
        self.assertEqual(completed.status_code, 201, completed.content)
        task.refresh_from_db()
        self.assertEqual(task.ended_at, old_end)
        api.task_item(self.request("patch", f"/tasks/{task.pk}", {"content": "完成后改标题"}), task.pk)
        task.refresh_from_db()
        self.assertEqual(periods.terminal_date(task), "2026-10-22")
        restarted = self.fixture.process_task(task, "restarted")
        self.assertEqual(restarted.status_code, 201, restarted.content)
        task.refresh_from_db()
        self.assertIsNone(task.ended_at)
        self.assertEqual(periods.terminal_date(task), "")
        new_end = datetime(2026, 10, 26, 4, tzinfo=utc.utc)
        with patch("django.utils.timezone.now", return_value=new_end):
            completed = self.fixture.process_task(task, "completed")
        self.assertEqual(completed.status_code, 201, completed.content)
        task.refresh_from_db()
        self.assertEqual(task.ended_at, new_end)

    def test_unrelated_changes_allow_workflow_delete_and_create_but_not_stale_task(self):
        task = self.fixture.make_task("要处理", assignee_user_id="member-1", completion_confirmation_required=False)
        self.fixture.accept_task(task)
        other = self.fixture.make_task("其他用户修改")
        pending = self.request("post", f"/tasks/{task.pk}/process-records", {
            "action": "completed", "expectedWorkflowStage": "processing"})
        deletion = self.request("delete", f"/tasks/{other.pk}", user="admin-1")
        creation = self.request("post", "/tasks", {"content": "不被打断的新建", "originScope": "person",
            "treeScope": "person", "treeUserId": "member-1", "recipients": [{"type": "employee", "id": "member-1"}]})
        self.fixture.workspace.revision += 3
        self.fixture.workspace.save(update_fields=["revision"])
        response = api.task_process_records(pending, task.pk)
        self.assertEqual(response.status_code, 201, response.content)
        response = api.task_item(deletion, other.pk)
        self.assertEqual(response.status_code, 200, response.content)
        response = api.tasks_collection(creation)
        self.assertEqual(response.status_code, 201, response.content)
        repeated = api.task_process_records(pending, task.pk)
        self.assertEqual(repeated.status_code, 409, repeated.content)

    def test_personal_candidates_close_all_occurrence_ancestor_paths_and_exclude_unrelated(self):
        top = self.fixture.make_task("另一个位置的祖先")
        parent = self.fixture.make_task("被携带的父任务")
        mine = self.fixture.make_task("我负责的任务", assignee_user_id="member-1")
        top_node = TaskTreeNode.objects.create(task=top, tree_scope="company")
        parent_node = TaskTreeNode.objects.create(task=parent, tree_scope="company")
        TaskTreeNode.objects.create(task=mine, tree_scope="company", parent_node=parent_node)
        TaskTreeNode.objects.create(task=parent, tree_scope="company", parent_node=top_node)
        unrelated = [self.fixture.make_task(f"无关 {index}", recipient_id="other-1") for index in range(20)]
        candidates = workspace_candidate_ids(self.request(), self.fixture.workspace, personal=True)
        self.assertTrue({mine.pk, parent.pk, top.pk}.issubset(candidates))
        self.assertFalse(set(row.pk for row in unrelated) & candidates)

    def test_scoped_personal_and_collection_payload_matches_full_load(self):
        own = self.fixture.make_task("我的", origin_scope="person", origin_user_id="member-1", personal_work_owner_id="member-1")
        TaskTreeNode.objects.create(task=own, tree_scope="person", tree_user_id="member-1")
        assigned = self.fixture.make_task("交给我的", assignee_user_id="member-1")
        parent = self.fixture.make_task("交办路径")
        parent_node = TaskTreeNode.objects.create(task=parent, tree_scope="company")
        TaskTreeNode.objects.create(task=assigned, tree_scope="company", parent_node=parent_node)
        for index in range(15):
            self.fixture.make_task(f"无关 {index}", recipient_id="other-1")
        for loader in (lambda request: api._workspace_payload(request, view="all"), api._personal_work_workspace_payload):
            scoped = loader(self.request())
            with patch("task_management_api.task_workspace_candidates.workspace_candidate_ids", return_value=None):
                full = loader(self.request())
            self.assertEqual(scoped, full)

    def test_deletion_positions_load_incrementally_and_count_each_daily_identity_once(self):
        one = self.fixture.make_task("一")
        two = self.fixture.make_task("二")
        for day in (date(2026, 10, 22), date(2026, 10, 23)):
            TaskTodoTimelineVersion.objects.create(owner_user_id="member-1", effective_date=day, is_archived=day.day == 22,
                categories=[{"id": 12, "contentTaskId": str(one.pk)}],
                task_placements={str(two.pk): {"sortOrder": 0}})
        TaskTodoTimelineVersion.objects.create(owner_user_id="other-1", effective_date=date(2026, 10, 23),
            categories=[{"id": 13, "contentTaskId": one.pk}], task_placements={str(two.pk): {"hidden": True}})
        request = self.request()
        prime_deletion_positions(request, [one.pk])
        self.assertEqual(len(request._task_dated_position_ids[str(one.pk)]), 2)
        prime_deletion_positions(request, [two.pk])
        self.assertEqual(len(request._task_dated_position_ids[str(two.pk)]), 1)
        with self.assertNumQueries(0):
            prime_deletion_positions(request, [one.pk, two.pk])


class StableEndMigrationTests(IsolatedMigrationTestCase):
    def test_freezes_actual_transition_or_legacy_update_and_repairs_only_invalid_plans(self):
        before = ("task_management_api", "0063_task_process_read_state")
        after = ("task_management_api", "0064_stable_task_end_date")
        executor = MigrationExecutor(connection)
        executor.migrate([before])
        apps = executor.loader.project_state([before]).apps
        Task = apps.get_model("task_management_api", "TaskItem")
        Record = apps.get_model("task_management_api", "TaskProcessRecord")
        Workspace = apps.get_model("task_management_api", "TaskWorkspace")
        workspace = Workspace.objects.create(key="default", revision=10)
        ended = Task.objects.create(content="已结束", workflow_stage="completed", start_date=None)
        legacy = Task.objects.create(content="无流程的旧终止", workflow_stage="terminated", start_date=None)
        invalid = Task.objects.create(content="反向日期", start_date=date(2026, 10, 25), estimated_completion_date=date(2026, 10, 24))
        valid = Task.objects.create(content="正确日期", start_date=date(2026, 10, 24), estimated_completion_date=date(2026, 10, 25))
        completed_at = datetime(2026, 10, 22, 4, tzinfo=utc.utc)
        finished = Record.objects.create(task=ended, action="completed", from_stage="processing", to_stage="completed", task_version=1)
        Record.objects.filter(pk=finished.pk).update(created_at=completed_at)
        Record.objects.create(task=ended, action="note", from_stage="completed", to_stage="completed", task_version=1)
        legacy_updated = legacy.updated_at
        executor = MigrationExecutor(connection)
        executor.migrate([after])
        Task = executor.loader.project_state([after]).apps.get_model("task_management_api", "TaskItem")
        self.assertEqual(Task.objects.get(pk=ended.pk).ended_at, completed_at)
        self.assertEqual(Task.objects.get(pk=legacy.pk).ended_at, legacy_updated)
        self.assertIsNone(Task.objects.get(pk=invalid.pk).estimated_completion_date)
        self.assertEqual(Task.objects.get(pk=invalid.pk).version, invalid.version + 1)
        self.assertEqual(Task.objects.get(pk=valid.pk).estimated_completion_date, date(2026, 10, 25))
        workspace.refresh_from_db()
        self.assertEqual(workspace.revision, 11)
