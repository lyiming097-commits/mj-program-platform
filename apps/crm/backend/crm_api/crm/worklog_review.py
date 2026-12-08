"""Daily log reviews share attendance evidence, but retain separate decisions."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from html import unescape

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q, Subquery
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.utils.html import strip_tags
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from ..models import (
    CrmAttendanceAbnormalRecord as Abnormal,
    CrmAttendanceAbnormalRecordHistory as AttendanceHistory,
    CrmWorkLog, CrmWorkLogReviewEvent as Event,
    DingTalkAttendanceRecord, DingTalkLeaveRecord, Employee,
)

QUALITY_RATINGS = ("高", "中", "低")
QUALITY_EVIDENCE_ACTIONS = ("submitted", "quality_snapshot")
QUALITY_RATING_ACTIONS = ("quality_rated", "quality_rating_retained")


def review_fields(log):
    if log is None:
        status = "empty"
    elif not log.submitted_at:
        status = "draft"
    elif log.reviewed_revision == log.revision and log.review_status:
        status = log.review_status
    elif not log.review_status and not log.reviewed_revision:
        # Rows already submitted before workflow rollout have no approval evidence.
        status = "legacy"
    else:
        status = "pending"
    return {
        "reviewStatus": status,
        "reviewStatusLabel": {"empty": "未填写", "draft": "草稿", "pending": "待审批",
                              "approved": "已审批", "returned": "退回补充", "legacy": "历史提交"}[status],
        "reviewRevision": log.review_revision if log else 0,
        "reviewedByName": log.reviewed_by_name if log else "",
        "reviewedAt": log.reviewed_at.isoformat() if log and log.reviewed_at else "",
        "reviewNote": log.review_note if log else "",
        "changedAfterReview": bool(log and log.reviewed_revision and log.reviewed_revision != log.revision),
    }


def review_actor(request, employee_user_id, log=None, record=None):
    from . import views, worklogs
    cache = getattr(request, "_work_log_review_actors", None)
    if cache is None:
        cache = request._work_log_review_actors = {}
    if employee_user_id not in cache:
        user_id = str(worklogs.get_request_permission_user_id(request) or views._actor(request) or "").strip()
        context = views._crm_request_context(request)
        name_cache = getattr(request, "_work_log_review_actor_name", None)
        if name_cache is None:
            name_cache = Employee.objects.filter(user_id=user_id).values_list("name", flat=True).first() or ""
            request._work_log_review_actor_name = name_cache
        level, role = 0, ""
        if user_id and worklogs.request_can_use_system_admin(request):
            level, role = views.CRM_ATTENDANCE_REVIEW_LEVEL_ADMIN, views.CRM_ATTENDANCE_REVIEW_ROLE_FULL_ACCESS
        elif user_id and context["is_admin"]:
            level, role = views.CRM_ATTENDANCE_REVIEW_LEVEL_ADMIN, views.CRM_ATTENDANCE_REVIEW_ROLE_ADMIN
        elif user_id:
            scope = getattr(request, "_work_log_sales_org_scope", None)
            if scope is None:
                scope = worklogs.build_crm_sales_org_scope()
                request._work_log_sales_org_scope = scope
            if employee_user_id in scope["supervised_user_ids_by_user"].get(user_id, set()):
                level, role = views.CRM_ATTENDANCE_REVIEW_LEVEL_REGION_MANAGER, views.CRM_ATTENDANCE_REVIEW_ROLE_REGION_MANAGER
            elif employee_user_id in scope["leader_user_ids_by_user"].get(user_id, set()):
                level, role = views.CRM_ATTENDANCE_REVIEW_LEVEL_GROUP_LEADER, views.CRM_ATTENDANCE_REVIEW_ROLE_GROUP_LEADER
        cache[employee_user_id] = {"userId": user_id, "name": name_cache, "role": role, "level": level}
    actor = dict(cache[employee_user_id])
    previous_level = max(int(log.reviewer_level or 0) if log else 0,
                         int(record.reviewer_level or 0) if record else 0)
    # Viewing a subordinate or receiving a report does not grant approval rights.
    actor["canReview"] = bool(
        actor["level"] > 0
        and (actor["level"] >= previous_level or actor["level"] == views.CRM_ATTENDANCE_REVIEW_LEVEL_ADMIN)
        and worklogs._has_work_log_sales_access(worklogs._request_context(request))
        and worklogs._current_user_id(request) != employee_user_id
    )
    return actor


def save_explanation(request, log, value):
    """Called inside the log transaction. Omitted fields from old clients survive."""
    from . import views, worklogs
    value = worklogs._text(value, "考勤与特殊情况说明")
    if value != log.attendance_explanation:
        if not views._attendance_abnormal_can_remark(request, log.employee_user_id, day=log.work_date):
            raise worklogs.WorkLogPayloadError("该日期的考勤说明已锁定，无法修改；日志其他内容仍可保存")
        log.attendance_explanation = value


def snapshot(log):
    from . import worklogs
    from . import worklog_customer_entries
    visit_items = [worklogs._serialize_visit_detail(row) for row in log.visit_details.filter(activity_type="offline", customer_registration__isnull=True)]
    return {
        "employeeName": log.employee_name, "workDate": log.work_date.isoformat(),
        "city": log.city, "companions": log.companions, "otherText": log.other_text,
        "attendanceExplanation": log.attendance_explanation,
        "visitItems": visit_items,
        "customerItems": worklog_customer_entries.build_items(log, visit_items, source_items=worklogs._initial_visit_items(log.employee_user_id, log.work_date)),
        "onlineItems": worklogs.serialize_entries(log),
        "attachments": [{"id": row.attachment_id, "name": row.original_name,
                         "storedPath": row.stored_path, "contentType": row.content_type,
                         "size": row.file_size} for row in log.attachments.all()],
    }


def _record_log_evidence(request, log, action, evidence):
    from . import worklogs
    user_id = worklogs._current_user_id(request)
    Event.objects.create(
        work_log=log, employee_user_id=log.employee_user_id, work_date=log.work_date,
        action=action, log_revision=log.revision,
        actor_user_id=worklogs._request_actor_user_id(request),
        actor_name=Employee.objects.filter(user_id=user_id).values_list("name", flat=True).first() or user_id,
        actor_role="提交人", snapshot=evidence,
    )


def record_submission(request, log):
    _record_log_evidence(request, log, "submitted", snapshot(log))


def record_submitted_edit(request, log):
    evidence = snapshot(log)
    earlier = log.review_events.filter(action__in=QUALITY_EVIDENCE_ACTIONS, log_revision=log.revision - 1).first()
    _record_log_evidence(request, log, "quality_snapshot", evidence)
    if earlier and earlier.snapshot == evidence:
        # A report opinion may change the log revision while its submitted evidence stays the same.
        rating = log.review_events.filter(action__in=QUALITY_RATING_ACTIONS, log_revision=earlier.log_revision).first()
        if rating:
            Event.objects.create(work_log=log, employee_user_id=log.employee_user_id, work_date=log.work_date,
                action="quality_rating_retained", log_revision=log.revision, actor_user_id=rating.actor_user_id,
                actor_name=rating.actor_name, actor_role=rating.actor_role, note=rating.note,
                snapshot={**rating.snapshot, "reviewedAt": rating.snapshot.get("reviewedAt") or rating.created_at.isoformat()})


def _record(user_id, day, *, lock=False):
    query = Abnormal.objects.select_for_update() if lock else Abnormal.objects
    return query.filter(employee_id=user_id, abnormal_date=day).first()


def _attendance_version(record):
    return f"{record.pk}:{record.updated_at.isoformat()}" if record else "none"


def attendance_fields(record, exempt, day):
    from . import views
    if exempt:
        status, label = "exempt", "无考勤"
    elif record and record.review_status == Abnormal.REVIEW_STATUS_CONFIRMED_NORMAL:
        status, label = "confirmed_normal", "已确认非异常"
    elif record and record.review_status == Abnormal.REVIEW_STATUS_CONFIRMED_ABNORMAL:
        status, label = "confirmed_abnormal", "已确认异常"
    elif record and record.is_abnormal and day < timezone.localdate():
        status, label = "pending", "异常待确认"
    elif day >= timezone.localdate() or record is None or not record.calculated_at:
        status, label = "unchecked", "待系统核对"
    else:
        status, label = "normal", "系统未发现异常"
    return {
        "attendanceStatus": status, "attendanceStatusLabel": label,
        "systemIsAbnormal": bool(record and record.is_abnormal and not exempt),
        "attendanceVersion": _attendance_version(record),
        "attendanceReviewedBy": record.reviewed_by_name if record and not exempt else "",
        "attendanceReviewerRole": record.reviewer_role if record and not exempt else "",
        "attendanceReviewedAt": record.reviewed_at.isoformat() if record and record.reviewed_at and not exempt else "",
        "legacyRemark": record.remark if record and not exempt else "",
        "explanationLocked": views._attendance_abnormal_is_remark_locked(day),
    }


def _set_attendance(request, log, record, decision, actor, note):
    from . import views, worklogs
    explanation = log.attendance_explanation.strip() or record.remark.strip()
    if not explanation:
        raise worklogs.WorkLogPayloadError("请先由销售在当天日志中补充特殊情况说明")
    before_status, before_remark = record.review_status, record.remark
    # A previously submitted daily explanation is evidence, including after weekly locking.
    record.remark = explanation
    record.review_status = decision
    record.reviewed_by, record.reviewed_by_name = actor["userId"], actor["name"]
    record.reviewer_role, record.reviewer_level = actor["role"], actor["level"]
    record.reviewed_at = timezone.now()
    record.updated_by = worklogs._request_actor_user_id(request)
    record.save(update_fields=["remark", "review_status", "reviewed_by", "reviewed_by_name", "reviewer_role",
                               "reviewer_level", "reviewed_at", "updated_by", "updated_at"])
    AttendanceHistory.objects.create(
        record=record, employee_id=log.employee_user_id, abnormal_date=log.work_date,
        change_type="both" if before_remark != explanation else "status",
        before_status=before_status, after_status=decision, before_remark=before_remark, after_remark=explanation,
        actor_user_id=actor["userId"], actor_name=actor["name"], actor_role=actor["role"], actor_level=actor["level"],
    )
    month = log.work_date.strftime("%Y-%m")
    transaction.on_commit(lambda: views._invalidate_attendance_calendar_result_cache(month))
    transaction.on_commit(lambda: views._cache_delete_pattern(f"crm:attendance:abnormal:summary:v1:{month}:*"))


def expected_daily_log_keys(employee_user_ids, first, last, today, *, exempt_user_ids=(), rest_days_by_user=None):
    """Generate due dates only for employees required to submit logs this month."""
    employee_user_ids = set(employee_user_ids) - set(exempt_user_ids)
    due_through = min(last, today - timedelta(days=1))
    if first > due_through or not employee_user_ids:
        return set()
    days = (due_through - first).days + 1
    rest_days_by_user = rest_days_by_user or {}
    return {
        (str(user_id), first + timedelta(days=offset))
        for user_id in employee_user_ids
        for offset in range(days)
        if (first + timedelta(days=offset)).isoformat() not in rest_days_by_user.get(str(user_id), set())
    }


def _quality_events(log):
    return log.review_events.filter(action__in=QUALITY_RATING_ACTIONS, log_revision=log.revision)


def _quality_customer_evidence(snapshot):
    def meaningful(value):
        text = str(value or "")
        text = re.sub(r"<(script|style|iframe|object|template)\b[^>]*>.*?</\1\s*>", "", text, flags=re.I | re.S)
        text = unescape(strip_tags(text)).strip()
        return bool(text.strip("-—")) and text not in {"无", "暂无", "没有", "无内容", "无新增", "无更新", "未填写"}

    customers = {}
    for entry in [*snapshot.get("visitItems", []), *snapshot.get("customerItems", [])]:
        customer_id = entry.get("customerId")
        if customer_id and (entry.get("registrationSaved") or not customers.get(customer_id, {}).get("registrationSaved")):
            customers[customer_id] = entry
    valid, excluded = [], []
    for customer_id, entry in customers.items():
        details = entry.get("entryDetails") or {}
        has_contact = meaningful(entry.get("people")) or any(
            meaningful(contact.get("name")) for contact in details.get("contacts", [])
        )
        has_content = any(meaningful(entry.get(key)) for key in ("summary", "objectRecord", "discoveries")) or meaningful(details.get("otherContent")) or any(
            meaningful(gain.get("note") or gain.get("title")) for gain in details.get("gains", [])
        )
        reasons = [reason for missing, reason in [
            (not (entry.get("checkins") or entry.get("sourceVisitIds") or entry.get("sourceVisitId")), "没有当天有效拜访记录"),
            (not entry.get("registrationSaved"), "客户记录尚未保存"),
            (not meaningful(entry.get("purpose")), "缺少拜访目的"),
            (not has_contact, "缺少见到的人"), (not has_content, "缺少拜访内容"),
        ] if missing]
        (excluded if reasons else valid).append({"id": customer_id, "name": entry.get("customerName", ""), "reasons": reasons})
    return valid, excluded


def _quality_payload(log, actor):
    from .business_settings import read_business_setting
    from .worklog_quality_settings import QUALITY_SETTINGS_DEFAULT, QUALITY_SETTINGS_KEY, _sales_grades, estimate_reward

    if not log or not log.submitted_at or log.work_date > timezone.localdate():
        return {"canReview": False, "ratings": [], "history": [], "snapshot": None}
    events = list(_quality_events(log))
    evidence = log.review_events.filter(action__in=QUALITY_EVIDENCE_ACTIONS, log_revision=log.revision).first()
    history = [{"rating": event.snapshot.get("qualityRating", ""), "note": event.note,
                "reviewerName": event.actor_name, "reviewedAt": event.snapshot.get("reviewedAt") or event.created_at.isoformat()} for event in events]
    submission = None
    reward_base, reward = None, None
    if evidence:
        valid, excluded = _quality_customer_evidence(evidence.snapshot)
        submission = {**evidence.snapshot, "validCustomers": valid, "excludedCustomers": excluded, "attachments": [
            {key: file.get(key) for key in ("id", "name", "size")} for file in evidence.snapshot.get("attachments", [])
        ]}
        settings = read_business_setting(QUALITY_SETTINGS_KEY, QUALITY_SETTINGS_DEFAULT)
        if settings["enabled"]:
            employee_id = log.employee_user_id
            grade = _sales_grades({employee_id}).get(employee_id, "")
            reward_base, reward = estimate_reward(settings, grade, len(valid), history[0]["rating"] if history else "")
    return {"canReview": actor["canReview"] and evidence is not None and not events,
            "ratings": QUALITY_RATINGS, "history": history, "snapshotId": evidence.pk if evidence else None,
            "snapshot": submission, "rewardBase": reward_base / 100 if reward_base is not None else None,
            "reward": reward / 100 if reward is not None else None}


def _rate_quality(request, employee_user_id, day, data):
    from . import worklogs
    try:
        note = worklogs._text(data.get("note"), "点评", 5000)
        rating = data.get("rating")
        if rating not in QUALITY_RATINGS:
            raise worklogs.WorkLogPayloadError("请选择允许的日志评分")
        with transaction.atomic():
            log = CrmWorkLog.objects.select_for_update().filter(employee_user_id=employee_user_id, work_date=day).first()
            actor = review_actor(request, employee_user_id)
            if not actor["canReview"]:
                return worklogs._json_response_error("无权评价该人员的日志", 403)
            if (not log or not log.submitted_at or day > timezone.localdate()
                    or str(data.get("revision")) != str(log.revision) or _quality_events(log).exists()):
                return worklogs._json_response_error("日志或评分已更新，请重新读取", 409, "REVISION_CONFLICT")
            if not log.review_events.filter(action__in=QUALITY_EVIDENCE_ACTIONS, log_revision=log.revision).exists():
                return worklogs._json_response_error("找不到当前提交版本，无法评分", 409, "REVISION_CONFLICT")
            Event.objects.create(work_log=log, employee_user_id=employee_user_id, work_date=day,
                action="quality_rated", log_revision=log.revision, actor_user_id=worklogs._request_actor_user_id(request),
                actor_name=actor["name"], actor_role=actor["role"], note=note, snapshot={"qualityRating": rating})
            return JsonResponse({"ok": True, "quality": _quality_payload(log, actor)})
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))


@csrf_exempt
@require_http_methods(["GET", "POST"])
def work_log_review(request, employee_user_id, work_date):
    from . import views, worklogs
    from .attendance_management import no_attendance_user_ids
    if not worklogs._current_user_id(request):
        return worklogs._json_response_error("登录状态已失效", 401)
    context = worklogs._request_context(request)
    if not worklogs._has_work_log_read_access(context):
        return worklogs._json_response_error("当前账号无权使用工作日志", 403)
    if request.method == "POST" and not worklogs._has_work_log_sales_access(context):
        return worklogs._json_response_error("当前账号只能查看工作日志，不能审批", 403)
    try:
        day = worklogs._parse_work_date(work_date)
        data = worklogs._json_body(request) if request.method == "POST" else {}
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))
    log = CrmWorkLog.objects.filter(employee_user_id=employee_user_id, work_date=day).first()
    if not (worklogs._can_view_work_log(request, log) if log else
            worklogs._can_view_employee_work_logs(request, employee_user_id)):
        return worklogs._json_response_error("无权查看该人员工作日志", 403)
    if not log and not Employee.objects.filter(user_id=employee_user_id).exists():
        return worklogs._json_response_error("工作日志人员不存在", 404)
    if request.method == "POST" and data.get("action") == "rateQuality":
        return _rate_quality(request, employee_user_id, day, data)
    if request.method == "GET" and request.GET.get("quality") == "1":
        actor = review_actor(request, employee_user_id)
        return JsonResponse({"revision": str(log.revision if log else 0), "quality": _quality_payload(log, actor)},
                            headers={"Cache-Control": "private, no-store"})
    exempt = employee_user_id in no_attendance_user_ids([employee_user_id], day.year, day.month)
    views.finalize_locked_attendance_abnormal_records()
    if request.method == "POST":
        try:
            action = str(data.get("action") or "")
            note = worklogs._text(data.get("note"), "审批意见", 5000)
            decision = str(data.get("attendanceDecision") or "")
            if action not in {"approve", "return", "attendance"}:
                raise worklogs.WorkLogPayloadError("无效的审批操作")
            if decision and decision not in {"confirmed_normal", "confirmed_abnormal"}:
                raise worklogs.WorkLogPayloadError("无效的考勤结论")
            if action == "return" and not note:
                raise worklogs.WorkLogPayloadError("退回补充时必须填写原因")
            if action == "attendance" and not decision:
                raise worklogs.WorkLogPayloadError("请选择考勤结论")
            with transaction.atomic():
                log = CrmWorkLog.objects.select_for_update().filter(
                    employee_user_id=employee_user_id, work_date=day).first()
                record = _record(employee_user_id, day, lock=True)
                actor = review_actor(request, employee_user_id, log, record)
                if not actor["canReview"]:
                    return worklogs._json_response_error("无权审批该人员或覆盖上级审批结果", 403)
                if not log or not log.submitted_at:
                    raise worklogs.WorkLogPayloadError("请先由销售提交当天日志")
                if action != "attendance" and review_fields(log)["reviewStatus"] not in {"pending", "returned"}:
                    raise worklogs.WorkLogPayloadError("该日志不在待审批状态")
                if (str(data.get("revision")) != str(log.revision)
                        or str(data.get("reviewRevision")) != str(log.review_revision)
                        or data.get("attendanceVersion") != _attendance_version(record)):
                    return worklogs._json_response_error("日志或考勤依据已更新，请重新加载后审批", 409, "REVISION_CONFLICT")
                if action != "return" and any(row.get("pendingSourceVisit") for row in
                        worklogs._merge_late_visit_items(log, [])):
                    raise worklogs.WorkLogPayloadError("当天新增了拜访，请退回销售补充并重新提交后审批")
                if decision and (exempt or not record or not record.is_abnormal):
                    raise worklogs.WorkLogPayloadError("该日期没有需要人工确认的考勤异常")
                if action == "approve" and record and record.is_abnormal and not exempt and record.review_status == "pending" and not decision:
                    raise worklogs.WorkLogPayloadError("请选择考勤结论，或退回销售补充说明")
                if decision and action != "return":
                    _set_attendance(request, log, record, decision, actor, note)
                if action != "attendance":
                    log.review_status = "approved" if action == "approve" else "returned"
                    log.reviewed_revision = log.revision
                    log.reviewed_by, log.reviewed_by_name = actor["userId"], actor["name"]
                    log.reviewed_at, log.review_note = timezone.now(), note
                    log.reviewer_level = max(log.reviewer_level, actor["level"])
                log.review_revision += 1
                log.save(update_fields=["review_status", "reviewed_revision", "reviewed_by", "reviewed_by_name",
                                        "reviewed_at", "review_note", "reviewer_level", "review_revision"])
                Event.objects.create(work_log=log, employee_user_id=employee_user_id, work_date=day,
                    action={"approve": "approved", "return": "returned", "attendance": "attendance"}[action],
                    log_revision=log.revision, actor_user_id=worklogs._request_actor_user_id(request),
                    actor_name=actor["name"], actor_role=actor["role"], note=note,
                    attendance_decision=decision if action != "return" else "", snapshot=snapshot(log))
        except worklogs.WorkLogPayloadError as exc:
            return worklogs._json_response_error(str(exc))
        return JsonResponse({"ok": True, "item": {**review_fields(log), **attendance_fields(record, exempt, day)}})

    record = _record(employee_user_id, day)
    can_view_attendance = views._can_view_attendance_for_user(request, employee_user_id)
    actor = review_actor(request, employee_user_id, log, record)
    review_status = review_fields(log)["reviewStatus"]
    events = Event.objects.filter(employee_user_id=employee_user_id, work_date=day)
    snapshot_id = request.GET.get("snapshotId")
    if snapshot_id:
        event = events.filter(pk=snapshot_id).first() if str(snapshot_id).isdigit() else None
        if event is None:
            return worklogs._json_response_error("审批版本不存在", 404)
        attachment_id = request.GET.get("attachmentId")
        if attachment_id:
            attachment = next((row for row in event.snapshot.get("attachments", []) if row["id"] == attachment_id), None)
            path = worklogs._attachment_disk_path(attachment["storedPath"]) if attachment else None
            if path is None or not path.is_file():
                return worklogs._json_response_error("历史附件不存在", 404)
            response = FileResponse(path.open("rb"), as_attachment=True, filename=attachment["name"])
            response["Cache-Control"] = "private, no-store"
            response["X-Content-Type-Options"] = "nosniff"
            return response
        return JsonResponse({"snapshot": event.snapshot})
    events = events.exclude(action__in=(*QUALITY_RATING_ACTIONS, "quality_snapshot"))
    result = {**review_fields(log), "revision": str(log.revision if log else 0),
              "canReview": actor["canReview"], "submitted": bool(log and log.submitted_at),
              "canEditExplanation": worklogs._owner_can_write(request, employee_user_id) and
                  views._attendance_abnormal_can_remark(request, employee_user_id, day=day),
              "canViewAttendance": can_view_attendance,
              "history": [{"id": event.pk, "action": event.action, "actorName": event.actor_name,
                           "actorRole": event.actor_role, "note": event.note, "logRevision": event.log_revision,
                           "attendanceDecision": event.attendance_decision, "createdAt": event.created_at.isoformat()}
                          for event in events[:30]]}
    if can_view_attendance:
        result.update(attendance_fields(record, exempt, day))
        punches = DingTalkAttendanceRecord.objects.filter(user_id=employee_user_id, record_date=day,
                      **views._valid_attendance_record_query()).order_by("actual_check_time", "record_id")
        start, end = views._day_boundary(day)
        leaves = DingTalkLeaveRecord.objects.filter(user_id=employee_user_id, start_time__lt=end, end_time__gt=start)
        result["punches"] = [views._serialize_attendance_record(row) for row in punches]
        result["leaves"] = [views._serialize_leave_record(row) for row in leaves]
        result["attendanceHistory"] = [views._serialize_attendance_abnormal_history(row)
                                         for row in record.histories.all()[:20]] if record else []
    return JsonResponse(result)


def _pending_log_review_queue(request, user_ids, *, quality=False):
    people = dict(Employee.objects.filter(
        user_id__in=user_ids, status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED,
    ).values_list("user_id", "name"))
    pending = (
        Q(review_status="pending") | Q(review_status="", reviewed_revision__gt=0)
        | (~Q(review_status="") & ~Q(revision=F("reviewed_revision")))
    )
    candidates = CrmWorkLog.objects.filter(
        employee_user_id__in=people, submitted_at__isnull=False, work_date__lte=timezone.localdate(),
    )
    if quality:
        events = Event.objects.filter(work_log_id=OuterRef("pk"), log_revision=OuterRef("revision"))
        candidates = candidates.filter(Exists(events.filter(action__in=QUALITY_EVIDENCE_ACTIONS)),
                                        ~Exists(events.filter(action__in=QUALITY_RATING_ACTIONS)))
        records = {}
    else:
        abnormal_id = Abnormal.objects.filter(
            employee_id=OuterRef("employee_user_id"), abnormal_date=OuterRef("work_date"),
        ).values("pk")[:1]
        candidates = candidates.filter(pending).annotate(attendance_record_id=Subquery(abnormal_id))
    candidates = list(candidates.only(
        "employee_user_id", "work_date", "revision", "submitted_at", "review_status",
        "review_revision", "reviewed_revision", "reviewed_by_name", "reviewed_at", "review_note", "reviewer_level",
    ).order_by("submitted_at", "work_date", "employee_user_id"))
    if not quality:
        records = Abnormal.objects.only("reviewer_level").in_bulk({
            log.attendance_record_id for log in candidates if log.attendance_record_id is not None
        })
    items = [{
        "employeeUserId": log.employee_user_id, "employeeName": people[log.employee_user_id],
        "logId": log.pk, "workDate": log.work_date.isoformat(),
        "revision": str(log.revision), "submitted": True, "submittedAt": log.submitted_at.isoformat(),
        "canReview": True, "needsReview": True, **review_fields(log),
    } for log in candidates if review_actor(request, log.employee_user_id, None if quality else log,
                                            records.get(getattr(log, "attendance_record_id", None)))["canReview"]]
    return JsonResponse({"items": items, "canReviewTeam": bool(people), "qualityReviewAvailable": quality},
                        headers={"Cache-Control": "private, no-store"})


@require_GET
def work_log_review_queue(request):
    from . import views, worklogs
    from .worklog_comments import unread_recipients
    from .attendance_management import no_attendance_user_ids
    if not worklogs._current_user_id(request):
        return worklogs._json_response_error("登录状态已失效", 401)
    context = worklogs._request_context(request)
    if not worklogs._has_work_log_read_access(context):
        return worklogs._json_response_error("当前账号无权使用工作日志", 403)
    if not worklogs._has_work_log_sales_access(context):
        return JsonResponse({"canReviewTeam": False, "items": [], "people": []})
    if request.GET.get("rewardRanking") == "1":
        from .worklog_quality_settings import worklog_reward_ranking
        return worklog_reward_ranking(request)
    try:
        year, month = worklogs._parse_year_month(request)
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc))
    first, last = worklogs._month_bounds(year, month)
    today = timezone.localdate()
    current_id = worklogs._current_user_id(request)
    scope = worklogs.build_crm_sales_org_scope()
    request._work_log_sales_org_scope = scope
    ids = worklogs._work_log_candidate_user_ids()
    if not context.get("is_admin"):
        ids &= (set(scope["leader_user_ids_by_user"].get(current_id, set())) |
                set(scope["supervised_user_ids_by_user"].get(current_id, set())))
    ids.discard(current_id)
    if not context.get("is_admin"):
        ids &= set(context.get("accessible_user_ids", set()))
    if request.GET.get("pendingOnly") == "1" and request.GET.get("capabilitiesOnly") != "1":
        return _pending_log_review_queue(request, ids, quality=request.GET.get("qualityOnly") == "1")
    people = [row for row in worklogs._work_log_people() if row["userId"] in ids]
    ids = {row["userId"] for row in people}
    if request.GET.get("capabilitiesOnly") == "1":
        return JsonResponse({"canReviewTeam": bool(ids), "items": []})
    views.finalize_locked_attendance_abnormal_records()
    logs = {(row.employee_user_id, row.work_date): row for row in CrmWorkLog.objects.filter(
        employee_user_id__in=ids, work_date__range=(first, last)).annotate(
            visit_count=worklogs.effective_visit_count_expression(),
            work_log_current_viewer_comment_unread=Exists(
                unread_recipients(current_id).filter(comment__work_log_id=OuterRef("pk"))))}
    records = {(row.employee_id, row.abnormal_date): row for row in Abnormal.objects.filter(
        employee_id__in=ids, abnormal_date__range=(first, last))}
    exempt = no_attendance_user_ids(ids, year, month)
    try:
        rest_days = worklogs._work_log_rest_days(ids, first, last, exempt)
    except worklogs.WorkLogPayloadError as exc:
        return worklogs._json_response_error(str(exc), 503, "WORK_LOG_CALENDAR_UNAVAILABLE")
    expected_days = expected_daily_log_keys(ids, first, last, today, exempt_user_ids=exempt, rest_days_by_user=rest_days)
    by_id = {row["userId"]: row for row in people}
    keys = set(logs) | expected_days | {key for key, row in records.items() if key[0] not in exempt and
                                       (row.is_abnormal or row.review_status == "confirmed_abnormal")}
    items = []
    for user_id, day in sorted(keys, key=lambda key: (key[1], by_id[key[0]]["name"])):
        log, record = logs.get((user_id, day)), records.get((user_id, day))
        person = by_id[user_id]
        fields = review_fields(log)
        actor = review_actor(request, user_id, log, record)
        attendance = attendance_fields(record, user_id in exempt, day)
        pending_attendance = attendance["attendanceStatus"] == "pending"
        required = user_id not in exempt and day.isoformat() not in rest_days.get(user_id, set())
        items.append({"employeeUserId": user_id, "employeeName": person["name"],
            "departments": person["departments"], "workDate": day.isoformat(),
            "logId": log.pk if log else "", "revision": str(log.revision if log else 0),
            "submitted": bool(log and log.submitted_at), "visitCount": log.visit_count if log else 0,
            "currentViewerCommentUnread": bool(log and log.work_log_current_viewer_comment_unread),
            "hasExplanation": bool(log and log.attendance_explanation.strip()) or bool(record and record.remark.strip()),
            "canReview": actor["canReview"],
            "needsReview": fields["reviewStatus"] == "pending" or pending_attendance,
            "logSubmissionRequired": required,
            "missingLog": required and not bool(log and log.submitted_at),
            **fields, **attendance})
    return JsonResponse({"items": items, "canReviewTeam": bool(ids), "submissionPolicyAvailable": True, "submissionCalendarAvailable": True,
                         "people": [{**person, "logSubmissionRequired": person["userId"] not in exempt}
                                    for person in people]})
