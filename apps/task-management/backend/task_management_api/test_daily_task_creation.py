"""Task creation resolves parents in the requested daily or collection structure."""
from datetime import date, timedelta
from unittest.mock import patch

from django.test import TestCase

from . import daily_arrangements, task_views, tests as helpers, todo_daily, todo_timeline
from .models import TaskItem, TaskTodoCategory, TaskTodoTimelineVersion, TaskTreeNode


class DailyTaskCreationTests(TestCase):
    day = date(2026, 11, 9)
    owner = "member-1"

    def setUp(self):
        clock = patch("django.utils.timezone.localdate", return_value=self.day)
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        todo_daily.ensure_current(self.owner, today=self.day, enable_daily=True)

    def state(self, day=None, *, daily=True):
        return todo_timeline.state_for_date(self.owner, day or self.day, daily=daily)

    def label(self, day=None, *, daily=True):
        day = day or self.day
        _, state = self.state(day, daily=daily)
        response = task_views.todo_categories_collection(self.fixture.request(
            "post", "/api/task-management/todo-timeline/categories", {
                "name": "独立日期标签", "effectiveDate": day.isoformat(),
                "dailyArrangement": daily, **state.revision,
            }, user_id=self.owner, include_write_context=False))
        self.assertEqual(response.status_code, 201, response.content)
        return int(self.fixture.payload(response)["item"]["id"])

    def create(self, category_id=None, *, day=None, daily=True, extra=None):
        day = day or self.day
        _, state = self.state(day, daily=daily)
        return task_views.tasks_collection(self.fixture.request(
            "post", "/api/task-management/tasks", {
                "content": "日期内新增子任务", "originScope": "person", "treeScope": "person",
                "treeUserId": self.owner, "parentNodeId": None, "parentId": None, "categoryId": None,
                "assigneeUserId": self.owner, "assigneeUserIds": [self.owner],
                "recipients": [{"type": "employee", "id": self.owner}],
                "startDate": day.isoformat(), "estimatedCompletionDate": None,
                "todoTimelineDate": day.isoformat(), "todoTimelineCategoryId": category_id,
                "todoTimelineRevision": {**state.revision, "dailyArrangement": daily},
                **(extra or {}),
            }, user_id=self.owner))

    def created_id(self, response):
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(self.fixture.payload(response)["item"]["taskLabels"], [])
        self.assertEqual(self.fixture.payload(response)["item"]["planningHorizon"], "short")
        return int(self.fixture.payload(response)["item"]["id"])

    def assert_rejected_without_writes(self, category_id, *, status=404,
                                       code="TODO_CATEGORY_NOT_FOUND", **kwargs):
        before_versions = list(TaskTodoTimelineVersion.objects.values())
        before_tasks = TaskItem.objects.count()
        before_nodes = TaskTreeNode.objects.count()
        response = self.create(category_id, **kwargs)
        self.assertEqual(response.status_code, status, response.content)
        self.assertEqual(self.fixture.payload(response)["code"], code)
        self.assertEqual(TaskItem.objects.count(), before_tasks)
        self.assertEqual(TaskTreeNode.objects.count(), before_nodes)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before_versions)

    def test_task_and_sibling_under_daily_only_label_today_and_future(self):
        for day in [self.day, self.day + timedelta(days=1)]:
            with self.subTest(day=day):
                category_id = self.label(day)
                collection = TaskTodoTimelineVersion.objects.get(
                    owner_user_id=self.owner, effective_date=todo_timeline.BASELINE_DATE, is_archived=False)
                before = (collection.categories, collection.assignments, collection.task_placements, collection.version)
                self.assertNotIn(category_id, {row.pk for row in self.state(daily=False)[0]})
                first = self.created_id(self.create(category_id, day=day))
                second = self.created_id(self.create(category_id, day=day,
                    extra={"todoTimelineAfterNode": {"kind": "task", "id": str(first)}}))
                positions = self.state(day)[1].placements
                for pk in [first, second]:
                    self.assertEqual(positions[pk]["categoryId"], category_id)
                    self.assertTrue(positions[pk]["isOriginal"])
                    self.assertEqual(TaskItem.objects.get(pk=pk).start_date, day)
                self.assertLess(positions[first]["sortOrder"], positions[second]["sortOrder"])
                collection.refresh_from_db()
                self.assertEqual((collection.categories, collection.assignments,
                                  collection.task_placements, collection.version), before)
                other_day = self.day + timedelta(days=1) if day == self.day else self.day
                self.assertNotIn(first, self.state(other_day)[1].placements)

    def test_child_under_task_shaped_daily_category(self):
        parent = self.fixture.make_task("信息化", assignee_user_id=self.owner)
        category_id = self.label()
        rows, state = self.state()
        row = next(row for row in rows if row.pk == category_id)
        row.content_task_id, row.display_type, row.is_original = parent.pk, "task", False
        state.placements[parent.pk] = {"hidden": True}
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        before = TaskItem.objects.values().get(pk=parent.pk)
        child = self.created_id(self.create(category_id))
        self.assertEqual(self.state()[1].placements[child]["categoryId"], category_id)
        self.assertEqual(TaskItem.objects.values().get(pk=parent.pk), before)
        self.assertFalse(next(row for row in self.state()[0] if row.pk == category_id).is_original)

    def test_child_under_ordinary_task_position(self):
        parent = self.created_id(self.create(extra={"todoTimelineParentDay": True}))
        child = self.created_id(self.create(extra={"todoTimelineParentTaskId": str(parent)}))
        self.assertEqual(self.state()[1].placements[child]["parentTaskId"], parent)

    def test_child_under_label_copied_by_rollover(self):
        category_id = self.label()
        task = self.fixture.make_task("未完成任务", assignee_user_id=self.owner)
        rows, state = self.state()
        state.placements[task.pk] = {"categoryId": category_id, "sortOrder": 0, "isOriginal": False}
        todo_timeline.save_state(self.owner, self.day, rows, state, self.owner)
        tomorrow = self.day + timedelta(days=1)
        daily_arrangements.ensure_current(self.owner, today=tomorrow)
        rows, state = self.state(tomorrow)
        copied = state.placements[task.pk]["categoryId"]
        self.assertNotEqual(copied, category_id)
        old_day = TaskTodoTimelineVersion.objects.values().get(
            owner_user_id=self.owner, effective_date=self.day, is_archived=False)
        with patch("django.utils.timezone.localdate", return_value=tomorrow):
            child = self.created_id(self.create(copied, day=tomorrow))
        self.assertEqual(self.state(tomorrow)[1].placements[child]["categoryId"], copied)
        self.assertEqual(TaskTodoTimelineVersion.objects.values().get(pk=old_day["id"]), old_day)

    def test_collection_creation_still_uses_collection_structure(self):
        category_id = self.label(daily=False)
        child = self.created_id(self.create(category_id, daily=False))
        self.assertEqual(self.state(daily=False)[1].placements[child]["categoryId"], category_id)
        self.assertNotIn(child, self.state()[1].placements)

    def test_collection_or_other_date_parent_cannot_be_used_in_today(self):
        collection_id = self.label(daily=False)
        other_day_id = self.label(self.day + timedelta(days=1))
        for category_id in [collection_id, other_day_id, 999999]:
            with self.subTest(category_id=category_id):
                self.assert_rejected_without_writes(category_id)

    def test_daily_parent_cannot_be_used_in_collection_or_another_users_tree(self):
        category_id = self.label()
        self.assert_rejected_without_writes(category_id, daily=False)
        foreign = TaskTodoCategory.objects.create(owner_user_id="another-owner", name="私有标签")
        rows, state = todo_timeline.state_for_date("another-owner", self.day, daily=True)
        todo_timeline.save_state("another-owner", self.day, [foreign], state, "another-owner")
        self.assert_rejected_without_writes(foreign.pk)

    def test_stale_revision_rejected_then_retry_with_current_revision_succeeds(self):
        category_id = self.label()
        stale_revision = {**self.state()[1].revision, "dailyArrangement": True}
        self.label()
        self.assert_rejected_without_writes(category_id, status=409, code="TODO_TIMELINE_CONFLICT",
            extra={"todoTimelineRevision": stale_revision})
        child = self.created_id(self.create(category_id))
        self.assertEqual(self.state()[1].placements[child]["categoryId"], category_id)

    def test_removed_parent_is_rejected_even_if_identity_row_remains(self):
        category_id = self.label()
        rows, state = self.state()
        todo_timeline.save_state(self.owner, self.day, [], state, self.owner)
        self.assertTrue(TaskTodoCategory.objects.filter(pk=category_id).exists())
        self.assert_rejected_without_writes(category_id)
