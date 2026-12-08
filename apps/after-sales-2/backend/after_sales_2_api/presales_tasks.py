from .consolidation_projection import projected_snapshot
"""Independent presales task ledger; never mutates legacy workflow rounds."""
import csv
import uuid
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import wraps

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Case, When, IntegerField, DecimalField, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods
from platform_auth.robot_messages import RobotMessageClient, RobotMessageError

from . import access, views
from . import presales_task_policy as policy
from .models import PresalesTask, PresalesTaskReview, PresalesWorkLog, PrivateAttachment, ProjectNode, ServiceProject
from .crm_source import assert_crm_project_access
from .presales_task_reporting import enrich, project_metadata, timing
from .org_client import AuthOrgClientError, get_auth_organization_snapshot
from .project_personnel import personnel_members
from .services import DomainValidationError, create_audit_fields, touch_audit, record_project_event
from .task_review_policy import SELF_REVIEW_USER_IDS, allows_self_review, is_personal_self_review

TASK_FIELDS = {
    "title": "title", "description": "description", "category": "category",
    "priority": "priority", "urgency": "urgency", "assigneeUserId": "assignee_user_id",
    "reviewerUserId": "reviewer_user_id", "requiresReview": "requires_review",
    "plannedStartDate": "planned_start_date", "plannedEndDate": "planned_end_date",
    "parentId": "parent_id", "nodeId": "node_id", "roundId": "round_id",
}
READ_FIELDS = {**TASK_FIELDS, "code": "code", "projectId": "project_id",
               "assigneeName": "assignee_name", "reviewerName": "reviewer_name",
               "status": "status", "reviewStatus": "review_status", "revision": "revision",
               "actualStartAt": "actual_start_at", "actualEndAt": "actual_end_at",
               "completedAt": "completed_at", "createdAt": "created_at", "updatedAt": "updated_at"}
REVIEW_LABELS = {"not_submitted": "未提交", "not_required": "不需要审核", "pending": "待审核", "approved": "通过", "rejected": "退回", "withdrawn": "已撤回"}
URGENCY_PRIORITIES = {"非常紧急": ("critical",), "紧急": ("urgent",), "一般": ("normal", "low")}


def urgency_level(priority):
    return next((label for label, priorities in URGENCY_PRIORITIES.items() if priority in priorities), "一般")


GROUPS = {"urgencyLevel", "week", "assignee", "solution", "sales", "project", "nature", "category", "priority", "urgency", "status"}


def fail(message, code="INVALID_REQUEST", status=400):
    raise DomainValidationError(message, code=code, status=status)


def endpoint(methods):
    def decorate(fn):
        @csrf_exempt
        @require_http_methods(methods)
        @wraps(fn)
        def call(request, *args, **kwargs):
            try:
                access.require_management(request)
                return fn(request, *args, **kwargs)
            except DomainValidationError as exc:
                return views._domain_error(exc)
            except AuthOrgClientError as exc:
                return views._org_error(exc)
            except ValidationError as exc:
                return views._error("字段校验失败", status=400, code="INVALID_FIELDS", details=exc.message_dict if hasattr(exc, "message_dict") else exc.messages)
        return call
    return decorate


def body(request):
    value = views._body(request)
    if not isinstance(value, dict):
        fail("请求 JSON 须为对象", "INVALID_JSON")
    return value


def version(row, payload):
    raw = payload.get("expectedRevision")
    if type(raw) is not int or raw != row.revision:
        fail("数据已变化，请重新读取后核对", "REVISION_CONFLICT", 409)


def save(row, request):
    touch_audit(row, request)
    row.revision += 1
    row.full_clean()
    row.save()


def projects(request):
    qs, _, failure = views._visible_projects(request, service_type="presales")
    if failure is not None:
        import json
        payload = json.loads(failure.content)
        fail(payload["error"], payload["code"], failure.status_code)
    return qs


def project(request, pk, write=False):
    if type(pk) is not int or not 0 < pk <= 9223372036854775807:
        fail("项目编号无效")
    p = projects(request).filter(pk=pk).first()
    if p is None:
        fail("售前项目不存在或无权访问", "PROJECT_NOT_FOUND", 404)
    assert_crm_project_access(request, p, write=write)
    return p


def queryset(request):
    hours = PresalesWorkLog.objects.filter(task_id=OuterRef("pk"), voided_at__isnull=True).order_by().values("task_id").annotate(total=Sum("hours")).values("total")
    return enrich(PresalesTask.objects.filter(deleted_at__isnull=True, project__in=projects(request)).select_related("project", "parent", "current_review", "node")).annotate(
        _hours=Coalesce(Subquery(hours), Value(Decimal("0")), output_field=DecimalField(max_digits=14, decimal_places=2)))


def get_task(request, pk, lock=False):
    qs = queryset(request)
    if lock:
        qs = qs.select_for_update(of=("self",))
    row = qs.filter(pk=pk).first()
    if row is None:
        fail("任务不存在或无权访问", "TASK_NOT_FOUND", 404)
    if request.method == "GET" and getattr(request, "_presales_detail_access", False):
        assert_crm_project_access(request, row.project)
    return row


def locked_task(request, pk):
    initial = get_task(request, pk)
    ServiceProject.objects.select_for_update().get(pk=initial.project_id)
    row = get_task(request, pk, True)
    assert_crm_project_access(request, row.project, write=True)
    return row


def audit(request, row, action, **extra):
    if is_personal_self_review(row):
        extra["selfReviewExceptionUserId"] = row.reviewer_user_id
    record_project_event(request, row.project, event_type="presales_task",
                         title="售前任务：" + action, node=row.node,
                         after={"taskId": row.pk, "code": row.code, "revision": row.revision,
                                "status": row.status, **extra})


def editable(row):
    if row.project.deleted_at or row.project.status in {"completed", "cancelled"}:
        fail("项目已结束，不可修改任务", "PROJECT_ENDED", 409)
    if row.status in {"pending_review", "completed", "cancelled"}:
        fail("当前任务状态不可编辑，请先撤回审核或重新打开", "TASK_LOCKED", 409)


def scalar(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def week_of(day):
    return min((day.day - 1) // 7 + 1, 4)


def serialize(row, request=None):
    result = {key: scalar(getattr(row, field)) for key, field in READ_FIELDS.items()}
    day = row.planned_start_date
    result.update(id=row.pk, projectName=row.project.name, nodeName=row.node.name if row.node_id else "", actualHours=str(row._hours),
                  reviewStatusLabel=REVIEW_LABELS.get(row.review_status, row.review_status),
                  currentReviewId=row.current_review_id,
                  statusLabel=dict(PresalesTask.STATUS_CHOICES)[row.status],
                  priorityLabel=dict(PresalesTask.PRIORITY_CHOICES)[row.priority], urgencyLevel=urgency_level(row.priority),
                  weekKey=f"{day.year}-{day.month:02d}-W{week_of(day)}" if day else None,
                  weekLabel=f"{day.year}年{day.month}月第{week_of(day)}周" if day else "未排期")
    result.update(project_metadata(row.project, getattr(row, "_leads", None)), **timing(row), archiveCount=getattr(row, "_archive_count", 0))
    result["parentTitle"] = row.parent.title if row.parent_id else ""
    result["currentReviewSubmittedBy"] = row.current_review.submitted_by if row.current_review_id else ""
    writable_project = not row.project.deleted_at and row.project.status not in {"completed", "cancelled"}
    result["abilities"] = policy.abilities(request, row)
    result["urgencySuggestion"] = policy.urgency_suggestion(row.planned_end_date)
    result["supportedTaskCapabilities"] = ["roleActionsV1", "urgencySuggestion", "nodeFilter"]
    result["createdBy"] = row.created_by
    return result


def submission_snapshot(row):
    snapshot = serialize(row)
    if is_personal_self_review(row):
        snapshot["selfReviewExceptionUserId"] = row.reviewer_user_id
    snapshot["archiveIds"] = list(PrivateAttachment.objects.filter(target_type="presales_task", target_id=row.pk).values_list("id", flat=True))
    snapshot["workLogIds"] = list(row.work_logs.filter(voided_at__isnull=True).values_list("id", flat=True))
    return snapshot


def people(row, payload):
    changed = [f for f in ("assigneeUserId", "reviewerUserId") if f in payload]
    if not changed:
        return
    _, employees, _ = get_auth_organization_snapshot()
    directory = {str(e.get("userId", "")): e for e in employees if isinstance(e, dict)
                 and str(e.get("status", "active")).lower() in {"active", "在职", ""}
                 and str(e.get("accountStatus", e.get("account_status", "enabled"))).lower() in {"enabled", "启用", ""}}
    for key in changed:
        attr = TASK_FIELDS[key]
        uid = getattr(row, attr)
        if not uid and key == "reviewerUserId":
            row.reviewer_name = ""
            continue
        if uid not in directory:
            fail("执行人和审核人必须是有效钉钉员工", "INVALID_EMPLOYEE")
        setattr(row, attr.replace("_user_id", "_name"), directory[uid].get("name") or uid)


def apply(row, payload, request, creating=False):
    unknown = set(payload) - set(TASK_FIELDS) - {"expectedRevision", "projectId", "urgencyLevel"}
    if unknown:
        fail("不支持的字段：" + ", ".join(sorted(unknown)))
    if "urgencyLevel" in payload:
        level = payload["urgencyLevel"]
        if not isinstance(level, str) or level not in URGENCY_PRIORITIES:
            fail("紧急程度必须为一般、紧急或非常紧急", "INVALID_URGENCY_LEVEL")
        if (("priority" in payload and payload["priority"] not in URGENCY_PRIORITIES[level])
                or ("urgency" in payload and payload["urgency"] != level)):
            fail("紧急程度与旧优先级或紧急程度字段不一致", "URGENCY_LEVEL_CONFLICT")
        # Only an explicit new-field edit synchronizes the two legacy columns.
        payload = {**payload, "priority": URGENCY_PRIORITIES[level][0], "urgency": level}
    if not creating and "projectId" in payload and payload["projectId"] != row.project_id:
        fail("任务不能移动到其他项目")
    for key, attr in TASK_FIELDS.items():
        if key not in payload:
            continue
        value = payload[key]
        if attr.endswith("_date"):
            if value is not None:
                try:
                    if not isinstance(value, str) or len(value) != 10:
                        raise ValueError
                    value = date.fromisoformat(value)
                except ValueError:
                    fail("日期必须使用 YYYY-MM-DD 或 null")
        elif key in {"parentId", "nodeId"}:
            if value is not None and (type(value) is not int or not 0 < value <= 9223372036854775807):
                fail("关联编号必须为正整数或 null")
        elif key == "requiresReview":
            if type(value) is not bool:
                fail("requiresReview 必须为布尔值")
        elif not isinstance(value, str):
            fail(key + " 必须为字符串")
        else:
            value = value.strip()
        setattr(row, attr, value)
    if len(row.description) > 20000:
        fail("任务说明最多 20000 字")
    people(row, payload)
    distinct_review_people(row)
    if row.requires_review and not row.reviewer_user_id:
        fail("需要审核的任务必须指定审核人")
    if row.parent_id:
        parent = queryset(request).filter(pk=row.parent_id, project_id=row.project_id).first()
        if not parent:
            fail("父任务不存在或不属于同一项目")
        if parent.status in {"completed", "cancelled", "pending_review"}:
            fail("父任务已完成、取消或待审核，不可关联新子任务", "PARENT_TASK_LOCKED", 409)
        seen = {row.pk} if row.pk else set()
        while parent:
            if parent.pk in seen:
                fail("父子任务不能形成循环")
            seen.add(parent.pk)
            parent = parent.parent
    if row.node_id and not ProjectNode.objects.filter(pk=row.node_id, project_id=row.project_id).exists():
        fail("关联节点不属于该项目")
    if row.round_id:
        if not row.node_id:
            fail("关联轮次必须同时指定节点")
        rounds = row.node.business_data.get("schemeRounds") or []
        if not any(str(r.get("roundId", r.get("id", ""))) == row.round_id for r in rounds if isinstance(r, dict)):
            fail("关联轮次不存在")
    if not row.requires_review:
        row.review_status = "not_required"
    elif row.review_status == "not_required":
        row.review_status = "not_submitted"
    row.full_clean()


def distinct_review_people(row):
    if (row.reviewer_user_id and row.assignee_user_id == row.reviewer_user_id
            and not is_personal_self_review(row)):
        fail("任务负责人和审核人不能是同一个人", "TASK_SELF_REVIEW_FORBIDDEN")


def filtered(request, *, center=False, apply_period=True):
    qs = queryset(request)
    q = request.GET
    for key, field, choices in [
        ("status", "status", dict(PresalesTask.STATUS_CHOICES)),
        ("priority", "priority", dict(PresalesTask.PRIORITY_CHOICES)),
        ("category", "category", dict(PresalesTask.CATEGORY_CHOICES)),
        ("urgency", "urgency", dict(PresalesTask.URGENCY_CHOICES)),
    ]:
        val = q.get(key)
        if val:
            if key == "status" and val == "rejected":
                qs = qs.filter(review_status="rejected", status="in_progress")
                continue
            if val not in choices:
                fail("无效的筛选条件：" + key)
            qs = qs.filter(**{field: val})
            if key == "status" and val == "in_progress" and (center or q.get("periodScope") == "plannedStartDate"):
                qs = qs.exclude(review_status="rejected")
    for key, field in [("projectId", "project_id"), ("assigneeUserId", "assignee_user_id")]:
        if q.get(key):
            if key == "projectId" and (
                not q[key].isascii() or not q[key].isdigit() or len(q[key]) > 19
                or not 0 < int(q[key]) <= 9223372036854775807
            ):
                fail("项目编号无效")
            qs = qs.filter(**{field: q[key]})
    if q.get("nodeId"):
        raw = q["nodeId"]
        if raw == "__none__":
            qs = qs.filter(node__isnull=True)
        elif raw.isascii() and raw.isdigit() and 0 < int(raw) <= 9223372036854775807:
            qs = qs.filter(node_id=int(raw))
        else:
            fail("节点编号无效")
    if q.get("urgencyLevel"):
        if q["urgencyLevel"] not in URGENCY_PRIORITIES:
            fail("无效的紧急程度筛选", "INVALID_URGENCY_LEVEL")
        qs = qs.filter(priority__in=URGENCY_PRIORITIES[q["urgencyLevel"]])
    if q.get("orderBy") == "urgencyLevel":
        qs = qs.annotate(_urgency_order=Case(When(priority="critical", then=Value(0)),
            When(priority="urgent", then=Value(1)), default=Value(2), output_field=IntegerField())).order_by("_urgency_order", "-updated_at", "-id")
    search = q.get("search", "").strip()[:200]
    if search:
        qs = qs.filter(Q(title__icontains=search) | Q(code__icontains=search) | Q(project__name__icontains=search) | Q(assignee_name__icontains=search))
    if apply_period and (center or q.get("periodScope") == "plannedStartDate"):
        start, end, period = period_bounds(q)
        if period != "all":
            qs = qs.filter(planned_start_date__gte=start, planned_start_date__lt=end)
    return qs


BOARD_STATES = [("not_started", "未开始"), ("in_progress", "进行中"), ("pending_review", "待审核"),
                ("completed", "已完成"), ("rejected", "已打回"), ("paused", "已暂停"), ("cancelled", "已取消")]


@endpoint(["GET"])
def board(request):
    qs = filtered(request, center=True)
    _, size = views._page(request)
    columns = []
    for key, label in BOARD_STATES:
        rows = qs.filter(status="in_progress", review_status="rejected") if key == "rejected" else qs.filter(status=key)
        if key == "in_progress":
            rows = rows.exclude(review_status="rejected")
        count = rows.count()
        if key in {"paused", "cancelled"} and not count:
            continue
        try:
            page = int(request.GET.get("page_" + key, "1"))
            if not 1 <= page <= 100000:
                raise ValueError
        except (ValueError, TypeError):
            fail("看板分页无效")
        page = min(page, max(1, (count + size - 1) // size))
        columns.append({"key": key, "label": label, "total": count, "page": page, "pageSize": size,
                        "items": [serialize(row, request) for row in rows[(page-1)*size:page*size]]})
    return JsonResponse({"ok": True, "total": qs.count(), "dateBasis": "plannedStartDate", "columns": columns})


@endpoint(["GET", "POST"])
def tasks(request):
    if request.method == "GET":
        qs = filtered(request)
        page, size = views._page(request)
        return JsonResponse({"ok": True, "total": qs.count(), "page": page, "pageSize": size,
                             "items": [serialize(r, request) for r in qs[(page-1)*size:page*size]]})
    payload = body(request)
    with transaction.atomic():
        p = project(request, payload.get("projectId"), write=True)
        # One project lock serializes task tree edits.
        p = ServiceProject.objects.select_for_update().get(pk=p.pk)
        row = PresalesTask(project=p, code="PT-" + uuid.uuid4().hex, **create_audit_fields(request))
        editable(row)
        if "urgency" not in payload:
            row.urgency = project_metadata(p).get("projectUrgency") or "一般"
        apply(row, payload, request, creating=True)
        row.save()
        audit(request, row, "创建")
        return JsonResponse({"ok": True, "item": serialize(get_task(request, row.pk), request)}, status=201)


@endpoint(["GET", "PATCH", "DELETE"])
def task_item(request, task_id):
    if request.method == "GET":
        request._presales_detail_access = True
        row = get_task(request, task_id)
        logs = list(row.work_logs.order_by("-work_date", "-pk"))
        reviews = list(row.reviews.order_by("-attempt"))
        return JsonResponse({"ok": True, "item": {**serialize(row, request), "completionSnapshot": projected_snapshot("presales_tasks", row.pk, row.completion_snapshot)},
                             "workLogs": [log_json(r) for r in logs],
                             "reviews": [review_json(r) for r in reviews],
                             "collaboration": {"enabled": True, "canWrite": bool(policy.abilities(request, row)["canReply"])}})
    payload = body(request)
    with transaction.atomic():
        row = locked_task(request, task_id)
        version(row, payload)
        editable(row)
        policy.require(request, row, "canDelete" if request.method == "DELETE" else "canEdit")
        before_urgency = {"priority": row.priority, "urgency": row.urgency, "urgencyLevel": urgency_level(row.priority)}
        if request.method == "DELETE":
            if row.children.filter(deleted_at__isnull=True).exists():
                fail("请先处理子任务", "TASK_HAS_CHILDREN", 409)
            if row.comments.exists() or row.work_logs.exists() or row.reviews.exists() or PrivateAttachment.objects.filter(target_type="presales_task", target_id=row.pk).exists():
                fail("任务已有工时、审核或文件，请使用取消任务以保留统计和历史", "TASK_HAS_HISTORY", 409)
            row.deleted_at, row.deleted_by = timezone.now(), request.auth_user_id
        else:
            apply(row, payload, request)
        save(row, request)
        audit(request, row, "删除" if request.method == "DELETE" else "修改", **({"urgencyChange": {"before": before_urgency, "after": {"priority": row.priority, "urgency": row.urgency, "urgencyLevel": urgency_level(row.priority)}}} if "urgencyLevel" in payload else {}))
        return JsonResponse({"ok": True, "item": serialize(get_task(request, row.pk), request)} if request.method != "DELETE" else {"ok": True})


@endpoint(["POST"])
def task_transition(request, task_id):
    payload = body(request)
    with transaction.atomic():
        row = locked_task(request, task_id)
        version(row, payload)
        action = payload.get("action")
        if not isinstance(action, str) or set(payload) - {"expectedRevision", "action", "opinion", "submissionText", "draftRevision", "submissionRequestKey"}:
            fail("无效的状态流转请求")
        if row.project.deleted_at or row.project.status in {"completed", "cancelled"}:
            fail("项目已结束", "PROJECT_ENDED", 409)
        if action not in {"submit", "complete"} and set(payload) & {"submissionText", "draftRevision", "submissionRequestKey"}:
            fail("成果说明只能随提交操作保存")
        ability = {"start": "canStart", "pause": "canPause", "resume": "canResume", "submit": "canSubmit", "complete": "canComplete", "cancel": "canCancel", "reopen": "canReopen", "withdraw": "canWithdraw", "approve": "canApprove", "reject": "canReject"}.get(action)
        if not ability:
            fail("无效的任务状态流转", "INVALID_TRANSITION", 409)
        policy.require_action_role(request, row, action)
        now = timezone.now()
        user = request.auth_user_id
        if action in {"approve", "reject"}:
            if row.status != "pending_review" or not row.current_review_id:
                fail("任务未处于待审核状态", "INVALID_TRANSITION", 409)
            review = PresalesTaskReview.objects.select_for_update().get(pk=row.current_review_id)
            distinct_review_people(row)
            if (review.reviewer_user_id == review.snapshot.get("assigneeUserId")
                    and not allows_self_review(review.reviewer_user_id)):
                fail("任务负责人和审核人不能是同一个人", "TASK_SELF_REVIEW_FORBIDDEN")
            if user != review.reviewer_user_id:
                access.deny("只有指定审核人可以审核此任务")
            if review.result != "pending" or review.submitted_revision != row.revision:
                fail("审核快照已失效", "REVISION_CONFLICT", 409)
            opinion = payload.get("opinion", "")
            if not isinstance(opinion, str) or len(opinion) > 10000 or (action == "reject" and not opinion.strip()):
                fail("退回必须填写意见，意见最多 10000 字")
            review.result = "approved" if action == "approve" else "rejected"
            review.opinion, review.decided_at = opinion.strip(), now
            review.decided_by = user
            review.decided_name = getattr(request, "auth_user_name", "") or user
            save(review, request)
            row.review_status = review.result
            row.status = "completed" if action == "approve" else "in_progress"
            row.completed_at = now if action == "approve" else None
            row.completion_snapshot = projected_snapshot("presales_task_reviews", review.pk, review.snapshot) if action == "approve" else {}
            if action == "reject":
                row.actual_end_at = None
        elif action == "withdraw":
            if row.status != "pending_review":
                fail("任务未处于待审核状态", "INVALID_TRANSITION", 409)
            review = PresalesTaskReview.objects.select_for_update().get(pk=row.current_review_id)
            if user != review.submitted_by:
                access.deny("只有提交人可以撤回审核")
            review.result = "withdrawn"
            review.decided_by, review.decided_at = user, now
            review.decided_name = getattr(request, "auth_user_name", "") or user
            save(review, request)
            row.status, row.review_status, row.actual_end_at = "in_progress", "withdrawn", None
        elif action in {"submit", "complete"}:
            distinct_review_people(row)
            if row.status != "in_progress":
                fail("只有进行中任务可以提交完成", "INVALID_TRANSITION", 409)
            if row.children.filter(deleted_at__isnull=True).exclude(status__in=["completed", "cancelled"]).exists():
                fail("子任务尚未完成", "TASK_CHILDREN_INCOMPLETE", 409)
            row.actual_end_at = now
            snapshot = submission_snapshot(row)
            from .presales_deliverables import prepare_task_submission
            prepare_task_submission(row, snapshot)
            from .presales_collaboration import save_submission
            save_submission(request, row, payload, snapshot)
            if row.requires_review:
                if action == "complete":
                    fail("该任务需要提交审核", "REVIEW_REQUIRED", 409)
                if not row.reviewer_user_id:
                    fail("尚未指定审核人")
                attempt = (row.reviews.order_by("-attempt").values_list("attempt", flat=True).first() or 0) + 1
                review = PresalesTaskReview.objects.create(
                    task=row, attempt=attempt, submitted_by=user,
                    submitted_name=getattr(request, "auth_user_name", "") or user,
                    submitted_at=now, submitted_revision=row.revision+1, snapshot=snapshot,
                    reviewer_user_id=row.reviewer_user_id, reviewer_name=row.reviewer_name,
                    **create_audit_fields(request))
                row.current_review = review
                row.status, row.review_status = "pending_review", "pending"
            else:
                row.status, row.review_status = "completed", "not_required"
                row.completed_at, row.completion_snapshot = now, snapshot
        else:
            transitions = {"start": ({"not_started"}, "in_progress"),
                           "pause": ({"in_progress"}, "paused"),
                           "resume": ({"paused"}, "in_progress"),
                           "cancel": ({"not_started", "in_progress", "paused"}, "cancelled"),
                           "reopen": ({"completed", "cancelled"}, "in_progress")}
            if action not in transitions or row.status not in transitions[action][0]:
                fail("无效的任务状态流转", "INVALID_TRANSITION", 409)
            row.status = transitions[action][1]
            if action == "start":
                row.actual_start_at = now
            if action == "reopen":
                ancestor = row.parent
                while ancestor:
                    if ancestor.status in {"completed", "cancelled", "pending_review"}:
                        fail("请先重新打开父任务或撤回其审核", "PARENT_TASK_LOCKED", 409)
                    ancestor = ancestor.parent
                row.actual_start_at = row.actual_start_at or now
                row.actual_end_at = row.completed_at = None
                row.completion_snapshot = {}
                row.current_review = None
                row.review_status = "not_submitted" if row.requires_review else "not_required"
        if row.status == "completed" and action in {"approve", "submit", "complete"}:
            from .presales_deliverables import publish
            publish(request, row.completion_snapshot.get("deliverableVersionIds", []),
                    {"kind": "approved_task" if row.requires_review else "completed_task", "taskId": row.pk,
                     "reviewId": row.current_review_id, "revision": row.revision + 1})
        save(row, request)
        audit(request, row, action)
        return JsonResponse({"ok": True, "item": serialize(get_task(request, row.pk), request)})


@endpoint(["POST"])
def task_reminder(request, task_id):
    payload = body(request)
    if set(payload) != {"messageRequestId", "expectedRevision"}:
        fail("催办请求只接受消息编号和任务版本", "INVALID_REMINDER_REQUEST")
    try:
        message_request_id = str(uuid.UUID(str(payload.get("messageRequestId", ""))))
    except (ValueError, TypeError, AttributeError):
        fail("催办消息编号无效", "INVALID_REMINDER_REQUEST")

    # Check the current project and task permissions before addressing any
    # notification. The recipient always comes from the persisted assignment.
    with transaction.atomic():
        row = locked_task(request, task_id)
        version(row, payload)
        if row.status in {"completed", "cancelled"}:
            fail("已完成或已取消的任务不能催办", "TASK_REMINDER_UNAVAILABLE", 409)
        if not row.assignee_user_id:
            fail("任务尚未分配负责人，不能发送催办", "TASK_ASSIGNEE_REQUIRED", 409)
        recipient_id = str(row.assignee_user_id)
        recipient_name = row.assignee_name or recipient_id
        project_name = row.project.name
        task_code = row.code
        task_title = row.title
        status_label = dict(PresalesTask.STATUS_CHOICES).get(row.status, row.status)
        due_date = row.planned_end_date.isoformat() if row.planned_end_date else "未安排"
        task_id_value = row.pk
        message = (
            "【迈杰服务2·售前任务催办】\n"
            f"项目：{project_name}\n任务：{task_title}（{task_code}）\n"
            f"当前状态：{status_label}\n计划截止：{due_date}\n"
            "请尽快处理；如已完成，请进入任务中心更新进度。"
        )

    try:
        result = RobotMessageClient(timeout=15).send(
            message_request_id=message_request_id,
            content=message,
            user_ids=[recipient_id],
            business_key=f"presales-task:{task_id_value}:reminder:{message_request_id}",
        )
    except RobotMessageError as exc:
        if exc.uncertain:
            error_message = "催办结果暂未确认。请先核对机器人发送记录，再决定是否重试。"
            if exc.message_request_id:
                error_message += f"消息编号：{exc.message_request_id}。"
            return views._error(error_message, status=503, code=exc.code)
        status = exc.status_code if 400 <= exc.status_code < 500 else 503
        return views._error(f"催办提醒发送失败：{exc}", status=status, code=exc.code)

    recipients = result.get("recipients") if isinstance(result.get("recipients"), list) else []
    recipient = next((item for item in recipients if isinstance(item, dict)
                      and item.get("kind") == "person" and str(item.get("userId") or "") == recipient_id), None)
    delivery_status = str((recipient or {}).get("status") or "")
    if recipient is None:
        return views._error("通知平台未返回负责人的发送状态，请核对机器人发送记录。", status=503,
                            code="ROBOT_RECIPIENT_RESULT_MISSING")
    if delivery_status in {"failed", "unknown"}:
        message = ("催办提醒发送失败，请核对机器人发送记录后再试。" if delivery_status == "failed"
                   else "催办结果暂未确认。请先核对机器人发送记录，再决定是否重试。")
        return views._error(message, status=503, code="ROBOT_DELIVERY_" + delivery_status.upper())
    if delivery_status not in {"pending", "sending", "accepted"}:
        return views._error("催办结果暂未确认，请先核对机器人发送记录。", status=503,
                            code="ROBOT_RESULT_UNCERTAIN")

    audit(request, row, "催办", recipientUserId=recipient_id, messageRequestId=message_request_id,
          notificationStatus=delivery_status)
    return JsonResponse({"ok": True, "recipientName": recipient_name, "notificationStatus": delivery_status,
                         "messageRequestId": message_request_id})


def log_json(r):
    return {"id": r.pk, "taskId": r.task_id, "contributorUserId": r.contributor_user_id,
            "contributorName": r.contributor_name, "workDate": r.work_date.isoformat(),
            "hours": str(r.hours), "note": r.note, "requestKey": r.request_key,
            "revision": r.revision, "voidedAt": scalar(r.voided_at)}


def review_json(r):
    return {"id": r.pk, "attempt": r.attempt, "submittedBy": r.submitted_by, "submittedName": r.submitted_name,
            "submittedAt": scalar(r.submitted_at), "submittedRevision": r.submitted_revision,
            "reviewerUserId": r.reviewer_user_id, "reviewerName": r.reviewer_name,
            "result": r.result, "opinion": r.opinion, "decidedBy": r.decided_by, "decidedName": r.decided_name,
            "decidedAt": scalar(r.decided_at), "revision": r.revision, "snapshot": projected_snapshot("presales_task_reviews", r.pk, r.snapshot),
            "feedbackCount": PrivateAttachment.objects.filter(target_type="presales_review", target_id=r.pk).count()}


@endpoint(["GET", "POST"])
def work_logs(request, task_id):
    if request.method == "GET":
        row = get_task(request, task_id)
        return JsonResponse({"ok": True, "items": [log_json(r) for r in row.work_logs.all()]})
    payload = body(request)
    if set(payload) - {"expectedRevision", "hours", "workDate", "note", "requestKey"}:
        fail("工时不支持指定他人身份或额外字段")
    with transaction.atomic():
        row = locked_task(request, task_id)
        key = payload.get("requestKey")
        if not isinstance(key, str) or not key.strip() or len(key) > 80:
            fail("请提供有效 requestKey")
        try:
            hours = Decimal(str(payload.get("hours")))
            raw_day = payload.get("workDate")
            if not isinstance(raw_day, str) or len(raw_day) != 10:
                raise ValueError
            day = date.fromisoformat(raw_day)
        except (InvalidOperation, ValueError, TypeError):
            fail("工时或工作日期格式错误")
        if not hours.is_finite() or not 0 < hours <= 24 or hours != hours.quantize(Decimal(".01")):
            fail("工时应大于 0、不超过 24，最多两位小数")
        note = payload.get("note", "")
        if not isinstance(note, str) or len(note) > 10000:
            fail("工作说明格式错误或超过 10000 字")
        prior = row.work_logs.filter(created_by=request.auth_user_id, request_key=key).first()
        if prior:
            if prior.hours != hours or prior.work_date != day or prior.note != note:
                fail("requestKey 已用于不同内容", "IDEMPOTENCY_CONFLICT", 409)
            return JsonResponse({"ok": True, "item": log_json(prior), "replayed": True})
        version(row, payload)
        editable(row)
        log = PresalesWorkLog(task=row, contributor_user_id=request.auth_user_id,
                             contributor_name=getattr(request, "auth_user_name", "") or request.auth_user_id,
                             work_date=day, hours=hours, note=note, request_key=key, **create_audit_fields(request))
        log.full_clean()
        log.save()
        save(row, request)
        audit(request, row, "登记工时", workLogId=log.pk)
        return JsonResponse({"ok": True, "item": log_json(log), "taskRevision": row.revision}, status=201)


@endpoint(["DELETE"])
def work_log_item(request, task_id, log_id):
    payload = body(request)
    with transaction.atomic():
        row = locked_task(request, task_id)
        version(row, payload)
        editable(row)
        log = row.work_logs.select_for_update().filter(pk=log_id, voided_at__isnull=True).first()
        if not log:
            fail("有效工时记录不存在", "WORK_LOG_NOT_FOUND", 404)
        if log.contributor_user_id != request.auth_user_id:
            access.deny("只能作废本人填报的工时")
        log.voided_at, log.voided_by = timezone.now(), request.auth_user_id
        save(log, request)
        save(row, request)
        audit(request, row, "作废工时", workLogId=log.pk)
        return JsonResponse({"ok": True, "item": log_json(log), "taskRevision": row.revision})


@endpoint(["GET"])
def options(request):
    qs = queryset(request)
    visible = projects(request)
    leads = {n.project_id: n.business_data.get("projectLeads", {}) for n in ProjectNode.objects.filter(project__in=visible, node_key="early-approval")}
    result = {"ok": True,
        "projects": [{"id": p.pk, "name": p.name, **project_metadata(p, leads.get(p.pk))} for p in visible],
        "assignees": list(qs.order_by("assignee_user_id").values("assignee_user_id", "assignee_name").distinct()),
        "statuses": list(PresalesTask.STATUS_CHOICES), "priorities": list(PresalesTask.PRIORITY_CHOICES),
        "categories": list(PresalesTask.CATEGORY_CHOICES), "urgencies": list(PresalesTask.URGENCY_CHOICES),
        "reviewStatuses": list(REVIEW_LABELS.items()),
        "selfReviewUserIds": sorted(SELF_REVIEW_USER_IDS)}
    if request.GET.get("projectId"):
        raw_id = request.GET["projectId"]
        if not raw_id.isascii() or not raw_id.isdigit() or len(raw_id) > 19:
            fail("项目编号无效")
        selected = project(request, int(raw_id))
        result["tasks"] = list(qs.filter(project=selected).values("id", "title", "parent_id", "status"))
        result["nodes"] = [{"id": n.pk, "title": n.name, "rounds": [{"roundId": str(r.get("roundId", r.get("id", ""))), "label": "第 %d 轮" % (i+1)}
            for i, r in enumerate(n.business_data.get("schemeRounds", [])) if isinstance(r, dict) and r.get("roundId", r.get("id"))]}
            for n in selected.nodes.filter(enabled=True)]
    result["urgencyLevels"] = list(PresalesTask.URGENCY_CHOICES)
    result["supportedTaskCapabilities"] = ["roleActionsV1", "urgencySuggestion", "nodeFilter"]
    result["urgencySuggestionRuleVersion"] = policy.URGENCY_RULE_VERSION
    result["supportedFields"] = ["urgencyLevel"]
    result["writableFields"] = ["urgencyLevel"]
    result["supportedFilters"] = ["plannedStartPeriod", "exclusiveBoardStatus", "urgencyLevel", "nodeId"]
    return JsonResponse(result)


@endpoint(["GET"])
def export_tasks(request):
    # Buffer only the header; stream rows with the same authorized filters as the list.
    from django.http import StreamingHttpResponse
    class Echo:
        def write(self, value):
            return value
    def safe(value):
        value = str(value if value is not None else "")
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value
    writer = csv.writer(Echo())
    qs = filtered(request)
    def rows():
        yield "\ufeff"
        columns = [("code", "任务编号"), ("title", "任务名称"), ("projectName", "归属项目"), ("salesName", "业务员"),
                   ("solutionNames", "方案负责人"), ("naturesText", "项目性质"), ("category", "任务分类"),
                   ("priorityLabel", "优先级"), ("urgency", "紧急程度"), ("assigneeName", "任务负责人"),
                   ("plannedStartDate", "计划开始"), ("plannedEndDate", "计划截止"), ("actualStartAt", "实际开始"),
                   ("actualEndAt", "实际完成"), ("completedAt", "最终完成"), ("weekLabel", "归属周"),
                   ("statusLabel", "任务进度"), ("deadlineLabel", "时间管理"), ("actualHours", "工时（小时）"),
                   ("reviewerName", "审核人"), ("reviewStatusLabel", "审核结果"), ("parentTitle", "父任务"), ("archiveCount", "存档文件数")]
        if request.GET.get("exportProfile") == "presales-desktop-v2":
            columns = [(key, "项目类型" if key == "naturesText" else label) for key, label in columns if key != "priorityLabel"]
            columns = [("urgencyLevel", label) if key == "urgency" else (key, label) for key, label in columns]
        yield writer.writerow([label for _, label in columns])
        for row in qs.iterator(chunk_size=500):
            r = serialize(row, request)
            r.update(solutionNames=" / ".join(p["name"] for p in r["solutionOwners"]), naturesText=" / ".join(r["projectNatures"]))
            yield writer.writerow([safe(r.get(k)) for k, _ in columns])
    response = StreamingHttpResponse(rows(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="presales-tasks.csv"'
    if request.GET.get("exportProfile") == "presales-desktop-v2":
        response["X-Presales-Export-Profile"] = "presales-desktop-v2"
    return response


def totals(rows):
    total = len(rows)
    done = sum(r.status == "completed" for r in rows)
    return {"taskCount": total, "completedCount": done,
            "inProgressCount": sum(r.status == "in_progress" and r.review_status != "rejected" for r in rows),
            "rejectedCount": sum(r.status == "in_progress" and r.review_status == "rejected" for r in rows),
            "pendingReviewCount": sum(r.status == "pending_review" for r in rows),
            "completionRate": round(done / total * 100, 1) if total else 0,
            "actualHours": str(sum((r._hours for r in rows), Decimal(0)))}


def period_bounds(q):
    period = q.get("period", "month")
    if period not in {"week", "all", "four_weeks", "month", "quarter", "year"}:
        fail("不支持的统计周期")
    today = timezone.localdate()
    try:
        year, month, quarter = int(q.get("year", today.year)), int(q.get("month", today.month)), int(q.get("quarter", (today.month-1)//3+1))
        if not 1900 <= year <= 9998 or not 1 <= month <= 12 or not 1 <= quarter <= 4:
            raise ValueError
    except (ValueError, TypeError):
        fail("统计年份、月份或季度无效")
    if period == "all":
        return date(1900, 1, 1), date(9999, 1, 1), period
    if period == "week":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=7), period
    first_month = 1 if period == "year" else (quarter-1)*3+1 if period == "quarter" else month
    span = 12 if period == "year" else 3 if period == "quarter" else 1
    start = date(year, first_month, 1)
    next_month = first_month+span
    end = date(year+1, next_month-12, 1) if next_month > 12 else date(year, next_month, 1)
    return start, end, period


@endpoint(["GET"])
def workload(request):
    from .presales_task_reporting import workload as report
    return report(request)


@endpoint(["GET"])
def statistics(request):
    q = request.GET
    group = q.get("groupBy", "week")
    if group not in GROUPS:
        fail("不支持的统计维度")
    start, end, period = period_bounds(q)
    rows = list(filtered(request) if period == "all" else filtered(request).filter(planned_start_date__gte=start, planned_start_date__lt=end))
    leads = {}
    for node in ProjectNode.objects.filter(project_id__in={r.project_id for r in rows}, node_key="early-approval"):
        data = node.business_data if isinstance(node.business_data, dict) else {}
        value = data.get("projectLeads")
        leads[node.project_id] = value if isinstance(value, dict) else {}
    groups = {}
    for row in rows:
        if group == "week":
            day = row.planned_start_date
            members = [(f"{day.year}-{day.month:02d}-W{week_of(day)}", f"{day.year}年{day.month}月第{week_of(day)}周")] if day else [("__unplanned__", "未排期")]
        elif group == "assignee":
            members = [(row.assignee_user_id, row.assignee_name)]
        elif group == "project":
            members = [(str(row.project_id), row.project.name)]
        elif group == "sales":
            members = [(row.project.owner_user_id or "__empty__", row.project.owner_name or "未分派")]
        elif group == "solution":
            members = [(r["userId"], r["name"]) for r in personnel_members(leads.get(row.project_id, {}).get("solution"))] or [("__empty__", "未分派")]
        elif group == "nature":
            p = row.project
            snapshot = p.crm_snapshot if isinstance(p.crm_snapshot, dict) else {}
            data = p.business_data if isinstance(p.business_data, dict) else {}
            info = data.get("projectInfo")
            info = info if isinstance(info, dict) else {}
            value = snapshot.get("integrationWorkTypes") if p.source_crm_id else info.get("nature")
            values = value if isinstance(value, list) else [value] if isinstance(value, str) else []
            values = list(dict.fromkeys(v.strip() for v in values if isinstance(v, str) and v.strip())) or ["未填写"]
            members = [(v, v) for v in values]
        elif group == "urgencyLevel":
            val = urgency_level(row.priority)
            members = [(val, val)]
        else:
            val = getattr(row, group)
            label = dict(PresalesTask.PRIORITY_CHOICES if group == "priority" else PresalesTask.STATUS_CHOICES if group == "status" else []).get(val, val)
            members = [(val, label)]
        for key, label in members:
            bucket = groups.setdefault(key, {"key": key, "label": label, "rows": []})
            bucket["rows"].append(row)
    if group == "category":
        for key, label in PresalesTask.CATEGORY_CHOICES[:8]:
            groups.setdefault(key, {"key": key, "label": label, "rows": []})
    return JsonResponse({"ok": True, "period": period, "groupBy": group, "startDate": start.isoformat(),
                         "endDateExclusive": end.isoformat(), "dateBasis": "plannedStartDate",
                         "unplannedCount": 0 if period == "all" else filtered(request, apply_period=False).filter(planned_start_date__isnull=True).count(),
                         "summary": totals(rows),
                         "groups": [{"key": k, "label": g["label"], **totals(g["rows"])} for k, g in sorted(groups.items(), key=lambda item: (next((i for i, choice in enumerate(PresalesTask.CATEGORY_CHOICES) if choice[0] == item[0]), 999), item[0]) if group == "category" else item[0])]})
