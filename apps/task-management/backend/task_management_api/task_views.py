"""Server-side APIs for the task workspace."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import re
from copy import copy
from collections import defaultdict
from pathlib import Path
from typing import Iterable
from urllib.parse import quote

from django.core import signing
from django.core.exceptions import SuspiciousFileOperation
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, DateTimeField, F, Max, OuterRef, Prefetch, Q, Subquery, When
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from . import task_timeline_periods, todo_audit
from .task_people import is_followed, normalize_participants, replace_participants
from .task_process_reads import empty_summary, prime_read_summaries, read_summary, unread_content_filter
from .task_copy_files import prepare_copy_files
from .archive_snapshots import archive_file_scope
from .request_json import read_object
from .task_conversion_versions import conversion_versions, check_conversion_versions
from .task_workflow_policy import can_transfer as can_transfer_task, administrator_mode

from .models import (
    TaskAssignee,
    TaskParticipant,
    TaskCategory,
    TaskCategoryPermission,
    TaskCompanyTreePermission,
    TaskAttachment,
    TaskDepartment,
    TaskDepartmentTreePermission,
    TaskDepartmentTreePreference,
    TaskHistoryLog,
    TaskItem,
    TaskProcessRecord,
    TaskRecipient,
    TaskTag,
    TaskTagPermission,
    TaskTodoCategory,
    TaskTreeNode,
    TaskUserView,
    TaskUserViewPermission,
    TaskUserViewPreference,
    TaskWorkspace,
)
from .task_history import (
    history_changes,
    history_summary,
    record_histories,
    record_history,
    serialize_history,
)
from .org_client import (
    AuthOrgClientError,
    build_auth_department_tree,
    get_auth_organization_snapshot,
    get_auth_organization_revision,
)
from .department_directory import (
    StaleDepartmentDirectorySnapshot,
    sync_auth_departments,
)
from .department_usage import business_departments, placement_departments
from .rich_text import sanitize_task_detail_html
from .task_labels import normalize_task_labels
from . import todo_timeline
from .task_permissions import (
    MAX_CATEGORY_DEPTH,
    MAX_TASK_DEPTH,
    TaskDomainError,
    bump_workspace_revision,
    can_manage_category,
    can_manage_task_tree_namespace,
    can_create_task_node,
    can_delete_task,
    can_manage_task_lifecycle,
    can_edit_task,
    can_manage_tag_acl,
    can_manage_tag,
    can_move_task_node,
    can_remove_task_node,
    can_request_task_termination,
    can_send_from_department,
    can_view_category,
    can_view_task,
    can_view_task_in_projection,
    can_view_task_node,
    category_tree_namespace,
    department_tree_permission_level,
    department_tree_permission_levels,
    department_tree_default_rules,
    department_tree_effective_rules,
    category_permission_level,
    company_tree_permission_level,
    get_or_create_workspace,
    identity,
    is_company_admin,
    is_original_task_node,
    is_department_member,
    normalize_assignees,
    normalize_content,
    normalize_task_date,
    normalize_planning_horizon,
    normalize_origin_scope,
    normalize_recipients,
    projection_root_id,
    prime_task_node_permission_context,
    request_actor_id,
    request_actor_name,
    user_department_ids,
    user_department_scope_ids,
    user_view_permission_level,
    request_user_id,
    request_user_name,
    selectable_task_departments,
    tag_chain,
    task_view_scopes,
    task_recipient_matches_user,
    task_belongs_to_personal_work,
    task_category_tree_matches,
    task_node_tree_namespace,
    task_node_permission_level,
    task_node_permission_sources,
    task_tree_namespace,
    tree_namespace,
    user_department_ids,
    validate_parent,
    validate_task_node_parent,
    validate_category_parent,
    validate_category_copy_parent,
    validate_tag_parent,
)


VIEW_COMPANY = "company"
VIEW_DEPARTMENT = "department"
VIEW_OTHERS = "others"
VIEW_PERSON = "person"
VALID_VIEWS = {VIEW_COMPANY, VIEW_DEPARTMENT, VIEW_OTHERS, VIEW_PERSON, "personal", "employee", "all"}
PROJECTION_SCOPE_ORDER = (VIEW_COMPANY, VIEW_DEPARTMENT, VIEW_OTHERS, "personal")
MOVE_PLACEMENT_INSIDE = "inside"
MOVE_PLACEMENT_BEFORE = "before"
MOVE_PLACEMENT_AFTER = "after"
VALID_MOVE_PLACEMENTS = {
    MOVE_PLACEMENT_INSIDE,
    MOVE_PLACEMENT_BEFORE,
    MOVE_PLACEMENT_AFTER,
}
MAX_TASK_NODE_COPY_COUNT = 1000
MAX_CATEGORY_COPY_COUNT = 1000
MAX_BATCH_TRANSFER_ROOTS = 100
MAX_TASK_ATTACHMENTS = 20
MAX_TASK_ATTACHMENT_SIZE = 20 * 1024 * 1024
DEFAULT_TASK_PROCESS_PAGE_SIZE = 20
MAX_TASK_PROCESS_PAGE_SIZE = 50
DEFAULT_HISTORY_PAGE_SIZE = 50
MAX_HISTORY_PAGE_SIZE = 200
UNDO_TOKEN_SALT = "task-management.undo.v1"
TASK_WORKFLOW_DIRECT_WRITE_KEYS = frozenset({
    "isArchived", "is_archived",
    "promisedCompletionDate", "promised_completion_date", "requiredCompletionDate", "required_completion_date",
    "pendingDeadlineExtension", "pending_deadline_extension", "pendingLeaderIntervention", "pending_leader_intervention",
    "pending_deadline_extension_id", "pending_leader_intervention_id",
    "workflow_withdrawal", "workflowWithdrawal", "withdrawal",
    "acceptanceState", "acceptance_state", "acceptedAt", "accepted_at",
    "acceptedByUserId", "accepted_by_user_id", "acceptedByName", "accepted_by_name",
    "scheduleState", "schedule_state",
    "status",
    "workflowStage",
    "workflow_stage",
    "workflowState",
    "workflow_state",
    "pendingAction",
    "pending_action",
    "pendingAbandonRequest",
    "pendingAbortRequest",
    "pending_abandon_request",
    "pending_abort_request",
})
TASK_ATTACHMENT_MIME_TYPES = {
    ".jpg": frozenset({"image/jpeg"}),
    ".jpeg": frozenset({"image/jpeg"}),
    ".png": frozenset({"image/png"}),
    ".gif": frozenset({"image/gif"}),
    ".webp": frozenset({"image/webp"}),
    ".heic": frozenset({"image/heic", "image/heif"}),
    ".heif": frozenset({"image/heic", "image/heif"}),
    ".mp4": frozenset({"video/mp4"}),
    ".mov": frozenset({"video/quicktime", "video/mp4"}),
    ".webm": frozenset({"video/webm"}),
    ".pdf": frozenset({"application/pdf"}),
    ".doc": frozenset({"application/msword"}),
    ".docx": frozenset({
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }),
    ".xls": frozenset({"application/vnd.ms-excel"}),
    ".xlsx": frozenset({
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }),
    ".ppt": frozenset({"application/vnd.ms-powerpoint"}),
    ".pptx": frozenset({
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }),
    ".txt": frozenset({"text/plain"}),
    ".csv": frozenset({
        "text/csv",
        "application/csv",
        "application/vnd.ms-excel",
    }),
    ".zip": frozenset({"application/zip", "application/x-zip-compressed"}),
}


def _ordered_projection_scopes(scopes: Iterable[str]) -> list[str]:
    values = set(scopes)
    return [scope for scope in PROJECTION_SCOPE_ORDER if scope in values]


def _error(message: str, *, status: int, code: str, **extra) -> JsonResponse:
    payload = {"ok": False, "error": message, "code": code}
    payload.update(extra)
    return JsonResponse(payload, status=status)


def _body(request) -> dict | None:
    try:
        return read_object(request)
    except ValueError:
        return None


def _normalize_task_detail(value) -> tuple[str, str]:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise TaskDomainError(
            "任务详情格式无效",
            code="INVALID_TASK_DETAIL",
        )
    try:
        return sanitize_task_detail_html(value)
    except ValueError as exc:
        raise TaskDomainError(str(exc), code="INVALID_TASK_DETAIL") from exc


def _normalize_start_date(value):
    return normalize_task_date(
        value,
        label="开始日期",
        code="INVALID_START_DATE",
    )


def _normalize_estimated_completion_date(value):
    return normalize_task_date(
        value,
        label="预计完成日期",
        code="INVALID_ESTIMATED_COMPLETION_DATE",
    )


def _normalize_task_process_content(value, *, allow_empty: bool = False) -> tuple[str, str]:
    if value is None and allow_empty:
        value = ""
    if not isinstance(value, str):
        raise TaskDomainError(
            "请填写处理说明",
            code="INVALID_PROCESS_CONTENT",
        )
    try:
        content_html, content_text = sanitize_task_detail_html(value)
    except ValueError as exc:
        raise TaskDomainError(
            str(exc).replace("任务详情", "处理说明"),
            code="INVALID_PROCESS_CONTENT",
        ) from exc
    if not content_text and not allow_empty:
        raise TaskDomainError(
            "请填写处理说明",
            code="INVALID_PROCESS_CONTENT",
        )
    return content_html, content_text


def _task_workflow_state(task: TaskItem, *, workflow_stage=None) -> str:
    if task.record_origin == "external":
        binding = getattr(task, "external_binding", None)
        return binding.source_status if binding else ""
    stage = task.workflow_stage if workflow_stage is None else workflow_stage
    from .task_deadline_workflow import has_pending_intervention, INTERVENTION_STATE
    if has_pending_intervention(task, workflow_stage=stage):
        return INTERVENTION_STATE
    if stage == TaskItem.WORKFLOW_STAGE_PROCESSING:
        from .task_acceptance import acceptance_state, schedule_state
        state = acceptance_state(task)
        return state if state in {"unassigned", "pending_acceptance"} else schedule_state(task)
    return stage


def _task_workflow_state_label(value: str) -> str:
    if value in {"unassigned", "pending_acceptance"}:
        return {"unassigned": "未分配", "pending_acceptance": "待接收"}[value]
    return {
        "not_started": "待开始",
        "leader_intervention": "领导介入",
        "archived": "已归档",
        **dict(TaskItem.WORKFLOW_STAGE_CHOICES),
        # Historical process records may still carry the former value.
        "completion_pending": "待确认",
        "pending_abandon": "待确认",
    }.get(value, value)


def _task_completion_requires_review(
    task: TaskItem,
    *,
    assignees: list[dict] | None = None,
) -> bool:
    if not task.completion_confirmation_required:
        return False

    # Receiver completion follows the parties' review agreement. Authorized
    # direct completion is a separate command and never calls this helper.
    if task.origin_scope == TaskItem.ORIGIN_DEPARTMENT:
        return True
    initiator_id = identity(task.created_by_user_id) or identity(task.origin_user_id)
    task_assignees = assignees if assignees is not None else _task_assignee_items(task)
    assignee_id = identity(task_assignees[0].get("userId")) if task_assignees else ""
    return not initiator_id or not assignee_id or initiator_id != assignee_id


def _available_task_process_actions(
    task: TaskItem,
    request,
    *,
    projection_only: bool = False,
) -> list[str]:
    if projection_only or task.is_deleted or not task.is_task or not request_user_id(request):
        return []
    from .task_workflow_policy import process_actions
    from .task_deadline_workflow import available_actions
    return [action for action in process_actions(task, request)
        if _task_process_action_authorized(task, request, action)] + available_actions(task, request)


def _task_process_action_authorized(task: TaskItem, request, action: str) -> bool:
    from .task_workflow_policy import action_authorized
    return action_authorized(task, request, action)


def _serialize_task_process_record(record: TaskProcessRecord) -> dict:
    stage_labels = dict(TaskProcessRecord.WORKFLOW_STAGE_HISTORY_CHOICES)

    def compact_state(value: str) -> str:
        return (
            TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION
            if value in {"completion_pending", "pending_abandon"}
            else value
        )

    from_state = compact_state(record.from_stage)
    to_state = compact_state(record.to_stage)
    if record.action == TaskProcessRecord.ACTION_ACCEPTED:
        # Older accepted records belonged to the retired start-work action.
        # Preserve their historical display; only new records name acceptance.
        from_state = "pending_acceptance" if record.from_stage == "pending_acceptance" else "not_started"
        to_state = record.to_stage if record.from_stage == "pending_acceptance" else TaskItem.WORKFLOW_STAGE_PROCESSING
    elif record.action == TaskProcessRecord.ACTION_CREATED and record.to_stage == "pending_confirmation":
        # This can only be a record written by the retired acceptance flow.
        from_state = "not_started"
        to_state = "not_started"
    elif record.action in {
        TaskProcessRecord.ACTION_ABORT_APPROVED,
        TaskProcessRecord.ACTION_ABORT_REJECTED,
    } and record.from_stage != "leader_intervention":
        from_state = TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION
    elif record.action == TaskProcessRecord.ACTION_ABORT_REQUESTED and record.to_stage != "leader_intervention":
        to_state = TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION
    return {
        "id": str(record.pk),
        "taskId": str(record.task_id),
        "action": record.action,
        "actionLabel": record.get_action_display(),
        "fromStage": record.from_stage,
        "fromStageLabel": stage_labels.get(record.from_stage, _task_workflow_state_label(record.from_stage)),
        "toStage": record.to_stage,
        "toStageLabel": stage_labels.get(record.to_stage, _task_workflow_state_label(record.to_stage)),
        "fromState": from_state,
        "fromStateLabel": _task_workflow_state_label(from_state),
        "toState": to_state,
        "toStateLabel": _task_workflow_state_label(to_state),
        "contentHtml": record.content_html,
        "contentText": record.content_text,
        "userId": record.user_id,
        "userName": record.user_name or record.user_id,
        "actorUserId": record.actor_user_id,
        "actorName": record.actor_name or record.actor_user_id,
        "taskVersion": record.task_version,
        "createdAt": record.created_at.isoformat() if record.created_at else "",
    }


def _serialize_pending_abandon_request(task: TaskItem) -> dict | None:
    if not task.pending_abandon_record_id:
        return None
    try:
        record = task.pending_abandon_record
    except TaskProcessRecord.DoesNotExist:
        return None
    if record is None or record.task_id != task.pk:
        return None
    return {
        "id": str(record.pk),
        "fromStage": record.from_stage,
        "requestedByUserId": record.user_id,
        "requestedByName": record.user_name or record.user_id,
        "actorUserId": record.actor_user_id,
        "actorName": record.actor_name or record.actor_user_id,
        "reasonHtml": record.content_html,
        "reasonText": record.content_text,
        "requestedAt": record.created_at.isoformat() if record.created_at else "",
    }


def _create_task_process_record(
    task: TaskItem,
    request,
    *,
    action: str,
    from_stage: str,
    to_stage: str,
    content_html: str = "",
    content_text: str = "",
    task_version: int | None = None,
) -> TaskProcessRecord:
    if action == TaskProcessRecord.ACTION_CREATED:
        # All creation entrances snapshot the effective state at this instant,
        # including unassigned/pending acceptance and future or absent starts.
        from_stage = to_stage = _task_workflow_state(task)
    reporting_department_id = ""
    if action == TaskProcessRecord.ACTION_PROGRESS and task.assignee_department_id:
        from .task_permissions import can_accept_task
        if can_accept_task(request, task):
            reporting_department_id = str(task.assignee_department_id)
    return TaskProcessRecord.objects.create(
        task=task,
        action=action,
        from_stage=from_stage,
        to_stage=to_stage,
        content_html=content_html,
        content_text=content_text,
        user_id=request_user_id(request),
        user_name=request_user_name(request),
        actor_user_id=request_actor_id(request),
        actor_name=request_actor_name(request),
        reporting_department_id=reporting_department_id,
        task_version=task.version if task_version is None else task_version,
    )


def _domain_error(exc: TaskDomainError) -> JsonResponse:
    return _error(exc.message, status=exc.status, code=exc.code)


def _org_error(exc: AuthOrgClientError) -> JsonResponse:
    return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")


def _clear_task_permission_caches(request) -> None:
    """Drop request-local authorization data after directory materialization."""
    for name in (
        "_task_active_department_directory",
        "_task_usage_state",
        "_task_assignment_display_ids",
        "_task_department_tree_levels",
        "_task_department_business_levels",
        "_task_company_tree_level",
        "_task_category_parent_links",
        "_task_direct_permissions_cache",
        "_task_node_permission_sources_cache",
        "_task_permission_categories_by_id",
        "_task_permission_category_context_complete",
        "_task_permission_complete_task_ids",
        "_task_permission_context_complete",
        "_task_permission_department_ids",
        "_task_department_scope_ids",
        "_task_permission_loaded_category_namespaces",
        "_task_permission_loaded_namespaces",
        "_task_permission_nodes_by_id",
        "_task_permission_nodes_by_task",
        "_task_personal_view_id_cache",
        "_task_view_access_cache",
        "_task_tree_manage_cache",
        "_task_dated_position_ids",
        "_task_dated_position_loaded",
    ):
        if hasattr(request, name):
            delattr(request, name)


def _org_snapshot(request, *, required=False, sync_departments=True, scope_employees=True):
    # Business pickers use eligible people; ACL editors must retain the full
    # canonical directory even when a grantee currently cannot use this app.
    from .department_usage import eligible_employees, scope_state
    departments, employees, revision = _unscoped_org_snapshot(
        request, required=required, sync_departments=sync_departments,
    )
    if scope_employees:
        employees = eligible_employees(departments, employees, scope_state())
        employees = _include_trusted_current_user(request, list(employees))
    return departments, employees, revision


def _unscoped_org_snapshot(
    request,
    *,
    required: bool = False,
    sync_departments: bool = True,
) -> tuple[list[dict], list[dict], int]:
    injected = getattr(request, "task_org_snapshot", None)
    from .department_usage import scope_state
    state = scope_state()
    if state and state.key == "custom-departments":
        from .custom_departments import fresh_directory
        prepared = getattr(request, "_task_prepared_org_snapshot", None)
        if prepared is not None:
            return prepared
        try:
            raw = injected or getattr(request, "_task_usage_org_snapshot", None) or get_auth_organization_snapshot()
            request._task_raw_auth_org_snapshot = raw
            result = fresh_directory(state, raw, sync=sync_departments)
            if sync_departments:
                request._task_prepared_org_snapshot = result
                request._task_custom_revision = state.revision
            return result
        except AuthOrgClientError:
            if required:
                raise
            return [], [], 0
    if isinstance(injected, (tuple, list)) and len(injected) >= 3:
        request._task_raw_auth_org_snapshot = tuple(injected[:3])
        departments, employees, revision = injected[:3]
        employees = _include_trusted_current_user(request, list(employees or []))
        if sync_departments:
            result = sync_auth_departments(
                departments,
                org_revision=revision,
                employees=employees,
            )
            if result.changed:
                _clear_task_permission_caches(request)
        return list(departments or []), employees, int(revision or 0)
    prepared = getattr(request, "_task_prepared_org_snapshot", None)
    if prepared is not None:
        return prepared
    try:
        departments, employees, revision = getattr(request, "_task_usage_org_snapshot", None) or get_auth_organization_snapshot()
        request._task_raw_auth_org_snapshot = (departments, employees, int(revision or 0))
        employees = _include_trusted_current_user(request, employees)
        if not sync_departments:
            return departments, employees, int(revision or 0)
        stale_snapshot_error = None
        for attempt in range(3):
            if attempt:
                departments, employees, revision = get_auth_organization_snapshot()
                request._task_raw_auth_org_snapshot = (departments, employees, int(revision or 0))
                employees = _include_trusted_current_user(request, employees)
            try:
                result = sync_auth_departments(
                    departments,
                    org_revision=revision,
                    employees=employees,
                )
            except StaleDepartmentDirectorySnapshot as exc:
                stale_snapshot_error = exc
                continue
            if result.changed:
                _clear_task_permission_caches(request)
            request._task_prepared_org_snapshot = (departments, employees, int(revision or 0))
            return departments, employees, int(revision or 0)
        raise AuthOrgClientError(
            "读取启用部门时组织版本持续变化，请稍后重试",
            503,
        ) from stale_snapshot_error
    except AuthOrgClientError:
        if required:
            raise
        return [], [], 0


def _refresh_org_snapshot(
    request,
    expected_revision: int,
    *,
    required: bool = False,
    scope_employees: bool = True,
) -> tuple[list[dict], list[dict], int]:
    """Revalidate Auth's revision after acquiring the domain lock.

    The first snapshot is necessarily a preflight read.  A request can wait
    for the workspace row lock long enough for an employee or department to
    change in Auth. Read only the current revision at the commit boundary;
    unchanged revisions can reuse the prepared rows. Reject changed revisions.
    """
    prepared = getattr(request, "_task_prepared_org_snapshot", None)
    if prepared is not None:
        departments, employees, _ = prepared
        revision = get_auth_organization_revision()
    else:
        departments, employees, revision = _org_snapshot(
            request, required=required, sync_departments=False, scope_employees=False,
        )
    # ``0`` is a valid initial Auth revision.  Comparing by truthiness would
    # allow a request that read revision 0 to commit against a newly-created
    # revision, which is exactly the stale-snapshot race this second read is
    # meant to close.
    if str(expected_revision) != str(revision):
        raise TaskDomainError(
            "组织架构已发生变化，请刷新后重试",
            code="ORG_REVISION_CONFLICT",
            status=409,
        )
    from .department_usage import eligible_employees, scope_state, user_is_covered
    usage_state = scope_state()
    if usage_state and usage_state.key == "custom-departments" and getattr(request, "_task_custom_revision", usage_state.revision) != usage_state.revision:
        raise TaskDomainError("任务部门已更新，请刷新后重试", code="REVISION_CONFLICT", status=409)
    if usage_state is not None and not is_company_admin(request) and not user_is_covered(
        request_user_id(request), departments, employees, usage_state,
    ):
        raise TaskDomainError("当前人员已不在任务系统启用范围内", code="TASK_USAGE_SCOPE_DENIED", status=403)
    if scope_employees:
        employees = eligible_employees(departments, employees, usage_state)
    return departments, _include_trusted_current_user(request, list(employees)), revision


def _include_trusted_current_user(request, employees: list[dict]) -> list[dict]:
    user_id = request_user_id(request)
    if not user_id or not is_company_admin(request):
        return employees
    known = {
        str(row.get("userId") or row.get("user_id") or row.get("id") or "").strip()
        for row in employees
        if isinstance(row, dict)
    }
    if user_id not in known:
        employees.append({
            "userId": user_id,
            "name": request_user_name(request),
            "rawName": request_user_name(request),
            "status": "active",
            "accountStatus": "enabled",
            "departments": [],
        })
    return employees


def _require_company_admin(request, workspace=None) -> JsonResponse | None:
    if is_company_admin(request, workspace):
        return None
    return _error("只有任务系统管理员可以执行此操作", status=403, code="COMPANY_ADMIN_REQUIRED")


def _require_workspace_owner(workspace) -> JsonResponse | None:
    """Require the company owner to initialize the task workspace first.

    App-level administrators may be delegated before the workspace has been
    initialized. They can inspect configuration, but must not become the
    owner implicitly through the first root tag they create.
    """
    if str(getattr(workspace, "owner_user_id", "") or "").strip():
        return None
    return _error(
        "请先由公司负责人打开任务系统完成初始化",
        status=409,
        code="WORKSPACE_OWNER_REQUIRED",
    )


def _require_task_viewer(
    request,
    task: TaskItem,
    workspace=None,
    *,
    allow_department_projection: bool = True,
) -> None:
    # Parent selectors are populated from the workspace projection.  A
    # department member may therefore choose a shared company/department
    # parent even when the task was addressed to a colleague; personal tasks
    # still require direct visibility through the projection helper.
    visible = can_view_task(request, task, workspace)
    if allow_department_projection and not visible:
        visible = can_view_task_in_projection(request, task, workspace)
    if not visible:
        raise TaskDomainError("无权查看此任务", code="TASK_FORBIDDEN", status=403)


def _parse_optional_id(value, *, field: str) -> int | None:
    if value in (None, "", False):
        return None
    # JSON numbers may arrive as floats.  ``int(1.9)`` silently truncates and
    # could redirect a write to a different task/department/tag, so accept
    # only integral values and decimal-free integer strings.
    if isinstance(value, bool):
        raise TaskDomainError(f"{field}格式错误", code="INVALID_REQUEST")
    if isinstance(value, float):
        if not value.is_integer():
            raise TaskDomainError(f"{field}格式错误", code="INVALID_REQUEST")
        value = int(value)
    elif isinstance(value, str):
        normalized = value.strip()
        if not re.fullmatch(r"[+-]?\d+", normalized):
            raise TaskDomainError(f"{field}格式错误", code="INVALID_REQUEST")
        value = normalized
    try:
        return int(value)
    except (TypeError, ValueError):
        raise TaskDomainError(f"{field}格式错误", code="INVALID_REQUEST") from None


def _payload_value(payload: dict, *keys: str):
    for key in keys:
        if key in payload:
            return payload.get(key), True
    return None, False


def _strict_boolean_flag(
    payload: dict,
    *keys: str,
    field: str,
    default: bool = False,
) -> bool:
    value, present = _payload_value(payload, *keys)
    if not present:
        return default
    if not isinstance(value, bool):
        raise TaskDomainError(
            f"{field}必须是布尔值",
            code="INVALID_REQUEST",
        )
    return value


def _normalize_tree_scope(value) -> str:
    normalized = str(value or "").strip().lower()
    aliases = {
        "company": TaskItem.ORIGIN_COMPANY,
        "公司": TaskItem.ORIGIN_COMPANY,
        "department": TaskItem.ORIGIN_DEPARTMENT,
        "dept": TaskItem.ORIGIN_DEPARTMENT,
        "部门": TaskItem.ORIGIN_DEPARTMENT,
        "应用部门": TaskItem.ORIGIN_DEPARTMENT,
        "person": TaskItem.ORIGIN_PERSON,
        "personal": TaskItem.ORIGIN_PERSON,
        "employee": TaskItem.ORIGIN_PERSON,
        "个人": TaskItem.ORIGIN_PERSON,
    }
    scope = aliases.get(normalized)
    if not scope:
        raise TaskDomainError(
            "任务树归属必须是公司、部门或个人",
            code="INVALID_TREE_SCOPE",
        )
    return scope


def _assert_requested_tree_namespace(
    payload: dict,
    expected: tuple[str, int | None, str],
) -> None:
    raw_scope, has_scope = _payload_value(payload, "treeScope", "tree_scope")
    if has_scope and _normalize_tree_scope(raw_scope) != expected[0]:
        raise TaskDomainError(
            "目标节点不属于请求指定的任务树",
            code="TREE_SCOPE_MISMATCH",
        )

    raw_department_id, has_department_id = _payload_value(
        payload,
        "treeDepartmentId",
        "tree_department_id",
    )
    if has_department_id:
        department_id = _parse_optional_id(raw_department_id, field="任务树部门ID")
        if department_id != expected[1]:
            raise TaskDomainError(
                "目标节点不属于请求指定的任务树",
                code="TREE_SCOPE_MISMATCH",
            )

    raw_user_id, has_user_id = _payload_value(
        payload,
        "treeUserId",
        "tree_user_id",
    )
    if has_user_id and identity(raw_user_id) != expected[2]:
        raise TaskDomainError(
            "目标节点不属于请求指定的任务树",
            code="TREE_SCOPE_MISMATCH",
        )
    raw_view_id, has_view_id = _payload_value(payload, "treeViewId", "tree_view_id")
    if has_view_id and _parse_optional_id(raw_view_id, field="视图ID") != expected[3]:
        raise TaskDomainError("目标节点不属于请求指定的视图", code="TREE_SCOPE_MISMATCH")


def _authorize_tree_root(
    request,
    namespace: tuple[str, int | None, str],
    workspace,
    *,
    for_update: bool = False,
) -> TaskDepartment | None:
    scope, department_id, user_id, view_id = namespace
    if view_id is not None and not TaskUserView.objects.filter(
        pk=view_id, owner_user_id=user_id, key__in=["", "memo"], is_deleted=False,
    ).exists():
        raise TaskDomainError("无权操作该视图", code="VIEW_FORBIDDEN", status=403)
    if view_id is not None and user_view_permission_level(request, view_id) != "manage":
        raise TaskDomainError("没有该视图的管理权限", code="VIEW_FORBIDDEN", status=403)
    if scope == TaskItem.ORIGIN_PERSON and view_id is None and TaskUserView.objects.filter(
        owner_user_id=user_id, key="personal", is_deleted=True,
    ).exists():
        raise TaskDomainError("视图已删除", code="VIEW_FORBIDDEN", status=403)
    if scope == TaskItem.ORIGIN_COMPANY:
        if company_tree_permission_level(request, workspace) != "manage":
            raise TaskDomainError(
                "没有在公司根节点新增内容的权限",
                code="TREE_ROOT_FORBIDDEN",
                status=403,
            )
        return None
    if scope == TaskItem.ORIGIN_DEPARTMENT:
        queryset = placement_departments()
        if for_update:
            queryset = queryset.select_for_update()
        try:
            department = queryset.get(pk=department_id)
        except TaskDepartment.DoesNotExist:
            raise TaskDomainError(
                "任务树所属部门不存在或已停用",
                code="TREE_DEPARTMENT_NOT_FOUND",
                status=404,
            ) from None
        if not can_send_from_department(request, department, workspace):
            raise TaskDomainError(
                "没有在该部门根节点新增内容的权限",
                code="TREE_ROOT_FORBIDDEN",
                status=403,
            )
        return department
    if scope == TaskItem.ORIGIN_PERSON:
        if (
            view_id is None
            and not is_company_admin(request, workspace)
            and (
                not request_user_id(request)
                or (user_id != request_user_id(request) and not can_manage_task_tree_namespace(
                    request, namespace, workspace,
                ))
            )
        ):
            raise TaskDomainError(
                "只能在自己的个人根节点新增内容",
                code="TREE_ROOT_FORBIDDEN",
                status=403,
            )
        return None
    raise TaskDomainError("任务树归属无效", code="INVALID_TREE_SCOPE")


def _require_selectable_department_namespace(
    namespace: tuple[str, int | None, str],
) -> None:
    scope, department_id, _user_id, _view_id = namespace
    if scope != TaskItem.ORIGIN_DEPARTMENT:
        return
    if department_id is None or not placement_departments().filter(
        pk=department_id,
    ).exists():
        raise TaskDomainError(
            "目标部门不在任务系统启用或合并范围内，不能用于新的任务位置",
            code="TREE_DEPARTMENT_NOT_SELECTABLE",
            status=409,
        )


def _root_tree_namespace(
    payload: dict,
    request,
    workspace,
    *,
    fallback: tuple[str, int | None, str],
    for_update: bool = False,
) -> tuple[str, int | None, str]:
    raw_scope, has_scope = _payload_value(payload, "treeScope", "tree_scope")
    scope = _normalize_tree_scope(raw_scope) if has_scope else fallback[0]

    raw_department_id, has_department_id = _payload_value(
        payload,
        "treeDepartmentId",
        "tree_department_id",
    )
    department_id = (
        _parse_optional_id(raw_department_id, field="任务树部门ID")
        if has_department_id
        else (fallback[1] if scope == fallback[0] else None)
    )
    raw_user_id, has_user_id = _payload_value(
        payload,
        "treeUserId",
        "tree_user_id",
    )
    if scope == TaskItem.ORIGIN_PERSON:
        user_id = identity(raw_user_id) if has_user_id else request_user_id(request)
    else:
        user_id = identity(raw_user_id) if has_user_id else ""

    raw_view_id, has_view_id = _payload_value(payload, "treeViewId", "tree_view_id")
    view_id = _parse_optional_id(raw_view_id, field="视图ID") if has_view_id else (
        fallback[3] if len(fallback) > 3 and scope == fallback[0] else None
    )
    namespace = tree_namespace(scope, department_id, user_id, view_id, strict=True)
    _authorize_tree_root(
        request,
        namespace,
        workspace,
        for_update=for_update,
    )
    return namespace


def _resolve_new_tree_namespace(
    payload: dict,
    request,
    workspace,
    *,
    parent: TaskItem | None = None,
    category: TaskCategory | None = None,
    fallback: tuple[str, int | None, str],
    for_update: bool = False,
) -> tuple[str, int | None, str]:
    parent_namespace = task_tree_namespace(parent) if parent is not None else None
    category_namespace = (
        category_tree_namespace(category) if category is not None else None
    )
    if parent is not None and parent_namespace is None:
        raise TaskDomainError("上级任务的任务树归属无效", code="INVALID_TREE_SCOPE")
    if category is not None and category_namespace is None:
        raise TaskDomainError("目标标签的任务树归属无效", code="INVALID_TREE_SCOPE")
    if (
        parent_namespace is not None
        and category_namespace is not None
        and parent_namespace != category_namespace
    ):
        raise TaskDomainError(
            "上级任务和标签不属于同一任务树",
            code="TREE_SCOPE_MISMATCH",
        )
    inherited = parent_namespace or category_namespace
    if inherited is not None:
        _assert_requested_tree_namespace(payload, inherited)
        _require_selectable_department_namespace(inherited)
        return inherited
    return _root_tree_namespace(
        payload,
        request,
        workspace,
        fallback=fallback,
        for_update=for_update,
    )


def _resolve_new_category_tree_namespace(
    payload: dict,
    request,
    workspace,
    *,
    parent: TaskCategory | None,
    parent_node: TaskTreeNode | None = None,
    for_update: bool = False,
) -> tuple[str, int | None, str]:
    if parent is not None and parent_node is not None:
        raise TaskDomainError("标签节点只能有一个上级", code="INVALID_CATEGORY_PARENT")
    if parent is not None:
        namespace = category_tree_namespace(parent)
        if namespace is None:
            raise TaskDomainError("父标签的任务树归属无效", code="INVALID_TREE_SCOPE")
        _assert_requested_tree_namespace(payload, namespace)
        _require_selectable_department_namespace(namespace)
        return namespace
    if parent_node is not None:
        namespace = task_node_tree_namespace(parent_node)
        if namespace is None:
            raise TaskDomainError("父任务节点的任务树归属无效", code="INVALID_TREE_SCOPE")
        _assert_requested_tree_namespace(payload, namespace)
        _require_selectable_department_namespace(namespace)
        return namespace
    return _root_tree_namespace(
        payload,
        request,
        workspace,
        fallback=(TaskCategory.TREE_COMPANY, None, ""),
        for_update=for_update,
    )


def _canonical_employee_map(employees: Iterable[dict]) -> dict[str, str]:
    result: dict[str, str] = {}
    for employee in employees:
        if not isinstance(employee, dict):
            continue
        user_id = identity(employee.get("userId") or employee.get("user_id") or employee.get("id"))
        status = str(employee.get("status") or "").strip().lower()
        account_status = str(employee.get("accountStatus") or employee.get("account_status") or "").strip().lower()
        if user_id and status in {"active", "在职"} and account_status in {"enabled", "启用"}:
            result[user_id] = str(employee.get("name") or employee.get("rawName") or user_id).strip() or user_id
    return result


def _department_members(department: TaskDepartment) -> list[dict]:
    rows = list(department.members.all())
    return [
        {"id": row.user_id, "userId": row.user_id, "name": row.user_name or row.user_id, "role": row.role}
        for row in rows
    ]


def _serialize_department(department: TaskDepartment, *, children: list[dict] | None = None) -> dict:
    members = _department_members(department)
    managers = [row for row in members if row["role"] == "主管"]
    return {
        "id": str(department.pk),
        "authDepartmentId": (
            str(department.auth_department_id)
            if department.auth_department_id is not None
            else ""
        ),
        "directorySource": department.directory_source,
        "isSelectable": department.is_selectable,
        "name": department.name,
        "pinyin": getattr(department, "directory_pinyin", ""),
        "pinyinInitials": getattr(department, "directory_pinyin_initials", ""),
        "parentId": str(department.parent_id) if department.parent_id and department.directory_source != "custom" else "",
        "managerUserId": department.manager_user_id,
        "managerUserIds": [row["userId"] for row in managers],
        "managerName": department.manager_name,
        "managers": managers,
        "sortOrder": department.sort_order,
        "isActive": department.is_active,
        "members": members,
        "children": children if children is not None else [],
    }


def _department_order_key(department: TaskDepartment) -> tuple:
    return (
        department.sort_order,
        department.name.casefold(),
        str(department.auth_department_id or ""),
        department.pk,
    )


def _ordered_departments(departments: Iterable[TaskDepartment]) -> list[TaskDepartment]:
    return sorted(departments, key=_department_order_key)


def _department_search_metadata(departments, auth_departments):
    names = {str(row.get("deptId")): row for row in auth_departments if isinstance(row, dict)}
    for department in departments:
        source = names.get(str(department.pk if department.directory_source == "custom" else department.auth_department_id), {})
        department.directory_pinyin = source.get("pinyin", "")
        department.directory_pinyin_initials = source.get("pinyinInitials", "")


def _department_tree(departments: Iterable[TaskDepartment], *, usage_scope=True, employees=None) -> list[dict]:
    rows = list(departments)
    by_id = {int(row.pk): row for row in rows}
    children: dict[int | None, list[TaskDepartment]] = defaultdict(list)
    for row in rows:
        parent_id = int(row.parent_id) if row.parent_id in by_id and row.directory_source != "custom" else None
        children[parent_id].append(row)

    def build(parent_id: int | None, path: set[int] | None = None) -> list[dict]:
        path = set(path or ())
        return [
            _serialize_department(
                row,
                children=[] if int(row.pk) in path else build(int(row.pk), path | {int(row.pk)}),
            )
            for row in _ordered_departments(children.get(parent_id, []))
        ]

    tree = build(None)
    if usage_scope:
        from .department_usage import project_department_tree
        tree = project_department_tree(tree, employees=employees)
    return tree


def _department_items(departments, *, employees=None):
    result = []
    def visit(rows):
        for row in rows:
            result.append({**row, "children": []})
            visit(row["children"])
    visit(_department_tree(departments, employees=employees))
    return result


def _tag_permissions(tag: TaskTag) -> list[dict]:
    return [
        {
            "id": permission.pk,
            "scopeType": permission.scope_type,
            "type": permission.scope_type,
            "targetId": permission.target_id,
            "targetName": permission.target_name or permission.target_id,
            "direct": True,
        }
        for permission in tag.permissions.all()
    ]


def _effective_tag_managers(tag: TaskTag) -> list[dict]:
    result: dict[tuple[str, str], dict] = {}
    for node_index, node in enumerate(tag_chain(tag)):
        owner_id = identity(node.owner_user_id)
        if owner_id:
            # Owners inherit management over every descendant.  ``setdefault``
            # keeps the nearest declaration as the source when an owner ID is
            # repeated on multiple nodes in a legacy tree.
            result.setdefault(("employee", owner_id), {
                "scopeType": "employee",
                "targetId": owner_id,
                "targetName": node.owner_name or owner_id,
                "inherited": node_index > 0,
                "sourceTagId": str(node.pk),
                "owner": True,
            })
        for permission in node.permissions.all():
            key = (permission.scope_type, permission.target_id)
            result.setdefault(key, {
                "scopeType": permission.scope_type,
                "targetId": permission.target_id,
                "targetName": permission.target_name or permission.target_id,
                "inherited": node_index > 0,
                "sourceTagId": str(node.pk),
                "owner": False,
            })
    return sorted(result.values(), key=lambda item: (item["scopeType"], item["targetName"], item["targetId"]))


def _serialize_tag(
    tag: TaskTag,
    *,
    children: list[dict] | None = None,
    include_acl: bool = True,
    can_manage: bool | None = None,
) -> dict:
    # ACL target IDs/names are administrative data.  Keep the fields stable
    # for existing clients, but redact their values unless the caller is a
    # company administrator.  Tag names and hierarchy remain visible so
    # ordinary members can still select a label on a task.
    return {
        "id": str(tag.pk),
        "name": tag.name,
        "parentId": str(tag.parent_id) if tag.parent_id else "",
        # Tag names and hierarchy are safe for ordinary members to consume,
        # but owner/ACL identities are administrative data.  Returning the
        # owner fields while setting ``aclVisible`` to false would let clients
        # reconstruct the root tag's implicit administrator even though the
        # explicit permissions/managers arrays were redacted.
        "ownerUserId": tag.owner_user_id if include_acl else "",
        "ownerName": tag.owner_name if include_acl else "",
        "isActive": tag.is_active,
        "permissions": _tag_permissions(tag) if include_acl else [],
        "managers": _effective_tag_managers(tag) if include_acl else [],
        "aclVisible": bool(include_acl),
        "canManage": bool(include_acl) if can_manage is None else bool(can_manage),
        "children": children if children is not None else [],
    }


def _tag_tree(
    tags: Iterable[TaskTag],
    *,
    include_acl: bool = True,
    request=None,
    workspace=None,
) -> list[dict]:
    rows = list(tags)
    by_id = {int(tag.pk): tag for tag in rows}
    children: dict[int | None, list[TaskTag]] = defaultdict(list)
    for tag in rows:
        parent_id = int(tag.parent_id) if tag.parent_id in by_id else None
        children[parent_id].append(tag)

    def build(parent_id: int | None, path: set[int] | None = None) -> list[dict]:
        path = set(path or ())
        return [
            _serialize_tag(
                tag,
                children=[] if int(tag.pk) in path else build(int(tag.pk), path | {int(tag.pk)}),
                include_acl=include_acl,
                can_manage=(
                    can_manage_tag(request, tag, workspace)
                    if request is not None
                    else include_acl
                ),
            )
            for tag in sorted(children.get(parent_id, []), key=lambda item: (item.name, item.pk))
        ]

    return build(None)


def _serialize_todo_category(category: TaskTodoCategory) -> dict:
    return todo_timeline.category_payload(category)


def _todo_response_version(request, timeline_version):
    """Do not disclose formerly visible task IDs through private label parents."""
    parent_ids = todo_timeline.version_task_ids(timeline_version)
    if not parent_ids:
        return timeline_version
    workspace_obj = get_or_create_workspace(request)
    visible = [task for task in _task_queryset().filter(pk__in=parent_ids)
               if can_view_task(request, task, workspace_obj)]
    # Shared-tree context stays available for passive carry. Membership selects
    # active seeds, not which authorized descendants survive a save response.
    dated_ids = {task.pk for task in visible}
    result = todo_timeline.visible_version(timeline_version, dated_ids)
    if timeline_version.get("effectiveDate") and not timeline_version.get("dailyArrangement"):
        # A dated response must not erase authorized collection-only positions
        # in another pane or after a private-label edit.
        result["personalCollectionVersion"] = todo_timeline.visible_version(
            timeline_version, {task.pk for task in visible})
    return result


def _todo_category_from_state(categories, category_id: int):
    """Resolve only within the owner's already selected and locked structure."""
    category = next((item for item in categories if item.pk == category_id), None)
    if category is None:
        raise TaskDomainError(
            "时间图标签不存在或已删除",
            code="TODO_CATEGORY_NOT_FOUND",
            status=404,
        )
    return category


def _serialize_category(
    category: TaskCategory,
    request,
    workspace=None,
    *,
    children: list[dict] | None = None,
    visible_category_ids: set[int] | None = None,
    visible_node_ids: set[int] | None = None,
    direct_view_scopes: set[str] | None = None,
    ancestor_view_scopes: set[str] | None = None,
    structural_read_only: bool = False,
) -> dict:
    level = category_permission_level(request, category, workspace)
    direct_scopes = set(direct_view_scopes or ())
    ancestor_scopes = set(ancestor_view_scopes or ()) - direct_scopes
    projection_scopes = direct_scopes | ancestor_scopes
    projection_only = bool(projection_scopes) and not direct_scopes
    can_manage = (
        level == TaskCategoryPermission.LEVEL_MANAGE
        and not projection_only
    )
    namespace = category_tree_namespace(category)
    has_category_parent = bool(
        category.parent_id
        and category_tree_namespace(category.parent) == namespace
    )
    has_node_parent = bool(
        category.parent_node_id
        and category.parent_node is not None
        and task_node_tree_namespace(category.parent_node) == namespace
    )
    has_parent = has_category_parent or has_node_parent
    if has_category_parent and visible_category_ids is not None:
        category_parent_visible = bool(
            has_category_parent
            and int(category.parent_id) in visible_category_ids
        )
    elif has_category_parent:
        category_parent_visible = can_view_category(request, category.parent, workspace)
    else:
        category_parent_visible = False
    if has_node_parent and visible_node_ids is not None:
        node_parent_visible = int(category.parent_node_id) in visible_node_ids
    elif has_node_parent:
        node_parent_visible = can_view_task_node(
            request,
            category.parent_node,
            workspace,
        )
    else:
        node_parent_visible = False
    parent_visible = category_parent_visible or node_parent_visible
    return {
        "id": str(category.pk),
        "type": "category",
        "name": category.name,
        "title": category.name,
        "parentId": str(category.parent_id) if category_parent_visible else "",
        "parentNodeId": (
            str(category.parent_node_id) if node_parent_visible else ""
        ),
        "hasParent": has_parent,
        "parentHidden": has_parent and not parent_visible,
        "sortOrder": category.sort_order,
        "isActive": category.is_active,
        "treeScope": namespace[0] if namespace else "",
        "treeDepartmentId": (
            str(namespace[1]) if namespace and namespace[1] is not None else ""
        ),
        "treeUserId": namespace[2] if namespace else "",
        "treeViewId": str(namespace[3]) if namespace and namespace[3] is not None else "",
        "projectionRootId": projection_root_id(namespace[0]) if namespace else "",
        "canView": bool(level) or bool(projection_scopes),
        "canManage": can_manage,
        "viewScopes": _ordered_projection_scopes(projection_scopes),
        "directViewScopes": _ordered_projection_scopes(direct_scopes),
        "ancestorViewScopes": _ordered_projection_scopes(ancestor_scopes),
        "projectionRole": "context" if projection_only else "direct",
        "isProjectionAncestor": projection_only,
        "structureOnly": projection_only or (bool(projection_scopes) and not bool(level)),
        "children": children if children is not None else [],
    }


def _category_tree(
    categories: Iterable[TaskCategory],
    request,
    workspace=None,
    *,
    visible_node_ids: set[int] | None = None,
    direct_view_scopes: dict[int, set[str]] | None = None,
    ancestor_view_scopes: dict[int, set[str]] | None = None,
) -> list[dict]:
    rows = list(categories)
    by_id = {int(category.pk): category for category in rows}
    visible_category_ids = set(by_id)
    direct_view_scopes = direct_view_scopes or {}
    ancestor_view_scopes = ancestor_view_scopes or {}
    children: dict[int | None, list[TaskCategory]] = defaultdict(list)
    for category in rows:
        parent_id = (
            int(category.parent_id)
            if (
                category.parent_id in by_id
                and category_tree_namespace(category.parent)
                == category_tree_namespace(category)
            )
            else None
        )
        children[parent_id].append(category)

    def build(parent_id: int | None, path: set[int] | None = None) -> list[dict]:
        path = set(path or ())
        return [
            _serialize_category(
                category,
                request,
                workspace,
                visible_category_ids=visible_category_ids,
                visible_node_ids=visible_node_ids,
                direct_view_scopes=direct_view_scopes.get(int(category.pk), set()),
                ancestor_view_scopes=ancestor_view_scopes.get(int(category.pk), set()),
                children=(
                    []
                    if int(category.pk) in path
                    else build(int(category.pk), path | {int(category.pk)})
                ),
            )
            for category in sorted(
                children.get(parent_id, []),
                key=lambda item: (item.sort_order, item.pk),
            )
        ]

    return build(None)


def _category_projection_for_view(
    categories: Iterable[TaskCategory],
    tasks: Iterable[TaskItem],
    nodes: Iterable[TaskTreeNode],
    *,
    task_direct_view_scopes: dict[int, set[str]],
    task_ancestor_view_scopes: dict[int, set[str]],
    node_direct_view_scopes: dict[int, set[str]],
    node_ancestor_view_scopes: dict[int, set[str]],
    view: str,
    request,
    workspace: TaskWorkspace,
    department_view_ids: set[int],
    department_id: int | None = None,
    tree_user_id: str = "",
    tree_view_id: int | None = None,
) -> tuple[list[TaskCategory], dict[int, set[str]], dict[int, set[str]]]:
    """Return the category structure needed by one task projection."""
    rows = list(categories)
    by_id = {int(category.pk): category for category in rows}
    direct_scopes: dict[int, set[str]] = defaultdict(set)
    projected_scopes: dict[int, set[str]] = defaultdict(set)

    # Categories in the node contract come only from TaskTreeNode placement.
    # TaskItem.category remains a compatibility column during the staged
    # migration and may describe an occurrence that has since moved elsewhere.
    for node in nodes:
        if (
            not node.category_id
            or int(node.category_id) not in by_id
            or task_node_tree_namespace(node)
            != category_tree_namespace(node.category)
        ):
            continue
        node_id = int(node.pk)
        node_projected = (
            node_direct_view_scopes.get(node_id, set())
            | node_ancestor_view_scopes.get(node_id, set())
        )
        projected_scopes[int(node.category_id)].update(node_projected)

    requested_scopes = {
        VIEW_COMPANY,
        VIEW_DEPARTMENT,
        "personal",
    } if view == "all" else {
        "personal" if view in {VIEW_PERSON, "personal", "employee"} else view
    }

    # The company view is the complete company classification tree the caller
    # is authorized to inspect, including empty categories.
    if VIEW_COMPANY in requested_scopes:
        for category in rows:
            namespace = category_tree_namespace(category)
            if (
                namespace is not None
                and namespace[0] == TaskCategory.TREE_COMPANY
                and can_view_category(request, category, workspace)
            ):
                direct_scopes[int(category.pk)].add(VIEW_COMPANY)
                projected_scopes[int(category.pk)].add(VIEW_COMPANY)

    if "personal" in requested_scopes:
        target_user_id = identity(tree_user_id) or request_user_id(request)
        for category in rows:
            namespace = category_tree_namespace(category)
            if namespace is None:
                continue
            if (
                namespace[0] == TaskCategory.TREE_PERSON
                and namespace[2] == target_user_id
                and namespace[3] == tree_view_id
                and can_view_category(request, category, workspace)
            ):
                direct_scopes[int(category.pk)].add("personal")
                projected_scopes[int(category.pk)].add("personal")

    if VIEW_DEPARTMENT in requested_scopes:
        target_department_ids = set(department_view_ids) | ({int(department_id)} if department_id is not None else set())
        for category in rows:
            namespace = category_tree_namespace(category)
            if namespace is None:
                continue
            is_local_department_tree = (
                namespace[0] == TaskCategory.TREE_DEPARTMENT
                and (
                    namespace[1] in target_department_ids
                    or (view == VIEW_DEPARTMENT and department_id is None)
                )
                and can_view_category(request, category, workspace)
            )
            if is_local_department_tree:
                direct_scopes[int(category.pk)].add(VIEW_DEPARTMENT)
                projected_scopes[int(category.pk)].add(VIEW_DEPARTMENT)

    for category_id, scopes in list(projected_scopes.items()):
        current = by_id.get(category_id)
        seen = {category_id}
        while current and current.parent_id:
            parent_id = int(current.parent_id)
            if parent_id in seen:
                break
            parent = by_id.get(parent_id)
            if (
                parent is None
                or category_tree_namespace(parent) != category_tree_namespace(current)
            ):
                break
            projected_scopes[parent_id].update(scopes)
            seen.add(parent_id)
            current = parent

    ancestor_scopes = {
        category_id: scopes - direct_scopes.get(category_id, set())
        for category_id, scopes in projected_scopes.items()
        if scopes - direct_scopes.get(category_id, set())
    }
    projected_rows = [
        category for category in rows
        if int(category.pk) in projected_scopes
    ]
    return projected_rows, dict(direct_scopes), ancestor_scopes


def _safe_attachment_original_name(value: str) -> str:
    normalized = str(value or "").strip().replace("\\", "/")
    name = normalized.rsplit("/", 1)[-1]
    if (
        not name
        or name in {".", ".."}
        or "\x00" in name
        or any(ord(char) < 32 or ord(char) == 127 for char in name)
        or len(name) > 255
    ):
        return ""
    return name


def _validate_task_attachment_upload(upload) -> tuple[str, str, int]:
    original_name = _safe_attachment_original_name(getattr(upload, "name", ""))
    if not original_name:
        raise TaskDomainError(
            "文件名无效或过长",
            code="INVALID_ATTACHMENT_NAME",
        )
    try:
        size = int(getattr(upload, "size", 0) or 0)
    except (TypeError, ValueError):
        size = 0
    if size <= 0:
        raise TaskDomainError("不能上传空文件", code="EMPTY_ATTACHMENT")
    if size > MAX_TASK_ATTACHMENT_SIZE:
        raise TaskDomainError(
            "单个附件不能超过20MB",
            code="ATTACHMENT_TOO_LARGE",
        )

    extension = Path(original_name).suffix.lower()
    mime_type = (
        str(getattr(upload, "content_type", "") or "")
        .lower()
        .split(";", 1)[0]
        .strip()
    )
    if not mime_type:
        mime_type = str(mimetypes.guess_type(original_name)[0] or "").lower()
    if mime_type not in TASK_ATTACHMENT_MIME_TYPES.get(extension, frozenset()):
        raise TaskDomainError(
            "仅支持图片、视频、PDF、Office文档、文本、表格和ZIP文件",
            code="ATTACHMENT_TYPE_NOT_ALLOWED",
        )
    return original_name, mime_type, size


def _attachment_uploads(request) -> list:
    uploads = []
    for key in ("file", "files", "attachment", "attachments"):
        uploads.extend(request.FILES.getlist(key))
    return uploads


def _serialize_task_attachment(
    attachment: TaskAttachment,
    *,
    can_delete: bool,
) -> dict:
    content_url = f"/api/task-management/attachments/{attachment.pk}/content"
    return {
        "id": str(attachment.pk),
        "taskId": str(attachment.task_id),
        "originalName": attachment.original_name,
        "mimeType": attachment.mime_type,
        "size": attachment.size,
        "uploadedByUserId": attachment.uploaded_by_user_id,
        "uploadedByName": attachment.uploaded_by_name,
        "uploadedActorUserId": attachment.uploaded_actor_user_id,
        "createdAt": attachment.created_at.isoformat() if attachment.created_at else "",
        "contentUrl": content_url,
        "downloadUrl": f"{content_url}?download=1",
        "url": content_url,
        "canDelete": can_delete,
    }


def _personal_work_attachment_links(attachments, owner_user_id):
    suffix = f"personalWorkUserId={quote(owner_user_id, safe='')}"
    for attachment in attachments:
        for key in ("contentUrl", "downloadUrl", "url"):
            if attachment.get(key):
                joiner = "&" if "?" in attachment[key] else "?"
                attachment[key] += f"{joiner}{suffix}"
    return attachments


def _delete_task_stored_file(storage, stored_name: str) -> None:
    if storage is None or not stored_name:
        return
    try:
        storage.delete(stored_name)
    except (OSError, ValueError, SuspiciousFileOperation):
        return


def _serialize_recipient(recipient: TaskRecipient) -> dict:
    return {
        "type": recipient.recipient_type,
        "recipientType": recipient.recipient_type,
        "id": recipient.target_id,
        "targetId": recipient.target_id,
        "name": recipient.target_name or recipient.target_id,
        "targetName": recipient.target_name or recipient.target_id,
        "departmentId": str(recipient.department_id) if recipient.department_id else "",
        "readAt": recipient.read_at.isoformat() if recipient.read_at else "",
    }


def _task_assignee_items(task: TaskItem) -> list[dict]:
    rows = list(task.assignees.all())
    if rows:
        return [
            {
                "id": row.user_id,
                "userId": row.user_id,
                "name": row.user_name or row.user_id,
                "userName": row.user_name or row.user_id,
            }
            for row in rows
        ]
    if not task.assignee_user_id:
        return []
    # Keep rows written by an older application version readable during a
    # rolling deployment, even before they have been backfilled.
    name = task.assignee_user_name or task.assignee_user_id
    return [{
        "id": task.assignee_user_id,
        "userId": task.assignee_user_id,
        "name": name,
        "userName": name,
    }]


def _replace_task_assignees(task: TaskItem, assignees: list[dict], *, request=None, newly_created=False) -> None:
    # An unchanged assignment keeps its identity and assigned time. Rebuilding
    # every row would turn an ordinary title/detail save into a new daily alert.
    existing = {row.user_id: row for row in task.assignees.all()}
    desired_ids = {item["id"] for item in assignees}
    if not newly_created:
        previous_ids = set(existing) or ({task.assignee_user_id} if task.assignee_user_id else set())
        task._acceptance_people_changed = previous_ids != desired_ids
    legacy_user = task.assignee_user_id if not existing and not newly_created else ""
    TaskAssignee.objects.filter(task=task).exclude(user_id__in=desired_ids).delete()
    retained, added = [], []
    for index, item in enumerate(assignees):
        row = existing.get(item["id"])
        if row is None:
            added.append(TaskAssignee(task=task, user_id=item["id"], user_name=item["name"], sort_order=index))
        elif row.user_name != item["name"] or row.sort_order != index:
            row.user_name, row.sort_order = item["name"], index
            retained.append(row)
    if retained:
        TaskAssignee.objects.bulk_update(retained, ["user_name", "sort_order"])
    if added:
        TaskAssignee.objects.bulk_create(added)
        # Legacy single-column assignments have no relation timestamp. Keep
        # the same conservative creation-date fallback when materializing one.
        if not existing and task.assignee_user_id in desired_ids and task.created_at:
            TaskAssignee.objects.filter(task=task, user_id=task.assignee_user_id).update(created_at=task.created_at)
    getattr(task, "_prefetched_objects_cache", {}).pop("assignees", None)
    primary = assignees[0] if assignees else None
    task.assignee_user_id = primary["id"] if primary else ""
    task.assignee_user_name = primary["name"] if primary else ""
    if request is not None:
        from .task_reminders import remind_assignments
        remind_assignments(task, [row for row in added if row.user_id != legacy_user], request)


TASK_HISTORY_FIELDS = (
    ("content", "任务"),
    ("detailText", "详情"),
    ("detailImageCount", "详情图片数"),
    ("assignees", "负责人"),
    ("participants", "参与人"),
    ("startDate", "开始日期"),
    ("estimatedCompletionDate", "预计完成日期"),
    ("planningHorizon", "任务期限类型"),
    ("taskLabels", "任务标签"),
    ("completionConfirmation", "完成确认"),
    ("tagName", "标签"),
    ("recipients", "发送对象"),
)
LEGACY_TASK_HISTORY_FIELDS = (
    *TASK_HISTORY_FIELDS,
    ("parentTask", "上级任务"),
    ("categoryName", "标签"),
    ("treeName", "所属视图"),
    ("sortOrder", "排序"),
)
CATEGORY_HISTORY_FIELDS = (
    ("name", "标签名称"),
    ("parentName", "上级标签"),
    ("parentTask", "上级任务"),
    ("treeName", "所属视图"),
    ("sortOrder", "排序"),
)
TASK_NODE_HISTORY_FIELDS = (
    ("treeName", "所属视图"),
    ("categoryName", "标签"),
    ("parentTask", "上级任务"),
    ("sortOrder", "排序"),
)
TASK_NODE_LOCATION_FIELDS = ("treeKey", "categoryId", "parentNodeId", "sortOrder")
LEGACY_TASK_LOCATION_FIELDS = ("treeKey", "categoryId", "parentId", "sortOrder")
CATEGORY_LOCATION_FIELDS = ("treeKey", "parentId", "parentNodeId", "sortOrder")


def _rich_text_image_count(value: str) -> int:
    return len(re.findall(r"<img(?:\s|/?>)", str(value or ""), re.IGNORECASE))


def _rich_text_digest(value: str) -> str:
    normalized = str(value or "")
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _task_history_snapshot(task: TaskItem) -> dict:
    assignee_names = list(
        TaskAssignee.objects.filter(task_id=task.pk)
        .order_by("sort_order", "id")
        .values_list("user_name", "user_id")
    )
    recipient_rows = list(
        TaskRecipient.objects.filter(task_id=task.pk)
        .order_by("recipient_type", "target_name", "target_id")
        .values_list("recipient_type", "target_name", "target_id")
    )
    tag_name = (
        TaskTag.objects.filter(pk=task.tag_id).values_list("name", flat=True).first()
        if task.tag_id
        else ""
    )
    return {
        "content": task.content,
        "detailText": task.detail_text,
        "detailImageCount": _rich_text_image_count(task.detail_html),
        "detailHtmlDigest": _rich_text_digest(task.detail_html),
        "assignees": ([task.assignee_department_name or str(task.assignee_department_id)]
                      if task.assignee_department_id else [name or user_id for name, user_id in assignee_names]),
        "participants": [row.user_name or row.user_id for row in task.participants.all()],
        "startDate": task.start_date.isoformat() if task.start_date else "",
        "estimatedCompletionDate": (
            task.estimated_completion_date.isoformat()
            if task.estimated_completion_date
            else ""
        ),
        "planningHorizon": task.get_planning_horizon_display(),
        "taskLabels": task.task_labels,
        "completionConfirmation": (
            "需要确认" if task.completion_confirmation_required else "无需确认"
        ),
        "tagName": tag_name or "",
        "recipients": [
            f"{'部门' if kind == TaskRecipient.TYPE_DEPARTMENT else '人员'}：{name or target_id}"
            for kind, name, target_id in recipient_rows
        ],
        "workflowState": _task_workflow_state_label(_task_workflow_state(task)) if task.is_task else "",
    }


def _tree_history_name(scope: str, department_id=None, user_id: str = "") -> str:
    if scope == TaskItem.ORIGIN_DEPARTMENT:
        name = (
            TaskDepartment.objects.filter(pk=department_id).values_list("name", flat=True).first()
            if department_id
            else ""
        )
        return f"部门：{name or department_id or '-'}"
    if scope == TaskItem.ORIGIN_PERSON:
        return f"个人：{user_id or '-'}"
    return "公司"


def _legacy_task_history_snapshot(task: TaskItem) -> dict:
    snapshot = _task_history_snapshot(task)
    namespace = task_tree_namespace(task)
    snapshot.update({
        "parentId": str(task.parent_id or ""),
        "parentTask": (
            TaskItem.objects.filter(pk=task.parent_id, record_origin="local").values_list("content", flat=True).first()
            if task.parent_id
            else ""
        ) or "",
        "categoryName": (
            TaskCategory.objects.filter(pk=task.category_id).values_list("name", flat=True).first()
            if task.category_id
            else ""
        ) or "",
        "categoryId": str(task.category_id or ""),
        "treeKey": _task_node_tree_key(namespace) if namespace is not None else "",
        "treeName": _tree_history_name(
            task.tree_scope,
            task.tree_department_id,
            task.tree_user_id,
        ),
        "sortOrder": task.sort_order,
    })
    return snapshot


def _task_node_history_snapshot(node_id: int) -> dict:
    node = (
        TaskTreeNode.objects.select_related("task", "parent_node__task", "category")
        .filter(pk=node_id)
        .first()
    )
    if node is None:
        return {}
    namespace = task_node_tree_namespace(node)
    return {
        "nodeId": str(node.pk),
        "taskId": str(node.task_id),
        "displayType": node.display_type,
        "treeKey": _task_node_tree_key(namespace) if namespace is not None else "",
        "treeScope": node.tree_scope,
        "treeDepartmentId": str(node.tree_department_id or ""),
        "treeUserId": node.tree_user_id,
        "treeViewId": str(node.tree_view_id or ""),
        "treeName": _tree_history_name(
            node.tree_scope,
            node.tree_department_id,
            node.tree_user_id,
        ),
        "categoryId": str(node.category_id or ""),
        "categoryName": node.category.name if node.category_id and node.category else "",
        "parentNodeId": str(node.parent_node_id or ""),
        "parentTask": (
            ("外来任务" if node.parent_node.task.record_origin == "external" else node.parent_node.task.content)
            if node.parent_node_id and node.parent_node and node.parent_node.task
            else ""
        ),
        "sortOrder": node.sort_order,
        "version": node.version,
        "isDeleted": node.is_deleted,
    }


def _category_history_snapshot(category_id: int) -> dict:
    category = (
        TaskCategory.objects.select_related(
            "parent", "parent_node", "parent_node__task", "tree_department",
        )
        .filter(pk=category_id)
        .first()
    )
    if category is None:
        return {}
    namespace = category_tree_namespace(category)
    return {
        "categoryId": str(category.pk),
        "name": category.name,
        "parentId": str(category.parent_id or ""),
        "parentName": category.parent.name if category.parent_id and category.parent else "",
        "parentNodeId": str(category.parent_node_id or ""),
        "parentTask": (
            ("外来任务" if category.parent_node.task.record_origin == "external" else category.parent_node.task.content)
            if category.parent_node_id and category.parent_node and category.parent_node.task
            else ""
        ),
        "treeKey": _task_node_tree_key(namespace) if namespace is not None else "",
        "treeScope": category.tree_scope,
        "treeDepartmentId": str(category.tree_department_id or ""),
        "treeUserId": category.tree_user_id,
        "treeViewId": str(category.tree_view_id or ""),
        "treeName": _tree_history_name(
            category.tree_scope,
            category.tree_department_id,
            category.tree_user_id,
        ),
        "sortOrder": category.sort_order,
        "isActive": category.is_active,
    }


def _next_workspace_revision(workspace: TaskWorkspace) -> str:
    return str(max(1, int(workspace.revision or 1)) + 1)


def _undo_marker(workspace: TaskWorkspace, kind: str, **details) -> dict:
    return {
        "kind": str(kind),
        "revisionAfter": _next_workspace_revision(workspace),
        **details,
    }


def _undo_response(history_item: TaskHistoryLog | None, label: str, revision) -> dict | None:
    if history_item is None:
        return None
    normalized_revision = str(revision)
    token = signing.dumps(
        {
            "historyId": str(history_item.pk),
            "revision": normalized_revision,
            "actorUserId": history_item.actor_user_id,
        },
        salt=UNDO_TOKEN_SALT,
        compress=True,
    )
    return {
        "token": token,
        "label": str(label),
        "revision": normalized_revision,
    }


def _history_location_changed(
    before: dict,
    after: dict,
    fields: Iterable[str],
) -> bool:
    return any(before.get(field) != after.get(field) for field in fields)


def _task_history_changes(before: dict, after: dict, fields) -> list[dict]:
    changes = history_changes(before, after, fields)
    if (
        before.get("detailHtmlDigest") != after.get("detailHtmlDigest")
        and before.get("detailText") == after.get("detailText")
        and before.get("detailImageCount") == after.get("detailImageCount")
    ):
        changes.append({
            "field": "detailHtml",
            "label": "详情格式或图片",
            "before": "修改前",
            "after": "修改后",
        })
    return changes


def _compact_task_history_snapshot(snapshot: dict) -> dict:
    """Keep audit metadata without duplicating the potentially large body."""
    return {
        key: value
        for key, value in snapshot.items()
        if key != "detailText"
    }


def _history_tree_label(snapshot: dict) -> str:
    name = str(snapshot.get("treeName") or "未知视图")
    tree_key = str(snapshot.get("treeKey") or "")
    if tree_key and tree_key != "company":
        return f"{name}（{tree_key}）"
    return name


def _task_node_history_location(snapshot: dict) -> str:
    parts = [_history_tree_label(snapshot)]
    category_id = str(snapshot.get("categoryId") or "")
    parent_node_id = str(snapshot.get("parentNodeId") or "")
    if category_id:
        parts.append(
            f"标签「{snapshot.get('categoryName') or category_id}」（{category_id}）"
        )
    if parent_node_id:
        parts.append(
            f"上级任务「{snapshot.get('parentTask') or parent_node_id}」（节点{parent_node_id}）"
        )
    elif not category_id:
        parts.append("根级")
    parts.append(f"排序{snapshot.get('sortOrder', 0)}")
    return " / ".join(parts)


def _legacy_task_history_location(snapshot: dict) -> str:
    parts = [_history_tree_label(snapshot)]
    category_id = str(snapshot.get("categoryId") or "")
    parent_id = str(snapshot.get("parentId") or "")
    if category_id:
        parts.append(
            f"标签「{snapshot.get('categoryName') or category_id}」（{category_id}）"
        )
    if parent_id:
        parts.append(f"上级任务「{snapshot.get('parentTask') or parent_id}」（{parent_id}）")
    elif not category_id:
        parts.append("根级")
    parts.append(f"排序{snapshot.get('sortOrder', 0)}")
    return " / ".join(parts)


def _category_history_location(snapshot: dict) -> str:
    parts = [_history_tree_label(snapshot)]
    parent_id = str(snapshot.get("parentId") or "")
    parent_node_id = str(snapshot.get("parentNodeId") or "")
    if parent_id:
        parts.append(
            f"上级标签「{snapshot.get('parentName') or parent_id}」（{parent_id}）"
        )
    elif parent_node_id:
        parts.append(
            f"上级任务「{snapshot.get('parentTask') or parent_node_id}」（{parent_node_id}）"
        )
    else:
        parts.append("根级")
    parts.append(f"排序{snapshot.get('sortOrder', 0)}")
    return " / ".join(parts)


def _serialized_parent_id(
    task: TaskItem,
    request,
    workspace=None,
    *,
    visible_task_ids: set[int] | None = None,
) -> str | None:
    """Expose a parent link only when the caller can see that parent.

    Workspace projections supply ``visible_task_ids`` after adding their
    ancestor closure, so every non-null parent ID is guaranteed to resolve in
    the same response. Other serializers still redact unavailable parents.
    """
    if not task.parent_id:
        return None
    try:
        parent = task.parent
    except TaskItem.DoesNotExist:
        return None
    if parent is None:
        return None
    if task_tree_namespace(parent) != task_tree_namespace(task):
        return None
    if visible_task_ids is not None:
        return str(task.parent_id) if int(parent.pk) in visible_task_ids else None
    if not can_view_task_in_projection(request, parent, workspace):
        return None
    return str(task.parent_id)


def _serialize_task(
    task: TaskItem,
    request,
    workspace=None,
    *,
    visible_task_ids: set[int] | None = None,
    visible_category_ids: set[int] | None = None,
    department_id: int | None = None,
    direct_view_scopes: set[str] | None = None,
    ancestor_view_scopes: set[str] | None = None,
    include_details: bool = False,
    include_search_detail: bool = False,
    location_node_ids: Iterable[int] | None = None,
    location_count: int | None = None,
    include_legacy_structure: bool = True,
) -> dict:
    document_mode = bool(task.original_document_id or (workspace and workspace.document_storage_version))
    if document_mode:
        include_legacy_structure = False
    recipients = [_serialize_recipient(row) for row in task.recipients.all()]
    assignees = _task_assignee_items(task)
    if direct_view_scopes is None and ancestor_view_scopes is None:
        direct_scopes = task_view_scopes(
            task,
            request,
            workspace,
            department_id=department_id,
        )
        ancestor_scopes: set[str] = set()
    else:
        direct_scopes = set(direct_view_scopes or ())
        ancestor_scopes = set(ancestor_view_scopes or ()) - direct_scopes
    scopes = direct_scopes | ancestor_scopes
    projection_only = bool(scopes) and not direct_scopes
    namespace = task_tree_namespace(task) if include_legacy_structure else None
    external_hidden = task.record_origin == "external" and not can_view_task(request, task, workspace)
    projection_only = projection_only or external_hidden
    category_matches_tree = bool(
        include_legacy_structure
        and task.category_id
        and task_category_tree_matches(task, task.category)
    )
    if not include_legacy_structure:
        category_visible = False
    elif visible_category_ids is not None:
        category_visible = bool(
            category_matches_tree
            and int(task.category_id) in visible_category_ids
        )
    else:
        category_visible = bool(
            category_matches_tree
            and can_view_category(request, task.category, workspace)
        )
    can_edit = can_edit_task(request, task, workspace) and not projection_only
    can_delete = can_delete_task(request, task, workspace) and not projection_only
    can_view_details = not projection_only and can_view_task(request, task, workspace)
    workflow_state = _task_workflow_state(task) if task.is_task else ""
    available_process_actions = _available_task_process_actions(
        task,
        request,
        projection_only=projection_only,
    )
    visible_assignees = [] if projection_only else assignees
    participants = [] if projection_only or not task.is_task else [
        {"userId": row.user_id, "userName": row.user_name or row.user_id}
        for row in task.participants.all()
    ]
    primary_assignee = visible_assignees[0] if visible_assignees else None
    assigned_at = None
    if primary_assignee:
        assigned_at = next((row.created_at for row in task.assignees.all()
                            if row.user_id == primary_assignee["userId"]), task.created_at)
    active_locations = [] if document_mode else [node for node in task.tree_nodes.all() if not node.is_deleted]
    card_locations = [node for node in active_locations if node.display_type == TaskTreeNode.DISPLAY_TASK]
    if location_node_ids is None:
        location_node_ids = [
            int(node.pk)
            for node in card_locations
            if can_view_task_node(request, node, workspace)
        ]
        if location_count is None:
            location_count = len(location_node_ids)
    card_ids = {node.pk for node in card_locations}
    serialized_node_ids = [str(node_id) for node_id in location_node_ids if int(node_id) in card_ids]
    document_positions = None
    if document_mode:
        from .task_document_positions import prime
        document_positions = prime(request, [task.pk], workspace, task_items={str(task.pk): task})[str(task.pk)]
        serialized_node_ids = document_positions["visible"] if can_view_details else []
    location_count = len(serialized_node_ids)
    from .task_identity import deletion_position_count
    from .task_acceptance import serialize_acceptance
    payload = {
        **serialize_acceptance(task, visible=not projection_only),
        "id": str(task.pk),
        "isTask": task.is_task,
        "sourceScope": task.source_scope,
        "sourceDepartmentId": str(task.source_department_id or ""),
        "sourceUserId": task.source_user_id,
        "sourceViewId": str(task.source_view_id or ""),
        "sourceViewKey": task.source_view.key if task.source_view_id else "",
        "originalNodeId": (f"map:{task.original_document_id}:{task.original_document_node_id}"
            if task.original_document_id else str(task.original_node_id or "")),
        "originalPosition": document_positions["original"] if document_positions else None,
        "originalTodoCategoryId": str(task.original_todo_category_id or ""),
        "originalDocumentId": str(task.original_document_id or ""),
        "originalDocumentNodeId": task.original_document_node_id,
        "content": "无权查看的外来任务" if external_hidden else task.content,
        "title": "无权查看的外来任务" if external_hidden else task.content,
        "assignees": visible_assignees,
        "participants": participants,
        "participantUserIds": [row["userId"] for row in participants],
        "isFollowed": not projection_only and is_followed(task, request),
        "processReadState": read_summary(task, request) if can_view_details else empty_summary(),
        "assigneeUserIds": [item["userId"] for item in visible_assignees],
        "assigneeAssignedAt": assigned_at.isoformat() if assigned_at else "",
        "assigneeUserNames": [item["userName"] for item in visible_assignees],
        "assigneeUserId": primary_assignee["userId"] if primary_assignee else "",
        "assigneeUserName": primary_assignee["userName"] if primary_assignee else "",
        "assigneeDepartmentId": str(task.assignee_department_id or "") if not projection_only else "",
        "assigneeDepartmentName": task.assignee_department_name if not projection_only else "",
        "startDate": (
            ""
            if projection_only or task.start_date is None
            else task.start_date.isoformat()
        ),
        "estimatedCompletionDate": (
            ""
            if projection_only or task.estimated_completion_date is None
            else task.estimated_completion_date.isoformat()
        ),
        "taskLabels": task.task_labels if can_view_details and task.is_task else [],
        "planningHorizon": (
            TaskItem.PLANNING_HORIZON_SHORT if projection_only else task.planning_horizon
        ),
        "planningHorizonManual": not projection_only and task.planning_horizon_manual,
        "planningHorizonAutoApplied": not projection_only and task.planning_horizon_auto_applied,
        "planningHorizonFirstDueChecked": (
            not projection_only and task.planning_horizon_first_due_checked
        ),
        "planningHorizonChangedAt": (
            task.planning_horizon_changed_at.isoformat()
            if not projection_only and task.planning_horizon_changed_at else ""
        ),
        "estimatedCompletionSetAt": (
            task.estimated_completion_set_at.isoformat()
            if not projection_only and task.estimated_completion_set_at else ""
        ),
        "completionConfirmationRequired": task.completion_confirmation_required,
        # Identical to the transition used by the completed action, so clients
        # do not have to infer whether review comes next.
        "completionRequiresReview": bool(
            not projection_only
            and _task_completion_requires_review(task, assignees=assignees)
        ),
        "workflowStage": task.workflow_stage,
        "workflowStageLabel": task.get_workflow_stage_display(),
        "workflowState": workflow_state,
        "workflowStateLabel": ("归档" if task.is_archived else _task_workflow_state_label(workflow_state)) if task.is_task else "",
        "isArchived": task.is_archived if can_view_details else False,
        # Cards consume summaries, without the full intervention/reason history.
        "leaderInterventionName": (
            task.pending_leader_intervention.intervention_name
            if can_view_details and task.record_origin == "local"
            and workflow_state == "leader_intervention" else ""
        ),
        "pendingAction": task.pending_action,
        "availableProcessActions": available_process_actions,
        "canProcessTask": bool(available_process_actions),
        "hasPendingAbandonRequest": bool(
            task.pending_action == TaskItem.PENDING_ACTION_TERMINATE
            and task.pending_abandon_record_id
        ),
        "hasPendingAbortRequest": bool(
            task.pending_action == TaskItem.PENDING_ACTION_TERMINATE
            and task.pending_abandon_record_id
        ),
        "parentId": (
            _serialized_parent_id(
                task,
                request,
                workspace,
                visible_task_ids=visible_task_ids,
            )
            if include_legacy_structure
            else None
        ),
        "tagId": str(task.tag_id) if task.tag_id and not projection_only else "",
        "tagName": task.tag.name if task.tag_id and task.tag and not projection_only else "",
        "categoryId": str(task.category_id) if category_visible else "",
        "categoryName": task.category.name if category_visible else "",
        "hasCategory": bool(include_legacy_structure and task.category_id),
        "categoryHidden": bool(
            include_legacy_structure and task.category_id and not category_visible
        ),
        "originScope": task.origin_scope,
        "senderScope": task.origin_scope,
        "originDepartmentId": (
            str(task.origin_department_id)
            if task.origin_department_id and not projection_only
            else ""
        ),
        "originDepartmentName": (
            task.origin_department.name
            if task.origin_department_id and task.origin_department and not projection_only
            else ""
        ),
        "originUserId": "" if projection_only else task.origin_user_id,
        "originUserName": "" if projection_only else (task.origin_user_name or task.origin_user_id),
        "senderUserId": "" if projection_only else task.origin_user_id,
        "senderUserName": "" if projection_only else (task.origin_user_name or task.origin_user_id),
        "treeScope": namespace[0] if namespace else "",
        "treeDepartmentId": (
            str(namespace[1]) if namespace and namespace[1] is not None else ""
        ),
        "treeUserId": namespace[2] if namespace else "",
        "treeViewId": str(namespace[3]) if namespace and namespace[3] is not None else "",
        "projectionRootId": projection_root_id(namespace[0]) if namespace else "",
        "sortOrder": task.sort_order if include_legacy_structure else 0,
        "recipients": [] if projection_only else recipients,
        "createdByUserId": "" if projection_only else task.created_by_user_id,
        "personalWorkOwnerId": "" if projection_only else task.personal_work_owner_id,
        "createdByName": "" if projection_only else task.created_by_name,
        "createdAt": "" if projection_only else (task.created_at.isoformat() if task.created_at else ""),
        "updatedAt": "" if projection_only else (task.updated_at.isoformat() if task.updated_at else ""),
        "timelineEndDate": "" if projection_only else _todo_terminal_date(task),
        "timelinePeriods": [] if projection_only else task_timeline_periods.periods(task),
        "version": 0 if projection_only else task.version,
        "isDeleted": task.is_deleted,
        "canEdit": can_edit,
        "canEditTask": can_edit,
        "canTransferTask": not projection_only and can_transfer_task(task, request),
        "taskAdministratorMode": bool(administrator_mode(request)),
        "canEditCompletionConfirmation": can_manage_task_lifecycle(request, task, workspace) and not projection_only,
        "canDeleteTask": can_delete,
        "canMove": can_edit,
        "canDelete": can_delete,
        "canViewDetails": can_view_details,
        "isRecipient": (
            False
            if projection_only
            else task_recipient_matches_user(task, request_user_id(request), request=request)
        ),
        "viewScopes": _ordered_projection_scopes(scopes),
        "directViewScopes": _ordered_projection_scopes(direct_scopes),
        "ancestorViewScopes": _ordered_projection_scopes(ancestor_scopes),
        "editableViewScopes": (
            _ordered_projection_scopes(direct_scopes)
            if can_edit
            else []
        ),
        "projectionRole": "context" if projection_only else "direct",
        "isProjectionAncestor": projection_only,
        "structureOnly": projection_only,
        "detailsRedacted": projection_only,
        "nodeIds": serialized_node_ids,
        "locationCount": (
            int(location_count)
            if location_count is not None
            else len(serialized_node_ids)
        ),
        # Keep visible position IDs/counts redacted as before. Deletion needs
        # only a reference flag and, for global deleters, an aggregate impact.
        "hasLinkedNodes": can_view_details and len(document_positions["all"] if document_positions else card_locations) > 1,
        "deletionLocationCount": ((len(document_positions["all"]) if document_positions else
            deletion_position_count(request, task, active_locations)) if can_delete else None),
    }
    if include_search_detail and can_view_details:
        payload["detailText"] = task.detail_text
    payload["recordOrigin"] = task.record_origin
    payload["deadlineWorkflowSupported"] = task.is_task and task.record_origin == "local"
    payload["taskAcceptancePlanning"] = payload["deadlineWorkflowSupported"]
    from .task_deadline_workflow import acceptance_placement_supported
    payload["independentAcceptanceSupported"] = bool(payload["deadlineWorkflowSupported"]
        and can_view_details and acceptance_placement_supported(request, workspace))
    payload["requiredCompletionDate"] = payload["estimatedCompletionDate"]
    payload["promisedCompletionDate"] = (task.promised_completion_date.isoformat()
        if can_view_details and task.promised_completion_date else "")
    payload["canEditRequiredCompletionDate"] = bool(can_edit and can_manage_task_lifecycle(request, task, workspace))
    if task.record_origin == "external":
        from .external_tasks import metadata
        payload["external"] = metadata(request, task) if can_view_details else None
        if external_hidden:
            payload.update(workflowStage="", workflowStageLabel="", workflowState="", workflowStateLabel="",
                           pendingAction="", completionConfirmationRequired=False, sourceScope="",
                           sourceDepartmentId="", sourceUserId="", sourceViewId="", sourceViewKey="",
                           treeUserId="", isFollowed=False)
    if include_details and can_view_details:
        from .task_deadline_workflow import metadata
        payload.update(metadata(task, request))
        pending_abandon_request = (
            _serialize_pending_abandon_request(task)
            if task.pending_action == TaskItem.PENDING_ACTION_TERMINATE
            else None
        )
        payload.update({
            "detailHtml": task.detail_html,
            "detailText": task.detail_text,
            "pendingAbandonRequest": pending_abandon_request,
            "pendingAbortRequest": pending_abandon_request,
            "attachments": [
                _serialize_task_attachment(row, can_delete=can_edit)
                for row in task.attachments.all()
            ],
        })
    return payload


def _task_queryset(*, include_legacy_structure=True):
    terminal_at = TaskProcessRecord.objects.filter(
        task_id=OuterRef("pk"), to_stage=OuterRef("workflow_stage"),
    ).exclude(from_stage=F("to_stage")).order_by("-created_at", "-id").values("created_at")[:1]
    query = TaskItem.objects.filter(is_deleted=False).annotate(todo_terminal_at=Case(
        When(workflow_stage__in=["completed", "terminated"], then=Subquery(terminal_at)),
        default=None, output_field=DateTimeField(),
    )).select_related(
        "parent",
        "tag",
        "category",
        "origin_department",
        "tree_department",
        "source_view",
        "pending_abandon_record",
        "pending_deadline_extension",
        "pending_leader_intervention",
        "external_binding",
    ).prefetch_related(
        "assignees",
        "participants",
        "recipients",
        "tag__permissions",
        "tag__parent__permissions",
        Prefetch("process_records", queryset=TaskProcessRecord.objects.filter(action="restarted")
            .exclude(task__timeline_history=[]).only("task_id", "created_at").order_by("created_at", "id"),
            to_attr="timeline_restart_records"),
    )
    return query.prefetch_related("tree_nodes") if include_legacy_structure else query


def _todo_terminal_date(task):
    return task_timeline_periods.terminal_date(task)


def _task_detail_queryset():
    return _task_queryset().prefetch_related("attachments")


def _task_has_node_history(task: TaskItem) -> bool:
    if task.original_document_id:
        return True
    prefetched = getattr(task, "_prefetched_objects_cache", {}).get("tree_nodes")
    if prefetched is not None:
        return bool(prefetched)
    return TaskTreeNode.objects.filter(task_id=task.pk).exists()


def _task_node_queryset():
    return TaskTreeNode.objects.filter(
        is_deleted=False,
        task__is_deleted=False,
    ).select_related(
        "task",
        "task__tag",
        "task__category",
        "task__origin_department",
        "task__tree_department",
        "task__source_view",
        "task__external_binding",
        "parent_node",
        "parent_node__task",
        "category",
        "tree_department",
        "tree_view",
    ).prefetch_related(
        "task__assignees",
        "task__participants",
        "task__recipients",
    )


def _serialize_task_node(
    node: TaskTreeNode,
    request,
    workspace=None,
    *,
    visible_node_ids: set[int] | None = None,
    visible_category_ids: set[int] | None = None,
    direct_view_scopes: set[str] | None = None,
    ancestor_view_scopes: set[str] | None = None,
    structural_read_only: bool = False,
) -> dict:
    direct_scopes = set(direct_view_scopes or ())
    ancestor_scopes = set(ancestor_view_scopes or ()) - direct_scopes
    if direct_view_scopes is None and ancestor_view_scopes is None:
        direct_scopes = (
            {
                "personal"
                if node.tree_scope == TaskItem.ORIGIN_PERSON
                else node.tree_scope
            }
            if can_view_task_node(request, node, workspace)
            else set()
        )
    scopes = direct_scopes | ancestor_scopes
    projection_only = bool(scopes) and not direct_scopes
    namespace = task_node_tree_namespace(node)
    parent_node_id = (
        int(node.parent_node_id)
        if node.parent_node_id is not None
        and (
            visible_node_ids is None
            or int(node.parent_node_id) in visible_node_ids
        )
        else None
    )
    category_visible = bool(
        node.category_id
        and (
            visible_category_ids is None
            or int(node.category_id) in visible_category_ids
        )
    )
    permission_level = task_node_permission_level(
        request,
        node,
        workspace,
    ) or "none"
    effective_structural_read_only = bool(
        structural_read_only
        and permission_level != TaskCategoryPermission.LEVEL_MANAGE
    )
    can_edit_content = (
        not projection_only
        and can_edit_task(request, node.task, workspace)
    )
    can_move = (
        not projection_only
        and not effective_structural_read_only
        and can_move_task_node(request, node, workspace)
    )
    can_remove = (
        (not projection_only or node.task.record_origin == "external")
        and not effective_structural_read_only
        and can_remove_task_node(request, node, workspace)
        and (node.display_type == TaskTreeNode.DISPLAY_LABEL or node.pk != node.task.original_node_id)
    )
    can_create_child = (
        not projection_only
        and not effective_structural_read_only
        and can_create_task_node(
            request,
            namespace=namespace,
            parent_node=node,
            workspace=workspace,
        )
    )
    acl_visible = bool(
        permission_level == TaskCategoryPermission.LEVEL_MANAGE
        and not projection_only
        and not effective_structural_read_only
    )
    direct_permissions, effective_permissions = (
        task_node_permission_sources(request, node, workspace)
        if acl_visible
        else ([], [])
    )
    return {
        "id": str(node.pk),
        "nodeId": str(node.pk),
        "taskId": str(node.task_id),
        "displayType": node.display_type,
        "legacyCategoryId": str(node.legacy_category_id or ""),
        "isReference": node.pk != node.task.original_node_id,
        "isOriginal": node.pk == node.task.original_node_id,
        "treeViewId": str(node.tree_view_id or ""),
        "canConvertNode": bool(not projection_only and can_edit_content and can_move
                               and (not node.task.is_task or not is_original_task_node(node)
                                    or can_delete_task(request, node.task, workspace))),
        "treeViewKey": node.tree_view.key if node.tree_view_id else "",
        "parentNodeId": str(parent_node_id) if parent_node_id is not None else None,
        "parentId": str(parent_node_id) if parent_node_id is not None else None,
        "categoryId": str(node.category_id) if category_visible else "",
        "categoryName": (
            node.category.name
            if category_visible and node.category is not None
            else ""
        ),
        "hasCategory": bool(node.category_id),
        "categoryHidden": bool(node.category_id and not category_visible),
        "treeScope": namespace[0] if namespace else "",
        "treeDepartmentId": (
            str(namespace[1]) if namespace and namespace[1] is not None else ""
        ),
        "treeDepartmentName": (
            node.tree_department.name
            if namespace
            and namespace[1] is not None
            and node.tree_department is not None
            else ""
        ),
        "treeUserId": namespace[2] if namespace else "",
        "projectionRootId": projection_root_id(namespace[0]) if namespace else "",
        "sortOrder": node.sort_order,
        "version": node.version,
        "isDeleted": node.is_deleted,
        "createdBy": node.created_by,
        "updatedBy": node.updated_by,
        "createdAt": node.created_at.isoformat() if node.created_at else "",
        "updatedAt": node.updated_at.isoformat() if node.updated_at else "",
        "canEditTask": can_edit_content,
        "canMoveNode": can_move,
        "canRemoveNode": can_remove,
        "canCreateNode": can_create_child,
        "permissionLevel": permission_level,
        "aclVisible": acl_visible,
        "directPermissions": direct_permissions,
        "effectivePermissions": effective_permissions,
        "permissions": {
            "canEditTask": can_edit_content,
            "canMoveNode": can_move,
            "canRemoveNode": can_remove,
            "canCreateNode": can_create_child,
            "permissionLevel": permission_level,
            "aclVisible": acl_visible,
            "directPermissions": direct_permissions,
            "effectivePermissions": effective_permissions,
        },
        "viewScopes": _ordered_projection_scopes(scopes),
        "directViewScopes": _ordered_projection_scopes(direct_scopes),
        "ancestorViewScopes": _ordered_projection_scopes(ancestor_scopes),
        "projectionRole": "context" if projection_only else "direct",
        "isTreeProjection": effective_structural_read_only,
        "isProjectionAncestor": projection_only,
        "structureOnly": projection_only,
        "detailsRedacted": projection_only,
    }


def _task_node_projection_for_view(
    nodes: Iterable[TaskTreeNode],
    categories: Iterable[TaskCategory],
    request,
    view: str,
    *,
    department_id: int | None = None,
    department_view_ids: set[int] | None = None,
    tree_user_id: str = "",
    tree_view_id: int | None = None,
    workspace=None,
) -> tuple[
    list[TaskTreeNode],
    dict[int, set[str]],
    dict[int, set[str]],
    set[int],
]:
    """Project structural occurrences without collapsing duplicate task IDs."""
    rows = list(nodes)
    by_id = {int(node.pk): node for node in rows}
    categories_by_id = {int(category.pk): category for category in categories}
    viewer_user_id = request_user_id(request)
    target_user_id = identity(tree_user_id) or viewer_user_id
    visible_department_ids = {
        int(value) for value in (department_view_ids or set())
    }
    direct_scopes: dict[int, set[str]] = {}
    projected_occurrence_ids: set[int] = set()

    def company_task_targets_department(node: TaskTreeNode) -> bool:
        if department_id is None:
            return False
        task = node.task
        # A department can split its own task beneath a company-tree task.
        # Its origin remains department-owned while the occurrence stays in
        # the company tree; keep that work in the department's projection.
        if (
            task.origin_scope == TaskItem.ORIGIN_DEPARTMENT
            and task.origin_department_id == department_id
        ):
            return True
        if task.origin_scope != TaskItem.ORIGIN_COMPANY:
            return False
        department_key = str(department_id)
        return any(
            recipient.recipient_type == TaskRecipient.TYPE_DEPARTMENT
            and (
                recipient.department_id == department_id
                or (
                    recipient.department_id is None
                    and identity(recipient.target_id) == department_key
                )
            )
            for recipient in task.recipients.all()
        )

    def task_targets_person(node: TaskTreeNode) -> bool:
        task = node.task
        if not task.is_task:
            return False
        if identity(task.assignee_user_id) == target_user_id or any(
            identity(assignee.user_id) == target_user_id
            for assignee in task.assignees.all()
        ):
            return True
        if (
            task.origin_scope == TaskItem.ORIGIN_PERSON
            and identity(task.origin_user_id) == target_user_id
        ):
            return True
        return any(
            recipient.recipient_type == TaskRecipient.TYPE_EMPLOYEE
            and identity(recipient.target_id) == target_user_id
            for recipient in task.recipients.all()
        )

    for node in rows:
        node_id = int(node.pk)
        namespace = task_node_tree_namespace(node)
        if namespace is None:
            continue
        scope, node_department_id, node_user_id, node_view_id = namespace
        directly_visible = can_view_task_node(request, node, workspace)

        if view == "all":
            if directly_visible:
                label = "personal" if scope == TaskItem.ORIGIN_PERSON else scope
                direct_scopes[node_id] = {label}
            continue
        if (
            view == VIEW_COMPANY
            and scope == TaskItem.ORIGIN_COMPANY
            and directly_visible
        ):
            direct_scopes[node_id] = {TaskItem.ORIGIN_COMPANY}
            continue
        if view == VIEW_DEPARTMENT:
            if (
                scope == TaskItem.ORIGIN_DEPARTMENT
                and node_department_id in visible_department_ids
                and directly_visible
            ):
                direct_scopes[node_id] = {TaskItem.ORIGIN_DEPARTMENT}
                continue
            if (
                department_id is not None
                and department_id in visible_department_ids
                and scope == TaskItem.ORIGIN_COMPANY
                and directly_visible
                and company_task_targets_department(node)
            ):
                direct_scopes[node_id] = {TaskItem.ORIGIN_DEPARTMENT}
                projected_occurrence_ids.add(node_id)
            continue
        if view == VIEW_OTHERS:
            if (
                scope == TaskItem.ORIGIN_PERSON
                and node_user_id != viewer_user_id
                and directly_visible
                and task_targets_person(node)
            ):
                direct_scopes[node_id] = {VIEW_OTHERS}
                projected_occurrence_ids.add(node_id)
            continue
        if view == VIEW_PERSON:
            if (
                scope == TaskItem.ORIGIN_PERSON
                and node_user_id == target_user_id
                and node_view_id == tree_view_id
                and directly_visible
            ):
                direct_scopes[node_id] = {"personal"}
            continue

    projected_scopes = {
        node_id: set(scopes)
        for node_id, scopes in direct_scopes.items()
    }

    def structural_parent_node_id(current: TaskTreeNode | None) -> int | None:
        if current is None:
            return None
        if current.parent_node_id is not None:
            return int(current.parent_node_id)
        category_id = int(current.category_id) if current.category_id is not None else None
        seen_categories: set[int] = set()
        while category_id is not None and category_id not in seen_categories:
            seen_categories.add(category_id)
            category = categories_by_id.get(category_id)
            if category is None:
                return None
            if category.parent_node_id is not None:
                return int(category.parent_node_id)
            category_id = int(category.parent_id) if category.parent_id is not None else None
        return None

    for node_id, scopes in list(direct_scopes.items()):
        current = by_id.get(node_id)
        namespace = task_node_tree_namespace(current)
        seen = {node_id}
        for _ in range(MAX_TASK_DEPTH):
            parent_id = structural_parent_node_id(current)
            if parent_id is None or parent_id in seen:
                break
            parent = by_id.get(parent_id)
            if parent is None or task_node_tree_namespace(parent) != namespace:
                break
            projected_scopes.setdefault(parent_id, set()).update(scopes)
            seen.add(parent_id)
            current = parent

    if view in {VIEW_PERSON, VIEW_OTHERS}:
        for node_id, scopes in projected_scopes.items():
            node = by_id[node_id]
            projection_scope = "personal" if view == VIEW_PERSON else VIEW_OTHERS
            if (
                projection_scope in scopes
                and task_node_permission_level(request, node, workspace)
                == TaskCategoryPermission.LEVEL_MANAGE
            ):
                direct_scopes[node_id] = {projection_scope}

    ancestor_scopes = {
        node_id: scopes - direct_scopes.get(node_id, set())
        for node_id, scopes in projected_scopes.items()
        if scopes - direct_scopes.get(node_id, set())
    }
    projected_rows = [
        node
        for node in rows
        if int(node.pk) in projected_scopes
    ]
    return (
        projected_rows,
        direct_scopes,
        ancestor_scopes,
        projected_occurrence_ids,
    )


def _projection_roots(
    request,
    *,
    view: str,
    department: TaskDepartment | None,
    tree_user_id: str = "",
    tree_view: TaskUserView | None = None,
    workspace: TaskWorkspace,
) -> list[dict]:
    user_id = request_user_id(request)
    target_user_id = identity(tree_user_id) or user_id
    company_admin = is_company_admin(request, workspace)
    personal_root_view = tree_view
    if view == VIEW_PERSON and target_user_id == user_id and personal_root_view is None:
        personal_root_view = next(
            (row for row in _user_views(request) if row.key == "personal" and row.owner_user_id == user_id), None,
        )
    definitions = []
    if view in {VIEW_COMPANY, "all"} or (view == VIEW_DEPARTMENT and department is not None):
        definitions.append((TaskItem.ORIGIN_COMPANY, "公司", None, ""))
    if view == VIEW_DEPARTMENT:
        definitions.append((
            TaskItem.ORIGIN_DEPARTMENT,
            "部门",
            department,
            "",
        ))
    elif view == VIEW_OTHERS:
        definitions.append((TaskItem.ORIGIN_PERSON, "他人", None, ""))
    elif view == VIEW_PERSON:
        definitions.append((
            TaskItem.ORIGIN_PERSON,
            personal_root_view.root_name if personal_root_view and not personal_root_view.key else "个人工作",
            None,
            target_user_id,
        ))
    elif view == "all":
        definitions.extend([
            (TaskItem.ORIGIN_DEPARTMENT, "部门", None, ""),
            (TaskItem.ORIGIN_PERSON, "个人", None, user_id),
        ])

    result = []
    for scope, title, root_department, tree_user_id in definitions:
        can_write = False
        if view == VIEW_COMPANY and scope == TaskItem.ORIGIN_COMPANY:
            can_write = company_tree_permission_level(request, workspace) == "manage"
        elif (
            view == VIEW_DEPARTMENT
            and scope == TaskItem.ORIGIN_DEPARTMENT
            and root_department is not None
        ):
            can_write = can_send_from_department(request, root_department, workspace)
        elif view == VIEW_PERSON and scope == TaskItem.ORIGIN_PERSON:
            can_write = bool(user_id and can_manage_task_tree_namespace(
                request,
                (scope, None, target_user_id, tree_view.pk if tree_view and tree_view.key != "personal" else None),
                workspace,
            ))
        result.append({
            "id": projection_root_id(scope),
            "type": "scopeRoot",
            "kind": "scopeRoot",
            "title": title,
            "name": title,
            "fixed": True,
            "virtual": True,
            "treeScope": scope,
            "treeViewId": str(tree_view.pk) if tree_view and tree_view.key != "personal" and scope == TaskItem.ORIGIN_PERSON else "",
            "renameViewId": str(personal_root_view.pk) if personal_root_view and not personal_root_view.key and can_write and personal_root_view.owner_user_id == user_id else "",
            "canRenameRoot": bool(personal_root_view and not personal_root_view.key and can_write and personal_root_view.owner_user_id == user_id),
            "treeDepartmentId": (
                str(root_department.pk) if root_department is not None else ""
            ),
            "treeUserId": tree_user_id,
            "subjectName": (
                root_department.name if root_department is not None else ""
            ),
            "canCreateCategory": can_write,
            "canCreateTask": can_write,
            "canDrop": can_write,
            "canAcceptDrop": can_write,
        })
    return result


def _workspace_payload(
    request,
    *,
    view: str = "all",
    department_id: int | None = None,
    tree_user_id: str = "",
    tree_view_id: int | None = None,
    source_data: dict | None = None,
    include_nodes: bool = True,
    include_timeline: bool = True,
    task_id_filter: set[int] | None = None,
    todo_version_task_id_filter: set[int] | None = None,
) -> dict:
    if not (source_data or {}).get("document_metadata"):
        from .task_document_workspace import enabled, payload as document_payload
        if enabled():
            return document_payload(request, view=view, department_id=department_id,
                tree_user_id=tree_user_id, tree_view_id=tree_view_id)
    # The combined personal workspace calls this three times within one GET.
    # Share only that request's synchronized snapshot; write preflight and
    # locked organization revalidation continue to fetch fresh data.
    standalone_projection = source_data is None
    source_data = source_data if source_data is not None else {}
    if "org_snapshot" not in source_data:
        source_data["org_snapshot"] = _org_snapshot(request, required=True)
    if "workspace" not in source_data:
        source_data["workspace"] = get_or_create_workspace(request)
    auth_departments, employees, org_revision = source_data["org_snapshot"]
    workspace = source_data["workspace"]
    if view not in VALID_VIEWS:
        raise TaskDomainError(
            "任务视图类型不支持",
            code="INVALID_VIEW",
            status=400,
        )
    normalized_view = view
    if normalized_view in {"personal", "employee"}:
        normalized_view = VIEW_PERSON
    if department_id is not None and normalized_view != VIEW_DEPARTMENT:
        raise TaskDomainError(
            "部门ID只能用于部门视图",
            code="INVALID_VIEW_SCOPE",
            status=400,
        )
    requested_tree_user_id = identity(tree_user_id)
    if tree_user_id and not requested_tree_user_id:
        raise TaskDomainError(
            "个人视图用户ID格式错误",
            code="INVALID_VIEW_SCOPE",
            status=400,
        )
    if requested_tree_user_id and normalized_view != VIEW_PERSON:
        raise TaskDomainError(
            "用户ID只能用于个人视图",
            code="INVALID_VIEW_SCOPE",
            status=400,
        )
    if tree_view_id is not None and normalized_view != VIEW_PERSON:
        raise TaskDomainError("自建视图只能使用个人树", code="INVALID_VIEW_SCOPE")
    from .department_usage import department_display_ids
    if "department_display_ids" not in source_data:
        source_data["department_display_ids"] = department_display_ids(auth_departments, request=request)
    display_department_ids = source_data["department_display_ids"]
    requested_department_id = department_id
    if department_id is not None and department_id not in display_department_ids:
        raise TaskDomainError(
            "部门不存在或已停用",
            code="DEPARTMENT_NOT_FOUND",
            status=404,
        )
    if department_id is not None:
        department_id = display_department_ids[department_id]
    company_admin = is_company_admin(request, workspace)
    user_id = request_user_id(request)
    department_view_ids: set[int] = set()
    if normalized_view in {VIEW_DEPARTMENT, "all"}:
        own_department_ids = set(department_tree_permission_levels(request, workspace))
        own_department_ids.intersection_update(display_department_ids)
        if department_id is None:
            department_view_ids = own_department_ids
        else:
            department_view_ids = {key for key in own_department_ids if display_department_ids[key] == department_id}
    tree_view = None
    if tree_view_id is not None:
        tree_view = TaskUserView.objects.filter(
            pk=tree_view_id, key__in=["", "personal", "memo"], is_deleted=False,
        ).first()
        if tree_view is None or not user_view_permission_level(request, tree_view_id):
            raise TaskDomainError("视图不存在或无权查看", code="VIEW_NOT_FOUND", status=404)
        if requested_tree_user_id and requested_tree_user_id != tree_view.owner_user_id:
            raise TaskDomainError("视图所属用户不匹配", code="VIEW_FORBIDDEN", status=403)
        requested_tree_user_id = tree_view.owner_user_id
        if tree_view.key == "personal":
            # The original personal view still stores its tree without a tree_view FK.
            tree_view_id = None
    if normalized_view == VIEW_PERSON:
        requested_tree_user_id = requested_tree_user_id or user_id
        if not requested_tree_user_id:
            raise TaskDomainError(
                "个人视图缺少用户ID",
                code="USER_REQUIRED",
                status=400,
            )
        if tree_view is None and tree_view_id is None and TaskUserView.objects.filter(
            owner_user_id=requested_tree_user_id, key="personal", is_deleted=True,
        ).exists():
            raise TaskDomainError("视图不存在或无权查看", code="VIEW_NOT_FOUND", status=404)
    if (
        normalized_view == VIEW_PERSON
        and requested_tree_user_id
        and requested_tree_user_id != user_id
        and tree_view is None
        and requested_tree_user_id not in {
            identity(employee.get("userId") or employee.get("user_id") or employee.get("id"))
            for employee in employees
            if isinstance(employee, dict)
        }
    ):
        raise TaskDomainError(
            "个人视图用户不存在、已离职或账号已停用",
            code="VIEW_USER_NOT_FOUND",
            status=404,
        )
    if "departments" not in source_data:
        source_data["departments"] = _ordered_departments(
            selectable_task_departments().prefetch_related("members")
        )
        source_data["tags"] = list(
            TaskTag.objects.filter(is_active=True)
            .select_related("parent")
            .prefetch_related("permissions", "parent__permissions")
        )
        source_data["categories"] = [] if source_data.get("document_metadata") else list(
            TaskCategory.objects.filter(is_active=True)
            .select_related("parent", "parent_node", "parent_node__task", "tree_department")
        )
    local_departments = source_data["departments"]
    _department_search_metadata(local_departments, auth_departments)
    tags = source_data["tags"]
    all_categories = source_data["categories"]
    empty_custom_view = bool(
        not source_data.get("document_metadata") and tree_view_id is not None
        and not TaskTreeNode.objects.filter(
            tree_view_id=tree_view_id, is_deleted=False, task__is_deleted=False,
        ).exists()
        and not TaskCategory.objects.filter(
            tree_view_id=tree_view_id, is_active=True,
        ).exists()
    )
    if not empty_custom_view and "tasks" not in source_data:
        task_query = _task_queryset()
        node_query = _task_node_queryset()
        if source_data.get("personal_candidates") or normalized_view == "all":
            from .task_workspace_candidates import workspace_candidate_ids
            candidate_ids = workspace_candidate_ids(request, workspace,
                personal=source_data.get("personal_candidates", False))
            if candidate_ids is not None:
                task_query = task_query.filter(pk__in=candidate_ids)
                node_query = node_query.filter(task_id__in=candidate_ids)
        # A standalone canvas only needs contents occurring in its trees.
        # Load every occurrence of those contents as well: reference counts,
        # source authority and label access must remain independent of where
        # this canvas is opened. The combined personal/collection projection
        # deliberately retains its shared all-task source, including unplaced
        # tasks and dated-only work.
        candidate_scope = None
        if standalone_projection:
            if normalized_view == VIEW_COMPANY:
                candidate_scope = Q(tree_scope=TaskItem.ORIGIN_COMPANY)
            elif normalized_view == VIEW_PERSON:
                candidate_scope = Q(tree_scope=TaskItem.ORIGIN_PERSON,
                    tree_user_id=requested_tree_user_id, tree_view_id=tree_view_id)
            elif normalized_view == VIEW_DEPARTMENT:
                candidate_scope = Q(tree_scope=TaskItem.ORIGIN_DEPARTMENT)
                if department_id is not None:
                    candidate_scope |= Q(tree_scope=TaskItem.ORIGIN_COMPANY)
        if candidate_scope is not None:
            candidate_ids = TaskTreeNode.objects.filter(
                candidate_scope, is_deleted=False, task__is_deleted=False,
            ).values("task_id")
            task_query = task_query.filter(pk__in=candidate_ids)
            node_query = node_query.filter(task_id__in=candidate_ids)
        source_data["tasks"] = list(task_query)
        # Contents and their relations have already been loaded. Reuse those
        # instances instead of joining/prefetching the same task for every
        # occurrence (and again for each parent occurrence).
        tasks_by_id = {task.pk: task for task in source_data["tasks"]}
        source_data["nodes"] = list(
            node_query.select_related(None).prefetch_related(None)
            .select_related("category", "tree_department", "tree_view")
        )
        nodes_by_id = {node.pk: node for node in source_data["nodes"]}
        for node in source_data["nodes"]:
            task = tasks_by_id.get(node.task_id)
            if task is not None:
                node.task = task
            if node.parent_node_id in nodes_by_id:
                node.parent_node = nodes_by_id[node.parent_node_id]
    all_tasks = [] if empty_custom_view else source_data["tasks"]
    all_nodes = [] if empty_custom_view else source_data["nodes"]
    if not source_data.get("permissions_primed"):
        prime_task_node_permission_context(request, all_nodes, complete=True)
        source_data["permissions_primed"] = True
    (
        visible_nodes,
        node_direct_view_scopes,
        node_ancestor_view_scopes,
        projected_occurrence_ids,
    ) = _task_node_projection_for_view(
        all_nodes,
        all_categories,
        request,
        normalized_view,
        department_id=department_id,
        department_view_ids=department_view_ids,
        tree_user_id=requested_tree_user_id,
        tree_view_id=tree_view_id,
        workspace=workspace,
    )
    all_tasks_by_id = {int(task.pk): task for task in all_tasks}
    task_direct_view_scopes: dict[int, set[str]] = defaultdict(set)
    task_ancestor_view_scopes: dict[int, set[str]] = defaultdict(set)
    visible_task_ids_from_projection: set[int] = set()
    for node in visible_nodes:
        task_id = int(node.task_id)
        visible_task_ids_from_projection.add(task_id)
        direct_scopes = node_direct_view_scopes.get(int(node.pk), set())
        ancestor_scopes = node_ancestor_view_scopes.get(int(node.pk), set())
        if direct_scopes:
            task_direct_view_scopes.setdefault(task_id, set()).update(direct_scopes)
        if ancestor_scopes:
            task_ancestor_view_scopes[task_id].update(ancestor_scopes)

    # ``all`` backs the task collection, so it additionally contains business-
    # visible tasks with no active occurrence. Scoped canvas views are derived
    # exclusively from visible TaskTreeNode rows and never from the deprecated
    # TaskItem parent/category/tree columns.
    if normalized_view == "all":
        for task in all_tasks:
            if not can_view_task(request, task, workspace):
                continue
            task_id = int(task.pk)
            visible_task_ids_from_projection.add(task_id)
            if not task_direct_view_scopes.get(task_id):
                business_scope = (
                    "personal"
                    if task.origin_scope == TaskItem.ORIGIN_PERSON
                    else task.origin_scope
                )
                task_direct_view_scopes[task_id].add(business_scope)
    visible_tasks = [
        task
        for task_id, task in all_tasks_by_id.items()
        if task_id in visible_task_ids_from_projection
        and (task_id_filter is None or task_id in task_id_filter)
    ]
    visible_task_ids = {int(task.pk) for task in visible_tasks}
    # Context ancestors may remain in the projection after losing content access.
    # Their saved calendar titles must not acquire permission from that position.
    readable_task_ids = {int(task.pk) for task in visible_tasks if can_view_task(request, task, workspace)}
    from .task_identity import prime_deletion_positions
    prime_deletion_positions(request, [task.pk for task in visible_tasks if can_delete_task(request, task, workspace)])
    prime_read_summaries(request, visible_tasks)
    todo_versions = (
        todo_timeline.workspace_versions(user_id, readable_task_ids
            if todo_version_task_id_filter is None else readable_task_ids & todo_version_task_id_filter)
        if include_timeline and normalized_view == "all" and user_id
        else []
    )
    daily_arrangements_enabled = request.GET.get("dailyArrangements") == "1" and any(
        version.get("dailyArrangement") for version in todo_versions)
    personal_collection_versions = [version for version in todo_versions if not version.get("dailyArrangement")]
    if daily_arrangements_enabled:
        todo_versions = [version for version in todo_versions if version.get("dailyArrangement")]
    else:
        todo_versions = personal_collection_versions
    todo_current = next((version for version in reversed(todo_versions)
                        if version["effectiveDate"] == timezone.localdate().isoformat()
                        or not daily_arrangements_enabled), {})
    visible_node_ids = {int(node.pk) for node in visible_nodes}
    all_node_ids_by_task: dict[int, list[int]] = defaultdict(list)
    visible_node_ids_by_task: dict[int, list[int]] = defaultdict(list)
    for node in all_nodes:
        all_node_ids_by_task[int(node.task_id)].append(int(node.pk))
    for node in visible_nodes:
        visible_node_ids_by_task[int(node.task_id)].append(int(node.pk))
    (
        visible_categories,
        category_direct_view_scopes,
        category_ancestor_view_scopes,
    ) = _category_projection_for_view(
        all_categories,
        visible_tasks,
        visible_nodes,
        task_direct_view_scopes=task_direct_view_scopes,
        task_ancestor_view_scopes=task_ancestor_view_scopes,
        node_direct_view_scopes=node_direct_view_scopes,
        node_ancestor_view_scopes=node_ancestor_view_scopes,
        view=normalized_view,
        request=request,
        workspace=workspace,
        department_view_ids=department_view_ids,
        department_id=department_id,
        tree_user_id=requested_tree_user_id,
        tree_view_id=tree_view_id,
    )
    visible_category_ids = {int(category.pk) for category in visible_categories}
    if (
        normalized_view == VIEW_DEPARTMENT
        and department_id is not None
        and not department_tree_permission_level(request, department_id, workspace)
        and not visible_nodes
        and not visible_categories
    ):
        raise TaskDomainError(
            "无权查看该部门任务",
            code="DEPARTMENT_VIEW_FORBIDDEN",
            status=403,
        )
    if (
        normalized_view == VIEW_PERSON
        and requested_tree_user_id != user_id
        and tree_view is None
        and not company_admin
        and not visible_nodes
        and not visible_categories
    ):
        raise TaskDomainError(
            "无权查看该人员任务",
            code="PERSON_VIEW_FORBIDDEN",
            status=403,
        )
    can_manage_tags = company_admin or any(can_manage_tag(request, tag, workspace) for tag in tags)
    can_manage_categories = company_admin or any(
        can_manage_category(request, category, workspace)
        for category in all_categories
    )
    can_manage_department_task = any(
        can_send_from_department(request, department, workspace)
        for department in local_departments
    )
    selected_department = next(
        (
            department
            for department in local_departments
            if department_id is not None and int(department.pk) == int(department_id)
        ),
        None,
    )
    department_root_ids: set[int] = set()
    if normalized_view == VIEW_DEPARTMENT:
        department_root_ids.update(department_view_ids)
        for row in (*visible_nodes, *visible_categories):
            namespace = (
                task_node_tree_namespace(row)
                if isinstance(row, TaskTreeNode)
                else category_tree_namespace(row)
            )
            if namespace and namespace[0] == TaskItem.ORIGIN_DEPARTMENT and namespace[1] is not None:
                department_root_ids.add(namespace[1])
    selectable_ids = {int(department.pk) for department in local_departments}
    department_root_ids = {display_department_ids[key] for key in department_root_ids if key in display_department_ids}
    historical_roots = TaskDepartment.objects.filter(
        pk__in=department_root_ids - selectable_ids,
    ).order_by("name", "pk") if department_root_ids - selectable_ids else ()
    department_roots = []
    department_preferences = {
        row.department_id: row
        for row in TaskDepartmentTreePreference.objects.filter(
            user_id=user_id, department_id__in=department_root_ids,
        )
    }
    # Current supervisors are included in the synchronized member rows.
    # Visibility defaults are independent of admin/extra root access; an
    # explicit personal preference always wins. Members are already prefetched.
    default_visible_department_ids = {
        int(department["id"]) for department in _department_items(local_departments, employees=employees)
        if any(member["userId"] == user_id for member in department["members"])
    } if department_root_ids else set()
    for department in (*local_departments, *historical_roots):
        if int(department.pk) not in department_root_ids:
            continue
        can_write = can_send_from_department(request, department, workspace)
        root_level = department_tree_permission_level(request, department.pk, workspace)
        if not root_level and any(display_department_ids.get(key) == department.pk for key in department_view_ids):
            root_level = "view"  # Container for authorized child contents only.
        preference = department_preferences.get(department.pk)
        department_roots.append({
            "id": str(department.pk),
            "name": department.name,
            "permissionLevel": root_level,
            "canManagePermissions": can_write,
            "hidden": preference.is_hidden if preference else department.pk not in default_visible_department_ids,
            "sortOrder": preference.sort_order if preference else len(department_roots),
            # Historical nesting preferences never become application-department relations.
            "layoutParentNodeId": "",
            "layoutParentCategoryId": "",
            "layoutParentDepartmentId": "",
            "layoutIndex": None,
            "layoutVersion": preference.layout_version if preference else 1,
            "canCreateCategory": can_write,
            "canCreateTask": can_write,
            "canDrop": can_write,
            "canAcceptDrop": can_write,
        })
    if "directory_payload" not in source_data:
        source_data["directory_payload"] = {
            "departmentDisplayIds": {str(key): str(value) for key, value in display_department_ids.items()},
            "departments": _department_tree(local_departments, employees=employees),
            "departmentItems": _department_items(local_departments, employees=employees),
            "permissionDepartments": _department_tree(local_departments, usage_scope=False),
            "tags": _tag_tree(
                tags,
                include_acl=company_admin,
                request=request,
                workspace=workspace,
            ),
            "tagItems": [
                _serialize_tag(
                    tag,
                    include_acl=company_admin,
                    can_manage=can_manage_tag(request, tag, workspace),
                )
                for tag in tags
            ],
            "employees": employees,
            "authDepartments": build_auth_department_tree(auth_departments),
        }
    return {
        **source_data["directory_payload"],
        "ok": True,
        "user": {
            "id": user_id,
            "userId": user_id,
            "name": request_user_name(request),
            "actorUserId": request_actor_id(request),
            "actorName": request_actor_name(request),
        },
        "workspace": {
            "id": str(workspace.pk),
            "key": workspace.key,
            "name": workspace.name,
            "ownerUserId": workspace.owner_user_id,
            "ownerName": workspace.owner_name,
        },
        "capabilities": {
            "taskAdministratorModeSupported": True,
            "departmentAssignment": True,
            "interdepartmentAssignment": True,
            "canEditTaskLabels": True,
            "isCompanyAdmin": company_admin,
            "canManageDepartments": company_admin,
            "canManageTags": can_manage_tags,
            "canManageCategories": can_manage_categories,
            "canCreateRootCategory": company_tree_permission_level(request, workspace) == "manage",
            "canCreateCompanyTask": company_tree_permission_level(request, workspace) == "manage",
            "canManageCompanyPermissions": company_tree_permission_level(request, workspace) == "manage",
            "canCreateDepartmentTask": can_manage_department_task,
            "canCreatePersonalTask": bool(
                user_id
                and (
                    normalized_view != VIEW_PERSON
                    or requested_tree_user_id == user_id
                )
            ),
            "canCreateTask": bool(user_id),
        },
        "projectionRoots": _projection_roots(
            request,
            view=normalized_view,
            department=selected_department,
            tree_user_id=requested_tree_user_id,
            tree_view=tree_view,
            workspace=workspace,
        ),
        "departmentRoots": department_roots,
        "nodeContentVersion": 2,
        "crossViewReferences": True,
        "dailyIncomingReferences": True,
        "taskPool": True,
        "departmentWork": True,
        "taskReminders": True,
        "queuedTreeOperations": True,
        "scopedNodeRemoval": True,
        "tasks": [
            _serialize_task(
                task,
                request,
                workspace,
                visible_task_ids=visible_task_ids,
                visible_category_ids=visible_category_ids,
                department_id=department_id,
                direct_view_scopes=task_direct_view_scopes.get(int(task.pk), set()),
                ancestor_view_scopes=task_ancestor_view_scopes.get(int(task.pk), set()),
                location_node_ids=visible_node_ids_by_task.get(int(task.pk), ()),
                location_count=len(visible_node_ids_by_task.get(int(task.pk), ())),
                include_legacy_structure=False,
                include_search_detail=True,
            )
            for task in visible_tasks
        ],
        "taskCount": sum(task.is_task for task in visible_tasks),
        "nodes": [
            _serialize_task_node(
                node,
                request,
                workspace,
                visible_node_ids=visible_node_ids,
                visible_category_ids=visible_category_ids,
                direct_view_scopes=node_direct_view_scopes.get(int(node.pk), set()),
                ancestor_view_scopes=node_ancestor_view_scopes.get(int(node.pk), set()),
                structural_read_only=int(node.pk) in projected_occurrence_ids,
            )
            for node in visible_nodes if include_nodes
        ],
        "nodeCount": len(visible_nodes),
        "unplacedTaskIds": [
            str(task.pk)
            for task in visible_tasks
            if task.is_task and not all_node_ids_by_task.get(int(task.pk))
        ],
        "todoCategories": todo_current.get("categories", []),
        "todoTaskCategories": todo_current.get("taskCategories", []),
        "todoTimelineVersions": todo_versions,
        "personalCollectionVersions": personal_collection_versions,
        "personalDailyArrangements": daily_arrangements_enabled,
        "categories": _category_tree(
            visible_categories,
            request,
            workspace,
            visible_node_ids=visible_node_ids,
            direct_view_scopes=category_direct_view_scopes,
            ancestor_view_scopes=category_ancestor_view_scopes,
        ),
        "categoryItems": [
            _serialize_category(
                category,
                request,
                workspace,
                visible_category_ids=visible_category_ids,
                visible_node_ids=visible_node_ids,
                direct_view_scopes=category_direct_view_scopes.get(int(category.pk), set()),
                ancestor_view_scopes=category_ancestor_view_scopes.get(int(category.pk), set()),
            )
            for category in visible_categories
        ],
        "orgRevision": org_revision,
        "revision": str(workspace.revision),
        "view": normalized_view,
        # Echo the requested context for stale source links; all contents keep
        # their physical namespace, only the displayed root is consolidated.
        "departmentId": str(requested_department_id) if requested_department_id is not None else "",
        "treeUserId": requested_tree_user_id if normalized_view == VIEW_PERSON else "",
        "treeViewId": str(tree_view.pk) if tree_view is not None else "",
        "userId": requested_tree_user_id if normalized_view == VIEW_PERSON else "",
    }


def _personal_work_people(request, departments, employees):
    """Admins browse the directory; application supervisors browse their members."""
    viewer_id = request_user_id(request)
    # Reuse the app's trusted effective-user policy (Auth whitelist or app
    # administrator). Tree grants and the proxy actor do not confer this role.
    directory_wide = is_company_admin(request)
    from .department_usage import coverage, scope_state
    usage_state = scope_state(request)
    if usage_state and usage_state.key == "custom-departments":
        usage_state = None  # Input memberships already refer to flat task-owned groups.
    covered_departments = coverage(departments, usage_state.rules) if usage_state else {}
    display_departments = {row["departmentId"] for row in usage_state.rules} if usage_state else None
    enabled = {
        str(row.get("deptId")): row for row in departments
        if isinstance(row, dict) and row.get("deptId") is not None
    }
    managed = set()
    for department_id, row in enabled.items():
        managers = row.get("managerUserIds")
        if managers is None:
            managers = [row.get("managerUserId")]
        if viewer_id in {identity(value) for value in managers or []}:
            managed.add(department_id)
    allowed_departments = managed

    def department_path(department_id):
        if display_departments is None or department_id in display_departments:
            return str(enabled.get(department_id, {}).get("name") or "")
        return ""

    people = []
    for employee in employees:
        if not isinstance(employee, dict):
            continue
        status = str(employee.get("status") or "").strip().lower()
        account_status = str(employee.get("accountStatus") or "").strip().lower()
        if status not in {"active", "在职"} or account_status not in {"enabled", "启用"}:
            continue
        user_id = identity(employee.get("userId") or employee.get("id"))
        if not user_id:
            continue
        memberships = [str(row.get("deptId")) for row in employee.get("departments") or []
                       if isinstance(row, dict) and row.get("deptId") is not None]
        accessible = next((key for key in memberships
                           if key in (enabled if directory_wide else allowed_departments)
                           and (usage_state is None or key in covered_departments)), "")
        if user_id != viewer_id and not directory_wide and not accessible:
            continue
        # Group after authorizing with actual memberships; display grouping
        # must never broaden a supervisor's visible personnel.
        display_department = covered_departments.get(accessible, accessible)
        people.append({
            "userId": user_id,
            "name": str(employee.get("name") or user_id),
            "pinyin": str(employee.get("pinyin") or ""),
            "pinyinInitials": str(employee.get("pinyinInitials") or ""),
            "departmentName": str(enabled.get(display_department, {}).get("name") or ""),
            "departmentPath": department_path(display_department) if display_department else (
                "" if user_id == viewer_id else "未分配部门"
            ),
        })
    if not any(row["userId"] == viewer_id for row in people):
        people.insert(0, {"userId": viewer_id, "name": request_user_name(request),
                          "pinyin": "", "pinyinInitials": "", "departmentName": "", "departmentPath": ""})
    return sorted(people, key=lambda row: (row["userId"] != viewer_id,
                row["departmentPath"], row["name"], row["userId"]))


_PERSONAL_WORK_READ_ONLY_KEYS = frozenset({
    "canEditRequiredCompletionDate", "canRequest", "canApprove", "canReject", "canResolve",
    "canEdit", "canEditTask", "canEditCompletionConfirmation", "canDeleteTask",
    "canMove", "canMoveNode", "canDelete", "canProcessTask", "canManage",
    "canCreateNode", "canCreateCategory", "canCreateTask", "canDrop",
    "canAcceptDrop", "canRemoveNode", "canRenameRoot", "canInlineRename",
    "canManagePermissions", "canDeleteNode", "canConvertNode", "canEditText",
})


def _personal_work_read_only(value):
    if isinstance(value, list):
        return [_personal_work_read_only(row) for row in value]
    if isinstance(value, dict):
        return {
            key: (False if key in _PERSONAL_WORK_READ_ONLY_KEYS or key in {"isFollowed", "canTransferTask", "canWithdraw"} else
                  [] if key in {"availableProcessActions", "editableViewScopes"} else
                  empty_summary() if key == "processReadState" else
                  _personal_work_read_only(item))
            for key, item in value.items()
        }
    return value


def _personal_work_subject_request(request, owner_user_id, org_snapshot):
    subject = copy(request)
    # Local supervisor visibility does not impersonate a source-app session.
    subject._external_subject_projection = True
    subject._external_task_grants = None
    subject.auth_user_id = owner_user_id
    subject.auth_user_name = next((row.get("name") or owner_user_id for row in org_snapshot[1]
                                   if identity(row.get("userId")) == owner_user_id), owner_user_id)
    subject.auth_can_use_system_admin = False
    subject.task_org_snapshot = org_snapshot
    subject._task_prepared_org_snapshot = org_snapshot
    _clear_task_permission_caches(subject)
    if hasattr(subject, "_task_company_admin"):
        delattr(subject, "_task_company_admin")
    return subject


def _personal_work_read_request(request, task, org_snapshot):
    raw_owner = request.GET.get("personalWorkUserId")
    if raw_owner in (None, ""):
        return request, False
    owner_user_id = identity(raw_owner)
    if not owner_user_id:
        raise TaskDomainError("个人工作用户ID格式错误", code="INVALID_VIEW_SCOPE", status=400)
    if owner_user_id == request_user_id(request):
        return request, False
    people = _personal_work_people(request, org_snapshot[0], org_snapshot[1])
    if owner_user_id not in {row["userId"] for row in people}:
        raise TaskDomainError("无权查看该人员的个人工作", code="PERSONAL_WORK_FORBIDDEN", status=403)
    from .task_document_workspace import enabled as documents_enabled
    document_mode = documents_enabled()
    if document_mode:
        from .models import TaskMindMapDocument
        in_personal_tree = any(str(task.pk) in task_ids for task_ids in TaskMindMapDocument.objects.filter(
            owner_user_id=owner_user_id, kind__in=["daily", "collection", "memo", "pool"], deleted_at=None)
            .values_list("task_ids", flat=True))
    else:
        in_personal_tree = TaskTreeNode.objects.filter(
            task_id=task.pk, tree_scope=TaskItem.ORIGIN_PERSON,
            tree_user_id=owner_user_id, is_deleted=False,
        ).filter(
            Q(tree_view_id__isnull=True)
            | Q(tree_view__key="memo", tree_view__is_deleted=False)
        ).exists()
    is_created_by_owner = task.is_task and task.created_by_user_id == owner_user_id
    belongs_to_owner = task_belongs_to_personal_work(task, owner_user_id)
    from .task_reminders import active_reminders
    in_reminders = active_reminders(owner_user_id).filter(task_id=task.pk).exists()
    from .models import TaskPersonalArchive
    in_archive = False
    if not (belongs_to_owner or in_personal_tree or is_created_by_owner or in_reminders):
        archive_records = TaskPersonalArchive.objects.filter(owner_user_id=owner_user_id).values_list("records", flat=True).first() or []
        in_archive = any(str(row.get("taskId")) == str(task.pk) for row in archive_records)
    in_collection_context = False
    if not document_mode and not (belongs_to_owner or in_personal_tree or is_created_by_owner or in_reminders or in_archive):
        from .personal_master_tree import visible_master_task_ids
        subject = _personal_work_subject_request(request, owner_user_id, org_snapshot)
        workspace_obj = get_or_create_workspace(subject)
        states = [todo_timeline.state_from_version(version)
                  for version in todo_timeline.active_versions(owner_user_id)]
        context_ids = set()
        for rows, assignments in states:
            context_ids.update(assignments.placements)
            context_ids.update(pk for row in rows for pk in (row.parent_task_id, getattr(row, "content_task_id", None)) if pk)
            context_ids.update(row["parentTaskId"] for row in assignments.placements.values() if row.get("parentTaskId"))
        readable = [row for row in _task_queryset().filter(pk__in=context_ids)
                    if can_view_task(subject, row, workspace_obj)]
        in_collection_context = any(task.pk in visible_master_task_ids(owner_user_id, readable, rows, assignments)
                                    for rows, assignments in states)
    if not (belongs_to_owner or in_personal_tree or is_created_by_owner or in_collection_context or in_reminders or in_archive):
        raise TaskDomainError("任务不属于该人员的个人工作", code="TASK_NOT_FOUND", status=404)
    return _personal_work_subject_request(request, owner_user_id, org_snapshot), True


def _supervised_personal_work_payload(request, owner_user_id, people, org_snapshot):
    subject = _personal_work_subject_request(request, owner_user_id, org_snapshot)
    payload = _personal_work_workspace_payload(subject, owner_user_id=owner_user_id)
    viewer = {"id": request_user_id(request), "userId": request_user_id(request),
              "name": request_user_name(request), "actorUserId": request_actor_id(request),
              "actorName": request_actor_name(request)}
    return {**payload, "user": viewer, "personalWorkReadOnly": True,
            "personalWorkPeople": people,
            "tasks": [{**_personal_work_read_only(task), "personalWorkReadOnly": True}
                      for task in payload["tasks"]],
            "nodes": _personal_work_read_only(payload["nodes"]),
            "categories": _personal_work_read_only(payload["categories"]),
            "categoryItems": _personal_work_read_only(payload["categoryItems"]),
            "projectionRoots": _personal_work_read_only(payload["projectionRoots"]),
            "capabilities": {key: False for key in payload["capabilities"]}}


def _personal_work_workspace_payload(request, *, owner_user_id=""):
    """Combine authorized projections, retaining real occurrence namespaces.

    Source rows are loaded once for the calendar and ordinary trees. Calendar occurrences
    remain frontend projections and never acquire tree mutation permissions.
    """
    from .task_document_workspace import enabled, payload as document_payload
    if enabled():
        return document_payload(request, view="personal_work", tree_user_id=owner_user_id)
    user_id = request_user_id(request)
    if not user_id:
        raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
    org_snapshot = _org_snapshot(request, required=True)
    people = _personal_work_people(request, org_snapshot[0], org_snapshot[1])
    owner_user_id = owner_user_id or user_id
    if owner_user_id not in {row["userId"] for row in people}:
        raise TaskDomainError("无权查看该人员的个人工作", code="PERSONAL_WORK_FORBIDDEN", status=403)
    from .todo_daily import ensure_current
    # Bootstrap after reconciliation below, so the first daily snapshot includes
    # authorized existing positions, then never populate it from the collection.
    ensure_current(owner_user_id)
    if owner_user_id != user_id:
        return _supervised_personal_work_payload(request, owner_user_id, people, org_snapshot)
    if request.GET.get('unifiedPersonalTree') == '1':
        from .personal_memo import ensure_shared_memo
        ensure_shared_memo(request)
    source_data = {"personal_candidates": True, "org_snapshot": org_snapshot}
    personal = _workspace_payload(request, view=VIEW_PERSON, source_data=source_data)
    memo_view, _ = TaskUserView.objects.get_or_create(
        owner_user_id=user_id, key="memo",
        defaults={"name": "备忘录", "root_name": "备忘录", "is_hidden": True},
    )
    others = _workspace_payload(request, view=VIEW_OTHERS, source_data=source_data)
    memo = _workspace_payload(request, view=VIEW_PERSON, tree_view_id=memo_view.pk, source_data=source_data)
    # Keep authorized context for carried branches. Only the creator/assignee
    # union seeds the master tree; source permissions still gate every row.
    outgoing_task_ids = {
        int(task.pk)
        for task in source_data.get("tasks", ())
        if task.is_task and task.created_by_user_id == user_id
        and not any(identity(row.get("userId")) == user_id for row in _task_assignee_items(task))
        and not (task.source_view_id and task.source_view.key == "memo" and not task.original_todo_category_id)
    }
    timeline = _workspace_payload(
        request,
        view="all",
        source_data=source_data,
        include_nodes=False,
        include_timeline=False,
    )
    from .personal_master_tree import reconcile_master_tree, visible_master_task_ids
    # This is content authorization, not collection membership. A saved memo
    # reference may point at an otherwise unrelated but readable source task.
    # Membership and explicit-position carry are applied below.
    timeline_task_ids = {int(item["id"]) for item in timeline["tasks"] if item.get("isTask", True)}
    authorized_ids = {int(task.pk) for task in source_data.get("tasks", ())
                      if task.pk in timeline_task_ids and can_view_task(request, task, source_data["workspace"])}
    readable_tasks = [task for task in source_data.get("tasks", ()) if task.pk in authorized_ids]
    reconcile_master_tree(user_id, readable_tasks,
                          workspace_id=source_data["workspace"].pk, revision=personal["revision"])
    daily_arrangements = request.GET.get("dailyArrangements") == "1"
    if daily_arrangements:
        ensure_current(user_id, enable_daily=True)
    shared_rows, shared_assignments = todo_timeline.state_for_date(user_id, timezone.localdate())
    master_task_ids = visible_master_task_ids(user_id, readable_tasks, shared_rows, shared_assignments)
    date_versions = todo_timeline.workspace_versions(user_id, authorized_ids)
    collection_versions = [row for row in date_versions if row["sharedTree"]]
    if daily_arrangements:
        date_versions = [row for row in date_versions if row["dailyArrangement"]]
        master_task_ids.update(int(pk) for row in date_versions for pk in todo_timeline.version_task_ids(row)
                               if int(pk) in authorized_ids)
    else:
        date_versions = collection_versions
    date_current = next((version for version in reversed(date_versions)
                        if version["effectiveDate"] == timezone.localdate().isoformat()
                        or not daily_arrangements), {})
    # Source rows are reused across projections. Still reject a concurrent
    # domain write instead of returning a mixture of workspace revisions.
    current_revision = TaskWorkspace.objects.values_list("revision", flat=True).get(
        pk=source_data["workspace"].pk,
    )
    if str(current_revision) != personal["revision"]:
        raise TaskDomainError("任务数据已更新，请刷新后重试", code="REVISION_CONFLICT", status=409)
    others_root_id = "scope-root:others"

    def other_category(category):
        return {
            **category, "projectionRootId": others_root_id,
            "children": [other_category(child) for child in category.get("children", [])],
        }

    tasks = {item["id"]: item for part in (personal, others, timeline, memo) for item in part["tasks"]}
    return {
        **personal,
        "personalWork": True,
        "personalMasterTree": True,
        "personalDailyArrangements": daily_arrangements,
        "personalUnifiedTree": any(getattr(row, 'default_role', '') == 'memo' for row in shared_rows),
        "personalWorkPeople": people,
        "personalWorkReadOnly": False,
        "memoViewId": str(memo_view.pk),
        "tasks": list(tasks.values()),
        "taskCount": sum(item.get("isTask", True) for item in tasks.values()),
        "nodes": [*personal["nodes"], *[
            {**node, "projectionRootId": others_root_id} for node in others["nodes"]
        ], *[{**node, "projectionRootId": "scope-root:memo"} for node in memo["nodes"]]],
        "nodeCount": personal["nodeCount"] + others["nodeCount"] + memo["nodeCount"],
        "categories": [*personal["categories"], *map(other_category, others["categories"])],
        "projectionRoots": [*personal["projectionRoots"], *[
            {**root, "id": others_root_id, "title": "他人交办"}
            for root in others["projectionRoots"]
        ], *[{**root, "id": "scope-root:memo", "title": "备忘录"} for root in memo["projectionRoots"]]],
        "todoTaskIds": [item["id"] for item in timeline["tasks"] if int(item["id"]) in master_task_ids],
        "outgoingTaskIds": [item["id"] for item in timeline["tasks"]
                           if item.get("isTask", True) and int(item["id"]) in outgoing_task_ids],
        "todoCategories": date_current.get("categories", []),
        "todoTaskCategories": date_current.get("taskCategories", []),
        "todoTimelineVersions": date_versions,
        "personalCollectionVersions": collection_versions,
    }


@require_GET
def workspace(request):
    view = str(request.GET.get("view") or "all").strip().lower()
    try:
        from .task_document_workspace import enabled as documents_enabled, payload as document_payload, personal_plan_scope
        if documents_enabled():
            return JsonResponse(document_payload(request, view=view,
                department_id=_parse_optional_id(request.GET.get("departmentId"), field="部门ID"),
                tree_user_id=str(request.GET.get("userId", request.GET.get("treeUserId", "")) or "").strip(),
                tree_view_id=_parse_optional_id(request.GET.get("treeViewId"), field="视图ID"),
                plan=personal_plan_scope(request.GET) if view == "personal_work" else None))
        if view == "all":
            from .todo_daily import ensure_current
            ensure_current(request_user_id(request))
        department_id = _parse_optional_id(request.GET.get("departmentId"), field="部门ID")
        raw_tree_user_id = request.GET.get("userId", request.GET.get("treeUserId", ""))
        tree_view_id = _parse_optional_id(request.GET.get("treeViewId"), field="视图ID")
        if view == "personal_work":
            if department_id is not None or tree_view_id is not None:
                raise TaskDomainError("个人工作不接受部门或自建视图参数", code="INVALID_VIEW_SCOPE", status=400)
            owner_user_id = identity(raw_tree_user_id) if raw_tree_user_id else request_user_id(request)
            if not owner_user_id:
                raise TaskDomainError("个人工作用户ID格式错误", code="INVALID_VIEW_SCOPE", status=400)
            return JsonResponse(_personal_work_workspace_payload(request, owner_user_id=owner_user_id))
        return JsonResponse(_workspace_payload(
            request,
            view=view,
            department_id=department_id,
            tree_user_id=str(raw_tree_user_id or "").strip(),
            tree_view_id=tree_view_id,
        ))
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


def _todo_category_name(payload: dict) -> str:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise TaskDomainError(
            "请填写时间图标签名称",
            code="TODO_CATEGORY_NAME_REQUIRED",
        )
    return name


def _lock_todo_category_template(user_id: str, *, enable_daily=False) -> None:
    from .todo_daily import ensure_current
    ensure_current(user_id, enable_daily=enable_daily)
    # A stable per-user row also serializes insertions when the template is
    # empty, and ensures deletion sees descendants committed while it waited.
    view, _ = TaskUserView.objects.get_or_create(
        owner_user_id=user_id,
        key="todo_timeline",
        defaults={"name": "待办时间图", "sort_order": 1},
    )
    TaskUserView.objects.select_for_update().get(pk=view.pk)
    todo_timeline.ensure_baseline(user_id)


def _place_new_todo_node(request, categories, assignments, node, parent, after_node=None):
    target, placement = parent, "inside"
    if after_node:
        if not isinstance(after_node, dict) or after_node.get("kind") not in {"task", "category"}:
            raise TaskDomainError("无效的同级时序节点", code="INVALID_TODO_NODE")
        target = (after_node["kind"], _parse_optional_id(after_node.get("id"), field="同级时序节点ID"))
        if target[0] == "task" and target[1] not in assignments.placements:
            if assignments.daily:
                raise TaskDomainError("同级时序节点的位置已变化", code="TODO_TIMELINE_CONFLICT", status=409)
            task = _task_queryset().filter(pk=target[1], is_deleted=False, is_task=True).first()
            if task is None or not can_view_task(request, task, get_or_create_workspace(request)) or not task_belongs_to_personal_work(task, request_user_id(request), request=request):
                raise TaskDomainError("同级任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
            assignments.placements[target[1]] = {"parentTaskId": None, "categoryId": None, "sortOrder": 100000}
        if target[0] == "task" and after_node.get("otherReference") is True:
            target = ("other-task", target[1])
        if todo_timeline.parents(categories, assignments, include_other_references=True).get(target) != parent:
            raise TaskDomainError("同级时序节点的位置已变化", code="TODO_TIMELINE_CONFLICT", status=409)
        placement = "after"
    todo_timeline.move_nodes(categories, assignments, [node], target, placement, MAX_CATEGORY_DEPTH)


def _validate_todo_parent_chain(categories, assignments, parent_id=None, parent_task_id=None, *, task_id=None):
    if parent_id is not None and parent_task_id is not None:
        raise TaskDomainError("标签只能有一个上级", code="INVALID_TODO_CATEGORY_PARENT")
    if assignments.daily and parent_task_id is not None and (
            parent_task_id not in assignments.placements or assignments.placements[parent_task_id].get("hidden")):
        raise TaskDomainError("上级任务不在该日期，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)
    from types import SimpleNamespace
    trial = todo_timeline.TimelineAssignments(assignments, placements={
        key: dict(value) for key, value in assignments.placements.items()
    })
    if task_id is not None:
        trial.placements[task_id] = {"parentTaskId": parent_task_id, "categoryId": parent_id, "sortOrder": 0}
        rows = categories
    else:
        rows = [*categories, SimpleNamespace(pk=-1, parent_id=parent_id, parent_task_id=parent_task_id)]
    todo_timeline.validate_structure(rows, trial, MAX_CATEGORY_DEPTH)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def todo_categories_collection(request):
    try:
        user_id = request_user_id(request)
        if not user_id:
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        if request.method == "GET":
            day = todo_timeline.effective_date(request.GET.get("effectiveDate"))
            from .todo_daily import ensure_current
            ensure_current(user_id)
            categories, _ = todo_timeline.state_for_date(user_id, day, daily=request.GET.get("dailyArrangement") == "1")
            return JsonResponse({
                "ok": True,
                "effectiveDate": day.isoformat(),
                "items": _todo_response_version(request, {"categories": [
                    _serialize_todo_category(category) for category in categories
                ]})["categories"],
            })

        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        name = _todo_category_name(payload)
        day = todo_timeline.effective_date(payload.get("effectiveDate"))
        parent_id = _parse_optional_id(payload.get("parentId"), field="上级时间图标签ID")
        parent_task_id = _parse_optional_id(payload.get("parentTaskId"), field="上级时间图任务ID")
        if parent_task_id is not None:
            task = _task_queryset().filter(pk=parent_task_id, is_deleted=False).first()
            if task is None or not can_view_task(request, task, get_or_create_workspace(request)) or not task_belongs_to_personal_work(task, user_id, request=request):
                raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
        after_id = _parse_optional_id(payload.get("afterCategoryId"), field="同级时间图标签ID")
        with transaction.atomic():
            _lock_todo_category_template(user_id, enable_daily=payload.get("dailyArrangement") is True)
            categories, assignments = todo_timeline.state_for_date(user_id, day, daily=payload.get("dailyArrangement") is True)
            todo_timeline.check_revision(assignments, payload)
            before_timeline = todo_audit.snapshot(categories, assignments)
            categories_by_id = {category.pk: category for category in categories}
            _validate_todo_parent_chain(categories, assignments, parent_id, parent_task_id)
            siblings = sorted(
                [category for category in categories
                 if category.parent_id == parent_id and category.parent_task_id == parent_task_id
                 and bool(getattr(category, "parent_other", False)) == bool(payload.get("parentOther"))],
                key=lambda category: (category.sort_order, category.pk),
            )
            insert_at = len(siblings)
            if after_id is not None:
                anchor = categories_by_id.get(after_id)
                if anchor is None or anchor.parent_id != parent_id or anchor.parent_task_id != parent_task_id or bool(getattr(anchor, "parent_other", False)) != bool(payload.get("parentOther")):
                    raise TaskDomainError(
                        "同级时间图标签不存在或位置已变化",
                        code="TODO_CATEGORY_ANCHOR_CHANGED",
                        status=409,
                    )
                insert_at = siblings.index(anchor) + 1
            category = TaskTodoCategory.objects.create(
                owner_user_id=user_id,
                parent_id=parent_id,
                parent_task_id=parent_task_id,
                name=name,
                sort_order=insert_at,
                created_by=request_actor_id(request),
                updated_by=request_actor_id(request),
            )
            siblings.insert(insert_at, category)
            if "afterNode" not in payload:
                for index, sibling in enumerate(siblings):
                    sibling.sort_order = index
            categories.append(category)
            category.start_date = day
            category.parent_other = bool(payload.get("parentOther"))
            if category.parent_other and (parent_id is not None or parent_task_id is not None):
                raise TaskDomainError("标签只能有一个上级", code="INVALID_TODO_CATEGORY_PARENT")
            if "afterNode" in payload:
                parent_ref = ("category", parent_id) if parent_id else ("task", parent_task_id) if parent_task_id else (
                    ("other", None) if category.parent_other else ("day", None))
                _place_new_todo_node(request, categories, assignments, ("category", category.pk), parent_ref, payload.get("afterNode"))
            todo_audit.record(request, day, "create", before_timeline, categories, assignments)
            timeline_version = todo_timeline.save_state(user_id, day, categories, assignments, request_actor_id(request))
        return JsonResponse({
            "ok": True,
            "created": True,
            "item": _todo_response_version(request, {"categories": [_serialize_todo_category(category)]})["categories"][0],
            "timelineVersion": _todo_response_version(request, timeline_version),
        }, status=201)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except IntegrityError:
        return _error(
            "时间图标签保存失败，请刷新后重试",
            status=409,
            code="TODO_CATEGORY_CONFLICT",
        )


@csrf_exempt
@require_http_methods(["PATCH", "DELETE"])
def todo_category_item(request, category_id: int):
    try:
        user_id = request_user_id(request)
        if not user_id:
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        day = todo_timeline.effective_date(payload.get("effectiveDate"))
        workspace_obj = get_or_create_workspace(request)
        next_revision = None
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_todo_category_template(user_id, enable_daily=payload.get("dailyArrangement") is True)
            categories, assignments = todo_timeline.state_for_date(user_id, day, daily=payload.get("dailyArrangement") is True)
            todo_timeline.check_revision(assignments, payload)
            category = next((item for item in categories if item.pk == category_id), None)
            if category is None:
                raise TaskDomainError(
                    "时间图标签不存在或已删除",
                    code="TODO_CATEGORY_NOT_FOUND",
                    status=404,
                )
            if getattr(category, 'default_role', '') == 'memo':
                raise TaskDomainError('备忘录是固定分支，只能整理其内容', code='PERSONAL_MEMO_FIXED')
            before_timeline = todo_audit.snapshot(categories, assignments)
            if request.method == "DELETE":
                children = defaultdict(list)
                for node, parent in todo_timeline.parents(categories, assignments).items():
                    children[parent].append(node)
                removed_ids = set()
                visited = set()
                pending = [("category", category.pk)]
                while pending:
                    current = pending.pop()
                    if current in visited:
                        continue
                    visited.add(current)
                    if current[0] == "category" and not any(
                        row.pk == current[1] and getattr(row, "content_task_id", None)
                        and getattr(row, "display_type", "label") == "task" for row in categories
                    ):
                        removed_ids.add(current[1])
                    pending.extend(children[current])
                removed_content_ids = {item.content_task_id for item in categories
                    if item.pk in removed_ids and getattr(item, "content_task_id", None)}
                categories = [item for item in categories if item.pk not in removed_ids]
                for item in categories:
                    if item.parent_id in removed_ids:
                        item.parent_id = None
                        item.parent_other = False
                for task_id, placement in assignments.placements.items():
                    if placement.get("categoryId") in removed_ids:
                        placement["categoryId"] = None
                        assignments.pop(task_id, None)
                todo_audit.record(request, day, "delete", before_timeline, categories, assignments)
                timeline_version = todo_timeline.save_state(user_id, day, categories, assignments, request_actor_id(request))
                from .label_lifecycle import retire_unplaced_labels
                deleted_labels = retire_unplaced_labels(request, removed_content_ids)
                if deleted_labels:
                    next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
                return JsonResponse({
                    "ok": True,
                    "removed": True,
                    "removedIds": [str(pk) for pk in sorted(removed_ids)],
                    "deletedTaskIds": [row["id"] for row in deleted_labels],
                    **({"revision": next_revision} if next_revision is not None else {}),
                    "timelineVersion": _todo_response_version(request, timeline_version),
                })

            category.name = _todo_category_name(payload)
            if getattr(category, "content_task_id", None):
                task = _task_queryset().select_for_update(of=("self",)).filter(pk=category.content_task_id, is_deleted=False).first()
                if task is None or not can_view_task(request, task, workspace_obj) or not task_belongs_to_personal_work(task, user_id, request=request):
                    raise TaskDomainError("任务不存在或不属于个人工作", code="TASK_NOT_FOUND", status=404)
                if not can_edit_task(request, task, workspace_obj):
                    raise TaskDomainError("没有修改任务的权限", code="TASK_FORBIDDEN", status=403)
                if payload.get("taskVersion") != task.version:
                    raise TaskDomainError("任务内容已发生变化，请刷新后重试", code="TASK_VERSION_CONFLICT", status=409)
                before_content = task.content
                task.content = category.name
                task.version += 1
                task.save(update_fields=["content", "version", "updated_at"])
                record_history(request, target_type=TaskHistoryLog.TARGET_TASK, target_id=task.pk,
                    target_name=task.content, action="updated", action_label="编辑任务",
                    summary="修改日期标签中的共享标题", details={"before": {"content": before_content}, "after": {"content": task.content}})
                next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
            todo_audit.record(request, day, "rename", before_timeline, categories, assignments)
            timeline_version = todo_timeline.save_state(user_id, day, categories, assignments, request_actor_id(request))
        return JsonResponse({
            "ok": True,
            "item": _todo_response_version(request, {"categories": [_serialize_todo_category(category)]})["categories"][0],
            "tasks": [_serialize_task(task, request)] if getattr(category, "content_task_id", None) else [],
            **({"revision": next_revision} if next_revision is not None else {}),
            "timelineVersion": _todo_response_version(request, timeline_version),
        })
    except TaskDomainError as exc:
        return _domain_error(exc)
    except IntegrityError:
        return _error(
            "时间图标签保存失败，请刷新后重试",
            status=409,
            code="TODO_CATEGORY_CONFLICT",
        )


@csrf_exempt
@require_http_methods(["PATCH"])
def task_todo_category(request, task_id: int):
    try:
        user_id = request_user_id(request)
        if not user_id:
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        workspace_obj = get_or_create_workspace(request)
        task = _task_queryset().filter(pk=task_id, is_deleted=False, is_task=True).first()
        if task is None or not can_view_task(request, task, workspace_obj) or not task_belongs_to_personal_work(task, user_id, request=request):
            raise TaskDomainError(
                "任务不存在或无权查看",
                code="TASK_NOT_FOUND",
                status=404,
            )
        category_id = _parse_optional_id(
            payload.get("categoryId"),
            field="时间图标签ID",
        )
        day = todo_timeline.effective_date(payload.get("effectiveDate"))
        with transaction.atomic():
            _lock_todo_category_template(user_id, enable_daily=payload.get("dailyArrangement") is True)
            categories, assignments = todo_timeline.state_for_date(user_id, day, daily=payload.get("dailyArrangement") is True)
            todo_timeline.check_revision(assignments, payload)
            if category_id is None:
                assignments.pop(task.pk, None)
            else:
                category = _todo_category_from_state(categories, category_id)
                _validate_todo_parent_chain(categories, assignments, parent_id=category.pk, task_id=task.pk)
                todo_timeline.retain_other_entry(assignments, task.pk)
                assignments[task.pk] = category.pk
            todo_timeline.set_parent({row.pk: row for row in categories}, assignments, ("task", task.pk),
                                     ("category", category_id) if category_id else ("day", None))
            _place_new_todo_node(request, categories, assignments, ("task", task.pk),
                                 ("category", category_id) if category_id else ("day", None))
            timeline_version = todo_timeline.save_state(user_id, day, categories, assignments, request_actor_id(request))
        return JsonResponse({
            "ok": True,
            "taskId": str(task.pk),
            "categoryId": str(category_id) if category_id is not None else "",
            "placementChanges": [todo_timeline.placement_payload(task.pk, assignments.placements[task.pk])],
            "timelineVersion": _todo_response_version(request, timeline_version),
        })
    except TaskDomainError as exc:
        return _domain_error(exc)


@csrf_exempt
@require_http_methods(["POST"])
def todo_timeline_nodes_move(request):
    try:
        user_id = request_user_id(request)
        if not user_id:
            raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        day = todo_timeline.effective_date(payload.get("effectiveDate"))
        from .daily_node_transfer import is_cross_arrangement, transfer_request
        if is_cross_arrangement(payload):
            return transfer_request(request, payload, action="move")
        for key in ("sourceDate", "targetDate"):
            if key in payload:
                todo_timeline.effective_date(payload[key])
        def reference(value, *, target=False):
            if not isinstance(value, dict):
                raise TaskDomainError("无效的时序节点", code="INVALID_TODO_NODE")
            kind = value.get("kind")
            if not isinstance(kind, str):
                raise TaskDomainError("无效的时序节点", code="INVALID_TODO_NODE")
            if target and kind in {"other", "day"}:
                return (kind, None)
            if kind not in {"task", "category"}:
                raise TaskDomainError("不能移动时序视图外的节点", code="INVALID_TODO_NODE")
            node_id = _parse_optional_id(value.get("id"), field="时序节点ID")
            if node_id is None:
                raise TaskDomainError("无效的时序节点", code="INVALID_TODO_NODE")
            return ("other-task" if target and kind == "task" and value.get("otherReference") is True else kind, node_id)
        raw_sources = payload.get("sources")
        if not isinstance(raw_sources, list) or not 1 <= len(raw_sources) <= 500:
            raise TaskDomainError("请选择要移动的节点", code="INVALID_TODO_NODE")
        sources = list(dict.fromkeys(reference(item) for item in raw_sources))
        target = reference(payload.get("target"), target=True)
        workspace_obj = get_or_create_workspace(request)
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_todo_category_template(user_id, enable_daily=payload.get("dailyArrangement") is True)
            categories, assignments = todo_timeline.state_for_date(user_id, day, daily=payload.get("dailyArrangement") is True)
            todo_timeline.check_revision(assignments, payload, required=True)
            category_ids = {row.pk for row in categories}
            for kind, node_id in [*sources, target]:
                if kind == "category" and node_id not in category_ids:
                    raise TaskDomainError("时间图标签不存在或已删除", code="TODO_CATEGORY_NOT_FOUND", status=404)
            needed_tasks = {node_id for kind, node_id in [*sources, target] if kind in {"task", "other-task"}}
            needed_tasks.update(row.content_task_id for row in categories
                                if getattr(row, "content_task_id", None)
                                and ("category", row.pk) in [*sources, target])
            raw_day_ids = payload.get("dayTaskIds", [])
            if not isinstance(raw_day_ids, list) or len(raw_day_ids) > 5000:
                raise TaskDomainError("无效的时序任务列表", code="INVALID_TODO_NODE")
            day_ids = list(dict.fromkeys(_parse_optional_id(value, field="时序任务ID") for value in raw_day_ids))
            if None in day_ids:
                raise TaskDomainError("无效的时序任务列表", code="INVALID_TODO_NODE")
            # Recheck visibility and queue membership on the server, including
            # guessed IDs; a private placement never grants content permission.
            all_ids = set(assignments.placements) | needed_tasks | set(day_ids) | {
                row.parent_task_id for row in categories if row.parent_task_id
            }
            tasks = list(_task_queryset().filter(pk__in=all_ids, is_deleted=False, is_task=True))
            from .personal_master_tree import visible_master_task_ids
            readable = [task for task in tasks if can_view_task(request, task, workspace_obj)]
            visible_ids = visible_master_task_ids(user_id, readable, categories, assignments)
            if not needed_tasks.issubset(visible_ids):
                raise TaskDomainError("任务不存在或不属于个人工作", code="TASK_NOT_FOUND", status=404)
            before_timeline = todo_audit.snapshot(categories, assignments)
            if assignments.daily:
                if any(kind in {"task", "other-task"} and (pk not in assignments.placements
                        or assignments.placements[pk].get("hidden")) for kind, pk in [*sources, target]):
                    raise TaskDomainError("该日期的位置已变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)
            else:
                for index, task_id in enumerate([*(pk for pk in day_ids if pk in visible_ids), *sorted(needed_tasks)]):
                    assignments.placements.setdefault(task_id, {"parentTaskId": None, "categoryId": None, "sortOrder": 100000 + index})
            todo_timeline.move_nodes(categories, assignments, sources, target,
                                     payload.get("placement", "inside"), MAX_CATEGORY_DEPTH)
            todo_audit.record(request, day, "move", before_timeline, categories, assignments)
            timeline_version = todo_timeline.save_state(user_id, day, categories, assignments, request_actor_id(request))
            timeline_version = _todo_response_version(request, timeline_version)
            changes = [todo_timeline.placement_payload(task_id, {
                **placement, "parentTaskId": placement.get("parentTaskId") if placement.get("parentTaskId") in visible_ids else None,
            }) for task_id, placement in assignments.placements.items() if task_id in visible_ids]
        return JsonResponse({"ok": True, "timelineVersion": timeline_version, "placementChanges": changes,
            "staleDayTaskIds": [str(pk) for pk in day_ids if pk not in visible_ids]})
    except TaskDomainError as exc:
        return _domain_error(exc)


FIXED_USER_VIEWS = (
    ("personal", "个人工作"),
    ("department", "部门任务"),
    ("company", "公司任务"),
)


def _user_view_contents(view: TaskUserView):
    if view.key == "personal":
        namespace = {
            "tree_scope": TaskItem.ORIGIN_PERSON,
            "tree_user_id": view.owner_user_id,
            "tree_view__isnull": True,
        }
    else:
        namespace = {"tree_view": view}
    return (
        TaskCategory.objects.filter(**namespace, is_active=True),
        TaskTreeNode.objects.filter(**namespace, is_deleted=False),
    )


def _user_views(request) -> list[TaskUserView]:
    user_id = request_user_id(request)
    if not user_id:
        raise TaskDomainError("请先登录", code="USER_REQUIRED", status=401)
    for index, (key, name) in enumerate(FIXED_USER_VIEWS):
        TaskUserView.objects.get_or_create(
            owner_user_id=user_id, key=key,
            defaults={"name": name, "sort_order": index},
        )
    views = list(TaskUserView.objects.filter(
        owner_user_id=user_id, is_deleted=False,
    ).exclude(key__in=["todo_timeline", "others", "memo"]).prefetch_related("permissions").order_by("sort_order", "id"))
    department_ids = [str(value) for value in user_department_ids(user_id)]
    shared = [row for row in TaskUserView.objects.filter(
        is_deleted=False, key="",
    ).exclude(owner_user_id=user_id).filter(
        Q(permissions__scope_type="employee", permissions__target_id=user_id)
        | Q(permissions__scope_type="department", permissions__target_id__in=department_ids)
        | Q(permissions__scope_type="departmentSub", permissions__target_id__in=user_department_scope_ids(request))
    ).distinct().prefetch_related("permissions")
        if user_view_permission_level(request, row.pk)]
    preferences = {row.view_id: row for row in TaskUserViewPreference.objects.filter(
        user_id=user_id, view_id__in=[row.pk for row in shared],
    )}
    shared.sort(key=lambda row: (
        preferences[row.pk].sort_order if row.pk in preferences else 1000000 + row.pk,
        row.pk,
    ))
    for row in shared:
        preference = preferences.get(row.pk)
        row.reader_hidden = preference.is_hidden if preference else False
        row.reader_sort_order = preference.sort_order if preference else 1000000 + row.pk
    views.extend(shared)
    views.sort(key=lambda row: (
        row.sort_order if row.owner_user_id == user_id else row.reader_sort_order,
        row.pk,
    ))
    from .task_document_workspace import enabled as documents_enabled, view_content_counts
    if documents_enabled(get_or_create_workspace(request)):
        counts = view_content_counts([view for view in views if view.owner_user_id == user_id])
        for view in views:
            view.content_count = counts.get(view.pk, 0)
        return views
    custom_ids = [view.pk for view in views if not view.key and view.owner_user_id == user_id]
    if custom_ids:
        category_counts = dict(TaskCategory.objects.filter(
            tree_view_id__in=custom_ids, is_active=True,
        ).values("tree_view_id").annotate(total=Count("pk")).values_list("tree_view_id", "total"))
        node_counts = dict(TaskTreeNode.objects.filter(
            tree_view_id__in=custom_ids, is_deleted=False,
        ).values("tree_view_id").annotate(total=Count("pk")).values_list("tree_view_id", "total"))
        for view in views:
            view.content_count = category_counts.get(view.pk, 0) + node_counts.get(view.pk, 0)
    for view in views:
        if view.key == "personal" and view.owner_user_id == user_id:
            categories, nodes = _user_view_contents(view)
            view.content_count = categories.count() + nodes.count()
    return views


def _serialize_user_view(view: TaskUserView, *, user_id: str = "") -> dict:
    owned = not user_id or view.owner_user_id == user_id
    content_count = getattr(view, "content_count", None)
    if content_count is None:
        if owned and view.key in ("", "personal"):
            from .task_document_workspace import enabled as documents_enabled, view_content_counts
            if documents_enabled():
                content_count = view_content_counts([view]).get(view.pk, 0)
            else:
                categories, nodes = _user_view_contents(view)
                content_count = categories.count() + nodes.count()
        else:
            content_count = 0
    return {
        "id": (view.key if owned else "") or f"custom:{view.pk}",
        "viewId": str(view.pk),
        "key": view.key,
        "name": "个人工作" if view.key == "personal" else view.name,
        "rootName": "个人工作" if view.key == "personal" else view.root_name,
        "ownerUserId": view.owner_user_id,
        "sortOrder": view.sort_order if owned else getattr(view, "reader_sort_order", 1000000 + view.pk),
        "hidden": view.is_hidden if owned else getattr(view, "reader_hidden", False),
        "fixed": not owned or view.key not in ("", "personal"),
        "canEditView": owned and view.key == "",
        "canRenameView": owned and not view.key,
        "canDeleteView": owned and view.key == "",
        "permissions": ([
            {"permissionLevel": rule.permission_level, "scopeType": rule.scope_type,
             "targetId": rule.target_id, "targetName": rule.target_name}
            for rule in view.permissions.all()
        ] if owned and view.key == "" else []),
        "contentCount": content_count,
    }


@csrf_exempt
@require_http_methods(["GET", "POST", "PATCH"])
def user_views(request):
    try:
        if request.method == "GET":
            _org_snapshot(request, required=True)
        views = _user_views(request)
        if request.method == "GET":
            return JsonResponse({"ok": True, "items": [
                _serialize_user_view(row, user_id=request_user_id(request)) for row in views
            ]})
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        if request.method == "POST":
            name = str(payload.get("name") or "").strip()
            if not name or len(name) > 60:
                raise TaskDomainError("视图名称须为1到60个字", code="INVALID_VIEW_NAME")
            try:
                row = TaskUserView.objects.create(
                    owner_user_id=request_user_id(request), name=name,
                    sort_order=max((
                        view.sort_order if view.owner_user_id == request_user_id(request)
                        else view.reader_sort_order
                        for view in views
                    ), default=-1) + 1,
                )
            except IntegrityError:
                raise TaskDomainError("视图名称已存在", code="VIEW_NAME_CONFLICT", status=409) from None
            return JsonResponse({"ok": True, "item": _serialize_user_view(row, user_id=request_user_id(request))}, status=201)
        ordered_ids = payload.get("ids")
        if not isinstance(ordered_ids, list) or len(ordered_ids) != len(views):
            raise TaskDomainError("视图顺序与现有视图不一致，请刷新后重试", code="VIEW_ORDER_CONFLICT", status=409)
        by_id = {(row.key if row.owner_user_id == request_user_id(request) else "") or f"custom:{row.pk}": row for row in views}
        if len(set(ordered_ids)) != len(views) or set(ordered_ids) != set(by_id):
            raise TaskDomainError("视图顺序无效", code="INVALID_VIEW_ORDER")
        with transaction.atomic():
            for index, key in enumerate(ordered_ids):
                row = by_id[key]
                if row.owner_user_id == request_user_id(request):
                    row.sort_order = index
                else:
                    preference, _ = TaskUserViewPreference.objects.get_or_create(
                        view=row, user_id=request_user_id(request),
                    )
                    preference.sort_order = index
                    preference.save(update_fields=["sort_order"])
                    row.reader_sort_order = index
            TaskUserView.objects.bulk_update(
                [row for row in views if row.owner_user_id == request_user_id(request)], ["sort_order"],
            )
        return JsonResponse({"ok": True, "items": [
            _serialize_user_view(by_id[key], user_id=request_user_id(request)) for key in ordered_ids
        ]})
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


def _delete_user_view(request, view_id: int) -> JsonResponse:
    from .view_deletion import delete_view
    return delete_view(request, view_id)


def _normalize_user_view_permissions(
    raw,
    *,
    employees: Iterable[dict],
    allow_exclusions: bool = False,
    separate_levels: bool = False,
) -> list[dict]:
    if not isinstance(raw, list):
        raise TaskDomainError("视图权限必须是数组", code="INVALID_VIEW_PERMISSION")
    employee_names = _canonical_employee_map(employees)
    ranks = {"view": 1, "manage": 2}
    result_by_target: dict[tuple[str, str], dict] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise TaskDomainError("视图权限格式错误", code="INVALID_VIEW_PERMISSION")
        level = str(
            item.get("permissionLevel")
            or item.get("level")
            or item.get("permission")
            or ""
        ).strip().lower()
        if level in {"edit", "admin", "manager", "编辑", "管理"}:
            level = "manage"
        elif level in {"read", "viewer", "查看"}:
            level = "view"
        if level not in ranks:
            raise TaskDomainError("视图权限级别无效", code="INVALID_VIEW_PERMISSION")

        scope = str(item.get("scopeType") or item.get("type") or "").strip().lower()
        if scope in {"person", "employee", "user"}:
            scope = "employee"
        elif scope == "excludedemployee" and allow_exclusions:
            scope = "excludedEmployee"
        elif scope in {"department", "dept", "departmentsub"}:
            # Old clients/saved grants remain readable, without recursive scope.
            scope = "department"
        else:
            raise TaskDomainError("视图权限范围无效", code="INVALID_VIEW_PERMISSION")
        target_id = str(item.get("targetId") or item.get("id") or "").strip()
        if not target_id or len(target_id) > 64:
            raise TaskDomainError("视图权限目标无效", code="INVALID_VIEW_PERMISSION")

        if scope in {"employee", "excludedEmployee"}:
            if target_id not in employee_names:
                raise TaskDomainError(
                    "视图权限人员不存在、已离职或账号已停用",
                    code="INVALID_VIEW_PERMISSION",
                )
            target_name = employee_names[target_id]
        else:
            try:
                department = selectable_task_departments().get(pk=int(target_id))
            except (TaskDepartment.DoesNotExist, TypeError, ValueError):
                raise TaskDomainError(
                    "视图权限应用部门不存在或已停用",
                    code="INVALID_VIEW_PERMISSION",
                ) from None
            target_id = str(department.pk)
            target_name = department.name

        key = (scope, target_id, level) if separate_levels else (scope, target_id)
        existing = result_by_target.get(key)
        if existing is not None and ranks[existing["level"]] >= ranks[level]:
            continue
        result_by_target[key] = {
            "level": level,
            "scope": scope,
            "targetId": target_id,
            "targetName": target_name,
        }
    return list(result_by_target.values())


@csrf_exempt
@require_http_methods(["PATCH", "DELETE"])
def user_view_item(request, view_id: int):
    try:
        if request.method == "DELETE":
            return _delete_user_view(request, view_id)
        row = TaskUserView.objects.filter(pk=view_id, is_deleted=False).prefetch_related("permissions").first()
        if row is None:
            raise TaskDomainError("视图不存在", code="VIEW_NOT_FOUND", status=404)
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        owned = row.owner_user_id == request_user_id(request)
        if not owned and (
            set(payload) - {"hidden", "revision", "orgRevision"}
            or "hidden" not in payload
            or not user_view_permission_level(request, view_id)
        ):
            raise TaskDomainError("视图不存在", code="VIEW_NOT_FOUND", status=404)
        if "permissions" in payload and row.key != "":
            raise TaskDomainError("固定视图不能分配权限", code="FIXED_VIEW", status=403)
        if "name" in payload and row.key:
            raise TaskDomainError("固定视图不能改名", code="FIXED_VIEW", status=403)
        permissions = None
        workspace_obj = None
        org_revision = None
        if "permissions" in payload:
            workspace_obj = get_or_create_workspace(request)
            _lock_revision(payload, workspace_obj)
            _departments, employees, org_revision = _preflight_directory_mutation(
                request, payload, scope_employees=False,
            )
            permissions = _normalize_user_view_permissions(
                payload["permissions"], employees=employees,
            )
        updates = []
        document_update = {}
        if "name" in payload:
            name = str(payload["name"] or "").strip()
            if not name or len(name) > 60:
                raise TaskDomainError("视图名称须为1到60个字", code="INVALID_VIEW_NAME")
            row.name = name
            updates.append("name")
        if "rootName" in payload:
            if row.key:
                raise TaskDomainError("当前视图的根节点不能改名", code="FIXED_ROOT", status=403)
            root_name = str(payload["rootName"] or "").strip()
            if not root_name or len(root_name) > 80:
                raise TaskDomainError("根标签名称须为1到80个字", code="INVALID_ROOT_NAME")
            row.root_name = root_name
            updates.append("root_name")
        if "hidden" in payload:
            if not isinstance(payload["hidden"], bool):
                raise TaskDomainError("隐藏状态须为布尔值", code="INVALID_VIEW_HIDDEN")
            current_hidden = row.is_hidden if owned else TaskUserViewPreference.objects.filter(
                view=row, user_id=request_user_id(request),
            ).values_list("is_hidden", flat=True).first() is True
            if payload["hidden"] and not current_hidden and sum(
                not view.is_hidden if view.owner_user_id == request_user_id(request)
                else not getattr(view, "reader_hidden", False)
                for view in _user_views(request)
            ) <= 1:
                raise TaskDomainError("至少保留一个显示的视图", code="LAST_VISIBLE_VIEW", status=409)
            if owned:
                row.is_hidden = payload["hidden"]
                updates.append("is_hidden")
            else:
                preference, _ = TaskUserViewPreference.objects.get_or_create(
                    view=row, user_id=request_user_id(request),
                )
                preference.is_hidden = payload["hidden"]
                preference.save(update_fields=["is_hidden"])
                row.reader_hidden = preference.is_hidden
                row.reader_sort_order = preference.sort_order
        try:
            with transaction.atomic():
                if permissions is not None:
                    workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
                    _lock_revision(payload, workspace_obj)
                    _refresh_directory_mutation(request, payload, org_revision, scope_employees=False)
                    TaskUserViewPermission.objects.filter(view=row).delete()
                    TaskUserViewPermission.objects.bulk_create([
                        TaskUserViewPermission(
                            view=row, permission_level=rule["level"],
                            scope_type=rule["scope"], target_id=rule["targetId"],
                            target_name=rule["targetName"],
                        ) for rule in permissions
                    ])
                    bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
                if updates:
                    if "root_name" in updates:
                        from .task_document_workspace import enabled as documents_enabled
                        if documents_enabled():
                            from .task_document_lifecycle import rename_root
                            document_update = rename_root(request, row)
                    row.save(update_fields=updates)
        except IntegrityError:
            raise TaskDomainError("视图名称已存在", code="VIEW_NAME_CONFLICT", status=409) from None
        if permissions is not None:
            row = TaskUserView.objects.prefetch_related("permissions").get(pk=row.pk)
        response = {"ok": True, "item": _serialize_user_view(row, user_id=request_user_id(request)), **document_update}
        if permissions is not None:
            response["revision"] = str(workspace_obj.revision)
        return JsonResponse(response)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


def _lock_revision(payload: dict, workspace: TaskWorkspace, *, task_content_only=False, node_transfer=False) -> None:
    expected = payload.get("revision")
    if expected in (None, ""):
        raise TaskDomainError(
            "缺少任务数据版本，请刷新后重试",
            code="WORKSPACE_REVISION_REQUIRED",
            status=409,
        )
    # Content PATCHes and guarded position transfers still supply their
    # snapshot revision, but their object versions detect actual conflicts.
    if ((task_content_only or node_transfer) and len(str(expected)) <= 19
            and str(expected).isascii() and str(expected).isdigit() and int(expected) <= workspace.revision):
        return
    if str(expected) != str(workspace.revision):
        raise TaskDomainError("任务数据已被其他人修改，请刷新后重试", code="REVISION_CONFLICT", status=409)


def _lock_org_revision(payload: dict, current_revision: int, *, node_transfer=False) -> None:
    expected = payload.get("orgRevision")
    # Revision zero is a valid initial Auth snapshot. Missing values are
    # rejected. All ordinary writes retain exact organization-version checks.
    if expected in (None, ""):
        raise TaskDomainError(
            "缺少组织架构版本，请刷新后重试",
            code="ORG_REVISION_REQUIRED",
            status=409,
        )
    # Moving existing positions does not submit employee/permission selections.
    # Its source and destination are reauthorized against the fresh directory
    # under the workspace lock; an older browser directory alone is harmless.
    if (node_transfer and len(str(expected)) <= 19 and str(expected).isascii()
            and str(expected).isdigit() and int(expected) <= current_revision):
        return
    if str(expected) != str(current_revision):
        raise TaskDomainError("组织架构已发生变化，请刷新后重试", code="ORG_REVISION_CONFLICT", status=409)


def _preflight_directory_mutation(
    request,
    payload: dict,
    *,
    node_transfer=False,
    scope_employees=True,
) -> tuple[list[dict], list[dict], int]:
    departments, employees, org_revision = _org_snapshot(request, required=True, scope_employees=scope_employees)
    _lock_org_revision(payload, org_revision, node_transfer=node_transfer)
    return departments, employees, org_revision


def _uses_transfer_node_versions(payload: dict, sources: list[dict]) -> bool:
    """Opt in only when all modern source positions have their own version.

    Legacy categories have no position version and keep the strict global
    revision contract. Merely omitting a version must never relax that contract.
    """
    if "destinationNodeVersions" not in payload or any(source["kind"] != "task" for source in sources):
        return False
    versions = payload["destinationNodeVersions"]
    if not isinstance(versions, dict) or len(versions) > 2:
        raise TaskDomainError("目标位置版本格式错误", code="INVALID_TRANSFER_VERSIONS")
    for source in sources:
        if source.get("nodeVersion") in (None, ""):
            raise TaskDomainError("缺少任务节点版本，请刷新后重试", code="TASK_NODE_VERSION_REQUIRED", status=409)
    return True


def _lock_transfer_destination(payload, *, parent_node, category, anchor_kind, anchor_id):
    """Check both the insertion parent and the before/after anchor, in-lock.

    Exact key matching also catches an anchor moved to a different parent,
    rather than silently applying the old drag to its new container.
    """
    rows = {str(parent_node.pk): parent_node} if parent_node is not None else {}
    if anchor_kind == "node":
        rows[str(anchor_id)] = _task_node_by_id(anchor_id)
    supplied = payload["destinationNodeVersions"]
    if category is not None or anchor_kind not in (None, "node") or set(supplied) != set(rows):
        raise TaskDomainError("目标位置已发生变化，请重新选择落点", code="TRANSFER_TARGET_CONFLICT", status=409)
    if any(str(supplied[key]) != str(row.version) for key, row in rows.items()):
        raise TaskDomainError("目标位置已发生变化，请重新选择落点", code="TRANSFER_TARGET_CONFLICT", status=409)


def _refresh_directory_mutation(
    request,
    payload: dict,
    expected_org_revision: int,
    *,
    scope_employees: bool = True,
) -> tuple[list[dict], list[dict], int]:
    departments, employees, org_revision = _refresh_org_snapshot(
        request,
        expected_org_revision,
        required=True,
        scope_employees=scope_employees,
    )
    _lock_org_revision(payload, org_revision)
    # Any tree ACL or cached occurrence may change while waiting for the lock.
    _clear_task_permission_caches(request)
    return departments, employees, org_revision


def _lock_task_version(payload: dict, task: TaskItem) -> None:
    submitted = payload.get("version")
    if submitted in (None, ""):
        raise TaskDomainError(
            "缺少任务版本，请刷新后重试",
            code="TASK_VERSION_REQUIRED",
            status=409,
        )
    if str(submitted) != str(task.version):
        raise TaskDomainError(
            "任务已被其他人修改，请刷新后重试",
            code="TASK_VERSION_CONFLICT",
            status=409,
        )


def _lock_task_node_version(
    payload: dict,
    node: TaskTreeNode,
    *,
    required: bool = True,
) -> None:
    submitted, present = _payload_value(payload, "nodeVersion", "version")
    if not present or submitted in (None, ""):
        if not required:
            return
        raise TaskDomainError(
            "缺少任务节点版本，请刷新后重试",
            code="TASK_NODE_VERSION_REQUIRED",
            status=409,
        )
    if str(submitted) != str(node.version):
        raise TaskDomainError(
            "任务节点已被其他人修改，请刷新后重试",
            code="TASK_NODE_VERSION_CONFLICT",
            status=409,
        )


def _task_by_id(task_id: int) -> TaskItem:
    try:
        return TaskItem.objects.select_for_update().prefetch_related(
            "assignees",
            "participants",
            "recipients",
            "tag__permissions",
            "tag__parent__permissions",
        ).get(pk=task_id, is_deleted=False)
    except TaskItem.DoesNotExist:
        raise TaskDomainError("任务不存在或已删除", code="TASK_NOT_FOUND", status=404) from None


def _task_node_by_id(node_id: int, *, for_update: bool = True) -> TaskTreeNode:
    queryset = TaskTreeNode.objects
    if for_update:
        # PostgreSQL cannot lock the nullable side of the outer joins produced
        # by parent/category/tree-department select_related paths.
        queryset = queryset.select_for_update().select_related("task")
    else:
        queryset = queryset.select_related(
            "task",
            "task__category",
            "task__origin_department",
            "task__tree_department",
            "parent_node",
            "parent_node__task",
            "category",
            "tree_department",
        )
    try:
        return queryset.prefetch_related(
            "task__assignees",
            "task__recipients",
        ).get(
            pk=node_id,
            is_deleted=False,
            task__is_deleted=False,
        )
    except TaskTreeNode.DoesNotExist:
        raise TaskDomainError(
            "任务节点不存在或已删除",
            code="TASK_NODE_NOT_FOUND",
            status=404,
        ) from None


def _task_node_for_legacy_task(
    task: TaskItem,
    namespace: tuple[str, int | None, str],
    *,
    for_update: bool = False,
) -> TaskTreeNode | None:
    queryset = TaskTreeNode.objects.filter(
        task=task,
        is_deleted=False,
        tree_scope=namespace[0],
        tree_department_id=namespace[1],
        tree_user_id=namespace[2],
        tree_view_id=namespace[3],
    ).order_by("id")
    if for_update:
        queryset = queryset.select_for_update()
    return queryset.first()


def _category_from_id(category_id: int, *, for_update: bool = False) -> TaskCategory:
    queryset = TaskCategory.objects.select_related(
        "parent", "parent_node", "parent_node__task", "tree_department",
    )
    if for_update:
        # Avoid locking through the nullable parent outer join on PostgreSQL.
        queryset = TaskCategory.objects.select_for_update()
    try:
        return queryset.get(pk=category_id, is_active=True)
    except TaskCategory.DoesNotExist:
        raise TaskDomainError(
            "标签不存在或已停用",
            code="CATEGORY_NOT_FOUND",
            status=404,
        ) from None


def _move_placement(payload: dict) -> str:
    placement = str(payload.get("placement") or MOVE_PLACEMENT_INSIDE).strip().lower()
    if placement not in VALID_MOVE_PLACEMENTS:
        raise TaskDomainError(
            "节点放置方式必须是放入、之前或之后",
            code="INVALID_MOVE_PLACEMENT",
        )
    return placement


def _move_target_kind(payload: dict) -> str:
    raw_kind = str(payload.get("targetType") or "").strip().lower()
    aliases = {
        "task": "task",
        "category": "category",
        "classification": "category",
    }
    kind = aliases.get(raw_kind)
    if not kind:
        raise TaskDomainError(
            "同级移动必须指定任务或标签锚点",
            code="INVALID_MOVE_TARGET",
        )
    return kind


def _root_container(namespace: tuple[str, int | None, str]) -> tuple:
    return ("root", namespace[0], namespace[1], namespace[2], namespace[3])


def _task_container(task: TaskItem) -> tuple:
    namespace = task_tree_namespace(task)
    if namespace is None:
        raise TaskDomainError("任务的任务树归属无效", code="INVALID_TREE_SCOPE")
    if task.parent_id is not None:
        return ("task", int(task.parent_id))
    if task.category_id is not None:
        return ("category", int(task.category_id))
    return _root_container(namespace)


def _category_container(category: TaskCategory) -> tuple:
    namespace = category_tree_namespace(category)
    if namespace is None:
        raise TaskDomainError("标签的任务树归属无效", code="INVALID_TREE_SCOPE")
    if category.parent_id is not None:
        return ("category", int(category.parent_id))
    if category.parent_node_id is not None:
        return ("node", int(category.parent_node_id))
    return _root_container(namespace)


def _task_destination_container(
    namespace: tuple[str, int | None, str],
    *,
    parent: TaskItem | None,
    category: TaskCategory | None,
) -> tuple:
    if parent is not None:
        return ("task", int(parent.pk))
    if category is not None:
        return ("category", int(category.pk))
    return _root_container(namespace)


def _category_destination_container(
    namespace: tuple[str, int | None, str],
    parent: TaskCategory | None,
    parent_node: TaskTreeNode | None = None,
) -> tuple:
    if parent is not None and parent_node is not None:
        raise TaskDomainError("标签节点只能有一个上级", code="INVALID_CATEGORY_PARENT")
    if parent is not None:
        return ("category", int(parent.pk))
    if parent_node is not None:
        return ("node", int(parent_node.pk))
    return _root_container(namespace)


def _container_members(
    container: tuple,
    *,
    exclude: tuple[str, int] | None = None,
    for_update: bool = False,
) -> list[tuple[str, TaskCategory | TaskItem]]:
    kind = container[0]
    category_rows = TaskCategory.objects.none()
    task_rows = TaskItem.objects.none()
    if kind == "root":
        _, scope, department_id, user_id, view_id = container
        category_rows = TaskCategory.objects.filter(
            parent__isnull=True,
            parent_node__isnull=True,
            is_active=True,
            tree_scope=scope,
            tree_department_id=department_id,
            tree_user_id=user_id,
            tree_view_id=view_id,
        )
        task_rows = TaskItem.objects.filter(
            parent__isnull=True,
            category__isnull=True,
            is_deleted=False,
            tree_scope=scope,
            tree_department_id=department_id,
            tree_user_id=user_id,
        )
    elif kind == "category":
        category_id = int(container[1])
        category_rows = TaskCategory.objects.filter(
            parent_id=category_id,
            parent_node__isnull=True,
            is_active=True,
        )
        task_rows = TaskItem.objects.filter(
            parent__isnull=True,
            category_id=category_id,
            is_deleted=False,
        )
    elif kind == "task":
        task_rows = TaskItem.objects.filter(
            parent_id=int(container[1]),
            is_deleted=False,
        )
    else:
        raise TaskDomainError("节点容器无效", code="INVALID_MOVE_TARGET")

    if exclude:
        exclude_kind, exclude_id = exclude
        if exclude_kind == "category":
            category_rows = category_rows.exclude(pk=exclude_id)
        elif exclude_kind == "task":
            task_rows = task_rows.exclude(pk=exclude_id)
    if for_update:
        category_rows = category_rows.select_for_update()
        task_rows = task_rows.select_for_update()

    members = [
        *(("category", row) for row in category_rows),
        *(("task", row) for row in task_rows),
    ]
    return sorted(
        members,
        key=lambda member: (
            int(member[1].sort_order),
            0 if member[0] == "category" else 1,
            int(member[1].pk),
        ),
    )


def _reindex_container_members(
    members: list[tuple[str, TaskCategory | TaskItem]],
) -> None:
    categories = []
    tasks = []
    for sort_order, (kind, row) in enumerate(members):
        if int(row.sort_order) == sort_order:
            continue
        row.sort_order = sort_order
        if kind == "category":
            categories.append(row)
        else:
            tasks.append(row)
    if categories:
        TaskCategory.objects.bulk_update(categories, ["sort_order"])
    if tasks:
        TaskItem.objects.bulk_update(tasks, ["sort_order"])


def _next_container_sort_order(container: tuple) -> int:
    members = _container_members(container, for_update=True)
    return max((int(row.sort_order) for _kind, row in members), default=-1) + 1


def _place_moved_member(
    *,
    source_kind: str,
    source: TaskCategory | TaskItem,
    old_container: tuple,
    destination_container: tuple,
    placement: str,
    anchor_kind: str | None = None,
    anchor_id: int | None = None,
) -> None:
    source_ref = (source_kind, int(source.pk))
    if old_container == destination_container and placement == MOVE_PLACEMENT_INSIDE:
        return

    if old_container != destination_container:
        old_members = _container_members(
            old_container,
            exclude=source_ref,
            for_update=True,
        )
        _reindex_container_members(old_members)

    destination_members = _container_members(
        destination_container,
        exclude=source_ref,
        for_update=True,
    )
    insert_at = len(destination_members)
    if placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}:
        anchor_ref = (str(anchor_kind or ""), int(anchor_id or 0))
        anchor_index = next(
            (
                index
                for index, (kind, row) in enumerate(destination_members)
                if (kind, int(row.pk)) == anchor_ref
            ),
            None,
        )
        if anchor_index is None:
            raise TaskDomainError(
                "排序锚点不在目标容器中，请刷新后重试",
                code="MOVE_ANCHOR_CHANGED",
                status=409,
            )
        insert_at = anchor_index + (1 if placement == MOVE_PLACEMENT_AFTER else 0)
    destination_members.insert(insert_at, (source_kind, source))
    _reindex_container_members(destination_members)


def _task_node_container(node: TaskTreeNode) -> tuple:
    namespace = task_node_tree_namespace(node)
    if namespace is None:
        raise TaskDomainError("任务节点的任务树归属无效", code="INVALID_TREE_SCOPE")
    if node.parent_node_id is not None:
        return ("node", int(node.parent_node_id))
    if node.category_id is not None:
        return ("category", int(node.category_id))
    return _root_container(namespace)


def _task_node_destination_container(
    namespace: tuple[str, int | None, str],
    *,
    parent_node: TaskTreeNode | None,
    category: TaskCategory | None,
) -> tuple:
    if parent_node is not None:
        return ("node", int(parent_node.pk))
    if category is not None:
        return ("category", int(category.pk))
    return _root_container(namespace)


def _task_node_container_members(
    container: tuple,
    *,
    exclude: tuple[str, int] | None = None,
    for_update: bool = False,
) -> list[tuple[str, TaskCategory | TaskTreeNode | TaskItem]]:
    kind = container[0]
    category_rows = TaskCategory.objects.none()
    node_rows = TaskTreeNode.objects.none()
    if kind == "root":
        _, scope, department_id, user_id, view_id = container
        category_rows = TaskCategory.objects.filter(
            parent__isnull=True,
            parent_node__isnull=True,
            is_active=True,
            tree_scope=scope,
            tree_department_id=department_id,
            tree_user_id=user_id,
            tree_view_id=view_id,
        )
        node_rows = TaskTreeNode.objects.filter(
            parent_node__isnull=True,
            category__isnull=True,
            is_deleted=False,
            task__is_deleted=False,
            tree_scope=scope,
            tree_department_id=department_id,
            tree_user_id=user_id,
            tree_view_id=view_id,
        )
    elif kind == "category":
        category_id = int(container[1])
        category_rows = TaskCategory.objects.filter(
            parent_id=category_id,
            parent_node__isnull=True,
            is_active=True,
        )
        node_rows = TaskTreeNode.objects.filter(
            parent_node__isnull=True,
            category_id=category_id,
            is_deleted=False,
            task__is_deleted=False,
        )
    elif kind == "node":
        category_rows = TaskCategory.objects.filter(
            parent__isnull=True,
            parent_node_id=int(container[1]),
            is_active=True,
        )
        node_rows = TaskTreeNode.objects.filter(
            parent_node_id=int(container[1]),
            is_deleted=False,
            task__is_deleted=False,
        )
    else:
        raise TaskDomainError("任务节点容器无效", code="INVALID_MOVE_TARGET")

    if exclude:
        exclude_kind, exclude_id = exclude
        if exclude_kind == "category":
            category_rows = category_rows.exclude(pk=exclude_id)
        elif exclude_kind == "node":
            node_rows = node_rows.exclude(pk=exclude_id)
    if for_update:
        category_rows = category_rows.select_for_update()
        node_rows = node_rows.select_for_update()

    members = [
        *(("category", row) for row in category_rows),
        *(("node", row) for row in node_rows),
    ]
    return sorted(
        members,
        key=lambda member: (
            int(member[1].sort_order),
            0 if member[0] == "category" else 1,
            int(member[1].pk),
        ),
    )


def _reindex_task_node_container_members(
    members: list[tuple[str, TaskCategory | TaskTreeNode | TaskItem]],
    *,
    actor_id: str,
) -> None:
    categories: list[TaskCategory] = []
    nodes: list[TaskTreeNode] = []
    now = timezone.now()
    for sort_order, (kind, row) in enumerate(members):
        if int(row.sort_order) == sort_order:
            continue
        row.sort_order = sort_order
        if kind == "category":
            categories.append(row)
        elif kind == "node":
            row.version += 1
            row.updated_by = actor_id
            row.updated_at = now
            nodes.append(row)
    if categories:
        TaskCategory.objects.bulk_update(categories, ["sort_order"])
    if nodes:
        TaskTreeNode.objects.bulk_update(
            nodes,
            ["sort_order", "version", "updated_by", "updated_at"],
        )


def _next_task_node_sort_order(container: tuple) -> int:
    members = _task_node_container_members(container, for_update=True)
    return max((int(row.sort_order) for _kind, row in members), default=-1) + 1


def _place_task_node_member(
    *,
    node: TaskTreeNode | None = None,
    category_node: TaskCategory | None = None,
    old_container: tuple | None,
    destination_container: tuple,
    placement: str,
    anchor_kind: str | None = None,
    anchor_id: int | None = None,
    requested_sort_order: int | None = None,
    actor_id: str,
) -> None:
    if (node is None) == (category_node is None):
        raise TaskDomainError("节点排序来源无效", code="INVALID_MOVE_TARGET")
    source_kind = "node" if node is not None else "category"
    source = node if node is not None else category_node
    source_ref = (source_kind, int(source.pk))
    if (
        old_container is not None
        and old_container == destination_container
        and placement == MOVE_PLACEMENT_INSIDE
        and requested_sort_order is None
    ):
        return
    if old_container is not None and old_container != destination_container:
        old_members = _task_node_container_members(
            old_container,
            exclude=source_ref,
            for_update=True,
        )
        _reindex_task_node_container_members(old_members, actor_id=actor_id)

    destination_members = _task_node_container_members(
        destination_container,
        exclude=source_ref,
        for_update=True,
    )
    insert_at = len(destination_members)
    if placement == MOVE_PLACEMENT_INSIDE and requested_sort_order is not None:
        insert_at = max(0, min(int(requested_sort_order), len(destination_members)))
    if placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}:
        anchor_ref = (str(anchor_kind or ""), int(anchor_id or 0))
        anchor_index = next(
            (
                index
                for index, (kind, row) in enumerate(destination_members)
                if (kind, int(row.pk)) == anchor_ref
            ),
            None,
        )
        if anchor_index is None:
            raise TaskDomainError(
                "排序锚点不在目标容器中，请刷新后重试",
                code="MOVE_ANCHOR_CHANGED",
                status=409,
            )
        insert_at = anchor_index + (
            1 if placement == MOVE_PLACEMENT_AFTER else 0
        )
    destination_members.insert(insert_at, (source_kind, source))
    _reindex_task_node_container_members(destination_members, actor_id=actor_id)


def _place_task_node_members(
    *,
    members: list[tuple[str, TaskCategory | TaskTreeNode, tuple | None]],
    destination_container: tuple,
    placement: str,
    anchor_kind: str | None = None,
    anchor_id: int | None = None,
    actor_id: str,
) -> None:
    """Place several top-level members as one stable, contiguous block."""
    if not members:
        raise TaskDomainError("批量移动缺少来源节点", code="INVALID_BATCH_SOURCES")
    source_refs = {(kind, int(row.pk)) for kind, row, _old in members}
    if len(source_refs) != len(members):
        raise TaskDomainError("批量移动来源节点重复", code="INVALID_BATCH_SOURCES")

    anchor_ref = (str(anchor_kind or ""), int(anchor_id or 0))
    if placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER} and anchor_ref in source_refs:
        raise TaskDomainError("不能相对选中节点自身放置", code="INVALID_MOVE_TARGET")

    old_containers = {
        old_container
        for _kind, _row, old_container in members
        if old_container is not None and old_container != destination_container
    }
    for old_container in old_containers:
        old_members = [
            member
            for member in _task_node_container_members(old_container, for_update=True)
            if (member[0], int(member[1].pk)) not in source_refs
        ]
        _reindex_task_node_container_members(old_members, actor_id=actor_id)

    destination_members = [
        member
        for member in _task_node_container_members(destination_container, for_update=True)
        if (member[0], int(member[1].pk)) not in source_refs
    ]
    insert_at = len(destination_members)
    if placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}:
        anchor_index = next(
            (
                index
                for index, (kind, row) in enumerate(destination_members)
                if (kind, int(row.pk)) == anchor_ref
            ),
            None,
        )
        if anchor_index is None:
            raise TaskDomainError(
                "排序锚点不在目标容器中，请刷新后重试",
                code="MOVE_ANCHOR_CHANGED",
                status=409,
            )
        insert_at = anchor_index + (
            1 if placement == MOVE_PLACEMENT_AFTER else 0
        )
    destination_members[insert_at:insert_at] = [
        (kind, row)
        for kind, row, _old_container in members
    ]
    _reindex_task_node_container_members(destination_members, actor_id=actor_id)


def _relative_move_anchor(
    payload: dict,
    request,
    workspace,
    namespace: tuple[str, int | None, str],
    *,
    source_kind: str,
    source_id: int,
) -> tuple[str, TaskCategory | TaskItem]:
    anchor_kind = _move_target_kind(payload)
    anchor_id = _parse_optional_id(payload.get("targetId"), field="排序锚点ID")
    if anchor_id is None:
        raise TaskDomainError("同级移动必须指定锚点", code="INVALID_MOVE_TARGET")
    if anchor_kind == source_kind and anchor_id == int(source_id):
        raise TaskDomainError("节点不能相对自身排序", code="INVALID_MOVE_TARGET")

    if anchor_kind == "category":
        anchor = _category_from_id(anchor_id, for_update=True)
        if not can_view_category(request, anchor, workspace):
            raise TaskDomainError(
                "无权查看目标标签",
                code="CATEGORY_FORBIDDEN",
                status=403,
            )
        anchor_namespace = category_tree_namespace(anchor)
    else:
        anchor = _task_by_id(anchor_id)
        _require_task_viewer(request, anchor, workspace)
        anchor_namespace = task_tree_namespace(anchor)
    if anchor_namespace != namespace:
        raise TaskDomainError(
            "节点不能跨公司、部门或个人任务树移动",
            code="TREE_SCOPE_MISMATCH",
        )
    return anchor_kind, anchor


def _task_node_move_target_kind(payload: dict) -> str:
    raw_kind = str(payload.get("targetType") or "").strip().lower()
    if not raw_kind and (
        "targetNodeId" in payload or "target_node_id" in payload
    ):
        return "node"
    aliases = {
        "task": "node",
        "node": "node",
        "tasknode": "node",
        "category": "category",
        "classification": "category",
    }
    kind = aliases.get(raw_kind)
    if not kind:
        raise TaskDomainError(
            "节点排序必须指定任务节点或标签锚点",
            code="INVALID_MOVE_TARGET",
        )
    return kind


def _task_node_anchor_id(payload: dict, anchor_kind: str) -> int:
    if anchor_kind == "node":
        raw_id, present = _payload_value(
            payload,
            "targetNodeId",
            "target_node_id",
            "targetId",
        )
    else:
        raw_id, present = _payload_value(
            payload,
            "targetCategoryId",
            "target_category_id",
            "targetId",
        )
    anchor_id = _parse_optional_id(raw_id, field="排序锚点ID") if present else None
    if anchor_id is None:
        raise TaskDomainError("节点排序必须指定锚点", code="INVALID_MOVE_TARGET")
    return anchor_id


def _task_node_relative_anchor(
    payload: dict,
    request,
    workspace,
    *,
    source_node_id: int | None = None,
    source_category_id: int | None = None,
    allow_legacy_task: bool = False,
) -> tuple[str, TaskCategory | TaskTreeNode | TaskItem]:
    anchor_kind = _task_node_move_target_kind(payload)
    anchor_id = _task_node_anchor_id(payload, anchor_kind)
    if anchor_kind == "node":
        if source_node_id is not None and anchor_id == int(source_node_id):
            raise TaskDomainError("节点不能相对自身排序", code="INVALID_MOVE_TARGET")
        has_explicit_node_target = any(
            key in payload for key in ("targetNodeId", "target_node_id")
        )
        if allow_legacy_task and not has_explicit_node_target:
            legacy_task = _task_by_id(anchor_id)
            _require_task_viewer(request, legacy_task, workspace)
            legacy_namespace = task_tree_namespace(legacy_task)
            anchor = (
                _task_node_for_legacy_task(
                    legacy_task,
                    legacy_namespace,
                    for_update=True,
                )
                if legacy_namespace is not None
                else None
            )
            if anchor is None:
                anchor = legacy_task
                anchor_kind = "legacy_task"
        else:
            anchor = _task_node_by_id(anchor_id)
            if not can_view_task_node(request, anchor, workspace):
                raise TaskDomainError(
                    "无权查看目标任务节点",
                    code="TASK_NODE_FORBIDDEN",
                    status=403,
                )
    else:
        if source_category_id is not None and anchor_id == int(source_category_id):
            raise TaskDomainError("节点不能相对自身排序", code="INVALID_MOVE_TARGET")
        anchor = _category_from_id(anchor_id, for_update=True)
        if not can_view_category(request, anchor, workspace):
            raise TaskDomainError(
                "无权查看目标标签",
                code="CATEGORY_FORBIDDEN",
                status=403,
            )
    return anchor_kind, anchor


def _requested_task_node_sort_order(payload: dict) -> int | None:
    raw_value, present = _payload_value(payload, "sortOrder", "sort_order")
    if not present or raw_value in (None, ""):
        return None
    value = _parse_optional_id(raw_value, field="任务节点顺序")
    if value is None or value < 0:
        raise TaskDomainError("任务节点顺序格式错误", code="INVALID_SORT_ORDER")
    return value


def _resolve_task_node_destination(
    payload: dict,
    request,
    workspace,
    *,
    placement: str,
    fallback_namespace: tuple[str, int | None, str],
    source_node_id: int | None = None,
) -> tuple[
    tuple[str, int | None, str],
    TaskTreeNode | None,
    TaskCategory | None,
    str | None,
    int | None,
]:
    parent_node = None
    category = None
    anchor_kind = None
    anchor_id = None

    if placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}:
        anchor_kind, anchor = _task_node_relative_anchor(
            payload,
            request,
            workspace,
            source_node_id=source_node_id,
        )
        anchor_id = int(anchor.pk)
        if anchor_kind == "node":
            parent_node = anchor.parent_node
            category = parent_node.category if parent_node is not None else anchor.category
            namespace = task_node_tree_namespace(anchor)
        else:
            parent_node = anchor.parent_node
            category = anchor.parent if parent_node is None else parent_node.category
            namespace = category_tree_namespace(anchor)
        if namespace is None:
            raise TaskDomainError("排序锚点的任务树归属无效", code="INVALID_TREE_SCOPE")
        _assert_requested_tree_namespace(payload, namespace)
        if parent_node is not None and not can_view_task_node(
            request,
            parent_node,
            workspace,
        ):
            raise TaskDomainError(
                "无权查看目标任务节点",
                code="TASK_NODE_FORBIDDEN",
                status=403,
            )
        _require_selectable_department_namespace(namespace)
        return namespace, parent_node, category, anchor_kind, anchor_id

    target_type = str(payload.get("targetType") or "").strip().lower()
    if target_type in {"task", "node", "tasknode"}:
        raw_parent_id, _present = _payload_value(
            payload,
            "targetNodeId",
            "target_node_id",
            "targetId",
        )
    else:
        raw_parent_id, _present = _payload_value(
            payload,
            "parentNodeId",
            "parent_node_id",
        )
    parent_node_id = _parse_optional_id(raw_parent_id, field="上级任务节点ID")
    if parent_node_id is not None:
        if source_node_id is not None and parent_node_id == int(source_node_id):
            raise TaskDomainError("任务节点不能成为自己的上级", code="TASK_NODE_CYCLE")
        parent_node = _task_node_by_id(parent_node_id)

    raw_category_id = None
    category_present = False
    if target_type in {"category", "classification"}:
        raw_category_id, category_present = _payload_value(
            payload,
            "targetCategoryId",
            "target_category_id",
            "targetId",
        )
    else:
        raw_category_id, category_present = _payload_value(
            payload,
            "categoryId",
            "category_id",
        )
    requested_category_id = (
        _parse_optional_id(raw_category_id, field="标签ID")
        if category_present
        else None
    )
    if parent_node is not None:
        category = parent_node.category
        if (
            category_present
            and requested_category_id is not None
            and requested_category_id != parent_node.category_id
        ):
            raise TaskDomainError(
                "子任务节点的标签必须与上级节点一致",
                code="TASK_CATEGORY_MISMATCH",
            )
        namespace = task_node_tree_namespace(parent_node)
    elif requested_category_id is not None:
        category = _category_from_id(requested_category_id, for_update=True)
        namespace = category_tree_namespace(category)
    else:
        namespace = _root_tree_namespace(
            payload,
            request,
            workspace,
            fallback=fallback_namespace,
            for_update=True,
        )
    if namespace is None:
        raise TaskDomainError("目标任务树归属无效", code="INVALID_TREE_SCOPE")
    _assert_requested_tree_namespace(payload, namespace)
    if parent_node is not None and not can_view_task_node(
        request,
        parent_node,
        workspace,
    ):
        raise TaskDomainError(
            "无权查看目标任务节点",
            code="TASK_NODE_FORBIDDEN",
            status=403,
        )
    _require_selectable_department_namespace(namespace)
    return namespace, parent_node, category, anchor_kind, anchor_id


def _task_descendant_ids(task: TaskItem) -> list[int]:
    children: dict[int, list[int]] = defaultdict(list)
    for child_id, parent_id in TaskItem.objects.filter(is_deleted=False).values_list("id", "parent_id"):
        if parent_id is not None:
            children[int(parent_id)].append(int(child_id))
    result: list[int] = []
    stack = list(children.get(int(task.pk), ()))
    seen = {int(task.pk)}
    while stack:
        task_id = stack.pop()
        if task_id in seen:
            raise TaskDomainError("任务层级存在循环", code="TASK_CYCLE")
        seen.add(task_id)
        result.append(task_id)
        stack.extend(children.get(task_id, ()))
    return result


def _task_node_descendant_ids(node: TaskTreeNode) -> list[int]:
    children: dict[int, list[int]] = defaultdict(list)
    for child_id, parent_id in TaskTreeNode.objects.filter(
        is_deleted=False,
        task__is_deleted=False,
    ).values_list("id", "parent_node_id"):
        if parent_id is not None:
            children[int(parent_id)].append(int(child_id))
    result: list[int] = []
    stack = list(children.get(int(node.pk), ()))
    seen = {int(node.pk)}
    while stack:
        node_id = stack.pop()
        if node_id in seen:
            raise TaskDomainError("任务节点层级存在循环", code="TASK_NODE_CYCLE")
        seen.add(node_id)
        result.append(node_id)
        stack.extend(children.get(node_id, ()))
    return result


def _task_node_tree_key(namespace: tuple[str, int | None, str]) -> str:
    scope, department_id, user_id, view_id = namespace
    if scope == TaskTreeNode.TREE_DEPARTMENT:
        return f"department:{department_id}"
    if scope == TaskTreeNode.TREE_PERSON:
        if view_id is not None:
            return f"person:{user_id}:view:{view_id}"
        return f"person:{user_id}"
    return "company"


def _locked_active_task_node_subtree(
    root: TaskTreeNode,
) -> list[TaskTreeNode]:
    """Lock an active occurrence subtree in stable parent/sibling order."""
    result = [root]
    seen = {int(root.pk)}
    frontier = [int(root.pk)]
    while frontier:
        remaining = MAX_TASK_NODE_COPY_COUNT - len(result)
        rows = list(
            TaskTreeNode.objects.select_for_update()
            .select_related("task")
            .prefetch_related("task__recipients")
            .filter(
                parent_node_id__in=frontier,
                is_deleted=False,
                task__is_deleted=False,
            )
            .order_by("parent_node_id", "sort_order", "id")
            [:remaining + 1]
        )
        if len(rows) > remaining:
            raise TaskDomainError(
                f"一次最多复制 {MAX_TASK_NODE_COPY_COUNT} 个任务节点",
                code="TASK_NODE_COPY_LIMIT_EXCEEDED",
                status=400,
            )
        frontier = []
        for row in rows:
            row_id = int(row.pk)
            if row_id in seen:
                raise TaskDomainError(
                    "任务节点层级存在循环",
                    code="TASK_NODE_CYCLE",
                )
            seen.add(row_id)
            result.append(row)
            frontier.append(row_id)
    return result


def _locked_active_mixed_subtree(
    root_kind: str,
    root: TaskCategory | TaskTreeNode,
    *,
    enforce_copy_limits: bool = True,
    for_update: bool = True,
) -> list[tuple[str, TaskCategory | TaskTreeNode, tuple[str, int] | None]]:
    """Lock one mixed text/task subtree in parent-before-child order."""
    if root_kind not in {"category", "node"}:
        raise TaskDomainError("节点类型无效", code="INVALID_MOVE_TARGET")
    root_ref = (root_kind, int(root.pk))
    result = [(root_kind, root, None)]
    seen = {root_ref}
    frontier = [root_ref]
    category_count = 1 if root_kind == "category" else 0
    node_count = 1 if root_kind == "node" else 0
    while frontier:
        category_parent_ids = [row_id for kind, row_id in frontier if kind == "category"]
        node_parent_ids = [row_id for kind, row_id in frontier if kind == "node"]
        category_filter = Q(pk__in=[])
        node_filter = Q(pk__in=[])
        if category_parent_ids:
            category_filter |= Q(parent_id__in=category_parent_ids)
            node_filter |= Q(
                parent_node__isnull=True,
                category_id__in=category_parent_ids,
            )
        if node_parent_ids:
            category_filter |= Q(parent_node_id__in=node_parent_ids)
            node_filter |= Q(parent_node_id__in=node_parent_ids)
        category_query = TaskCategory.objects.select_for_update() if for_update else TaskCategory.objects.all()
        node_query = TaskTreeNode.objects.select_for_update() if for_update else TaskTreeNode.objects.all()
        child_categories = list(
            category_query
            .filter(category_filter, is_active=True)
            .order_by("sort_order", "id")
        )
        child_nodes = list(
            node_query
            .select_related("task")
            # Nullable category joins cannot participate in PostgreSQL row locks.
            .prefetch_related("category", "task__recipients", "task__assignees")
            .filter(node_filter, is_deleted=False, task__is_deleted=False)
            .order_by("sort_order", "id")
        )
        category_count += len(child_categories)
        node_count += len(child_nodes)
        if enforce_copy_limits and category_count > MAX_CATEGORY_COPY_COUNT:
            raise TaskDomainError(
                f"一次最多复制 {MAX_CATEGORY_COPY_COUNT} 个标签节点",
                code="CATEGORY_COPY_LIMIT_EXCEEDED",
            )
        if enforce_copy_limits and node_count > MAX_TASK_NODE_COPY_COUNT:
            raise TaskDomainError(
                f"一次最多复制 {MAX_TASK_NODE_COPY_COUNT} 个任务节点",
                code="TASK_NODE_COPY_LIMIT_EXCEEDED",
            )
        next_rows: list[tuple[str, TaskCategory | TaskTreeNode, tuple[str, int]]] = []
        for row in child_categories:
            parent_ref = (
                ("category", int(row.parent_id))
                if row.parent_id is not None
                else ("node", int(row.parent_node_id))
            )
            next_rows.append(("category", row, parent_ref))
        for row in child_nodes:
            parent_ref = (
                ("node", int(row.parent_node_id))
                if row.parent_node_id is not None
                else ("category", int(row.category_id))
            )
            next_rows.append(("node", row, parent_ref))
        next_rows.sort(key=lambda item: (
            int(item[1].sort_order),
            0 if item[0] == "category" else 1,
            int(item[1].pk),
        ))
        frontier = []
        for kind, row, parent_ref in next_rows:
            ref = (kind, int(row.pk))
            if ref in seen or parent_ref not in seen:
                raise TaskDomainError("节点层级存在循环或断裂", code="TASK_NODE_CYCLE")
            seen.add(ref)
            result.append((kind, row, parent_ref))
            frontier.append(ref)
    return result


def _personal_work_creation_owner(namespace):
    return namespace[2] if namespace[0] == TaskItem.ORIGIN_PERSON and not namespace[3] else ""


def _new_label_content(title, namespace, actor_id):
    return TaskItem.objects.create(
        is_task=False, content=title, workflow_stage="",
        start_date=None, estimated_completion_date=None,
        origin_scope=namespace[0], origin_department_id=namespace[1],
        origin_user_id=actor_id, created_by_user_id=actor_id, actor_user_id=actor_id,
        personal_work_owner_id=_personal_work_creation_owner(namespace),
    )


def _content_id_for_node_copy(source, namespace, actor_id):
    if source.display_type == TaskTreeNode.DISPLAY_LABEL:
        return _new_label_content(source.task.content, namespace, actor_id).pk
    return source.task_id


def _independent_task_copy(source, request, stored_files, *, personal_work_owner_id="", destination_scope=None,
                           destination_department_id=None):
    """A new task retains only the title/body; relationships and workflow reset."""
    copied = TaskItem.objects.create(
        content=source.content, detail_html=source.detail_html, detail_text=source.detail_text,
        origin_scope=destination_scope or "person", origin_department_id=destination_department_id,
        origin_user_id=request_user_id(request), origin_user_name=request_user_name(request),
        start_date=None, estimated_completion_date=None,
        created_by_user_id=request_user_id(request),
        personal_work_owner_id=personal_work_owner_id,
        created_by_name=request_user_name(request),
        actor_user_id=request_actor_id(request),
    )
    prepared = getattr(request, "_task_copy_files", None)
    if prepared is not None:
        prepared.take(source)
    record_history(
        request, target_type=TaskHistoryLog.TARGET_TASK, target_id=copied.pk,
        target_name=copied.content, action="task_duplicated", action_label="复制任务",
        summary=history_summary(f"从任务「{source.content}」创建独立副本"),
        details={"sourceTaskId": str(source.pk), "personalWorkOwnerId": personal_work_owner_id,
                 "workflowStage": copied.workflow_stage, "workflowState": _task_workflow_state(copied),
                 "pendingAction": copied.pending_action},
    )
    return copied.pk


def _copy_mixed_subtree_descendants(
    source_members: list[tuple[str, TaskCategory | TaskTreeNode, tuple[str, int] | None]],
    *,
    source_root_ref: tuple[str, int],
    copied_root: TaskCategory | TaskTreeNode,
    destination_namespace: tuple[str, int | None, str],
    actor_id: str,
    content_copier=None,
) -> tuple[dict[tuple[str, int], TaskCategory | TaskTreeNode], list[int], list[int]]:
    copies: dict[tuple[str, int], TaskCategory | TaskTreeNode] = {
        source_root_ref: copied_root,
    }
    created_category_ids = (
        [int(copied_root.pk)] if source_root_ref[0] == "category" else []
    )
    created_node_ids = [int(copied_root.pk)] if source_root_ref[0] == "node" else []
    for kind, source, parent_ref in source_members[1:]:
        copied_parent = copies.get(parent_ref)
        if copied_parent is None:
            raise TaskDomainError("来源节点层级无效", code="TASK_NODE_CYCLE")
        if kind == "category":
            copied = TaskCategory.objects.create(
                name=source.name,
                parent=copied_parent if isinstance(copied_parent, TaskCategory) else None,
                parent_node=copied_parent if isinstance(copied_parent, TaskTreeNode) else None,
                tree_scope=destination_namespace[0],
                tree_department_id=destination_namespace[1],
                tree_user_id=destination_namespace[2],
                tree_view_id=destination_namespace[3],
                sort_order=source.sort_order,
                created_by=actor_id,
                updated_by=actor_id,
            )
            created_category_ids.append(int(copied.pk))
        else:
            copied_parent_node = (
                copied_parent if isinstance(copied_parent, TaskTreeNode) else None
            )
            copied_category = (
                copied_parent
                if isinstance(copied_parent, TaskCategory)
                else copied_parent.category
            )
            copied = TaskTreeNode.objects.create(
                task_id=content_copier(source) if content_copier else _content_id_for_node_copy(source, destination_namespace, actor_id),
                display_type=source.display_type,
                parent_node=copied_parent_node,
                category=copied_category,
                tree_scope=destination_namespace[0],
                tree_department_id=destination_namespace[1],
                tree_user_id=destination_namespace[2],
                tree_view_id=destination_namespace[3],
                sort_order=source.sort_order,
                created_by=actor_id,
                updated_by=actor_id,
            )
            created_node_ids.append(int(copied.pk))
        copies[(kind, int(source.pk))] = copied
    return copies, created_category_ids, created_node_ids


def _sync_task_node_subtree_location(
    node: TaskTreeNode,
    namespace: tuple[str, int | None, str],
    category: TaskCategory | None,
    *,
    actor_id: str,
) -> None:
    if category is not None and category_tree_namespace(category) != namespace:
        raise TaskDomainError(
            "任务节点和标签不属于同一棵任务树",
            code="TREE_SCOPE_MISMATCH",
        )
    source_namespace = task_node_tree_namespace(node)
    if source_namespace is None:
        raise TaskDomainError(
            "任务节点的任务树归属无效",
            code="INVALID_TREE_SCOPE",
        )
    members = _locked_active_mixed_subtree(
        "node",
        node,
        enforce_copy_limits=False,
    )
    for kind, row, _parent_ref in members:
        row_namespace = (
            category_tree_namespace(row)
            if kind == "category"
            else task_node_tree_namespace(row)
        )
        if row_namespace != source_namespace:
            raise TaskDomainError(
                "任务节点子树包含其他任务树的节点",
                code="TREE_SCOPE_MISMATCH",
            )

    effective_category: dict[tuple[str, int], TaskCategory | None] = {
        ("node", int(node.pk)): category,
    }
    categories_to_update: list[TaskCategory] = []
    nodes_to_update: list[TaskTreeNode] = []
    now = timezone.now()
    for kind, row, parent_ref in members[1:]:
        ref = (kind, int(row.pk))
        row.tree_scope = namespace[0]
        row.tree_department_id = namespace[1]
        row.tree_user_id = namespace[2]
        row.tree_view_id = namespace[3]
        row.updated_by = actor_id
        row.updated_at = now
        if kind == "category":
            # A task directly below this text node belongs to this text node,
            # regardless of the category inherited by the task above it.
            effective_category[ref] = row
            categories_to_update.append(row)
            continue
        parent_category = effective_category.get(parent_ref)
        if parent_ref not in effective_category:
            raise TaskDomainError("任务节点子树层级无效", code="TASK_NODE_CYCLE")
        row.category = parent_category
        row.version += 1
        effective_category[ref] = parent_category
        nodes_to_update.append(row)

    if categories_to_update:
        TaskCategory.objects.bulk_update(
            categories_to_update,
            [
                "tree_scope",
                "tree_department",
                "tree_user_id",
                "tree_view",
                "updated_by",
                "updated_at",
            ],
        )
    if nodes_to_update:
        TaskTreeNode.objects.bulk_update(
            nodes_to_update,
            [
                "category",
                "tree_scope",
                "tree_department",
                "tree_user_id",
                "tree_view",
                "version",
                "updated_by",
                "updated_at",
            ],
        )


def _promote_task_node_children(
    node: TaskTreeNode,
    *,
    actor_id: str,
) -> tuple[list[int], list[dict], list[dict], list[dict], list[dict]]:
    old_container = _task_node_container(node)
    original_members = _task_node_container_members(
        old_container,
        for_update=True,
    )
    source_index = next(
        (
            index
            for index, (kind, row) in enumerate(original_members)
            if kind == "node" and int(row.pk) == int(node.pk)
        ),
        len(original_members),
    )
    child_members = _task_node_container_members(
        ("node", int(node.pk)),
        for_update=True,
    )
    child_categories = [
        row for kind, row in child_members if kind == "category"
    ]
    child_nodes = [row for kind, row in child_members if kind == "node"]
    children_before = [
        _task_node_history_snapshot(int(child.pk))
        for child in child_nodes
    ]
    categories_before = [
        _category_history_snapshot(int(category.pk))
        for category in child_categories
    ]
    namespace = task_node_tree_namespace(node)
    if namespace is None:
        raise TaskDomainError("任务节点的任务树归属无效", code="INVALID_TREE_SCOPE")
    now = timezone.now()
    for child in child_nodes:
        if task_node_tree_namespace(child) != namespace:
            raise TaskDomainError(
                "任务节点子树包含其他任务树的节点",
                code="TREE_SCOPE_MISMATCH",
            )
        child.parent_node_id = node.parent_node_id
        child.category_id = node.category_id
        child.version += 1
        child.updated_by = actor_id
        child.updated_at = now
    for child in child_categories:
        if category_tree_namespace(child) != namespace:
            raise TaskDomainError(
                "任务节点子树包含其他任务树的标签节点",
                code="TREE_SCOPE_MISMATCH",
            )
        if node.parent_node_id is not None:
            child.parent = None
            child.parent_node_id = node.parent_node_id
        elif node.category_id is not None:
            child.parent_id = node.category_id
            child.parent_node = None
        else:
            child.parent = None
            child.parent_node = None
        child.updated_by = actor_id
        child.updated_at = now
    if child_nodes:
        TaskTreeNode.objects.bulk_update(
            child_nodes,
            [
                "parent_node",
                "category",
                "version",
                "updated_by",
                "updated_at",
            ],
        )
    if child_categories:
        try:
            TaskCategory.objects.bulk_update(
                child_categories,
                ["parent", "parent_node", "updated_by", "updated_at"],
            )
        except IntegrityError:
            raise TaskDomainError(
                "提升后的同级标签节点名称重复，请先调整文本名称",
                code="CATEGORY_CONFLICT",
                status=409,
            ) from None

    destination_members = [
        member
        for member in original_members
        if not (member[0] == "node" and int(member[1].pk) == int(node.pk))
    ]
    destination_members[source_index:source_index] = child_members
    _reindex_task_node_container_members(
        destination_members,
        actor_id=actor_id,
    )
    child_ids = [int(child.pk) for child in child_nodes]
    children_after = [
        _task_node_history_snapshot(child_id)
        for child_id in child_ids
    ]
    category_ids = [int(category.pk) for category in child_categories]
    categories_after = [
        _category_history_snapshot(category_id)
        for category_id in category_ids
    ]
    return (
        child_ids,
        children_before,
        children_after,
        categories_before,
        categories_after,
    )


def _soft_delete_task_tree_nodes(
    task: TaskItem,
    *,
    actor_id: str,
) -> tuple[list[int], list[int], list[dict]]:
    nodes = list(
        TaskTreeNode.objects.select_for_update()
        .filter(task=task, is_deleted=False)
        .order_by("id")
    )
    original_snapshots = {
        int(node.pk): _task_node_history_snapshot(int(node.pk))
        for node in nodes
    }
    removed_ids: list[int] = []
    promoted_ids: list[int] = []
    removed_nodes: list[dict] = []
    for node in nodes:
        # A previous occurrence removal can reindex this occurrence when both
        # live in the same container. Refresh the already-locked row so its
        # version remains monotonic.
        node.refresh_from_db()
        node_before = original_snapshots[int(node.pk)]
        (
            node_promoted_ids,
            promoted_children_before,
            promoted_children_after,
            promoted_categories_before,
            promoted_categories_after,
        ) = _promote_task_node_children(
            node,
            actor_id=actor_id,
        )
        promoted_ids.extend(node_promoted_ids)
        # Keep the soft-deleted occurrence's original position as its restore
        # snapshot even if an earlier occurrence in this batch reindexed it.
        node.sort_order = int(node_before.get("sortOrder") or 0)
        node.is_deleted = True
        node.version += 1
        node.updated_by = actor_id
        node.save(
            update_fields=[
                "is_deleted",
                "sort_order",
                "version",
                "updated_by",
                "updated_at",
            ]
        )
        removed_ids.append(int(node.pk))
        removed_nodes.append({
            "before": node_before,
            "versionAfter": node.version,
            "promotedChildrenBefore": promoted_children_before,
            "promotedChildrenAfter": promoted_children_after,
            "promotedCategoriesBefore": promoted_categories_before,
            "promotedCategoriesAfter": promoted_categories_after,
        })
    for removed_node in removed_nodes:
        removed_node["promotedChildrenAfter"] = [
            _task_node_history_snapshot(int(snapshot["nodeId"]))
            for snapshot in removed_node["promotedChildrenBefore"]
        ]
        removed_node["promotedCategoriesAfter"] = [
            _category_history_snapshot(int(snapshot["categoryId"]))
            for snapshot in removed_node["promotedCategoriesBefore"]
        ]
    return removed_ids, promoted_ids, removed_nodes


UNDO_TASK_NODE_SNAPSHOT_FIELDS = (
    "nodeId",
    "taskId",
    "treeKey",
    "treeScope",
    "treeDepartmentId",
    "treeUserId",
    "treeViewId",
    "categoryId",
    "parentNodeId",
    "sortOrder",
    "version",
    "isDeleted",
)
UNDO_CATEGORY_SNAPSHOT_FIELDS = (
    "name",
    "parentId",
    "parentNodeId",
    "treeKey",
    "treeScope",
    "treeDepartmentId",
    "treeUserId",
    "treeViewId",
    "sortOrder",
    "permissions",
    "isActive",
)


def _undo_error(message: str, *, code: str = "UNDO_STATE_CONFLICT", status: int = 409):
    raise TaskDomainError(message, code=code, status=status)


def _undo_parse_ids(values, *, field: str) -> list[int]:
    if not isinstance(values, list):
        _undo_error(f"撤销记录中的{field}无效")
    result: list[int] = []
    seen: set[int] = set()
    for value in values:
        try:
            normalized = int(value)
        except (TypeError, ValueError):
            _undo_error(f"撤销记录中的{field}无效")
        if normalized <= 0 or normalized in seen:
            _undo_error(f"撤销记录中的{field}无效")
        seen.add(normalized)
        result.append(normalized)
    return result


def _undo_assert_snapshot(
    current: dict,
    expected: dict,
    fields: Iterable[str],
    *,
    message: str,
) -> None:
    if not isinstance(expected, dict) or any(
        current.get(field) != expected.get(field)
        for field in fields
    ):
        _undo_error(message)


def _undo_snapshot_namespace(snapshot: dict) -> tuple[str, int | None, str]:
    if not isinstance(snapshot, dict):
        _undo_error("撤销记录中的任务树归属无效")
    namespace = tree_namespace(
        snapshot.get("treeScope"),
        snapshot.get("treeDepartmentId"),
        snapshot.get("treeUserId"),
        snapshot.get("treeViewId"),
    )
    if namespace is None:
        _undo_error("撤销记录中的任务树归属无效")
    return namespace


def _undo_locked_task_node(node_id: int) -> TaskTreeNode:
    try:
        return TaskTreeNode.objects.select_for_update().get(pk=node_id)
    except TaskTreeNode.DoesNotExist:
        _undo_error("需要撤销的任务节点已不存在")


def _undo_locked_category(category_id: int) -> TaskCategory:
    try:
        return TaskCategory.objects.select_for_update().get(pk=category_id)
    except TaskCategory.DoesNotExist:
        _undo_error("需要撤销的标签已不存在")


def _undo_task_node_destination(
    snapshot: dict,
) -> tuple[
    tuple[str, int | None, str],
    TaskTreeNode | None,
    TaskCategory | None,
]:
    namespace = _undo_snapshot_namespace(snapshot)
    parent_node_id = _parse_optional_id(
        snapshot.get("parentNodeId"),
        field="撤销上级任务节点ID",
    )
    category_id = _parse_optional_id(
        snapshot.get("categoryId"),
        field="撤销标签ID",
    )
    parent_node = (
        _task_node_by_id(parent_node_id)
        if parent_node_id is not None
        else None
    )
    category = (
        _category_from_id(category_id, for_update=True)
        if category_id is not None
        else None
    )
    if parent_node is not None:
        if category_id != parent_node.category_id:
            _undo_error("撤销记录中的上级任务与标签不一致")
        category = parent_node.category
    if parent_node is not None and task_node_tree_namespace(parent_node) != namespace:
        _undo_error("撤销记录中的上级任务不属于原任务树")
    if category is not None and category_tree_namespace(category) != namespace:
        _undo_error("撤销记录中的标签不属于原任务树")
    return namespace, parent_node, category


def _undo_require_task_node_destination(
    request,
    workspace: TaskWorkspace,
    namespace: tuple[str, int | None, str],
    parent_node: TaskTreeNode | None,
    category: TaskCategory | None,
) -> None:
    if not can_create_task_node(
        request,
        namespace=namespace,
        parent_node=parent_node,
        category=category,
        workspace=workspace,
    ):
        _undo_error(
            "当前已没有恢复到原位置的权限",
            code="UNDO_FORBIDDEN",
            status=403,
        )


def _undo_soft_delete_task_node_copy(
    request,
    workspace: TaskWorkspace,
    history_item: TaskHistoryLog,
    details: dict,
) -> str:
    node_ids = _undo_parse_ids(details.get("createdNodeIds"), field="复制节点列表")
    category_ids = _undo_parse_ids(
        details.get("createdCategoryIds") or [],
        field="复制标签节点列表",
    )
    if not node_ids:
        _undo_error("撤销记录中没有复制节点")
    created_task_ids = _undo_parse_ids(details.get("createdTaskIds") or [], field="复制内容列表")
    if created_task_ids and TaskTreeNode.objects.filter(task_id__in=created_task_ids, is_deleted=False).exclude(pk__in=node_ids).exists():
        _undo_error("复制出的内容已有其他引用，无法撤销")
    root_id = int(history_item.node_id or node_ids[0])
    if root_id != node_ids[0]:
        _undo_error("撤销记录中的复制根节点无效")
    nodes = list(
        TaskTreeNode.objects.select_for_update()
        .select_related("task")
        .filter(pk__in=node_ids)
        .order_by("id")
    )
    if len(nodes) != len(node_ids) or any(
        node.is_deleted or node.task.is_deleted
        for node in nodes
    ):
        _undo_error("复制出的任务节点已经发生变化，无法撤销")
    node_by_id = {int(node.pk): node for node in nodes}
    root = node_by_id.get(root_id)
    if root is None:
        _undo_error("复制出的根任务节点已不存在")
    mixed_subtree = _locked_active_mixed_subtree("node", root)
    subtree_node_ids = {
        int(row.pk) for kind, row, _parent_ref in mixed_subtree if kind == "node"
    }
    subtree_category_ids = {
        int(row.pk) for kind, row, _parent_ref in mixed_subtree if kind == "category"
    }
    if subtree_node_ids != set(node_ids) or subtree_category_ids != set(category_ids):
        _undo_error("复制出的任务子树已经发生变化，无法撤销")
    # The copy command only requires source visibility plus management of the
    # destination container. Descendant tasks can therefore remain view-only
    # for this actor. Since the signed command proves the exact, unchanged
    # generated subtree, removing the copy is authorized by its root container.
    if not can_remove_task_node(request, root, workspace):
        _undo_error(
            "当前已没有移除复制节点的权限",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    root_container = _task_node_container(root)
    now = timezone.now()
    actor_id = request_actor_id(request)
    for node in nodes:
        node.is_deleted = True
        node.version += 1
        node.updated_by = actor_id
        node.updated_at = now
    TaskTreeNode.objects.bulk_update(
        nodes,
        ["is_deleted", "version", "updated_by", "updated_at"],
    )
    if created_task_ids:
        if not set(created_task_ids).issubset({node.task_id for node in nodes}):
            _undo_error("复制内容记录无效")
        TaskItem.objects.filter(pk__in=created_task_ids).update(
            is_deleted=True, version=F("version") + 1, actor_user_id=actor_id, updated_at=now,
        )
    categories = [
        row for kind, row, _parent_ref in mixed_subtree if kind == "category"
    ]
    for category in categories:
        category.is_active = False
        category.updated_by = actor_id
        category.updated_at = now
    if categories:
        TaskCategory.objects.bulk_update(
            categories,
            ["is_active", "updated_by", "updated_at"],
        )
    _reindex_task_node_container_members(
        _task_node_container_members(root_container, for_update=True),
        actor_id=actor_id,
    )
    return str(details.get("sourceNodeId") or "")


def _undo_restore_removed_task_nodes(
    request,
    workspace: TaskWorkspace,
    removed_nodes: list[dict],
    *,
    require_node_permissions: bool,
) -> list[int]:
    if not isinstance(removed_nodes, list) or not removed_nodes:
        _undo_error("撤销记录中没有被移除的任务节点")
    prepared: list[dict] = []
    all_node_ids: set[int] = set()
    all_promoted_ids: set[int] = set()
    all_promoted_category_ids: set[int] = set()
    for spec in removed_nodes:
        if not isinstance(spec, dict):
            _undo_error("撤销记录中的移除节点快照无效")
        before = spec.get("before")
        if not isinstance(before, dict):
            _undo_error("撤销记录中的移除节点快照无效")
        try:
            node_id = int(before.get("nodeId"))
            version_after = int(spec.get("versionAfter"))
        except (TypeError, ValueError):
            _undo_error("撤销记录中的移除节点版本无效")
        if node_id <= 0 or node_id in all_node_ids:
            _undo_error("撤销记录中的移除节点列表无效")
        all_node_ids.add(node_id)
        child_before_rows = spec.get("promotedChildrenBefore")
        child_after_rows = spec.get("promotedChildrenAfter")
        if not isinstance(child_before_rows, list) or not isinstance(child_after_rows, list):
            _undo_error("撤销记录中的提升节点快照无效")
        before_by_id = {
            int(row.get("nodeId")): row
            for row in child_before_rows
            if isinstance(row, dict) and str(row.get("nodeId") or "").isdigit()
        }
        after_by_id = {
            int(row.get("nodeId")): row
            for row in child_after_rows
            if isinstance(row, dict) and str(row.get("nodeId") or "").isdigit()
        }
        if (
            set(before_by_id) != set(after_by_id)
            or len(before_by_id) != len(child_before_rows)
            or len(after_by_id) != len(child_after_rows)
        ):
            _undo_error("撤销记录中的提升节点快照无效")
        if all_promoted_ids.intersection(before_by_id):
            _undo_error("撤销记录中的提升节点重复")
        all_promoted_ids.update(before_by_id)
        category_before_rows = spec.get("promotedCategoriesBefore", [])
        category_after_rows = spec.get("promotedCategoriesAfter", [])
        if not isinstance(category_before_rows, list) or not isinstance(category_after_rows, list):
            _undo_error("撤销记录中的提升标签节点快照无效")
        category_before_by_id = {
            int(row.get("categoryId")): row
            for row in category_before_rows
            if isinstance(row, dict) and str(row.get("categoryId") or "").isdigit()
        }
        category_after_by_id = {
            int(row.get("categoryId")): row
            for row in category_after_rows
            if isinstance(row, dict) and str(row.get("categoryId") or "").isdigit()
        }
        if (
            set(category_before_by_id) != set(category_after_by_id)
            or len(category_before_by_id) != len(category_before_rows)
            or len(category_after_by_id) != len(category_after_rows)
        ):
            _undo_error("撤销记录中的提升标签节点快照无效")
        if all_promoted_category_ids.intersection(category_before_by_id):
            _undo_error("撤销记录中的提升标签节点重复")
        all_promoted_category_ids.update(category_before_by_id)
        prepared.append({
            "before": before,
            "nodeId": node_id,
            "versionAfter": version_after,
            "childrenBefore": before_by_id,
            "childrenAfter": after_by_id,
            "categoriesBefore": category_before_by_id,
            "categoriesAfter": category_after_by_id,
        })

    if all_node_ids.intersection(all_promoted_ids):
        _undo_error("撤销记录中的移除节点层级无效")

    locked_nodes = {
        int(node.pk): node
        for node in TaskTreeNode.objects.select_for_update().filter(
            pk__in=all_node_ids | all_promoted_ids
        )
    }
    if set(locked_nodes) != all_node_ids | all_promoted_ids:
        _undo_error("被移除的任务节点或其下级已不存在")
    locked_categories = {
        int(category.pk): category
        for category in TaskCategory.objects.select_for_update().filter(
            pk__in=all_promoted_category_ids
        )
    }
    if set(locked_categories) != all_promoted_category_ids:
        _undo_error("被提升的标签节点已不存在")

    for item in prepared:
        node = locked_nodes[item["nodeId"]]
        current = _task_node_history_snapshot(int(node.pk))
        expected_before = item["before"]
        for field in UNDO_TASK_NODE_SNAPSHOT_FIELDS:
            if field in {"version", "isDeleted"}:
                continue
            if current.get(field) != expected_before.get(field):
                _undo_error("被移除任务节点的原位置已经发生变化，无法撤销")
        if not node.is_deleted or int(node.version) != item["versionAfter"]:
            _undo_error("被移除任务节点的状态已经发生变化，无法撤销")
        for child_id, expected_after in item["childrenAfter"].items():
            child = locked_nodes[child_id]
            current_child = _task_node_history_snapshot(child_id)
            _undo_assert_snapshot(
                current_child,
                expected_after,
                UNDO_TASK_NODE_SNAPSHOT_FIELDS,
                message="被提升的下级任务已经发生变化，无法撤销",
            )
        for category_id, expected_after in item["categoriesAfter"].items():
            category = locked_categories[category_id]
            current_category = _category_history_snapshot(category_id)
            _undo_assert_snapshot(
                current_category,
                expected_after,
                UNDO_CATEGORY_SNAPSHOT_FIELDS,
                message="被提升的下级标签节点已经发生变化，无法撤销",
            )
            if not category.is_active:
                _undo_error("被提升的下级标签节点已被删除，无法撤销")

    if require_node_permissions:
        for item in prepared:
            node = locked_nodes[item["nodeId"]]
            node.is_deleted = False
            allowed = can_remove_task_node(request, node, workspace)
            node.is_deleted = True
            if not allowed:
                _undo_error(
                    "当前已没有恢复被移除节点的权限",
                    code="UNDO_FORBIDDEN",
                    status=403,
                )
            for child_id in item["childrenBefore"]:
                if not can_move_task_node(request, locked_nodes[child_id], workspace):
                    _undo_error(
                        "当前已没有恢复下级任务位置的权限",
                        code="UNDO_FORBIDDEN",
                        status=403,
                    )
            for category_id in item["categoriesBefore"]:
                if not can_manage_category(
                    request,
                    locked_categories[category_id],
                    workspace,
                ):
                    _undo_error(
                        "当前已没有恢复下级文本位置的权限",
                        code="UNDO_FORBIDDEN",
                        status=403,
                    )

    prepared.sort(
        key=lambda item: (
            str(item["before"].get("treeKey") or ""),
            str(item["before"].get("parentNodeId") or ""),
            str(item["before"].get("categoryId") or ""),
            int(item["before"].get("sortOrder") or 0),
        )
    )
    actor_id = request_actor_id(request)
    now = timezone.now()
    for item in prepared:
        before = item["before"]
        node = locked_nodes[item["nodeId"]]
        namespace, parent_node, category = _undo_task_node_destination(before)
        if require_node_permissions:
            _undo_require_task_node_destination(
                request,
                workspace,
                namespace,
                parent_node,
                category,
            )
        node.parent_node = parent_node
        node.category = category
        node.tree_scope = namespace[0]
        node.tree_department_id = namespace[1]
        node.tree_user_id = namespace[2]
        node.tree_view_id = namespace[3]
        node.is_deleted = False
        node.version += 1
        node.updated_by = actor_id
        node.updated_at = now
        node.save(update_fields=[
            "parent_node",
            "category",
            "tree_scope",
            "tree_department",
            "tree_user_id",
            "tree_view",
            "is_deleted",
            "version",
            "updated_by",
            "updated_at",
        ])
        for child_id, child_before in item["childrenBefore"].items():
            child = locked_nodes[child_id]
            child.parent_node = node
            child.category_id = _parse_optional_id(
                child_before.get("categoryId"),
                field="撤销下级任务标签ID",
            )
            child.tree_scope = namespace[0]
            child.tree_department_id = namespace[1]
            child.tree_user_id = namespace[2]
            child.tree_view_id = namespace[3]
            child.sort_order = int(child_before.get("sortOrder") or 0)
            child.version += 1
            child.updated_by = actor_id
            child.updated_at = now
            child.save(update_fields=[
                "parent_node",
                "category",
                "tree_scope",
                "tree_department",
                "tree_user_id",
                "tree_view",
                "sort_order",
                "version",
                "updated_by",
                "updated_at",
            ])
        for category_id, category_before in item["categoriesBefore"].items():
            child_category = locked_categories[category_id]
            child_category.parent = None
            child_category.parent_node = node
            child_namespace = _undo_snapshot_namespace(category_before)
            child_category.tree_scope = child_namespace[0]
            child_category.tree_department_id = child_namespace[1]
            child_category.tree_user_id = child_namespace[2]
            child_category.tree_view_id = child_namespace[3]
            child_category.sort_order = int(category_before.get("sortOrder") or 0)
            child_category.updated_by = actor_id
            child_category.updated_at = now
            child_category.save(update_fields=[
                "parent",
                "parent_node",
                "tree_scope",
                "tree_department",
                "tree_user_id",
                "tree_view",
                "sort_order",
                "updated_by",
                "updated_at",
            ])
        validate_task_node_parent(
            node,
            parent_node,
            category=category,
            destination_namespace=namespace,
        )
        destination_container = _task_node_destination_container(
            namespace,
            parent_node=parent_node,
            category=category,
        )
        _place_task_node_member(
            node=node,
            old_container=None,
            destination_container=destination_container,
            placement=MOVE_PLACEMENT_INSIDE,
            requested_sort_order=int(before.get("sortOrder") or 0),
            actor_id=actor_id,
        )
    return [item["nodeId"] for item in prepared]


def _undo_task_node_move(
    request,
    workspace: TaskWorkspace,
    history_item: TaskHistoryLog,
    details: dict,
) -> str:
    before = details.get("before")
    after = details.get("after")
    try:
        node_id = int(history_item.node_id)
    except (TypeError, ValueError):
        _undo_error("撤销记录中的任务节点无效")
    node = _task_node_by_id(node_id)
    current = _task_node_history_snapshot(node_id)
    _undo_assert_snapshot(
        current,
        after,
        UNDO_TASK_NODE_SNAPSHOT_FIELDS,
        message="任务节点在移动后又发生了变化，无法撤销",
    )
    if not can_move_task_node(request, node, workspace):
        _undo_error(
            "当前已没有移动此任务节点的权限",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    namespace, parent_node, category = _undo_task_node_destination(before)
    _undo_require_task_node_destination(
        request,
        workspace,
        namespace,
        parent_node,
        category,
    )
    validate_task_node_parent(
        node,
        parent_node,
        category=category,
        destination_namespace=namespace,
    )
    old_container = _task_node_container(node)
    destination_container = _task_node_destination_container(
        namespace,
        parent_node=parent_node,
        category=category,
    )
    actor_id = request_actor_id(request)
    _sync_task_node_subtree_location(
        node,
        namespace,
        category,
        actor_id=actor_id,
    )
    node.parent_node = parent_node
    node.category = category
    node.tree_scope = namespace[0]
    node.tree_department_id = namespace[1]
    node.tree_user_id = namespace[2]
    node.tree_view_id = namespace[3]
    node.version += 1
    node.updated_by = actor_id
    node.save(update_fields=[
        "parent_node",
        "category",
        "tree_scope",
        "tree_department",
        "tree_user_id",
        "tree_view",
        "version",
        "updated_by",
        "updated_at",
    ])
    _place_task_node_member(
        node=node,
        old_container=old_container,
        destination_container=destination_container,
        placement=MOVE_PLACEMENT_INSIDE,
        requested_sort_order=int(before.get("sortOrder") or 0),
        actor_id=actor_id,
    )
    return str(node_id)


def _undo_task_node_remove(
    request,
    workspace: TaskWorkspace,
    history_item: TaskHistoryLog,
    details: dict,
) -> str:
    from .label_lifecycle import restore_retired_labels
    restore_retired_labels(request, details.get("deletedLabels", []))
    before = details.get("before")
    if not isinstance(before, dict):
        _undo_error("撤销记录中的移除节点快照无效")
    undo_details = details.get("undo") or {}
    removed_nodes = [{
        "before": before,
        "versionAfter": undo_details.get("nodeVersionAfter"),
        "promotedChildrenBefore": undo_details.get("promotedChildrenBefore"),
        "promotedChildrenAfter": undo_details.get("promotedChildrenAfter"),
        "promotedCategoriesBefore": undo_details.get("promotedCategoriesBefore", []),
        "promotedCategoriesAfter": undo_details.get("promotedCategoriesAfter", []),
    }]
    restored_ids = _undo_restore_removed_task_nodes(
        request,
        workspace,
        removed_nodes,
        require_node_permissions=True,
    )
    return str(restored_ids[0])


def _undo_category_copy(
    request,
    workspace: TaskWorkspace,
    _history_item: TaskHistoryLog,
    details: dict,
) -> str:
    category_ids = _undo_parse_ids(
        details.get("createdCategoryIds"),
        field="复制标签列表",
    )
    node_ids = _undo_parse_ids(
        details.get("createdNodeIds"),
        field="复制任务节点列表",
    )
    try:
        root_id = int(details.get("copiedCategoryId"))
    except (TypeError, ValueError):
        _undo_error("撤销记录中的复制标签根节点无效")
    if not category_ids or root_id != category_ids[0]:
        _undo_error("撤销记录中的复制标签列表无效")
    root = _undo_locked_category(root_id)
    if not root.is_active:
        _undo_error("复制出的根标签节点已被删除，无法撤销")
    mixed_subtree = _locked_active_mixed_subtree(
        "category",
        root,
        enforce_copy_limits=False,
    )
    categories = [
        row for kind, row, _parent_ref in mixed_subtree if kind == "category"
    ]
    copied_nodes = [
        row for kind, row, _parent_ref in mixed_subtree if kind == "node"
    ]
    if {int(category.pk) for category in categories} != set(category_ids):
        _undo_error("复制出的文本子树已经发生变化，无法撤销")
    if {int(node.pk) for node in copied_nodes} != set(node_ids):
        _undo_error("复制文本中的任务节点已经发生变化，无法撤销")
    if not can_manage_category(request, root, workspace):
        _undo_error(
            "当前视图已不允许移除复制标签",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    if any(not can_remove_task_node(request, node, workspace) for node in copied_nodes):
        _undo_error(
            "当前已没有移除复制任务节点的权限",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    root_container = _category_container(root)
    actor_id = request_actor_id(request)
    now = timezone.now()
    for node in copied_nodes:
        node.is_deleted = True
        node.version += 1
        node.updated_by = actor_id
        node.updated_at = now
    if copied_nodes:
        TaskTreeNode.objects.bulk_update(
            copied_nodes,
            ["is_deleted", "version", "updated_by", "updated_at"],
        )
    created_task_ids = _undo_parse_ids(details.get("createdTaskIds") or [], field="复制内容列表")
    if created_task_ids:
        if not set(created_task_ids).issubset({node.task_id for node in copied_nodes}) or TaskTreeNode.objects.filter(task_id__in=created_task_ids, is_deleted=False).exists():
            _undo_error("复制内容已有其他位置，无法撤销")
        TaskItem.objects.filter(pk__in=created_task_ids).update(
            is_deleted=True, version=F("version") + 1, actor_user_id=actor_id, updated_at=now,
        )
    for category in categories:
        category.is_active = False
        category.updated_by = actor_id
        category.updated_at = now
    TaskCategory.objects.bulk_update(
        categories,
        ["is_active", "updated_by", "updated_at"],
    )
    _reindex_task_node_container_members(
        _task_node_container_members(root_container, for_update=True),
        actor_id=actor_id,
    )
    return ""


def _undo_category_move(
    request,
    workspace: TaskWorkspace,
    history_item: TaskHistoryLog,
    details: dict,
) -> str:
    before = details.get("before")
    after = details.get("after")
    try:
        category_id = int(history_item.target_id)
    except (TypeError, ValueError):
        _undo_error("撤销记录中的标签无效")
    category = _category_from_id(category_id, for_update=True)
    current = _category_history_snapshot(category_id)
    _undo_assert_snapshot(
        current,
        after,
        UNDO_CATEGORY_SNAPSHOT_FIELDS,
        message="标签在移动后又发生了变化，无法撤销",
    )
    if not can_manage_category(request, category, workspace):
        _undo_error(
            "当前视图已不允许移动此标签",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    namespace = _undo_snapshot_namespace(before)
    parent_id = _parse_optional_id(before.get("parentId"), field="撤销上级标签ID")
    parent = (
        _category_from_id(parent_id, for_update=True)
        if parent_id is not None
        else None
    )
    parent_node_id = _parse_optional_id(
        before.get("parentNodeId"),
        field="撤销上级任务节点ID",
    )
    parent_node = (
        _task_node_by_id(parent_node_id)
        if parent_node_id is not None
        else None
    )
    validate_category_parent(category, parent, parent_node)
    if parent is None and parent_node is None:
        _authorize_tree_root(request, namespace, workspace, for_update=True)
    elif parent is not None and not can_manage_category(request, parent, workspace):
        _undo_error(
            "当前视图已不允许恢复到原标签",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    elif parent_node is not None and not can_create_task_node(
        request,
        namespace=namespace,
        parent_node=parent_node,
        workspace=workspace,
    ):
        _undo_error(
            "当前视图已不允许恢复到原任务节点",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    old_container = _category_container(category)
    category.parent = parent
    category.parent_node = parent_node
    category.tree_scope = namespace[0]
    category.tree_department_id = namespace[1]
    category.tree_user_id = namespace[2]
    category.tree_view_id = namespace[3]
    category.updated_by = request_actor_id(request)
    category.save(update_fields=[
        "parent",
        "parent_node",
        "tree_scope",
        "tree_department",
        "tree_user_id",
        "tree_view",
        "updated_by",
        "updated_at",
    ])
    _place_task_node_member(
        category_node=category,
        old_container=old_container,
        destination_container=_category_destination_container(
            namespace,
            parent,
            parent_node,
        ),
        placement=MOVE_PLACEMENT_INSIDE,
        requested_sort_order=int(before.get("sortOrder") or 0),
        actor_id=request_actor_id(request),
    )
    return ""


def _batch_snapshot_container(kind: str, snapshot: dict) -> tuple:
    namespace = _undo_snapshot_namespace(snapshot)
    if kind == "category":
        parent_id = _parse_optional_id(
            snapshot.get("parentId"),
            field="撤销上级标签ID",
        )
        parent_node_id = _parse_optional_id(
            snapshot.get("parentNodeId"),
            field="撤销上级任务节点ID",
        )
        if parent_id is not None and parent_node_id is not None:
            _undo_error("撤销记录中的标签节点上级无效")
        return (
            ("category", int(parent_id))
            if parent_id is not None
            else ("node", int(parent_node_id))
            if parent_node_id is not None
            else _root_container(namespace)
        )
    if kind == "task":
        parent_node_id = _parse_optional_id(
            snapshot.get("parentNodeId"),
            field="撤销上级任务节点ID",
        )
        if parent_node_id is not None:
            return ("node", int(parent_node_id))
        category_id = _parse_optional_id(
            snapshot.get("categoryId"),
            field="撤销标签ID",
        )
        return (
            ("category", int(category_id))
            if category_id is not None
            else _root_container(namespace)
        )
    _undo_error("撤销记录中的批量节点类型无效")


def _undo_tree_nodes_batch_move(
    request,
    workspace: TaskWorkspace,
    _history_item: TaskHistoryLog,
    details: dict,
) -> str:
    entries = details.get("entries")
    if not isinstance(entries, list) or not entries:
        _undo_error("撤销记录中没有批量移动节点")

    prepared: list[dict] = []
    source_refs: set[tuple[str, int]] = set()
    for position, spec in enumerate(entries):
        if not isinstance(spec, dict):
            _undo_error("撤销记录中的批量移动节点无效")
        kind = str(spec.get("kind") or "").strip().lower()
        try:
            entity_id = int(spec.get("id"))
        except (TypeError, ValueError):
            _undo_error("撤销记录中的批量移动节点无效")
        storage_kind = "category" if kind == "category" else "node" if kind == "task" else ""
        source_ref = (storage_kind, entity_id)
        if not storage_kind or entity_id <= 0 or source_ref in source_refs:
            _undo_error("撤销记录中的批量移动节点无效")
        source_refs.add(source_ref)
        before = spec.get("before")
        after = spec.get("after")
        if not isinstance(before, dict) or not isinstance(after, dict):
            _undo_error("撤销记录中的批量移动快照无效")

        if kind == "category":
            row = _category_from_id(entity_id, for_update=True)
            current = _category_history_snapshot(entity_id)
            _undo_assert_snapshot(
                current,
                after,
                UNDO_CATEGORY_SNAPSHOT_FIELDS,
                message="标签在批量移动后又发生了变化，无法撤销",
            )
            if not can_manage_category(request, row, workspace):
                _undo_error(
                    "当前视图已不允许移动选中的标签",
                    code="UNDO_FORBIDDEN",
                    status=403,
                )
            namespace = _undo_snapshot_namespace(before)
            parent_id = _parse_optional_id(before.get("parentId"), field="撤销上级标签ID")
            parent = (
                _category_from_id(parent_id, for_update=True)
                if parent_id is not None
                else None
            )
            parent_node_id = _parse_optional_id(
                before.get("parentNodeId"),
                field="撤销上级任务节点ID",
            )
            parent_node = (
                _task_node_by_id(parent_node_id)
                if parent_node_id is not None
                else None
            )
            validate_category_parent(row, parent, parent_node)
            if parent is None and parent_node is None:
                _authorize_tree_root(request, namespace, workspace, for_update=True)
            elif parent is not None and not can_manage_category(request, parent, workspace):
                _undo_error(
                    "当前视图已不允许恢复到原标签",
                    code="UNDO_FORBIDDEN",
                    status=403,
                )
            elif parent_node is not None and not can_create_task_node(
                request,
                namespace=namespace,
                parent_node=parent_node,
                workspace=workspace,
            ):
                _undo_error(
                    "当前视图已不允许恢复到原任务节点",
                    code="UNDO_FORBIDDEN",
                    status=403,
                )
            destination = {
                "namespace": namespace,
                "parent": parent,
                "parentNode": parent_node,
            }
            current_container = _category_container(row)
        else:
            row = _task_node_by_id(entity_id)
            current = _task_node_history_snapshot(entity_id)
            _undo_assert_snapshot(
                current,
                after,
                UNDO_TASK_NODE_SNAPSHOT_FIELDS,
                message="任务节点在批量移动后又发生了变化，无法撤销",
            )
            if not can_move_task_node(request, row, workspace):
                _undo_error(
                    "当前已没有移动选中任务节点的权限",
                    code="UNDO_FORBIDDEN",
                    status=403,
                )
            namespace, parent_node, category = _undo_task_node_destination(before)
            _undo_require_task_node_destination(
                request,
                workspace,
                namespace,
                parent_node,
                category,
            )
            validate_task_node_parent(
                row,
                parent_node,
                category=category,
                destination_namespace=namespace,
            )
            destination = {
                "namespace": namespace,
                "parentNode": parent_node,
                "category": category,
            }
            current_container = _task_node_container(row)
        prepared.append({
            "kind": kind,
            "storageKind": storage_kind,
            "id": entity_id,
            "row": row,
            "before": before,
            "destination": destination,
            "currentContainer": current_container,
            "originalContainer": _batch_snapshot_container(kind, before),
            "position": position,
        })

    actor_id = request_actor_id(request)
    affected_containers = {item["currentContainer"] for item in prepared}
    now = timezone.now()
    for item in prepared:
        row = item["row"]
        destination = item["destination"]
        namespace = destination["namespace"]
        if item["kind"] == "category":
            row.parent = destination["parent"]
            row.parent_node = destination["parentNode"]
            row.tree_scope = namespace[0]
            row.tree_department_id = namespace[1]
            row.tree_user_id = namespace[2]
            row.tree_view_id = namespace[3]
            row.updated_by = actor_id
            row.save(update_fields=[
                "parent",
                "parent_node",
                "tree_scope",
                "tree_department",
                "tree_user_id",
                "tree_view",
                "updated_by",
                "updated_at",
            ])
        else:
            _sync_task_node_subtree_location(
                row,
                namespace,
                destination["category"],
                actor_id=actor_id,
            )
            row.parent_node = destination["parentNode"]
            row.category = destination["category"]
            row.tree_scope = namespace[0]
            row.tree_department_id = namespace[1]
            row.tree_user_id = namespace[2]
            row.tree_view_id = namespace[3]
            row.version += 1
            row.updated_by = actor_id
            row.updated_at = now
            row.save(update_fields=[
                "parent_node",
                "category",
                "tree_scope",
                "tree_department",
                "tree_user_id",
                "tree_view",
                "version",
                "updated_by",
                "updated_at",
            ])
        affected_containers.add(item["originalContainer"])

    for container in affected_containers:
        container_members = [
            member
            for member in _task_node_container_members(container, for_update=True)
            if (member[0], int(member[1].pk)) not in source_refs
        ]
        additions = sorted(
            (
                item
                for item in prepared
                if item["originalContainer"] == container
            ),
            key=lambda item: (
                int(item["before"].get("sortOrder") or 0),
                item["position"],
            ),
        )
        for item in additions:
            insert_at = max(
                0,
                min(int(item["before"].get("sortOrder") or 0), len(container_members)),
            )
            container_members.insert(
                insert_at,
                (item["storageKind"], item["row"]),
            )
        _reindex_task_node_container_members(container_members, actor_id=actor_id)
    first_task = next((item for item in prepared if item["kind"] == "task"), None)
    return str(first_task["id"] if first_task else "")


def _undo_tree_nodes_batch_copy(
    request,
    workspace: TaskWorkspace,
    _history_item: TaskHistoryLog,
    details: dict,
) -> str:
    copies = details.get("copies")
    if not isinstance(copies, list) or not copies:
        _undo_error("撤销记录中没有批量复制节点")
    for spec in reversed(copies):
        if not isinstance(spec, dict):
            _undo_error("撤销记录中的批量复制节点无效")
        kind = str(spec.get("kind") or "").strip().lower()
        if kind == "category":
            _undo_category_copy(request, workspace, _history_item, spec)
        elif kind == "task":
            try:
                root_id = int(spec.get("copiedNodeId"))
            except (TypeError, ValueError):
                _undo_error("撤销记录中的复制任务根节点无效")
            transient_history = TaskHistoryLog(node_id=str(root_id))
            _undo_soft_delete_task_node_copy(
                request,
                workspace,
                transient_history,
                spec,
            )
        else:
            _undo_error("撤销记录中的批量复制节点类型无效")
    return ""


def _undo_category_delete(
    request,
    workspace: TaskWorkspace,
    history_item: TaskHistoryLog,
    details: dict,
) -> str:
    before = details.get("before")
    try:
        category_id = int(history_item.target_id)
    except (TypeError, ValueError):
        _undo_error("撤销记录中的标签无效")
    category = _undo_locked_category(category_id)
    current = _category_history_snapshot(category_id)
    fields_without_active = tuple(
        field for field in UNDO_CATEGORY_SNAPSHOT_FIELDS if field != "isActive"
    )
    _undo_assert_snapshot(
        current,
        before,
        fields_without_active,
        message="被删除标签的原位置已经发生变化，无法撤销",
    )
    if category.is_active:
        _undo_error("标签已经恢复，无法重复撤销")
    if (
        TaskCategory.objects.filter(parent_id=category_id, is_active=True).exists()
        or TaskTreeNode.objects.filter(
            category_id=category_id,
            is_deleted=False,
            task__is_deleted=False,
        ).exists()
    ):
        _undo_error("被删除标签下已经出现新内容，无法撤销")
    namespace = _undo_snapshot_namespace(before)
    parent_id = _parse_optional_id(before.get("parentId"), field="撤销上级标签ID")
    parent = (
        _category_from_id(parent_id, for_update=True)
        if parent_id is not None
        else None
    )
    parent_node_id = _parse_optional_id(
        before.get("parentNodeId"),
        field="撤销上级任务节点ID",
    )
    parent_node = (
        _task_node_by_id(parent_node_id)
        if parent_node_id is not None
        else None
    )
    category.is_active = True
    allowed = can_manage_category(request, category, workspace)
    category.is_active = False
    if not allowed:
        _undo_error(
            "当前视图已不允许恢复此标签",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    if parent is None and parent_node is None:
        _authorize_tree_root(request, namespace, workspace, for_update=True)
    elif parent is not None and not can_manage_category(request, parent, workspace):
        _undo_error(
            "当前视图已不允许恢复到原标签",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    elif parent_node is not None and not can_create_task_node(
        request,
        namespace=namespace,
        parent_node=parent_node,
        workspace=workspace,
    ):
        _undo_error(
            "当前视图已不允许恢复到原任务节点",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    validate_category_parent(category, parent, parent_node)
    category.parent = parent
    category.parent_node = parent_node
    category.tree_scope = namespace[0]
    category.tree_department_id = namespace[1]
    category.tree_user_id = namespace[2]
    category.tree_view_id = namespace[3]
    category.is_active = True
    category.updated_by = request_actor_id(request)
    category.save(update_fields=[
        "parent",
        "parent_node",
        "tree_scope",
        "tree_department",
        "tree_user_id",
        "tree_view",
        "is_active",
        "updated_by",
        "updated_at",
    ])
    _place_task_node_member(
        category_node=category,
        old_container=None,
        destination_container=_category_destination_container(
            namespace,
            parent,
            parent_node,
        ),
        placement=MOVE_PLACEMENT_INSIDE,
        requested_sort_order=int(before.get("sortOrder") or 0),
        actor_id=request_actor_id(request),
    )
    return ""


def _undo_task_delete(
    request,
    workspace: TaskWorkspace,
    history_item: TaskHistoryLog,
    details: dict,
) -> str:
    try:
        task_id = int(history_item.target_id)
        version_after = int((details.get("undo") or {}).get("taskVersionAfter"))
    except (TypeError, ValueError):
        _undo_error("撤销记录中的任务版本无效")
    try:
        task = TaskItem.objects.select_for_update().get(pk=task_id)
    except TaskItem.DoesNotExist:
        _undo_error("需要撤销的任务已不存在")
    if not task.is_deleted or int(task.version) != version_after:
        _undo_error("被删除任务的状态已经发生变化，无法撤销")
    task.is_deleted = False
    allowed = can_delete_task(request, task, workspace)
    task.is_deleted = True
    if not allowed:
        _undo_error(
            "当前已没有恢复此任务的权限",
            code="UNDO_FORBIDDEN",
            status=403,
        )
    from .task_identity import restore_todo_positions
    restore_todo_positions(details.get("datedChanges", []))
    task.is_deleted = False
    task.version += 1
    task.actor_user_id = request_actor_id(request)
    task.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
    removed_nodes = (details.get("undo") or {}).get("removedNodes")
    if removed_nodes == []:
        return ""
    restored_ids = _undo_restore_removed_task_nodes(
        request,
        workspace,
        removed_nodes,
        require_node_permissions=False,
    )
    return str(restored_ids[0] if restored_ids else "")


def _undo_tree_nodes_batch_remove(request, workspace, _history_item, details):
    from .label_lifecycle import restore_retired_labels
    restore_retired_labels(request, details.get("deletedLabels", []))
    changes = details.get("changes") or []
    removed_ids = _undo_parse_ids(details.get("removedNodeIds") or [], field="移除节点列表")
    if not changes or not removed_ids:
        _undo_error("缺少整体移除的恢复记录")
    restored_nodes = {}
    for change in changes:
        kind, entity_id = change["kind"], int(change["id"])
        if kind == "node":
            row = _undo_locked_task_node(entity_id)
            if row.task.is_deleted:
                _undo_error("相关任务已被删除，无法恢复位置")
            _undo_assert_snapshot(_task_node_history_snapshot(entity_id), change["after"], UNDO_TASK_NODE_SNAPSHOT_FIELDS,
                                  message="节点在移除后发生变化，无法撤销")
            before = change["before"]
            row.parent_node_id = int(before["parentNodeId"]) if before["parentNodeId"] else None
            row.category_id = int(before["categoryId"]) if before["categoryId"] else None
            row.sort_order = before["sortOrder"]
            row.is_deleted = before["isDeleted"]
            row.version += 1
            row.updated_by = request_actor_id(request)
            row.save(update_fields=["parent_node", "category", "sort_order", "is_deleted", "version", "updated_by", "updated_at"])
            restored_nodes[entity_id] = row
        elif kind == "category":
            row = _undo_locked_category(entity_id)
            _undo_assert_snapshot(_category_history_snapshot(entity_id), change["after"], UNDO_CATEGORY_SNAPSHOT_FIELDS,
                                  message="下级标签在移除后发生变化，无法撤销")
            before = change["before"]
            row.parent_id = int(before["parentId"]) if before["parentId"] else None
            row.parent_node_id = int(before["parentNodeId"]) if before["parentNodeId"] else None
            row.sort_order = before["sortOrder"]
            row.updated_by = request_actor_id(request)
            row.save(update_fields=["parent", "parent_node", "sort_order", "updated_by", "updated_at"])
        else:
            _undo_error("整体移除的节点类型无效")
    # All original parents must exist again before checking inherited authority.
    # Any failure rolls this restoration back with the surrounding undo transaction.
    deleted_task_ids = set(details.get("deletedTaskIds", []))
    for node_id in removed_ids:
        node = _task_node_by_id(node_id)
        if node_id not in restored_nodes or (node.task_id not in deleted_task_ids and not can_remove_task_node(request, node, workspace)):
            _undo_error("当前已没有恢复选中节点的权限", code="UNDO_FORBIDDEN", status=403)
        validate_task_node_parent(node, node.parent_node, category=node.category,
                                  destination_namespace=task_node_tree_namespace(node))
    return str(removed_ids[0])


def _undo_tree_nodes_batch_delete(request, workspace, history, details):
    from .node_selection_delete import undo_delete_selection
    return undo_delete_selection(request, workspace, history, details)


def _undo_tree_nodes_grouped(request, workspace, history, details):
    from .node_selection_actions import undo_group_nodes
    return undo_group_nodes(request, workspace, history, details)


UNDO_OPERATION_HANDLERS = {
    "tree_nodes_grouped": _undo_tree_nodes_grouped,
    "task_node_moved": _undo_task_node_move,
    "task_node_copied": _undo_soft_delete_task_node_copy,
    "task_node_removed": _undo_task_node_remove,
    "category_moved": _undo_category_move,
    "category_copied": _undo_category_copy,
    "category_deleted": _undo_category_delete,
    "task_deleted": _undo_task_delete,
    "tree_nodes_batch_moved": _undo_tree_nodes_batch_move,
    "tree_nodes_batch_copied": _undo_tree_nodes_batch_copy,
    "tree_nodes_batch_removed": _undo_tree_nodes_batch_remove,
    "tree_nodes_batch_deleted": _undo_tree_nodes_batch_delete,
}
UNDO_OPERATION_LABELS = {
    "tree_nodes_grouped": "撤销新建父标签",
    "task_node_moved": "撤销移动任务位置",
    "task_node_copied": "撤销复制任务位置",
    "task_node_removed": "撤销移除任务位置",
    "category_moved": "撤销移动标签",
    "category_copied": "撤销复制标签",
    "category_deleted": "撤销删除标签",
    "task_deleted": "撤销删除任务",
    "tree_nodes_batch_moved": "撤销批量移动节点",
    "tree_nodes_batch_copied": "撤销批量复制节点",
    "tree_nodes_batch_removed": "撤销整体移除节点",
    "tree_nodes_batch_deleted": "撤销整体删除/移除",
}


@csrf_exempt
@require_http_methods(["POST"])
def undo_last_operation(request):
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    actor_id = request_actor_id(request)
    if not actor_id:
        return _error("当前会话没有有效用户", status=401, code="UNAUTHORIZED")
    token = payload.get("token")
    if isinstance(token, str) and token.startswith("map:"):
        from .task_document_undo import undo
        try:
            return JsonResponse(undo(request, payload))
        except TaskDomainError as exc:
            return _domain_error(exc)
        except AuthOrgClientError as exc:
            return _org_error(exc)
    if not isinstance(token, str) or not token.strip() or len(token) > 4096:
        return _error(
            "撤销凭证无效",
            status=400,
            code="UNDO_TOKEN_INVALID",
        )
    try:
        token_payload = signing.loads(token, salt=UNDO_TOKEN_SALT)
    except signing.BadSignature:
        return _error(
            "撤销凭证无效",
            status=400,
            code="UNDO_TOKEN_INVALID",
        )
    if not isinstance(token_payload, dict):
        return _error(
            "撤销凭证无效",
            status=400,
            code="UNDO_TOKEN_INVALID",
        )
    if str(token_payload.get("actorUserId") or "") != actor_id:
        return _error(
            "不能撤销其他人的操作",
            status=403,
            code="UNDO_FORBIDDEN",
        )
    try:
        history_id = int(token_payload.get("historyId"))
    except (TypeError, ValueError):
        return _error(
            "撤销凭证无效",
            status=400,
            code="UNDO_TOKEN_INVALID",
        )
    token_revision = str(token_payload.get("revision") or "")
    submitted_revision = str(payload.get("revision") or "")
    try:
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _departments, _employees, directory_org_revision = (
            _preflight_directory_mutation(request, payload)
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(
                pk=workspace_obj.pk
            )
            _departments, _employees, fresh_org_revision = (
                _refresh_directory_mutation(
                    request,
                    payload,
                    directory_org_revision,
                )
            )
            current_revision = str(workspace_obj.revision)
            if (
                not submitted_revision
                or submitted_revision != current_revision
                or token_revision != current_revision
            ):
                _undo_error(
                    "这一步之后任务数据已有变化，无法撤销",
                    code="UNDO_STALE",
                )
            try:
                history_item = TaskHistoryLog.objects.select_for_update().get(
                    pk=history_id
                )
            except TaskHistoryLog.DoesNotExist:
                _undo_error(
                    "撤销记录不存在",
                    code="UNDO_TOKEN_INVALID",
                    status=400,
                )
            if history_item.actor_user_id != actor_id:
                _undo_error(
                    "不能撤销其他人的操作",
                    code="UNDO_FORBIDDEN",
                    status=403,
                )
            details = history_item.details if isinstance(history_item.details, dict) else {}
            undo_details = details.get("undo")
            if not isinstance(undo_details, dict):
                _undo_error(
                    "此操作不支持撤销",
                    code="UNDO_TOKEN_INVALID",
                    status=400,
                )
            if str(undo_details.get("revisionAfter") or "") != current_revision:
                _undo_error(
                    "这一步之后任务数据已有变化，无法撤销",
                    code="UNDO_STALE",
                )
            latest_history = (
                TaskHistoryLog.objects.select_for_update()
                .filter(
                    actor_user_id=actor_id,
                    details__has_key="undo",
                )
                .order_by("-created_at", "-id")
                .first()
            )
            if latest_history is None or int(latest_history.pk) != history_id:
                _undo_error(
                    "只能撤销当前用户的上一步操作",
                    code="UNDO_NOT_LATEST",
                )
            already_undone = any(
                str((row.details or {}).get("undoHistoryId") or "") == str(history_id)
                for row in TaskHistoryLog.objects.select_for_update().filter(
                    actor_user_id=actor_id,
                    action="undone",
                )
                if isinstance(row.details, dict)
            )
            if already_undone:
                _undo_error(
                    "此操作已经撤销",
                    code="UNDO_STALE",
                )
            kind = str(undo_details.get("kind") or "")
            handler = UNDO_OPERATION_HANDLERS.get(kind)
            label = UNDO_OPERATION_LABELS.get(kind)
            if handler is None or not label:
                _undo_error(
                    "此操作不支持撤销",
                    code="UNDO_TOKEN_INVALID",
                    status=400,
                )
            focus_node_id = handler(
                request,
                workspace_obj,
                history_item,
                details,
            )
            _restore_department_layout_positions(request, workspace_obj, details.get("departmentLayoutChanges", []))
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=actor_id,
            )
            record_history(
                request,
                target_type=history_item.target_type,
                target_id=history_item.target_id,
                target_name=history_item.target_name,
                node_id=history_item.node_id,
                action="undone",
                action_label=label,
                summary=history_summary(
                    label,
                    lines=(f"原操作：{history_item.action_label or history_item.action}",),
                ),
                details={
                    "undoHistoryId": str(history_item.pk),
                    "undoAction": history_item.action,
                    "undoKind": kind,
                },
            )
        response_payload = {
            "ok": True,
            "undone": True,
            "label": label,
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        }
        if focus_node_id:
            response_payload["focusNodeId"] = str(focus_node_id)
        return JsonResponse(response_payload)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    except IntegrityError:
        return _error(
            "相关任务结构已经发生变化，无法撤销",
            status=409,
            code="UNDO_STATE_CONFLICT",
        )


def _sync_task_subtree_category(
    task: TaskItem,
    category: TaskCategory | None,
    *,
    actor_id: str,
) -> None:
    """Apply a structural category move to every active descendant."""
    namespace = task_tree_namespace(task)
    if namespace is None:
        raise TaskDomainError("任务的任务树归属无效", code="INVALID_TREE_SCOPE")
    if category is not None and category_tree_namespace(category) != namespace:
        raise TaskDomainError(
            "任务和标签不属于同一任务树",
            code="TREE_SCOPE_MISMATCH",
        )
    if task.category_id == (category.pk if category is not None else None):
        return
    descendant_ids = _task_descendant_ids(task)
    if descendant_ids:
        descendant_namespaces = {
            tree_namespace(scope, department_id, user_id)
            for scope, department_id, user_id in TaskItem.objects.filter(
                pk__in=descendant_ids,
                is_deleted=False,
            ).values_list("tree_scope", "tree_department_id", "tree_user_id")
        }
        if descendant_namespaces != {namespace}:
            raise TaskDomainError(
                "任务子树包含其他任务树的节点",
                code="TREE_SCOPE_MISMATCH",
            )
        TaskItem.objects.filter(pk__in=descendant_ids, is_deleted=False).update(
            category=category,
            version=F("version") + 1,
            actor_user_id=actor_id,
            updated_at=timezone.now(),
        )


def _validate_task_category_target(
    request,
    category: TaskCategory | None,
    workspace,
) -> None:
    if category is not None and not can_manage_category(request, category, workspace):
        raise TaskDomainError(
            "当前视图不允许使用目标标签",
            code="CATEGORY_MANAGE_FORBIDDEN",
            status=403,
        )


def _validate_task_category_namespace(
    task: TaskItem,
    category: TaskCategory | None,
) -> None:
    if category is None:
        return
    if task_tree_namespace(task) != category_tree_namespace(category):
        raise TaskDomainError(
            "任务和标签不属于同一任务树",
            code="TREE_SCOPE_MISMATCH",
        )


def _validate_categorized_parent_target(request, parent: TaskItem | None, workspace) -> None:
    """A categorized task is a writable container only for an effective editor."""
    if (
        parent is not None
        and parent.category_id is not None
        and not can_edit_task(request, parent, workspace)
    ):
        raise TaskDomainError(
            "没有在此任务下新增或移动子任务的权限",
            code="TASK_PARENT_EDIT_FORBIDDEN",
            status=403,
        )


def _recipient_payload(payload: dict):
    return payload.get("recipients", payload.get("targets", []))


ASSIGNEE_WRITE_KEYS = frozenset({
    "assigneeDepartmentId",
    "assignees",
    "assigneeUserIds",
    "assigneeIds",
    "assigneeUserId",
    "assigneeUserName",
})


def _default_task_assignee_ids(request, tree_scope: str) -> list[str]:
    return [request_user_id(request)] if tree_scope == TaskItem.ORIGIN_PERSON else []


def _default_task_initiator(request, namespace) -> dict[str, str]:
    # Business initiator is optional outside personal work. Creation audit and
    # source-tree authority remain independent of this display/business field.
    personal_work = bool(_personal_work_creation_owner(namespace))
    return {
        "origin_user_id": request_user_id(request) if personal_work else "",
        "origin_user_name": request_user_name(request) if personal_work else "",
    }


def _assignee_payload(payload: dict, *, fallback: Iterable[str] = ()):
    for key in ("assignees", "assigneeUserIds", "assigneeIds"):
        if key in payload:
            return payload.get(key)
    if "assigneeUserId" in payload:
        value = payload.get("assigneeUserId")
        return [] if value in (None, "") else [value]
    return list(fallback)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def tasks_collection(request):
    if request.method == "GET":
        view = str(request.GET.get("view") or "all").strip().lower()
        try:
            department_id = _parse_optional_id(request.GET.get("departmentId"), field="部门ID")
            raw_tree_user_id = request.GET.get("userId", request.GET.get("treeUserId", ""))
            data = _workspace_payload(
                request,
                view=view,
                department_id=department_id,
                tree_user_id=str(raw_tree_user_id or "").strip(),
            )
            return JsonResponse({
                "ok": True,
                "items": data["tasks"],
                "tasks": data["tasks"],
                "nodes": data["nodes"],
                "count": data["taskCount"],
                "nodeCount": data["nodeCount"],
                "unplacedTaskIds": data["unplacedTaskIds"],
                "view": data["view"],
                "departmentId": data["departmentId"],
                "treeUserId": data["treeUserId"],
                "userId": data["userId"],
                "projectionRoots": data["projectionRoots"],
                "revision": data["revision"],
                "orgRevision": data["orgRevision"],
            })
        except TaskDomainError as exc:
            return _domain_error(exc)
        except AuthOrgClientError as exc:
            return _org_error(exc)

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    if TASK_WORKFLOW_DIRECT_WRITE_KEYS.intersection(payload):
        return _error(
            "请在处理过程中办理任务状态",
            status=409,
            code="WORKFLOW_ACTION_REQUIRED",
        )
    # Every persisted task needs an attributable creator. The platform auth
    # middleware normally guarantees this identity, but keeping the check at
    # the domain boundary also protects direct/internal calls that mark a
    # request as a system administrator without a user subject.
    if not request_user_id(request):
        return _error("当前会话没有有效用户", status=401, code="UNAUTHORIZED")
    try:
        display_type = str(payload.get("displayType") or TaskTreeNode.DISPLAY_TASK)
        if display_type not in {TaskTreeNode.DISPLAY_TASK, TaskTreeNode.DISPLAY_LABEL}:
            raise TaskDomainError("节点形态无效", code="INVALID_NODE_DISPLAY_TYPE")
        is_label = display_type == TaskTreeNode.DISPLAY_LABEL
        placement = _move_placement(payload)
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj, task_content_only=True)
        _departments, employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
            node_transfer=True,
        )
        origin_scope = normalize_origin_scope(payload.get("originScope") or payload.get("senderScope"))
        origin_department_id = None
        origin_department = None
        if origin_scope == TaskItem.ORIGIN_COMPANY:
            _require_company_tree_manager(request, workspace_obj)
        elif origin_scope == TaskItem.ORIGIN_DEPARTMENT:
            origin_department_id = _parse_optional_id(
                payload.get("originDepartmentId") or payload.get("senderDepartmentId"),
                field="发送部门ID",
            )
            if origin_department_id is None:
                raise TaskDomainError("部门任务必须指定发送部门", code="ORIGIN_DEPARTMENT_REQUIRED")
            try:
                origin_department = placement_departments().get(
                    pk=origin_department_id,
                )
            except TaskDepartment.DoesNotExist:
                raise TaskDomainError(
                    "发送部门不存在或已停用",
                    code="ORIGIN_DEPARTMENT_NOT_FOUND",
                ) from None
            if not can_send_from_department(request, origin_department, workspace_obj):
                return _error(
                    "只有该部门主管可以发出部门任务",
                    status=403,
                    code="DEPARTMENT_SEND_FORBIDDEN",
                )
        explicit_node_contract = any(
            key in payload
            for key in (
                "parentNodeId",
                "parent_node_id",
                "targetNodeId",
                "target_node_id",
            )
        )
        legacy_parent_contract = any(
            key in payload
            for key in ("parentId", "parentTaskId")
        )
        explicit_root_tree_contract = (
            placement == MOVE_PLACEMENT_INSIDE
            and any(key in payload for key in ("treeScope", "tree_scope"))
        )
        node_contract = explicit_node_contract or (
            explicit_root_tree_contract and not legacy_parent_contract
        )
        raw_parent_node_id, parent_node_value_present = _payload_value(
            payload,
            "parentNodeId",
            "parent_node_id",
        )
        parent_node_id = (
            _parse_optional_id(raw_parent_node_id, field="上级任务节点ID")
            if parent_node_value_present
            else None
        )
        parent_id = _parse_optional_id(
            payload.get("parentId") or payload.get("parentTaskId"),
            field="上级任务ID",
        )
        category_value_present = "categoryId" in payload or "classificationId" in payload
        raw_category_id = (
            payload.get("categoryId")
            if "categoryId" in payload
            else payload.get("classificationId")
        )
        category_id = (
            _parse_optional_id(raw_category_id, field="标签ID")
            if category_value_present
            else None
        )
        parent_node = None
        parent = None
        if parent_node_id is not None:
            parent_node = _task_node_by_id(parent_node_id, for_update=False)
            if not can_view_task_node(request, parent_node, workspace_obj):
                raise TaskDomainError(
                    "无权查看上级任务节点",
                    code="TASK_NODE_FORBIDDEN",
                    status=403,
                )
            parent = parent_node.task
            parent_id = int(parent.pk)
        elif parent_id is not None:
            try:
                parent = TaskItem.objects.select_related("origin_department", "category").get(
                    pk=parent_id,
                    is_deleted=False,
                )
            except TaskItem.DoesNotExist:
                raise TaskDomainError("上级任务不存在", code="PARENT_NOT_FOUND") from None
            _require_task_viewer(request, parent, workspace_obj)
            _validate_categorized_parent_target(request, parent, workspace_obj)
            validate_parent(None, parent)

        category = None
        if parent is not None:
            category = parent_node.category if parent_node is not None else parent.category
            if category is not None and not category.is_active:
                raise TaskDomainError("上级任务所在标签已停用", code="CATEGORY_NOT_FOUND")
            expected_category_id = (
                parent_node.category_id
                if parent_node is not None
                else parent.category_id
            )
            if category_value_present and category_id != expected_category_id:
                raise TaskDomainError(
                    "子任务标签必须与上级任务一致",
                    code="TASK_CATEGORY_MISMATCH",
                )
        elif category_id is not None:
            category = _category_from_id(category_id)

        fallback_tree_namespace = tree_namespace(
            origin_scope,
            origin_department_id if origin_scope == TaskItem.ORIGIN_DEPARTMENT else None,
            request_user_id(request) if origin_scope == TaskItem.ORIGIN_PERSON else "",
            strict=True,
        )
        if parent_node is not None:
            parent_node_namespace = task_node_tree_namespace(parent_node)
            if parent_node_namespace is None:
                raise TaskDomainError(
                    "上级任务节点的任务树归属无效",
                    code="INVALID_TREE_SCOPE",
                )
            _assert_requested_tree_namespace(payload, parent_node_namespace)
        else:
            _resolve_new_tree_namespace(
                payload,
                request,
                workspace_obj,
                parent=parent,
                category=category,
                fallback=fallback_tree_namespace,
            )
        if parent is None and category is not None:
            _validate_task_category_target(request, category, workspace_obj)

        tag = None
        tag_id = _parse_optional_id(payload.get("tagId") or payload.get("labelId"), field="标签ID")
        if tag_id is not None:
            try:
                tag = TaskTag.objects.select_related("parent").prefetch_related(
                    "permissions",
                    "parent__permissions",
                ).get(pk=tag_id, is_active=True)
            except TaskTag.DoesNotExist:
                raise TaskDomainError("标签不存在或已停用", code="TAG_NOT_FOUND") from None
            if not can_manage_tag(request, tag, workspace_obj):
                return _error("没有该标签的管理权限", status=403, code="TAG_MANAGE_FORBIDDEN")

        raw_todo_category_id, has_todo_category_id = _payload_value(
            payload,
            "todoTimelineCategoryId",
            "todo_timeline_category_id",
        )
        todo_category_id = (
            _parse_optional_id(raw_todo_category_id, field="时间图标签ID")
            if has_todo_category_id
            else None
        )
        todo_day = todo_timeline.effective_date(payload.get("todoTimelineDate"))
        todo_parent_task_id = _parse_optional_id(payload.get("todoTimelineParentTaskId"), field="上级时序任务ID")
        # A task created directly below a weekday has no category or parent
        # task. Keep the explicit day/other marker as a placement signal;
        # otherwise the task is created in the real personal tree but never
        # enters the user's timeline snapshot and disappears after reload.
        has_todo_placement = (
            has_todo_category_id
            or todo_parent_task_id is not None
            or payload.get("todoTimelineParentDay") is True
            or payload.get("todoTimelineParentOther") is True
        )
        if has_todo_placement or "todoTimelineDate" in payload:
            todo_timeline.require_task_creation_date(todo_day)
        if todo_parent_task_id is not None:
            todo_parent_task = _task_queryset().filter(pk=todo_parent_task_id, is_deleted=False, is_task=True).first()
            if todo_parent_task is None or not can_view_task(request, todo_parent_task, workspace_obj) or not task_belongs_to_personal_work(todo_parent_task, request_user_id(request), request=request):
                raise TaskDomainError("任务不存在或无权查看", code="TASK_NOT_FOUND", status=404)
        detail_html, detail_text = _normalize_task_detail(payload.get("detailHtml", ""))
        completion_confirmation_required = _strict_boolean_flag(
            payload,
            "completionConfirmationRequired",
            "completion_confirmation_required",
            field="完成确认",
            default=False,
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_revision(payload, workspace_obj, task_content_only=True)

            # The Auth directory was read during preflight. Refresh it after
            # acquiring the workspace lock so recipient validation cannot use
            # an employee/departments snapshot that became stale while this
            # request was waiting.
            _auth_departments, employees, fresh_org_revision = _refresh_directory_mutation(
                request,
                {**payload, "orgRevision": org_revision},
                org_revision,
            )
            workspace_obj.refresh_from_db(fields=["revision", "updated_by", "updated_at"])
            _lock_revision(payload, workspace_obj, task_content_only=True)

            # Re-read every mutable relation after taking the same workspace
            # lock used by delete/move/settings writes.  Otherwise a create
            # request could persist a parent/tag/department that another
            # request had just soft-deleted or deactivated.
            origin_department = None
            if origin_scope == TaskItem.ORIGIN_COMPANY:
                _require_company_tree_manager(request, workspace_obj)
            elif origin_scope == TaskItem.ORIGIN_DEPARTMENT:
                try:
                    origin_department = placement_departments(
                        TaskDepartment.objects.select_for_update()
                    ).get(pk=origin_department_id)
                except TaskDepartment.DoesNotExist:
                    raise TaskDomainError(
                        "发送部门不存在或已停用",
                        code="ORIGIN_DEPARTMENT_NOT_FOUND",
                    ) from None
                if not can_send_from_department(request, origin_department, workspace_obj):
                    return _error(
                        "只有该部门主管可以发出部门任务",
                        status=403,
                        code="DEPARTMENT_SEND_FORBIDDEN",
                    )

            parent_node = None
            parent = None
            if parent_node_id is not None:
                parent_node = _task_node_by_id(parent_node_id)
                if not can_view_task_node(request, parent_node, workspace_obj):
                    raise TaskDomainError(
                        "无权查看上级任务节点",
                        code="TASK_NODE_FORBIDDEN",
                        status=403,
                    )
                parent = parent_node.task
            elif parent_id is not None:
                try:
                    # Lock the task row directly.  ``origin_department`` is a
                    # nullable FK, and PostgreSQL rejects FOR UPDATE queries
                    # that try to lock the nullable side of the outer join
                    # generated by select_related().
                    parent = TaskItem.objects.select_for_update().get(
                        pk=parent_id,
                        is_deleted=False,
                    )
                except TaskItem.DoesNotExist:
                    raise TaskDomainError("上级任务不存在", code="PARENT_NOT_FOUND") from None
                _require_task_viewer(request, parent, workspace_obj)
                _validate_categorized_parent_target(request, parent, workspace_obj)
                validate_parent(None, parent)

            category = None
            if parent is not None:
                try:
                    category = (
                        _category_from_id(
                            parent_node.category_id
                            if parent_node is not None
                            else parent.category_id,
                            for_update=True,
                        )
                        if (
                            parent_node.category_id
                            if parent_node is not None
                            else parent.category_id
                        ) is not None
                        else None
                    )
                except TaskDomainError:
                    raise TaskDomainError(
                        "上级任务所在标签已停用",
                        code="CATEGORY_NOT_FOUND",
                    ) from None
                expected_category_id = (
                    parent_node.category_id
                    if parent_node is not None
                    else parent.category_id
                )
                if category_value_present and category_id != expected_category_id:
                    raise TaskDomainError(
                        "子任务标签必须与上级任务一致",
                        code="TASK_CATEGORY_MISMATCH",
                    )
            elif category_id is not None:
                category = _category_from_id(category_id, for_update=True)

            node_anchor_kind = None
            node_anchor_id = None
            if node_contract:
                (
                    resolved_tree_namespace,
                    parent_node,
                    category,
                    node_anchor_kind,
                    node_anchor_id,
                ) = _resolve_task_node_destination(
                    payload,
                    request,
                    workspace_obj,
                    placement=placement,
                    fallback_namespace=fallback_tree_namespace,
                )
                parent = parent_node.task if parent_node is not None else None
            else:
                resolved_tree_namespace = _resolve_new_tree_namespace(
                    payload,
                    request,
                    workspace_obj,
                    parent=parent,
                    category=category,
                    fallback=fallback_tree_namespace,
                    for_update=True,
                )
            if parent is not None and parent_node is None:
                parent_node = _task_node_for_legacy_task(
                    parent,
                    resolved_tree_namespace,
                    for_update=True,
                )
                if parent_node is None:
                    raise TaskDomainError(
                        "上级任务还没有可用的树节点，请刷新后重试",
                        code="PARENT_NODE_NOT_FOUND",
                        status=409,
                    )
            if not can_create_task_node(
                request,
                namespace=resolved_tree_namespace,
                parent_node=parent_node,
                category=category,
                workspace=workspace_obj,
            ):
                raise TaskDomainError(
                    "没有在目标位置新增任务节点的权限",
                    code="TASK_NODE_CREATE_FORBIDDEN",
                    status=403,
                )
            if parent is None and category is not None:
                _validate_task_category_target(request, category, workspace_obj)

            tag = None
            if tag_id is not None:
                tag = _tag_from_id(tag_id, for_update=True)
                if not can_manage_tag(request, tag, workspace_obj):
                    return _error("没有该标签的管理权限", status=403, code="TAG_MANAGE_FORBIDDEN")
            if has_todo_placement:
                todo_timeline.require_task_creation_date(todo_day)
                _lock_todo_category_template(request_user_id(request),
                    enable_daily=(payload.get("todoTimelineRevision") or {}).get("dailyArrangement") is True)
                todo_categories, todo_assignments = todo_timeline.state_for_date(request_user_id(request), todo_day,
                    daily=(payload.get("todoTimelineRevision") or {}).get("dailyArrangement") is True)
                todo_timeline.check_revision(todo_assignments, payload.get("todoTimelineRevision") or {})
                # Daily positions need not exist in the complete collection.
                # Validate against the same locked snapshot used for the write.
                if todo_category_id is not None:
                    _todo_category_from_state(todo_categories, todo_category_id)
                _validate_todo_parent_chain(
                    todo_categories,
                    todo_assignments,
                    parent_id=todo_category_id,
                    parent_task_id=todo_parent_task_id,
                )

            recipients = [] if is_label else normalize_recipients(
                _recipient_payload(payload),
                employees=employees,
                origin_scope=origin_scope,
                origin_department=origin_department,
            )
            from .task_assignment import normalize_assignment
            assignees, assigned_department = normalize_assignment(
                namespace=resolved_tree_namespace, departments=_auth_departments, request=request,
                department_id=None if is_label else payload.get("assigneeDepartmentId"),
                people=[] if is_label else _assignee_payload(
                    payload,
                    fallback=_default_task_assignee_ids(request, resolved_tree_namespace[0]),
                ),
                employees=employees,
            )
            primary_assignee = assignees[0] if assignees else None
            participants = normalize_participants(
                [] if is_label else payload.get("participantUserIds", []), employees,
            )
            creation_date = timezone.localdate()
            raw_start_date, has_start_date = _payload_value(
                payload,
                "startDate",
                "start_date",
            )
            start_date = (
                _normalize_start_date(raw_start_date)
                if has_start_date
                else todo_day if has_todo_placement else creation_date
            )
            raw_estimated_completion_date, has_estimated_completion_date = _payload_value(
                payload,
                "estimatedCompletionDate",
                "estimated_completion_date",
            )
            estimated_completion_date = (
                _normalize_estimated_completion_date(raw_estimated_completion_date)
                if has_estimated_completion_date
                else None
            )
            planning_horizon = (
                normalize_planning_horizon(payload["planningHorizon"])
                if "planningHorizon" in payload and not is_label
                else TaskItem.PLANNING_HORIZON_SHORT
            )
            planning_horizon_manual = "planningHorizon" in payload and not is_label
            legacy_parent = (
                parent
                if not node_contract
                and parent is not None
                and task_tree_namespace(parent) == resolved_tree_namespace
                else None
            )
            legacy_category = category if not node_contract else None
            destination_container = None
            task_sort_order = 0
            if not node_contract:
                destination_container = _task_destination_container(
                    resolved_tree_namespace,
                    parent=legacy_parent,
                    category=legacy_category,
                )
                task_sort_order = _next_container_sort_order(destination_container)
            node_destination_container = _task_node_destination_container(
                resolved_tree_namespace,
                parent_node=parent_node,
                category=category,
            )
            node_sort_order = _next_task_node_sort_order(node_destination_container)
            # Node-contract tasks keep only a neutral schema sentinel in the
            # deprecated TaskItem tree namespace columns until those constrained
            # columns are removed. Real placement belongs exclusively to the
            # TaskTreeNode created below.
            legacy_tree_namespace = (
                (TaskItem.ORIGIN_COMPANY, None, "")
                if node_contract
                else resolved_tree_namespace
            )
            task = TaskItem.objects.create(
                is_task=not is_label,
                personal_work_owner_id=_personal_work_creation_owner(resolved_tree_namespace),
                content=normalize_content(payload.get("content") or payload.get("title")),
                detail_html="" if is_label else detail_html,
                detail_text="" if is_label else detail_text,
                parent=legacy_parent,
                tag=tag,
                category=legacy_category,
                origin_scope=origin_scope,
                origin_department=origin_department,
                tree_scope=legacy_tree_namespace[0],
                tree_department_id=legacy_tree_namespace[1],
                tree_user_id=legacy_tree_namespace[2],
                sort_order=task_sort_order,
                assignee_user_id=primary_assignee["id"] if primary_assignee else "",
                assignee_user_name=primary_assignee["name"] if primary_assignee else "",
                assignee_department=assigned_department,
                assignee_department_name=assigned_department.name if assigned_department else "",
                start_date=None if is_label else start_date,
                estimated_completion_date=None if is_label else estimated_completion_date,
                planning_horizon=planning_horizon,
                task_labels=[] if is_label else normalize_task_labels(payload.get("taskLabels", [])),
                planning_horizon_manual=planning_horizon_manual,
                planning_horizon_changed_at=(
                    timezone.now() if planning_horizon == TaskItem.PLANNING_HORIZON_LONG else None
                ),
                workflow_stage="" if is_label else TaskItem.WORKFLOW_STAGE_PROCESSING,
                completion_confirmation_required=completion_confirmation_required,
                **_default_task_initiator(request, resolved_tree_namespace),
                created_by_user_id=request_user_id(request),
                created_by_name=request_user_name(request),
                actor_user_id=request_actor_id(request),
            )
            if has_todo_placement:
                if todo_assignments.daily:
                    todo_assignments.placements[task.pk] = {"isOriginal": True, "sortOrder": 0}
                todo_timeline.set_parent({row.pk: row for row in todo_categories}, todo_assignments,
                    ("task", task.pk), ("task", todo_parent_task_id) if todo_parent_task_id else
                    ("category", todo_category_id) if todo_category_id else
                    ("day", None) if payload.get("todoTimelineParentDay") is True else ("other", None))
                if "todoTimelineAfterNode" in payload:
                    parent_ref = ("task", todo_parent_task_id) if todo_parent_task_id else (
                        ("category", todo_category_id) if todo_category_id else
                        ("day", None) if payload.get("todoTimelineParentDay") is True else ("other", None))
                    _place_new_todo_node(request, todo_categories, todo_assignments, ("task", task.pk), parent_ref,
                                         payload.get("todoTimelineAfterNode"))
                todo_timeline.validate_structure(todo_categories, todo_assignments, MAX_CATEGORY_DEPTH)
                todo_timeline.save_state(request_user_id(request), todo_day, todo_categories, todo_assignments, request_actor_id(request))
            if not is_label:
                _create_task_process_record(
                    task,
                    request,
                    action=TaskProcessRecord.ACTION_CREATED,
                    from_stage=task.workflow_stage,
                    to_stage=task.workflow_stage,
                )
            validate_task_node_parent(
                None,
                parent_node,
                category=category,
                task_id=int(task.pk),
                destination_namespace=resolved_tree_namespace,
            )
            node = TaskTreeNode.objects.create(
                task=task,
                display_type=display_type,
                parent_node=parent_node,
                category=category,
                tree_scope=resolved_tree_namespace[0],
                tree_department_id=resolved_tree_namespace[1],
                tree_user_id=resolved_tree_namespace[2],
                tree_view_id=resolved_tree_namespace[3],
                sort_order=node_sort_order,
                created_by=request_actor_id(request),
                updated_by=request_actor_id(request),
            )
            TaskRecipient.objects.bulk_create([
                TaskRecipient(
                    task=task,
                    recipient_type=item["type"],
                    department=item["department"],
                    target_id=item["id"],
                    target_name=item["name"],
                )
                for item in recipients
            ])
            _replace_task_assignees(task, assignees, request=request, newly_created=True)
            replace_participants(task, participants)
            if (
                placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}
                and not node_contract
            ):
                anchor_kind, anchor = _relative_move_anchor(
                    payload,
                    request,
                    workspace_obj,
                    resolved_tree_namespace,
                    source_kind="task",
                    source_id=int(task.pk),
                )
                _place_moved_member(
                    source_kind="task",
                    source=task,
                    old_container=destination_container,
                    destination_container=destination_container,
                    placement=placement,
                    anchor_kind=anchor_kind,
                    anchor_id=int(anchor.pk),
                )
                if anchor_kind == "task":
                    node_anchor = _task_node_for_legacy_task(
                        anchor,
                        resolved_tree_namespace,
                        for_update=True,
                    )
                    if node_anchor is None:
                        raise TaskDomainError(
                            "排序锚点还没有可用的树节点",
                            code="MOVE_ANCHOR_CHANGED",
                            status=409,
                        )
                    node_anchor_kind = "node"
                    node_anchor_id = int(node_anchor.pk)
                else:
                    node_anchor_kind = "category"
                    node_anchor_id = int(anchor.pk)
            requested_node_sort_order = _requested_task_node_sort_order(payload)
            if (
                placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}
                or requested_node_sort_order is not None
            ):
                _place_task_node_member(
                    node=node,
                    old_container=None,
                    destination_container=node_destination_container,
                    placement=placement,
                    anchor_kind=node_anchor_kind,
                    anchor_id=node_anchor_id,
                    requested_sort_order=requested_node_sort_order,
                    actor_id=request_actor_id(request),
                )
            created_snapshot = _task_history_snapshot(task)
            record_history(
                request,
                target_type=TaskHistoryLog.TARGET_TASK,
                target_id=task.pk,
                target_name=task.content,
                action="created",
                action_label="新建标签" if is_label else "新建任务",
                summary=history_summary(f"新建{'标签' if is_label else '任务'}「{task.content}」"),
                details={
                    "nodeId": str(node.pk),
                    "after": _compact_task_history_snapshot(created_snapshot),
                    "location": _task_node_history_snapshot(int(node.pk)),
                },
            )
            next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
        task = _task_queryset().get(pk=task.pk)
        node = _task_node_by_id(node.pk, for_update=False)
        item = _serialize_task(
            task,
            request,
            workspace_obj,
            include_details=True,
            include_legacy_structure=not _task_has_node_history(task),
        )
        serialized_node = _serialize_task_node(node, request, workspace_obj)
        return JsonResponse({
            "ok": True,
            "created": True,
            "item": item,
            "task": item,
            "node": serialized_node,
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        }, status=201)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    except IntegrityError:
        return _error("任务保存冲突，请刷新后重试", status=409, code="TASK_CONFLICT")


@csrf_exempt
def retired_category_endpoint(request, category_id=None):
    """Old browser writes must not recreate the retired parallel tree."""
    return _error(
        "节点结构已升级，请刷新页面后重试", status=409, code="TREE_SCHEMA_UPDATED",
    )


def _change_task_node_presentation(request, node, task, display_type, employees, workspace_obj):
    """Apply one authorized presentation change inside the caller's transaction."""
    before = _task_node_history_snapshot(node.pk)
    from .task_label_conversion import demote_tasks, detach_node
    if display_type == TaskTreeNode.DISPLAY_LABEL and task.is_task:
        if is_original_task_node(node):
            demote_tasks(request, [task], workspace_obj)
            node.refresh_from_db()
        else:
            detach_node(request, node)
            record_history(request, target_type=TaskHistoryLog.TARGET_TASK, target_id=task.pk,
                target_name=task.content, node_id=node.pk, action="node_presentation_changed",
                action_label="转为独立标签", summary="引用位置转为独立标签，解除原任务关联",
                details={"before": before, "after": _task_node_history_snapshot(node.pk)})
        return
    if display_type == TaskTreeNode.DISPLAY_TASK and node.display_type == TaskTreeNode.DISPLAY_LABEL:
        # Legacy label presentations may still share a business task or another
        # label's content. Promotion must never reconnect those old references.
        if task.is_task and is_original_task_node(node):
            demote_tasks(request, [task], workspace_obj)
            node.refresh_from_db()
            task = node.task
        elif task.is_task or TaskTreeNode.objects.filter(task_id=task.pk, is_deleted=False).exclude(pk=node.pk).exists():
            task = detach_node(request, node)
    if display_type == TaskTreeNode.DISPLAY_TASK and not task.is_task:
        # An independent label starts a new workflow; it never restores the
        # retired task's business fields or its former references.
        user_id = request_user_id(request)
        assignees = normalize_assignees(
            _default_task_assignee_ids(request, node.tree_scope), employees=employees,
        )
        primary_assignee = assignees[0] if assignees else None
        # Promotion uses the same source-tree authority as creation.
        if node.tree_scope == TaskItem.ORIGIN_DEPARTMENT:
            origin_scope = TaskItem.ORIGIN_DEPARTMENT
            origin_department_id = node.tree_department_id
        elif node.tree_scope == TaskItem.ORIGIN_COMPANY and company_tree_permission_level(request, workspace_obj) == "manage":
            origin_scope = TaskItem.ORIGIN_COMPANY
            origin_department_id = None
        else:
            origin_scope = TaskItem.ORIGIN_PERSON
            origin_department_id = None
        previous_label = task
        namespace = task_node_tree_namespace(node)
        task = TaskItem.objects.create(
            content=previous_label.content, origin_scope=origin_scope,
            origin_department_id=origin_department_id,
            source_scope=namespace[0], source_department_id=namespace[1],
            source_user_id=namespace[2], source_view_id=namespace[3], original_node=node,
            personal_work_owner_id=_personal_work_creation_owner(namespace),
            **_default_task_initiator(request, namespace),
            created_by_user_id=user_id, created_by_name=request_user_name(request),
            actor_user_id=request_actor_id(request),
            assignee_user_id=primary_assignee["id"] if primary_assignee else "",
            assignee_user_name=primary_assignee["name"] if primary_assignee else "",
            start_date=timezone.localdate(), estimated_completion_date=None,
            completion_confirmation_required=False,
        )
        node.task = task
        # The old content remains an audit record; the new task receives no old
        # details, attachments, participants, followers or workflow history.
        previous_label.is_deleted = True
        previous_label.version += 1
        previous_label.actor_user_id = request_actor_id(request)
        previous_label.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
        _replace_task_assignees(task, assignees, request=request, newly_created=True)
        _create_task_process_record(
            task, request, action=TaskProcessRecord.ACTION_CREATED,
            from_stage=task.workflow_stage, to_stage=task.workflow_stage,
        )
    if node.display_type != display_type:
        node.display_type = display_type
        node.version += 1
        node.updated_by = request_actor_id(request)
        node.save(update_fields=["task", "display_type", "version", "updated_by", "updated_at"])
    label = "转为标签" if display_type == TaskTreeNode.DISPLAY_LABEL else "转为任务"
    record_history(
        request, target_type=TaskHistoryLog.TARGET_TASK, target_id=task.pk,
        target_name=task.content, node_id=node.pk, action="node_presentation_changed",
        action_label=label, summary=history_summary(f"将当前位置「{task.content}」{label}"),
        details={"before": before, "after": _task_node_history_snapshot(node.pk)},
    )


@csrf_exempt
@require_http_methods(["PATCH"])
def task_node_presentation(request, node_id: int):
    """Convert an original globally, or detach just the selected reference."""
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    display_type = payload.get("displayType")
    if display_type not in {TaskTreeNode.DISPLAY_LABEL, TaskTreeNode.DISPLAY_TASK}:
        return _error("节点形态无效", status=400, code="INVALID_NODE_DISPLAY_TYPE")
    try:
        versions = conversion_versions(payload)
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj, task_content_only=versions is not None)
        _departments, _employees, org_revision = _preflight_directory_mutation(request, payload)
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_revision(payload, workspace_obj, task_content_only=versions is not None)
            _departments, employees, fresh_org_revision = _refresh_directory_mutation(
                request, payload, org_revision,
            )
            node = _task_node_by_id(node_id)
            task = _task_by_id(node.task_id)
            node.task = task
            if not can_move_task_node(request, node, workspace_obj) or not can_edit_task(request, task, workspace_obj):
                raise TaskDomainError("没有转换此节点的权限", code="NODE_CONVERT_FORBIDDEN", status=403)
            _lock_task_node_version(payload, node)
            check_conversion_versions(versions, [task])
            _change_task_node_presentation(request, node, task, display_type, employees, workspace_obj)
            next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
        # Permission caches built before promotion must not retain the old
        # text-only roles when serializing the committed content.
        for key in list(vars(request)):
            if key.startswith("_task_") and ("permission" in key or "direct" in key):
                delattr(request, key)
        node = _task_node_by_id(node.pk, for_update=False)
        task = _task_queryset().get(pk=node.task_id)
        item = _serialize_task(task, request, workspace_obj, include_legacy_structure=False)
        return JsonResponse({
            "ok": True, "item": item, "task": item,
            "node": _serialize_task_node(node, request, workspace_obj),
            "reloadWorkspace": True,
            "revision": next_revision, "orgRevision": fresh_org_revision,
        })
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
def task_item(request, task_id: int):
    if request.method == "GET":
        try:
            if "operationId" in request.GET:
                from .task_edit_receipts import recover
                response = JsonResponse(recover(request, task_id, request.GET["operationId"]))
                response["Cache-Control"] = "no-store"
                return response
            auth_departments, employees, org_revision = _org_snapshot(
                request,
                required=True,
            )
            workspace_obj = get_or_create_workspace(request)
            task = _task_detail_queryset().filter(pk=task_id).first()
            if task is None:
                return _error(
                    "任务不存在或无权查看",
                    status=404,
                    code="TASK_NOT_FOUND",
                )
            read_request, supervised = _personal_work_read_request(
                request, task, (auth_departments, employees, org_revision),
            )
            if not can_view_task(read_request, task, workspace_obj):
                return _error("任务不存在或无权查看", status=404, code="TASK_NOT_FOUND")
            item = _serialize_task(
                task,
                read_request,
                workspace_obj,
                include_details=True,
                include_legacy_structure=not _task_has_node_history(task),
            )
            if supervised:
                item = {**_personal_work_read_only(item), "personalWorkReadOnly": True}
                _personal_work_attachment_links(item.get("attachments", []), request_user_id(read_request))
            return JsonResponse({
                "ok": True,
                "item": item,
                "task": item,
                "revision": str(workspace_obj.revision),
                "orgRevision": org_revision,
            })
        except TaskDomainError as exc:
            return _domain_error(exc)
        except AuthOrgClientError as exc:
            return _org_error(exc)

    payload = _body(request)
    if payload is None and request.method == "DELETE" and not request.body.strip():
        payload = {}
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    if request.method == "PATCH" and TASK_WORKFLOW_DIRECT_WRITE_KEYS.intersection(payload):
        return _error(
            "请在处理过程中办理任务状态",
            status=409,
            code="WORKFLOW_ACTION_REQUIRED",
        )
    changes_recipients = "recipients" in payload or "targets" in payload
    changes_assignees = any(key in payload for key in ASSIGNEE_WRITE_KEYS)
    task_content_only = request.method in {"PATCH", "DELETE"} and not {
        "parentId", "parentTaskId", "categoryId", "classificationId",
    }.intersection(payload)
    try:
        from . import task_edit_receipts
        edit_identity = task_edit_receipts.edit_identity(request, task_id, payload) if request.method == "PATCH" else None
        workspace_obj = get_or_create_workspace(request)
        saved_receipt = task_edit_receipts.existing(edit_identity)
        if saved_receipt is not None:
            _, _, org_revision = _org_snapshot(request, required=True)
            return JsonResponse(task_edit_receipts.response(request, saved_receipt, workspace_obj, org_revision=org_revision))
        _lock_revision(payload, workspace_obj, task_content_only=task_content_only)
        _departments, _employees, preflight_org_revision = (
            _preflight_directory_mutation(request, payload, node_transfer=task_content_only)
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            saved_receipt = task_edit_receipts.existing(edit_identity)
            if saved_receipt is not None:
                return JsonResponse(task_edit_receipts.response(request, saved_receipt, workspace_obj,
                    org_revision=preflight_org_revision))
            _lock_revision(payload, workspace_obj, task_content_only=task_content_only)
            _departments, employees, fresh_org_revision = (
                _refresh_directory_mutation(
                    request,
                    {**payload, "orgRevision": preflight_org_revision} if task_content_only else payload,
                    preflight_org_revision,
                )
            )
            task = _task_by_id(task_id)
            if request.method == "PATCH" and not task.is_task:
                allowed_label_fields = {"content", "title", "version", "revision", "orgRevision", "operationId"}
                if set(payload) - allowed_label_fields:
                    raise TaskDomainError("请先将标签转为任务再修改任务信息", code="TASK_FIELDS_NOT_ENABLED")
            if request.method == "DELETE":
                if payload.get("sourceNodeId") and str(task.original_node_id or "") != str(payload["sourceNodeId"]):
                    raise TaskDomainError("引用位置只能移除引用，请在任务本体位置删除任务",
                                          code="TASK_REFERENCE_DELETE_FORBIDDEN", status=403)
                if payload.get("todoPosition"):
                    from .task_identity import is_original_todo_position
                    position = payload["todoPosition"]
                    if not isinstance(position, dict) or not is_original_todo_position(task,
                        request_user_id(request), position.get("kind"), position.get("id") or 0,
                        incoming=position.get("incomingEntry") is True,
                        daily=position.get("dailyArrangement") is True,
                        day=todo_timeline.effective_date(position.get("effectiveDate"))):
                        raise TaskDomainError("引用位置只能移除引用", code="TASK_REFERENCE_DELETE_FORBIDDEN", status=403)
                if not can_delete_task(request, task, workspace_obj):
                    return _error(
                        "只有任务创建人可以删除任务",
                        status=403,
                        code="TASK_DELETE_FORBIDDEN",
                    )
            elif not can_edit_task(request, task, workspace_obj) and not (
                changes_assignees
                and set(payload) <= ASSIGNEE_WRITE_KEYS | task_edit_receipts.TASK_EDIT_CONTEXT_FIELDS
                and can_transfer_task(task, request)
            ) and not (
                not task_content_only
                and set(payload) <= {"parentId", "parentTaskId", "categoryId", "classificationId",
                    "version", "revision", "orgRevision", "operationId"}
                and task_tree_namespace(task) is not None
                and can_manage_task_tree_namespace(request, task_tree_namespace(task), workspace_obj)
            ):
                return _error(
                    "没有编辑此任务的权限",
                    status=403,
                    code="TASK_EDIT_FORBIDDEN",
                )
            transfer_allowed = can_transfer_task(task, request) if changes_assignees else False
            _lock_task_version(payload, task)
            has_node_history = bool(task.original_document_id) or TaskTreeNode.objects.filter(task=task).exists()
            history_fields = (
                TASK_HISTORY_FIELDS
                if has_node_history
                else LEGACY_TASK_HISTORY_FIELDS
            )
            before_history = (
                _task_history_snapshot(task)
                if has_node_history
                else _legacy_task_history_snapshot(task)
            )
            from .task_acceptance_references import assignment_snapshot, detach_reassigned_references
            previous_assignment = assignment_snapshot(task) if changes_assignees else None
            if request.method == "DELETE":
                removed_node_ids: list[int] = []
                promoted_node_ids: list[int] = []
                removed_nodes_history: list[dict] = []
                if has_node_history:
                    # The node contract owns all structural cleanup. Legacy
                    # TaskItem parent/category values may be stale and must not
                    # authorize or block a global content deletion.
                    (
                        removed_node_ids,
                        promoted_node_ids,
                        removed_nodes_history,
                    ) = _soft_delete_task_tree_nodes(
                        task,
                        actor_id=request_actor_id(request),
                    )
                else:
                    # Explicit compatibility for rows created outside the node
                    # contract. Once a task has any node history this branch is
                    # never used, including after its last node is removed.
                    task_namespace = task_tree_namespace(task)
                    if task_namespace is None:
                        raise TaskDomainError(
                            "任务的兼容任务树归属无效",
                            code="INVALID_TREE_SCOPE",
                        )
                    _assert_requested_tree_namespace(payload, task_namespace)
                    promoted_parent = (
                        task.parent
                        if task.parent is not None
                        and task_tree_namespace(task.parent) == task_namespace
                        else None
                    )
                    direct_children = TaskItem.objects.filter(
                        parent=task,
                        is_deleted=False,
                        tree_scope=task_namespace[0],
                        tree_department_id=task_namespace[1],
                        tree_user_id=task_namespace[2],
                    )
                    if (
                        promoted_parent is None
                        and direct_children.filter(category__isnull=True).exists()
                    ):
                        _authorize_tree_root(
                            request,
                            task_namespace,
                            workspace_obj,
                            for_update=True,
                        )
                    direct_children.update(
                        parent=promoted_parent,
                        version=F("version") + 1,
                        actor_user_id=request_actor_id(request),
                        updated_at=timezone.now(),
                    )
                from .task_identity import delete_todo_positions
                dated_changes = delete_todo_positions(task.pk)
                task.is_deleted = True
                task.version += 1
                task.actor_user_id = request_actor_id(request)
                task.save(update_fields=["is_deleted", "version", "actor_user_id", "updated_at"])
                undo_history = record_history(
                    request,
                    target_type=TaskHistoryLog.TARGET_TASK,
                    target_id=task.pk,
                    target_name=task.content,
                    action="deleted",
                    action_label="删除任务",
                    summary=history_summary(
                        f"删除任务「{task.content}」",
                        lines=(f"移除 {len(removed_node_ids)} 个任务位置",),
                    ),
                    details={
                        "before": _compact_task_history_snapshot(before_history),
                        "removedNodeIds": [str(value) for value in removed_node_ids],
                        "promotedNodeIds": [str(value) for value in promoted_node_ids],
                        "datedChanges": dated_changes,
                        **(
                            {
                                "undo": _undo_marker(
                                    workspace_obj,
                                    "task_deleted",
                                    taskVersionAfter=task.version,
                                    removedNodes=removed_nodes_history,
                                )
                            }
                            if has_node_history
                            else {}
                        ),
                    },
                )
                next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
                response_payload = {
                    "ok": True,
                    "deleted": True,
                    "revision": next_revision,
                    "id": str(task.pk),
                    "taskId": str(task.pk),
                    "removedNodeIds": [str(node_id) for node_id in removed_node_ids],
                    "promotedNodeIds": [str(node_id) for node_id in promoted_node_ids],
                    "affectedLocationCount": len(removed_node_ids),
                }
                if has_node_history:
                    response_payload["undo"] = _undo_response(
                        undo_history,
                        "撤销删除任务",
                        next_revision,
                    )
                return JsonResponse(response_payload)

            if "content" in payload or "title" in payload:
                value = payload.get("content") if "content" in payload else payload.get("title")
                task.content = normalize_content(value)
            if "detailHtml" in payload:
                task.detail_html, task.detail_text = _normalize_task_detail(
                    payload.get("detailHtml")
                )
            raw_start_date, has_start_date = _payload_value(
                payload,
                "startDate",
                "start_date",
            )
            if has_start_date:
                task.start_date = _normalize_start_date(raw_start_date)
            raw_estimated_completion_date, has_estimated_completion_date = _payload_value(
                payload,
                "estimatedCompletionDate",
                "estimated_completion_date",
            )
            if has_estimated_completion_date:
                from .task_deadline_workflow import required_date_edit
                next_due = _normalize_estimated_completion_date(raw_estimated_completion_date)
                required_date_edit(request, task, next_due)
                task.estimated_completion_date = next_due
            if has_start_date and task.start_date and task.estimated_completion_date and task.start_date > task.estimated_completion_date:
                from .task_deadline_workflow import required_date_edit
                required_date_edit(request, task, None)
            if "planningHorizon" in payload:
                selected_horizon = normalize_planning_horizon(payload["planningHorizon"])
                if selected_horizon == TaskItem.PLANNING_HORIZON_LONG and task.planning_horizon != selected_horizon:
                    task.planning_horizon_changed_at = timezone.now()
                task.planning_horizon = selected_horizon
                task.planning_horizon_manual = True
            if "taskLabels" in payload:
                if not task.is_task:
                    raise TaskDomainError("文本节点不能设置任务标签", code="TASK_LABELS_REQUIRE_TASK")
                task.task_labels = normalize_task_labels(payload["taskLabels"])
            _raw_completion_confirmation, has_completion_confirmation = _payload_value(
                payload,
                "completionConfirmationRequired",
                "completion_confirmation_required",
            )
            if has_completion_confirmation:
                completion_confirmation_required = _strict_boolean_flag(
                    payload,
                    "completionConfirmationRequired",
                    "completion_confirmation_required",
                    field="完成确认",
                    default=task.completion_confirmation_required,
                )
                if (
                    completion_confirmation_required
                    != task.completion_confirmation_required
                ):
                    if not can_manage_task_lifecycle(request, task, workspace_obj):
                        raise TaskDomainError(
                            "只有任务发起方可以修改完成确认方式",
                            code="COMPLETION_CONFIRMATION_EDIT_FORBIDDEN",
                            status=403,
                        )
                    if (
                        task.workflow_stage
                        == TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION
                        and task.pending_action == TaskItem.PENDING_ACTION_COMPLETE
                    ):
                        raise TaskDomainError(
                            "任务正在等待完成确认，不能修改完成确认方式",
                            code="COMPLETION_CONFIRMATION_IN_PROGRESS",
                            status=409,
                        )
                    task.completion_confirmation_required = (
                        completion_confirmation_required
                    )
            parent_value_present = "parentId" in payload or "parentTaskId" in payload
            category_value_present = "categoryId" in payload or "classificationId" in payload
            legacy_structure_changed = parent_value_present or category_value_present
            if legacy_structure_changed and has_node_history:
                raise TaskDomainError(
                    "任务结构已由节点管理，请使用任务节点移动接口",
                    code="TASK_NODE_ENDPOINT_REQUIRED",
                    status=409,
                )
            if parent_value_present or category_value_present:
                task_namespace = task_tree_namespace(task)
                if task_namespace is None:
                    raise TaskDomainError(
                        "任务的兼容任务树归属无效",
                        code="INVALID_TREE_SCOPE",
                    )
                _assert_requested_tree_namespace(payload, task_namespace)
                if (
                    task_namespace[0] == TaskItem.ORIGIN_DEPARTMENT
                    and not can_manage_task_tree_namespace(
                        request,
                        task_namespace,
                        workspace_obj,
                    )
                ):
                    raise TaskDomainError(
                        "只有部门主管可以调整部门任务树",
                        code="TASK_MOVE_FORBIDDEN",
                        status=403,
                    )
                parent = task.parent
                if parent_value_present:
                    raw_parent_id = (
                        payload.get("parentId")
                        if "parentId" in payload
                        else payload.get("parentTaskId")
                    )
                    parent_id = _parse_optional_id(raw_parent_id, field="上级任务ID")
                    parent = None
                    if parent_id is not None:
                        try:
                            parent = TaskItem.objects.select_related(
                                "origin_department",
                                "category",
                            ).get(pk=parent_id, is_deleted=False)
                        except TaskItem.DoesNotExist:
                            raise TaskDomainError("上级任务不存在", code="PARENT_NOT_FOUND") from None
                        _require_task_viewer(request, parent, workspace_obj)
                        if parent.pk != task.parent_id:
                            _validate_categorized_parent_target(
                                request,
                                parent,
                                workspace_obj,
                            )
                    validate_parent(task, parent)

                requested_category_id = None
                if category_value_present:
                    raw_category_id = (
                        payload.get("categoryId")
                        if "categoryId" in payload
                        else payload.get("classificationId")
                    )
                    requested_category_id = _parse_optional_id(raw_category_id, field="标签ID")

                if parent is not None:
                    category = (
                        _category_from_id(parent.category_id, for_update=True)
                        if parent.category_id is not None
                        else None
                    )
                    if category_value_present and requested_category_id != parent.category_id:
                        raise TaskDomainError(
                            "子任务标签必须与上级任务一致",
                            code="TASK_CATEGORY_MISMATCH",
                        )
                elif category_value_present:
                    category = (
                        _category_from_id(requested_category_id, for_update=True)
                        if requested_category_id is not None
                        else None
                    )
                else:
                    category = task.category

                direct_category_target = bool(
                    parent is None
                    and category is not None
                    and category_value_present
                    and (
                        category.pk != task.category_id
                        or (parent_value_present and task.parent_id is not None)
                    )
                )
                if category is not None and (
                    category.pk != task.category_id
                    or direct_category_target
                ):
                    _validate_task_category_namespace(task, category)
                    _validate_task_category_target(request, category, workspace_obj)
                elif category is not None:
                    _validate_task_category_namespace(task, category)
                if parent is None and category is None:
                    _authorize_tree_root(
                        request,
                        task_namespace,
                        workspace_obj,
                        for_update=True,
                    )
                _sync_task_subtree_category(
                    task,
                    category,
                    actor_id=request_actor_id(request),
                )
                task.parent = parent
                task.category = category
            if "tagId" in payload or "labelId" in payload:
                raw_tag_id = payload.get("tagId") if "tagId" in payload else payload.get("labelId")
                tag_id = _parse_optional_id(raw_tag_id, field="标签ID")
                # The editor sends the current tag together with content and
                # parent changes.  Re-check ACL only when the tag relation is
                # actually changing; otherwise an inherited permission update
                # could unexpectedly lock the task owner out of editing text.
                if tag_id != task.tag_id:
                    try:
                        previous_tag = task.tag
                    except TaskTag.DoesNotExist:
                        previous_tag = None
                    # A tag may be soft-deleted while tasks still reference
                    # it.  Its inactive state must not strand an otherwise
                    # authorized task owner: they still need to clear or
                    # replace the stale relation.  Any newly selected active
                    # tag is checked below as usual.
                    if (
                        previous_tag is not None
                        and previous_tag.is_active
                        and not can_manage_tag(request, previous_tag, workspace_obj)
                    ):
                        return _error("没有原标签的管理权限", status=403, code="TAG_MANAGE_FORBIDDEN")
                    tag = None
                    if tag_id is not None:
                        try:
                            tag = TaskTag.objects.select_related("parent").prefetch_related("permissions", "parent__permissions").get(pk=tag_id, is_active=True)
                        except TaskTag.DoesNotExist:
                            raise TaskDomainError("标签不存在或已停用", code="TAG_NOT_FOUND") from None
                        if not can_manage_tag(request, tag, workspace_obj):
                            return _error("没有该标签的管理权限", status=403, code="TAG_MANAGE_FORBIDDEN")
                    task.tag = tag
            if changes_assignees:
                current_assignee_ids = [
                    item["userId"] for item in _task_assignee_items(task)
                ]
                from .task_assignment import normalize_assignment
                from .task_permissions import task_source_namespace
                writes_people = any(key in payload for key in (
                    "assignees", "assigneeUserIds", "assigneeIds", "assigneeUserId"))
                assignees, assigned_department = normalize_assignment(
                    namespace=task_source_namespace(task), departments=_departments, request=request,
                    existing_department=task.assignee_department,
                    department_id=payload.get("assigneeDepartmentId",
                        None if writes_people else task.assignee_department_id),
                    people=_assignee_payload(payload, fallback=(
                        [] if "assigneeDepartmentId" in payload else current_assignee_ids)),
                    employees=employees or [],
                )
                if not transfer_allowed and (
                    [item["id"] for item in assignees] != current_assignee_ids
                    or (assigned_department.pk if assigned_department else None) != task.assignee_department_id
                ):
                    raise TaskDomainError("当前阶段不能分配或转交任务", code="TASK_TRANSFER_FORBIDDEN", status=403)
                _replace_task_assignees(task, assignees, request=request)
                task.assignee_department = assigned_department
                task.assignee_department_name = assigned_department.name if assigned_department else ""
            if changes_recipients:
                normalized = normalize_recipients(
                    _recipient_payload(payload),
                    employees=employees,
                    origin_scope=task.origin_scope,
                    origin_department=task.origin_department,
                )
                TaskRecipient.objects.filter(task=task).delete()
                TaskRecipient.objects.bulk_create([
                    TaskRecipient(
                        task=task,
                        recipient_type=item["type"],
                        department=item["department"],
                        target_id=item["id"],
                        target_name=item["name"],
                    )
                    for item in normalized
                ])
            if "participantUserIds" in payload:
                replace_participants(task, normalize_participants(payload["participantUserIds"], employees))
            task.version += 1
            task.actor_user_id = request_actor_id(request)
            task_update_fields = [
                "content",
                "detail_html",
                "detail_text",
                "tag",
                "assignee_user_id",
                "assignee_user_name",
                "assignee_department",
                "assignee_department_name",
                "start_date",
                "estimated_completion_date",
                "estimated_completion_set_at",
                "planning_horizon",
                "planning_horizon_manual",
                "planning_horizon_changed_at",
                "task_labels",
                "completion_confirmation_required",
                "version",
                "actor_user_id",
                "updated_at",
            ]
            if legacy_structure_changed:
                task_update_fields.extend(["parent", "category"])
            task.save(update_fields=task_update_fields)
            changed_documents = []
            if changes_assignees:
                changed_documents = detach_reassigned_references(request, task, previous_assignment, workspace_obj,
                    (_departments, employees, fresh_org_revision))
            from .task_acceptance_positions import complete_automatic_acceptance, visible_automatic_acceptance
            automatic_placement = complete_automatic_acceptance(request, task, workspace_obj)
            if automatic_placement:
                changed_documents = list(set(map(str, changed_documents)) | set(automatic_placement["mapVersions"]))
            after_history = (
                _task_history_snapshot(task)
                if has_node_history
                else _legacy_task_history_snapshot(task)
            )
            changes = _task_history_changes(before_history, after_history, history_fields)
            if changes:
                record_history(
                    request,
                    target_type=TaskHistoryLog.TARGET_TASK,
                    target_id=task.pk,
                    target_name=task.content,
                    action="updated",
                    action_label="编辑任务",
                    summary=history_summary(
                        f"编辑任务「{task.content}」",
                        changes=changes,
                    ),
                    details={
                        "changes": changes,
                        "before": _compact_task_history_snapshot(before_history),
                        "after": _compact_task_history_snapshot(after_history),
                    },
                )
            next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
            saved_receipt = task_edit_receipts.record(edit_identity, task, changed_documents,
                automatic_placement=automatic_placement)
        task = _task_queryset().get(pk=task.pk)
        if changed_documents:
            request._task_document_positions = {}
        still_readable = can_view_task(request, task, workspace_obj)
        item = _serialize_task(
            task,
            request,
            workspace_obj,
            include_details=True,
            include_legacy_structure=not _task_has_node_history(task),
        ) if still_readable else None
        response_payload = {
            "ok": True,
            "changed": True,
            "item": item,
            "task": item,
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        }
        if saved_receipt is not None:
            response_payload["taskMutationReceipt"] = task_edit_receipts.receipt_payload(saved_receipt)
        if not still_readable:
            response_payload["unavailableTaskIds"] = [str(task.pk)]
        visible_placement = visible_automatic_acceptance(request, task, automatic_placement) if still_readable else None
        if visible_placement:
            response_payload["automaticAcceptances"] = [{"taskId": str(task.pk), "placement": visible_placement,
                "receiptId": f"automatic:{task.pk}:{task.version}"}]
            response_payload["reloadWorkspace"] = True
        if changed_documents:
            from .task_document_views import mutation_documents
            response_payload.update(mutation_documents(request, workspace_obj, changed_documents))
        return JsonResponse(response_payload)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


def _task_process_query_int(
    value,
    *,
    default: int,
    field: str,
    maximum: int,
) -> int:
    if value in (None, ""):
        return default
    try:
        normalized = int(value)
    except (TypeError, ValueError):
        normalized = 0
    if normalized < 1 or normalized > maximum:
        raise TaskDomainError(
            f"{field} 必须是 1 到 {maximum} 的整数",
            code="INVALID_PROCESS_QUERY",
        )
    return normalized


@require_GET
def history(request, target_type: str, target_id: str):
    normalized_type = str(target_type or "").strip().lower()
    timeline_category = normalized_type == "todo-category"
    if timeline_category:
        normalized_type = TaskHistoryLog.TARGET_CATEGORY
    if normalized_type not in {
        TaskHistoryLog.TARGET_TASK,
        TaskHistoryLog.TARGET_CATEGORY,
    }:
        return _error(
            "历史记录类型不存在",
            status=404,
            code="HISTORY_TARGET_NOT_FOUND",
        )
    try:
        normalized_id = _parse_optional_id(target_id, field="历史记录对象ID")
        if normalized_id is None:
            raise TaskDomainError(
                "历史记录对象不存在",
                code="HISTORY_TARGET_NOT_FOUND",
                status=404,
            )
        page_size = _task_process_query_int(
            request.GET.get("pageSize"),
            default=DEFAULT_HISTORY_PAGE_SIZE,
            field="pageSize",
            maximum=MAX_HISTORY_PAGE_SIZE,
        )
        page = _task_process_query_int(
            request.GET.get("page"),
            default=1,
            field="page",
            maximum=100_000,
        )
        auth_departments, employees, org_revision = _org_snapshot(
            request,
            required=True,
        )
        workspace_obj = get_or_create_workspace(request)
        queryset = TaskHistoryLog.objects.filter(
            target_type=normalized_type,
            target_id=str(normalized_id),
        )
        redact_details = False
        node_id = None
        if normalized_type == TaskHistoryLog.TARGET_TASK:
            task = _task_queryset().filter(pk=normalized_id).first()
            if task is None:
                return _error(
                    "任务不存在或无权查看",
                    status=404,
                    code="TASK_NOT_FOUND",
                )
            read_request, _supervised = _personal_work_read_request(
                request, task, (auth_departments, employees, org_revision),
            )
            if not can_view_task(read_request, task, workspace_obj):
                return _error("任务不存在或无权查看", status=404, code="TASK_NOT_FOUND")
            raw_node_id = request.GET.get("nodeId")
            if raw_node_id == "timeline":
                node_id = "timeline"
                if not task_belongs_to_personal_work(task, request_user_id(read_request), request=read_request):
                    return _error("任务不属于个人工作", status=404, code="TASK_NOT_FOUND")
                queryset = queryset.filter(Q(node_id="") | Q(node_id__startswith="timeline:", details__ownerUserId=request_user_id(read_request)))
            elif isinstance(raw_node_id, str) and raw_node_id.startswith("map:"):
                from .task_document_service import require_task_position
                node_id = require_task_position(read_request, raw_node_id, task, workspace_obj)
                queryset = queryset.filter(Q(node_id="") | Q(node_id=node_id))
            elif raw_node_id not in (None, ""):
                node_id = _parse_optional_id(raw_node_id, field="任务节点ID")
                node = _task_node_queryset().filter(
                    pk=node_id,
                    task_id=task.pk,
                ).first()
                if node is None or not can_view_task_node(read_request, node, workspace_obj):
                    return _error(
                        "任务节点不存在或无权查看",
                        status=404,
                        code="TASK_NODE_NOT_FOUND",
                    )
                queryset = queryset.filter(
                    Q(node_id="") | Q(node_id=str(node_id)),
                )
                if node.legacy_category_id is not None:
                    queryset = TaskHistoryLog.objects.filter(
                        (Q(target_type=TaskHistoryLog.TARGET_TASK, target_id=str(task.pk))
                         & (Q(node_id="") | Q(node_id=str(node_id))))
                        | Q(target_type=TaskHistoryLog.TARGET_CATEGORY, target_id=str(node.legacy_category_id))
                    )
            else:
                # A shared task may occur in trees the caller cannot inspect.
                # Without an explicit, authorized occurrence return global
                # business history only.
                queryset = queryset.filter(node_id="")
        elif timeline_category:
            category = TaskTodoCategory.objects.filter(pk=normalized_id, owner_user_id=request_user_id(request)).first()
            if category is None:
                return _error("标签不存在或无权查看", status=404, code="TODO_CATEGORY_NOT_FOUND")
            queryset = queryset.filter(node_id__startswith="timeline:", details__ownerUserId=request_user_id(request))
        else:
            category = _category_from_id(normalized_id)
            if not can_view_category(request, category, workspace_obj):
                return _error(
                    "标签不存在或无权查看",
                    status=404,
                    code="CATEGORY_NOT_FOUND",
                )
            # Category ACLs are a retired compatibility concept. Keep useful
            # structural history, but never expose obsolete permission payloads
            # or permission-only summary lines to any category viewer.
            redact_details = True

        if not timeline_category and node_id != "timeline":
            queryset = queryset.exclude(node_id__startswith="timeline:")
        from .task_history_feed import history_snapshot
        detailed = normalized_type == TaskHistoryLog.TARGET_TASK and request.GET.get("includeProcess") == "true"
        process_query = TaskProcessRecord.objects.filter(task_id=normalized_id) if detailed else None
        bounds, snapshot = history_snapshot(request.GET.get("snapshot"), context={
            "feed": "history", "type": normalized_type, "id": str(normalized_id),
            "nodeId": str(node_id or ""), "timelineCategory": timeline_category, "includeProcess": detailed,
            "userId": request_user_id(request), "personalWorkUserId": request.GET.get("personalWorkUserId", ""),
        }, history_query=queryset, process_query=process_query)
        history_through_id = bounds["history"]
        queryset = queryset.filter(pk__lte=history_through_id)
        offset = (page - 1) * page_size
        if detailed:
            from .task_history_feed import detailed_task_history
            items, total = detailed_task_history(
                queryset, normalized_id, offset=offset, page_size=page_size,
                serialize_process=_serialize_task_process_record,
                process_through_id=bounds["process"],
            )
        else:
            total = queryset.count()
            items = [
                serialize_history(row, redact_details=redact_details or row.target_type == TaskHistoryLog.TARGET_CATEGORY)
                for row in queryset[offset:offset + page_size]
            ]
        return JsonResponse({
            "ok": True,
            "items": items,
            "includesProcess": detailed,
            "targetType": normalized_type,
            "targetId": str(normalized_id),
            "processHistoryThroughId": str(history_through_id),
            "snapshot": snapshot,
            "nodeId": str(node_id or ""),
            "page": page,
            "pageSize": page_size,
            "total": total,
            "hasMore": offset + len(items) < total,
            "revision": str(workspace_obj.revision),
            "orgRevision": org_revision,
        })
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["GET", "POST"])
@archive_file_scope
def task_process_records(request, task_id: int):
    if not request_user_id(request):
        return _error("当前会话没有有效用户", status=401, code="UNAUTHORIZED")

    if request.method == "GET":
        try:
            auth_departments, employees, org_revision = _org_snapshot(
                request,
                required=True,
            )
            workspace_obj = get_or_create_workspace(request)
            task = _task_queryset().filter(pk=task_id).first()
            if task is None:
                return _error(
                    "任务不存在或无权查看",
                    status=404,
                    code="TASK_NOT_FOUND",
                )
            read_request, supervised = _personal_work_read_request(
                request, task, (auth_departments, employees, org_revision),
            )
            if not can_view_task(read_request, task, workspace_obj):
                return _error("任务不存在或无权查看", status=404, code="TASK_NOT_FOUND")
            page = _task_process_query_int(
                request.GET.get("page"),
                default=1,
                field="page",
                maximum=100_000,
            )
            page_size = _task_process_query_int(
                request.GET.get("pageSize"),
                default=DEFAULT_TASK_PROCESS_PAGE_SIZE,
                field="pageSize",
                maximum=MAX_TASK_PROCESS_PAGE_SIZE,
            )
            summary = empty_summary() if supervised else read_summary(task, request)
            queryset = TaskProcessRecord.objects.filter(task_id=task_id)
            content_only = request.GET.get("contentOnly") == "true"
            from .task_history_feed import history_snapshot
            bounds, snapshot = history_snapshot(request.GET.get("snapshot"), context={
                "feed": "process", "id": str(task_id), "contentOnly": content_only,
                "userId": request_user_id(request), "personalWorkUserId": request.GET.get("personalWorkUserId", ""),
            }, process_query=queryset)
            process_through_id = bounds["process"]
            queryset = queryset.filter(pk__lte=process_through_id)
            terminal_record = None
            if content_only:
                terminal_record = queryset.filter(
                    to_stage__in=("completed", "terminated"),
                    action__in=(TaskProcessRecord.ACTION_COMPLETED, TaskProcessRecord.ACTION_ARCHIVED,
                                "completed_directly",
                                TaskProcessRecord.ACTION_ABORT_APPROVED, TaskProcessRecord.ACTION_ABORTED_BY_CREATOR),
                ).values(
                    "id", "action", "to_stage", "created_at",
                ).first()
                if terminal_record:
                    terminal_record = {
                        "id": str(terminal_record["id"]), "action": terminal_record["action"],
                        "toStage": terminal_record["to_stage"], "createdAt": terminal_record["created_at"].isoformat(),
                    }
                queryset = queryset.filter(unread_content_filter())
            total = queryset.count()
            total_pages = max(1, (total + page_size - 1) // page_size)
            start = (page - 1) * page_size
            rows = queryset[start:start + page_size]
            return JsonResponse({
                "ok": True,
                "items": [_serialize_task_process_record(record) for record in rows],
                "taskId": str(task.pk),
                "page": page,
                "processReadState": summary,
                "processThroughId": str(process_through_id),
                "snapshot": snapshot,
                "contentOnly": content_only,
                "latestTerminalRecord": terminal_record,
                "pageSize": page_size,
                "total": total,
                "totalPages": total_pages,
                "revision": str(workspace_obj.revision),
                "version": task.version,
                "orgRevision": org_revision,
            })
        except TaskDomainError as exc:
            return _domain_error(exc)
        except AuthOrgClientError as exc:
            return _org_error(exc)

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    action = str(payload.get("action") or "").strip().lower()
    allowed_actions = {
        value for value, _label in TaskProcessRecord.ACTION_CHOICES
    } - {
        TaskProcessRecord.ACTION_CREATED,
    }
    if action not in allowed_actions:
        return _error("处理操作无效", status=400, code="INVALID_PROCESS_ACTION")
    from .task_deadline_workflow import ACTIONS, process as deadline_process
    if action in ACTIONS:
        try:
            return deadline_process(request, task_id, {**payload, "action": action})
        except TaskDomainError as exc:
            return _domain_error(exc)
        except AuthOrgClientError as exc:
            return _org_error(exc)
    try:
        content_html, content_text = _normalize_task_process_content(
            payload.get("contentHtml", payload.get("content_html", "")),
            allow_empty=True,
        )
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj, task_content_only=True)
        _departments, _employees, directory_org_revision = (
            _preflight_directory_mutation(request, payload, node_transfer=True)
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_revision(payload, workspace_obj, task_content_only=True)
            _departments, _employees, fresh_org_revision = (
                _refresh_directory_mutation(
                    request,
                    {**payload, "orgRevision": directory_org_revision},
                    directory_org_revision,
                )
            )
            task = _task_by_id(task_id)
            if not can_view_task(request, task, workspace_obj):
                return _error(
                    "任务不存在或无权查看",
                    status=404,
                    code="TASK_NOT_FOUND",
                )
            _lock_task_version(payload, task)

            if not _task_process_action_authorized(task, request, action):
                raise TaskDomainError(
                    "没有办理此任务操作的权限",
                    code="PROCESS_ACTION_FORBIDDEN",
                    status=403,
                )

            expected_stage, has_expected_stage = _payload_value(
                payload,
                "expectedWorkflowStage",
                "expected_workflow_stage",
            )
            if (
                not has_expected_stage
                or expected_stage in (None, "")
                or str(expected_stage) != str(task.workflow_stage)
            ):
                conflict_item = _serialize_task(
                    task,
                    request,
                    workspace_obj,
                    include_details=True,
                    include_legacy_structure=not _task_has_node_history(task),
                )
                return _error(
                    "任务状态已发生变化，请刷新后重试",
                    status=409,
                    code="WORKFLOW_STATE_CHANGED",
                    item=conflict_item,
                    task=conflict_item,
                    revision=str(workspace_obj.revision),
                    version=task.version,
                )

            available_actions = _available_task_process_actions(task, request)
            if action not in available_actions:
                raise TaskDomainError(
                    "当前任务状态不能执行该操作",
                    code="PROCESS_ACTION_NOT_AVAILABLE",
                    status=409,
                )

            if action in {
                TaskProcessRecord.ACTION_ABORT_APPROVED,
                TaskProcessRecord.ACTION_ABORT_REJECTED,
            }:
                expected_request_id, _has_expected_request_id = _payload_value(
                    payload,
                    "expectedAbandonRequestId",
                    "expectedAbortRequestId",
                    "expected_abandon_request_id",
                    "expected_abort_request_id",
                )
                if (
                    expected_request_id in (None, "")
                    or not task.pending_abandon_record_id
                    or str(expected_request_id) != str(task.pending_abandon_record_id)
                ):
                    raise TaskDomainError(
                        "终止申请已发生变化，请刷新后重试",
                        code="ABANDON_REQUEST_CHANGED",
                        status=409,
                    )

            from_stage = task.workflow_stage
            record_from_state = "archived" if task.is_archived else _task_workflow_state(task)
            from . import task_workflow_withdrawal as withdrawal
            before_submission = withdrawal.snapshot(task)
            from .department_work import progress_context, entry_requires_progress
            reminder_entry = progress_context(task, payload, request)
            if action == TaskProcessRecord.ACTION_PROGRESS and task.assignee_department_id and not content_text.strip():
                from .models import TaskDepartmentCollaborationEntry
                entries = TaskDepartmentCollaborationEntry.objects.filter(
                    task=task, department_id=task.assignee_department_id, business_date=timezone.localdate(),
                    relationship__in=("incoming", "dept_incoming"),
                )
                if any(entry_requires_progress(entry) for entry in entries):
                    raise TaskDomainError("请填写本次处理进展", code="INVALID_PROCESS_CONTENT")
                if reminder_entry:
                    content_text = ("确认可按时完成" if reminder_entry.deadline_date
                        and reminder_entry.deadline_date > reminder_entry.business_date else "确认当前进展")
                    content_html = f"<p>{content_text}</p>"
            if action == TaskProcessRecord.ACTION_RESTARTED:
                task_timeline_periods.restart(task)
                task.is_archived = False
            elif action in {TaskProcessRecord.ACTION_TASK_ARCHIVED, TaskProcessRecord.ACTION_TASK_UNARCHIVED}:
                task.is_archived = action == TaskProcessRecord.ACTION_TASK_ARCHIVED
            completion_requires_review = _task_completion_requires_review(task)
            to_stage = {
                TaskProcessRecord.ACTION_COMPLETED: (
                    TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION
                    if completion_requires_review
                    else TaskItem.WORKFLOW_STAGE_COMPLETED
                ),
                TaskProcessRecord.ACTION_RETURNED: TaskItem.WORKFLOW_STAGE_PROCESSING,
                TaskProcessRecord.ACTION_ARCHIVED: TaskItem.WORKFLOW_STAGE_COMPLETED,
                "completed_directly": TaskItem.WORKFLOW_STAGE_COMPLETED,
                TaskProcessRecord.ACTION_ABORT_REQUESTED: TaskItem.WORKFLOW_STAGE_PENDING_CONFIRMATION,
                TaskProcessRecord.ACTION_ABORT_APPROVED: TaskItem.WORKFLOW_STAGE_TERMINATED,
                TaskProcessRecord.ACTION_ABORT_REJECTED: TaskItem.WORKFLOW_STAGE_PROCESSING,
                TaskProcessRecord.ACTION_ABORTED_BY_CREATOR: TaskItem.WORKFLOW_STAGE_TERMINATED,
                TaskProcessRecord.ACTION_RESTARTED: TaskItem.WORKFLOW_STAGE_PROCESSING,
            }.get(action, from_stage)
            next_task_version = task.version + 1
            if action != TaskProcessRecord.ACTION_PROGRESS:
                # A new lifecycle step consumes the pending intervention and
                # its withdrawal authority. It cannot revive on restart.
                if task.pending_leader_intervention_id:
                    row = task.pending_leader_intervention
                    if row.status == "pending":
                        row.status, row.decided_at = "cancelled", timezone.now()
                        row.save(update_fields=["status", "decided_at"])
                    task.pending_leader_intervention = None
                task.workflow_withdrawal = {}
            record_to_stage = "archived" if task.is_archived else _task_workflow_state(task, workflow_stage=to_stage)
            record = _create_task_process_record(
                task,
                request,
                action=action,
                from_stage=record_from_state,
                to_stage=record_to_stage,
                content_html=content_html,
                content_text=content_text,
                task_version=next_task_version,
            )
            task.workflow_stage = to_stage
            if to_stage != from_stage:
                task.ended_at = record.created_at if to_stage in task_timeline_periods.TERMINAL_STAGES else None
            if action == TaskProcessRecord.ACTION_COMPLETED:
                task.pending_action = (
                    TaskItem.PENDING_ACTION_COMPLETE
                    if completion_requires_review
                    else ""
                )
            elif action == TaskProcessRecord.ACTION_ABORT_REQUESTED:
                task.pending_action = TaskItem.PENDING_ACTION_TERMINATE
            elif action != TaskProcessRecord.ACTION_PROGRESS:
                task.pending_action = ""

            if action == TaskProcessRecord.ACTION_ABORT_REQUESTED:
                task.pending_abandon_record = record
            elif action != TaskProcessRecord.ACTION_PROGRESS:
                task.pending_abandon_record = None
            if action == TaskProcessRecord.ACTION_ABORT_REQUESTED or (
                    action == TaskProcessRecord.ACTION_COMPLETED and completion_requires_review):
                withdrawal.capture(task, record, before_submission)
            task.version = next_task_version
            task.actor_user_id = request_actor_id(request)
            task_update_fields = [
                "workflow_stage",
                "is_archived",
                "ended_at",
                "pending_action",
                "pending_abandon_record",
                "pending_leader_intervention",
                "workflow_withdrawal",
                "version",
                "actor_user_id",
                "updated_at",
            ]
            if action == TaskProcessRecord.ACTION_RESTARTED:
                task_update_fields += ["timeline_history"]
            task.save(update_fields=task_update_fields)
            if to_stage == TaskItem.WORKFLOW_STAGE_COMPLETED and from_stage != to_stage:
                from .personal_archive import on_task_completed
                on_task_completed(task, record, actor=request_actor_id(request))
            daily_positions_changed = False
            if action == TaskProcessRecord.ACTION_RESTARTED:
                from .daily_arrangements import on_restart
                daily_positions_changed = on_restart(task, actor=request_actor_id(request))
            process_payload = _serialize_task_process_record(record)
            process_changes = (
                [{
                    "field": "workflowState",
                    "label": "任务状态",
                    "before": process_payload["fromStateLabel"],
                    "after": process_payload["toStateLabel"],
                }]
                if process_payload["fromState"] != process_payload["toState"]
                else []
            )
            process_lines = (
                (f"【处理说明】{record.content_text}",)
                if record.content_text
                else ()
            )
            record_history(
                request,
                target_type=TaskHistoryLog.TARGET_TASK,
                target_id=task.pk,
                target_name=task.content,
                action=action,
                action_label=record.get_action_display(),
                summary=history_summary(
                    f"{record.get_action_display()}「{task.content}」",
                    changes=process_changes,
                    lines=process_lines,
                ),
                details={
                    "changes": process_changes,
                    "processRecordId": str(record.pk),
                    "contentText": record.content_text,
                },
            )
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=request_actor_id(request),
            )

        task = _task_detail_queryset().get(pk=task.pk)
        item = _serialize_task(
            task,
            request,
            workspace_obj,
            include_details=True,
            include_legacy_structure=not _task_has_node_history(task),
        )
        return JsonResponse({
            "ok": True,
            "record": _serialize_task_process_record(record),
            "reloadWorkspace": daily_positions_changed,
            "item": item,
            "task": item,
            "revision": next_revision,
            "version": task.version,
            "orgRevision": fresh_org_revision,
        }, status=201)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def task_attachments(request, task_id: int):
    if request.method == "GET":
        try:
            auth_departments, employees, org_revision = _org_snapshot(
                request,
                required=True,
            )
            workspace_obj = get_or_create_workspace(request)
            task = _task_detail_queryset().filter(pk=task_id).first()
            if task is None:
                return _error(
                    "任务不存在或无权查看",
                    status=404,
                    code="TASK_NOT_FOUND",
                )
            read_request, supervised = _personal_work_read_request(
                request, task, (auth_departments, employees, org_revision),
            )
            if not can_view_task(read_request, task, workspace_obj):
                return _error("任务不存在或无权查看", status=404, code="TASK_NOT_FOUND")
            can_delete = not supervised and can_edit_task(request, task, workspace_obj)
            attachments = [
                _serialize_task_attachment(row, can_delete=can_delete)
                for row in task.attachments.all()
            ]
            if supervised:
                _personal_work_attachment_links(attachments, request_user_id(read_request))
            return JsonResponse({
                "ok": True,
                "items": attachments,
                "taskId": str(task.pk),
                "revision": str(workspace_obj.revision),
                "version": task.version,
                "orgRevision": org_revision,
            })
        except TaskDomainError as exc:
            return _domain_error(exc)
        except AuthOrgClientError as exc:
            return _org_error(exc)

    uploads = _attachment_uploads(request)
    if not uploads:
        return _error(
            "请选择要上传的附件",
            status=400,
            code="ATTACHMENT_FILE_REQUIRED",
        )
    if len(uploads) > MAX_TASK_ATTACHMENTS:
        return _error(
            f"每个任务最多上传 {MAX_TASK_ATTACHMENTS} 个附件",
            status=400,
            code="ATTACHMENT_LIMIT",
        )
    try:
        validated_uploads = [
            (upload, *_validate_task_attachment_upload(upload))
            for upload in uploads
        ]
    except TaskDomainError as exc:
        return _domain_error(exc)

    payload = request.POST
    stored_files: list[tuple[object, str]] = []
    created_attachments: list[TaskAttachment] = []
    try:
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _departments, _employees, directory_org_revision = (
            _preflight_directory_mutation(request, payload)
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(
                pk=workspace_obj.pk
            )
            _lock_revision(payload, workspace_obj)
            _departments, _employees, fresh_org_revision = (
                _refresh_directory_mutation(
                    request,
                    payload,
                    directory_org_revision,
                )
            )
            task = _task_by_id(task_id)
            if not can_view_task(request, task, workspace_obj):
                return _error(
                    "任务不存在或无权查看",
                    status=404,
                    code="TASK_NOT_FOUND",
                )
            if not can_edit_task(request, task, workspace_obj):
                return _error(
                    "没有编辑此任务的权限",
                    status=403,
                    code="TASK_EDIT_FORBIDDEN",
                )
            _lock_task_version(payload, task)
            current_count = TaskAttachment.objects.filter(task=task).count()
            if not task.is_task:
                raise TaskDomainError("请先将标签转为任务再添加附件", code="TASK_FIELDS_NOT_ENABLED")
            if current_count + len(validated_uploads) > MAX_TASK_ATTACHMENTS:
                raise TaskDomainError(
                    f"每个任务最多上传 {MAX_TASK_ATTACHMENTS} 个附件",
                    code="ATTACHMENT_LIMIT",
                )

            for upload, original_name, mime_type, size in validated_uploads:
                attachment = TaskAttachment(
                    task=task,
                    original_name=original_name,
                    mime_type=mime_type,
                    size=size,
                    uploaded_by_user_id=request_user_id(request),
                    uploaded_by_name=request_user_name(request),
                    uploaded_actor_user_id=request_actor_id(request),
                )
                attachment.file.save(original_name, upload, save=False)
                stored_files.append((attachment.file.storage, attachment.file.name))
                attachment.save(force_insert=True)
                created_attachments.append(attachment)

            task.version += 1
            task.actor_user_id = request_actor_id(request)
            task.save(update_fields=["version", "actor_user_id", "updated_at"])
            attachment_items = [
                {
                    "id": str(item.pk),
                    "name": item.original_name,
                    "size": item.size,
                    "mimeType": item.mime_type,
                }
                for item in created_attachments
            ]
            record_history(
                request,
                target_type=TaskHistoryLog.TARGET_TASK,
                target_id=task.pk,
                target_name=task.content,
                action="attachments_uploaded",
                action_label="上传附件",
                summary=history_summary(
                    f"为任务「{task.content}」上传附件",
                    lines=(
                        f"【附件】{'、'.join(item['name'] for item in attachment_items)}",
                    ),
                ),
                details={"attachments": attachment_items},
            )
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=request_actor_id(request),
            )
        stored_files.clear()
    except TaskDomainError as exc:
        for storage, stored_name in stored_files:
            _delete_task_stored_file(storage, stored_name)
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        for storage, stored_name in stored_files:
            _delete_task_stored_file(storage, stored_name)
        return _org_error(exc)
    except Exception:
        for storage, stored_name in stored_files:
            _delete_task_stored_file(storage, stored_name)
        return _error(
            "附件保存失败，请稍后重试",
            status=500,
            code="ATTACHMENT_SAVE_FAILED",
        )

    items = [
        _serialize_task_attachment(row, can_delete=True)
        for row in created_attachments
    ]
    return JsonResponse({
        "ok": True,
        "items": items,
        "item": items[0] if len(items) == 1 else None,
        "taskId": str(task.pk),
        "revision": next_revision,
        "version": task.version,
        "orgRevision": fresh_org_revision,
    }, status=201)


def _attachment_read_queryset():
    return TaskAttachment.objects.filter(task__is_deleted=False).select_related(
        "task",
        "task__parent",
        "task__tag",
        "task__category",
        "task__origin_department",
        "task__tree_department",
    ).prefetch_related(
        "task__recipients",
        "task__tag__permissions",
        "task__tag__parent__permissions",
    )


@require_GET
def task_attachment_content(request, attachment_id: int):
    try:
        org_snapshot = _org_snapshot(request, required=True)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    workspace_obj = get_or_create_workspace(request)
    attachment = _attachment_read_queryset().filter(pk=attachment_id).first()
    try:
        read_request, _supervised = _personal_work_read_request(request, attachment.task, org_snapshot) if attachment else (request, False)
    except TaskDomainError as exc:
        return _domain_error(exc)
    if (
        attachment is None
        or not can_view_task(read_request, attachment.task, workspace_obj)
    ):
        return _error(
            "附件不存在或无权查看",
            status=404,
            code="ATTACHMENT_NOT_FOUND",
        )
    try:
        file_handle = attachment.file.open("rb")
    except (FileNotFoundError, OSError, ValueError, SuspiciousFileOperation):
        return _error(
            "附件文件不存在",
            status=404,
            code="ATTACHMENT_FILE_NOT_FOUND",
        )

    download = str(request.GET.get("download") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    response = FileResponse(
        file_handle,
        as_attachment=download,
        filename=attachment.original_name,
        content_type=attachment.mime_type or "application/octet-stream",
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    response["Cross-Origin-Resource-Policy"] = "same-origin"
    response["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return response


@csrf_exempt
@require_http_methods(["DELETE"])
def task_attachment_item(request, attachment_id: int):
    payload = _body(request)
    if payload is None and not request.body.strip():
        payload = {}
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")

    workspace_obj = get_or_create_workspace(request)
    try:
        _lock_revision(payload, workspace_obj)
        _departments, _employees, directory_org_revision = (
            _preflight_directory_mutation(request, payload)
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(
                pk=workspace_obj.pk
            )
            _lock_revision(payload, workspace_obj)
            _departments, _employees, fresh_org_revision = (
                _refresh_directory_mutation(
                    request,
                    payload,
                    directory_org_revision,
                )
            )
            attachment = TaskAttachment.objects.select_for_update().filter(
                pk=attachment_id,
            ).first()
            if attachment is None:
                return _error(
                    "附件不存在或无权查看",
                    status=404,
                    code="ATTACHMENT_NOT_FOUND",
                )
            task = _task_by_id(attachment.task_id)
            if not can_view_task(request, task, workspace_obj):
                return _error(
                    "附件不存在或无权查看",
                    status=404,
                    code="ATTACHMENT_NOT_FOUND",
                )
            if not can_edit_task(request, task, workspace_obj):
                return _error(
                    "没有编辑此任务的权限",
                    status=403,
                    code="TASK_EDIT_FORBIDDEN",
                )
            _lock_task_version(payload, task)
            try:
                storage = attachment.file.storage
                stored_name = attachment.file.name
            except (AttributeError, ValueError, SuspiciousFileOperation):
                storage = None
                stored_name = ""
            removed_attachment = {
                "id": str(attachment.pk),
                "name": attachment.original_name,
                "size": attachment.size,
                "mimeType": attachment.mime_type,
            }
            attachment.delete()
            task.version += 1
            task.actor_user_id = request_actor_id(request)
            task.save(update_fields=["version", "actor_user_id", "updated_at"])
            record_history(
                request,
                target_type=TaskHistoryLog.TARGET_TASK,
                target_id=task.pk,
                target_name=task.content,
                action="attachment_deleted",
                action_label="删除附件",
                summary=history_summary(
                    f"从任务「{task.content}」删除附件",
                    lines=(f"【附件】{removed_attachment['name']}",),
                ),
                details={"attachment": removed_attachment},
            )
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=request_actor_id(request),
            )
            if stored_name:
                transaction.on_commit(
                    lambda file_storage=storage, file_name=stored_name: (
                        _delete_task_stored_file(file_storage, file_name)
                    )
                )
        return JsonResponse({
            "ok": True,
            "deleted": True,
            "attachmentId": str(attachment_id),
            "taskId": str(task.pk),
            "revision": next_revision,
            "version": task.version,
            "orgRevision": fresh_org_revision,
        })
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["POST"])
def task_nodes_collection(request):
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    if not request_user_id(request):
        return _error("当前会话没有有效用户", status=401, code="UNAUTHORIZED")
    try:
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _auth_departments, _employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
        )
        include_descendants = _strict_boolean_flag(
            payload,
            "includeDescendants",
            "include_descendants",
            field="是否复制下级节点",
        )
        task_id = _parse_optional_id(
            payload.get("taskId", payload.get("task_id")),
            field="任务ID",
        )
        if task_id is None:
            raise TaskDomainError("请选择要引用的任务", code="TASK_REQUIRED")
        source_node_id = _parse_optional_id(
            payload.get("sourceNodeId", payload.get("source_node_id")),
            field="来源任务节点ID",
        )
        if include_descendants:
            if source_node_id is None:
                raise TaskDomainError(
                    "复制下级节点时必须指定来源任务节点",
                    code="TASK_NODE_SOURCE_REQUIRED",
                )
        placement = _move_placement(payload)
        requested_sort_order = _requested_task_node_sort_order(payload)
        undo_history = None
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(
                pk=workspace_obj.pk
            )
            _lock_revision(payload, workspace_obj)
            _auth_departments, _employees, fresh_org_revision = _refresh_directory_mutation(
                request,
                payload,
                org_revision,
            )
            task = _task_by_id(task_id)
            # A structural occurrence is not itself an access grant. Only a
            # caller who can already read the shared task may place a reference.
            if not can_view_task(request, task, workspace_obj):
                raise TaskDomainError(
                    "无权引用此任务",
                    code="TASK_FORBIDDEN",
                    status=403,
                )
            source_node = None
            source_nodes: list[TaskTreeNode] = []
            source_members: list[
                tuple[str, TaskCategory | TaskTreeNode, tuple[str, int] | None]
            ] = []
            if source_node_id is not None:
                source_node = _task_node_by_id(source_node_id)
                if not can_view_task_node(request, source_node, workspace_obj):
                    raise TaskDomainError(
                        "无权查看来源任务节点或其任务内容",
                        code="TASK_NODE_SUBTREE_FORBIDDEN",
                        status=403,
                    )
                if int(source_node.task_id) != int(task.pk):
                    raise TaskDomainError(
                        "来源任务节点与请求任务不一致，请刷新后重试",
                        code="TASK_NODE_SOURCE_TASK_MISMATCH",
                        status=409,
                    )
                raw_source_version, has_source_version = _payload_value(
                    payload,
                    "sourceNodeVersion",
                    "source_node_version",
                )
                _lock_task_node_version(
                    {"nodeVersion": raw_source_version}
                    if has_source_version
                    else {},
                    source_node,
                )
                fallback_namespace = task_node_tree_namespace(source_node)
                if fallback_namespace is None:
                    raise TaskDomainError(
                        "来源任务节点的任务树归属无效",
                        code="INVALID_TREE_SCOPE",
                    )
                raw_source_tree_key, has_source_tree_key = _payload_value(
                    payload,
                    "sourceTreeKey",
                    "source_tree_key",
                )
                if (
                    not has_source_tree_key
                    or not isinstance(raw_source_tree_key, str)
                    or not raw_source_tree_key.strip()
                ):
                    raise TaskDomainError(
                        "缺少来源任务树标识，请刷新后重试",
                        code="TASK_NODE_SOURCE_TREE_REQUIRED",
                        status=409,
                    )
                if raw_source_tree_key.strip() != _task_node_tree_key(fallback_namespace):
                    raise TaskDomainError(
                        "来源任务树已发生变化，请刷新后重试",
                        code="TASK_NODE_SOURCE_TREE_CONFLICT",
                        status=409,
                    )
                source_members = (
                    _locked_active_mixed_subtree("node", source_node)
                    if include_descendants else [("node", source_node, None)]
                )
                source_nodes = [
                    row for kind, row, _parent_ref in source_members
                    if kind == "node"
                ]
                for source_row in source_nodes:
                    if task_node_tree_namespace(source_row) != fallback_namespace:
                        raise TaskDomainError(
                            "来源任务子树包含其他任务树的节点",
                            code="TREE_SCOPE_MISMATCH",
                        )
                    if not can_view_task_node(request, source_row, workspace_obj):
                        raise TaskDomainError(
                            "无权查看来源任务节点或其任务内容",
                            code="TASK_NODE_SUBTREE_FORBIDDEN",
                            status=403,
                        )
                for kind, source_row, _parent_ref in source_members:
                    if kind == "category" and not can_view_category(
                        request,
                        source_row,
                        workspace_obj,
                    ):
                        raise TaskDomainError(
                            "无权查看来源任务节点下的文本",
                            code="TASK_NODE_SUBTREE_FORBIDDEN",
                            status=403,
                        )
            else:
                fallback_namespace = task_tree_namespace(task)
            if fallback_namespace is None:
                raise TaskDomainError(
                    "任务的兼容任务树归属无效，请明确指定目标任务树",
                    code="INVALID_TREE_SCOPE",
                )
            (
                destination_namespace,
                parent_node,
                category,
                anchor_kind,
                anchor_id,
            ) = _resolve_task_node_destination(
                payload,
                request,
                workspace_obj,
                placement=placement,
                fallback_namespace=fallback_namespace,
            )
            if not can_create_task_node(
                request,
                namespace=destination_namespace,
                parent_node=parent_node,
                category=category,
                workspace=workspace_obj,
            ):
                raise TaskDomainError(
                    "没有在目标位置新增任务节点的权限",
                    code="TASK_NODE_CREATE_FORBIDDEN",
                    status=403,
                )
            display_type = source_node.display_type if source_node else (
                TaskTreeNode.DISPLAY_TASK if task.is_task else TaskTreeNode.DISPLAY_LABEL
            )
            if display_type == TaskTreeNode.DISPLAY_LABEL:
                task = _new_label_content(task.content, destination_namespace, request_actor_id(request))
            validate_task_node_parent(
                source_node if include_descendants else None,
                parent_node,
                category=category,
                task_id=int(task.pk),
                destination_namespace=destination_namespace,
            )
            destination_container = _task_node_destination_container(
                destination_namespace,
                parent_node=parent_node,
                category=category,
            )
            node = TaskTreeNode.objects.create(
                task=task,
                display_type=display_type,
                parent_node=parent_node,
                category=category,
                tree_scope=destination_namespace[0],
                tree_department_id=destination_namespace[1],
                tree_user_id=destination_namespace[2],
                tree_view_id=destination_namespace[3],
                sort_order=_next_task_node_sort_order(destination_container),
                created_by=request_actor_id(request),
                updated_by=request_actor_id(request),
            )
            created_node_ids = [int(node.pk)]
            created_category_ids: list[int] = []
            if include_descendants:
                clones_by_ref, created_category_ids, created_node_ids = (
                    _copy_mixed_subtree_descendants(
                        source_members,
                        source_root_ref=("node", int(source_node.pk)),
                        copied_root=node,
                        destination_namespace=destination_namespace,
                        actor_id=request_actor_id(request),
                    )
                )
            if (
                placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}
                or requested_sort_order is not None
            ):
                _place_task_node_member(
                    node=node,
                    old_container=None,
                    destination_container=destination_container,
                    placement=placement,
                    anchor_kind=anchor_kind,
                    anchor_id=anchor_id,
                    requested_sort_order=requested_sort_order,
                    actor_id=request_actor_id(request),
                )
            copied_location = _task_node_history_snapshot(int(node.pk))
            undo_history = record_history(
                request,
                target_type=TaskHistoryLog.TARGET_TASK,
                target_id=task.pk,
                target_name=task.content,
                node_id=node.pk,
                action="node_copied",
                action_label="复制任务位置",
                summary=history_summary(
                    f"复制任务位置「{task.content}」",
                    lines=(f"共创建 {len(created_node_ids)} 个任务节点",),
                ),
                details={
                    "sourceNodeId": str(
                        source_node_id
                        or payload.get("sourceNodeId")
                        or payload.get("source_node_id")
                        or ""
                    )[:64],
                    "createdNodeIds": [str(value) for value in created_node_ids],
                    "createdCategoryIds": [str(value) for value in created_category_ids],
                    "includeDescendants": include_descendants,
                    "location": copied_location,
                    "undo": _undo_marker(
                        workspace_obj,
                        "task_node_copied",
                    ),
                },
            )
            if include_descendants:
                record_histories(request, (
                    {
                        "target_type": TaskHistoryLog.TARGET_TASK,
                        "target_id": source_row.task_id,
                        "target_name": source_row.task.content,
                        "node_id": clones_by_ref[("node", int(source_row.pk))].pk,
                        "action": "node_created_from_copy",
                        "action_label": "随子树复制生成",
                        "summary": history_summary(
                            f"随任务子树复制生成任务位置「{source_row.task.content}」",
                            lines=(f"来源任务节点：{source_row.pk}",),
                        ),
                        "details": {
                            "sourceNodeId": str(source_row.pk),
                            "copiedNodeId": str(
                                clones_by_ref[("node", int(source_row.pk))].pk
                            ),
                            "sourceRootNodeId": str(source_node.pk),
                            "copiedRootNodeId": str(node.pk),
                        },
                    }
                    for source_row in source_nodes[1:]
                ))
            history_source_node = source_node
            if history_source_node is None:
                raw_history_source_id = (
                    payload.get("sourceNodeId")
                    or payload.get("source_node_id")
                )
                try:
                    history_source_node_id = int(raw_history_source_id)
                except (TypeError, ValueError):
                    history_source_node_id = 0
                if history_source_node_id:
                    candidate = _task_node_queryset().filter(
                        pk=history_source_node_id,
                        task_id=task.pk,
                    ).first()
                    if candidate is not None and can_view_task_node(
                        request,
                        candidate,
                        workspace_obj,
                    ):
                        history_source_node = candidate
            if (
                history_source_node is not None
                and int(history_source_node.pk) != int(node.pk)
            ):
                record_history(
                    request,
                    target_type=TaskHistoryLog.TARGET_TASK,
                    target_id=task.pk,
                    target_name=task.content,
                    node_id=history_source_node.pk,
                    action="node_copy_source",
                    action_label="复制任务位置",
                    summary=history_summary(
                        f"复制任务位置「{task.content}」",
                        lines=(
                            f"共创建 {len(created_node_ids)} 个任务节点",
                            f"目标位置：{_task_node_history_location(copied_location)}",
                        ),
                    ),
                    details={
                        "sourceNodeId": str(history_source_node.pk),
                        "targetNodeId": str(node.pk),
                        "targetLocation": copied_location,
                        "createdNodeIds": [str(value) for value in created_node_ids],
                        "createdCategoryIds": [str(value) for value in created_category_ids],
                        "includeDescendants": include_descendants,
                    },
                )
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=request_actor_id(request),
            )
        node = _task_node_by_id(node.pk, for_update=False)
        task = _task_queryset().get(pk=task.pk)
        serialized_task = _serialize_task(
            task,
            request,
            workspace_obj,
            include_legacy_structure=False,
        )
        return JsonResponse({
            "ok": True,
            "created": True,
            "node": _serialize_task_node(node, request, workspace_obj),
            "task": serialized_task,
            "item": serialized_task,
            "createdNodeIds": [str(node_id) for node_id in created_node_ids],
            "createdCategoryIds": [str(category_id) for category_id in created_category_ids],
            "createdCount": len(created_node_ids),
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
            "undo": _undo_response(
                undo_history,
                "撤销复制任务位置",
                next_revision,
            ),
        }, status=201)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except IntegrityError:
        return _error(
            "任务节点保存冲突，请刷新后重试",
            status=409,
            code="TASK_NODE_CONFLICT",
        )
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["POST", "PUT"])
def task_node_move(request, node_id: int):
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        source_version, _present = _payload_value(payload, "nodeVersion", "version")
        node_transfer = _uses_transfer_node_versions(payload, [{"kind": "task", "nodeVersion": source_version}])
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj, node_transfer=node_transfer)
        _auth_departments, _employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
            node_transfer=node_transfer,
        )
        placement = _move_placement(payload)
        requested_sort_order = _requested_task_node_sort_order(payload)
        undo_history = None
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(
                pk=workspace_obj.pk
            )
            _lock_revision(payload, workspace_obj, node_transfer=node_transfer)
            _auth_departments, _employees, fresh_org_revision = _refresh_directory_mutation(
                request,
                {**payload, "orgRevision": org_revision} if node_transfer else payload,
                org_revision,
            )
            node = _task_node_by_id(node_id)
            _lock_task_node_version(payload, node)
            before_history = _task_node_history_snapshot(int(node.pk))
            if not can_view_task_node(request, node, workspace_obj):
                raise TaskDomainError(
                    "任务节点不存在或无权查看",
                    code="TASK_NODE_NOT_FOUND",
                    status=404,
                )
            if not can_move_task_node(request, node, workspace_obj):
                raise TaskDomainError(
                    "没有移动此任务节点的权限",
                    code="TASK_NODE_MOVE_FORBIDDEN",
                    status=403,
                )
            source_namespace = task_node_tree_namespace(node)
            if source_namespace is None:
                raise TaskDomainError(
                    "任务节点的任务树归属无效",
                    code="INVALID_TREE_SCOPE",
                )
            old_container = _task_node_container(node)
            (
                destination_namespace,
                parent_node,
                category,
                anchor_kind,
                anchor_id,
            ) = _resolve_task_node_destination(
                payload,
                request,
                workspace_obj,
                placement=placement,
                fallback_namespace=source_namespace,
                source_node_id=int(node.pk),
            )
            if node_transfer:
                _lock_transfer_destination(payload, parent_node=parent_node, category=category,
                                           anchor_kind=anchor_kind, anchor_id=anchor_id)
            if not can_create_task_node(
                request,
                namespace=destination_namespace,
                parent_node=parent_node,
                category=category,
                workspace=workspace_obj,
            ):
                raise TaskDomainError(
                    "没有在目标位置新增任务节点的权限",
                    code="TASK_NODE_CREATE_FORBIDDEN",
                    status=403,
                )
            validate_task_node_parent(
                node,
                parent_node,
                category=category,
                destination_namespace=destination_namespace,
            )
            destination_container = _task_node_destination_container(
                destination_namespace,
                parent_node=parent_node,
                category=category,
            )
            _sync_task_node_subtree_location(
                node,
                destination_namespace,
                category,
                actor_id=request_actor_id(request),
            )
            node.parent_node = parent_node
            node.category = category
            node.tree_scope = destination_namespace[0]
            node.tree_department_id = destination_namespace[1]
            node.tree_user_id = destination_namespace[2]
            node.tree_view_id = destination_namespace[3]
            node.version += 1
            node.updated_by = request_actor_id(request)
            node.save(update_fields=[
                "parent_node",
                "category",
                "tree_scope",
                "tree_department",
                "tree_user_id",
                "tree_view",
                "version",
                "updated_by",
                "updated_at",
            ])
            _place_task_node_member(
                node=node,
                old_container=old_container,
                destination_container=destination_container,
                placement=placement,
                anchor_kind=anchor_kind,
                anchor_id=anchor_id,
                requested_sort_order=requested_sort_order,
                actor_id=request_actor_id(request),
            )
            after_history = _task_node_history_snapshot(int(node.pk))
            changes = history_changes(
                before_history,
                after_history,
                TASK_NODE_HISTORY_FIELDS,
            )
            location_changed = _history_location_changed(
                before_history,
                after_history,
                TASK_NODE_LOCATION_FIELDS,
            )
            if changes or location_changed:
                undo_history = record_history(
                    request,
                    target_type=TaskHistoryLog.TARGET_TASK,
                    target_id=node.task_id,
                    target_name=node.task.content,
                    node_id=node.pk,
                    action="node_moved",
                    action_label="移动任务位置",
                    summary=history_summary(
                        f"移动任务位置「{node.task.content}」",
                        changes=changes,
                        lines=(
                            f"来源位置：{_task_node_history_location(before_history)}",
                            f"目标位置：{_task_node_history_location(after_history)}",
                        ),
                    ),
                    details={
                        "changes": changes,
                        "before": before_history,
                        "after": after_history,
                        "undo": _undo_marker(
                            workspace_obj,
                            "task_node_moved",
                        ),
                    },
                )
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=request_actor_id(request),
            )
        node = _task_node_by_id(node.pk, for_update=False)
        response_payload = {
            "ok": True,
            "moved": True,
            "node": _serialize_task_node(node, request, workspace_obj),
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        }
        undo_payload = _undo_response(
            undo_history,
            "撤销移动任务位置",
            next_revision,
        )
        if undo_payload is not None:
            response_payload["undo"] = undo_payload
        return JsonResponse(response_payload)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    except IntegrityError:
        return _error(
            "任务节点移动冲突，请刷新后重试",
            status=409,
            code="TASK_NODE_CONFLICT",
        )


def _batch_transfer_source_specs(payload: dict) -> tuple[str, list[dict]]:
    mode = str(payload.get("mode") or "move").strip().lower()
    if mode not in {"move", "copy"}:
        raise TaskDomainError(
            "批量节点操作方式必须是移动或复制",
            code="INVALID_BATCH_MODE",
        )
    raw_sources = payload.get("sources")
    if not isinstance(raw_sources, list) or not raw_sources:
        raise TaskDomainError(
            "请选择有效的来源节点",
            code="INVALID_BATCH_SOURCES",
        )
    if len(raw_sources) > MAX_BATCH_TRANSFER_ROOTS:
        raise TaskDomainError(
            f"一次最多操作 {MAX_BATCH_TRANSFER_ROOTS} 个顶层节点",
            code="BATCH_TRANSFER_LIMIT_EXCEEDED",
        )

    result: list[dict] = []
    seen: set[tuple[str, int]] = set()
    for raw_source in raw_sources:
        if not isinstance(raw_source, dict):
            raise TaskDomainError("批量来源节点格式错误", code="INVALID_BATCH_SOURCES")
        raw_kind = str(raw_source.get("kind") or "").strip().lower()
        kind = "task" if raw_kind in {"task", "node", "tasknode"} else raw_kind
        if kind not in {"category", "task"}:
            raise TaskDomainError("批量来源节点类型错误", code="INVALID_BATCH_SOURCES")
        raw_id = (
            raw_source.get("nodeId")
            or raw_source.get("node_id")
            or raw_source.get("id")
        )
        entity_id = _parse_optional_id(raw_id, field="批量来源节点ID")
        source_ref = (kind, int(entity_id or 0))
        if entity_id is None or source_ref in seen:
            raise TaskDomainError("批量来源节点重复或无效", code="INVALID_BATCH_SOURCES")
        source_tree_key = str(
            raw_source.get("sourceTreeKey")
            or raw_source.get("source_tree_key")
            or ""
        ).strip()
        if not source_tree_key:
            raise TaskDomainError(
                "缺少来源任务树标识，请刷新后重试",
                code="BATCH_SOURCE_TREE_REQUIRED",
                status=409,
            )
        seen.add(source_ref)
        result.append({
            "kind": kind,
            "id": int(entity_id),
            "sourceTreeKey": source_tree_key,
            "nodeVersion": raw_source.get(
                "nodeVersion",
                raw_source.get("node_version"),
            ),
        })
    return mode, result


def _assert_batch_transfer_roots_disjoint(sources: list[dict], *, collapse_nested=False) -> list[dict]:
    selected_refs = {
        (
            "category" if source["kind"] == "category" else "node",
            int(source["row"].pk),
        )
        for source in sources
    }
    category_parents = {
        int(category_id): (
            ("category", int(parent_id))
            if parent_id is not None
            else ("node", int(parent_node_id))
            if parent_node_id is not None
            else None
        )
        for category_id, parent_id, parent_node_id in TaskCategory.objects.filter(
            is_active=True,
        ).values_list("id", "parent_id", "parent_node_id")
    }
    node_parents = {
        int(node_id): (
            ("node", int(parent_node_id))
            if parent_node_id is not None
            else ("category", int(category_id))
            if category_id is not None
            else None
        )
        for node_id, parent_node_id, category_id in TaskTreeNode.objects.filter(
            is_deleted=False,
            task__is_deleted=False,
        ).values_list("id", "parent_node_id", "category_id")
    }
    result = []
    for source in sources:
        source_ref = (
            "category" if source["kind"] == "category" else "node",
            int(source["row"].pk),
        )
        current = (
            category_parents.get(source_ref[1])
            if source_ref[0] == "category"
            else node_parents.get(source_ref[1])
        )
        seen: set[tuple[str, int]] = set()
        while current is not None:
            if current in seen:
                raise TaskDomainError("节点层级存在循环", code="TASK_NODE_CYCLE")
            if current in selected_refs:
                if collapse_nested:
                    break
                raise TaskDomainError(
                    "批量操作不能同时包含父节点和它的下级节点",
                    code="BATCH_SOURCE_NESTED",
                )
            seen.add(current)
            current = (
                category_parents.get(current[1])
                if current[0] == "category"
                else node_parents.get(current[1])
            )
        else:
            result.append(source)
    return result


def _copy_task_node_subtree_for_batch(
    request,
    workspace: TaskWorkspace,
    source: TaskTreeNode,
    *,
    destination_namespace: tuple[str, int | None, str],
    parent_node: TaskTreeNode | None,
    category: TaskCategory | None,
    actor_id: str,
    include_descendants=True,
    content_copier=None,
    source_members=None,
) -> tuple[TaskTreeNode, dict]:
    if source_members is None:
        source_members = _locked_active_mixed_subtree("node", source) if include_descendants else [("node", source, None)]
    source_nodes = [
        row for kind, row, _parent_ref in source_members if kind == "node"
    ]
    if any(
        task_node_tree_namespace(source_row) != task_node_tree_namespace(source)
        for source_row in source_nodes
    ):
        raise TaskDomainError(
            "来源任务子树包含其他任务树的节点",
            code="TREE_SCOPE_MISMATCH",
        )
    if any(
        not can_view_category(request, source_row, workspace)
        for kind, source_row, _parent_ref in source_members
        if kind == "category"
    ):
        raise TaskDomainError(
            "无权查看来源任务节点下的文本",
            code="TASK_NODE_SUBTREE_FORBIDDEN",
            status=403,
        )
    if any(
        not can_view_task_node(request, source_row, workspace)
        for source_row in source_nodes
    ):
        raise TaskDomainError(
            "无权查看来源任务节点或其下级任务",
            code="TASK_NODE_SUBTREE_FORBIDDEN",
            status=403,
        )
    destination_container = _task_node_destination_container(
        destination_namespace,
        parent_node=parent_node,
        category=category,
    )
    copied_root = TaskTreeNode.objects.create(
        task_id=content_copier(source) if content_copier else _content_id_for_node_copy(source, destination_namespace, actor_id),
        display_type=source.display_type,
        parent_node=parent_node,
        category=category,
        tree_scope=destination_namespace[0],
        tree_department_id=destination_namespace[1],
        tree_user_id=destination_namespace[2],
        tree_view_id=destination_namespace[3],
        sort_order=_next_task_node_sort_order(destination_container),
        created_by=actor_id,
        updated_by=actor_id,
    )
    _copies, created_category_ids, created_node_ids = _copy_mixed_subtree_descendants(
        source_members,
        source_root_ref=("node", int(source.pk)),
        copied_root=copied_root,
        destination_namespace=destination_namespace,
        actor_id=actor_id,
        content_copier=content_copier,
    )
    # Validate node structure and depth; references may repeat a task along a path.
    validate_task_node_parent(copied_root, parent_node, category=category, destination_namespace=destination_namespace)
    return copied_root, {
        "kind": "task",
        "sourceNodeId": str(source.pk),
        "copiedNodeId": str(copied_root.pk),
        "createdCategoryIds": [str(value) for value in created_category_ids],
        "createdNodeIds": [str(value) for value in created_node_ids],
        "includeDescendants": include_descendants,
    }


def _copy_category_subtree_for_batch(
    request,
    workspace: TaskWorkspace,
    source: TaskCategory,
    *,
    destination_namespace: tuple[str, int | None, str],
    destination_parent: TaskCategory | None,
    destination_parent_node: TaskTreeNode | None,
    actor_id: str,
    include_descendants=True,
    content_copier=None,
    source_members=None,
) -> tuple[TaskCategory, dict]:
    source_namespace = category_tree_namespace(source)
    if source_namespace is None:
        raise TaskDomainError("来源标签节点的任务树归属无效", code="INVALID_TREE_SCOPE")
    if source_members is None:
        source_members = _locked_active_mixed_subtree("category", source) if include_descendants else [("category", source, None)]
    for kind, source_row, _parent_ref in source_members:
        row_namespace = (
            category_tree_namespace(source_row)
            if kind == "category"
            else task_node_tree_namespace(source_row)
        )
        if row_namespace != source_namespace:
            raise TaskDomainError(
                "来源文本子树包含其他任务树的节点",
                code="TREE_SCOPE_MISMATCH",
            )
        allowed = (
            can_view_category(request, source_row, workspace)
            if kind == "category"
            else can_view_task_node(request, source_row, workspace)
        )
        if not allowed:
            raise TaskDomainError(
                "无权查看来源标签节点或其全部下级",
                code="CATEGORY_SUBTREE_FORBIDDEN",
                status=403,
            )

    validate_category_copy_parent(
        source,
        destination_parent,
        destination_parent_node,
        destination_namespace=destination_namespace,
        max_depth=MAX_CATEGORY_DEPTH,
    )
    destination_container = _category_destination_container(
        destination_namespace,
        destination_parent,
        destination_parent_node,
    )
    root_name = _category_copy_name(
        source.name,
        parent=destination_parent,
        parent_node=destination_parent_node,
        namespace=destination_namespace,
    )
    copied_root = TaskCategory.objects.create(
        name=root_name,
        parent=destination_parent,
        parent_node=destination_parent_node,
        tree_scope=destination_namespace[0],
        tree_department_id=destination_namespace[1],
        tree_user_id=destination_namespace[2],
        tree_view_id=destination_namespace[3],
        sort_order=_next_task_node_sort_order(destination_container),
        created_by=actor_id,
        updated_by=actor_id,
    )
    _copies, created_category_ids, created_node_ids = _copy_mixed_subtree_descendants(
        source_members,
        source_root_ref=("category", int(source.pk)),
        copied_root=copied_root,
        destination_namespace=destination_namespace,
        actor_id=actor_id,
        content_copier=content_copier,
    )
    return copied_root, {
        "kind": "category",
        "sourceCategoryId": str(source.pk),
        "copiedCategoryId": str(copied_root.pk),
        "createdCategoryIds": [str(value) for value in created_category_ids],
        "createdNodeIds": [str(value) for value in created_node_ids],
        "includeDescendants": include_descendants,
    }


@csrf_exempt
@require_http_methods(["POST"])
@prepare_copy_files
def tree_nodes_batch_transfer(request):
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    stored_files = []
    try:
        if "sourceTimeline" in payload or "targetTimeline" in payload or "sourceInbox" in payload or "sourceDepartmentInbox" in payload:
            from .cross_view_reference import transfer_request
            return transfer_request(request, payload)
        mode, source_specs = _batch_transfer_source_specs(payload)
        node_transfer = _uses_transfer_node_versions(payload, source_specs)
        copy_behavior = payload.get("copyBehavior", "reference")
        if copy_behavior not in {"independent", "reference"}:
            raise TaskDomainError("复制方式无效", code="INVALID_COPY_BEHAVIOR")
        include_descendants = _strict_boolean_flag(payload, "includeDescendants", field="是否包含全级", default=True)
        action_label = "引用" if copy_behavior == "reference" and "copyBehavior" in payload else "复制"
        placement = _move_placement(payload)
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj, node_transfer=node_transfer)
        _departments, _employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
            node_transfer=node_transfer,
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(
                pk=workspace_obj.pk
            )
            _lock_revision(payload, workspace_obj, node_transfer=node_transfer)
            _departments, _employees, fresh_org_revision = _refresh_directory_mutation(
                request,
                {**payload, "orgRevision": org_revision} if node_transfer else payload,
                org_revision,
            )
            sources: list[dict] = []
            for spec in source_specs:
                if spec["kind"] == "category":
                    row = _category_from_id(spec["id"], for_update=True)
                    namespace = category_tree_namespace(row)
                    if namespace is None:
                        raise TaskDomainError(
                            "来源标签的任务树归属无效",
                            code="INVALID_TREE_SCOPE",
                        )
                    if not can_view_category(request, row, workspace_obj):
                        raise TaskDomainError(
                            "无权查看来源标签",
                            code="CATEGORY_FORBIDDEN",
                            status=403,
                        )
                    if not can_manage_category(request, row, workspace_obj):
                        raise TaskDomainError(
                            "当前视图不允许操作选中的标签",
                            code="CATEGORY_MANAGE_FORBIDDEN",
                            status=403,
                        )
                    title = row.name
                else:
                    row = _task_node_by_id(spec["id"])
                    if spec["nodeVersion"] not in (None, ""):
                        _lock_task_node_version(
                            {"nodeVersion": spec["nodeVersion"]},
                            row,
                        )
                    namespace = task_node_tree_namespace(row)
                    if namespace is None:
                        raise TaskDomainError(
                            "来源任务节点的任务树归属无效",
                            code="INVALID_TREE_SCOPE",
                        )
                    if not can_view_task_node(request, row, workspace_obj):
                        raise TaskDomainError(
                            "无权查看来源任务节点",
                            code="TASK_NODE_NOT_FOUND",
                            status=404,
                        )
                    if mode == "move" and not can_move_task_node(request, row, workspace_obj):
                        raise TaskDomainError(
                            "没有移动选中任务节点的权限",
                            code="TASK_NODE_MOVE_FORBIDDEN",
                            status=403,
                        )
                    title = row.task.content
                if spec["sourceTreeKey"] != _task_node_tree_key(namespace):
                    raise TaskDomainError(
                        "来源节点的任务树已发生变化，请刷新后重试",
                        code="BATCH_SOURCE_TREE_CONFLICT",
                        status=409,
                    )
                sources.append({
                    **spec,
                    "row": row,
                    "namespace": namespace,
                    "title": title,
                })

            if mode == "move":
                _assert_batch_transfer_roots_disjoint(sources)
            elif include_descendants:
                sources = _assert_batch_transfer_roots_disjoint(sources, collapse_nested=True)
            if mode == "copy" and copy_behavior == "reference" and "copyBehavior" in payload and not include_descendants:
                if any(source["kind"] != "task" or source["row"].display_type != TaskTreeNode.DISPLAY_TASK for source in sources):
                    raise TaskDomainError("标签不能引用当前节点，请选择全级引用", code="REFERENCE_TASK_REQUIRED")
            category_sources = [source for source in sources if source["kind"] == "category"]
            task_sources = [source for source in sources if source["kind"] == "task"]
            destination_namespace = None
            destination_parent = None
            destination_parent_node = None
            parent_node = None
            category = None
            anchor_kind = None
            anchor_id = None
            destination_container = None

            if category_sources:
                (
                    category_namespace,
                    destination_parent,
                    destination_parent_node,
                    category_anchor_kind,
                    category_anchor_id,
                ) = _resolve_category_copy_destination(
                    payload,
                    request,
                    workspace_obj,
                    placement=placement,
                    fallback_namespace=category_sources[0]["namespace"],
                )
                category_container = _category_destination_container(
                    category_namespace,
                    destination_parent,
                    destination_parent_node,
                )
                destination_namespace = category_namespace
                destination_container = category_container
                anchor_kind = category_anchor_kind
                anchor_id = category_anchor_id

            if task_sources:
                (
                    task_namespace,
                    parent_node,
                    category,
                    task_anchor_kind,
                    task_anchor_id,
                ) = _resolve_task_node_destination(
                    payload,
                    request,
                    workspace_obj,
                    placement=placement,
                    fallback_namespace=task_sources[0]["namespace"],
                )
                task_container = _task_node_destination_container(
                    task_namespace,
                    parent_node=parent_node,
                    category=category,
                )
                if destination_container is not None and destination_container != task_container:
                    raise TaskDomainError(
                        "选中的标签和任务不能一起放到该位置",
                        code="INVALID_BATCH_DESTINATION",
                    )
                destination_namespace = task_namespace
                destination_container = task_container
                if anchor_kind is not None and (
                    anchor_kind != task_anchor_kind or anchor_id != task_anchor_id
                ):
                    raise TaskDomainError(
                        "批量排序锚点不一致，请刷新后重试",
                        code="INVALID_BATCH_DESTINATION",
                        status=409,
                    )
                anchor_kind = task_anchor_kind
                anchor_id = task_anchor_id

            if destination_namespace is None or destination_container is None:
                raise TaskDomainError("批量操作目标位置无效", code="INVALID_BATCH_DESTINATION")
            _require_selectable_department_namespace(destination_namespace)
            if node_transfer:
                _lock_transfer_destination(payload, parent_node=parent_node, category=category,
                                           anchor_kind=anchor_kind, anchor_id=anchor_id)

            if category_sources:
                if destination_parent is not None:
                    allowed = can_manage_category(
                        request,
                        destination_parent,
                        workspace_obj,
                    )
                elif destination_parent_node is not None:
                    allowed = can_create_task_node(
                        request,
                        namespace=destination_namespace,
                        parent_node=destination_parent_node,
                        workspace=workspace_obj,
                    )
                else:
                    _authorize_tree_root(
                        request,
                        destination_namespace,
                        workspace_obj,
                        for_update=True,
                    )
                    allowed = True
                if not allowed:
                    raise TaskDomainError(
                        "当前视图不允许在目标标签下新增内容",
                        code="CATEGORY_CREATE_FORBIDDEN",
                        status=403,
                    )
            if task_sources and not can_create_task_node(
                request,
                namespace=destination_namespace,
                parent_node=parent_node,
                category=category,
                workspace=workspace_obj,
            ):
                raise TaskDomainError(
                    "没有在目标位置新增任务节点的权限",
                    code="TASK_NODE_CREATE_FORBIDDEN",
                    status=403,
                )

            actor_id = request_actor_id(request)
            result_roots: list[dict] = []
            undo_history = None
            if mode == "move":
                if any(source["namespace"] != destination_namespace for source in sources):
                    raise TaskDomainError(
                        "批量移动只能在同一棵任务树内进行",
                        code="TREE_SCOPE_MISMATCH",
                    )
                before_entries: list[dict] = []
                placement_members: list[tuple[str, TaskCategory | TaskTreeNode, tuple]] = []
                for source in sources:
                    row = source["row"]
                    if source["kind"] == "category":
                        validate_category_parent(
                            row,
                            destination_parent,
                            destination_parent_node,
                        )
                        before = _category_history_snapshot(int(row.pk))
                        old_container = _category_container(row)
                        row.parent = destination_parent
                        row.parent_node = destination_parent_node
                        row.updated_by = actor_id
                        row.save(update_fields=[
                            "parent", "parent_node", "updated_by", "updated_at",
                        ])
                        placement_members.append(("category", row, old_container))
                    else:
                        validate_task_node_parent(
                            row,
                            parent_node,
                            category=category,
                            destination_namespace=destination_namespace,
                        )
                        before = _task_node_history_snapshot(int(row.pk))
                        old_container = _task_node_container(row)
                        _sync_task_node_subtree_location(
                            row,
                            destination_namespace,
                            category,
                            actor_id=actor_id,
                        )
                        row.parent_node = parent_node
                        row.category = category
                        row.version += 1
                        row.updated_by = actor_id
                        row.save(update_fields=[
                            "parent_node",
                            "category",
                            "version",
                            "updated_by",
                            "updated_at",
                        ])
                        placement_members.append(("node", row, old_container))
                    before_entries.append({
                        "kind": source["kind"],
                        "id": str(row.pk),
                        "before": before,
                    })
                _place_task_node_members(
                    members=placement_members,
                    destination_container=destination_container,
                    placement=placement,
                    anchor_kind=anchor_kind,
                    anchor_id=anchor_id,
                    actor_id=actor_id,
                )
                history_entries = []
                for source, entry in zip(sources, before_entries):
                    after = (
                        _category_history_snapshot(source["id"])
                        if source["kind"] == "category"
                        else _task_node_history_snapshot(source["id"])
                    )
                    entry["after"] = after
                    result_roots.append({
                        "kind": source["kind"],
                        "id": str(source["id"]),
                    })
                    history_entries.append((source, entry))
                first_source, first_entry = history_entries[0]
                undo_history = record_history(
                    request,
                    target_type=(
                        TaskHistoryLog.TARGET_CATEGORY
                        if first_source["kind"] == "category"
                        else TaskHistoryLog.TARGET_TASK
                    ),
                    target_id=(
                        first_source["id"]
                        if first_source["kind"] == "category"
                        else first_source["row"].task_id
                    ),
                    target_name=first_source["title"],
                    node_id=(first_source["id"] if first_source["kind"] == "task" else ""),
                    action="nodes_batch_moved",
                    action_label="批量移动节点",
                    summary=f"批量移动 {len(sources)} 个节点",
                    details={
                        "entries": [entry for _source, entry in history_entries],
                        "undo": _undo_marker(workspace_obj, "tree_nodes_batch_moved"),
                    },
                )
                for source, entry in history_entries[1:]:
                    record_history(
                        request,
                        target_type=(
                            TaskHistoryLog.TARGET_CATEGORY
                            if source["kind"] == "category"
                            else TaskHistoryLog.TARGET_TASK
                        ),
                        target_id=(
                            source["id"]
                            if source["kind"] == "category"
                            else source["row"].task_id
                        ),
                        target_name=source["title"],
                        node_id=(source["id"] if source["kind"] == "task" else ""),
                        action="node_moved_in_batch",
                        action_label="随批量操作移动",
                        summary=f"随批量操作移动「{source['title']}」",
                        details=entry,
                    )
            else:
                copy_specs: list[dict] = []
                placement_members: list[tuple[str, TaskCategory | TaskTreeNode, None]] = []
                total_category_count = 0
                total_node_count = 0
                referenced_task_count = 0
                # Snapshot all branches before creating anything, including when
                # independent copies are pasted inside another selected branch.
                for source in sources:
                    root_kind = "category" if source["kind"] == "category" else "node"
                    source["members"] = _locked_active_mixed_subtree(root_kind, source["row"]) if include_descendants else [(root_kind, source["row"], None)]
                for source in sources:
                    created_task_ids = []

                    def copy_content(source_node):
                        nonlocal referenced_task_count
                        if source_node.display_type == TaskTreeNode.DISPLAY_LABEL:
                            content_id = _new_label_content(source_node.task.content, destination_namespace, actor_id).pk
                        elif copy_behavior == "independent":
                            content_id = _independent_task_copy(source_node.task, request, stored_files,
                                personal_work_owner_id=_personal_work_creation_owner(destination_namespace),
                                destination_scope=destination_namespace[0], destination_department_id=destination_namespace[1])
                        else:
                            referenced_task_count += 1
                            return source_node.task_id
                        created_task_ids.append(str(content_id))
                        return content_id

                    if source["kind"] == "category":
                        copied_root, copy_spec = _copy_category_subtree_for_batch(
                            request,
                            workspace_obj,
                            source["row"],
                            destination_namespace=destination_namespace,
                            destination_parent=destination_parent,
                            destination_parent_node=destination_parent_node,
                            actor_id=actor_id,
                            include_descendants=include_descendants,
                            content_copier=copy_content,
                            source_members=source["members"],
                        )
                        placement_members.append(("category", copied_root, None))
                        total_category_count += len(copy_spec["createdCategoryIds"])
                        total_node_count += len(copy_spec["createdNodeIds"])
                        result_roots.append({
                            "kind": "category",
                            "id": str(copied_root.pk),
                        })
                    else:
                        copied_root, copy_spec = _copy_task_node_subtree_for_batch(
                            request,
                            workspace_obj,
                            source["row"],
                            destination_namespace=destination_namespace,
                            parent_node=parent_node,
                            category=category,
                            actor_id=actor_id,
                            include_descendants=include_descendants,
                            content_copier=copy_content,
                            source_members=source["members"],
                        )
                        placement_members.append(("node", copied_root, None))
                        total_category_count += len(copy_spec.get("createdCategoryIds") or [])
                        total_node_count += len(copy_spec["createdNodeIds"])
                        result_roots.append({
                            "kind": "task",
                            "id": str(copied_root.pk),
                        })
                    copy_spec["createdTaskIds"] = created_task_ids
                    copy_spec["copyBehavior"] = copy_behavior
                    copy_specs.append(copy_spec)
                    if total_category_count > MAX_CATEGORY_COPY_COUNT:
                        raise TaskDomainError(
                            f"一次最多复制 {MAX_CATEGORY_COPY_COUNT} 个标签",
                            code="CATEGORY_COPY_LIMIT_EXCEEDED",
                        )
                    if total_node_count > MAX_TASK_NODE_COPY_COUNT:
                        raise TaskDomainError(
                            f"一次最多复制 {MAX_TASK_NODE_COPY_COUNT} 个任务节点",
                            code="TASK_NODE_COPY_LIMIT_EXCEEDED",
                        )
                if copy_behavior == "reference" and "copyBehavior" in payload and not referenced_task_count:
                    raise TaskDomainError("所选范围没有可引用的任务", code="REFERENCE_TASK_REQUIRED")
                _place_task_node_members(
                    members=placement_members,
                    destination_container=destination_container,
                    placement=placement,
                    anchor_kind=anchor_kind,
                    anchor_id=anchor_id,
                    actor_id=actor_id,
                )
                first_source = sources[0]
                undo_history = record_history(
                    request,
                    target_type=(
                        TaskHistoryLog.TARGET_CATEGORY
                        if first_source["kind"] == "category"
                        else TaskHistoryLog.TARGET_TASK
                    ),
                    target_id=(
                        first_source["id"]
                        if first_source["kind"] == "category"
                        else first_source["row"].task_id
                    ),
                    target_name=first_source["title"],
                    node_id=(first_source["id"] if first_source["kind"] == "task" else ""),
                    action="nodes_batch_copied",
                    action_label=f"批量{action_label}节点",
                    summary=f"批量{action_label} {len(sources)} 个节点" + ("及全级" if include_descendants else "（当前）"),
                    details={
                        "copies": copy_specs,
                        "copyBehavior": copy_behavior,
                        "undo": _undo_marker(workspace_obj, "tree_nodes_batch_copied"),
                    },
                )
                for source, copy_spec in zip(sources[1:], copy_specs[1:]):
                    record_history(
                        request,
                        target_type=(
                            TaskHistoryLog.TARGET_CATEGORY
                            if source["kind"] == "category"
                            else TaskHistoryLog.TARGET_TASK
                        ),
                        target_id=(
                            source["id"]
                            if source["kind"] == "category"
                            else source["row"].task_id
                        ),
                        target_name=source["title"],
                        node_id=(source["id"] if source["kind"] == "task" else ""),
                        action="node_copied_in_batch",
                        action_label=f"随批量操作{action_label}",
                        summary=f"随批量操作{action_label}「{source['title']}」",
                        details=copy_spec,
                    )

            layout_changes = _apply_department_layout_positions(
                request, workspace_obj, payload.get("departmentPositions", []),
            )
            if layout_changes and undo_history is not None:
                undo_history.details = {**undo_history.details, "departmentLayoutChanges": layout_changes}
                undo_history.save(update_fields=["details"])
            next_revision = bump_workspace_revision(workspace_obj, actor_id=actor_id)
            source_node_versions = {str(pk): version for pk, version in TaskTreeNode.objects.filter(
                pk__in=[source["id"] for source in source_specs if source["kind"] == "task"],
            ).values_list("id", "version")}
        stored_files.clear()
        return JsonResponse({
            "ok": True,
            "mode": mode,
            "copyBehavior": copy_behavior,
            "sourceNodeVersions": source_node_versions,
            "sourceCount": len(sources),
            "departmentLayouts": [change["after"] for change in layout_changes],
            "roots": result_roots,
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
            "undo": _undo_response(
                undo_history,
                "撤销批量移动节点" if mode == "move" else f"撤销批量{action_label}节点",
                next_revision,
            ),
        })
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    except IntegrityError:
        return _error(
            "批量节点操作冲突，请刷新后重试",
            status=409,
            code="BATCH_TRANSFER_CONFLICT",
        )
    finally:
        for storage, stored_name in stored_files:
            _delete_task_stored_file(storage, stored_name)


def _validate_task_node_removal(nodes):
    """Only references can be removed; occurrence counts grant no authority."""
    if any(node.display_type == TaskTreeNode.DISPLAY_TASK
           and node.pk == node.task.original_node_id for node in nodes):
        raise TaskDomainError("任务本体不能移除引用，请在本体位置选择删除任务",
                              code="TASK_ORIGINAL_REMOVE_FORBIDDEN", status=409)


@csrf_exempt
@require_http_methods(["POST"])
def task_nodes_batch_remove(request):
    from .node_removal_guard import check_revision, read_guard, selection_specs, validate_guard
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        specs = selection_specs(payload)
        workspace_obj = get_or_create_workspace(request)
        guard = read_guard(request, payload, workspace_obj, specs=specs)
        check_revision(payload, workspace_obj, guard)
        _, _, org_revision = _preflight_directory_mutation(request, payload)
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            check_revision(payload, workspace_obj, guard)
            _, _, fresh_org_revision = _refresh_directory_mutation(request, payload, org_revision)
            selected = []
            tracked = {}
            for spec in specs:
                node = _task_node_by_id(spec["id"])
                _lock_task_node_version({"nodeVersion": spec["nodeVersion"]}, node)
                if not can_view_task_node(request, node, workspace_obj) and not can_remove_task_node(request, node, workspace_obj):
                    raise TaskDomainError("来源节点不存在或无权查看", code="TASK_NODE_NOT_FOUND", status=404)
                if not can_remove_task_node(request, node, workspace_obj):
                    raise TaskDomainError("没有移除全部选中节点的权限", code="TASK_NODE_REMOVE_FORBIDDEN", status=403)
                if spec["sourceTreeKey"] != _task_node_tree_key(task_node_tree_namespace(node)):
                    raise TaskDomainError("来源节点已移动，请刷新后重试", code="BATCH_SOURCE_TREE_CONFLICT", status=409)
                selected.append(node)
                tracked[("node", node.pk)] = None
                for container in (_task_node_container(node), ("node", node.pk)):
                    for kind, row in _task_node_container_members(container, for_update=True):
                        tracked[(kind, row.pk)] = None

            _validate_task_node_removal(selected)
            validate_guard(guard, selected)

            def snapshot(kind, pk):
                return _task_node_history_snapshot(pk) if kind == "node" else _category_history_snapshot(pk)

            before = {key: snapshot(*key) for key in tracked}
            # Remove descendants first. Every node originally selected is removed
            # exactly once; unselected descendants are promoted, never deleted.
            def depth(node):
                count, current, seen = 0, node, set()
                while current.parent_node_id:
                    if current.pk in seen:
                        raise TaskDomainError("节点层级存在循环", code="TASK_NODE_CYCLE")
                    seen.add(current.pk)
                    count += 1
                    current = current.parent_node
                return count

            for original in sorted(selected, key=depth, reverse=True):
                node = _task_node_by_id(original.pk)
                _promote_task_node_children(node, actor_id=request_actor_id(request))
                node.is_deleted = True
                node.version += 1
                node.updated_by = request_actor_id(request)
                node.save(update_fields=["is_deleted", "version", "updated_by", "updated_at"])
            changes = []
            for (kind, pk), prior in before.items():
                after = snapshot(kind, pk)
                if prior != after:
                    changes.append({"kind": kind, "id": str(pk), "before": prior, "after": after})
            first = selected[0]
            from .label_lifecycle import retire_unplaced_labels
            deleted_labels = retire_unplaced_labels(request, [node.task_id for node in selected])
            undo_history = record_history(
                request, target_type=TaskHistoryLog.TARGET_TASK, target_id=first.task_id,
                target_name=first.task.content if can_view_task(request, first.task, workspace_obj) else "不可用的外来任务",
                node_id=first.pk, action="nodes_batch_removed",
                action_label="整体移除节点", summary=f"从当前位置整体移除 {len(selected)} 个选中节点",
                details={"changes": changes, "removedNodeIds": [str(node.pk) for node in selected],
                         "deletedLabels": deleted_labels,
                         "undo": _undo_marker(workspace_obj, "tree_nodes_batch_removed")},
            )
            for node in selected[1:]:
                record_history(request, target_type=TaskHistoryLog.TARGET_TASK, target_id=node.task_id,
                               target_name=node.task.content if can_view_task(request, node.task, workspace_obj) else "不可用的外来任务",
                               node_id=node.pk, action="node_removed_in_batch",
                               action_label="随整体操作移除", summary="从当前位置移除选中节点，内容与其他位置保留")
            next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
        return JsonResponse({"ok": True, "removedNodeIds": [str(node.pk) for node in selected],
                             "revision": next_revision, "orgRevision": fresh_org_revision,
                             "undo": _undo_response(undo_history, "撤销整体移除节点", next_revision)})
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["DELETE"])
def task_node_item(request, node_id: int):
    from .node_removal_guard import check_revision, read_guard, validate_guard
    payload = _body(request)
    if payload is None and not request.body.strip():
        payload = {}
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        workspace_obj = get_or_create_workspace(request)
        guard = read_guard(request, payload, workspace_obj, node_id=node_id)
        check_revision(payload, workspace_obj, guard)
        _departments, _employees, directory_org_revision = (
            _preflight_directory_mutation(request, payload)
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(
                pk=workspace_obj.pk
            )
            check_revision(payload, workspace_obj, guard)
            _departments, _employees, fresh_org_revision = (
                _refresh_directory_mutation(
                    request,
                    payload,
                    directory_org_revision,
                )
            )
            node = _task_node_by_id(node_id)
            _lock_task_node_version(payload, node)
            if not can_view_task_node(request, node, workspace_obj) and not can_remove_task_node(request, node, workspace_obj):
                raise TaskDomainError(
                    "任务节点不存在或无权查看",
                    code="TASK_NODE_NOT_FOUND",
                    status=404,
                )
            if not can_remove_task_node(request, node, workspace_obj):
                raise TaskDomainError(
                    "没有从此处移除任务节点的权限",
                    code="TASK_NODE_REMOVE_FORBIDDEN",
                    status=403,
                )
            task = node.task
            _validate_task_node_removal([node])
            validate_guard(guard, [node])
            before_history = _task_node_history_snapshot(int(node.pk))
            (
                promoted_node_ids,
                promoted_children_before,
                promoted_children_after,
                promoted_categories_before,
                promoted_categories_after,
            ) = _promote_task_node_children(
                node,
                actor_id=request_actor_id(request),
            )
            node.is_deleted = True
            node.version += 1
            node.updated_by = request_actor_id(request)
            node.save(update_fields=[
                "is_deleted",
                "version",
                "updated_by",
                "updated_at",
            ])
            remaining_nodes = list(
                _task_node_queryset().filter(task=task)
            )
            remaining_location_count = sum(
                1
                for remaining_node in remaining_nodes
                if can_view_task_node(request, remaining_node, workspace_obj)
            )
            from .label_lifecycle import retire_unplaced_labels
            deleted_labels = retire_unplaced_labels(request, [task.pk])
            removal_title = task.content if can_view_task(request, task, workspace_obj) else "不可用的外来任务"
            undo_history = record_history(
                request,
                target_type=TaskHistoryLog.TARGET_TASK,
                target_id=task.pk,
                target_name=removal_title,
                node_id=node.pk,
                action="node_removed",
                action_label="从此处移除",
                summary=history_summary(
                    f"从当前位置移除任务「{removal_title}」",
                    lines=(
                        (
                            "提升 "
                            f"{len(promoted_node_ids) + len(promoted_categories_before)} "
                            "个直接下级节点"
                        ),
                        f"当前账号可见 {remaining_location_count} 个剩余位置",
                    ),
                ),
                details={
                    "before": before_history,
                    "promotedNodeIds": [str(value) for value in promoted_node_ids],
                    "promotedCategoryIds": [
                        str(item["categoryId"])
                        for item in promoted_categories_before
                    ],
                    "remainingLocationCount": remaining_location_count,
                    "deletedLabels": deleted_labels,
                    "undo": _undo_marker(
                        workspace_obj,
                        "task_node_removed",
                        nodeVersionAfter=node.version,
                        promotedChildrenBefore=promoted_children_before,
                        promotedChildrenAfter=promoted_children_after,
                        promotedCategoriesBefore=promoted_categories_before,
                        promotedCategoriesAfter=promoted_categories_after,
                    ),
                },
            )
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=request_actor_id(request),
            )
            removed_node = _serialize_task_node(
                node,
                request,
                workspace_obj,
                direct_view_scopes={
                    "personal"
                    if node.tree_scope == TaskItem.ORIGIN_PERSON
                    else node.tree_scope
                },
            )
        remaining_task = _task_queryset().filter(pk=task.pk).first()
        serialized_task = _serialize_task(
            remaining_task, request, workspace_obj, include_legacy_structure=False,
        ) if remaining_task is not None else None
        return JsonResponse({
            "ok": True,
            "removed": True,
            "node": removed_node,
            "nodeId": str(node.pk),
            "taskId": str(task.pk),
            "task": serialized_task,
            "promotedNodeIds": [str(value) for value in promoted_node_ids],
            "remainingLocationCount": remaining_location_count,
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
            "undo": _undo_response(
                undo_history,
                "撤销移除任务位置",
                next_revision,
            ),
        })
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["POST", "PUT"])
def task_move(request, task_id: int):
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        placement = _move_placement(payload)
        if placement == MOVE_PLACEMENT_INSIDE:
            target_type = str(payload.get("targetType") or "").strip().lower()
            if target_type in {"category", "classification"}:
                payload = {
                    **payload,
                    "parentId": None,
                    "categoryId": payload.get(
                        "categoryId",
                        payload.get("targetCategoryId", payload.get("targetId")),
                    ),
                }
            else:
                payload = {
                    **payload,
                    "parentId": payload.get(
                        "parentId",
                        payload.get("targetParentId", payload.get("targetId")),
                    ),
                }
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _departments, _employees, preflight_org_revision = (
            _preflight_directory_mutation(request, payload)
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_revision(payload, workspace_obj)
            _departments, _employees, fresh_org_revision = (
                _refresh_directory_mutation(
                    request,
                    payload,
                    preflight_org_revision,
                )
            )
            task = _task_by_id(task_id)
            if not can_edit_task(request, task, workspace_obj) and not (
                task_tree_namespace(task) is not None
                and can_manage_task_tree_namespace(request, task_tree_namespace(task), workspace_obj)
            ):
                return _error("没有移动此任务的权限", status=403, code="TASK_MOVE_FORBIDDEN")
            _lock_task_version(payload, task)
            before_history = _legacy_task_history_snapshot(task)
            if _task_has_node_history(task):
                raise TaskDomainError(
                    "任务结构已由节点管理，请使用任务节点移动接口",
                    code="TASK_NODE_ENDPOINT_REQUIRED",
                    status=409,
                )
            task_namespace = task_tree_namespace(task)
            if task_namespace is None:
                raise TaskDomainError("任务的任务树归属无效", code="INVALID_TREE_SCOPE")
            _assert_requested_tree_namespace(payload, task_namespace)
            if (
                task_namespace[0] == TaskItem.ORIGIN_DEPARTMENT
                and not can_manage_task_tree_namespace(
                    request,
                    task_namespace,
                    workspace_obj,
                )
            ):
                raise TaskDomainError(
                    "只有部门主管可以调整部门任务树",
                    code="TASK_MOVE_FORBIDDEN",
                    status=403,
                )
            old_container = _task_container(task)
            anchor_kind = None
            anchor_id = None
            if placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}:
                anchor_kind, anchor = _relative_move_anchor(
                    payload,
                    request,
                    workspace_obj,
                    task_namespace,
                    source_kind="task",
                    source_id=int(task.pk),
                )
                anchor_id = int(anchor.pk)
                if anchor_kind == "task":
                    parent = (
                        _task_by_id(int(anchor.parent_id))
                        if anchor.parent_id is not None
                        else None
                    )
                    category_id = parent.category_id if parent is not None else anchor.category_id
                    category = (
                        _category_from_id(int(category_id), for_update=True)
                        if category_id is not None
                        else None
                    )
                else:
                    parent = None
                    category = (
                        _category_from_id(int(anchor.parent_id), for_update=True)
                        if anchor.parent_id is not None
                        else None
                    )
            else:
                parent_id = _parse_optional_id(payload.get("parentId"), field="上级任务ID")
                category_value_present = "categoryId" in payload or "targetCategoryId" in payload
                raw_category_id = (
                    payload.get("categoryId")
                    if "categoryId" in payload
                    else payload.get("targetCategoryId")
                )
                requested_category_id = (
                    _parse_optional_id(raw_category_id, field="标签ID")
                    if category_value_present
                    else None
                )
                parent = None
                if parent_id is not None:
                    parent = _task_by_id(parent_id)
                    _require_task_viewer(request, parent, workspace_obj)
                    _validate_categorized_parent_target(request, parent, workspace_obj)
                if parent is not None:
                    category = (
                        _category_from_id(parent.category_id, for_update=True)
                        if parent.category_id is not None
                        else None
                    )
                    if category_value_present and requested_category_id != parent.category_id:
                        raise TaskDomainError(
                            "子任务标签必须与上级任务一致",
                            code="TASK_CATEGORY_MISMATCH",
                        )
                elif category_value_present:
                    category = (
                        _category_from_id(requested_category_id, for_update=True)
                        if requested_category_id is not None
                        else None
                    )
                else:
                    # Detaching a subtask keeps it in its current category.
                    category = task.category

            validate_parent(task, parent)
            if category is not None:
                _validate_task_category_namespace(task, category)
            destination_container = _task_destination_container(
                task_namespace,
                parent=parent,
                category=category,
            )
            if placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}:
                if destination_container != old_container:
                    if parent is not None:
                        _require_task_viewer(request, parent, workspace_obj)
                        _validate_categorized_parent_target(request, parent, workspace_obj)
                    elif category is not None:
                        _validate_task_category_target(request, category, workspace_obj)
                    else:
                        _authorize_tree_root(
                            request,
                            task_namespace,
                            workspace_obj,
                            for_update=True,
                        )
            else:
                if category is not None and (
                    category.pk != task.category_id
                    or (parent is None and category_value_present)
                ):
                    _validate_task_category_target(request, category, workspace_obj)
                if parent is None and category is None:
                    _authorize_tree_root(
                        request,
                        task_namespace,
                        workspace_obj,
                        for_update=True,
                    )
            _sync_task_subtree_category(
                task,
                category,
                actor_id=request_actor_id(request),
            )
            task.parent = parent
            task.category = category
            task.version += 1
            task.actor_user_id = request_actor_id(request)
            task.save(update_fields=[
                "parent",
                "category",
                "version",
                "actor_user_id",
                "updated_at",
            ])
            _place_moved_member(
                source_kind="task",
                source=task,
                old_container=old_container,
                destination_container=destination_container,
                placement=placement,
                anchor_kind=anchor_kind,
                anchor_id=anchor_id,
            )
            after_history = _legacy_task_history_snapshot(task)
            changes = history_changes(
                before_history,
                after_history,
                LEGACY_TASK_HISTORY_FIELDS,
            )
            location_changed = _history_location_changed(
                before_history,
                after_history,
                LEGACY_TASK_LOCATION_FIELDS,
            )
            if changes or location_changed:
                record_history(
                    request,
                    target_type=TaskHistoryLog.TARGET_TASK,
                    target_id=task.pk,
                    target_name=task.content,
                    action="node_moved",
                    action_label="移动任务位置",
                    summary=history_summary(
                        f"移动任务位置「{task.content}」",
                        changes=changes,
                        lines=(
                            f"来源位置：{_legacy_task_history_location(before_history)}",
                            f"目标位置：{_legacy_task_history_location(after_history)}",
                        ),
                    ),
                    details={
                        "changes": changes,
                        "before": before_history,
                        "after": after_history,
                        "legacyStructure": True,
                    },
                )
            next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
        task = _task_queryset().get(pk=task.pk)
        item = _serialize_task(task, request, workspace_obj)
        response_payload = {
            "ok": True,
            "moved": True,
            "item": item,
            "task": item,
            "revision": next_revision,
        }
        response_payload["orgRevision"] = fresh_org_revision
        return JsonResponse(response_payload)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


def _require_company_tree_manager(request, workspace_obj):
    if company_tree_permission_level(request, workspace_obj) != "manage":
        raise TaskDomainError("没有公司任务的管理权限", code="COMPANY_TREE_FORBIDDEN", status=403)


@csrf_exempt
@require_http_methods(["GET", "PATCH"])
def company_tree_permissions(request):
    try:
        departments, employees, org_revision = _org_snapshot(request, required=True, scope_employees=False)
        workspace_obj = get_or_create_workspace(request)
        _require_company_tree_manager(request, workspace_obj)
        if request.method == "PATCH":
            payload = _body(request)
            if payload is None:
                return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
            _lock_org_revision(payload, org_revision)
            with transaction.atomic():
                workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
                _lock_revision(payload, workspace_obj)
                departments, employees, org_revision = _refresh_directory_mutation(
                    request, payload, org_revision, scope_employees=False,
                )
                _clear_task_permission_caches(request)
                _require_company_tree_manager(request, workspace_obj)
                rules = _normalize_user_view_permissions(payload.get("permissions"), employees=employees, allow_exclusions=True)
                TaskCompanyTreePermission.objects.all().delete()
                TaskCompanyTreePermission.objects.bulk_create([
                    TaskCompanyTreePermission(permission_level=row["level"], scope_type=row["scope"],
                                              target_id=row["targetId"], target_name=row["targetName"])
                    for row in rules
                ])
                bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
                _clear_task_permission_caches(request)
        result = {
            "ok": True, "id": "company", "name": "公司任务", "canRenameView": False,
            "permissions": [{"permissionLevel": row.permission_level, "scopeType": row.scope_type,
                             "targetId": row.target_id, "targetName": row.target_name}
                            for row in TaskCompanyTreePermission.objects.order_by("id")],
            "revision": str(workspace_obj.revision), "orgRevision": str(org_revision),
        }
        if request.method == "GET":
            local = _ordered_departments(selectable_task_departments().prefetch_related("members"))
            _department_search_metadata(local, departments)
            result.update({"departments": _department_tree(local, usage_scope=False), "employees": employees})
        return JsonResponse(result)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


def _require_department_tree_manager(request, department_id, workspace_obj):
    if department_tree_permission_level(request, department_id, workspace_obj) != "manage":
        raise TaskDomainError("没有该应用部门节点的管理权限", code="DEPARTMENT_TREE_FORBIDDEN", status=403)


def _department_tree_acl_payload(request, department, workspace_obj, org_revision):
    return {
        "ok": True,
        "id": str(department.pk),
        "name": department.name,
        "permissions": department_tree_effective_rules(request, department.pk),
        "defaultPermissions": department_tree_default_rules(request, department.pk),
        "managers": [row for row in _department_members(department) if row["role"] == "主管"],
        "revision": str(workspace_obj.revision),
        "orgRevision": str(org_revision),
    }


@csrf_exempt
@require_http_methods(["GET", "PATCH"])
def department_tree_permissions(request, department_id: int):
    try:
        _departments, employees, org_revision = _org_snapshot(request, required=True, scope_employees=False)
        workspace_obj = get_or_create_workspace(request)
        _require_department_tree_manager(request, department_id, workspace_obj)
        department = selectable_task_departments().get(pk=department_id)
        if request.method == "PATCH":
            payload = _body(request)
            if payload is None:
                raise TaskDomainError("请求 JSON 格式错误", code="INVALID_JSON")
            _lock_org_revision(payload, org_revision)
            with transaction.atomic():
                workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
                _lock_revision(payload, workspace_obj)
                _departments, employees, org_revision = _refresh_directory_mutation(
                    request, payload, org_revision, scope_employees=False,
                )
                _clear_task_permission_caches(request)
                _require_department_tree_manager(request, department_id, workspace_obj)
                rules = _normalize_user_view_permissions(
                    payload.get("permissions"), employees=employees, allow_exclusions=True, separate_levels=True,
                )
                selected = {(rule["scope"], rule["targetId"], rule["level"]) for rule in rules}
                defaults = department_tree_default_rules(request, department_id)
                fixed_ids = {row["targetId"] for row in defaults if row.get("fixed")}
                if any(("employee", user_id, "manage") not in selected for user_id in fixed_ids) or any(
                    rule["scope"] == "excludedEmployee" and rule["targetId"] in fixed_ids for rule in rules
                ):
                    raise TaskDomainError("本应用部门主管的固定管理权限不能取消", code="DEPARTMENT_SUPERVISOR_REQUIRED")
                # Member opt-outs belong to the current membership. Directory
                # synchronization clears them on departure/re-entry, not on edits.
                overrides = {(row.scope_type, row.target_id, row.permission_level) if row.scope_type == "excludedMember" else (row.scope_type, row.target_id): {
                    "scope": row.scope_type, "targetId": row.target_id,
                    "targetName": row.target_name, "level": row.permission_level,
                } for row in department.tree_permissions.filter(scope_type__in=["excludedDept", "excludedMember"])}
                for default in defaults:
                    if default.get("fixed"):
                        continue
                    scope, target = default["scopeType"], default["targetId"]
                    level = default["permissionLevel"]
                    omitted = (scope, target, level) not in selected
                    key = ("excludedDept", target) if scope == "department" else ("excludedMember", target, level)
                    if omitted:
                        overrides[key] = {"scope": key[0], "targetId": target,
                                          "targetName": default["targetName"], "level": level}
                    else:
                        overrides.pop(key, None)
                # Defaults remain live organization sources, not permanent direct
                # grants to former supervisors or departments that later move.
                default_keys = {(row["scopeType"], row["targetId"], row["permissionLevel"]) for row in defaults}
                explicit_keys = set(department.tree_permissions.filter(scope_type="employee").values_list(
                    "scope_type", "target_id", "permission_level"))
                rules = [rule for rule in rules if (rule["scope"], rule["targetId"], rule["level"]) not in default_keys
                         or (rule["scope"], rule["targetId"], rule["level"]) in explicit_keys]
                rules.extend(overrides.values())
                TaskDepartmentTreePermission.objects.filter(department=department).delete()
                TaskDepartmentTreePermission.objects.bulk_create([
                    TaskDepartmentTreePermission(
                        department=department, permission_level=rule["level"],
                        scope_type=rule["scope"], target_id=rule["targetId"], target_name=rule["targetName"],
                    ) for rule in rules
                ])
                bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
                _clear_task_permission_caches(request)
        result = _department_tree_acl_payload(request, department, workspace_obj, org_revision)
        if request.method == "GET":
            local = _ordered_departments(selectable_task_departments().prefetch_related("members"))
            _department_search_metadata(local, _departments)
            result.update({"departments": _department_tree(local, usage_scope=False), "employees": employees})
        return JsonResponse(result)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["PATCH"])
def department_tree_preferences(request):
    try:
        _org_snapshot(request, required=True)
        payload = _body(request)
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            raise TaskDomainError("应用部门设置必须是数组", code="INVALID_DEPARTMENT_PREFERENCES")
        user_id = request_user_id(request)
        with transaction.atomic():
            workspace_obj = get_or_create_workspace(request)
            # Serialize preference writes with ACL changes and use fresh access.
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _clear_task_permission_caches(request)
            allowed = department_tree_permission_levels(request, workspace_obj)
            seen = set()
            for index, item in enumerate(items):
                if not isinstance(item, dict):
                    raise TaskDomainError("应用部门设置格式错误", code="INVALID_DEPARTMENT_PREFERENCES")
                department_id = _parse_optional_id(item.get("id"), field="应用部门ID")
                if department_id not in allowed:
                    raise TaskDomainError("无权设置该应用部门节点", code="DEPARTMENT_TREE_FORBIDDEN", status=403)
                if department_id in seen or not isinstance(item.get("hidden"), bool):
                    raise TaskDomainError("应用部门不能重复且隐藏状态必须为布尔值", code="INVALID_DEPARTMENT_PREFERENCES")
                seen.add(department_id)
                TaskDepartmentTreePreference.objects.update_or_create(
                    department_id=department_id, user_id=user_id,
                    defaults={"sort_order": index, "is_hidden": item["hidden"]},
                )
        return JsonResponse({"ok": True})
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


def _department_layout_index(value):
    if value is not None and (type(value) is not int or not 0 <= value <= 2147483647):
        raise TaskDomainError("部门位置顺序格式错误", code="INVALID_DEPARTMENT_LAYOUT")
    return value


def _department_layout_payload(preference):
    return {
        "id": str(preference.department_id),
        "layoutParentNodeId": str(preference.layout_parent_node_id or ""),
        "layoutParentCategoryId": str(preference.layout_parent_category_id or ""),
        "layoutParentDepartmentId": str(preference.layout_parent_department_id or ""),
        "layoutIndex": preference.layout_index,
        "layoutVersion": preference.layout_version,
    }


def _apply_department_layout_positions(request, workspace, positions, *, exclude_ids=()):
    """Called under the workspace transaction for both node and department drops."""
    if not isinstance(positions, list):
        raise TaskDomainError("部门位置顺序格式错误", code="INVALID_DEPARTMENT_LAYOUT")
    if not positions:
        return []
    user_id = request_user_id(request)
    allowed = department_tree_permission_levels(request, workspace)
    default_order = [row.pk for row in _ordered_departments(selectable_task_departments()) if row.pk in allowed]
    seen = set(exclude_ids)
    changes = []
    for position in positions:
        if not isinstance(position, dict):
            raise TaskDomainError("部门位置顺序格式错误", code="INVALID_DEPARTMENT_LAYOUT")
        peer_id = _parse_optional_id(position.get("id"), field="部门ID")
        if not peer_id or peer_id in seen:
            raise TaskDomainError("部门位置重复或无效", code="INVALID_DEPARTMENT_LAYOUT")
        seen.add(peer_id)
        if peer_id not in allowed:
            raise TaskDomainError("无权查看该部门", code="DEPARTMENT_TREE_FORBIDDEN", status=403)
        peer_index = _department_layout_index(position.get("layoutIndex"))
        if peer_index is None:
            raise TaskDomainError("部门位置顺序不能为空", code="INVALID_DEPARTMENT_LAYOUT")
        peer, _ = TaskDepartmentTreePreference.objects.get_or_create(
            department_id=peer_id, user_id=user_id,
            defaults={"is_hidden": not is_department_member(user_id, peer_id),
                      "sort_order": default_order.index(peer_id)},
        )
        if str(position.get("layoutVersion", "")) != str(peer.layout_version):
            raise TaskDomainError("个人部门布局已更新，请刷新后重试", code="DEPARTMENT_LAYOUT_CONFLICT", status=409)
        before = _department_layout_payload(peer)
        if peer.layout_index != peer_index:
            peer.layout_index = peer_index
            peer.layout_version += 1
            peer.save(update_fields=["layout_index", "layout_version"])
        changes.append({"before": before, "after": _department_layout_payload(peer)})
    return changes


def _restore_department_layout_positions(request, workspace, changes):
    if not changes:
        return
    allowed = department_tree_permission_levels(request, workspace)
    for change in changes:
        before, after = change["before"], change["after"]
        department_id = int(after["id"])
        if department_id not in allowed:
            _undo_error("已无权查看相关部门，无法撤销", status=403)
        peer = TaskDepartmentTreePreference.objects.select_for_update().filter(
            department_id=department_id, user_id=request_user_id(request),
        ).first()
        if peer is None or _department_layout_payload(peer) != after:
            _undo_error("个人部门布局已经改变，无法撤销")
        peer.layout_index = before["layoutIndex"]
        peer.layout_version += 1
        peer.save(update_fields=["layout_index", "layout_version"])


@csrf_exempt
@require_http_methods(["PATCH"])
def department_tree_layout(request, department_id: int):
    try:
        _org_snapshot(request, required=True)
        payload = _body(request)
        if not isinstance(payload, dict):
            raise TaskDomainError("部门位置格式错误", code="INVALID_DEPARTMENT_LAYOUT")
        node_id = _parse_optional_id(payload.get("parentNodeId"), field="任务或标签节点ID")
        category_id = _parse_optional_id(payload.get("parentCategoryId"), field="标签ID")
        parent_department_id = _parse_optional_id(payload.get("parentDepartmentId"), field="部门ID")
        layout_index = _department_layout_index(payload.get("layoutIndex"))
        sibling_positions = payload.get("siblingPositions", [])
        if not isinstance(sibling_positions, list):
            raise TaskDomainError("部门位置顺序格式错误", code="INVALID_DEPARTMENT_LAYOUT")
        if node_id or category_id or parent_department_id or layout_index is not None or sibling_positions:
            raise TaskDomainError("部门是平级的固定根节点，只能调整根节点顺序", code="DEPARTMENT_ROOT_ONLY")
        with transaction.atomic():
            workspace_obj = get_or_create_workspace(request)
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _clear_task_permission_caches(request)
            allowed = department_tree_permission_levels(request, workspace_obj)
            if department_id not in allowed:
                raise TaskDomainError("无权查看该部门", code="DEPARTMENT_TREE_FORBIDDEN", status=403)
            user_id = request_user_id(request)
            default_order = [row.pk for row in _ordered_departments(selectable_task_departments()) if row.pk in allowed]
            preference, _ = TaskDepartmentTreePreference.objects.get_or_create(
                department_id=department_id, user_id=user_id,
                defaults={
                    "is_hidden": not is_department_member(user_id, department_id),
                    "sort_order": default_order.index(department_id),
                },
            )
            if str(payload.get("layoutVersion", "")) != str(preference.layout_version):
                raise TaskDomainError("个人部门布局已更新，请刷新后重试", code="DEPARTMENT_LAYOUT_CONFLICT", status=409)
            # Allow an old client to clear its obsolete visual nesting only.
            preference.layout_parent_node = None
            preference.layout_parent_category = None
            preference.layout_parent_department_id = None
            preference.layout_index = None
            preference.layout_version += 1
            preference.save(update_fields=["layout_parent_node", "layout_parent_category", "layout_parent_department", "layout_index", "layout_version"])
            updated = [_department_layout_payload(preference)]
        return JsonResponse({**updated[0], "items": updated})
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@require_GET
def department_directory(request):
    try:
        auth_departments, employees, org_revision = _org_snapshot(request, required=True)
        local = _ordered_departments(
            selectable_task_departments()
            .prefetch_related("members")
        )
        return JsonResponse({
            "ok": True,
            "departments": _department_tree(local, employees=employees),
            "authDepartments": build_auth_department_tree(auth_departments),
            "employees": employees,
            "taskDepartments": _department_tree(local, employees=employees),
            "orgRevision": org_revision,
            "directorySource": "dingtalk",
        })
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def departments_collection(request):
    if request.method == "GET":
        try:
            _auth_departments, employees, org_revision = _org_snapshot(request, required=True)
            local = _ordered_departments(
                selectable_task_departments()
                .prefetch_related("members")
            )
            workspace_obj = get_or_create_workspace(request)
            return JsonResponse({
                "ok": True,
                "items": _department_items(local, employees=employees),
                "tree": _department_tree(local, employees=employees),
                "employees": employees,
                "revision": str(workspace_obj.revision),
                "orgRevision": org_revision,
                "directorySource": "dingtalk",
                "readOnly": True,
            })
        except AuthOrgClientError as exc:
            return _org_error(exc)

    return _error(
        "请在设置中的应用部门设置维护应用部门",
        status=405,
        code="DINGTALK_DEPARTMENT_READ_ONLY",
    )


@csrf_exempt
@require_http_methods(["PATCH", "DELETE"])
def department_item(request, department_id: int):
    return _error(
        "请在设置中的应用部门设置维护应用部门",
        status=405,
        code="DINGTALK_DEPARTMENT_READ_ONLY",
    )


def _tag_from_id(tag_id: int, *, for_update: bool = False) -> TaskTag:
    queryset = TaskTag.objects.select_related("parent")
    if for_update:
        # PostgreSQL cannot lock the nullable side of a select_related join.
        queryset = TaskTag.objects.select_for_update()
    try:
        return queryset.prefetch_related("permissions", "parent__permissions").get(pk=tag_id, is_active=True)
    except TaskTag.DoesNotExist:
        raise TaskDomainError("标签不存在或已停用", code="TAG_NOT_FOUND", status=404) from None


def _validate_tag_name(value) -> str:
    name = str(value or "").strip()
    if not name or len(name) > 255:
        raise TaskDomainError("标签名称不能为空且不能超过255个字符", code="INVALID_TAG")
    return name


def _normalize_tag_permissions(raw, *, employees: Iterable[dict], actor_id: str) -> list[dict]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise TaskDomainError("标签管理权限必须是数组", code="INVALID_TAG_PERMISSION")
    employee_names = _canonical_employee_map(employees)
    result: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise TaskDomainError("标签管理权限格式错误", code="INVALID_TAG_PERMISSION")
        scope = str(item.get("scopeType") or item.get("type") or "").strip().lower()
        if scope in {"person", "employee", "user"}:
            scope = TaskTagPermission.SCOPE_EMPLOYEE
        elif scope in {"department", "dept"}:
            scope = TaskTagPermission.SCOPE_DEPARTMENT
        else:
            raise TaskDomainError("标签管理权限范围无效", code="INVALID_TAG_PERMISSION")
        target_id = str(item.get("targetId") or item.get("id") or "").strip()
        if not target_id:
            raise TaskDomainError("标签管理权限缺少目标", code="INVALID_TAG_PERMISSION")
        if len(target_id) > 64:
            raise TaskDomainError("标签管理权限目标ID过长", code="INVALID_TAG_PERMISSION")
        if scope == TaskTagPermission.SCOPE_EMPLOYEE:
            if target_id not in employee_names:
                raise TaskDomainError("标签权限人员不存在、已离职或账号已停用", code="INVALID_TAG_PERMISSION")
            target_name = employee_names[target_id]
        else:
            try:
                department = selectable_task_departments().get(pk=int(target_id))
            except (TaskDepartment.DoesNotExist, TypeError, ValueError):
                raise TaskDomainError("标签权限应用部门不存在或已停用", code="INVALID_TAG_PERMISSION") from None
            target_id = str(department.pk)
            target_name = department.name
        key = (scope, target_id)
        if key in seen:
            continue
        seen.add(key)
        result.append({"scope": scope, "targetId": target_id, "targetName": target_name, "createdBy": actor_id})
    return result


@csrf_exempt
@require_http_methods(["GET", "POST"])
def tags_collection(request):
    if request.method == "GET":
        try:
            _auth_departments, employees, org_revision = _org_snapshot(request, required=True)
            workspace_obj = get_or_create_workspace(request)
            tags = list(
                TaskTag.objects.filter(is_active=True)
                .select_related("parent")
                .prefetch_related("permissions", "parent__permissions")
            )
            include_acl = is_company_admin(request, workspace_obj)
            return JsonResponse({
                "ok": True,
                "items": [
                    _serialize_tag(
                        tag,
                        include_acl=include_acl,
                        can_manage=can_manage_tag(request, tag, workspace_obj),
                    )
                    for tag in tags
                ],
                "tree": _tag_tree(
                    tags,
                    include_acl=include_acl,
                    request=request,
                    workspace=workspace_obj,
                ),
                "employees": employees,
                "revision": str(workspace_obj.revision),
                "orgRevision": org_revision,
            })
        except AuthOrgClientError as exc:
            return _org_error(exc)

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _auth_departments, _employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
        )
        denied = _require_company_admin(request, workspace_obj)
        if denied is not None:
            return denied
        owner_required = _require_workspace_owner(workspace_obj)
        if owner_required is not None:
            return owner_required
        name = _validate_tag_name(payload.get("name"))
        parent_id = _parse_optional_id(payload.get("parentId"), field="父标签ID")
        parent = _tag_from_id(parent_id) if parent_id is not None else None
        validate_tag_parent(None, parent)
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_revision(payload, workspace_obj)
            owner_required = _require_workspace_owner(workspace_obj)
            if owner_required is not None:
                return owner_required
            # Refresh the Auth directory before validating optional ACL rows;
            # a tag created while the request was queued must not grant access
            # to an employee or department that has since been removed.
            _auth_departments, employees, fresh_org_revision = _refresh_directory_mutation(
                request,
                payload,
                org_revision,
                scope_employees=False,
            )
            # Re-read the parent under the workspace lock. The preflight
            # object may have been deactivated or moved while the request was
            # waiting to enter the transaction.
            parent = _tag_from_id(parent_id, for_update=True) if parent_id is not None else None
            validate_tag_parent(None, parent)
            try:
                tag = TaskTag.objects.create(
                    name=name,
                    parent=parent,
                    owner_user_id=workspace_obj.owner_user_id,
                    owner_name=(workspace_obj.owner_name or workspace_obj.owner_user_id),
                    created_by=request_actor_id(request),
                    updated_by=request_actor_id(request),
                )
            except IntegrityError:
                raise TaskDomainError("同级标签名称不能重复", code="TAG_CONFLICT", status=409) from None
            permission_rows = _normalize_tag_permissions(
                payload.get("permissions", payload.get("managers")),
                employees=employees,
                actor_id=request_actor_id(request),
            )
            TaskTagPermission.objects.bulk_create([
                TaskTagPermission(
                    tag=tag,
                    scope_type=row["scope"],
                    target_id=row["targetId"],
                    target_name=row["targetName"],
                    created_by=row["createdBy"],
                )
                for row in permission_rows
            ])
            next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
        tag = _tag_from_id(tag.pk)
        return JsonResponse({
            "ok": True,
            "created": True,
            "item": _serialize_tag(
                tag,
                include_acl=is_company_admin(request, workspace_obj),
                can_manage=can_manage_tag(request, tag, workspace_obj),
            ),
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        }, status=201)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["PATCH", "DELETE"])
def tag_item(request, tag_id: int):
    payload = _body(request)
    if payload is None and request.method == "DELETE" and not request.body.strip():
        payload = {}
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _auth_departments, _employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
        )
        tag = _tag_from_id(tag_id)
        if not can_manage_tag(request, tag, workspace_obj):
            return _error("没有该标签的管理权限", status=403, code="TAG_MANAGE_FORBIDDEN")
        if request.method == "DELETE" or "parentId" in payload:
            if not can_manage_tag_acl(request, tag, workspace_obj):
                return _error("只有公司负责人或任务系统管理员可以调整标签结构", status=403, code="TAG_STRUCTURE_FORBIDDEN")
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_revision(payload, workspace_obj)
            (
                _auth_departments,
                _employees,
                fresh_org_revision,
            ) = _refresh_directory_mutation(
                request,
                payload,
                org_revision,
            )
            tag = _tag_from_id(tag_id, for_update=True)
            if not can_manage_tag(request, tag, workspace_obj):
                return _error("没有该标签的管理权限", status=403, code="TAG_MANAGE_FORBIDDEN")
            if request.method == "DELETE":
                # The parent FK is protected; an inactive child still keeps
                # the edge alive and must be handled before soft-deleting the
                # parent as well.
                if TaskTag.objects.filter(parent=tag).exists():
                    raise TaskDomainError("请先处理下级标签", code="TAG_HAS_CHILDREN", status=409)
                # Detach every task in the same transaction. Keeping a
                # soft-deleted tag attached would leave stale labels in task
                # payloads and could strand task owners behind the inactive
                # tag ACL check on their next edit.
                TaskItem.objects.filter(tag=tag).update(
                    tag=None,
                    version=F("version") + 1,
                    actor_user_id=request_actor_id(request),
                    updated_at=timezone.now(),
                )
                tag.is_active = False
                tag.updated_by = request_actor_id(request)
                tag.save(update_fields=["is_active", "updated_by", "updated_at"])
                next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
                return JsonResponse({
                    "ok": True,
                    "deleted": True,
                    "revision": next_revision,
                    "orgRevision": fresh_org_revision,
                })
            if "name" in payload:
                tag.name = _validate_tag_name(payload.get("name"))
            if "parentId" in payload:
                parent_id = _parse_optional_id(payload.get("parentId"), field="父标签ID")
                parent = _tag_from_id(parent_id) if parent_id is not None else None
                if parent is not None:
                    validate_tag_parent(tag, parent)
                    if not can_manage_tag(request, parent, workspace_obj):
                        raise TaskDomainError("没有目标父标签的管理权限", code="TAG_MANAGE_FORBIDDEN", status=403)
                tag.parent = parent
            tag.updated_by = request_actor_id(request)
            try:
                tag.save()
            except IntegrityError:
                raise TaskDomainError("同级标签名称不能重复", code="TAG_CONFLICT", status=409) from None
            next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
        tag = _tag_from_id(tag.pk)
        return JsonResponse({
            "ok": True,
            "changed": True,
            "item": _serialize_tag(
                tag,
                include_acl=is_company_admin(request, workspace_obj),
                can_manage=can_manage_tag(request, tag, workspace_obj),
            ),
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        })
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["GET", "POST", "PUT"])
def tag_permissions(request, tag_id: int):
    try:
        if request.method == "GET":
            _auth_departments, _employees, org_revision = _org_snapshot(
                request,
                required=True,
            )
            workspace_obj = get_or_create_workspace(request)
            tag = _tag_from_id(tag_id)
            if not can_manage_tag_acl(request, tag, workspace_obj):
                return _error(
                    "只有公司负责人或任务系统管理员可以查看标签权限",
                    status=403,
                    code="TAG_ACL_FORBIDDEN",
                )
            return JsonResponse({
                "ok": True,
                "items": _tag_permissions(tag),
                "managers": _effective_tag_managers(tag),
                "revision": str(workspace_obj.revision),
                "orgRevision": org_revision,
            })
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _auth_departments, employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
            scope_employees=False,
        )
        tag = _tag_from_id(tag_id)
        if not can_manage_tag_acl(request, tag, workspace_obj):
            return _error("只有公司负责人或任务系统管理员可以配置标签权限", status=403, code="TAG_ACL_FORBIDDEN")
        rows = _normalize_tag_permissions(
            payload.get("permissions", payload.get("items", payload.get("managers"))),
            employees=employees,
            actor_id=request_actor_id(request),
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_revision(payload, workspace_obj)
            tag = _tag_from_id(tag_id, for_update=True)
            if not can_manage_tag_acl(request, tag, workspace_obj):
                return _error("只有公司负责人或任务系统管理员可以配置标签权限", status=403, code="TAG_ACL_FORBIDDEN")
            _auth_departments, employees, fresh_org_revision = _refresh_directory_mutation(
                request,
                payload,
                org_revision,
                scope_employees=False,
            )
            rows = _normalize_tag_permissions(
                payload.get("permissions", payload.get("items", payload.get("managers"))),
                employees=employees,
                actor_id=request_actor_id(request),
            )
            TaskTagPermission.objects.filter(tag=tag).delete()
            TaskTagPermission.objects.bulk_create([
                TaskTagPermission(
                    tag=tag,
                    scope_type=row["scope"],
                    target_id=row["targetId"],
                    target_name=row["targetName"],
                    created_by=request_actor_id(request),
                )
                for row in rows
            ])
            tag.updated_by = request_actor_id(request)
            tag.save(update_fields=["updated_by", "updated_at"])
            next_revision = bump_workspace_revision(workspace_obj, actor_id=request_actor_id(request))
        tag = _tag_from_id(tag.pk)
        return JsonResponse({
            "ok": True,
            "changed": True,
            "item": _serialize_tag(
                tag,
                include_acl=is_company_admin(request, workspace_obj),
                can_manage=can_manage_tag(request, tag, workspace_obj),
            ),
            "permissions": _tag_permissions(tag),
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        })
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


def _validate_category_name(value) -> str:
    name = str(value or "").strip()
    if not name:
        raise TaskDomainError(
            "标签名称不能为空",
            code="INVALID_CATEGORY",
        )
    return name


def _validate_category_sort_order(value) -> int:
    if isinstance(value, bool):
        raise TaskDomainError("标签排序值格式错误", code="INVALID_CATEGORY")
    if isinstance(value, float) and not value.is_integer():
        raise TaskDomainError("标签排序值格式错误", code="INVALID_CATEGORY")
    if isinstance(value, str) and not re.fullmatch(r"[+]?\d+", value.strip()):
        raise TaskDomainError("标签排序值格式错误", code="INVALID_CATEGORY")
    try:
        sort_order = int(value or 0)
    except (TypeError, ValueError):
        raise TaskDomainError("标签排序值格式错误", code="INVALID_CATEGORY") from None
    if sort_order < 0 or sort_order > 2_147_483_647:
        raise TaskDomainError("标签排序值超出有效范围", code="INVALID_CATEGORY")
    return sort_order


def _category_copy_includes_descendants(payload: dict) -> bool:
    raw_mode, has_mode = _payload_value(payload, "copyMode", "copy_mode")
    mode_value = None
    if has_mode:
        normalized_mode = str(raw_mode or "").strip().lower().replace("_", "-")
        if normalized_mode in {"current", "current-only", "single"}:
            mode_value = False
        elif normalized_mode in {"subtree", "with-descendants", "descendants"}:
            mode_value = True
        else:
            raise TaskDomainError(
                "标签复制方式必须是仅复制当前标签或复制全部下级",
                code="INVALID_CATEGORY_COPY_MODE",
            )

    raw_include, has_include = _payload_value(
        payload,
        "includeDescendants",
        "include_descendants",
    )
    include_value = None
    if has_include:
        if not isinstance(raw_include, bool):
            raise TaskDomainError(
                "是否复制标签下级必须是布尔值",
                code="INVALID_REQUEST",
            )
        include_value = raw_include
    if mode_value is not None and include_value is not None and mode_value != include_value:
        raise TaskDomainError(
            "标签复制方式与是否复制下级不一致",
            code="INVALID_CATEGORY_COPY_MODE",
        )
    if mode_value is not None:
        return mode_value
    if include_value is not None:
        return include_value
    return False


def _locked_active_category_subtree(
    root: TaskCategory,
) -> tuple[list[TaskCategory], dict[int, int]]:
    """Lock one active category subtree in stable topological order."""
    rows = [root]
    depth_by_id = {int(root.pk): 1}
    seen = {int(root.pk)}
    frontier = [int(root.pk)]
    while frontier:
        remaining = MAX_CATEGORY_COPY_COUNT - len(rows)
        children = list(
            TaskCategory.objects.select_for_update()
            .filter(parent_id__in=frontier, is_active=True)
            .order_by("parent_id", "sort_order", "id")[:remaining + 1]
        )
        if len(children) > remaining:
            raise TaskDomainError(
                f"一次最多复制 {MAX_CATEGORY_COPY_COUNT} 个标签",
                code="CATEGORY_COPY_LIMIT_EXCEEDED",
            )
        frontier = []
        for child in children:
            child_id = int(child.pk)
            parent_id = int(child.parent_id or 0)
            if child_id in seen or parent_id not in depth_by_id:
                raise TaskDomainError(
                    "标签层级存在循环或断裂",
                    code="CATEGORY_CYCLE",
                )
            depth = depth_by_id[parent_id] + 1
            if depth > MAX_CATEGORY_DEPTH:
                raise TaskDomainError(
                    f"标签层级不能超过 {MAX_CATEGORY_DEPTH} 层",
                    code="CATEGORY_DEPTH_EXCEEDED",
                )
            seen.add(child_id)
            depth_by_id[child_id] = depth
            rows.append(child)
            frontier.append(child_id)
    return rows, depth_by_id


def _locked_category_task_node_forest(
    category_ids: set[int],
) -> tuple[list[TaskTreeNode], dict[int, int]]:
    """Lock task occurrences rooted directly in the supplied categories."""
    roots = list(
        TaskTreeNode.objects.select_for_update()
        .select_related("task")
        .prefetch_related("task__recipients")
        .filter(
            category_id__in=category_ids,
            parent_node__isnull=True,
            is_deleted=False,
            task__is_deleted=False,
        )
        .order_by("category_id", "sort_order", "id")[:MAX_TASK_NODE_COPY_COUNT + 1]
    )
    if len(roots) > MAX_TASK_NODE_COPY_COUNT:
        raise TaskDomainError(
            f"一次最多复制 {MAX_TASK_NODE_COPY_COUNT} 个任务节点",
            code="TASK_NODE_COPY_LIMIT_EXCEEDED",
        )

    rows = list(roots)
    seen = {int(node.pk) for node in roots}
    depth_by_id = {int(node.pk): 1 for node in roots}
    owner_category_by_id = {
        int(node.pk): int(node.category_id or 0)
        for node in roots
    }
    frontier = [int(node.pk) for node in roots]
    while frontier:
        remaining = MAX_TASK_NODE_COPY_COUNT - len(rows)
        children = list(
            TaskTreeNode.objects.select_for_update()
            .select_related("task")
            .prefetch_related("task__recipients")
            .filter(
                parent_node_id__in=frontier,
                is_deleted=False,
                task__is_deleted=False,
            )
            .order_by("parent_node_id", "sort_order", "id")[:remaining + 1]
        )
        if len(children) > remaining:
            raise TaskDomainError(
                f"一次最多复制 {MAX_TASK_NODE_COPY_COUNT} 个任务节点",
                code="TASK_NODE_COPY_LIMIT_EXCEEDED",
            )
        frontier = []
        for child in children:
            child_id = int(child.pk)
            parent_id = int(child.parent_node_id or 0)
            owner_category_id = owner_category_by_id.get(parent_id)
            if child_id in seen or owner_category_id is None:
                raise TaskDomainError(
                    "任务节点层级存在循环或断裂",
                    code="TASK_NODE_CYCLE",
                )
            if int(child.category_id or 0) != owner_category_id:
                raise TaskDomainError(
                    "来源任务子树的标签归属不一致",
                    code="TASK_CATEGORY_MISMATCH",
                )
            depth = depth_by_id[parent_id] + 1
            if depth > MAX_TASK_DEPTH:
                raise TaskDomainError(
                    f"任务层级不能超过 {MAX_TASK_DEPTH} 层",
                    code="TASK_DEPTH_EXCEEDED",
                )
            seen.add(child_id)
            depth_by_id[child_id] = depth
            owner_category_by_id[child_id] = owner_category_id
            rows.append(child)
            frontier.append(child_id)
    return rows, owner_category_by_id


def _category_copy_name(
    source_name: str,
    *,
    parent: TaskCategory | None,
    parent_node: TaskTreeNode | None = None,
    namespace: tuple[str, int | None, str],
) -> str:
    sibling_names = TaskCategory.objects.select_for_update().filter(
        parent=parent,
        parent_node=parent_node,
        is_active=True,
    )
    if parent is None and parent_node is None:
        sibling_names = sibling_names.filter(
            tree_scope=namespace[0],
            tree_department_id=namespace[1],
            tree_user_id=namespace[2],
            tree_view_id=namespace[3],
        )
    existing = set(sibling_names.values_list("name", flat=True))
    copy_index = 1
    while copy_index <= len(existing) + 1:
        suffix = "（副本）" if copy_index == 1 else f"（副本{copy_index}）"
        candidate = f"{source_name}{suffix}"
        if candidate not in existing:
            return candidate
        copy_index += 1
    raise TaskDomainError("无法生成标签副本名称", code="CATEGORY_CONFLICT", status=409)


def _locked_category_parent_depth(
    parent: TaskCategory | None,
    namespace: tuple[str, int | None, str],
) -> int:
    depth = 0
    seen: set[int] = set()
    current = parent
    while current is not None:
        current_id = int(current.pk)
        if current_id in seen:
            raise TaskDomainError("标签层级存在循环", code="CATEGORY_CYCLE")
        if category_tree_namespace(current) != namespace:
            raise TaskDomainError(
                "目标标签层级包含其他任务树的标签",
                code="TREE_SCOPE_MISMATCH",
            )
        seen.add(current_id)
        depth += 1
        if depth > MAX_CATEGORY_DEPTH:
            raise TaskDomainError(
                f"标签层级不能超过 {MAX_CATEGORY_DEPTH} 层",
                code="CATEGORY_DEPTH_EXCEEDED",
            )
        current = (
            _category_from_id(int(current.parent_id), for_update=True)
            if current.parent_id is not None
            else None
        )
    return depth


def _resolve_category_destination(
    payload: dict,
    request,
    workspace,
    *,
    placement: str,
    fallback_namespace: tuple[str, int | None, str],
    source: TaskCategory | None = None,
) -> tuple[
    tuple[str, int | None, str],
    TaskCategory | None,
    TaskTreeNode | None,
    str | None,
    int | None,
]:
    parent = None
    parent_node = None
    anchor_kind = None
    anchor_id = None
    if placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}:
        anchor_kind, anchor = _task_node_relative_anchor(
            payload,
            request,
            workspace,
            source_category_id=int(source.pk) if source is not None else None,
        )
        anchor_id = int(anchor.pk)
        if anchor_kind == "node":
            if anchor.parent_node_id is not None:
                parent_node = anchor.parent_node
            elif anchor.category_id is not None:
                parent = anchor.category
            namespace = task_node_tree_namespace(anchor)
        else:
            parent = anchor.parent
            parent_node = anchor.parent_node
            namespace = category_tree_namespace(anchor)
        if namespace is None:
            raise TaskDomainError(
                "排序锚点的任务树归属无效",
                code="INVALID_TREE_SCOPE",
            )
        _assert_requested_tree_namespace(payload, namespace)
        validate_category_parent(source, parent, parent_node)
        return namespace, parent, parent_node, anchor_kind, anchor_id

    target_type = str(payload.get("targetType") or "").strip().lower()
    if target_type in {"task", "node", "tasknode"}:
        raw_parent_node_id, parent_node_present = _payload_value(
            payload,
            "targetNodeId",
            "target_node_id",
            "targetId",
            "parentNodeId",
            "parent_node_id",
        )
    else:
        raw_parent_node_id, parent_node_present = _payload_value(
            payload,
            "parentNodeId",
            "parent_node_id",
        )
    parent_node_id = (
        _parse_optional_id(raw_parent_node_id, field="父任务节点ID")
        if parent_node_present
        else None
    )
    if parent_node_id is not None:
        parent_node = _task_node_by_id(parent_node_id)

    if target_type in {"category", "classification"}:
        raw_parent_id, parent_present = _payload_value(
            payload,
            "targetCategoryId",
            "target_category_id",
            "targetId",
            "parentId",
            "parent_id",
        )
    else:
        raw_parent_id, parent_present = _payload_value(
            payload,
            "parentId",
            "parent_id",
            "parentCategoryId",
            "parent_category_id",
            "targetCategoryId",
            "target_category_id",
        )
    parent_id = (
        _parse_optional_id(raw_parent_id, field="父标签节点ID")
        if parent_present
        else None
    )
    if parent_id is not None:
        parent = _category_from_id(parent_id, for_update=True)
    if parent is not None and parent_node is not None:
        raise TaskDomainError("标签节点只能有一个上级", code="INVALID_CATEGORY_PARENT")

    validate_category_parent(source, parent, parent_node)
    if parent is not None:
        namespace = category_tree_namespace(parent)
    elif parent_node is not None:
        namespace = task_node_tree_namespace(parent_node)
    else:
        namespace = _root_tree_namespace(
            payload,
            request,
            workspace,
            fallback=fallback_namespace,
            for_update=True,
        )
    if namespace is None:
        raise TaskDomainError("目标任务树归属无效", code="INVALID_TREE_SCOPE")
    _assert_requested_tree_namespace(payload, namespace)
    return namespace, parent, parent_node, None, None


def _resolve_category_copy_destination(
    payload: dict,
    request,
    workspace,
    *,
    placement: str,
    fallback_namespace: tuple[str, int | None, str],
) -> tuple[
    tuple[str, int | None, str],
    TaskCategory | None,
    TaskTreeNode | None,
    str | None,
    int | None,
]:
    return _resolve_category_destination(
        payload,
        request,
        workspace,
        placement=placement,
        fallback_namespace=fallback_namespace,
    )


@csrf_exempt
@require_http_methods(["GET", "POST"])
def categories_collection(request):
    if request.method == "GET":
        try:
            auth_departments, employees, org_revision = _org_snapshot(request, required=True)
            workspace_obj = get_or_create_workspace(request)
            all_categories = list(
                TaskCategory.objects.filter(is_active=True)
                .select_related(
                    "parent", "parent_node", "parent_node__task", "tree_department",
                )
            )
            visible_categories = [
                category
                for category in all_categories
                if can_view_category(request, category, workspace_obj)
            ]
            local_departments = _ordered_departments(
                selectable_task_departments()
                .prefetch_related("members")
            )
            return JsonResponse({
                "ok": True,
                "items": [
                    _serialize_category(category, request, workspace_obj)
                    for category in visible_categories
                ],
                "tree": _category_tree(visible_categories, request, workspace_obj),
                "departments": _department_tree(local_departments, employees=employees),
                "departmentItems": _department_items(local_departments, employees=employees),
                "employees": employees,
                "authDepartments": build_auth_department_tree(auth_departments),
                "revision": str(workspace_obj.revision),
                "orgRevision": org_revision,
            })
        except TaskDomainError as exc:
            return _domain_error(exc)
        except AuthOrgClientError as exc:
            return _org_error(exc)

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _auth_departments, employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
        )
        placement = _move_placement(payload)
        name = _validate_category_name(payload.get("name") or payload.get("title"))
        target_type = str(payload.get("targetType") or "").strip().lower()
        parent_id = _parse_optional_id(payload.get("parentId"), field="父标签ID")
        raw_parent_node_id = (
            payload.get("targetNodeId", payload.get("targetId"))
            if target_type in {"task", "node", "tasknode"}
            else payload.get("parentNodeId", payload.get("parent_node_id"))
        )
        parent_node_id = _parse_optional_id(
            raw_parent_node_id,
            field="父任务节点ID",
        )
        if parent_id is not None and parent_node_id is not None:
            raise TaskDomainError("标签节点只能有一个上级", code="INVALID_CATEGORY_PARENT")
        has_explicit_sort_order = "sortOrder" in payload
        explicit_sort_order = (
            _validate_category_sort_order(payload.get("sortOrder"))
            if has_explicit_sort_order
            else None
        )
        parent = _category_from_id(parent_id) if parent_id is not None else None
        parent_node = (
            _task_node_by_id(parent_node_id, for_update=False)
            if parent_node_id is not None
            else None
        )
        validate_category_parent(None, parent, parent_node)
        resolved_tree_namespace = _resolve_new_category_tree_namespace(
            payload,
            request,
            workspace_obj,
            parent=parent,
            parent_node=parent_node,
        )
        if parent is not None and not can_manage_category(request, parent, workspace_obj):
            return _error(
                "当前视图不允许在该标签下新增内容",
                status=403,
                code="CATEGORY_MANAGE_FORBIDDEN",
            )
        if parent_node is not None and not can_create_task_node(
            request,
            namespace=resolved_tree_namespace,
            parent_node=parent_node,
            workspace=workspace_obj,
        ):
            return _error(
                "当前视图不允许在该任务下新增内容",
                status=403,
                code="CATEGORY_MANAGE_FORBIDDEN",
            )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_revision(payload, workspace_obj)
            _auth_departments, _employees, fresh_org_revision = _refresh_directory_mutation(
                request,
                payload,
                org_revision,
            )
            (
                resolved_tree_namespace,
                parent,
                parent_node,
                anchor_kind,
                anchor_id,
            ) = _resolve_category_destination(
                payload,
                request,
                workspace_obj,
                placement=placement,
                fallback_namespace=resolved_tree_namespace,
            )
            if parent is not None and not can_manage_category(request, parent, workspace_obj):
                return _error(
                    "当前视图不允许在该标签下新增内容",
                    status=403,
                    code="CATEGORY_MANAGE_FORBIDDEN",
                )
            if parent_node is not None and not can_create_task_node(
                request,
                namespace=resolved_tree_namespace,
                parent_node=parent_node,
                workspace=workspace_obj,
            ):
                return _error(
                    "当前视图不允许在该任务下新增内容",
                    status=403,
                    code="CATEGORY_MANAGE_FORBIDDEN",
                )
            destination_container = _category_destination_container(
                resolved_tree_namespace,
                parent,
                parent_node,
            )
            category_sort_order = (
                explicit_sort_order
                if has_explicit_sort_order
                else _next_task_node_sort_order(destination_container)
            )
            try:
                category = TaskCategory.objects.create(
                    name=name,
                    parent=parent,
                    parent_node=parent_node,
                    tree_scope=resolved_tree_namespace[0],
                    tree_department_id=resolved_tree_namespace[1],
                    tree_user_id=resolved_tree_namespace[2],
                    tree_view_id=resolved_tree_namespace[3],
                    sort_order=category_sort_order,
                    created_by=request_actor_id(request),
                    updated_by=request_actor_id(request),
                )
            except IntegrityError:
                raise TaskDomainError(
                    "同级标签名称不能重复",
                    code="CATEGORY_CONFLICT",
                    status=409,
                ) from None
            if placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}:
                _place_task_node_member(
                    category_node=category,
                    old_container=destination_container,
                    destination_container=destination_container,
                    placement=placement,
                    anchor_kind=anchor_kind,
                    anchor_id=anchor_id,
                    actor_id=request_actor_id(request),
                )
            elif has_explicit_sort_order:
                _place_task_node_member(
                    category_node=category,
                    old_container=None,
                    destination_container=destination_container,
                    placement=MOVE_PLACEMENT_INSIDE,
                    requested_sort_order=explicit_sort_order,
                    actor_id=request_actor_id(request),
                )
            created_snapshot = _category_history_snapshot(int(category.pk))
            record_history(
                request,
                target_type=TaskHistoryLog.TARGET_CATEGORY,
                target_id=category.pk,
                target_name=category.name,
                action="created",
                action_label="新建标签",
                summary=history_summary(f"新建标签「{category.name}」"),
                details={"after": created_snapshot},
            )
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=request_actor_id(request),
            )
        category = _category_from_id(category.pk)
        return JsonResponse({
            "ok": True,
            "created": True,
            "item": _serialize_category(category, request, workspace_obj),
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        }, status=201)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["POST"])
def category_convert_to_task(request, category_id: int):
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    if not request_user_id(request):
        return _error("当前会话没有有效用户", status=401, code="UNAUTHORIZED")

    try:
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _auth_departments, _employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
        )
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(
                pk=workspace_obj.pk
            )
            _lock_revision(payload, workspace_obj)
            _auth_departments, employees, fresh_org_revision = _refresh_directory_mutation(
                request,
                payload,
                org_revision,
            )

            category = _category_from_id(category_id, for_update=True)
            namespace = category_tree_namespace(category)
            if namespace is None:
                raise TaskDomainError(
                    "标签节点的任务树归属无效",
                    code="INVALID_TREE_SCOPE",
                )
            if not can_manage_category(request, category, workspace_obj):
                raise TaskDomainError(
                    "没有将该文本转为任务的权限",
                    code="CATEGORY_CONVERT_FORBIDDEN",
                    status=403,
                )
            parent_text = (
                _category_from_id(int(category.parent_id), for_update=True)
                if category.parent_id is not None
                else None
            )
            parent_node = (
                _task_node_by_id(int(category.parent_node_id))
                if category.parent_node_id is not None
                else None
            )
            parent_category = parent_text or (
                parent_node.category if parent_node is not None else None
            )
            if (
                (parent_text is not None and category_tree_namespace(parent_text) != namespace)
                or (parent_node is not None and task_node_tree_namespace(parent_node) != namespace)
            ):
                raise TaskDomainError(
                    "标签节点和上级不属于同一棵任务树",
                    code="TREE_SCOPE_MISMATCH",
                )
            if not can_create_task_node(
                request,
                namespace=namespace,
                category=parent_category,
                parent_node=parent_node,
                workspace=workspace_obj,
            ):
                raise TaskDomainError(
                    "没有在该位置创建任务的权限",
                    code="TASK_NODE_CREATE_FORBIDDEN",
                    status=403,
                )

            origin_department = _authorize_tree_root(
                request,
                namespace,
                workspace_obj,
                for_update=True,
            )
            actor_id = request_actor_id(request)
            user_id = request_user_id(request)
            assignees = normalize_assignees(
                _default_task_assignee_ids(request, namespace[0]), employees=employees,
            )
            recipients = normalize_recipients(
                [{"type": "employee", "id": user_id}],
                employees=employees,
                origin_scope=namespace[0],
                origin_department=origin_department,
            )
            primary_assignee = assignees[0] if assignees else None
            creation_date = timezone.localdate()
            category_before = _category_history_snapshot(int(category.pk))
            direct_members = _task_node_container_members(
                ("category", int(category.pk)),
                for_update=True,
            )
            direct_categories = [
                row for kind, row in direct_members if kind == "category"
            ]
            direct_nodes = [row for kind, row in direct_members if kind == "node"]
            direct_category_before = {
                int(child.pk): _category_history_snapshot(int(child.pk))
                for child in direct_categories
            }
            direct_node_before = {
                int(node.pk): _task_node_history_snapshot(int(node.pk))
                for node in direct_nodes
            }

            task = TaskItem.objects.create(
                content=normalize_content(category.name),
                personal_work_owner_id=_personal_work_creation_owner(namespace),
                detail_html="",
                detail_text="",
                parent=None,
                tag=None,
                category=None,
                origin_scope=namespace[0],
                origin_department=origin_department,
                # Structural placement belongs to TaskTreeNode. Keep only the
                # neutral legacy sentinel until the deprecated columns are removed.
                tree_scope=TaskItem.ORIGIN_COMPANY,
                tree_department=None,
                tree_user_id="",
                sort_order=0,
                assignee_user_id=primary_assignee["id"] if primary_assignee else "",
                assignee_user_name=primary_assignee["name"] if primary_assignee else "",
                start_date=creation_date,
                estimated_completion_date=None,
                completion_confirmation_required=False,
                **_default_task_initiator(request, namespace),
                created_by_user_id=user_id,
                created_by_name=request_user_name(request),
                actor_user_id=actor_id,
            )
            _create_task_process_record(
                task,
                request,
                action=TaskProcessRecord.ACTION_CREATED,
                from_stage=task.workflow_stage,
                to_stage=task.workflow_stage,
            )
            node = TaskTreeNode.objects.create(
                task=task,
                parent_node=parent_node,
                category=parent_category,
                tree_scope=namespace[0],
                tree_department_id=namespace[1],
                tree_user_id=namespace[2],
                tree_view_id=namespace[3],
                sort_order=category.sort_order,
                created_by=actor_id,
                updated_by=actor_id,
            )
            TaskRecipient.objects.bulk_create([
                TaskRecipient(
                    task=task,
                    recipient_type=item["type"],
                    department=item["department"],
                    target_id=item["id"],
                    target_name=item["name"],
                )
                for item in recipients
            ])
            _replace_task_assignees(task, assignees, request=request, newly_created=True)

            for child_category in direct_categories:
                child_category.parent = None
                child_category.parent_node = node
                child_category.updated_by = actor_id
                child_category.save(update_fields=[
                    "parent",
                    "parent_node",
                    "updated_by",
                    "updated_at",
                ])

            for child_node in direct_nodes:
                child_node.parent_node = node
                child_node.category = parent_category
                child_node.version = int(child_node.version or 0) + 1
                child_node.updated_by = actor_id
                child_node.save(update_fields=[
                    "parent_node",
                    "category",
                    "version",
                    "updated_by",
                    "updated_at",
                ])
                _sync_task_node_subtree_location(
                    child_node,
                    namespace,
                    parent_category,
                    actor_id=actor_id,
                )

            category.is_active = False
            category.updated_by = actor_id
            category.save(update_fields=["is_active", "updated_by", "updated_at"])
            task_snapshot = _task_history_snapshot(task)
            record_history(
                request,
                target_type=TaskHistoryLog.TARGET_TASK,
                target_id=task.pk,
                target_name=task.content,
                node_id=node.pk,
                action="created_from_category",
                action_label="文本转为任务",
                summary=history_summary(f"将文本「{category.name}」转为任务"),
                details={
                    "sourceCategoryId": str(category.pk),
                    "after": _compact_task_history_snapshot(task_snapshot),
                    "location": _task_node_history_snapshot(int(node.pk)),
                },
            )
            record_history(
                request,
                target_type=TaskHistoryLog.TARGET_CATEGORY,
                target_id=category.pk,
                target_name=category.name,
                action="converted_to_task",
                action_label="转为任务",
                summary=history_summary(f"将文本「{category.name}」转为任务"),
                details={
                    "taskId": str(task.pk),
                    "nodeId": str(node.pk),
                    "before": category_before,
                    "after": _category_history_snapshot(int(category.pk)),
                },
            )
            record_histories(request, [
                *[
                    {
                        "target_type": TaskHistoryLog.TARGET_CATEGORY,
                        "target_id": child_category.pk,
                        "target_name": child_category.name,
                        "action": "reparented_from_category_conversion",
                        "action_label": "文本转为任务",
                        "summary": (
                            f"文本「{category.name}」转为任务后，"
                            f"原直属文本「{child_category.name}」改挂到新任务下"
                        ),
                        "details": {
                            "convertedTaskId": str(task.pk),
                            "convertedNodeId": str(node.pk),
                            "before": direct_category_before[int(child_category.pk)],
                            "after": _category_history_snapshot(int(child_category.pk)),
                        },
                    }
                    for child_category in direct_categories
                ],
                *[
                    {
                        "target_type": TaskHistoryLog.TARGET_TASK,
                        "target_id": child_node.task_id,
                        "target_name": child_node.task.content,
                        "node_id": child_node.pk,
                        "action": "node_reparented_from_category_conversion",
                        "action_label": "文本转为任务",
                        "summary": f"文本「{category.name}」转为任务后，原直属任务改为其子任务",
                        "details": {
                            "convertedTaskId": str(task.pk),
                            "before": direct_node_before[int(child_node.pk)],
                            "after": _task_node_history_snapshot(int(child_node.pk)),
                        },
                    }
                    for child_node in direct_nodes
                ],
            ])
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=actor_id,
            )

        task = _task_queryset().get(pk=task.pk)
        node = _task_node_by_id(node.pk, for_update=False)
        item = _serialize_task(
            task,
            request,
            workspace_obj,
            include_details=True,
            include_legacy_structure=False,
        )
        return JsonResponse({
            "ok": True,
            "created": True,
            "converted": True,
            "sourceCategoryId": str(category_id),
            "item": item,
            "task": item,
            "node": _serialize_task_node(node, request, workspace_obj),
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        }, status=201)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    except IntegrityError:
        return _error(
            "文本转为任务时发生数据冲突，请刷新后重试",
            status=409,
            code="CATEGORY_CONVERT_CONFLICT",
        )


@csrf_exempt
@require_http_methods(["POST"])
def category_copy(request, category_id: int):
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    if not request_user_id(request):
        return _error("当前会话没有有效用户", status=401, code="UNAUTHORIZED")
    try:
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _auth_departments, _employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
        )
        include_descendants = _category_copy_includes_descendants(payload)
        placement = _move_placement(payload)
        requested_sort_order = _requested_task_node_sort_order(payload)
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(
                pk=workspace_obj.pk
            )
            _lock_revision(payload, workspace_obj)
            _auth_departments, _employees, fresh_org_revision = _refresh_directory_mutation(
                request,
                payload,
                org_revision,
            )

            source = _category_from_id(category_id, for_update=True)
            source_namespace = category_tree_namespace(source)
            if source_namespace is None:
                raise TaskDomainError(
                    "来源标签的任务树归属无效",
                    code="INVALID_TREE_SCOPE",
                )
            raw_source_tree_key, has_source_tree_key = _payload_value(
                payload,
                "sourceTreeKey",
                "source_tree_key",
            )
            if (
                not has_source_tree_key
                or not isinstance(raw_source_tree_key, str)
                or not raw_source_tree_key.strip()
            ):
                raise TaskDomainError(
                    "缺少来源任务树标识，请刷新后重试",
                    code="CATEGORY_SOURCE_TREE_REQUIRED",
                    status=409,
                )
            if raw_source_tree_key.strip() != _task_node_tree_key(source_namespace):
                raise TaskDomainError(
                    "来源标签的任务树已发生变化，请刷新后重试",
                    code="CATEGORY_SOURCE_TREE_CONFLICT",
                    status=409,
                )
            if not can_view_category(request, source, workspace_obj):
                raise TaskDomainError(
                    "无权查看来源标签",
                    code="CATEGORY_FORBIDDEN",
                    status=403,
                )
            if not can_manage_category(request, source, workspace_obj):
                raise TaskDomainError(
                    "当前视图不允许复制来源标签",
                    code="CATEGORY_COPY_FORBIDDEN",
                    status=403,
                )

            source_members = (
                _locked_active_mixed_subtree("category", source)
                if include_descendants
                else [("category", source, None)]
            )
            for kind, source_row, _parent_ref in source_members:
                row_namespace = (
                    category_tree_namespace(source_row)
                    if kind == "category"
                    else task_node_tree_namespace(source_row)
                )
                if row_namespace != source_namespace:
                    raise TaskDomainError(
                        "来源文本子树包含其他任务树的节点",
                        code="TREE_SCOPE_MISMATCH",
                    )
                allowed = (
                    can_view_category(request, source_row, workspace_obj)
                    if kind == "category"
                    else can_view_task_node(request, source_row, workspace_obj)
                )
                if not allowed:
                    raise TaskDomainError(
                        "无权查看来源标签节点或其全部下级",
                        code="CATEGORY_SUBTREE_FORBIDDEN",
                        status=403,
                    )

            (
                destination_namespace,
                destination_parent,
                destination_parent_node,
                anchor_kind,
                anchor_id,
            ) = _resolve_category_copy_destination(
                payload,
                request,
                workspace_obj,
                placement=placement,
                fallback_namespace=source_namespace,
            )
            _require_selectable_department_namespace(destination_namespace)
            if destination_parent is not None:
                allowed = can_manage_category(
                    request,
                    destination_parent,
                    workspace_obj,
                )
            elif destination_parent_node is not None:
                allowed = can_create_task_node(
                    request,
                    namespace=destination_namespace,
                    parent_node=destination_parent_node,
                    workspace=workspace_obj,
                )
            else:
                _authorize_tree_root(
                    request,
                    destination_namespace,
                    workspace_obj,
                    for_update=True,
                )
                allowed = True
            if not allowed:
                raise TaskDomainError(
                    "当前视图不允许在目标标签下新增内容",
                    code="CATEGORY_CREATE_FORBIDDEN",
                    status=403,
                )

            validate_category_copy_parent(
                source,
                destination_parent,
                destination_parent_node,
                destination_namespace=destination_namespace,
                include_descendants=include_descendants,
                max_depth=MAX_CATEGORY_DEPTH,
            )

            destination_container = _category_destination_container(
                destination_namespace,
                destination_parent,
                destination_parent_node,
            )
            root_sort_order = _next_task_node_sort_order(destination_container)
            root_name = _category_copy_name(
                source.name,
                parent=destination_parent,
                parent_node=destination_parent_node,
                namespace=destination_namespace,
            )
            actor_id = request_actor_id(request)
            copied_root = TaskCategory.objects.create(
                name=root_name,
                parent=destination_parent,
                parent_node=destination_parent_node,
                tree_scope=destination_namespace[0],
                tree_department_id=destination_namespace[1],
                tree_user_id=destination_namespace[2],
                tree_view_id=destination_namespace[3],
                sort_order=root_sort_order,
                created_by=actor_id,
                updated_by=actor_id,
            )
            copies_by_ref, created_category_ids, created_node_ids = (
                _copy_mixed_subtree_descendants(
                    source_members,
                    source_root_ref=("category", int(source.pk)),
                    copied_root=copied_root,
                    destination_namespace=destination_namespace,
                    actor_id=actor_id,
                )
            )
            source_categories = [
                row
                for kind, row, _parent_ref in source_members
                if kind == "category"
            ]
            source_nodes = [
                row for kind, row, _parent_ref in source_members if kind == "node"
            ]
            copies_by_source_category_id = {
                int(source_category.pk): copies_by_ref[("category", int(source_category.pk))]
                for source_category in source_categories
            }
            copies_by_source_node_id = {
                int(source_node.pk): copies_by_ref[("node", int(source_node.pk))]
                for source_node in source_nodes
            }
            if (
                placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}
                or requested_sort_order is not None
            ):
                _place_task_node_member(
                    category_node=copied_root,
                    old_container=None,
                    destination_container=destination_container,
                    placement=placement,
                    anchor_kind=anchor_kind,
                    anchor_id=anchor_id,
                    requested_sort_order=requested_sort_order,
                    actor_id=actor_id,
                )
            source_snapshot = _category_history_snapshot(int(source.pk))
            copied_snapshot = _category_history_snapshot(int(copied_root.pk))
            copy_details = {
                "sourceCategoryId": str(source.pk),
                "copiedCategoryId": str(copied_root.pk),
                "createdCategoryIds": [str(value) for value in created_category_ids],
                "createdNodeIds": [str(value) for value in created_node_ids],
                "includeDescendants": include_descendants,
            }
            undo_history = record_history(
                request,
                target_type=TaskHistoryLog.TARGET_CATEGORY,
                target_id=source.pk,
                target_name=source.name,
                action="copied",
                action_label="复制标签",
                summary=history_summary(
                    f"复制标签「{source.name}」",
                    lines=(
                        f"生成 {len(created_category_ids)} 个标签、{len(created_node_ids)} 个任务节点",
                    ),
                ),
                details={
                    **copy_details,
                    "source": source_snapshot,
                    "undo": _undo_marker(
                        workspace_obj,
                        "category_copied",
                    ),
                },
            )
            record_history(
                request,
                target_type=TaskHistoryLog.TARGET_CATEGORY,
                target_id=copied_root.pk,
                target_name=copied_root.name,
                action="created_from_copy",
                action_label="复制生成标签",
                summary=history_summary(
                    f"由标签「{source.name}」复制生成「{copied_root.name}」"
                ),
                details={**copy_details, "after": copied_snapshot},
            )
            copy_history_entries = []
            for source_category in source_categories[1:]:
                copied_category = copies_by_source_category_id[int(source_category.pk)]
                copy_history_entries.append({
                    "target_type": TaskHistoryLog.TARGET_CATEGORY,
                    "target_id": copied_category.pk,
                    "target_name": copied_category.name,
                    "action": "created_from_copy",
                    "action_label": "随子树复制生成标签",
                    "summary": history_summary(
                        f"随标签子树复制生成标签「{copied_category.name}」",
                        lines=(f"来源标签：{source_category.name}",),
                    ),
                    "details": {
                        "sourceCategoryId": str(source_category.pk),
                        "copiedCategoryId": str(copied_category.pk),
                        "sourceRootCategoryId": str(source.pk),
                        "copiedRootCategoryId": str(copied_root.pk),
                    },
                })
            for source_node in source_nodes:
                copied_node = copies_by_source_node_id[int(source_node.pk)]
                copy_history_entries.append({
                    "target_type": TaskHistoryLog.TARGET_TASK,
                    "target_id": source_node.task_id,
                    "target_name": source_node.task.content,
                    "node_id": copied_node.pk,
                    "action": "node_created_from_category_copy",
                    "action_label": "随标签复制生成",
                    "summary": history_summary(
                        f"随标签复制生成任务位置「{source_node.task.content}」",
                        lines=(f"来源任务节点：{source_node.pk}",),
                    ),
                    "details": {
                        "sourceNodeId": str(source_node.pk),
                        "copiedNodeId": str(copied_node.pk),
                        "sourceRootCategoryId": str(source.pk),
                        "copiedRootCategoryId": str(copied_root.pk),
                    },
                })
            record_histories(request, copy_history_entries)
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=actor_id,
            )

        copied_root = _category_from_id(copied_root.pk)
        return JsonResponse({
            "ok": True,
            "created": True,
            "item": _serialize_category(copied_root, request, workspace_obj),
            "createdCategoryCount": len(created_category_ids),
            "createdCategoryIds": [
                str(created_id)
                for created_id in created_category_ids
            ],
            "createdNodeCount": len(created_node_ids),
            "createdNodeIds": [
                str(created_id)
                for created_id in created_node_ids
            ],
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
            "undo": _undo_response(
                undo_history,
                "撤销复制标签",
                next_revision,
            ),
        }, status=201)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except IntegrityError:
        return _error(
            "标签复制冲突，请刷新后重试",
            status=409,
            code="CATEGORY_COPY_CONFLICT",
        )
    except AuthOrgClientError as exc:
        return _org_error(exc)


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
def category_item(request, category_id: int):
    if request.method == "GET":
        try:
            _auth_departments, _employees, org_revision = _org_snapshot(
                request,
                required=True,
            )
            workspace_obj = get_or_create_workspace(request)
            category = _category_from_id(category_id)
            if not can_view_category(request, category, workspace_obj):
                return _error(
                    "无权查看此标签",
                    status=403,
                    code="CATEGORY_FORBIDDEN",
                )
            return JsonResponse({
                "ok": True,
                "item": _serialize_category(category, request, workspace_obj),
                "revision": str(workspace_obj.revision),
                "orgRevision": org_revision,
            })
        except TaskDomainError as exc:
            return _domain_error(exc)
        except AuthOrgClientError as exc:
            return _org_error(exc)

    payload = _body(request)
    if payload is None and request.method == "DELETE" and not request.body.strip():
        payload = {}
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        workspace_obj = get_or_create_workspace(request)
        _lock_revision(payload, workspace_obj)
        _auth_departments, _employees, org_revision = _preflight_directory_mutation(
            request,
            payload,
        )
        placement = _move_placement(payload)
        target_type = str(payload.get("targetType") or "").strip().lower()
        if placement == MOVE_PLACEMENT_INSIDE and target_type in {"category", "classification"}:
            if "parentId" not in payload:
                payload = {**payload, "parentId": payload.get("targetId")}
        elif placement == MOVE_PLACEMENT_INSIDE and target_type in {"task", "node", "tasknode"}:
            if "parentNodeId" not in payload:
                payload = {**payload, "parentNodeId": payload.get("targetId")}
        category = _category_from_id(category_id)
        category_namespace = category_tree_namespace(category)
        if category_namespace is None:
            raise TaskDomainError("标签的任务树归属无效", code="INVALID_TREE_SCOPE")
        _assert_requested_tree_namespace(payload, category_namespace)
        if not can_manage_category(request, category, workspace_obj):
            return _error(
                "当前视图不允许修改该标签",
                status=403,
                code="CATEGORY_MANAGE_FORBIDDEN",
            )
        undo_history = None
        with transaction.atomic():
            workspace_obj = TaskWorkspace.objects.select_for_update().get(pk=workspace_obj.pk)
            _lock_revision(payload, workspace_obj)
            (
                _auth_departments,
                _refreshed_employees,
                fresh_org_revision,
            ) = _refresh_directory_mutation(
                request,
                payload,
                org_revision,
            )
            category = _category_from_id(category_id, for_update=True)
            category_namespace = category_tree_namespace(category)
            if category_namespace is None:
                raise TaskDomainError("标签的任务树归属无效", code="INVALID_TREE_SCOPE")
            _assert_requested_tree_namespace(payload, category_namespace)
            if not can_manage_category(request, category, workspace_obj):
                return _error(
                    "当前视图不允许修改该标签",
                    status=403,
                    code="CATEGORY_MANAGE_FORBIDDEN",
                )
            before_history = _category_history_snapshot(int(category.pk))
            old_container = _category_container(category)
            anchor_kind = None
            anchor_id = None
            structure_changed = False
            requested_category_sort_order = None
            if request.method == "DELETE":
                if TaskCategory.objects.filter(parent=category, is_active=True).exists():
                    raise TaskDomainError(
                        "请先处理下级标签",
                        code="CATEGORY_HAS_CHILDREN",
                        status=409,
                    )
                if (
                    TaskItem.objects.filter(
                        category=category,
                        is_deleted=False,
                        tree_nodes__isnull=True,
                    ).exists()
                    or TaskTreeNode.objects.filter(
                        category=category,
                        is_deleted=False,
                        task__is_deleted=False,
                    ).exists()
                ):
                    raise TaskDomainError(
                        "请先移动或删除标签下的任务",
                        code="CATEGORY_HAS_TASKS",
                        status=409,
                    )
                category.is_active = False
                category.updated_by = request_actor_id(request)
                category.save(update_fields=["is_active", "updated_by", "updated_at"])
                undo_history = record_history(
                    request,
                    target_type=TaskHistoryLog.TARGET_CATEGORY,
                    target_id=category.pk,
                    target_name=category.name,
                    action="deleted",
                    action_label="删除标签",
                    summary=history_summary(f"删除标签「{category.name}」"),
                    details={
                        "before": before_history,
                        "undo": _undo_marker(
                            workspace_obj,
                            "category_deleted",
                        ),
                    },
                )
                next_revision = bump_workspace_revision(
                    workspace_obj,
                    actor_id=request_actor_id(request),
                )
                return JsonResponse({
                    "ok": True,
                    "deleted": True,
                    "id": str(category.pk),
                    "revision": next_revision,
                    "orgRevision": fresh_org_revision,
                    "undo": _undo_response(
                        undo_history,
                        "撤销删除标签",
                        next_revision,
                    ),
                })

            if "name" in payload or "title" in payload:
                value = payload.get("name") if "name" in payload else payload.get("title")
                category.name = _validate_category_name(value)
            if "sortOrder" in payload and placement == MOVE_PLACEMENT_INSIDE:
                requested_category_sort_order = _validate_category_sort_order(
                    payload.get("sortOrder")
                )
                category.sort_order = requested_category_sort_order
            wants_structure_change = bool(
                placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}
                or target_type
                or any(key in payload for key in (
                    "parentId", "parent_id", "parentNodeId", "parent_node_id",
                ))
            )
            if wants_structure_change:
                (
                    destination_namespace,
                    parent,
                    parent_node,
                    anchor_kind,
                    anchor_id,
                ) = _resolve_category_destination(
                    payload,
                    request,
                    workspace_obj,
                    placement=placement,
                    fallback_namespace=category_namespace,
                    source=category,
                )
                destination_container = _category_destination_container(
                    destination_namespace,
                    parent,
                    parent_node,
                )
                if destination_container != old_container:
                    if parent is not None:
                        allowed = can_manage_category(request, parent, workspace_obj)
                    elif parent_node is not None:
                        allowed = can_create_task_node(
                            request,
                            namespace=destination_namespace,
                            parent_node=parent_node,
                            workspace=workspace_obj,
                        )
                    else:
                        _authorize_tree_root(
                            request,
                            destination_namespace,
                            workspace_obj,
                            for_update=True,
                        )
                        allowed = True
                    if not allowed:
                        return _error(
                            "当前视图不允许移动到目标位置",
                            status=403,
                            code="CATEGORY_MANAGE_FORBIDDEN",
                        )
                structure_changed = destination_container != old_container
                category.parent = parent
                category.parent_node = parent_node
            category.updated_by = request_actor_id(request)
            try:
                category.save()
            except IntegrityError:
                raise TaskDomainError(
                    "同级标签名称不能重复",
                    code="CATEGORY_CONFLICT",
                    status=409,
                ) from None
            if (
                placement in {MOVE_PLACEMENT_BEFORE, MOVE_PLACEMENT_AFTER}
                or structure_changed
                or requested_category_sort_order is not None
            ):
                _place_task_node_member(
                    category_node=category,
                    old_container=old_container,
                    destination_container=_category_destination_container(
                        category_namespace,
                        category.parent,
                        category.parent_node,
                    ),
                    placement=placement,
                    anchor_kind=anchor_kind,
                    anchor_id=anchor_id,
                    requested_sort_order=requested_category_sort_order,
                    actor_id=request_actor_id(request),
                )
            after_history = _category_history_snapshot(int(category.pk))
            changes = history_changes(
                before_history,
                after_history,
                CATEGORY_HISTORY_FIELDS,
            )
            location_changed = _history_location_changed(
                before_history,
                after_history,
                CATEGORY_LOCATION_FIELDS,
            )
            if changes or location_changed:
                changed_fields = {item["field"] for item in changes}
                if location_changed and changed_fields <= {
                    "parentName",
                    "treeName",
                    "sortOrder",
                }:
                    history_action = "moved"
                    history_action_label = "移动标签"
                else:
                    history_action = "updated"
                    history_action_label = "编辑标签"
                undo_history = record_history(
                    request,
                    target_type=TaskHistoryLog.TARGET_CATEGORY,
                    target_id=category.pk,
                    target_name=category.name,
                    action=history_action,
                    action_label=history_action_label,
                    summary=history_summary(
                        f"{history_action_label}「{category.name}」",
                        changes=changes,
                        lines=(
                            (
                                f"来源位置：{_category_history_location(before_history)}"
                                if location_changed
                                else ""
                            ),
                            (
                                f"目标位置：{_category_history_location(after_history)}"
                                if location_changed
                                else ""
                            ),
                        ),
                    ),
                    details={
                        "changes": changes,
                        "before": before_history,
                        "after": after_history,
                        **(
                            {
                                "undo": _undo_marker(
                                    workspace_obj,
                                    "category_moved",
                                )
                            }
                            if location_changed
                            else {}
                        ),
                    },
                )
            next_revision = bump_workspace_revision(
                workspace_obj,
                actor_id=request_actor_id(request),
            )
        category = _category_from_id(category.pk)
        response_payload = {
            "ok": True,
            "changed": True,
            "item": _serialize_category(category, request, workspace_obj),
            "revision": next_revision,
            "orgRevision": fresh_org_revision,
        }
        undo_payload = _undo_response(
            undo_history if undo_history and location_changed else None,
            "撤销移动标签",
            next_revision,
        )
        if undo_payload is not None:
            response_payload["undo"] = undo_payload
        return JsonResponse(response_payload)
    except TaskDomainError as exc:
        return _domain_error(exc)
    except AuthOrgClientError as exc:
        return _org_error(exc)
