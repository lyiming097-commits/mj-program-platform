from datetime import date, datetime, timezone
from unittest.mock import patch

from django.test import TestCase

from . import task_views, todo_timeline, todo_daily, tests as helpers
from .models import TaskItem, TaskTodoCategory, TaskTreeNode, TaskTodoTimelineVersion, TaskProcessRecord, TaskHistoryLog
from .todo_node_actions import todo_node_actions


class TodoNodeActionsTests(TestCase):
    day = date(2026, 10, 12)

    def setUp(self):
        clock = patch('django.utils.timezone.localdate', return_value=self.day)
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        # Local work keeps its immutable personal source after being placed elsewhere.
        self.task = self.fixture.make_task("共享任务", origin_user_id="member-1", personal_work_owner_id="member-1")
        self.task.start_date = self.day
        self.task.save(update_fields=["start_date"])
        self.node = TaskTreeNode.objects.create(task=self.task, tree_scope="company")
        self.label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="安排")
        todo_timeline.ensure_baseline("member-1")
        todo_daily.ensure_current("member-1")

    def act(self, action, sources, **extra):
        user = extra.pop("user_id", "member-1")
        todo_daily.ensure_current(user)
        _, state = todo_timeline.state_for_date(user, self.day)
        payload = {"action": action, "effectiveDate": self.day.isoformat(), "sources": sources,
                   "fullTree": True, **state.revision, **extra}
        return todo_node_actions(self.fixture.request("post", "/api/task-management/todo-timeline/nodes/actions",
            payload, user_id=user, include_write_context=action in {"delete-selection", "convert"}))

    def task_ref(self):
        return {"kind": "task", "id": str(self.task.pk)}

    def test_batch_convert_legacy_parent_child_chain_preserves_unselected_and_other_dates(self):
        from types import SimpleNamespace
        child = self.fixture.make_task("子任务", origin_user_id="member-1", personal_work_owner_id="member-1")
        child.start_date = self.day
        child.save()
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 2}
        state.placements[child.pk] = {"parentTaskId": self.task.pk, "sortOrder": 3}
        leaf = TaskTodoCategory.objects.create(owner_user_id="member-1", name="未选中下级")
        categories.append(SimpleNamespace(pk=leaf.pk, name=leaf.name, parent_id=None,
            parent_task_id=child.pk, parent_other=False, sort_order=0))
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        future_day = date(2026, 10, 13)
        todo_timeline.save_state("member-1", future_day, categories, state, "member-1")
        future = todo_timeline.active_versions("member-1").get()
        future_before = (future.categories, future.task_placements, future.version)
        response = self.data(self.act("convert", [self.task_ref(), {"kind": "task", "id": str(child.pk)}, self.category_ref()], displayType="label"))
        self.assertEqual(TaskItem.objects.filter(pk__in=[self.task.pk, child.pk], is_deleted=True).count(), 2)
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        by_title = {row.name: row for row in categories}
        parent_label, child_label = by_title[self.task.content], by_title[child.content]
        self.assertEqual(parent_label.parent_id, self.label.pk)
        self.assertEqual(child_label.parent_id, parent_label.pk)
        self.assertEqual(next(row for row in categories if row.pk == leaf.pk).parent_id, child_label.pk)
        self.assertEqual((parent_label.sort_order, child_label.sort_order), (2, 3))
        self.assertNotIn(self.task.pk, state.placements)
        self.assertNotIn(child.pk, state.placements)
        future.refresh_from_db()
        self.assertGreater(future.version, future_before[2])
        self.assertFalse(any(row.get("contentTaskId") for row in future.categories))
        future_titles = {row["name"]: row for row in future.categories}
        self.assertEqual(future_titles[child.content]["parentId"], future_titles[self.task.content]["id"])
        self.assertEqual(len(response["roots"]), 3)

    def test_batch_convert_labels_and_task_skips_existing_task_and_rolls_back_on_failure(self):
        reference = self.data(self.act("reference", [self.task_ref()], target={"kind": "day"}))["roots"][0]
        before_count = TaskItem.objects.count()
        before = list(TaskTodoTimelineVersion.objects.values())
        with patch.object(task_views, "can_edit_task", return_value=False):
            response = self.act("convert", [self.category_ref(), reference], displayType="label")
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        with patch("django.utils.timezone.localdate", return_value=date(2026, 10, 13)):
            response = self.act("convert", [self.category_ref(), reference], displayType="task")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.fixture.payload(response)["code"], "TODO_PAST_TASK_CREATION_FORBIDDEN")
        self.assertEqual(TaskItem.objects.count(), before_count)
        self.data(self.act("convert", [self.category_ref(), reference], displayType="task"))
        self.assertEqual(TaskItem.objects.count(), before_count + 1)
        self.task.refresh_from_db()
        self.assertEqual(self.task.version, 1)
        categories, _ = todo_timeline.state_for_date("member-1", self.day)
        rows = {str(row.pk): row for row in categories}
        self.assertEqual(rows[reference["id"]].content_task_id, self.task.pk)
        self.assertEqual(rows[str(self.label.pk)].display_type, "task")
        new_task = TaskItem.objects.get(pk=rows[str(self.label.pk)].content_task_id)
        self.assertEqual(new_task.start_date, self.day)
        self.assertIsNone(new_task.estimated_completion_date)

    def test_group_dated_siblings_preserves_subtrees_and_other_dates(self):
        first = self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))["roots"][0]
        second = self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))["roots"][0]
        child = self.data(self.act("copy", [self.category_ref()], target=first))["roots"][0]
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        tomorrow = date(2026, 10, 13)
        todo_timeline.save_state("member-1", tomorrow, categories, state, "member-1")
        future = todo_timeline.active_versions("member-1").get()
        future_before = (future.categories, future.task_placements, future.version)
        ordinary_before = list(TaskTreeNode.objects.values())
        result = self.data(self.act("group", [second, first], name="新父标签"))
        group_id = int(result["roots"][0]["id"])
        categories, _ = todo_timeline.state_for_date("member-1", self.day)
        by_id = {str(row.pk): row for row in categories}
        self.assertEqual(by_id[str(group_id)].parent_id, self.label.pk)
        self.assertEqual(by_id[first["id"]].parent_id, group_id)
        self.assertEqual(by_id[second["id"]].parent_id, group_id)
        self.assertLess(by_id[first["id"]].sort_order, by_id[second["id"]].sort_order)
        self.assertEqual(by_id[child["id"]].parent_id, int(first["id"]))
        future.refresh_from_db()
        self.assertGreater(future.version, future_before[2])
        self.assertEqual(todo_timeline.state_for_date("member-1", tomorrow)[0], categories)
        self.assertEqual(list(TaskTreeNode.objects.values()), ordinary_before)
        self.assertEqual(TaskItem.objects.count(), 1)

    def test_group_rejects_non_siblings_incoming_and_stale_dates(self):
        nested = self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))["roots"][0]
        before = TaskTodoCategory.objects.count()
        for sources, extra in [([nested, self.category_ref()], {}),
                ([{**self.task_ref(), "incomingEntry": True}], {}),
                ([self.category_ref()], {"baseVersion": 999})]:
            response = self.act("group", sources, name="不能新建", **extra)
            self.assertIn(response.status_code, [400, 409], response.content)
            self.assertEqual(TaskTodoCategory.objects.count(), before)

    def test_delete_selection_combines_original_reference_and_label_and_preserves_children(self):
        from types import SimpleNamespace
        copied = self.data(self.act("copy", [self.task_ref()], target={"kind": "day"}))
        copied_ref = copied["roots"][0]
        copied_task = TaskItem.objects.get(pk=copied["tasks"][0]["id"])
        reference = self.data(self.act("reference", [self.task_ref()], target={"kind": "day"}))["roots"][0]
        child = TaskTodoCategory.objects.create(owner_user_id="member-1", name="保留的下级")
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        categories.append(SimpleNamespace(pk=child.pk, name=child.name, sort_order=0,
            parent_id=int(copied_ref["id"]), parent_task_id=None, parent_other=False))
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        result = self.data(self.act("delete-selection", [self.category_ref(), reference,
            {**copied_ref, "taskVersion": copied_task.version}]))
        self.assertEqual(result["deletedTaskIds"], [str(copied_task.pk)])
        self.task.refresh_from_db()
        self.assertFalse(self.task.is_deleted)
        copied_task.refresh_from_db()
        self.assertTrue(copied_task.is_deleted)
        categories, _ = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual([row.pk for row in categories], [child.pk])
        self.assertIsNone(categories[0].parent_id)
        self.assertIsNone(categories[0].parent_task_id)

    def test_delete_selection_stale_original_rolls_back_labels(self):
        copied = self.data(self.act("copy", [self.task_ref()], target={"kind": "day"}))
        before = todo_timeline.workspace_versions("member-1", {self.task.pk, int(copied["tasks"][0]["id"])})
        response = self.act("delete-selection", [self.category_ref(), {**copied["roots"][0], "taskVersion": 999}])
        self.assertEqual(response.status_code, 409, response.content)
        self.assertFalse(TaskItem.objects.filter(is_deleted=True).exists())
        self.assertEqual(todo_timeline.workspace_versions("member-1", {self.task.pk, int(copied["tasks"][0]["id"])}), before)

    def test_delete_selection_legacy_parent_and_task_preserves_unselected_children(self):
        # This is self-assigned personal work, not creator-only unassigned work.
        self.task.assignee_user_id = "member-1"
        self.task.save(update_fields=["assignee_user_id"])
        child = self.fixture.make_task("保留的子任务", origin_user_id="member-1", personal_work_owner_id="member-1")
        leaf = TaskTodoCategory.objects.create(owner_user_id="member-1", name="保留的下级标签",
            parent_task=self.task)
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        categories.append(leaf)
        state[self.task.pk] = self.label.pk
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 2}
        state.placements[child.pk] = {"parentTaskId": self.task.pk, "sortOrder": 3}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")

        result = self.data(self.act("delete-selection", [self.category_ref(),
            {**self.task_ref(), "taskVersion": self.task.version}], fullTree=False))

        self.assertEqual(result["deletedTaskIds"], [str(self.task.pk)])
        self.task.refresh_from_db()
        self.node.refresh_from_db()
        child.refresh_from_db()
        self.assertTrue(self.task.is_deleted)
        self.assertTrue(self.node.is_deleted)
        self.assertFalse(child.is_deleted)
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual([row.pk for row in categories], [leaf.pk])
        self.assertIsNone(categories[0].parent_id)
        self.assertIsNone(categories[0].parent_task_id)
        self.assertNotIn(self.task.pk, state.placements)
        self.assertEqual(todo_timeline.parents(categories, state)[("task", child.pk)], ("day", None))
        todo_timeline.validate_structure(categories, state)
        self.assertEqual(todo_timeline.state_for_date("member-1", date(2026, 10, 13)), (categories, state))

    def test_delete_selection_multiple_legacy_branches_accepts_child_first_order(self):
        self.task.assignee_user_id = "member-1"
        self.task.save(update_fields=["assignee_user_id"])
        second_task = self.fixture.make_task("另一条任务", origin_user_id="member-1", personal_work_owner_id="member-1",
                                             assignee_user_id="member-1")
        second_task.start_date = self.day
        second_task.save(update_fields=["start_date"])
        second_label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="另一条标签")
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        categories.append(second_label)
        for task, label in [(self.task, self.label), (second_task, second_label)]:
            state[task.pk] = label.pk
            state.placements[task.pk] = {"categoryId": label.pk, "sortOrder": 0}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")

        result = self.data(self.act("delete-selection", [
            {**self.task_ref(), "taskVersion": self.task.version},
            self.category_ref(second_label.pk), self.category_ref(),
            {"kind": "task", "id": str(second_task.pk), "taskVersion": second_task.version}], fullTree=False))

        self.assertCountEqual(result["deletedTaskIds"], [str(self.task.pk), str(second_task.pk)])
        self.assertEqual(TaskItem.objects.filter(pk__in=[self.task.pk, second_task.pk], is_deleted=True).count(), 2)
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual(categories, [])
        self.assertEqual(state, {})
        self.assertEqual(state.placements, {})

    def test_delete_selection_external_task_and_parent_restores_last_reference_to_fallback(self):
        self.task.personal_work_owner_id = ""
        self.task.assignee_user_id = "member-1"
        self.task.save(update_fields=["personal_work_owner_id", "assignee_user_id"])
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state[self.task.pk] = self.label.pk
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 4,
            "retainInOther": True, "otherSortOrder": 5}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")

        result = self.data(self.act("delete-selection", [self.category_ref(), self.task_ref()], fullTree=False))

        self.assertEqual(result["deletedTaskIds"], [])
        self.task.refresh_from_db()
        self.node.refresh_from_db()
        self.assertFalse(self.task.is_deleted)
        self.assertFalse(self.node.is_deleted)
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual(len(categories), 1)
        self.assertEqual(categories[0].default_role, "external-created")
        self.assertNotEqual(categories[0].pk, self.label.pk)
        self.assertEqual(state[self.task.pk], categories[0].pk)
        self.assertFalse(state.placements[self.task.pk].get("hidden"))
        self.assertEqual(state.placements[self.task.pk]["categoryId"], categories[0].pk)
        self.assertFalse(state.placements[self.task.pk].get("parentTaskId"))
        self.assertFalse(state.placements[self.task.pk].get("retainInOther"))
        todo_timeline.validate_structure(categories, state)

    def test_delete_label_detaches_existing_hidden_marker_without_reactivating_task(self):
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "hidden": True, "sortOrder": 6}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")

        self.data(self.act("delete", [self.category_ref()], fullTree=False))

        self.task.refresh_from_db()
        self.assertFalse(self.task.is_deleted)
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual(categories, [])
        self.assertTrue(state.placements[self.task.pk]["hidden"])
        self.assertFalse(state.placements[self.task.pk].get("categoryId"))
        self.assertFalse(state.placements[self.task.pk].get("parentTaskId"))
        self.assertNotIn(self.task.pk, state)
        todo_timeline.validate_structure(categories, state)

    def test_delete_selection_legacy_parent_and_stale_task_rolls_back_all_changes(self):
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state[self.task.pk] = self.label.pk
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 2}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        before = list(TaskTodoTimelineVersion.objects.values())
        history_before = TaskHistoryLog.objects.count()

        response = self.act("delete-selection", [self.category_ref(),
            {**self.task_ref(), "taskVersion": 999}], fullTree=False)

        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        self.assertEqual(TaskHistoryLog.objects.count(), history_before)
        self.task.refresh_from_db()
        self.node.refresh_from_db()
        self.assertFalse(self.task.is_deleted)
        self.assertFalse(self.node.is_deleted)

    def test_delete_selection_cannot_change_automatic_incoming_entries(self):
        response = self.act("delete-selection", [self.category_ref(), {**self.task_ref(), "incomingEntry": True}])
        self.assertEqual(response.status_code, 409, response.content)
        categories, _ = todo_timeline.state_for_date("member-1", self.day)
        self.assertIn(self.label.pk, [row.pk for row in categories])

    def category_ref(self, pk=None):
        return {"kind": "category", "id": str(pk or self.label.pk)}

    def data(self, response):
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def test_repeated_references_have_independent_positions_and_content(self):
        before = list(TaskTreeNode.objects.values())
        first = self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))
        second = self.data(self.act("reference", [self.task_ref()], target={"kind": "day"}))
        a, b = first["roots"][0]["id"], second["roots"][0]["id"]
        self.assertNotEqual(a, b)
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        rows = {str(row.pk): row for row in categories}
        self.assertEqual(rows[a].content_task_id, self.task.pk)
        self.assertEqual(rows[b].content_task_id, self.task.pk)
        self.assertEqual(rows[a].parent_id, self.label.pk)
        self.assertIsNone(rows[b].parent_id)
        self.assertEqual(before, list(TaskTreeNode.objects.values()))
        self.assertEqual(TaskItem.objects.count(), 1)

    def test_copy_and_reference_reject_positions_before_the_current_start(self):
        self.task.start_date = date(2026, 10, 14)
        self.task.timeline_history = [{"startDate": "2026-10-12", "endDate": "2026-10-13", "workflowStage": "completed"}]
        self.task.save(update_fields=["start_date", "timeline_history"])
        for action in ["copy", "reference"]:
            response = self.act(action, [self.task_ref()], target={"kind": "day"}, fullTree=False)
            self.assertEqual(response.status_code, 409, response.content)
            self.assertIn("TODO_TIMELINE_CONFLICT", response.content.decode())
        self.assertEqual(TaskItem.objects.count(), 1)
        self.task.refresh_from_db()
        self.assertEqual(len(self.task.timeline_history), 1)

    def test_active_date_exceptions_support_copy_and_reference_at_the_displayed_position(self):
        for start, estimated, stage in [
            (None, None, "processing"),
            (None, date(2026, 10, 16), "processing"),
            (date(2026, 10, 16), None, "completed"),
            (date(2026, 10, 16), None, "terminated"),
        ]:
            with self.subTest(start=start, estimated=estimated, stage=stage):
                self.task.start_date = start
                self.task.estimated_completion_date = estimated
                self.task.workflow_stage = stage
                self.task.save(update_fields=["start_date", "estimated_completion_date", "workflow_stage"])
                TaskItem.objects.filter(pk=self.task.pk).update(updated_at=datetime(2026, 10, 12, 4, tzinfo=timezone.utc))
                for action in ["copy", "reference"]:
                    result = self.data(self.act(action, [self.task_ref()], target={"kind": "day"}))
                    self.assertEqual(len(result["roots"]), 1)

    def test_hard_copy_is_independent_and_hidden_auto_entry_survives_reload(self):
        response = self.data(self.act("copy", [self.task_ref()], target=self.category_ref()))
        copied = TaskItem.objects.get(pk=response["tasks"][0]["id"])
        self.assertNotEqual(copied.pk, self.task.pk)
        self.assertEqual(copied.content, self.task.content)
        self.assertEqual(copied.origin_user_id, "member-1")
        self.assertIsNone(copied.start_date)
        self.assertIsNone(copied.estimated_completion_date)
        self.assertEqual(copied.assignee_user_id, "")
        versions = todo_timeline.workspace_versions("member-1", {self.task.pk, copied.pk})
        self.assertTrue(next(row for row in versions[-1]["taskPlacements"] if row["taskId"] == str(copied.pk))["hidden"])
        self.assertEqual(versions[-1]["categories"][-1]["contentTaskId"], str(copied.pk))

    def test_personal_tree_copy_resets_execution_without_changing_completed_original(self):
        self.task.start_date = date(2026, 10, 8)
        self.task.estimated_completion_date = date(2026, 10, 10)
        self.task.workflow_stage = "completed"
        self.task.ended_at = datetime(2026, 10, 10, 8, tzinfo=timezone.utc)
        self.task.save()
        source_values = TaskItem.objects.filter(pk=self.task.pk).values().get()
        result = self.data(self.act("copy", [self.task_ref()], target=self.category_ref()))
        copied = TaskItem.objects.get(pk=result["tasks"][0]["id"])
        self.assertNotEqual(copied.pk, self.task.pk)
        self.assertEqual(copied.content, self.task.content)
        self.assertEqual(copied.workflow_stage, "processing")
        self.assertEqual(copied.assignee_user_id, "")
        self.assertIsNone(copied.assignee_department_id)
        for field in ("start_date", "estimated_completion_date", "ended_at"):
            self.assertIsNone(getattr(copied, field))
        self.assertEqual(source_values, TaskItem.objects.filter(pk=self.task.pk).values().get())

    def test_full_reference_preserves_mixed_hierarchy_and_multi_selection_prunes_descendants(self):
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 3}
        child = TaskTodoCategory.objects.create(owner_user_id="member-1", name="子标签")
        from types import SimpleNamespace
        categories.append(SimpleNamespace(pk=child.pk, name=child.name, sort_order=0,
            parent_id=None, parent_task_id=self.task.pk, parent_other=False))
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        result = self.data(self.act("reference", [self.category_ref(), self.task_ref()], target={"kind": "day"}))
        self.assertEqual(len(result["roots"]), 1)
        categories, _ = todo_timeline.state_for_date("member-1", self.day)
        copied_root = next(row for row in categories if str(row.pk) == result["roots"][0]["id"])
        copied_task = next(row for row in categories if row.parent_id == copied_root.pk)
        copied_child = next(row for row in categories if row.parent_id == copied_task.pk)
        self.assertEqual(copied_task.content_task_id, self.task.pk)
        self.assertEqual(copied_child.name, "子标签")

    def test_conversions_detach_canonical_position_and_preserve_children(self):
        task = self.task
        task.origin_scope, task.origin_user_id = "person", "member-1"
        task.save()
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        categories[0].parent_task_id = task.pk
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        first = self.data(self.act("convert", [self.task_ref()], displayType="label"))
        ref = first["roots"][0]
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual(next(row for row in categories if row.pk == self.label.pk).parent_id, int(ref["id"]))
        self.assertNotIn(task.pk, state.placements)
        self.data(self.act("convert", [ref], displayType="task"))
        self.assertTrue(TaskItem.objects.get(pk=task.pk).is_deleted)
        self.node.refresh_from_db()
        self.assertEqual(self.node.display_type, "label")
        self.assertFalse(self.node.task.is_task)
        self.assertIsNone(self.node.parent_node_id)

    def test_convert_plain_label_creates_task_once_and_remove_lifts_children(self):
        result = self.data(self.act("convert", [self.category_ref()], displayType="task"))
        new_task_id = int(result["tasks"][0]["id"])
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 0}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        linked = self.data(self.act("reference", [self.category_ref()], target={"kind": "day"}))
        self.assertEqual(self.act("remove", [self.category_ref()]).status_code, 409)
        self.data(self.act("remove", [linked["roots"][0]]))
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual([str(row.pk) for row in categories], [str(self.label.pk)])
        self.assertEqual(state.placements[self.task.pk]["categoryId"], self.label.pk)
        self.assertTrue(TaskItem.objects.filter(pk=new_task_id, is_deleted=False).exists())

    def test_remove_protects_original_instead_of_last_visible_occurrence(self):
        TaskTreeNode.objects.create(task=self.task, tree_scope="company")
        before = list(TaskTodoTimelineVersion.objects.values())
        response = self.act("remove", [self.task_ref()])
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(self.fixture.payload(response)["code"], "TASK_ORIGINAL_REMOVE_FORBIDDEN")
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)
        linked = self.data(self.act("reference", [self.task_ref()], target={"kind": "day"}))["roots"][0]
        response = self.act("remove", [self.task_ref(), linked])
        self.assertEqual(response.status_code, 409, response.content)
        self.data(self.act("remove", [linked]))
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        self.assertFalse(state.placements[self.task.pk].get("hidden"))
        self.assertFalse(any(str(row.pk) == linked["id"] for row in categories))
        response = self.act("remove", [self.task_ref()])
        self.assertEqual(response.status_code, 409, response.content)
        self.assertFalse(TaskItem.objects.filter(is_deleted=True).exists())
        self.assertEqual(TaskTreeNode.objects.filter(task=self.task, is_deleted=False).count(), 2)

    def test_external_last_reference_returns_to_fallback_without_duplicate_task_or_inbox(self):
        self.task.personal_work_owner_id = ""
        self.task.assignee_user_id = "member-1"
        self.task.save()
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 0}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        self.data(self.act("remove", [self.task_ref()]))
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        inbox = next(row for row in categories if row.default_role == "external-created")
        self.assertFalse(state.placements[self.task.pk].get("hidden"))
        self.assertEqual(state.placements[self.task.pk]["categoryId"], inbox.pk)
        self.task.refresh_from_db()
        self.assertFalse(self.task.is_deleted)
        task_count = TaskItem.objects.count()
        response = self.act("remove", [self.task_ref()])
        self.assertEqual(response.status_code, 200, response.content)
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual([row.pk for row in categories if row.default_role == "external-created"], [inbox.pk])
        self.assertEqual(state.placements[self.task.pk]["categoryId"], inbox.pk)
        self.assertFalse(state.placements[self.task.pk].get("hidden"))
        self.assertEqual(TaskItem.objects.count(), task_count)

    def test_removing_a_historical_reference_keeps_today_and_later_dates(self):
        linked = self.data(self.act("reference", [self.task_ref()], target={"kind": "day"}))["roots"][0]
        with patch("django.utils.timezone.localdate", return_value=date(2026, 10, 14)):
            self.data(self.act("remove", [linked]))
            past, _ = todo_timeline.state_for_date("member-1", self.day)
            current, _ = todo_timeline.state_for_date("member-1", date(2026, 10, 14))
            future, _ = todo_timeline.state_for_date("member-1", date(2026, 10, 20))
            self.assertNotIn(linked["id"], [str(row.pk) for row in past])
            self.assertNotIn(linked["id"], [str(row.pk) for row in current])
            self.assertEqual(len([row for row in current if row.content_task_id == self.task.pk]), 0)
            self.assertEqual(future, current)

    def test_global_delete_checks_permission_and_removes_shared_task_from_all_positions(self):
        linked = self.data(self.act("reference", [self.task_ref()], target={"kind": "day"}))["roots"][0]
        child = TaskTodoCategory.objects.create(owner_user_id="member-1", name="保留标签")
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        from types import SimpleNamespace
        categories.append(SimpleNamespace(pk=child.pk, name=child.name, sort_order=0,
            parent_id=int(linked["id"]), parent_task_id=None, parent_other=False))
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        TaskTreeNode.objects.create(task=self.task, tree_scope="person", tree_user_id="member-1")
        def delete(user):
            return task_views.task_item(self.fixture.request("delete",
                f"/api/task-management/tasks/{self.task.pk}", {}, user_id=user), self.task.pk)
        self.assertEqual(delete("other-1").status_code, 403)
        self.data(delete("member-1"))
        self.task.refresh_from_db()
        self.assertTrue(self.task.is_deleted)
        self.assertFalse(TaskTreeNode.objects.filter(task=self.task, is_deleted=False).exists())
        for version in todo_timeline.workspace_versions("member-1", set()):
            self.assertFalse(any(row.get("contentTaskId") == str(self.task.pk) for row in version["categories"]))
        latest = todo_timeline.workspace_versions("member-1", set())[-1]
        survivor = next(row for row in latest["categories"] if row["id"] == str(child.pk))
        self.assertEqual(survivor["parentId"], "")

    def test_revision_identity_visibility_and_cycle_rejections_are_atomic(self):
        todo_daily.ensure_current("outsider")
        before = list(TaskTodoTimelineVersion.objects.values())
        count = TaskItem.objects.count()
        for response in [
            self.act("copy", [self.task_ref()], target=self.category_ref(), baseVersion=99),
            self.act("copy", [self.category_ref()], target={"kind": "day"}, user_id="outsider"),
            self.act("move", [self.task_ref()], target=self.task_ref()),
            self.act("reference", [self.category_ref()], target={"kind": "day"}),
        ]:
            self.assertGreaterEqual(response.status_code, 400, response.content)
        self.assertEqual(TaskItem.objects.count(), count)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)

    def test_same_task_reference_uses_a_new_position_below_its_original(self):
        count = TaskItem.objects.count()
        result = self.data(self.act("reference", [self.task_ref()], target=self.task_ref()))
        categories, assignments = todo_timeline.state_for_date("member-1", self.day)
        row = next(row for row in categories if str(row.pk) == result["roots"][0]["id"])
        self.assertEqual(row.content_task_id, self.task.pk)
        self.assertEqual(row.parent_task_id, self.task.pk)
        self.assertFalse(row.is_original)
        self.assertEqual(TaskItem.objects.count(), count)
        todo_timeline.validate_structure(categories, assignments)

    def test_unreadable_content_occurrences_are_not_returned(self):
        result = self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))
        hidden_id = result["roots"][0]["id"]
        version = todo_timeline.workspace_versions("member-1", set())[-1]
        self.assertNotIn(hidden_id, {row["id"] for row in version["categories"]})
        self.assertFalse(version["taskPlacements"])

    def test_unknown_user_cannot_reference_and_source_owner_can_convert(self):
        response = self.act("reference", [self.task_ref()], target={"kind": "day"}, user_id="outsider")
        self.assertEqual(response.status_code, 404, response.content)
        response = self.act("convert", [self.task_ref()], displayType="label")
        self.assertEqual(response.status_code, 200, response.content)

    def test_converted_label_rename_is_independent_from_retired_task(self):
        self.task.origin_scope, self.task.origin_user_id = "person", "member-1"
        self.task.save()
        result = self.data(self.act("convert", [self.task_ref()], displayType="label"))
        node_id = int(result["roots"][0]["id"])
        _, state = todo_timeline.state_for_date("member-1", self.day)
        payload = {"name": "同步改名", "effectiveDate": self.day.isoformat(), **state.revision,
                   "taskVersion": self.task.version + 1}
        def rename():
            return task_views.todo_category_item(self.fixture.request("patch", "/todo-label", payload,
                user_id="member-1", include_write_context=False), node_id)
        result = self.data(rename())
        self.task.refresh_from_db()
        self.assertNotEqual(self.task.content, "同步改名")
        self.assertTrue(self.task.is_deleted)
        categories, _ = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual(next(row.name for row in categories if row.pk == node_id), "同步改名")

    def test_deleting_label_retains_materialized_task_children(self):
        result = self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))
        task_node_id = int(result["roots"][0]["id"])
        _, state = todo_timeline.state_for_date("member-1", self.day)
        response = task_views.todo_category_item(self.fixture.request("delete", "/todo-label", {
            "effectiveDate": self.day.isoformat(), **state.revision,
        }, user_id="member-1", include_write_context=False), self.label.pk)
        self.data(response)
        categories, _ = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual(len(categories), 1)
        self.assertEqual(categories[0].pk, task_node_id)
        self.assertIsNone(categories[0].parent_id)

    def test_actions_change_the_one_tree_seen_from_history_and_future(self):
        before = todo_timeline.active_versions("member-1").get().version
        self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))
        self.assertGreater(todo_timeline.active_versions("member-1").get().version, before)
        for day in [date(2026, 10, 1), self.day, date(2026, 10, 14)]:
            self.assertEqual(len(todo_timeline.state_for_date("member-1", day)[0]), 2)

    def test_stale_unrelated_day_ids_do_not_block_paste_but_sources_still_require_access(self):
        stale = self.fixture.make_task("已改派", assignee_user_id="other-1", recipient_id="other-1")
        result = self.data(self.act("reference", [self.task_ref()], target=self.category_ref(),
            dayTaskIds=[str(self.task.pk), str(stale.pk)]))
        self.assertEqual(result["staleDayTaskIds"], [str(stale.pk)])
        before = list(TaskTodoTimelineVersion.objects.values())
        response = self.act("copy", [{"kind": "task", "id": str(stale.pk)}], target=self.category_ref())
        self.assertEqual(response.status_code, 404)
        self.assertEqual(list(TaskTodoTimelineVersion.objects.values()), before)

    def test_full_copy_omits_tasks_outside_the_operation_day_even_when_folded(self):
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 0}
        for start, stage, title in [(date(2026, 10, 1), "completed", "昨日已完成"),
                                     (date(2026, 10, 20), "processing", "未来任务")]:
            task = self.fixture.make_task(title, origin_user_id="member-1", personal_work_owner_id="member-1")
            task.start_date, task.workflow_stage = start, stage
            task.save()
            if stage == "completed":
                record = TaskProcessRecord.objects.create(task=task, action="completed", to_stage=stage, task_version=task.version)
                TaskProcessRecord.objects.filter(pk=record.pk).update(created_at=datetime(2026, 10, 11, 4, tzinfo=timezone.utc))
            state.placements[task.pk] = {"categoryId": self.label.pk, "sortOrder": 1}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        result = self.data(self.act("copy", [self.category_ref()], target={"kind": "day"}, includeDescendants=True))
        self.assertEqual({task["content"] for task in result["tasks"]}, {self.task.content, "昨日已完成", "未来任务"})
        self.assertEqual(result["tasks"][0]["workflowStage"], "processing")

    def test_incoming_full_reference_is_flat_and_log_position_keeps_its_children(self):
        self.task.personal_work_owner_id, self.task.assignee_user_id = "", "member-1"
        self.task.save()
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state.placements[self.task.pk] = {"inDay": True, "sortOrder": 0}
        categories[0].parent_task_id = self.task.pk
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        result = self.data(self.act("reference", [{**self.task_ref(), "incomingEntry": True}],
            target={"kind": "day"}, includeDescendants=True))
        categories, _ = todo_timeline.state_for_date("member-1", self.day)
        copied = int(result["roots"][0]["id"])
        self.assertFalse(any(row.parent_id == copied for row in categories))
        self.assertEqual(next(row for row in categories if row.pk == self.label.pk).parent_task_id, self.task.pk)

    def test_full_tree_copy_with_tasks_respects_past_creation_guard_but_reference_is_allowed(self):
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 0}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        linked = self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))["roots"][0]
        with patch("django.utils.timezone.localdate", return_value=date(2026, 10, 13)):
            response = self.act("copy", [self.category_ref()], target={"kind": "day"}, includeDescendants=True)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(self.fixture.payload(response)["code"], "TODO_PAST_TASK_CREATION_FORBIDDEN")
            for source in [self.task_ref(), linked]:
                self.data(self.act("reference", [source], target={"kind": "day"}))

    def test_planned_history_allows_references_but_still_rejects_new_task_copies(self):
        categories, state = todo_timeline.state_for_date("member-1", self.day)
        state.placements[self.task.pk] = {"categoryId": self.label.pk, "sortOrder": 0}
        todo_timeline.save_state("member-1", self.day, categories, state, "member-1")
        with patch("django.utils.timezone.localdate", return_value=date(2026, 10, 13)):
            response = self.act("copy", [self.category_ref()], target={"kind": "day"}, includeDescendants=True)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(self.fixture.payload(response)["code"], "TODO_PAST_TASK_CREATION_FORBIDDEN")
            self.data(self.act("reference", [self.task_ref()], target={"kind": "day"}))
            self.assertEqual(TaskItem.objects.count(), 1)

    def test_label_delete_lifts_children_and_does_not_offer_task_removal(self):
        linked = self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))["roots"][0]
        self.assertEqual(self.act("remove", [self.category_ref()]).status_code, 400)
        self.data(self.act("delete", [self.category_ref()]))
        categories, _ = todo_timeline.state_for_date("member-1", self.day)
        self.assertIsNone(next(row for row in categories if str(row.pk) == linked["id"]).parent_id)
        self.task.refresh_from_db()
        self.assertFalse(self.task.is_deleted)

    def test_dated_structure_history_is_readable_and_private(self):
        self.data(self.act("reference", [self.task_ref()], target=self.category_ref()))
        history = TaskHistoryLog.objects.filter(action="timeline_reference", target_id=str(self.task.pk), target_type="task", node_id__startswith="timeline:category:").first()
        self.assertIsNotNone(history)
        self.assertIn("安排", history.summary)
        self.assertIn("共享任务", history.summary)
        TaskHistoryLog.objects.create(target_type="task", target_id=str(self.task.pk), node_id="timeline:task:foreign",
            action="timeline_move", details={"ownerUserId": "other-1"}, summary="不应出现")
        response = task_views.history(self.fixture.request("get", "/history?nodeId=timeline", user_id="member-1"), "task", str(self.task.pk))
        items = self.data(response)["items"]
        self.assertIn(str(history.pk), [item["id"] for item in items])
        self.assertFalse(any(item["summary"] == "不应出现" for item in items))
        response = task_views.history(self.fixture.request("get", "/history", user_id="member-1"), "task", str(self.task.pk))
        self.assertFalse(any(item["nodeId"].startswith("timeline:") for item in self.data(response)["items"]))
