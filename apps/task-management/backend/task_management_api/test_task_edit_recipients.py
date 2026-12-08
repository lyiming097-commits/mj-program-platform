"""Legacy recipients must not block independent task edits or assignment."""

from django.test import TestCase, override_settings

from . import test_task_people as people
from .models import TaskRecipient


@override_settings(ALLOWED_HOSTS=["testserver"], CSRF_TRUSTED_ORIGINS=[])
class TaskEditRecipientTests(TestCase):
    setUp = people.TaskPeopleTests.setUp
    write = people.TaskPeopleTests.write

    def edit(self, **changes):
        self.task.refresh_from_db()
        self.workspace.refresh_from_db()
        return self.write({"version": self.task.version, "revision": self.workspace.revision,
                           "orgRevision": 17, **changes})

    def test_empty_recipients_allow_content_dates_people_and_confirmation_edits(self):
        for changes in [
            {"content": "编辑标题"}, {"detailHtml": "<p>任务详情</p>"},
            {"startDate": "2026-10-23", "estimatedCompletionDate": "2026-10-28"},
            {"assigneeUserIds": ["reader"], "assigneeUserId": "reader"},
            {"assigneeUserIds": [], "assigneeUserId": None},
            {"participantUserIds": ["reader"]}, {"completionConfirmationRequired": True},
        ]:
            with self.subTest(changes=changes):
                response = self.edit(**changes)
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(response.json()["item"]["recipients"], [])
                self.assertFalse(self.task.recipients.exists())

    def test_legacy_department_and_departed_recipients_are_preserved_not_revalidated(self):
        TaskRecipient.objects.create(task=self.task, recipient_type="department", department=self.department,
                                     target_id=str(self.department.pk), target_name=self.department.name)
        TaskRecipient.objects.create(task=self.task, recipient_type="employee", target_id="departed-old",
                                     target_name="历史离职人员")
        before = list(self.task.recipients.values())
        for changes in [{"detailHtml": "<p>详情修改不修复收件人</p>"},
                        {"assigneeUserIds": ["reader"], "assigneeUserId": "reader"},
                        {"assigneeUserIds": [], "assigneeUserId": None}]:
            with self.subTest(changes=changes):
                response = self.edit(**changes)
                self.assertEqual(response.status_code, 200, response.content)
                self.assertEqual(list(self.task.recipients.values()), before)

    def test_visibility_permission_and_version_are_still_enforced(self):
        self.identity["userId"] = "reader"
        self.assertEqual(self.edit(content="不能写").status_code, 403)
        self.identity["userId"] = "manager"
        self.assertEqual(self.edit(content="过期版本", version=0).status_code, 409)
        self.task.refresh_from_db()
        self.assertNotIn(self.task.content, {"不能写", "过期版本"})
        self.assertFalse(self.task.recipients.exists())

    def test_explicit_recipient_writes_still_validate_their_own_field(self):
        for recipients in [[], [{"type": "employee", "id": "unknown"}],
                           [{"type": "department", "id": str(self.department.pk)}]]:
            with self.subTest(recipients=recipients):
                response = self.edit(recipients=recipients)
                self.assertEqual(response.status_code, 400, response.content)
                self.assertFalse(self.task.recipients.exists())
