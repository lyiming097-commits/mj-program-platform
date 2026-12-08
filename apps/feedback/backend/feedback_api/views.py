from __future__ import annotations

from datetime import date, datetime
from html import escape
from html.parser import HTMLParser
import json
import mimetypes
from pathlib import Path
import re
from urllib.parse import urlsplit

from django.core.exceptions import SuspiciousFileOperation
from django.db import IntegrityError, connection, transaction
from django.db.models import Count, F, Max, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce, Substr
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import (
    AppConfigurationRevision,
    FeedbackCategory,
    FeedbackAttachment,
    FeedbackFollow,
    FeedbackHistory,
    FeedbackItem,
    FeedbackProcessRecord,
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
from .recent_selections import recent_feedback_selections, remember_feedback_selections
from .notifications import enqueue_notification, enqueue_process_notification


APP_CONFIGURATION_PERMISSIONS = "permissions"
MAX_PASTED_IMAGE_FILE_SIZE = 8 * 1024 * 1024
MAX_INLINE_IMAGE_DATA_URL_LENGTH = ((MAX_PASTED_IMAGE_FILE_SIZE + 2) // 3) * 4 + 32
MAX_DETAIL_HTML_LENGTH = 40 * 1024 * 1024
MAX_FEEDBACK_SEARCH_LENGTH = 200
MAX_FEEDBACK_TITLE_SUGGESTIONS = 3
MAX_FEEDBACK_APP_ID_LENGTH = 64
MAX_FEEDBACK_SOURCE_ID_LENGTH = 255
MAX_FEEDBACK_APP_ITEMS = 100
MAX_FEEDBACK_APP_ITEMS_OFFSET = 1_000_000
MAX_FEEDBACK_APP_SOURCE_SUMMARIES = 100
MAX_FEEDBACK_APP_DETAIL_EXCERPT_LENGTH = 500
FEEDBACK_APP_ID_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
MAX_CATEGORY_NAME_LENGTH = 80
MAX_EMPLOYEE_SEARCH_LENGTH = 100
MAX_USER_ID_LENGTH = 64
MAX_EXECUTOR_COUNT = 50
MAX_VIDEO_ATTACHMENT_SIZE = 200 * 1024 * 1024
VIDEO_ATTACHMENT_MIME_TYPES = {
    ".mp4": frozenset({"video/mp4"}),
    ".mov": frozenset({"video/quicktime", "video/mp4"}),
    ".webm": frozenset({"video/webm"}),
}
VIDEO_ATTACHMENT_TYPE = FeedbackAttachment.ATTACHMENT_TYPE_VIDEO
RICH_TEXT_BLOCK_TAGS = frozenset({"blockquote", "div", "h2", "h3", "li", "ol", "p", "pre", "ul"})
ACTIVE_WORKFLOW_STAGES = frozenset({
    FeedbackItem.WORKFLOW_STAGE_LEADER_INTERVENTION,
    FeedbackItem.WORKFLOW_STAGE_REVIEW,
    FeedbackItem.WORKFLOW_STAGE_PROCESSING,
    FeedbackItem.WORKFLOW_STAGE_COMPLETED,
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


class _FeedbackRichTextSanitizer(HTMLParser):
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
    sanitizer = _FeedbackRichTextSanitizer()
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


def _sanitize_feedback_html(value: str) -> tuple[str, str]:
    return _sanitize_rich_text_html(value, field_label="详情", allow_empty=False)


def _sanitize_processing_result_html(value: str) -> tuple[str, str]:
    safe_html, result_text = _sanitize_rich_text_html(
        value,
        field_label="处理结果",
        allow_empty=True,
    )
    return (safe_html if result_text else ""), result_text


def _sanitize_process_content_html(value: str, *, allow_empty: bool = False) -> tuple[str, str]:
    return _sanitize_rich_text_html(
        value,
        field_label="处理说明",
        allow_empty=allow_empty,
    )


def _rich_text_has_content(value: str) -> bool:
    extractor = _RichTextPlainTextExtractor()
    try:
        extractor.feed(str(value or ""))
        extractor.close()
    except Exception:
        return False
    return bool(extractor.text())


def _normalize_feedback_app_id(value, *, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError("应用标识格式无效")
    app_id = value.strip()
    if not app_id:
        if required:
            raise ValueError("应用标识不能为空")
        return ""
    if (
        len(app_id) > MAX_FEEDBACK_APP_ID_LENGTH
        or FEEDBACK_APP_ID_PATTERN.fullmatch(app_id) is None
    ):
        raise ValueError("应用标识格式无效")
    return app_id


def _normalize_feedback_source_id(value) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError("来源位置标识格式无效")
    source_id = value.strip()
    if len(source_id) > MAX_FEEDBACK_SOURCE_ID_LENGTH:
        raise ValueError(
            f"来源位置标识不能超过 {MAX_FEEDBACK_SOURCE_ID_LENGTH} 个字符"
        )
    if any(ord(character) < 32 or ord(character) == 127 for character in source_id):
        raise ValueError("来源位置标识格式无效")
    return source_id


def _normalize_feedback_payload(
    payload: dict,
    *,
    partial: bool,
    require_category: bool = True,
) -> dict:
    fields = {}
    if partial and {"appId", "sourceId"}.intersection(payload):
        raise ValueError("提议来源创建后不能修改")
    if partial and {"isProcessed", "processingResultHtml"}.intersection(payload):
        raise ValueError("请在处理过程中登记任务操作")
    if not partial:
        app_id = _normalize_feedback_app_id(payload.get("appId"))
        source_id = _normalize_feedback_source_id(payload.get("sourceId"))
        if source_id and not app_id:
            raise ValueError("填写来源位置标识时必须同时填写应用标识")
        fields.update({
            "app_id": app_id,
            "source_id": source_id,
        })
    if not partial or "categoryId" in payload:
        raw_category_id = payload.get("categoryId")
        if raw_category_id is None or (
            isinstance(raw_category_id, str) and not raw_category_id.strip()
        ):
            if require_category:
                raise ValueError("请选择分类")
            category_id = None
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
        detail_html, detail_text = _sanitize_feedback_html(payload["detailHtml"])
        fields["detail_html"] = detail_html
        fields["detail_text"] = detail_text

    if not partial or "assigneeUserId" in payload:
        raw_assignee_user_id = payload.get("assigneeUserId")
        if not isinstance(raw_assignee_user_id, str):
            raise ValueError("请选择负责人")
        assignee_user_id = raw_assignee_user_id.strip()
        if not assignee_user_id:
            raise ValueError("请选择负责人")
        if len(assignee_user_id) > MAX_USER_ID_LENGTH:
            raise ValueError("负责人标识无效")
        fields["assignee_user_id"] = assignee_user_id

    if not partial or "executorUserIds" in payload:
        raw_executor_user_ids = payload.get("executorUserIds", [])
        if raw_executor_user_ids is None:
            raw_executor_user_ids = []
        if not isinstance(raw_executor_user_ids, list):
            raise ValueError("执行人格式无效")
        executor_user_ids = []
        seen_executor_user_ids = set()
        for raw_user_id in raw_executor_user_ids:
            if not isinstance(raw_user_id, str):
                raise ValueError("执行人格式无效")
            user_id = raw_user_id.strip()
            if not user_id or len(user_id) > MAX_USER_ID_LENGTH:
                raise ValueError("执行人标识无效")
            if user_id in seen_executor_user_ids:
                continue
            seen_executor_user_ids.add(user_id)
            executor_user_ids.append(user_id)
        if len(executor_user_ids) > MAX_EXECUTOR_COUNT:
            raise ValueError(f"执行人最多选择 {MAX_EXECUTOR_COUNT} 人")
        fields["executor_user_ids"] = executor_user_ids

    if not partial or "expectedCompletionDate" in payload:
        expected_completion_date = payload.get("expectedCompletionDate")
        if expected_completion_date in (None, ""):
            fields["expected_completion_date"] = None
        elif not isinstance(expected_completion_date, str):
            raise ValueError("期望完成时间格式无效")
        else:
            normalized_date = expected_completion_date.strip()
            try:
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized_date):
                    raise ValueError
                fields["expected_completion_date"] = date.fromisoformat(normalized_date)
            except ValueError as exc:
                raise ValueError("期望完成时间格式无效") from exc

    if partial and not fields:
        raise ValueError("没有可更新的字段")
    return fields


def _can_register_feedback_progress(item: FeedbackItem, request_user_id: str) -> bool:
    if not request_user_id:
        return False
    if request_user_id in {item.creator_user_id, item.assignee_user_id}:
        return True
    return any(
        executor["userId"] == request_user_id
        for executor in _item_executor_users(item)
    )


def _available_process_actions(
    item: FeedbackItem,
    request_user_id: str,
    *,
    can_manage_app: bool = False,
) -> list[str]:
    if item.deleted_at or item.workflow_stage not in ACTIVE_WORKFLOW_STAGES or item.workflow_status == FeedbackItem.WORKFLOW_STATUS_ABORTED:
        return []

    if item.workflow_stage == FeedbackItem.WORKFLOW_STAGE_LEADER_INTERVENTION:
        return [
            FeedbackProcessRecord.ACTION_INTERVENTION_CONTINUED,
            FeedbackProcessRecord.ACTION_INTERVENTION_ABANDONED,
        ] if request_user_id and request_user_id == item.intervention_user_id else []

    is_creator = bool(request_user_id and request_user_id == item.creator_user_id)
    is_assignee = bool(request_user_id and request_user_id == item.assignee_user_id)
    can_transfer = bool(
        (is_assignee or can_manage_app)
        and item.workflow_stage in {
            FeedbackItem.WORKFLOW_STAGE_REVIEW,
            FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        }
    )
    can_register_progress = _can_register_feedback_progress(item, request_user_id)
    actions = []
    if is_creator or is_assignee:
        actions.append(FeedbackProcessRecord.ACTION_INTERVENTION_REQUESTED)
    if item.pending_abort_record_id:
        if is_creator:
            actions.extend([
                FeedbackProcessRecord.ACTION_ABORT_APPROVED,
                FeedbackProcessRecord.ACTION_ABORT_REJECTED,
            ])
        if can_register_progress:
            actions.append(FeedbackProcessRecord.ACTION_PROGRESS)
        return actions

    if not is_creator and not is_assignee:
        actions = [FeedbackProcessRecord.ACTION_PROGRESS] if can_register_progress else []
        if can_transfer:
            actions.append(FeedbackProcessRecord.ACTION_TRANSFERRED)
        return actions

    if item.workflow_stage == FeedbackItem.WORKFLOW_STAGE_REVIEW and is_assignee:
        actions.append(FeedbackProcessRecord.ACTION_ACCEPTED)
    elif item.workflow_stage == FeedbackItem.WORKFLOW_STAGE_PROCESSING and is_assignee:
        actions.append(FeedbackProcessRecord.ACTION_COMPLETED)
    elif item.workflow_stage == FeedbackItem.WORKFLOW_STAGE_COMPLETED and is_creator:
        actions.extend([
            FeedbackProcessRecord.ACTION_RETURNED,
            FeedbackProcessRecord.ACTION_ARCHIVED,
        ])

    if can_transfer:
        actions.append(FeedbackProcessRecord.ACTION_TRANSFERRED)
    actions.append(FeedbackProcessRecord.ACTION_PROGRESS)
    if is_creator:
        actions.append(FeedbackProcessRecord.ACTION_ABORTED_BY_CREATOR)
    elif is_assignee:
        actions.append(FeedbackProcessRecord.ACTION_ABORT_REQUESTED)
    return actions


def _serialize_feedback_process_record(record: FeedbackProcessRecord) -> dict:
    stage_labels = dict(FeedbackItem.WORKFLOW_STAGE_CHOICES)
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
        "targetUserId": record.target_user_id,
        "targetName": record.target_name,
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


def _validate_video_attachment_upload(upload, *, max_size=20 * 1024 * 1024) -> tuple[str, str, JsonResponse | None]:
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
    if size > max_size:
        return "", "", _error(
            f"视频附件不能超过{max_size // (1024 * 1024)}MB",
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


def _serialize_feedback_attachment(
    attachment: FeedbackAttachment,
    *,
    request_user_id: str = "",
    can_manage_app: bool = False,
) -> dict:
    item = getattr(attachment, "item", None)
    creator_user_id = str(getattr(item, "creator_user_id", "") or "").strip()
    content_url = f"/api/feedback/attachments/{attachment.pk}/content"
    return {
        "id": attachment.pk,
        "itemId": attachment.item_id,
        "attachmentType": attachment.attachment_type,
        "attachmentTypeLabel": attachment.get_attachment_type_display(),
        # `type`/`typeLabel` keep the response convenient for generic file
        # controls while `attachmentType` remains the canonical field name.
        "type": attachment.attachment_type,
        "typeLabel": attachment.get_attachment_type_display(),
        "originalName": attachment.original_name,
        "mimeType": attachment.mime_type,
        "size": attachment.size,
        "uploadedBy": attachment.uploaded_by,
        "uploadedActorId": attachment.uploaded_actor_id,
        "createdAt": attachment.created_at.isoformat() if attachment.created_at else "",
        "contentUrl": content_url,
        "downloadUrl": f"{content_url}?download=1",
        "url": content_url,
        "canDelete": bool(
            can_manage_app
            or (request_user_id and request_user_id == creator_user_id)
        ),
    }


def _feedback_attachment_rows(
    item: FeedbackItem,
    *,
    request_user_id: str = "",
    can_manage_app: bool = False,
) -> list[dict]:
    rows = FeedbackAttachment.objects.filter(item_id=item.pk).select_related("item")
    return [
        _serialize_feedback_attachment(
            attachment,
            request_user_id=request_user_id,
            can_manage_app=can_manage_app,
        )
        for attachment in rows
    ]


def _delete_feedback_attachment_file(attachment: FeedbackAttachment) -> None:
    """Best-effort physical file cleanup for a deleted attachment row."""
    try:
        storage = attachment.file.storage
        stored_name = attachment.file.name
    except (AttributeError, ValueError, SuspiciousFileOperation):
        return
    if not stored_name:
        return
    _delete_feedback_stored_file(storage, stored_name)


def _delete_feedback_stored_file(storage, stored_name: str) -> None:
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


def _feedback_last_action_at(item: FeedbackItem):
    """Only workflow records reset the elapsed time; content edits do not."""
    if hasattr(item, "last_action_at"):
        return item.last_action_at or item.created_at
    return (
        item.process_records.order_by("-created_at", "-id")
        .values_list("created_at", flat=True).first()
        or item.created_at
    )


def _feedback_actual_completion_at(item: FeedbackItem):
    """Return the latest archive action time for detail responses.

    Archive actions are the source of truth for completion.  Keeping this
    derived from the process log also preserves the timestamp for existing
    records without requiring a data migration.
    """
    return (
        FeedbackProcessRecord.objects
        .filter(
            Q(action=FeedbackProcessRecord.ACTION_ARCHIVED)
            | Q(to_stage=FeedbackItem.WORKFLOW_STAGE_ARCHIVED),
            item_id=item.pk,
        )
        .order_by("-created_at", "-id")
        .values_list("created_at", flat=True)
        .first()
    )


def _feedback_workflow_state(item: FeedbackItem) -> str:
    if item.pending_abort_record_id:
        return FeedbackItem.WORKFLOW_STATE_PENDING_ABORT
    if (
        item.workflow_stage == FeedbackItem.WORKFLOW_STAGE_ABORTED
        or item.workflow_status == FeedbackItem.WORKFLOW_STATUS_ABORTED
    ):
        return FeedbackItem.WORKFLOW_STAGE_ABORTED
    return item.workflow_stage


def _workflow_state_filter(workflow_state: str) -> Q:
    if workflow_state == FeedbackItem.WORKFLOW_STATE_PENDING_ABORT:
        return Q(pending_abort_record__isnull=False)

    without_pending_abort = Q(pending_abort_record__isnull=True)
    if workflow_state == FeedbackItem.WORKFLOW_STAGE_ABORTED:
        return without_pending_abort & (
            Q(workflow_stage=FeedbackItem.WORKFLOW_STAGE_ABORTED)
            | Q(workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED)
        )
    return (
        without_pending_abort
        & Q(workflow_stage=workflow_state)
        & ~Q(workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED)
    )


def _non_aborted_task_filter() -> Q:
    return (
        ~Q(workflow_stage=FeedbackItem.WORKFLOW_STAGE_ABORTED)
        & ~Q(workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED)
    )


def _unfinished_task_filter() -> Q:
    return (
        _non_aborted_task_filter()
        & ~Q(workflow_stage=FeedbackItem.WORKFLOW_STAGE_ARCHIVED)
    )


def _creator_confirmation_filter(user_id: str) -> Q:
    return Q(creator_user_id=user_id) & (
        Q(
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_COMPLETED,
            pending_abort_record__isnull=True,
        )
        | Q(pending_abort_record__isnull=False)
    )


def _awaiting_confirmation_filter(user_id: str) -> Q:
    return (
        Q(
            assignee_user_id=user_id,
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_REVIEW,
            pending_abort_record__isnull=True,
        )
        | _creator_confirmation_filter(user_id)
        | Q(workflow_stage=FeedbackItem.WORKFLOW_STAGE_LEADER_INTERVENTION, intervention_user_id=user_id)
    )


def _in_progress_filter(user_id: str) -> Q:
    return Q(
        assignee_user_id=user_id,
        workflow_stage=FeedbackItem.WORKFLOW_STAGE_PROCESSING,
        pending_abort_record__isnull=True,
    )


def _workflow_counts(queryset) -> dict[str, int]:
    aggregates = queryset.aggregate(**{
        f"state_{state}": Count("id", filter=_workflow_state_filter(state))
        for state, _label in FeedbackItem.WORKFLOW_STATE_CHOICES
    })
    return {
        state: int(aggregates.get(f"state_{state}") or 0)
        for state, _label in FeedbackItem.WORKFLOW_STATE_CHOICES
    }


def _feedback_follow_snapshot(
    item: FeedbackItem,
    request_user_id: str,
) -> tuple[bool, datetime | None, datetime | None]:
    if not request_user_id:
        return False, None, None

    if hasattr(item, "current_user_follow_id"):
        return (
            item.current_user_follow_id is not None,
            getattr(item, "current_user_followed_at", None),
            getattr(item, "current_user_follow_read_at", None),
        )

    follow = (
        FeedbackFollow.objects
        .filter(item_id=item.pk, user_id=request_user_id)
        .only("id", "followed_at", "read_at")
        .first()
    )
    if follow is None:
        return False, None, None
    return True, follow.followed_at, follow.read_at


def _serialize_feedback_follow(
    follow: FeedbackFollow | None,
    item: FeedbackItem,
) -> dict:
    is_followed = follow is not None
    is_completed = bool(
        item.workflow_stage == FeedbackItem.WORKFLOW_STAGE_ARCHIVED
        and item.workflow_status != FeedbackItem.WORKFLOW_STATUS_ABORTED
    )
    read_at = follow.read_at if follow else None
    return {
        "isFollowed": is_followed,
        "followUnread": bool(is_followed and is_completed and read_at is None),
        "followedAt": (
            follow.followed_at.isoformat()
            if follow and follow.followed_at
            else ""
        ),
        "followReadAt": read_at.isoformat() if read_at else "",
    }


def _estimated_delay_days(item: FeedbackItem):
    if item.estimated_completion_date is None or item.expected_completion_date is None:
        return None
    return max(0, (item.estimated_completion_date - item.expected_completion_date).days)


def _serialize_feedback_item(
    item: FeedbackItem,
    *,
    include_html: bool = False,
    request_user_id: str = "",
    can_manage_app: bool = False,
) -> dict:
    workflow_stage = (
        FeedbackItem.WORKFLOW_STAGE_ABORTED
        if item.workflow_status == FeedbackItem.WORKFLOW_STATUS_ABORTED
        else item.workflow_stage
    )
    workflow_stage_label = dict(FeedbackItem.WORKFLOW_STAGE_CHOICES).get(
        workflow_stage,
        workflow_stage,
    )
    workflow_state = _feedback_workflow_state(item)
    workflow_state_label = dict(FeedbackItem.WORKFLOW_STATE_CHOICES).get(
        workflow_state,
        workflow_state,
    )
    can_change = bool(
        can_manage_app
        or (request_user_id and request_user_id == item.creator_user_id)
    )
    can_process = bool(
        can_manage_app
        or (request_user_id and request_user_id == item.assignee_user_id)
    )
    is_followed, followed_at, follow_read_at = _feedback_follow_snapshot(
        item,
        request_user_id,
    )
    follow_unread = bool(
        is_followed
        and workflow_stage == FeedbackItem.WORKFLOW_STAGE_ARCHIVED
        and follow_read_at is None
    )
    last_action_at = _feedback_last_action_at(item)
    payload = {
        "id": item.pk,
        "appId": item.app_id,
        "sourceId": item.source_id,
        "title": item.title,
        "categoryId": item.category_id or "",
        "categoryName": item.category.name if item.category_id else "",
        "detailText": item.detail_text,
        "isProcessed": item.is_processed,
        "assigneeUserId": item.assignee_user_id,
        "assigneeName": item.assignee_name,
        "assigneeAvatarUrl": item.assignee_avatar_url,
        "interventionUserId": item.intervention_user_id,
        "interventionName": item.intervention_name,
        "executorUsers": _item_executor_users(item),
        "expectedCompletionDate": item.expected_completion_date.isoformat() if item.expected_completion_date else "",
        "estimatedCompletionDate": item.estimated_completion_date.isoformat() if item.estimated_completion_date else "",
        "estimatedDelayDays": _estimated_delay_days(item),
        "acceptedAt": item.accepted_at.isoformat() if item.accepted_at else "",
        "workflowStage": workflow_stage,
        "workflowStageLabel": workflow_stage_label,
        "workflowStatus": (
            FeedbackItem.WORKFLOW_STATUS_ABORTED
            if workflow_stage == FeedbackItem.WORKFLOW_STAGE_ABORTED
            else FeedbackItem.WORKFLOW_STATUS_ACTIVE
        ),
        "workflowState": workflow_state,
        "workflowStateLabel": workflow_state_label,
        "creatorUserId": item.creator_user_id,
        "creatorName": item.creator_name,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "lastActionAt": last_action_at.isoformat() if last_action_at else "",
        "deleted": bool(item.deleted_at),
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "deletedByUserId": item.deleted_by_user_id,
        "deletedByName": item.deleted_by_name,
        "canEdit": can_change and not bool(item.deleted_at),
        "canDelete": can_change and not bool(item.deleted_at),
        "canProcess": can_process and not bool(item.deleted_at),
        "canRestore": can_change and bool(item.deleted_at),
        "canPurge": bool(can_manage_app and item.deleted_at),
        "hasPendingAbortRequest": bool(item.pending_abort_record_id),
        "isFollowed": is_followed,
        "followUnread": follow_unread,
        "followedAt": followed_at.isoformat() if followed_at else "",
        "followReadAt": follow_read_at.isoformat() if follow_read_at else "",
    }
    if include_html:
        intervention = item.intervention_request if item.intervention_request_id else None
        payload["interventionRequest"] = _serialize_feedback_process_record(intervention) if intervention else None
        payload["detailHtml"] = item.detail_html
        payload["processingResultHtml"] = item.processing_result_html
        payload["workflowStatusReason"] = item.workflow_status_reason
        attachments = _feedback_attachment_rows(
            item,
            request_user_id=request_user_id,
            can_manage_app=can_manage_app,
        )
        payload["attachments"] = attachments
        payload["videoAttachment"] = next(
            (
                attachment
                for attachment in attachments
                if attachment["attachmentType"] == VIDEO_ATTACHMENT_TYPE
            ),
            None,
        )
        actual_completion_at = _feedback_actual_completion_at(item)
        payload["actualCompletionAt"] = (
            actual_completion_at.isoformat() if actual_completion_at else ""
        )
        payload["availableProcessActions"] = _available_process_actions(
            item,
            request_user_id,
            can_manage_app=can_manage_app,
        )
        pending_record = item.pending_abort_record if item.pending_abort_record_id else None
        payload["pendingAbortRequest"] = (
            {
                "id": pending_record.pk,
                "fromStage": item.pending_abort_from_stage or item.workflow_stage,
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


def _serialize_feedback_app_item(item: FeedbackItem) -> dict:
    workflow_state = _feedback_workflow_state(item)
    detail_sample = str(item.app_detail_sample or "")
    detail_excerpt = detail_sample[:MAX_FEEDBACK_APP_DETAIL_EXCERPT_LENGTH]
    return {
        "id": item.pk,
        "appId": item.app_id,
        "sourceId": item.source_id,
        "title": item.title,
        "detailExcerpt": detail_excerpt,
        "detailTruncated": len(detail_sample) > len(detail_excerpt),
        "workflowState": workflow_state,
        "workflowStateLabel": dict(FeedbackItem.WORKFLOW_STATE_CHOICES).get(
            workflow_state,
            workflow_state,
        ),
        "assigneeUserId": item.assignee_user_id,
        "assigneeName": item.assignee_name,
        "creatorUserId": item.creator_user_id,
        "creatorName": item.creator_name,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
    }


FEEDBACK_HISTORY_FIELD_LABELS = {
    "title": "标题",
    "categoryName": "分类",
    "workflowStateLabel": "任务阶段",
    "workflowStatusReason": "终止原因",
    "detailText": "详情",
    "assigneeName": "负责人",
    "executorNames": "执行人",
    "expectedCompletionDate": "期望完成时间",
    "estimatedCompletionDate": "预计完成时间",
    "estimatedDelayDays": "预计延期天数",
}


def _feedback_history_values(item: FeedbackItem) -> dict:
    workflow_state = _feedback_workflow_state(item)
    return {
        "title": item.title,
        "categoryName": item.category.name if item.category_id else "",
        "workflowStateLabel": dict(FeedbackItem.WORKFLOW_STATE_CHOICES).get(
            workflow_state,
            workflow_state,
        ),
        "workflowStatusReason": item.workflow_status_reason,
        "detailText": item.detail_text,
        "assigneeName": item.assignee_name,
        "executorNames": "、".join(
            executor["name"] for executor in _item_executor_users(item)
        ),
        "expectedCompletionDate": item.expected_completion_date.isoformat() if item.expected_completion_date else "",
        "estimatedCompletionDate": item.estimated_completion_date.isoformat() if item.estimated_completion_date else "",
        "estimatedDelayDays": f"{_estimated_delay_days(item)} 天" if _estimated_delay_days(item) is not None else "",
    }


def _format_feedback_history_value(value) -> str:
    text = str(value or "").strip()
    if not text:
        return "-"
    return text if len(text) <= 160 else f"{text[:160]}..."


def _feedback_history_changes(before: dict, after: dict) -> list[dict]:
    changes = []
    for field, label in FEEDBACK_HISTORY_FIELD_LABELS.items():
        before_value = before.get(field) or ""
        after_value = after.get(field) or ""
        if before_value == after_value:
            continue
        changes.append({
            "field": field,
            "label": label,
            "before": _format_feedback_history_value(before_value),
            "after": _format_feedback_history_value(after_value),
        })
    return changes


def _serialize_feedback_history(item: FeedbackHistory) -> dict:
    before = item.before_values if isinstance(item.before_values, dict) else {}
    after = item.after_values if isinstance(item.after_values, dict) else {}
    return {
        "id": item.pk,
        "itemId": item.item_id,
        "itemTitle": item.item_title,
        "action": item.action,
        "actorUserId": item.actor_user_id,
        "actorName": item.actor_name,
        "changes": _feedback_history_changes(before, after),
        "createdAt": item.created_at.isoformat() if item.created_at else "",
    }


def _create_feedback_history(
    item: FeedbackItem,
    action: str,
    request,
    *,
    before: dict,
    after: dict,
    notify: bool = True,
) -> None:
    actor_user_id, actor_name = _request_identity(request)
    history = FeedbackHistory.objects.create(
        item=item,
        item_title=item.title,
        action=action,
        actor_user_id=actor_user_id,
        actor_name=actor_name,
        before_values=before,
        after_values=after,
    )
    if notify and action != FeedbackHistory.ACTION_CREATE:
        enqueue_notification(
            item, event_key=f"history:{history.pk}", action=action,
            actor_name=actor_name or actor_user_id,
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
        "assignee_user_id": user_id,
        "assignee_name": name[:128],
        "assignee_avatar_url": str(employee.get("avatarUrl") or "").strip(),
    }


def _executor_snapshot(employee: dict) -> dict:
    user_id = str(employee.get("userId") or "").strip()
    name = str(employee.get("rawName") or employee.get("name") or user_id).strip() or user_id
    return {
        "userId": user_id[:MAX_USER_ID_LENGTH],
        "name": name[:128],
        "avatarUrl": str(employee.get("avatarUrl") or "").strip(),
    }


def _normalize_executor_users(value) -> list[dict]:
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
    return users[:MAX_EXECUTOR_COUNT]


def _executor_users_with_assignee(assignee: dict, value) -> list[dict]:
    normalized_assignees = _normalize_executor_users([assignee])
    normalized_users = _normalize_executor_users(value)
    if not normalized_assignees:
        return normalized_users
    assignee_user = normalized_assignees[0]
    return [
        assignee_user,
        *(
            user for user in normalized_users
            if user["userId"] != assignee_user["userId"]
        ),
    ][:MAX_EXECUTOR_COUNT]


def _item_executor_users(item: FeedbackItem) -> list[dict]:
    return _executor_users_with_assignee({
        "userId": item.assignee_user_id,
        "name": item.assignee_name,
        "avatarUrl": item.assignee_avatar_url,
    }, item.executor_users)


def _resolve_executor_users(user_ids: list[str], employee_map: dict[str, dict]) -> list[dict] | None:
    employees = []
    for user_id in user_ids:
        employee = employee_map.get(user_id)
        if employee is None:
            return None
        employees.append(_executor_snapshot(employee))
    return employees


def _request_identity(request) -> tuple[str, str]:
    user_id = str(getattr(request, "auth_user_id", "") or "").strip()
    name = str(getattr(request, "auth_user_name", "") or "").strip() or user_id or "当前用户"
    return user_id[:64], name[:128]


def _request_app_permission(request) -> str:
    cached = getattr(request, "_feedback_app_permission", None)
    if isinstance(cached, str):
        return cached
    permission = get_request_app_permission(request)
    request._feedback_app_permission = permission
    return permission


def _request_can_manage_app(request) -> bool:
    try:
        return _request_app_permission(request) == APP_PERMISSION_ADMIN
    except AuthOrgClientError:
        return False


def _feedback_write_denied(request, item: FeedbackItem) -> JsonResponse | None:
    request_user_id, _request_name = _request_identity(request)
    if request_user_id and request_user_id == item.creator_user_id:
        return None
    try:
        can_manage_app = _request_app_permission(request) == APP_PERMISSION_ADMIN
    except AuthOrgClientError as exc:
        return _org_error(exc)
    if can_manage_app:
        return None
    return _error(
        "只有创建人或应用管理员可以修改这条提议",
        status=403,
        code="ITEM_WRITE_FORBIDDEN",
    )


def _feedback_process_denied(request, item: FeedbackItem) -> JsonResponse | None:
    request_user_id, _request_name = _request_identity(request)
    if request_user_id and request_user_id == item.assignee_user_id:
        return None
    try:
        can_manage_app = _request_app_permission(request) == APP_PERMISSION_ADMIN
    except AuthOrgClientError as exc:
        return _org_error(exc)
    if can_manage_app:
        return None
    return _error(
        "只有负责人或应用管理员可以处理这条提议",
        status=403,
        code="ITEM_PROCESS_FORBIDDEN",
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


def _serialize_feedback_category(category: FeedbackCategory) -> dict:
    usage_count = getattr(category, "usage_count", None)
    if usage_count is None:
        usage_count = category.feedback_items.count()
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
def feedback_categories(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        categories = FeedbackCategory.objects.annotate(usage_count=Count("feedback_items")).order_by(
            "sort_order",
            "id",
        )
        return JsonResponse({
            "items": [_serialize_feedback_category(category) for category in categories],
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
        return _error(str(exc), status=400, code="INVALID_FEEDBACK_CATEGORY")
    if FeedbackCategory.objects.filter(name__iexact=name).exists():
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    next_sort_order = (FeedbackCategory.objects.aggregate(value=Max("sort_order"))["value"] or 0) + 1
    try:
        category = FeedbackCategory.objects.create(name=name, sort_order=next_sort_order)
    except IntegrityError:
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    return JsonResponse({
        "ok": True,
        "created": True,
        "item": _serialize_feedback_category(category),
    }, status=201)


@csrf_exempt
@require_http_methods(["PATCH", "DELETE"])
def feedback_category(request, category_id: int):
    denied = _category_admin_denied(request)
    if denied is not None:
        return denied
    category = FeedbackCategory.objects.filter(pk=category_id).first()
    if category is None:
        return _error("分类不存在", status=404, code="CATEGORY_NOT_FOUND")

    if request.method == "DELETE":
        usage_count = category.feedback_items.count()
        if usage_count:
            return _error(
                f"该分类已被 {usage_count} 条提议使用，不能删除",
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
        return _error(str(exc), status=400, code="INVALID_FEEDBACK_CATEGORY")
    if FeedbackCategory.objects.exclude(pk=category_id).filter(name__iexact=name).exists():
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    if category.name == name:
        return JsonResponse({"ok": True, "changed": False, "item": _serialize_feedback_category(category)})
    category.name = name
    try:
        category.save(update_fields=["name", "updated_at"])
    except IntegrityError:
        return _error("分类名称已存在", status=409, code="CATEGORY_NAME_CONFLICT")
    return JsonResponse({"ok": True, "changed": True, "item": _serialize_feedback_category(category)})


@csrf_exempt
@require_POST
def feedback_category_move(request, category_id: int):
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
            FeedbackCategory.objects.select_for_update().order_by("sort_order", "id")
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
            FeedbackCategory.objects.bulk_update(updates, ["sort_order", "updated_at"])

    ordered_categories = FeedbackCategory.objects.annotate(
        usage_count=Count("feedback_items"),
    ).order_by("sort_order", "id")
    return JsonResponse({
        "ok": True,
        "changed": changed,
        "items": [
            _serialize_feedback_category(category)
            for category in ordered_categories
        ],
    })


@require_GET
def feedback_task_summary(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    request_user_id, _request_name = _request_identity(request)
    summary = (
        FeedbackItem.objects
        .filter(deleted_at__isnull=True)
        .filter(_non_aborted_task_filter())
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
    following_unread_count = FeedbackFollow.objects.filter(
        user_id=request_user_id,
        read_at__isnull=True,
        item__deleted_at__isnull=True,
        item__workflow_stage=FeedbackItem.WORKFLOW_STAGE_ARCHIVED,
    ).exclude(
        item__workflow_status=FeedbackItem.WORKFLOW_STATUS_ABORTED,
    ).count()
    return JsonResponse({
        "awaitingConfirmationCount": int(summary["awaiting_confirmation_count"] or 0),
        "inProgressCount": int(summary["in_progress_count"] or 0),
        "followingUnreadCount": following_unread_count,
    })


@require_GET
def feedback_title_suggestions(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    keyword = str(request.GET.get("keyword") or "").strip()
    if len(keyword) > MAX_FEEDBACK_SEARCH_LENGTH:
        return _error(
            f"搜索关键字不能超过 {MAX_FEEDBACK_SEARCH_LENGTH} 个字符",
            status=400,
            code="INVALID_LIST_QUERY",
        )
    if not keyword:
        return JsonResponse({"items": []})

    items = list(
        FeedbackItem.objects
        .filter(
            deleted_at__isnull=True,
            title__icontains=keyword,
        )
        .order_by("-created_at", "-id")
        .values("id", "title")[:MAX_FEEDBACK_TITLE_SUGGESTIONS]
    )
    return JsonResponse({"items": items})


@require_GET
def feedback_app_items(request, app_id: str):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    try:
        normalized_app_id = _normalize_feedback_app_id(app_id, required=True)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_LIST_QUERY")

    raw_limit = request.GET.get("limit")
    if raw_limit in (None, ""):
        limit = 20
    else:
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            limit = 0
        if not 1 <= limit <= MAX_FEEDBACK_APP_ITEMS:
            return _error(
                f"limit 必须是 1 到 {MAX_FEEDBACK_APP_ITEMS} 的整数",
                status=400,
                code="INVALID_LIST_QUERY",
            )

    raw_offset = request.GET.get("offset")
    if raw_offset in (None, ""):
        offset = 0
    else:
        try:
            offset = int(raw_offset)
        except (TypeError, ValueError):
            offset = -1
        if not 0 <= offset <= MAX_FEEDBACK_APP_ITEMS_OFFSET:
            return _error(
                f"offset 必须是 0 到 {MAX_FEEDBACK_APP_ITEMS_OFFSET} 的整数",
                status=400,
                code="INVALID_LIST_QUERY",
            )

    queryset = FeedbackItem.objects.filter(
        app_id=normalized_app_id,
        deleted_at__isnull=True,
    )
    if "sourceId" in request.GET:
        try:
            source_id = _normalize_feedback_source_id(request.GET.get("sourceId"))
        except ValueError as exc:
            return _error(str(exc), status=400, code="INVALID_LIST_QUERY")
        queryset = queryset.filter(source_id=source_id)

    totals = queryset.aggregate(
        total=Count("id"),
        open_total=Count("id", filter=_unfinished_task_filter()),
    )
    total = int(totals.get("total") or 0)
    open_total = int(totals.get("open_total") or 0)
    items = list(
        queryset
        .annotate(
            app_detail_sample=Substr(
                "detail_text",
                1,
                MAX_FEEDBACK_APP_DETAIL_EXCERPT_LENGTH + 1,
            ),
        )
        .only(
            "id",
            "app_id",
            "source_id",
            "title",
            "workflow_stage",
            "workflow_status",
            "pending_abort_record_id",
            "assignee_user_id",
            "assignee_name",
            "creator_user_id",
            "creator_name",
            "created_at",
            "updated_at",
        )
        .order_by("-created_at", "-id")[offset:offset + limit]
    )
    return JsonResponse({
        "appId": normalized_app_id,
        "limit": limit,
        "offset": offset,
        "total": total,
        "openTotal": open_total,
        "hasMore": offset + len(items) < total,
        "items": [_serialize_feedback_app_item(item) for item in items],
    })


@require_GET
def feedback_app_source_summaries(request, app_id: str):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    try:
        normalized_app_id = _normalize_feedback_app_id(app_id, required=True)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_LIST_QUERY")

    raw_source_ids = request.GET.getlist("sourceId")
    if not raw_source_ids or len(raw_source_ids) > MAX_FEEDBACK_APP_SOURCE_SUMMARIES:
        return _error(
            f"sourceId 必须提供 1 到 {MAX_FEEDBACK_APP_SOURCE_SUMMARIES} 个",
            status=400,
            code="INVALID_LIST_QUERY",
        )

    source_ids = []
    seen_source_ids = set()
    try:
        for raw_source_id in raw_source_ids:
            source_id = _normalize_feedback_source_id(raw_source_id)
            if not source_id:
                raise ValueError("来源位置标识不能为空")
            if source_id not in seen_source_ids:
                source_ids.append(source_id)
                seen_source_ids.add(source_id)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_LIST_QUERY")

    counts = {
        row["source_id"]: {
            "count": int(row["total"] or 0),
            "openCount": int(row["open_total"] or 0),
        }
        for row in (
            FeedbackItem.objects
            .filter(
                app_id=normalized_app_id,
                source_id__in=source_ids,
                deleted_at__isnull=True,
            )
            .values("source_id")
            .annotate(
                total=Count("id"),
                open_total=Count("id", filter=_unfinished_task_filter()),
            )
        )
    }
    return JsonResponse({
        "appId": normalized_app_id,
        "items": [
            {
                "sourceId": source_id,
                "count": counts.get(source_id, {}).get("count", 0),
                "openCount": counts.get(source_id, {}).get("openCount", 0),
            }
            for source_id in source_ids
        ],
    })



def _create_feedback_from_payload(request, payload, *, require_category=True):
    try:
        fields = _normalize_feedback_payload(
            payload,
            partial=False,
            require_category=require_category,
        )
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_FEEDBACK_ITEM")
    category_id = fields.get("category_id")
    if category_id and not FeedbackCategory.objects.filter(pk=category_id).exists():
        return _error("分类不存在，请重新选择", status=400, code="INVALID_FEEDBACK_CATEGORY")

    try:
        _departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    conflict = _org_revision_conflict(payload, org_revision)
    if conflict is not None:
        return conflict
    employee_map = _employee_map(employees)
    assignee_user_id = fields["assignee_user_id"]
    employee = employee_map.get(assignee_user_id)
    if employee is None:
        return _error(
            "负责人不在当前可选人员中，请刷新后重试",
            status=400,
            code="INVALID_ASSIGNEE",
        )
    assignee_user_id = str(employee.get("userId") or "").strip()
    executor_user_ids = [
        assignee_user_id,
        *(
            user_id for user_id in fields.pop("executor_user_ids", [])
            if user_id != assignee_user_id
        ),
    ][:MAX_EXECUTOR_COUNT]
    executor_users = _resolve_executor_users(executor_user_ids, employee_map)
    if executor_users is None:
        return _error(
            "执行人不在当前可选人员中，请刷新后重试",
            status=400,
            code="INVALID_EXECUTORS",
        )

    creator_user_id, creator_name = _request_identity(request)
    create_fields = {
        **fields,
        "assignee_user_id": assignee_user_id,
        **_employee_snapshot(employee),
        "executor_users": executor_users,
    }
    with transaction.atomic():
        item = FeedbackItem.objects.create(
            **create_fields,
            creator_user_id=creator_user_id,
            creator_name=creator_name,
        )
        values = _feedback_history_values(item)
        _create_feedback_history(
            item,
            FeedbackHistory.ACTION_CREATE,
            request,
            before={},
            after=values,
        )
        record = FeedbackProcessRecord.objects.create(
            item=item,
            action=FeedbackProcessRecord.ACTION_CREATED,
            from_stage=FeedbackItem.WORKFLOW_STAGE_REVIEW,
            to_stage=FeedbackItem.WORKFLOW_STAGE_REVIEW,
            actor_user_id=creator_user_id,
            actor_name=creator_name,
        )
        enqueue_process_notification(item, record)
        remember_feedback_selections(creator_user_id, item, payload)
    return JsonResponse({
        "ok": True,
        "created": True,
        "item": _serialize_feedback_item(
            item,
            include_html=True,
            request_user_id=creator_user_id,
            can_manage_app=_request_can_manage_app(request),
        ),
    }, status=201)

@csrf_exempt
@require_http_methods(["GET", "POST"])
def feedback_items(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if request.method == "POST":
        payload = _body(request)
        if payload is None:
            return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
        return _create_feedback_from_payload(request, payload)

    page = _positive_int(request.GET.get("page"), 1, maximum=100_000)
    page_size = _positive_int(request.GET.get("pageSize"), 20, maximum=100)
    keyword = str(request.GET.get("keyword") or "").strip()
    action_sort = str(request.GET.get("actionSort") or "").strip().lower()
    if action_sort not in {"", "asc", "desc"}:
        return _error("操作时间排序无效", status=400, code="INVALID_LIST_QUERY")
    date_sort = str(request.GET.get("dateSort") or "").strip().lower()
    date_sort_fields = {"expected": "expected_completion_date", "estimated": "estimated_completion_date"}
    if date_sort and (date_sort not in {
        f"{field}-{direction}" for field in date_sort_fields for direction in ("asc", "desc")
    } or action_sort):
        return _error("完成时间排序无效，请选择一列排序", status=400, code="INVALID_LIST_QUERY")
    workflow_states = []
    seen_workflow_states = set()
    for raw_workflow_state in request.GET.getlist("workflowState"):
        for value in str(raw_workflow_state or "").split(","):
            workflow_state = value.strip().lower()
            if workflow_state and workflow_state not in seen_workflow_states:
                seen_workflow_states.add(workflow_state)
                workflow_states.append(workflow_state)
    assignee_user_id = str(request.GET.get("assigneeUserId") or "").strip()
    creator_user_id = str(request.GET.get("creatorUserId") or "").strip()
    expected_completion_date = str(request.GET.get("expectedCompletionDate") or "").strip()
    expected_date_year = str(request.GET.get("expectedDateYear") or "").strip()
    expected_date_month = str(request.GET.get("expectedDateMonth") or "").strip()
    expected_date_day = str(request.GET.get("expectedDateDay") or "").strip()
    created_date_year = str(request.GET.get("createdDateYear") or "").strip()
    created_date_month = str(request.GET.get("createdDateMonth") or "").strip()
    created_date_day = str(request.GET.get("createdDateDay") or "").strip()
    accepted_date_year = str(request.GET.get("acceptedDateYear") or "").strip()
    accepted_date_month = str(request.GET.get("acceptedDateMonth") or "").strip()
    accepted_date_day = str(request.GET.get("acceptedDateDay") or "").strip()
    scope = str(request.GET.get("scope") or "all").strip().lower() or "all"
    needs_confirmation = str(
        request.GET.get("needsConfirmation") or ""
    ).strip().lower() in {"1", "true", "yes"}
    if scope not in {"all", "mine", "assigned", "participating", "following"}:
        return _error("提议范围无效", status=400, code="INVALID_LIST_QUERY")
    allowed_workflow_states = {
        choice[0] for choice in FeedbackItem.WORKFLOW_STATE_CHOICES
    }
    if any(
        workflow_state not in allowed_workflow_states
        for workflow_state in workflow_states
    ):
        return _error("任务阶段筛选无效", status=400, code="INVALID_LIST_QUERY")
    only_deleted = str(request.GET.get("onlyDeleted") or "").strip().lower() in {"1", "true", "yes"}
    if len(keyword) > MAX_FEEDBACK_SEARCH_LENGTH:
        return _error(
            f"搜索关键字不能超过 {MAX_FEEDBACK_SEARCH_LENGTH} 个字符",
            status=400,
            code="INVALID_LIST_QUERY",
        )
    if len(assignee_user_id) > MAX_USER_ID_LENGTH:
        return _error(
            "负责人标识无效",
            status=400,
            code="INVALID_LIST_QUERY",
        )
    if len(creator_user_id) > MAX_USER_ID_LENGTH:
        return _error(
            "发起人标识无效",
            status=400,
            code="INVALID_LIST_QUERY",
        )
    category_ids = set()
    for raw_category_ids in request.GET.getlist("categoryId"):
        for value in str(raw_category_ids or "").split(","):
            value = value.strip()
            if not value:
                continue
            try:
                category_id = int(value)
                if not 1 <= category_id <= 9223372036854775807:
                    raise ValueError
                category_ids.add(category_id)
                if len(category_ids) > 100:
                    raise ValueError
            except (TypeError, ValueError):
                return _error("分类筛选无效", status=400, code="INVALID_LIST_QUERY")
    expected_date = None
    if expected_completion_date:
        try:
            expected_date = date.fromisoformat(expected_completion_date)
        except ValueError:
            return _error(
                "期望完成时间格式无效",
                status=400,
                code="INVALID_LIST_QUERY",
            )
    request_user_id, _request_name = _request_identity(request)
    queryset = FeedbackItem.objects.select_related("category").filter(
        deleted_at__isnull=not only_deleted,
    )
    if needs_confirmation:
        confirmation_filter = (
            _awaiting_confirmation_filter(request_user_id)
            if scope == "all"
            else _creator_confirmation_filter(request_user_id)
        )
        queryset = (
            queryset
            .filter(deleted_at__isnull=True)
            .filter(_non_aborted_task_filter())
            .filter(confirmation_filter)
            .distinct()
        )
    elif scope == "mine":
        queryset = queryset.filter(creator_user_id=request_user_id)
    elif scope == "assigned":
        queryset = queryset.filter(Q(assignee_user_id=request_user_id) | Q(
            workflow_stage=FeedbackItem.WORKFLOW_STAGE_LEADER_INTERVENTION, intervention_user_id=request_user_id,
        ))
    elif scope == "participating":
        if connection.vendor == "postgresql":
            queryset = queryset.filter(
                Q(assignee_user_id=request_user_id)
                | Q(workflow_stage=FeedbackItem.WORKFLOW_STAGE_LEADER_INTERVENTION, intervention_user_id=request_user_id)
                | Q(executor_users__contains=[{"userId": request_user_id}])
            )
        else:
            executor_item_ids = [
                item.pk
                for item in queryset.select_related(None).exclude(assignee_user_id=request_user_id).only("pk", "executor_users")
                if any(
                    executor["userId"] == request_user_id
                    for executor in _normalize_executor_users(item.executor_users)
                )
            ]
            queryset = queryset.filter(
                Q(assignee_user_id=request_user_id)
                | Q(workflow_stage=FeedbackItem.WORKFLOW_STAGE_LEADER_INTERVENTION, intervention_user_id=request_user_id)
                | Q(pk__in=executor_item_ids)
            )
    elif scope == "following":
        queryset = queryset.filter(follows__user_id=request_user_id)
    if keyword:
        queryset = queryset.filter(
            Q(title__icontains=keyword)
            | Q(detail_text__icontains=keyword)
            | Q(category__name__icontains=keyword)
            | Q(assignee_name__icontains=keyword)
            | Q(creator_name__icontains=keyword)
        )
    if assignee_user_id:
        queryset = queryset.filter(assignee_user_id=assignee_user_id)
    if creator_user_id:
        queryset = queryset.filter(creator_user_id=creator_user_id)
    if category_ids:
        queryset = queryset.filter(category_id__in=category_ids)
    if expected_date is not None:
        queryset = queryset.filter(expected_completion_date=expected_date)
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
                "期望完成时间筛选格式无效",
                status=400,
                code="INVALID_LIST_QUERY",
            )
        if year_value is not None:
            queryset = queryset.filter(expected_completion_date__year=year_value)
        if month_value is not None:
            queryset = queryset.filter(expected_completion_date__month=month_value)
        if day_value is not None:
            queryset = queryset.filter(expected_completion_date__day=day_value)

    if created_date_year or created_date_month or created_date_day:
        try:
            year_value = int(created_date_year) if created_date_year else None
            month_value = int(created_date_month) if created_date_month else None
            day_value = int(created_date_day) if created_date_day else None
            if year_value is None or (day_value is not None and month_value is None):
                raise ValueError
            date(
                year_value,
                month_value if month_value is not None else 1,
                day_value if day_value is not None else 1,
            )
        except (TypeError, ValueError, OverflowError):
            return _error("创建时间筛选格式无效", status=400, code="INVALID_LIST_QUERY")
        # Date extraction uses the same Asia/Shanghai calendar as the displayed timestamp.
        queryset = queryset.filter(created_at__date__year=year_value)
        if month_value is not None:
            queryset = queryset.filter(created_at__date__month=month_value)
        if day_value is not None:
            queryset = queryset.filter(created_at__date__day=day_value)

    if accepted_date_year or accepted_date_month or accepted_date_day:
        try:
            year_value = int(accepted_date_year) if accepted_date_year else None
            month_value = int(accepted_date_month) if accepted_date_month else None
            day_value = int(accepted_date_day) if accepted_date_day else None
            if year_value is None or (day_value is not None and month_value is None):
                raise ValueError
            date(
                year_value,
                month_value if month_value is not None else 1,
                day_value if day_value is not None else 1,
            )
        except (TypeError, ValueError, OverflowError):
            return _error("接受时间筛选格式无效", status=400, code="INVALID_LIST_QUERY")
        # Date extraction uses the same Asia/Shanghai calendar as the displayed timestamp.
        queryset = queryset.filter(accepted_at__date__year=year_value)
        if month_value is not None:
            queryset = queryset.filter(accepted_at__date__month=month_value)
        if day_value is not None:
            queryset = queryset.filter(accepted_at__date__day=day_value)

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
    current_user_follow = FeedbackFollow.objects.filter(
        item_id=OuterRef("pk"),
        user_id=request_user_id,
    )
    items = queryset.annotate(
        last_action_at=Coalesce(
            Subquery(
                FeedbackProcessRecord.objects.filter(item_id=OuterRef("pk"))
                .order_by("-created_at", "-id").values("created_at")[:1]
            ),
            "created_at",
        ),
        current_user_follow_id=Subquery(current_user_follow.values("id")[:1]),
        current_user_followed_at=Subquery(
            current_user_follow.values("followed_at")[:1]
        ),
        current_user_follow_read_at=Subquery(
            current_user_follow.values("read_at")[:1]
        ),
    )
    if date_sort:
        field, direction = date_sort.split("-")
        expression = F(date_sort_fields[field])
        ordering = expression.asc(nulls_last=True) if direction == "asc" else expression.desc(nulls_last=True)
        items = items.order_by(ordering, "-created_at", "-id")
    elif action_sort:
        # A newer action means a shorter elapsed duration. Sort before pagination.
        items = items.order_by("-last_action_at" if action_sort == "asc" else "last_action_at", "-id")
    items = items[start:start + page_size]
    can_manage_app = _request_can_manage_app(request)
    return JsonResponse({
        "items": [
            _serialize_feedback_item(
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
        "dateSort": date_sort,
        "serverTime": timezone.now().isoformat(),
    })


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
def feedback_item(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        include_deleted = str(request.GET.get("includeDeleted") or "").strip().lower() in {"1", "true", "yes"}
        queryset = FeedbackItem.objects.select_related("category", "pending_abort_record")
        item = queryset.filter(pk=item_id).first() if include_deleted else queryset.filter(pk=item_id, deleted_at__isnull=True).first()
        if item is None:
            return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
        request_user_id, _request_name = _request_identity(request)
        return JsonResponse({"item": _serialize_feedback_item(
            item,
            include_html=True,
            request_user_id=request_user_id,
            can_manage_app=_request_can_manage_app(request),
        )})

    if request.method == "DELETE":
        existing = FeedbackItem.objects.filter(pk=item_id).first()
        if existing is None:
            return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
        denied = _feedback_write_denied(request, existing)
        if denied is not None:
            return denied
        with transaction.atomic():
            item = FeedbackItem.objects.select_for_update().filter(pk=item_id).first()
            if item.deleted_at is None:
                before = _feedback_history_values(item)
                deleted_by_user_id, deleted_by_name = _request_identity(request)
                item.deleted_at = timezone.now()
                item.deleted_by_user_id = deleted_by_user_id
                item.deleted_by_name = deleted_by_name
                item.save(update_fields=[
                    "deleted_at", "deleted_by_user_id", "deleted_by_name", "updated_at",
                ])
                _create_feedback_history(
                    item,
                    FeedbackHistory.ACTION_DELETE,
                    request,
                    before=before,
                    after=before,
                )
        request_user_id, _request_name = _request_identity(request)
        return JsonResponse({"ok": True, "item": _serialize_feedback_item(
            item,
            request_user_id=request_user_id,
            can_manage_app=_request_can_manage_app(request),
        )})

    existing = FeedbackItem.objects.filter(pk=item_id, deleted_at__isnull=True).first()
    if existing is None:
        return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    try:
        fields = _normalize_feedback_payload(payload, partial=True)
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_FEEDBACK_ITEM")
    if (
        fields.get("category_id")
        and not FeedbackCategory.objects.filter(pk=fields["category_id"]).exists()
    ):
        return _error("分类不存在，请重新选择", status=400, code="INVALID_FEEDBACK_CATEGORY")

    processing_field_names = {"is_processed", "processing_result_html"}
    has_processing_fields = bool(processing_field_names.intersection(fields))
    has_content_fields = bool(set(fields).difference(processing_field_names))
    has_executor_update = "executor_user_ids" in fields
    executor_user_ids = fields.pop("executor_user_ids", []) if has_executor_update else []
    if has_content_fields:
        denied = _feedback_write_denied(request, existing)
        if denied is not None:
            return denied
    if has_processing_fields:
        denied = _feedback_process_denied(request, existing)
        if denied is not None:
            return denied

    employees_by_id = None
    if has_content_fields:
        try:
            _departments, employees, org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            return _org_error(exc)
        conflict = _org_revision_conflict(payload, org_revision)
        if conflict is not None:
            return conflict
        employees_by_id = _employee_map(employees)

    request_user_id, _request_name = _request_identity(request)
    assignee_processing_only = bool(
        has_processing_fields
        and not has_content_fields
        and request_user_id
        and request_user_id == existing.assignee_user_id
    )

    with transaction.atomic():
        item = FeedbackItem.objects.select_for_update().filter(pk=item_id, deleted_at__isnull=True).first()
        if item is None:
            return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
        before_values = _feedback_history_values(item)
        before_workflow_stage = item.workflow_stage
        final_is_processed = fields.get("is_processed", item.is_processed)
        final_processing_result_html = fields.get(
            "processing_result_html",
            item.processing_result_html,
        )
        if final_is_processed and not _rich_text_has_content(final_processing_result_html):
            return _error(
                "处理结果不能为空",
                status=400,
                code="INVALID_FEEDBACK_ITEM",
            )
        if "is_processed" in fields:
            fields.update({
                "workflow_stage": (
                    FeedbackItem.WORKFLOW_STAGE_ARCHIVED
                    if final_is_processed
                    else FeedbackItem.WORKFLOW_STAGE_REVIEW
                ),
                "workflow_status": FeedbackItem.WORKFLOW_STATUS_ACTIVE,
                "workflow_status_reason": "",
            })
        if has_content_fields:
            assignee_user_id = fields.get("assignee_user_id", item.assignee_user_id)
            employee = employees_by_id.get(assignee_user_id)
            if employee is None:
                return _error("负责人不在当前可选人员中，请刷新后重试", status=400, code="INVALID_ASSIGNEE")
            fields.update(_employee_snapshot(employee))
            if has_executor_update:
                normalized_executor_user_ids = [
                    assignee_user_id,
                    *(
                        user_id for user_id in executor_user_ids
                        if user_id != assignee_user_id
                    ),
                ][:MAX_EXECUTOR_COUNT]
                executor_users = _resolve_executor_users(
                    normalized_executor_user_ids,
                    employees_by_id,
                )
                if executor_users is None:
                    return _error(
                        "执行人不在当前可选人员中，请刷新后重试",
                        status=400,
                        code="INVALID_EXECUTORS",
                    )
                fields["executor_users"] = executor_users
            else:
                existing_executor_users = _normalize_executor_users(item.executor_users)
                if assignee_user_id != item.assignee_user_id:
                    existing_executor_users = [
                        executor for executor in existing_executor_users
                        if executor["userId"] != item.assignee_user_id
                    ]
                fields["executor_users"] = _executor_users_with_assignee(
                    _executor_snapshot(employee),
                    existing_executor_users,
                )
        changed_fields = [
            field_name
            for field_name, value in fields.items()
            if getattr(item, field_name) != value
        ]
        if not changed_fields:
            remember_feedback_selections(request_user_id, item, payload)
            return JsonResponse({
                "ok": True,
                "changed": False,
                "item": _serialize_feedback_item(
                    item,
                    include_html=True,
                    request_user_id=request_user_id,
                    can_manage_app=(
                        False if assignee_processing_only else _request_can_manage_app(request)
                    ),
                ),
            })
        for field_name in changed_fields:
            setattr(item, field_name, fields[field_name])
        item.save(update_fields=[*changed_fields, "updated_at"])

        remember_feedback_selections(request_user_id, item, payload)
        if (
            before_workflow_stage != FeedbackItem.WORKFLOW_STAGE_ARCHIVED
            and item.workflow_stage == FeedbackItem.WORKFLOW_STAGE_ARCHIVED
        ):
            FeedbackFollow.objects.filter(item_id=item.pk).update(read_at=None)
        _create_feedback_history(
            item,
            FeedbackHistory.ACTION_UPDATE,
            request,
            before=before_values,
            after=_feedback_history_values(item),
        )
    return JsonResponse({
        "ok": True,
        "changed": True,
        "item": _serialize_feedback_item(
            item,
            include_html=True,
            request_user_id=request_user_id,
            can_manage_app=(
                False if assignee_processing_only else _request_can_manage_app(request)
            ),
        ),
    })


@csrf_exempt
@require_http_methods(["POST", "DELETE"])
def feedback_item_follow(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    request_user_id, _request_name = _request_identity(request)
    with transaction.atomic():
        item = (
            FeedbackItem.objects
            .select_for_update()
            .filter(pk=item_id, deleted_at__isnull=True)
            .first()
        )
        if item is None:
            return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")

        if request.method == "POST":
            follow, created = FeedbackFollow.objects.get_or_create(
                item=item,
                user_id=request_user_id,
            )
            return JsonResponse({
                "ok": True,
                "changed": created,
                "follow": _serialize_feedback_follow(follow, item),
            }, status=201 if created else 200)

        deleted_count, _details = FeedbackFollow.objects.filter(
            item=item,
            user_id=request_user_id,
        ).delete()
        return JsonResponse({
            "ok": True,
            "changed": bool(deleted_count),
            "follow": _serialize_feedback_follow(None, item),
        })


@csrf_exempt
@require_POST
def feedback_item_follow_read(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    request_user_id, _request_name = _request_identity(request)
    with transaction.atomic():
        item = (
            FeedbackItem.objects
            .select_for_update()
            .filter(pk=item_id, deleted_at__isnull=True)
            .first()
        )
        if item is None:
            return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
        follow = (
            FeedbackFollow.objects
            .select_for_update()
            .filter(item=item, user_id=request_user_id)
            .first()
        )
        if follow is None:
            return _error(
                "请先关注该任务",
                status=409,
                code="ITEM_NOT_FOLLOWED",
            )
        if (
            item.workflow_stage != FeedbackItem.WORKFLOW_STAGE_ARCHIVED
            or item.workflow_status == FeedbackItem.WORKFLOW_STATUS_ABORTED
        ):
            return _error(
                "任务完成后才能标记已阅",
                status=409,
                code="FOLLOW_NOT_COMPLETED",
            )

        changed = follow.read_at is None
        if changed:
            follow.read_at = timezone.now()
            follow.save(update_fields=["read_at"])
        return JsonResponse({
            "ok": True,
            "changed": changed,
            "follow": _serialize_feedback_follow(follow, item),
        })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def feedback_item_attachments(request, item_id: int):
    """List or upload binary attachments for one feedback item.

    Feedback item creation and editing intentionally remain JSON APIs.  The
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
    item = FeedbackItem.objects.filter(pk=item_id).first()
    if item is None or (item.deleted_at and not include_deleted):
        return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")

    request_user_id, _request_name = _request_identity(request)
    can_manage_app = _request_can_manage_app(request)
    if request.method == "GET":
        return JsonResponse({
            "items": _feedback_attachment_rows(
                item,
                request_user_id=request_user_id,
                can_manage_app=can_manage_app,
            ),
            "itemId": item.pk,
        })

    if item.deleted_at:
        return _error("已删除的提议不能上传附件", status=409, code="ITEM_DELETED")
    denied = _feedback_write_denied(request, item)
    if denied is not None:
        return denied

    if request.content_type == "application/json":
        from .video_uploads import bind_video_upload
        return bind_video_upload(request, item_id)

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
            "每条提议只能上传一个视频",
            status=400,
            code="ATTACHMENT_TOO_MANY",
        )
    upload = uploads[0]
    original_name, mime_type, failure = _validate_video_attachment_upload(upload, max_size=MAX_VIDEO_ATTACHMENT_SIZE)
    if failure is not None:
        return failure

    actor_id = str(getattr(request, "auth_actor_user_id", "") or "").strip() or request_user_id
    attachment = None
    new_stored_name = ""
    new_storage = None
    try:
        with transaction.atomic():
            locked_item = FeedbackItem.objects.select_for_update().filter(
                pk=item_id,
                deleted_at__isnull=True,
            ).first()
            if locked_item is None:
                return _error("已删除的提议不能上传附件", status=409, code="ITEM_DELETED")

            # The UI exposes one optional video field.  Locking the parent row
            # serializes concurrent uploads and lets us replace any stale rows
            # without relying on a race-prone delete-then-insert sequence.
            old_attachments = list(
                FeedbackAttachment.objects.select_for_update().filter(
                    item=locked_item,
                    attachment_type=attachment_type,
                )
            )
            attachment = FeedbackAttachment(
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

            enqueue_notification(
                locked_item, event_key=f"attachment:{attachment.pk}:upload",
                action="attachment_replaced" if old_attachments else "attachment_added",
                actor_name=_request_identity(request)[1] or request_user_id,
            )

            # Do not remove an old file until the replacement row is committed;
            # a rollback must leave the previous attachment usable.
            for old_storage, old_stored_name in old_files:
                transaction.on_commit(
                    lambda storage=old_storage, stored_name=old_stored_name: _delete_feedback_stored_file(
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
            _delete_feedback_attachment_file(attachment)
        elif new_stored_name and new_storage is not None:
            _delete_feedback_stored_file(new_storage, new_stored_name)
        # Do not leak a low-level storage/database exception to the caller.
        # Validation failures have already returned the precise API error.
        return _error("视频附件保存失败，请稍后重试", status=500, code="ATTACHMENT_SAVE_FAILED")

    return JsonResponse({
        "ok": True,
        "item": _serialize_feedback_attachment(
            attachment,
            request_user_id=request_user_id,
            can_manage_app=can_manage_app,
        ),
    }, status=201)


@require_GET
def feedback_attachment_content(request, attachment_id: int):
    """Stream an attachment after the normal app authentication check."""
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    include_deleted = str(request.GET.get("includeDeleted") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    attachment = FeedbackAttachment.objects.select_related("item").filter(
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
def feedback_attachment_item(request, attachment_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    attachment = FeedbackAttachment.objects.select_related("item").filter(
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
        return _error("已删除的提议不能修改附件", status=409, code="ITEM_DELETED")
    denied = _feedback_write_denied(request, attachment.item)
    if denied is not None:
        return denied

    request_user_id, _request_name = _request_identity(request)
    can_manage_app = _request_can_manage_app(request)
    with transaction.atomic():
        locked_attachment = FeedbackAttachment.objects.select_related("item").select_for_update().filter(
            pk=attachment_id,
        ).first()
        if locked_attachment is None:
            return JsonResponse({
                "ok": True,
                "deleted": False,
                "attachmentId": attachment_id,
            })
        if locked_attachment.item.deleted_at:
            return _error("已删除的提议不能修改附件", status=409, code="ITEM_DELETED")
        denied = _feedback_write_denied(request, locked_attachment.item)
        if denied is not None:
            return denied
        storage = locked_attachment.file.storage
        stored_name = locked_attachment.file.name
        enqueue_notification(
            locked_attachment.item, event_key=f"attachment:{attachment_id}:delete",
            action="attachment_deleted", actor_name=_request_identity(request)[1] or request_user_id,
        )
        locked_attachment.delete()
        if stored_name:
            transaction.on_commit(
                lambda storage=storage, stored_name=stored_name: _delete_feedback_stored_file(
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
def feedback_item_process_records(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied

    existing = FeedbackItem.objects.filter(pk=item_id).first()
    if existing is None:
        return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")

    if request.method == "GET":
        page = _positive_int(request.GET.get("page"), 1, maximum=100_000)
        page_size = _positive_int(request.GET.get("pageSize"), 20, maximum=50)
        queryset = FeedbackProcessRecord.objects.filter(item_id=item_id)
        total = queryset.count()
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        rows = queryset[start:start + page_size]
        return JsonResponse({
            "items": [_serialize_feedback_process_record(record) for record in rows],
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": total_pages,
        })

    if existing.deleted_at:
        return _error("已删除的提议不能继续处理", status=409, code="ITEM_DELETED")

    payload = _body(request)
    if payload is None:
        return _error("请求 JSON 格式错误", status=400, code="INVALID_JSON")
    action = str(payload.get("action") or "").strip().lower()
    allowed_actions = {
        value for value, _label in FeedbackProcessRecord.ACTION_CHOICES
    } - {
        FeedbackProcessRecord.ACTION_CREATED,
        FeedbackProcessRecord.ACTION_LEGACY_RESULT,
        FeedbackProcessRecord.ACTION_LEGACY_TRANSITION,
    }
    if action not in allowed_actions:
        return _error("处理操作无效", status=400, code="INVALID_PROCESS_ACTION")
    request_user_id, request_name = _request_identity(request)
    can_manage_app = _request_can_manage_app(request)
    transfer_employee = None
    intervention_employee = None
    expected_assignee_user_id = ""
    follow_after_transfer = False
    if action == FeedbackProcessRecord.ACTION_TRANSFERRED:
        raw_follow_after_transfer = payload.get("followAfterTransfer", False)
        if not isinstance(raw_follow_after_transfer, bool):
            return _error(
                "转交关注选项无效",
                status=400,
                code="INVALID_FOLLOW_AFTER_TRANSFER",
            )
        follow_after_transfer = raw_follow_after_transfer
        raw_expected_assignee_user_id = payload.get("expectedAssigneeUserId")
        if not isinstance(raw_expected_assignee_user_id, str):
            return _error(
                "缺少当前负责人标识，请刷新后重试",
                status=400,
                code="EXPECTED_ASSIGNEE_REQUIRED",
            )
        expected_assignee_user_id = raw_expected_assignee_user_id.strip()
        if not expected_assignee_user_id:
            return _error(
                "缺少当前负责人标识，请刷新后重试",
                status=400,
                code="EXPECTED_ASSIGNEE_REQUIRED",
            )
        if len(expected_assignee_user_id) > MAX_USER_ID_LENGTH:
            return _error(
                "当前负责人标识无效，请刷新后重试",
                status=400,
                code="INVALID_EXPECTED_ASSIGNEE",
            )
        raw_assignee_user_id = payload.get("assigneeUserId")
        if not isinstance(raw_assignee_user_id, str):
            return _error("请选择新负责人", status=400, code="INVALID_ASSIGNEE")
        transfer_assignee_user_id = raw_assignee_user_id.strip()
        if not transfer_assignee_user_id:
            return _error("请选择新负责人", status=400, code="INVALID_ASSIGNEE")
        if len(transfer_assignee_user_id) > MAX_USER_ID_LENGTH:
            return _error("负责人标识无效", status=400, code="INVALID_ASSIGNEE")

        try:
            _departments, employees, org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            return _org_error(exc)
        transfer_employee = _employee_map(employees).get(transfer_assignee_user_id)
    content_value = payload.get("contentHtml", "")
    if not isinstance(content_value, str):
        return _error("请填写处理说明", status=400, code="INVALID_PROCESS_CONTENT")
    try:
        content_html, content_text = _sanitize_process_content_html(
            content_value,
            allow_empty=action in {
                FeedbackProcessRecord.ACTION_ACCEPTED,
                FeedbackProcessRecord.ACTION_TRANSFERRED,
            },
        )
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_PROCESS_CONTENT")

    if action == FeedbackProcessRecord.ACTION_INTERVENTION_REQUESTED:
        target_id = payload.get("interventionUserId")
        if not isinstance(target_id, str) or not target_id.strip() or len(target_id.strip()) > MAX_USER_ID_LENGTH:
            return _error("请选择介入人员", status=400, code="INVALID_INTERVENTION_USER")
        try:
            _departments, employees, org_revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            return _org_error(exc)
        intervention_employee = _employee_map(employees).get(target_id.strip())

    expected_stage = str(payload.get("expectedWorkflowStage") or "").strip().lower()
    with transaction.atomic():
        item = FeedbackItem.objects.select_for_update().filter(
            pk=item_id,
            deleted_at__isnull=True,
        ).first()
        if item is None:
            return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
        if not expected_stage or expected_stage != item.workflow_stage:
            return _error(
                "任务状态已发生变化，请刷新后重试",
                status=409,
                code="WORKFLOW_STATE_CHANGED",
                item=_serialize_feedback_item(
                    item,
                    include_html=True,
                    request_user_id=request_user_id,
                    can_manage_app=can_manage_app,
                ),
            )

        if (
            action == FeedbackProcessRecord.ACTION_TRANSFERRED
            and expected_assignee_user_id != item.assignee_user_id
        ):
            return _error(
                "负责人已发生变化，请刷新后重试",
                status=409,
                code="ASSIGNEE_CHANGED",
                item=_serialize_feedback_item(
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
            if action == FeedbackProcessRecord.ACTION_TRANSFERRED:
                is_transfer_actor = bool(
                    request_user_id == item.assignee_user_id or can_manage_app
                )
                return _error(
                    (
                        "当前任务状态不能转交负责人"
                        if is_transfer_actor
                        else "只有当前负责人或应用管理员可以转交任务"
                    ),
                    status=409 if is_transfer_actor else 403,
                    code=(
                        "PROCESS_ACTION_NOT_AVAILABLE"
                        if is_transfer_actor
                        else "PROCESS_ACTION_FORBIDDEN"
                    ),
                )
            is_participant = _can_register_feedback_progress(item, request_user_id)
            return _error(
                "当前账号没有执行该操作的权限" if not is_participant else "当前任务状态不能执行该操作",
                status=403 if not is_participant else 409,
                code="PROCESS_ACTION_FORBIDDEN" if not is_participant else "PROCESS_ACTION_NOT_AVAILABLE",
            )

        if action == FeedbackProcessRecord.ACTION_TRANSFERRED:
            conflict = _org_revision_conflict(payload, org_revision)
            if conflict is not None:
                return conflict
            if transfer_employee is None:
                return _error(
                    "负责人不在当前可选人员中，请刷新后重试",
                    status=400,
                    code="INVALID_ASSIGNEE",
                )

        if action == FeedbackProcessRecord.ACTION_INTERVENTION_REQUESTED:
            conflict = _org_revision_conflict(payload, org_revision)
            if conflict is not None:
                return conflict
            if intervention_employee is None:
                return _error("介入人员不在当前可选人员中，请重新选择", status=400, code="INVALID_INTERVENTION_USER")
            if payload.get("expectedAssigneeUserId") != item.assignee_user_id or str(payload.get("expectedAbortRequestId") or "") != str(item.pending_abort_record_id or ""):
                return _error("任务状态或负责人已发生变化，请刷新后重试", status=409, code="WORKFLOW_STATE_CHANGED")

        if action in {FeedbackProcessRecord.ACTION_INTERVENTION_CONTINUED, FeedbackProcessRecord.ACTION_INTERVENTION_ABANDONED}:
            if str(payload.get("expectedInterventionRequestId") or "") != str(item.intervention_request_id or "") or not item.intervention_request_id:
                return _error("介入申请已发生变化，请刷新后重试", status=409, code="INTERVENTION_REQUEST_CHANGED")

        pending_record = item.pending_abort_record if item.pending_abort_record_id else None
        if action in {
            FeedbackProcessRecord.ACTION_ABORT_APPROVED,
            FeedbackProcessRecord.ACTION_ABORT_REJECTED,
        }:
            try:
                expected_request_id = int(payload.get("expectedAbortRequestId") or 0)
            except (TypeError, ValueError):
                expected_request_id = 0
            if not pending_record or expected_request_id != pending_record.pk:
                return _error(
                    "终止申请已发生变化，请刷新后重试",
                    status=409,
                    code="ABORT_REQUEST_CHANGED",
                )

        from_stage = item.workflow_stage
        to_stage = from_stage
        before_values = _feedback_history_values(item)
        next_values = {}
        target_user_id = ""
        target_name = ""
        if action == FeedbackProcessRecord.ACTION_INTERVENTION_REQUESTED:
            target = _employee_snapshot(intervention_employee)
            target_user_id, target_name = target["assignee_user_id"], target["assignee_name"]
            to_stage = FeedbackItem.WORKFLOW_STAGE_LEADER_INTERVENTION
            next_values.update({
                "intervention_user_id": target_user_id, "intervention_name": target_name,
                "pending_abort_record": None, "pending_abort_from_stage": "",
            })
        elif action in {FeedbackProcessRecord.ACTION_INTERVENTION_CONTINUED, FeedbackProcessRecord.ACTION_INTERVENTION_ABANDONED}:
            target_user_id, target_name = item.intervention_user_id, item.intervention_name
            to_stage = FeedbackItem.WORKFLOW_STAGE_PROCESSING
            next_values.update({"intervention_user_id": "", "intervention_name": "", "intervention_request": None})
        elif action == FeedbackProcessRecord.ACTION_TRANSFERRED:
            new_assignee = _employee_snapshot(transfer_employee)
            if new_assignee["assignee_user_id"] == item.assignee_user_id:
                return _error(
                    "新负责人不能与当前负责人相同",
                    status=400,
                    code="ASSIGNEE_UNCHANGED",
                )
            old_assignee_user_id = item.assignee_user_id
            old_assignee_name = item.assignee_name or old_assignee_user_id
            retained_executor_users = [
                executor
                for executor in _normalize_executor_users(item.executor_users)
                if executor["userId"] != old_assignee_user_id
            ]
            next_values.update({
                **new_assignee,
                "executor_users": _executor_users_with_assignee(
                    _executor_snapshot(transfer_employee),
                    retained_executor_users,
                ),
            })
            new_assignee_name = new_assignee["assignee_name"]
            transfer_summary = f"负责人由 {old_assignee_name} 转交给 {new_assignee_name}"
            content_html = f"<p>{escape(transfer_summary)}</p>" + (content_html if content_text else "")
            content_text = transfer_summary + (f"\n{content_text}" if content_text else "")
        elif action == FeedbackProcessRecord.ACTION_ACCEPTED:
            # Legacy/mobile clients omit the field. New acceptance forms always
            # send it, including an empty value, which is rejected atomically.
            if "estimatedCompletionDate" in payload:
                raw_estimate = payload["estimatedCompletionDate"]
                if not isinstance(raw_estimate, str) or not raw_estimate.strip():
                    return _error("请填写预计完成时间", status=400, code="ESTIMATED_COMPLETION_DATE_REQUIRED")
                try:
                    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw_estimate):
                        raise ValueError
                    estimated_date = date.fromisoformat(raw_estimate)
                except ValueError:
                    return _error("请输入有效的预计完成日期", status=400, code="INVALID_ESTIMATED_COMPLETION_DATE")
                expected_date = item.expected_completion_date.isoformat() if item.expected_completion_date else ""
                if payload.get("expectedCompletionDate", expected_date) != expected_date:
                    return _error("期望完成时间已变化，请重新打开任务后确认", status=409, code="EXPECTED_COMPLETION_DATE_CHANGED")
                next_values["estimated_completion_date"] = estimated_date
                delay = max(0, (estimated_date - item.expected_completion_date).days) if item.expected_completion_date else None
                content_text = f"预计完成时间：{estimated_date.isoformat()}；期望完成时间：{expected_date or '未设置'}；预计延期：{str(delay) + ' 天' if delay is not None else '无法计算'}"
                content_html = f"<p>{escape(content_text)}</p>"
            to_stage = FeedbackItem.WORKFLOW_STAGE_PROCESSING
            if item.accepted_at is None:
                next_values["accepted_at"] = timezone.now()
        elif action == FeedbackProcessRecord.ACTION_COMPLETED:
            to_stage = FeedbackItem.WORKFLOW_STAGE_COMPLETED
        elif action == FeedbackProcessRecord.ACTION_RETURNED:
            to_stage = FeedbackItem.WORKFLOW_STAGE_PROCESSING
        elif action == FeedbackProcessRecord.ACTION_ARCHIVED:
            to_stage = FeedbackItem.WORKFLOW_STAGE_ARCHIVED
        elif action in {
            FeedbackProcessRecord.ACTION_ABORT_APPROVED,
            FeedbackProcessRecord.ACTION_ABORTED_BY_CREATOR,
        }:
            to_stage = FeedbackItem.WORKFLOW_STAGE_ABORTED

        if to_stage != from_stage:
            next_values.update({
                "workflow_stage": to_stage,
                "workflow_status": (
                    FeedbackItem.WORKFLOW_STATUS_ABORTED
                    if to_stage == FeedbackItem.WORKFLOW_STAGE_ABORTED
                    else FeedbackItem.WORKFLOW_STATUS_ACTIVE
                ),
                "workflow_status_reason": (
                    pending_record.content_text
                    if action == FeedbackProcessRecord.ACTION_ABORT_APPROVED and pending_record
                    else content_text if to_stage == FeedbackItem.WORKFLOW_STAGE_ABORTED else ""
                ),
                "is_processed": to_stage == FeedbackItem.WORKFLOW_STAGE_ARCHIVED,
            })

        record = None
        if action in {FeedbackProcessRecord.ACTION_INTERVENTION_REQUESTED, FeedbackProcessRecord.ACTION_INTERVENTION_ABANDONED}:
            record = FeedbackProcessRecord.objects.create(
                item=item, action=action, from_stage=from_stage, to_stage=to_stage,
                content_html=content_html, content_text=content_text,
                actor_user_id=request_user_id, actor_name=request_name,
                target_user_id=target_user_id, target_name=target_name,
            )
            if action == FeedbackProcessRecord.ACTION_INTERVENTION_REQUESTED:
                next_values["intervention_request"] = record
            else:
                next_values.update({"pending_abort_record": record, "pending_abort_from_stage": to_stage})
        elif action == FeedbackProcessRecord.ACTION_ABORT_REQUESTED:
            record = FeedbackProcessRecord.objects.create(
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
                "pending_abort_record": record,
                "pending_abort_from_stage": from_stage,
            })
        elif action in {
            FeedbackProcessRecord.ACTION_ABORT_APPROVED,
            FeedbackProcessRecord.ACTION_ABORT_REJECTED,
        }:
            next_values.update({
                "pending_abort_record": None,
                "pending_abort_from_stage": "",
            })

        changed_fields = []
        for field_name, value in next_values.items():
            current_value = getattr(item, field_name)
            if current_value != value:
                setattr(item, field_name, value)
                changed_fields.append(field_name)

        item.updated_at = timezone.now()
        item.save(update_fields=[*changed_fields, "updated_at"])

        if action in {"completed", "aborted_by_creator", "archived", "abort_approved"}:
            from .task_reminders import close_extensions
            close_extensions(item)

        if (
            to_stage == FeedbackItem.WORKFLOW_STAGE_ARCHIVED
            and to_stage != from_stage
        ):
            FeedbackFollow.objects.filter(item_id=item.pk).update(read_at=None)

        if record is None:
            record = FeedbackProcessRecord.objects.create(
                item=item,
                action=action,
                from_stage=from_stage,
                to_stage=to_stage,
                content_html=content_html,
                content_text=content_text,
                actor_user_id=request_user_id,
                actor_name=request_name,
                target_user_id=target_user_id,
                target_name=target_name,
            )

        if (
            action == FeedbackProcessRecord.ACTION_TRANSFERRED
            and follow_after_transfer
        ):
            FeedbackFollow.objects.get_or_create(
                item=item,
                user_id=request_user_id,
            )
        if to_stage != from_stage or action == FeedbackProcessRecord.ACTION_TRANSFERRED:
            _create_feedback_history(
                item,
                FeedbackHistory.ACTION_UPDATE,
                request,
                before=before_values,
                after=_feedback_history_values(item),
                notify=False,
            )

        enqueue_process_notification(
            item, record,
            previous_assignee_name=(old_assignee_name if action == FeedbackProcessRecord.ACTION_TRANSFERRED else ""),
        )

    return JsonResponse({
        "ok": True,
        "record": _serialize_feedback_process_record(record),
        "item": _serialize_feedback_item(
            item,
            include_html=True,
            request_user_id=request_user_id,
            can_manage_app=can_manage_app,
        ),
    }, status=201)


@csrf_exempt
@require_POST
def feedback_item_stage(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if not FeedbackItem.objects.filter(pk=item_id, deleted_at__isnull=True).exists():
        return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
    return _error(
        "请在处理过程中办理任务状态",
        status=409,
        code="WORKFLOW_ACTION_REQUIRED",
    )


@csrf_exempt
@require_POST
def restore_feedback_item(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    item = FeedbackItem.objects.filter(pk=item_id).first()
    if item is None:
        return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
    if not item.deleted_at:
        return JsonResponse({
            "ok": True,
            "changed": False,
            "item": _serialize_feedback_item(
                item,
                request_user_id=_request_identity(request)[0],
                can_manage_app=_request_can_manage_app(request),
            ),
        })
    denied = _feedback_write_denied(request, item)
    if denied is not None:
        return denied
    with transaction.atomic():
        item = FeedbackItem.objects.select_for_update().filter(pk=item_id).first()
        if item is None:
            return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
        before = _feedback_history_values(item)
        # Re-check after locking: concurrent restore retries must not notify twice.
        was_deleted = item.deleted_at is not None
        item.deleted_at = None
        item.deleted_by_user_id = ""
        item.deleted_by_name = ""
        item.save(update_fields=["deleted_at", "deleted_by_user_id", "deleted_by_name", "updated_at"])
        _create_feedback_history(
            item,
            FeedbackHistory.ACTION_RESTORE,
            request,
            before=before,
            after=before,
            notify=was_deleted,
        )
    request_user_id, _request_name = _request_identity(request)
    return JsonResponse({
        "ok": True,
        "changed": True,
        "item": _serialize_feedback_item(
            item,
            request_user_id=request_user_id,
            can_manage_app=_request_can_manage_app(request),
        ),
    })


@csrf_exempt
@require_http_methods(["DELETE"])
def purge_feedback_item(request, item_id: int):
    denied = _ensure_app_admin(request)
    if denied is not None:
        return denied
    with transaction.atomic():
        item = FeedbackItem.objects.select_for_update().filter(
            pk=item_id,
            deleted_at__isnull=False,
        ).first()
        if item is None:
            return _error("回收站中不存在这条提议", status=404, code="ITEM_NOT_FOUND")

        # Django's cascade removes attachment rows but intentionally leaves
        # FileField objects in storage.  Capture them before deleting the item
        # and remove the physical files only after the database commit.
        attachment_files = []
        for attachment in FeedbackAttachment.objects.select_for_update().filter(item=item):
            try:
                storage = attachment.file.storage
                stored_name = attachment.file.name
            except (AttributeError, ValueError, SuspiciousFileOperation):
                storage = None
                stored_name = ""
            if storage is not None and stored_name:
                attachment_files.append((storage, stored_name))
        enqueue_notification(
            item, event_key=f"item:{item.pk}:purge", action="purge",
            actor_name=_request_identity(request)[1] or _request_identity(request)[0],
        )
        item.delete()
        for storage, stored_name in attachment_files:
            transaction.on_commit(
                lambda storage=storage, stored_name=stored_name: _delete_feedback_stored_file(
                    storage,
                    stored_name,
                )
            )
    return JsonResponse({"ok": True, "deleted": True, "itemId": item_id})


@require_GET
def feedback_item_history(request, item_id: int):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    if not FeedbackItem.objects.filter(pk=item_id).exists():
        return _error("提议记录不存在", status=404, code="ITEM_NOT_FOUND")
    page_size = _positive_int(request.GET.get("pageSize"), 50, maximum=100)
    rows = FeedbackHistory.objects.filter(item_id=item_id)[:page_size]
    return JsonResponse({
        "items": [_serialize_feedback_history(item) for item in rows],
        "pageSize": page_size,
    })


@require_GET
def feedback_recent_selections(request):
    denied = _ensure_app_access(request)
    if denied is not None:
        return denied
    user_id, _name = _request_identity(request)
    if not user_id:
        return _error("请先登录", status=401, code="MISSING_AUTH_TOKEN")
    try:
        _departments, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _org_error(exc)
    choices = recent_feedback_selections(user_id, employees)
    response = JsonResponse({
        "categories": choices["category"],
        "assignees": [
            {key: employee[key] for key in (
                "userId", "name", "rawName", "avatarUrl", "departments", "pinyin", "pinyinInitials",
            ) if key in employee}
            for employee in choices["assignee"]
        ],
        "orgRevision": org_revision,
    })
    response["Cache-Control"] = "private, no-store"
    return response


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
