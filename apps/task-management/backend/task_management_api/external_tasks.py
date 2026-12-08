"""Federated summaries, caller-scoped access, and durable source commands.

Source calls are always outside transactions. The workspace lock serializes
local structure writes with summary changes; source and local versions differ.
"""
import uuid
from datetime import timedelta
from types import SimpleNamespace

from django.db import transaction
from django.utils import timezone

from . import external_task_contract as contract, external_task_provider as transport
from .models import (ExternalTaskAccess, ExternalTaskBinding, ExternalTaskOperation,
                     ExternalTaskSyncState, TaskAssignee, TaskItem, TaskWorkspace)
from .task_permissions import TaskDomainError, bump_workspace_revision, get_or_create_workspace


def is_external(task):
    return getattr(task, "record_origin", "local") == "external"


def grants(request):
    if getattr(request, "_external_subject_projection", False) or not getattr(request, "auth_user_id", ""):
        return {}
    who = transport.context(request)
    key = (who["userId"], who["actorId"])
    cached = getattr(request, "_external_task_grants", None)
    if cached is None or cached[0] != key:
        enabled = [app for app, cfg in transport.providers().items()
                   if isinstance(cfg, dict) and cfg.get("enabled", True)]
        rows = ExternalTaskAccess.objects.filter(user_id=key[0], actor_id=key[1], can_view=True,
            expires_at__gt=timezone.now(), binding__app_id__in=enabled, binding__deleted=False,
            binding__source_version__gt=0).select_related("binding")
        cached = (key, {row.binding.task_id: row for row in rows})
        request._external_task_grants = cached
    return cached[1]


def access_for(request, task):
    row = grants(request).get(task.pk)
    return row if row and row.expires_at > timezone.now() else None


def metadata(request, task):
    row = access_for(request, task)
    if row is None:
        return None
    binding = task.external_binding
    config = transport.providers().get(binding.app_id, {})
    return {"appId": binding.app_id, "sourceTaskId": binding.external_id,
            "sourceName": config.get("name", binding.app_id), "sourceVersion": binding.source_version,
            "status": binding.source_status, "statusLabel": binding.source_status_label,
            "syncedAt": binding.synced_at.isoformat(), "accessExpiresAt": row.expires_at.isoformat(),
            "capabilities": row.capabilities if row.task_version == binding.source_version else {},
            "sourceCreatedAt": binding.source_created_at.isoformat() if binding.source_created_at else None,
            "sourceUpdatedAt": binding.source_updated_at.isoformat() if binding.source_updated_at else None}


def clear_cache(request):
    request._external_task_grants = None


def source_call(request, app_id, endpoint, payload):
    who = transport.context(request)
    state_key = {"app_id": app_id, "user_id": who["userId"], "actor_id": who["actorId"]}
    generation = ExternalTaskSyncState.objects.filter(**state_key).values_list("version", flat=True).first() or 0
    generations = getattr(request, "_external_response_generations", {})
    request._external_response_generations = {**generations, app_id: generation}
    try:
        return transport.call(request, app_id, endpoint, payload)
    except TaskDomainError as exc:
        if exc.code == "EXTERNAL_ACCESS_DENIED":
            with transaction.atomic():
                lock_workspace(request)
                state, _ = ExternalTaskSyncState.objects.select_for_update().get_or_create(**state_key)
                state.version += 1
                state.save(update_fields=["version"])
                ExternalTaskAccess.objects.filter(binding__app_id=app_id,
                    user_id=who["userId"], actor_id=who["actorId"]).update(expires_at=timezone.now())
            clear_cache(request)
        raise


def assert_response_current(request, app_id):
    """A slow success must not restore grants after a newer source-wide 403."""
    expected = getattr(request, "_external_response_generations", {}).get(app_id)
    if expected is None:
        return
    who = transport.context(request)
    current = ExternalTaskSyncState.objects.filter(app_id=app_id, user_id=who["userId"],
        actor_id=who["actorId"]).values_list("version", flat=True).first() or 0
    if current != expected:
        raise TaskDomainError("来源授权或同步进度已变化，请重新获取", code="EXTERNAL_SYNC_CONFLICT", status=409)


def lock_workspace(request):
    workspace = get_or_create_workspace(request)
    return TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)


def refresh_metadata(request):
    """Small invalidation receipt; a sync cursor is not a content revision."""
    expires = getattr(request, "_external_refresh_expires_at", None)
    return {"refreshRequired": bool(getattr(request, "_external_refresh_required", False)),
            "accessExpiresAt": expires.isoformat() if expires else None}


def apply_item(request, app_id, value):
    """Caller holds workspace lock. Entire page/receipt rolls back on conflicts."""
    who, now = transport.context(request), timezone.now()
    binding = ExternalTaskBinding.objects.select_for_update().filter(
        app_id=app_id, external_id=value["id"]).first()
    if binding is None:
        task = TaskItem.objects.create(record_origin="external", content="来源任务不可用",
            origin_scope="person", tree_scope="person", tree_user_id=f"external:{app_id}",
            source_scope="external", origin_user_id="", start_date=None)
        binding = ExternalTaskBinding.objects.create(task=task, app_id=app_id, external_id=value["id"])
    else:
        task = TaskItem.objects.select_for_update().get(pk=binding.task_id)
    previous_version, previous_status = binding.source_version, binding.source_status
    kind = value["kind"]
    changed = False
    if kind != "revoked":
        version = value["version"]
        if version == binding.source_version and binding.fingerprint != value["fingerprint"]:
            raise TaskDomainError("来源系统在同一版本返回了不同内容", code="EXTERNAL_VERSION_REUSED", status=409)
        if version > binding.source_version:
            binding.source_version, binding.fingerprint = version, value["fingerprint"]
            binding.deleted = kind == "deleted"
            if not binding.deleted:
                creator, assignee = value["creator"] or {}, value["assignee"] or {}
                task.content = value["title"]
                task.created_by_user_id, task.created_by_name = creator.get("userId", ""), creator.get("name", "")
                task.origin_user_id, task.origin_user_name = task.created_by_user_id, task.created_by_name
                task.assignee_user_id, task.assignee_user_name = assignee.get("userId", ""), assignee.get("name", "")
                task.start_date = contract.day(value["startDate"])
                task.estimated_completion_date = contract.day(value["dueDate"])
                task.workflow_stage = "processing" if value["status"] == "not_started" else value["status"]
                task.pending_action, task.ended_at = value["pendingAction"], contract.stamp(value["endedAt"])
                binding.source_status, binding.source_status_label = value["status"], value["statusLabel"]
                binding.source_created_at = contract.stamp(value["createdAt"])
                binding.source_updated_at = contract.stamp(value["updatedAt"])
                TaskAssignee.objects.filter(task=task).exclude(user_id=task.assignee_user_id).delete()
                if task.assignee_user_id:
                    TaskAssignee.objects.update_or_create(task=task, user_id=task.assignee_user_id,
                                                         defaults={"user_name": task.assignee_user_name})
            # No source write touches local tags, period, parents, placements or
            # original identity. A tombstone hides content, retaining placements.
            task.version += 1
            task.save(update_fields=["content", "created_by_user_id", "created_by_name", "origin_user_id",
                "origin_user_name", "assignee_user_id", "assignee_user_name", "start_date",
                "estimated_completion_date", "workflow_stage", "pending_action", "ended_at", "version", "updated_at"])
            binding.save()
            changed = True
    incoming = value.get("access")
    if incoming:
        grant = ExternalTaskAccess.objects.select_for_update().filter(
            binding=binding, user_id=who["userId"], actor_id=who["actorId"]).first()
        task_version = value.get("version", 0)
        access_fields = {"can_view": incoming["canView"], "capabilities": incoming["capabilities"],
                         "task_version": task_version}
        if grant and incoming["version"] == grant.access_version:
            if any(getattr(grant, key) != access_fields[key] for key in ("can_view", "capabilities")):
                raise TaskDomainError("来源系统授权版本冲突", code="EXTERNAL_ACCESS_VERSION_REUSED", status=409)
            access_fields["task_version"] = max(task_version, grant.task_version)
        if grant is None or incoming["version"] >= grant.access_version:
            access_changed = grant is None or any(
                getattr(grant, key) != access_fields[key] for key in access_fields
            ) or (grant.can_view and grant.expires_at <= now)
            request._external_refresh_required = bool(
                getattr(request, "_external_refresh_required", False) or access_changed)
            expires_at = now + timedelta(seconds=incoming["ttl"])
            if access_fields["can_view"] and not binding.deleted:
                previous_expiry = getattr(request, "_external_refresh_expires_at", None)
                request._external_refresh_expires_at = min(previous_expiry, expires_at) if previous_expiry else expires_at
            ExternalTaskAccess.objects.update_or_create(binding=binding, user_id=who["userId"],
                actor_id=who["actorId"], defaults={**access_fields, "access_version": incoming["version"],
                    "expires_at": expires_at})
    request._external_refresh_required = bool(getattr(request, "_external_refresh_required", False) or changed)
    clear_cache(request)
    if (changed and previous_version and previous_status not in {"", "completed"}
            and not binding.deleted and binding.source_status == "completed"):
        from .personal_archive import on_task_completed
        on_task_completed(task, SimpleNamespace(pk=f"external:{binding.pk}:{binding.source_version}",
            created_at=task.ended_at), actor=who["actorId"])
    return binding, changed


def parsed_items(response):
    raw = response.get("items")
    if not isinstance(raw, list) or len(raw) > 200:
        contract.invalid()
    result = [contract.item(row) for row in raw]
    if len({row["id"] for row in result}) != len(result):
        contract.invalid("来源系统同一页返回重复任务")
    return result


def sync(request, app_id, *, reset=False):
    transport.provider(app_id)
    who = transport.context(request)
    key = {"app_id": app_id, "user_id": who["userId"], "actor_id": who["actorId"]}
    state = ExternalTaskSyncState.objects.filter(**key).first()
    version = state.version if state else 0
    cursor = "" if reset or state is None else state.cursor
    response = source_call(request, app_id, "sync", {"cursor": cursor, "limit": 200})
    items = parsed_items(response)
    next_cursor = contract.string(response.get("nextCursor"), 4096, empty=True)
    if type(response.get("hasMore")) is not bool or (response["hasMore"] and next_cursor == cursor):
        contract.invalid()
    with transaction.atomic():
        workspace = lock_workspace(request)
        current, _ = ExternalTaskSyncState.objects.select_for_update().get_or_create(**key)
        if current.version != version:
            raise TaskDomainError("另一次同步已完成，请重新同步", code="EXTERNAL_SYNC_CONFLICT", status=409)
        bindings, changed = [], False
        for value in items:
            binding, updated = apply_item(request, app_id, value)
            bindings.append({"sourceTaskId": binding.external_id, "taskId": str(binding.task_id)})
            changed |= updated
        current.cursor, current.version, current.synced_at = next_cursor, version + 1, timezone.now()
        current.save()
        if changed:
            bump_workspace_revision(workspace, actor_id=who["actorId"])
    return {"items": bindings, "hasMore": response["hasMore"], "version": current.version,
            **refresh_metadata(request)}


def lookup(request, app_id, ids):
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
        raise TaskDomainError("一次查询 1～100 个来源任务", code="INVALID_EXTERNAL_IDS")
    try:
        ids = list(dict.fromkeys(contract.string(value, 191) for value in ids))
    except TaskDomainError:
        raise TaskDomainError("来源任务编号格式错误", code="INVALID_EXTERNAL_IDS") from None
    response = source_call(request, app_id, "lookup", {"ids": ids})
    items = parsed_items(response)
    # Explicit revoked/deleted responses are mandatory. Omission has no delete
    # semantics, and cannot silently renew a cached grant.
    if {row["id"] for row in items} != set(ids):
        contract.invalid("来源系统未逐条返回查询结果")
    with transaction.atomic():
        workspace = lock_workspace(request)
        assert_response_current(request, app_id)
        bindings, changed = [], False
        for value in items:
            binding, updated = apply_item(request, app_id, value)
            bindings.append(binding)
            changed |= updated
        if changed:
            bump_workspace_revision(workspace, actor_id=transport.context(request)["actorId"])
    return bindings


def visible_binding(request, task_id):
    binding = ExternalTaskBinding.objects.select_related("task").filter(task_id=task_id).first()
    if binding is None or binding.task.is_deleted or access_for(request, binding.task) is None:
        raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
    return binding


def operation_payload(operation):
    return {"operationId": str(operation.pk), "state": operation.state, "code": operation.result_code,
            "taskId": str(operation.binding.task_id), "sourceVersion": operation.result_version}


def reconcile(request, operation, response):
    if response.get("operationId") != str(operation.pk) or response.get("id") != operation.binding.external_id:
        contract.invalid("来源系统操作回执不匹配")
    state = response.get("state")
    if not isinstance(state, str) or state not in {"pending", "succeeded", "rejected"}:
        contract.invalid()
    value = contract.item(response.get("item")) if state == "succeeded" else None
    if value and (value["id"] != operation.binding.external_id
                  or (value["kind"] != "revoked" and value["version"] < operation.expected_version)):
        contract.invalid()
    code = contract.string(response.get("code", ""), 64, empty=True)
    with transaction.atomic():
        workspace = lock_workspace(request)
        assert_response_current(request, operation.binding.app_id)
        current = ExternalTaskOperation.objects.select_for_update().select_related("binding").get(pk=operation.pk)
        if current.state in {"succeeded", "rejected"}:
            return operation_payload(current)
        if value:
            binding, changed = apply_item(request, current.binding.app_id, value)
            current.binding = binding
            if changed:
                bump_workspace_revision(workspace, actor_id=current.actor_id)
        current.state, current.result_code = state, code
        current.result_version = value.get("version") if value else None
        current.save(update_fields=["state", "result_code", "result_version", "updated_at"])
    return operation_payload(current)


def execute(request, task_id, operation_id, expected_version, raw_command):
    try:
        op_id = uuid.UUID(str(operation_id))
    except (ValueError, TypeError, AttributeError):
        raise TaskDomainError("操作编号必须是固定 UUID", code="INVALID_OPERATION_ID") from None
    who = transport.context(request)
    try:
        command = contract.command(raw_command)
        expected_version = contract.integer(expected_version)
    except TaskDomainError:
        raise TaskDomainError("来源任务操作或版本格式错误", code="INVALID_EXTERNAL_COMMAND") from None
    binding = ExternalTaskBinding.objects.filter(task_id=task_id).first()
    if binding is None:
        raise TaskDomainError("外来任务不存在", code="TASK_NOT_FOUND", status=404)
    fingerprint = contract.digest({"taskId": task_id, "who": who, "command": command, "version": expected_version})
    prior = ExternalTaskOperation.objects.select_related("binding").filter(pk=op_id).first()
    if prior and prior.fingerprint != fingerprint:
        raise TaskDomainError("操作编号已用于另一项请求", code="EXTERNAL_OPERATION_REUSED", status=409)
    if prior:
        # The caller owns this receipt even after a successful reassignment
        # removes content visibility. Only the source can decide whether an
        # unknown command may still execute; retry its identical request ID.
        if prior.state in {"succeeded", "rejected"}:
            return operation_payload(prior)
        response = source_call(request, binding.app_id, "commands", {"operationId": str(op_id),
            "id": binding.external_id, "expectedVersion": expected_version, "command": command})
        return reconcile(request, prior, response)
    # Renew authority through the source, even with a locally valid grant.
    lookup(request, binding.app_id, [binding.external_id])
    binding = visible_binding(request, task_id)
    with transaction.atomic():
        lock_workspace(request)
        binding = ExternalTaskBinding.objects.select_for_update().get(pk=binding.pk)
        current = ExternalTaskOperation.objects.filter(pk=op_id).first()
        if current is None:
            grant = access_for(request, binding.task)
            caps = grant.capabilities if grant and grant.task_version == binding.source_version else {}
            allowed = (set(command["fields"]) <= set(caps.get("editableFields", [])) if command["action"] == "update"
                       else command["action"] in caps.get("actions", []))
            if not allowed:
                raise TaskDomainError("来源系统不允许此操作", code="EXTERNAL_ACTION_FORBIDDEN", status=403)
            if binding.source_version != expected_version:
                raise TaskDomainError("来源任务已更新，请核对后再操作", code="EXTERNAL_VERSION_CONFLICT", status=409)
            current = ExternalTaskOperation.objects.create(id=op_id, binding=binding, user_id=who["userId"],
                actor_id=who["actorId"], fingerprint=fingerprint, expected_version=expected_version, command=command)
        elif current.fingerprint != fingerprint:
            raise TaskDomainError("操作编号已用于另一项请求", code="EXTERNAL_OPERATION_REUSED", status=409)
        elif current.state in {"succeeded", "rejected"}:
            return operation_payload(current)
    response = source_call(request, binding.app_id, "commands", {"operationId": str(op_id),
        "id": binding.external_id, "expectedVersion": expected_version, "command": command})
    return reconcile(request, current, response)


def operation_result(request, operation_id):
    who = transport.context(request)
    operation = ExternalTaskOperation.objects.select_related("binding").filter(pk=operation_id,
        user_id=who["userId"], actor_id=who["actorId"]).first()
    if operation is None:
        raise TaskDomainError("操作不存在", code="OPERATION_NOT_FOUND", status=404)
    if operation.state != "pending":
        return operation_payload(operation)
    response = source_call(request, operation.binding.app_id, "operations",
        {"operationId": str(operation.pk), "id": operation.binding.external_id})
    result = reconcile(request, operation, response)
    if result["state"] == "pending" and result["code"] == "OPERATION_NOT_FOUND":
        # The request can fail after our durable receipt but before the source
        # receives it. Recover after reload too, using only the stored intent.
        # Reconcile first validates the receipt identity and concurrent terminal
        # results. The source reauthorizes and deduplicates this exact UUID.
        response = source_call(request, operation.binding.app_id, "commands", {
            "operationId": str(operation.pk), "id": operation.binding.external_id,
            "expectedVersion": operation.expected_version, "command": operation.command})
        return reconcile(request, operation, response)
    return result


def locate(request, task_id):
    binding = ExternalTaskBinding.objects.filter(task_id=task_id).first()
    if binding is None:
        raise TaskDomainError("外来任务不存在", code="TASK_NOT_FOUND", status=404)
    lookup(request, binding.app_id, [binding.external_id])
    binding = visible_binding(request, task_id)
    grant = access_for(request, binding.task)
    if grant.task_version != binding.source_version or not grant.capabilities.get("canLocate"):
        raise TaskDomainError("来源系统不支持定位", code="EXTERNAL_LOCATE_FORBIDDEN", status=403)
    response = source_call(request, binding.app_id, "locate", {"id": binding.external_id})
    if response.get("id") != binding.external_id:
        contract.invalid()
    # Portal/app decides how to resolve this opaque ID. Never return a source-
    # supplied arbitrary URL or execute scripts in the workbench iframe.
    return {"appId": binding.app_id, "locateId": contract.string(response.get("locateId"), 512)}
