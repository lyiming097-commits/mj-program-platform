"""Automatic title detachment must not publish formerly protected content."""
from unittest import skipUnless
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from . import task_document as graph
from .models import (TaskAssignee, TaskCompanyTreePermission, TaskDepartment, TaskDepartmentMember,
    TaskDepartmentTreePermission, TaskItem, TaskMindMapDocument, TaskUserView, TaskUserViewPermission)
from .task_document_service import execute
from .task_document_undo import undo
from .task_document_views import projection
from .test_task_document_safety import DocumentFixture, actor


class TaskDocumentConversionPrivacyTests(DocumentFixture, TestCase):
    def attach(self, task, *, owner="other", scope="person", view=None, department=None):
        return TaskMindMapDocument.objects.create(key=(f"view:{view.pk}" if view else
            f"department:{department.pk}" if department else f"memo:{owner}"),
            kind="tree" if view or department or scope == "company" else "memo", scope=scope,
            owner_user_id=owner if scope == "person" else "", view=view, department=department,
            task_ids=[str(task.pk)], document=graph.insert(graph.new_document(), [
                {"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk)},
                {"id": "child", "parentId": "ref", "type": "text", "text": "保留下级"},
            ], target_id="root"))

    def convert(self, task, original):
        return execute(actor(), self.command(action="convert", nodeIds=[original], type="text",
            taskVersions={str(task.pk): task.version}))

    def title(self, document):
        document.refresh_from_db()
        rows = graph.index(document.document)
        self.assertEqual(rows["ref"]["type"], "text")
        self.assertEqual(rows["child"]["parentId"], "ref")
        self.assertNotIn("taskId", rows["ref"])
        return rows["ref"]["text"]

    def test_revoked_private_reference_is_blank_and_undo_restores_hidden_reference(self):
        task, original = self.task("受保护标题")
        other = self.attach(task)
        self.assertEqual(len(projection(actor("other"), other, self.workspace)["tasks"]), 0)
        result = self.convert(task, original)
        self.assertEqual(self.title(other), "")
        self.map.refresh_from_db()
        self.assertEqual(graph.index(self.map.document)[original]["text"], "受保护标题")
        undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
        other.refresh_from_db()
        self.assertEqual(graph.index(other.document)["ref"]["type"], "reference")
        restored = projection(actor("other"), other, self.workspace)
        self.assertEqual(restored["tasks"], [])
        self.assertNotIn("受保护标题", str(restored))

    def test_current_assignee_private_reference_keeps_independent_title(self):
        task, original = self.task("仍有权限")
        task.assignees.all().delete()
        TaskAssignee.objects.create(task=task, user_id="other", user_name="other")
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="other")
        other = self.attach(task)
        self.convert(task, original)
        self.assertEqual(self.title(other), "仍有权限")

    def test_shared_view_with_an_unauthorized_text_reader_does_not_publish_title(self):
        task, original = self.task("不可扩散")
        view = TaskUserView.objects.create(owner_user_id="me", name="共享", key="")
        TaskUserViewPermission.objects.create(view=view, scope_type="employee", target_id="other", permission_level="view")
        shared = self.attach(task, owner="me", view=view)
        self.convert(task, original)
        self.assertEqual(self.title(shared), "")

    def test_shared_view_whose_readers_are_authorized_keeps_title(self):
        task, original = self.task("允许共享")
        task.assignees.all().delete()
        TaskAssignee.objects.create(task=task, user_id="other", user_name="other")
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="other")
        view = TaskUserView.objects.create(owner_user_id="me", name="共享", key="")
        TaskUserViewPermission.objects.create(view=view, scope_type="employee", target_id="other", permission_level="view")
        shared = self.attach(task, owner="me", view=view)
        self.convert(task, original)
        self.assertEqual(self.title(shared), "允许共享")

    def test_company_partial_task_readers_do_not_count_as_text_readers(self):
        task, original = self.task("公司授权给我的文字")
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="me", permission_level="view")
        company = self.attach(task, scope="company")
        self.convert(task, original)
        self.assertEqual(self.title(company), "公司授权给我的文字")

    def test_department_default_members_and_exclusions_define_text_readers(self):
        task, original = self.task("部门受限标题")
        department = TaskDepartment.objects.create(name="研发", directory_source="dingtalk", auth_department_id=42, is_selectable=True)
        for user in ("me", "other"):
            TaskDepartmentMember.objects.create(department=department, user_id=user, user_name=user)
        department_doc = self.attach(task, scope="department", department=department)
        self.convert(task, original)
        self.assertEqual(self.title(department_doc), "")

    def test_department_excluded_member_does_not_force_blank_title(self):
        task, original = self.task("剩余成员有权限")
        department = TaskDepartment.objects.create(name="研发", directory_source="dingtalk", auth_department_id=42, is_selectable=True)
        for user in ("me", "other"):
            TaskDepartmentMember.objects.create(department=department, user_id=user, user_name=user)
        TaskDepartmentTreePermission.objects.create(department=department, scope_type="excludedEmployee",
            target_id="other", permission_level="view")
        department_doc = self.attach(task, scope="department", department=department)
        self.convert(task, original)
        self.assertEqual(self.title(department_doc), "剩余成员有权限")

    def test_explicit_reference_conversion_keeps_authorized_export_behavior(self):
        task, _ = self.task("主动转文本")
        view = TaskUserView.objects.create(owner_user_id="me", name="共享", key="")
        TaskUserViewPermission.objects.create(view=view, scope_type="employee", target_id="other", permission_level="view")
        shared = self.attach(task, owner="me", view=view)
        execute(actor(), {**self.command(action="convert", nodeIds=["ref"], type="text"),
            "mapId": str(shared.pk), "mapVersions": {str(shared.pk): 0}})
        self.assertEqual(self.title(shared), "主动转文本")
        self.assertFalse(TaskItem.objects.get(pk=task.pk).is_deleted)

    def test_admin_actor_does_not_grant_title_to_unauthorized_map_owner(self):
        task, original = self.task("管理员不能代替他人的权限")
        other = self.attach(task)
        request = actor()
        request.auth_actor_user_id = "platform-admin"
        request.auth_can_use_system_admin = request._task_company_admin = True
        execute(request, self.command(action="convert", nodeIds=[original], type="text",
            taskVersions={str(task.pk): task.version}))
        self.assertEqual(self.title(other), "")

    def test_batch_audience_query_count_does_not_grow_per_map_or_reader(self):
        from .task_document_conversion import AutomaticTextTitles
        task, _ = self.task("批量权限")
        task = TaskItem.objects.prefetch_related("assignees").get(pk=task.pk)
        views = [TaskUserView.objects.create(owner_user_id="me", name=f"共享{number}", key="") for number in range(12)]
        TaskUserViewPermission.objects.bulk_create([TaskUserViewPermission(view=view,
            scope_type="employee", target_id=f"member-{number}", permission_level="view")
            for view in views for number in range(30)])
        documents = [TaskMindMapDocument(scope="person", owner_user_id="me", view=view) for view in views]
        counts = []
        with patch("task_management_api.task_permissions._assigned_app_admin", side_effect=AssertionError("no per-user Auth")):
            for subset in (documents[:1], documents):
                with CaptureQueriesContext(connection) as captured:
                    policy = AutomaticTextTitles(actor(), subset, [task])
                    for document in subset:
                        self.assertEqual(policy.title(document, task), "")
                counts.append(len(captured))
        self.assertEqual(counts[0], counts[1])
        self.assertLessEqual(counts[1], 6)

    @skipUnless(connection.vendor == "postgresql", "JSONB lock scope requires PostgreSQL")
    def test_global_delete_and_conversion_lock_only_relevant_maps_and_undo(self):
        task, original = self.task("只更新相关文档")
        reference = self.attach(task, owner="me")
        unrelated = [TaskMindMapDocument.objects.create(key=f"unused:{number}", kind="memo", scope="person",
            owner_user_id="me", document=graph.new_document(f"不相关{number}")) for number in range(20)]
        for action in ("delete", "convert"):
            with self.subTest(action=action):
                task.refresh_from_db()
                # Automatic self-acceptance also creates real daily positions.
                # Every occurrence participates; the unrelated documents do not.
                related_count = sum(any(row.get("taskId") == str(task.pk)
                    for row in document["nodes"]) for document in
                    TaskMindMapDocument.objects.filter(deleted_at=None).values_list("document", flat=True))
                locked_counts = []

                def capture_lock_rows(execute_sql, sql, params, many, context):
                    result = execute_sql(sql, params, many, context)
                    if sql.lstrip().startswith("SELECT") and '"task_mindmap_documents"' in sql and "FOR UPDATE" in sql:
                        locked_counts.append(context["cursor"].rowcount)
                    return result

                with connection.execute_wrapper(capture_lock_rows):
                    result = execute(actor(), self.command(action=action, nodeIds=[original], type="text",
                        taskVersions={str(task.pk): task.version}))
                reference.refresh_from_db()
                self.assertEqual(self.title(reference), task.content)
                undo(actor(), {"token": result["undo"]["token"], "orgRevision": 1})
                task.refresh_from_db()
                self.assertFalse(task.is_deleted)
                reference.refresh_from_db()
                self.assertEqual(graph.index(reference.document)["ref"]["type"], "reference")
                self.assertEqual(graph.index(reference.document)["child"]["parentId"], "ref")
                self.assertGreaterEqual(related_count, 2)
                self.assertIn(related_count, locked_counts)
                self.assertLessEqual(max(locked_counts), related_count)
        self.assertFalse(TaskMindMapDocument.objects.filter(pk__in=[doc.pk for doc in unrelated]).exclude(revision=0).exists())
