from __future__ import annotations

import json
import mimetypes
from contextlib import contextmanager
from datetime import date
from pathlib import Path
import re

from django.core.exceptions import SuspiciousFileOperation
from django.db import IntegrityError, connection, transaction
from django.db.models import Count, Max, Q
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .domain import (
    ACTION_LABELS,
    MAX_SEARCH_LENGTH,
    MAX_USER_ID_LENGTH,
    STATE_LABELS,
    employee_map,
    employee_snapshot,
    history_values,
    is_related,
    material_snapshot,
    normalize_user_id,
    person_payload,
    process_snapshot,
    related_filter,
    serialize_application,
    serialize_attachment,
    text,
)
from .models import (
    AppConfigurationRevision,
    RewardApplication,
    RewardApprovalTask,
    RewardAttachment,
    RewardCategory,
    RewardHistory,
    RewardMaterialRevision,
    RewardProcessRecord,
)
from .org_client import (
    AuthOrgClientError,
    build_auth_department_tree,
    get_auth_organization_snapshot,
    search_auth_employees,
)
from .permissions import (
    APP_PERMISSION_ADMIN,
    APP_PERMISSIONS,
    get_request_app_permission,
    list_app_permission_rules,
    replace_app_permission_rules,
)
from .rich_text import sanitize_rich_text


APP_CONFIGURATION_PERMISSIONS = "permissions"
MAX_CATEGORY_NAME_LENGTH = 80
MAX_EMPLOYEE_SEARCH_LENGTH = 100
MAX_ATTACHMENT_COUNT = 10
MAX_TOTAL_ATTACHMENT_SIZE = 500 * 1024 * 1024
ATTACHMENT_FORMATS = {
    ".pdf": (RewardAttachment.ATTACHMENT_TYPE_FILE, "application/pdf"),
    ".png": (RewardAttachment.ATTACHMENT_TYPE_FILE, "image/png"),
    ".jpg": (RewardAttachment.ATTACHMENT_TYPE_FILE, "image/jpeg"),
    ".jpeg": (RewardAttachment.ATTACHMENT_TYPE_FILE, "image/jpeg"),
    ".webp": (RewardAttachment.ATTACHMENT_TYPE_FILE, "image/webp"),
    ".gif": (RewardAttachment.ATTACHMENT_TYPE_FILE, "image/gif"),
    ".bmp": (RewardAttachment.ATTACHMENT_TYPE_FILE, "image/bmp"),
    ".doc": (RewardAttachment.ATTACHMENT_TYPE_FILE, "application/msword"),
    ".docx": (RewardAttachment.ATTACHMENT_TYPE_FILE, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".xls": (RewardAttachment.ATTACHMENT_TYPE_FILE, "application/vnd.ms-excel"),
    ".xlsx": (RewardAttachment.ATTACHMENT_TYPE_FILE, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ".ppt": (RewardAttachment.ATTACHMENT_TYPE_FILE, "application/vnd.ms-powerpoint"),
    ".pptx": (RewardAttachment.ATTACHMENT_TYPE_FILE, "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ".txt": (RewardAttachment.ATTACHMENT_TYPE_FILE, "text/plain"),
    ".csv": (RewardAttachment.ATTACHMENT_TYPE_FILE, "text/csv"),
    ".mp4": (RewardAttachment.ATTACHMENT_TYPE_VIDEO, "video/mp4"),
    ".mov": (RewardAttachment.ATTACHMENT_TYPE_VIDEO, "video/quicktime"),
    ".webm": (RewardAttachment.ATTACHMENT_TYPE_VIDEO, "video/webm"),
}
ATTACHMENT_MIME_ALIASES = {
    ".bmp": frozenset({"image/x-ms-bmp"}),
    ".csv": frozenset({"application/csv", "application/vnd.ms-excel"}),
    ".mov": frozenset({"video/mp4"}),
}
HISTORY_FIELD_LABELS = {
    "title": "申请标题",
    "categoryName": "奖励分类",
    "urgencyLabel": "紧迫程度",
    "rewardContentText": "奖励内容",
    "applicationNoteText": "申请说明",
    "recipientName": "奖励对象",
    "recipientDepartmentName": "奖励对象部门",
    "executorName": "执行人",
    "executorDepartmentName": "执行人部门",
    "workflowStateLabel": "流程状态",
    "materialVersion": "材料版本",
    "approvalRound": "审批轮次",
    "executionRound": "执行轮次",
    "completedAt": "完成时间",
    "rejectedAt": "未通过时间",
    "deletedAt": "删除时间",
    "deletedByName": "删除人",
}


def _error(message: str, *, status: int, code: str, **extra) -> JsonResponse:
    payload = {"ok": False, "error": message, "code": code}
    payload.update(extra)
    return JsonResponse(payload, status=status)


def _body(request) -> dict | None:
    if str(request.content_type or "").startswith("multipart/form-data"):
        raw = request.POST.get("payload", "{}")
        try:
            payload = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _positive_int(value, default: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return min(max(parsed, 1), maximum)


def _request_identity(request) -> tuple[str, str]:
    user_id = text(getattr(request, "auth_user_id", ""))[:64]
    name = (text(getattr(request, "auth_user_name", "")) or user_id or "当前用户")[:128]
    return user_id, name


def _request_app_permission(request) -> str:
    cached = getattr(request, "_reward_app_permission", None)
    if isinstance(cached, str):
        return cached
    permission = get_request_app_permission(request)
    request._reward_app_permission = permission
    return permission


def _request_can_manage(request) -> bool:
    try:
        return _request_app_permission(request) == APP_PERMISSION_ADMIN
    except AuthOrgClientError:
        return False


def _org_error(exc: AuthOrgClientError) -> JsonResponse:
    return _error(str(exc), status=503 if exc.status_code in {401, 403} else exc.status_code, code="AUTH_ORG_UNAVAILABLE")


def _ensure_access(request) -> JsonResponse | None:
    try:
        permission = _request_app_permission(request)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    if permission in APP_PERMISSIONS:
        return None
    return _error("当前账号没有本应用使用权限", status=403, code="APP_ACCESS_REQUIRED")


def _ensure_admin(request) -> JsonResponse | None:
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    if _request_can_manage(request):
        return None
    return _error("只有本应用管理员可以执行此操作", status=403, code="APP_ADMIN_REQUIRED")


def _can_view(application: RewardApplication, user_id: str, can_manage: bool) -> bool:
    return can_manage or is_related(application, user_id)


def _visible_or_error(request, application_id: int, *, include_deleted: bool = False):
    queryset = RewardApplication.objects.select_related("category").prefetch_related(
        "approval_tasks", "material_revisions__attachments", "attachments"
    )
    application = queryset.filter(pk=application_id).first()
    if application is None or (application.deleted_at and not include_deleted):
        return None, _error("奖励申请不存在", status=404, code="APPLICATION_NOT_FOUND")
    user_id, _name = _request_identity(request)
    can_manage = _request_can_manage(request)
    if not _can_view(application, user_id, can_manage):
        return None, _error("当前账号无权查看这条奖励申请", status=403, code="APPLICATION_VIEW_FORBIDDEN")
    return application, None


def _org_revision_conflict(payload: dict, current_revision: int) -> JsonResponse | None:
    expected = text(payload.get("orgRevision"))
    if not expected:
        return _error("缺少组织架构版本，请刷新页面后再保存", status=400, code="ORG_REVISION_REQUIRED", orgRevision=str(current_revision))
    if expected != str(current_revision):
        return _error("组织架构已发生变化，请刷新页面后再保存", status=409, code="ORG_REVISION_CONFLICT", orgRevision=str(current_revision))
    return None


def _load_employees(payload: dict):
    try:
        _departments, employees, revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return None, None, _org_error(exc)
    conflict = _org_revision_conflict(payload, revision)
    if conflict is not None:
        return None, None, conflict
    return employee_map(employees), revision, None


def _category(value):
    if value in (None, ""):
        return None
    try:
        category_id = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("奖励分类无效") from exc
    category = RewardCategory.objects.filter(pk=category_id).first()
    if category is None:
        raise ValueError("奖励分类不存在")
    return category


def _normalize_material_fields(payload: dict) -> dict:
    title = payload.get("title")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("申请标题不能为空")
    title = title.strip()
    if len(title) > 200:
        raise ValueError("申请标题不能超过 200 个字符")
    urgency = text(payload.get("urgency") or RewardApplication.URGENCY_NORMAL).lower()
    if urgency not in dict(RewardApplication.URGENCY_CHOICES):
        raise ValueError("紧迫程度无效")
    content_html, content_text = sanitize_rich_text(
        payload.get("rewardContentHtml"),
        field_label="奖励内容",
    )
    note_html, note_text = sanitize_rich_text(
        payload.get("applicationNoteHtml"),
        field_label="申请说明",
    )
    return {
        "title": title,
        "category": _category(payload.get("categoryId")),
        "urgency": urgency,
        "reward_content_html": content_html,
        "reward_content_text": content_text,
        "application_note_html": note_html,
        "application_note_text": note_text,
    }


def _normalize_application_fields(payload: dict, employees_by_id: dict[str, dict]) -> tuple[dict, dict]:
    fields = _normalize_material_fields(payload)
    recipient_id = normalize_user_id(payload.get("recipientUserId"), "奖励对象")
    approver_id = normalize_user_id(payload.get("approverUserId"), "审批人")
    executor_id = normalize_user_id(payload.get("executorUserId"), "执行人")
    recipient = employees_by_id.get(recipient_id)
    approver = employees_by_id.get(approver_id)
    executor = employees_by_id.get(executor_id)
    if recipient is None:
        raise ValueError("奖励对象不在当前可选人员中，请刷新后重试")
    if approver is None:
        raise ValueError("审批人不在当前可选人员中，请刷新后重试")
    if executor is None:
        raise ValueError("执行人不在当前可选人员中，请刷新后重试")
    fields.update({
        **employee_snapshot(recipient, "recipient"),
        **employee_snapshot(executor, "executor"),
    })
    return fields, approver


def _create_history(application, action, request, before: dict, after: dict):
    user_id, name = _request_identity(request)
    RewardHistory.objects.create(
        application=application,
        application_title=application.title,
        action=action,
        actor_user_id=user_id,
        actor_name=name,
        before_values=before,
        after_values=after,
    )


def _serialize_process(record: RewardProcessRecord) -> dict:
    return {
        "id": record.pk,
        "action": record.action,
        "actionLabel": ACTION_LABELS.get(record.action, record.action),
        "fromState": record.from_state,
        "fromStateLabel": STATE_LABELS.get(record.from_state, record.from_state),
        "toState": record.to_state,
        "toStateLabel": STATE_LABELS.get(record.to_state, record.to_state),
        "materialVersion": record.material_version,
        "approvalRound": record.approval_round,
        "executionRound": record.execution_round,
        "contentHtml": record.content_html,
        "contentText": record.content_text,
        "data": record.data,
        "actorUserId": record.actor_user_id,
        "actorName": record.actor_name,
        "createdAt": record.created_at.isoformat() if record.created_at else "",
    }


def _serialize_history(row: RewardHistory) -> dict:
    before = row.before_values if isinstance(row.before_values, dict) else {}
    after = row.after_values if isinstance(row.after_values, dict) else {}
    return {
        "id": row.pk,
        "action": row.action,
        "actionLabel": row.get_action_display(),
        "actorUserId": row.actor_user_id,
        "actorName": row.actor_name,
        "beforeValues": before,
        "afterValues": after,
        "changes": _history_changes(before, after),
        "createdAt": row.created_at.isoformat() if row.created_at else "",
    }


def _format_history_value(value) -> str:
    if value in (None, "", [], {}):
        return "-"
    if isinstance(value, (dict, list)):
        rendered = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    else:
        rendered = str(value).strip()
    return rendered if len(rendered) <= 180 else f"{rendered[:180]}..."


def _history_changes(before: dict, after: dict) -> list[dict]:
    changes = []
    for field, label in HISTORY_FIELD_LABELS.items():
        before_value = before.get(field)
        after_value = after.get(field)
        if before_value == after_value:
            continue
        changes.append({
            "field": field,
            "label": label,
            "before": _format_history_value(before_value),
            "after": _format_history_value(after_value),
        })
    return changes


def health(_request):
    return JsonResponse({"ok": True})


def health_live(_request):
    return JsonResponse({"ok": True})


def health_ready(_request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        return JsonResponse({"ok": False, "code": "DATABASE_UNAVAILABLE", "database": "unavailable"}, status=503)
    return JsonResponse({"ok": True, "database": "ok"})


@require_GET
def session(request):
    try:
        permission = get_request_app_permission(request)
    except AuthOrgClientError:
        permission = ""
    return JsonResponse({
        "ok": True,
        "userId": request.auth_user_id,
        "name": request.auth_user_name,
        "actorUserId": request.auth_actor_user_id,
        "actorName": request.auth_actor_name,
        "isProxying": request.auth_is_proxy,
        "canUseSystemAdmin": request.auth_can_use_system_admin,
        "appPermission": permission,
        "canUseApp": permission in APP_PERMISSIONS,
        "canManageApp": permission == APP_PERMISSION_ADMIN,
    })


def _visible_queryset(request, *, deleted: bool = False):
    user_id, _name = _request_identity(request)
    queryset = RewardApplication.objects.select_related("category").prefetch_related(
        "approval_tasks"
    ).filter(deleted_at__isnull=not deleted)
    if not _request_can_manage(request):
        queryset = queryset.filter(related_filter(user_id)).distinct()
    return queryset


@csrf_exempt
@require_http_methods(["GET", "POST"])
def reward_applications(request):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    user_id, user_name = _request_identity(request)
    can_manage = _request_can_manage(request)
    if request.method == "POST":
        payload = _body(request)
        if payload is None:
            return _error("申请数据格式错误", status=400, code="INVALID_JSON")
        employees_by_id, _revision, failure = _load_employees(payload)
        if failure is not None:
            return failure
        try:
            fields, approver = _normalize_application_fields(payload, employees_by_id)
            uploads = _request_attachment_uploads(request)
            validated_attachments, failure = _validate_material_attachment_set(uploads)
            if failure is not None:
                return failure
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_APPLICATION")
        stored_attachments = []
        with _cleanup_stored_files_on_error(stored_attachments):
            with transaction.atomic():
                application = RewardApplication.objects.create(**fields, creator_user_id=user_id, creator_name=user_name)
                RewardApprovalTask.objects.create(
                    application=application,
                    source=RewardApprovalTask.SOURCE_INITIAL,
                    added_by_user_id=user_id,
                    added_by_name=user_name,
                    **employee_snapshot(approver, "approver"),
                )
                for upload, validated in validated_attachments:
                    stored_attachments.append(_store_attachment(application, upload, validated, user_id, user_name))
                material_revision = RewardMaterialRevision.objects.create(**material_snapshot(
                    application,
                    user_id=user_id,
                    user_name=user_name,
                    attachments=stored_attachments,
                ))
                material_revision.attachments.set(stored_attachments)
                RewardProcessRecord.objects.create(
                    application=application,
                    action=RewardProcessRecord.ACTION_CREATED,
                    from_state=application.workflow_state,
                    to_state=application.workflow_state,
                    material_version=application.material_version,
                    approval_round=application.approval_round,
                    execution_round=application.execution_round,
                    data=process_snapshot(application),
                    actor_user_id=user_id,
                    actor_name=user_name,
                )
                _create_history(application, RewardHistory.ACTION_CREATE, request, {}, history_values(application))
        application = _application_queryset().get(pk=application.pk)
        return JsonResponse({"ok": True, "created": True, "item": serialize_application(application, user_id=user_id, can_manage=can_manage, detail=True)}, status=201)

    deleted = text(request.GET.get("onlyDeleted")).lower() in {"1", "true", "yes"}
    if deleted and not can_manage:
        return _error("只有本应用管理员可以查看回收站", status=403, code="APP_ADMIN_REQUIRED")
    queryset = _visible_queryset(request, deleted=deleted)
    scope = text(request.GET.get("scope") or "todo").lower()
    if scope == "todo":
        queryset = queryset.filter(
            Q(workflow_state=RewardApplication.STATE_APPROVAL, approval_tasks__approver_user_id=user_id, approval_tasks__status=RewardApprovalTask.STATUS_PENDING)
            | Q(workflow_state=RewardApplication.STATE_MATERIAL_REVISION, creator_user_id=user_id)
            | Q(workflow_state=RewardApplication.STATE_EXECUTION, executor_user_id=user_id)
            | Q(workflow_state=RewardApplication.STATE_CONFIRMATION, recipient_user_id=user_id)
        ).distinct()
    elif scope == "mine":
        queryset = queryset.filter(creator_user_id=user_id)
    elif scope == "recipient":
        queryset = queryset.filter(recipient_user_id=user_id)
    elif scope == "participating":
        queryset = queryset.filter(related_filter(user_id)).distinct()
    elif scope == "all":
        if not can_manage:
            queryset = queryset.filter(related_filter(user_id)).distinct()
    else:
        return _error("申请范围无效", status=400, code="INVALID_LIST_QUERY")

    keyword = text(request.GET.get("keyword"))
    if len(keyword) > MAX_SEARCH_LENGTH:
        return _error(f"搜索关键字不能超过 {MAX_SEARCH_LENGTH} 个字符", status=400, code="INVALID_LIST_QUERY")
    if keyword:
        queryset = queryset.filter(
            Q(title__icontains=keyword) | Q(reward_content_text__icontains=keyword)
            | Q(application_note_text__icontains=keyword)
            | Q(creator_name__icontains=keyword) | Q(recipient_name__icontains=keyword)
            | Q(executor_name__icontains=keyword) | Q(approval_tasks__approver_name__icontains=keyword)
        ).distinct()
    category_id = text(request.GET.get("categoryId"))
    if category_id:
        try:
            queryset = queryset.filter(category_id=int(category_id))
        except ValueError:
            return _error("奖励分类筛选无效", status=400, code="INVALID_LIST_QUERY")
    urgency = text(request.GET.get("urgency")).lower()
    if urgency:
        if urgency not in dict(RewardApplication.URGENCY_CHOICES):
            return _error("紧迫程度筛选无效", status=400, code="INVALID_LIST_QUERY")
        queryset = queryset.filter(urgency=urgency)

    recipient_user_id = text(request.GET.get("recipientUserId"))
    if len(recipient_user_id) > MAX_USER_ID_LENGTH:
        return _error("奖励对象标识无效", status=400, code="INVALID_LIST_QUERY")
    if recipient_user_id:
        queryset = queryset.filter(recipient_user_id=recipient_user_id)

    handler_user_id = text(request.GET.get("handlerUserId"))
    if len(handler_user_id) > MAX_USER_ID_LENGTH:
        return _error("当前经办标识无效", status=400, code="INVALID_LIST_QUERY")
    if handler_user_id:
        queryset = queryset.filter(
            Q(workflow_state=RewardApplication.STATE_APPROVAL, approval_tasks__approver_user_id=handler_user_id, approval_tasks__status=RewardApprovalTask.STATUS_PENDING)
            | Q(workflow_state=RewardApplication.STATE_MATERIAL_REVISION, creator_user_id=handler_user_id)
            | Q(workflow_state=RewardApplication.STATE_EXECUTION, executor_user_id=handler_user_id)
            | Q(workflow_state=RewardApplication.STATE_CONFIRMATION, recipient_user_id=handler_user_id)
        ).distinct()

    updated_date_value = text(request.GET.get("updatedDate"))
    updated_date = None
    if updated_date_value:
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", updated_date_value):
                raise ValueError
            updated_date = date.fromisoformat(updated_date_value)
        except ValueError:
            return _error("更新时间格式无效", status=400, code="INVALID_LIST_QUERY")
        queryset = queryset.filter(updated_at__date=updated_date)

    workflow_counts = {state: 0 for state in STATE_LABELS}
    for row in queryset.values("workflow_state").annotate(total=Count("id", distinct=True)):
        state = row["workflow_state"]
        if state in workflow_counts:
            workflow_counts[state] = row["total"]

    states = [value.strip() for value in request.GET.getlist("workflowState") for value in value.split(",") if value.strip()]
    if states:
        if any(value not in STATE_LABELS for value in states):
            return _error("流程状态筛选无效", status=400, code="INVALID_LIST_QUERY")
        queryset = queryset.filter(workflow_state__in=states)

    page = _positive_int(request.GET.get("page"), 1, 100000)
    page_size = _positive_int(request.GET.get("pageSize"), 20, 100)
    total = queryset.count()
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    rows = queryset.order_by("-created_at", "-id")[(page - 1) * page_size:page * page_size]
    return JsonResponse({
        "items": [serialize_application(row, user_id=user_id, can_manage=can_manage) for row in rows],
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": total_pages,
        "workflowCounts": workflow_counts,
    })


@csrf_exempt
@require_http_methods(["GET", "DELETE"])
def reward_application(request, application_id: int):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    include_deleted = text(request.GET.get("includeDeleted")).lower() in {"1", "true", "yes"} and _request_can_manage(request)
    application, failure = _visible_or_error(request, application_id, include_deleted=include_deleted)
    if failure is not None:
        return failure
    user_id, _name = _request_identity(request)
    can_manage = _request_can_manage(request)
    if request.method == "GET":
        return JsonResponse({"item": serialize_application(application, user_id=user_id, can_manage=can_manage, detail=True)})
    if request.method == "DELETE":
        if not can_manage:
            return _error("只有本应用管理员可以删除奖励申请", status=403, code="APP_ADMIN_REQUIRED")
        if application.deleted_at:
            return _error("奖励申请已在回收站中", status=409, code="APPLICATION_DELETED")
        before = history_values(application)
        application.deleted_at = timezone.now()
        application.deleted_by_user_id = user_id
        application.deleted_by_name = _request_identity(request)[1]
        application.save(update_fields=["deleted_at", "deleted_by_user_id", "deleted_by_name", "updated_at"])
        _create_history(application, RewardHistory.ACTION_DELETE, request, before, history_values(application))
        return JsonResponse({"ok": True, "deleted": True, "id": application_id})

def _required_note(payload: dict, label: str) -> tuple[str, str]:
    return sanitize_rich_text(payload.get("contentHtml"), field_label=label)


def _optional_note(payload: dict, label: str) -> tuple[str, str]:
    return sanitize_rich_text(payload.get("contentHtml", ""), field_label=label, allow_empty=True)


def _application_queryset(*, lock: bool = False):
    queryset = RewardApplication.objects.select_related("category").prefetch_related(
        "approval_tasks", "material_revisions__attachments", "attachments"
    )
    return queryset.select_for_update(of=("self",)) if lock else queryset


def _action_application_queryset():
    return RewardApplication.objects.select_related("category").select_for_update(of=("self",))


def _approval_task(application: RewardApplication, payload: dict, user_id: str, can_manage: bool):
    try:
        task_id = int(payload.get("approvalTaskId"))
    except (TypeError, ValueError):
        raise ValueError("请选择要处理的审批任务")
    task = RewardApprovalTask.objects.select_for_update().filter(
        pk=task_id,
        application=application,
        status=RewardApprovalTask.STATUS_PENDING,
    ).first()
    if task is None:
        raise ValueError("审批任务已发生变化，请刷新后重试")
    if not can_manage and task.approver_user_id != user_id:
        raise PermissionError("当前账号无权处理该审批任务")
    return task


def _employee_from_payload(payload: dict, field: str, label: str):
    employees_by_id, _revision, failure = _load_employees(payload)
    if failure is not None:
        return None, failure
    employee_id = normalize_user_id(payload.get(field), label)
    employee = employees_by_id.get(employee_id)
    if employee is None:
        raise ValueError(f"{label}不在当前可选人员中，请刷新后重试")
    return employee, None


def _mark_task(task: RewardApprovalTask, status: str, application: RewardApplication, user_id: str, user_name: str):
    task.status = status
    task.decision_actor_user_id = user_id
    task.decision_actor_name = user_name
    task.decided_at = timezone.now()
    if status == RewardApprovalTask.STATUS_APPROVED:
        task.approved_material_version = application.material_version
        task.approved_round = application.approval_round
    else:
        task.approved_material_version = None
        task.approved_round = None
    task.save()


def _create_process_record(application, action, from_state, content_html, content_text, user_id, user_name, acting_for=None):
    return RewardProcessRecord.objects.create(
        application=application,
        action=action,
        from_state=from_state,
        to_state=application.workflow_state,
        material_version=application.material_version,
        approval_round=application.approval_round,
        execution_round=application.execution_round,
        content_html=content_html,
        content_text=content_text,
        data=process_snapshot(application, acting_for=acting_for),
        actor_user_id=user_id,
        actor_name=user_name,
    )


@csrf_exempt
@require_POST
def reward_application_actions(request, application_id: int):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    action = text(payload.get("action")).lower()
    user_id, user_name = _request_identity(request)
    can_manage = _request_can_manage(request)
    stored_attachments = []
    with _cleanup_stored_files_on_error(stored_attachments), transaction.atomic():
        application = _action_application_queryset().filter(pk=application_id, deleted_at__isnull=True).first()
        if application is None:
            return _error("奖励申请不存在", status=404, code="APPLICATION_NOT_FOUND")
        if not _can_view(application, user_id, can_manage):
            return _error("当前账号无权查看这条奖励申请", status=403, code="APPLICATION_VIEW_FORBIDDEN")
        if text(payload.get("expectedWorkflowState")) != application.workflow_state or text(payload.get("expectedUpdatedAt")) != application.updated_at.isoformat():
            return _error("流程状态已发生变化，请刷新后重试", status=409, code="WORKFLOW_STATE_CHANGED", item=serialize_application(application, user_id=user_id, can_manage=can_manage, detail=True))
        from_state = application.workflow_state
        before = history_values(application)
        content_html = ""
        content_text = ""
        acting_for = None
        try:
            if action in {"approve", "approve_and_add_approver", "return_materials", "reject"}:
                if from_state != RewardApplication.STATE_APPROVAL:
                    raise PermissionError("当前流程不允许执行审批操作")
                task = _approval_task(application, payload, user_id, can_manage)
                if task.approver_user_id != user_id:
                    acting_for = person_payload(task, "approver")
                if action == "approve":
                    content_html, content_text = _optional_note(payload, "审批意见")
                    _mark_task(task, RewardApprovalTask.STATUS_APPROVED, application, user_id, user_name)
                    process_action = RewardProcessRecord.ACTION_APPROVED
                    if not application.approval_tasks.filter(status=RewardApprovalTask.STATUS_PENDING).exists():
                        application.workflow_state = RewardApplication.STATE_EXECUTION
                elif action == "approve_and_add_approver":
                    content_html, content_text = _required_note(payload, "加签原因")
                    approver, failure = _employee_from_payload(payload, "approverUserId", "新增审批人")
                    if failure is not None:
                        return failure
                    approver_id = text(approver.get("userId") or approver.get("id"))
                    if application.approval_tasks.filter(approver_user_id=approver_id).exists():
                        raise ValueError("该员工已经是本申请的审批人")
                    _mark_task(task, RewardApprovalTask.STATUS_APPROVED, application, user_id, user_name)
                    RewardApprovalTask.objects.create(
                        application=application,
                        source=RewardApprovalTask.SOURCE_APPROVER,
                        added_by_user_id=user_id,
                        added_by_name=user_name,
                        **employee_snapshot(approver, "approver"),
                    )
                    process_action = RewardProcessRecord.ACTION_APPROVED_AND_ADDED
                elif action == "return_materials":
                    content_html, content_text = _required_note(payload, "退回原因")
                    _mark_task(task, RewardApprovalTask.STATUS_RETURNED, application, user_id, user_name)
                    application.workflow_state = RewardApplication.STATE_MATERIAL_REVISION
                    process_action = RewardProcessRecord.ACTION_MATERIALS_RETURNED
                else:
                    content_html, content_text = _required_note(payload, "审批不通过原因")
                    _mark_task(task, RewardApprovalTask.STATUS_REJECTED, application, user_id, user_name)
                    application.workflow_state = RewardApplication.STATE_REJECTED
                    application.rejected_at = timezone.now()
                    process_action = RewardProcessRecord.ACTION_APPROVAL_REJECTED
            elif action == "resubmit_materials":
                if from_state != RewardApplication.STATE_MATERIAL_REVISION or (
                    not can_manage and user_id != application.creator_user_id
                ):
                    raise PermissionError("当前账号或流程状态不允许重新提交材料")
                if application.creator_user_id != user_id:
                    acting_for = {"userId": application.creator_user_id, "name": application.creator_name}
                fields = _normalize_material_fields(payload)
                uploads = _request_attachment_uploads(request)
                retained_attachments = _retained_material_attachments(application, payload, uploads)
                validated_attachments, failure = _validate_material_attachment_set(
                    uploads,
                    retained_attachments,
                )
                if failure is not None:
                    return failure
                for name, value in fields.items():
                    setattr(application, name, value)
                new_attachments = []
                for upload, validated in validated_attachments:
                    attachment = _store_attachment(application, upload, validated, user_id, user_name)
                    stored_attachments.append(attachment)
                    new_attachments.append(attachment)
                revision_attachments = [*retained_attachments, *new_attachments]
                application.material_version += 1
                application.approval_round += 1
                application.workflow_state = RewardApplication.STATE_APPROVAL
                RewardApprovalTask.objects.filter(
                    application=application,
                    status=RewardApprovalTask.STATUS_RETURNED,
                ).update(
                    status=RewardApprovalTask.STATUS_PENDING,
                    decision_actor_user_id="",
                    decision_actor_name="",
                    approved_material_version=None,
                    approved_round=None,
                    decided_at=None,
                    updated_at=timezone.now(),
                )
                application.save()
                material_revision = RewardMaterialRevision.objects.create(**material_snapshot(
                    application,
                    user_id=user_id,
                    user_name=user_name,
                    attachments=revision_attachments,
                ))
                material_revision.attachments.set(revision_attachments)
                process_action = RewardProcessRecord.ACTION_MATERIALS_RESUBMITTED
            elif action == "request_additional_approval":
                if from_state != RewardApplication.STATE_EXECUTION or (
                    not can_manage and user_id != application.executor_user_id
                ):
                    raise PermissionError("当前账号或流程状态不允许增加审批人")
                if application.executor_user_id != user_id:
                    acting_for = person_payload(application, "executor")
                content_html, content_text = _required_note(payload, "补审原因")
                approver, failure = _employee_from_payload(payload, "approverUserId", "新增审批人")
                if failure is not None:
                    return failure
                approver_id = text(approver.get("userId") or approver.get("id"))
                if application.approval_tasks.filter(approver_user_id=approver_id).exists():
                    raise ValueError("该员工已经是本申请的审批人")
                RewardApprovalTask.objects.create(
                    application=application,
                    source=RewardApprovalTask.SOURCE_EXECUTOR,
                    added_by_user_id=user_id,
                    added_by_name=user_name,
                    **employee_snapshot(approver, "approver"),
                )
                application.approval_round += 1
                application.workflow_state = RewardApplication.STATE_APPROVAL
                process_action = RewardProcessRecord.ACTION_EXECUTION_APPROVAL_ADDED
            elif action == "transfer_execution":
                if from_state != RewardApplication.STATE_EXECUTION or (
                    not can_manage and user_id != application.executor_user_id
                ):
                    raise PermissionError("当前账号或流程状态不允许转交执行")
                if application.executor_user_id != user_id:
                    acting_for = person_payload(application, "executor")
                content_html, content_text = _required_note(payload, "转交原因")
                executor, failure = _employee_from_payload(payload, "executorUserId", "新执行人")
                if failure is not None:
                    return failure
                if text(executor.get("userId") or executor.get("id")) == application.executor_user_id:
                    raise ValueError("新执行人不能与当前执行人相同")
                for name, value in employee_snapshot(executor, "executor").items():
                    setattr(application, name, value)
                process_action = RewardProcessRecord.ACTION_EXECUTOR_TRANSFERRED
            elif action == "complete_execution":
                if from_state != RewardApplication.STATE_EXECUTION or (
                    not can_manage and user_id != application.executor_user_id
                ):
                    raise PermissionError("当前账号或流程状态不允许完成执行")
                if application.executor_user_id != user_id:
                    acting_for = person_payload(application, "executor")
                content_html, content_text = _required_note(payload, "执行说明")
                application.workflow_state = RewardApplication.STATE_CONFIRMATION
                process_action = RewardProcessRecord.ACTION_EXECUTION_COMPLETED
            elif action == "confirm_implementation":
                if from_state != RewardApplication.STATE_CONFIRMATION or (
                    not can_manage and user_id != application.recipient_user_id
                ):
                    raise PermissionError("当前账号或流程状态不允许确认奖励")
                if application.recipient_user_id != user_id:
                    acting_for = person_payload(application, "recipient")
                content_html, content_text = _optional_note(payload, "确认说明")
                application.workflow_state = RewardApplication.STATE_COMPLETED
                application.completed_at = timezone.now()
                process_action = RewardProcessRecord.ACTION_IMPLEMENTATION_CONFIRMED
            elif action == "return_to_execution":
                if from_state != RewardApplication.STATE_CONFIRMATION or (
                    not can_manage and user_id != application.recipient_user_id
                ):
                    raise PermissionError("当前账号或流程状态不允许退回执行")
                if application.recipient_user_id != user_id:
                    acting_for = person_payload(application, "recipient")
                content_html, content_text = _required_note(payload, "未落实原因")
                application.execution_round += 1
                application.workflow_state = RewardApplication.STATE_EXECUTION
                process_action = RewardProcessRecord.ACTION_EXECUTION_RETURNED
            else:
                raise ValueError("流程操作无效")
        except PermissionError as exc:
            return _error(str(exc), status=403, code="PROCESS_ACTION_FORBIDDEN")
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_PROCESS_ACTION")

        application.updated_at = timezone.now()
        application.save()
        record = _create_process_record(
            application, process_action, from_state, content_html, content_text,
            user_id, user_name, acting_for,
        )
        _create_history(application, RewardHistory.ACTION_UPDATE, request, before, history_values(application))
    application = _application_queryset().get(pk=application_id)
    return JsonResponse({"ok": True, "record": _serialize_process(record), "item": serialize_application(application, user_id=user_id, can_manage=can_manage, detail=True)})


@require_GET
def reward_application_process_records(request, application_id: int):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    application, failure = _visible_or_error(request, application_id, include_deleted=_request_can_manage(request))
    if failure is not None:
        return failure
    page_size = _positive_int(request.GET.get("pageSize"), 50, 100)
    rows = RewardProcessRecord.objects.filter(application=application)[:page_size]
    return JsonResponse({"items": [_serialize_process(row) for row in rows], "pageSize": page_size})


@require_GET
def reward_application_history(request, application_id: int):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    application, failure = _visible_or_error(request, application_id, include_deleted=_request_can_manage(request))
    if failure is not None:
        return failure
    page_size = _positive_int(request.GET.get("pageSize"), 50, 100)
    rows = RewardHistory.objects.filter(application=application)[:page_size]
    return JsonResponse({"items": [_serialize_history(row) for row in rows], "pageSize": page_size})


@require_GET
def reward_task_summary(request):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    user_id, _name = _request_identity(request)
    queryset = _visible_queryset(request)
    todo = queryset.filter(
        Q(workflow_state=RewardApplication.STATE_APPROVAL, approval_tasks__approver_user_id=user_id, approval_tasks__status=RewardApprovalTask.STATUS_PENDING)
        | Q(workflow_state=RewardApplication.STATE_MATERIAL_REVISION, creator_user_id=user_id)
        | Q(workflow_state=RewardApplication.STATE_EXECUTION, executor_user_id=user_id)
        | Q(workflow_state=RewardApplication.STATE_CONFIRMATION, recipient_user_id=user_id)
    ).distinct().count()
    return JsonResponse({
        "todoCount": todo,
        "createdCount": queryset.filter(creator_user_id=user_id).count(),
        "recipientCount": queryset.filter(recipient_user_id=user_id).count(),
        "participatingCount": queryset.filter(related_filter(user_id)).distinct().count(),
        "allCount": queryset.count() if _request_can_manage(request) else 0,
    })


def _safe_original_name(value: str) -> str:
    name = Path(str(value or "").replace("\\", "/")).name.strip()
    name = "".join(character for character in name if ord(character) >= 32 and ord(character) != 127)
    return name[:255]


def _request_attachment_uploads(request) -> list:
    uploads = list(request.FILES.getlist("attachments"))
    for legacy_key in ("video", "file", "attachment"):
        uploads.extend(request.FILES.getlist(legacy_key))
    return uploads


def _validate_attachment(upload):
    original_name = _safe_original_name(getattr(upload, "name", ""))
    suffix = Path(original_name).suffix.lower()
    try:
        size = int(getattr(upload, "size", 0) or 0)
    except (TypeError, ValueError):
        size = 0
    attachment_format = ATTACHMENT_FORMATS.get(suffix)
    if not original_name or attachment_format is None:
        return None, _error(
            "附件格式不受支持，请上传常用办公文档、图片或 MP4、MOV、WebM 视频",
            status=400,
            code="ATTACHMENT_TYPE_NOT_ALLOWED",
        )
    if size <= 0:
        return None, _error("不能上传空文件", status=400, code="ATTACHMENT_EMPTY")
    attachment_type, canonical_mime = attachment_format
    supplied_mime = text(getattr(upload, "content_type", "")).lower().split(";", 1)[0]
    allowed_mimes = {canonical_mime, "application/octet-stream", *ATTACHMENT_MIME_ALIASES.get(suffix, ())}
    if supplied_mime and supplied_mime not in allowed_mimes:
        return None, _error("附件文件类型与扩展名不匹配", status=400, code="ATTACHMENT_TYPE_NOT_ALLOWED")
    mime = canonical_mime or text(mimetypes.guess_type(original_name)[0]).lower() or "application/octet-stream"
    return (original_name, mime, size, attachment_type), None


def _validate_material_attachment_set(uploads: list, retained: list[RewardAttachment] | tuple = ()):
    if len(retained) + len(uploads) > MAX_ATTACHMENT_COUNT:
        return None, _error(
            f"每版材料最多上传 {MAX_ATTACHMENT_COUNT} 个附件",
            status=400,
            code="ATTACHMENT_COUNT_EXCEEDED",
        )
    validated = []
    for upload in uploads:
        item, failure = _validate_attachment(upload)
        if failure is not None:
            return None, failure
        validated.append((upload, item))
    total_size = sum(int(row.size or 0) for row in retained) + sum(item[2] for _upload, item in validated)
    if total_size > MAX_TOTAL_ATTACHMENT_SIZE:
        return None, _error(
            "每次提交的附件合计不能超过 500 MiB",
            status=400,
            code="ATTACHMENT_TOTAL_SIZE_EXCEEDED",
        )
    video_count = sum(
        1 for row in retained
        if row.attachment_type == RewardAttachment.ATTACHMENT_TYPE_VIDEO
    ) + sum(
        1 for _upload, item in validated
        if item[3] == RewardAttachment.ATTACHMENT_TYPE_VIDEO
    )
    if video_count > 1:
        return None, _error("每版材料最多上传一个视频", status=400, code="VIDEO_ATTACHMENT_LIMIT_EXCEEDED")
    return validated, None


def _current_material_revision(application: RewardApplication):
    return RewardMaterialRevision.objects.prefetch_related("attachments").filter(
        application=application,
        version=application.material_version,
    ).first()


def _retained_material_attachments(application: RewardApplication, payload: dict, uploads: list):
    revision = _current_material_revision(application)
    current = list(revision.attachments.all()) if revision is not None else list(application.attachments.all())
    current_by_id = {row.pk: row for row in current}
    if "retainedAttachmentIds" in payload:
        values = payload.get("retainedAttachmentIds")
        if not isinstance(values, list):
            raise ValueError("保留附件列表格式错误")
        retained_ids = []
        for value in values:
            try:
                attachment_id = int(value)
            except (TypeError, ValueError) as exc:
                raise ValueError("保留附件列表格式错误") from exc
            if attachment_id not in current_by_id:
                raise ValueError("保留附件已发生变化，请刷新后重试")
            if attachment_id not in retained_ids:
                retained_ids.append(attachment_id)
        return [current_by_id[attachment_id] for attachment_id in retained_ids]

    video_mode = text(payload.get("videoMode") or "keep").lower()
    if video_mode not in {"keep", "remove", "replace"}:
        raise ValueError("视频处理方式无效")
    has_new_video = any(Path(_safe_original_name(getattr(row, "name", ""))).suffix.lower() in {".mp4", ".mov", ".webm"} for row in uploads)
    if video_mode in {"remove", "replace"} or has_new_video:
        return [row for row in current if row.attachment_type != RewardAttachment.ATTACHMENT_TYPE_VIDEO]
    return current


def _store_attachment(application, upload, validated, user_id: str, user_name: str):
    original_name, mime, size, attachment_type = validated
    attachment = RewardAttachment(
        application=application,
        attachment_type=attachment_type,
        original_name=original_name,
        mime_type=mime,
        size=size,
        uploaded_by=user_name,
        uploaded_actor_id=user_id,
    )
    try:
        attachment.file.save(original_name, upload, save=False)
        attachment.save(force_insert=True)
    except Exception:
        _delete_attachment_file(attachment)
        raise
    return attachment


def _delete_attachment_file(attachment: RewardAttachment):
    if attachment is None:
        return
    try:
        storage = attachment.file.storage
        name = attachment.file.name
        if name:
            storage.delete(name)
    except (OSError, SuspiciousFileOperation):
        pass


@contextmanager
def _cleanup_stored_files_on_error(attachments):
    try:
        yield
    except Exception:
        for attachment in attachments:
            _delete_attachment_file(attachment)
        raise


@csrf_exempt
@require_http_methods(["GET", "POST"])
def reward_application_attachments(request, application_id: int):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    application, failure = _visible_or_error(request, application_id)
    if failure is not None:
        return failure
    if request.method == "GET":
        raw_version = text(request.GET.get("materialVersion"))
        try:
            version = int(raw_version) if raw_version else application.material_version
        except ValueError:
            return _error("材料版本无效", status=400, code="INVALID_MATERIAL_VERSION")
        revision = next(
            (row for row in application.material_revisions.all() if row.version == version),
            None,
        )
        if revision is None:
            return _error("材料版本不存在", status=404, code="MATERIAL_REVISION_NOT_FOUND")
        return JsonResponse({
            "materialVersion": revision.version,
            "items": [serialize_attachment(row) for row in revision.attachments.all()],
        })
    return _error(
        "附件只能随提交材料或重新提交材料统一保存",
        status=405,
        code="ATTACHMENT_DIRECT_WRITE_DISABLED",
    )


@require_GET
def reward_attachment_content(request, attachment_id: int):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    attachment = RewardAttachment.objects.select_related("application").filter(pk=attachment_id).first()
    if attachment is None or attachment.application.deleted_at:
        return _error("附件不存在", status=404, code="ATTACHMENT_NOT_FOUND")
    user_id, _name = _request_identity(request)
    if not _can_view(attachment.application, user_id, _request_can_manage(request)):
        return _error("当前账号无权查看该附件", status=403, code="ATTACHMENT_VIEW_FORBIDDEN")
    try:
        handle = attachment.file.open("rb")
    except (FileNotFoundError, OSError, SuspiciousFileOperation):
        return _error("附件文件不存在", status=404, code="ATTACHMENT_FILE_NOT_FOUND")
    return FileResponse(handle, as_attachment=text(request.GET.get("download")).lower() in {"1", "true", "yes"}, filename=attachment.original_name, content_type=attachment.mime_type or "application/octet-stream")


@csrf_exempt
@require_http_methods(["DELETE"])
def reward_attachment_item(request, attachment_id: int):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    attachment = RewardAttachment.objects.select_related("application").filter(pk=attachment_id).first()
    if attachment is None:
        return _error("附件不存在", status=404, code="ATTACHMENT_NOT_FOUND")
    application = attachment.application
    user_id, _name = _request_identity(request)
    if not _can_view(application, user_id, _request_can_manage(request)):
        return _error("当前账号无权查看该附件", status=403, code="ATTACHMENT_VIEW_FORBIDDEN")
    return _error(
        "已归档附件不能单独删除，请在重新提交材料时从新版中移除",
        status=405,
        code="ATTACHMENT_DIRECT_WRITE_DISABLED",
    )


@csrf_exempt
@require_POST
def restore_reward_application(request, application_id: int):
    denied = _ensure_admin(request)
    if denied is not None:
        return denied
    application = RewardApplication.objects.filter(pk=application_id, deleted_at__isnull=False).first()
    if application is None:
        return _error("回收站中不存在这条奖励申请", status=404, code="APPLICATION_NOT_FOUND")
    before = history_values(application)
    application.deleted_at = None
    application.deleted_by_user_id = ""
    application.deleted_by_name = ""
    application.save(update_fields=["deleted_at", "deleted_by_user_id", "deleted_by_name", "updated_at"])
    _create_history(application, RewardHistory.ACTION_RESTORE, request, before, history_values(application))
    user_id, _name = _request_identity(request)
    return JsonResponse({"ok": True, "item": serialize_application(application, user_id=user_id, can_manage=True, detail=True)})


@csrf_exempt
@require_http_methods(["DELETE"])
def purge_reward_application(request, application_id: int):
    denied = _ensure_admin(request)
    if denied is not None:
        return denied
    application = RewardApplication.objects.filter(pk=application_id, deleted_at__isnull=False).first()
    if application is None:
        return _error("回收站中不存在这条奖励申请", status=404, code="APPLICATION_NOT_FOUND")
    attachments = list(application.attachments.all())
    RewardHistory.objects.filter(application=application).delete()
    application.delete()
    for attachment in attachments:
        _delete_attachment_file(attachment)
    return JsonResponse({"ok": True, "purged": True, "id": application_id})


def _normalize_category_name(value) -> str:
    if not isinstance(value, str):
        raise ValueError("请输入分类名称")
    name = re.sub(r"\s+", " ", value).strip()
    if not name:
        raise ValueError("请输入分类名称")
    if len(name) > MAX_CATEGORY_NAME_LENGTH:
        raise ValueError(f"分类名称不能超过 {MAX_CATEGORY_NAME_LENGTH} 个字符")
    return name


def _serialize_category(category: RewardCategory) -> dict:
    usage_count = getattr(category, "usage_count", None)
    return {
        "id": category.pk,
        "name": category.name,
        "sortOrder": category.sort_order,
        "usageCount": application_count if (application_count := usage_count) is not None else category.applications.count(),
        "createdAt": category.created_at.isoformat() if category.created_at else "",
        "updatedAt": category.updated_at.isoformat() if category.updated_at else "",
    }


@csrf_exempt
@require_http_methods(["GET", "POST"])
def reward_categories(request):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        rows = RewardCategory.objects.annotate(usage_count=Count("applications")).order_by("sort_order", "id")
        return JsonResponse({"items": [_serialize_category(row) for row in rows], "canManage": _request_can_manage(request)})
    denied = _ensure_admin(request)
    if denied is not None:
        return denied
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        name = _normalize_category_name(payload.get("name"))
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_CATEGORY")
    if RewardCategory.objects.filter(name__iexact=name).exists():
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    sort_order = (RewardCategory.objects.aggregate(value=Max("sort_order"))["value"] or 0) + 1
    try:
        row = RewardCategory.objects.create(name=name, sort_order=sort_order)
    except IntegrityError:
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    return JsonResponse({"ok": True, "item": _serialize_category(row)}, status=201)


@csrf_exempt
@require_http_methods(["PATCH", "DELETE"])
def reward_category(request, category_id: int):
    denied = _ensure_admin(request)
    if denied is not None:
        return denied
    row = RewardCategory.objects.filter(pk=category_id).first()
    if row is None:
        return _error("分类不存在", status=404, code="CATEGORY_NOT_FOUND")
    if request.method == "DELETE":
        usage = row.applications.count()
        if usage:
            return _error(f"该分类已被 {usage} 条奖励申请使用，不能删除", status=409, code="CATEGORY_IN_USE", usageCount=usage)
        row.delete()
        return JsonResponse({"ok": True, "deleted": True, "id": category_id})
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        name = _normalize_category_name(payload.get("name"))
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_CATEGORY")
    if RewardCategory.objects.exclude(pk=category_id).filter(name__iexact=name).exists():
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    row.name = name
    row.save(update_fields=["name", "updated_at"])
    return JsonResponse({"ok": True, "item": _serialize_category(row)})


@csrf_exempt
@require_POST
def reward_category_move(request, category_id: int):
    denied = _ensure_admin(request)
    if denied is not None:
        return denied
    payload = _body(request)
    direction = text(payload.get("direction") if payload else "").lower()
    if direction not in {"up", "down"}:
        return _error("移动方向必须是 up 或 down", status=400, code="INVALID_DIRECTION")
    rows = list(RewardCategory.objects.order_by("sort_order", "id"))
    index = next((position for position, row in enumerate(rows) if row.pk == category_id), None)
    if index is None:
        return _error("分类不存在", status=404, code="CATEGORY_NOT_FOUND")
    target = index - 1 if direction == "up" else index + 1
    if 0 <= target < len(rows):
        rows[index], rows[target] = rows[target], rows[index]
        for position, row in enumerate(rows, 1):
            row.sort_order = position
        RewardCategory.objects.bulk_update(rows, ["sort_order"])
    return JsonResponse({"ok": True, "items": [_serialize_category(row) for row in RewardCategory.objects.annotate(usage_count=Count("applications")).order_by("sort_order", "id")]})


@require_GET
def employee_directory(request):
    denied = _ensure_access(request)
    if denied is not None:
        return denied
    keyword = text(request.GET.get("keyword"))
    if len(keyword) > MAX_EMPLOYEE_SEARCH_LENGTH:
        return _error("员工搜索关键字过长", status=400, code="INVALID_DIRECTORY_QUERY")
    limit = _positive_int(request.GET.get("limit"), 20, 100)
    try:
        offset = max(0, int(request.GET.get("offset") or 0))
    except (TypeError, ValueError):
        offset = 0
    try:
        items, total, revision = search_auth_employees(keyword, limit=limit, offset=offset)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    return JsonResponse({"items": items, "total": total, "count": len(items), "limit": limit, "offset": offset, "orgRevision": revision})


def _permission_snapshot():
    with transaction.atomic():
        state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(key=APP_CONFIGURATION_PERMISSIONS, defaults={"revision": 1})
        return list_app_permission_rules(), str(max(1, int(state.revision or 1)))


@csrf_exempt
@require_http_methods(["GET", "POST"])
def permissions_collection(request):
    denied = _ensure_admin(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        items, revision = _permission_snapshot()
        return JsonResponse({"items": items, "revision": revision})
    payload = _body(request)
    if payload is None or not isinstance(payload.get("items"), list):
        return _error("权限数据格式错误", status=400, code="INVALID_PERMISSION_ITEMS")
    try:
        departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    conflict = _org_revision_conflict(payload, org_revision)
    if conflict is not None:
        return conflict
    with transaction.atomic():
        state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(key=APP_CONFIGURATION_PERMISSIONS, defaults={"revision": 1})
        if text(payload.get("revision")) != str(state.revision):
            return _error("权限配置已被其他人修改，请刷新后重新编辑", status=409, code="REVISION_CONFLICT", revision=str(state.revision))
        try:
            items = replace_app_permission_rules(payload["items"], departments=departments, employees=employees, actor_user_id=_request_identity(request)[0])
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_PERMISSION_RULE")
        state.revision += 1
        state.save(update_fields=["revision", "updated_at"])
    return JsonResponse({"ok": True, "items": items, "revision": str(state.revision), "orgRevision": org_revision})


@require_GET
def permission_directory(request):
    denied = _ensure_admin(request)
    if denied is not None:
        return denied
    try:
        departments, employees, revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    return JsonResponse({"departments": build_auth_department_tree(departments), "roles": [], "employees": employees, "directorySource": "auth", "orgRevision": revision})
