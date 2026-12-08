"""Personal unread counters. No receipts, follower lists or ACL grants."""

from django.db import transaction
from django.db.models import BigIntegerField, Count, Max, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TaskHistoryLog, TaskProcessReadState, TaskProcessRecord, TaskWorkspace
from .task_people import is_followed
from .task_permissions import TaskDomainError, request_user_id


def empty_summary():
    return dict(eligible=False, unreadCount=0, readProcessId="0", readHistoryId="0",
                latestProcessId="0", latestHistoryId="0")


def is_reader(task, request):
    user = request_user_id(request)
    assignees = list(task.assignees.all()) if user and task.is_task else []
    assigned = any(row.user_id == user for row in assignees) if assignees else task.assignee_user_id == user
    from .task_deadline_workflow import leader_can_read
    return bool(user and task.is_task and not task.is_deleted and (
        task.origin_user_id == user or assigned
        or leader_can_read(request, task)
        or any(row.user_id == user for row in task.participants.all())
        or is_followed(task, request)
    ))


def unread_content_filter():
    """Only human-written processing notes, not automatic workflow/audit rows.

    The process writer sanitizes HTML and derives content_text, including an
    image marker. Count that compact text in SQL, never fetch inline image blobs
    just to count unread records. Explicit whitespace is portable to PostgreSQL
    and SQLite, including legacy blank text and invisible editor placeholders.
    """
    actions = (
        TaskProcessRecord.ACTION_PROGRESS,
        TaskProcessRecord.ACTION_ACCEPTED,  # Historical manual acceptance notes.
        TaskProcessRecord.ACTION_COMPLETED,
        TaskProcessRecord.ACTION_RETURNED,
        TaskProcessRecord.ACTION_ARCHIVED,
        TaskProcessRecord.ACTION_ABORT_REQUESTED,
        TaskProcessRecord.ACTION_ABORT_APPROVED,
        TaskProcessRecord.ACTION_ABORT_REJECTED,
        TaskProcessRecord.ACTION_ABORTED_BY_CREATOR,
        TaskProcessRecord.ACTION_RESTARTED,
        TaskProcessRecord.ACTION_TASK_ARCHIVED,
        TaskProcessRecord.ACTION_TASK_UNARCHIVED,
        "extension_requested", "extension_approved", "extension_rejected",
        "intervention_requested", "intervention_continued", "intervention_abandoned",
        "completed_directly", "withdrawn", "extension_withdrawn",
    )
    visible_text = "[^\\s\u0085\u00a0\u1680\u2000-\u200f\u2028\u2029\u202f\u205f\u2060\u3000\ufeff]"
    return Q(action__in=actions, content_text__regex=visible_text)


def prime_read_summaries(request, tasks):
    tasks = list(tasks)
    cache = getattr(request, "_task_process_read_summaries", {})
    request._task_process_read_summaries = cache
    eligible = []
    for task in tasks:
        cache[task.pk] = empty_summary()
        if is_reader(task, request):
            eligible.append(task.pk)
            cache[task.pk]["eligible"] = True
    if not eligible:
        return
    user = request_user_id(request)
    for row in TaskProcessReadState.objects.filter(task_id__in=eligible, user_id=user):
        cache[row.task_id].update(readProcessId=str(row.process_id), readHistoryId=str(row.history_id),
                                  latestHistoryId=str(row.history_id))
    cutoff = TaskProcessReadState.objects.filter(task_id=OuterRef("task_id"), user_id=user).values("process_id")[:1]
    for row in TaskProcessRecord.objects.filter(task_id__in=eligible).order_by().values("task_id").annotate(
        latest=Max("pk"), unread=Count("pk", filter=unread_content_filter() & Q(
            pk__gt=Coalesce(Subquery(cutoff), 0, output_field=BigIntegerField()),
        )),
    ):
        cache[row["task_id"]].update(latestProcessId=str(row["latest"]), unreadCount=row["unread"])
    # Keep both high-water marks monotonic for existing clients/read states.
    # Automatic transfer/date history remains in history but never adds
    # unread entries; only aggregate its cursor, without loading audit details.
    history = TaskHistoryLog.objects.filter(target_type="task", node_id="", target_id__in=[str(pk) for pk in eligible])
    for row in history.order_by().values("target_id").annotate(latest=Max("pk")):
        item = cache[int(row["target_id"])]
        item["latestHistoryId"] = str(max(int(item["latestHistoryId"]), row["latest"]))


def read_summary(task, request):
    cache = getattr(request, "_task_process_read_summaries", {})
    if task.pk not in cache:
        prime_read_summaries(request, [task])
    return request._task_process_read_summaries[task.pk]


def _cursor(value):
    if (isinstance(value, bool) or not isinstance(value, (int, str))
            or len(str(value)) > 19 or not str(value).isascii() or not str(value).isdigit()):
        raise TaskDomainError("已读位置格式错误", code="INVALID_PROCESS_READ")
    number = int(value)
    if number > 9223372036854775807:
        raise TaskDomainError("已读位置格式错误", code="INVALID_PROCESS_READ")
    return number


@csrf_exempt
@require_http_methods(["PATCH"])
def mark_process_read(request, task_id):
    from . import task_views as api

    payload = api._body(request)
    if not isinstance(payload, dict) or set(payload) != {"processId", "historyId"}:
        return api._error("请提供当前任务的已读位置", code="INVALID_PROCESS_READ", status=400)
    try:
        process_id, history_id = _cursor(payload["processId"]), _cursor(payload["historyId"])
        if not request_user_id(request):
            return api._error("请先登录", code="UNAUTHORIZED", status=401)
        _, _, revision = api._org_snapshot(request, required=True)
        workspace = api.get_or_create_workspace(request)
        with transaction.atomic():
            # Same lock as process/history writers: no uncommitted earlier ID
            # can appear after advancing the cursor. Never bump task versions.
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            api._refresh_directory_mutation(request, {"orgRevision": revision}, revision)
            task = api._task_by_id(task_id)
            if not task.is_task or not api.can_view_task(request, task, workspace):
                return api._error("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
            if not is_reader(task, request):
                return api._error("当前用户不在此任务的未读提醒范围内", code="PROCESS_READ_FORBIDDEN", status=403)
            if process_id and not TaskProcessRecord.objects.filter(pk=process_id, task=task).exists():
                raise TaskDomainError("处理记录位置已失效，请重新加载", code="INVALID_PROCESS_READ")
            if history_id and not TaskHistoryLog.objects.filter(pk=history_id, target_type="task", target_id=str(task.pk), node_id="").exists():
                raise TaskDomainError("处理记录位置已失效，请重新加载", code="INVALID_PROCESS_READ")
            state, _ = TaskProcessReadState.objects.get_or_create(task=task, user_id=request_user_id(request))
            state.process_id = max(state.process_id, process_id)
            state.history_id = max(state.history_id, history_id)
            state.save(update_fields=["process_id", "history_id", "updated_at"])
            prime_read_summaries(request, [task])
            result = read_summary(task, request)
        return JsonResponse({"ok": True, "taskId": str(task.pk), "processReadState": result})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)
