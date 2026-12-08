"""Simple bidirectional task links. A link never grants access or changes content."""
from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TaskHistoryLog, TaskRelation, TaskWorkspace
from .task_history import record_histories
from .task_permissions import TaskDomainError

CAPABILITIES = {"taskRelations": 1}
PAGE_SIZE = 30
SCAN_SIZE = 300


def integer(value, *, allow_zero=False):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise TaskDomainError("任务关联编号或版本无效", code="INVALID_TASK_RELATION")
    text = str(value)
    if not text.isascii() or not text.isdigit() or len(text) > 19:
        raise TaskDomainError("任务关联编号或版本无效", code="INVALID_TASK_RELATION")
    result = int(text)
    if not (0 if allow_zero else 1) <= result < 2**63:
        raise TaskDomainError("任务关联编号或版本无效", code="INVALID_TASK_RELATION")
    return result


def response(data, *, status=200):
    result = JsonResponse({"ok": True, "capabilities": CAPABILITIES, **data}, status=status)
    result["Cache-Control"] = "private, no-store"
    return result


def task_summary(api, task):
    state = api._task_workflow_state(task)
    return {"id": str(task.pk), "content": task.content, "workflowState": state,
            "workflowStateLabel": api._task_workflow_state_label(state),
            "assigneeUserName": task.assignee_user_name,
            "assigneeDepartmentId": str(task.assignee_department_id or ""),
            "assigneeDepartmentName": task.assignee_department_name}


def task_or_404(api, request, workspace, task_id, *, locked=False):
    queryset = api._task_queryset().filter(pk=task_id, is_task=True)
    if locked:
        queryset = queryset.select_for_update(of=("self",))
    task = queryset.first()
    if task is None or not api.can_view_task(request, task, workspace):
        raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
    return task


def read_context(api, request, task_id):
    if not api.request_user_id(request):
        raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
    org = api._org_snapshot(request, required=True)
    workspace = api.get_or_create_workspace(request)
    task = api._task_queryset().filter(pk=task_id, is_task=True).first()
    if task is None:
        raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
    subject, supervised = api._personal_work_read_request(request, task, org)
    if not api.can_view_task(subject, task, workspace):
        raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
    return subject, supervised, org, workspace, task


def can_change(api, request, workspace, first, second):
    return api.can_edit_task(request, first, workspace) or api.can_edit_task(request, second, workspace)


def list_relations(api, request, task_id):
    subject, supervised, org, workspace, task = read_context(api, request, task_id)
    rows = TaskRelation.objects.filter(Q(left_task=task) | Q(right_task=task), is_deleted=False).order_by("id")
    # No total includes inaccessible links. Only authorized tasks enter the response.
    targets = {row.right_task_id if row.left_task_id == task.pk else row.left_task_id: row for row in rows}
    items = []
    for target in api._task_queryset().filter(pk__in=targets, is_task=True).order_by("id"):
        if supervised:
            # Supervising someone's personal work is narrower than their whole
            # department ACL. Match the detail endpoint's subject scope as well.
            try:
                api._personal_work_read_request(request, target, org)
            except TaskDomainError as exc:
                if exc.status not in {403, 404}:
                    raise
                continue
        if not api.can_view_task(subject, target, workspace):
            continue
        row = targets[target.pk]
        items.append({"id": str(row.pk), "relationVersion": row.version,
            "canRemove": not supervised and can_change(api, subject, workspace, task, target),
            "createdAt": row.created_at.isoformat(), "task": task_summary(api, target)})
    return response({"taskId": str(task.pk), "items": items, "canLink": not supervised,
                     "readOnly": supervised, "orgRevision": org[2]})


def candidates(api, request, task_id):
    subject, supervised, org, workspace, task = read_context(api, request, task_id)
    if supervised:
        raise TaskDomainError("代看时不能修改任务关联", code="TASK_RELATION_FORBIDDEN", status=403)
    query = request.GET.get("q", "").strip()[:200]
    after = integer(request.GET.get("after", 0), allow_zero=True)
    queryset = api._task_queryset().filter(is_task=True, pk__gt=after).exclude(pk=task.pk)
    if query:
        match = Q(content__icontains=query)
        if query.isascii() and query.isdigit() and len(query) < 19:
            match |= Q(pk=int(query))
        queryset = queryset.filter(match)
    rows = list(queryset.order_by("id")[:SCAN_SIZE + 1])
    links = TaskRelation.objects.filter(Q(left_task=task) | Q(right_task=task))
    by_target = {row.right_task_id if row.left_task_id == task.pk else row.left_task_id: row for row in links}
    items, last = [], None
    for target in rows[:SCAN_SIZE]:
        last = target.pk
        relation = by_target.get(target.pk)
        if relation is not None and not relation.is_deleted:
            continue
        if not api.can_view_task(subject, target, workspace) or not can_change(api, subject, workspace, task, target):
            continue
        items.append({"task": task_summary(api, target), "relationVersion": relation.version if relation else 0})
        if len(items) == PAGE_SIZE:
            break
    more = bool(last and (len(rows) > SCAN_SIZE or rows[-1].pk != last))
    return response({"taskId": str(task.pk), "items": items, "orgRevision": org[2],
                     "nextCursor": str(last) if more else None})


def change_relation(api, request, task_id):
    if not api.request_user_id(request):
        raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
    payload = api._body(request)
    if not isinstance(payload, dict):
        raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
    if request.GET.get("personalWorkUserId", api.request_user_id(request)) != api.request_user_id(request):
        raise TaskDomainError("代看时不能修改任务关联", code="TASK_RELATION_FORBIDDEN", status=403)
    action = payload.get("action")
    if not isinstance(action, str) or action not in {"link", "unlink"}:
        raise TaskDomainError("任务关联操作无效", code="INVALID_TASK_RELATION")
    target_id = integer(payload.get("targetTaskId"))
    expected = integer(payload.get("relationVersion"), allow_zero=True)
    if task_id == target_id:
        raise TaskDomainError("任务不能关联自身", code="TASK_RELATION_SELF")
    _, _, org_revision = api._preflight_directory_mutation(request, payload)
    workspace = api.get_or_create_workspace(request)
    with transaction.atomic():
        workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
        _, _, org_revision = api._refresh_directory_mutation(request, payload, org_revision)
        first_id, second_id = sorted((task_id, target_id))
        first = task_or_404(api, request, workspace, first_id, locked=True)
        second = task_or_404(api, request, workspace, second_id, locked=True)
        if not can_change(api, request, workspace, first, second):
            raise TaskDomainError("需要至少一项任务的编辑权限才能修改关联", code="TASK_RELATION_FORBIDDEN", status=403)
        row = TaskRelation.objects.select_for_update().filter(left_task=first, right_task=second).first()
        current = row.version if row else 0
        linked = bool(row and not row.is_deleted)
        desired = action == "link"
        # An immediate retry has the prior version and already-desired result.
        # Any intervening unlink/relink advances it again and must conflict.
        replay = linked == desired and expected in {current, current - 1}
        if expected != current and not replay:
            raise TaskDomainError("任务关联已变化，请刷新后重新选择", code="TASK_RELATION_CONFLICT", status=409)
        changed = linked != desired
        if changed:
            user, actor = api.request_user_id(request), api.request_actor_id(request)
            if row is None:
                row = TaskRelation.objects.create(left_task=first, right_task=second,
                    created_by_user_id=user, created_actor_user_id=actor,
                    updated_by_user_id=user, updated_actor_user_id=actor)
            else:
                row.is_deleted = not desired
                row.version += 1
                row.updated_by_user_id, row.updated_actor_user_id = user, actor
                row.save(update_fields=["is_deleted", "version", "updated_by_user_id", "updated_actor_user_id", "updated_at"])
            label = "关联任务" if desired else "移除任务关联"
            # Never persist the other task's title: visibility can later be revoked.
            record_histories(request, [{"target_type": TaskHistoryLog.TARGET_TASK,
                "target_id": item.pk, "target_name": "任务", "action": "task_linked" if desired else "task_unlinked",
                "action_label": label, "summary": label,
                "details": {"relationId": str(row.pk), "relationVersion": row.version}}
                for item in (first, second)])
            api.bump_workspace_revision(workspace, actor_id=actor)
        return response({"changed": changed, "item": {"id": str(row.pk) if row else None,
            "relationVersion": row.version if row else 0, "linked": desired,
            "taskId": str(task_id), "targetTaskId": str(target_id)},
            "revision": str(workspace.revision), "orgRevision": org_revision})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def task_relations(request, task_id):
    from . import task_views as api
    try:
        return list_relations(api, request, task_id) if request.method == "GET" else change_relation(api, request, task_id)
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


@require_http_methods(["GET"])
def task_relation_candidates(request, task_id):
    from . import task_views as api
    try:
        return candidates(api, request, task_id)
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)
