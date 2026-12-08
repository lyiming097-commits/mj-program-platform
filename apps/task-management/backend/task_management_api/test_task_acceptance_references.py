"""Recipient safety applies to every document mutation, including inverse writes."""
from copy import deepcopy
from datetime import timedelta
import json
import uuid
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from . import task_document as graph, task_views as api
from .models import (TaskAssignee, TaskCompanyTreePermission, TaskDepartment, TaskDepartmentMember,
    TaskItem, TaskMindMapDocument, TaskMindMapOperation, TaskUserView)
from .task_acceptance_references import assignment_snapshot, detach_reassigned_references
from .task_document_daily import carry
from .task_document_service import _write, execute
from .task_document_undo import undo
from .task_document_views import projection
from .task_permissions import TaskDomainError
from .test_task_document_safety import DocumentFixture, actor


class TaskAcceptanceReferenceTests(DocumentFixture, TestCase):
    def assigned(self, *, owner="other", accepted=True):
        task, original = self.task("原来的标题")
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id=owner,
            acceptance_state="accepted" if accepted else "pending_acceptance", detail_html="<p>机密正文</p>", detail_text="机密正文")
        TaskAssignee.objects.filter(task=task).delete()
        TaskAssignee.objects.create(task=task, user_id=owner, user_name=owner)
        task.refresh_from_db()
        return task, original

    def receiver(self, task, *, kind="collection", owner="other", view=None, duplicate=False):
        rows = [{"id": "group", "parentId": "root", "type": "text", "text": "自己的分类"},
            {"id": "ref", "parentId": "group", "type": "reference", "taskId": str(task.pk),
                "meta": {"rolledFromDate": "2026-01-01"}},
            {"id": "child", "parentId": "ref", "type": "text", "text": "自己的备注"}]
        if duplicate:
            rows.append({"id": "ref2", "parentId": "root", "type": "reference", "taskId": str(task.pk)})
        day = timezone.localdate() if kind == "daily" else None
        return TaskMindMapDocument.objects.create(key=f"{kind}:{owner}:{uuid.uuid4()}", kind=kind,
            scope="person", owner_user_id=owner, view=view, effective_date=day,
            task_ids=[str(task.pk)], document=graph.insert(graph.new_document(), rows, target_id="root"))

    def command_for(self, document, **values):
        document.refresh_from_db()
        return {"operationId": str(uuid.uuid4()), "mapId": str(document.pk),
            "mapVersions": {str(document.pk): document.revision}, "orgRevision": 1, **values}

    def assert_protected(self, action):
        with self.assertRaises(TaskDomainError) as caught:
            action()
        self.assertEqual(caught.exception.code, "ACCEPTED_TASK_REFERENCE_REQUIRED")

    def test_delete_parent_convert_remove_and_raw_replacement_cannot_remove_last_reference(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        before = deepcopy(document.document)
        for changes in ({"action": "remove", "nodeIds": ["ref"]},
                {"action": "delete", "nodeIds": ["ref"]},
                {"action": "delete", "nodeIds": ["group", "ref", "child"]},
                {"action": "convert", "nodeIds": ["ref"], "type": "text"}):
            with self.subTest(changes=changes):
                self.assert_protected(lambda: execute(actor("other"), self.command_for(document, **changes)))
                document.refresh_from_db()
                self.assertEqual(document.document, before)
        self.assert_protected(lambda: _write(document, graph.new_document(), "other"))

    def test_duplicate_can_be_removed_but_pool_and_custom_views_do_not_replace_last_plan_reference(self):
        task, _ = self.assigned()
        document = self.receiver(task, duplicate=True)
        execute(actor("other"), self.command_for(document, action="remove", nodeIds=["ref2"]))
        self.receiver(task, kind="pool")
        self.receiver(task, kind="memo")
        past = self.receiver(task, kind="daily")
        past.effective_date = timezone.localdate() - timedelta(days=1)
        past.save(update_fields=["effective_date"])
        view = TaskUserView.objects.create(owner_user_id="other", key="", name="自己的视图")
        self.receiver(task, kind="tree", view=view)
        self.assert_protected(lambda: execute(actor("other"), self.command_for(document, action="remove", nodeIds=["ref"])))

    def test_unaccepted_task_reference_can_be_removed(self):
        task, _ = self.assigned(accepted=False)
        document = self.receiver(task)
        execute(actor("other"), self.command_for(document, action="remove", nodeIds=["ref"]))
        document.refresh_from_db()
        self.assertNotIn("ref", graph.index(document.document))
        self.assertIn("child", graph.index(document.document))

    def test_canonical_assignee_rows_protect_last_reference_without_legacy_scalar(self):
        task, _ = self.assigned()
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="")
        document = self.receiver(task)
        self.assert_protected(lambda: execute(actor("other"), self.command_for(document, action="remove", nodeIds=["ref"])))

    def test_stale_person_assignment_does_not_protect_position_when_department_is_recipient(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        department = TaskDepartment.objects.create(name="实际接收部门", directory_source="dingtalk",
            auth_department_id=43, is_selectable=True)
        TaskItem.objects.filter(pk=task.pk).update(assignee_department=department)
        _write(document, graph.new_document(), "other")
        document.refresh_from_db()
        self.assertEqual(document.task_ids, [])

    def test_original_creator_deletion_still_detaches_all_references(self):
        task, original = self.assigned()
        document = self.receiver(task)
        execute(actor(), self.command(action="delete", nodeIds=[original], taskVersions={str(task.pk): task.version}))
        task.refresh_from_db()
        document.refresh_from_db()
        self.assertTrue(task.is_deleted)
        self.assertEqual(graph.index(document.document)["ref"]["type"], "text")

    def test_last_collection_reference_cannot_be_moved_into_a_date(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        day = self.receiver(task, kind="daily")
        day.document = graph.new_document()
        day.task_ids = []
        day.save(update_fields=["document", "task_ids"])
        self.assert_protected(lambda: execute(actor("other"), self.command_for(document, action="transfer", nodeIds=["group"],
            destinationMapId=str(day.pk), mapVersions={str(document.pk): document.revision, str(day.pk): day.revision})))
        day.refresh_from_db()
        document.refresh_from_db()
        self.assertIn(str(task.pk), graph.task_ids(document.document))
        self.assertEqual(graph.task_ids(day.document), [])

    def test_daily_rollover_preserves_the_permanent_collection(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        before = deepcopy(document.document)
        day = self.receiver(task, kind="daily")
        next_day = TaskMindMapDocument.objects.create(key=f"daily:other:next", kind="daily", scope="person",
            owner_user_id="other", effective_date=timezone.localdate() + timedelta(days=1), document=graph.new_document())
        carry(day, next_day, ["ref"], {str(task.pk): task}, boundary=next_day.effective_date, actor="other")
        day.refresh_from_db()
        next_day.refresh_from_db()
        self.assertFalse(graph.task_ids(day.document))
        self.assertIn(str(task.pk), graph.task_ids(next_day.document))
        document.refresh_from_db()
        self.assertEqual(document.document, before)

    def test_undo_cannot_remove_a_reference_accepted_after_its_creation(self):
        task, _ = self.assigned(accepted=False)
        document = TaskMindMapDocument.objects.create(key="collection:other", kind="collection", scope="person",
            owner_user_id="other", document=graph.new_document())
        result = execute(actor("other"), self.command_for(document, action="create", type="reference", taskId=str(task.pk)))
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="accepted")
        self.assert_protected(lambda: undo(actor("other"), {"token": result["undo"]["token"], "orgRevision": 1}))
        document.refresh_from_db()
        self.assertIn(str(task.pk), graph.task_ids(document.document))
        self.assertIsNone(TaskMindMapOperation.objects.get(operation_id=result["undo"]["token"][4:]).undone_at)

    def test_all_dates_are_optional_even_without_a_collection_position(self):
        task, _ = self.assigned()
        before = TaskItem.objects.filter(pk=task.pk).values().get()
        for offset in (-1, 0, 1):
            for action in ("remove", "delete", "convert"):
                document = self.receiver(task, kind="daily")
                document.effective_date = timezone.localdate() + timedelta(days=offset)
                document.save(update_fields=["effective_date"])
                projected = projection(actor("other"), document, self.workspace)
                self.assertTrue(projected["nodeCapabilities"]["ref"]["canRemoveNode"])
                execute(actor("other"), self.command_for(document, action=action, type="text", nodeIds=["ref"]))
                document.refresh_from_db()
                self.assertNotIn(str(task.pk), graph.task_ids(document.document))
                if action == "convert":
                    self.assertEqual(graph.index(document.document)["ref"]["text"], task.content)
        self.assertEqual(TaskItem.objects.filter(pk=task.pk).values().get(), before)

    def test_reassignment_losing_access_keeps_only_old_title_and_local_children_even_when_actor_is_admin(self):
        task, _ = self.assigned()
        document = self.receiver(task, kind="memo")
        self.workspace.refresh_from_db()
        request = actor(method="patch", path=f"/api/task-management/tasks/{task.pk}",
            data={"version": task.version, "assigneeUserIds": ["me"], "content": "改派后新标题",
                "revision": self.workspace.revision, "orgRevision": 1})
        request.auth_can_use_system_admin = request._task_company_admin = True
        response = api.task_item(request, task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")
        document.refresh_from_db()
        row = graph.index(document.document)["ref"]
        self.assertEqual(row["type"], "text")
        self.assertEqual(row["text"], "原来的标题")
        self.assertNotIn("taskId", row)
        self.assertNotIn("rolledFromDate", row.get("meta", {}))
        self.assertEqual(graph.index(document.document)["child"]["parentId"], "ref")
        visible = projection(actor("other"), document, self.workspace)
        self.assertNotIn("机密正文", json.dumps(visible, ensure_ascii=False))
        self.assertNotIn("改派后新标题", json.dumps(visible, ensure_ascii=False))

    def test_reassignment_preserves_references_when_former_owner_retains_source_authority(self):
        task, _ = self.assigned(owner="me")
        document = self.receiver(task, owner="me")
        previous = assignment_snapshot(task)
        TaskAssignee.objects.filter(task=task).delete()
        TaskAssignee.objects.create(task=task, user_id="other", user_name="other")
        task.assignee_user_id = "other"
        task.save(update_fields=["assignee_user_id"])
        detach_reassigned_references(actor(), task, previous, self.workspace, self.directory)
        document.refresh_from_db()
        self.assertEqual(graph.index(document.document)["ref"]["type"], "reference")

    def test_reassignment_detaches_former_recipients_custom_view_references_too(self):
        task, _ = self.assigned()
        view = TaskUserView.objects.create(owner_user_id="other", key="", name="自己整理的项目")
        document = self.receiver(task, kind="tree", view=view)
        previous = assignment_snapshot(task)
        TaskAssignee.objects.filter(task=task).delete()
        task.assignee_user_id = "me"
        task.save(update_fields=["assignee_user_id"])
        detach_reassigned_references(actor(), task, previous, self.workspace, self.directory)
        document.refresh_from_db()
        self.assertEqual(graph.index(document.document)["ref"]["type"], "text")
        self.assertEqual(graph.index(document.document)["ref"]["text"], "原来的标题")

    def test_reassignment_does_not_reveal_title_to_stale_reference_that_never_had_access(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        # The denormalized old recipient disagrees with the actual assignee
        # rows; the latter authorize reads. This reference never saw content.
        TaskAssignee.objects.filter(task=task).update(user_id="me", user_name="me")
        previous = assignment_snapshot(task)
        task.assignee_user_id = "me"
        task.save(update_fields=["assignee_user_id"])
        detach_reassigned_references(actor(), task, previous, self.workspace, self.directory)
        document.refresh_from_db()
        self.assertEqual(graph.index(document.document)["ref"]["type"], "text")
        self.assertEqual(graph.index(document.document)["ref"]["text"], "")

    def test_former_recipient_with_personal_administrator_authority_keeps_reference(self):
        task, _ = self.assigned()
        document = self.receiver(task)
        previous = assignment_snapshot(task)
        TaskAssignee.objects.filter(task=task).delete()
        task.assignee_user_id = "me"
        task.save(update_fields=["assignee_user_id"])
        with patch("task_management_api.task_document_conversion.AutomaticTextTitles._administrator_readers", return_value={"other"}):
            detach_reassigned_references(actor(), task, previous, self.workspace, self.directory)
        document.refresh_from_db()
        self.assertEqual(graph.index(document.document)["ref"]["type"], "reference")

    def department_receiver(self, task):
        department = TaskDepartment.objects.create(name="接收部门", directory_source="dingtalk",
            auth_department_id=42, is_selectable=True)
        TaskDepartmentMember.objects.create(department=department, user_id="other", user_name="other")
        TaskAssignee.objects.filter(task=task).delete()
        TaskItem.objects.filter(pk=task.pk).update(source_scope="company", source_user_id="",
            assignee_user_id="", assignee_department=department, acceptance_state="accepted")
        task.refresh_from_db()
        document = TaskMindMapDocument.objects.create(key=f"department:{department.pk}", kind="tree",
            scope="department", department=department, task_ids=[str(task.pk)], document=graph.insert(graph.new_document(),
                [{"id": "ref", "parentId": "", "type": "reference", "taskId": str(task.pk)}], target_id="root"))
        return department, document

    def test_department_last_reference_is_protected_and_reassignment_detaches_only_after_loss_of_source_access(self):
        task, _ = self.assigned()
        department, document = self.department_receiver(task)
        self.assert_protected(lambda: execute(actor("other"), self.command_for(document, action="remove", nodeIds=["ref"])))
        previous = assignment_snapshot(task)
        task.assignee_department = None
        task.save(update_fields=["assignee_department"])
        detach_reassigned_references(actor(), task, previous, self.workspace, self.directory)
        document.refresh_from_db()
        self.assertEqual(graph.index(document.document)["ref"]["type"], "text")
        self.assertEqual(graph.index(document.document)["ref"]["text"], "原来的标题")
        self.assertEqual(task.acceptance_state, "pending_acceptance")

    def test_department_member_with_independent_source_grant_keeps_live_reference(self):
        task, _ = self.assigned()
        _, document = self.department_receiver(task)
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="other", permission_level="view")
        previous = assignment_snapshot(task)
        task.assignee_department = None
        task.save(update_fields=["assignee_department"])
        detach_reassigned_references(actor(), task, previous, self.workspace, self.directory)
        document.refresh_from_db()
        self.assertEqual(graph.index(document.document)["ref"]["type"], "reference")

    def test_department_administrator_without_independent_source_grant_does_not_keep_live_reference(self):
        task, _ = self.assigned()
        _, document = self.department_receiver(task)
        previous = assignment_snapshot(task)
        task.assignee_department = None
        task.save(update_fields=["assignee_department"])
        with patch("task_management_api.task_document_conversion.AutomaticTextTitles._administrator_readers", return_value={"other"}):
            detach_reassigned_references(actor(), task, previous, self.workspace, self.directory)
        document.refresh_from_db()
        self.assertEqual(graph.index(document.document)["ref"]["type"], "text")
        self.assertEqual(graph.index(document.document)["ref"]["text"], "原来的标题")

    def test_finished_collection_reference_stays_protected_despite_date_copies(self):
        task, _ = self.assigned()
        TaskItem.objects.filter(pk=task.pk).update(workflow_stage="completed")
        document = self.receiver(task)
        self.assert_protected(lambda: execute(actor("other"), self.command_for(document, action="remove", nodeIds=["ref"])))
        self.receiver(task, kind="daily")
        self.assert_protected(lambda: execute(actor("other"), self.command_for(document, action="remove", nodeIds=["ref"])))
        self.assertFalse(projection(actor("other"), document, self.workspace)["nodeCapabilities"]["ref"]["canRemoveNode"])
        self.receiver(task, duplicate=True)
        execute(actor("other"), self.command_for(document, action="remove", nodeIds=["ref"]))

    def test_creation_and_reassignment_to_creator_both_auto_accept(self):
        task, _ = self.task()
        self.assertEqual(task.acceptance_state, "accepted")
        task.assignee_user_id = ""
        task.save(update_fields=["assignee_user_id"])
        task.assignee_user_id = "me"
        task.save(update_fields=["assignee_user_id"])
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertIsNotNone(task.accepted_at)

    def test_changing_canonical_recipient_resets_even_when_legacy_scalar_already_matches_target(self):
        task, _ = self.assigned()
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="me")
        task.refresh_from_db()
        api._replace_task_assignees(task, [{"id": "me", "name": "me"}])
        task.save(update_fields=["assignee_user_id", "assignee_user_name"])
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(task.accepted_by_user_id, "me")

    def test_materializing_legacy_scalar_for_same_canonical_recipient_keeps_acknowledgement(self):
        task, _ = self.assigned()
        accepted_at = timezone.now()
        TaskItem.objects.filter(pk=task.pk).update(assignee_user_id="", accepted_at=accepted_at,
            accepted_by_user_id="other")
        task.refresh_from_db()
        api._replace_task_assignees(task, [{"id": "other", "name": "other"}])
        task.save(update_fields=["assignee_user_id", "assignee_user_name"])
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")
        self.assertEqual(task.accepted_at, accepted_at)

    def test_cleaning_stale_person_rows_keeps_same_department_acknowledgement(self):
        task, _ = self.assigned()
        self.department_receiver(task)
        TaskAssignee.objects.create(task=task, user_id="other", user_name="other")
        api._replace_task_assignees(task, [])
        task.save(update_fields=["assignee_user_id", "assignee_user_name", "assignee_department"])
        task.refresh_from_db()
        self.assertEqual(task.acceptance_state, "accepted")
