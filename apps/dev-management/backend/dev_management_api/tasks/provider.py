"""Project tasks exposed through the task workbench protocol.

All business writes use TaskService. The projection/receipt tables own no
project workflow; they provide stable versions, caller grants and retries.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date

from django.core import signing
from django.db import transaction
from django.db.models import Max
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ..access import permission_service as permissions
from ..projects.models import DevelopmentProject
from ..shared.authentication import PlatformAuthentication, raw_request
from ..shared.exceptions import DomainError
from ..shared.integrations.org_client import AuthOrgClientError, get_auth_organization_snapshot
from .completion import COMPLETED_STATUSES
from .models import ProjectTask, TaskProviderSnapshot, TaskProviderGrant, TaskProviderOperation
from .services import TaskService

APP_ID = "dev-management"
CURSOR_SALT = "dev-management.task-provider.cursor.v1"
MAX_INTEGER = 2**53 - 1
ENVELOPE = {"protocolVersion", "appId", "userId", "actorId"}
SOURCE_ID = re.compile(r"project-task:([1-9][0-9]{0,15})\Z")


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def text(value, maximum, *, empty=False):
    if (not isinstance(value, str) or len(value) > maximum
            or (not empty and not value.strip()) or re.search(r"[\x00-\x1f\ud800-\udfff]", value)):
        raise ValidationError("字段格式错误")
    return value


def integer(value, *, maximum=MAX_INTEGER):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValidationError("编号或版本格式错误")
    return value


def source_id(value):
    match = SOURCE_ID.fullmatch(value) if isinstance(value, str) else None
    if not match or int(match[1]) > MAX_INTEGER:
        raise ValidationError("来源任务编号格式错误")
    return int(match[1])


def identity(request, payload):
    source = raw_request(request)
    who = {"protocolVersion": 1, "appId": APP_ID,
           "userId": str(getattr(source, "auth_user_id", "") or ""),
           "actorId": str(getattr(source, "auth_actor_user_id", "") or getattr(source, "auth_user_id", "") or "")}
    if (not isinstance(payload, dict) or type(payload.get("protocolVersion")) is not int
            or any(payload.get(key) != value for key, value in who.items())):
        raise PermissionDenied("来源应用或登录身份不匹配")
    return who


def refresh_access(request):
    source = raw_request(request)
    if hasattr(source, "_dev_management_access_context"):
        delattr(source, "_dev_management_access_context")
    return source


def visible(request, task):
    return (task is not None and task.deleted_at is None and task.project.deleted_at is None
            and permissions.request_has_permission(raw_request(request), "task.view")
            and permissions.scope_task_queryset(raw_request(request), ProjectTask.objects.filter(pk=task.pk)).exists())


def capabilities(request, task):
    can_view = visible(request, task)
    result = {"canView": can_view, "editableFields": [], "actions": [], "canLocate": can_view}
    if not can_view or permissions.request_task_access(raw_request(request), task) != "manage":
        return result
    # Finalized/paused projects and review tasks must be handled in their source
    # workflow. Completing an individual task never advances its project gate.
    if task.project.status in {"已完成", "暂停"} or task.status == "待评审":
        return result
    result["editableFields"] = ["assignee", "dueDate"] + ([] if task.is_fixed else ["title"])
    result["actions"] = ["reopen"] if task.status in COMPLETED_STATUSES else ["complete"]
    return result


def person(user_id, name=""):
    return {"userId": user_id, "name": name} if user_id else None


def projection(task):
    status = ("completed" if task.status in COMPLETED_STATUSES else
              "not_started" if task.status == "未开始" else
              "pending_confirmation" if task.status == "待评审" else "processing")
    result = {
        "kind": "upsert", "id": f"project-task:{task.pk}", "title": exported_text(task.name) or task.task_no,
        "status": status, "statusLabel": task.status,
        "creator": person(task.created_by_user_id),
        "assignee": person(task.assignee_user_id, exported_text(task.assignee_name_snapshot)),
        # Project/node dates are not task start dates. Do not invent one.
        "startDate": None, "dueDate": task.due_date.isoformat() if task.due_date else None,
        "endedAt": task.completed_at.isoformat() if status == "completed" and task.completed_at else None,
        "pendingAction": "complete" if status == "pending_confirmation" else "",
        "createdAt": task.created_at.isoformat(), "updatedAt": task.updated_at.isoformat(),
    }
    if status == "completed" and task.completed_at is None:
        # Explicitly unknown legacy dates, never substitute sync/archive time.
        result["endedAtUnknown"] = True
    return result


def exported_text(value):
    return re.sub(r"[\x00-\x1f\ud800-\udfff]", " ", value)


def published_snapshot(task, state):
    body = (projection(task) if task is not None and task.deleted_at is None and task.project.deleted_at is None
            else {"kind": "deleted", "id": f"project-task:{state.pk}"})
    fingerprint = digest(body)
    if state.fingerprint != fingerprint or not state.version:
        state.version += 1
        state.fingerprint, state.payload = fingerprint, body
        state.save(update_fields=["version", "fingerprint", "payload"])
    return {**body, "version": state.version}


def lock_source(task_id):
    project_id = ProjectTask.objects.filter(pk=task_id).values_list("project_id", flat=True).first()
    if project_id:
        # Same parent-first order as all existing project mutations, including
        # template sync. Deleted projects are still locked to emit tombstones.
        DevelopmentProject.objects.select_for_update().filter(pk=project_id).first()
    task = ProjectTask.objects.select_related("project", "project_stage").filter(pk=task_id).first()
    state, _ = TaskProviderSnapshot.objects.select_for_update().get_or_create(source_task_id=task_id)
    return task, state


def grant(state, who, values):
    row, _ = TaskProviderGrant.objects.select_for_update().get_or_create(
        snapshot=state, user_id=who["userId"], actor_id=who["actorId"])
    if row.capabilities != values or not row.version:
        row.capabilities, row.version = values, row.version + 1
        row.save(update_fields=["capabilities", "version"])
    return {**values, "version": row.version, "ttlSeconds": 120 if values["canView"] else 0}


def snapshot(request, who, task, state):
    caps = capabilities(request, task)
    old_grant = state.grants.filter(user_id=who["userId"], actor_id=who["actorId"]).first()
    deleted = task is None or task.deleted_at is not None or task.project.deleted_at is not None
    # A denied probe also has a grant row. Its existence alone must not reveal
    # that another user's previously published task has since been deleted.
    if deleted and state.version and old_grant is not None and old_grant.capabilities.get("canView") is True:
        return published_snapshot(task, state)
    elif not caps["canView"]:
        return {"kind": "revoked", "id": f"project-task:{state.pk}", "access": grant(state, who, caps)}
    return {**published_snapshot(task, state), "access": grant(state, who, caps)}


@transaction.atomic
def lookup_item(request, who, task_id, *, refresh=True):
    task, state = lock_source(task_id)
    if refresh:
        refresh_access(request)
    return snapshot(request, who, task, state)


def sync(request, who, payload):
    integer(payload.get("limit"), maximum=200)
    # A smaller page keeps source permission checks and row locks within the
    # workbench's HTTP deadline even when many projects are visible.
    limit = min(payload["limit"], 50)
    cursor = text(payload.get("cursor"), 4096, empty=True)
    if cursor:
        try:
            decoded = signing.loads(cursor, salt=CURSOR_SALT)
            if (not isinstance(decoded, dict) or decoded.get("subject") != [who["userId"], who["actorId"]]
                    or type(decoded.get("after")) is not int or type(decoded.get("until")) is not int
                    or not 0 <= decoded["after"] <= decoded["until"] <= MAX_INTEGER):
                raise ValueError()
            after, until = decoded["after"], decoded["until"]
        except (signing.BadSignature, ValueError, TypeError, KeyError):
            raise ValidationError("同步游标无效，请重新同步") from None
    else:
        after, until = 0, ProjectTask.objects.aggregate(value=Max("pk"))["value"] or 0
    source = refresh_access(request)
    if not permissions.request_has_permission(source, "task.view"):
        raise PermissionDenied("没有开发任务查看权限")
    candidates = permissions.scope_task_queryset(source, ProjectTask.objects.filter(
        pk__gt=after, pk__lte=until, deleted_at__isnull=True, project__deleted_at__isnull=True))
    ids = list(candidates.order_by("pk").values_list("pk", flat=True)[:limit + 1])
    has_more = len(ids) > limit
    # Resolve Auth/participation once per read request, as native list APIs do.
    # Mutations still refresh authority under lock and again after assignment.
    items = [lookup_item(request, who, pk, refresh=False) for pk in ids[:limit]]
    # Each bounded scan restarts at its next cycle, discovering newly granted
    # older IDs too. Missing IDs are NEVER deletion; lookup renews known IDs.
    next_cursor = signing.dumps({"subject": [who["userId"], who["actorId"]],
                                 "after": ids[-2], "until": until}, salt=CURSOR_SALT) if has_more else ""
    return {"items": items, "nextCursor": next_cursor, "hasMore": has_more}


def parse_command(payload):
    command = payload.get("command")
    if not isinstance(command, dict):
        raise ValidationError("任务操作格式错误")
    action = command.get("action")
    if not isinstance(action, str):
        raise ValidationError("任务操作格式错误")
    if action in {"complete", "reopen", "terminate"} and set(command) == {"action"}:
        return command
    fields = command.get("fields")
    if (action != "update" or set(command) != {"action", "fields"} or not isinstance(fields, dict)
            or not fields or set(fields) - {"title", "assignee", "startDate", "dueDate"}):
        raise ValidationError("包含不支持的任务操作或字段")
    for key, value in fields.items():
        if key == "title":
            text(value, 2000)
        elif key == "assignee":
            if value is not None:
                if not isinstance(value, dict) or set(value) != {"userId", "name"}:
                    raise ValidationError("负责人格式错误")
                text(value.get("userId"), 64)
                text(value.get("name"), 255, empty=True)
        elif value is not None:
            try:
                if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                    raise ValueError()
                date.fromisoformat(value)
            except ValueError:
                raise ValidationError("日期格式错误") from None
    return command


def operation_id(value):
    if not isinstance(value, str):
        raise ValidationError("操作编号格式错误")
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError):
        raise ValidationError("操作编号格式错误") from None


def assert_receipt_owner(row, who, task_id):
    if (row.user_id, row.actor_id, row.source_task_id) != (who["userId"], who["actorId"], task_id):
        raise PermissionDenied("操作记录不存在或无权查看")


def receipt(request, who, row):
    result = {"operationId": str(row.pk), "id": f"project-task:{row.source_task_id}",
              "state": row.state, "code": row.code}
    if row.state == "succeeded":
        # Reauthorize even an old successful receipt. Its historical content
        # version is fixed, but its original capability grant is never replayed.
        current = lookup_item(request, who, row.source_task_id)
        if current["kind"] == "upsert":
            result["item"] = {**row.result, "access": current["access"]}
        elif current["kind"] == "revoked":
            result["item"] = current
        else:
            with transaction.atomic():
                _, state = lock_source(row.source_task_id)
                result["item"] = {"kind": "revoked", "id": result["id"], "access": grant(state, who, {
                    "canView": False, "editableFields": [], "actions": [], "canLocate": False,
                })}
    return result


def command_data(request, task, command):
    action = command["action"]
    if action == "complete":
        return {"status": "完成"}
    if action == "reopen":
        return {"status": "进行中"}
    fields, data = command["fields"], {}
    if "title" in fields:
        # Protocol-valid requests may exceed this source's field limits. Check
        # them inside the receipt transaction so rejection is final and replayable,
        # rather than an HTTP error that the workbench must treat as uncertain.
        data["name"] = text(fields["title"], ProjectTask._meta.get_field("name").max_length)
    if "dueDate" in fields:
        data["due_date"] = date.fromisoformat(fields["dueDate"]) if fields["dueDate"] else None
    if "assignee" in fields:
        selected = fields["assignee"]
        employee = None
        if selected is not None:
            _, employees, _ = get_auth_organization_snapshot()
            employee = next((person for person in employees if str(person.get("userId")) == selected["userId"]), None)
            if employee is None:
                raise DomainError("负责人不在当前可用员工目录中", code="ASSIGNEE_UNAVAILABLE", status_code=409)
        name = str(employee.get("rawName") or employee.get("name") or "") if employee else ""
        data.update(assignee_user_id=selected["userId"] if selected else "", assignee_department_id="",
                    assignee_name_snapshot=text(name, ProjectTask._meta.get_field("assignee_name_snapshot").max_length, empty=True))
    return data


@transaction.atomic
def commands(request, who, payload):
    task_id = source_id(payload.get("id"))
    expected = integer(payload.get("expectedVersion"))
    command = parse_command(payload)
    op_id = operation_id(payload.get("operationId"))
    fingerprint = digest({"id": task_id, "version": expected, "command": command})
    row, created = TaskProviderOperation.objects.select_for_update().get_or_create(operation_id=op_id, defaults={
        "source_task_id": task_id, "user_id": who["userId"], "actor_id": who["actorId"], "fingerprint": fingerprint,
    })
    assert_receipt_owner(row, who, task_id)
    if row.fingerprint != fingerprint:
        return {"operationId": str(row.pk), "id": payload["id"], "state": "rejected", "code": "OPERATION_REUSED"}
    if not created:
        return receipt(request, who, row)
    task, state = lock_source(task_id)
    source = refresh_access(request)
    current = snapshot(request, who, task, state)
    allowed = current.get("access", {})
    action = command["action"]
    code = ""
    if current["kind"] != "upsert":
        code = "SOURCE_ACCESS_DENIED"
    elif current["version"] != expected:
        code = "SOURCE_VERSION_CONFLICT"
    elif ((action == "update" and not set(command["fields"]).issubset(allowed["editableFields"]))
          or (action != "update" and action not in allowed["actions"])):
        code = "SOURCE_ACTION_FORBIDDEN"
    if not code:
        try:
            with transaction.atomic():
                task = TaskService.update(task=task, data=command_data(request, task, command), request=request)
                refresh_access(source)  # assignment can remove this caller's last project access
                row.result = published_snapshot(task, state)
        except DomainError as exc:
            code = exc.code
        except ValidationError:
            code = "SOURCE_VALIDATION_FAILED"
        # Auth/directory/network failures roll the whole transaction back so an
        # identical UUID can safely be retried; never persist a false rejection.
    row.state, row.code = ("rejected", code) if code else ("succeeded", "")
    row.save(update_fields=["state", "code", "result"])
    return receipt(request, who, row)


def operations(request, who, payload):
    task_id = source_id(payload.get("id"))
    op_id = operation_id(payload.get("operationId"))
    row = TaskProviderOperation.objects.filter(pk=op_id).first()
    if row is None:
        return {"operationId": str(op_id), "id": payload["id"], "state": "pending", "code": "OPERATION_NOT_FOUND"}
    assert_receipt_owner(row, who, task_id)
    return receipt(request, who, row)


class TaskProviderView(APIView):
    authentication_classes = [PlatformAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def post(self, request, operation):
        payload = request.data
        who = identity(request, payload)
        fields = {"sync": {"cursor", "limit"}, "lookup": {"ids"},
                  "commands": {"operationId", "id", "expectedVersion", "command"},
                  "operations": {"operationId", "id"}, "locate": {"id"}}[operation]
        if set(payload) != ENVELOPE | fields:
            raise ValidationError("请求字段不符合任务接口规范")
        try:
            if operation == "sync":
                result = sync(request, who, payload)
            elif operation == "lookup":
                ids = payload["ids"]
                if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
                    raise ValidationError("一次查询1至100个任务")
                parsed = [source_id(value) for value in ids]
                if len(set(parsed)) != len(parsed):
                    raise ValidationError("查询编号不能重复")
                refresh_access(request)
                result = {"items": [lookup_item(request, who, pk, refresh=False) for pk in parsed]}
            elif operation == "commands":
                result = commands(request, who, payload)
            elif operation == "operations":
                result = operations(request, who, payload)
            else:
                item = lookup_item(request, who, source_id(payload["id"]))
                if item["kind"] != "upsert" or not item["access"]["canLocate"]:
                    raise PermissionDenied("任务不存在或无权定位")
                result = {"id": payload["id"], "locateId": payload["id"]}
        except AuthOrgClientError as exc:
            return Response({"ok": False, "code": "AUTH_ORG_UNAVAILABLE", "message": str(exc)}, status=503)
        response = Response({**who, **result})
        response["Cache-Control"] = "private, no-store"
        return response
