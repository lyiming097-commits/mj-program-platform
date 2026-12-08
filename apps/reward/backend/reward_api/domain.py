from __future__ import annotations

from typing import Any

from django.db.models import Q

from .models import (
    RewardApplication,
    RewardApprovalTask,
    RewardAttachment,
    RewardMaterialRevision,
    RewardProcessRecord,
)


MAX_USER_ID_LENGTH = 64
MAX_TITLE_LENGTH = 200
MAX_SEARCH_LENGTH = 200
STATE_LABELS = dict(RewardApplication.STATE_CHOICES)
ACTION_LABELS = dict(RewardProcessRecord.ACTION_CHOICES)


def text(value: Any) -> str:
    return str(value or "").strip()


def normalize_user_id(value: Any, field_label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"请选择{field_label}")
    user_id = value.strip()
    if len(user_id) > MAX_USER_ID_LENGTH:
        raise ValueError(f"{field_label}标识无效")
    return user_id


def employee_map(employees: list[dict]) -> dict[str, dict]:
    return {
        text(row.get("userId") or row.get("id")): row
        for row in employees
        if text(row.get("userId") or row.get("id"))
    }


def employee_snapshot(employee: dict, prefix: str) -> dict:
    department_rows = employee.get("departments") if isinstance(employee.get("departments"), list) else []
    first_department = next((row for row in department_rows if isinstance(row, dict)), {})
    department_ids = employee.get("departmentIds") if isinstance(employee.get("departmentIds"), list) else []
    payload = {
        f"{prefix}_user_id": text(employee.get("userId") or employee.get("id")),
        f"{prefix}_name": text(employee.get("rawName") or employee.get("name") or employee.get("displayName")),
        f"{prefix}_avatar_url": text(employee.get("avatarUrl") or employee.get("avatar")),
    }
    if prefix in {"recipient", "executor", "approver"}:
        payload.update({
            f"{prefix}_department_id": text(
                first_department.get("deptId")
                or first_department.get("id")
                or (department_ids[0] if department_ids else "")
            ),
            f"{prefix}_department_name": text(
                first_department.get("rawName")
                or first_department.get("name")
                or employee.get("departmentName")
            ),
        })
    return payload


def person_payload(source: Any, prefix: str) -> dict | None:
    user_id = text(getattr(source, f"{prefix}_user_id", ""))
    if not user_id:
        return None
    return {
        "userId": user_id,
        "name": text(getattr(source, f"{prefix}_name", "")) or user_id,
        "avatarUrl": text(getattr(source, f"{prefix}_avatar_url", "")),
        "departmentId": text(getattr(source, f"{prefix}_department_id", "")),
        "departmentName": text(getattr(source, f"{prefix}_department_name", "")),
    }


def related_filter(user_id: str) -> Q:
    return (
        Q(creator_user_id=user_id)
        | Q(recipient_user_id=user_id)
        | Q(executor_user_id=user_id)
        | Q(approval_tasks__approver_user_id=user_id)
        | Q(process_records__actor_user_id=user_id)
        | Q(process_records__data__executor__userId=user_id)
        | Q(process_records__data__actingFor__userId=user_id)
    )


def is_related(application: RewardApplication, user_id: str) -> bool:
    if user_id in {
        application.creator_user_id,
        application.recipient_user_id,
        application.executor_user_id,
    }:
        return True
    return (
        application.approval_tasks.filter(approver_user_id=user_id).exists()
        or application.process_records.filter(actor_user_id=user_id).exists()
        or application.process_records.filter(data__executor__userId=user_id).exists()
        or application.process_records.filter(data__actingFor__userId=user_id).exists()
    )


def _action(action: str, *, task: RewardApprovalTask | None = None, acting_for: dict | None = None) -> dict:
    payload = {"action": action}
    if task is not None:
        payload.update({"approvalTaskId": task.pk, "actingFor": person_payload(task, "approver")})
    elif acting_for is not None:
        payload["actingFor"] = acting_for
    return payload


def _proxy_target(person: dict | None, user_id: str, can_manage: bool) -> dict | None:
    if not can_manage or not person or person.get("userId") == user_id:
        return None
    return person


def available_actions(application: RewardApplication, user_id: str, can_manage: bool) -> list[dict]:
    if application.deleted_at:
        return []
    state = application.workflow_state
    if state == RewardApplication.STATE_APPROVAL:
        actions = []
        pending = application.approval_tasks.filter(status=RewardApprovalTask.STATUS_PENDING)
        if not can_manage:
            pending = pending.filter(approver_user_id=user_id)
        for task in pending:
            actions.extend([
                _action("approve", task=task),
                _action("approve_and_add_approver", task=task),
                _action("return_materials", task=task),
                _action("reject", task=task),
            ])
        return actions
    if state == RewardApplication.STATE_MATERIAL_REVISION and (
        can_manage or user_id == application.creator_user_id
    ):
        creator = {"userId": application.creator_user_id, "name": application.creator_name}
        return [_action("resubmit_materials", acting_for=_proxy_target(creator, user_id, can_manage))]
    if state == RewardApplication.STATE_EXECUTION and (
        can_manage or user_id == application.executor_user_id
    ):
        acting_for = _proxy_target(person_payload(application, "executor"), user_id, can_manage)
        return [
            _action("request_additional_approval", acting_for=acting_for),
            _action("transfer_execution", acting_for=acting_for),
            _action("complete_execution", acting_for=acting_for),
        ]
    if state == RewardApplication.STATE_CONFIRMATION and (
        can_manage or user_id == application.recipient_user_id
    ):
        acting_for = _proxy_target(person_payload(application, "recipient"), user_id, can_manage)
        return [
            _action("confirm_implementation", acting_for=acting_for),
            _action("return_to_execution", acting_for=acting_for),
        ]
    return []


def serialize_attachment(attachment: RewardAttachment) -> dict:
    return {
        "id": attachment.pk,
        "applicationId": attachment.application_id,
        "attachmentType": attachment.attachment_type,
        "originalName": attachment.original_name,
        "mimeType": attachment.mime_type,
        "size": attachment.size,
        "uploadedBy": attachment.uploaded_by,
        "createdAt": attachment.created_at.isoformat() if attachment.created_at else "",
        "contentUrl": f"/api/reward/attachments/{attachment.pk}/content",
    }


def serialize_approval_task(task: RewardApprovalTask) -> dict:
    return {
        "id": task.pk,
        "approver": person_payload(task, "approver"),
        "status": task.status,
        "statusLabel": task.get_status_display(),
        "source": task.source,
        "sourceLabel": task.get_source_display(),
        "addedBy": {"userId": task.added_by_user_id, "name": task.added_by_name} if task.added_by_user_id else None,
        "decisionActor": {
            "userId": task.decision_actor_user_id,
            "name": task.decision_actor_name,
        } if task.decision_actor_user_id else None,
        "approvedMaterialVersion": task.approved_material_version,
        "approvedRound": task.approved_round,
        "decidedAt": task.decided_at.isoformat() if task.decided_at else "",
        "createdAt": task.created_at.isoformat() if task.created_at else "",
        "updatedAt": task.updated_at.isoformat() if task.updated_at else "",
    }


def serialize_material_revision(revision: RewardMaterialRevision) -> dict:
    return {
        "id": revision.pk,
        "version": revision.version,
        "title": revision.title,
        "category": {
            "id": revision.category_id_snapshot,
            "name": revision.category_name,
        } if revision.category_id_snapshot else None,
        "urgency": revision.urgency,
        "rewardContentHtml": revision.reward_content_html,
        "rewardContentText": revision.reward_content_text,
        "applicationNoteHtml": revision.application_note_html,
        "applicationNoteText": revision.application_note_text,
        "videoMetadata": revision.video_metadata,
        "attachments": [serialize_attachment(row) for row in revision.attachments.all()],
        "submittedBy": {"userId": revision.submitted_by_user_id, "name": revision.submitted_by_name},
        "createdAt": revision.created_at.isoformat() if revision.created_at else "",
    }


def current_handlers(application: RewardApplication) -> list[dict]:
    if application.workflow_state == RewardApplication.STATE_APPROVAL:
        return [
            person_payload(task, "approver")
            for task in application.approval_tasks.filter(status=RewardApprovalTask.STATUS_PENDING)
        ]
    if application.workflow_state == RewardApplication.STATE_MATERIAL_REVISION:
        return [{"userId": application.creator_user_id, "name": application.creator_name}]
    if application.workflow_state == RewardApplication.STATE_EXECUTION:
        return [person_payload(application, "executor")]
    if application.workflow_state == RewardApplication.STATE_CONFIRMATION:
        return [person_payload(application, "recipient")]
    return []


def serialize_application(application: RewardApplication, *, user_id: str, can_manage: bool, detail: bool = False) -> dict:
    payload = {
        "id": application.pk,
        "title": application.title,
        "category": {"id": application.category_id, "name": application.category.name} if application.category_id else None,
        "urgency": application.urgency,
        "urgencyLabel": application.get_urgency_display(),
        "rewardContentText": application.reward_content_text,
        "creator": {"userId": application.creator_user_id, "name": application.creator_name},
        "recipient": person_payload(application, "recipient"),
        "executor": person_payload(application, "executor"),
        "workflowState": application.workflow_state,
        "workflowStateLabel": STATE_LABELS.get(application.workflow_state, application.workflow_state),
        "materialVersion": application.material_version,
        "approvalRound": application.approval_round,
        "executionRound": application.execution_round,
        "currentHandlers": [row for row in current_handlers(application) if row],
        "createdAt": application.created_at.isoformat() if application.created_at else "",
        "updatedAt": application.updated_at.isoformat() if application.updated_at else "",
        "completedAt": application.completed_at.isoformat() if application.completed_at else "",
        "rejectedAt": application.rejected_at.isoformat() if application.rejected_at else "",
        "deletedAt": application.deleted_at.isoformat() if application.deleted_at else "",
        "availableActions": available_actions(application, user_id, can_manage),
        "canEdit": (
            not application.deleted_at
            and application.workflow_state == RewardApplication.STATE_MATERIAL_REVISION
            and (can_manage or user_id == application.creator_user_id)
        ),
        "canDelete": can_manage and not application.deleted_at,
        "canRestore": can_manage and bool(application.deleted_at),
        "canPurge": can_manage and bool(application.deleted_at),
    }
    if detail:
        revisions = list(application.material_revisions.all())
        current_revision = next(
            (row for row in revisions if row.version == application.material_version),
            None,
        )
        current_attachments = (
            list(current_revision.attachments.all())
            if current_revision is not None
            else list(application.attachments.all())
        )
        payload.update({
            "rewardContentHtml": application.reward_content_html,
            "applicationNoteHtml": application.application_note_html,
            "rewardContentText": application.reward_content_text,
            "applicationNoteText": application.application_note_text,
            "approvalTasks": [serialize_approval_task(row) for row in application.approval_tasks.all()],
            "materialRevisions": [serialize_material_revision(row) for row in revisions],
            "attachments": [serialize_attachment(row) for row in current_attachments],
        })
    return payload


def material_snapshot(
    application: RewardApplication,
    *,
    user_id: str,
    user_name: str,
    attachments: list[RewardAttachment] | tuple[RewardAttachment, ...] = (),
) -> dict:
    video = next(
        (row for row in attachments if row.attachment_type == RewardAttachment.ATTACHMENT_TYPE_VIDEO),
        None,
    )
    return {
        "application": application,
        "version": application.material_version,
        "title": application.title,
        "category_id_snapshot": application.category_id,
        "category_name": application.category.name if application.category_id else "",
        "urgency": application.urgency,
        "reward_content_html": application.reward_content_html,
        "reward_content_text": application.reward_content_text,
        "application_note_html": application.application_note_html,
        "application_note_text": application.application_note_text,
        "video_metadata": ({
            "originalName": video.original_name,
            "mimeType": video.mime_type,
            "size": video.size,
        } if video else {}),
        "submitted_by_user_id": user_id,
        "submitted_by_name": user_name,
    }


def process_snapshot(application: RewardApplication, *, acting_for: dict | None = None) -> dict:
    return {
        "materialVersion": application.material_version,
        "approvalRound": application.approval_round,
        "executionRound": application.execution_round,
        "creator": {"userId": application.creator_user_id, "name": application.creator_name},
        "recipient": person_payload(application, "recipient"),
        "executor": person_payload(application, "executor"),
        "actingFor": acting_for,
        "approvalTasks": [serialize_approval_task(row) for row in application.approval_tasks.all()],
    }


def history_values(application: RewardApplication) -> dict:
    return {
        "title": application.title,
        "categoryId": application.category_id,
        "categoryName": application.category.name if application.category_id else "",
        "urgency": application.urgency,
        "urgencyLabel": application.get_urgency_display(),
        "rewardContentText": application.reward_content_text,
        "applicationNoteText": application.application_note_text,
        "creatorUserId": application.creator_user_id,
        "creatorName": application.creator_name,
        "recipientUserId": application.recipient_user_id,
        "recipientName": application.recipient_name,
        "recipientDepartmentName": application.recipient_department_name,
        "executorUserId": application.executor_user_id,
        "executorName": application.executor_name,
        "executorDepartmentName": application.executor_department_name,
        "workflowState": application.workflow_state,
        "workflowStateLabel": STATE_LABELS.get(application.workflow_state, application.workflow_state),
        "materialVersion": application.material_version,
        "approvalRound": application.approval_round,
        "executionRound": application.execution_round,
        "completedAt": application.completed_at.isoformat() if application.completed_at else "",
        "rejectedAt": application.rejected_at.isoformat() if application.rejected_at else "",
        "deletedAt": application.deleted_at.isoformat() if application.deleted_at else "",
        "deletedByName": application.deleted_by_name,
    }
