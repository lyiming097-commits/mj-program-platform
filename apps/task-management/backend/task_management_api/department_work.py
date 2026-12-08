"""Department inbox and today's collaboration, separate from saved tree positions."""
from collections import defaultdict

from django.db import transaction
from django.db.models import CharField, Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Cast
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .models import TaskDepartmentCollaborationEntry, TaskProcessRecord
from .task_dashboard import summary
from .task_permissions import TaskDomainError, department_tree_permission_levels
from .task_pool import source_for
from .task_process_reads import prime_read_summaries, read_summary, unread_content_filter
from .task_reminder_schedule import is_checkpoint_day, is_progress_checkpoint_day
from .task_timeline_periods import TERMINAL_STAGES


def relationships_for(task, assignees, display_ids):
    scope = task.source_scope or task.origin_scope
    sender = task.source_department_id or task.origin_department_id
    receiver = task.assignee_department_id
    if scope == "company" and receiver:
        return [(receiver, "incoming")]
    if scope == "department" and sender:
        if receiver and display_ids.get(sender, sender) != display_ids.get(receiver, receiver):
            return [(receiver, "dept_incoming"), (sender, "dept_outgoing")]
        if not receiver and assignees:
            return [(sender, "outgoing")]
    return []


def inbox_eligible(task, department_id):
    from .pool_acceptance import pending
    return bool(department_id) and pending(task) and task.assignee_department_id == department_id


def department_progress_records(department_id):
    # Keep legacy history's established meaning; new records freeze the actual
    # receiving-department authority when written. Sender notes cannot satisfy
    # a report, and a later transfer cannot reuse the old department's report.
    # Outgoing tasks assigned to a person keep their existing progress display.
    return TaskProcessRecord.objects.filter(unread_content_filter(), action=TaskProcessRecord.ACTION_PROGRESS).filter(
        Q(reporting_department_id__isnull=True) | Q(reporting_department_id=department_id)
        | Q(task__assignee_department_id__isnull=True))


def parameters(request):
    if set(request.GET) - {"departmentIds", "date"} or any(len(request.GET.getlist(key)) != 1 for key in request.GET):
        raise TaskDomainError("部门工作查询参数无效", code="INVALID_DEPARTMENT_WORK_QUERY")
    values = request.GET.get("departmentIds", "").split(",")
    if not 1 <= len(values) <= 200 or any(len(value) > 19 or not value.isascii() or not value.isdigit()
            or not 0 < int(value) < 2 ** 63 for value in values):
        raise TaskDomainError("请选择有效部门", code="INVALID_DEPARTMENT_WORK_QUERY")
    return set(map(int, values))


@require_http_methods(["GET"])
def department_work(request):
    from . import task_views as api
    try:
        if not api.request_user_id(request):
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        requested = parameters(request)
        workspace = api.get_or_create_workspace(request)
        departments, _, org_revision = api._org_snapshot(request, required=True)
        from .department_usage import department_display_ids
        display_ids = department_display_ids(departments, request=request)
        requested = {display_ids[pk] for pk in requested if pk in display_ids}
        levels = department_tree_permission_levels(request, workspace)
        allowed = {pk for pk in levels if display_ids.get(pk) in requested}
        # Ancestor-only roots have no content grant. Return no counts or tasks
        # for them, even when they are necessary to draw the organization path.
        result = {str(pk): {"departmentId": str(pk), "canArrange": levels.get(pk) == "manage",
            "pool": {"items": [], "acceptanceSupported": bool(workspace.document_storage_version),
                "independentAcceptanceSupported": bool(workspace.document_storage_version)}, "items": [], "progressHistory": []}
            for pk in sorted({display_ids[pk] for pk in allowed})}
        today = timezone.localdate()
        current = request.GET.get("date") == today.isoformat()
        scope = (Q(assignee_department_id__in=allowed)
            | Q(source_scope="department", source_department_id__in=allowed)
            | Q(source_scope="", origin_scope="department", origin_department_id__in=allowed))
        with transaction.atomic():
            entries = {(row.department_id, row.task_id, row.relationship): row
                for row in TaskDepartmentCollaborationEntry.objects.filter(department_id__in=allowed, business_date=today)}
            query = api._task_queryset().select_related("source_department").filter(scope, is_task=True)
            # Same ordering as completion/reassignment; never hold the shared
            # workspace write lock for a read or create new task positions here.
            progress = department_progress_records(Cast(OuterRef("assignee_department_id"), CharField()))
            progress_for_task = progress.filter(task_id=OuterRef("pk"))
            progress_today = progress_for_task.filter(created_at__date=today)
            query = query.annotate(has_progress_history=Exists(progress_for_task), progress_recorded_at=Subquery(
                progress_today.order_by("-created_at", "-pk").values("created_at")[:1])).filter(
                    ~Q(workflow_stage__in=TERMINAL_STAGES) | Q(pk__in=[key[1] for key in entries])
                    | Q(assignee_department_id__in=allowed, has_progress_history=True))
            tasks = [task for task in query.order_by("pk").select_for_update(of=("self",))
                if api.can_view_task(request, task, workspace)]
            prime_read_summaries(request, tasks)
            history_by_task = defaultdict(list)
            # Bulk read metadata only; never pull rich-text/image bodies into
            # the reminder response. Task visibility was checked above.
            history = department_progress_records(Cast(F("task__assignee_department_id"), CharField()))
            for record in history.filter(task_id__in=[task.pk for task in tasks]).order_by("-created_at", "-pk").values("pk", "task_id", "created_at"):
                history_by_task[record["task_id"]].append(record)
            additions = []
            for task in tasks:
                assignees = api._task_assignee_items(task)
                state = api._task_workflow_state(task)
                item = summary(api, request, task, workspace, assignees, state, api._available_task_process_actions(task, request))
                source = source_for(task, api.request_user_id(request))
                if inbox_eligible(task, task.assignee_department_id) and task.assignee_department_id in allowed:
                    group_id = display_ids[task.assignee_department_id]
                    result[str(group_id)]["pool"]["items"].append({"task": item, "source": source, "placementAction": "reference",
                        "scheduledCount": 0, "isNew": False})
                for department_id, relationship in relationships_for(task, assignees, display_ids):
                    if department_id not in allowed:
                        continue
                    group_id = display_ids[department_id]
                    group = result[str(group_id)]
                    if relationship in {"incoming", "dept_incoming"}:
                        group["progressHistory"].extend({"task": {**item, "source": source},
                            "relationship": relationship, "progressRecordId": str(record["pk"]),
                            "progressRecordedAt": timezone.localtime(record["created_at"]).isoformat()}
                            for record in history_by_task[task.pk])
                    if current:
                        admit_reminder(task, item, group, department_id, relationship, source, state,
                                       today, entries, additions, request)
            TaskDepartmentCollaborationEntry.objects.bulk_create(additions, ignore_conflicts=True)
        return JsonResponse({"ok": True, "date": today.isoformat(), "departments": list(result.values()),
            "revision": str(workspace.revision), "orgRevision": org_revision})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


def admit_reminder(task, item, group, department_id, relationship, source, state, today, entries, additions, request):
    received = relationship in {"incoming", "dept_incoming"}
    entry = entries.get((department_id, task.pk, relationship))
    remaining = (task.estimated_completion_date - today).days if task.estimated_completion_date else None
    due = is_checkpoint_day(remaining)
    reasons = []
    if not received:
        if task.workflow_stage == "pending_confirmation":
            reasons.append("待确认")
        unread = read_summary(task, request)["unreadCount"]
        if unread:
            reasons.append(f"{unread} 条未读处理内容")
    multiple = is_progress_checkpoint_day(remaining)
    recorded_at = task.progress_recorded_at
    if entry is None:
        if state in TERMINAL_STAGES or not (due or reasons):
            return
        entry = TaskDepartmentCollaborationEntry(department_id=department_id, business_date=today,
            task=task, relationship=relationship, deadline_date=task.estimated_completion_date,
            progress_required=received and multiple)
        additions.append(entry)
    checkpoint = (entry.deadline_date - today).days if entry.deadline_date else None
    # Today's first admitted event freezes its obligation in both directions:
    # editing the live deadline neither clears nor upgrades that event.
    # Registration remains available after a same-day completion/termination.
    # Its original trigger still determines both the UI and server validation.
    progress_due = received and entry_requires_progress(entry)
    from .task_permissions import can_accept_task
    can_respond = (received and task.record_origin == "local" and can_accept_task(request, task)
        and TaskProcessRecord.ACTION_PROGRESS in item.get("availableProcessActions", []))
    group["items"].append({"task": {**item, "source": source}, "relationship": relationship,
        "admitted": True, "reasons": reasons, "remainingDays": remaining,
        "checkpointRemainingDays": checkpoint, "canRespond": can_respond,
        "needsResponse": can_respond and not bool(recorded_at),
        "progressRequired": progress_due, "progressRecorded": bool(recorded_at),
        "progressRecordedAt": timezone.localtime(recorded_at).isoformat() if recorded_at else ""})


def progress_context(task, payload, request=None):
    """Resolve a department reminder without trusting a browser's live countdown."""
    if "reminderContext" not in payload:
        return None
    context = payload["reminderContext"]
    if (payload.get("action") != TaskProcessRecord.ACTION_PROGRESS or not isinstance(context, dict)
            or set(context) != {"kind", "departmentId", "date"} or context.get("kind") != "department"
            or not isinstance(context.get("departmentId"), str) or not isinstance(context.get("date"), str)):
        raise TaskDomainError("进展提醒来源无效，请重新打开提醒", code="INVALID_REMINDER_CONTEXT")
    today = timezone.localdate()
    if (context["date"] != today.isoformat() or not task.assignee_department_id
            or context["departmentId"] != str(task.assignee_department_id)):
        raise TaskDomainError("提醒日期或接收部门已变化，请刷新", code="REMINDER_STALE", status=409)
    entry = TaskDepartmentCollaborationEntry.objects.filter(task=task,
        department_id=task.assignee_department_id, business_date=today,
        relationship__in=("incoming", "dept_incoming")).order_by("pk").first()
    if not entry:
        raise TaskDomainError("提醒不存在或已失效，请刷新", code="REMINDER_STALE", status=409)
    from .task_permissions import can_accept_task
    if request is not None and not can_accept_task(request, task):
        raise TaskDomainError("无权代表接收部门登记进展", code="REMINDER_RESPONSE_FORBIDDEN", status=403)
    if department_progress_records(str(task.assignee_department_id)).filter(task=task, created_at__date=today).exists():
        raise TaskDomainError("今日进展已登记，请刷新查看", code="REMINDER_ALREADY_RESPONDED", status=409)
    return entry


def entry_requires_progress(entry):
    # Older code upgraded the flag after a same-day deadline edit. The original
    # trigger dates remain authoritative even for those already stored rows.
    if entry.deadline_date and entry.business_date:
        return is_progress_checkpoint_day((entry.deadline_date - entry.business_date).days)
    return entry.progress_required


def inbox_members(api, request, workspace, payload):
    """Old reference-only drags cannot bypass atomic acceptance."""
    raise TaskDomainError("任务池已改为原子接收，请刷新页面后重新拖入", code="POOL_ACCEPTANCE_COMMAND_REQUIRED", status=409)
