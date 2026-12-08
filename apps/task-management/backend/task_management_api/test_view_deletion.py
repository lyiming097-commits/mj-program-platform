"""Deletion previews and cascades are exercised against isolated domain data."""
from datetime import date
from unittest.mock import patch

from django.test import TestCase

from . import task_views as api, tests as helpers, view_deletion
from .models import (TaskCategory, TaskHistoryLog, TaskItem, TaskPoolState,
                     TaskTodoTimelineVersion, TaskTreeNode, TaskUserView, TaskWorkspace)
from .task_permissions import TaskDomainError


class ViewDeletionTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.view = TaskUserView.objects.create(owner_user_id="member-1", name="待删除项目")
        self.other_view = TaskUserView.objects.create(owner_user_id="other-1", name="保留项目")
        api._org_snapshot(self.request(), required=True)

    def request(self, method="get", payload=None, user="member-1", **kwargs):
        return self.fixture.request(method, f"/views/{self.view.pk}", payload, user_id=user, **kwargs)

    def source(self, name="本图任务", *, creator="member-1", is_task=True):
        task = self.fixture.make_task(name, origin_scope="person", origin_user_id=creator)
        task.is_task = is_task
        if not is_task:
            task.workflow_stage = ""
            task.start_date = None
        task.save()
        node = TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="member-1",
                                          tree_view=self.view, display_type="task" if is_task else "label")
        task.refresh_from_db()
        return task, node

    def external(self, name="外部任务"):
        task = self.fixture.make_task(name, origin_scope="person", origin_user_id="other-1", recipient_id="other-1")
        node = TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="other-1", tree_view=self.other_view)
        task.refresh_from_db()
        return task, node

    def preview(self):
        response = view_deletion.view_deletion_preview(self.request(), self.view.pk)
        self.assertEqual(response.status_code, 200, response.content)
        return self.fixture.payload(response)

    def delete(self, preview=None, **overrides):
        preview = preview or self.preview()
        return api.user_view_item(self.request("delete", {
            "confirmContent": True, "previewDigest": preview["previewDigest"],
            "revision": preview["revision"], "orgRevision": preview["orgRevision"], **overrides,
        }), self.view.pk)

    def test_preview_includes_moved_source_and_hidden_external_without_leaking_title(self):
        task, node = self.source()
        node.tree_view = self.other_view
        node.tree_user_id = "other-1"
        node.save()
        external, _ = self.external("不允许泄露的任务标题")
        for _ in range(2):
            TaskTreeNode.objects.create(task=external, tree_scope="person", tree_user_id="member-1", tree_view=self.view)
        TaskCategory.objects.create(name="普通标签", tree_scope="person", tree_user_id="member-1", tree_view=self.view)
        self.source("新式标签", is_task=False)
        revision = TaskWorkspace.objects.get(pk=self.fixture.workspace.pk).revision
        preview = self.preview()
        self.assertEqual(preview["counts"], {"tasks": 1, "labels": 2, "externalTasks": 1,
                                           "externalPositions": 2, "otherPositions": 1, "localNodes": 4})
        moved = next(row for row in preview["sourceContents"] if row["id"] == str(task.pk))
        self.assertEqual(moved["inViewCount"], 0)
        self.assertEqual(preview["externalReferences"][0]["title"], "无权查看的引用任务")
        self.assertNotIn("不允许泄露", str(preview))
        self.assertFalse(TaskHistoryLog.objects.exists())
        self.assertEqual(TaskWorkspace.objects.get(pk=self.fixture.workspace.pk).revision, revision)

    def test_clear_all_locations_before_view_deletion_and_preserve_external_children(self):
        task, node = self.source()
        subtask, subnode = self.source("其他协作者在本图创建", creator="other-1")
        subnode.parent_node = node
        subnode.save()
        label, _ = self.source("标签内容", is_task=False)
        category = TaskCategory.objects.create(name="旧标签", tree_scope="person", tree_user_id="member-1", tree_view=self.view)
        child_category = TaskCategory.objects.create(name="递归标签", parent=category,
            tree_scope="person", tree_user_id="member-1", tree_view=self.view)
        external, external_node = self.external()
        TaskTreeNode.objects.create(task=external, parent_node=subnode, tree_scope="person",
                                   tree_user_id="member-1", tree_view=self.view)
        reference = TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="other-1", tree_view=self.other_view)
        external_node.parent_node = reference
        external_node.save()
        outside_label = TaskCategory.objects.create(name="别图下级标签", parent_node=reference,
            tree_scope="person", tree_user_id="other-1", tree_view=self.other_view)
        structures = [{"id": "101", "contentTaskId": str(task.pk), "displayType": "task", "parentId": ""},
                      {"id": "102", "contentTaskId": str(subtask.pk), "displayType": "task", "parentId": "101"},
                      {"id": "103", "contentTaskId": str(external.pk), "displayType": "task", "parentId": "102"},
                      {"id": "104", "name": "保留下级标签", "parentId": "101"}]
        versions = [TaskTodoTimelineVersion.objects.create(owner_user_id="other-1", effective_date=day,
            date_only=daily, categories=structures, task_placements={str(task.pk): {"inDay": True},
                str(external.pk): {"categoryId": "102"}}) for day, daily in [(date(2000, 1, 1), False), (date(2026, 11, 11), True)]]
        archived = TaskTodoTimelineVersion.objects.create(owner_user_id="other-1", effective_date=date(2026, 11, 10),
                                                        is_archived=True, categories=structures)
        pool = TaskPoolState.objects.create(owner_user_id="other-1", categories=structures,
                                           seen_assignments={str(task.pk): "old", str(external.pk): "keep"})
        original_save = TaskUserView.save

        def assert_empty(view, *args, **kwargs):
            if view.pk == self.view.pk and view.is_deleted:
                self.assertFalse(TaskTreeNode.objects.filter(tree_view=view, is_deleted=False).exists())
                self.assertFalse(TaskCategory.objects.filter(tree_view=view, is_active=True).exists())
                self.assertFalse(TaskItem.objects.filter(source_view=view, is_deleted=False).exists())
            return original_save(view, *args, **kwargs)

        with patch.object(TaskUserView, "save", assert_empty):
            response = self.delete()
        self.assertEqual(response.status_code, 200, response.content)
        for row in (task, subtask, label, node, subnode, reference, self.view):
            row.refresh_from_db()
            self.assertTrue(row.is_deleted)
        for row in (category, child_category):
            row.refresh_from_db()
            self.assertFalse(row.is_active)
        external.refresh_from_db(); external_node.refresh_from_db(); outside_label.refresh_from_db()
        self.assertFalse(external.is_deleted)
        self.assertFalse(external_node.is_deleted)
        self.assertIsNone(external_node.parent_node_id)
        self.assertIsNone(outside_label.parent_node_id)
        self.assertTrue(outside_label.is_active)
        for version in versions:
            version.refresh_from_db()
            self.assertEqual([row["id"] for row in version.categories], ["103", "104"])
            self.assertTrue(all(not row["parentId"] for row in version.categories))
            self.assertNotIn(str(task.pk), version.task_placements)
            self.assertEqual(version.task_placements[str(external.pk)]["categoryId"], "")
        pool.refresh_from_db(); archived.refresh_from_db()
        self.assertEqual([row["id"] for row in pool.categories], ["103", "104"])
        self.assertEqual(pool.seen_assignments, {str(external.pk): "keep"})
        self.assertEqual(archived.categories, structures, "historical migration backup is not an active position")
        self.assertEqual(TaskHistoryLog.objects.filter(action="view_source_deleted").count(), 3)
        self.assertNotIn("保留下级标签", str(list(TaskHistoryLog.objects.values_list("details", flat=True))))

    def test_failure_after_clearing_rolls_back_everything(self):
        task, node = self.source()
        preview = self.preview()
        with patch.object(TaskUserView, "save", side_effect=TaskDomainError("模拟最终删除失败", code="SIMULATED", status=409)):
            response = self.delete(preview)
        self.assertEqual(response.status_code, 409)
        for row in (task, node, self.view):
            row.refresh_from_db()
            self.assertFalse(row.is_deleted)
        self.assertFalse(TaskHistoryLog.objects.exists())
        self.assertEqual(self.preview()["previewDigest"], preview["previewDigest"])

    def test_moved_out_task_still_requires_preview_even_when_view_has_no_nodes(self):
        task, node = self.source()
        node.is_deleted = True
        node.save()
        response = api.user_view_item(self.request("delete"), self.view.pk)
        self.assertEqual(response.status_code, 409)
        response = self.delete(previewDigest="")
        self.assertEqual(self.fixture.payload(response)["code"], "VIEW_DELETE_PREVIEW_CHANGED")
        response = self.delete()
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.assertTrue(task.is_deleted)

    def test_clear_guard_rejects_leftover_external_positions_and_rolls_back(self):
        task, node = self.source()
        reference = TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="other-1", tree_view=self.other_view)
        with patch.object(api, "_soft_delete_task_tree_nodes", return_value=([], [], [])):
            response = self.delete()
        self.assertEqual(self.fixture.payload(response)["code"], "VIEW_NOT_EMPTY")
        for row in (task, node, reference, self.view):
            row.refresh_from_db()
            self.assertFalse(row.is_deleted)
        self.assertFalse(TaskHistoryLog.objects.exists())

    def test_stale_previews_reject_changed_contents_and_new_dated_or_pool_references(self):
        task, node = self.source()
        mutations = [
            lambda: TaskTreeNode.objects.create(task=task, tree_scope="person", tree_user_id="other-1", tree_view=self.other_view),
            lambda: TaskItem.objects.filter(pk=task.pk).update(content="新标题", version=9),
            lambda: TaskTodoTimelineVersion.objects.create(owner_user_id="member-1", effective_date=date(2026, 11, 11),
                task_placements={str(task.pk): {"inDay": True}}),
            lambda: TaskPoolState.objects.create(owner_user_id="member-1", categories=[{"id": "123", "contentTaskId": str(task.pk)}]),
            lambda: self.source("新增源任务"),
        ]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                preview = self.preview()
                mutate()
                response = self.delete(preview)
                self.assertEqual(self.fixture.payload(response)["code"], "VIEW_DELETE_PREVIEW_CHANGED")
                self.view.refresh_from_db()
                self.assertFalse(self.view.is_deleted)

    def test_preview_and_delete_do_not_grant_admin_ownership_or_allow_fixed_views(self):
        self.source()
        for user in ("other-1", "admin-1"):
            response = view_deletion.view_deletion_preview(self.request(user=user, system_admin=True), self.view.pk)
            self.assertEqual(response.status_code, 404)
            response = api.user_view_item(self.request("delete", {"confirmContent": True}, user=user, system_admin=True), self.view.pk)
            self.assertEqual(response.status_code, 404)
        self.view.key = "personal"
        self.view.save()
        self.assertEqual(view_deletion.view_deletion_preview(self.request(), self.view.pk).status_code, 403)
        self.assertEqual(api.user_view_item(self.request("delete"), self.view.pk).status_code, 403)

    def test_legacy_children_survive_and_lift_past_deleted_source(self):
        task, _ = self.source()
        external, _ = self.external()
        external.parent = task
        external.save()
        response = self.delete()
        self.assertEqual(response.status_code, 200, response.content)
        external.refresh_from_db()
        self.assertFalse(external.is_deleted)
        self.assertIsNone(external.parent_id)

    def test_local_labels_are_cleared_without_transient_sibling_name_collision(self):
        _, node = self.source()
        for parent_node in (None, node):
            TaskCategory.objects.create(name="同名标签", parent_node=parent_node,
                tree_scope="person", tree_user_id="member-1", tree_view=self.view)
        response = self.delete()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(TaskCategory.objects.filter(tree_view=self.view, is_active=True).exists())

    def test_preview_excludes_102_unplaced_labels_but_confirmed_teardown_cleans_them(self):
        self.source("江颂扬")
        self.source("21")
        leftovers = []
        for index in range(102):
            label, node = self.source(f"已删除旧标签{index}", is_task=False)
            node.is_deleted = True
            node.save()
            leftovers.append(label.pk)
        preview = self.preview()
        self.assertEqual(preview["counts"]["tasks"], 2)
        self.assertEqual(preview["counts"]["labels"], 0)
        self.assertEqual(len(preview["sourceContents"]), 2)
        self.assertEqual(TaskItem.objects.filter(pk__in=leftovers, is_deleted=False).count(), 102)
        self.assertFalse(TaskHistoryLog.objects.exists())
        response = self.delete(preview)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertFalse(TaskItem.objects.filter(pk__in=leftovers, is_deleted=False).exists())
        self.assertEqual(TaskHistoryLog.objects.filter(action="view_source_deleted").count(), 104)

    def test_labels_in_other_positions_are_listed_and_new_position_invalidates_preview(self):
        label, node = self.source("移动的标签", is_task=False)
        node.is_deleted = True
        node.save()
        empty = self.preview()
        self.assertEqual(empty["counts"]["labels"], 0)
        version = TaskTodoTimelineVersion.objects.create(owner_user_id="member-1", effective_date=date(2026, 11, 11),
            categories=[{"id": "123", "contentTaskId": str(label.pk), "displayType": "label"}])
        self.assertEqual(self.fixture.payload(self.delete(empty))["code"], "VIEW_DELETE_PREVIEW_CHANGED")
        preview = self.preview()
        self.assertEqual(preview["counts"]["labels"], 1)
        self.assertEqual(preview["sourceContents"][0]["otherPositionCount"], 1)
        self.assertNotIn("引用任务", preview["sourceContents"][0]["title"])
        version.is_archived = True
        version.save()
        self.assertEqual(self.preview()["counts"]["labels"], 0)

    def test_no_position_real_task_is_still_in_confirmation(self):
        task, node = self.source()
        node.is_deleted = True
        node.save()
        row = self.preview()["sourceContents"][0]
        self.assertEqual(row["id"], str(task.pk))
        self.assertEqual((row["inViewCount"], row["otherPositionCount"]), (0, 0))
