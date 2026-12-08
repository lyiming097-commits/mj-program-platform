from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from . import task_views
from .models import TaskAssignee, TaskAttachment, TaskItem, TaskProcessRecord, TaskRecipient, TaskTreeNode
from .test_mixed_text_tree import MixedTextTreeTests


class CopyReferenceTests(MixedTextTreeTests):
    def test_label_occurrence_is_not_a_task_reference_or_last_card_escape(self):
        node = self.make_node("仅一个任务卡片")
        TaskTreeNode.objects.create(task=node.task, tree_scope="company", display_type="label")
        task = task_views._task_queryset().get(pk=node.task_id)
        data = task_views._serialize_task(task, self.request("get", "/task"))
        self.assertEqual(data["locationCount"], 1)
        self.assertEqual(data["nodeIds"], [str(node.pk)])
        self.assertFalse(data["hasLinkedNodes"])
        response = task_views.task_node_item(self.request("delete", "/task-node", {"nodeVersion": node.version}), node.pk)
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual(self.payload(response)["code"], "TASK_ORIGINAL_REMOVE_FORBIDDEN")

    def label(self, title="标签", parent=None):
        task = task_views._new_label_content(title, ("company", None, "", None), "admin-1")
        return TaskTreeNode.objects.create(task=task, display_type="label", tree_scope="company", parent_node=parent)

    def transfer(self, nodes, behavior="independent", all_levels=True, parent=None, **overrides):
        identity = overrides.pop("identity", {})
        return task_views.tree_nodes_batch_transfer(self.request("post", "/tree-nodes/batch-transfer", {
            "mode": "copy", "copyBehavior": behavior, "includeDescendants": all_levels,
            "sources": [{"kind": "task", "id": str(node.pk), "nodeVersion": node.version,
                         "sourceTreeKey": "company"} for node in nodes],
            "parentNodeId": str(parent.pk) if parent else None, "treeScope": "company", **overrides,
        }, **identity))

    def roots(self, response):
        self.assertEqual(response.status_code, 200, self.payload(response))
        return [TaskTreeNode.objects.get(pk=root["id"]) for root in self.payload(response)["roots"]]

    def test_independent_copy_preserves_only_content_and_clears_pending_review(self):
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            source = self.make_node("完整副本", owner_id="admin-1")
            task = source.task
            task.detail_html = '<p>正文<img src="data:image/png;base64,YQ=="></p>'
            task.detail_text = "正文"
            task.start_date = date(2026, 10, 1)
            task.estimated_completion_date = timezone.localdate() + timedelta(days=3)
            task.workflow_stage = "pending_confirmation"
            task.pending_action = "terminate"
            task.pending_abandon_record = TaskProcessRecord.objects.create(
                task=task, action="abort_requested", from_stage="processing", to_stage="pending_confirmation",
                content_text="申请终止", user_id="admin-1", task_version=1,
            )
            task.save()
            original_pending_id = task.pending_abandon_record_id
            TaskAssignee.objects.create(task=task, user_id="owner-1", user_name="任务负责人")
            TaskRecipient.objects.create(task=task, recipient_type="employee", target_id="owner-1", target_name="任务负责人")
            original_file = TaskAttachment.objects.create(
                task=task, file=SimpleUploadedFile("copy.txt", b"independent file"), original_name="copy.txt",
                mime_type="text/plain", size=16, uploaded_by_user_id="admin-1",
            )
            copied = self.roots(self.transfer([source], all_levels=False))[0]
            self.assertNotEqual(copied.task_id, task.pk)
            for field in ("content", "detail_html", "detail_text"):
                self.assertEqual(getattr(copied.task, field), getattr(task, field))
            self.assertIsNone(copied.task.start_date)
            self.assertIsNone(copied.task.estimated_completion_date)
            self.assertEqual(copied.task.workflow_stage, "processing")
            self.assertEqual(task_views._task_workflow_state(copied.task), "unassigned")
            self.assertEqual(copied.task.pending_action, "")
            self.assertIsNone(copied.task.pending_abandon_record_id)
            self.assertEqual(copied.task.timeline_history, [])
            self.assertFalse(copied.task.process_records.exists())
            self.assertEqual(list(copied.task.assignees.values_list("user_id", flat=True)), [])
            self.assertEqual(list(task.assignees.values_list("user_id", flat=True)), ["owner-1"])
            self.assertFalse(copied.task.recipients.exists())
            self.assertFalse(copied.task.attachments.exists())
            with original_file.file.open("rb") as stream:
                self.assertEqual(stream.read(), b"independent file")
            copied.task.content = "独立修改"
            copied.task.save()
            task.refresh_from_db()
            self.assertEqual(task.content, "完整副本")
            self.assertEqual(task.workflow_stage, "pending_confirmation")
            self.assertEqual(task.pending_abandon_record_id, original_pending_id)

    def test_copy_resets_every_source_workflow_state_and_dates(self):
        today = timezone.localdate()
        ended_at = timezone.now() - timedelta(days=2)
        for stage, pending, start in [
            ("processing", "", None), ("processing", "", today + timedelta(days=5)),
            ("pending_confirmation", "complete", today - timedelta(days=5)),
            ("completed", "", today - timedelta(days=5)), ("terminated", "", today - timedelta(days=5)),
        ]:
            with self.subTest(stage=stage, start=start):
                source = self.make_node(f"复制{stage}")
                task = source.task
                task.start_date = start
                task.estimated_completion_date = today + timedelta(days=8)
                task.workflow_stage, task.pending_action = stage, pending
                task.ended_at = ended_at if stage in {"completed", "terminated"} else None
                task.save()
                copied = self.roots(self.transfer([source], all_levels=False))[0].task
                self.assertEqual(copied.workflow_stage, "processing")
                self.assertEqual(copied.pending_action, "")
                for field in ("start_date", "estimated_completion_date", "ended_at", "accepted_at"):
                    self.assertIsNone(getattr(copied, field))
                self.assertEqual(task_views._task_workflow_state(copied), "unassigned")
                self.assertFalse(copied.process_records.exists())
                task.refresh_from_db()
                self.assertEqual(task.workflow_stage, stage)
                self.assertEqual(task.ended_at, ended_at if stage in {"completed", "terminated"} else None)

    def test_whole_branch_and_multiple_roots_reset_every_task_state(self):
        parent = self.make_node("进行中父任务")
        completed = self.make_node("已完成下级", parent_node=parent)
        terminated = self.make_node("另一枝已终止")
        ended_at = timezone.now() - timedelta(days=3)
        for node, stage in ((completed, "completed"), (terminated, "terminated")):
            node.task.workflow_stage, node.task.ended_at = stage, ended_at
            node.task.save()
        roots = self.roots(self.transfer([parent, terminated]))
        self.assertEqual([node.task.workflow_stage for node in roots], ["processing", "processing"])
        child = roots[0].child_nodes.get().task
        self.assertEqual(child.workflow_stage, "processing")
        self.assertIsNone(child.ended_at)
        self.assertEqual(task_views._task_workflow_state(child), "unassigned")
        self.assertNotEqual(child.pk, completed.task_id)

    def test_legacy_completed_copy_does_not_inherit_effective_completion_time(self):
        source = self.make_node("旧已完成")
        record = TaskProcessRecord.objects.create(task=source.task, action="completed", from_stage="processing",
            to_stage="completed", task_version=1)
        ended_at = timezone.now() - timedelta(days=7)
        TaskProcessRecord.objects.filter(pk=record.pk).update(created_at=ended_at)
        TaskItem.objects.filter(pk=source.task_id).update(workflow_stage="completed", ended_at=None)
        copied = self.roots(self.transfer([source], all_levels=False))[0].task
        self.assertEqual(copied.workflow_stage, "processing")
        self.assertIsNone(copied.ended_at)

    def test_reference_multi_branch_preserves_occurrences_and_copies_labels(self):
        label = self.label("起点")
        nested = self.label("内层", label)
        task = self.make_node("共享任务", parent_node=nested)
        other = TaskTreeNode.objects.create(task=task.task, tree_scope="company")
        for _ in range(2):
            for node in (label, nested, task, other):
                node.refresh_from_db()
            roots = self.roots(self.transfer([label, nested, task, other], behavior="reference"))
            self.assertEqual(len(roots), 2)
            self.assertNotEqual(roots[0].task_id, label.task_id)
            self.assertEqual(roots[0].child_nodes.get().child_nodes.get().task_id, task.task_id)
            self.assertEqual(roots[1].task_id, task.task_id)
        self.assertEqual(TaskTreeNode.objects.filter(task=task.task, is_deleted=False).count(), 6)

    def test_current_copy_keeps_each_selection_without_children(self):
        parent = self.make_node("父任务")
        child = self.make_node("子任务", parent_node=parent)
        roots = self.roots(self.transfer([parent, child], all_levels=False))
        self.assertEqual(len(roots), 2)
        self.assertEqual([node.task.content for node in roots], ["父任务", "子任务"])
        self.assertTrue(all(not node.child_nodes.exists() for node in roots))
        self.assertTrue(all(node.task_id not in {parent.task_id, child.task_id} for node in roots))

    def test_reference_rejects_label_current_and_empty_subtree_atomically(self):
        label = self.label()
        task = self.make_node("任务")
        before = (TaskItem.objects.count(), TaskTreeNode.objects.count())
        for nodes, all_levels in (([label, task], False), ([label], True)):
            response = self.transfer(nodes, behavior="reference", all_levels=all_levels)
            self.assertEqual(response.status_code, 400, self.payload(response))
            self.assertEqual(self.payload(response)["code"], "REFERENCE_TASK_REQUIRED")
            self.assertEqual((TaskItem.objects.count(), TaskTreeNode.objects.count()), before)

    def test_reference_allows_same_task_ancestor_and_copy_has_independent_identity(self):
        source = self.make_node("原任务")
        response = self.transfer([source], behavior="reference", parent=source)
        reference = self.roots(response)[0]
        self.assertEqual(reference.parent_node_id, source.pk)
        self.assertEqual(reference.task_id, source.task_id)
        self.assertNotEqual(reference.pk, source.pk)
        copied = self.roots(self.transfer([source], parent=source))[0]
        self.assertEqual(copied.parent_node_id, source.pk)
        self.assertNotEqual(copied.task_id, source.task_id)

    def test_multi_copy_snapshots_all_sources_before_writing_and_undo_removes_new_content(self):
        label = self.label("标签")
        child = self.make_node("分支任务", parent_node=label)
        other = self.make_node("另外分支")
        response = self.transfer([label, other], parent=other)
        copied = self.roots(response)
        self.assertFalse(copied[1].child_nodes.exists(), "later roots must not pick up the earlier paste")
        copied_task_ids = {node.task_id for node in copied} | {copied[0].child_nodes.get().task_id}
        undo = task_views.undo_last_operation(self.request("post", "/undo", {"token": self.payload(response)["undo"]["token"]}))
        self.assertEqual(undo.status_code, 200, self.payload(undo))
        self.assertFalse(TaskItem.objects.filter(pk__in=copied_task_ids, is_deleted=False).exists())
        self.assertTrue(TaskItem.objects.filter(pk=child.task_id, is_deleted=False).exists())

    def test_missing_source_attachment_does_not_block_title_body_copy(self):
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            first = self.make_node("第一项")
            second = self.make_node("附件已遗失")
            for node in (first, second):
                TaskAttachment.objects.create(task=node.task, file=SimpleUploadedFile("item.txt", b"file"),
                    original_name="item.txt", size=4, mime_type="text/plain", uploaded_by_user_id="admin-1")
            second.task.attachments.get().file.storage.delete(second.task.attachments.get().file.name)
            before_files = {p.relative_to(directory) for p in Path(directory).rglob("*") if p.is_file()}
            before_count = TaskItem.objects.count()
            response = self.transfer([first, second])
            copies = self.roots(response)
            self.assertEqual(TaskItem.objects.count(), before_count + 2)
            self.assertTrue(all(not copy.task.attachments.exists() for copy in copies))
            self.assertEqual({p.relative_to(directory) for p in Path(directory).rglob("*") if p.is_file()}, before_files)

    def test_copy_checks_source_before_workspace_lock_and_rejects_source_changed_during_copy(self):
        from .task_copy_files import PreparedCopyFiles
        with TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            source = self.make_node("锁外复制")
            TaskAttachment.objects.create(task=source.task, file=SimpleUploadedFile("item.txt", b"file"),
                original_name="item.txt", size=4, mime_type="text/plain", uploaded_by_user_id="admin-1")
            original_prepare = PreparedCopyFiles.prepare
            original_refresh = task_views._refresh_directory_mutation
            locked = False
            prepare_calls = []

            def refresh(*args, **kwargs):
                nonlocal locked
                locked = True
                return original_refresh(*args, **kwargs)

            def prepare(batch, task):
                prepare_calls.append(task.pk)
                self.assertFalse(locked, "source versions are checked before the workspace lock")
                original_prepare(batch, task)

            with patch.object(PreparedCopyFiles, "prepare", prepare), patch.object(task_views, "_refresh_directory_mutation", refresh):
                self.roots(self.transfer([source]))
            self.assertEqual(prepare_calls, [source.task_id])
            before_files = {p.relative_to(directory) for p in Path(directory).rglob("*") if p.is_file()}
            count = TaskItem.objects.count()
            source.refresh_from_db()

            def change_source(batch, task):
                original_prepare(batch, task)
                TaskItem.objects.filter(pk=task.pk).update(content="复制期间修改", version=task.version + 1)

            with patch.object(PreparedCopyFiles, "prepare", change_source):
                response = self.transfer([source])
            self.assertEqual(response.status_code, 409, response.content)
            self.assertEqual(self.payload(response)["code"], "TASK_COPY_SOURCE_CHANGED")
            self.assertEqual(TaskItem.objects.count(), count)
            self.assertEqual({p.relative_to(directory) for p in Path(directory).rglob("*") if p.is_file()}, before_files)

    def test_cross_view_reference_does_not_grant_content_visibility(self):
        visible = self.make_node("可看任务", owner_id="owner-1")
        hidden = self.make_node("不可看任务", owner_id="admin-1")
        before_count = TaskTreeNode.objects.count()
        response = self.transfer([visible, hidden], behavior="reference", treeScope="person", treeUserId="owner-1",
                                 identity={"user_id": "owner-1", "system_admin": False})
        self.assertEqual(response.status_code, 404, self.payload(response))
        self.assertEqual(TaskTreeNode.objects.count(), before_count)
        reference = self.roots(self.transfer([visible], behavior="reference", treeScope="person", treeUserId="owner-1",
                                            identity={"user_id": "owner-1", "system_admin": False}))[0]
        self.assertEqual(reference.task_id, visible.task_id)

    def test_same_task_at_separate_positions_is_hard_copied_per_occurrence(self):
        first = self.make_node("同一任务")
        second = TaskTreeNode.objects.create(task=first.task, tree_scope="company")
        copies = self.roots(self.transfer([first, second], all_levels=False))
        self.assertEqual(len({first.task_id, *(node.task_id for node in copies)}), 3)

    def test_repeat_reference_uses_returned_source_version_and_undo_preserves_original(self):
        label = self.label()
        task = self.make_node("共享", parent_node=label)
        response = self.transfer([label], behavior="reference")
        self.roots(response)
        label.version = self.payload(response)["sourceNodeVersions"][str(label.pk)]
        response = self.transfer([label], behavior="reference")
        copied_root = self.roots(response)[0]
        undo = task_views.undo_last_operation(self.request("post", "/undo", {"token": self.payload(response)["undo"]["token"]}))
        self.assertEqual(undo.status_code, 200, self.payload(undo))
        task.task.refresh_from_db()
        self.assertFalse(task.task.is_deleted)
        self.assertEqual(TaskTreeNode.objects.filter(task_id=task.task_id, is_deleted=False).count(), 2)
        self.assertTrue(TaskItem.objects.get(pk=copied_root.task_id).is_deleted)

    def test_copy_and_reference_require_target_write_permission(self):
        source = self.make_node("可看来源", owner_id="owner-1")
        count = TaskTreeNode.objects.count()
        for behavior in ("independent", "reference"):
            response = self.transfer([source], behavior=behavior, identity={"user_id": "owner-1", "system_admin": False})
            self.assertEqual(response.status_code, 403, self.payload(response))
            self.assertEqual(TaskTreeNode.objects.count(), count)

    def test_depth_limit_and_stale_sources_leave_no_partial_copy(self):
        parent = self.make_node("父任务")
        child = self.make_node("子任务", parent_node=parent)
        target = self.make_node("目标")
        before = (TaskItem.objects.count(), TaskTreeNode.objects.count())
        with patch("task_management_api.task_permissions.MAX_TASK_DEPTH", 2):
            for behavior in ("independent", "reference"):
                response = self.transfer([parent], behavior=behavior, parent=target)
                self.assertEqual(response.status_code, 400, self.payload(response))
                self.assertEqual(self.payload(response)["code"], "TASK_DEPTH_EXCEEDED")
                self.assertEqual((TaskItem.objects.count(), TaskTreeNode.objects.count()), before)
        TaskTreeNode.objects.filter(pk=child.pk).update(version=child.version + 1)
        response = self.transfer([parent, child], all_levels=False)
        self.assertEqual(response.status_code, 409, self.payload(response))
        self.assertEqual((TaskItem.objects.count(), TaskTreeNode.objects.count()), before)
