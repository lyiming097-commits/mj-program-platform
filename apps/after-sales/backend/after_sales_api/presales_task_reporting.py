"""Shared display metadata and personnel workload; no separate roster table."""
from datetime import date
from decimal import Decimal

from django.db.models import Count, JSONField, OuterRef, Subquery, Value
from django.db.models.functions import Coalesce
from django.http import JsonResponse
from django.utils import timezone

from .models import PresalesTask, PresalesTaskReview, PresalesWorkLog, PrivateAttachment, ProjectNode
from .project_personnel import personnel_members


def enrich(qs):
    leads = ProjectNode.objects.filter(project_id=OuterRef("project_id"), node_key="early-approval").order_by()
    archives = PrivateAttachment.objects.filter(target_type="presales_task", target_id=OuterRef("pk")).order_by().values("target_id").annotate(n=Count("pk")).values("n")
    return qs.annotate(_leads=Subquery(leads.values("business_data__projectLeads")[:1], output_field=JSONField()),
                       _archive_count=Coalesce(Subquery(archives), Value(0)))


def project_metadata(p, leads=None):
    data = p.business_data if isinstance(p.business_data, dict) else {}
    info = data.get("projectInfo") if isinstance(data.get("projectInfo"), dict) else {}
    snapshot = p.crm_snapshot if isinstance(p.crm_snapshot, dict) else {}
    value = snapshot.get("integrationWorkTypes") if p.source_crm_id else info.get("nature")
    values = value if isinstance(value, list) else [value] if isinstance(value, str) else []
    natures = list(dict.fromkeys(x.strip() for x in values if isinstance(x, str) and x.strip()))
    leads = leads if isinstance(leads, dict) else {}
    return {"salesUserId": p.owner_user_id, "salesName": p.owner_name,
            "solutionOwners": personnel_members(leads.get("solution")), "projectNatures": natures,
            "projectUrgency": info.get("urgency", "")}


def timing(row):
    due = row.planned_end_date
    if row.status == "cancelled":
        return {"deadlineStatus": "cancelled", "deadlineLabel": "已取消", "overdueDays": 0}
    if due is None:
        return {"deadlineStatus": "unplanned", "deadlineLabel": "未设截止", "overdueDays": 0}
    ended = row.actual_end_at
    reference = timezone.localdate(ended) if ended else timezone.localdate()
    days = max(0, (reference - due).days)
    state = "late_completed" if ended and days else "on_time" if ended else "overdue" if days else "due_today" if reference == due else "scheduled"
    label = {"late_completed": f"延期完成 {days} 天", "on_time": "按时完成", "overdue": f"超期 {days} 天", "due_today": "今天到期", "scheduled": "计划内"}[state]
    return {"deadlineStatus": state, "deadlineLabel": label, "overdueDays": days}


def workload(request):
    # Imported lazily because the common endpoint decorator lives in this module.
    from . import presales_tasks as api
    q = request.GET
    start, end, period = api.period_bounds(q)
    base = api.filtered(request)
    # Task responsibility follows the task cohort. Hours follow actual contribution date.
    tasks = list(base.filter(planned_start_date__gte=start, planned_start_date__lt=end))
    logs = PresalesWorkLog.objects.filter(task__in=base, voided_at__isnull=True,
        work_date__gte=start, work_date__lt=end).select_related("task__project")
    if q.get("personId"):
        logs = logs.filter(contributor_user_id=q["personId"])
        tasks = [r for r in tasks if r.assignee_user_id == q["personId"]]
    people = {}
    def person(uid, name):
        return people.setdefault(uid, {"userId": uid, "name": name or uid, "tasks": [], "hours": Decimal(0), "projects": set(), "contributedTaskIds": set()})
    for r in tasks:
        p = person(r.assignee_user_id, r.assignee_name)
        p["tasks"].append(r)
        p["projects"].add(r.project_id)
    log_rows = []
    for log in logs:
        p = person(log.contributor_user_id, log.contributor_name)
        p["hours"] += log.hours
        p["projects"].add(log.task.project_id)
        p["contributedTaskIds"].add(log.task_id)
        log_rows.append({**api.log_json(log), "taskTitle": log.task.title, "projectId": log.task.project_id, "projectName": log.task.project.name})
    items = []
    for p in people.values():
        total = api.totals(p["tasks"])
        items.append({"userId": p["userId"], "name": p["name"], **total, "actualHours": format(p["hours"], ".2f"),
                      "projectCount": len(p["projects"]), "contributedTaskCount": len(p["contributedTaskIds"])})
    search = q.get("personSearch", "").strip().casefold()
    if search:
        items = [p for p in items if search in p["name"].casefold() or search in p["userId"].casefold()]
    items.sort(key=lambda p: (-Decimal(p["actualHours"]), p["name"], p["userId"]))
    total = len(items)
    page, size = api.views._page(request)
    pages = max(1, (total + size - 1) // size)
    page = min(page, pages)
    visible_ids = {p["userId"] for p in items}
    selected_tasks = [r for r in tasks if r.assignee_user_id in visible_ids]
    selected_logs = [r for r in log_rows if r["contributorUserId"] in visible_ids]
    summary = {**api.totals(selected_tasks), "personCount": total,
               "projectCount": len({r.project_id for r in selected_tasks} | {r["projectId"] for r in selected_logs}),
               "actualHours": format(sum((Decimal(r["hours"]) for r in selected_logs), Decimal(0)), ".2f")}
    response = {"ok": True, "items": items[(page-1)*size:page*size], "total": total, "page": page, "pageSize": size,
                "totalPages": pages, "summary": summary, "period": period, "startDate": start.isoformat(), "endDateExclusive": end.isoformat(),
                "taskDateBasis": "plannedStartDate", "hoursDateBasis": "workDate",
                "unplannedCount": base.filter(planned_start_date__isnull=True).count()}
    if q.get("personId"):
        # Drilldown has its own pagination, independently of personnel cards.
        try:
            detail_page = max(1, min(100000, int(q.get("detailPage", 1))))
        except (TypeError, ValueError):
            api.fail("明细页码无效")
        offset = (detail_page-1)*size
        response.update(tasks=[api.serialize(r) for r in selected_tasks[offset:offset+size]], workLogs=selected_logs[offset:offset+size],
                        taskTotal=len(selected_tasks), workLogTotal=len(selected_logs), detailPage=detail_page)
    return JsonResponse(response)
