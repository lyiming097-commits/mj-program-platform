"""Pending inbox references and a separately invoked task acknowledgement."""
from html import unescape

from django.utils.html import strip_tags
from django.utils import timezone

from .models import TaskItem, TaskProcessRecord
from .task_acceptance import acceptance_state, schedule_state
from .task_permissions import TaskDomainError, can_accept_task, request_user_id, request_actor_id, request_user_name


def pending(task):
    return (task.is_task and not task.is_deleted and task.record_origin == "local"
        and task.workflow_stage == TaskItem.WORKFLOW_STAGE_PROCESSING
        and acceptance_state(task) == "pending_acceptance")


def validate_receiver(task, recipient, document, request, workspace):
    from .task_permissions import task_assignee_matches_user
    if not isinstance(recipient, dict) or recipient.get("kind") not in ("person", "department"):
        raise TaskDomainError("请选择接收方任务池", code="INVALID_POOL_RECIPIENT")
    identity = str(recipient.get("id") or "")
    if recipient["kind"] == "person":
        matches = (identity == request_user_id(request) and not task.assignee_department_id
            and task_assignee_matches_user(task, identity))
        target_matches = (document.scope == "person" and document.owner_user_id == identity
            and document.kind in {"daily", "collection", "memo"} and not document.view_id)
    else:
        matches = bool(task.assignee_department_id and identity == str(task.assignee_department_id))
        target_matches = document.scope == "department" and str(document.department_id) == identity and document.kind == "tree"
    if not matches or not pending(task):
        raise TaskDomainError("任务接收方或接收状态已变化，请刷新任务池", code="TASK_POOL_CONFLICT", status=409)
    if not target_matches:
        raise TaskDomainError("任务只能拖入接收方自己的工作计划或部门树", code="POOL_RECIPIENT_TARGET_MISMATCH", status=403)
    if document.kind == "daily" and document.effective_date < timezone.localdate():
        raise TaskDomainError("请安排到今天或未来日期", code="POOL_PAST_DATE")
    if not can_accept_task(request, task, workspace):
        raise TaskDomainError("没有接收此任务的权限", code="PROCESS_ACTION_FORBIDDEN", status=403)


def accept(request, task, spec):
    """Explicit acceptance only; caller holds task/workspace and position locks."""
    from . import task_views as api
    from .task_deadline_workflow import acceptance_promise, create_extension
    deadline = acceptance_promise(request, task, spec)
    content_html, content_text = api._normalize_task_process_content(spec.get("contentHtml", ""), allow_empty=True)
    needs_extension = bool(task.estimated_completion_date and deadline > task.estimated_completion_date)
    # The regular plain-text projection includes an image placeholder. A late
    # acceptance needs actual explanation text, not only an image or markup.
    if needs_extension and not unescape(strip_tags(content_html)).strip():
        raise TaskDomainError("预计完成日期晚于要求完成日期，请填写延期申请说明", code="INVALID_PROCESS_CONTENT")
    previous_due = task.promised_completion_date
    next_version = task.version + 1
    record = api._create_task_process_record(task, request, action=TaskProcessRecord.ACTION_ACCEPTED,
        from_stage="pending_acceptance", to_stage=schedule_state(task), content_html=content_html,
        content_text=content_text, task_version=next_version)
    task.promised_completion_date = deadline
    pending_extension = task.pending_deadline_extension if task.pending_deadline_extension_id else None
    # Approval must refer to the reason confirmed during this acceptance. Keep
    # the old request/history intact and replace it when its meaning changes;
    # formatting-only changes have identical normalized text and reuse it.
    if pending_extension and (not needs_extension or pending_extension.requested_date != deadline
            or pending_extension.original_date != task.estimated_completion_date
            or pending_extension.reason != content_text):
        pending_extension.status, pending_extension.decided_at = "cancelled", timezone.now()
        pending_extension.save(update_fields=["status", "decided_at"])
        task.pending_deadline_extension = None
    if needs_extension and not task.pending_deadline_extension_id:
        create_extension(request, task, deadline, content_text)
        extension_text = f"接收时申请延期至 {deadline.isoformat()}；要求完成时间 {task.estimated_completion_date.isoformat()}"
        extension_record = api._create_task_process_record(task, request, action="extension_requested",
            from_stage=schedule_state(task), to_stage=schedule_state(task), content_html="",
            content_text="", task_version=next_version)
        extension_summary = f"{extension_record.get_action_display()}\n{extension_text}"
        api.record_history(request, target_type="task", target_id=task.pk, target_name=task.content,
            action="extension_requested", action_label=extension_record.get_action_display(), summary=extension_summary,
            details={"processRecordId": str(extension_record.pk), "contentText": "", "systemSummary": extension_summary})
    task.acceptance_state = "accepted"
    task.accepted_at = record.created_at
    task.accepted_by_user_id = request_user_id(request)
    task.accepted_by_name = request_user_name(request)
    task.actor_user_id = request_actor_id(request)
    task.version = next_version
    task.save(update_fields=["promised_completion_date", "pending_deadline_extension", "acceptance_state", "accepted_at", "accepted_by_user_id",
        "accepted_by_name", "actor_user_id", "version", "updated_at"])
    changes = [{"field": "workflowState", "label": "任务状态", "before": "待接收", "after": api._task_workflow_state_label(schedule_state(task))},
        {"field": "promisedCompletionDate", "label": "负责人预计完成日期",
         "before": previous_due.isoformat() if previous_due else "", "after": deadline.isoformat()}]
    api.record_history(request, target_type="task", target_id=task.pk, target_name=task.content,
        action=TaskProcessRecord.ACTION_ACCEPTED, action_label=record.get_action_display(),
        summary=api.history_summary(f"接收「{task.content}」", changes=changes,
            lines=(f"【处理说明】{content_text}",) if content_text else ()),
        details={"changes": changes, "processRecordId": str(record.pk), "contentText": content_text,
            "systemSummary": api.history_summary(f"接收「{task.content}」", changes=changes)})


def execute_locked(request, payload, workspace):
    """Place a readable task in a writable map, without accepting or dates."""
    from . import task_document as graph, task_views as api
    from .task_document_workspace import locked_document
    from .task_document_service import _check_revision, _check_task_version, _require_nodes, task_map, _write
    spec = payload.get("pool")
    if not isinstance(spec, dict) or not isinstance(payload.get("mapVersions"), dict):
        raise TaskDomainError("任务引用参数无效", code="INVALID_POOL_ACTION")
    recipient = spec.get("recipient")
    if (not isinstance(recipient, dict) or recipient.get("kind") not in ("person", "department")
            or not isinstance(recipient.get("id"), str) or not recipient["id"] or len(recipient["id"]) > 128):
        raise TaskDomainError("任务池来源无效", code="INVALID_POOL_RECIPIENT")
    task_id = spec.get("taskId")
    if not isinstance(task_id, str) or not task_id.isascii() or not task_id.isdigit() or len(task_id) > 19 or not 0 < int(task_id) < 2**63:
        raise TaskDomainError("任务编号无效", code="INVALID_TASK_ID")
    task = api._task_queryset(include_legacy_structure=False).select_for_update(of=("self",)).filter(pk=task_id, is_task=True).first()
    if not task or not api.can_view_task(request, task, workspace):
        raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
    _check_task_version(task, {task_id: spec.get("taskVersion")})
    document = locked_document(request, payload.get("mapId"), payload.get("mapContext"), workspace, write=True)
    _check_revision(document, payload["mapVersions"])
    # The source pool describes where this drag began, not who may accept it.
    # Shared task readability and target-map write authority are sufficient.
    # Acceptance validates the actual receiving party in its own transaction.
    target_id = payload.get("targetId", document.document["rootId"])
    placement = payload.get("placement", "inside")
    if not isinstance(target_id, str) or placement not in ("inside", "before", "after"):
        raise TaskDomainError("任务引用位置无效", code="INVALID_POOL_TARGET")
    _require_nodes(request, document, [target_id], task_map(document), workspace)
    row = {"id": graph.node_id(), "parentId": "", "type": "reference", "taskId": task_id, "version": 1}
    changed = graph.insert(document.document, [row], target_id=target_id, placement=placement)
    from .task_document_undo import recording
    undo_state = recording.get()
    if undo_state is not None:
        undo_state["permissionMaps"].append(str(document.pk))
    _write(document, changed, request_actor_id(request))
    # A reference is independently undoable while the task is still pending.
    # The shared receiver-position guard applies if it is accepted afterwards.
    return {"mapId": str(document.pk), "mapVersions": {str(document.pk): document.revision},
        "taskId": task_id, "nodeIds": [row["id"]], "poolChanged": spec["recipient"]["kind"] == "person",
        "departmentPoolChanged": spec["recipient"]["kind"] == "department"}
