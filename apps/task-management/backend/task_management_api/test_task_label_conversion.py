from datetime import date, datetime, timezone as dt_timezone
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from . import task_views as api, todo_timeline, todo_daily
from .models import TaskItem, TaskTreeNode, TaskTodoCategory, TaskTodoTimelineVersion, TaskHistoryLog, TaskProcessRecord
from . import tests as helpers
from .todo_node_actions import todo_node_actions


class TaskLabelConversionTests(TestCase):
    yesterday = date(2026, 10, 15)
    today = date(2026, 10, 16)

    def setUp(self):
        clock = patch("django.utils.timezone.localdate", return_value=self.today)
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.owner = "member-1"
        self.task = self.make_task("A")
        self.original = TaskTreeNode.objects.create(task=self.task, tree_scope="person", tree_user_id=self.owner)
        self.task.original_node = self.original
        self.task.save(update_fields=["original_node"])
        self.reference = TaskTreeNode.objects.create(task=self.task, tree_scope="company", sort_order=7)
        self.child = TaskTreeNode.objects.create(task=self.make_task("普通树下级"), parent_node=self.reference,
                                                tree_scope="company", sort_order=4)
        for owner in [self.owner, "viewer-1"]:
            todo_timeline.ensure_baseline(owner)
            todo_daily.ensure_current(owner)

    def make_task(self, title, *, completed=False):
        task = TaskItem.objects.create(content=title, personal_work_owner_id=self.owner,
            origin_scope="person", origin_user_id=self.owner, source_scope="person", source_user_id=self.owner,
            assignee_user_id=self.owner, created_by_user_id=self.owner, start_date=self.yesterday,
            estimated_completion_date=self.yesterday, completion_confirmation_required=False,
            workflow_stage="completed" if completed else "processing")
        if completed:
            record = TaskProcessRecord.objects.create(task=task, action="completed", from_stage="processing", to_stage="completed", task_version=1)
            TaskProcessRecord.objects.filter(pk=record.pk).update(created_at=datetime(2026, 10, 15, 8, tzinfo=dt_timezone.utc))
        return task

    def row(self, title, task=None, parent=None, *, original=False, order=0, owner=None):
        identity = TaskTodoCategory.objects.create(owner_user_id=owner or self.owner, name=title)
        return SimpleNamespace(pk=identity.pk, name=title, parent_id=parent.pk if parent else None,
            parent_task_id=None, parent_other=False, sort_order=order, content_task_id=task.pk if task else None,
            display_type="task" if task else "label", is_original=original if task else None)

    def save(self, day, rows, *, owner=None, placements=None):
        user = owner or self.owner
        state = todo_timeline.TimelineAssignments(placements=placements or {
            row.content_task_id: {"hidden": True, "sortOrder": 0} for row in rows if row.content_task_id})
        todo_timeline.save_state(user, day, rows, state, user)

    def convert(self, ref, display="label", **extra):
        _, state = todo_timeline.state_for_date(self.owner, self.today)
        return todo_node_actions(self.fixture.request("post", "/todo-timeline/nodes/actions", {
            "action": "convert", "effectiveDate": self.today.isoformat(), "sources": [ref],
            "displayType": display, "fullTree": True, **state.revision, **extra}, user_id=self.owner))

    def read(self, day, owner=None):
        return todo_timeline.state_for_date(owner or self.owner, day)

    def test_original_demotes_all_dates_and_foreign_references_without_losing_completed_children(self):
        b, c, d = self.make_task("B", completed=True), self.make_task("C", completed=True), self.make_task("D")
        rows_by_day = {}
        for day in (self.yesterday, self.today):
            parent = self.row("昨天父级" if day == self.yesterday else "今天父级")
            root = self.row("A", self.task, parent, original=True, order=8)
            children = [self.row(task.content, task, root, original=True, order=i) for i, task in enumerate([b, c, d])]
            rows_by_day[day] = [parent, root, *children]
            self.save(day, rows_by_day[day])
        foreign = self.row("A", self.task, owner="viewer-1")
        self.save(self.today, [foreign], owner="viewer-1")
        before_nodes = list(TaskTreeNode.objects.values_list("pk", "parent_node_id", "sort_order"))
        root = rows_by_day[self.today][1]
        response = self.convert({"kind": "category", "id": str(root.pk)})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(self.fixture.payload(response)["reloadWorkspace"])
        self.assertEqual(list(TaskTreeNode.objects.values_list("pk", "parent_node_id", "sort_order")), before_nodes)
        self.task.refresh_from_db()
        self.assertTrue(self.task.is_deleted)
        self.original.refresh_from_db(); self.reference.refresh_from_db()
        self.assertEqual((self.original.display_type, self.reference.display_type), ("label", "label"))
        self.assertNotEqual(self.original.task_id, self.reference.task_id)
        contents = {row.pk: row for row in [b, c, d]}
        for day, before in rows_by_day.items():
            before = rows_by_day[self.today]
            categories, state = self.read(day)
            self.assertEqual([(row.pk, row.parent_id, row.sort_order) for row in categories],
                             [(row.pk, row.parent_id, row.sort_order) for row in sorted(before, key=lambda row: (row.sort_order, row.pk))])
            converted = next(row for row in categories if row.pk == before[1].pk)
            self.assertIsNone(converted.content_task_id)
            self.assertEqual(converted.display_type, "label")
            selected, _ = todo_daily.branch_refs(categories, state, contents, set(contents),
                lambda task: False, keep_labels=True, day=day)
            self.assertTrue({("category", row.pk) for row in before}.issubset(selected))
        self.assertIsNone(self.read(self.today, "viewer-1")[0][0].content_task_id)
        # Midnight leaves the shared structure intact; dates only select rows.
        tomorrow = date(2026, 10, 17)
        todo_daily.ensure_current(self.owner, today=tomorrow)
        future, _ = self.read(tomorrow)
        self.assertEqual({row.content_task_id for row in future if row.content_task_id}, {b.pk, c.pk, d.pk})
        self.assertEqual(future, self.read(self.today)[0])

    def test_reference_only_conversion_does_not_convert_original_or_other_reference(self):
        first = self.row("引用A", self.task)
        second = self.row("另一个引用", self.task)
        self.save(self.today, [first, second])
        response = self.convert({"kind": "category", "id": str(first.pk)})
        self.assertEqual(response.status_code, 200, response.content)
        self.task.refresh_from_db(); self.original.refresh_from_db()
        self.assertFalse(self.task.is_deleted)
        self.assertEqual(self.original.display_type, "task")
        rows, _ = self.read(self.today)
        self.assertIsNone(next(row for row in rows if row.pk == first.pk).content_task_id)
        self.assertEqual(next(row for row in rows if row.pk == second.pk).content_task_id, self.task.pk)

    def test_promoting_converted_label_creates_new_original_and_never_restores_other_dates(self):
        rows = {}
        for day in [self.yesterday, self.today]:
            rows[day] = self.row("A", self.task, original=True)
            self.save(day, [rows[day]])
        ref = {"kind": "category", "id": str(rows[self.today].pk)}
        self.assertEqual(self.convert(ref).status_code, 200)
        self.assertEqual(self.convert(ref, "task").status_code, 200)
        fresh = next(row for row in self.read(self.today)[0] if row.pk == rows[self.today].pk)
        self.assertNotEqual(fresh.content_task_id, self.task.pk)
        self.assertTrue(fresh.is_original)
        self.assertIsNone(fresh.keep_visible)
        self.assertFalse(fresh.keep_subtree)
        new = TaskItem.objects.get(pk=fresh.content_task_id)
        self.assertEqual(new.start_date, self.today)
        self.assertEqual(new.workflow_stage, "processing")
        self.assertIsNone(new.estimated_completion_date)
        self.assertEqual(self.read(self.yesterday)[0][0].content_task_id, new.pk)
        self.reference.refresh_from_db()
        self.assertFalse(self.reference.task.is_task)
        self.assertTrue(TaskItem.objects.get(pk=self.task.pk).is_deleted)

    def test_permission_and_shared_revision_conflicts_are_atomic(self):
        row = self.row("A", self.task, original=True)
        self.save(self.today, [row])
        ref = {"kind": "category", "id": str(row.pk)}
        before = list(TaskTodoTimelineVersion.objects.values())
        tasks_before = TaskItem.objects.count()
        with patch.object(api, "can_delete_task", return_value=False):
            response = self.convert(ref)
        self.assertEqual(response.status_code, 403, response.content)
        for extra in [{"revision": "999"}, {"orgRevision": "999"}, {"baseVersion": 999}]:
            response = self.convert(ref, **extra)
            self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        self.assertEqual(TaskItem.objects.count(), tasks_before)
        self.assertFalse(TaskHistoryLog.objects.filter(action="task_converted_to_labels").exists())

    def test_dated_original_and_reference_batch_detaches_each_occurrence_once(self):
        original = self.row("A", self.task, original=True)
        reference = self.row("A", self.task)
        self.save(self.today, [original, reference])
        _, state = self.read(self.today)
        response = todo_node_actions(self.fixture.request("post", "/todo-timeline/nodes/actions", {
            "action": "convert", "effectiveDate": self.today.isoformat(), "displayType": "label",
            "sources": [{"kind": "category", "id": str(row.pk)} for row in [reference, original]],
            **state.revision}, user_id=self.owner))
        self.assertEqual(response.status_code, 200, response.content)
        rows, _ = self.read(self.today)
        self.assertEqual({row.pk for row in rows}, {original.pk, reference.pk})
        self.assertTrue(all(row.content_task_id is None and row.display_type == "label" for row in rows))
        self.assertEqual(TaskHistoryLog.objects.filter(target_id=str(self.task.pk), action="task_converted_to_labels").count(), 1)

    def test_hidden_dated_occurrence_does_not_reappear_as_label(self):
        tomorrow = date(2026, 10, 17)
        row = self.row("未来无计划位置", self.task, original=True)
        self.save(tomorrow, [row])
        response = api.task_node_presentation(self.fixture.request("patch", "/presentation", {
            "nodeVersion": self.original.version, "displayType": "label"}, user_id=self.owner), self.original.pk)
        self.assertEqual(response.status_code, 200, response.content)
        categories, state = self.read(tomorrow)
        self.assertFalse(categories[0].keep_visible)
        visible, _ = todo_daily.branch_refs(categories, state, {}, set(), lambda task: False,
                                            keep_labels=False, day=tomorrow)
        self.assertEqual(visible, set())

    def test_implicit_plan_dates_become_independent_labels(self):
        self.task.estimated_completion_date = date(2026, 10, 18)
        self.task.save(update_fields=["estimated_completion_date"])
        response = api.task_node_presentation(self.fixture.request("patch", "/presentation", {
            "nodeVersion": self.original.version, "displayType": "label"}, user_id=self.owner), self.original.pk)
        self.assertEqual(response.status_code, 200, response.content)
        for day in [self.yesterday, self.today, date(2026, 10, 17), date(2026, 10, 18)]:
            labels = [row for row in self.read(day)[0] if row.name == "A"]
            self.assertEqual(len(labels), 1, day)
            self.assertIsNone(labels[0].content_task_id)
            self.assertEqual(labels[0].pk, self.read(self.today)[0][0].pk)

    def test_legacy_assignments_are_reparented_with_placements(self):
        child = self.make_task("日期下级")
        parent = self.row("原父标签")
        self.save(self.today, [parent], placements={self.task.pk: {"categoryId": parent.pk, "sortOrder": 3},
            child.pk: {"parentTaskId": self.task.pk, "sortOrder": 4}})
        response = self.convert({"kind": "task", "id": str(self.task.pk)})
        self.assertEqual(response.status_code, 200, response.content)
        categories, state = self.read(self.today)
        label = next(row for row in categories if row.name == "A")
        self.assertEqual(state[child.pk], label.pk)
        self.assertEqual(state.placements[child.pk]["categoryId"], label.pk)
        self.assertFalse(state.placements[child.pk]["parentTaskId"])
        self.assertEqual(label.parent_id, parent.pk)
