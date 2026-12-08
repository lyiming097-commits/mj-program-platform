from datetime import date, datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, TestCase

from . import department_work as hub, task_views as api, tests as helpers
from .models import TaskDepartmentCollaborationEntry, TaskItem, TaskTreeNode, TaskDepartmentUsageScope, TaskProcessRecord, TaskDepartmentTreePermission


class DepartmentWorkQueryTests(SimpleTestCase):
    def test_oversized_department_ids_are_rejected_before_directory_or_database_reads(self):
        for value in ("9" * 5000, "9" * 20, str(2**63)):
            with self.subTest(length=len(value)):
                request = RequestFactory().get("/department-work", {"departmentIds": value})
                request.auth_user_id = "member-1"
                response = hub.department_work(request)
                self.assertEqual(response.status_code, 400)
                self.assertIn(b"INVALID_DEPARTMENT_WORK_QUERY", response.content)


class DepartmentWorkTests(TestCase):
    today = date(2026, 11, 17)
    now = datetime(2026, 11, 17, 4, tzinfo=dt_timezone.utc)

    def setUp(self):
        self.f = helpers.TaskDomainTests()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.clock = patch("django.utils.timezone.now", return_value=self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        self.department = self.f.department
        self.child = self.f.make_auth_department("下级部门", parent=self.department)
        TaskDepartmentTreePermission.objects.create(department=self.department, scope_type="employee",
            target_id="admin-1", permission_level="manage")

    def task(self, title="公司交办", *, department=None, outgoing=False, remaining=10, stage="processing", pending=False):
        dept = department or self.department
        task = self.f.make_task(title, recipient_id="admin-1")
        TaskItem.objects.filter(pk=task.pk).update(source_scope="department" if outgoing else "company",
            source_department=dept if outgoing else None, assignee_department=None if outgoing else dept,
            assignee_department_name="" if outgoing else dept.name,
            assignee_user_id="member-1" if outgoing else "", estimated_completion_date=(
                self.today + timedelta(days=remaining) if remaining is not None else None),
            start_date=self.today, workflow_stage=stage,
            acceptance_state="pending_acceptance" if pending else "accepted",
            pending_action="complete" if stage == "pending_confirmation" else "")
        task.refresh_from_db()
        return task

    def read(self, *, user="admin-1", day=None, ids=None):
        ids = ids or [self.department.pk, self.child.pk]
        response = hub.department_work(self.f.request("get",
            f"/department-work?departmentIds={','.join(map(str, ids))}&date={day or self.today}", user_id=user))
        self.assertEqual(response.status_code, 200, response.content)
        return {row["departmentId"]: row for row in self.f.payload(response)["departments"]}

    def test_exact_assignment_scope_and_pending_pool_ignores_local_positions(self):
        incoming = self.task(pending=True)
        outgoing = self.task("部门给个人", outgoing=True)
        other = self.task("下级收到的", department=self.child, pending=True)
        unassigned = self.task("未分配")
        TaskItem.objects.filter(pk=unassigned.pk).update(assignee_department=None)
        for _ in range(2):
            TaskTreeNode.objects.create(task=incoming, tree_scope="department", tree_department=self.department)
        before = TaskTreeNode.objects.count()
        groups = self.read()
        parent = groups[str(self.department.pk)]
        self.assertEqual([row["task"]["id"] for row in parent["pool"]["items"]], [str(incoming.pk)])
        self.assertEqual({(row["task"]["id"], row["relationship"]) for row in parent["items"]},
            {(str(incoming.pk), "incoming"), (str(outgoing.pk), "outgoing")})
        self.assertEqual(groups[str(self.child.pk)]["pool"]["items"][0]["task"]["id"], str(other.pk))
        self.assertEqual(TaskTreeNode.objects.count(), before, "inbox reads never arrange tasks")

    def test_absorbed_department_inbox_and_reminders_group_without_losing_drag_or_acl(self):
        task = self.task("下级收到的", department=self.child, pending=True)
        TaskDepartmentUsageScope.objects.create(rules=[{
            "departmentId": str(self.department.auth_department_id), "includeDescendants": True}])
        data = self.read(ids=[self.department.pk])
        self.assertEqual(set(data), {str(self.department.pk)})
        parent = data[str(self.department.pk)]
        self.assertEqual([row["task"]["id"] for row in parent["pool"]["items"]], [str(task.pk)])
        self.assertEqual([row["task"]["id"] for row in parent["items"]], [str(task.pk)])
        self.assertEqual(TaskDepartmentCollaborationEntry.objects.get().department_id, self.child.pk)
        payload = {"sourceDepartmentInbox": {"departmentId": str(self.department.pk)},
            "sources": [{"kind": "task", "id": str(task.pk), "taskVersion": task.version}]}
        request = self.f.request("post", "/tree-nodes/batch-transfer", payload)
        with self.assertRaises(api.TaskDomainError) as caught:
            hub.inbox_members(api, request, api.get_or_create_workspace(request), payload)
        self.assertEqual(caught.exception.code, "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        with patch.object(api, "can_view_task", return_value=False):
            self.assertEqual(self.read(ids=[self.department.pk])[str(self.department.pk)]["pool"]["items"], [])
            with self.assertRaises(api.TaskDomainError):
                hub.inbox_members(api, request, api.get_or_create_workspace(request), payload)

    def test_document_pool_depends_on_acceptance_not_existing_references(self):
        from . import task_document as graph
        from .models import TaskMindMapDocument
        self.f.workspace.document_storage_version = 1
        self.f.workspace.save(update_fields=["document_storage_version"])
        task = self.task(pending=True)
        source = TaskMindMapDocument.objects.create(key="company", scope="company", document=graph.insert(
            graph.new_document(), [{"id": "original", "parentId": "", "type": "task", "taskId": str(task.pk)}],
            target_id="root"), task_ids=[str(task.pk)])
        TaskItem.objects.filter(pk=task.pk).update(original_document=source, original_document_node_id="original")

        def pool_ids():
            return [r["task"]["id"] for r in self.read()[str(self.department.pk)]["pool"]["items"]]

        self.assertEqual(pool_ids(), [str(task.pk)], "the source company's original does not count as this department's arrangement")
        data = graph.insert(graph.new_document(), [
            {"id": str(i), "parentId": "", "type": "reference", "taskId": str(task.pk)} for i in (1, 2)
        ], target_id="root")
        doc = TaskMindMapDocument.objects.create(key=f"department:{self.department.pk}", scope="department",
            department=self.department, document=data, task_ids=[str(task.pk)])
        self.assertEqual(pool_ids(), [str(task.pk)])
        self.assertEqual(len(self.read()[str(self.department.pk)]["items"]), 1, "tree membership does not suppress reminders")
        doc.document = graph.remove(doc.document, ["1"])
        doc.save()
        self.assertEqual(pool_ids(), [str(task.pk)])
        doc.document = graph.remove(doc.document, ["2"])
        doc.task_ids = []
        doc.save()
        self.assertEqual(pool_ids(), [str(task.pk)])
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="accepted")
        self.assertEqual(pool_ids(), [], "accepted tasks never return merely because a reference disappeared")

    def test_milestones_overdue_pending_and_no_extra_dates(self):
        expected = set()
        for remaining in [100, 50, 40, 30, 20, 10, 7, 5, 3, 2, 1, 0, -8, 13, 9, 8, 6, 4, None]:
            task = self.task(str(remaining), remaining=remaining)
            if remaining not in {13, 9, 8, 6, None}:
                expected.add(str(task.pk))
        self.task("无期限的待确认", remaining=None, stage="pending_confirmation")
        self.task("历史完成", stage="completed")
        data = self.read()[str(self.department.pk)]
        self.assertEqual({row["task"]["id"] for row in data["items"]}, expected)
        self.assertEqual(TaskDepartmentCollaborationEntry.objects.count(), len(expected))
        self.read()
        self.assertEqual(TaskDepartmentCollaborationEntry.objects.count(), len(expected))

    def test_same_day_retention_reschedule_completion_and_next_day(self):
        task = self.task()
        self.assertEqual(len(self.read()[str(self.department.pk)]["items"]), 1)
        TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=self.today + timedelta(days=13))
        self.assertEqual(len(self.read()[str(self.department.pk)]["items"]), 1)
        TaskItem.objects.filter(pk=task.pk).update(workflow_stage="completed")
        data = self.read()[str(self.department.pk)]
        self.assertEqual(len(data["items"]), 1)
        self.assertEqual(data["pool"]["items"], [])
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            self.assertEqual(self.read(day="2026-11-18")[str(self.department.pk)]["items"], [])

    def test_progress_requirement_is_frozen_for_optional_and_required_events(self):
        for original, updated, required in ((7, 30, False), (30, 34, True), (10, 13, True)):
            with self.subTest(original=original):
                task = self.task(f"冻结 {original}", remaining=original)
                def receipt():
                    return next(row for row in self.read()[str(self.department.pk)]["items"]
                        if row["task"]["id"] == str(task.pk))
                self.assertEqual(receipt()["progressRequired"], required)
                TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=self.today + timedelta(days=updated))
                self.assertEqual(receipt()["progressRequired"], required)
                self.assertEqual(receipt()["remainingDays"], updated)
                entry = TaskDepartmentCollaborationEntry.objects.get(task=task, department=self.department)
                self.assertEqual(entry.deadline_date, self.today + timedelta(days=original))
                self.assertEqual(entry.progress_required, required)
                response = api.task_process_records(self.f.request("post", f"/tasks/{task.pk}/process-records", {
                    "action": "progress", "contentHtml": "<p></p>", "taskVersion": task.version,
                    "expectedWorkflowStage": task.workflow_stage}), task.pk)
                self.assertEqual(response.status_code, 400 if required else 201, response.content)

    def progress_reply(self, task, *, content="", context=None):
        task.refresh_from_db()
        return api.task_process_records(self.f.request("post", f"/tasks/{task.pk}/process-records", {
            "action": "progress", "contentHtml": content, "taskVersion": task.version,
            "expectedWorkflowStage": task.workflow_stage, "reminderContext": context or {
                "kind": "department", "departmentId": str(self.department.pk), "date": self.today.isoformat()},
        }), task.pk)

    def test_optional_reminder_empty_progress_records_confirmation_without_completing(self):
        task = self.task(remaining=7)
        item = self.read()[str(self.department.pk)]["items"][0]
        self.assertTrue(item["canRespond"])
        self.assertTrue(item["needsResponse"])
        self.assertFalse(item["progressRequired"])
        TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=self.today + timedelta(days=30))
        self.assertEqual(self.read()[str(self.department.pk)]["items"][0]["checkpointRemainingDays"], 7)
        response = self.progress_reply(task)
        self.assertEqual(response.status_code, 201, response.content)
        record = TaskProcessRecord.objects.get(task=task)
        self.assertEqual(record.content_text, "确认可按时完成")
        task.refresh_from_db()
        self.assertEqual(task.workflow_stage, "processing")
        item = self.read()[str(self.department.pk)]["items"][0]
        self.assertTrue(item["progressRecorded"])
        self.assertFalse(item["needsResponse"])
        self.assertEqual(len(self.read()[str(self.department.pk)]["progressHistory"]), 1)

    def test_department_context_checks_frozen_required_legacy_entry_and_stale_date(self):
        task = self.task(remaining=10)
        self.read()
        # Older rows can have an unset flag but still carry the original date.
        TaskDepartmentCollaborationEntry.objects.filter(task=task).update(progress_required=False)
        TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=self.today + timedelta(days=13))
        self.assertEqual(self.progress_reply(task).status_code, 400)
        self.assertFalse(TaskProcessRecord.objects.filter(task=task).exists())
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            response = self.progress_reply(task, content="<p>继续登记</p>")
            self.assertEqual(response.status_code, 409, response.content)
        response = self.progress_reply(task, content="<p>按原提醒登记</p>")
        self.assertEqual(response.status_code, 201, response.content)

    def test_trigger_dates_override_legacy_progress_flag_in_both_directions(self):
        for original, flag, updated, required in ((7, True, 30, False), (30, False, 34, True)):
            with self.subTest(original=original, flag=flag):
                task = self.task(f"历史冻结 {original}", remaining=original)
                self.read()
                TaskDepartmentCollaborationEntry.objects.filter(task=task).update(progress_required=flag)
                TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=self.today + timedelta(days=updated))
                row = next(row for row in self.read()[str(self.department.pk)]["items"]
                    if row["task"]["id"] == str(task.pk))
                self.assertEqual(row["checkpointRemainingDays"], original)
                self.assertEqual(row["progressRequired"], required)
                response = self.progress_reply(task)
                self.assertEqual(response.status_code, 400 if required else 201, response.content)
                entry = TaskDepartmentCollaborationEntry.objects.get(task=task)
                self.assertEqual(entry.progress_required, flag, "reads and responses do not rewrite legacy event snapshots")
                if not required:
                    self.assertEqual(TaskProcessRecord.objects.get(task=task).content_text, "确认可按时完成")

    def test_department_context_rejects_missing_event_wrong_department_and_invalid_shape(self):
        task = self.task(remaining=13)
        self.assertEqual(self.progress_reply(task).status_code, 409)
        TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=self.today + timedelta(days=7))
        self.read()
        for context in (
            {"kind": "department", "departmentId": str(self.child.pk), "date": self.today.isoformat()},
            {"kind": "department", "departmentId": str(self.department.pk), "date": "2026-11-16"},
        ):
            self.assertEqual(self.progress_reply(task, context=context).status_code, 409)
        for context in (["department"], {"kind": "department"},
                        {"kind": "department", "departmentId": self.department.pk, "date": self.today.isoformat()}):
            self.assertEqual(self.progress_reply(task, context=context).status_code, 400)
        TaskItem.objects.filter(pk=task.pk).update(assignee_department=self.child)
        self.assertEqual(self.progress_reply(task).status_code, 409)
        self.assertFalse(TaskProcessRecord.objects.filter(task=task).exists())

    def test_department_progress_context_checks_permissions_and_allows_terminal_registration(self):
        task = self.task(remaining=7)
        self.read()
        with patch.object(api, "_task_process_action_authorized", return_value=False):
            self.assertEqual(self.progress_reply(task).status_code, 403)
            self.assertFalse(self.read()[str(self.department.pk)]["items"][0]["canRespond"])
        with patch.object(api, "can_view_task", return_value=False):
            self.assertEqual(self.progress_reply(task).status_code, 404)
        for state in ("completed", "terminated"):
            task = self.task(f"终态登记 {state}", remaining=7)
            self.read()
            TaskItem.objects.filter(pk=task.pk).update(workflow_stage=state)
            response = self.progress_reply(task)
            self.assertEqual(response.status_code, 201, response.content)
            self.assertTrue(self.read()[str(self.department.pk)]["items"][0]["canRespond"])
            task.refresh_from_db()
            self.assertEqual(task.workflow_stage, state, "registration never restarts a terminal task")
        self.assertEqual(TaskProcessRecord.objects.filter(task=task, action="progress").count(), 1)

    def test_workbench_and_department_view_share_event_and_receiver_permissions(self):
        from .task_dashboard import task_dashboard
        task = self.task(remaining=30)
        def dashboard():
            response = task_dashboard(self.f.request("get", "/dashboard?section=todo"))
            self.assertEqual(response.status_code, 200, response.content)
            return self.f.payload(response)["dashboard"]
        data = dashboard()
        self.assertIn(str(task.pk), [row["task"]["id"] for row in data["items"]])
        event = data["departmentReminders"][0]
        self.assertEqual(event["reminderContext"]["departmentId"], str(self.department.pk))
        self.assertTrue(event["requiresProgress"])
        TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=self.today + timedelta(days=34))
        self.assertEqual(dashboard()["departmentReminders"][0]["remainingDays"], 30)
        self.read(); dashboard()
        self.assertEqual(TaskDepartmentCollaborationEntry.objects.filter(task=task).count(), 1)
        self.assertEqual(self.progress_reply(task).status_code, 400)
        self.assertEqual(self.progress_reply(task, content="<p>已完成方案</p>").status_code, 201)
        self.assertEqual(dashboard()["departmentReminders"], [])
        self.assertFalse(self.read()[str(self.department.pk)]["items"][0]["needsResponse"])
        self.assertEqual(self.progress_reply(task, content="<p>重复登记</p>").status_code, 409)
        TaskDepartmentTreePermission.objects.filter(department=self.department, target_id="admin-1").delete()
        second = self.task("只有发起权，不能代表部门汇报", remaining=30)
        self.read()
        self.assertEqual(dashboard()["departmentReminders"], [])
        self.assertEqual(self.progress_reply(second, content="<p>越权</p>").status_code, 403)

    def test_terminal_reminder_keeps_its_original_progress_requirement(self):
        for stage in ("completed", "terminated"):
            for remaining, required in ((7, False), (10, True)):
                with self.subTest(stage=stage, remaining=remaining):
                    task = self.task(f"结束后登记 {stage} {remaining}", remaining=remaining)
                    self.read()
                    TaskItem.objects.filter(pk=task.pk).update(workflow_stage=stage)
                    item = next(row for row in self.read()[str(self.department.pk)]["items"]
                        if row["task"]["id"] == str(task.pk))
                    self.assertTrue(item["canRespond"])
                    self.assertEqual(item["progressRequired"], required,
                        "today's trigger requirement survives completion or termination")
                    response = self.progress_reply(task)
                    self.assertEqual(response.status_code, 400 if required else 201, response.content)
                    if required:
                        self.assertFalse(TaskProcessRecord.objects.filter(task=task).exists())
                        response = self.progress_reply(task, content="<p>补充本次阶段汇报</p>")
                        self.assertEqual(response.status_code, 201, response.content)
                    task.refresh_from_db()
                    self.assertEqual(task.workflow_stage, stage)

    def test_cross_department_dispatch_and_shared_progress_record(self):
        from .models import TaskProcessRecord
        # This scenario represents the receiver's report, not a sender-only note.
        TaskDepartmentTreePermission.objects.create(department=self.child, scope_type="employee",
            target_id="admin-1", permission_level="manage")
        task = self.task("部门间交办", outgoing=True, pending=True)
        TaskItem.objects.filter(pk=task.pk).update(assignee_department=self.child, assignee_user_id="")
        task.refresh_from_db()
        groups = self.read()
        sending = groups[str(self.department.pk)]
        receiving = groups[str(self.child.pk)]
        self.assertEqual([r["relationship"] for r in sending["items"]], ["dept_outgoing"])
        self.assertEqual([r["relationship"] for r in receiving["items"]], ["dept_incoming"])
        self.assertFalse(sending["pool"]["items"])
        self.assertEqual(receiving["pool"]["items"][0]["task"]["id"], str(task.pk))
        self.assertTrue(receiving["items"][0]["progressRequired"])
        self.assertFalse(receiving["items"][0]["progressRecorded"])
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="accepted")
        empty = api.task_process_records(self.f.request("post", f"/tasks/{task.pk}/process-records",
            {"action":"progress", "contentHtml":"<p></p>", "taskVersion":task.version,
             "expectedWorkflowStage":task.workflow_stage}), task.pk)
        self.assertEqual(empty.status_code, 400)
        response = api.task_process_records(self.f.request("post", f"/tasks/{task.pk}/process-records",
            {"action":"progress", "contentHtml":"<p>已核对</p>", "taskVersion":task.version,
             "expectedWorkflowStage":task.workflow_stage}), task.pk)
        self.assertIn(response.status_code, (200, 201), response.content)
        self.assertTrue(TaskProcessRecord.objects.filter(task=task, action="progress").exists())
        TaskItem.objects.filter(pk=task.pk).update(estimated_completion_date=self.today + timedelta(days=13))
        receipt = self.read()[str(self.child.pk)]["items"][0]
        self.assertTrue(receipt["progressRecorded"])
        self.assertTrue(receipt["progressRequired"])
        self.assertEqual(receipt["remainingDays"], 13)
        self.assertEqual(receipt["progressRecordedAt"], "2026-11-17T12:00:00+08:00")

    def test_recorded_today_uses_latest_real_progress_time_even_outside_checkpoint(self):
        task = self.task(remaining=13)
        self.assertEqual(self.read()[str(self.department.pk)]["items"], [])
        for hour, action, content in [(1, "progress", "<p>早晨登记</p>"),
                                      (2, "progress", "<p>再次登记</p>"),
                                      (3, "progress", ""), (4, "completed", "<p>完成内容</p>")]:
            record = TaskProcessRecord.objects.create(task=task, action=action, content_html=content,
                content_text="登记内容" if content else "", task_version=task.version)
            TaskProcessRecord.objects.filter(pk=record.pk).update(created_at=self.now.replace(hour=hour))
        self.assertEqual(self.read()[str(self.department.pk)]["items"], [], "history does not admit off-cycle reminders")
        history = self.read()[str(self.department.pk)]["progressHistory"]
        self.assertEqual([row["progressRecordedAt"] for row in history],
            ["2026-11-17T10:00:00+08:00", "2026-11-17T09:00:00+08:00"])
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            group = self.read(day="2026-11-18")[str(self.department.pk)]
            self.assertEqual(group["items"], [])
            self.assertEqual(group["progressHistory"], history)
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=3)):
            group = self.read(day="2026-11-20")[str(self.department.pk)]
            self.assertTrue(group["items"][0]["progressRequired"])
            self.assertFalse(group["items"][0]["progressRecorded"], "history never discharges a new checkpoint")
            self.assertEqual(group["progressHistory"], history)

    def test_same_day_progress_on_closed_task_is_visible_without_previously_opening_reminders(self):
        task = self.task(remaining=13, stage="completed")
        TaskProcessRecord.objects.create(task=task, action="progress", content_html="<p>登记后完成</p>",
            content_text="登记后完成", task_version=task.version)
        group = self.read()[str(self.department.pk)]
        self.assertEqual(group["pool"]["items"], [])
        self.assertEqual(group["items"], [])
        self.assertEqual(group["progressHistory"][0]["progressRecordedAt"], "2026-11-17T12:00:00+08:00")
        with patch("django.utils.timezone.now", return_value=self.now + timedelta(days=1)):
            group = self.read(day="2026-11-18")[str(self.department.pk)]
            self.assertEqual(group["items"], [])
            self.assertEqual(len(group["progressHistory"]), 1)
        with patch.object(api, "can_view_task", return_value=False):
            self.assertEqual(self.read()[str(self.department.pk)]["progressHistory"], [])
        self.assertEqual(self.read(user="other-1"), {})

    def test_reassignment_deletion_and_loss_of_content_access_override_retention(self):
        task = self.task()
        self.read()
        TaskItem.objects.filter(pk=task.pk).update(assignee_department=self.child)
        self.assertEqual(self.read()[str(self.department.pk)]["items"], [])
        with patch.object(api, "can_view_task", return_value=False):
            for group in self.read().values():
                self.assertEqual(group["items"], [])
                self.assertEqual(group["pool"]["items"], [])
        TaskItem.objects.filter(pk=task.pk).update(is_deleted=True)
        self.assertEqual(self.read()[str(self.child.pk)]["items"], [])

    def test_senders_manual_note_does_not_discharge_receiving_departments_report(self):
        from .task_dashboard import task_dashboard
        receiver = self.f.make_auth_department("接收部门", manager_user_id="other-1")
        task = self.task("发起方备注不能代替汇报", outgoing=True)
        TaskItem.objects.filter(pk=task.pk).update(assignee_department=receiver, assignee_user_id="")
        task.refresh_from_db()
        self.read(ids=[receiver.pk], user="other-1")
        response = api.task_process_records(self.f.request("post", f"/tasks/{task.pk}/process-records", {
            "action": "progress", "contentHtml": "<p>请接收部门按期汇报</p>",
            "taskVersion": task.version, "expectedWorkflowStage": task.workflow_stage}), task.pk)
        self.assertEqual(response.status_code, 201, response.content)
        group = self.read(ids=[receiver.pk], user="other-1")[str(receiver.pk)]
        self.assertTrue(group["items"][0]["needsResponse"])
        self.assertEqual(group["progressHistory"], [])
        response = task_dashboard(self.f.request("get", "/dashboard?section=todo", user_id="other-1"))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([row["task"]["id"] for row in self.f.payload(response)["dashboard"]["departmentReminders"]], [str(task.pk)])
        task.refresh_from_db()
        response = api.task_process_records(self.f.request("post", f"/tasks/{task.pk}/process-records", {
            "action": "progress", "contentHtml": "<p>接收部门实际汇报</p>", "taskVersion": task.version,
            "expectedWorkflowStage": task.workflow_stage, "reminderContext": {
                "kind": "department", "departmentId": str(receiver.pk), "date": self.today.isoformat()},
        }, user_id="other-1"), task.pk)
        self.assertEqual(response.status_code, 201, response.content)
        group = self.read(ids=[receiver.pk], user="other-1")[str(receiver.pk)]
        self.assertFalse(group["items"][0]["needsResponse"])
        self.assertEqual(len(group["progressHistory"]), 1)
        self.assertEqual(TaskProcessRecord.objects.filter(task=task).count(), 2)

    def test_outgoing_person_task_retains_its_progress_display(self):
        task = self.task("部门交办个人", outgoing=True)
        self.read()
        response = api.task_process_records(self.f.request("post", f"/tasks/{task.pk}/process-records", {
            "action": "progress", "contentHtml": "<p>个人任务跟进</p>",
            "taskVersion": task.version, "expectedWorkflowStage": task.workflow_stage}), task.pk)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(TaskProcessRecord.objects.get(task=task).reporting_department_id, "")
        group = self.read()[str(self.department.pk)]
        self.assertTrue(group["items"][0]["progressRecorded"])
        self.assertEqual(group["items"][0]["relationship"], "outgoing")

    def test_report_keeps_its_department_after_permission_change_and_task_transfer(self):
        task = self.task()
        self.read()
        response = self.progress_reply(task, content="<p>原部门已汇报</p>")
        self.assertEqual(response.status_code, 201, response.content)
        record = TaskProcessRecord.objects.get(task=task)
        self.assertEqual(record.reporting_department_id, str(self.department.pk))
        TaskDepartmentTreePermission.objects.filter(department=self.department, target_id="admin-1").delete()
        TaskDepartmentTreePermission.objects.create(department=self.department, scope_type="employee",
            target_id="other-1", permission_level="manage")
        group = self.read(ids=[self.department.pk], user="other-1")[str(self.department.pk)]
        self.assertFalse(group["items"][0]["needsResponse"], "a legitimate past report survives role changes")
        receiver = self.f.make_auth_department("接手部门", manager_user_id="other-1")
        TaskItem.objects.filter(pk=task.pk).update(assignee_department=receiver, assignee_user_id="")
        group = self.read(ids=[receiver.pk], user="other-1")[str(receiver.pk)]
        self.assertTrue(group["items"][0]["needsResponse"], "the former department's report cannot discharge the receiver")
        self.assertEqual(group["progressHistory"], [])
        record.refresh_from_db()
        self.assertEqual(record.reporting_department_id, str(self.department.pk))

    def test_receiver_can_register_progress_without_editing_source_or_reading_its_other_tasks(self):
        receiver = self.f.make_auth_department("接收部门", manager_user_id="other-1")
        task = self.task("交办给接收部门", outgoing=True)
        private = self.task("保留在发出部门", outgoing=True)
        TaskItem.objects.filter(pk=task.pk).update(assignee_department=receiver, assignee_user_id="")
        group = self.read(ids=[receiver.pk], user="other-1")[str(receiver.pk)]
        self.assertEqual([row["task"]["id"] for row in group["items"]], [str(task.pk)])
        item = group["items"][0]["task"]
        self.assertFalse(item["canEditTask"])
        self.assertIn("progress", item["availableProcessActions"])
        denied = api.task_item(self.f.request("get", f"/tasks/{private.pk}", user_id="other-1"), private.pk)
        self.assertIn(denied.status_code, (403, 404))

    def test_company_assignment_reaches_receiving_supervisor_until_reassigned(self):
        receiver = self.f.make_auth_department("接收部门", manager_user_id="other-1")
        task = self.task(department=receiver, pending=True)
        private = self.task("其他部门的任务")
        def group():
            return self.read(ids=[receiver.pk], user="other-1")[str(receiver.pk)]
        data = group()
        self.assertEqual([r["task"]["id"] for r in data["pool"]["items"]], [str(task.pk)])
        self.assertEqual([r["task"]["id"] for r in data["items"]], [str(task.pk)])
        self.assertFalse(data["items"][0]["task"]["canEditTask"])
        TaskItem.objects.filter(pk=task.pk).update(acceptance_state="accepted")
        response = api.task_process_records(self.f.request("post", f"/tasks/{task.pk}/process-records", {
            "action":"progress", "contentHtml":"<p>已跟进</p>", "taskVersion":task.version,
            "expectedWorkflowStage":task.workflow_stage}, user_id="other-1"), task.pk)
        self.assertIn(response.status_code, (200, 201), response.content)
        self.assertTrue(group()["items"][0]["progressRecorded"])
        TaskItem.objects.filter(pk=task.pk).update(assignee_department=self.department)
        self.assertEqual(group()["items"], [])
        for row in (task, private):
            response = api.task_item(self.f.request("get", f"/tasks/{row.pk}", user_id="other-1"), row.pk)
            self.assertIn(response.status_code, (403, 404))

    def test_no_department_permission_or_obsolete_date_cannot_admit(self):
        self.task(pending=True)
        self.assertEqual(self.read(user="other-1"), {})
        self.assertEqual(TaskDepartmentCollaborationEntry.objects.count(), 0)
        data = self.read(day="2026-11-16")[str(self.department.pk)]
        self.assertEqual(data["items"], [])
        self.assertEqual(len(data["pool"]["items"]), 1)
        self.assertEqual(TaskDepartmentCollaborationEntry.objects.count(), 0)

    def test_old_reference_only_drag_is_rejected_without_changing_body(self):
        task = self.task()
        original = TaskTreeNode.objects.create(task=task, tree_scope="company")
        TaskItem.objects.filter(pk=task.pk).update(original_node=original)
        payload = {"mode": "copy", "copyBehavior": "reference", "includeDescendants": False,
            "destinationNodeVersions": {},
            "sourceDepartmentInbox": {"departmentId": str(self.department.pk)},
            "sources": [{"kind": "task", "id": str(task.pk), "taskVersion": task.version}],
            "treeScope": "department", "treeDepartmentId": str(self.department.pk), "placement": "inside"}
        response = api.tree_nodes_batch_transfer(self.f.request("post", "/tree-nodes/batch-transfer", payload))
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(self.f.payload(response)["code"], "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        self.assertEqual(TaskItem.objects.count(), 1)
        self.assertEqual(TaskTreeNode.objects.filter(task=task, tree_department=self.department).count(), 0)
        task.refresh_from_db()
        self.assertEqual(task.original_node_id, original.pk)
        self.assertEqual(task.estimated_completion_date, self.today + timedelta(days=10))
        payload["sources"][0]["taskVersion"] = task.version + 1
        response = api.tree_nodes_batch_transfer(self.f.request("post", "/tree-nodes/batch-transfer", payload))
        self.assertEqual(response.status_code, 409, response.content)
        self.assertEqual(TaskTreeNode.objects.count(), 1)

    def test_invalid_queries_are_rejected(self):
        for query in ["departmentIds=", "departmentIds=x", "departmentIds=-1", "departmentIds=1&userId=other-1",
                      "departmentIds=1&departmentIds=2"]:
            response = hub.department_work(self.f.request("get", "/department-work?" + query))
            self.assertEqual(response.status_code, 400, response.content)

    def test_old_drag_with_invalid_target_versions_cannot_bypass_atomic_acceptance(self):
        task = self.task()
        for versions in [None, [], "invalid"]:
            response = api.tree_nodes_batch_transfer(self.f.request("post", "/tree-nodes/batch-transfer", {
                "mode": "copy", "copyBehavior": "reference", "sourceDepartmentInbox": {"departmentId": str(self.department.pk)},
                "sources": [{"kind": "task", "id": str(task.pk), "taskVersion": task.version}],
                "treeScope": "department", "treeDepartmentId": str(self.department.pk), "destinationNodeVersions": versions}))
            self.assertEqual(response.status_code, 409, response.content)
            self.assertEqual(self.f.payload(response)["code"], "POOL_ACCEPTANCE_COMMAND_REQUIRED")
        self.assertEqual(TaskTreeNode.objects.count(), 0)
