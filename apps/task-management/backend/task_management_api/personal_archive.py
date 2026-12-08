"""Immutable personal archive snapshots and their private organization."""
import copy
import hashlib
import json
import uuid

from django.db import transaction
from django.http import FileResponse, JsonResponse
from django.core.exceptions import SuspiciousFileOperation
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .models import TaskItem, TaskPersonalArchive, TaskPersonalArchiveReceipt
from .task_permissions import TaskDomainError
from .task_pool import source_for
from .archive_models import TaskArchiveAsset
from .archive_snapshots import (READ_ONLY, archive_file_scope, freeze_task, attachment_ids,
    cleanup_purged_assets)
from .rich_text import sanitize_task_detail_html
from .archive_structure import (PENDING_ID, TRASH_ID, SYSTEM_IDS, system_labels, labels_by_id,
    is_trashed, move_entries, recycle, siblings)

MAX_LABELS = 1000
MAX_RECORDS = 10000
MAX_DEPTH = 128


def identifier(value, *, optional=False):
    if optional and value in (None, ""):
        return None
    if not isinstance(value, str):
        raise TaskDomainError("归档节点编号无效", code="INVALID_ARCHIVE_ID")
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError):
        raise TaskDomainError("归档节点编号无效", code="INVALID_ARCHIVE_ID") from None


def title(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 200:
        raise TaskDomainError("标签名称不能为空，且不能超过 200 个字符", code="INVALID_ARCHIVE_TITLE")
    return value.strip()


def existing_label(archive, value):
    label_id = identifier(value)
    row = labels_by_id(archive).get(label_id)
    if not row:
        raise TaskDomainError("归档标签不存在，请刷新后重试", code="ARCHIVE_LABEL_NOT_FOUND", status=404)
    return row


def create_label(archive, payload):
    if len(archive.labels) >= MAX_LABELS:
        raise TaskDomainError("归档标签数量已达上限", code="ARCHIVE_LIMIT")
    parent_id = identifier(payload.get("parentId"), optional=True)
    if parent_id in SYSTEM_IDS or is_trashed(archive, parent_id):
        raise TaskDomainError("请在任务归档或自定义分类下新增分类", code="ARCHIVE_LABEL_PARENT")
    by_id = {row["id"]: row for row in archive.labels}
    current, depth = parent_id, 1
    while current:
        if current not in by_id:
            raise TaskDomainError("归档父标签不存在", code="ARCHIVE_LABEL_NOT_FOUND", status=404)
        depth += 1
        if depth > MAX_DEPTH:
            raise TaskDomainError("归档标签层级过深", code="ARCHIVE_DEPTH_LIMIT")
        current = by_id[current]["parentId"]
    label_id = identifier(payload.get("clientId"), optional=True) or str(uuid.uuid4())
    if label_id in by_id or label_id in SYSTEM_IDS:
        raise TaskDomainError("归档节点编号已使用", code="ARCHIVE_ID_REUSED", status=409)
    row = {"id": label_id, "parentId": parent_id, "title": title(payload.get("title")),
        "sortOrder": max((row.get("sortOrder", 0) for _, row in siblings(archive, parent_id)), default=-1) + 1}
    archive.labels = [*archive.labels, row]
    return row


def reference_task(api, request, workspace, task_id):
    if isinstance(task_id, bool) or not str(task_id).isascii() or not str(task_id).isdigit() or len(str(task_id)) > 19:
        raise TaskDomainError("任务编号无效", code="INVALID_ARCHIVE_TASK")
    pk = int(task_id)
    if not 0 < pk < 2**63:
        raise TaskDomainError("任务编号无效", code="INVALID_ARCHIVE_TASK")
    task = api._task_queryset().select_related("source_department").select_for_update(of=("self",)).filter(
        pk=pk, is_task=True, is_deleted=False).first()
    if not task or not api.can_view_task(request, task, workspace):
        raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
    return task


def mutate(api, request, workspace, archive, payload, *, referenced_task=None):
    action = payload.get("action")
    if action == "create-label":
        row = create_label(archive, payload)
        return {"labelId": row["id"]}
    if action == "rename-label":
        row = existing_label(archive, payload.get("labelId"))
        if row["id"] in SYSTEM_IDS or is_trashed(archive, row["id"]):
            raise TaskDomainError("固定分类或回收站内容不能重命名", code="ARCHIVE_FIXED_LABEL")
        row["title"] = title(payload.get("title"))
        return {"labelId": row["id"]}
    if action == "move-entries":
        return move_entries(archive, payload)
    if action in {"delete-label", "remove-record", "restore-label", "restore-record", "purge-label", "purge-record"}:
        kind = "label" if action.endswith("label") else "record"
        return recycle(archive, kind, identifier(payload.get("labelId" if kind == "label" else "recordId")),
            restore=action.startswith("restore"), purge=action.startswith("purge"))
    if action == "freeze-record":
        record_id = identifier(payload.get("recordId"))
        record = next((row for row in archive.records if row.get("id") == record_id), None)
        if not record:
            raise TaskDomainError("归档记录不存在", code="ARCHIVE_ENTRY_NOT_FOUND", status=404)
        if not record.get("snapshot"):
            task = referenced_task or reference_task(api, request, workspace, record.get("taskId"))
            record["snapshot"] = freeze_task(task, archive.owner_user_id)
            record["snapshotKind"] = "legacy-current"
        return {"recordId": record["id"], "labelId": record["labelId"]}
    if action == "add-record":
        if len(archive.records) >= MAX_RECORDS:
            raise TaskDomainError("归档记录数量已达上限", code="ARCHIVE_LIMIT")
        task = referenced_task or reference_task(api, request, workspace, payload.get("taskId"))
        existing = next((row for row in archive.records if str(row.get("taskId")) == str(task.pk)), None)
        if existing:
            return {"labelId": existing["labelId"], "recordId": existing["id"]}
        if task.workflow_stage not in {"completed", "terminated"}:
            raise TaskDomainError("仅已完成或已终止任务可以新建归档快照", code="ARCHIVE_TASK_NOT_FINISHED")
        if payload.get("newLabel") is not None:
            if payload.get("labelId") or not isinstance(payload["newLabel"], dict):
                raise TaskDomainError("请选择已有标签或新增标签", code="INVALID_ARCHIVE_LABEL")
            label = create_label(archive, payload["newLabel"])
        else:
            label = existing_label(archive, payload.get("labelId") or PENDING_ID)
        if is_trashed(archive, label["id"]):
            raise TaskDomainError("不能直接收录到回收站", code="ARCHIVE_TRASH_TARGET")
        record = {"id": str(uuid.uuid4()), "labelId": label["id"], "taskId": str(task.pk),
            "archivedAt": timezone.now().isoformat(), "snapshotKind": "captured",
            "snapshot": freeze_task(task, archive.owner_user_id)}
        archive.records = [*archive.records, record]
        return {"labelId": label["id"], "recordId": record["id"]}
    raise TaskDomainError("归档操作无效", code="INVALID_ARCHIVE_ACTION")


def on_task_completed(task, process_record, *, actor="", source_owners=None):
    """Called inside the workflow transaction, after the task lock.

    Intake is an event, never a GET-time state filter. Any existing reference,
    including one in the recycle bin, preserves the owner's organization.
    """
    assignees = [row.user_id for row in task.assignees.all()] or [task.assignee_user_id]
    owners = sorted({str(value) for value in [task.created_by_user_id, *assignees] if value})
    # Source permissions are separate from local creator/assignee identity.
    # External callers must supply the owners whose source grants were verified.
    if getattr(task, "record_origin", "local") == "external":
        from .models import ExternalTaskAccess
        from django.db.models import F
        verified = {row.user_id for row in ExternalTaskAccess.objects.filter(
            binding__task_id=task.pk, task_version=F("binding__source_version"),
            can_view=True, expires_at__gt=timezone.now())
            if row.actor_id in {row.user_id, actor}}
        if source_owners is not None:
            verified &= set(source_owners)
        owners = [owner for owner in owners if owner in verified]
    snapshot = None
    for owner in owners:
        archive, _ = TaskPersonalArchive.objects.get_or_create(owner_user_id=owner)
        archive = TaskPersonalArchive.objects.select_for_update().get(pk=archive.pk)
        if any(str(row.get("taskId")) == str(task.pk) for row in archive.records):
            continue
        if snapshot is None:
            snapshot = freeze_task(task, owner)
        owned_snapshot = copy.deepcopy(snapshot)
        owned_snapshot["source"] = source_for(task, owner)
        record = {"id": str(uuid.uuid4()), "labelId": PENDING_ID, "taskId": str(task.pk),
            "archivedAt": snapshot["capturedAt"], "snapshotKind": "captured",
            "snapshot": owned_snapshot}
        archive.records = [*archive.records, record]
        archive.version += 1
        archive.updated_by = actor
        archive.save(update_fields=["records", "version", "updated_by", "updated_at"])
        request_id = uuid.uuid5(uuid.NAMESPACE_URL, f"task-archive-completed:{owner}:{process_record.pk}")
        TaskPersonalArchiveReceipt.objects.create(archive=archive, request_id=request_id,
            actor_user_id=actor, fingerprint=hashlib.sha256(str(request_id).encode()).hexdigest(),
            action="auto-completed", version=archive.version,
            result={"recordId": record["id"], "taskId": str(task.pk), "processRecordId": str(process_record.pk)})


def serialized_record(archive, row, owner, *, read_only=False, details=False, actor=""):
    result = {key: row.get(key) for key in ("id", "labelId", "taskId", "archivedAt", "sortOrder", "trashedFrom")}
    result.update(trashed=is_trashed(archive, row.get("labelId")), task=None,
        status="legacy-unfrozen", snapshotKind=row.get("snapshotKind", "legacy"))
    snapshot = row.get("snapshot")
    if not isinstance(snapshot, dict) or not snapshot.get("content"):
        return result
    # Platform supervision and acting as another user do not inherit an
    # external provider's permissions. The actual owner retains their own
    # frozen copy even if the source later changes or withdraws access.
    if (read_only or actor != owner) and snapshot.get("recordOrigin") == "external":
        result["status"] = "unavailable"
        return result
    detail_fields = {"detailText", "detailHtml", "processRecords", "attachments"}
    snapshot = copy.deepcopy(snapshot if details else {key: value for key, value in snapshot.items() if key not in detail_fields})
    # Historical stored snapshots remain historical. Do not invent missing
    # records/files or silently capture the task's present-day state on GET.
    if details:
        snapshot["detailHtml"] = sanitize_task_detail_html(snapshot.get("detailHtml", ""))[0]
        for process in snapshot.get("processRecords", []):
            process["contentHtml"] = sanitize_task_detail_html(process.get("contentHtml", ""))[0]
    snapshot.update(READ_ONLY)
    snapshot["personalWorkReadOnly"] = True
    snapshot["capturedAt"] = snapshot.get("capturedAt") or row.get("archivedAt", "")
    result.update(status="available", snapshotCapturedAt=snapshot["capturedAt"])
    result["task"] = {key: value for key, value in snapshot.items() if key not in detail_fields}
    if details:
        for item in snapshot.get("attachments", []):
            if item.get("assetId"):
                item["downloadUrl"] = (f"/api/task-management/personal-archive/records/{row['id']}"
                    f"/attachments/{item['assetId']}?userId={owner}")
        result["snapshot"] = snapshot
    return result


def archive_payload(api, request, workspace, archive, owner, *, read_only=False):
    output = [serialized_record(archive, row, owner, read_only=read_only, actor=api.request_actor_id(request))
              for row in (archive.records if archive else [])]
    return {"ownerUserId": owner, "version": archive.version if archive else 0,
        "liveReferences": False, "immutableSnapshots": True,
        "workspaceRevision": workspace.revision if workspace else 0,
        "archiveWorkflow": 2, "readOnly": read_only,
        "labels": [*system_labels(), *[{**row, "trashed": is_trashed(archive, row["id"])} for row in archive.labels]] if archive else system_labels(),
        "counts": {"pending": sum(row["labelId"] == PENDING_ID for row in output),
            "archived": sum(not row["trashed"] and row["labelId"] != PENDING_ID for row in output),
            "trash": sum(row["trashed"] for row in output)},
        "records": output}


@csrf_exempt
@require_http_methods(["GET", "POST"])
@archive_file_scope
def personal_archive(request):
    from . import task_views as api
    try:
        viewer = api.request_user_id(request)
        if not viewer:
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        org = api._org_snapshot(request, required=True)
        if request.method == "GET":
            owner = api.identity(request.GET.get("userId") or viewer)
            read_only = owner != viewer
            if read_only and owner not in {row["userId"] for row in api._personal_work_people(request, org[0], org[1])}:
                raise TaskDomainError("无权查看该人员的个人工作", code="PERSONAL_WORK_FORBIDDEN", status=403)
            archive = TaskPersonalArchive.objects.filter(owner_user_id=owner).first()
            workspace = api.get_or_create_workspace(request)
            if read_only:
                request = api._personal_work_subject_request(request, owner, org)
            return JsonResponse({"ok": True, "archive": archive_payload(
                api, request, workspace, archive, owner, read_only=read_only)})
        payload = api._body(request)
        if not isinstance(payload, dict):
            raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
        if payload.get("userId", viewer) != viewer or request.GET.get("userId", viewer) != viewer:
            raise TaskDomainError("归档只能由本人修改", code="PERSONAL_WORK_FORBIDDEN", status=403)
        request_id = identifier(payload.get("requestId"))
        version = payload.get("version")
        if not isinstance(version, int) or isinstance(version, bool) or not 0 <= version < 2**63:
            raise TaskDomainError("请刷新归档后重试", code="INVALID_ARCHIVE_VERSION")
        fingerprint = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
            separators=(",", ":")).encode()).hexdigest()
        workspace = api.get_or_create_workspace(request)
        with transaction.atomic():
            # Completion locks task -> archive. Keep this order for manual
            # intake too, so a concurrent completion cannot deadlock it.
            task_id = str(payload.get("taskId", ""))
            if payload.get("action") == "freeze-record":
                existing = TaskPersonalArchive.objects.filter(owner_user_id=viewer).first()
                task_id = next((str(row.get("taskId", "")) for row in existing.records
                    if row.get("id") == payload.get("recordId")), "") if existing else ""
                if task_id.isascii() and task_id.isdigit() and len(task_id) <= 19 and 0 < int(task_id) < 2**63:
                    TaskItem.objects.select_for_update().filter(pk=int(task_id)).first()
            if payload.get("action") == "add-record" and task_id.isascii() and task_id.isdigit() and len(task_id) <= 19 and 0 < int(task_id) < 2**63:
                TaskItem.objects.select_for_update().filter(pk=int(task_id)).first()
            # A row lock serializes this user's archive only; unrelated plans and
            # other users never wait on a global work-plan revision.
            archive, _ = TaskPersonalArchive.objects.get_or_create(owner_user_id=viewer)
            archive = TaskPersonalArchive.objects.select_for_update().get(pk=archive.pk)
            receipt = archive.receipts.filter(request_id=request_id).first()
            actor = api.request_actor_id(request)
            if receipt:
                if receipt.fingerprint != fingerprint or receipt.actor_user_id != actor:
                    raise TaskDomainError("同一操作编号的内容不一致", code="ARCHIVE_REQUEST_REUSED", status=409)
                return JsonResponse({"ok": True, "replayed": True, "result": receipt.result,
                    "archive": archive_payload(api, request, workspace, archive, viewer)})
            if archive.version != version:
                raise TaskDomainError("归档已修改，请刷新后重试", code="ARCHIVE_CONFLICT", status=409)
            previous_assets = attachment_ids(archive.records)
            result = mutate(api, request, workspace, archive, payload)
            archive.version += 1
            archive.updated_by = actor
            archive.save(update_fields=["labels", "records", "version", "updated_by", "updated_at"])
            cleanup_purged_assets(previous_assets - attachment_ids(archive.records))
            TaskPersonalArchiveReceipt.objects.create(archive=archive, request_id=request_id,
                actor_user_id=actor, fingerprint=fingerprint, action=payload["action"],
                version=archive.version, result=result)
            return JsonResponse({"ok": True, "result": result,
                "archive": archive_payload(api, request, workspace, archive, viewer)})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


def _read_record(api, request, record_id):
    viewer = api.request_user_id(request)
    if not viewer:
        raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
    org = api._org_snapshot(request, required=True)
    owner = api.identity(request.GET.get("userId") or viewer)
    read_only = owner != viewer
    if read_only and owner not in {row["userId"] for row in api._personal_work_people(request, org[0], org[1])}:
        raise TaskDomainError("无权查看该人员的归档", code="PERSONAL_WORK_FORBIDDEN", status=403)
    archive = TaskPersonalArchive.objects.filter(owner_user_id=owner).first()
    row = next((row for row in archive.records if row.get("id") == str(record_id)), None) if archive else None
    if row is None:
        raise TaskDomainError("归档记录不存在", code="ARCHIVE_ENTRY_NOT_FOUND", status=404)
    result = serialized_record(archive, row, owner, read_only=read_only, details=True,
        actor=api.request_actor_id(request))
    if result["status"] == "unavailable":
        raise TaskDomainError("无权查看此归档记录", code="ARCHIVE_ENTRY_NOT_FOUND", status=404)
    return result


@require_http_methods(["GET"])
def archive_record(request, record_id):
    from . import task_views as api
    try:
        return JsonResponse({"ok": True, "record": _read_record(api, request, record_id)})
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)


@require_http_methods(["GET"])
def archive_attachment(request, record_id, asset_id):
    from . import task_views as api
    try:
        record = _read_record(api, request, record_id)
        allowed = {row.get("assetId") for row in (record.get("snapshot") or {}).get("attachments", [])}
        asset = TaskArchiveAsset.objects.filter(pk=asset_id).first() if str(asset_id) in allowed else None
        if not asset:
            raise TaskDomainError("归档附件不存在", code="ARCHIVE_ATTACHMENT_NOT_FOUND", status=404)
        try:
            handle = asset.file.open("rb")
        except (OSError, ValueError, SuspiciousFileOperation) as exc:
            raise TaskDomainError("归档附件文件不存在", code="ARCHIVE_ATTACHMENT_NOT_FOUND", status=404) from exc
        response = FileResponse(handle, as_attachment=True, filename=asset.original_name,
            content_type=asset.mime_type or "application/octet-stream")
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        response["Cross-Origin-Resource-Policy"] = "same-origin"
        response["Content-Security-Policy"] = "sandbox; default-src 'none'"
        return response
    except TaskDomainError as exc:
        return api._domain_error(exc)
    except api.AuthOrgClientError as exc:
        return api._org_error(exc)
