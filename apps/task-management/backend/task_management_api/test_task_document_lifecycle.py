"""Document-backed custom view lifecycle through the public endpoint hooks."""
import json
from copy import deepcopy
from datetime import date
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from . import task_document as graph, task_views as api, view_deletion
from .models import (TaskAssignee, TaskHistoryLog, TaskItem, TaskMindMapDocument, TaskPersonalArchive,
    TaskTreeNode, TaskUserView, TaskWorkspace)
from .task_permissions import TaskDomainError


class TaskDocumentLifecycleTests(TestCase):
    def setUp(self):
        self.workspace = TaskWorkspace.objects.create(key="default", owner_user_id="me", revision=1,
            document_storage_version=1)
        self.view = TaskUserView.objects.create(owner_user_id="me", name="我的项目", root_name="原根标题")
        self.other_view = TaskUserView.objects.create(owner_user_id="other", name="其他项目")
        self.document = TaskMindMapDocument.objects.create(key=f"view:{self.view.pk}", scope="person",
            owner_user_id="me", view=self.view, document=graph.new_document(self.view.root_name))
        self.other_document = TaskMindMapDocument.objects.create(key=f"view:{self.other_view.pk}", scope="person",
            owner_user_id="other", view=self.other_view, document=graph.new_document(self.other_view.root_name))
        self.directory = ([], [{"userId": user, "name": user, "status": "active", "accountStatus": "enabled"}
            for user in ("me", "other")], 1)
        for name in ("_preflight_directory_mutation", "_refresh_directory_mutation", "_org_snapshot"):
            patcher = patch("task_management_api.task_views." + name, return_value=self.directory)
            patcher.start()
            self.addCleanup(patcher.stop)

    def request(self, method="get", body=None, user="me"):
        req = getattr(RequestFactory(), method)(f"/api/task-management/views/{self.view.pk}",
            data=json.dumps(body or {}) if method != "get" else {}, content_type="application/json")
        req.auth_user_id = req.auth_actor_user_id = user
        req.auth_user_name = user
        req.auth_can_use_system_admin = False
        req._task_company_admin = False
        return req

    def append(self, document, nodes, target="root"):
        document.document = graph.insert(document.document, nodes, target_id=target)
        document.task_ids = graph.task_ids(document.document)
        document.revision += 1
        document.save(update_fields=["document", "task_ids", "revision"])

    def task(self, *, document=None, view=None, text="源任务", user="me", node_id="original"):
        document, view = document or self.document, view or self.view
        task = TaskItem.objects.create(content=text, created_by_user_id=user, origin_scope="person",
            origin_user_id=user, source_scope="person", source_user_id=user, source_view=view,
            original_document=document, original_document_node_id=node_id)
        self.append(document, [{"id": node_id, "parentId": "", "type": "task", "taskId": str(task.pk)}])
        return task

    def preview(self):
        response = view_deletion.view_deletion_preview(self.request(), self.view.pk)
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)

    def delete(self, preview=None):
        preview = preview or self.preview()
        return api.user_view_item(self.request("delete", {"confirmContent": True,
            "previewDigest": preview["previewDigest"], "revision": preview["revision"],
            "orgRevision": preview["orgRevision"]}), self.view.pk)

    def test_root_rename_updates_document_and_versions_without_touching_descendants(self):
        task = self.task()
        self.append(self.document, [{"id": "note", "parentId": "", "type": "text", "text": "笔记"}], "original")
        before = deepcopy(self.document.document["nodes"][1:])
        old_revision = self.document.revision
        response = api.user_view_item(self.request("patch", {"rootName": "新根标题"}), self.view.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.document.refresh_from_db()
        self.view.refresh_from_db()
        self.workspace.refresh_from_db()
        self.assertEqual(self.view.root_name, "新根标题")
        self.assertEqual(self.document.document["nodes"][0]["text"], "新根标题")
        self.assertEqual(self.document.document["nodes"][1:], before)
        self.assertEqual(self.document.revision, old_revision + 1)
        self.assertEqual(json.loads(response.content)["mapVersions"][str(self.document.pk)], self.document.revision)
        self.assertEqual(self.workspace.revision, 2)
        task.refresh_from_db()
        self.assertEqual(task.version, 1)
        self.assertFalse(TaskTreeNode.objects.exists())

    def test_preview_counts_positions_and_redacts_inaccessible_external_titles(self):
        task = self.task()
        external = self.task(document=self.other_document, view=self.other_view, text="不可泄露的标题", user="other")
        self.append(self.document, [{"id": "ref1", "parentId": "", "type": "reference", "taskId": str(external.pk)},
            {"id": "ref2", "parentId": "", "type": "reference", "taskId": str(external.pk)},
            {"id": "note", "parentId": "", "type": "text", "text": "本图文本"}])
        self.append(self.other_document, [{"id": "source-ref", "parentId": "", "type": "reference", "taskId": str(task.pk)}])
        before = self.document.revision
        preview = self.preview()
        self.assertEqual(preview["counts"], {"tasks": 1, "labels": 1, "externalTasks": 1,
            "externalPositions": 2, "otherPositions": 1, "localNodes": 4})
        self.assertEqual(preview["externalReferences"][0]["title"], "无权查看的引用任务")
        self.assertNotIn("不可泄露", str(preview))
        self.document.refresh_from_db()
        self.assertEqual(self.document.revision, before)
        self.assertFalse(TaskHistoryLog.objects.exists())

    def test_preview_blocks_foreign_original_without_miscounting_it_as_a_reference(self):
        foreign = self.task(document=self.document, view=self.other_view, user="other",
            text="不可泄露的外来本体", node_id="foreign-original")
        self.append(self.document, [{"id": "foreign-ref", "parentId": "", "type": "reference",
            "taskId": str(foreign.pk)}])
        before = deepcopy(self.document.document)
        preview = self.preview()
        self.assertFalse(preview["canDelete"])
        self.assertEqual(preview["blockingOriginalCount"], 1)
        self.assertEqual(preview["blockingOriginals"], [{"id": str(foreign.pk),
            "title": "无权查看的任务本体", "positionCount": 1}])
        self.assertIn("1 个来自其他视图的任务本体", preview["blockedReason"])
        self.assertEqual(preview["counts"]["tasks"], 0)
        self.assertEqual(preview["counts"]["externalTasks"], 1)
        self.assertEqual(preview["counts"]["externalPositions"], 1)
        self.assertNotIn(foreign.content, str(preview))
        self.document.refresh_from_db()
        self.assertEqual(self.document.document, before)
        self.assertFalse(TaskHistoryLog.objects.exists())

    def test_confirm_cannot_bypass_foreign_original_guard_and_preserves_all_state(self):
        source = self.task()
        foreign = self.task(document=self.document, view=self.other_view, user="other",
            node_id="foreign-original")
        self.append(self.other_document, [{"id": "source-ref", "parentId": "", "type": "reference",
            "taskId": str(source.pk)}, {"id": "foreign-ref", "parentId": "", "type": "reference",
            "taskId": str(foreign.pk)}])
        TaskPersonalArchive.objects.create(owner_user_id="me", records=[
            {"id": "history", "taskId": str(source.pk), "snapshot": {"content": "历史记录"}}])
        preview = self.preview()
        models = (TaskMindMapDocument, TaskItem, TaskUserView, TaskWorkspace, TaskPersonalArchive, TaskHistoryLog)
        before = [list(model.objects.order_by("pk").values()) for model in models]
        with patch("task_management_api.task_document_lifecycle._write") as write:
            response = api.user_view_item(self.request("delete", {"confirmContent": True,
                "previewDigest": preview["previewDigest"], "revision": preview["revision"],
                "orgRevision": preview["orgRevision"], "canDelete": True,
                "blockingOriginals": [], "blockingOriginalCount": 0}), self.view.pk)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)["code"], "VIEW_DELETE_FOREIGN_ORIGINALS")
        write.assert_not_called()
        self.assertEqual([list(model.objects.order_by("pk").values()) for model in models], before)

    def test_foreign_original_added_after_preview_invalidates_delete_digest(self):
        self.task()
        preview = self.preview()
        self.assertTrue(preview["canDelete"])
        self.assertEqual(preview["blockingOriginals"], [])
        self.task(document=self.document, view=self.other_view, user="other", node_id="foreign-original")
        response = self.delete(preview)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)["code"], "VIEW_DELETE_PREVIEW_CHANGED")
        self.assertFalse(self.preview()["canDelete"])

    def test_source_original_outside_deleted_view_still_retires_and_detaches_references(self):
        task = self.task(document=self.other_document, view=self.view, text="已移出的源任务")
        self.append(self.document, [{"id": "local-reference", "parentId": "", "type": "reference",
            "taskId": str(task.pk)}])
        self.append(self.other_document, [{"id": "remaining-reference", "parentId": "", "type": "reference",
            "taskId": str(task.pk)}, {"id": "child-note", "parentId": "remaining-reference",
            "type": "text", "text": "引用的下级"}])
        preview = self.preview()
        self.assertTrue(preview["canDelete"])
        response = self.delete(preview)
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.other_document.refresh_from_db()
        self.assertTrue(task.is_deleted)
        self.assertIsNone(task.original_document_id)
        rows = graph.index(self.other_document.document)
        self.assertNotIn("original", rows)
        self.assertEqual(rows["remaining-reference"]["type"], "text")
        self.assertEqual(rows["child-note"]["parentId"], "remaining-reference")

    def test_deleting_source_view_can_retire_task_with_last_accepted_receiver_reference(self):
        task = self.task()
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="other", acceptance_state="accepted")
        TaskAssignee.objects.create(task=task, user_id="other", user_name="other")
        receiver = TaskMindMapDocument.objects.create(key="memo:other", kind="memo", scope="person",
            owner_user_id="other", document=graph.new_document())
        self.append(receiver, [{"id": "accepted-ref", "parentId": "", "type": "reference", "taskId": str(task.pk)}])
        response = self.delete()
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        receiver.refresh_from_db()
        self.assertTrue(task.is_deleted)
        self.assertEqual(graph.index(receiver.document)["accepted-ref"]["type"], "text")
        self.assertEqual(graph.index(receiver.document)["accepted-ref"]["text"], "源任务")

    def test_empty_view_can_still_be_deleted_without_content_confirmation(self):
        preview = self.preview()
        self.assertTrue(preview["canDelete"])
        response = api.user_view_item(self.request("delete"), self.view.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.view.refresh_from_db()
        self.assertTrue(self.view.is_deleted)

    def test_delete_detaches_source_references_preserves_foreign_descendants_and_archives(self):
        task = self.task()
        external = self.task(document=self.other_document, view=self.other_view, user="other", text="外部任务")
        self.append(self.document, [{"id": "external", "parentId": "", "type": "reference", "taskId": str(external.pk)}], "original")
        for kind in ("daily", "memo", "pool"):
            doc = TaskMindMapDocument.objects.create(key=f"{kind}:other", kind=kind, scope="person",
                owner_user_id="other", effective_date=date(2026, 11, 19) if kind == "daily" else None,
                document=graph.new_document())
            self.append(doc, [{"id": "source-ref", "parentId": "", "type": "reference", "taskId": str(task.pk)},
                {"id": "foreign-ref", "parentId": "source-ref", "type": "reference", "taskId": str(external.pk)},
                {"id": "note", "parentId": "source-ref", "type": "text", "text": "保留文本"}])
        self.append(self.other_document, [{"id": "source-ref", "parentId": "", "type": "reference", "taskId": str(task.pk)},
            {"id": "note", "parentId": "source-ref", "type": "text", "text": "保留文本"}])
        archive = TaskPersonalArchive.objects.create(owner_user_id="me", records=[
            {"id": "history", "taskId": str(task.pk), "snapshot": {"content": "历史记录"}},
        ])
        archive_before = TaskPersonalArchive.objects.values().get(pk=archive.pk)
        response = self.delete()
        self.assertEqual(response.status_code, 200, response.content)
        self.view.refresh_from_db()
        task.refresh_from_db()
        external.refresh_from_db()
        self.document.refresh_from_db()
        self.assertTrue(self.view.is_deleted)
        self.assertTrue(task.is_deleted)
        self.assertIsNone(task.original_document_id)
        self.assertIsNotNone(self.document.deleted_at)
        self.assertEqual(len(self.document.document["nodes"]), 1)
        self.assertFalse(external.is_deleted)
        self.assertEqual(external.original_document_id, self.other_document.pk)
        for doc in TaskMindMapDocument.objects.filter(deleted_at=None):
            rows = graph.index(doc.document)
            self.assertNotIn(str(task.pk), graph.task_ids(doc.document))
            self.assertEqual(rows["source-ref"]["type"], "text")
            self.assertEqual(rows["source-ref"]["text"], "", "deletion must not republish an unauthorized title")
            self.assertEqual(rows["note"]["parentId"], "source-ref")
            if "foreign-ref" in rows:
                self.assertEqual(rows["foreign-ref"]["parentId"], "source-ref")
        self.assertEqual(TaskPersonalArchive.objects.values().get(pk=archive.pk), archive_before)
        self.assertEqual(TaskHistoryLog.objects.filter(action="view_source_deleted").count(), 1)

    def test_changed_remote_reference_rejects_old_preview(self):
        task = self.task()
        preview = self.preview()
        self.append(self.other_document, [{"id": "new-ref", "parentId": "", "type": "reference", "taskId": str(task.pk)}])
        response = self.delete(preview)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)["code"], "VIEW_DELETE_PREVIEW_CHANGED")
        task.refresh_from_db()
        self.view.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertFalse(self.view.is_deleted)

    def test_final_view_delete_failure_rolls_back_every_document_and_task(self):
        task = self.task()
        preview = self.preview()
        before = deepcopy(self.document.document)
        with patch.object(TaskUserView, "save", side_effect=TaskDomainError("最终删除失败", code="SIMULATED", status=409)):
            response = self.delete(preview)
        self.assertEqual(response.status_code, 409, response.content)
        task.refresh_from_db()
        self.document.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertIsNone(self.document.deleted_at)
        self.assertEqual(self.document.document, before)
        self.assertFalse(TaskHistoryLog.objects.exists())

    def test_non_owner_cannot_preview_or_rename_custom_document(self):
        self.task()
        preview = view_deletion.view_deletion_preview(self.request(user="other"), self.view.pk)
        rename = api.user_view_item(self.request("patch", {"rootName": "不允许"}, user="other"), self.view.pk)
        self.assertEqual(preview.status_code, 404)
        self.assertEqual(rename.status_code, 404)

    def test_final_guard_rejects_uncleared_document_even_with_no_source_tasks(self):
        external = self.task(document=self.other_document, view=self.other_view, user="other")
        self.append(self.document, [{"id": "external", "parentId": "", "type": "reference", "taskId": str(external.pk)}])
        preview = self.preview()
        with patch("task_management_api.task_document_lifecycle.clear_view"):
            response = self.delete(preview)
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(json.loads(response.content)["code"], "VIEW_NOT_EMPTY")
        self.view.refresh_from_db()
        self.document.refresh_from_db()
        self.assertFalse(self.view.is_deleted)
        self.assertIsNone(self.document.deleted_at)

    def test_root_rename_rechecks_view_after_waiting_for_workspace_lock(self):
        from django.db import transaction
        from .task_document_lifecycle import rename_root
        stale_view = TaskUserView.objects.get(pk=self.view.pk)
        TaskUserView.objects.filter(pk=self.view.pk).update(is_deleted=True)
        stale_view.root_name = "过期更新"
        with transaction.atomic(), self.assertRaises(TaskDomainError) as caught:
            rename_root(self.request("patch"), stale_view)
        self.assertEqual(caught.exception.code, "VIEW_NOT_FOUND")
        self.document.refresh_from_db()
        self.assertEqual(self.document.document["nodes"][0]["text"], "原根标题")
