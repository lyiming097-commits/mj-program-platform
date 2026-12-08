"""Private comments with recipient snapshots, separate from log submission and review."""

import hashlib
import json
import uuid
from collections import defaultdict
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from ..models import (
    CrmWorkLog, CrmWorkLogComment as Comment, CrmWorkLogCommentRecipient as Recipient,
    Department, DepartmentEmployee, Employee,
)
from . import permissions, worklogs


AUDIENCE_LABELS = {"owner": "本人", "leader": "组长", "supervisor": "大区主管", "custom": "其他自选"}
MAX_CONTENT = 5000
MAX_RECIPIENTS = 300
COMMENT_TIME_ZONE = ZoneInfo("Asia/Shanghai")
RELATIONS = (
    "supervised_user_ids_by_user", "leader_user_ids_by_user", "deputy_user_ids_by_user",
    "mentor_user_ids_by_user", "business_owner_user_ids_by_user",
)


def _recipient_directory(request, log):
    """Resolve all eligible viewers in batches, rather than authorizing N candidates."""
    scope = permissions.build_crm_sales_org_scope()
    people = worklogs._work_log_people()
    admins = permissions.get_crm_permission_user_ids(permissions.CRM_PERMISSION_ADMIN)
    owner_id = log.employee_user_id
    if scope["configured"]:
        sales_ids = set(scope["user_ids"]) | admins
        for key in RELATIONS:
            sales_ids.update(user_id for user_id, related in scope.get(key, {}).items() if related)
        viewers = set(admins)
        if owner_id in scope["user_ids"]:
            for key in RELATIONS[:-1]:
                viewers.update(user_id for user_id, related in scope.get(key, {}).items() if owner_id in related)
        if owner_id in sales_ids:
            viewers.add(owner_id)
    else:
        # Before custom sales organization setup, department managers can view descendants.
        sales_ids = {row["userId"] for row in people}
        viewers = {owner_id} | admins
        departments = list(Department.objects.values("dept_id", "parent_dept_id", "manager_user_id"))
        children = defaultdict(list)
        for row in departments:
            children[row["parent_dept_id"]].append(row["dept_id"])
        owner_departments = set(DepartmentEmployee.objects.filter(employee_id=owner_id)
            .values_list("department_id", flat=True))
        enabled = worklogs.get_crm_enabled_department_ids()
        for row in departments:
            manager = str(row["manager_user_id"] or "").strip()
            if manager and owner_departments & enabled & permissions._collect_descendant_department_ids(
                    {row["dept_id"]}, children):
                viewers.add(manager)
    if log.submitted_at:
        viewers.update(log.report_targets.values_list("target_user_id", flat=True))
    # The caller has already passed the real permission check, including Auth-only admin access.
    viewers.add(worklogs._current_user_id(request))
    allowed = viewers & sales_ids
    directory = {row["userId"]: row for row in people if row["userId"] in allowed}
    groups = {
        "owner": {owner_id},
        "leader": {user_id for user_id, members in scope.get("leader_user_ids_by_user", {}).items()
            if owner_id in members},
        "supervisor": {user_id for user_id, members in scope.get("supervised_user_ids_by_user", {}).items()
            if owner_id in members},
    }
    options = []
    for key, label in AUDIENCE_LABELS.items():
        members = [{"userId": user_id, "name": directory[user_id]["name"]}
            for user_id in sorted(groups.get(key, set()), key=lambda value: (directory.get(value, {}).get("name", ""), value))
            if user_id in directory]
        disabled = key != "custom" and not members
        options.append({"value": key, "label": label, "members": members, "disabled": disabled,
            "reason": f"当前没有可查看该日志的{label}" if disabled else ""})
    return list(directory.values()), options


def _normalize(data):
    if not isinstance(data.get("content"), str):
        raise worklogs.WorkLogPayloadError("评论意见必须是文本")
    content = worklogs._text(data.get("content"), "评论意见", MAX_CONTENT)
    if not content:
        raise worklogs.WorkLogPayloadError("请填写评论意见")
    audiences = data.get("audiences")
    if (not isinstance(audiences, list) or not audiences
            or any(not isinstance(key, str) or key not in AUDIENCE_LABELS for key in audiences)):
        raise worklogs.WorkLogPayloadError("请选择评论可见范围")
    audiences = [key for key in AUDIENCE_LABELS if key in audiences]
    raw_ids = data.get("userIds", [])
    if not isinstance(raw_ids, list) or len(raw_ids) > MAX_RECIPIENTS or any(
            not isinstance(value, str) or not value.strip() or len(value.strip()) > 64 for value in raw_ids):
        raise worklogs.WorkLogPayloadError("自选人员格式错误")
    user_ids = sorted({value.strip() for value in raw_ids})
    if "custom" in audiences and not user_ids:
        raise worklogs.WorkLogPayloadError("请选择其他自选人员")
    if "custom" not in audiences and user_ids:
        raise worklogs.WorkLogPayloadError("选择自选人员时请同时选择其他自选范围")
    try:
        request_id = uuid.UUID(str(data.get("requestId") or ""))
    except (ValueError, AttributeError) as exc:
        raise worklogs.WorkLogPayloadError("缺少有效的评论请求标识，请重试") from exc
    activity_key = data.get("activityKey", "")
    if not isinstance(activity_key, str) or len(activity_key) > 80:
        raise worklogs.WorkLogPayloadError("该条销售活动标识无效")
    normalized = {"content": content, "audiences": audiences, "userIds": user_ids}
    if activity_key:
        normalized["activityKey"] = activity_key
    request_hash = hashlib.sha256(json.dumps(normalized, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return content, audiences, user_ids, request_id, request_hash, activity_key


def _activity_label(log, key):
    if not key:
        return ""
    kind, _, identifier = key.partition(":")
    if kind == "online" and identifier:
        name = log.visit_details.filter(activity_type="online", detail_id=identifier).values_list("customer_name", flat=True).first()
        if name is not None:
            return f"线上交流 · {name or '客户'}"[:255]
    if kind == "offline" and identifier:
        name = log.customer_registrations.filter(customer_key=f"id:{identifier}").values_list("detail__customer_name", flat=True).first()
        if name is None:
            name = next((row["customerName"] for row in worklogs._initial_visit_items(log.employee_user_id, log.work_date)
                         if row.get("customerId") == identifier), None)
        if name is not None:
            return f"线下拜访 · {name or '客户'}"[:255]
    raise worklogs.WorkLogPayloadError("该条活动不在这份日志中，请刷新后重试")


def _author_avatars(comments):
    # Resolve only authors of already-authorized comments, including former sales members.
    author_ids = {comment.author_user_id for comment in comments}
    return dict(Employee.objects.filter(user_id__in=author_ids).values_list("user_id", "avatar_url"))


def _serialize(comment, viewer_id, author_avatars=None):
    if author_avatars is None:
        author_avatars = _author_avatars([comment])
    result = {"id": str(comment.pk), "authorUserId": comment.author_user_id,
        "authorName": comment.author_name,
        "authorAvatarUrl": str(author_avatars.get(comment.author_user_id) or "").strip(),
        "content": comment.content, "activityKey": comment.activity_key, "activityLabel": comment.activity_label,
        "createdAt": comment.created_at.isoformat(), "audiences": comment.audiences,
        "audienceLabels": [AUDIENCE_LABELS[key] for key in comment.audiences if key in AUDIENCE_LABELS],
        "isUnread": comment.author_user_id != viewer_id and any(
            row.user_id == viewer_id and row.read_at is None for row in comment.recipients.all())}
    if comment.author_user_id == viewer_id:
        result["recipients"] = [{"userId": row.user_id, "name": row.name} for row in comment.recipients.all()]
    return result


def unread_recipients(viewer_id):
    return Recipient.objects.filter(user_id=viewer_id, read_at__isnull=True).exclude(
        comment__author_user_id=viewer_id)


def _visible_comment_rows(viewer_id):
    recipients = Recipient.objects.filter(comment_id=OuterRef("pk"), user_id=viewer_id)
    return Comment.objects.annotate(is_recipient=Exists(recipients)).filter(
        Q(author_user_id=viewer_id) | Q(is_recipient=True))


@require_GET
def work_log_comment_history(request):
    viewer_id = worklogs._current_user_id(request)
    if not viewer_id:
        return worklogs._json_response_error("登录状态已失效", 401)
    context = worklogs._request_context(request)
    if not worklogs._has_work_log_read_access(context):
        return worklogs._json_response_error("当前账号无权查看工作日志评论", 403)
    employee_id = request.GET.get("employeeUserId", "").strip()
    if not employee_id or len(employee_id) > 64:
        return worklogs._json_response_error("请选择员工")
    order = request.GET.get("order", "desc")
    if order not in ("asc", "desc"):
        return worklogs._json_response_error("评论排序格式不正确")
    try:
        first = worklogs._parse_work_date(request.GET["from"]) if request.GET.get("from") else None
        last = worklogs._parse_work_date(request.GET["to"]) if request.GET.get("to") else None
        work_date = worklogs._parse_work_date(request.GET["workDate"]) if request.GET.get("workDate") else None
        page = int(request.GET.get("page", 1))
        if not 1 <= page <= 1000000:
            raise worklogs.WorkLogPayloadError("评论页码超出范围")
        if first and last and last < first:
            raise worklogs.WorkLogPayloadError("开始日期不能晚于结束日期")
    except (ValueError, worklogs.WorkLogPayloadError) as exc:
        return worklogs._json_response_error(str(exc))

    visible = _visible_employee_comments(request, viewer_id, employee_id)
    if first:
        visible = visible.filter(created_at__gte=datetime.combine(first, time.min, COMMENT_TIME_ZONE))
    if last:
        visible = visible.filter(created_at__lt=datetime.combine(last + timedelta(days=1), time.min, COMMENT_TIME_ZONE))
    if work_date:
        visible = visible.filter(work_log__work_date=work_date)
    authors = {}
    for user_id, name in visible.order_by("author_name", "author_user_id").values_list("author_user_id", "author_name").distinct():
        authors[user_id] = {"userId": user_id, "name": name or user_id}
    if author := request.GET.get("authorUserId"):
        visible = visible.filter(author_user_id=author)
    page_size = 20
    total = visible.count()
    page = min(page, max(1, (total + page_size - 1) // page_size))
    ordering = ("created_at", "pk") if order == "asc" else ("-created_at", "-pk")
    rows = list(visible.order_by(*ordering).select_related("work_log")
                .prefetch_related("recipients")[(page - 1) * page_size:page * page_size])
    avatars = _author_avatars(rows)
    return JsonResponse({"items": [{**_serialize(row, viewer_id, avatars), "employeeUserId": row.work_log.employee_user_id,
                                    "employeeName": row.work_log.employee_name, "workDate": row.work_log.work_date.isoformat()}
                                   for row in rows], "total": total, "page": page, "pageSize": page_size,
                         "authors": list(authors.values()), "hasMore": page * page_size < total},
                        headers={"Cache-Control": "private, no-store"})


def _visible_employee_comments(request, viewer_id, employee_id):
    rows = _visible_comment_rows(viewer_id).filter(work_log__employee_user_id=employee_id)
    if worklogs._can_view_employee_work_logs(request, employee_id):
        return rows
    return rows.filter(work_log__submitted_at__isnull=False,
                       work_log__report_targets__target_user_id=viewer_id).distinct()


@require_GET
def work_log_comment_calendar(request):
    viewer_id = worklogs._current_user_id(request)
    if not viewer_id:
        return worklogs._json_response_error("登录状态已失效", 401)
    if not worklogs._has_work_log_read_access(worklogs._request_context(request)):
        return worklogs._json_response_error("当前账号无权查看工作日志评论", 403)
    employee_id = request.GET.get("employeeUserId", "").strip()
    if not employee_id or len(employee_id) > 64:
        return worklogs._json_response_error("请选择员工")
    try:
        first = worklogs._parse_work_date(f"{request.GET.get('month', '')}-01")
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))
    next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    rows = _visible_employee_comments(request, viewer_id, employee_id).filter(
        work_log__work_date__gte=first, work_log__work_date__lt=next_month)
    counts = rows.order_by().values("work_log__work_date").annotate(total=Count("pk", distinct=True))
    unread_ids = unread_recipients(viewer_id).values("comment_id")
    unread = {row["work_log__work_date"]: row["total"] for row in
              rows.filter(pk__in=unread_ids).order_by().values("work_log__work_date")
              .annotate(total=Count("pk", distinct=True))}
    return JsonResponse({"days": {row["work_log__work_date"].isoformat(): {
        "total": row["total"], "unread": unread.get(row["work_log__work_date"], 0)} for row in counts}},
        headers={"Cache-Control": "private, no-store"})


def unread_fields(log, viewer_id):
    unread = getattr(log, "work_log_current_viewer_comment_unread", None)
    if unread is None:
        unread = unread_recipients(viewer_id).filter(comment__work_log=log).exists()
    return {"currentViewerCommentUnread": bool(unread)}


@csrf_exempt
@require_http_methods(["POST"])
def work_log_comments_read(request, employee_user_id, work_date):
    viewer_id = worklogs._current_user_id(request)
    if not viewer_id:
        return worklogs._json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    try:
        day = worklogs._parse_work_date(work_date)
        data = worklogs._json_body(request)
        ids = data.get("commentIds")
        if not isinstance(ids, list) or not ids or len(ids) > 100:
            raise worklogs.WorkLogPayloadError("请选择已阅读的评论")
        try:
            ids = {uuid.UUID(str(value)) for value in ids}
        except (ValueError, AttributeError) as exc:
            raise worklogs.WorkLogPayloadError("评论标识格式错误") from exc
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))
    log = CrmWorkLog.objects.filter(employee_user_id=employee_user_id, work_date=day).first()
    if log is None or not worklogs._can_view_work_log(request, log):
        return worklogs._json_response_error("当前账号无权查看该工作日志", 403, "FORBIDDEN")
    # Explicit IDs ensure an unseen page or a concurrent new comment stays unread.
    unread_recipients(viewer_id).filter(comment__work_log=log, comment_id__in=ids).update(read_at=timezone.now())
    return JsonResponse({"ok": True, **unread_fields(log, viewer_id)})


def _retry_response(existing, request_hash, viewer_id):
    if existing.request_hash != request_hash:
        return worklogs._json_response_error("同一评论请求标识不能用于不同内容", 409, "REQUEST_ID_CONFLICT")
    return JsonResponse({"ok": True, "exists": True, "available": True, "idempotent": True,
        "item": _serialize(existing, viewer_id)})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def work_log_comments(request, employee_user_id, work_date):
    viewer_id = worklogs._current_user_id(request)
    if not viewer_id:
        return worklogs._json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    try:
        day = worklogs._parse_work_date(work_date)
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))
    log = CrmWorkLog.objects.filter(employee_user_id=employee_user_id, work_date=day).first()
    can_view = worklogs._can_view_work_log(request, log) if log else worklogs._can_view_employee_work_logs(
        request, employee_user_id)
    if not can_view:
        return worklogs._json_response_error("当前账号无权查看该工作日志", 403, "FORBIDDEN")
    # An attendance grant adds reads, including for salespeople with both roles;
    # publishing still requires their original owner/team/report access.
    can_comment = (worklogs._can_view_work_log(request, log, allow_attendance=False) if log else
        worklogs._can_view_employee_work_logs(request, employee_user_id, allow_attendance=False))
    if request.method == "POST" and not can_comment:
        return worklogs._json_response_error("当前账号只能查看工作日志，不能发表评论", 403, "FORBIDDEN")
    if log is None:
        if request.method == "POST":
            return worklogs._json_response_error("请先保存日志后发表评论", 400, "WORK_LOG_REQUIRED")
        return JsonResponse({"items": [], "exists": False, "canComment": False, "readOnly": not can_comment, "people": [],
            "visibilityOptions": [], "available": True, "commentUnreadAvailable": True})
    if request.method == "GET":
        try:
            page = int(request.GET.get("page", 1))
            page_size = min(100, max(1, int(request.GET.get("pageSize", 20))))
            if not 1 <= page <= 1000000:
                raise ValueError
        except (ValueError, TypeError):
            return worklogs._json_response_error("评论分页格式错误")
        visible = _visible_comment_rows(viewer_id).filter(work_log=log)
        activity_counts = {row["activity_key"]: row["count"] for row in visible.exclude(activity_key="")
                           .order_by().values("activity_key").annotate(count=Count("pk"))}
        if activity_key := request.GET.get("activityKey"):
            if len(activity_key) > 80:
                return worklogs._json_response_error("该条销售活动标识无效")
            visible = visible.filter(activity_key=activity_key)
        if focus_id := request.GET.get("focusId"):
            try:
                focus_id = uuid.UUID(focus_id)
            except ValueError:
                return worklogs._json_response_error("评论标识无效")
            target = visible.filter(pk=focus_id).first()
            if target is not None:
                before = visible.filter(Q(created_at__gt=target.created_at) |
                    Q(created_at=target.created_at, pk__gt=target.pk)).count()
                page = before // page_size + 1
        total = visible.count()
        people, options = _recipient_directory(request, log) if can_comment else ([], [])
        rows = list(visible.prefetch_related("recipients")[(page - 1) * page_size:page * page_size])
        author_avatars = _author_avatars(rows)
        return JsonResponse({"items": [_serialize(row, viewer_id, author_avatars) for row in rows], "exists": True, "canComment": can_comment, "readOnly": not can_comment,
            "people": people, "visibilityOptions": options, "available": True, "commentUnreadAvailable": True,
            "page": page, "pageSize": page_size, "total": total, "hasMore": page * page_size < total, "activityCounts": activity_counts},
            headers={"Cache-Control": "private, no-store"})
    try:
        content, audiences, user_ids, request_id, request_hash, activity_key = _normalize(worklogs._json_body(request))
        existing = Comment.objects.filter(work_log=log, author_user_id=viewer_id, request_id=request_id).first()
        if existing:
            return _retry_response(existing, request_hash, viewer_id)
        people, options = _recipient_directory(request, log)
        directory = {row["userId"]: row for row in people}
        option_map = {row["value"]: row for row in options}
        recipient_ids = set(user_ids)
        if recipient_ids - set(directory):
            raise worklogs.WorkLogPayloadError("部分人员已停用或没有该日志查看权限，请重新选择")
        for key in audiences:
            option = option_map[key]
            if option["disabled"]:
                raise worklogs.WorkLogPayloadError(option["reason"])
            recipient_ids.update(row["userId"] for row in option["members"])
        author_name = Employee.objects.filter(user_id=viewer_id).values_list("name", flat=True).first() or viewer_id
        try:
            with transaction.atomic():
                activity_label = _activity_label(log, activity_key)
                comment = Comment.objects.create(work_log=log, author_user_id=viewer_id,
                    author_name=author_name, actor_user_id=worklogs._request_actor_user_id(request),
                    content=content, audiences=audiences, request_id=request_id, request_hash=request_hash,
                    activity_key=activity_key, activity_label=activity_label)
                Recipient.objects.bulk_create([Recipient(comment=comment, user_id=user_id,
                    name=directory[user_id]["name"]) for user_id in sorted(recipient_ids)])
        except IntegrityError:
            existing = Comment.objects.filter(work_log=log, author_user_id=viewer_id, request_id=request_id).first()
            if existing is None:
                raise
            return _retry_response(existing, request_hash, viewer_id)
        return JsonResponse({"ok": True, "exists": True, "available": True, "idempotent": False,
            "item": _serialize(comment, viewer_id)}, status=201)
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))
