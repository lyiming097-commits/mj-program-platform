from datetime import date, datetime, timezone
from unittest.mock import patch

from django.test import TestCase

from . import task_views as api
from .models import TaskItem, TaskTreeNode, TaskHistoryLog
from .node_selection_actions import update_selected_tasks, group_selected_nodes, convert_selected_nodes
from .test_mixed_text_tree import MixedTextTreeTests


class SelectionActionTests(TestCase):
    def setUp(self):
        self.fixture = MixedTextTreeTests()
        self.fixture.setUp()

    def update(self, tasks, changes, **identity):
        identity.setdefault("user_id", "owner-1")
        return update_selected_tasks(self.fixture.request("post", "/tasks/batch-update", {
            "tasks": [{"id": str(task.pk), "version": task.version} for task in tasks], "changes": changes,
        }, **identity))

    def test_batch_dates_never_reclassify_short_or_long_tasks(self):
        short = self.fixture.make_node("手动短期").task
        long = self.fixture.make_node("手动长期").task
        long.planning_horizon = "long"
        long.save(update_fields=["planning_horizon"])
        response = self.update([short, long], {"estimatedCompletionDate": "2099-12-31"}, user_id="owner-1")
        self.assertEqual(response.status_code, 200, response.content)
        short.refresh_from_db()
        long.refresh_from_db()
        self.assertEqual((short.planning_horizon, long.planning_horizon), ("short", "long"))
        self.assertFalse(short.planning_horizon_auto_applied)
        self.assertFalse(long.planning_horizon_auto_applied)

    def group(self, nodes, **extra):
        return group_selected_nodes(self.fixture.request("post", "/tree-nodes/group", {
            "sources": [{"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                         "sourceTreeKey": "company"} for node in nodes], "name": "共同父标签", **extra,
        }))

    def convert(self, nodes, display_type, **extra):
        return convert_selected_nodes(self.fixture.request("post", "/tree-nodes/batch-presentation", {
            "sources": [{"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                         "sourceTreeKey": "company"} for node in nodes], "displayType": display_type, **extra,
        }, user_id="owner-1"))

    def test_batch_conversion_preserves_shared_content_structure_and_skips_target_type(self):
        a = self.fixture.make_node("父任务")
        b = self.fixture.make_node("子任务", parent_node=a)
        unselected = self.fixture.make_node("未选中下级", parent_node=b)
        label = self.fixture.make_node("已经是标签")
        label.display_type = "label"
        label.save()
        reference = TaskTreeNode.objects.create(task=a.task, tree_scope="company")
        original_task_ids = [a.task_id, b.task_id]
        original_structure = list(TaskTreeNode.objects.values_list("pk", "parent_node_id", "sort_order"))
        self.assertEqual(self.convert([b, a, label], "label").status_code, 200)
        self.assertEqual(TaskItem.objects.filter(pk__in=original_task_ids, is_deleted=True).count(), 2)
        self.assertEqual(list(TaskTreeNode.objects.values_list("pk", "parent_node_id", "sort_order")), original_structure)
        for row in [a, b, unselected, label, reference]:
            row.refresh_from_db()
        self.assertEqual((a.display_type, b.display_type, reference.display_type, unselected.display_type),
                         ("label", "label", "label", "task"))
        self.assertNotEqual(a.task_id, reference.task_id)
        self.assertEqual(label.version, 1)
        self.assertEqual(TaskHistoryLog.objects.filter(action="task_converted_to_labels").count(), 2)
        self.assertEqual(self.convert([a, b, label], "task").status_code, 200)
        reference.refresh_from_db()
        self.assertEqual(reference.display_type, "label")
        self.assertFalse(reference.task.is_task)

    def test_batch_promotes_legacy_shared_labels_independently(self):
        task = TaskItem.objects.create(content="纯标签", is_task=False, workflow_stage="", start_date=None,
            estimated_completion_date=None, completion_confirmation_required=False)
        a = TaskTreeNode.objects.create(task=task, tree_scope="company", display_type="label")
        b = TaskTreeNode.objects.create(task=task, tree_scope="company", display_type="label")
        other = TaskTreeNode.objects.create(task=task, tree_scope="company", display_type="label")
        response = self.convert([a, b], "task")
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db(); other.refresh_from_db()
        self.assertFalse(task.is_task)
        a.refresh_from_db(); b.refresh_from_db()
        self.assertNotEqual(a.task_id, b.task_id)
        for row in (a, b):
            self.assertTrue(row.task.is_task)
            self.assertEqual(row.task.task_labels, [])
            self.assertEqual(row.task.planning_horizon, "short")
            self.assertEqual(row.task.assignee_user_id, "")
            self.assertEqual(row.task.workflow_stage, "processing")
            self.assertIsNone(row.task.estimated_completion_date)
        self.assertEqual(other.display_type, "label")

    def test_original_and_reference_selected_together_are_order_independent(self):
        for reference_first in [True, False]:
            original = self.fixture.make_node("同批本体和引用")
            reference = TaskTreeNode.objects.create(task=original.task, tree_scope="company")
            old_id = original.task_id
            response = self.convert([reference, original] if reference_first else [original, reference], "label")
            self.assertEqual(response.status_code, 200, response.content)
            original.refresh_from_db(); reference.refresh_from_db()
            self.assertEqual((original.display_type, reference.display_type), ("label", "label"))
            self.assertNotEqual(original.task_id, reference.task_id)
            self.assertTrue(TaskItem.objects.get(pk=old_id).is_deleted)
            self.assertEqual(TaskHistoryLog.objects.filter(target_id=str(old_id), action="task_converted_to_labels").count(), 1)

    def test_batch_conversion_rejects_stale_permission_and_context_atomically(self):
        a, b = self.fixture.make_node("甲"), self.fixture.make_node("乙")
        with patch.object(api, "can_edit_task", side_effect=lambda request, task, workspace: task.pk != b.task_id):
            self.assertEqual(self.convert([a, b], "label").status_code, 403)
        TaskTreeNode.objects.filter(pk=b.pk).update(version=2)
        self.assertEqual(self.convert([a, b], "label").status_code, 409)
        b.refresh_from_db()
        for extra in [{"revision": "999"}, {"orgRevision": "999"}, {"displayType": "invalid"}]:
            self.assertIn(self.convert([a, b], "label", **extra).status_code, [400, 409])
        a.refresh_from_db(); b.refresh_from_db()
        self.assertEqual((a.display_type, b.display_type), ("task", "task"))
        self.assertFalse(TaskHistoryLog.objects.filter(action="node_presentation_changed").exists())

    def test_batch_updates_deduplicate_shared_content_and_leave_unselected_child(self):
        a = TaskTreeNode.objects.create(task=self.fixture.make_task("甲"), tree_scope="person", tree_user_id="owner-1")
        b = TaskTreeNode.objects.create(task=self.fixture.make_task("乙"), tree_scope="person", tree_user_id="owner-1")
        child = TaskTreeNode.objects.create(task=self.fixture.make_task("未选中下级"), parent_node=a,
                                           tree_scope="person", tree_user_id="owner-1")
        reference = TaskTreeNode.objects.create(task=a.task, tree_scope="company")
        before_structure = list(TaskTreeNode.objects.values())
        response = self.update([a.task, b.task, reference.task], {
            "assigneeUserIds": ["viewer-1"], "startDate": "2026-10-16", "estimatedCompletionDate": "2026-10-20"}, user_id="owner-1")
        self.assertEqual(response.status_code, 200, response.content)
        for task in [a.task, b.task]:
            task.refresh_from_db()
            self.assertEqual((task.version, task.assignee_user_id, task.start_date, task.estimated_completion_date),
                             (2, "viewer-1", date(2026, 10, 16), date(2026, 10, 20)))
        child.task.refresh_from_db()
        self.assertEqual(child.task.version, 1)
        self.assertEqual(before_structure, list(TaskTreeNode.objects.values()))
        self.assertEqual(TaskHistoryLog.objects.filter(action="updated").count(), 2)

    def test_dates_are_explicit_and_clearable(self):
        task = self.fixture.make_task("日期")
        task.start_date, task.estimated_completion_date = date(2026, 10, 1), date(2026, 10, 9)
        task.save()
        response = self.update([task], {"estimatedCompletionDate": None}, user_id="owner-1")
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.assertEqual(task.start_date, date(2026, 10, 1))
        self.assertIsNone(task.estimated_completion_date)
        response = self.update([task], {"assigneeUserIds": []})
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.assertEqual(task.assignee_user_id, "")
        self.assertFalse(task.assignees.exists())

    def test_batch_deadline_edits_ignore_legacy_auto_choice_flags(self):
        fresh, used = self.fixture.make_task("首次远期"), self.fixture.make_task("已改回短期")
        used.planning_horizon_auto_applied = True
        used.save(update_fields=["planning_horizon_auto_applied"])
        instant = datetime(2026, 11, 3, 4, tzinfo=timezone.utc)
        with patch("django.utils.timezone.now", return_value=instant):
            response = self.update([fresh, used], {"startDate": "2026-11-03", "estimatedCompletionDate": "2026-11-30"}, user_id="owner-1")
        self.assertEqual(response.status_code, 200, response.content)
        fresh.refresh_from_db()
        used.refresh_from_db()
        self.assertEqual((fresh.planning_horizon, used.planning_horizon), ("short", "short"))
        self.assertFalse(fresh.planning_horizon_auto_applied)
        self.assertTrue(used.planning_horizon_auto_applied)
        for task in (fresh, used):
            self.assertEqual(task.estimated_completion_set_at, instant)

    def test_stale_or_forbidden_member_rolls_back_entire_update(self):
        a, b = self.fixture.make_task("甲"), self.fixture.make_task("乙")
        TaskItem.objects.filter(pk=b.pk).update(version=2)
        response = self.update([a, b], {"startDate": "2026-10-16"})
        self.assertEqual(response.status_code, 409, response.content)
        a.refresh_from_db()
        self.assertEqual(a.version, 1)
        b.refresh_from_db()
        with patch.object(api, "can_edit_task", side_effect=lambda request, task, workspace: task.pk != b.pk):
            response = self.update([a, b], {"startDate": "2026-10-16"})
        self.assertEqual(response.status_code, 403, response.content)
        a.refresh_from_db()
        self.assertEqual(a.assignee_user_id, "owner-1")

    def test_invalid_fields_people_and_dates_are_atomic(self):
        task = self.fixture.make_task("甲")
        for change in [{"workflowStage": "completed"}, {"assigneeUserIds": ["missing"]},
                       {"startDate": "not-a-date"}, {"assigneeUserIds": ["owner-1", "viewer-1"]}]:
            with self.subTest(change=change):
                response = self.update([task], change)
                self.assertEqual(response.status_code, 400, response.content)
                task.refresh_from_db()
                self.assertEqual(task.version, 1)

    def test_group_preserves_sibling_order_children_identity_and_can_undo(self):
        parent = self.fixture.make_node("原父级")
        a = self.fixture.make_node("甲", parent_node=parent, sort_order=0)
        middle = self.fixture.make_node("未选中", parent_node=parent, sort_order=1)
        b = self.fixture.make_node("乙", parent_node=parent, sort_order=2)
        child = self.fixture.make_node("下级", parent_node=a)
        a.display_type = "label"
        a.save()
        before = {node.pk: (node.parent_node_id, node.sort_order, node.task_id) for node in TaskTreeNode.objects.all()}
        response = self.group([b, a])
        self.assertEqual(response.status_code, 200, response.content)
        data = self.fixture.payload(response)
        group = TaskTreeNode.objects.get(pk=data["nodeId"])
        self.assertEqual(group.display_type, "label")
        self.assertFalse(group.task.is_task)
        self.assertEqual(group.parent_node_id, parent.pk)
        self.assertEqual(list(TaskTreeNode.objects.filter(parent_node=group).order_by("sort_order").values_list("pk", flat=True)), [a.pk, b.pk])
        middle.refresh_from_db(); child.refresh_from_db()
        self.assertEqual((group.sort_order, middle.sort_order, child.parent_node_id), (0, 1, a.pk))
        undo = api.undo_last_operation(self.fixture.request("post", "/undo", {"token": data["undo"]["token"]}))
        self.assertEqual(undo.status_code, 200, undo.content)
        self.assertEqual({node.pk: (node.parent_node_id, node.sort_order, node.task_id)
                          for node in TaskTreeNode.objects.filter(is_deleted=False)}, before)

    def test_group_rejects_mixed_parents_stale_versions_and_depth_without_empty_labels(self):
        a = self.fixture.make_node("甲")
        b = self.fixture.make_node("乙", parent_node=a)
        count = TaskItem.objects.count()
        response = self.group([a, b])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(TaskItem.objects.count(), count)
        TaskTreeNode.objects.filter(pk=b.pk).update(version=2)
        self.assertEqual(self.group([b]).status_code, 409)
        with patch("task_management_api.task_permissions.MAX_TASK_DEPTH", 1):
            response = self.group([a])
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(TaskItem.objects.count(), count)

    def test_group_permission_failure_keeps_every_node(self):
        a = self.fixture.make_node("甲")
        with patch.object(api, "can_move_task_node", return_value=False):
            response = self.group([a])
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(TaskItem.objects.count(), 1)
