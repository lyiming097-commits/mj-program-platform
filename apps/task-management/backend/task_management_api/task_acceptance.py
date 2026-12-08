"""Assignment acknowledgement is independent from task dates and approval."""
from django.utils import timezone


ACCEPTANCE_FIELDS = {"acceptance_state", "accepted_at", "accepted_by_user_id", "accepted_by_name"}
ASSIGNMENT_FIELDS = {"assignee_user_id", "assignee_department", "assignee_department_id", "is_task"}
ASSIGNMENT_COLUMNS = ("assignee_user_id", "assignee_department_id", "is_task")


def acceptance_state(task):
    if not task.is_task or task.record_origin == "external":
        return ""
    if not task.assignee_user_id and not task.assignee_department_id:
        # Older/imported records may have only the canonical assignment row.
        if not task.pk or not task.assignees.exists():
            return "unassigned"
    return task.acceptance_state


def schedule_state(task):
    return "not_started" if task.start_date is None or task.start_date > timezone.localdate() else "processing"


def serialize_acceptance(task, *, visible=True):
    if not visible or not task.is_task or task.record_origin == "external":
        return {}
    return {"acceptanceState": acceptance_state(task), "scheduleState": schedule_state(task),
        "acceptedAt": task.accepted_at.isoformat() if task.accepted_at else "",
        "acceptedByUserId": task.accepted_by_user_id, "acceptedByName": task.accepted_by_name}


def is_self_assignment(task, *, user_id, department_id, is_task=True):
    # A department initiates its own tasks; its creation operator is not the
    # personal sender. Never auto-acknowledge a department's work on that basis.
    return bool(is_task and task.origin_scope != "department" and not department_id
        and user_id and user_id == task.created_by_user_id)


def _auto_accept(task, updates, user_id):
    task._automatic_acceptance_changed = True
    task.acceptance_state = "accepted"
    task.accepted_at = timezone.now()
    task.accepted_by_user_id = user_id
    task.accepted_by_name = task.assignee_user_name or task.created_by_name
    if updates is not None:
        updates.update(ACCEPTANCE_FIELDS)


def synchronize_assignment(task, updates, *, workflow_stage):
    """Cover create, promotion, reassignment and batch/legacy write entrances.

    Pure title/date/structure edits never reset acknowledgement. Migration uses
    historical models, so it does not invent an acceptance actor or timestamp.
    """
    if task.record_origin == "external":
        return
    if not task._state.adding and updates is not None and not ASSIGNMENT_FIELDS.intersection(updates):
        return
    previous = getattr(task, "_loaded_acceptance_assignment", None)
    if not task._state.adding and previous is None:
        previous = type(task).objects.using(task._state.db).filter(pk=task.pk).values_list(
            *ASSIGNMENT_COLUMNS).first()
    written = set(ASSIGNMENT_COLUMNS) if updates is None or task._state.adding else set(updates)
    if "assignee_department" in written:
        written.add("assignee_department_id")
    # A partial save must ignore in-memory assignments it does not persist.
    current = tuple(getattr(task, field) if field in written else previous[index]
        for index, field in enumerate(ASSIGNMENT_COLUMNS))
    people_changed = task.__dict__.pop("_acceptance_people_changed", None)
    changed = previous != current
    if not task._state.adding and people_changed is not None and previous[1:] == current[1:]:
        # Canonical relation changes can be hidden by an already-mismatched
        # legacy scalar. Conversely, filling that scalar for the same person
        # is not a reassignment and must retain the original acknowledgement.
        changed = people_changed if not current[1] else False
    user_id, department_id, is_task = current
    self_assigned = is_self_assignment(task, user_id=user_id, department_id=department_id, is_task=is_task)
    if not task._state.adding and not changed:
        # Repair a legacy pending acknowledgement even when a user reselects
        # themselves. Do not reset a valid acknowledgement or a pending flow.
        if (self_assigned and task.acceptance_state == "pending_acceptance" and workflow_stage == "processing"
                and not task.pending_action and not task.pending_abandon_record_id
                and not task.pending_deadline_extension_id and not task.pending_leader_intervention_id
                and all(row.user_id == user_id for row in task.assignees.all())):
            _auto_accept(task, updates, user_id)
        return current
    if not task._state.adding:
        # A new receiver cannot inherit the previous receiver's promise or
        # pending approvals (including a temporary leader's access grant).
        for relation in ("pending_deadline_extension", "pending_leader_intervention"):
            row = getattr(task, relation) if getattr(task, relation + "_id") else None
            if row and row.status == "pending":
                row.status, row.decided_at = "cancelled", timezone.now()
                row.save(update_fields=["status", "decided_at"])
            setattr(task, relation, None)
        task.promised_completion_date = None
        task.workflow_withdrawal = {}
        if updates is not None:
            updates.update(("promised_completion_date", "pending_deadline_extension", "pending_leader_intervention", "workflow_withdrawal"))
    if self_assigned:
        _auto_accept(task, updates, user_id)
    else:
        task.acceptance_state = "pending_acceptance"
        task.accepted_at = None
        task.accepted_by_user_id = task.accepted_by_name = ""
        if updates is not None:
            updates.update(ACCEPTANCE_FIELDS)
    # An approval submitted by a previous assignee cannot bind a replacement.
    if not task._state.adding and workflow_stage == "pending_confirmation":
        task.workflow_stage = "processing"
        task.pending_action = ""
        task.pending_abandon_record_id = None
        if updates is not None:
            updates.update(("workflow_stage", "pending_action", "pending_abandon_record"))
    return current
