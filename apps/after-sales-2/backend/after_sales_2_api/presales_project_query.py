"""Desktop presales project searches: one authorized result set for groups and export."""
import csv
import io
import json
from datetime import date
from decimal import Decimal

from django.db.models import JSONField, OuterRef, Subquery
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET

from .models import PresalesTask, ProjectNode, ServiceProject
from .presales_statistics import DIMENSIONS, _members, _project, _totals
from .project_areas import PRESALES_PROJECT_LEVELS, PRESALES_PROJECT_URGENCIES
from .project_levels import project_level_label
from .services import DomainValidationError, PRESALES_NODE_TEMPLATE, text

from .project_natures import NATURES, nature_label
# Keep source values intact; these are not aliases for contract/signing stages.
CRM_STAGES = ("方案渗透", "标前准备", "挂网投标", "待开标评审", "中标公示", "项目采购", "中标待签")
CRM_SALES_CONTENT_ITEMS = ("工程", "家具", "设备", "布线", "集成")
TASK_STATUSES = (("not_started", "未开始"), ("in_progress", "进行中"),
                 ("pending_review", "待审核"), ("completed", "已完成"), ("rejected", "已打回"))


def _filters(request):
    params = {key: text(request.GET.get(key)) for key in (
        "groupBy", "groupKey", "nameSearch", "personSearch", "nature", "nodeKey", "crmStage", "crmSalesContent", "crmSalesContentMatch",
        "startedFrom", "startedTo", "taskStatus", "projectLevel", "urgency", "startedAtBasis")}
    params["groupBy"] = params["groupBy"] or "all"
    choices = {"groupBy": DIMENSIONS, "nodeKey": {row[0] for row in PRESALES_NODE_TEMPLATE},
               "crmStage": {*CRM_STAGES, "__empty__"}, "taskStatus": dict(TASK_STATUSES),
               "projectLevel": PRESALES_PROJECT_LEVELS, "urgency": PRESALES_PROJECT_URGENCIES,
               "crmSalesContentMatch": {"item"}, "startedAtBasis": {"crmSchemePenetration"}}
    for key, values in choices.items():
        if params[key] and params[key] not in values:
            raise DomainValidationError(f"无效的查询参数：{key}", code="INVALID_PROJECT_QUERY")
    for key in ("startedFrom", "startedTo"):
        if params[key]:
            try:
                if date.fromisoformat(params[key]).isoformat() != params[key]:
                    raise ValueError
            except ValueError:
                raise DomainValidationError("启动时间须为有效的 YYYY-MM-DD 日期", code="INVALID_PROJECT_QUERY")
    if params["startedFrom"] and params["startedTo"] and params["startedFrom"] > params["startedTo"]:
        raise DomainValidationError("启动时间止不得早于启动时间起", code="INVALID_PROJECT_QUERY")
    if any(len(params[key]) > 200 for key in ("nameSearch", "personSearch", "nature", "groupKey", "crmSalesContent")):
        raise DomainValidationError("查询条件过长", code="INVALID_PROJECT_QUERY")
    params["nature"] = nature_label(params["nature"])
    if (params["crmSalesContentMatch"] == "item" and params["crmSalesContent"]
            and params["crmSalesContent"] not in CRM_SALES_CONTENT_ITEMS):
        raise DomainValidationError("无效的项目销售内容单项", code="INVALID_PROJECT_QUERY")
    if params["groupBy"] == "nature" and params["groupKey"].startswith("nature:"):
        params["groupKey"] = "nature:" + nature_label(params["groupKey"][7:])
    return params


def _page_number(request, key, default, maximum=None):
    raw = request.GET.get(key, str(default))
    try:
        value = int(raw)
        if value < 1 or (maximum and value > maximum):
            raise ValueError
        return value
    except (ValueError, TypeError):
        raise DomainValidationError(f"无效的分页参数：{key}", code="INVALID_PROJECT_QUERY")


def _page(items, page, size):
    pages = max(1, (len(items) + size - 1) // size)
    page = min(page, pages)
    return {"items": items[(page - 1) * size:page * size], "page": page, "pageSize": size,
            "total": len(items), "totalPages": pages}


def _matching(project, params):
    if params["crmSalesContent"]:
        if params["crmSalesContentMatch"] == "item":
            if params["crmSalesContent"] not in project["crmSalesContentItems"]:
                return False
        elif project["crmSalesContent"] != params["crmSalesContent"]:
            return False
    for key in ("projectLevel", "urgency"):
        if params[key] and project[key] != params[key]:
            return False
    if params["nature"] and params["nature"] not in project["natures"]:
        return False
    if params["crmStage"]:
        stage = "" if params["crmStage"] == "__empty__" else params["crmStage"]
        if project["crmStage"] != stage:
            return False
    if (params["startedFrom"] or params["startedTo"]) and not project["startedAt"]:
        return False
    if params["startedFrom"] and project["startedAt"] < params["startedFrom"]:
        return False
    if params["startedTo"] and project["startedAt"] > params["startedTo"]:
        return False
    if params["personSearch"]:
        # One name search covers sales, design and solution owners. Preserve all
        # real members rather than searching only the first displayed person.
        members = [{"name": project["ownerName"], "userId": project["ownerUserId"]},
                   *project["designOwners"], *project["solutionOwners"]]
        value = params["personSearch"].casefold()
        if not any(value in row["name"].casefold() or value in row["userId"].casefold() for row in members):
            return False
    return True


@require_GET
def presales_project_query(request):
    from . import views

    denied = views._ensure_app_admin(request)
    if denied is not None:
        return denied
    try:
        params = _filters(request)
        page = _page_number(request, "page", 1)
        size = _page_number(request, "pageSize", 20, 100)
        group_page = _page_number(request, "groupPage", 1)
        try:
            group_pages = json.loads(request.GET.get("groupPages", "{}"))
            if (not isinstance(group_pages, dict) or len(group_pages) > 1000 or any(
                    not isinstance(key, str) or len(key) > 200 or type(value) is not int or value < 1
                    for key, value in group_pages.items())):
                raise ValueError
            group_pages = {("nature:" + nature_label(key[7:]) if key.startswith("nature:") else key): value for key, value in group_pages.items()}
        except (ValueError, TypeError):
            raise DomainValidationError("无效的分组分页参数", code="INVALID_PROJECT_QUERY")
    except DomainValidationError as exc:
        return views._domain_error(exc)
    sync = {"crmSyncing": False, "crmScopeReady": False, "crmSyncError": ""}
    try:
        views.sync_crm_presales(request, background=True)
        sync.update(views.crm_sync_status(request))
    except DomainValidationError as exc:
        request._after_sales_2_crm_ids = []
        sync["crmSyncError"] = str(exc)
    queryset, _provider, failure = views._visible_projects(request, service_type=ServiceProject.TYPE_PRESALES)
    if failure is not None:
        return failure
    queryset = queryset.filter(source_crm_id="") | queryset.filter(crm_snapshot__stage__in=CRM_STAGES)
    if params["nameSearch"]:
        queryset = queryset.filter(name__icontains=params["nameSearch"])
    leads = ProjectNode.objects.filter(project_id=OuterRef("pk"), node_key="early-approval")
    queryset = views._order_projects_by_creation(queryset).annotate(_project_leads=Subquery(
        leads.values("business_data__projectLeads")[:1], output_field=JSONField()))
    projects = [_project(row) for row in queryset.values(
        "id", "name", "customer", "owner_user_id", "owner_name", "status", "source_crm_id",
        "current_node_key", "created_at", "actual_start_date", "crm_snapshot",
        "business_data__projectInfo", "_project_leads").iterator(chunk_size=500)]
    if params["startedAtBasis"] == "crmSchemePenetration":
        for row in projects:
            row["startedAt"] = row["presalesStartedAt"]
    sales_contents = sorted({row["crmSalesContent"] for row in projects if row["crmSalesContent"]})
    projects = [row for row in projects if _matching(row, params)]
    by_id = {row["id"]: row for row in projects}
    matching_nodes, matching_tasks = set(), set()
    for item in projects:
        item.update(nodeNames=[], taskCount=0, completedTaskCount=0)
    for node in ProjectNode.objects.filter(project_id__in=by_id, enabled=True).values(
            "project_id", "node_key", "name", "status"):
        item = by_id[node["project_id"]]
        current = ((item["status"] == "in_progress" and node["status"] == "active")
                   or (item["status"] != "in_progress" and item["currentNodeKey"] == node["node_key"]))
        if current:
            item["nodeNames"].append(node["name"])
            if node["node_key"] == params["nodeKey"]:
                matching_nodes.add(item["id"])
    for task in PresalesTask.objects.filter(project_id__in=by_id, deleted_at__isnull=True).values(
            "project_id", "status", "review_status"):
        item = by_id[task["project_id"]]
        if task["status"] == "cancelled":
            continue
        item["taskCount"] += 1
        item["completedTaskCount"] += task["status"] == "completed"
        # A returned task is shown separately from ordinary work in progress.
        status = "rejected" if task["review_status"] == "rejected" else task["status"]
        if status == params["taskStatus"]:
            matching_tasks.add(item["id"])
    projects = [row for row in projects
                if (not params["nodeKey"] or row["id"] in matching_nodes)
                and (not params["taskStatus"] or row["id"] in matching_tasks)]
    for item in projects:
        item["latestStage"] = "、".join(item["nodeNames"]) or "未设置"
    if params["nameSearch"]:
        name = params["nameSearch"].casefold()
        projects.sort(key=lambda row: 0 if row["name"].casefold() == name else
                      1 if row["name"].casefold().startswith(name) else 2)
    groups = {}
    for project in projects:
        for key, label in _members(project, params["groupBy"]):
            groups.setdefault(key, {"key": key, "label": label, "projects": []})["projects"].append(project)
    group_rows = [{"key": g["key"], "label": g["label"], **_totals(g["projects"])} for g in groups.values()]
    group_rows.sort(key=lambda row: (-row["count"], row["label"], row["key"]))
    group_key = params["groupKey"] if params["groupBy"] != "all" else ""
    selected = groups.get(group_key, {}).get("projects", []) if group_key else projects
    if request.GET.get("export") == "csv":
        return _csv(selected, request.GET.get("exportProfile"))
    payload = {"summary": _totals(projects), "groupBy": params["groupBy"],
               "groupMembershipCount": sum(row["count"] for row in group_rows),
               "supportedFilters": list(params), "supportsFlatGroups": True,
               "options": {"natures": list(NATURES), "crmStages": list(CRM_STAGES),
                           "crmSalesContents": sales_contents,
                           "crmSalesContentItems": list(CRM_SALES_CONTENT_ITEMS),
                           "projectLevels": list(PRESALES_PROJECT_LEVELS),
                           "urgencies": list(PRESALES_PROJECT_URGENCIES),
                           "nodes": [{"value": row[0], "label": f"{index}. {row[1]}"}
                                     for index, row in enumerate(PRESALES_NODE_TEMPLATE, 1)],
                           "taskStatuses": [{"value": value, "label": label} for value, label in TASK_STATUSES]},
               **sync, **_page(selected, page, size)}
    if params["groupBy"] != "all" and not group_key:
        paged_groups = (_page(group_rows, 1, max(1, len(group_rows)))
                        if request.GET.get("flatGroups") == "1" else _page(group_rows, group_page, 10))
        payload.update(groups=[{**group, **_page(groups[group["key"]]["projects"], group_pages.get(group["key"], 1), size)}
                               for group in paged_groups["items"]],
                       groupPage=paged_groups["page"], groupTotal=len(group_rows),
                       groupTotalPages=paged_groups["totalPages"])
        payload["items"] = []
    else:
        payload["groups"] = []
    return JsonResponse(payload)


def _csv(projects, profile=None):
    output = io.StringIO(newline="")
    output.write("\ufeff")
    writer = csv.writer(output)
    desktop = profile == "presales-desktop-v2"
    headers = ["项目名称", "客户名称", "项目类型", "当前节点", "CRM阶段", "启动时间", "销售负责人",
                     "设计负责人", "方案负责人", "金额（万元）", "已完成任务", "任务总数",
                     "项目等级", "紧急程度", "项目总面积（㎡）", "设计面积（㎡）", "项目销售内容", "项目预计交付时间"]
    if desktop:
        headers = headers[:-2] + ["启动时间止"]
    writer.writerow(headers)
    def cell(value):
        value = str(value or "")
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value
    for row in projects:
        amount = str(Decimal(row["amount"]) / 10000) if row["amount"] is not None else ""
        values = [cell(row["name"]), cell(row["customer"]), cell("、".join(row["natures"])),
                         cell(row["latestStage"]), cell(row["crmStage"]), row["startedAt"] or "未记录", cell(row["ownerName"]),
                         cell("、".join(p["name"] for p in row["designOwners"])),
                         cell("、".join(p["name"] for p in row["solutionOwners"])), amount,
                         row["completedTaskCount"], row["taskCount"], cell(project_level_label(row) if desktop else row["projectLevel"]),
                         cell(row["urgency"]), row["totalArea"], row["designArea"], cell(row["crmSalesContent"]),
                         cell(row["crmProjectTime"])]
        writer.writerow(values[:-2] + [values[-1]] if desktop else values)
    response = HttpResponse(output.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="presales-projects.csv"'
    if desktop:
        response["X-Presales-Export-Profile"] = "presales-desktop-v2"
    return response
