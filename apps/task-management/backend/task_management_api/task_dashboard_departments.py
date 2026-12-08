"""Department progress events shared by the workbench and department view."""
from django.db import transaction
from django.db.models import CharField, OuterRef, Subquery
from django.db.models.functions import Cast

from .models import TaskDepartmentCollaborationEntry
from .task_permissions import department_tree_permission_levels, can_accept_task
from .task_reminder_schedule import is_checkpoint_day
from .task_timeline_periods import TERMINAL_STAGES


def managed_departments(request, workspace):
    return {pk for pk, level in department_tree_permission_levels(
        request, workspace, business_role=True).items() if level == "manage"}


def reminder_items(api, request, workspace, today, org_revision):
    from .department_work import admit_reminder, relationships_for, department_progress_records
    from .task_dashboard import summary, summary_queryset
    from .task_process_reads import prime_read_summaries
    from .task_pool import source_for
    allowed = managed_departments(request, workspace)
    if not allowed:
        return []
    result = []
    with transaction.atomic():
        # Same task lock as department reads and workflow writes: the first
        # admission freezes the obligation, regardless of which screen is read.
        progress = department_progress_records(Cast(OuterRef("assignee_department_id"), CharField())).filter(
            task_id=OuterRef("pk"), created_at__date=today)
        tasks = summary_queryset().filter(record_origin="local",
            assignee_department_id__in=allowed).annotate(progress_recorded_at=Subquery(
                progress.order_by("-created_at", "-pk").values("created_at")[:1]))
        tasks = list(tasks.order_by("pk").select_for_update(of=("self",)).defer("detail_html", "detail_text", "timeline_history"))
        entries = {(row.department_id, row.task_id, row.relationship): row
            for row in TaskDepartmentCollaborationEntry.objects.filter(task_id__in=[task.pk for task in tasks], business_date=today)}
        prime_read_summaries(request, tasks)
        for task in tasks:
            if not api.can_view_task(request, task, workspace) or not can_accept_task(request, task, workspace):
                continue
            assignees = api._task_assignee_items(task)
            relationships = [(pk, kind) for pk, kind in relationships_for(task, assignees, {})
                if pk == task.assignee_department_id and kind in {"incoming", "dept_incoming"}]
            if not relationships:
                continue
            state = api._task_workflow_state(task)
            remaining = (task.estimated_completion_date - today).days if task.estimated_completion_date else None
            if task.progress_recorded_at or (not any((pk, task.pk, kind) in entries for pk, kind in relationships)
                and (state in TERMINAL_STAGES or not is_checkpoint_day(remaining))):
                continue
            actions = api._available_task_process_actions(task, request)
            item = summary(api, request, task, workspace, assignees, state, actions)
            source = source_for(task, api.request_user_id(request))
            group, additions = {"items": []}, []
            for department_id, relationship in relationships:
                admit_reminder(task, item, group, department_id, relationship, source, state,
                    today, entries, additions, request)
            TaskDepartmentCollaborationEntry.objects.bulk_create(additions, ignore_conflicts=True)
            for row in group["items"]:
                if not row["needsResponse"]:
                    continue
                result.append({"id": f"department:{task.assignee_department_id}:{task.pk}:{today}",
                    "task": item, "source": source, "kind": "progress" if row["progressRequired"] else "deadline",
                    "reason": f"代表{task.assignee_department_name or '接收部门'}登记进展",
                    "remainingDays": row["checkpointRemainingDays"], "milestoneDate": today.isoformat(),
                    "canRespond": True, "canDismiss": False, "requiresProgress": row["progressRequired"],
                    "reminderContext": {"kind": "department", "departmentId": str(task.assignee_department_id),
                        "date": today.isoformat()},
                    "writeContext": {"revision": str(workspace.revision), "version": task.version,
                        "orgRevision": str(org_revision)}})
    return result
