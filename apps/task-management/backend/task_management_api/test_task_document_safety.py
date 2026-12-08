"""Document-storage permission, malformed transport, and transaction boundaries."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import uuid
from unittest import skipUnless
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections, connection, connections
from django.test import RequestFactory, TestCase, TransactionTestCase, override_settings

from . import task_document as graph
from .models import TaskAttachment, TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskTreeNode, TaskWorkspace
from .task_document_service import execute
from .task_permissions import TaskDomainError


def actor(user="me", *, method="post", path="/api/task-management/task-maps/operations", data=None):
    req = getattr(RequestFactory(), method)(path, json.dumps(data or {}), content_type="application/json")
    req.auth_user_id = req.auth_actor_user_id = user
    req.auth_user_name = user
    req.auth_can_use_system_admin = False
    req._task_company_admin = False
    return req


class DocumentFixture:
    def setUp(self):
        super().setUp()
        self.workspace = TaskWorkspace.objects.create(key="default", owner_user_id="me", revision=1,
            document_storage_version=1)
        self.map = TaskMindMapDocument.objects.create(key="collection:me", kind="collection", scope="person",
            owner_user_id="me", document=graph.new_document())
        self.directory = ([], [{"userId": user, "name": user, "status": "active", "accountStatus": "enabled"}
            for user in ("me", "other")], 1)
        for name in ("_preflight_directory_mutation", "_refresh_directory_mutation", "_org_snapshot"):
            patcher = patch("task_management_api.task_views." + name, return_value=self.directory)
            patcher.start()
            self.addCleanup(patcher.stop)

    def command(self, **values):
        self.map.refresh_from_db()
        return {"operationId": str(uuid.uuid4()), "mapId": str(self.map.pk),
            "mapVersions": {str(self.map.pk): self.map.revision}, "orgRevision": 1, **values}

    def task(self, content="共享任务"):
        response = execute(actor(), self.command(action="create", type="task", task={"content": content}))
        self.map.refresh_from_db()
        return TaskItem.objects.get(pk=response["taskId"]), response["nodeIds"][0]


class TaskDocumentSafetyTests(DocumentFixture, TestCase):
    def test_malformed_native_copy_inputs_never_write_or_raise_server_error(self):
        task, node = self.task()
        base = self.command(action="copy", nodeIds=[node], taskVersions={str(task.pk): task.version})
        for changes in ({"mapId": "x"}, {"mapVersions": []}, {"taskVersions": []},
                {"nodeIds": [None]}, {"nodeIds": {}}, {"action": []}, {"type": []}, {"targetId": {}},
                {"targetId": ["root"]}, {"placement": []}):
            with self.subTest(changes=changes), self.assertRaises((TaskDomainError, graph.DocumentError)):
                execute(actor(), {**base, **changes})
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(TaskMindMapOperation.objects.count(), 1)
        self.map.refresh_from_db()
        self.assertEqual(self.map.revision, 1)

    def test_malformed_legacy_command_arguments_are_client_errors(self):
        task, node = self.task()
        position = f"map:{self.map.pk}:{node}"
        cases = [
            ("createTask", [[]]), ("createTask", [{"todoTimelineDate": "2026-11-19", "todoTimelineRevision": []}]),
            ("updateTask", [position, []]), ("moveTaskNode", [position, []]),
            ("referenceAcrossViews", [{"sources": True}]),
            ("referenceAcrossViews", [{"sources": [{"id": str(task.pk)}], "targetTimeline": [1]}]),
            ("moveTaskNode", [position, {"taskVersions": None}]),
            ("convertSelectedNodes", [[position], "label", []]),
            ("deleteTask", ["bad-id", {}]),
            ("deleteTask", [str(task.pk), []]),
            ("updateTask", ["map:" + "-" * 36 + ":node", {}]),
        ]
        for method, args in cases:
            with self.subTest(method=method, args=args), self.assertRaises(TaskDomainError):
                execute(actor(), {"operationId": str(uuid.uuid4()), "orgRevision": 1, "method": method,
                    "args": args, "context": {"mapVersions": {str(self.map.pk): self.map.revision}}})
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(TaskMindMapOperation.objects.count(), 1)

    def test_malformed_pool_payload_is_client_error_before_creating_pool(self):
        for changes in ({}, {"pool": []}, {"pool": {"poolVersion": True, "sources": []}},
                {"pool": {"poolVersion": 0, "sources": ["bad"]}},
                {"pool": {"poolVersion": 0, "sources": [], "targetTimeline": {"target": []}}}):
            with self.subTest(changes=changes), self.assertRaises(TaskDomainError):
                execute(actor(), self.command(action="pool-arrange", **changes))
        self.assertFalse(TaskMindMapDocument.objects.filter(kind="pool").exists())

    def test_original_delete_and_convert_require_actual_creator_even_for_admin(self):
        task, node = self.task()
        TaskItem.objects.filter(pk=task.pk).update(created_by_user_id="other")
        req = actor()
        req.auth_can_use_system_admin = req._task_company_admin = True
        for action in ("delete", "convert"):
            with self.subTest(action=action), self.assertRaises(TaskDomainError) as caught:
                execute(req, self.command(action=action, type="text", nodeIds=[node], taskVersions={str(task.pk): 1}))
            self.assertEqual(caught.exception.code, "TASK_DELETE_FORBIDDEN")
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)

    def test_reference_conversion_only_detaches_selected_position(self):
        task, node = self.task()
        reference = execute(actor(), self.command(action="create", type="reference", taskId=str(task.pk)))
        converted = execute(actor(), self.command(action="convert", type="text", nodeIds=reference["nodeIds"]))
        self.map.refresh_from_db()
        task.refresh_from_db()
        self.assertFalse(task.is_deleted)
        self.assertEqual(graph.index(self.map.document)[node]["type"], "task")
        self.assertEqual(graph.index(self.map.document)[reference["nodeIds"][0]]["text"], task.content)
        self.assertNotIn("deletedTaskIds", converted)

    def test_global_lifecycle_receipt_reports_deleted_content_and_removed_positions(self):
        task, node = self.task()
        reference = execute(actor(), self.command(action="create", type="reference", taskId=str(task.pk)))
        result = execute(actor(), self.command(action="delete", nodeIds=[node], taskVersions={str(task.pk): 1}))
        self.assertEqual(result["deletedTaskIds"], [str(task.pk)])
        self.assertEqual(result["removedNodeIds"], [f"map:{self.map.pk}:{node}"])
        self.map.refresh_from_db()
        self.assertEqual(graph.index(self.map.document)[reference["nodeIds"][0]]["type"], "text")

    def test_conversion_receipt_retires_content_without_removing_document_positions(self):
        task, node = self.task()
        result = execute(actor(), self.command(action="convert", type="text", nodeIds=[node], taskVersions={str(task.pk): 1}))
        self.assertEqual(result["deletedTaskIds"], [str(task.pk)])
        self.assertNotIn("removedNodeIds", result)

    def test_partial_company_positions_do_not_disclose_hidden_content(self):
        from .task_document_positions import prime
        task = TaskItem.objects.create(content="无权限的公司任务", source_scope="company", origin_scope="company",
            created_by_user_id="other")
        document = TaskMindMapDocument.objects.create(key="company", scope="company", task_ids=[str(task.pk)],
            document=graph.insert(graph.new_document("公司"), [{"id": "secret", "parentId": "", "type": "task",
                "taskId": str(task.pk)}], target_id="root"))
        TaskItem.objects.filter(pk=task.pk).update(original_document=document, original_document_node_id="secret")
        positions = prime(actor(), [task.pk], self.workspace)[str(task.pk)]
        self.assertEqual(positions["visible"], [])
        self.assertIsNone(positions["original"])

    def test_idempotent_response_rechecks_content_permission_and_clears_position_cache(self):
        from .task_document_views import operations
        task, node = self.task()
        body = self.command(action="reference", nodeIds=[node])
        result = execute(actor(), body)
        req = actor(data=body)
        req._task_document_positions = {str(task.pk): {"all": [], "visible": [], "original": {"nodeId": "stale"}}}
        response = operations(req)
        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.content)
        self.assertTrue(payload["replayed"])
        self.assertEqual(payload["tasks"][0]["originalPosition"]["nodeId"], f"map:{self.map.pk}:{node}")
        TaskItem.objects.filter(pk=task.pk).update(source_scope="person", source_user_id="other", assignee_user_id="")
        task.assignees.all().delete()
        response = operations(actor(data=body))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["tasks"], [])
        self.assertEqual(TaskMindMapOperation.objects.count(), 2)

    def test_undo_refuses_later_business_edit_and_other_actor(self):
        from .task_document_undo import undo
        task, node = self.task()
        result = execute(actor(), self.command(action="convert", type="text", nodeIds=[node], taskVersions={str(task.pk): 1}))
        with self.assertRaises(TaskDomainError) as caught:
            undo(actor("other"), {"token": result["undo"]["token"], "orgRevision": 1})
        self.assertEqual(caught.exception.code, "UNDO_FORBIDDEN")
        TaskItem.objects.filter(pk=task.pk).update(version=3)
        with self.assertRaises(TaskDomainError) as caught:
            undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        self.assertEqual(caught.exception.code, "UNDO_STATE_CONFLICT")

    def test_undo_creation_refuses_new_reference_in_another_map(self):
        from .task_document_undo import undo
        created = execute(actor(), self.command(action="create", type="task", task={"content": "后来被引用"}))
        memo = TaskMindMapDocument.objects.create(key="memo:me", kind="memo", scope="person", owner_user_id="me",
            document=graph.new_document("备忘录"))
        execute(actor(), {"operationId": str(uuid.uuid4()), "mapId": str(memo.pk),
            "mapVersions": {str(memo.pk): 0}, "orgRevision": 1, "action": "create", "type": "reference",
            "taskId": created["taskId"]})
        with self.assertRaises(TaskDomainError) as caught:
            undo(actor(), {"token": created["undo"]["token"], "orgRevision": 1})
        self.assertEqual(caught.exception.code, "UNDO_STATE_CONFLICT")
        self.assertFalse(TaskItem.objects.get(pk=created["taskId"]).is_deleted)

    def test_admin_cannot_create_in_missing_or_disabled_department_or_deleted_view(self):
        from .models import TaskDepartment, TaskUserView
        from .task_document_service import require_access
        req = actor()
        req.auth_can_use_system_admin = req._task_company_admin = True
        disabled = TaskDepartment.objects.create(name="停用", is_active=False)
        view = TaskUserView.objects.create(owner_user_id="me", name="删除视图", root_name="删除视图", is_deleted=True)
        documents = [
            TaskMindMapDocument(key="department:999999", scope="department", department_id=999999),
            TaskMindMapDocument(key=f"department:{disabled.pk}", scope="department", department=disabled),
            TaskMindMapDocument(key=f"view:{view.pk}", scope="person", view=view, owner_user_id="me"),
        ]
        for document in documents:
            with self.subTest(key=document.key), self.assertRaises(TaskDomainError):
                require_access(req, document, self.workspace, write=True)

    def test_attachment_copy_failure_rolls_back_files_and_task_records(self):
        task, node = self.task()
        with TemporaryDirectory(prefix="task-document-files-") as folder, override_settings(MEDIA_ROOT=folder):
            attachment = TaskAttachment.objects.create(task=task, original_name="note.txt", size=17,
                file=SimpleUploadedFile("note.txt", b"retained original"))
            original = attachment.file.name
            with patch("task_management_api.task_document_service._write", side_effect=graph.DocumentError("模拟提交失败")):
                with self.assertRaises(graph.DocumentError):
                    execute(actor(), self.command(action="copy", nodeIds=[node], taskVersions={str(task.pk): 1}))
            self.assertEqual(TaskItem.objects.count(), 1)
            self.assertEqual(TaskAttachment.objects.count(), 1)
            self.assertEqual({str(path.relative_to(folder)) for path in Path(folder).rglob("*") if path.is_file()}, {original})

    def test_business_edit_and_process_keep_document_authority(self):
        from .task_views import task_item, task_process_records
        task, node = self.task()
        before = deepcopy(self.map.document)
        edited = task_item(actor(method="patch", path=f"/api/task-management/tasks/{task.pk}",
            data={"version": task.version, "revision": 1, "orgRevision": 1, "content": "编辑业务内容"}), task.pk)
        self.assertEqual(edited.status_code, 200, edited.content)
        task.refresh_from_db()
        completed = task_process_records(actor(path=f"/api/task-management/tasks/{task.pk}/process-records",
            data={"version": task.version, "revision": 1, "orgRevision": 1, "action": "completed_directly",
                "expectedWorkflowStage": task.workflow_stage, "contentHtml": "<p>完成</p>"}), task.pk)
        self.assertEqual(completed.status_code, 201, completed.content)
        task.refresh_from_db()
        self.map.refresh_from_db()
        self.assertEqual(task.workflow_stage, "completed")
        self.assertEqual(task.content, "编辑业务内容")
        self.assertEqual(self.map.document, before)
        self.assertEqual(task.original_document_node_id, node)
        self.assertFalse(TaskTreeNode.objects.exists())

    def test_summaries_invalid_integer_ids_are_client_errors(self):
        from .task_document_views import summaries
        for identity in ("²", "٠١", "0", "9" * 100, str(2**63), "-1"):
            with self.subTest(identity=identity):
                response = summaries(actor(data={"taskIds": [identity]}))
                self.assertEqual(response.status_code, 400)

    def shared_map(self):
        from .models import TaskUserView, TaskUserViewPermission
        view = TaskUserView.objects.create(owner_user_id="other", name="共享图", root_name="共享图")
        TaskUserViewPermission.objects.create(view=view, scope_type="employee", target_id="me", permission_level="manage")
        document = TaskMindMapDocument.objects.create(key=f"view:{view.pk}", kind="tree", scope="person", owner_user_id="other",
            view=view, document=graph.new_document("共享图"))
        return view, document

    def test_shared_view_without_explicit_owner_reads_and_creates_in_real_owner_map(self):
        from .task_document_workspace import context_document, payload
        view, document = self.shared_map()
        result = payload(actor(), view="person", tree_view_id=view.pk)
        self.assertEqual(result["treeUserId"], "other")
        self.assertEqual([row["id"] for row in result["taskMapDocuments"]], [str(document.pk)])
        self.assertEqual(context_document(actor(), {"scope": "person", "viewId": view.pk}, self.workspace).pk, document.pk)
        execute(actor(), {"operationId": str(uuid.uuid4()), "method": "createTask", "orgRevision": 1,
            "args": [{"treeScope": "person", "treeViewId": str(view.pk), "displayType": "label", "content": "共享文字"}],
            "context": {"mapVersions": {str(document.pk): 0}}})
        document.refresh_from_db()
        self.assertEqual(document.document["nodes"][-1]["text"], "共享文字")
        self.assertEqual(document.owner_user_id, "other")
        with self.assertRaises(TaskDomainError):
            payload(actor(), view="person", tree_user_id="me", tree_view_id=view.pk)

    def test_others_view_only_returns_targeted_tasks_and_ancestor_path(self):
        from .task_document_workspace import payload
        view, document = self.shared_map()
        received = TaskItem.objects.create(content="交给我", created_by_user_id="other", origin_scope="person",
            origin_user_id="other", source_scope="person", source_user_id="other", source_view=view,
            assignee_user_id="me")
        unrelated = TaskItem.objects.create(content="共享但未交给我", created_by_user_id="other", origin_scope="person",
            origin_user_id="other", source_scope="person", source_user_id="other", source_view=view, assignee_user_id="other")
        document.document = graph.insert(document.document, [
            {"id": "path", "parentId": "", "type": "text", "text": "父路径"},
            {"id": "received", "parentId": "path", "type": "reference", "taskId": str(received.pk)},
            {"id": "unrelated", "parentId": "", "type": "reference", "taskId": str(unrelated.pk)},
            {"id": "unrelated-text", "parentId": "", "type": "text", "text": "旁支"}], target_id="root")
        document.task_ids = graph.task_ids(document.document)
        document.save()
        self.task("自己的任务不混入他人")
        result = payload(actor(), view="others")
        self.assertEqual([row["id"] for row in result["tasks"]], [str(received.pk)])
        self.assertEqual(len(result["taskMapDocuments"]), 1)
        projected = result["taskMapDocuments"][0]
        self.assertEqual(projected["projectionScope"], "others")
        self.assertEqual({row["id"] for row in projected["document"]["nodes"]}, {"root", "path", "received"})
        self.assertFalse(projected["canManage"])
        self.assertFalse(projected["nodeCapabilities"]["received"]["canMoveNode"])

    def test_all_view_keeps_visible_business_tasks_without_exposing_pool_document(self):
        from .task_document_workspace import payload
        task, _ = self.task()
        pool = TaskMindMapDocument.objects.create(key="pool:me", kind="pool", scope="person", owner_user_id="me",
            document=graph.new_document("任务池"))
        result = payload(actor(), view="all")
        self.assertIn(str(task.pk), {row["id"] for row in result["tasks"]})
        self.assertNotIn(str(pool.pk), {row["id"] for row in result["taskMapDocuments"]})

    def test_selected_department_keeps_company_target_projection_without_other_company_tasks(self):
        from .models import TaskDepartment, TaskRecipient
        from .task_document_workspace import payload
        department = TaskDepartment.objects.create(name="业务部门", auth_department_id=123, directory_source="dingtalk", is_selectable=True)
        received = TaskItem.objects.create(content="公司交办本部门", source_scope="company", origin_scope="company", created_by_user_id="me")
        other = TaskItem.objects.create(content="公司其他任务", source_scope="company", origin_scope="company", created_by_user_id="me")
        TaskRecipient.objects.create(task=received, recipient_type="department", department=department, target_id=str(department.pk))
        company = TaskMindMapDocument.objects.create(key="company", scope="company", document=graph.insert(graph.new_document("公司"), [
            {"id": "received", "parentId": "", "type": "reference", "taskId": str(received.pk)},
            {"id": "other", "parentId": "", "type": "reference", "taskId": str(other.pk)}], target_id="root"))
        company.task_ids = graph.task_ids(company.document)
        company.save()
        req = actor()
        req.auth_can_use_system_admin = req._task_company_admin = True
        result = payload(req, view="department", department_id=department.pk)
        self.assertEqual([row["id"] for row in result["tasks"]], [str(received.pk)])
        projected = next(row for row in result["taskMapDocuments"] if row["scope"] == "company")
        self.assertEqual(projected["projectionScope"], "department")
        self.assertEqual({row["id"] for row in projected["document"]["nodes"]}, {"root", "received"})
        self.assertFalse(projected["canManage"])


@skipUnless(connection.vendor == "postgresql", "PostgreSQL row-lock verification")
class TaskDocumentConcurrencyTests(DocumentFixture, TransactionTestCase):
    def simultaneous(self, payloads):
        barrier = Barrier(len(payloads))
        def run(body):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                try:
                    return execute(actor(), body)
                except TaskDomainError as exc:
                    return {"error": exc.code}
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=len(payloads)) as executor:
            return list(executor.map(run, payloads))

    def test_simultaneous_same_operation_commits_once(self):
        body = self.command(action="create", type="text", text="只提交一次")
        results = self.simultaneous([body, body])
        self.assertEqual(sum(bool(row.get("replayed")) for row in results), 1)
        self.assertTrue(all(row.get("ok") for row in results), results)
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 2)
        self.assertEqual(TaskMindMapOperation.objects.count(), 1)

    def test_simultaneous_different_operations_cannot_overwrite_stale_document(self):
        first = self.command(action="create", type="text", text="保留一项")
        second = {**first, "operationId": str(uuid.uuid4()), "text": "另一个客户端"}
        results = self.simultaneous([first, second])
        self.assertEqual(sum(bool(row.get("ok")) for row in results), 1, results)
        self.assertIn({"error": "MAP_REVISION_CONFLICT"}, results)
        self.map.refresh_from_db()
        self.assertEqual(len(self.map.document["nodes"]), 2)
        self.assertEqual(TaskMindMapOperation.objects.count(), 1)
