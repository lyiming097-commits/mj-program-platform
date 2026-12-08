"""Workbench membership: task handling and notification events stay distinct."""
from django.db.models import Max

from .models import ExternalTaskOperation, TaskHistoryLog, TaskProcessRecord
from .task_reminders import REQUIRED_KIND, active_reminders

MODULES = ("todo", "required", "initiated", "handled", "notifications")


def handling_times(owner):
    # Creation alone belongs to 'initiated'. Reads and automatic acceptance do
    # not write a process record; actual workflow actions do, even without notes.
    times = {row["task_id"]: row["at"] for row in TaskProcessRecord.objects.filter(user_id=owner)
        .exclude(action=TaskProcessRecord.ACTION_CREATED).values("task_id").annotate(at=Max("created_at"))}
    # Assignment/transfer and field edits use the audit stream. Its actor is
    # the real operator; never attribute a proxy administrator's edit to a user.
    edits = (TaskHistoryLog.objects.filter(target_type="task", actor_user_id=owner, action="updated")
        .values("target_id").annotate(at=Max("created_at")))
    for row in edits:
        value = row["target_id"]
        if not value.isascii() or not value.isdigit() or len(value) > 19:
            continue
        task_id = int(value)
        if 0 < task_id < 2**63 and (task_id not in times or row["at"] > times[task_id]):
            times[task_id] = row["at"]
    # Source-confirmed commands are real handling too. Polling, rejected and
    # still-pending receipts are not; proxy actions belong to the actual actor.
    external = (ExternalTaskOperation.objects.filter(actor_id=owner, state="succeeded")
        .values("binding__task_id").annotate(at=Max("updated_at")))
    for row in external:
        task_id = row["binding__task_id"]
        if task_id not in times or row["at"] > times[task_id]:
            times[task_id] = row["at"]
    return times


def inbox_events(owner):
    return list(active_reminders(owner).order_by("-created_at", "-pk"))


def required_event(row):
    return row.kind == REQUIRED_KIND
