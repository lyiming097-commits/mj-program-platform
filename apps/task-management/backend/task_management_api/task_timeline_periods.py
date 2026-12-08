"""Fixed planned dates plus one rolling or completed position per execution."""

from django.utils import timezone
from django.db.models import F

TERMINAL_STAGES = {"completed", "terminated"}


def terminal_date(task):
    if task.workflow_stage not in TERMINAL_STAGES:
        return ""
    if getattr(task, "ended_at", None):
        return timezone.localtime(task.ended_at).date().isoformat()
    if getattr(task, "record_origin", "local") == "external":
        return ""  # A cache update is not the source task's completion time.
    if hasattr(task, "todo_terminal_at"):
        value = task.todo_terminal_at
    else:
        value = task.process_records.filter(to_stage=task.workflow_stage).exclude(from_stage=F("to_stage")).order_by(
            "-created_at", "-id").values_list("created_at", flat=True).first()
    return timezone.localtime(value or task.updated_at).date().isoformat()


def current_period(task):
    return {
        "startDate": task.start_date.isoformat() if task.start_date else "",
        "estimatedCompletionDate": (
            task.estimated_completion_date.isoformat() if task.estimated_completion_date else ""
        ),
        "endDate": terminal_date(task),
        "workflowStage": task.workflow_stage,
    }


def starts_on_or_before(task, day):
    start = task.start_date or task.estimated_completion_date
    return not start or start <= day


def periods(task):
    history = [dict(row) for row in task.timeline_history]
    result = [*history, current_period(task)]
    # Older rounds did not store the date on which a restart superseded them.
    # Recover it from the actual operation, not a subsequently edited start date.
    if any(not row.get("supersededDate") for row in history):
        records = getattr(task, "timeline_restart_records", None)
        if records is None:
            records = task.process_records.filter(action="restarted").only("created_at").order_by("created_at", "id")
        dates = [timezone.localtime(record.created_at).date().isoformat() for record in records]
        for index, row in enumerate(history):
            if not row.get("supersededDate"):
                row["supersededDate"] = (dates[index] if len(dates) == len(history)
                    else result[index + 1].get("startDate") or row.get("endDate") or "")
    return result


def period_visible_on(row, day, today):
    if row.get("supersededDate") and day >= row["supersededDate"]:
        return False
    start = row.get("startDate") or ""
    plan_start = start or row.get("estimatedCompletionDate") or ""
    plan_end = max(plan_start, row.get("estimatedCompletionDate") or plan_start)
    if plan_start and plan_start <= day <= plan_end:
        return True
    if row["workflowStage"] in TERMINAL_STAGES:
        return day == row.get("endDate")
    # Today's unfinished work is independent of the estimated completion date.
    return day == today and (not start or today >= start)


def _business_day(value):
    return timezone.localtime(value).date() if value else None


def visible_on(task, day, *, today=None, user_id=None):
    value = day.isoformat()
    current = today or timezone.localdate()
    period = current_period(task)
    # Match the calendar's creator-specific exception, including unassigned
    # work. Carried context and the responsible person's calendar are unchanged.
    if user_id and str(task.created_by_user_id) == str(user_id):
        assignees = [str(row.user_id) for row in task.assignees.all()] or [str(task.assignee_user_id)]
        if str(user_id) not in assignees:
            return day == _business_day(task.created_at)
    # Planning horizon is a user-selected filter label, never a date rule.
    # Archived executions remain audit history, not active calendar positions.
    return period_visible_on(period, value, current.isoformat())


def restart(task):
    task.timeline_history = periods(task)
    # Restarting the workflow is not permission to change the initiator's
    # required deadline. Calendar placement moves to today independently.
    task.timeline_history[-1]["supersededDate"] = timezone.localdate().isoformat()
