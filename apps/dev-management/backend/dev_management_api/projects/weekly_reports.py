"""Project-scoped weekly reports. GETs never create periods or upload drafts."""
from datetime import datetime, time, timedelta
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Count, Min, OuterRef, Subquery, Value
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.html import strip_tags

from .models import (DevelopmentProject, ProjectWeeklyReport, ProjectWeeklyReportPolicy,
                     ProjectWeeklyReportAttachment, ProjectWeeklyReportUpload)
from .locking import lock_project
from ..shared.exceptions import DomainError
from ..shared.services import actor_id, actor_name, actor_context
from ..shared.authentication import raw_request
from ..shared.audit import record_audit_change
from ..access.permission_service import request_can_edit_project

ZONE = ZoneInfo("Asia/Shanghai")
WEEKLY_FILE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".avif", ".heic",
    ".mp4", ".webm", ".mov", ".avi", ".mkv", ".m4v", ".mpeg", ".mpg", ".3gp",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".zip",
}


def validate_upload(file):
    if Path(file.name or "").suffix.lower() not in WEEKLY_FILE_EXTENSIONS:
        raise DomainError("周报附件请选择图片、视频、PDF、Office文档、文本或ZIP文件", code="WEEKLY_REPORT_FILE_TYPE_INVALID")


def iso(value):
    return value.astimezone(ZONE).isoformat() if value else None

def week_start(now):
    day = now.astimezone(ZONE).date()
    return day - timedelta(days=day.weekday())


def deadline(week):
    return datetime.combine(week + timedelta(days=4), time(17, 30), ZONE)


def state_of(project):
    return {"status": project.status, "start": str(project.start_date or ""),
            "createdAt": project.created_at.isoformat(), "deleted": project.deleted_at is not None}


def qualifies(state, cutoff):
    created = parse_datetime(state["createdAt"])
    start = parse_date(state.get("start", ""))
    effective = max(created, datetime.combine(start, time.min, ZONE)) if start else created
    return not state.get("deleted") and state["status"] not in {"暂停", "已完成"} and effective < cutoff


def started(project, now):
    return qualifies(state_of(project), now + timedelta(microseconds=1))


def valid_week(value, now=None):
    now = now or timezone.now()
    week = parse_date(str(value or ""))
    policy = ProjectWeeklyReportPolicy.objects.get(pk=1)
    if not week or week.weekday() or week > week_start(now) or week < week_start(policy.enabled_at):
        raise DomainError("请选择功能启用后、且不晚于本周的周报周期", code="WEEKLY_REPORT_WEEK_INVALID")
    return week


@transaction.atomic
def synchronize_project(project, now=None):
    now = now or timezone.now()
    policy = ProjectWeeklyReportPolicy.objects.filter(pk=1).first()
    if not policy or project.created_at is None:
        return
    previous = project.weekly_reports.defer("content").order_by("-week_start").first()
    first = max(week_start(policy.enabled_at), week_start(project.created_at))
    cursor = previous.week_start if previous else first
    prior_state = previous.eligibility_snapshot.get("state", state_of(project)) if previous else state_of(project)
    current = week_start(now)
    while cursor <= current:
        row, _ = ProjectWeeklyReport.objects.get_or_create(project=project, week_start=cursor)
        snapshot = row.eligibility_snapshot or {}
        frozen = snapshot.get("frozen", False)
        if not frozen:
            sample = prior_state if now >= deadline(cursor) else state_of(project)
            row.required = qualifies(sample, deadline(cursor))
            frozen = now >= deadline(cursor)
        row.eligibility_snapshot = {"frozen": frozen, "state": state_of(project) if cursor == current else prior_state}
        row.save(update_fields=["required", "eligibility_snapshot"])
        cursor += timedelta(days=7)


def missing_history(week):
    return ProjectWeeklyReport.objects.filter(
        week_start__lt=week, required=True, submitted_at__isnull=True,
    )


def annotate_missing_history(queryset, week):
    history = missing_history(week).filter(project_id=OuterRef("pk")).order_by().values("project_id")
    history = history.annotate(count=Count("pk"), oldest_week=Min("week_start"))
    return queryset.annotate(
        _weekly_history_week=Value(week),
        _weekly_missing_count=Subquery(history.values("count")[:1]),
        _weekly_oldest_missing=Subquery(history.values("oldest_week")[:1]),
    )


def summary(project, row=None, now=None, request=None):
    now = now or timezone.now()
    week = week_start(now)
    # A list prefetch can cross Monday midnight before serialization finishes.
    if row is not None and row.week_start != week:
        row = None
    cutoff = deadline(week)
    required = (row.required if row else qualifies(state_of(project), cutoff)) and started(project, now)
    submitted = bool(row and row.submitted_at)
    if getattr(project, "_weekly_history_week", None) == week:
        missing_count = project._weekly_missing_count or 0
        oldest_missing = project._weekly_oldest_missing
    else:
        history = missing_history(week).filter(project=project).aggregate(
            count=Count("pk"), oldest_week=Min("week_start"),
        )
        missing_count, oldest_missing = history["count"], history["oldest_week"]
    return {"weekStart": str(week), "weekEnd": str(week + timedelta(days=6)),
            "deadline": cutoff.isoformat(), "nextWeekAt": datetime.combine(week + timedelta(days=7), time.min, ZONE).isoformat(),
            "serverNow": now.isoformat(), "required": required,
            "status": "submitted" if submitted else "overdue" if required and now >= cutoff else "pending" if required else "not_required",
            "reportId": row.pk if row else None, "revision": row.revision if row else 0,
            "submittedAt": iso(row.submitted_at) if submitted else None,
            "late": bool(submitted and row.required and row.submitted_at >= cutoff),
            "historicalMissingCount": missing_count,
            "oldestMissingWeekStart": oldest_missing.isoformat() if oldest_missing else None,
            "canEdit": bool(request and request_can_edit_project(raw_request(request), project))}


def payload(row, request):
    from ..attachments.serializers import AttachmentSerializer
    cutoff = deadline(row.week_start)
    return {"id": row.pk, "projectId": row.project_id, "weekStart": str(row.week_start),
            "weekEnd": str(row.week_start + timedelta(days=6)), "deadline": cutoff.isoformat(),
            "required": row.required, "content": row.content, "revision": row.revision,
            "submittedAt": iso(row.submitted_at),
            "submittedBy": row.submitted_by_name, "updatedBy": row.updated_by_name,
            "updatedAt": iso(row.updated_at) if row.submitted_at else None,
            "late": bool(row.submitted_at and row.required and row.submitted_at >= cutoff),
            "status": "submitted" if row.submitted_at else "overdue" if row.required and timezone.now() >= cutoff else "pending" if row.required else "not_required",
            "attachments": [AttachmentSerializer(link.attachment, context={"request": request}).data for link in row.attachment_links.all() if link.attachment.deleted_at is None]}


class SafeReportHTML(HTMLParser):
    """Match the existing editor's passive formatting; never retain executable markup."""
    tags = {"p", "div", "br", "strong", "b", "em", "i", "u", "s", "ul", "ol", "li", "blockquote", "pre", "code", "h1", "h2", "h3", "h4", "span", "a", "img"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output = []
        self.hidden = 0
    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "iframe", "object"}:
            self.hidden += 1
        if self.hidden or tag not in self.tags:
            return
        safe = []
        for key, value in attrs:
            value = value or ""
            if key == "href" and tag == "a" and value.lower().startswith(("https://", "http://", "mailto:")):
                safe.append(f' href="{escape(value, quote=True)}" rel="noopener noreferrer"')
            if key == "src" and tag == "img" and value.lower().startswith(("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,", "data:image/gif;base64,")) and len(value) <= 12 * 1024 * 1024:
                safe.append(f' src="{escape(value, quote=True)}"')
        if tag != "img" or safe:
            self.output.append(f'<{tag}{"".join(safe)}>')
    def handle_endtag(self, tag):
        if tag in {"script", "style", "iframe", "object"}:
            self.hidden = max(0, self.hidden - 1)
        elif not self.hidden and tag in self.tags and tag not in {"br", "img"}:
            self.output.append(f"</{tag}>")
    def handle_data(self, text):
        if not self.hidden:
            self.output.append(escape(text))


def clean_content(value):
    parser = SafeReportHTML()
    parser.feed(value)
    return "".join(parser.output)


def require_edit(project, request):
    if not request_can_edit_project(raw_request(request), project):
        raise DomainError("无权维护当前项目周报", code="WEEKLY_REPORT_FORBIDDEN", status_code=403)


def draft_owner(request):
    context = actor_context(request)
    return {"subject_user_id": context["subject_user_id"], "actor_user_id": context["actor_user_id"]}


def stage_upload(attachment, project_id, request):
    project = lock_project(project_id)
    require_edit(project, request)
    meta = attachment.metadata.get("weeklyReportDraft", {}) if isinstance(attachment.metadata, dict) else {}
    if not isinstance(meta, dict):
        raise DomainError("周报上传会话无效", code="WEEKLY_REPORT_DRAFT_INVALID")
    week = valid_week(meta.get("weekStart"))
    try:
        session = UUID(str(meta.get("sessionId", "")))
    except (ValueError, TypeError):
        raise DomainError("周报上传会话无效", code="WEEKLY_REPORT_DRAFT_INVALID")
    return ProjectWeeklyReportUpload.objects.create(project=project, week_start=week, session_id=session,
        attachment=attachment, expires_at=timezone.now() + timedelta(hours=24), **draft_owner(request))


def audit_snapshot(row):
    return {"name": f"{row.project.name} · {row.week_start}周报", "projectId": row.project_id,
            "weekStart": str(row.week_start), "content": row.content, "submittedAt": row.submitted_at,
            "submittedBy": row.submitted_by_name, "revision": row.revision,
            "attachments": [{"attachmentId": link.attachment_id, "name": link.attachment.original_name} for link in row.attachment_links.all()]}


@transaction.atomic
def save_report(project_id, data, request, report_id=None, delete=False):
    from ..attachments.services import AttachmentService
    project = lock_project(project_id)
    require_edit(project, request)
    now = timezone.now()
    synchronize_project(project, now)
    week = valid_week(data["weekStart"], now)
    row = ProjectWeeklyReport.objects.select_for_update().filter(project=project, week_start=week).first()
    if row is None:
        raise DomainError("项目在所选周期尚未创建", code="WEEKLY_REPORT_WEEK_INVALID")
    if report_id is not None and row.pk != int(report_id):
        raise DomainError("周报不存在", code="WEEKLY_REPORT_NOT_FOUND", status_code=404)
    if row.revision != data["revision"]:
        raise DomainError("周报已被他人修改，请刷新核对后重新提交", code="WEEKLY_REPORT_CONFLICT", status_code=409)
    if report_id is None and row.submitted_at:
        raise DomainError("本周已有周报，请刷新后修改", code="WEEKLY_REPORT_CONFLICT", status_code=409)
    before = audit_snapshot(row)
    old_links = list(row.attachment_links.all())
    old_ids = {link.attachment_id for link in old_links}
    wanted = [] if delete else data["attachmentIds"]
    content = "" if delete else clean_content(data["content"])
    visible_text = unescape(strip_tags(content)).translate(dict.fromkeys(map(ord, "\u200b\u200c\u200d\ufeff"))).strip()
    if not delete and not visible_text and "<img src=" not in content and not wanted:
        raise DomainError("请填写周报正文或上传至少一个附件", code="WEEKLY_REPORT_CONTENT_REQUIRED")
    new_ids = set(wanted) - old_ids
    drafts = list(ProjectWeeklyReportUpload.objects.select_for_update().filter(
        attachment_id__in=new_ids, project=project, week_start=week, session_id=data.get("sessionId"),
        expires_at__gt=now, attachment__deleted_at__isnull=True, **draft_owner(request)))
    if {draft.attachment_id for draft in drafts} != new_ids:
        raise DomainError("附件暂存已过期或不属于当前周报及身份，请重新上传", code="WEEKLY_REPORT_ATTACHMENT_INVALID", status_code=409)
    # Lock only validated, project-scoped attachments; never accept arbitrary shared IDs.
    AttachmentService.lock_for_link_changes(old_ids | new_ids, request=request)
    row.content = content
    if delete:
        row.submitted_at = None
        row.submitted_by_user_id = row.submitted_by_name = ""
    elif row.submitted_at is None:
        row.submitted_at = now
        row.submitted_by_user_id = actor_id(request)
        row.submitted_by_name = actor_name(request)
    row.updated_by_name = actor_name(request)
    row.revision += 1
    row.save()
    for index, identity in enumerate(wanted):
        ProjectWeeklyReportAttachment.objects.update_or_create(report=row, attachment_id=identity, defaults={"sort_order": index})
    ProjectWeeklyReportUpload.objects.filter(pk__in=[d.pk for d in drafts]).delete()
    removed = row.attachment_links.exclude(attachment_id__in=wanted)
    _, deleted_ids = AttachmentService.remove_links(removed)
    AttachmentService.clean_material_orphans(deleted_ids)
    if hasattr(row, "_prefetched_objects_cache"):
        row._prefetched_objects_cache.clear()
    record_audit_change(request, object_type="project_weekly_report", object_id=row.pk,
        action="delete" if delete else "update" if before["submittedAt"] else "create",
        summary=f"{project.name} · {week}周报", before=before, after=audit_snapshot(row))
    return row, summary(project, row if week == week_start(now) else project.weekly_reports.filter(week_start=week_start(now)).first(), now, request)


@transaction.atomic
def maintain():
    from ..attachments.services import AttachmentService
    now = timezone.now()
    policy = ProjectWeeklyReportPolicy.objects.select_for_update().get(pk=1)
    for project in DevelopmentProject.objects.select_for_update().filter(deleted_at__isnull=True).order_by("pk"):
        synchronize_project(project, now)
    for draft in ProjectWeeklyReportUpload.objects.select_for_update().filter(expires_at__lte=now).select_related("attachment")[:100]:
        attachment = draft.attachment
        draft.delete()
        if not AttachmentService._has_links(attachment):
            attachment.deleted_at = now
            attachment.save(update_fields=["deleted_at"])
            AttachmentService.clean_material_orphans([attachment.pk])
    policy.synchronized_at = now
    policy.save(update_fields=["synchronized_at"])
    return {"synchronizedAt": now.isoformat()}
