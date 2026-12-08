from django.test import TestCase
from django.utils import timezone

from . import task_views as api
from .models import TaskCategory, TaskHistoryLog, TaskItem, TaskTreeNode, TaskUserView, TaskUserViewPermission
from .test_mixed_text_tree import MixedTextTreeTests as Fixtures


class TaskInitiatorDefaultsTests(TestCase):
    def setUp(self):
        self.fixture = Fixtures()
        self.fixture.setUp()
        self.view = TaskUserView.objects.create(owner_user_id="owner-1", name="自定义视图")

    def request(self, payload, *, user="owner-1", admin=False, method="post"):
        return self.fixture.request(method, "/tasks", payload, user_id=user, system_admin=admin)

    def create(self, namespace, *, user="owner-1", admin=False, **fields):
        response = api.tasks_collection(self.request({
            "content": "默认发起人", "originScope": "person", "parentNodeId": None,
            "recipients": [{"type": "employee", "id": user}],
            **namespace, **fields,
        }, user=user, admin=admin))
        self.assertEqual(response.status_code, 201, response.content)
        data = self.fixture.payload(response)
        return TaskTreeNode.objects.select_related("task").get(pk=data["node"]["id"]), data

    def test_personal_work_only_defaults_to_creator_and_preserves_assignee_rules(self):
        for namespace, initiator, assignee in (
            ({"treeScope": "person", "treeUserId": "owner-1"}, "owner-1", "owner-1"),
            ({"treeScope": "person", "treeUserId": "owner-1", "treeViewId": str(self.view.pk)}, "", "owner-1"),
            ({"treeScope": "company"}, "", ""),
        ):
            with self.subTest(namespace=namespace):
                node, data = self.create(namespace, admin=True, originUserId="viewer-1")
                self.assertEqual(node.task.origin_user_id, initiator)
                self.assertEqual(data["item"]["originUserId"], initiator)
                self.assertEqual(data["item"]["senderUserId"], initiator)
                self.assertEqual(node.task.origin_user_name, "任务负责人" if initiator else "")
                self.assertEqual(node.task.assignee_user_id, assignee)
                self.assertEqual(node.task.created_by_user_id, "owner-1")
                self.assertEqual(node.task.created_by_name, "任务负责人")
                self.assertEqual(node.task.actor_user_id, "owner-1")
                self.assertIsNone(node.task.estimated_completion_date)
                self.assertFalse(node.task.completion_confirmation_required)
                self.assertEqual(node.task.source_scope, namespace["treeScope"])

    def test_shared_custom_view_creation_keeps_real_operator_in_audit(self):
        TaskUserViewPermission.objects.create(view=self.view, scope_type="employee",
            target_id="viewer-1", permission_level="manage")
        node, data = self.create({"treeScope": "person", "treeUserId": "owner-1",
            "treeViewId": str(self.view.pk)}, user="viewer-1")
        self.assertEqual(node.task.origin_user_id, "")
        self.assertEqual(node.task.created_by_user_id, "viewer-1")
        self.assertEqual(node.task.assignee_user_id, "viewer-1")
        self.assertEqual(node.task.source_view_id, self.view.pk)
        self.assertTrue(data["item"]["canEditTask"])
        self.assertTrue(data["item"]["canDeleteTask"])
        self.assertIn("aborted_by_creator", data["item"]["availableProcessActions"])
        self.assertTrue(TaskHistoryLog.objects.filter(target_type="task",
            target_id=str(node.task_id), actor_user_id="viewer-1").exists())

    def test_subtask_uses_actual_custom_tree_instead_of_person_origin(self):
        parent, _ = self.create({"treeScope": "person", "treeUserId": "owner-1", "treeViewId": str(self.view.pk)})
        child, _ = self.create({}, parentNodeId=str(parent.pk))
        self.assertEqual(child.tree_view_id, self.view.pk)
        self.assertEqual(child.task.origin_user_id, "")
        self.assertEqual(child.task.source_view_id, self.view.pk)

    def test_each_label_promotion_initializes_new_task_fields(self):
        for view_id, expected in ((None, "owner-1"), (self.view.pk, "")):
            with self.subTest(view_id=view_id):
                node, _ = self.create({"treeScope": "person", "treeUserId": "owner-1", "treeViewId": view_id},
                    displayType="label")
                for display_type in ("task", "label", "task"):
                    response = api.task_node_presentation(self.request({
                        "displayType": display_type, "nodeVersion": node.version,
                    }, method="patch"), node.pk)
                    self.assertEqual(response.status_code, 200, response.content)
                    node.refresh_from_db()
                    task = TaskItem.objects.get(pk=node.task_id)
                    self.assertEqual(task.origin_user_id, expected)
                    self.assertEqual(task.assignee_user_id, "owner-1" if display_type == "task" else "")
                    self.assertEqual(task.created_by_user_id, "owner-1")
                    if display_type == "task":
                        # Re-promotion starts a new task; old business fields must not leak back.
                        TaskItem.objects.filter(pk=task.pk).update(origin_user_id="viewer-1", origin_user_name="原发起人")

    def test_legacy_custom_label_promotion_also_leaves_initiator_empty(self):
        category = TaskCategory.objects.create(name="旧标签", tree_scope="person",
            tree_user_id="owner-1", tree_view=self.view, created_by="owner-1")
        response = api.category_convert_to_task(self.request({}), category.pk)
        self.assertEqual(response.status_code, 201, response.content)
        task = TaskItem.objects.get(pk=self.fixture.payload(response)["item"]["id"])
        self.assertEqual(task.origin_user_id, "")
        self.assertEqual(task.created_by_user_id, "owner-1")

    def test_dated_personal_work_defaults_initiator_to_creator(self):
        node, _ = self.create({"treeScope": "person", "treeUserId": "owner-1"},
            todoTimelineDate=timezone.localdate().isoformat(), todoTimelineParentDay=True)
        self.assertEqual(node.task.origin_user_id, "owner-1")
        self.assertEqual(node.task.personal_work_owner_id, "owner-1")

    def test_empty_initiator_keeps_confirmation_and_source_management_available(self):
        node, _ = self.create({"treeScope": "person", "treeUserId": "owner-1", "treeViewId": str(self.view.pk)},
            completionConfirmationRequired=True, assigneeUserIds=["viewer-1"])
        self.assertTrue(api._task_completion_requires_review(node.task))
        self.assertTrue(api._task_process_action_authorized(node.task, self.request({}), "archived"))
        self.assertFalse(api._task_process_action_authorized(node.task, self.request({}, user="viewer-1"), "archived"))
        self.assertTrue(api._task_process_action_authorized(node.task, self.request({}, user="viewer-1"), "completed"))
