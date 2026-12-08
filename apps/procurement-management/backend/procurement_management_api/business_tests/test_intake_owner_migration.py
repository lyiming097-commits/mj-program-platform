from importlib import import_module
from types import SimpleNamespace

from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from ..audit.models import BusinessAction
from ..settings.models import ProcurementNodePlan
from ..tasks.models import ProcurementTask
from ..tasks.queries import task_signature
from .base import ProcurementTests


class IntakeOwnerMigrationTests(ProcurementTests):
    def test_only_unreceived_ownerless_approvals_reopen_without_losing_history(self):
        legacy = self.approved_task()
        row = ProcurementTask.objects.get(pk=legacy["id"])
        row.owner_user_id = ""
        row.save()
        review = row.reviews.get()
        review.source_signature = task_signature(row)
        review.save()
        original_snapshot = review.assignment_snapshot
        original_plans = list(ProcurementNodePlan.objects.filter(object_id=row.pk).values())
        owned, received = self.approved_task(), self.received_task()
        # Reconstruct a pre-removal approval carrying a frozen legacy owner.
        owned_row = ProcurementTask.objects.get(pk=owned["id"])
        owned_row.owner_user_id = "handler"
        owned_row.save(update_fields=["owner_user_id"])
        owned_review = owned_row.reviews.get()
        owned_review.source_signature = task_signature(owned_row)
        owned_review.save(update_fields=["source_signature"])

        migration = import_module("procurement_management_api.migrations.0032_require_owner_at_intake_approval")
        historical = MigrationExecutor(connection).loader.project_state(
            [("procurement_management_api", "0031_repair_feedback_order_line_nullability")]
        ).apps
        for _ in range(2):  # A second run must not add another approval round.
            migration.reopen_ownerless_approvals(historical, SimpleNamespace(connection=connection))

        row.refresh_from_db()
        review.refresh_from_db()
        self.assertEqual((row.status, row.owner_user_id, row.row_version), ("pending_review", "", int(legacy["version"]) + 1))
        self.assertEqual((review.status, review.assignment_snapshot), ("invalidated", original_snapshot))
        self.assertIn("整单采购负责人", review.invalidation_reason)
        new_review = row.reviews.order_by("-round_no").first()
        self.assertEqual((new_review.round_no, new_review.status), (2, "pending"))
        self.assertEqual(new_review.source_versions, review.source_versions)
        self.assertEqual(row.reviews.count(), 2)
        self.assertEqual(BusinessAction.objects.filter(object_id=row.pk, action="intake_owner_required").count(), 1)
        self.assertEqual(self.task(owned["id"])["status"], "pending_receive")
        self.assertEqual(self.task(received["id"])["status"], "running")
        for old in original_plans:
            plan = ProcurementNodePlan.objects.get(pk=old["id"])
            self.assertEqual((plan.started_at, plan.completed_at, plan.due_date),
                             (old["started_at"], old["completed_at"], old["due_date"]))
        plans = list(ProcurementNodePlan.objects.filter(object_id=row.pk, cycle_key="2"))
        self.assertEqual({plan.node_key for plan in plans}, {"approval", "pending"})
        self.assertTrue(all(plan.completed_at is None for plan in plans))

        # The reopened task can follow the new approval and receipt path.
        current = self.task(str(row.pk))
        approved = self.api("post", f"tasks/{row.pk}/review", {
            "expectedVersion": current["version"], "sourceSignature": current["sourceSignature"],
            "decision": "approve", "ownerUserId": "handler",
            "assignments": [{"productId": p["id"], "purchaserUserId": "buyer"} for p in current["products"]],
        })["item"]
        result = self.api("post", f"tasks/{row.pk}/receive", {
            "expectedVersion": approved["version"], "sourceSignature": approved["sourceSignature"],
            "confirmedDeliveryDate": self.due,
        }, user="buyer")["item"]
        self.assertEqual((result["status"], result["ownerUserId"]), ("running", ""))
