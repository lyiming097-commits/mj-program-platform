from io import BytesIO
from unittest.mock import patch

from django.test import TestCase

from . import task_views, tests as helpers
from .models import AppPermissionRule, TaskAttachment, TaskCompanyTreePermission, TaskTodoTimelineVersion


class PersonalWorkAdministratorTests(TestCase):
    def setUp(self):
        self.fixture = helpers.TaskDomainTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.make_auth_department("其他部门", member_ids=("other-1",))
        self.task = self.fixture.make_task(
            "个人任务", origin_scope="person", origin_user_id="other-1",
            tree_scope="person", tree_user_id="other-1", assignee_user_id="other-1",
            recipient_id="other-1", personal_work_owner_id="other-1",
        )
        self.attachment = TaskAttachment.objects.create(
            task=self.task, file="task_attachments/personal.txt", original_name="personal.txt",
            mime_type="text/plain", size=4, uploaded_by_user_id="other-1",
        )

    def request(self, path="workspace?view=personal_work", user="member-1", **kwargs):
        return self.fixture.request("get", "/api/task-management/" + path, user_id=user, **kwargs)

    def workspace(self, **kwargs):
        return task_views.workspace(self.request(**kwargs))

    def payload(self, response, status=200):
        self.assertEqual(response.status_code, status, response.content)
        return self.fixture.payload(response)

    def people(self, **kwargs):
        return self.payload(self.workspace(**kwargs))["personalWorkPeople"]

    def test_whitelist_and_app_admin_can_select_all_active_people_without_supervisor_role(self):
        for identity in ({"user": "member-1", "system_admin": True}, {"user": "admin-1"}):
            with self.subTest(identity=identity):
                people = self.people(**identity)
                self.assertEqual({row["userId"] for row in people},
                                 {"member-1", "manager-1", "admin-1", "other-1"})
                self.assertEqual(people[0]["userId"], identity["user"])
                other = next(row for row in people if row["userId"] == "other-1")
                self.assertEqual(other["departmentPath"], "其他部门")
                data = self.payload(self.workspace(path="workspace?view=personal_work&userId=other-1", **identity))
                owner = self.payload(self.workspace(user="other-1"))
                self.assertEqual(data["todoTaskIds"], owner["todoTaskIds"])
                self.assertEqual(data["todoTimelineVersions"], owner["todoTimelineVersions"])
                self.assertEqual({row["id"] for row in data["tasks"]}, {row["id"] for row in owner["tasks"]})
                self.assertTrue(data["personalWorkReadOnly"])
                self.assertFalse(any(data["capabilities"].values()))
                self.assertTrue(all(not row["canEditTask"] and not row["canProcessTask"] for row in data["tasks"]))

    def test_admin_read_context_reaches_detail_history_process_and_attachments(self):
        for identity in ({"user": "member-1", "system_admin": True}, {"user": "admin-1"}):
            with self.subTest(identity=identity):
                query = "?personalWorkUserId=other-1"
                detail = self.payload(task_views.task_item(
                    self.request(f"tasks/{self.task.pk}{query}", **identity), self.task.pk,
                ))["item"]
                self.assertTrue(detail["personalWorkReadOnly"])
                self.assertFalse(detail["canEditTask"])
                self.assertFalse(detail["canDeleteTask"])
                self.assertFalse(detail["canProcessTask"])
                self.assertIn(query, detail["attachments"][0]["contentUrl"])
                self.payload(task_views.task_process_records(
                    self.request(f"tasks/{self.task.pk}/process-records{query}", **identity), self.task.pk,
                ))
                self.payload(task_views.history(
                    self.request(f"history/task/{self.task.pk}{query}", **identity), "task", str(self.task.pk),
                ))
                attachment = self.payload(task_views.task_attachments(
                    self.request(f"tasks/{self.task.pk}/attachments{query}", **identity), self.task.pk,
                ))["items"][0]
                self.assertFalse(attachment["canDelete"])
                with patch("django.db.models.fields.files.FieldFile.open", return_value=BytesIO(b"test")):
                    response = task_views.task_attachment_content(
                        self.request(f"attachments/{self.attachment.pk}/content{query}", **identity), self.attachment.pk,
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(b"".join(response.streaming_content), b"test")
                    # This direct-view test is still inside TestCase's outer
                    # transaction. Close the file without ending the simulated
                    # request's database connection midway through the test.
                    with patch("django.http.response.signals.request_finished.send"):
                        response.close()

    def test_subject_does_not_inherit_viewer_admin_rights_or_extra_tasks(self):
        foreign = self.fixture.make_task("非本人工作任务", recipient_id="member-1")
        data = self.payload(self.workspace(
            path="workspace?view=personal_work&userId=other-1", user="member-1", system_admin=True,
        ))
        self.assertNotIn(str(foreign.pk), {row["id"] for row in data["tasks"]})
        self.payload(task_views.task_item(self.request(
            f"tasks/{foreign.pk}?personalWorkUserId=other-1", system_admin=True,
        ), foreign.pk), status=404)

    def test_proxy_uses_effective_user_not_admin_actor(self):
        request = self.request("workspace?view=personal_work&userId=other-1", proxy=True)
        request.auth_actor_user_id = "admin-1"
        self.payload(task_views.workspace(request), status=403)
        self.assertEqual({row["userId"] for row in self.people(proxy=True)}, {"member-1"})
        for identity in ({"system_admin": True}, {"user": "admin-1"}):
            with self.subTest(identity=identity):
                data = self.payload(self.workspace(
                    path="workspace?view=personal_work&userId=other-1", proxy=True, **identity,
                ))
                self.assertTrue(data["personalWorkReadOnly"])

    def test_app_admin_revocation_affects_next_read_and_detail(self):
        self.payload(self.workspace(path="workspace?view=personal_work&userId=other-1", user="admin-1"))
        AppPermissionRule.objects.filter(target_id="admin-1").delete()
        self.assertEqual({row["userId"] for row in self.people(user="admin-1")}, {"admin-1"})
        self.payload(self.workspace(path="workspace?view=personal_work&userId=other-1", user="admin-1"), status=403)
        self.payload(task_views.task_item(self.request(
            f"tasks/{self.task.pk}?personalWorkUserId=other-1", user="admin-1",
        ), self.task.pk), status=403)

    def test_department_admin_grants_keep_existing_exclusion_and_direct_grant_precedence(self):
        AppPermissionRule.objects.create(
            permission=AppPermissionRule.PERMISSION_ADMIN,
            scope_type=AppPermissionRule.SCOPE_DEPARTMENT_WITH_SUB, target_id="1",
        )
        with patch("task_management_api.permissions.get_auth_user_department_scope", return_value={
            "directDepartmentIds": ["1"], "ancestorDepartmentIds": ["1"],
        }):
            self.assertIn("other-1", {row["userId"] for row in self.people()})
            AppPermissionRule.objects.create(
                permission=AppPermissionRule.PERMISSION_ADMIN,
                scope_type=AppPermissionRule.SCOPE_EXCLUDED_EMPLOYEE, target_id="member-1",
            )
            self.assertEqual({row["userId"] for row in self.people()}, {"member-1"})
            self.assertIn("other-1", {row["userId"] for row in self.people(system_admin=True)})
            AppPermissionRule.objects.create(
                permission=AppPermissionRule.PERMISSION_ADMIN,
                scope_type=AppPermissionRule.SCOPE_EMPLOYEE, target_id="member-1",
            )
            self.assertIn("other-1", {row["userId"] for row in self.people()})

    def test_platform_settings_and_company_tree_grants_do_not_grant_directory_access(self):
        TaskCompanyTreePermission.objects.create(scope_type="employee", target_id="member-1", permission_level="manage")
        request = self.request("workspace?view=personal_work&userId=other-1&canUseSystemAdmin=true")
        request.auth_can_manage_platform_settings = True
        self.payload(task_views.workspace(request), status=403)

    def test_inactive_people_stay_excluded_for_admins(self):
        for identity in ({"system_admin": True}, {"user": "admin-1"}):
            with self.subTest(identity=identity):
                self.payload(self.workspace(path="workspace?view=personal_work&userId=inactive-1", **identity), status=403)
                self.assertNotIn("inactive-1", {row["userId"] for row in self.people(**identity)})

    def test_supervision_keeps_unassigned_creator_work_and_checks_subject_source_permission(self):
        task = self.fixture.make_task("其他人创建的未分配公司任务", origin_user_id="other-1")
        task.source_scope = "company"
        task.save(update_fields=["source_scope"])
        grant = TaskCompanyTreePermission.objects.create(
            scope_type="employee", target_id="other-1", permission_level="view")
        owner = self.payload(self.workspace(user="other-1"))
        supervised = self.payload(self.workspace(
            path="workspace?view=personal_work&userId=other-1", user="admin-1"))
        self.assertIn(str(task.pk), owner["outgoingTaskIds"])
        self.assertIn(str(task.pk), owner["todoTaskIds"])
        self.assertEqual(supervised["outgoingTaskIds"], owner["outgoingTaskIds"])
        self.assertEqual(supervised["personalCollectionVersions"], owner["personalCollectionVersions"])
        item = self.payload(task_views.task_item(self.request(
            f"tasks/{task.pk}?personalWorkUserId=other-1", user="admin-1"), task.pk))["item"]
        self.assertTrue(item["personalWorkReadOnly"])
        self.assertFalse(item["canEditTask"])
        grant.delete()
        self.payload(task_views.task_item(self.request(
            f"tasks/{task.pk}?personalWorkUserId=other-1", user="admin-1"), task.pk), status=404)

    def test_supervised_carried_tasks_use_subject_read_permission(self):
        context = self.fixture.make_task("携带的公司父任务", assignee_user_id="member-1")
        context.source_scope = "company"
        context.save(update_fields=["source_scope"])
        TaskTodoTimelineVersion.objects.create(owner_user_id="other-1", effective_date="0001-01-01",
            categories=[], assignments={}, task_placements={str(self.task.pk): {"parentTaskId": str(context.pk)}})
        grant = TaskCompanyTreePermission.objects.create(
            scope_type="employee", target_id="other-1", permission_level="view")
        item = self.payload(task_views.task_item(self.request(
            f"tasks/{context.pk}?personalWorkUserId=other-1", user="admin-1"), context.pk))["item"]
        self.assertTrue(item["personalWorkReadOnly"])
        grant.delete()
        self.payload(task_views.task_item(self.request(
            f"tasks/{context.pk}?personalWorkUserId=other-1", user="admin-1"), context.pk), status=404)
