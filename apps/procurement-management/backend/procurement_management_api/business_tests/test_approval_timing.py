from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone

from .base import ProcurementTests
from ..settings.models import ProcurementNodePlan
from ..tasks.models import IntakeReview


class ApprovalTimingTests(ProcurementTests):
    def plans(self, task):
        return ProcurementNodePlan.objects.filter(
            object_type="procurementtask", object_id=task["id"], node_key="approval",
        )

    def axis(self, task):
        detail = self.api("get", f"tasks/{task['id']}/execution-detail")["item"]
        return next(row for row in detail["taskFlow"]["nodes"] if row["id"] == "intake_approval")

    def approve(self, task):
        return self.api("post", f"tasks/{task['id']}/review", {
            "expectedVersion": task["version"],
            "sourceSignature": task["sourceSignature"],
            "decision": "approve",
            "ownerUserId": "buyer",
            "assignments": [
                {"productId": product["id"], "purchaserUserId": "buyer"}
                for product in task["products"]
            ],
        })["item"]

    def test_approval_after_imported_round_keeps_its_overdue_number(self):
        task = self.task(self.demand()["taskIds"][0])
        previous_plan = self.plans(task).get(cycle_key="1")
        previous = IntakeReview.objects.get(task_id=task["id"], round_no=1)
        previous.status = "invalidated"
        previous.save(update_fields=["status"])
        # Historical repair/import can create a round without starting its plan.
        review = IntakeReview.objects.create(
            task_id=task["id"], ledger=self.ledger, round_no=2,
            source_signature=task["sourceSignature"],
            submitted_by_user_id="manager", created_by_user_id="manager",
        )
        before = self.axis(task)["axisScheduleDelta"]
        self.assertNotEqual(before, "—")

        self.approve(task)

        after = self.axis(task)
        self.assertEqual(after["percent"], 100)
        self.assertEqual(after["axisScheduleDelta"], before)
        current = self.plans(task).get(cycle_key="2")
        review.refresh_from_db()
        self.assertEqual(current.started_at, review.created_at)
        self.assertEqual(current.completed_at, review.reviewed_at)
        previous_plan.refresh_from_db()
        self.assertIsNone(previous_plan.completed_at)
        frozen = after["axisScheduleDelta"]
        with patch("procurement_management_api.settings.timing.timezone.now",
                   return_value=timezone.now() + timedelta(days=5)):
            self.assertEqual(self.axis(task)["axisScheduleDelta"], frozen)

    def test_current_unstarted_plan_is_completed_without_finishing_old_rounds(self):
        from ..tasks.flow_schedule import schedule_delivery

        task = self.task(self.demand()["taskIds"][0])
        previous_plan = self.plans(task).get(cycle_key="1")
        previous = IntakeReview.objects.get(task_id=task["id"], round_no=1)
        review = IntakeReview.objects.create(
            task=previous.task, ledger=self.ledger, round_no=2,
            source_signature=task["sourceSignature"],
            submitted_by_user_id="manager", created_by_user_id="manager",
        )
        schedule_delivery(self.ctx(), previous.task, cycle=review.round_no)
        current = self.plans(task).get(cycle_key="2")
        self.assertIsNone(current.started_at)

        self.approve(task)

        current.refresh_from_db()
        review.refresh_from_db()
        self.assertEqual(current.started_at, review.created_at)
        self.assertEqual(current.completed_at, review.reviewed_at)
        self.assertNotEqual(self.axis(task)["axisScheduleDelta"], "—")
        previous_plan.refresh_from_db()
        self.assertIsNone(previous_plan.completed_at)

    def test_existing_started_round_uses_actual_approval_time(self):
        task = self.task(self.demand()["taskIds"][0])
        plan = self.plans(task).get(cycle_key="1")
        started_at = plan.started_at
        self.approve(task)
        review = IntakeReview.objects.get(task_id=task["id"], round_no=1)
        plan.refresh_from_db()
        self.assertEqual(plan.started_at, started_at)
        self.assertEqual(plan.completed_at, review.reviewed_at)
        pending = ProcurementNodePlan.objects.get(
            object_type="procurementtask", object_id=task["id"], node_key="pending", cycle_key="1",
        )
        self.assertEqual(pending.started_at, review.reviewed_at)

    def test_return_closes_only_the_current_review_with_its_saved_time(self):
        from ..demands.services import pending_round

        task = self.task(self.demand()["taskIds"][0])
        previous_plan = self.plans(task).get(cycle_key="1")
        previous_finished = timezone.now() - timedelta(days=2)
        previous_plan.completed_at = previous_finished
        previous_plan.save(update_fields=["completed_at"])
        review = pending_round(IntakeReview.objects.get(task_id=task["id"]).task, self.ctx())
        self.api("post", f"tasks/{task['id']}/review", {
            "expectedVersion": task["version"], "sourceSignature": task["sourceSignature"],
            "decision": "return", "note": "核对来源后重新提交",
        })
        review.refresh_from_db()
        self.assertEqual(review.status, "returned")
        self.assertEqual(self.plans(task).get(cycle_key=str(review.round_no)).completed_at, review.reviewed_at)
        previous_plan.refresh_from_db()
        self.assertEqual(previous_plan.completed_at, previous_finished)

