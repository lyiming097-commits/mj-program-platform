"""Personal task-review exceptions; all requests and records are isolated."""
from unittest.mock import patch

from django.test import RequestFactory, TestCase

from . import presales_tasks as api
from .models import AppPermissionRule, PresalesTask, ProjectEvent, ServiceProject
from .services import DomainValidationError
from .task_review_policy import SELF_REVIEW_USER_IDS, allows_self_review
from .tests import RequestMixin


CHEN = "0557471237729016"


class PersonalTaskSelfReviewTests(RequestMixin, TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.project = ServiceProject.objects.create(
            code="SELF-REVIEW-TEST", name="个人例外隔离测试", service_type="presales", status="in_progress")
        org = patch.object(api, "get_auth_organization_snapshot", return_value=([], [
            {"userId": CHEN, "name": "陈子耀"},
            {"userId": "other", "name": "陈子耀"},
            {"userId": "reviewer", "name": "其他审核人"},
        ], 1))
        org.start()
        self.addCleanup(org.stop)

    def create_task(self, **extra):
        response = api.tasks(self.request("post", "/", {
            "projectId": self.project.pk, "title": "个人自审例外", "assigneeUserId": CHEN,
            "reviewerUserId": CHEN, "requiresReview": True, **extra}))
        self.assertEqual(response.status_code, 201, response.content)
        return self.data(response)["item"]

    def transition(self, item, action, *, user_id=CHEN, admin=True, proxy=False, **extra):
        return api.task_transition(self.request("post", "/", {
            "expectedRevision": item["revision"], "action": action, **extra,
        }, user_id=user_id, admin=admin, proxy=proxy), item["id"])

    def pending(self):
        item = self.create_task()
        for action in ("start", "submit"):
            response = self.transition(item, action)
            self.assertEqual(response.status_code, 200, response.content)
            item = self.data(response)["item"]
        return item

    def test_exact_user_id_and_server_options(self):
        self.assertEqual(SELF_REVIEW_USER_IDS, {CHEN})
        for value in ("陈子耀", "557471237729016", 557471237729016, "other", "", None):
            self.assertFalse(allows_self_review(value))
        self.assertTrue(allows_self_review(CHEN))
        response = api.options(self.request("get", "/"))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.data(response)["selfReviewUserIds"], [CHEN])

    def test_authorized_pair_update_submission_rejection_and_approval_are_audited(self):
        AppPermissionRule.objects.create(permission="sales", scope_type="employee", target_id=CHEN)
        item = self.create_task(reviewerUserId="reviewer")
        response = api.task_item(self.request("patch", "/", {
            "expectedRevision": item["revision"], "reviewerUserId": CHEN,
        }), item["id"])
        self.assertEqual(response.status_code, 200, response.content)
        item = self.data(response)["item"]
        for action in ("start", "submit", "reject", "submit", "approve"):
            response = self.transition(item, action, user_id=CHEN, admin=False,
                                       **({"opinion": "补充成果"} if action == "reject" else {}))
            self.assertEqual(response.status_code, 200, response.content)
            item = self.data(response)["item"]
        row = PresalesTask.objects.get(pk=item["id"])
        self.assertEqual(row.status, "completed")
        self.assertEqual(list(row.reviews.order_by("attempt").values_list("result", flat=True)), ["rejected", "approved"])
        for review in row.reviews.all():
            self.assertEqual(review.snapshot["selfReviewExceptionUserId"], CHEN)
            self.assertEqual(review.decided_by, CHEN)
        self.assertEqual(row.completion_snapshot["selfReviewExceptionUserId"], CHEN)
        event = ProjectEvent.objects.filter(project=self.project).latest("id")
        self.assertEqual(event.after_values["selfReviewExceptionUserId"], CHEN)
        self.assertEqual(event.auth_user_id, CHEN)

    def test_same_name_admin_and_forged_permission_cannot_enable_another_user(self):
        for extra in ({}, {"selfReviewUserIds": ["other"]}, {"canSelfReview": True}):
            response = api.tasks(self.request("post", "/", {
                "projectId": self.project.pk, "title": "伪造例外", "assigneeUserId": "other",
                "reviewerUserId": "other", "requiresReview": True, **extra,
            }, name="陈子耀"))
            self.assertEqual(response.status_code, 400, response.content)
        self.assertFalse(PresalesTask.objects.exists())

    def test_exception_does_not_grant_application_crm_or_closed_project_access(self):
        response = api.tasks(self.request("post", "/", {
            "projectId": self.project.pk, "title": "无角色", "assigneeUserId": CHEN,
            "reviewerUserId": CHEN, "requiresReview": True,
        }, user_id=CHEN, admin=False))
        self.assertEqual(response.status_code, 403, response.content)
        with patch.object(api, "assert_crm_project_access", side_effect=DomainValidationError(
                "CRM范围拒绝", code="CRM_SCOPE_DENIED", status=403)):
            response = api.tasks(self.request("post", "/", {
                "projectId": self.project.pk, "title": "CRM拒绝", "assigneeUserId": CHEN,
                "reviewerUserId": CHEN, "requiresReview": True,
            }))
        self.assertEqual(response.status_code, 403, response.content)
        item = self.pending()
        self.project.status = "completed"
        self.project.save(update_fields=["status"])
        response = self.transition(item, "approve", user_id=CHEN)
        self.assertEqual(response.status_code, 409, response.content)

    def test_review_requires_effective_reviewer_identity_and_current_revision(self):
        item = self.pending()
        for user_id, proxy in (("system-admin", False), ("other", True)):
            request = self.request("post", "/", {"expectedRevision": item["revision"], "action": "approve"},
                                   user_id=user_id, proxy=proxy)
            request.auth_actor_user_id = CHEN
            response = api.task_transition(request, item["id"])
            self.assertEqual(response.status_code, 403, response.content)
        stale = {**item, "revision": item["revision"] - 1}
        self.assertEqual(self.transition(stale, "approve", user_id=CHEN).status_code, 409)
        response = self.transition(item, "approve", user_id=CHEN, proxy=True)
        self.assertEqual(response.status_code, 200, response.content)
        event = ProjectEvent.objects.filter(project=self.project).latest("id")
        self.assertEqual(event.auth_user_id, CHEN)
        self.assertEqual(event.actor_user_id, "actor-admin")

    def test_ordinary_historical_snapshot_cannot_bypass_self_review_restriction(self):
        item = self.create_task(assigneeUserId="other", reviewerUserId="reviewer")
        for action in ("start", "submit"):
            item = self.data(self.transition(item, action, user_id="other"))["item"]
        row = PresalesTask.objects.get(pk=item["id"])
        review = row.current_review
        review.snapshot["assigneeUserId"] = "reviewer"
        review.snapshot["selfReviewExceptionUserId"] = CHEN
        review.save(update_fields=["snapshot"])
        response = self.transition(item, "approve", user_id="reviewer")
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(self.data(response)["code"], "TASK_SELF_REVIEW_FORBIDDEN")
