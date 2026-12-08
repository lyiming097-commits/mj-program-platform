"""Assignment receipt dates survive unrelated edits and cannot leak through context."""
from datetime import datetime, timezone as dt_timezone

from django.test import TestCase

from . import task_views as api, tests as helpers
from .models import TaskAssignee, TaskItem


class DailyIncomingAssignmentTests(TestCase):
    old = datetime(2026, 11, 8, 15, 59, tzinfo=dt_timezone.utc)

    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.task = self.fixture.make_task("当天交办提醒", assignee_user_id="member-1")
        self.row = TaskAssignee.objects.create(task=self.task, user_id="member-1", user_name="部门成员")
        TaskAssignee.objects.filter(pk=self.row.pk).update(created_at=self.old)

    def replace(self, *ids):
        api._replace_task_assignees(self.task, [{"id": pk, "name": pk} for pk in ids])
        self.task.save(update_fields=["assignee_user_id", "assignee_user_name"])

    def serialize(self, *, context=False):
        task = api._task_queryset().get(pk=self.task.pk)
        return api._serialize_task(task, self.fixture.request("get", "/api/task-management/workspace"),
            self.fixture.workspace, direct_view_scopes=set() if context else {"company"},
            ancestor_view_scopes={"company"} if context else set(), include_legacy_structure=False)

    def test_unchanged_assignee_keeps_time_and_identity_with_prefetched_cache(self):
        self.task = TaskItem.objects.prefetch_related("assignees").get(pk=self.task.pk)
        self.replace("member-1")
        current = self.task.assignees.get()
        self.assertEqual(current.pk, self.row.pk)
        self.assertEqual(current.created_at, self.old)
        self.assertEqual(current.user_name, "member-1")
        self.assertEqual(self.serialize()["assigneeAssignedAt"], self.old.isoformat())

    def test_reassignment_then_return_gets_new_receipt_time(self):
        self.replace("other-1")
        self.assertFalse(TaskAssignee.objects.filter(pk=self.row.pk).exists())
        self.assertGreater(self.task.assignees.get().created_at, self.old)
        self.replace("member-1")
        self.assertGreater(self.task.assignees.get().created_at, self.old)
        self.assertNotEqual(self.task.assignees.get().pk, self.row.pk)

    def test_unassign_removes_receipt_and_reassign_restores_it(self):
        self.replace()
        self.assertEqual(self.serialize()["assigneeAssignedAt"], "")
        self.replace("member-1")
        self.assertGreater(self.task.assignees.get().created_at, self.old)

    def test_context_does_not_disclose_assignment_time(self):
        self.assertEqual(self.serialize(context=True)["assigneeAssignedAt"], "")

    def test_legacy_same_assignee_keeps_creation_fallback(self):
        self.task.assignees.all().delete()
        TaskItem.objects.filter(pk=self.task.pk).update(created_at=self.old)
        self.task.refresh_from_db()
        self.assertEqual(self.serialize()["assigneeAssignedAt"], self.old.isoformat())
        self.replace("member-1")
        self.assertEqual(self.task.assignees.get().created_at, self.old)

    def test_serialization_reuses_prefetched_assignees(self):
        task = api._task_queryset().get(pk=self.task.pk)
        request = self.fixture.request("get", "/api/task-management/workspace")
        # Warm existing authorization caches; the receipt field adds no queries.
        api._serialize_task(task, request, self.fixture.workspace, include_legacy_structure=False)
        with self.assertNumQueries(0):
            result = api._serialize_task(task, request, self.fixture.workspace, include_legacy_structure=False)
        self.assertEqual(result["assigneeAssignedAt"], self.old.isoformat())

    def test_full_edit_with_same_assignee_does_not_create_a_new_receipt(self):
        self.task.origin_scope = "person"
        self.task.save(update_fields=["origin_scope"])
        response = api.task_item(self.fixture.request("patch", f"/api/task-management/tasks/{self.task.pk}", {
            "content": "改标题仍然是原来的交办", "assigneeUserId": "member-1", "version": "1",
        }), self.task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        self.row.refresh_from_db()
        self.assertEqual(self.row.created_at, self.old)
        self.assertEqual(self.fixture.payload(response)["item"]["assigneeAssignedAt"], self.old.isoformat())
