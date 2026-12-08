import json
from datetime import datetime
from unittest.mock import patch

from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone

from . import statistics
from .models import FeedbackCategory, FeedbackItem, FeedbackProcessRecord


def at(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class ProposalStatisticsTests(TestCase):
    def task(self, created="2026-10-05T00:00:00Z", **overrides):
        values = dict(title="统计测试", detail_html="", creator_user_id="creator", creator_name="发起人",
                      assignee_user_id="owner", assignee_name="负责人", workflow_stage="processing")
        values.update(overrides)
        item = FeedbackItem.objects.create(**values)
        FeedbackItem.objects.filter(pk=item.pk).update(created_at=at(created))
        return item

    def record(self, item, action="completed", when="2026-10-15T00:00:00Z", actor="worker", name="完成人", **extra):
        values = dict(from_stage="processing", to_stage="completed", actor_user_id=actor, actor_name=name)
        values.update(extra)
        row = FeedbackProcessRecord.objects.create(item=item, action=action, **values)
        FeedbackProcessRecord.objects.filter(pk=row.pk).update(created_at=at(when))
        return row

    def response(self, **params):
        request = RequestFactory().get("/api/feedback/statistics", params)
        request._feedback_app_permission = "user"
        return statistics.feedback_statistics(request)

    def data(self, **params):
        response = self.response(**params)
        self.assertEqual(response.status_code, 200, response.content)
        return json.loads(response.content)

    def test_default_month_is_beijing_even_when_global_timezone_is_utc(self):
        with override_settings(TIME_ZONE="UTC"), patch.object(statistics.timezone, "now", return_value=at("2026-09-30T16:00:00Z")):
            data = self.data()
        self.assertEqual(data["month"], "2026-10")
        self.assertEqual(data["creatorStates"], ["processing", "completed", "archived"])
        self.assertEqual(data["completerStates"], ["completed", "archived"])

    def test_creation_month_uses_half_open_beijing_boundaries_and_excludes_deleted(self):
        for created in ["2026-09-30T15:59:59Z", "2026-09-30T16:00:00Z", "2026-10-31T15:59:59Z", "2026-10-31T16:00:00Z"]:
            self.task(created=created)
        self.task(deleted_at=timezone.now())
        for state in ["review", "completed", "archived", "aborted"]:
            self.task(workflow_stage=state)
        self.task(workflow_status="aborted")
        self.assertEqual(self.data(month="2026-10")["creators"], [{
            "userId": "creator", "name": "发起人", "total": 4,
            "counts": {"processing": 2, "completed": 1, "archived": 1},
        }])

    def test_creator_counts_group_by_stable_id_not_name_and_sort_by_quantity(self):
        self.task(creator_user_id="one", creator_name="同名")
        self.task(creator_user_id="two", creator_name="同名")
        self.task(creator_user_id="two", creator_name="改过的姓名")
        self.task(creator_user_id="", creator_name="未知")
        rows = self.data(month="2026-10")["creators"]
        self.assertEqual([(row["userId"], row["total"]) for row in rows], [("two", 2), ("one", 1)])

    def test_completer_is_submission_actor_not_creator_confirmer_or_current_owner(self):
        item = self.task(created="2026-09-02T00:00:00Z", workflow_stage="archived", assignee_user_id="new-owner")
        self.record(item, actor="previous-owner", name="实际完成人")
        self.record(item, action="archived", when="2026-11-01T00:00:00Z", actor="creator", name="确认人", from_stage="completed", to_stage="archived")
        data = self.data(month="2026-10")
        self.assertEqual(data["creators"], [])
        self.assertEqual(data["completers"], [{
            "userId": "previous-owner", "name": "实际完成人", "total": 1,
            "counts": {"completed": 0, "archived": 1},
        }])
        self.assertEqual(self.data(month="2026-11")["completers"], [])

    def test_completion_month_boundaries_and_latest_submission_count_once(self):
        for when in ["2026-09-30T15:59:59Z", "2026-09-30T16:00:00Z", "2026-10-31T15:59:59Z", "2026-10-31T16:00:00Z"]:
            self.record(self.task(workflow_stage="completed"), when=when)
        item = self.task(workflow_stage="completed")
        self.record(item, when="2026-09-10T00:00:00Z")
        self.record(item, action="returned", when="2026-09-11T00:00:00Z", from_stage="completed", to_stage="processing")
        self.record(item, actor="second", name="再次完成人")
        rows = self.data(month="2026-10")["completers"]
        self.assertEqual([(row["userId"], row["total"]) for row in rows], [("worker", 2), ("second", 1)])
        self.assertEqual(self.data(month="2026-09")["completers"][0]["total"], 1)

    def test_return_invalidates_old_completion_and_tied_timestamps_use_record_id(self):
        item = self.task()
        self.record(item)
        self.record(item, action="returned", from_stage="completed", to_stage="processing")
        self.assertEqual(self.data(month="2026-10", completerStates="processing")["completers"], [])
        self.record(item, actor="again")
        FeedbackItem.objects.filter(pk=item.pk).update(workflow_stage="completed")
        self.assertEqual(self.data(month="2026-10")["completers"][0]["userId"], "again")

    def test_independent_state_multiselect_and_pending_abort_override(self):
        item = self.task(workflow_stage="completed")
        self.record(item)
        pending = self.record(item, action="abort_requested", from_stage="completed", to_stage="completed")
        FeedbackItem.objects.filter(pk=item.pk).update(pending_abort_record=pending)
        self.assertEqual(self.data(month="2026-10")["creators"], [])
        self.assertEqual(self.data(month="2026-10")["completers"], [])
        data = self.data(month="2026-10", creatorStates="processing,pending_abort", completerStates="pending_abort,aborted")
        self.assertEqual(data["creators"][0]["counts"], {"processing": 0, "pending_abort": 1})
        self.assertEqual(data["completers"][0]["counts"], {"pending_abort": 1, "aborted": 0})
        self.assertEqual(self.data(month="2026-10", creatorStates="none")["creators"], [])

    def test_missing_or_blank_submitter_and_deleted_tasks_do_not_invent_completion(self):
        self.task(workflow_stage="archived")
        self.record(self.task(workflow_stage="completed"), actor="")
        self.record(self.task(workflow_stage="completed", deleted_at=timezone.now()))
        self.assertEqual(self.data(month="2026-10")["completers"], [])

    def test_legacy_completion_transition_supported_but_archive_actor_is_not_completer(self):
        item = self.task(workflow_stage="archived")
        self.record(item, action="legacy_transition")
        self.record(item, action="legacy_transition", when="2026-10-16T00:00:00Z", actor="confirmer", from_stage="completed", to_stage="archived")
        self.assertEqual(self.data(month="2026-10")["completers"][0]["userId"], "worker")

    def test_category_multiselect_applies_to_creation_and_actual_completion_counts(self):
        one = FeedbackCategory.objects.create(name="问题分类一")
        two = FeedbackCategory.objects.create(name="问题分类二")
        for category in [one, two, two, None]:
            self.record(self.task(category=category, workflow_stage="completed"))
        self.record(self.task(category=one, workflow_stage="completed", deleted_at=timezone.now()))
        for params, expected in [({}, 4), ({"categoryIds": str(one.pk)}, 1),
                                 ({"categoryIds": f"{one.pk},{two.pk},{one.pk}"}, 3),
                                 ({"categoryIds": [str(one.pk), str(two.pk)]}, 3)]:
            data = self.data(month="2026-10", **params)
            self.assertEqual(data["creators"][0]["total"], expected)
            self.assertEqual(data["completers"][0]["total"], expected)
        for value in ["none", "", "9223372036854775807"]:
            data = self.data(month="2026-10", categoryIds=value)
            self.assertEqual(data["creators"], [])
            self.assertEqual(data["completers"], [])

    def test_categories_combine_with_month_and_current_state_without_changing_attribution(self):
        one = FeedbackCategory.objects.create(name="分类一")
        two = FeedbackCategory.objects.create(name="分类二")
        self.record(self.task(category=one, workflow_stage="archived", created="2026-09-01T00:00:00Z"), actor="earlier-owner")
        self.record(self.task(category=two, workflow_stage="completed"), actor="other")
        data = self.data(month="2026-10", categoryIds=str(one.pk), completerStates="archived")
        self.assertEqual(data["creators"], [])
        self.assertEqual([(row["userId"], row["total"]) for row in data["completers"]], [("earlier-owner", 1)])
        self.assertEqual(self.data(month="2026-10", categoryIds=str(one.pk), completerStates="completed")["completers"], [])

    def test_invalid_category_ids_are_rejected_without_database_overflow(self):
        for value in ["0", "-1", "1.5", "hello", "1,bad", "9223372036854775808", "9" * 100, ",", ",".join(str(value) for value in range(1, 102))]:
            response = self.response(month="2026-10", categoryIds=value)
            self.assertEqual(response.status_code, 400, value)

    def test_invalid_queries_fail_and_endpoint_enforces_access(self):
        for params in [dict(month=value) for value in ["", "2026-1", "2026-13", "0000-01", "9999-12", "hello"]] + [dict(creatorStates="bad"), dict(completerStates="completed,bad")]:
            self.assertEqual(self.response(**params).status_code, 400)
        request = RequestFactory().get("/api/feedback/statistics")
        request._feedback_app_permission = ""
        self.assertEqual(statistics.feedback_statistics(request).status_code, 403)
        request = RequestFactory().post("/api/feedback/statistics")
        self.assertEqual(statistics.feedback_statistics(request).status_code, 405)
        self.assertEqual(self.client.get("/api/feedback/statistics").status_code, 401)
        self.assertEqual(self.response(month="2026-10")["Cache-Control"], "private, no-store")
