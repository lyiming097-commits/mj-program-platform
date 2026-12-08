from datetime import date
from unittest.mock import patch

from django.test import TestCase

from . import task_views as api, todo_timeline
from .models import TaskItem, TaskTreeNode, TaskTodoCategory, TaskTodoTimelineVersion, TaskProcessRecord, TaskUserView
from .node_selection_actions import group_selected_nodes
from .test_mixed_text_tree import MixedTextTreeTests as TreeFixture
from .test_todo_node_actions import TodoNodeActionsTests as TimelineFixture
from .todo_node_actions import todo_node_actions


class ParentCreationTests(TestCase):
    def setUp(self):
        self.fixture = TreeFixture()
        self.fixture.setUp()

    def group(self, nodes, **extra):
        return group_selected_nodes(self.fixture.request("post", "/tree-nodes/group", {
            "sources": [{"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                "sourceTreeKey": api._task_node_tree_key(api.task_node_tree_namespace(node))} for node in nodes],
            "name": "新父任务", "displayType": "task", **extra,
        }))

    def test_parent_task_preserves_order_subtree_defaults_and_undo(self):
        a, middle, b = [self.fixture.make_node(name, sort_order=i) for i, name in enumerate(["甲", "未选中", "乙"])]
        child = self.fixture.make_node("孙节点", parent_node=a)
        before = {node.pk: (node.parent_node_id, node.sort_order, node.task_id) for node in TaskTreeNode.objects.all()}
        with patch("django.utils.timezone.localdate", return_value=date(2026, 10, 23)):
            response = self.group([b, a])
        self.assertEqual(response.status_code, 200, response.content)
        data = self.fixture.payload(response)
        parent = TaskTreeNode.objects.select_related("task").get(pk=data["nodeId"])
        self.assertEqual(parent.display_type, "task")
        self.assertTrue(parent.task.is_task)
        self.assertEqual(parent.task.task_labels, [])
        self.assertEqual(parent.task.planning_horizon, "short")
        self.assertEqual(parent.task.workflow_stage, "processing")
        self.assertEqual(parent.task.start_date, date(2026, 10, 23))
        self.assertIsNone(parent.task.estimated_completion_date)
        self.assertFalse(parent.task.completion_confirmation_required)
        self.assertEqual(parent.task.assignee_user_id, "")
        self.assertEqual(parent.task.origin_user_id, "")
        self.assertEqual((parent.task.source_scope, parent.task.original_node_id), ("company", parent.pk))
        self.assertEqual(list(parent.child_nodes.order_by("sort_order").values_list("pk", flat=True)), [a.pk, b.pk])
        child.refresh_from_db(); middle.refresh_from_db()
        self.assertEqual((parent.sort_order, middle.sort_order, child.parent_node_id), (0, 1, a.pk))
        self.assertEqual(TaskProcessRecord.objects.filter(task=parent.task, action="created").count(), 1)
        self.assertIn("父任务", data["undo"]["label"])
        undo = api.undo_last_operation(self.fixture.request("post", "/undo", {"token": data["undo"]["token"]}))
        self.assertEqual(undo.status_code, 200, undo.content)
        self.assertEqual({node.pk: (node.parent_node_id, node.sort_order, node.task_id)
            for node in TaskTreeNode.objects.filter(is_deleted=False)}, before)
        parent.task.refresh_from_db()
        self.assertTrue(parent.task.is_deleted)

    def test_personal_and_custom_defaults_bind_source_not_selected_task(self):
        for custom in [False, True]:
            with self.subTest(custom=custom):
                view = TaskUserView.objects.create(owner_user_id="admin-1", name="自定义") if custom else None
                node = self.fixture.make_node("选中任务")
                node.tree_scope = "person"; node.tree_user_id = "admin-1"; node.tree_view = view; node.save()
                response = self.group([node])
                self.assertEqual(response.status_code, 200, response.content)
                parent = TaskTreeNode.objects.select_related("task").get(pk=self.fixture.payload(response)["nodeId"])
                task = parent.task
                self.assertEqual(task.assignee_user_id, "admin-1")
                self.assertEqual(list(task.assignees.values_list("user_id", flat=True)), ["admin-1"])
                self.assertEqual(task.origin_user_id, "" if custom else "admin-1")
                self.assertEqual(task.personal_work_owner_id, "" if custom else "admin-1")
                self.assertEqual((task.source_scope, task.source_user_id, task.source_view_id),
                    ("person", "admin-1", view.pk if custom else None))

    def test_failed_parent_creation_is_atomic(self):
        a = self.fixture.make_node("甲")
        before = (list(TaskItem.objects.values()), list(TaskTreeNode.objects.values()))
        for extra in [{"displayType": "invalid"}, {"revision": "9999"}, {"orgRevision": "9999"}]:
            response = self.group([a], **extra)
            self.assertIn(response.status_code, [400, 409], response.content)
        for name in ["can_move_task_node", "can_create_task_node"]:
            with patch.object(api, name, return_value=False):
                self.assertEqual(self.group([a]).status_code, 403)
        with patch("task_management_api.task_permissions.MAX_TASK_DEPTH", 1):
            self.assertEqual(self.group([a]).status_code, 400)
        self.assertEqual((list(TaskItem.objects.values()), list(TaskTreeNode.objects.values())), before)
        self.assertEqual(TaskProcessRecord.objects.count(), 0)


class TimelineParentCreationTests(TestCase):
    def setUp(self):
        self.clock = patch("django.utils.timezone.localdate", return_value=TimelineFixture.day)
        self.clock.start(); self.addCleanup(self.clock.stop)
        self.fixture = TimelineFixture()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def group(self, sources, **extra):
        fixture = self.fixture
        _, state = todo_timeline.state_for_date("member-1", fixture.day)
        return todo_node_actions(fixture.fixture.request("post", "/todo-timeline/nodes/actions", {
            "action": "group", "name": "新父任务", "displayType": "task", "sources": sources,
            "effectiveDate": fixture.day.isoformat(), "fullTree": True, **state.revision, **extra,
        }, user_id="member-1"))

    def test_timeline_task_parent_initializes_and_preserves_shared_branch(self):
        fixture = self.fixture
        child = fixture.data(fixture.act("reference", [fixture.task_ref()], target=fixture.category_ref()))["roots"][0]
        before_task = TaskItem.objects.values().get(pk=fixture.task.pk)
        response = self.group([fixture.category_ref()])
        self.assertEqual(response.status_code, 200, response.content)
        data = fixture.data(response)
        self.assertEqual(len(data["tasks"]), 1)
        task = TaskItem.objects.get(pk=data["tasks"][0]["id"])
        self.assertEqual(task.task_labels, [])
        self.assertEqual(task.planning_horizon, "short")
        self.assertEqual((task.start_date, task.estimated_completion_date, task.workflow_stage), (fixture.day, None, "processing"))
        self.assertEqual((task.assignee_user_id, task.origin_user_id, task.source_user_id, task.personal_work_owner_id),
            ("member-1",) * 4)
        self.assertFalse(task.completion_confirmation_required)
        categories, assignments = todo_timeline.state_for_date("member-1", fixture.day)
        parent = next(row for row in categories if row.pk == task.original_todo_category_id)
        self.assertEqual((parent.display_type, parent.content_task_id, parent.is_original), ("task", task.pk, True))
        self.assertEqual(next(row for row in categories if row.pk == fixture.label.pk).parent_id, parent.pk)
        self.assertEqual(next(row for row in categories if str(row.pk) == child["id"]).parent_id, fixture.label.pk)
        self.assertTrue(assignments.placements[task.pk]["hidden"])
        self.assertEqual(TaskItem.objects.values().get(pk=fixture.task.pk), before_task)
        self.assertEqual(todo_timeline.state_for_date("member-1", date(2026, 10, 13))[0], categories)

    def test_timeline_parent_rejects_past_stale_foreign_and_invalid_without_partial_writes(self):
        fixture = self.fixture
        before = (list(TaskItem.objects.values()), list(TaskTodoCategory.objects.values()), list(TaskTodoTimelineVersion.objects.values()))
        for extra in [{"displayType": "invalid"}, {"baseVersion": 999}, {"revision": "99999"},
                      {"orgRevision": "99999"}, {"effectiveDate": "2026-10-11"}]:
            response = self.group([fixture.category_ref()], **extra)
            self.assertIn(response.status_code, [400, 409], response.content)
        foreign = TaskTodoCategory.objects.create(owner_user_id="other", name="无权修改")
        response = self.group([{"kind": "category", "id": str(foreign.pk)}])
        self.assertEqual(response.status_code, 404, response.content)
        foreign.delete()
        self.assertEqual((list(TaskItem.objects.values()), list(TaskTodoCategory.objects.values()), list(TaskTodoTimelineVersion.objects.values())), before)
