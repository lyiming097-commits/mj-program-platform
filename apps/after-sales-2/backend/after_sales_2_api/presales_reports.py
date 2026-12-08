"""Read-only annual report: project starts, task plans and dated contributions."""
from datetime import date
from decimal import Decimal

from django.db.models import Count, Sum
from django.db.models.functions import ExtractMonth
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import PresalesTask, PresalesWorkLog, ServiceProject
from .presales_overview import _selected_year
from .presales_statistics import _number
from .services import DomainValidationError


@require_GET
def monthly_report(request):
    from . import views

    denied = views._ensure_app_admin(request)
    if denied is not None:
        return denied
    try:
        year = _selected_year(request)
    except DomainValidationError as exc:
        return views._domain_error(exc)
    sync = {"crmSyncing": False, "crmScopeReady": False, "crmSyncError": ""}
    try:
        views.sync_crm_presales(request, background=True)
        sync.update(views.crm_sync_status(request))
    except DomainValidationError as exc:
        request._after_sales_2_crm_ids = []
        sync["crmSyncError"] = str(exc)
    projects, _, failure = views._visible_projects(request, service_type=ServiceProject.TYPE_PRESALES)
    if failure is not None:
        return failure
    # Match the established overview's authorized scope, including retained CRM
    # projects after contract signing. No task-date filter narrows work logs.
    start, end = date(year, 1, 1), date(year + 1, 1, 1)
    rows = [{"month": month, "projectCount": 0, "projectAmount": None,
             "knownProjectAmountCount": 0, "taskCount": 0, "completedCount": 0,
             "completionRate": 0, "actualHours": "0.00", "_amount": Decimal("0")}
            for month in range(1, 13)]
    for project in projects.values("actual_start_date", "created_at", "source_crm_id", "crm_snapshot__amount", "business_data__projectInfo__amount"):
        started = project["actual_start_date"] or timezone.localdate(project["created_at"])
        if not start <= started < end:
            continue
        bucket = rows[started.month - 1]
        bucket["projectCount"] += 1
        amount = _number(project["crm_snapshot__amount"] if project["source_crm_id"]
                         else project["business_data__projectInfo__amount"])
        if amount is not None:
            bucket["_amount"] += amount
            bucket["knownProjectAmountCount"] += 1
    all_tasks = PresalesTask.objects.filter(project__in=projects, deleted_at__isnull=True)
    tasks = all_tasks.exclude(status="cancelled")
    for task in tasks.filter(planned_start_date__gte=start, planned_start_date__lt=end).annotate(
        month=ExtractMonth("planned_start_date"),
    ).values("month", "status").annotate(count=Count("id")):
        bucket = rows[task["month"] - 1]
        bucket["taskCount"] += task["count"]
        if task["status"] == "completed":
            bucket["completedCount"] += task["count"]
    logs = PresalesWorkLog.objects.filter(task__in=all_tasks, voided_at__isnull=True,
                                         work_date__gte=start, work_date__lt=end)
    for log in logs.annotate(month=ExtractMonth("work_date")).values("month").annotate(hours=Sum("hours")):
        rows[log["month"] - 1]["actualHours"] = format(log["hours"], ".2f")
    summary = {key: sum(row[key] for row in rows) for key in
               ("projectCount", "knownProjectAmountCount", "taskCount", "completedCount")}
    summary["projectAmount"] = format(sum((row["_amount"] for row in rows), Decimal("0")), ".2f") if summary["knownProjectAmountCount"] else None
    summary["actualHours"] = format(sum((Decimal(row["actualHours"]) for row in rows), Decimal("0")), ".2f")
    summary["completionRate"] = round(summary["completedCount"] / summary["taskCount"] * 100, 1) if summary["taskCount"] else 0
    for row in rows:
        amount = row.pop("_amount")
        row["projectAmount"] = format(amount, ".2f") if row["knownProjectAmountCount"] else None
        row["completionRate"] = round(row["completedCount"] / row["taskCount"] * 100, 1) if row["taskCount"] else 0
    return JsonResponse({"ok": True, "year": year, "items": rows, "summary": summary,
        "projectDateBasis": "actualStartDateOrLocalCreatedDate", "taskDateBasis": "plannedStartDate",
        "hoursDateBasis": "workDate", "unplannedCount": tasks.filter(planned_start_date__isnull=True).count(),
        "startDate": start.isoformat(), "endDateExclusive": end.isoformat(), **sync})
