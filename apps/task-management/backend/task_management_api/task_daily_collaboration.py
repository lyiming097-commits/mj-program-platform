"""Retain only tasks admitted while unfinished, for the current Shanghai day."""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import TaskAssignee, TaskDailyCollaborationEntry, TaskItem
from .task_dashboard import candidates, summary
from .task_process_reads import prime_read_summaries, read_summary
from .task_timeline_periods import TERMINAL_STAGES


def relationship_for(task, assignees, owner):
    responsible = assignees[0]["userId"] if assignees else ""
    if task.created_by_user_id == owner and responsible and responsible != owner:
        return "outgoing"
    if task.created_by_user_id and task.created_by_user_id != owner and responsible == owner:
        return "incoming"
    return ""


def daily_board(api, request, workspace, owner, *, read_only=False):
    from .task_reminders import active_reminders

    # The browser's date cannot select history or seed tomorrow's board. A
    # request crossing midnight returns the new date without admitting tasks
    # on behalf of an obsolete screen.
    today = timezone.localdate()
    result = {"date": today.isoformat(), "items": []}
    if request.GET.get("dailyBoard") != result["date"]:
        return result
    scope = (Q(created_by_user_id=owner) | Q(assignee_user_id=owner)
        | Q(pk__in=TaskAssignee.objects.filter(user_id=owner).values("task_id")))
    with transaction.atomic():
        entries = TaskDailyCollaborationEntry.objects.filter(owner_user_id=owner, business_date=today)
        query = candidates(owner).filter(scope).filter(
            ~Q(workflow_stage__in=TERMINAL_STAGES) | Q(pk__in=entries.values("task_id"))).order_by("pk")
        # Serialize admission with completion/reassignment. No workspace lock
        # or task mutation is needed; consistently order task row locks.
        if not read_only:
            query = query.select_for_update(of=("self",))
        tasks = [task for task in query if api.can_view_task(request, task, workspace)]
        prime_read_summaries(request, tasks)
        admitted = set(entries.values_list("task_id", "relationship"))
        reminded = set(active_reminders(owner).values_list("task_id", flat=True))
        additions = []
        for task in tasks:
            assignees = api._task_assignee_items(task)
            relationship = relationship_for(task, assignees, owner)
            if not relationship:
                continue
            key = (task.pk, relationship)
            state = api._task_workflow_state(task)
            actions = api._available_task_process_actions(task, request)
            if state in TERMINAL_STAGES:
                if key not in admitted:
                    continue
            elif state in {"unassigned", "pending_acceptance", "not_started", "leader_intervention", TaskItem.WORKFLOW_STAGE_PROCESSING, TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION}:
                # Both sides can follow a submitted task while it awaits review.
                # Visibility does not grant the recipient any review actions.
                eligible = (task.workflow_stage == TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION
                    or bool(task.estimated_completion_date and task.estimated_completion_date <= today)
                    or read_summary(task, request)["unreadCount"] > 0 or task.pk in reminded)
                if not eligible:
                    continue
                if not read_only and key not in admitted:
                    additions.append(TaskDailyCollaborationEntry(owner_user_id=owner, business_date=today,
                        task=task, relationship=relationship))
                    admitted.add(key)
            else:
                continue
            data = summary(api, request, task, workspace, assignees, state, actions)
            if read_only:
                data = api._personal_work_read_only(data)
                data["personalWorkReadOnly"] = True
            result["items"].append({"task": data, "relationship": relationship, "admitted": key in admitted})
        TaskDailyCollaborationEntry.objects.bulk_create(additions, ignore_conflicts=True)
    return result
