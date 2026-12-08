"""Todo timeline categories stay private while tasks remain shared records."""

from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone

from . import task_views, todo_timeline, tests as domain_test_helpers
from .models import (
    TaskRecipient,
    TaskTodoCategory,
    TaskTodoCategoryAssignment,
    TaskTodoTimelineVersion,
    TaskTreeNode,
)


class TodoTimelineCategoryTests(TestCase):
    def setUp(self):
        clock = patch('django.utils.timezone.localdate', return_value=date(2026, 10, 12))
        clock.start()
        self.addCleanup(clock.stop)
        self.fixture = domain_test_helpers.TaskDomainTests()
        self.fixture.setUp()

    def state(self, day=None, user_id="member-1"):
        return todo_timeline.state_for_date(user_id, day or timezone.localdate())

    def test_reference_identity_can_repeat_without_allowing_structural_cycles(self):
        categories = [SimpleNamespace(pk=1, parent_id=None, parent_task_id=7,
            content_task_id=7, display_type="task")]
        assignments = todo_timeline.TimelineAssignments(placements={7: {"inDay": True}})
        todo_timeline.validate_structure(categories, assignments)
        categories.append(SimpleNamespace(pk=2, parent_id=1, parent_task_id=None,
            content_task_id=7, display_type="task"))
        todo_timeline.validate_structure(categories, assignments)
        categories[0].parent_id = 2
        categories[0].parent_task_id = None
        with self.assertRaises(todo_timeline.TaskDomainError) as error:
            todo_timeline.validate_structure(categories, assignments)
        self.assertEqual(error.exception.code, "TODO_CATEGORY_CYCLE")

    def test_workspace_returns_only_the_current_users_categories_and_assignments(self):
        task = self.fixture.make_task("客户回访", assignee_user_id="member-1")
        TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_COMPANY)
        category = TaskTodoCategory.objects.create(
            owner_user_id="member-1",
            name="客户事项",
            created_by="member-1",
            updated_by="member-1",
        )
        TaskTodoCategoryAssignment.objects.create(
            owner_user_id="member-1",
            task=task,
            category=category,
        )

        response = task_views.workspace(self.fixture.request(
            "get",
            "/api/task-management/workspace?view=all",
            user_id="member-1",
        ))
        self.assertEqual(response.status_code, 200, response.content)
        payload = self.fixture.payload(response)
        self.assertEqual(payload["todoCategories"], [{
            "id": str(category.pk),
            "parentId": "",
            "parentTaskId": "",
            "name": "客户事项",
            "sortOrder": 0,
        }])
        self.assertEqual(payload["todoTaskCategories"], [{
            "taskId": str(task.pk),
            "categoryId": str(category.pk),
        }])

        other_response = task_views.workspace(self.fixture.request(
            "get",
            "/api/task-management/workspace?view=all",
            user_id="other-1",
        ))
        self.assertEqual(other_response.status_code, 200, other_response.content)
        other_payload = self.fixture.payload(other_response)
        self.assertEqual(other_payload["todoCategories"], [])
        self.assertEqual(other_payload["todoTaskCategories"], [])

    def test_category_crud_and_assignment_do_not_require_task_edit_permission(self):
        task = self.fixture.make_task("共享待办", origin_user_id="member-1", personal_work_owner_id="member-1")
        TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_COMPANY)
        create_response = task_views.todo_categories_collection(self.fixture.request(
            "post",
            "/api/task-management/todo-timeline/categories",
            {"name": "今日重点"},
            user_id="member-1",
            include_write_context=False,
        ))
        self.assertEqual(create_response.status_code, 201, create_response.content)
        category_id = self.fixture.payload(create_response)["item"]["id"]

        assignment_response = task_views.task_todo_category(self.fixture.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}/todo-category",
            {"categoryId": category_id},
            user_id="member-1",
            include_write_context=False,
        ), task.pk)
        self.assertEqual(assignment_response.status_code, 200, assignment_response.content)
        self.assertEqual(str(self.state()[1][task.pk]), category_id)

        clear_response = task_views.task_todo_category(self.fixture.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}/todo-category",
            {"categoryId": None},
            user_id="member-1",
            include_write_context=False,
        ), task.pk)
        self.assertEqual(clear_response.status_code, 200, clear_response.content)
        self.assertNotIn(task.pk, self.state()[1])

    def create_category(self, name, parent_id=None, after_id=None, user_id="member-1", parent_task_id=None, day=None):
        return task_views.todo_categories_collection(self.fixture.request(
            "post",
            "/api/task-management/todo-timeline/categories",
            {"name": name, "parentId": parent_id, "parentTaskId": parent_task_id, "afterCategoryId": after_id,
             **({"effectiveDate": day} if day is not None else {})},
            user_id=user_id,
            include_write_context=False,
        ))

    def edit_category(self, category_id, day, name=None, user_id="member-1"):
        response = task_views.todo_category_item(self.fixture.request(
            "patch" if name is not None else "delete", "/api/task-management/todo-timeline/categories",
            {"effectiveDate": day, **({"name": name} if name is not None else {})},
            user_id=user_id, include_write_context=False,
        ), int(category_id))
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def test_future_date_shares_structure_today_but_task_start_stays_scheduled(self):
        today = timezone.localdate()
        scheduled = today + timedelta(days=40)
        response = self.create_category("未来计划", day=scheduled.isoformat())
        self.assertEqual(response.status_code, 201, response.content)
        category_id = self.fixture.payload(response)["item"]["id"]
        response = task_views.tasks_collection(self.fixture.request(
            "post", "/api/task-management/tasks",
            {
                "content": "提前安排任务", "originScope": "person",
                "treeScope": "person", "treeUserId": "member-1",
                "assigneeUserId": "member-1",
                "recipients": [{"type": "employee", "id": "member-1"}],
                "startDate": scheduled.isoformat(), "estimatedCompletionDate": None,
                "todoTimelineCategoryId": category_id, "todoTimelineDate": scheduled.isoformat(),
            }, user_id="member-1",
        ))
        self.assertEqual(response.status_code, 201, response.content)
        task = self.fixture.payload(response)["item"]
        self.assertEqual(task["startDate"], scheduled.isoformat())
        self.assertEqual(task["assigneeUserId"], "member-1")
        self.assertEqual(self.state(today), self.state(scheduled))
        self.assertEqual([label.name for label in self.state(scheduled)[0]], ["未来计划"])
        self.assertEqual(self.state(scheduled)[1][int(task["id"])], int(category_id))
        self.assertEqual(self.state(scheduled, user_id="other-1"), ([], {}))

    def test_historical_edits_change_the_shared_structure_for_every_date(self):
        original = TaskTodoCategory.objects.create(owner_user_id="member-1", name="原标签")
        self.edit_category(original.pk, "2026-10-12", "未来安排")
        response = self.create_category("新增", day="2026-10-09")
        self.assertEqual(response.status_code, 201, response.content)
        new_id = self.fixture.payload(response)["item"]["id"]
        self.edit_category(original.pk, "2026-10-09", "统一安排")
        for day in [8, 9, 11, 12, 13]:
            self.assertEqual([c.name for c in self.state(date(2026, 10, day))[0]], ["统一安排", "新增"])
        self.edit_category(new_id, "2026-10-09")
        for day in [8, 9, 11, 12, 13]:
            self.assertEqual([c.name for c in self.state(date(2026, 10, day))[0]], ["统一安排"])
        self.assertEqual(TaskTodoTimelineVersion.objects.filter(owner_user_id="member-1").count(), 1)

    def test_new_user_first_edit_initializes_one_shared_tree(self):
        response = self.create_category("首个标签", day="2026-10-09")
        self.assertEqual(response.status_code, 201, response.content)
        for day in [8, 9, 10]:
            self.assertEqual([c.name for c in self.state(date(2026, 10, day))[0]], ["首个标签"])
        self.assertEqual(self.state(date(2026, 10, 10), user_id="other-1"), ([], {}))

    def test_deletion_cleans_assignments_across_all_date_projections(self):
        category = TaskTodoCategory.objects.create(owner_user_id="member-1", name="工作")
        task = self.fixture.make_task("保留归属", assignee_user_id="member-1")
        TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_COMPANY)
        TaskTodoCategoryAssignment.objects.create(owner_user_id="member-1", task=task, category=category)
        self.edit_category(category.pk, "2026-10-12", "共享工作")
        self.edit_category(category.pk, "2026-10-09")
        for day in [8, 9, 10, 12]:
            self.assertEqual(self.state(date(2026, 10, day))[1], {})
        response = task_views.task_todo_category(self.fixture.request(
            "patch", "/api/task-management/tasks/todo-category",
            {"categoryId": str(category.pk), "effectiveDate": "2026-10-10"},
            user_id="member-1", include_write_context=False), task.pk)
        self.assertEqual(response.status_code, 404)
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)

    def test_workspace_versions_filter_hidden_task_assignments_and_other_users(self):
        category = TaskTodoCategory.objects.create(owner_user_id="member-1", name="私有标签")
        visible = self.fixture.make_task("可见", assignee_user_id="member-1")
        hidden = self.fixture.make_task("隐藏", origin_scope="person", origin_user_id="other-1",
                                        tree_scope="person", tree_user_id="other-1", recipient_id="other-1")
        TaskTreeNode.objects.create(task=visible, tree_scope=TaskTreeNode.TREE_COMPANY)
        for task in [visible, hidden]:
            TaskTodoCategoryAssignment.objects.create(owner_user_id="member-1", task=task, category=category)
        self.edit_category(category.pk, "2026-10-09", "新名称")
        response = task_views.workspace(self.fixture.request("get", "/api/task-management/workspace?view=personal_work", user_id="member-1"))
        self.assertEqual(response.status_code, 200, response.content)
        versions = self.fixture.payload(response)["todoTimelineVersions"]
        self.assertEqual(len(versions), 1)
        for version in versions:
            self.assertEqual(version["taskCategories"], [{"taskId": str(visible.pk), "categoryId": str(category.pk)}])
        response = task_views.task_todo_category(self.fixture.request(
            "patch", "/api/task-management/tasks/todo-category",
            {"categoryId": str(category.pk), "effectiveDate": "2026-10-10"}, user_id="member-1", include_write_context=False,
        ), hidden.pk)
        self.assertEqual(response.status_code, 404)

    def test_invalid_dates_and_failed_creates_do_not_leave_versions_or_identities(self):
        for value in ["", "bad", "2026-02-30", "20261009", "0001-01-01"]:
            response = self.create_category("不能保存", day=value)
            self.assertEqual(response.status_code, 400, response.content)
        response = self.create_category("不存在的上级", parent_id=9999, day="2026-10-09")
        self.assertEqual(response.status_code, 404)
        self.assertFalse(TaskTodoCategory.objects.exists())
        self.assertFalse(TaskTodoTimelineVersion.objects.exists())

    def test_migration_preserves_ids_order_hierarchy_and_task_assignment(self):
        from importlib import import_module
        from django.apps import apps
        from django.db import connection
        root = TaskTodoCategory.objects.create(owner_user_id="member-1", name="根", sort_order=4)
        child = TaskTodoCategory.objects.create(owner_user_id="member-1", name="根", parent=root, sort_order=2)
        task = self.fixture.make_task("共享任务")
        TaskTodoCategory.objects.create(owner_user_id="member-1", name="任务下", parent_task=task)
        TaskTodoCategory.objects.create(owner_user_id="member-1", name="删除标签", is_deleted=True)
        TaskTodoCategoryAssignment.objects.create(owner_user_id="member-1", task=task, category=child)
        expected = todo_timeline.legacy_state("member-1")
        migration = import_module("task_management_api.migrations.0042_todo_timeline_versions")
        from types import SimpleNamespace
        migration.preserve_legacy_templates(apps, SimpleNamespace(connection=connection))
        version = TaskTodoTimelineVersion.objects.get(owner_user_id="member-1", effective_date=date.min)
        self.assertEqual((version.categories, version.assignments), expected)

    def test_nested_categories_and_inline_sibling_insertion_preserve_hierarchy_and_order(self):
        root = TaskTodoCategory.objects.create(owner_user_id="member-1", name="一级")
        first = self.create_category("二级甲", root.pk)
        last = self.create_category("二级丙", root.pk)
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(last.status_code, 201, last.content)
        first_id = self.fixture.payload(first)["item"]["id"]
        middle = self.create_category("二级乙", root.pk, first_id)
        self.assertEqual(middle.status_code, 201, middle.content)
        self.assertEqual(self.fixture.payload(middle)["item"]["parentId"], str(root.pk))
        self.assertEqual([item.name for item in self.state()[0] if item.parent_id == root.pk], [
            "二级甲", "二级乙", "二级丙",
        ])
        nested = self.create_category("三级", first_id)
        self.assertEqual(nested.status_code, 201, nested.content)
        self.assertEqual(self.fixture.payload(nested)["item"]["parentId"], first_id)
        collection = task_views.todo_categories_collection(self.fixture.request(
            "get", "/api/task-management/todo-timeline/categories", user_id="member-1",
        ))
        self.assertEqual(collection.status_code, 200, collection.content)
        nested_id = self.fixture.payload(nested)["item"]["id"]
        items = {item["id"]: item for item in self.fixture.payload(collection)["items"]}
        self.assertEqual(items[nested_id]["parentId"], first_id)

    def test_duplicate_names_are_allowed_at_every_level_and_under_tasks(self):
        root_ids = []
        for _ in range(2):
            response = self.create_category("231")
            self.assertEqual(response.status_code, 201, response.content)
            root_ids.append(int(self.fixture.payload(response)["item"]["id"]))
        child_ids = []
        for parent_id in [root_ids[0], root_ids[0], root_ids[1]]:
            response = self.create_category("231", parent_id)
            self.assertEqual(response.status_code, 201, response.content)
            child_ids.append(int(self.fixture.payload(response)["item"]["id"]))
        nested = self.create_category("231", child_ids[0])
        self.assertEqual(nested.status_code, 201, nested.content)
        task = self.fixture.make_task("可见任务", assignee_user_id="member-1")
        TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_COMPANY)
        for _ in range(2):
            response = self.create_category("231", parent_task_id=task.pk)
            self.assertEqual(response.status_code, 201, response.content)
        categories = TaskTodoCategory.objects.filter(owner_user_id="member-1", name="231")
        self.assertEqual(categories.count(), 8)
        self.assertEqual(len(set(categories.values_list("id", flat=True))), 8)
        self.assertEqual(list(TaskTodoCategory.objects.filter(parent_id=root_ids[0])
                              .order_by("sort_order", "id").values_list("id", "sort_order")), [
            (child_ids[0], 0), (child_ids[1], 1),
        ])

    def test_same_named_categories_rename_and_delete_independently_by_id(self):
        first = TaskTodoCategory.objects.create(owner_user_id="member-1", name="231")
        second = TaskTodoCategory.objects.create(owner_user_id="member-1", name="其他名称")
        task = self.fixture.make_task("保留同名标签中的任务")
        TaskTodoCategoryAssignment.objects.create(owner_user_id="member-1", task=task, category=second)
        renamed = task_views.todo_category_item(self.fixture.request(
            "patch", f"/api/task-management/todo-timeline/categories/{second.pk}",
            {"name": "231"}, user_id="member-1", include_write_context=False,
        ), second.pk)
        self.assertEqual(renamed.status_code, 200, renamed.content)
        deleted = task_views.todo_category_item(self.fixture.request(
            "delete", f"/api/task-management/todo-timeline/categories/{first.pk}", {},
            user_id="member-1", include_write_context=False,
        ), first.pk)
        self.assertEqual(deleted.status_code, 200, deleted.content)
        self.assertEqual(self.fixture.payload(deleted)["removedIds"], [str(first.pk)])
        second.refresh_from_db()
        self.assertEqual(second.name, "其他名称", "legacy rows preserve history")
        self.assertEqual([(item.pk, item.name) for item in self.state()[0]], [(second.pk, "231")])
        self.assertEqual(self.state()[1][task.pk], second.pk)
        self.assertFalse(second.is_deleted)
        self.assertTrue(TaskTodoCategoryAssignment.objects.filter(category=second, task=task).exists())


    def test_parent_and_sibling_anchor_must_be_active_in_the_same_users_template(self):
        parent = TaskTodoCategory.objects.create(owner_user_id="member-1", name="本人的标签")
        foreign = TaskTodoCategory.objects.create(owner_user_id="other-1", name="他人的标签")
        deleted = TaskTodoCategory.objects.create(owner_user_id="member-1", name="删除标签", is_deleted=True)
        wrong_level = TaskTodoCategory.objects.create(owner_user_id="member-1", name="不同层级", parent=parent)
        for unavailable_parent in [foreign.pk, deleted.pk]:
            response = self.create_category("不能创建", unavailable_parent)
            self.assertEqual(response.status_code, 404, response.content)
        for invalid_anchor in [foreign.pk, deleted.pk, wrong_level.pk]:
            response = self.create_category("不能插入", after_id=invalid_anchor)
            self.assertEqual(response.status_code, 409, response.content)
        self.assertFalse(TaskTodoCategory.objects.filter(name__in=["不能创建", "不能插入"]).exists())

    def test_nested_category_depth_is_bounded(self):
        parent = None
        for level in range(task_views.MAX_CATEGORY_DEPTH):
            parent = TaskTodoCategory.objects.create(owner_user_id="member-1", name=f"层级{level}", parent=parent)
        response = self.create_category("超过上限", parent.pk)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.fixture.payload(response)["code"], "TODO_CATEGORY_DEPTH_EXCEEDED")

    def test_labels_below_visible_tasks_are_private_and_support_ordered_siblings(self):
        task = self.fixture.make_task("带标签的共享任务", assignee_user_id="member-1")
        TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_COMPANY)
        first = self.create_category("任务下第一标签", parent_task_id=task.pk)
        last = self.create_category("任务下第三标签", parent_task_id=task.pk)
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(last.status_code, 201, last.content)
        first_id = self.fixture.payload(first)["item"]["id"]
        middle = self.create_category("任务下第二标签", after_id=first_id, parent_task_id=task.pk)
        self.assertEqual(middle.status_code, 201, middle.content)
        self.assertEqual(self.fixture.payload(middle)["item"]["parentTaskId"], str(task.pk))
        self.assertEqual(self.fixture.payload(middle)["item"]["parentId"], "")
        self.assertEqual([item.name for item in self.state()[0] if item.parent_task_id == task.pk], [
            "任务下第一标签", "任务下第二标签", "任务下第三标签",
        ])
        collection = task_views.todo_categories_collection(self.fixture.request(
            "get", "/api/task-management/todo-timeline/categories", user_id="other-1",
        ))
        self.assertEqual(self.fixture.payload(collection)["items"], [])

    def test_task_label_parents_require_task_visibility_and_cannot_have_two_parents(self):
        root = TaskTodoCategory.objects.create(owner_user_id="member-1", name="父标签")
        hidden_task = self.fixture.make_task(
            "他人的私有任务", origin_scope="person", origin_user_id="other-1",
            tree_scope="person", tree_user_id="other-1", recipient_id="other-1",
        )
        hidden = self.create_category("不可见任务下的标签", parent_task_id=hidden_task.pk)
        self.assertEqual(hidden.status_code, 404, hidden.content)
        visible_task = self.fixture.make_task("可见任务", assignee_user_id="member-1")
        TaskTreeNode.objects.create(task=visible_task, tree_scope=TaskTreeNode.TREE_COMPANY)
        invalid = self.create_category("双父级标签", parent_id=root.pk, parent_task_id=visible_task.pk)
        self.assertEqual(invalid.status_code, 400, invalid.content)
        self.assertEqual(self.fixture.payload(invalid)["code"], "INVALID_TODO_CATEGORY_PARENT")
        self.assertFalse(TaskTodoCategory.objects.filter(name__in=["不可见任务下的标签", "双父级标签"]).exists())

    def test_a_task_cannot_be_assigned_below_its_own_label_descendants(self):
        task = self.fixture.make_task("父任务", assignee_user_id="member-1")
        TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_COMPANY)
        child = TaskTodoCategory.objects.create(owner_user_id="member-1", name="子标签", parent_task=task)
        nested = TaskTodoCategory.objects.create(owner_user_id="member-1", name="孙标签", parent=child)
        response = task_views.task_todo_category(self.fixture.request(
            "patch", f"/api/task-management/tasks/{task.pk}/todo-category",
            {"categoryId": str(nested.pk)}, user_id="member-1", include_write_context=False,
        ), task.pk)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.fixture.payload(response)["code"], "TODO_CATEGORY_CYCLE")
        self.assertFalse(TaskTodoCategoryAssignment.objects.filter(owner_user_id="member-1", task=task).exists())

    def test_deleting_a_label_removes_task_linked_label_descendants_and_keeps_tasks(self):
        root = TaskTodoCategory.objects.create(owner_user_id="member-1", name="删除的根标签")
        task = self.fixture.make_task("标签内父任务")
        nested_task = self.fixture.make_task("下级标签内任务")
        TaskTodoCategoryAssignment.objects.create(owner_user_id="member-1", task=task, category=root)
        child = TaskTodoCategory.objects.create(owner_user_id="member-1", name="任务下标签", parent_task=task)
        leaf = TaskTodoCategory.objects.create(owner_user_id="member-1", name="下级标签", parent=child)
        TaskTodoCategoryAssignment.objects.create(owner_user_id="member-1", task=nested_task, category=leaf)
        response = task_views.todo_category_item(self.fixture.request(
            "delete", f"/api/task-management/todo-timeline/categories/{root.pk}", {},
            user_id="member-1", include_write_context=False,
        ), root.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(set(self.fixture.payload(response)["removedIds"]), {str(item.pk) for item in [root, child, leaf]})
        task.refresh_from_db()
        nested_task.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertFalse(nested_task.is_deleted)
        self.assertEqual(self.state(), ([], {}))
        self.assertEqual(TaskTodoCategoryAssignment.objects.filter(owner_user_id="member-1").count(), 2)

    def test_moving_a_task_accounts_for_its_label_subtree_depth(self):
        task = self.fixture.make_task("带下级标签的任务", assignee_user_id="member-1")
        TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_COMPANY)
        child = TaskTodoCategory.objects.create(owner_user_id="member-1", name="直属标签", parent_task=task)
        TaskTodoCategory.objects.create(owner_user_id="member-1", name="下级标签", parent=child)
        parent = None
        for level in range(task_views.MAX_CATEGORY_DEPTH - 2):
            parent = TaskTodoCategory.objects.create(owner_user_id="member-1", name=f"目标层级{level}", parent=parent)
        response = task_views.task_todo_category(self.fixture.request(
            "patch", f"/api/task-management/tasks/{task.pk}/todo-category",
            {"categoryId": str(parent.pk)}, user_id="member-1", include_write_context=False,
        ), task.pk)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.fixture.payload(response)["code"], "TODO_CATEGORY_DEPTH_EXCEEDED")
        self.assertFalse(TaskTodoCategoryAssignment.objects.filter(owner_user_id="member-1", task=task).exists())

    def test_subtree_deletion_returns_all_removed_ids_and_keeps_assigned_tasks_and_other_categories(self):
        root = TaskTodoCategory.objects.create(owner_user_id="member-1", name="待删除一级")
        child = TaskTodoCategory.objects.create(owner_user_id="member-1", name="待删除二级", parent=root)
        grandchild = TaskTodoCategory.objects.create(owner_user_id="member-1", name="待删除三级", parent=child)
        kept = TaskTodoCategory.objects.create(owner_user_id="member-1", name="保留的标签")
        foreign = TaskTodoCategory.objects.create(owner_user_id="other-1", name="他人的保留标签")
        task = self.fixture.make_task("嵌套标签中的任务")
        node = TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_PERSON, tree_user_id="member-1")
        TaskTodoCategoryAssignment.objects.create(owner_user_id="member-1", task=task, category=grandchild)
        TaskTodoCategoryAssignment.objects.create(owner_user_id="other-1", task=task, category=foreign)
        forbidden = task_views.todo_category_item(self.fixture.request(
            "delete", f"/api/task-management/todo-timeline/categories/{root.pk}", {},
            user_id="other-1", include_write_context=False,
        ), root.pk)
        self.assertEqual(forbidden.status_code, 404, forbidden.content)
        response = task_views.todo_category_item(self.fixture.request(
            "delete", f"/api/task-management/todo-timeline/categories/{root.pk}", {},
            user_id="member-1", include_write_context=False,
        ), root.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(set(self.fixture.payload(response)["removedIds"]), {str(item.pk) for item in [root, child, grandchild]})
        task.refresh_from_db()
        node.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertFalse(node.is_deleted)
        self.assertEqual([item.pk for item in self.state()[0]], [kept.pk])
        self.assertNotIn(task.pk, self.state()[1])
        self.assertTrue(TaskTodoCategoryAssignment.objects.filter(owner_user_id="member-1", task=task).exists())
        self.assertTrue(TaskTodoCategoryAssignment.objects.filter(owner_user_id="other-1", task=task).exists())

    @patch('django.utils.timezone.localdate', return_value=date(2026, 9, 24))
    def test_new_timeline_task_is_created_in_personal_work_and_classified_atomically(self, _clock):
        category = TaskTodoCategory.objects.create(
            owner_user_id="member-1",
            name="内部事项",
        )
        response = task_views.tasks_collection(self.fixture.request(
            "post",
            "/api/task-management/tasks",
            {
                "content": "准备周报",
                "originScope": "person",
                "treeScope": "person",
                "treeUserId": "member-1",
                "parentNodeId": None,
                "categoryId": None,
                "assigneeUserId": "member-1",
                "recipients": [{"type": "employee", "id": "member-1"}],
                "startDate": "2026-09-24",
                "estimatedCompletionDate": "2026-09-24",
                "todoTimelineCategoryId": str(category.pk),
                "todoTimelineDate": "2026-09-24",
            },
            user_id="member-1",
        ))
        self.assertEqual(response.status_code, 201, response.content)
        payload = self.fixture.payload(response)
        task_id = payload["item"]["id"]
        node = TaskTreeNode.objects.get(task_id=task_id)
        self.assertEqual(node.tree_scope, TaskTreeNode.TREE_PERSON)
        self.assertEqual(node.tree_user_id, "member-1")
        self.assertEqual(self.state(date(2026, 9, 24))[1][int(task_id)], category.pk)
        self.assertIn(int(task_id), self.state(date(2026, 9, 23))[1])

    def test_a_user_cannot_assign_another_users_timeline_category(self):
        task = self.fixture.make_task("共同可见任务", assignee_user_id="other-1")
        TaskTreeNode.objects.create(task=task, tree_scope=TaskTreeNode.TREE_COMPANY)
        TaskRecipient.objects.create(
            task=task,
            recipient_type=TaskRecipient.TYPE_EMPLOYEE,
            target_id="other-1",
            target_name="other-1",
        )
        category = TaskTodoCategory.objects.create(
            owner_user_id="member-1",
            name="成员私有标签",
        )

        response = task_views.task_todo_category(self.fixture.request(
            "patch",
            f"/api/task-management/tasks/{task.pk}/todo-category",
            {"categoryId": str(category.pk)},
            user_id="other-1",
            include_write_context=False,
        ), task.pk)
        self.assertEqual(response.status_code, 404, response.content)
        self.assertFalse(TaskTodoCategoryAssignment.objects.filter(
            owner_user_id="other-1",
            task=task,
        ).exists())

    def test_renaming_and_deleting_a_category_preserves_legacy_history_without_deleting_tasks(self):
        task = self.fixture.make_task("保留的任务")
        TaskTreeNode.objects.create(
            task=task,
            tree_scope=TaskTreeNode.TREE_PERSON,
            tree_user_id="member-1",
        )
        category = TaskTodoCategory.objects.create(
            owner_user_id="member-1",
            name="原标签",
            created_by="member-1",
            updated_by="member-1",
        )
        TaskTodoCategoryAssignment.objects.create(
            owner_user_id="member-1",
            task=task,
            category=category,
        )

        rename_response = task_views.todo_category_item(self.fixture.request(
            "patch",
            f"/api/task-management/todo-timeline/categories/{category.pk}",
            {"name": "同步标签"},
            user_id="member-1",
            include_write_context=False,
        ), category.pk)
        self.assertEqual(rename_response.status_code, 200, rename_response.content)
        category.refresh_from_db()
        self.assertEqual(category.name, "原标签")
        self.assertEqual(self.state()[0][0].name, "同步标签")

        delete_response = task_views.todo_category_item(self.fixture.request(
            "delete",
            f"/api/task-management/todo-timeline/categories/{category.pk}",
            {},
            user_id="member-1",
            include_write_context=False,
        ), category.pk)
        self.assertEqual(delete_response.status_code, 200, delete_response.content)
        category.refresh_from_db()
        task.refresh_from_db()
        self.assertFalse(category.is_deleted)
        self.assertFalse(task.is_deleted)
        self.assertEqual(self.state(), ([], {}))
        self.assertTrue(TaskTodoCategoryAssignment.objects.filter(
            owner_user_id="member-1",
            task=task,
        ).exists())
