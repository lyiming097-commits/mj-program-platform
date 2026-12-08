"""Personal task summary, independent of work-plan positions and layouts."""
from datetime import date

from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .models import TaskAssignee, TaskFollow, TaskItem, TaskParticipant, TaskProcessRecord, TaskWorkspace
from .task_people import is_followed
from .task_permissions import TaskDomainError, WORKSPACE_KEY, can_accept_task
from .task_pool import source_for
from .task_process_reads import prime_read_summaries, read_summary
from .task_timeline_periods import TERMINAL_STAGES
from .task_dashboard_inbox import MODULES, handling_times, inbox_events, required_event

SECTIONS = ("mine", "overdue", "due_today", "confirmation", "extension", "unread", "outgoing")
PAGE_SIZE = 30
REVIEW_ACTIONS = {TaskProcessRecord.ACTION_ARCHIVED, TaskProcessRecord.ACTION_RETURNED,
    TaskProcessRecord.ACTION_ABORT_APPROVED, TaskProcessRecord.ACTION_ABORT_REJECTED,
    "intervention_continued", "intervention_abandoned"}
EXTENSION_REVIEW_ACTIONS = {"extension_approved", "extension_rejected"}


def parameters(request, owner):
    if set(request.GET) - {"section", "search", "page", "userId"} or any(
            len(request.GET.getlist(key)) != 1 for key in request.GET):
        raise TaskDomainError("工作台查询参数无效", code="INVALID_DASHBOARD_QUERY")
    if request.GET.get("userId", owner) != owner:
        raise TaskDomainError("工作台仅汇总当前登录人的任务", code="DASHBOARD_OWNER_FORBIDDEN", status=403)
    section = request.GET.get("section", "mine")
    search = request.GET.get("search", "")
    page = request.GET.get("page", "1")
    if section not in SECTIONS + MODULES:
        raise TaskDomainError("工作台分类无效", code="INVALID_DASHBOARD_SECTION")
    if len(search) > 200 or any(ord(char) < 32 for char in search):
        raise TaskDomainError("搜索内容最多 200 个字符", code="INVALID_DASHBOARD_SEARCH")
    if not page.isascii() or not page.isdigit() or len(page) > 7 or not 1 <= int(page) <= 1_000_000:
        raise TaskDomainError("工作台页码无效", code="INVALID_DASHBOARD_PAGE")
    return section, search.strip().casefold(), int(page)


def summary_queryset():
    """Fields shared by workbench rows and reminders, without graph payloads."""
    return TaskItem.objects.filter(is_task=True, is_deleted=False).select_related(
        "source_department", "origin_department", "source_view", "external_binding",
        "pending_deadline_extension", "pending_leader_intervention",
    ).prefetch_related("assignees", "participants").defer("detail_html", "detail_text", "timeline_history")


def candidates(owner, related_ids=(), department_ids=()):
    # Use subqueries rather than joins: multiple participants/assignees cannot
    # multiply a task or distort counts/paging. A stale legacy assignee column
    # may only widen this candidate set; real assignments are checked below.
    scope = (Q(pk__in=related_ids) | Q(assignee_department_id__in=department_ids)
        | Q(created_by_user_id=owner) | Q(origin_user_id=owner) | Q(assignee_user_id=owner)
        | Q(pk__in=TaskAssignee.objects.filter(user_id=owner).values("task_id"))
        | Q(pk__in=TaskParticipant.objects.filter(user_id=owner).values("task_id"))
        | Q(pk__in=TaskFollow.objects.filter(user_id=owner).values("task_id"))
        | Q(workflow_stage=TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION)
        | Q(pending_deadline_extension__isnull=False)
        | Q(pending_leader_intervention__intervention_user_id=owner, pending_leader_intervention__status="pending"))
    # Source managers can review a pending task without being its creator,
    # assignee, participant or follower. Source ACL is still checked per task.
    return summary_queryset().filter(scope)


def summary(api, request, task, workspace, assignees, state, actions):
    """Use the existing task field/action contract without its layout payload.

    The full tree serializer consults date positions, deletion impact and
    timeline history. None belongs on this first-screen summary endpoint.
    Details and source navigation are loaded through their existing APIs.
    """
    from .task_acceptance import serialize_acceptance
    can_edit = api.can_edit_task(request, task, workspace)
    item = {"id": str(task.pk), "isTask": True, "content": task.content, "title": task.content,
        **serialize_acceptance(task),
        "version": task.version, "recordOrigin": task.record_origin, "isDeleted": False,
        "assignees": assignees, "assigneeUserIds": [row["userId"] for row in assignees],
        "assigneeUserNames": [row["userName"] for row in assignees],
        "assigneeUserId": assignees[0]["userId"] if assignees else "",
        "assigneeUserName": assignees[0]["userName"] if assignees else "",
        "assigneeDepartmentId": str(task.assignee_department_id or ""),
        "assigneeDepartmentName": task.assignee_department_name,
        "createdByUserId": task.created_by_user_id, "createdByName": task.created_by_name,
        "originUserId": task.origin_user_id, "originUserName": task.origin_user_name,
        "startDate": task.start_date.isoformat() if task.start_date else "",
        "estimatedCompletionDate": task.estimated_completion_date.isoformat() if task.estimated_completion_date else "",
        "requiredCompletionDate": task.estimated_completion_date.isoformat() if task.estimated_completion_date else "",
        "promisedCompletionDate": task.promised_completion_date.isoformat() if task.promised_completion_date else "",
        "deadlineWorkflowSupported": task.record_origin == "local",
        "independentAcceptanceSupported": task.record_origin == "local" and workspace.document_storage_version >= 1,
        "canEditRequiredCompletionDate": bool(can_edit and api.can_manage_task_lifecycle(request, task, workspace)),
        "createdAt": task.created_at.isoformat(), "updatedAt": task.updated_at.isoformat(),
        "workflowStage": task.workflow_stage, "workflowStageLabel": task.get_workflow_stage_display(),
        "workflowState": state, "workflowStateLabel": "归档" if task.is_archived else api._task_workflow_state_label(state),
        "isArchived": bool(task.is_archived),
        "pendingAction": task.pending_action, "completionConfirmationRequired": task.completion_confirmation_required,
        "completionRequiresReview": api._task_completion_requires_review(task, assignees=assignees),
        "taskLabels": list(task.task_labels or []), "planningHorizon": task.planning_horizon,
        "processReadState": read_summary(task, request), "isFollowed": is_followed(task, request),
        "availableProcessActions": actions, "canProcessTask": bool(actions),
        "canViewDetails": True, "canEdit": can_edit, "canEditTask": can_edit,
        "canTransferTask": api.can_transfer_task(task, request),
        "canDeleteTask": api.can_delete_task(request, task, workspace),
        "sourceScope": task.source_scope, "sourceViewId": str(task.source_view_id or ""),
        "sourceViewKey": task.source_view.key if task.source_view_id else "",
        "sourceDepartmentId": str(task.source_department_id or ""), "sourceUserId": task.source_user_id}
    if task.record_origin == "local":
        from .task_deadline_workflow import metadata
        item.update(metadata(task, request))
    if task.record_origin == "external":
        from .external_tasks import metadata
        item["external"] = metadata(request, task)
    return item


def matches(search, task, assignees, source):
    values = [str(task.pk), task.content, task.created_by_user_id, task.created_by_name, source["name"],
        task.assignee_department_name,
        *list(task.task_labels or []), *(row["userId"] for row in assignees), *(row["userName"] for row in assignees)]
    return not search or search in "\n".join(str(value or "") for value in values).casefold()


@require_http_methods(["GET"])
def task_dashboard(request):
    from . import task_views as api
    try:
        owner = api.request_user_id(request)
        if not owner:
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        section, search, page = parameters(request, owner)
        # Reuse the mandatory live organization/ACL refresh. This does not
        # initialize a personal tree or advance any daily rollover cursor.
        _, _, org_revision = api._org_snapshot(request, required=True)
        workspace = TaskWorkspace.objects.filter(key=WORKSPACE_KEY).first()
        now = timezone.now()
        today = timezone.localdate(now)
        from .task_reminder_schedule import generate_checkpoints
        from .task_dashboard_departments import managed_departments, reminder_items
        generate_checkpoints(owner=owner, today=today)
        department_ids = managed_departments(request, workspace)
        department_reminders = reminder_items(api, request, workspace, today, org_revision) if workspace and department_ids else []
        handled = handling_times(owner)
        inbox = inbox_events(owner)
        from .task_reminders import serialize_reminder
        from .task_reminder_schedule import SCHEDULE_KINDS
        from .task_reminder_responses import can_respond
        scheduled = {row.task_id for row in inbox if row.kind in SCHEDULE_KINDS and row.scheduled_role == "assignee"}
        notifications = [row for row in inbox if row.kind not in SCHEDULE_KINDS or row.scheduled_role == "creator"]
        department_due = {int(row["task"]["id"]) for row in department_reminders}
        related = set(handled) | {row.task_id for row in notifications} | scheduled
        visible = [task for task in candidates(owner, related, department_ids) if api.can_view_task(request, task, workspace)]
        prime_read_summaries(request, visible)
        counts = dict.fromkeys(SECTIONS, 0)
        module_counts = dict.fromkeys(MODULES, 0)
        visible_by_id = {task.pk: task for task in visible}
        notifications = [row for row in notifications if row.task_id in visible_by_id]
        module_counts["required"] = sum(required_event(row) and not row.read_at for row in notifications)
        module_counts["notifications"] = sum(not required_event(row) for row in notifications)
        facts = {}
        selected = []
        for task in visible:
            assignees = api._task_assignee_items(task)
            responsible = {row["userId"] for row in assignees}
            state = api._task_workflow_state(task)
            unfinished = state not in TERMINAL_STAGES
            actions = api._available_task_process_actions(task, request)
            mine = (owner in responsible or (task.assignee_department_id in department_ids
                and can_accept_task(request, task, workspace))) and unfinished
            overdue = bool(unfinished and task.estimated_completion_date and task.estimated_completion_date < today)
            extension = task.pending_deadline_extension
            extension_review = bool(extension and extension.task_id == task.pk and extension.status == "pending"
                and EXTENSION_REVIEW_ACTIONS.intersection(actions))
            flags = {"mine": mine, "overdue": mine and overdue,
                "due_today": mine and task.estimated_completion_date == today,
                "confirmation": bool(REVIEW_ACTIONS.intersection(actions)),
                "extension": extension_review,
                "unread": read_summary(task, request)["unreadCount"] > 0,
                "outgoing": task.created_by_user_id == owner and bool(responsible or task.assignee_department_id) and owner not in responsible and unfinished}
            for key, included in flags.items():
                counts[key] += int(included)
            modules = {"todo": mine or task.pk in department_due or flags["confirmation"] or extension_review or (task.pk in scheduled and can_respond(api, request, workspace, task)),
                "initiated": task.created_by_user_id == owner, "handled": task.pk in handled}
            for key, included in modules.items():
                module_counts[key] += int(included)
            facts[task.pk] = (assignees, state, actions)
            if {**flags, **modules}.get(section, False):
                source = source_for(task, owner)
                if matches(search, task, assignees, source):
                    selected.append((task, assignees, state, actions, source, overdue))
        selected.sort(key=lambda row: (not row[5], row[0].estimated_completion_date or date.max,
            -row[0].updated_at.timestamp(), row[0].pk))
        if section == "handled":
            selected.sort(key=lambda row: (-handled[row[0].pk].timestamp(), row[0].pk))
        elif section == "initiated":
            selected.sort(key=lambda row: (-row[0].created_at.timestamp(), row[0].pk))
        total, offset = len(selected), (page - 1) * PAGE_SIZE
        items = [{"task": summary(api, request, task, workspace, assignees, state, actions), "source": source,
                  **({"handledAt": handled[task.pk].isoformat()} if section == "handled" else {})}
                 for task, assignees, state, actions, source, _ in selected[offset:offset + PAGE_SIZE]]
        if section in {"required", "notifications"}:
            events = []
            for row in notifications:
                if required_event(row) != (section == "required"):
                    continue
                task = visible_by_id[row.task_id]
                source = source_for(task, owner)
                if search and search not in row.reason.casefold() and not matches(search, task, facts[task.pk][0], source):
                    continue
                events.append((row, task, source))
            if section == "required":
                events.sort(key=lambda entry: (bool(entry[0].read_at), -entry[0].created_at.timestamp(), -entry[0].pk))
            total = len(events)
            serialized = {}
            items = []
            for row, task, source in events[offset:offset + PAGE_SIZE]:
                if task.pk not in serialized:
                    serialized[task.pk] = summary(api, request, task, workspace, *facts[task.pk])
                items.append({"task": serialized[task.pk], "source": source,
                    "notification": {**serialize_reminder(row), "canConfirm": required_event(row) and not row.read_at}})
        response = JsonResponse({"ok": True, "dashboard": {"today": today.isoformat(), "generatedAt": now.isoformat(),
            "departmentReminders": department_reminders,
            "counts": counts, "moduleCounts": module_counts, "modulesVersion": 1,
            "section": section, "items": items, "total": total, "page": page,
            "pageSize": PAGE_SIZE, "hasMore": offset + PAGE_SIZE < total}})
        response["Cache-Control"] = "private, no-store"
        return response
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)
