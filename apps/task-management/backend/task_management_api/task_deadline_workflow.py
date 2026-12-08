"""Receiver promises, deadline approvals and temporary leadership decisions.

All commands use the task/workspace locks and one durable receipt. Requests
never pause active work; terminal tasks must be restarted before more requests.
"""
import hashlib
import json
import uuid

from django.db import connection, transaction
from django.http import JsonResponse
from django.utils import timezone

from .models import (TaskDeadlineExtension, TaskItem, TaskLeaderIntervention,
    TaskMindMapOperation, TaskProcessRecord, TaskWorkspace)
from .task_permissions import (TaskDomainError, can_accept_task, can_manage_task_lifecycle,
    can_view_task, normalize_assignee, request_actor_id, request_user_id, request_user_name)


ACTIONS = frozenset({"accepted", "extension_requested", "extension_approved", "extension_rejected",
    "intervention_requested", "intervention_continued", "intervention_abandoned", "withdrawn", "extension_withdrawn"})
TERMINAL = frozenset({"completed", "terminated"})
INTERVENTION_STATE = "leader_intervention"


def supported(task):
    return task.is_task and not task.is_deleted and task.record_origin == "local"


def has_pending_intervention(task, *, workflow_stage=None):
    stage = task.workflow_stage if workflow_stage is None else workflow_stage
    if not supported(task) or stage in TERMINAL:
        return False
    row = task.pending_leader_intervention if getattr(task, "pending_leader_intervention_id", None) else None
    return bool(row and row.status == "pending" and row.task_id == task.pk)


def leader_can_read(request, task):
    from .task_workflow_withdrawal import leader_can_read as can_retract_decision
    return can_retract_decision(task, request) or bool(has_pending_intervention(task)
        and task.pending_leader_intervention.intervention_user_id == request_user_id(request))


def extension_approval_current(task):
    row = task.pending_deadline_extension if task.pending_deadline_extension_id else None
    return bool(row and row.status == "pending" and row.original_date == task.estimated_completion_date
        and (task.start_date is None or row.requested_date >= task.start_date))


def acceptance_placement_supported(request, workspace=None):
    if workspace is not None:
        supported = workspace.document_storage_version >= 1
        request._task_acceptance_placement_supported = supported
    elif not hasattr(request, "_task_acceptance_placement_supported"):
        from .task_document_workspace import enabled
        request._task_acceptance_placement_supported = enabled()
    return request._task_acceptance_placement_supported


def available_actions(task, request):
    if not supported(task) or task.workflow_stage in TERMINAL:
        return []
    from .task_workflow_policy import personal_task, roles
    from .task_workflow_withdrawal import can_withdraw
    sender, receiver, admin = roles(task, request)
    actions = []
    from .pool_acceptance import pending
    intervening = has_pending_intervention(task)
    active_receiver = receiver and not intervening and task.workflow_stage == "processing"
    if active_receiver and pending(task) and not personal_task(task) and acceptance_placement_supported(request):
        actions.append("accepted")
    if active_receiver and not personal_task(task) and not task.pending_deadline_extension_id:
        actions.append("extension_requested")
    if sender and task.pending_deadline_extension_id:
        if extension_approval_current(task):
            actions.append("extension_approved")
        actions.append("extension_rejected")
    from .task_acceptance import acceptance_state
    # Assignment is required for every role, including administrators.
    if (acceptance_state(task) != "unassigned" and (admin or sender or active_receiver)
            and not personal_task(task) and not intervening):
        actions.append("intervention_requested")
    if not admin and intervening and task.pending_leader_intervention.intervention_user_id == request_user_id(request):
        actions += ["intervention_continued", "intervention_abandoned"]
    if can_withdraw(task, request):
        actions.append("withdrawn")
    extension = task.pending_deadline_extension if task.pending_deadline_extension_id else None
    if active_receiver and extension and extension.status == "pending" and extension.requested_by_user_id == request_user_id(request):
        actions.append("extension_withdrawn")
    return actions


def metadata(task, request):
    from .task_workflow_policy import administrator_mode
    actions = available_actions(task, request)
    extension = task.pending_deadline_extension if task.pending_deadline_extension_id else None
    intervention = task.pending_leader_intervention if task.pending_leader_intervention_id else None
    pending_extension = None
    if extension:
        pending_extension = {"id": str(extension.pk), "requestedCompletionDate": extension.requested_date.isoformat(),
            "promisedCompletionDate": extension.requested_date.isoformat(),
            "originalCompletionDate": extension.original_date.isoformat() if extension.original_date else "",
            "requiredCompletionDate": extension.original_date.isoformat() if extension.original_date else "",
            "reason": extension.reason, "requestedByUserId": extension.requested_by_user_id,
            "requestedByName": extension.requested_by_name, "createdAt": extension.created_at.isoformat()}
    pending_intervention = None
    if intervention and intervention.status == "pending" and intervention.task_id == task.pk:
        pending_intervention = {"id": str(intervention.pk), "status": intervention.status,
            "interventionUserId": intervention.intervention_user_id,
            "interventionName": intervention.intervention_name, "reason": intervention.reason,
            "requestedByUserId": intervention.requested_by_user_id,
            "requestedByName": intervention.requested_by_name, "createdAt": intervention.created_at.isoformat()}
    return {"taskAdministratorMode": bool(administrator_mode(request)),
        "deadlineExtension": {"supported": supported(task), "pending": pending_extension,
        "canRequest": "extension_requested" in actions, "canApprove": "extension_approved" in actions,
        "canReject": "extension_rejected" in actions},
        "leaderIntervention": {"supported": supported(task), "pending": pending_intervention,
            "canRequest": "intervention_requested" in actions, "canResolve": "intervention_continued" in actions},
        "withdrawal": {"id": str((task.workflow_withdrawal or {}).get("id", "")),
            "canWithdraw": "withdrawn" in actions}}


def required_date_edit(request, task, requested):
    if requested != task.estimated_completion_date and not can_manage_task_lifecycle(request, task):
        raise TaskDomainError("只有任务发起方可以直接修改要求完成时间，请申请延期", code="REQUIRED_COMPLETION_DATE_FORBIDDEN", status=403)


def create_extension(request, task, proposed, reason):
    if task.pending_deadline_extension_id:
        raise TaskDomainError("已有延期申请待确认", code="EXTENSION_PENDING", status=409)
    row = TaskDeadlineExtension.objects.create(task=task, requested_date=proposed,
        original_date=task.estimated_completion_date, requested_by_user_id=request_user_id(request),
        requested_by_name=request_user_name(request), reason=reason)
    task.pending_deadline_extension = row
    return row


def acceptance_promise(request, task, spec):
    """Validate explicit acceptance's promise without changing the requirement."""
    from . import task_views as api
    key = next((key for key in ("expectedCompletionDate", "promisedCompletionDate", "estimatedCompletionDate") if key in spec), None)
    deadline = api._normalize_estimated_completion_date(spec.get(key)) if key else task.estimated_completion_date
    if deadline is None:
        raise TaskDomainError("接收任务时请填写预计完成日期", code="ACCEPTANCE_COMPLETION_DATE_REQUIRED")
    if task.start_date and deadline < task.start_date:
        raise TaskDomainError("预计完成日期不能早于开始日期", code="INVALID_ESTIMATED_COMPLETION_DATE")
    return deadline


def ensure_receiver_position(request, task, workspace):
    """Ensure the receiver's permanent tree, then supplementary planned dates."""
    from . import task_document as graph
    from .pool_acceptance import validate_receiver
    from .task_document_service import _write
    from .task_document_workspace import context_document, locked_document
    from .task_acceptance_references import receiver_documents
    def placement(document, node_id, *, changed):
        return {"mapId": str(document.pk), "nodeIds": [node_id], "changed": changed,
            "mapVersions": {str(document.pk): document.revision},
            "mapContext": {"scope": document.scope, "kind": document.kind,
                "ownerUserId": document.owner_user_id, "departmentId": str(document.department_id or ""),
                "effectiveDate": document.effective_date.isoformat() if document.effective_date else ""}}
    def append(document, **meta):
        row = {"id": graph.node_id(), "parentId": "", "type": "reference", "taskId": str(task.pk), "version": 1}
        if meta:
            row["meta"] = meta
        _write(document, graph.insert(document.document, [row], target_id=document.document["rootId"]),
            request_actor_id(request))
        return placement(document, row["id"], changed=True)

    def existing(document):
        return next((node for node in document.document["nodes"]
            if node.get("type") in {"task", "reference"} and node.get("taskId") == str(task.pk)), None)

    def lock(context):
        document = context_document(request, context, workspace, write=True)
        return locked_document(request, str(document.pk), context, workspace, write=True)

    if not task.assignee_department_id:
        owner = request_user_id(request)
        recipient = {"kind": "person", "id": owner}
        document = lock({"scope": "person", "ownerUserId": owner, "kind": "collection"})
        validate_receiver(task, recipient, document, request, workspace)
        from .task_acceptance_positions import personal_positions
        return personal_positions(task, owner, request_actor_id(request))

    context = {"scope": "department", "departmentId": task.assignee_department_id, "kind": "tree"}
    recipient = {"kind": "department", "id": str(task.assignee_department_id)}
    query = receiver_documents("department", task.assignee_department_id)
    if connection.features.supports_json_field_contains:
        query = query.filter(task_ids__contains=[str(task.pk)])
    for document in query.select_for_update().filter(deleted_at=None).order_by("pk"):
        node = existing(document)
        if node:
            return placement(document, node["id"], changed=False)
    document = lock(context)
    validate_receiver(task, recipient, document, request, workspace)
    return append(document)


def _receipt_identity(request, task_id, payload):
    if payload.get("action") == "accepted" and "operationId" not in payload:
        raise TaskDomainError("接收界面已更新，请刷新后重新接收", code="POOL_ACCEPTANCE_COMMAND_REQUIRED", status=409)
    try:
        operation_id = uuid.UUID(str(payload.get("operationId", "")))
    except (ValueError, TypeError, AttributeError):
        raise TaskDomainError("请提供有效操作编号", code="INVALID_PROCESS_OPERATION") from None
    content = {key: value for key, value in payload.items() if key not in {"revision", "orgRevision", "version", "operationId"}}
    fingerprint = hashlib.sha256(json.dumps(["task-deadline-workflow", str(task_id), content],
        sort_keys=True, ensure_ascii=True).encode()).hexdigest()
    return {"operation_id": operation_id, "user_id": request_user_id(request), "actor_id": request_actor_id(request),
        "fingerprint": fingerprint}


def _ensure_resumed_receiver_position(task, request, workspace):
    """A leader's resume command cannot leave accepted work outside its tree.

    This internal append is bound to the locked task's recipient, never an
    arbitrary map from the request. It grants no access to that private map.
    """
    if workspace.document_storage_version < 1:
        return
    from . import task_document as graph
    from .models import TaskMindMapDocument
    from .task_acceptance_references import receiver_documents
    from .task_document_service import document_key, _write
    from .task_document_workspace import NAMESPACE
    department = task.assignee_department_id
    from .task_views import _task_assignee_items
    assignees = [] if department else _task_assignee_items(task)
    owner = str(assignees[0]["userId"]) if assignees else ""
    if not department and not owner:
        return
    query = receiver_documents("department" if department else "person", department or owner)
    if connection.features.supports_json_field_contains:
        query = query.filter(task_ids__contains=[str(task.pk)])
    for document in query.select_for_update().filter(deleted_at=None).order_by("pk"):
        if any(row.get("type") in {"task", "reference"} and str(row.get("taskId")) == str(task.pk)
                for row in document.document.get("nodes", [])):
            return
    scope, kind = ("department", "tree") if department else ("person", "collection")
    key = document_key(scope, department, owner, kind=kind)
    document, _ = TaskMindMapDocument.objects.get_or_create(key=key, defaults={
        "id": uuid.uuid5(NAMESPACE, key), "scope": scope, "kind": kind,
        "department_id": department, "owner_user_id": owner,
        "document": graph.new_document("总目录" if department else "全部任务")})
    if document.deleted_at:
        raise TaskDomainError("接收方任务视图已不可用，请先转交任务", code="RECEIVER_MAP_UNAVAILABLE", status=409)
    row = {"id": graph.node_id(), "parentId": "", "type": "reference", "taskId": str(task.pk), "version": 1}
    _write(document, graph.insert(document.document, [row], target_id=document.document["rootId"]), request_actor_id(request))


def _response(request, task, workspace, org_revision, result, *, replayed=False):
    from . import task_views as api
    readable = can_view_task(request, task, workspace)
    from .task_document_views import mutation_documents
    placement = result.get("placement") if readable else None
    documents = mutation_documents(request, workspace,
        placement.get("mapVersions") or [placement["mapId"]]) if placement else {}
    item = api._serialize_task(task, request, workspace, include_details=True,
        include_legacy_structure=not api._task_has_node_history(task)) if readable else None
    record = TaskProcessRecord.objects.filter(pk=result.get("recordId"), task=task).first()
    body = {"ok": True, "item": item, "task": item, "version": task.version,
        "revision": str(workspace.revision), "orgRevision": org_revision, "replayed": replayed,
        "record": api._serialize_task_process_record(record) if readable and record else None,
        "reloadWorkspace": bool(placement), "placement": placement, **documents}
    if not readable:
        body["unavailableTaskIds"] = [str(task.pk)]
    return JsonResponse(body, status=200 if replayed else 201)


def process(request, task_id, payload):
    from . import task_views as api
    from .pool_acceptance import accept
    identity = _receipt_identity(request, task_id, payload)
    action = payload["action"]
    content_html, content_text = api._normalize_task_process_content(payload.get("contentHtml", ""), allow_empty=True)
    if action in {"extension_rejected", "intervention_requested", "intervention_continued", "intervention_abandoned"} and not content_text.strip():
        raise TaskDomainError("请填写处理说明", code="INVALID_PROCESS_CONTENT")
    workspace = api.get_or_create_workspace(request)
    _, _, org_revision = api._preflight_directory_mutation(request, payload, node_transfer=True)
    with transaction.atomic():
        workspace = TaskWorkspace.objects.select_for_update().get(pk=workspace.pk)
        _, employees, org_revision = api._refresh_directory_mutation(request,
            {**payload, "orgRevision": org_revision}, org_revision)
        task = api._task_detail_queryset().select_for_update(of=("self",)).filter(pk=task_id).first()
        if task is None:
            raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
        receipt = TaskMindMapOperation.objects.filter(**{key: identity[key] for key in ("operation_id", "user_id", "actor_id")}).first()
        if receipt:
            if receipt.fingerprint != identity["fingerprint"] or receipt.result.get("kind") != "task-deadline-workflow":
                raise TaskDomainError("操作编号已用于不同内容", code="PROCESS_OPERATION_REUSED", status=409)
            return _response(request, task, workspace, org_revision, receipt.result, replayed=True)
        if not can_view_task(request, task, workspace):
            raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
        if action == "accepted" and not acceptance_placement_supported(request, workspace):
            raise TaskDomainError("接收任务需要新版工作计划，请先完成任务脑图升级", code="ACCEPTANCE_STORAGE_REQUIRED", status=409)
        api._lock_revision(payload, workspace, task_content_only=True)
        api._lock_task_version(payload, task)
        if payload.get("expectedWorkflowStage") != task.workflow_stage:
            raise TaskDomainError("任务状态已变化，请刷新后重试", code="WORKFLOW_STATE_CHANGED", status=409)
        if task.workflow_stage in TERMINAL:
            raise TaskDomainError("任务已结束，请先重启任务", code="PROCESS_ACTION_FORBIDDEN", status=403)
        if (action == "extension_approved" and can_manage_task_lifecycle(request, task)
                and task.pending_deadline_extension_id and not extension_approval_current(task)):
            raise TaskDomainError("任务日期已变化，请先驳回旧申请后重新申请", code="EXTENSION_DEADLINE_CHANGED", status=409)
        if action not in available_actions(task, request):
            raise TaskDomainError("当前无权执行此操作或申请状态已变化", code="PROCESS_ACTION_FORBIDDEN", status=403)
        placement = None
        if action == "accepted":
            # Explicitly confirm the promise even when the requirement provides
            # a default. Structural drags never enter this business operation.
            if not any(key in payload for key in ("expectedCompletionDate", "promisedCompletionDate")):
                raise TaskDomainError("接收任务时请填写预计完成日期", code="ACCEPTANCE_COMPLETION_DATE_REQUIRED")
            acceptance_promise(request, task, payload)
            placement = ensure_receiver_position(request, task, workspace)
            accept(request, task, payload)
            record = task.process_records.filter(action="accepted").first()
        else:
            from . import task_workflow_withdrawal as withdrawal
            before_submission = withdrawal.snapshot(task)
            from_state = api._task_workflow_state(task)
            fields = {"version", "actor_user_id", "updated_at"}
            audit_content = ""
            if action == "withdrawn":
                fields.update(withdrawal.apply(task, request, payload.get("expectedSubmissionId")))
            elif action == "extension_requested":
                proposed = api._normalize_estimated_completion_date(payload.get("requestedCompletionDate", payload.get("promisedCompletionDate")))
                if proposed is None or (task.estimated_completion_date and proposed <= task.estimated_completion_date) or (task.start_date and proposed < task.start_date):
                    raise TaskDomainError("延期日期须晚于要求完成时间，且不能早于开始日期", code="INVALID_EXTENSION_DATE")
                create_extension(request, task, proposed, content_text)
                task.promised_completion_date = proposed
                fields.update(("promised_completion_date", "pending_deadline_extension"))
                audit_content = f"申请完成日期：{proposed.isoformat()}"
            elif action in {"extension_approved", "extension_rejected", "extension_withdrawn"}:
                row = task.pending_deadline_extension
                expected = payload.get("expectedExtensionId", payload.get("expectedExtensionRequestId"))
                if not row or str(row.pk) != str(expected) or row.status != "pending":
                    raise TaskDomainError("延期申请已变化", code="EXTENSION_STALE", status=409)
                if action == "extension_approved" and row.original_date != task.estimated_completion_date:
                    raise TaskDomainError("要求完成时间已变化，请先驳回旧申请后重新申请", code="EXTENSION_DEADLINE_CHANGED", status=409)
                if action == "extension_approved":
                    if task.start_date and row.requested_date < task.start_date:
                        raise TaskDomainError("申请日期早于当前开始日期，请重新申请", code="EXTENSION_DEADLINE_CHANGED", status=409)
                    task.estimated_completion_date = row.requested_date
                    fields.add("estimated_completion_date")
                row.status = "approved" if action == "extension_approved" else "cancelled" if action == "extension_withdrawn" else "rejected"
                row.decided_by_user_id, row.decision_reason, row.decided_at = request_user_id(request), content_text, timezone.now()
                row.save(update_fields=["status", "decided_by_user_id", "decision_reason", "decided_at"])
                task.pending_deadline_extension = None
                fields.add("pending_deadline_extension")
                audit_content = f"申请完成日期：{row.requested_date.isoformat()}"
            elif action == "intervention_requested":
                try:
                    target, name = normalize_assignee(payload.get("interventionUserId"), employees=employees)
                except TaskDomainError as exc:
                    raise TaskDomainError("介入人员不存在、已离职或账号已停用，请重新选择", code="INVALID_INTERVENTION_USER") from exc
                if not target:
                    raise TaskDomainError("请选择有效介入人员", code="INVALID_INTERVENTION_USER")
                task.pending_leader_intervention = TaskLeaderIntervention.objects.create(task=task,
                    intervention_user_id=target, intervention_name=name, requested_by_user_id=request_user_id(request),
                    requested_by_name=request_user_name(request), reason=content_text, from_stage=task.workflow_stage)
                fields.add("pending_leader_intervention")
                audit_content = f"介入人员：{name}"
            else:
                row = task.pending_leader_intervention
                expected = payload.get("expectedInterventionId", payload.get("expectedInterventionRequestId"))
                if not row or str(row.pk) != str(expected) or row.status != "pending":
                    raise TaskDomainError("介入申请已变化", code="INTERVENTION_STALE", status=409)
                row.status = "continued" if action == "intervention_continued" else "abandoned"
                audit_content = f"介入人员：{row.intervention_name}"
                row.decision_reason, row.decided_at = content_text, timezone.now()
                row.save(update_fields=["status", "decision_reason", "decided_at"])
                task.pending_leader_intervention = None
                fields.add("pending_leader_intervention")
                if action == "intervention_abandoned" and task.workflow_stage not in TERMINAL:
                    task.workflow_stage, task.pending_action = "pending_confirmation", "terminate"
                    task.ended_at = None
                    fields.update(("workflow_stage", "pending_action", "ended_at", "pending_abandon_record"))
                elif action == "intervention_continued":
                    _ensure_resumed_receiver_position(task, request, workspace)
                    task.workflow_stage, task.pending_action = "processing", ""
                    task.pending_abandon_record = None
                    task.ended_at = None
                    # A decision to continue resumes work, including a request
                    # raised before acceptance; it never changes either date.
                    from .task_acceptance import acceptance_state
                    has_receiver = acceptance_state(task) != "unassigned"
                    if has_receiver:
                        task.acceptance_state = "accepted"
                    if has_receiver and not task.accepted_at:
                        task.accepted_at = timezone.now()
                        task.accepted_by_user_id, task.accepted_by_name = request_user_id(request), request_user_name(request)
                    fields.update(("workflow_stage", "pending_action", "pending_abandon_record", "ended_at",
                        "acceptance_state", "accepted_at", "accepted_by_user_id", "accepted_by_name"))
            task.version += 1
            task.actor_user_id = request_actor_id(request)
            # The processing tab and unread counts contain only the user's
            # notes. Generated dates/people belong to the audit history.
            record = api._create_task_process_record(task, request, action=action, from_stage=from_state,
                to_stage=api._task_workflow_state(task), content_html=content_html, content_text=content_text, task_version=task.version)
            if action == "intervention_abandoned":
                task.pending_abandon_record = record
            if action in {"intervention_requested", "intervention_continued", "intervention_abandoned"}:
                withdrawal.capture(task, record, before_submission)
                fields.add("workflow_withdrawal")
            task.save(update_fields=fields)
            system_summary = f"{record.get_action_display()}「{task.content}」\n{audit_content}"
            api.record_history(request, target_type="task", target_id=task.pk, target_name=task.content,
                action=action, action_label=record.get_action_display(),
                summary=system_summary,
                details={"processRecordId": str(record.pk), "contentText": content_text, "systemSummary": system_summary,
                    "fromState": from_state, "toState": api._task_workflow_state(task)})
        api.bump_workspace_revision(workspace, actor_id=request_actor_id(request))
        result = {"kind": "task-deadline-workflow", "taskId": str(task.pk), "recordId": str(record.pk), "placement": placement}
        TaskMindMapOperation.objects.create(**identity, result=result)
        task = api._task_detail_queryset().get(pk=task.pk)
        return _response(request, task, workspace, org_revision, result)
