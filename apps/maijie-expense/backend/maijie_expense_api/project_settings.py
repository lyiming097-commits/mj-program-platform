"""Expense-owned engineering projects, converted from caller-visible CRM records."""
import copy
import hashlib
import json
import uuid
from concurrent.futures import ThreadPoolExecutor

from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from .access import has_module_access, is_admin, user_id
from .crm_projects import CrmProjectError, get_crm_project
from .models import ExpenseConfiguration
from .org_client import AuthOrgClientError, get_auth_organization_snapshot

CONFIG_KEY = "engineering-projects"
MAX_BATCH = 50


def project_state():
    state = ExpenseConfiguration.objects.filter(key=CONFIG_KEY).first()
    return state, copy.deepcopy((state.data or {}).get("items", [])) if state else []


def engineering_projects(*, include_deleted=False):
    return {row["id"]: row for row in project_state()[1] if include_deleted or not row.get("deletedAt")}


def project_bearers(project):
    if isinstance(project.get("bearers"), list):
        return copy.deepcopy(project["bearers"])
    return [{"id": project["bearerId"], "name": project.get("bearerName", "")}] if project.get("bearerId") else []


def item_project_bearers(item, catalog=None):
    """Keep saved identities; resolve pre-configuration lines without a data rewrite."""
    if item.expense_attribution != "project" or not item.crm_project_id:
        return []
    stored = (getattr(item, "recognition_data", None) or {}).get("projectBearers")
    if isinstance(stored, list) and stored:
        return copy.deepcopy(stored)
    catalog = engineering_projects(include_deleted=True) if catalog is None else catalog
    return project_bearers(catalog.get(item.crm_project_id, {}))


def _response(state, items, org_revision):
    return JsonResponse({"ok": True, "projectSettingsVersion": 1, "projectBearerVersion": 1, "projectDeleteVersion": 1,
        "items": [{**row, "bearers": project_bearers(row)} for row in items if not row.get("deletedAt")],
        "revision": state.revision if state else 0, "orgRevision": org_revision})


def _text(value, label, limit=255):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f"{label}不能为空，且不能超过 {limit} 个字符")
    return value.strip()


def _person(value, people, label, previous=None):
    identifier = _text(value, label, 64)
    person = people.get(identifier)
    # Editing other metadata must not require replacing an historical employee.
    if previous and identifier == previous[0] and person is None:
        return previous
    if person is None:
        raise ValueError(f"请从当前员工目录中选择{label}")
    return identifier, _text(person.get("name"), label, 128)


def _metadata(row, people, old=None):
    if not isinstance(row, dict):
        raise ValueError("工程项目数据格式无效")
    name = _text(row.get("name"), "项目名称")
    year = row.get("year")
    if type(year) is not int or not 1900 <= year <= 9999:
        raise ValueError("年份须为 1900 至 9999 的整数")
    previous = {person["id"]: person["name"] for person in project_bearers(old or {})}
    ids = row.get("bearerIds")
    if "bearerIds" not in row:
        # An old editor changing other metadata must not truncate a multi-person assignment.
        ids = list(previous) if old and row.get("bearerId") == old.get("bearerId") else [row.get("bearerId")]
    if not isinstance(ids, list) or not 1 <= len(ids) <= 100:
        raise ValueError("请选择 1 至 100 位费用承担人")
    bearers, seen = [], set()
    for value in ids:
        identifier = _text(value, "费用承担人", 64)
        if identifier in seen:
            raise ValueError("费用承担人不能重复选择")
        seen.add(identifier)
        uid, person_name = _person(identifier, people, "费用承担人",
            (identifier, previous[identifier]) if identifier in previous else None)
        bearers.append({"id": uid, "name": person_name})
    result = {"name": name, "year": year, "bearers": bearers,
        "bearerId": bearers[0]["id"], "bearerName": "、".join(person["name"] for person in bearers)}
    if old:
        converter_id, converter_name = _person(row.get("converterId"), people, "转换人员",
            (old["converterId"], old["converterName"]))
        raw = row.get("convertedAt")
        try:
            converted_at = parse_datetime(raw) if isinstance(raw, str) and len(raw) <= 40 else None
        except ValueError:
            converted_at = None
        if converted_at is None or timezone.is_naive(converted_at):
            raise ValueError("请填写包含时区的有效转换时间")
        result.update(converterId=converter_id, converterName=converter_name, convertedAt=converted_at.isoformat())
    return result


def _audit_identity(request):
    return {"userId": user_id(request), "userName": str(getattr(request, "auth_user_name", "") or user_id(request)),
        "actorId": str(getattr(request, "auth_actor_user_id", "") or user_id(request)),
        "actorName": str(getattr(request, "auth_actor_name", "") or getattr(request, "auth_user_name", "") or user_id(request))}


@csrf_exempt
@require_http_methods(["GET", "POST"])
def project_settings(request):
    from .views import _error, _json_body
    try:
        if not user_id(request) or not is_admin(request):
            return _error("只有报销管理员可以管理项目", status=403, code="SYSTEM_ADMIN_REQUIRED")
        _, employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    state, items = project_state()
    if request.method == "GET":
        return _response(state, items, org_revision)
    payload = _json_body(request)
    if (not payload or payload.get("action") not in ("convert", "update", "delete")
            or any(type(payload.get(key)) is not int or payload[key] < 0 for key in ("revision", "orgRevision"))):
        return _error("项目设置格式或版本无效，请重新加载", status=400, code="INVALID_PROJECT_SETTINGS")
    try:
        operation_key = "project-audit:" + uuid.UUID(payload.get("operationKey", "")).hex
    except (ValueError, TypeError, AttributeError):
        return _error("缺少有效操作编号，请重新操作", status=400, code="INVALID_OPERATION_KEY")
    identity = _audit_identity(request)
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def replay():
        audit = ExpenseConfiguration.objects.filter(key=operation_key).first()
        if audit:
            if any(audit.data.get(key) != identity[key] for key in ("userId", "actorId")) or audit.data.get("digest") != digest:
                return _error("操作编号已被使用，请重新操作", status=409, code="PROJECT_OPERATION_CONFLICT")
            return _response(*project_state(), org_revision)
        return None

    response = replay()
    if response is not None:
        return response
    if payload["orgRevision"] != org_revision:
        return _error("组织架构已更新，请重新加载后核对，修改已保留", status=409, code="ORG_REVISION_CONFLICT")
    if payload["revision"] != (state.revision if state else 0):
        return _error("项目设置已被其他管理员修改，请重新加载后核对，修改已保留", status=409, code="PROJECT_REVISION_CONFLICT")
    people = {str(row.get("userId") or row.get("id")): row for row in employees}
    try:
        if payload["action"] == "convert":
            entries = payload.get("items")
            if payload.get("confirmed") is not True or not isinstance(entries, list) or not 1 <= len(entries) <= MAX_BATCH:
                raise ValueError(f"请二次确认要转换的项目，每次选择 1 至 {MAX_BATCH} 个")
            normalized, seen = [], set()
            for row in entries:
                metadata = _metadata(row, people)
                project_id = _text(row.get("crmProjectId"), "CRM 项目编号", 64)
                if project_id in seen:
                    raise ValueError("同一 CRM 项目不能重复转换")
                seen.add(project_id)
                normalized.append({"id": project_id, "crmProjectId": project_id, **metadata})
            if seen & {row["id"] for row in items if not row.get("deletedAt")}:
                raise ValueError("所选 CRM 项目已转换，请刷新后重新选择")
            # Bound remote work and keep it outside the database transaction.
            with ThreadPoolExecutor(max_workers=6) as pool:
                sources = list(pool.map(lambda row: get_crm_project(request, row["id"]), normalized))
            now = timezone.now().isoformat()
            for row, source in zip(normalized, sources):
                row.update(crmProjectName=source["name"], converterId=identity["userId"],
                    converterName=identity["userName"], convertedAt=now)
        else:
            row = payload.get("item")
            if not isinstance(row, dict):
                raise ValueError("工程项目数据格式无效")
            project_id = _text(row.get("id"), "工程项目编号", 64)
            old = next((item for item in items if item["id"] == project_id and not item.get("deletedAt")), None)
            if old is None:
                raise ValueError("工程项目不存在，请重新加载")
            if payload["action"] == "delete":
                if payload.get("confirmed") is not True:
                    raise ValueError("请确认删除工程项目")
                normalized = [{**old, "deletedAt": timezone.now().isoformat(), "deletedBy": identity["userId"]}]
            else:
                normalized = [{**old, **_metadata(row, people, old)}]
    except CrmProjectError as exc:
        return _error(str(exc), status=exc.status_code, code="CRM_PROJECT_UNAVAILABLE")
    except ValueError as exc:
        return _error(str(exc), status=400, code="INVALID_PROJECT_SETTINGS")
    with transaction.atomic():
        guard, _ = ExpenseConfiguration.objects.get_or_create(key="project-settings-lock", defaults={"data": {}})
        ExpenseConfiguration.objects.select_for_update().get(pk=guard.pk)
        response = replay()
        if response is not None:
            return response
        state, items = project_state()
        revision = state.revision if state else 0
        if payload["revision"] != revision:
            return _error("项目设置已被其他管理员修改，请重新加载后核对，修改已保留", status=409, code="PROJECT_REVISION_CONFLICT")
        before = [row for row in items if row["id"] in {entry["id"] for entry in normalized}]
        if payload["action"] == "convert":
            items = [row for row in items if row["id"] not in {entry["id"] for entry in normalized}]
            items.extend(normalized)
        else:
            items = [normalized[0] if row["id"] == normalized[0]["id"] else row for row in items]
        if len(items) > 10000:
            return _error("工程项目数量已达上限", status=400, code="PROJECT_LIMIT")
        state = state or ExpenseConfiguration(key=CONFIG_KEY)
        state.revision, state.data, state.updated_by = revision + 1, {"items": items}, identity["userId"]
        state.save()
        ExpenseConfiguration.objects.create(key=operation_key, updated_by=identity["userId"], data={
            **identity, "digest": digest, "action": payload["action"], "revision": state.revision,
            "orgRevision": org_revision, "before": before, "after": normalized, "time": timezone.now().isoformat()})
    return _response(state, items, org_revision)


@require_GET
def project_options(request):
    from .views import _error
    try:
        if not user_id(request) or not has_module_access(request):
            return _error("没有报销访问权限", status=403, code="EXPENSE_ACCESS_REQUIRED")
    except AuthOrgClientError as exc:
        return _error(str(exc), status=exc.status_code, code="AUTH_ORG_UNAVAILABLE")
    try:
        page = max(1, int(request.GET.get("page", 1)))
        size = min(100, max(1, int(request.GET.get("pageSize", 50))))
    except (ValueError, TypeError):
        return _error("分页参数无效", status=400, code="INVALID_PAGE")
    query = request.GET.get("q", "").strip().casefold()
    items = sorted(engineering_projects().values(), key=lambda row: (row["name"], row["id"]))
    items = [row for row in items if not query or query in f'{row["name"]} {row["id"]} {row["year"]}'.casefold()]
    total, start = len(items), (page - 1) * size
    return JsonResponse({"ok": True, "projectSettingsVersion": 1, "projectBearerVersion": 1,
        "total": total, "hasNext": start + size < total,
        "items": [{**{key: row[key] for key in ("id", "name", "year", "bearerName")},
            "bearers": project_bearers(row)} for row in items[start:start + size]]})
