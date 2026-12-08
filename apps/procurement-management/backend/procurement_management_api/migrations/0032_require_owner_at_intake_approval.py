"""Reopen only unreceived approvals that have no overall procurement owner."""
from django.db import migrations
from django.utils import timezone


def reopen_ownerless_approvals(apps, schema_editor):
    alias = schema_editor.connection.alias
    Task = apps.get_model("procurement_management_api", "ProcurementTask")
    Review = apps.get_model("procurement_management_api", "IntakeReview")
    Plan = apps.get_model("procurement_management_api", "ProcurementNodePlan")
    Action = apps.get_model("procurement_management_api", "BusinessAction")
    actor = "system:intake-owner"
    reason = "整单采购负责人改为接单审批时确定，请主管补齐负责人后重新审批"
    for task in Task.objects.using(alias).filter(status="pending_receive", received_at__isnull=True, owner_user_id="").iterator():
        reviews = Review.objects.using(alias).filter(task_id=task.pk)
        previous = reviews.order_by("-round_no").first()
        now = timezone.now()
        reviews.filter(status__in=["pending", "approved"]).update(status="invalidated", invalidation_reason=reason)
        review = Review.objects.using(alias).create(
            ledger_id=task.ledger_id, task_id=task.pk,
            round_no=previous.round_no + 1 if previous else 1,
            source_signature=previous.source_signature if previous else "",
            source_versions=previous.source_versions if previous else [],
            submitted_by_user_id=actor, created_by_user_id=actor,
        )
        # Keep the original planned dates and actual events in the old cycle.
        for key in ["approval", "pending"]:
            old_plan = Plan.objects.using(alias).filter(
                object_type="procurementtask", object_id=task.pk, node_key=key,
            ).order_by("-created_at", "-id").first()
            if old_plan:
                Plan.objects.using(alias).create(
                    ledger_id=task.ledger_id, object_type="procurementtask", object_id=task.pk,
                    node_key=key, cycle_key=str(review.round_no),
                    planned_start_date=old_plan.planned_start_date, standard_days=old_plan.standard_days,
                    due_date=old_plan.due_date, rules_snapshot=old_plan.rules_snapshot,
                    started_at=now if key == "approval" else None, created_by_user_id=actor,
                )
        task.status = "pending_review"
        task.row_version += 1
        task.updated_by_user_id = actor
        task.save(using=alias, update_fields=["status", "row_version", "updated_by_user_id", "updated_at"])
        Action.objects.using(alias).create(
            ledger_id=task.ledger_id, object_type="procurementtask", object_id=task.pk,
            action="intake_owner_required", effective_user_id=actor, actor_user_id=actor,
            detail={"reason": reason, "reviewId": str(review.pk), "previousStatus": "pending_receive"},
            created_by_user_id=actor,
        )


class Migration(migrations.Migration):
    dependencies = [("procurement_management_api", "0031_repair_feedback_order_line_nullability")]
    # Never restore invalidated approvals on rollback.
    operations = [migrations.RunPython(reopen_ownerless_approvals, migrations.RunPython.noop)]
