"""Business roles and state-dependent capabilities, independent of tree ACLs."""
from .task_acceptance import acceptance_state
from .task_permissions import (can_accept_task, can_manage_task_lifecycle, can_view_task, is_company_admin,
    request_user_id, task_assignee_matches_user)

TERMINAL = {"completed", "terminated"}


def personal_task(task):
    return bool(task.origin_scope != "department" and not task.assignee_department_id
        and task.created_by_user_id and task_assignee_matches_user(task, task.created_by_user_id))


def roles(task, request):
    # Administrative workflow powers are opt-in for each request. Do not change
    # the identity/ACL helpers: visibility, editing and settings keep their ACLs.
    if administrator_mode(request):
        return False, False, True
    return can_manage_task_lifecycle(request, task), can_accept_task(request, task), False


def administrator_mode(request):
    return getattr(request, "headers", {}).get("X-Task-Administrator-Mode") == "1" and is_company_admin(request)


def _registration_authorized(task, request, role_flags):
    sender, receiver, admin = role_flags
    if sender or receiver:
        return True
    if admin:
        return False
    # Registration follows the leader's existing temporary business access;
    # neither ordinary tree visibility nor an old intervention grants it.
    from .task_deadline_workflow import leader_can_read
    return leader_can_read(request, task)


def action_authorized(task, request, action):
    """Check the actor separately from current-stage availability (403 vs 409)."""
    if not task.is_task or task.is_deleted or task.record_origin != "local" or not request_user_id(request):
        return False
    sender, receiver, admin = roles(task, request)
    if action in {"completed_directly", "aborted_by_creator"}:
        return sender or admin
    if action == "progress":
        return _registration_authorized(task, request, (sender, receiver, admin))
    if action in {"restarted", "task_archived", "task_unarchived"}:
        return sender or receiver
    if action in {"archived", "returned", "abort_approved", "abort_rejected"}:
        return sender
    if action in {"completed", "abort_requested"}:
        return receiver and not sender
    return False


def can_transfer(task, request):
    if (not task.is_task or task.is_deleted or task.record_origin != "local" or task.workflow_stage in TERMINAL
            or not can_view_task(request, task)):
        return False
    sender, receiver, admin = roles(task, request)
    if admin:
        return True
    if task.workflow_stage == "pending_confirmation":
        return False
    from .task_deadline_workflow import has_pending_intervention
    if has_pending_intervention(task):
        return sender
    return sender or receiver


def process_actions(task, request):
    if not task.is_task or task.is_deleted or task.record_origin != "local" or not request_user_id(request):
        return []
    sender, receiver, admin = roles(task, request)
    registration = ["progress"] if _registration_authorized(task, request, (sender, receiver, admin)) else []
    if task.workflow_stage in TERMINAL:
        return (["restarted", "task_unarchived" if task.is_archived else "task_archived"]
            if sender or receiver else []) + registration
    from .task_deadline_workflow import has_pending_intervention
    intervening = has_pending_intervention(task)
    actions = registration
    if sender:
        if task.workflow_stage == "pending_confirmation":
            if task.pending_action == "complete":
                actions += ["returned", "archived", "aborted_by_creator"]
            elif task.pending_action == "terminate":
                actions += ["abort_rejected", "abort_approved", "completed_directly"]
        else:
            actions += ["completed_directly", "aborted_by_creator"]
    elif receiver and not intervening and task.workflow_stage == "processing":
        if acceptance_state(task) == "accepted":
            actions.append("completed")
        actions.append("abort_requested")
    if admin:
        # No approval, registration or restart is granted by administrator alone.
        if "archived" not in actions:
            actions.append("completed_directly")
        actions.append("aborted_by_creator")
    return list(dict.fromkeys(actions))
