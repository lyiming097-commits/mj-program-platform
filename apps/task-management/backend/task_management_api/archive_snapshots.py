"""Freeze contents and files once; source tasks never control snapshot reads."""
from contextvars import ContextVar
from functools import wraps
from html import unescape
import re
from urllib.parse import urlsplit

from django.core.exceptions import SuspiciousFileOperation
from django.db import connection, transaction
from django.utils import timezone

from .archive_models import TaskArchiveAsset
from .models import TaskPersonalArchive
from .task_permissions import TaskDomainError
from .task_pool import source_for
from .rich_text import sanitize_task_detail_html

_prepared_files = ContextVar("archive_prepared_files", default=None)
READ_ONLY = {"canEdit": False, "canEditTask": False, "canDeleteTask": False,
    "canProcessTask": False, "availableProcessActions": [], "canViewDetails": True,
    "deadlineWorkflowSupported": False, "independentAcceptanceSupported": False, "canEditRequiredCompletionDate": False}


def archive_file_scope(function):
    """Clean files whose surrounding request transaction was rolled back.

    Nested calls share one scope. Committed assets survive response errors.
    Attach this outside endpoint transaction/error handlers.
    """
    @wraps(function)
    def wrapped(*args, **kwargs):
        if _prepared_files.get() is not None:
            return function(*args, **kwargs)
        created = []
        token = _prepared_files.set(created)
        try:
            return function(*args, **kwargs)
        finally:
            _prepared_files.reset(token)
            if created and not connection.needs_rollback:
                retained = set(TaskArchiveAsset.objects.filter(pk__in=[pk for pk, _, _ in created])
                               .values_list("pk", flat=True))
                for pk, storage, name in created:
                    if pk not in retained:
                        storage.delete(name)
    return wrapped


def freeze_attachments(task):
    from . import task_views as api
    result = []
    for original in task.attachments.all():
        asset = TaskArchiveAsset(original_name=original.original_name,
            mime_type=original.mime_type, size=original.size)
        try:
            if not 0 <= original.size <= api.MAX_TASK_ATTACHMENT_SIZE or original.file.size != original.size:
                raise OSError("source attachment size changed")
            with original.file.open("rb") as stream:
                asset.file.save(original.original_name, stream, save=False)
            if _prepared_files.get() is not None:
                _prepared_files.get().append((asset.pk, asset.file.storage, asset.file.name))
            asset.save()
        except (OSError, ValueError, SuspiciousFileOperation) as exc:
            if asset.file.name:
                asset.file.storage.delete(asset.file.name)
            raise TaskDomainError("归档附件保存失败，本次操作未完成，请重试", code="ARCHIVE_ATTACHMENT_FAILED", status=409) from exc
        result.append({"assetId": str(asset.pk), "sourceAttachmentId": str(original.pk), "name": asset.original_name,
            "mimeType": asset.mime_type, "size": asset.size,
            "createdAt": original.created_at.isoformat(), "uploadedByName": original.uploaded_by_name})
    return result


def frozen_rich_html(value, attachments):
    html = sanitize_task_detail_html(value)[0]
    assets = {str(row.get("sourceAttachmentId")): str(row["assetId"]) for row in attachments if row.get("assetId")}
    def replacement(match):
        href = unescape(match.group(1))
        # Only rewrite this app's relative attachment links. External website
        # links remain authored links; they are not fetched during archiving.
        path = urlsplit(href).path if href.startswith("/api/task-management/") else ""
        original = re.fullmatch(r"/api/task-management/attachments/(\d+)/content/?", path)
        return f'href="#archive-attachment:{assets[original.group(1)]}"' if original and original.group(1) in assets else match.group(0)
    return re.sub(r'href="([^"]*)"', replacement, html)


def freeze_task(task, owner, *, captured_at=None):
    from . import task_views as api
    from .task_acceptance import serialize_acceptance
    workflow = api._task_workflow_state(task)
    attachments = freeze_attachments(task)
    return {"schemaVersion": 1, "capturedAt": (captured_at or timezone.now()).isoformat(),
        "recordOrigin": getattr(task, "record_origin", "local"),
        "id": str(task.pk), "content": task.content, "title": task.content,
        "isTask": True, "version": task.version, **READ_ONLY,
        **serialize_acceptance(task),
        "detailText": task.detail_text, "detailHtml": frozen_rich_html(task.detail_html, attachments),
        "workflowStage": task.workflow_stage,
        "workflowState": workflow, "workflowStateLabel": api._task_workflow_state_label(workflow),
        "assignees": api._task_assignee_items(task),
        "assigneeDepartmentId": str(task.assignee_department_id or ""),
        "assigneeDepartmentName": task.assignee_department_name,
        "participants": [{"userId": row.user_id, "userName": row.user_name or row.user_id}
                         for row in task.participants.all()],
        "createdByUserId": task.created_by_user_id, "createdByName": task.created_by_name,
        "creatorName": task.created_by_name, "originUserId": task.origin_user_id,
        "originUserName": task.origin_user_name,
        "startDate": task.start_date.isoformat() if task.start_date else "",
        "estimatedCompletionDate": task.estimated_completion_date.isoformat() if task.estimated_completion_date else "",
        "requiredCompletionDate": task.estimated_completion_date.isoformat() if task.estimated_completion_date else "",
        "promisedCompletionDate": task.promised_completion_date.isoformat() if task.promised_completion_date else "",
        "timelineEndDate": api._todo_terminal_date(task), "endedAt": task.ended_at.isoformat() if task.ended_at else "",
        "taskLabels": list(task.task_labels or []), "planningHorizon": task.planning_horizon or "short",
        "completionConfirmationRequired": task.completion_confirmation_required,
        "createdAt": task.created_at.isoformat(), "updatedAt": task.updated_at.isoformat(),
        "source": source_for(task, owner),
        # The existing sanitizer permits only embedded image data, so images
        # remain self-contained and cannot fetch a deleted source file later.
        "processRecords": [{**api._serialize_task_process_record(row),
            "contentHtml": frozen_rich_html(row.content_html, attachments)} for row in task.process_records.all()],
        "attachments": attachments}


def attachment_ids(records):
    return {row.get("assetId") for record in records for row in (record.get("snapshot") or {}).get("attachments", [])
            if row.get("assetId")}


@transaction.atomic
def cleanup_purged_assets(asset_ids):
    """Only purge unreferenced copies; both completion recipients may share one."""
    if not asset_ids:
        return
    # Two owners can purge the last shared copy concurrently. Serialize their
    # reference scans on the assets, not the archive rows: after waiting, the
    # second scan sees the first owner's committed removal at READ COMMITTED.
    # Always acquire multiple asset locks in the same order.
    assets = list(TaskArchiveAsset.objects.select_for_update().filter(pk__in=asset_ids).order_by("pk"))
    if not assets:
        return
    retained = set()
    for records in TaskPersonalArchive.objects.values_list("records", flat=True).iterator():
        retained.update(attachment_ids(records) & asset_ids)
    for asset in assets:
        if str(asset.pk) in retained:
            continue
        storage, name = asset.file.storage, asset.file.name
        asset.delete()
        transaction.on_commit(lambda storage=storage, name=name: storage.delete(name))
