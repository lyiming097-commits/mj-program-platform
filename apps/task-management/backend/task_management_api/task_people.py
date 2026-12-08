"""Task participants and private bookmarks; deliberately independent of ACLs."""

from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TaskFollow, TaskParticipant, TaskWorkspace
from .task_permissions import TaskDomainError, employee_directory_maps, request_user_id


def normalize_participants(values, employees):
    if not isinstance(values, list) or len(values) > 200:
        raise TaskDomainError("参与人必须是人员 ID 数组，最多 200 人", code="INVALID_PARTICIPANTS")
    directory, names = employee_directory_maps(employees)
    result, seen = [], set()
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise TaskDomainError("参与人必须使用人员 ID", code="INVALID_PARTICIPANTS")
        user_id = str(value).strip()
        if not user_id or len(user_id) > 64 or user_id not in directory:
            raise TaskDomainError("参与人不存在、已离职或账号已停用", code="PARTICIPANT_NOT_FOUND")
        if user_id not in seen:
            seen.add(user_id)
            result.append({"id": user_id, "name": names[user_id]})
    return result


def replace_participants(task, participants):
    TaskParticipant.objects.filter(task=task).delete()
    TaskParticipant.objects.bulk_create([
        TaskParticipant(task=task, user_id=row["id"], user_name=row["name"], sort_order=index)
        for index, row in enumerate(participants)
    ])
    getattr(task, "_prefetched_objects_cache", {}).pop("participants", None)


def is_followed(task, request):
    if not task.is_task:
        return False
    if not hasattr(request, "_task_follow_ids"):
        request._task_follow_ids = set(TaskFollow.objects.filter(
            user_id=request_user_id(request),
        ).values_list("task_id", flat=True))
    return task.pk in request._task_follow_ids


@csrf_exempt
@require_http_methods(["PATCH"])
def task_follow(request, task_id):
    from . import task_views as api

    payload = api._body(request)
    if not isinstance(payload, dict) or set(payload) != {"followed"} or not isinstance(payload["followed"], bool):
        return api._error("请提供当前用户的关注状态", code="INVALID_FOLLOW", status=400)
    try:
        _, _, org_revision = api._org_snapshot(request, required=True)
        workspace = api.get_or_create_workspace(request)
        with transaction.atomic():
            workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
            api._refresh_directory_mutation(request, {"orgRevision": org_revision}, org_revision)
            task = api._task_by_id(task_id)
            if not task.is_task or not api.can_view_task(request, task, workspace):
                return api._error("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
            user_id = request_user_id(request)
            if not user_id:
                return api._error("请先登录", code="UNAUTHENTICATED", status=401)
            if payload["followed"]:
                TaskFollow.objects.get_or_create(task=task, user_id=user_id)
            else:
                TaskFollow.objects.filter(task=task, user_id=user_id).delete()
        return JsonResponse({"ok": True, "taskId": str(task.pk), "isFollowed": payload["followed"]})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)
