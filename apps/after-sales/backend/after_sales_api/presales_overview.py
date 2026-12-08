"""Read-only dashboard reporting for the desktop presales workspace."""
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Count, JSONField, OuterRef, Q, Subquery, Sum
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_GET

from .models import PresalesTask, PresalesWorkLog, ProjectNode, ServiceProject
from .presales_statistics import _number, _project
from .services import DomainValidationError, PRESALES_NODE_TEMPLATE, text


TASK_STATUS_ORDER = ("not_started", "in_progress", "pending_review", "completed", "rejected", "paused")
TASK_STATUS_LABELS = {
    "not_started": "未开始", "in_progress": "进行中", "pending_review": "待审核",
    "completed": "已完成", "rejected": "已打回", "paused": "已暂停",
}
PERIOD_LABELS = {"week": "本周", "month": "本月", "quarter": "本季度", "year": "本年", "all": "全部"}
DATE_BASES = {
    "project_start": "actualStartDateOrLocalCreatedDate",
    "scheme_penetration": "crmOpportunitySchemePenetrationAt",
}


def _selected_year(request):
    raw = text(request.GET.get("year"))
    year = timezone.localdate().year if not raw else None
    if raw:
        try:
            year = int(raw)
        except (TypeError, ValueError):
            year = None
    if year is None or not 1900 <= year <= 9998:
        raise DomainValidationError("统计年份无效", code="INVALID_OVERVIEW_YEAR")
    return year


def _selected_period(request):
    period = text(request.GET.get("period")) or "year"
    if period not in PERIOD_LABELS:
        raise DomainValidationError("不支持的统计周期", code="INVALID_OVERVIEW_PERIOD")
    return period


def _selected_date_basis(request):
    basis = text(request.GET.get("basis")) or "project_start"
    if basis not in DATE_BASES:
        raise DomainValidationError("不支持的统计口径", code="INVALID_OVERVIEW_BASIS")
    return basis


def _date_range(period, year):
    today = timezone.localdate()
    if period == "week":
        start = today - timedelta(days=today.weekday())
        return start, start + timedelta(days=7)
    if period == "month":
        start = date(today.year, today.month, 1)
        end = date(today.year + (today.month == 12), 1 if today.month == 12 else today.month + 1, 1)
        return start, end
    if period == "quarter":
        first_month = ((today.month - 1) // 3) * 3 + 1
        start = date(today.year, first_month, 1)
        end_month = first_month + 3
        return start, date(today.year + (end_month > 12), end_month - 12 if end_month > 12 else end_month, 1)
    if period == "year":
        return date(year, 1, 1), date(year + 1, 1, 1)
    return None, None


def _crm_scheme_penetration_date(snapshot):
    value = snapshot.get("schemePenetrationAt") if isinstance(snapshot, dict) else None
    try:
        entered_at = parse_datetime(text(value))
    except (TypeError, ValueError, OverflowError):
        entered_at = None
    if entered_at is None:
        return None
    if timezone.is_naive(entered_at):
        entered_at = timezone.make_aware(entered_at, timezone.get_current_timezone())
    return timezone.localtime(entered_at).date()


def _next_month(value):
    return date(value.year + (value.month == 12), 1 if value.month == 12 else value.month + 1, 1)


def _trend_buckets(period, start_date, end_date, project_dates):
    if period == "all":
        if not project_dates:
            return []
        cursor = date(min(item.year for item in project_dates), 1, 1)
        stop = date(max(item.year for item in project_dates) + 1, 1, 1)
        buckets = []
        while cursor < stop:
            following = date(cursor.year + 1, 1, 1)
            buckets.append((cursor, following, f"{cursor.year}年", None))
            cursor = following
        return buckets
    if period == "week":
        buckets = []
        cursor = start_date
        while cursor < end_date:
            following = cursor + timedelta(days=1)
            buckets.append((cursor, following, f"{cursor.month}月{cursor.day}日", cursor.month))
            cursor = following
        return buckets
    if period == "month":
        buckets = []
        cursor = start_date
        while cursor < end_date:
            following = min(cursor + timedelta(days=7), end_date)
            buckets.append((cursor, following, f"{cursor.day}–{(following - timedelta(days=1)).day}日", cursor.month))
            cursor = following
        return buckets
    buckets = []
    cursor = start_date
    while cursor < end_date:
        following = min(_next_month(cursor), end_date)
        buckets.append((cursor, following, f"{cursor.month}月", cursor.month))
        cursor = following
    return buckets


def _money(value):
    return format(value, ".2f") if value is not None else None


def _owner_names(rows):
    return [row["name"] for row in rows if row.get("name")]


@require_GET
def presales_overview(request):
    from . import views

    denied = views._ensure_app_admin(request)
    if denied is not None:
        return denied
    try:
        year = _selected_year(request)
        period = _selected_period(request)
        date_basis = _selected_date_basis(request)
    except DomainValidationError as exc:
        return views._domain_error(exc)

    sync_status = {"crmSyncing": False, "crmSyncError": "", "crmScopeReady": False, "crmScopeExpiresAt": ""}
    try:
        views.sync_crm_presales(request, background=True)
        sync_status.update(views.crm_sync_status(request))
    except DomainValidationError as exc:
        request._after_sales_crm_ids = []
        sync_status["crmSyncError"] = str(exc)

    queryset, _provider, failure = views._visible_projects(request, service_type=ServiceProject.TYPE_PRESALES)
    if failure is not None:
        return failure
    start_date, end_date = _date_range(period, year)
    if date_basis == "scheme_penetration":
        # Only CRM's audited opportunity stage-entry timestamp qualifies.
        # Service workflow dates and local-only projects are not substitutes.
        project_candidates = queryset.exclude(source_crm_id="")
    elif start_date is not None:
        cohort = Q(actual_start_date__gte=start_date, actual_start_date__lt=end_date) | Q(
            actual_start_date__isnull=True, created_at__date__gte=start_date, created_at__date__lt=end_date,
        )
        project_candidates = queryset.filter(cohort)
    else:
        project_candidates = queryset
    leads = ProjectNode.objects.filter(project_id=OuterRef("pk"), node_key="early-approval")
    project_candidates = views._order_projects_by_creation(project_candidates).annotate(
        _project_leads=Subquery(leads.values("business_data__projectLeads")[:1], output_field=JSONField()),
    )

    projects = []
    for row in project_candidates.values(
        "id", "name", "customer", "owner_user_id", "owner_name", "status", "source_crm_id",
        "current_node_key", "created_at", "actual_start_date", "crm_snapshot",
        "business_data__projectInfo", "_project_leads",
    ).iterator(chunk_size=500):
        project = _project(row)
        started = date.fromisoformat(project["startedAt"])
        cohort_date = _crm_scheme_penetration_date(row["crm_snapshot"]) if date_basis == "scheme_penetration" else started
        if cohort_date is None:
            continue
        if start_date is not None and not (start_date <= cohort_date < end_date):
            continue
        info = row["business_data__projectInfo"]
        info = info if isinstance(info, dict) else {}
        project["_totalArea"] = _number(info.get("totalArea"))
        project["_designArea"] = _number(info.get("designArea"))
        project["_started"] = started
        project["_cohortDate"] = cohort_date
        project["_sourceCrm"] = bool(row["source_crm_id"])
        projects.append(project)

    project_ids = [row["id"] for row in projects]
    cohort_projects = queryset.filter(pk__in=project_ids)
    by_id = {row["id"]: row for row in projects}
    buckets = _trend_buckets(period, start_date, end_date, [row["_cohortDate"] for row in projects])
    trend = [{"label": label, "month": month, "periodStart": bucket_start.isoformat(),
              "projectCount": 0, "amount": None, "knownAmountCount": 0, "_sum": Decimal("0")}
             for bucket_start, _bucket_end, label, month in buckets]
    nature_counts, stage_counts = Counter(), Counter()
    amount_values = []
    project_area_values = [row["_totalArea"] for row in projects if row["_totalArea"] is not None]
    design_area_values = [row["_designArea"] for row in projects if row["_designArea"] is not None]
    active_count = 0
    for row in projects:
        bucket_index = next((index for index, (bucket_start, bucket_end, *_rest) in enumerate(buckets)
                             if bucket_start <= row["_cohortDate"] < bucket_end), None)
        if bucket_index is not None:
            bucket = trend[bucket_index]
            bucket["projectCount"] += 1
        amount = _number(row["amount"])
        if amount is not None:
            amount_values.append(amount)
            if bucket_index is not None:
                bucket["_sum"] += amount
                bucket["knownAmountCount"] += 1
        for nature in row["natures"] or ["未填写性质"]:
            nature_counts[nature] += 1
        stage = row["crmStage"] or ("CRM 阶段未填写" if row["_sourceCrm"] else "未关联 CRM")
        stage_counts[stage] += 1
        if row["status"] in {ServiceProject.STATUS_IN_PROGRESS, ServiceProject.STATUS_BLOCKED}:
            active_count += 1
    for row in trend:
        row["amount"] = _money(row["_sum"]) if row["knownAmountCount"] else None
        del row["_sum"]

    node_rows = list(ProjectNode.objects.filter(project__in=cohort_projects).values(
        "project_id", "node_key", "name", "sequence", "enabled", "status",
    ))
    node_names = {}
    node_progress = {key: {"nodeKey": key, "sequence": index, "label": label,
                           "completedCount": 0, "enabledProjectCount": 0}
                     for index, (key, label, _kind, _description) in enumerate(PRESALES_NODE_TEMPLATE, 1)}
    for node in node_rows:
        if not node["enabled"]:
            continue
        entry = node_progress.get(node["node_key"])
        if entry is not None:
            entry["enabledProjectCount"] += 1
            if node["status"] == ProjectNode.STATUS_COMPLETED:
                entry["completedCount"] += 1
        project = by_id[node["project_id"]]
        if node["status"] == ProjectNode.STATUS_ACTIVE and project["status"] in {
            ServiceProject.STATUS_IN_PROGRESS, ServiceProject.STATUS_BLOCKED,
        }:
            node_names.setdefault(node["project_id"], []).append((node["sequence"], node["name"]))
        if node["node_key"] == project["currentNodeKey"]:
            project["_currentNodeName"] = node["name"]

    task_counts = Counter({status: 0 for status in TASK_STATUS_ORDER})
    task_count = completed_task_count = 0
    task_queryset = PresalesTask.objects.filter(project__in=cohort_projects, deleted_at__isnull=True).exclude(
        status="cancelled",
    )
    for row in task_queryset.values("status", "review_status").annotate(count=Count("id")):
        status = "rejected" if row["review_status"] == "rejected" and row["status"] != "completed" else row["status"]
        if status in task_counts:
            task_counts[status] += row["count"]
            task_count += row["count"]
            if status == "completed":
                completed_task_count += row["count"]

    work_logs = PresalesWorkLog.objects.filter(
        task__project__in=cohort_projects, task__deleted_at__isnull=True, voided_at__isnull=True,
    )
    if start_date is not None:
        work_logs = work_logs.filter(work_date__gte=start_date, work_date__lt=end_date)
    work_hours = work_logs.aggregate(total=Sum("hours"))["total"] or Decimal("0")
    workload = [{
        "userId": row["contributor_user_id"], "name": row["contributor_name"] or row["contributor_user_id"],
        "actualHours": format(row["actualHours"], ".2f"),
        "taskCount": row["taskCount"], "projectCount": row["projectCount"],
    } for row in work_logs.values("contributor_user_id", "contributor_name").annotate(
        actualHours=Sum("hours"), taskCount=Count("task_id", distinct=True),
        projectCount=Count("task__project_id", distinct=True),
    ).order_by("-actualHours", "contributor_name", "contributor_user_id")[:10]]

    recent_projects = []
    for row in sorted(projects, key=lambda item: (item["_cohortDate"], item["id"]), reverse=True)[:8]:
        active = [name for _sequence, name in sorted(node_names.get(row["id"], []))]
        current_node = row.pop("_currentNodeName", "未设置")
        recent_projects.append({
            "id": row["id"], "name": row["name"], "customer": row["customer"],
            "natures": row["natures"], "currentNode": "、".join(active) if active else current_node,
            "crmStage": row["crmStage"], "startedAt": row["_started"].isoformat(), "amount": row["amount"],
            "ownerName": row["ownerName"], "designOwnerNames": _owner_names(row["designOwners"]),
            "solutionOwnerNames": _owner_names(row["solutionOwners"]),
            "statDate": row["_cohortDate"].isoformat(),
        })

    task_completion_rate = round(completed_task_count / task_count * 100, 1) if task_count else 0
    return JsonResponse({
        "ok": True, "year": year, "period": period, "periodLabel": PERIOD_LABELS[period],
        "dateBasis": DATE_BASES[date_basis],
        "dateRange": {"start": start_date.isoformat() if start_date else None,
                      "endExclusive": end_date.isoformat() if end_date else None},
        "metrics": {
            "projectCount": len(projects),
            "projectAmount": _money(sum(amount_values, Decimal("0"))) if amount_values else None,
            "knownProjectAmountCount": len(amount_values),
            "projectTotalArea": _money(sum(project_area_values, Decimal("0"))) if project_area_values else None,
            "designTotalArea": _money(sum(design_area_values, Decimal("0"))) if design_area_values else None,
            "knownProjectAreaCount": len(project_area_values),
            "knownDesignAreaCount": len(design_area_values),
            "designContractAmount": None, "designFeeReceived": None,
            "activeProjectCount": active_count, "taskCount": task_count,
            "taskCompletionRate": task_completion_rate, "workHours": format(work_hours, ".2f"),
        },
        "monthlyProjectAmounts": trend,
        "natureDistribution": [{"label": label, "projectCount": count}
                               for label, count in sorted(nature_counts.items(), key=lambda item: (-item[1], item[0]))],
        "crmStageDistribution": [{"label": label, "projectCount": count}
                                 for label, count in sorted(stage_counts.items(), key=lambda item: (-item[1], item[0]))],
        "nodeProgress": list(node_progress.values()),
        "taskExecution": {"taskCount": task_count, "completedCount": completed_task_count,
                          "completionRate": task_completion_rate,
                          "statuses": [{"key": status, "label": TASK_STATUS_LABELS[status], "count": task_counts[status]}
                                      for status in TASK_STATUS_ORDER]},
        "workloadRanking": workload, "recentProjects": recent_projects,
        **sync_status,
    })
