from __future__ import annotations

from datetime import date
from html import escape
from html.parser import HTMLParser
import json
import mimetypes
from pathlib import Path
import re
from urllib.parse import urlsplit

from django.core.exceptions import SuspiciousFileOperation
from django.db import IntegrityError, connection, transaction
from django.db.models import Count, Max, Q
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import (
    AppConfigurationRevision,
    HelpCategory,
    HelpAttachment,
    HelpHistory,
    HelpItem,
    HelpProcessRecord,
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


APP_CONFIGURATION_PERMISSIONS = "permissions"
MAX_PASTED_IMAGE_FILE_SIZE = 8 * 1024 * 1024
MAX_INLINE_IMAGE_DATA_URL_LENGTH = ((MAX_PASTED_IMAGE_FILE_SIZE + 2) // 3) * 4 + 32
MAX_DETAIL_HTML_LENGTH = 40 * 1024 * 1024
MAX_HELP_SEARCH_LENGTH = 200
MAX_HELP_TITLE_SUGGESTIONS = 3
MAX_CATEGORY_NAME_LENGTH = 80
MAX_EMPLOYEE_SEARCH_LENGTH = 100
MAX_USER_ID_LENGTH = 64
MAX_COLLABORATOR_COUNT = 50
MAX_VIDEO_ATTACHMENT_SIZE = 20 * 1024 * 1024
VIDEO_ATTACHMENT_MIME_TYPES = {
    ".mp4": frozenset({"video/mp4"}),
    ".mov": frozenset({"video/quicktime", "video/mp4"}),
    ".webm": frozenset({"video/webm"}),
}
VIDEO_ATTACHMENT_TYPE = HelpAttachment.ATTACHMENT_TYPE_VIDEO
RICH_TEXT_BLOCK_TAGS = frozenset({"blockquote", "div", "h2", "h3", "li", "ol", "p", "pre", "ul"})
ACTIVE_WORKFLOW_STAGES = frozenset({
    HelpItem.WORKFLOW_STAGE_REQUESTED,
    HelpItem.WORKFLOW_STAGE_HELPING,
    HelpItem.WORKFLOW_STAGE_RESOLUTION_PENDING,
})


def _error(message: str, *, status: int, code: str, **extra) -> JsonResponse:
    payload = {
        "ok": False,
        "error": message,
        "code": code,
    }
    payload.update(extra)
    return JsonResponse(payload, status=status)


def _body(request) -> dict | None:
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _positive_int(value, default: int, *, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if parsed < 1:
        return default
    return min(maximum, parsed)


def _safe_link_url(value: str) -> str:
    href = str(value or "").strip()
    if not href or len(href) > 2048 or any(ord(char) < 32 for char in href):
        return ""
    compact_prefix = re.sub(r"\s+", "", href[:32]).lower()
    if compact_prefix.startswith(("javascript:", "vbscript:", "data:")):
        return ""
    try:
        parsed = urlsplit(href)
    except ValueError:
        return ""
    if parsed.scheme and parsed.scheme.lower() not in {"http", "https", "mailto", "tel"}:
        return ""
    if not parsed.scheme and href.startswith(("//", "\\")):
        return ""
    return href


def _safe_image_source(value: str) -> str:
    source = str(value or "").strip()
    if len(source) > MAX_INLINE_IMAGE_DATA_URL_LENGTH:
        return ""
    if not re.fullmatch(r"data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+", source, re.IGNORECASE):
        return ""
    return source


class _HelpRichTextSanitizer(HTMLParser):
    BLOCKED_CONTENT_TAGS = {"iframe", "math", "object", "script", "style", "svg"}
    IGNORED_VOID_TAGS = {"embed", "link", "meta"}
    ALLOWED_TAGS = {
        "a", "b", "blockquote", "br", "code", "div", "em", "h2", "h3",
        "i", "img", "li", "ol", "p", "pre", "s", "strong", "u", "ul",
    }
    VOID_TAGS = {"br", "img"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.open_tags: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        normalized_tag = str(tag or "").lower()
        if normalized_tag in self.IGNORED_VOID_TAGS:
            return
        if normalized_tag in self.BLOCKED_CONTENT_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth or normalized_tag not in self.ALLOWED_TAGS:
            return

        attr_text = ""
        if normalized_tag == "a":
            attributes = {str(name or "").lower(): str(value or "") for name, value in attrs}
            href = _safe_link_url(attributes.get("href", ""))
            if href:
                safe_attrs = [f'href="{escape(href, quote=True)}"']
                if attributes.get("target") == "_blank":
                    safe_attrs.extend(['target="_blank"', 'rel="noopener noreferrer"'])
                attr_text = f" {' '.join(safe_attrs)}"
        elif normalized_tag == "img":
            attributes = {str(name or "").lower(): str(value or "") for name, value in attrs}
            source = _safe_image_source(attributes.get("src", ""))
            if not source:
                return
            attr_text = f' src="{escape(source, quote=True)}" alt="" loading="lazy"'

        self.parts.append(f"<{normalized_tag}{attr_text}>")
        if normalized_tag not in self.VOID_TAGS:
            self.open_tags.append(normalized_tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        normalized_tag = str(tag or "").lower()
        if normalized_tag not in self.VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        normalized_tag = str(tag or "").lower()
        if normalized_tag in self.IGNORED_VOID_TAGS:
            return
        if normalized_tag in self.BLOCKED_CONTENT_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth or normalized_tag not in self.ALLOWED_TAGS or normalized_tag in self.VOID_TAGS:
            return
        if normalized_tag not in self.open_tags:
            return
        while self.open_tags:
            current = self.open_tags.pop()
            self.parts.append(f"</{current}>")
            if current == normalized_tag:
                break

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(escape(str(data or ""), quote=False))

    def html(self) -> str:
        while self.open_tags:
            self.parts.append(f"</{self.open_tags.pop()}>")
        return "".join(self.parts).strip()


class _RichTextPlainTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag, _attrs):
        normalized_tag = str(tag or "").lower()
        if normalized_tag == "img":
            self.parts.append("\n[图片]\n")
        elif normalized_tag in RICH_TEXT_BLOCK_TAGS or normalized_tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if str(tag or "").lower() in RICH_TEXT_BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(str(data or ""))

    def text(self) -> str:
        lines = [" ".join(line.split()) for line in "".join(self.parts).splitlines()]
        return "\n".join(line for line in lines if line).strip()


def _sanitize_rich_text_html(
    value: str,
    *,
    field_label: str,
    allow_empty: bool,
) -> tuple[str, str]:
    raw_html = str(value or "")
    if len(raw_html) > MAX_DETAIL_HTML_LENGTH:
        raise ValueError(f"{field_label}内容过长")
    sanitizer = _HelpRichTextSanitizer()
    try:
        sanitizer.feed(raw_html)
        sanitizer.close()
        safe_html = sanitizer.html()
        extractor = _RichTextPlainTextExtractor()
        extractor.feed(safe_html)
        extractor.close()
        detail_text = extractor.text()
    except Exception as exc:
        raise ValueError(f"{field_label}内容格式无效") from exc
    if not detail_text and not allow_empty:
        raise ValueError(f"{field_label}不能为空")
    return safe_html, detail_text


def _sanitize_help_html(value: str) -> tuple[str, str]:
    return _sanitize_rich_text_html(value, field_label="详情", allow_empty=False)


def _sanitize_process_content_html(value: str, *, allow_empty: bool = False) -> tuple[str, str]:
    return _sanitize_rich_text_html(
        value,
        field_label="帮助说明",
        allow_empty=allow_empty,
    )


def _normalize_help_payload(payload: dict, *, partial: bool) -> dict:
    fields = {}
    if not partial or "categoryId" in payload:
        raw_category_id = payload.get("categoryId")
        if raw_category_id in (None, ""):
            fields["category_id"] = None
        else:
            try:
                category_id = int(raw_category_id)
            except (TypeError, ValueError) as exc:
                raise ValueError("分类无效") from exc
            if category_id < 1:
                raise ValueError("分类无效")
            fields["category_id"] = category_id

    if not partial or "title" in payload:
        if not isinstance(payload.get("title"), str):
            raise ValueError("标题不能为空")
        title = payload["title"].strip()
        if not title:
            raise ValueError("标题不能为空")
        if len(title) > 200:
            raise ValueError("标题不能超过 200 个字符")
        fields["title"] = title

    if not partial or "detailHtml" in payload:
        if not isinstance(payload.get("detailHtml"), str):
            raise ValueError("详情不能为空")
        detail_html, detail_text = _sanitize_help_html(payload["detailHtml"])
        fields["detail_html"] = detail_html
        fields["detail_text"] = detail_text

    if not partial or "helperUserId" in payload:
        raw_helper_user_id = payload.get("helperUserId")
        if not isinstance(raw_helper_user_id, str):
            raise ValueError("请选择帮助负责人")
        helper_user_id = raw_helper_user_id.strip()
        if not helper_user_id:
            raise ValueError("请选择帮助负责人")
        if len(helper_user_id) > MAX_USER_ID_LENGTH:
            raise ValueError("帮助负责人标识无效")
        fields["helper_user_id"] = helper_user_id

    if not partial or "collaboratorUserIds" in payload:
        raw_collaborator_user_ids = payload.get("collaboratorUserIds", [])
        if raw_collaborator_user_ids is None:
            raw_collaborator_user_ids = []
        if not isinstance(raw_collaborator_user_ids, list):
            raise ValueError("协助人格式无效")
        collaborator_user_ids = []
        seen_collaborator_user_ids = set()
        for raw_user_id in raw_collaborator_user_ids:
            if not isinstance(raw_user_id, str):
                raise ValueError("协助人格式无效")
            user_id = raw_user_id.strip()
            if not user_id or len(user_id) > MAX_USER_ID_LENGTH:
                raise ValueError("协助人标识无效")
            if user_id in seen_collaborator_user_ids:
                continue
            seen_collaborator_user_ids.add(user_id)
            collaborator_user_ids.append(user_id)
        if len(collaborator_user_ids) > MAX_COLLABORATOR_COUNT:
            raise ValueError(f"协助人最多选择 {MAX_COLLABORATOR_COUNT} 人")
        fields["collaborator_user_ids"] = collaborator_user_ids

    if not partial or "expectedResolutionDate" in payload:
        expected_resolution_date = payload.get("expectedResolutionDate")
        if expected_resolution_date in (None, ""):
            fields["expected_resolution_date"] = None
        elif not isinstance(expected_resolution_date, str):
            raise ValueError("期望解决时间格式无效")
        else:
            normalized_date = expected_resolution_date.strip()
            try:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized_date):
                    raise ValueError
                fields["expected_resolution_date"] = date.fromisoformat(normalized_date)
            except ValueError as exc:
                raise ValueError("期望解决时间格式无效") from exc

    if partial and not fields:
        raise ValueError("没有可更新的字段")
    return fields


def _can_register_help_progress(item: HelpItem, request_user_id: str) -> bool:
    if not request_user_id:
        return False
    if request_user_id in {item.requester_user_id, item.helper_user_id}:
        return True
    return any(
        collaborator["userId"] == request_user_id
        for collaborator in _item_collaborator_users(item)
    )


def _available_process_actions(
    item: HelpItem,
    request_user_id: str,
    *,
    can_manage_app: bool = False,
) -> list[str]:
    if item.deleted_at or item.workflow_stage not in ACTIVE_WORKFLOW_STAGES:
        return []

    is_requester = bool(request_user_id and request_user_id == item.requester_user_id)
    is_helper = bool(request_user_id and request_user_id == item.helper_user_id)
    can_transfer = bool(
        (is_helper or can_manage_app)
        and item.workflow_stage in {
            HelpItem.WORKFLOW_STAGE_REQUESTED,
            HelpItem.WORKFLOW_STAGE_HELPING,
        }
    )
    can_register_progress = _can_register_help_progress(item, request_user_id)
    actions = []
    if item.pending_cancel_record_id:
        if is_requester:
            actions.extend([
                HelpProcessRecord.ACTION_CANCEL_APPROVED,
                HelpProcessRecord.ACTION_CANCEL_REJECTED,
            ])
        if can_register_progress:
            actions.append(HelpProcessRecord.ACTION_PROGRESS)
        return actions

    if not is_requester and not is_helper:
        actions = [HelpProcessRecord.ACTION_PROGRESS] if can_register_progress else []
        if can_transfer:
            actions.append(HelpProcessRecord.ACTION_TRANSFERRED)
        return actions

    if item.workflow_stage == HelpItem.WORKFLOW_STAGE_REQUESTED and is_helper:
        actions.append(HelpProcessRecord.ACTION_ACCEPTED)
    elif item.workflow_stage == HelpItem.WORKFLOW_STAGE_HELPING and is_helper:
        actions.append(HelpProcessRecord.ACTION_RESOLUTION_SUBMITTED)
    elif item.workflow_stage == HelpItem.WORKFLOW_STAGE_RESOLUTION_PENDING and is_requester:
        actions.extend([
            HelpProcessRecord.ACTION_RETURNED,
            HelpProcessRecord.ACTION_RESOLUTION_CONFIRMED,
        ])

    if can_transfer:
        actions.append(HelpProcessRecord.ACTION_TRANSFERRED)
    actions.append(HelpProcessRecord.ACTION_PROGRESS)
    if is_requester:
        actions.append(HelpProcessRecord.ACTION_CANCELLED_BY_REQUESTER)
    elif is_helper:
        actions.append(HelpProcessRecord.ACTION_CANCEL_REQUESTED)
    return actions


def _serialize_help_process_record(record: HelpProcessRecord) -> dict:
    stage_labels = dict(HelpItem.WORKFLOW_STAGE_CHOICES)
    return {
        "id": record.pk,
        "itemId": record.item_id,
        "action": record.action,
        "actionLabel": record.get_action_display(),
        "fromStage": record.from_stage,
        "fromStageLabel": stage_labels.get(record.from_stage, record.from_stage),
        "toStage": record.to_stage,
        "toStageLabel": stage_labels.get(record.to_stage, record.to_stage),
        "contentHtml": record.content_html,
        "contentText": record.content_text,
        "actorUserId": record.actor_user_id,
        "actorName": record.actor_name or record.actor_user_id,
        "createdAt": record.created_at.isoformat() if record.created_at else "",
    }


def _safe_attachment_original_name(value: str) -> str:
    """Return a basename suitable for display and download headers."""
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


def _validate_video_attachment_upload(upload) -> tuple[str, str, JsonResponse | None]:
    """Validate an uploaded video before handing it to Django storage."""
    original_name = _safe_attachment_original_name(getattr(upload, "name", ""))
    if not original_name:
        return "", "", _error(
            "文件名无效或过长",
            status=400,
            code="INVALID_ATTACHMENT_NAME",
        )

    size = int(getattr(upload, "size", 0) or 0)
    if size <= 0:
        return "", "", _error(
            "不能上传空文件",
            status=400,
            code="EMPTY_ATTACHMENT",
        )
    if size > MAX_VIDEO_ATTACHMENT_SIZE:
        return "", "", _error(
            "视频附件不能超过20MB",
            status=400,
            code="ATTACHMENT_TOO_LARGE",
        )

    extension = Path(original_name).suffix.lower()
    mime_type = str(getattr(upload, "content_type", "") or "").lower().split(";", 1)[0].strip()
    # Some drag-and-drop providers leave ``Content-Type`` empty.  Infer it
    # from the already validated extension in that case, while still rejecting
    # an explicitly mismatched MIME type.
    if not mime_type:
        mime_type = str(mimetypes.guess_type(original_name)[0] or "").lower().strip()
    allowed_mime_types = VIDEO_ATTACHMENT_MIME_TYPES.get(extension, frozenset())
    if mime_type not in allowed_mime_types:
        return "", "", _error(
            "仅支持 MP4、MOV 或 WebM 视频",
            status=400,
            code="ATTACHMENT_TYPE_NOT_ALLOWED",
        )
    return original_name, mime_type, None


def _serialize_help_attachment(
    attachment: HelpAttachment,
    *,
    request_user_id: str = "",
    can_manage_app: bool = False,
) -> dict:
    item = getattr(attachment, "item", None)
    requester_user_id = str(getattr(item, "requester_user_id", "") or "").strip()
    content_url = f"/api/help/attachments/{attachment.pk}/content"
    return {
        "id": attachment.pk,
        "itemId": attachment.item_id,
        "attachmentType": attachment.attachment_type,
        "attachmentTypeLabel": attachment.get_attachment_type_display(),
        "originalName": attachment.original_name,
        "mimeType": attachment.mime_type,
        "size": attachment.size,
        "uploadedBy": attachment.uploaded_by,
        "uploadedActorId": attachment.uploaded_actor_id,
        "createdAt": attachment.created_at.isoformat() if attachment.created_at else "",
        "contentUrl": content_url,
        "downloadUrl": f"{content_url}?download=1",
        "canDelete": bool(
            can_manage_app
            or (request_user_id and request_user_id == requester_user_id)
        ),
    }


def _help_attachment_rows(
    item: HelpItem,
    *,
    request_user_id: str = "",
    can_manage_app: bool = False,
) -> list[dict]:
    rows = HelpAttachment.objects.filter(item_id=item.pk).select_related("item")
    return [
        _serialize_help_attachment(
            attachment,
            request_user_id=request_user_id,
            can_manage_app=can_manage_app,
        )
        for attachment in rows
    ]


def _delete_help_attachment_file(attachment: HelpAttachment) -> None:
    """Best-effort physical file cleanup for a deleted attachment row."""
    try:
        storage = attachment.file.storage
        stored_name = attachment.file.name
    except (AttributeError, ValueError, SuspiciousFileOperation):
        return
    if not stored_name:
        return
    _delete_help_stored_file(storage, stored_name)


def _delete_help_stored_file(storage, stored_name: str) -> None:
    """Delete a storage object without turning a committed DB change into a 500."""
    if storage is None or not stored_name:
        return
    try:
        storage.delete(stored_name)
    except Exception:
        # Database state must not be rolled back solely because a stale file
        # could not be removed.  Missing files are already in the desired
        # state; operational errors can be cleaned up out of band.
        return


def _help_actual_resolution_at(item: HelpItem):
    """Return the latest resolution-confirmation time for detail responses."""
    return (
        HelpProcessRecord.objects
        .filter(
            Q(action=HelpProcessRecord.ACTION_RESOLUTION_CONFIRMED)
            | Q(to_stage=HelpItem.WORKFLOW_STAGE_RESOLVED),
            item_id=item.pk,
        )
        .order_by("-created_at", "-id")
        .values_list("created_at", flat=True)
        .first()
    )


def _help_workflow_state(item: HelpItem) -> str:
    if item.pending_cancel_record_id:
        return HelpItem.WORKFLOW_STATE_CANCEL_PENDING
    return item.workflow_stage


def _workflow_state_filter(workflow_state: str) -> Q:
    if workflow_state == HelpItem.WORKFLOW_STATE_CANCEL_PENDING:
        return Q(pending_cancel_record__isnull=False)

    without_pending_cancel = Q(pending_cancel_record__isnull=True)
    return without_pending_cancel & Q(workflow_stage=workflow_state)


def _non_cancelled_help_filter() -> Q:
    return ~Q(workflow_stage=HelpItem.WORKFLOW_STAGE_CANCELLED)


def _requester_confirmation_filter(user_id: str) -> Q:
    return Q(requester_user_id=user_id) & (
        Q(
            workflow_stage=HelpItem.WORKFLOW_STAGE_RESOLUTION_PENDING,
            pending_cancel_record__isnull=True,
        )
        | Q(pending_cancel_record__isnull=False)
    )


def _awaiting_confirmation_filter(user_id: str) -> Q:
    return (
        Q(
            helper_user_id=user_id,
            workflow_stage=HelpItem.WORKFLOW_STAGE_REQUESTED,
            pending_cancel_record__isnull=True,
        )
        | _requester_confirmation_filter(user_id)
    )


def _in_progress_filter(user_id: str) -> Q:
    return Q(
        helper_user_id=user_id,
        workflow_stage=HelpItem.WORKFLOW_STAGE_HELPING,
        pending_cancel_record__isnull=True,
    )


def _workflow_counts(queryset) -> dict[str, int]:
    aggregates = queryset.aggregate(**{
        f"state_{state}": Count("id", filter=_workflow_state_filter(state))
        for state, _label in HelpItem.WORKFLOW_STATE_CHOICES
    })
    return {
        state: int(aggregates.get(f"state_{state}") or 0)
        for state, _label in HelpItem.WORKFLOW_STATE_CHOICES
    }


def _serialize_help_item(
    item: HelpItem,
    *,
    include_html: bool = False,
    request_user_id: str = "",
    can_manage_app: bool = False,
) -> dict:
    workflow_stage = item.workflow_stage
    workflow_stage_label = dict(HelpItem.WORKFLOW_STAGE_CHOICES).get(
        workflow_stage,
        workflow_stage,
    )
    workflow_state = _help_workflow_state(item)
    workflow_state_label = dict(HelpItem.WORKFLOW_STATE_CHOICES).get(
        workflow_state,
        workflow_state,
    )
    can_change = bool(
        can_manage_app
        or (request_user_id and request_user_id == item.requester_user_id)
    )
    can_process = bool(
        can_manage_app
        or _can_register_help_progress(item, request_user_id)
    )
    payload = {
        "id": item.pk,
        "title": item.title,
        "categoryId": item.category_id or "",
        "categoryName": item.category.name if item.category_id else "",
        "detailText": item.detail_text,
        "helperUserId": item.helper_user_id,
        "helperName": item.helper_name,
        "helperAvatarUrl": item.helper_avatar_url,
        "collaboratorUsers": _item_collaborator_users(item),
        "expectedResolutionDate": item.expected_resolution_date.isoformat() if item.expected_resolution_date else "",
        "workflowStage": workflow_stage,
        "workflowStageLabel": workflow_stage_label,
        "workflowState": workflow_state,
        "workflowStateLabel": workflow_state_label,
        "requesterUserId": item.requester_user_id,
        "requesterName": item.requester_name,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "deleted": bool(item.deleted_at),
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "deletedByUserId": item.deleted_by_user_id,
        "deletedByName": item.deleted_by_name,
        "canEdit": can_change and not bool(item.deleted_at),
        "canDelete": can_change and not bool(item.deleted_at),
        "canProcess": can_process and not bool(item.deleted_at),
        "canRestore": can_change and bool(item.deleted_at),
        "canPurge": bool(can_manage_app and item.deleted_at),
        "hasPendingCancelRequest": bool(item.pending_cancel_record_id),
    }
    if include_html:
        payload["detailHtml"] = item.detail_html
        payload["cancellationReason"] = item.cancellation_reason
        attachments = _help_attachment_rows(
            item,
            request_user_id=request_user_id,
            can_manage_app=can_manage_app,
        )
        payload["attachments"] = attachments
        actual_resolution_at = _help_actual_resolution_at(item)
        payload["actualResolutionAt"] = (
            actual_resolution_at.isoformat() if actual_resolution_at else ""
        )
        payload["availableProcessActions"] = _available_process_actions(
            item,
            request_user_id,
            can_manage_app=can_manage_app,
        )
        pending_record = item.pending_cancel_record if item.pending_cancel_record_id else None
        payload["pendingCancelRequest"] = (
            {
                "id": pending_record.pk,
                "fromStage": item.pending_cancel_from_stage or item.workflow_stage,
                "requestedByUserId": pending_record.actor_user_id,
                "requestedByName": pending_record.actor_name or pending_record.actor_user_id,
                "reasonHtml": pending_record.content_html,
                "reasonText": pending_record.content_text,
                "requestedAt": pending_record.created_at.isoformat() if pending_record.created_at else "",
            }
            if pending_record
            else None
        )
    return payload


HELP_HISTORY_FIELD_LABELS = {
    "title": "标题",
    "categoryName": "分类",
    "workflowStateLabel": "求助状态",
    "cancellationReason": "取消原因",
    "detailText": "求助详情",
    "helperName": "帮助负责人",
    "collaboratorNames": "协助人",
    "expectedResolutionDate": "期望解决时间",
}


def _help_history_values(item: HelpItem) -> dict:
    workflow_state = _help_workflow_state(item)
    return {
        "title": item.title,
        "categoryName": item.category.name if item.category_id else "",
        "workflowStateLabel": dict(HelpItem.WORKFLOW_STATE_CHOICES).get(
            workflow_state,
            workflow_state,
        ),
        "cancellationReason": item.cancellation_reason,
        "detailText": item.detail_text,
        "helperName": item.helper_name,
        "collaboratorNames": "、".join(
            collaborator["name"] for collaborator in _item_collaborator_users(item)
        ),
        "expectedResolutionDate": item.expected_resolution_date.isoformat() if item.expected_resolution_date else "",
    }


def _format_help_history_value(value) -> str:
    text = str(value or "").strip()
    if not text:
        return "-"
    return text if len(text) <= 160 else f"{text[:160]}..."


def _help_history_changes(before: dict, after: dict) -> list[dict]:
    changes = []
    for field, label in HELP_HISTORY_FIELD_LABELS.items():
        before_value = before.get(field) or ""
        after_value = after.get(field) or ""
        if before_value == after_value:
            continue
        changes.append({
            "field": field,
            "label": label,
            "before": _format_help_history_value(before_value),
            "after": _format_help_history_value(after_value),
        })
    return changes


def _serialize_help_history(item: HelpHistory) -> dict:
    before = item.before_values if isinstance(item.before_values, dict) else {}
    after = item.after_values if isinstance(item.after_values, dict) else {}
    return {
        "id": item.pk,
        "itemId": item.item_id,
        "itemTitle": item.item_title,
        "action": item.action,
        "actorUserId": item.actor_user_id,
        "actorName": item.actor_name,
        "changes": _help_history_changes(before, after),
        "createdAt": item.created_at.isoformat() if item.created_at else "",
    }


def _create_help_history(
    item: HelpItem,
    action: str,
    request,
    *,
    before: dict,
    after: dict,
) -> None:
    actor_user_id, actor_name = _request_identity(request)
    HelpHistory.objects.create(
        item=item,
        item_title=item.title,
        action=action,
        actor_user_id=actor_user_id,
        actor_name=actor_name,
        before_values=before,
        after_values=after,
    )


def _employee_map(employees: list[dict]) -> dict[str, dict]:
    return {
        str(employee.get("userId") or "").strip(): employee
        for employee in employees
        if isinstance(employee, dict) and str(employee.get("userId") or "").strip()
    }


def _employee_snapshot(employee: dict) -> dict:
    user_id = str(employee.get("userId") or "").strip()
    name = str(employee.get("rawName") or employee.get("name") or user_id).strip() or user_id
    return {
        "helper_user_id": user_id,
        "helper_name": name[:128],
        "helper_avatar_url": str(employee.get("avatarUrl") or "").strip(),
    }


def _collaborator_snapshot(employee: dict) -> dict:
    user_id = str(employee.get("userId") or "").strip()
    name = str(employee.get("rawName") or employee.get("name") or user_id).strip() or user_id
    return {
        "userId": user_id[:MAX_USER_ID_LENGTH],
        "name": name[:128],
        "avatarUrl": str(employee.get("avatarUrl") or "").strip(),
    }


def _normalize_collaborator_users(value) -> list[dict]:
    if not isinstance(value, list):
        return []
    users = []
    seen_user_ids = set()
    for raw_user in value:
        if not isinstance(raw_user, dict):
            continue
        user_id = str(raw_user.get("userId") or "").strip()[:MAX_USER_ID_LENGTH]
        if not user_id or user_id in seen_user_ids:
            continue
        seen_user_ids.add(user_id)
        name = str(raw_user.get("name") or user_id).strip()[:128] or user_id
        users.append({
            "userId": user_id,
            "name": name,
            "avatarUrl": str(raw_user.get("avatarUrl") or "").strip(),
        })
    return users[:MAX_COLLABORATOR_COUNT]


def _collaborator_users_with_helper(helper: dict, value) -> list[dict]:
    normalized_helpers = _normalize_collaborator_users([helper])
    normalized_users = _normalize_collaborator_users(value)
    if not normalized_helpers:
        return normalized_users
    helper_user = normalized_helpers[0]
    return [
        helper_user,
        *(
            user for user in normalized_users
            if user["userId"] != helper_user["userId"]
        ),
    ][:MAX_COLLABORATOR_COUNT]


def _item_collaborator_users(item: HelpItem) -> list[dict]:
    return _collaborator_users_with_helper({
        "userId": item.helper_user_id,
        "name": item.helper_name,
        "avatarUrl": item.helper_avatar_url,
    }, item.collaborator_users)


def _resolve_collaborator_users(user_ids: list[str], employee_map: dict[str, dict]) -> list[dict] | None:
    employees = []
    for user_id in user_ids:
        employee = employee_map.get(user_id)
        if employee is None:
            return None
        employees.append(_collaborator_snapshot(employee))
    return employees


def _request_identity(request) -> tuple[str, str]:
    user_id = str(getattr(request, "auth_user_id", "") or "").strip()
    name = str(getattr(request, "auth_user_name", "") or "").strip() or user_id or "当前用户"
    return user_id[:64], name[:128]


def _request_app_permission(request) -> str:
    cached = getattr(request, "_help_app_permission", None)
    if isinstance(cached, str):
        return cached
    permission = get_request_app_permission(request)
    request._help_app_permission = permission
    return permission


def _request_can_manage_app(request) -> bool:
    try:
        return _request_app_permission(request) == APP_PERMISSION_ADMIN
    except AuthOrgClientError:
        return False


def _help_write_denied(request, item: HelpItem) -> JsonResponse | None:
    request_user_id, _request_name = _request_identity(request)
    if request_user_id and request_user_id == item.requester_user_id:
        return None
    try:
        can_manage_app = _request_app_permission(request) == APP_PERMISSION_ADMIN
    except AuthOrgClientError as exc:
        return _org_error(exc)
    if can_manage_app:
        return None
    return _error(
        "只有求助人或应用管理员可以修改这条求助",
        status=403,
        code="ITEM_WRITE_FORBIDDEN",
    )


def _permission_configuration_snapshot() -> tuple[list[dict], str]:
    with transaction.atomic():
        state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(
            key=APP_CONFIGURATION_PERMISSIONS,
            defaults={"revision": 1},
        )
        items = list_app_permission_rules()
        revision = str(max(1, int(state.revision or 1)))
    return items, revision


def _lock_configuration_revision(payload: dict):
    expected = str(payload.get("revision") or "").strip()
    state, _created = AppConfigurationRevision.objects.select_for_update().get_or_create(
        key=APP_CONFIGURATION_PERMISSIONS,
        defaults={"revision": 1},
    )
    current = str(max(1, int(state.revision or 1)))
    if not expected:
        return None, _error(
            "缺少权限配置版本，请刷新后重新编辑",
            status=400,
            code="REVISION_REQUIRED",
            revision=current,
        )
    if expected != current:
        return None, _error(
            "权限配置已被其他人修改，请刷新后重新编辑",
            status=409,
            code="REVISION_CONFLICT",
            revision=current,
        )
    return state, None


def _advance_configuration_revision(state: AppConfigurationRevision) -> str:
    state.revision = max(1, int(state.revision or 1)) + 1
    state.save(update_fields=["revision", "updated_at"])
    return str(state.revision)


def _org_revision_conflict(payload: dict, current_revision: int) -> JsonResponse | None:
    expected = str(payload.get("orgRevision") or "").strip()
    current = str(current_revision)
    if not expected:
        return _error(
            "缺少组织架构版本，请刷新页面后再保存",
            status=400,
            code="ORG_REVISION_REQUIRED",
            orgRevision=current,
        )
    if expected != current:
        return _error(
            "组织架构已发生变化，请刷新页面后再保存",
            status=409,
            code="ORG_REVISION_CONFLICT",
            orgRevision=current,
        )
    return None


def _org_error(exc: AuthOrgClientError) -> JsonResponse:
    status = 503 if exc.status_code in {401, 403} else exc.status_code
    return _error(
        str(exc),
        status=status,
        code="AUTH_ORG_UNAVAILABLE",
    )


def _ensure_app_admin(request) -> JsonResponse | None:
    try:
        permission = _request_app_permission(request)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    if permission == APP_PERMISSION_ADMIN:
        return None
    return _error(
        "只有本应用管理员可以配置权限",
        status=403,
        code="APP_ADMIN_REQUIRED",
    )


def _ensure_app_access(request) -> JsonResponse | None:
    try:
        permission = _request_app_permission(request)
    except AuthOrgClientError as exc:
        return _org_error(exc)
    if permission in APP_PERMISSIONS:
        return None
    return _error(
        "当前账号没有本应用使用权限",
        status=403,
        code="APP_ACCESS_REQUIRED",
    )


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
        return JsonResponse({
            "ok": False,
            "code": "DATABASE_UNAVAILABLE",
            "database": "unavailable",
        }, status=503)
    return JsonResponse({"ok": True, "database": "ok"})


def session(request):
    try:
        app_permission = get_request_app_permission(request)
    except AuthOrgClientError:
        # Identity remains valid when the organization directory is temporarily unavailable.
        # Permission checks fail closed until the directory can be read again.
        app_permission = ""
    return JsonResponse({
        "ok": True,
        "userId": request.auth_user_id,
        "name": request.auth_user_name,
        "actorUserId": request.auth_actor_user_id,
        "actorName": request.auth_actor_name,
        "isProxying": request.auth_is_proxy,
        "canUseSystemAdmin": request.auth_can_use_system_admin,
        "appPermission": app_permission,
        "canUseApp": app_permission in APP_PERMISSIONS,
        "canManageApp": app_permission == APP_PERMISSION_ADMIN,
    })


def _normalize_category_name(value) -> str:
    if not isinstance(value, str):
        raise ValueError("请输入分类名称")
    name = re.sub(r"\s+", " ", value).strip()
    if not name:
        raise ValueError("请输入分类名称")
    if len(name) > MAX_CATEGORY_NAME_LENGTH:
        raise ValueError(f"分类名称不能超过 {MAX_CATEGORY_NAME_LENGTH} 个字符")
    return name


def _serialize_help_category(category: HelpCategory) -> dict:
    usage_count = getattr(category, "usage_count", None)
    if usage_count is None:
        usage_count = category.help_items.count()
    return {
        "id": category.pk,
        "name": category.name,
        "sortOrder": category.sort_order,
        "usageCount": usage_count,
        "createdAt": category.created_at.isoformat() if category.created_at else "",
        "updatedAt": category.updated_at.isoformat() if category.updated_at else "",
    }


def _category_admin_denied(request) -> JsonResponse | None:
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if _request_can_manage_app(request):
        return None
    return _error(
        "只有本应用管理员可以管理分类",
        status=403,
        code="APP_ADMIN_REQUIRED",
    )


@csrf_exempt
@require_http_methods(["GET", "POST"])
def help_categories(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        categories = HelpCategory.objects.annotate(usage_count=Count("help_items")).order_by(
            "sort_order",
            "id",
        )
        return JsonResponse({
            "items": [_serialize_help_category(category) for category in categories],
            "count": categories.count(),
            "canManage": _request_can_manage_app(request),
        })

    denied = _category_admin_denied(request)
    if denied is not None:
        return denied
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        name = _normalize_category_name(payload.get("name"))
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_HELP_CATEGORY")
    if HelpCategory.objects.filter(name__iexact=name).exists():
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    next_sort_order = (HelpCategory.objects.aggregate(value=Max("sort_order"))["value"] or 0) + 1
    try:
        category = HelpCategory.objects.create(name=name, sort_order=next_sort_order)
    except IntegrityError:
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    return JsonResponse({
        "ok": True,
        "created": True,
        "item": _serialize_help_category(category),
    }, status=201)


@csrf_exempt
@require_http_methods(["PATCH", "DELETE"])
def help_category(request, category_id: int):
    denied = _category_admin_denied(request)
    if denied is not None:
        return denied
    category = HelpCategory.objects.filter(pk=category_id).first()
    if category is None:
        return _error("分类不存在", status=404, code="CATEGORY_NOT_FOUND")

    if request.method == "DELETE":
        usage_count = category.help_items.count()
        if usage_count:
            return _error(
                f"该分类已被 {usage_count} 条求助使用，不能删除",
                status=409,
                code="CATEGORY_IN_USE",
                usageCount=usage_count,
            )
        category.delete()
        return JsonResponse({"ok": True, "deleted": True, "id": category_id})

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        name = _normalize_category_name(payload.get("name"))
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_HELP_CATEGORY")
    if HelpCategory.objects.exclude(pk=category_id).filter(name__iexact=name).exists():
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    if category.name == name:
        return JsonResponse({"ok": True, "changed": False, "item": _serialize_help_category(category)})
    category.name = name
    try:
        category.save(update_fields=["name", "updated_at"])
    except IntegrityError:
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    return JsonResponse({"ok": True, "changed": True, "item": _serialize_help_category(category)})


@csrf_exempt
@require_POST
def help_category_move(request, category_id: int):
    denied = _category_admin_denied(request)
    if denied is not None:
        return denied
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    direction = str(payload.get("direction") or "").strip().lower()
    if direction not in {"up", "down"}:
        return _error("移动方向必须是 up 或 down", status=400, code="INVALID_CATEGORY_MOVE_DIRECTION")

    with transaction.atomic():
        categories = list(
            HelpCategory.objects.select_for_update().order_by("sort_order", "id")
        )
        current_index = next(
            (index for index, category in enumerate(categories) if category.pk == category_id),
            None,
        )
        if current_index is None:
            return _error("分类不存在", status=404, code="CATEGORY_NOT_FOUND")

        target_index = current_index - 1 if direction == "up" else current_index + 1
        changed = 0 <= target_index < len(categories)
        if changed:
            categories[current_index], categories[target_index] = (
                categories[target_index],
                categories[current_index],
            )

        now = timezone.now()
        updates = []
        for sort_order, category in enumerate(categories, start=1):
            if category.sort_order == sort_order:
                continue
            category.sort_order = sort_order
            category.updated_at = now
            updates.append(category)
        if updates:
            HelpCategory.objects.bulk_update(updates, ["sort_order", "updated_at"])

    ordered_categories = HelpCategory.objects.annotate(
        usage_count=Count("help_items"),
    ).order_by("sort_order", "id")
    return JsonResponse({
        "ok": True,
        "changed": changed,
        "items": [
            _serialize_help_category(category)
            for category in ordered_categories
        ],
    })


@require_GET
def help_task_summary(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    request_user_id, _request_name = _request_identity(request)
    summary = (
        HelpItem.objects
        .filter(deleted_at__isnull=True)
        .filter(_non_cancelled_help_filter())
        .aggregate(
            awaiting_confirmation_count=Count(
                "id",
                filter=_awaiting_confirmation_filter(request_user_id),
                distinct=True,
            ),
            in_progress_count=Count(
                "id",
                filter=_in_progress_filter(request_user_id),
                distinct=True,
            ),
        )
    )
    return JsonResponse({
        "awaitingConfirmationCount": int(summary["awaiting_confirmation_count"] or 0),
        "inProgressCount": int(summary["in_progress_count"] or 0),
    })


@require_GET
def help_title_suggestions(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    keyword = str(request.GET.get("keyword") or "").strip()
    if len(keyword) > MAX_HELP_SEARCH_LENGTH:
        return _error(
            f"搜索关键字不能超过 {MAX_HELP_SEARCH_LENGTH} 个字符",
            status=400,
            code="INVALID_LIST_QUERY",
        )
    if not keyword:
        return JsonResponse({"items": []})

    items = list(
        HelpItem.objects
        .filter(
            deleted_at__isnull=True,
            title__icontains=keyword,
        )
        .order_by("-created_at", "-id")
        .values("id", "title")[:MAX_HELP_TITLE_SUGGESTIONS]
    )
    return JsonResponse({"items": items})



@csrf_exempt
@require_http_methods(["GET", "POST"])
def help_items(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if request.method == "POST":
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        try:
            fields = _normalize_help_payload(payload, partial=False)
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_HELP_ITEM")
        category_id = fields.get("category_id")
        if category_id and not HelpCategory.objects.filter(pk=category_id).exists():
            return _error("分类不存在，请重新选择", status=400, code="INVALID_HELP_CATEGORY")

        try:
            _departments, employees, org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            return _org_error(exc)
        conflict = _org_revision_conflict(payload, org_revision)
        if conflict is not None:
            return conflict
        employee_map = _employee_map(employees)
        helper_user_id = fields["helper_user_id"]
        employee = employee_map.get(helper_user_id)
        if employee is None:
            return _error(
                "帮助负责人不在当前可选人员中，请刷新后重试",
                status=400,
                code="INVALID_HELPER",
            )
        helper_user_id = str(employee.get("userId") or "").strip()
        collaborator_user_ids = [
            helper_user_id,
            *(
                user_id for user_id in fields.pop("collaborator_user_ids", [])
                if user_id != helper_user_id
            ),
        ]
        if len(collaborator_user_ids) > MAX_COLLABORATOR_COUNT:
            return _error(
                f"协助人最多选择 {MAX_COLLABORATOR_COUNT} 人（含帮助负责人）",
                status=400,
                code="INVALID_COLLABORATORS",
            )
        collaborator_users = _resolve_collaborator_users(collaborator_user_ids, employee_map)
        if collaborator_users is None:
            return _error(
                "协助人不在当前可选人员中，请刷新后重试",
                status=400,
                code="INVALID_COLLABORATORS",
            )

        requester_user_id, requester_name = _request_identity(request)
        create_fields = {
            **fields,
            "helper_user_id": helper_user_id,
            **_employee_snapshot(employee),
            "collaborator_users": collaborator_users,
        }
        with transaction.atomic():
            item = HelpItem.objects.create(
                **create_fields,
                requester_user_id=requester_user_id,
                requester_name=requester_name,
            )
            values = _help_history_values(item)
            _create_help_history(
                item,
                HelpHistory.ACTION_CREATE,
                request,
                before={},
                after=values,
            )
            HelpProcessRecord.objects.create(
                item=item,
                action=HelpProcessRecord.ACTION_CREATED,
                from_stage=HelpItem.WORKFLOW_STAGE_REQUESTED,
                to_stage=HelpItem.WORKFLOW_STAGE_REQUESTED,
                actor_user_id=requester_user_id,
                actor_name=requester_name,
            )
        return JsonResponse({
            "ok": True,
            "created": True,
            "item": _serialize_help_item(
                item,
                include_html=True,
                request_user_id=requester_user_id,
                can_manage_app=_request_can_manage_app(request),
            ),
        }, status=201)

    page = _positive_int(request.GET.get("page"), 1, maximum=100_000)
    page_size = _positive_int(request.GET.get("pageSize"), 20, maximum=100)
    keyword = str(request.GET.get("keyword") or "").strip()
    category_id = str(request.GET.get("categoryId") or "").strip()
    workflow_states = []
    seen_workflow_states = set()
    for raw_workflow_state in request.GET.getlist("workflowState"):
        for value in str(raw_workflow_state or "").split(","):
            workflow_state = value.strip().lower()
            if workflow_state and workflow_state not in seen_workflow_states:
                seen_workflow_states.add(workflow_state)
                workflow_states.append(workflow_state)
    helper_user_id = str(request.GET.get("helperUserId") or "").strip()
    requester_user_id = str(request.GET.get("requesterUserId") or "").strip()
    expected_resolution_date = str(request.GET.get("expectedResolutionDate") or "").strip()
    expected_date_year = str(request.GET.get("expectedDateYear") or "").strip()
    expected_date_month = str(request.GET.get("expectedDateMonth") or "").strip()
    expected_date_day = str(request.GET.get("expectedDateDay") or "").strip()
    scope = str(request.GET.get("scope") or "all").strip().lower() or "all"
    needs_confirmation = str(
        request.GET.get("needsConfirmation") or ""
    ).strip().lower() in {"1", "true", "yes"}
    if scope not in {"all", "mine", "responsible", "participating"}:
        return _error("求助范围无效", status=400, code="INVALID_LIST_QUERY")
    allowed_workflow_states = {
        choice[0] for choice in HelpItem.WORKFLOW_STATE_CHOICES
    }
    if any(
        workflow_state not in allowed_workflow_states
        for workflow_state in workflow_states
    ):
        return _error("求助状态筛选无效", status=400, code="INVALID_LIST_QUERY")
    only_deleted = str(request.GET.get("onlyDeleted") or "").strip().lower() in {"1", "true", "yes"}
    if len(keyword) > MAX_HELP_SEARCH_LENGTH:
        return _error(
            f"搜索关键字不能超过 {MAX_HELP_SEARCH_LENGTH} 个字符",
            status=400,
            code="INVALID_LIST_QUERY",
        )
    if len(helper_user_id) > MAX_USER_ID_LENGTH:
        return _error(
            "帮助负责人标识无效",
            status=400,
            code="INVALID_LIST_QUERY",
        )
    if len(requester_user_id) > MAX_USER_ID_LENGTH:
        return _error(
            "求助人标识无效",
            status=400,
            code="INVALID_LIST_QUERY",
        )
    category_id_value = None
    if category_id:
        try:
            category_id_value = int(category_id)
            if category_id_value < 1:
                raise ValueError
        except (TypeError, ValueError):
            return _error("分类筛选无效", status=400, code="INVALID_LIST_QUERY")
    expected_date = None
    if expected_resolution_date:
        try:
            expected_date = date.fromisoformat(expected_resolution_date)
        except ValueError:
            return _error(
                "期望解决时间格式无效",
                status=400,
                code="INVALID_LIST_QUERY",
            )
    request_user_id, _request_name = _request_identity(request)
    queryset = HelpItem.objects.select_related("category").filter(
        deleted_at__isnull=not only_deleted,
    )
    if needs_confirmation:
        confirmation_filter = (
            _awaiting_confirmation_filter(request_user_id)
            if scope == "all"
            else _requester_confirmation_filter(request_user_id)
        )
        queryset = (
            queryset
            .filter(deleted_at__isnull=True)
            .filter(_non_cancelled_help_filter())
            .filter(confirmation_filter)
            .distinct()
        )
    elif scope == "mine":
        queryset = queryset.filter(requester_user_id=request_user_id)
    elif scope == "responsible":
        queryset = queryset.filter(helper_user_id=request_user_id)
    elif scope == "participating":
        if connection.vendor == "postgresql":
            queryset = queryset.filter(
                Q(helper_user_id=request_user_id)
                | Q(collaborator_users__contains=[{"userId": request_user_id}])
            )
        else:
            collaborator_item_ids = [
                item.pk
                for item in queryset.select_related(None).exclude(helper_user_id=request_user_id).only("pk", "collaborator_users")
                if any(
                    collaborator["userId"] == request_user_id
                    for collaborator in _normalize_collaborator_users(item.collaborator_users)
                )
            ]
            queryset = queryset.filter(
                Q(helper_user_id=request_user_id)
                | Q(pk__in=collaborator_item_ids)
            )
    if keyword:
        queryset = queryset.filter(
            Q(title__icontains=keyword)
            | Q(detail_text__icontains=keyword)
            | Q(category__name__icontains=keyword)
            | Q(helper_name__icontains=keyword)
            | Q(requester_name__icontains=keyword)
        )
    if helper_user_id:
        queryset = queryset.filter(helper_user_id=helper_user_id)
    if requester_user_id:
        queryset = queryset.filter(requester_user_id=requester_user_id)
    if category_id_value is not None:
        queryset = queryset.filter(category_id=category_id_value)
    if expected_date is not None:
        queryset = queryset.filter(expected_resolution_date=expected_date)
    if expected_date is None and (expected_date_year or expected_date_month or expected_date_day):
        try:
            year_value = int(expected_date_year) if expected_date_year else None
            month_value = int(expected_date_month) if expected_date_month else None
            day_value = int(expected_date_day) if expected_date_day else None
            if year_value is not None and not 1 <= year_value <= 9999:
                raise ValueError
            if month_value is not None and not 1 <= month_value <= 12:
                raise ValueError
            if day_value is not None and not 1 <= day_value <= 31:
                raise ValueError
            if day_value is not None and month_value is None:
                raise ValueError
            if month_value is not None and year_value is None:
                raise ValueError
        except (TypeError, ValueError):
            return _error(
                "期望解决时间筛选格式无效",
                status=400,
                code="INVALID_LIST_QUERY",
            )
        if year_value is not None:
            queryset = queryset.filter(expected_resolution_date__year=year_value)
        if month_value is not None:
            queryset = queryset.filter(expected_resolution_date__month=month_value)
        if day_value is not None:
            queryset = queryset.filter(expected_resolution_date__day=day_value)

    workflow_counts = _workflow_counts(queryset)
    if workflow_states:
        workflow_filter = Q(pk__in=[])
        for workflow_state in workflow_states:
            workflow_filter |= _workflow_state_filter(workflow_state)
        queryset = queryset.filter(workflow_filter)

    total = queryset.count()
    total_pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, total_pages)
    start = (page - 1) * page_size
    items = queryset[start:start + page_size]
    can_manage_app = _request_can_manage_app(request)
    return JsonResponse({
        "items": [
            _serialize_help_item(
                item,
                request_user_id=request_user_id,
                can_manage_app=can_manage_app,
            )
            for item in items
        ],
        "page": page,
        "pageSize": page_size,
        "total": total,
        "totalPages": total_pages,
        "workflowCounts": workflow_counts,
    })


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
def help_item(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        include_deleted = str(request.GET.get("includeDeleted") or "").strip().lower() in {"1", "true", "yes"}
        queryset = HelpItem.objects.select_related("category", "pending_cancel_record")
        item = queryset.filter(pk=item_id).first() if include_deleted else queryset.filter(pk=item_id, deleted_at__isnull=True).first()
        if item is None:
            return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")
        request_user_id, _request_name = _request_identity(request)
        return JsonResponse({"item": _serialize_help_item(
            item,
            include_html=True,
            request_user_id=request_user_id,
            can_manage_app=_request_can_manage_app(request),
        )})

    if request.method == "DELETE":
        existing = HelpItem.objects.filter(pk=item_id).first()
        if existing is None:
            return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")
        denied = _help_write_denied(request, existing)
        if denied is not None:
            return denied
        with transaction.atomic():
            item = HelpItem.objects.select_for_update().filter(pk=item_id).first()
            if item.deleted_at is None:
                before = _help_history_values(item)
                deleted_by_user_id, deleted_by_name = _request_identity(request)
                item.deleted_at = timezone.now()
                item.deleted_by_user_id = deleted_by_user_id
                item.deleted_by_name = deleted_by_name
                item.save(update_fields=[
                    "deleted_at", "deleted_by_user_id", "deleted_by_name", "updated_at",
                ])
                _create_help_history(
                    item,
                    HelpHistory.ACTION_DELETE,
                    request,
                    before=before,
                    after=before,
                )
        request_user_id, _request_name = _request_identity(request)
        return JsonResponse({"ok": True, "item": _serialize_help_item(
            item,
            request_user_id=request_user_id,
            can_manage_app=_request_can_manage_app(request),
        )})

    existing = HelpItem.objects.filter(pk=item_id, deleted_at__isnull=True).first()
    if existing is None:
        return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        fields = _normalize_help_payload(payload, partial=True)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_HELP_ITEM")
    if (
        fields.get("category_id")
        and not HelpCategory.objects.filter(pk=fields["category_id"]).exists()
    ):
        return _error("分类不存在，请重新选择", status=400, code="INVALID_HELP_CATEGORY")

    has_collaborator_update = "collaborator_user_ids" in fields
    collaborator_user_ids = fields.pop("collaborator_user_ids", []) if has_collaborator_update else []
    denied = _help_write_denied(request, existing)
    if denied is not None:
        return denied

    try:
        _departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    conflict = _org_revision_conflict(payload, org_revision)
    if conflict is not None:
        return conflict
    employees_by_id = _employee_map(employees)

    request_user_id, _request_name = _request_identity(request)

    with transaction.atomic():
        item = HelpItem.objects.select_for_update().filter(pk=item_id, deleted_at__isnull=True).first()
        if item is None:
            return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")
        before_values = _help_history_values(item)
        helper_user_id = fields.get("helper_user_id", item.helper_user_id)
        employee = employees_by_id.get(helper_user_id)
        if employee is None:
            return _error("帮助负责人不在当前可选人员中，请刷新后重试", status=400, code="INVALID_HELPER")
        fields.update(_employee_snapshot(employee))
        if has_collaborator_update:
            normalized_collaborator_user_ids = [
                helper_user_id,
                *(
                    user_id for user_id in collaborator_user_ids
                    if user_id != helper_user_id
                ),
            ]
            if len(normalized_collaborator_user_ids) > MAX_COLLABORATOR_COUNT:
                return _error(
                    f"协助人最多选择 {MAX_COLLABORATOR_COUNT} 人（含帮助负责人）",
                    status=400,
                    code="INVALID_COLLABORATORS",
                )
            collaborator_users = _resolve_collaborator_users(
                normalized_collaborator_user_ids,
                employees_by_id,
            )
            if collaborator_users is None:
                return _error(
                    "协助人不在当前可选人员中，请刷新后重试",
                    status=400,
                    code="INVALID_COLLABORATORS",
                )
            fields["collaborator_users"] = collaborator_users
        else:
            existing_collaborator_users = _normalize_collaborator_users(item.collaborator_users)
            if helper_user_id != item.helper_user_id:
                existing_collaborator_users = [
                    collaborator for collaborator in existing_collaborator_users
                    if collaborator["userId"] != item.helper_user_id
                ]
            fields["collaborator_users"] = _collaborator_users_with_helper(
                _collaborator_snapshot(employee),
                existing_collaborator_users,
            )
        changed_fields = [
            field_name
            for field_name, value in fields.items()
            if getattr(item, field_name) != value
        ]
        if not changed_fields:
            return JsonResponse({
                "ok": True,
                "changed": False,
                "item": _serialize_help_item(
                    item,
                    include_html=True,
                    request_user_id=request_user_id,
                    can_manage_app=_request_can_manage_app(request),
                ),
            })
        for field_name in changed_fields:
            setattr(item, field_name, fields[field_name])
        item.save(update_fields=[*changed_fields, "updated_at"])
        _create_help_history(
            item,
            HelpHistory.ACTION_UPDATE,
            request,
            before=before_values,
            after=_help_history_values(item),
        )
    return JsonResponse({
        "ok": True,
        "changed": True,
        "item": _serialize_help_item(
            item,
            include_html=True,
            request_user_id=request_user_id,
            can_manage_app=_request_can_manage_app(request),
        ),
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def help_item_attachments(request, item_id: int):
    """List or upload binary attachments for one help item.

    Help item creation and editing intentionally remain JSON APIs.  The
    frontend saves the item first, then uploads an optional video to this
    endpoint once an item id exists.
    """
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    include_deleted = str(request.GET.get("includeDeleted") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    item = HelpItem.objects.filter(pk=item_id).first()
    if item is None or (item.deleted_at and not include_deleted):
        return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")

    request_user_id, _request_name = _request_identity(request)
    can_manage_app = _request_can_manage_app(request)
    if request.method == "GET":
        return JsonResponse({
            "items": _help_attachment_rows(
                item,
                request_user_id=request_user_id,
                can_manage_app=can_manage_app,
            ),
            "itemId": item.pk,
        })

    if item.deleted_at:
        return _error("已删除的求助不能上传附件", status=409, code="ITEM_DELETED")
    denied = _help_write_denied(request, item)
    if denied is not None:
        return denied

    attachment_type = str(
        request.POST.get("attachmentType")
        or request.POST.get("type")
        or VIDEO_ATTACHMENT_TYPE
    ).strip().lower()
    if attachment_type != VIDEO_ATTACHMENT_TYPE:
        return _error(
            "附件类型无效，仅支持视频",
            status=400,
            code="INVALID_ATTACHMENT_TYPE",
        )

    uploads = []
    for file_key in ("file", "attachment", "video"):
        uploads.extend(request.FILES.getlist(file_key))
    if not uploads:
        return _error(
            "请选择要上传的视频",
            status=400,
            code="ATTACHMENT_FILE_REQUIRED",
        )
    if len(uploads) > 1:
        return _error(
            "每条求助只能上传一个视频",
            status=400,
            code="ATTACHMENT_TOO_MANY",
        )
    upload = uploads[0]
    original_name, mime_type, failure = _validate_video_attachment_upload(upload)
    if failure is not None:
        return failure

    actor_id = str(getattr(request, "auth_actor_user_id", "") or "").strip() or request_user_id
    attachment = None
    new_stored_name = ""
    new_storage = None
    try:
        with transaction.atomic():
            locked_item = HelpItem.objects.select_for_update().filter(
                pk=item_id,
                deleted_at__isnull=True,
            ).first()
            if locked_item is None:
                return _error("已删除的求助不能上传附件", status=409, code="ITEM_DELETED")

            # The UI exposes one optional video field.  Locking the parent row
            # serializes concurrent uploads and lets us replace any stale rows
            # without relying on a race-prone delete-then-insert sequence.
            old_attachments = list(
                HelpAttachment.objects.select_for_update().filter(
                    item=locked_item,
                    attachment_type=attachment_type,
                )
            )
            attachment = HelpAttachment(
                item=locked_item,
                attachment_type=attachment_type,
                original_name=original_name,
                mime_type=mime_type,
                size=int(getattr(upload, "size", 0) or 0),
                uploaded_by=request_user_id,
                uploaded_actor_id=actor_id[:64],
            )
            # Save the file before inserting the row so the generated opaque
            # storage key is available for cleanup if the insert fails.
            attachment.file.save(original_name, upload, save=False)
            new_storage = attachment.file.storage
            new_stored_name = attachment.file.name
            old_files = []
            for old_attachment in old_attachments:
                try:
                    old_storage = old_attachment.file.storage
                    old_stored_name = old_attachment.file.name
                except (AttributeError, ValueError, SuspiciousFileOperation):
                    old_storage = None
                    old_stored_name = ""
                if (
                    old_storage is not None
                    and old_stored_name
                    and old_stored_name != new_stored_name
                ):
                    old_files.append((old_storage, old_stored_name))
                old_attachment.delete()

            try:
                attachment.save(force_insert=True)
            except Exception:
                # The transaction restores the old rows on rollback; the
                # newly written storage object is removed by the outer handler.
                raise

            # Do not remove an old file until the replacement row is committed;
            # a rollback must leave the previous attachment usable.
            for old_storage, old_stored_name in old_files:
                transaction.on_commit(
                    lambda storage=old_storage, stored_name=old_stored_name: _delete_help_stored_file(
                        storage,
                        stored_name,
                    )
                )
        # The transaction and its commit callbacks completed; the new file is
        # now owned by the persisted attachment row and must not be cleaned up
        # by the exception path below.
        new_stored_name = ""
        new_storage = None
    except Exception:
        # A storage write happens before the database transaction.  If any
        # later operation fails, remove that orphaned new file immediately.
        if attachment is not None and new_stored_name:
            _delete_help_attachment_file(attachment)
        elif new_stored_name and new_storage is not None:
            _delete_help_stored_file(new_storage, new_stored_name)
        # Do not leak a low-level storage/database exception to the caller.
        # Validation failures have already returned the precise API error.
        return _error("视频附件保存失败，请稍后重试", status=500, code="ATTACHMENT_SAVE_FAILED")

    return JsonResponse({
        "ok": True,
        "item": _serialize_help_attachment(
            attachment,
            request_user_id=request_user_id,
            can_manage_app=can_manage_app,
        ),
    }, status=201)


@require_GET
def help_attachment_content(request, attachment_id: int):
    """Stream an attachment after the normal app authentication check."""
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    include_deleted = str(request.GET.get("includeDeleted") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    attachment = HelpAttachment.objects.select_related("item").filter(
        pk=attachment_id,
    ).first()
    if attachment is None or (
        attachment.item.deleted_at and not include_deleted
    ):
        return _error("附件不存在", status=404, code="ATTACHMENT_NOT_FOUND")

    try:
        file_handle = attachment.file.open("rb")
    except (FileNotFoundError, OSError, ValueError, SuspiciousFileOperation):
        return _error("附件文件不存在", status=404, code="ATTACHMENT_FILE_NOT_FOUND")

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
    return response


@csrf_exempt
@require_http_methods(["DELETE"])
def help_attachment_item(request, attachment_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    attachment = HelpAttachment.objects.select_related("item").filter(
        pk=attachment_id,
    ).first()
    if attachment is None:
        # DELETE is intentionally idempotent.  A stale form may retry after a
        # replacement upload or another tab may have removed the row already;
        # neither case should turn a completed user action into an error.
        return JsonResponse({
            "ok": True,
            "deleted": False,
            "attachmentId": attachment_id,
        })
    if attachment.item.deleted_at:
        return _error("已删除的求助不能修改附件", status=409, code="ITEM_DELETED")
    denied = _help_write_denied(request, attachment.item)
    if denied is not None:
        return denied

    request_user_id, _request_name = _request_identity(request)
    can_manage_app = _request_can_manage_app(request)
    with transaction.atomic():
        locked_attachment = HelpAttachment.objects.select_related("item").select_for_update().filter(
            pk=attachment_id,
        ).first()
        if locked_attachment is None:
            return JsonResponse({
                "ok": True,
                "deleted": False,
                "attachmentId": attachment_id,
            })
        if locked_attachment.item.deleted_at:
            return _error("已删除的求助不能修改附件", status=409, code="ITEM_DELETED")
        denied = _help_write_denied(request, locked_attachment.item)
        if denied is not None:
            return denied
        storage = locked_attachment.file.storage
        stored_name = locked_attachment.file.name
        locked_attachment.delete()
        if stored_name:
            transaction.on_commit(
                lambda storage=storage, stored_name=stored_name: _delete_help_stored_file(
                    storage,
                    stored_name,
                )
            )

    return JsonResponse({
        "ok": True,
        "deleted": True,
        "attachmentId": attachment_id,
        "requestUserId": request_user_id,
        "canManageApp": can_manage_app,
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def help_item_process_records(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    existing = HelpItem.objects.filter(pk=item_id).first()
    if existing is None:
        return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")

    if request.method == "GET":
        page = _positive_int(request.GET.get("page"), 1, maximum=100_000)
        page_size = _positive_int(request.GET.get("pageSize"), 20, maximum=50)
        queryset = HelpProcessRecord.objects.filter(item_id=item_id)
        total = queryset.count()
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        rows = queryset[start:start + page_size]
        return JsonResponse({
            "items": [_serialize_help_process_record(record) for record in rows],
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": total_pages,
        })

    if existing.deleted_at:
        return _error("已删除的求助不能继续登记帮助", status=409, code="ITEM_DELETED")

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    action = str(payload.get("action") or "").strip().lower()
    allowed_actions = {
        value for value, _label in HelpProcessRecord.ACTION_CHOICES
        if value != HelpProcessRecord.ACTION_CREATED
    }
    if action not in allowed_actions:
        return _error("帮助操作无效", status=400, code="INVALID_PROCESS_ACTION")
    request_user_id, request_name = _request_identity(request)
    can_manage_app = _request_can_manage_app(request)
    transfer_employee = None
    expected_helper_user_id = ""
    if action == HelpProcessRecord.ACTION_TRANSFERRED:
        if request_user_id != existing.helper_user_id and not can_manage_app:
            return _error(
                "只有当前帮助负责人或应用管理员可以转交求助",
                status=403,
                code="PROCESS_ACTION_FORBIDDEN",
            )
        raw_expected_helper_user_id = payload.get("expectedHelperUserId")
        if not isinstance(raw_expected_helper_user_id, str):
            return _error(
                "缺少当前帮助负责人标识，请刷新后重试",
                status=400,
                code="EXPECTED_HELPER_REQUIRED",
            )
        expected_helper_user_id = raw_expected_helper_user_id.strip()
        if not expected_helper_user_id:
            return _error(
                "缺少当前帮助负责人标识，请刷新后重试",
                status=400,
                code="EXPECTED_HELPER_REQUIRED",
            )
        if len(expected_helper_user_id) > MAX_USER_ID_LENGTH:
            return _error(
                "当前帮助负责人标识无效，请刷新后重试",
                status=400,
                code="INVALID_EXPECTED_HELPER",
            )
        raw_helper_user_id = payload.get("helperUserId")
        if not isinstance(raw_helper_user_id, str):
            return _error("请选择新帮助负责人", status=400, code="INVALID_HELPER")
        transfer_helper_user_id = raw_helper_user_id.strip()
        if not transfer_helper_user_id:
            return _error("请选择新帮助负责人", status=400, code="INVALID_HELPER")
        if len(transfer_helper_user_id) > MAX_USER_ID_LENGTH:
            return _error("帮助负责人标识无效", status=400, code="INVALID_HELPER")

        try:
            _departments, employees, org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            return _org_error(exc)
        transfer_employee = _employee_map(employees).get(transfer_helper_user_id)
        content_html = ""
        content_text = ""
    else:
        content_value = payload.get("contentHtml", "")
        if not isinstance(content_value, str):
            return _error("请填写帮助说明", status=400, code="INVALID_PROCESS_CONTENT")
        try:
            content_html, content_text = _sanitize_process_content_html(
                content_value,
                allow_empty=action == HelpProcessRecord.ACTION_ACCEPTED,
            )
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_PROCESS_CONTENT")

    expected_stage = str(payload.get("expectedWorkflowStage") or "").strip().lower()
    with transaction.atomic():
        item = HelpItem.objects.select_for_update().filter(
            pk=item_id,
            deleted_at__isnull=True,
        ).first()
        if item is None:
            return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")
        if not expected_stage or expected_stage != item.workflow_stage:
            return _error(
                "求助状态已发生变化，请刷新后重试",
                status=409,
                code="WORKFLOW_STATE_CHANGED",
                item=_serialize_help_item(
                    item,
                    include_html=True,
                    request_user_id=request_user_id,
                    can_manage_app=can_manage_app,
                ),
            )

        if (
            action == HelpProcessRecord.ACTION_TRANSFERRED
            and expected_helper_user_id != item.helper_user_id
        ):
            return _error(
                "帮助负责人已发生变化，请刷新后重试",
                status=409,
                code="HELPER_CHANGED",
                item=_serialize_help_item(
                    item,
                    include_html=True,
                    request_user_id=request_user_id,
                    can_manage_app=can_manage_app,
                ),
            )

        available_actions = _available_process_actions(
            item,
            request_user_id,
            can_manage_app=can_manage_app,
        )
        if action not in available_actions:
            if action == HelpProcessRecord.ACTION_TRANSFERRED:
                is_transfer_actor = bool(
                    request_user_id == item.helper_user_id or can_manage_app
                )
                return _error(
                    (
                        "当前求助状态不能转交帮助负责人"
                        if is_transfer_actor
                        else "只有当前帮助负责人或应用管理员可以转交求助"
                    ),
                    status=409 if is_transfer_actor else 403,
                    code=(
                        "PROCESS_ACTION_NOT_AVAILABLE"
                        if is_transfer_actor
                        else "PROCESS_ACTION_FORBIDDEN"
                    ),
                )
            is_participant = _can_register_help_progress(item, request_user_id)
            return _error(
                "当前账号没有执行该操作的权限" if not is_participant else "当前求助状态不能执行该操作",
                status=403 if not is_participant else 409,
                code="PROCESS_ACTION_FORBIDDEN" if not is_participant else "PROCESS_ACTION_NOT_AVAILABLE",
            )

        if action == HelpProcessRecord.ACTION_TRANSFERRED:
            conflict = _org_revision_conflict(payload, org_revision)
            if conflict is not None:
                return conflict
            if transfer_employee is None:
                return _error(
                    "帮助负责人不在当前可选人员中，请刷新后重试",
                    status=400,
                    code="INVALID_HELPER",
                )

        pending_record = item.pending_cancel_record if item.pending_cancel_record_id else None
        if action in {
            HelpProcessRecord.ACTION_CANCEL_APPROVED,
            HelpProcessRecord.ACTION_CANCEL_REJECTED,
        }:
            try:
                expected_request_id = int(payload.get("expectedCancelRequestId") or 0)
            except (TypeError, ValueError):
                expected_request_id = 0
            if not pending_record or expected_request_id != pending_record.pk:
                return _error(
                    "取消申请已发生变化，请刷新后重试",
                    status=409,
                    code="CANCEL_REQUEST_CHANGED",
                )

        from_stage = item.workflow_stage
        to_stage = from_stage
        before_values = _help_history_values(item)
        next_values = {}
        if action == HelpProcessRecord.ACTION_TRANSFERRED:
            new_helper = _employee_snapshot(transfer_employee)
            if new_helper["helper_user_id"] == item.helper_user_id:
                return _error(
                    "新帮助负责人不能与当前帮助负责人相同",
                    status=400,
                    code="HELPER_UNCHANGED",
                )
            old_helper_user_id = item.helper_user_id
            old_helper_name = item.helper_name or old_helper_user_id
            retained_collaborator_users = [
                collaborator
                for collaborator in _normalize_collaborator_users(item.collaborator_users)
                if collaborator["userId"] != old_helper_user_id
            ]
            next_values.update({
                **new_helper,
                "collaborator_users": _collaborator_users_with_helper(
                    _collaborator_snapshot(transfer_employee),
                    retained_collaborator_users,
                ),
            })
            new_helper_name = new_helper["helper_name"]
            content_text = f"帮助负责人由 {old_helper_name} 转交给 {new_helper_name}"
            content_html = f"<p>{escape(content_text)}</p>"
        elif action == HelpProcessRecord.ACTION_ACCEPTED:
            to_stage = HelpItem.WORKFLOW_STAGE_HELPING
        elif action == HelpProcessRecord.ACTION_RESOLUTION_SUBMITTED:
            to_stage = HelpItem.WORKFLOW_STAGE_RESOLUTION_PENDING
        elif action == HelpProcessRecord.ACTION_RETURNED:
            to_stage = HelpItem.WORKFLOW_STAGE_HELPING
        elif action == HelpProcessRecord.ACTION_RESOLUTION_CONFIRMED:
            to_stage = HelpItem.WORKFLOW_STAGE_RESOLVED
        elif action in {
            HelpProcessRecord.ACTION_CANCEL_APPROVED,
            HelpProcessRecord.ACTION_CANCELLED_BY_REQUESTER,
        }:
            to_stage = HelpItem.WORKFLOW_STAGE_CANCELLED

        if to_stage != from_stage:
            next_values.update({
                "workflow_stage": to_stage,
                "cancellation_reason": (
                    pending_record.content_text
                    if action == HelpProcessRecord.ACTION_CANCEL_APPROVED and pending_record
                    else content_text if to_stage == HelpItem.WORKFLOW_STAGE_CANCELLED else ""
                ),
            })

        record = None
        if action == HelpProcessRecord.ACTION_CANCEL_REQUESTED:
            record = HelpProcessRecord.objects.create(
                item=item,
                action=action,
                from_stage=from_stage,
                to_stage=from_stage,
                content_html=content_html,
                content_text=content_text,
                actor_user_id=request_user_id,
                actor_name=request_name,
            )
            next_values.update({
                "pending_cancel_record": record,
                "pending_cancel_from_stage": from_stage,
            })
        elif action in {
            HelpProcessRecord.ACTION_CANCEL_APPROVED,
            HelpProcessRecord.ACTION_CANCEL_REJECTED,
        }:
            next_values.update({
                "pending_cancel_record": None,
                "pending_cancel_from_stage": "",
            })

        changed_fields = []
        for field_name, value in next_values.items():
            current_value = getattr(item, field_name)
            if current_value != value:
                setattr(item, field_name, value)
                changed_fields.append(field_name)

        item.updated_at = timezone.now()
        item.save(update_fields=[*changed_fields, "updated_at"])

        if record is None:
            record = HelpProcessRecord.objects.create(
                item=item,
                action=action,
                from_stage=from_stage,
                to_stage=to_stage,
                content_html=content_html,
                content_text=content_text,
                actor_user_id=request_user_id,
                actor_name=request_name,
            )

        if to_stage != from_stage or action == HelpProcessRecord.ACTION_TRANSFERRED:
            _create_help_history(
                item,
                HelpHistory.ACTION_UPDATE,
                request,
                before=before_values,
                after=_help_history_values(item),
            )

    return JsonResponse({
        "ok": True,
        "record": _serialize_help_process_record(record),
        "item": _serialize_help_item(
            item,
            include_html=True,
            request_user_id=request_user_id,
            can_manage_app=can_manage_app,
        ),
    }, status=201)


@csrf_exempt
@require_POST
def restore_help_item(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    item = HelpItem.objects.filter(pk=item_id).first()
    if item is None:
        return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")
    if not item.deleted_at:
        return JsonResponse({
            "ok": True,
            "changed": False,
            "item": _serialize_help_item(
                item,
                request_user_id=_request_identity(request)[0],
                can_manage_app=_request_can_manage_app(request),
            ),
        })
    denied = _help_write_denied(request, item)
    if denied is not None:
        return denied
    with transaction.atomic():
        item = HelpItem.objects.select_for_update().filter(pk=item_id).first()
        if item is None:
            return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")
        before = _help_history_values(item)
        item.deleted_at = None
        item.deleted_by_user_id = ""
        item.deleted_by_name = ""
        item.save(update_fields=["deleted_at", "deleted_by_user_id", "deleted_by_name", "updated_at"])
        _create_help_history(
            item,
            HelpHistory.ACTION_RESTORE,
            request,
            before=before,
            after=before,
        )
    request_user_id, _request_name = _request_identity(request)
    return JsonResponse({
        "ok": True,
        "changed": True,
        "item": _serialize_help_item(
            item,
            request_user_id=request_user_id,
            can_manage_app=_request_can_manage_app(request),
        ),
    })


@csrf_exempt
@require_http_methods(["DELETE"])
def purge_help_item(request, item_id: int):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied
    with transaction.atomic():
        item = HelpItem.objects.select_for_update().filter(
            pk=item_id,
            deleted_at__isnull=False,
        ).first()
        if item is None:
            return _error("回收站中不存在这条求助", status=404, code="ITEM_NOT_FOUND")

        # Django's cascade removes attachment rows but intentionally leaves
        # FileField objects in storage.  Capture them before deleting the item
        # and remove the physical files only after the database commit.
        attachment_files = []
        for attachment in HelpAttachment.objects.select_for_update().filter(item=item):
            try:
                storage = attachment.file.storage
                stored_name = attachment.file.name
            except (AttributeError, ValueError, SuspiciousFileOperation):
                storage = None
                stored_name = ""
            if storage is not None and stored_name:
                attachment_files.append((storage, stored_name))
        item.delete()
        for storage, stored_name in attachment_files:
            transaction.on_commit(
                lambda storage=storage, stored_name=stored_name: _delete_help_stored_file(
                    storage,
                    stored_name,
                )
            )
    return JsonResponse({"ok": True, "deleted": True, "itemId": item_id})


@require_GET
def help_item_history(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if not HelpItem.objects.filter(pk=item_id).exists():
        return _error("求助记录不存在", status=404, code="ITEM_NOT_FOUND")
    page_size = _positive_int(request.GET.get("pageSize"), 50, maximum=100)
    rows = HelpHistory.objects.filter(item_id=item_id)[:page_size]
    return JsonResponse({
        "items": [_serialize_help_history(item) for item in rows],
        "pageSize": page_size,
    })


@require_GET
def employee_directory(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    keyword = str(request.GET.get("keyword") or "").strip()
    if len(keyword) > MAX_EMPLOYEE_SEARCH_LENGTH:
        return _error(
            f"员工搜索关键字不能超过 {MAX_EMPLOYEE_SEARCH_LENGTH} 个字符",
            status=400,
            code="INVALID_DIRECTORY_QUERY",
        )
    limit = _positive_int(request.GET.get("limit"), 20, maximum=100)
    try:
        offset = max(0, int(request.GET.get("offset") or 0))
    except (TypeError, ValueError):
        offset = 0
    try:
        items, total, org_revision = search_auth_employees(
            keyword,
            limit=limit,
            offset=offset,
        )
    except AuthOrgClientError as exc:
        return _org_error(exc)
    return JsonResponse({
        "items": items,
        "total": total,
        "count": len(items),
        "limit": limit,
        "offset": offset,
        "orgRevision": org_revision,
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def permissions_collection(request):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied

    if request.method == "GET":
        items, revision = _permission_configuration_snapshot()
        return JsonResponse({
            "items": items,
            "revision": revision,
        })

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    items = payload.get("items")
    if not isinstance(items, list):
        return _error("权限数据格式错误", status=400, code="INVALID_PERMISSION_ITEMS")

    try:
        departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    conflict = _org_revision_conflict(payload, org_revision)
    if conflict is not None:
        return conflict

    with transaction.atomic():
        revision_state, conflict = _lock_configuration_revision(payload)
        if conflict is not None:
            return conflict
        try:
            saved_items = replace_app_permission_rules(
                items,
                departments=departments,
                employees=employees,
                actor_user_id=getattr(request, "auth_user_id", ""),
            )
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_PERMISSION_RULE")
        next_revision = _advance_configuration_revision(revision_state)

    return JsonResponse({
        "ok": True,
        "items": saved_items,
        "revision": next_revision,
        "orgRevision": org_revision,
    })


@require_GET
def permission_directory(request):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied
    try:
        departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    return JsonResponse({
        "departments": build_auth_department_tree(departments),
        "roles": [],
        "employees": employees,
        "directorySource": "auth",
        "orgRevision": org_revision,
    })
