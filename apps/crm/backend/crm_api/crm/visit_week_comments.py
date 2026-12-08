"""Weekly visit explanations. Viewing never acknowledges another person's comments."""

import calendar
import hashlib
import json
import re
import uuid
from datetime import date, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Exists, F, OuterRef, Q, Window
from django.db.models.functions import RowNumber
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from ..models import CrmVisitWeekComment as Comment, CrmVisitWeekCommentRead as Read, Employee
from . import views, worklogs


def _period(month, week_start):
    try:
        if not re.fullmatch(r"\d{4}-\d{2}", month or ""):
            raise ValueError
        month_date = date.fromisoformat(month + "-01")
        monday = date.fromisoformat(week_start)
        last = month_date.replace(day=calendar.monthrange(month_date.year, month_date.month)[1])
        if monday.weekday() != 0 or monday > last or monday + timedelta(days=6) < month_date:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        raise worklogs.WorkLogPayloadError("请选择有效的月份和周次")
    if max(month_date, monday) > timezone.localdate():
        raise worklogs.WorkLogPayloadError("该周尚未开始")
    return month_date, monday


def _access(request, employee=None):
    if not worklogs._current_user_id(request):
        return None, worklogs._json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    for guard in (views._ensure_crm_access, views._ensure_not_limited_opportunity_role):
        denied = guard(request)
        if denied is not None:
            return None, denied
    # Use the same active employee directory and organization scope as the visit ranking.
    people = {row["userId"]: row for row in views._crm_visible_employee_profiles(request)}
    if employee is not None and employee not in people:
        return None, worklogs._json_response_error("当前账号无权查看该人员的周说明", 403, "FORBIDDEN")
    return people, None


def _query(request, month, week_start):
    viewer = worklogs._current_user_id(request)
    return Comment.objects.filter(month=month, week_start=week_start).annotate(
        is_read=Exists(Read.objects.filter(comment_id=OuterRef("pk"), user_id=viewer)))


def _items(rows, viewer):
    avatars = dict(Employee.objects.filter(user_id__in={row.author_user_id for row in rows})
        .values_list("user_id", "avatar_url"))
    return [{"id": str(row.pk), "employeeUserId": row.employee_user_id,
        "authorUserId": row.author_user_id, "authorName": row.author_name,
        "authorAvatarUrl": avatars.get(row.author_user_id) or "", "content": row.content,
        "createdAt": row.created_at.isoformat(),
        "isUnread": row.author_user_id != viewer and not getattr(row, "is_read", False)} for row in rows]


@require_http_methods(["GET"])
def week_comment_summary(request):
    people, denied = _access(request)
    if denied is not None:
        return denied
    try:
        month, monday = _period(request.GET.get("month"), request.GET.get("weekStart"))
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))
    viewer = worklogs._current_user_id(request)
    query = _query(request, month, monday).filter(employee_user_id__in=people)
    totals = {row["employee_user_id"]: row for row in query.order_by().values("employee_user_id").annotate(
        total=Count("id"), unread=Count("id", filter=Q(is_read=False) & ~Q(author_user_id=viewer)))}
    latest = list(query.annotate(row_number=Window(expression=RowNumber(), partition_by=[F("employee_user_id")],
        order_by=[F("created_at").desc(), F("id").desc()])).filter(row_number=1))
    return JsonResponse({"items": [{"employeeUserId": row["employeeUserId"],
        "count": totals[row["employeeUserId"]]["total"],
        "hasUnread": bool(totals[row["employeeUserId"]]["unread"]), "latest": row}
        for row in _items(latest, viewer)]})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def week_comments(request, employee_user_id, month, week_start):
    _, denied = _access(request, employee_user_id)
    if denied is not None:
        return denied
    try:
        month_date, monday = _period(month, week_start)
        viewer = worklogs._current_user_id(request)
        query = _query(request, month_date, monday).filter(employee_user_id=employee_user_id)
        if request.method == "GET":
            total = query.count()
            before = request.GET.get("beforeId")
            if before:
                try:
                    cursor = query.get(pk=uuid.UUID(before))
                except (ValueError, Comment.DoesNotExist):
                    raise worklogs.WorkLogPayloadError("周说明分页位置已失效，请刷新")
                query = query.filter(Q(created_at__lt=cursor.created_at)
                    | Q(created_at=cursor.created_at, pk__lt=cursor.pk))
            rows = list(query[:51])
            return JsonResponse({"items": _items(rows[:50], viewer), "total": total, "canComment": True,
                "hasMore": len(rows) > 50, "nextCursor": str(rows[49].pk) if len(rows) > 50 else ""})
        data = worklogs._json_body(request)
        if not isinstance(data.get("content"), str) or not data["content"].strip():
            raise worklogs.WorkLogPayloadError("请填写说明内容")
        content = data["content"].strip()
        if len(content) > 5000:
            raise worklogs.WorkLogPayloadError("说明内容不能超过5000字")
        try:
            request_id = uuid.UUID(str(data.get("requestId") or ""))
        except ValueError:
            raise worklogs.WorkLogPayloadError("缺少有效的请求标识，请重试")
        request_hash = hashlib.sha256(json.dumps([employee_user_id, month, week_start, content],
            ensure_ascii=False).encode()).hexdigest()
        existing = Comment.objects.filter(author_user_id=viewer, request_id=request_id).first()
        if existing is None:
            try:
                with transaction.atomic():
                    existing = Comment.objects.create(employee_user_id=employee_user_id, month=month_date,
                        week_start=monday, content=content, author_user_id=viewer,
                        author_name=Employee.objects.filter(pk=viewer).values_list("name", flat=True).first() or viewer,
                        actor_user_id=worklogs._request_actor_user_id(request),
                        request_id=request_id, request_hash=request_hash)
            except IntegrityError:
                existing = Comment.objects.filter(author_user_id=viewer, request_id=request_id).first()
                if existing is None:
                    raise
        if existing.request_hash != request_hash:
            return worklogs._json_response_error("同一请求标识不能用于不同说明", 409, "REQUEST_ID_CONFLICT")
        return JsonResponse({"ok": True, "item": _items([existing], viewer)[0]})
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))


@csrf_exempt
@require_http_methods(["POST"])
def week_comments_read(request, employee_user_id, month, week_start):
    _, denied = _access(request, employee_user_id)
    if denied is not None:
        return denied
    try:
        month_date, monday = _period(month, week_start)
        data = worklogs._json_body(request)
        ids = data.get("commentIds")
        if not isinstance(ids, list) or not ids or len(ids) > 100:
            raise worklogs.WorkLogPayloadError("请选择已加载的说明记录")
        try:
            ids = {uuid.UUID(str(value)) for value in ids}
        except ValueError:
            raise worklogs.WorkLogPayloadError("说明记录标识格式错误")
        query = Comment.objects.filter(employee_user_id=employee_user_id, month=month_date, week_start=monday,
            pk__in=ids)
        if query.count() != len(ids):
            raise worklogs.WorkLogPayloadError("说明记录不属于当前人员和周次")
        viewer = worklogs._current_user_id(request)
        # Explicit IDs prevent reading a comment arriving concurrently with this click.
        Read.objects.bulk_create([Read(comment_id=key, user_id=viewer) for key in ids], ignore_conflicts=True)
        return JsonResponse({"ok": True, "readIds": [str(key) for key in ids]})
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))
