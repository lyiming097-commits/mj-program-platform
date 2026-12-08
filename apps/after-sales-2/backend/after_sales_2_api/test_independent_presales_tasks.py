"""API regression tests. All data is isolated by Django's test database."""
import json
import uuid
from datetime import date
from decimal import Decimal
from unittest.mock import patch
from unittest import skipUnless
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.test import RequestFactory, TestCase, TransactionTestCase
from django.db import connection, connections, close_old_connections
from django.urls import resolve
from platform_auth.robot_messages import RobotMessageError
from . import presales_tasks as api
from .models import PresalesTask, PresalesWorkLog, PresalesTaskReview, ProjectEvent, ServiceProject
from .tests import RequestMixin


class IndependentPresalesTasksTests(RequestMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.project = ServiceProject.objects.create(code="PT-TEST", name="测试项目", service_type="presales", status="in_progress")
        self.other = ServiceProject.objects.create(code="PT-OTHER", name="其他项目", service_type="presales", status="in_progress")
        self.org = patch.object(api, "get_auth_organization_snapshot", return_value=([], [
            {"userId": "designer", "name": "设计人员"}, {"userId": "reviewer", "name": "审核人员"},
        ], 1))
        self.org.start()
        self.addCleanup(self.org.stop)

    def create(self, **extra):
        payload = {"projectId": self.project.pk, "title": "方案设计", "assigneeUserId": "designer",
                   "requiresReview": False, "plannedStartDate": "2026-11-08", "plannedEndDate": "2026-11-13", **extra}
        r = api.tasks(self.request("post", "/", payload, proxy=True))
        self.assertEqual(r.status_code, 201, r.content)
        return self.data(r)["item"]

    def transition(self, item, action, **extra):
        return api.task_transition(self.request("post", "/", {"expectedRevision": item["revision"], "action": action, **extra}, user_id=item["assigneeUserId"] if isinstance(action,str) and action in {"start","pause","resume","submit","complete","withdraw"} else "system-admin"), item["id"])

    def reminder(self, item, payload, **request_options):
        return api.task_reminder(self.request("post", "/", payload, **request_options), item["id"])

    def test_urgency_mapping_filter_order_board_stats_and_export_profile(self):
        items = [self.create(title=priority, priority=priority, urgency="一般")
                 for priority in ("critical", "urgent", "normal", "low")]
        self.assertEqual([item["urgencyLevel"] for item in items], ["非常紧急", "紧急", "一般", "一般"])
        response = self.data(api.options(self.request("get", "/")))
        self.assertIn("urgencyLevel", response["supportedFilters"])
        self.assertIn("urgencyLevel", response["writableFields"])
        listed = self.data(api.tasks(self.request("get", "/?urgencyLevel=一般&orderBy=urgencyLevel")))
        self.assertEqual({r["priority"] for r in listed["items"]}, {"normal", "low"})
        ordered = self.data(api.tasks(self.request("get", "/?orderBy=urgencyLevel")))["items"]
        self.assertEqual([r["urgencyLevel"] for r in ordered], ["非常紧急", "紧急", "一般", "一般"])
        board = self.data(api.board(self.request("get", "/?period=all&urgencyLevel=一般")))
        self.assertEqual(board["total"], 2)
        self.assertEqual(sum(column["total"] for column in board["columns"]), 2)
        stats = self.data(api.statistics(self.request("get", "/?period=all&groupBy=urgencyLevel")))
        self.assertEqual({g["label"]: g["taskCount"] for g in stats["groups"]}, {"一般": 2, "紧急": 1, "非常紧急": 1})
        export = api.export_tasks(self.request("get", "/?exportProfile=presales-desktop-v2&urgencyLevel=一般"))
        self.assertEqual(export["X-Presales-Export-Profile"], "presales-desktop-v2")
        import csv, io
        rows = list(csv.reader(io.StringIO(b"".join(export.streaming_content).decode("utf-8-sig"))))
        self.assertNotIn("优先级", rows[0])
        self.assertIn("项目类型", rows[0])
        self.assertEqual(len(rows), 3)
        self.assertEqual({r[rows[0].index("紧急程度")] for r in rows[1:]}, {"一般"})
        legacy = api.export_tasks(self.request("get", "/"))
        self.assertIn("优先级", b"".join(legacy.streaming_content).decode())
        self.assertEqual(self.data(api.tasks(self.request("get", "/?priority=normal")))["total"], 1)

    def test_urgency_explicit_write_conflict_audit_and_legacy_preservation(self):
        item = self.create(priority="low", urgency="紧急")
        task = PresalesTask.objects.get(pk=item["id"])
        task.completion_snapshot = {"priority": "low", "urgency": "紧急"}
        task.save(update_fields=["completion_snapshot"])
        response = api.task_item(self.request("patch", "/", {"expectedRevision":item["revision"], "title":"只改标题"}), item["id"])
        self.assertEqual(response.status_code, 200, response.content)
        current = self.data(response)["item"]
        self.assertEqual((current["priority"], current["urgency"], current["urgencyLevel"]), ("low", "紧急", "一般"))
        for extra in ({"priority":"low"}, {"urgency":"一般"}):
            response = api.task_item(self.request("patch", "/", {"expectedRevision":current["revision"], "urgencyLevel":"非常紧急", **extra}), item["id"])
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.data(response)["code"], "URGENCY_LEVEL_CONFLICT")
        response = api.task_item(self.request("patch", "/", {"expectedRevision":current["revision"], "urgencyLevel":"非常紧急"}), item["id"])
        self.assertEqual(response.status_code, 200, response.content)
        current = self.data(response)["item"]
        self.assertEqual((current["priority"], current["urgency"]), ("critical", "非常紧急"))
        event = ProjectEvent.objects.filter(project=self.project).latest("id")
        self.assertEqual(event.after_values["urgencyChange"]["before"]["priority"], "low")
        task.refresh_from_db()
        self.assertEqual(task.completion_snapshot, {"priority":"low", "urgency":"紧急"})
        stale = api.task_item(self.request("patch", "/", {"expectedRevision":item["revision"], "urgencyLevel":"一般"}), item["id"])
        self.assertEqual(stale.status_code, 409)
        bad = api.tasks(self.request("get", "/?urgencyLevel=低"))
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.create(urgencyLevel="紧急")["priority"], "urgent")

    def test_self_review_is_rejected_on_create_update_and_legacy_submission(self):
        for requires_review in (True, False):
            response = api.tasks(self.request("post", "/", {"projectId": self.project.pk,
                "title": "禁止自审", "assigneeUserId": "designer", "reviewerUserId": "designer",
                "requiresReview": requires_review, "plannedStartDate": "2026-11-08", "plannedEndDate": "2026-11-13"}))
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(self.data(response)["code"], "TASK_SELF_REVIEW_FORBIDDEN")
        self.assertEqual(PresalesTask.objects.count(), 0)
        item = self.create(requiresReview=True, reviewerUserId="reviewer")
        response = api.task_item(self.request("patch", "/", {"expectedRevision": item["revision"],
            "reviewerUserId": "designer"}), item["id"])
        self.assertEqual(response.status_code, 400)
        task = PresalesTask.objects.get(pk=item["id"])
        self.assertEqual(task.reviewer_user_id, "reviewer")
        task.status, task.reviewer_user_id = "in_progress", "designer"
        task.save()
        response = self.transition(item, "submit")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(task.reviews.exists())
        self.assertEqual(api.task_item(self.request("get", "/"), task.pk).status_code, 200)
        response = api.task_item(self.request("patch", "/", {"expectedRevision": task.revision,
            "reviewerUserId": "reviewer"}), task.pk)
        self.assertEqual(response.status_code, 200, response.content)
        response = self.transition(self.data(response)["item"], "submit")
        self.assertEqual(response.status_code, 200, response.content)

    def test_historical_self_review_pending_cannot_be_approved(self):
        item = self.create(requiresReview=True, reviewerUserId="reviewer")
        item = self.data(self.transition(item, "start"))["item"]
        item = self.data(self.transition(item, "submit"))["item"]
        task = PresalesTask.objects.get(pk=item["id"])
        task.assignee_user_id = "reviewer"
        task.save(update_fields=["assignee_user_id"])
        response = api.task_transition(self.request("post", "/", {"expectedRevision":item["revision"],
            "action":"approve"}, user_id="reviewer"), item["id"])
        self.assertEqual(response.status_code, 400)
        task.refresh_from_db()
        self.assertEqual(task.status, "pending_review")
        self.assertEqual(task.current_review.result, "pending")

    def test_reminder_sends_only_to_assignee_and_records_audit(self):
        item = self.create()
        message_request_id = str(uuid.uuid4())
        with patch.object(api, "RobotMessageClient") as client_class:
            client_class.return_value.send.return_value = {
                "status": "sending",
                "recipients": [{"kind": "person", "userId": "designer", "status": "pending"}],
            }
            response = self.reminder(item, {
                "messageRequestId": message_request_id,
                "expectedRevision": item["revision"],
            }, proxy=True)

        self.assertEqual(response.status_code, 200, response.content)
        result = self.data(response)
        self.assertEqual(result["recipientName"], "设计人员")
        self.assertEqual(result["notificationStatus"], "pending")
        sent = client_class.return_value.send.call_args.kwargs
        self.assertEqual(sent["user_ids"], ["designer"])
        self.assertEqual(sent["message_request_id"], message_request_id)
        self.assertIn("测试项目", sent["content"])
        self.assertIn("方案设计", sent["content"])
        self.assertEqual(sent["business_key"], f"presales-task:{item['id']}:reminder:{message_request_id}")
        event = ProjectEvent.objects.get(project_id=self.project.pk, event_type="presales_task", title="售前任务：催办")
        self.assertEqual(event.after_values["recipientUserId"], "designer")
        self.assertEqual(event.after_values["messageRequestId"], message_request_id)
        self.assertEqual(event.auth_user_id, "system-admin")
        self.assertEqual(event.actor_user_id, "actor-admin")

    def test_reminder_rejects_client_selected_recipients_and_terminal_tasks(self):
        item = self.create()
        payload = {"messageRequestId": str(uuid.uuid4()), "expectedRevision": item["revision"],
                   "userIds": ["attacker"]}
        with patch.object(api, "RobotMessageClient") as client_class:
            self.assertEqual(self.reminder(item, payload).status_code, 400)
            client_class.assert_not_called()

            row = PresalesTask.objects.get(pk=item["id"])
            row.status = "completed"
            row.save(update_fields=["status"])
            self.assertEqual(self.reminder(item, {
                "messageRequestId": str(uuid.uuid4()), "expectedRevision": item["revision"],
            }).status_code, 409)
            client_class.assert_not_called()

    def test_uncertain_reminder_result_does_not_report_success(self):
        item = self.create()
        message_request_id = str(uuid.uuid4())
        with patch.object(api, "RobotMessageClient") as client_class:
            client_class.return_value.send.side_effect = RobotMessageError(
                "尚未确认通知结果", code="ROBOT_RESULT_UNCERTAIN",
                message_request_id=message_request_id, uncertain=True,
            )
            response = self.reminder(item, {
                "messageRequestId": message_request_id,
                "expectedRevision": item["revision"],
            })

        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.data(response)["code"], "ROBOT_RESULT_UNCERTAIN")
        self.assertIn(message_request_id, self.data(response)["error"])
        self.assertFalse(ProjectEvent.objects.filter(project_id=self.project.pk, title="售前任务：催办").exists())

    def test_reminder_checks_access_revision_assignment_and_message_id_before_sending(self):
        item = self.create()
        payload = {"messageRequestId": str(uuid.uuid4()), "expectedRevision": item["revision"]}
        with patch.object(api, "RobotMessageClient") as client_class:
            denied = self.reminder(item, payload, user_id="stranger", admin=False)
            self.assertEqual(denied.status_code, 403)
            request = self.request("post", "/", payload)
            request.auth_token_claims = {"chn": "wechat-mini"}
            self.assertEqual(api.task_reminder(request, item["id"]).status_code, 403)
            with patch.object(api.views, "_visible_projects", return_value=(ServiceProject.objects.none(), None, None)):
                self.assertEqual(self.reminder(item, payload).status_code, 404)
            stale = self.reminder(item, {**payload, "expectedRevision": item["revision"] + 1})
            self.assertEqual(stale.status_code, 409)
            self.assertEqual(self.data(stale)["code"], "REVISION_CONFLICT")
            self.assertEqual(self.reminder(item, {**payload, "messageRequestId": "invalid"}).status_code, 400)
            PresalesTask.objects.filter(pk=item["id"]).update(assignee_user_id="", assignee_name="")
            self.assertEqual(self.reminder(item, payload).status_code, 409)
            client_class.assert_not_called()

    def test_reminder_rejects_failed_missing_and_unrecognized_delivery_results(self):
        item = self.create()
        cases = [([], "ROBOT_RECIPIENT_RESULT_MISSING"),
                 ([{"kind": "person", "userId": "other", "status": "accepted"}], "ROBOT_RECIPIENT_RESULT_MISSING")]
        for status, code in [("failed", "ROBOT_DELIVERY_FAILED"), ("unknown", "ROBOT_DELIVERY_UNKNOWN"),
                             ("", "ROBOT_RESULT_UNCERTAIN"), ("unexpected", "ROBOT_RESULT_UNCERTAIN")]:
            cases.append(([{"kind": "person", "userId": "designer", "status": status}], code))
        for recipients, code in cases:
            with self.subTest(code=code, recipients=recipients), patch.object(api, "RobotMessageClient") as client_class:
                client_class.return_value.send.return_value = {"recipients": recipients}
                response = self.reminder(item, {"messageRequestId": str(uuid.uuid4()), "expectedRevision": item["revision"]})
                self.assertEqual(response.status_code, 503)
                self.assertEqual(self.data(response)["code"], code)
        self.assertFalse(ProjectEvent.objects.filter(project_id=self.project.pk, title="售前任务：催办").exists())

    def test_reminder_retries_keep_message_id_and_payload_without_changing_task_revision(self):
        item = self.create()
        payload = {"messageRequestId": str(uuid.uuid4()), "expectedRevision": item["revision"]}
        with patch.object(api, "RobotMessageClient") as client_class:
            client_class.return_value.send.return_value = {
                "recipients": [{"kind": "person", "userId": "designer", "status": "accepted"}],
            }
            for _ in range(2):
                response = self.reminder(item, payload)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.data(response)["notificationStatus"], "accepted")
                self.assertEqual(self.data(response)["messageRequestId"], payload["messageRequestId"])
            calls = client_class.return_value.send.call_args_list
            self.assertEqual(calls[0], calls[1])
            self.assertEqual(calls[0].kwargs["message_request_id"], payload["messageRequestId"])
        self.assertEqual(PresalesTask.objects.get(pk=item["id"]).revision, item["revision"])

    def test_create_list_search_filters_and_proxy_audit(self):
        item = self.create(category="需求调研", priority="critical")
        row = PresalesTask.objects.get(pk=item["id"])
        self.assertEqual((row.created_by, row.created_actor_id), ("system-admin", "actor-admin"))
        self.assertEqual(item["weekLabel"], "2026年11月第2周")
        r = api.tasks(self.request("get", "/", query={"search": "测试项目", "priority": "critical", "pageSize": "1"}))
        self.assertEqual(self.data(r)["total"], 1)
        r = api.tasks(self.request("get", "/", query={"status": "completed"}))
        self.assertEqual(self.data(r)["total"], 0)

    def test_stale_version_rejected(self):
        item = self.create()
        req = lambda: self.request("patch", "/", {"expectedRevision": 1, "title": "修改"})
        self.assertEqual(api.task_item(req(), item["id"]).status_code, 200)
        self.assertEqual(api.task_item(req(), item["id"]).status_code, 409)

    def test_invalid_people_dates_and_payload(self):
        for extra in [{"assigneeUserId": "absent"}, {"plannedEndDate": "2026-11-01"},
                      {"plannedStartDate": "bad"}, {"requiresReview": "false"},
                      {"requiresReview": True}, {"title": ""}, {"title": "x"*256},
                      {"status": "completed"}, {"actualHours": 5}]:
            with self.subTest(extra=extra):
                payload = {"projectId": self.project.pk, "title": "测试", "assigneeUserId": "designer", "requiresReview": False,
                           "plannedStartDate": "2026-11-08", **extra}
                self.assertEqual(api.tasks(self.request("post", "/", payload)).status_code, 400)
        self.assertEqual(PresalesTask.objects.count(), 0)

    def test_tree_scope_cycles_and_delete(self):
        parent = self.create()
        child = self.create(parentId=parent["id"])
        r = api.task_item(self.request("patch", "/", {"expectedRevision": 1, "parentId": child["id"]}), parent["id"])
        self.assertEqual(r.status_code, 400)
        r = api.task_item(self.request("delete", "/", {"expectedRevision": 1}), parent["id"])
        self.assertEqual(r.status_code, 409)
        r = api.tasks(self.request("post", "/", {"projectId": self.other.pk, "title": "异项目", "assigneeUserId": "designer",
                                                 "requiresReview": False, "parentId": parent["id"]}))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(api.task_item(self.request("delete", "/", {"expectedRevision": 1}), child["id"]).status_code, 200)
        self.assertEqual(api.task_item(self.request("delete", "/", {"expectedRevision": 1}), parent["id"]).status_code, 200)
        self.assertEqual(self.data(api.tasks(self.request("get", "/")))["total"], 0)

    def test_completed_task_requires_reopen(self):
        item = self.create()
        item = self.data(self.transition(item, "start"))["item"]
        item = self.data(self.transition(item, "complete"))["item"]
        self.assertEqual(item["status"], "completed")
        self.assertIsNotNone(item["completedAt"])
        r = api.task_item(self.request("patch", "/", {"expectedRevision": item["revision"], "title": "改"}), item["id"])
        self.assertEqual(r.status_code, 409)
        item = self.data(self.transition(item, "reopen"))["item"]
        self.assertIsNone(item["completedAt"])
        self.assertEqual(item["status"], "in_progress")

    def test_pause_resume_and_invalid_transitions(self):
        item = self.create()
        self.assertEqual(self.transition(item, "complete").status_code, 409)
        item = self.data(self.transition(item, "start"))["item"]
        item = self.data(self.transition(item, "pause"))["item"]
        self.assertEqual(item["status"], "paused")
        item = self.data(self.transition(item, "resume"))["item"]
        self.assertEqual(item["status"], "in_progress")

    def test_review_snapshot_approver_and_immutable_pending(self):
        item = self.create(requiresReview=True, reviewerUserId="reviewer")
        item = self.data(self.transition(item, "start"))["item"]
        self.assertEqual(self.transition(item, "complete").status_code, 409)
        item = self.data(self.transition(item, "submit"))["item"]
        self.assertEqual(item["status"], "pending_review")
        review = PresalesTaskReview.objects.get()
        self.assertEqual(review.submitted_revision, item["revision"])
        self.assertEqual(self.transition(item, "approve").status_code, 403)
        self.assertEqual(api.task_item(self.request("patch", "/", {"expectedRevision": item["revision"], "reviewerUserId": "designer"}), item["id"]).status_code, 409)
        req = self.request("post", "/", {"expectedRevision": item["revision"], "action": "approve"}, user_id="reviewer")
        req.auth_actor_user_id = "actual-agent"
        r = api.task_transition(req, item["id"])
        self.assertEqual(r.status_code, 200, r.content)
        review.refresh_from_db()
        self.assertEqual(review.result, "approved")
        self.assertEqual(review.updated_actor_id, "actual-agent")
        self.assertEqual(self.data(r)["item"]["status"], "completed")
        detail = self.data(api.task_item(self.request("get", "/"), item["id"]))
        self.assertEqual(detail["reviews"][0]["submittedName"], review.submitted_name)
        self.assertEqual(detail["reviews"][0]["decidedName"], review.decided_name)
        self.assertEqual(api.task_transition(req, item["id"]).status_code, 409)

    def test_rejection_resubmission_and_withdrawal_history(self):
        item = self.create(requiresReview=True, reviewerUserId="reviewer")
        item = self.data(self.transition(item, "start"))["item"]
        item = self.data(self.transition(item, "submit"))["item"]
        req = lambda opinion: self.request("post", "/", {"expectedRevision": item["revision"], "action": "reject", "opinion": opinion}, user_id="reviewer")
        self.assertEqual(api.task_transition(req(""), item["id"]).status_code, 400)
        item = self.data(api.task_transition(req("请补充"), item["id"]))["item"]
        self.assertEqual(item["status"], "in_progress")
        item = self.data(self.transition(item, "submit"))["item"]
        self.assertEqual(list(PresalesTaskReview.objects.order_by("attempt").values_list("attempt", flat=True)), [1, 2])
        item = self.data(self.transition(item, "withdraw"))["item"]
        self.assertEqual(item["status"], "in_progress")
        self.assertEqual(list(PresalesTaskReview.objects.order_by("attempt").values_list("result", flat=True)), ["rejected", "withdrawn"])

    def test_worklog_decimal_idempotency_void_and_aggregate(self):
        item = self.create()
        payload = {"expectedRevision": 1, "hours": "1.25", "workDate": "2026-11-08", "requestKey": "once"}
        r = api.work_logs(self.request("post", "/", payload), item["id"])
        self.assertEqual(r.status_code, 201, r.content)
        log = self.data(r)["item"]
        r = api.work_logs(self.request("post", "/", payload), item["id"])
        self.assertTrue(self.data(r)["replayed"])
        r = api.work_logs(self.request("post", "/", {**payload, "hours": 2}), item["id"])
        self.assertEqual(r.status_code, 409)
        self.assertEqual(PresalesWorkLog.objects.count(), 1)
        item = self.data(api.task_item(self.request("get", "/"), item["id"]))["item"]
        self.assertEqual(Decimal(item["actualHours"]), Decimal("1.25"))
        r = api.work_log_item(self.request("delete", "/", {"expectedRevision": item["revision"]}), item["id"], log["id"])
        self.assertEqual(r.status_code, 200)
        item = self.data(api.task_item(self.request("get", "/"), item["id"]))["item"]
        self.assertEqual(Decimal(item["actualHours"]), 0)

    def test_worklog_validation_and_spoof_rejected(self):
        item = self.create()
        for val in ["NaN", "Infinity", "0", "-1", "24.01", "0.001", True]:
            r = api.work_logs(self.request("post", "/", {"expectedRevision": 1, "hours": val, "workDate": "2026-11-08", "requestKey": "x"}), item["id"])
            self.assertEqual(r.status_code, 400, r.content)
        r = api.work_logs(self.request("post", "/", {"expectedRevision": 1, "hours": "1", "workDate": "2026-11-08", "requestKey": "x", "contributorUserId": "other"}), item["id"])
        self.assertEqual(r.status_code, 400)

    def test_statistics_week_boundaries_and_no_hours_multiplication(self):
        item = self.create()
        for i, day in enumerate([1, 7, 14, 15, 21, 22, 30]):
            self.create(plannedStartDate=f"2026-11-{day:02d}", plannedEndDate=None)
        for i in range(2):
            PresalesWorkLog.objects.create(task_id=item["id"], contributor_user_id="designer", contributor_name="设计",
                work_date=date(2026,11,8), hours=Decimal("1.25"), request_key=str(i))
        r = api.statistics(self.request("get", "/", query={"year": "2026", "month": "11"}))
        result = self.data(r)
        self.assertEqual(result["summary"]["taskCount"], 8)
        self.assertEqual(Decimal(result["summary"]["actualHours"]), Decimal("2.50"))
        self.assertEqual([g["taskCount"] for g in result["groups"]], [2, 2, 2, 2])
        for period in ["month", "quarter", "year"]:
            for group in api.GROUPS:
                r = api.statistics(self.request("get", "/", query={"year": "2026", "month": "11", "quarter": "4", "period": period, "groupBy": group}))
                self.assertEqual(r.status_code, 200, r.content)

    def test_task_center_periods_functions_and_rejected_filter(self):
        with patch.object(api.timezone, "localdate", return_value=date(2026, 11, 5)):
            self.assertEqual(api.period_bounds({"period": "week"})[:2], (date(2026, 11, 2), date(2026, 11, 9)))
            first = self.create(category="概念方案", plannedStartDate="2026-11-02")
            self.create(category="视觉方案", plannedStartDate="2026-11-09")
            self.create(category="强弱电", plannedStartDate=None)
            report = self.data(api.statistics(self.request("get", "/", query={"period": "week", "groupBy": "category"})))
            self.assertEqual(report["summary"]["taskCount"], 1)
            self.assertTrue(set(["概念方案", "效果图方案", "验收竣工"]).issubset({g["label"] for g in report["groups"]}))
            report = self.data(api.statistics(self.request("get", "/", query={"period": "all", "groupBy": "category"})))
            self.assertEqual(report["summary"]["taskCount"], 3)
            self.assertEqual(report["unplannedCount"], 0)
            weekly = self.data(api.statistics(self.request("get", "/", query={"period": "all", "groupBy": "week"})))
            self.assertEqual(next(g for g in weekly["groups"] if g["key"] == "__unplanned__")["taskCount"], 1)
            PresalesTask.objects.filter(pk=first["id"]).update(status="in_progress", review_status="rejected")
            result = self.data(api.tasks(self.request("get", "/", query={"status": "rejected"})))
            self.assertEqual([r["id"] for r in result["items"]], [first["id"]])

    def test_statistics_combines_filters_before_each_group_and_deduplicates_totals(self):
        self.project.business_data = {"projectInfo": {"nature": ["集成", "家具"]}}
        self.project.save(update_fields=["business_data"])
        self.other.business_data = {"projectInfo": {"nature": "设备类项目"}}
        self.other.save(update_fields=["business_data"])
        first = self.create(title="目标方案", category="方案设计", plannedStartDate="2026-11-04")
        second = self.create(title="其他方案", category="施工图", assigneeUserId="reviewer", plannedStartDate="2026-11-05")
        self.create(title="目标方案", category="方案设计", projectId=self.other.pk, plannedStartDate="2026-11-04")
        self.create(title="目标方案", category="方案设计", plannedStartDate="2026-12-04", plannedEndDate=None)
        PresalesTask.objects.filter(pk=first["id"]).update(status="completed")
        PresalesTask.objects.filter(pk=second["id"]).update(status="in_progress")
        PresalesWorkLog.objects.create(task_id=first["id"], contributor_user_id="designer", contributor_name="设计人员", work_date=date(2026,11,4), hours=Decimal("3.50"), request_key="report-test")
        query = {"period": "month", "year": 2026, "month": 11, "projectId": self.project.pk,
                 "category": "方案设计", "assigneeUserId": "designer", "status": "completed", "search": "目标"}
        for dimension, labels in [("category", {"方案设计"}), ("assignee", {"设计人员"}), ("project", {self.project.name}), ("nature", {"集成", "家具"})]:
            result = self.data(api.statistics(self.request("get", "/", query={**query, "groupBy": dimension})))
            summary = result["summary"]
            self.assertEqual((summary["taskCount"], summary["completedCount"], summary["inProgressCount"], summary["completionRate"]), (1,1,0,100))
            self.assertEqual(Decimal(summary["actualHours"]), Decimal("3.50"))
            populated = [g for g in result["groups"] if g["taskCount"]]
            self.assertEqual({g["label"] for g in populated}, labels)
            self.assertTrue(all(g["taskCount"] == 1 and Decimal(g["actualHours"]) == Decimal("3.50") for g in populated))
            empty = self.data(api.statistics(self.request("get", "/", query={**query, "groupBy": dimension, "search": "无匹配名称"})))
            self.assertEqual(empty["summary"]["taskCount"], 0)
            self.assertFalse(any(g["taskCount"] for g in empty["groups"]))
        broader = self.data(api.statistics(self.request("get", "/", query={"period":"month", "year":2026, "month":11, "groupBy":"project"})))
        self.assertEqual(broader["summary"]["taskCount"], 3)
        self.assertEqual(len(broader["groups"]), 2)

    def test_csv_uses_scope_filters_and_prevents_formula(self):
        self.create(title="=SUM(1,2)")
        r = api.export_tasks(self.request("get", "/", query={"search": "=SUM"}))
        text = b"".join(r.streaming_content).decode("utf-8-sig")
        self.assertIn("'=SUM(1,2)", text)
        r = api.export_tasks(self.request("get", "/", query={"status": "completed"}))
        self.assertNotIn("SUM", b"".join(r.streaming_content).decode())

    def test_missing_role_and_mobile_channel_denied(self):
        for fn, args in [(api.tasks, ()), (api.options, ()), (api.statistics, ()), (api.export_tasks, ())]:
            self.assertEqual(fn(self.request("get", "/", user_id="stranger", admin=False), *args).status_code, 403)
        req = self.request("get", "/")
        req.auth_token_claims = {"chn": "wechat-mini"}
        self.assertEqual(api.tasks(req).status_code, 403)

    def test_crm_scope_applies_to_read_write_and_reporting(self):
        item = self.create()
        with patch.object(api.views, "_visible_projects", return_value=(ServiceProject.objects.none(), None, None)):
            self.assertEqual(self.data(api.tasks(self.request("get", "/")))["total"], 0)
            self.assertEqual(api.task_item(self.request("get", "/"), item["id"]).status_code, 404)
            self.assertEqual(api.task_item(self.request("patch", "/", {"expectedRevision": 1, "title": "非法"}), item["id"]).status_code, 404)
            self.assertEqual(self.data(api.options(self.request("get", "/")))["projects"], [])
            self.assertEqual(self.data(api.statistics(self.request("get", "/")))["summary"]["taskCount"], 0)

    def test_routes_resolve(self):
        for path in ["", "/options", "/statistics", "/export", "/1", "/1/transition", "/1/reminder", "/1/work-logs", "/1/work-logs/2"]:
            self.assertTrue(resolve("/api/after-sales-2/presales/tasks" + path).url_name.startswith("presales-task"))

    def test_regular_business_role_proxy_and_revocation(self):
        from .models import AppPermissionRule
        grant = AppPermissionRule.objects.create(permission="sales", scope_type="employee", target_id="designer")
        req = self.request("get", "/", user_id="designer", admin=False, proxy=True)
        r = api.tasks(req)
        self.assertEqual(r.status_code, 200, r.content)
        grant.delete()
        req = self.request("get", "/", user_id="designer", admin=False, proxy=True)
        self.assertEqual(api.tasks(req).status_code, 403)

    def test_project_ended_and_cross_node_rejected(self):
        from .models import ProjectNode
        node = ProjectNode.objects.create(project=self.other, node_key="other", name="其他节点", kind="delivery", sequence=1)
        payload = {"projectId": self.project.pk, "title": "测试", "assigneeUserId": "designer", "requiresReview": False, "nodeId": node.pk}
        self.assertEqual(api.tasks(self.request("post", "/", payload)).status_code, 400)
        item = self.create()
        self.project.status = "completed"
        self.project.save()
        self.assertEqual(self.transition(item, "start").status_code, 409)

    def test_unplanned_and_multi_nature_totals(self):
        self.project.business_data = {"projectInfo": {"nature": ["空间", "设备"]}}
        self.project.save()
        self.create()
        self.create(plannedStartDate=None, plannedEndDate=None)
        result = self.data(api.statistics(self.request("get", "/", query={"year": 2026, "month": 11, "groupBy": "nature"})))
        self.assertEqual(result["summary"]["taskCount"], 1)
        self.assertEqual(result["unplannedCount"], 1)
        self.assertEqual(len(result["groups"]), 2)
        self.assertEqual([g["taskCount"] for g in result["groups"]], [1,1])
        for query in [{"year": "bad"}, {"year": "9999"}, {"month": 13}, {"quarter": 0}, {"period": "day"}, {"groupBy": "no"}]:
            self.assertEqual(api.statistics(self.request("get", "/", query=query)).status_code, 400)

    def test_worklog_other_user_cannot_void(self):
        item = self.create()
        payload = {"expectedRevision": 1, "hours": "2", "workDate": "2026-11-08", "requestKey": "own"}
        log = self.data(api.work_logs(self.request("post", "/", payload), item["id"]))["item"]
        r = api.work_log_item(self.request("delete", "/", {"expectedRevision": 2}, user_id="other"), item["id"], log["id"])
        self.assertEqual(r.status_code, 403)

    def test_malformed_body_and_audit_events(self):
        from .models import ProjectEvent
        req = self.request("post", "/")
        req._body = b"[]"
        self.assertEqual(api.tasks(req).status_code, 400)
        item = self.create()
        self.transition(item, "start")
        events = ProjectEvent.objects.filter(project=self.project, event_type="presales_task")
        self.assertEqual(events.count(), 2)
        self.assertEqual(events.order_by("pk").first().actor_user_id, "actor-admin")


    def test_invalid_transition_payload_and_large_project_filter(self):
        item = self.create()
        for action in (None, [], {}, True):
            response = self.transition(item, action)
            self.assertEqual(response.status_code, 400, response.content)
        for project_id in ("0", "-1", "x", "9"*100, "9223372036854775808"):
            response = api.tasks(self.request("get", "/", query={"projectId": project_id}))
            self.assertEqual(response.status_code, 400, response.content)

    def test_organization_outage_is_atomic(self):
        from .org_client import AuthOrgClientError
        payload = {"projectId": self.project.pk, "title": "目录故障", "assigneeUserId": "designer", "requiresReview": False}
        with patch.object(api, "get_auth_organization_snapshot", side_effect=AuthOrgClientError("目录不可用")):
            response = api.tasks(self.request("post", "/", payload))
            self.assertEqual(response.status_code, 503)
        self.assertEqual(PresalesTask.objects.count(), 0)

    def test_child_reopen_requires_parent_reopen(self):
        parent = self.create()
        child = self.create(parentId=parent["id"])
        for item in (child, parent):
            item = self.data(self.transition(item, "start"))["item"]
            completed = self.data(self.transition(item, "complete"))["item"]
            if item["id"] == child["id"]:
                child = completed
            else:
                parent = completed
        self.assertEqual(self.transition(child, "reopen").status_code, 409)
        self.assertEqual(self.transition(parent, "reopen").status_code, 200)
        self.assertEqual(self.transition(child, "reopen").status_code, 200)

    def test_year_boundary_and_legacy_nature_shape(self):
        self.create(plannedStartDate="2026-12-31", plannedEndDate=None)
        self.project.business_data = {"projectInfo": {"nature": [{"legacy": "unknown"}, "", "设备"]}}
        self.project.save()
        result = self.data(api.statistics(self.request("get", "/", query={"year": 2026, "month": 12, "groupBy": "nature"})))
        self.assertEqual(result["endDateExclusive"], "2027-01-01")
        self.assertEqual(result["groups"][0]["label"], "设备")



    def test_real_crm_queryset_scope_covers_every_endpoint(self):
        allowed = ServiceProject.objects.create(code="CRM-ALLOWED", name="可见商机",
            service_type="presales", status="in_progress", source_crm_id="allowed",
            crm_snapshot={"stage": "方案渗透"})
        denied = ServiceProject.objects.create(code="CRM-DENIED", name="不可见商机",
            service_type="presales", status="in_progress", source_crm_id="denied",
            crm_snapshot={"stage": "方案渗透"})
        hidden = PresalesTask.objects.create(project=denied, code="HIDDEN", title="不可见任务",
            assignee_user_id="designer", assignee_name="设计", requires_review=False, review_status="not_required")
        visible = PresalesTask.objects.create(project=allowed, code="VISIBLE", title="可见任务",
            assignee_user_id="designer", assignee_name="设计", requires_review=False, review_status="not_required",
            planned_start_date=date(2026,11,3))
        def req(method="get", payload=None, query=None):
            request = self.request(method, "/", payload, query=query)
            request._after_sales_2_crm_ids = ["allowed"]
            return request
        result = self.data(api.tasks(req()))
        self.assertEqual([r["id"] for r in result["items"]], [visible.pk])
        self.assertEqual(api.task_item(req(), hidden.pk).status_code, 404)
        self.assertEqual(api.task_item(req("patch", {"expectedRevision": 1, "title": "非法"}), hidden.pk).status_code, 404)
        self.assertEqual(api.work_logs(req("post", {"expectedRevision": 1, "hours": 1, "workDate": "2026-11-03", "requestKey": "denied"}), hidden.pk).status_code, 404)
        self.assertEqual(api.task_transition(req("post", {"expectedRevision": 1, "action": "start"}), hidden.pk).status_code, 404)
        self.assertEqual(self.data(api.statistics(req(query={"year": 2026, "month": 11})))["summary"]["taskCount"], 1)
        options = self.data(api.options(req()))
        self.assertNotIn(denied.pk, [p["id"] for p in options["projects"]])
        csv = b"".join(api.export_tasks(req()).streaming_content).decode("utf-8-sig")
        self.assertIn("可见任务", csv)
        self.assertNotIn("不可见任务", csv)



@skipUnless(connection.vendor == "postgresql", "Real row locks require PostgreSQL")
class PresalesTaskConcurrencyTests(RequestMixin, TransactionTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.project = ServiceProject.objects.create(code="CONCURRENT", name="并发隔离测试", service_type="presales", status="in_progress")
        self.task = PresalesTask.objects.create(project=self.project, code="CONCURRENT-TASK",
            title="并发任务", assignee_user_id="designer", assignee_name="设计", requires_review=False,
            review_status="not_required")

    def race(self, invoke):
        barrier = Barrier(2)
        def worker():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return invoke()
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            return [f.result(timeout=30) for f in futures]

    def test_simultaneous_edits_one_conflict(self):
        def invoke():
            r = api.task_item(self.request("patch", "/", {"expectedRevision": 1, "title": "并发修改"}), self.task.pk)
            return r.status_code
        self.assertEqual(sorted(self.race(invoke)), [200,409])
        self.task.refresh_from_db()
        self.assertEqual(self.task.revision, 2)

    def test_simultaneous_identical_worklog_creates_once(self):
        def invoke():
            r = api.work_logs(self.request("post", "/", {"expectedRevision": 1, "hours": "1.50",
                "workDate": "2026-11-03", "requestKey": "same-request"}), self.task.pk)
            return r.status_code
        self.assertEqual(sorted(self.race(invoke)), [200,201])
        self.assertEqual(PresalesWorkLog.objects.count(), 1)

    def test_simultaneous_review_decisions_one_wins(self):
        self.task.status = "pending_review"
        self.task.requires_review = True
        self.task.reviewer_user_id = "system-admin"
        self.task.reviewer_name = "管理员"
        review = PresalesTaskReview.objects.create(task=self.task, attempt=1, submitted_by="designer",
            submitted_name="设计", submitted_at=api.timezone.now(),
            submitted_revision=1, snapshot={"title": "并发任务"}, reviewer_user_id="system-admin", reviewer_name="管理员")
        self.task.current_review = review
        self.task.save()
        def invoke():
            return api.task_transition(self.request("post", "/", {"expectedRevision": 1, "action": "approve"}), self.task.pk).status_code
        self.assertEqual(sorted(self.race(invoke)), [200,409])
        self.assertEqual(PresalesTaskReview.objects.get(pk=review.pk).result, "approved")


class PresalesTaskCompletionTests(RequestMixin, TestCase):
    """Additional workload/evidence regressions over isolated database records."""
    setUp = IndependentPresalesTasksTests.setUp
    create = IndependentPresalesTasksTests.create
    transition = IndependentPresalesTasksTests.transition
    def test_workload_hours_follow_contributor_date_and_not_reassignment(self):
        item = self.create(plannedStartDate="2026-10-01", plannedEndDate=None)
        api.work_logs(self.request("post", "/", {"expectedRevision": 1, "workDate": "2026-11-05", "hours": "2.50", "requestKey": "nov"}), item["id"])
        api.work_logs(self.request("post", "/", {"expectedRevision": 2, "workDate": "2026-10-05", "hours": "1.25", "requestKey": "oct"}), item["id"])
        api.task_item(self.request("patch", "/", {"expectedRevision": 3, "assigneeUserId": "reviewer"}), item["id"])
        report = self.data(api.workload(self.request("get", "/", query={"year":2026,"month":11})))
        self.assertEqual(report["summary"]["taskCount"], 0)
        self.assertEqual(report["summary"]["actualHours"], "2.50")
        self.assertEqual(report["items"][0]["userId"], "system-admin")
        self.assertEqual(report["items"][0]["contributedTaskCount"], 1)
        detail = self.data(api.workload(self.request("get", "/", query={"year":2026,"month":11,"personId":"system-admin"})))
        self.assertEqual(len(detail["workLogs"]), 1)
        self.assertEqual(detail["tasks"], [])

    def test_role_metadata_deadline_and_full_workload_summary(self):
        from .models import ProjectNode
        from datetime import datetime
        from zoneinfo import ZoneInfo
        self.project.owner_user_id, self.project.owner_name = "sales", "业务员"
        self.project.business_data = {"projectInfo":{"nature":["设备", "空间"], "urgency":"紧急"}}
        self.project.save()
        # Direct fixture needs the full required node fields from the real model defaults.
        ProjectNode.objects.create(project=self.project, node_key="early-approval", name="立项", sequence=1,
            business_data={"projectLeads":{"solution":{"userId":"lead","name":"方案负责人"}}})
        item = self.create(plannedStartDate="2026-11-01", plannedEndDate="2026-11-05")
        with patch("django.utils.timezone.now", return_value=datetime(2026,11,5,16,tzinfo=ZoneInfo("UTC"))):
            result = self.data(api.tasks(self.request("get", "/")))["items"][0]
        self.assertEqual(result["deadlineLabel"], "超期 1 天")
        self.assertEqual(result["salesName"], "业务员")
        self.assertEqual(result["projectNatures"], ["设备", "空间"])
        self.assertEqual(result["solutionOwners"][0]["name"], "方案负责人")
        for _ in range(3):
            self.create()
        result = self.data(api.workload(self.request("get", "/", query={"year":2026,"month":11,"pageSize":1})))
        self.assertEqual(result["summary"]["taskCount"], 4)

    def test_inactive_employee_is_not_assignable(self):
        with patch.object(api, "get_auth_organization_snapshot", return_value=([],[{"userId":"designer","name":"离职", "status":"inactive"}],1)):
            response = api.tasks(self.request("post", "/", {"projectId":self.project.pk,"title":"无效人员","assigneeUserId":"designer","requiresReview":False}))
        self.assertEqual(response.status_code,400)

    def test_write_requires_live_crm_permission(self):
        self.project.source_crm_id = "revoked"
        self.project.crm_snapshot = {"stage":"方案渗透"}
        self.project.save()
        from .services import DomainValidationError
        req = self.request("post", "/", {"projectId":self.project.pk,"title":"禁止","assigneeUserId":"designer","requiresReview":False})
        req._after_sales_2_crm_ids = ["revoked"]
        with patch.object(api,"assert_crm_project_access",side_effect=DomainValidationError("权限已收回", status=403)):
            self.assertEqual(api.tasks(req).status_code,403)
        self.assertFalse(PresalesTask.objects.exists())

    def test_task_archive_and_review_feedback_are_scoped_and_immutable(self):
        import tempfile
        from django.test import override_settings
        from django.core.files.uploadedfile import SimpleUploadedFile
        from . import attachment_views as files
        from .models import PrivateAttachment
        item = self.create(requiresReview=True, reviewerUserId="reviewer")
        def upload(kind, pk, user="system-admin"):
            req = self.factory.post("/", {"targetType":kind,"targetId":pk,"file":SimpleUploadedFile("evidence.txt", b"isolated evidence", content_type="text/plain")})
            identity = self.request("post","/",user_id=user)
            for name in vars(identity):
                if name.startswith("auth_"):
                    setattr(req,name,getattr(identity,name))
            return files.attachments_collection(req)
        with tempfile.TemporaryDirectory() as directory, override_settings(MEDIA_ROOT=directory):
            uploaded = upload("presales_task",item["id"])
            self.assertEqual(uploaded.status_code,201,uploaded.content)
            attachment_id = self.data(uploaded)["item"]["id"]
            item = self.data(api.task_item(self.request("get","/"),item["id"]))["item"]
            item = self.data(self.transition(item,"start"))["item"]
            item = self.data(self.transition(item,"submit"))["item"]
            review = PresalesTaskReview.objects.get(task_id=item["id"])
            self.assertEqual(review.snapshot["archiveIds"],[attachment_id])
            self.assertEqual(upload("presales_task",item["id"]).status_code,409)
            self.assertEqual(upload("presales_review",review.pk).status_code,409)
            self.assertEqual(upload("presales_review",review.pk,"reviewer").status_code,201)
            item = self.data(api.task_transition(self.request("post","/",{"expectedRevision":item["revision"],"action":"reject","opinion":"请修改"},user_id="reviewer"),item["id"]))["item"]
            self.assertEqual(upload("presales_review",review.pk,"reviewer").status_code,409)
            self.assertEqual(files.attachment_item(self.request("delete","/"),attachment_id).status_code,409)
            self.assertTrue(PrivateAttachment.objects.filter(pk=attachment_id).exists())
            self.assertEqual(api.task_item(self.request("delete","/",{"expectedRevision":item["revision"]}),item["id"]).status_code,409)
