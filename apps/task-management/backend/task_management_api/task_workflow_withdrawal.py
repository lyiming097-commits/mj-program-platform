"""Withdraw exactly one unhandled submission without reverting task content."""
from copy import deepcopy

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import TaskLeaderIntervention
from .task_permissions import TaskDomainError, request_user_id

STATE_FIELDS = ("workflow_stage", "pending_action", "pending_abandon_record_id",
    "pending_leader_intervention_id", "acceptance_state", "accepted_by_user_id", "accepted_by_name")


def state(task):
    return {**{key: getattr(task, key) for key in STATE_FIELDS},
        "accepted_at": task.accepted_at.isoformat() if task.accepted_at else None}


def snapshot(task):
    previous = task.workflow_withdrawal or {}
    # A new submission consumes an earlier leader decision. Only an underlying
    # still-pending request can be restored when its intervention is withdrawn.
    if previous.get("action") not in {"completed", "abort_requested", "intervention_requested"}:
        previous = {}
    return {"state": state(task), "previous": deepcopy(previous)}


def capture(task, record, before):
    task.workflow_withdrawal = {"id": str(record.pk), "action": record.action,
        "userId": record.user_id, "before": before, "after": state(task)}


def current(task):
    step = task.workflow_withdrawal or {}
    if (task.is_deleted or not task.is_task or task.record_origin != "local"
            or task.workflow_stage in {"completed", "terminated"} or step.get("after") != state(task)):
        return {}
    return step


def can_withdraw(task, request):
    step = current(task)
    if not step or step.get("userId") != request_user_id(request):
        return False
    from .task_workflow_policy import roles
    sender, receiver, admin = roles(task, request)
    if step.get("action") in {"intervention_continued", "intervention_abandoned"}:
        return not admin
    return sender or receiver or (admin and step.get("action") == "intervention_requested")


def leader_can_read(task, request):
    step = current(task)
    return bool(step.get("userId") == request_user_id(request)
        and step.get("action") in {"intervention_continued", "intervention_abandoned"})


def apply(task, request, expected):
    step = current(task)
    if not step or str(step.get("id")) != str(expected):
        raise TaskDomainError("本次提交已被处理或发生变化，不能撤回", code="WORKFLOW_SUBMISSION_STALE", status=409)
    if not can_withdraw(task, request):
        raise TaskDomainError("只有本次提交人可以撤回", code="PROCESS_ACTION_FORBIDDEN", status=403)
    before = step["before"]
    prior_id = before["state"].get("pending_leader_intervention_id")
    current_id = task.pending_leader_intervention_id
    if current_id and current_id != prior_id:
        TaskLeaderIntervention.objects.filter(pk=current_id, task=task, status="pending").update(
            status="cancelled", decided_at=timezone.now())
    if prior_id:
        # The leader's decision is withdrawn, returning to the same pending
        # intervention. The append-only process/history retains the decision.
        row = TaskLeaderIntervention.objects.select_for_update().get(pk=prior_id, task=task)
        row.status, row.decision_reason, row.decided_at = "pending", "", None
        row.save(update_fields=["status", "decision_reason", "decided_at"])
    for key in STATE_FIELDS:
        setattr(task, key, before["state"][key])
    task.accepted_at = parse_datetime(before["state"]["accepted_at"]) if before["state"].get("accepted_at") else None
    task.workflow_withdrawal = before.get("previous", {})
    return set(STATE_FIELDS) | {"accepted_at", "workflow_withdrawal"}
