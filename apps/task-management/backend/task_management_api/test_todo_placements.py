"""Dated personal organization never writes shared task-tree relationships."""

from datetime import date
from unittest.mock import patch
from django.test import TestCase

from . import task_views, todo_timeline, todo_daily, tests as helpers
from .models import TaskItem, TaskTreeNode, TaskTodoCategory, TaskTodoTimelineVersion
from .task_permissions import TaskDomainError


class IndependentTodoPlacementsTests(TestCase):
    day = date(2026, 10, 9)

    def setUp(self):
        clock = patch('django.utils.timezone.localdate', return_value=self.day)
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.a = self.fixture.make_task("A", assignee_user_id="member-1")
        self.b = self.fixture.make_task("B", assignee_user_id="member-1")
        TaskItem.objects.filter(pk__in=[self.a.pk, self.b.pk]).update(start_date=self.day)
        self.na = TaskTreeNode.objects.create(task=self.a, tree_scope="company")
        self.nb = TaskTreeNode.objects.create(task=self.b, parent_node=self.na, tree_scope="company")

    def move(self, sources, target, placement="inside", *, day=None, user_id="member-1", **overrides):
        day = day or self.day
        todo_daily.ensure_current(user_id)
        _, assignments = todo_timeline.state_for_date(user_id, day)
        payload = {"effectiveDate": day.isoformat(), "sourceDate": day.isoformat(), "targetDate": day.isoformat(),
                   "sources": sources, "target": target, "placement": placement, **assignments.revision, **overrides}
        return task_views.todo_timeline_nodes_move(self.fixture.request(
            "post", "/api/task-management/todo-timeline/nodes/move", payload,
            user_id=user_id, include_write_context=False,
        ))

    def ref(self, task):
        return {"kind": "task", "id": str(task.pk)}

    def test_reverse_canonical_parent_is_allowed_without_touching_task_or_nodes(self):
        before = list(TaskItem.objects.values())
        nodes_before = list(TaskTreeNode.objects.values())
        response = self.move([self.ref(self.a)], self.ref(self.b))
        self.assertEqual(response.status_code, 200, response.content)
        placement = todo_timeline.state_for_date("member-1", self.day)[1].placements[self.a.pk]
        self.assertEqual(placement["parentTaskId"], self.b.pk)
        self.assertEqual(before, list(TaskItem.objects.values()))
        self.assertEqual(nodes_before, list(TaskTreeNode.objects.values()))

    def test_stale_unrelated_day_id_is_ignored_for_a_valid_move(self):
        stale = self.fixture.make_task("已改派", assignee_user_id="other-1", recipient_id="other-1")
        response = self.move([self.ref(self.a)], self.ref(self.b), dayTaskIds=[str(self.a.pk), str(stale.pk)])
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.fixture.payload(response)["staleDayTaskIds"], [str(stale.pk)])

    def test_other_entry_survives_reorganization_reload_and_return(self):
        label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="整理")
        response = self.move([self.ref(self.a)], {"kind": "category", "id": label.pk})
        self.assertEqual(response.status_code, 200, response.content)
        change = next(row for row in self.fixture.payload(response)["placementChanges"] if row["taskId"] == str(self.a.pk))
        self.assertTrue(change["retainInOther"])
        original_order = change["otherSortOrder"]
        self.assertEqual(self.move([self.ref(self.a)], self.ref(self.b)).status_code, 200)
        placement = todo_timeline.state_for_date("member-1", self.day)[1].placements[self.a.pk]
        self.assertTrue(placement["retainInOther"])
        self.assertEqual(placement["otherSortOrder"], original_order)
        workspace = todo_timeline.workspace_versions("member-1", {self.a.pk, self.b.pk})[-1]
        self.assertTrue(next(row for row in workspace["taskPlacements"] if row["taskId"] == str(self.a.pk))["retainInOther"])
        self.assertEqual(self.move([self.ref(self.a)], {"kind": "other"}).status_code, 200)
        categories, assignments = todo_timeline.state_for_date("member-1", self.day)
        parent_map = todo_timeline.parents(categories, assignments, include_other_references=True)
        self.assertEqual(parent_map[("task", self.a.pk)], ("other", None))
        self.assertNotIn(("other-task", self.a.pk), parent_map)

    def test_move_into_day_persists_only_the_selected_date(self):
        response = self.move([self.ref(self.a)], {"kind": "day"})
        self.assertEqual(response.status_code, 200, response.content)
        change = next(row for row in self.fixture.payload(response)["placementChanges"] if row["taskId"] == str(self.a.pk))
        self.assertTrue(change["inDay"])
        categories, assignments = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual(todo_timeline.parents(categories, assignments)[("task", self.a.pk)], ("day", None))
        self.assertEqual(self.move([self.ref(self.b)], self.ref(self.a), "before").status_code, 200)
        assignments = todo_timeline.state_for_date("member-1", self.day)[1]
        self.assertTrue(assignments.placements[self.b.pk]["inDay"])
        self.assertLess(assignments.placements[self.b.pk]["sortOrder"], assignments.placements[self.a.pk]["sortOrder"])
        self.assertEqual(self.move([self.ref(self.a)], self.ref(self.b)).status_code, 200)
        self.assertNotIn("inDay", todo_timeline.state_for_date("member-1", self.day)[1].placements[self.a.pk])
        self.assertEqual(todo_timeline.state_for_date("member-1", date(2026, 10, 8))[1].placements[self.a.pk]["parentTaskId"], self.b.pk)

    def test_other_reference_is_a_sibling_anchor_and_cannot_bypass_cycles(self):
        label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="整理")
        self.assertEqual(self.move([self.ref(self.a)], {"kind": "category", "id": label.pk}).status_code, 200)
        reference = {**self.ref(self.a), "otherReference": True}
        response = self.move([self.ref(self.b)], reference, "before")
        self.assertEqual(response.status_code, 200, response.content)
        placements = todo_timeline.state_for_date("member-1", self.day)[1].placements
        self.assertIsNone(placements[self.b.pk]["parentTaskId"])
        self.assertIsNone(placements[self.b.pk]["categoryId"])
        self.assertLess(placements[self.b.pk]["sortOrder"], placements[self.a.pk]["otherSortOrder"])
        self.assertEqual(self.move([self.ref(self.b)], reference).status_code, 200)
        before = list(TaskTodoTimelineVersion.objects.values())
        for sources, target in [([self.ref(self.a)], reference),
                                ([self.ref(self.a)], {**self.ref(self.b), "otherReference": True})]:
            response = self.move(sources, target)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(self.fixture.payload(response)["code"], "TODO_CATEGORY_CYCLE")
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))

    def test_create_sibling_after_retained_entry_places_label_under_other(self):
        self.assertEqual(self.move([self.ref(self.a)], self.ref(self.b)).status_code, 200)
        response = task_views.todo_categories_collection(self.fixture.request("post", "/api/task-management/todo-timeline/categories", {
            "name": "其他里的新标签", "effectiveDate": self.day.isoformat(), "parentOther": True,
            "afterNode": {**self.ref(self.a), "otherReference": True},
        }, user_id="member-1", include_write_context=False))
        self.assertEqual(response.status_code, 201, response.content)
        created_id = int(self.fixture.payload(response)["item"]["id"])
        categories, assignments = todo_timeline.state_for_date("member-1", self.day)
        label = next(row for row in categories if row.pk == created_id)
        self.assertTrue(label.parent_other)
        self.assertGreater(label.sort_order, assignments.placements[self.a.pk]["otherSortOrder"])

    def test_category_assignment_also_keeps_other_entry(self):
        label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="整理")
        response = task_views.task_todo_category(self.fixture.request("patch",
            f"/api/task-management/tasks/{self.a.pk}/todo-category",
            {"categoryId": str(label.pk), "effectiveDate": self.day.isoformat()},
            user_id="member-1", include_write_context=False), self.a.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(self.fixture.payload(response)["placementChanges"][0]["retainInOther"])

    def test_local_cycle_rejected_atomically_and_revision_unchanged(self):
        self.assertEqual(self.move([self.ref(self.a)], self.ref(self.b)).status_code, 200)
        state_before = list(TaskTodoTimelineVersion.objects.values())
        response = self.move([self.ref(self.b)], self.ref(self.a))
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.fixture.payload(response)["code"], "TODO_CATEGORY_CYCLE")
        self.assertEqual(state_before, list(TaskTodoTimelineVersion.objects.values()))

    def test_moves_update_all_dates_but_other_users_stay_independent(self):
        self.assertEqual(self.move([self.ref(self.a)], {"kind": "other"}, day=date(2026, 10, 8)).status_code, 200)
        self.assertEqual(self.move([self.ref(self.b)], {"kind": "day"}, day=date(2026, 10, 12)).status_code, 200)
        self.assertEqual(self.move([self.ref(self.a)], self.ref(self.b)).status_code, 200)
        state = lambda day: todo_timeline.state_for_date("member-1", day)[1].placements
        for day in [date(2026, 10, 8), self.day, date(2026, 10, 12)]:
            self.assertEqual(state(day)[self.a.pk]["parentTaskId"], self.b.pk)
            self.assertTrue(state(day)[self.a.pk]["retainInOther"])
            self.assertTrue(state(day)[self.b.pk]["inDay"])
        self.assertEqual(todo_timeline.state_for_date("other-1", self.day)[1].placements, {})

    def test_multi_selection_moves_roots_and_keeps_task_descendants(self):
        label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="标签")
        target = TaskTodoCategory.objects.create(owner_user_id="member-1", name="目标")
        self.assertEqual(self.move([self.ref(self.b)], self.ref(self.a)).status_code, 200)
        response = self.move([self.ref(self.a), self.ref(self.b), {"kind": "category", "id": label.pk}],
                             {"kind": "category", "id": target.pk})
        self.assertEqual(response.status_code, 200, response.content)
        categories, assignments = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual(assignments.placements[self.a.pk]["categoryId"], target.pk)
        self.assertEqual(assignments.placements[self.b.pk]["parentTaskId"], self.a.pk)
        self.assertEqual(next(row for row in categories if row.pk == label.pk).parent_id, target.pk)

    def test_label_can_move_under_other_or_task_and_mixed_sort_is_saved(self):
        label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="标签")
        ref = {"kind": "category", "id": label.pk}
        self.assertEqual(self.move([ref], {"kind": "other"}).status_code, 200)
        self.assertTrue(todo_timeline.state_for_date("member-1", self.day)[0][0].parent_other)
        self.assertEqual(self.move([self.ref(self.b)], ref, "before").status_code, 200)
        categories, assignments = todo_timeline.state_for_date("member-1", self.day)
        self.assertLess(assignments.placements[self.b.pk]["sortOrder"], categories[0].sort_order)
        self.assertEqual(self.move([ref], self.ref(self.a)).status_code, 200)
        self.assertEqual(todo_timeline.state_for_date("member-1", self.day)[0][0].parent_task_id, self.a.pk)

    def test_cross_day_foreign_labels_and_unrelated_tasks_are_rejected(self):
        foreign = TaskTodoCategory.objects.create(owner_user_id="other-1", name="外部")
        response = self.move([self.ref(self.a)], {"kind": "category", "id": foreign.pk})
        self.assertEqual(response.status_code, 404)
        response = self.move([self.ref(self.a)], self.ref(self.b), targetDate="2026-10-10")
        self.assertEqual(response.status_code, 200)
        before = list(TaskTodoTimelineVersion.objects.values())
        task = self.fixture.make_task("别人任务", origin_user_id="other-1", recipient_id="other-1")
        TaskTreeNode.objects.create(task=task, tree_scope="company")
        response = self.move([self.ref(task)], self.ref(self.a))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(before, list(TaskTodoTimelineVersion.objects.values()))

    def test_stale_revision_and_missing_revision_cannot_overwrite(self):
        todo_daily.ensure_current("member-1")
        _, before = todo_timeline.state_for_date("member-1", self.day)
        self.assertEqual(self.move([self.ref(self.a)], self.ref(self.b)).status_code, 200)
        response = self.move([self.ref(self.a)], {"kind": "other"}, **before.revision)
        self.assertEqual(response.status_code, 409)
        response = self.move([self.ref(self.a)], {"kind": "other"}, baseVersion=None)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(todo_timeline.state_for_date("member-1", self.day)[1].placements[self.a.pk]["parentTaskId"], self.b.pk)

    def test_rename_and_delete_preserve_task_nesting_and_rehome_label_contents(self):
        label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="标签")
        self.move([self.ref(self.a)], {"kind": "category", "id": label.pk})
        self.move([self.ref(self.b)], self.ref(self.a))
        for method, payload in [("patch", {"name": "改名"}), ("delete", {})]:
            response = task_views.todo_category_item(self.fixture.request(
                method, f"/api/task-management/todo-timeline/categories/{label.pk}",
                {"effectiveDate": self.day.isoformat(), **payload}, user_id="member-1", include_write_context=False,
            ), label.pk)
            self.assertEqual(response.status_code, 200, response.content)
            assignments = todo_timeline.state_for_date("member-1", self.day)[1]
            self.assertEqual(assignments.placements[self.b.pk]["parentTaskId"], self.a.pk)
        self.assertIsNone(assignments.placements[self.a.pk]["categoryId"])
        self.assertEqual(TaskItem.objects.filter(is_deleted=False).count(), 2)

    def test_depth_check_includes_mixed_descendants(self):
        assignments = todo_timeline.TimelineAssignments(placements={
            self.a.pk: {"parentTaskId": self.b.pk, "categoryId": None},
            self.b.pk: {"parentTaskId": None, "categoryId": None},
        })
        label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="叶子", parent_task=self.a)
        with self.assertRaises(TaskDomainError) as raised:
            todo_timeline.validate_structure([label], assignments, max_depth=2)
        self.assertEqual(raised.exception.code, "TODO_CATEGORY_DEPTH_EXCEEDED")

    def test_new_timeline_child_task_has_independent_parent_and_canonical_root(self):
        response = task_views.tasks_collection(self.fixture.request("post", "/api/task-management/tasks", {
            "content": "时序子任务", "originScope": "person", "treeScope": "person", "treeUserId": "member-1",
            "parentNodeId": None, "categoryId": None, "todoTimelineCategoryId": None,
            "recipients": [{"type": "employee", "id": "member-1"}],
            "todoTimelineDate": self.day.isoformat(), "todoTimelineParentTaskId": str(self.a.pk),
            "startDate": self.day.isoformat(), "estimatedCompletionDate": None,
        }, user_id="member-1"))
        self.assertEqual(response.status_code, 201, response.content)
        created_id = int(self.fixture.payload(response)["item"]["id"])
        self.assertIsNone(TaskTreeNode.objects.get(task_id=created_id).parent_node_id)
        self.assertEqual(todo_timeline.state_for_date("member-1", self.day)[1].placements[created_id]["parentTaskId"], self.a.pk)
        self.assertNotIn("retainInOther", todo_timeline.state_for_date("member-1", self.day)[1].placements[created_id])

    def test_quick_create_sibling_of_day_task_keeps_day_order(self):
        self.assertEqual(self.move([self.ref(self.a)], {"kind": "day"}).status_code, 200)
        response = task_views.tasks_collection(self.fixture.request("post", "/api/task-management/tasks", {
            "content": "日志同级任务", "originScope": "person", "treeScope": "person", "treeUserId": "member-1",
            "parentNodeId": None, "categoryId": None, "todoTimelineCategoryId": None,
            "recipients": [{"type": "employee", "id": "member-1"}],
            "todoTimelineDate": self.day.isoformat(), "todoTimelineParentDay": True,
            "todoTimelineAfterNode": self.ref(self.a),
            "startDate": self.day.isoformat(), "estimatedCompletionDate": None,
        }, user_id="member-1"))
        self.assertEqual(response.status_code, 201, response.content)
        created_id = int(self.fixture.payload(response)["item"]["id"])
        placements = todo_timeline.state_for_date("member-1", self.day)[1].placements
        self.assertTrue(placements[created_id]["inDay"])
        self.assertGreater(placements[created_id]["sortOrder"], placements[self.a.pk]["sortOrder"])
        self.assertIsNone(TaskTreeNode.objects.get(task_id=created_id).parent_node_id)

    def test_new_timeline_task_directly_under_day_is_persisted_without_category_key(self):
        response = task_views.tasks_collection(self.fixture.request("post", "/api/task-management/tasks", {
            "content": "日志直属任务", "originScope": "person", "treeScope": "person", "treeUserId": "member-1",
            "parentNodeId": None, "categoryId": None,
            "recipients": [{"type": "employee", "id": "member-1"}],
            "todoTimelineDate": self.day.isoformat(), "todoTimelineParentDay": True,
            "startDate": self.day.isoformat(), "estimatedCompletionDate": None,
        }, user_id="member-1"))
        self.assertEqual(response.status_code, 201, response.content)
        created_id = int(self.fixture.payload(response)["item"]["id"])
        placements = todo_timeline.state_for_date("member-1", self.day)[1].placements
        self.assertTrue(placements[created_id]["inDay"])
        self.assertEqual(placements[created_id]["parentTaskId"], None)
        self.assertEqual(placements[created_id]["categoryId"], None)

    def test_workspace_does_not_expose_hidden_parent_ids(self):
        hidden = self.fixture.make_task("私密", origin_user_id="other-1", tree_scope="person", tree_user_id="other-1", recipient_id="other-1")
        TaskTodoTimelineVersion.objects.create(owner_user_id="member-1", effective_date=self.day,
            categories=[{"id": "900", "name": "我的标签", "parentTaskId": str(hidden.pk)}],
            task_placements={str(self.a.pk): {"parentTaskId": hidden.pk},
                             str(hidden.pk): {"parentTaskId": None, "retainInOther": True}})
        versions = todo_timeline.workspace_versions("member-1", {self.a.pk})
        self.assertEqual(versions[0]["categories"][0]["parentTaskId"], "")
        self.assertEqual(versions[0]["taskPlacements"], [{"taskId": str(self.a.pk), "parentTaskId": "", "categoryId": "", "sortOrder": 0}])

    def test_sibling_label_insert_keeps_existing_mixed_order(self):
        first = TaskTodoCategory.objects.create(owner_user_id="member-1", name="前", sort_order=0)
        last = TaskTodoCategory.objects.create(owner_user_id="member-1", name="后", sort_order=2)
        TaskTodoTimelineVersion.objects.create(owner_user_id="member-1", effective_date=self.day,
            categories=[{**todo_timeline.category_payload(item), "parentOther": True} for item in [first, last]],
            task_placements={str(self.a.pk): {"parentTaskId": None, "categoryId": None, "sortOrder": 1}})
        response = task_views.todo_categories_collection(self.fixture.request("post", "/api/task-management/todo-timeline/categories", {
            "name": "插入", "effectiveDate": self.day.isoformat(), "parentOther": True,
            "afterNode": self.ref(self.a),
        }, user_id="member-1", include_write_context=False))
        self.assertEqual(response.status_code, 201, response.content)
        created = int(self.fixture.payload(response)["item"]["id"])
        categories, assignments = todo_timeline.state_for_date("member-1", self.day)
        ordered = [(row.sort_order, ("category", row.pk)) for row in categories]
        ordered.append((assignments.placements[self.a.pk]["sortOrder"], ("task", self.a.pk)))
        self.assertEqual([node for _, node in sorted(ordered)], [
            ("category", first.pk), ("task", self.a.pk), ("category", created), ("category", last.pk),
        ])

    def test_rename_response_does_not_disclose_no_longer_visible_task_parent(self):
        hidden = self.fixture.make_task("私密", origin_user_id="other-1", tree_scope="person", tree_user_id="other-1", recipient_id="other-1")
        label = TaskTodoCategory.objects.create(owner_user_id="member-1", name="我的标签")
        TaskTodoTimelineVersion.objects.create(owner_user_id="member-1", effective_date=self.day,
            categories=[{**todo_timeline.category_payload(label), "parentTaskId": str(hidden.pk)}])
        response = task_views.todo_category_item(self.fixture.request("patch",
            f"/api/task-management/todo-timeline/categories/{label.pk}",
            {"name": "改名", "effectiveDate": self.day.isoformat()}, user_id="member-1", include_write_context=False,
        ), label.pk)
        self.assertEqual(response.status_code, 200, response.content)
        payload = self.fixture.payload(response)
        self.assertEqual(payload["item"]["parentTaskId"], "")
        self.assertEqual(payload["timelineVersion"]["categories"][0]["parentTaskId"], "")
