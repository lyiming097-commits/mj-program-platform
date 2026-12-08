"""Task reminder inbox: a shared, idempotent entry point for assignment and API events."""
from datetime import timedelta

from django.db import transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TaskReminder, TaskWorkspace
from .task_permissions import TaskDomainError
from .task_pool import source_for
from .task_timeline_periods import TERMINAL_STAGES

REMINDER_LIFETIME = timedelta(hours=72)
PAGE_SIZE = 50
SCAN_SIZE = 200
REQUIRED_KIND = "required"


def create_reminder(task, recipient, *, source, event, reason, user_id, actor_id,
                    kind=None, milestone_date=None, deadline_date=None, scheduled_role=""):
    """Retrying an event cannot resurrect a dismissed/expired reminder or extend its life."""
    now = timezone.now()
    kind = kind or ("assignment" if source == "assignment" else "notice")
    row, created = TaskReminder.objects.get_or_create(
        recipient_user_id=recipient, source_key=source, event_key=event,
        defaults={"task": task, "reason": reason, "created_by_user_id": user_id,
            "actor_user_id": actor_id, "created_at": now,
            "expires_at": None if milestone_date or kind == REQUIRED_KIND else now + REMINDER_LIFETIME,
            "kind": kind,
            "milestone_date": milestone_date, "deadline_date": deadline_date, "scheduled_role": scheduled_role},
    )
    if row.task_id != task.pk or row.reason != reason or row.kind != kind:
        raise TaskDomainError("同一提醒事件不能改为其他内容", code="REMINDER_EVENT_CONFLICT", status=409)
    return row, created


def remind_assignments(task, rows, request):
    from . import task_views as api
    if not task.is_task or task.is_deleted or task.workflow_stage in TERMINAL_STAGES:
        return
    for row in rows:
        create_reminder(task, row.user_id, source="assignment", event=str(row.pk), reason="新交办任务",
            user_id=api.request_user_id(request), actor_id=api.request_actor_id(request))


def active_reminders(owner):
    from .task_reminder_schedule import SCHEDULE_KINDS
    return TaskReminder.objects.filter(recipient_user_id=owner, dismissed_at__isnull=True,
        task__is_deleted=False, task__is_task=True).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())
        ).filter(~Q(kind__in=SCHEDULE_KINDS) | (
            ~Q(task__workflow_stage__in=TERMINAL_STAGES)
            # A fired checkpoint survives deadline edits for the rest of its
            # Shanghai business day, including refreshes/new sessions. Tomorrow
            # the original deadline must match again; permissions still apply.
            & (Q(deadline_date=F("task__estimated_completion_date")) | Q(milestone_date=timezone.localdate()))
            & (Q(scheduled_role="assignee", recipient_user_id=F("task__assignee_user_id"))
               | Q(scheduled_role="creator", recipient_user_id=F("task__created_by_user_id")))))


def positive_id(value, *, optional=False):
    if optional and value in (None, ""):
        return None
    if isinstance(value, bool) or len(str(value)) > 19 or not str(value).isascii() or not str(value).isdigit():
        raise TaskDomainError("提醒编号格式错误", code="INVALID_REMINDER_ID")
    value = int(value)
    if not 0 < value < 2**63:
        raise TaskDomainError("提醒编号格式错误", code="INVALID_REMINDER_ID")
    return value


def bounded_text(payload, name, limit):
    value = payload.get(name)
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise TaskDomainError(f"{name} 不能为空且不能超过 {limit} 个字符", code="INVALID_REMINDER_FIELD")
    return value.strip()


def visible_tasks(api, request, workspace, rows, *, compact=False):
    from .task_dashboard import summary_queryset
    query = summary_queryset() if compact else api._task_queryset().select_related("source_department")
    tasks = query.filter(
        pk__in={row.task_id for row in rows}, is_task=True)
    return {task.pk: task for task in tasks if api.can_view_task(request, task, workspace)}


def serialize_reminder(row):
    return {"id": str(row.pk), "reason": row.reason, "kind": row.kind,
        "requiresConfirmation": row.kind == REQUIRED_KIND,
        "confirmedAt": row.read_at.isoformat() if row.kind == REQUIRED_KIND and row.read_at else None,
        "dueDate": row.deadline_date.isoformat() if row.deadline_date else None,
        "milestoneDate": row.milestone_date.isoformat() if row.milestone_date else None,
        "remainingDays": (row.deadline_date - row.milestone_date).days if row.deadline_date and row.milestone_date else None,
        "createdAt": row.created_at.isoformat(),
        "expiresAt": row.expires_at.isoformat() if row.expires_at else None,
        "readAt": row.read_at.isoformat() if row.read_at else None,
        "dismissedAt": row.dismissed_at.isoformat() if row.dismissed_at else None}


def list_reminders(api, request, workspace, owner, *, read_only=False):
    from .task_reminder_schedule import generate_checkpoints, reminder_requires_progress, SCHEDULE_KINDS
    from .task_reminder_responses import can_respond
    presentation = request.GET.get("presentation", "full")
    if presentation not in {"full", "dashboard"} or len(request.GET.getlist("presentation")) > 1:
        raise TaskDomainError("提醒展示方式无效", code="INVALID_REMINDER_PRESENTATION")
    compact = presentation == "dashboard"
    if not read_only:
        generate_checkpoints(owner=owner)
    query = active_reminders(owner)
    keyword = request.GET.get("search", "").strip()[:200]
    if keyword:
        query = query.filter(Q(reason__icontains=keyword) | Q(task__content__icontains=keyword)
            | Q(task__source_department__name__icontains=keyword) | Q(task__source_view__name__icontains=keyword)
            | Q(task__created_by_name__icontains=keyword))
    before = positive_id(request.GET.get("before"), optional=True)
    if before:
        query = query.filter(pk__lt=before)
    # Scan a bounded page, then check real content ACLs before returning titles/reasons.
    rows = list(query.order_by("-pk")[:SCAN_SIZE + 1])
    tasks = visible_tasks(api, request, workspace, rows[:SCAN_SIZE], compact=compact)
    # Only serialize the visible page; batch its unread counters/positions once.
    page_ids = list(dict.fromkeys(row.task_id for row in
        [row for row in rows[:SCAN_SIZE] if row.task_id in tasks][:PAGE_SIZE]))
    page_tasks = [tasks[pk] for pk in page_ids]
    from .task_process_reads import prime_read_summaries
    prime_read_summaries(request, page_tasks)
    if not compact and workspace.document_storage_version:
        from .task_document_positions import prime
        prime(request, page_ids, workspace, task_items={str(task.pk): task for task in page_tasks})
    items, last, serialized = [], None, {}
    for row in rows[:SCAN_SIZE]:
        last = row.pk
        if row.task_id not in tasks:
            continue
        task = tasks[row.task_id]
        if task.pk not in serialized:
            if compact:
                from .task_dashboard import summary
                data = summary(api, request, task, workspace, api._task_assignee_items(task),
                    api._task_workflow_state(task), api._available_task_process_actions(task, request))
            else:
                data = api._serialize_task(task, request, workspace, include_search_detail=True)
            if read_only:
                data = api._personal_work_read_only(data)
                data["personalWorkReadOnly"] = True
            serialized[task.pk] = data
        data = serialized[task.pk]
        needs_response = row.kind in SCHEDULE_KINDS and row.scheduled_role == "assignee" and can_respond(api, request, workspace, task)
        response_allowed = not read_only and needs_response
        event = serialize_reminder(row)
        if row.kind in SCHEDULE_KINDS and event["remainingDays"] is not None and event["remainingDays"] <= 0 and task.estimated_completion_date:
            from .task_reminder_schedule import checkpoint_reason
            event["reason"] = checkpoint_reason((task.estimated_completion_date - timezone.localdate()).days, row.scheduled_role)
        deadline_changed = row.kind in SCHEDULE_KINDS and row.deadline_date != task.estimated_completion_date
        if deadline_changed:
            event["reason"] = f"今日已提醒（触发时剩 {event['remainingDays']} 天），要求完成日期已调整"
        items.append({**event, "deadlineChanged": deadline_changed, "task": data, "source": source_for(task, owner),
            "needsResponse": needs_response, "canRespond": response_allowed,
            "canDismiss": not read_only and not response_allowed and (row.kind != REQUIRED_KIND or bool(row.read_at)),
            "canConfirm": not read_only and row.kind == REQUIRED_KIND and not row.read_at,
            "requiresProgress": needs_response and reminder_requires_progress(row)})
        if len(items) == PAGE_SIZE:
            break
    more = bool(last and (len(rows) > SCAN_SIZE or rows[-1].pk != last))
    result = {"items": items, "capabilities": {"responses": True, "tenDaySchedule": True,
        "nearDeadlineSchedule": True, "sameDayDeadlineRetention": True, "requiredConfirmation": True},
        "nextCursor": str(last) if more else None,
        "throughId": str(rows[0].pk) if rows else None, "serverNow": timezone.now().isoformat()}
    if request.GET.get("dailyBoard") and not before:
        from .task_daily_collaboration import daily_board
        result["dailyBoard"] = daily_board(api, request, workspace, owner, read_only=read_only)
    return result


@csrf_exempt
@require_http_methods(["GET", "POST"])
def task_reminders(request):
    from . import task_views as api
    try:
        viewer = api.request_user_id(request)
        if not viewer:
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        workspace = api.get_or_create_workspace(request)
        org = api._org_snapshot(request, required=True)
        if request.method == "GET":
            owner = api.identity(request.GET.get("userId") or viewer)
            read_only = owner != viewer
            if read_only:
                if owner not in {row["userId"] for row in api._personal_work_people(request, org[0], org[1])}:
                    raise TaskDomainError("无权查看该人员的个人工作", code="PERSONAL_WORK_FORBIDDEN", status=403)
                request = api._personal_work_subject_request(request, owner, org)
            return JsonResponse({"ok": True, "reminders": list_reminders(api, request, workspace, owner, read_only=read_only)})
        payload = api._body(request)
        if not isinstance(payload, dict):
            raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
        if payload.get("userId", viewer) != viewer or request.GET.get("userId", viewer) != viewer:
            raise TaskDomainError("提醒只能由本人标记", code="PERSONAL_WORK_FORBIDDEN", status=403)
        action = payload.get("action")
        if not isinstance(action, str):
            raise TaskDomainError("提醒操作无效", code="INVALID_REMINDER_ACTION")
        if action == "respond":
            from .task_reminder_responses import respond
            return JsonResponse(respond(api, request, workspace, payload, org[2]))
        if action == "create":
            task_id = positive_id(payload.get("taskId"))
            recipient = bounded_text(payload, "recipientUserId", 191)
            source = bounded_text(payload, "source", 60)
            event = bounded_text(payload, "eventId", 191)
            reason = bounded_text(payload, "reason", 500)
            required = payload.get("requiresConfirmation", False)
            if not isinstance(required, bool):
                raise TaskDomainError("是否需要确认必须为布尔值", code="INVALID_REMINDER_FIELD")
            if recipient not in api._canonical_employee_map(org[1]):
                raise TaskDomainError("提醒接收人不存在或已停用", code="INVALID_REMINDER_RECIPIENT")
            with transaction.atomic():
                task = api._task_queryset().select_for_update(of=("self",)).filter(pk=task_id, is_task=True).first()
                if not task or not api.can_view_task(request, task, workspace):
                    raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
                if recipient != viewer and not api.can_edit_task(request, task, workspace):
                    raise TaskDomainError("没有发送此任务提醒的权限", code="TASK_EDIT_FORBIDDEN", status=403)
                subject = api._personal_work_subject_request(request, recipient, org)
                if not api.can_view_task(subject, task, workspace):
                    raise TaskDomainError("接收人没有任务查看权限", code="REMINDER_RECIPIENT_FORBIDDEN", status=403)
                row, created = create_reminder(task, recipient, source=f"api:{viewer}:{source}", event=event,
                    reason=reason, user_id=viewer, actor_id=api.request_actor_id(request),
                    kind=REQUIRED_KIND if required else "notice")
            return JsonResponse({"ok": True, "created": created, "item": serialize_reminder(row)}, status=201 if created else 200)
        if action not in {"read", "read_all", "dismiss", "confirm_read"}:
            raise TaskDomainError("提醒操作无效", code="INVALID_REMINDER_ACTION")
        query = active_reminders(viewer)
        if action == "read_all":
            # Only events present at the loaded snapshot; concurrent arrivals stay unread.
            query = query.filter(pk__lte=positive_id(payload.get("throughId")), read_at__isnull=True)
        else:
            query = query.filter(pk=positive_id(payload.get("id")))
        # Opening a task or marking ordinary notifications read must never
        # acknowledge a mandatory message. Confirmation is a separate action.
        if action in {"read", "read_all"}:
            query = query.exclude(kind=REQUIRED_KIND)
        elif action == "confirm_read":
            query = query.filter(kind=REQUIRED_KIND)
        changed = 0
        with transaction.atomic():
            if action == "dismiss":
                from .task_reminder_schedule import SCHEDULE_KINDS
                from .task_reminder_responses import can_respond
                workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
                api._refresh_directory_mutation(request, {"orgRevision": org[2]}, org[2])
                required = list(query.filter(kind=REQUIRED_KIND, read_at__isnull=True))
                if visible_tasks(api, request, workspace, required):
                    raise TaskDomainError("请先明确确认必读消息", code="REMINDER_CONFIRMATION_REQUIRED", status=409)
                pending = list(query.filter(kind__in=SCHEDULE_KINDS))
                tasks = visible_tasks(api, request, workspace, pending)
                if any(row.scheduled_role == "assignee" and row.task_id in tasks and can_respond(api, request, workspace, tasks[row.task_id]) for row in pending):
                    raise TaskDomainError("请先确认进度或登记处理，再移出此提醒", code="REMINDER_RESPONSE_REQUIRED", status=409)
            last = 0
            while True:
                rows = list(query.filter(pk__gt=last).order_by("pk")[:SCAN_SIZE])
                if not rows:
                    break
                last = rows[-1].pk
                tasks = visible_tasks(api, request, workspace, rows)
                ids = [row.pk for row in rows if row.task_id in tasks]
                field = "dismissed_at" if action == "dismiss" else "read_at"
                actor_field = "dismissed_actor_user_id" if action == "dismiss" else "read_actor_user_id"
                changed += active_reminders(viewer).filter(pk__in=ids, **{f"{field}__isnull": True}).update(
                    **{field: timezone.now(), actor_field: api.request_actor_id(request)})
        return JsonResponse({"ok": True, "changed": changed})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)
