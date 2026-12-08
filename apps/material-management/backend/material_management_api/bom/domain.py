"""BOM business rules extracted from product-archive; all storage and access are local.

Original source is retained verbatim where possible so migration preserves behavior.
Product directory/authorization is the sole remaining product-archive API dependency.
"""
import calendar, hashlib, io, json, re, zipfile
from collections import Counter
from datetime import date as date_type, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree
from xml.sax.saxutils import escape as xml_escape
from django.core.exceptions import RequestDataTooBig
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.db.models.functions import Upper
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from ..org_client import AuthOrgClientError, get_auth_organization_snapshot
from .support import refresh_product_references
from .models import (BASE_BOM_WORKSHOP_PROCESS_OPTIONS, ProductArchiveBaseBomMaterial, ProductArchiveBomGroup, ProductArchiveBomPermission, ProductArchiveProduct, ProductArchiveProductBomCombination, ProductArchiveProductBomCombinationItem, ProductArchiveStandardBom, ProductArchiveStandardBomNode)
from .support import (bom_writes_active, advance_configuration_revision, archive_item_history_name, automatic_bom_administrator_scopes, configuration_revision_value, filter_product_queryset_by_managed_domains, history_to_dict, lock_configuration_revision, permission_scopes_match_subject, product_detail_to_dict, product_directory_to_dict, product_field_permissions_for_item, product_kingdee_code, record_archive_history, request_can_maintain_bom, request_can_view_bom, request_is_product_archive_admin, request_product_archive_subject, request_user_id, require_product_archive_permission_admin, require_product_managed_domain_access)


PRODUCT_MANAGED_DOMAIN_SCOPE_KEY = "managedDomains"


LEGACY_PRODUCT_MANAGED_DOMAIN_SCOPE_KEY = "managedCategories"


PRODUCT_BOM_GROUP_CONFIGURATION_KEY = "bom-groups"


PRODUCT_BOM_PERMISSION_CONFIGURATION_KEY = "base-bom-maintenance"


def json_response(data, status=200):
    return JsonResponse(data, status=status, safe=False, json_dumps_params={"ensure_ascii": False})


def parse_body(request):
    try:
        body = request.body
    except RequestDataTooBig:
        setattr(request, "_product_archive_body_too_large", True)
        return None
    if not body:
        return {}
    try:
        parsed = json.loads(
            body.decode("utf-8"),
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError(f"非法数值：{value}")),
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def bad_request(message, status=400):
    return json_response({"ok": False, "message": message, "error": message}, status=status)


def method_not_allowed():
    return json_response({"ok": False, "error": "请求方法不支持"}, status=405)


def text(value):
    return str(value or "").strip()


def product_id_text(value):
    """Return a product database PK as canonical decimal text.

    Product relationship lists are kept as text while they are being
    normalized in Python, but every value is validated against the integer
    primary key before it reaches a query or is persisted.
    """
    if value is None or isinstance(value, bool):
        return ""
    raw = text(value)
    if not raw:
        return ""
    try:
        parsed = int(raw)
    except (TypeError, ValueError):
        return ""
    return str(parsed) if parsed > 0 else ""


def product_id_int(value, *, required=False):
    normalized = product_id_text(value)
    if not normalized:
        if required:
            raise ValueError("产品ID必须是正整数")
        return None
    return int(normalized)


def product_id_items(values):
    if isinstance(values, dict):
        return list(values.keys())
    if isinstance(values, (str, bytes)) or values is None:
        return []
    if isinstance(values, (list, tuple, set, frozenset)):
        return list(values)
    try:
        return list(values)
    except TypeError:
        return []


def product_id_ints(values):
    result = []
    seen = set()
    for value in product_id_items(values):
        normalized = product_id_text(value)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(int(normalized))
    return result


def bounded_text(value, max_length, label, *, required=False):
    value_text = text(value)
    if required and not value_text:
        raise ValueError(f"{label}必填")
    if len(value_text) > max_length:
        raise ValueError(f"{label}不能超过{max_length}个字符")
    return value_text


def normalize_decimal_quantity(value, label="数量"):
    raw = text(value)
    if not raw:
        raw = "1"
    try:
        quantity = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not quantity.is_finite():
        raise ValueError(f"{label}必须是有效数字")
    if quantity <= 0:
        raise ValueError(f"{label}必须大于0")
    if quantity > Decimal("99999999"):
        raise ValueError(f"{label}不能超过99999999")
    if quantity.as_tuple().exponent < -4:
        raise ValueError(f"{label}最多保留4位小数")
    return quantity.quantize(Decimal("0.0001"))


def decimal_quantity_to_text(value):
    if value is None:
        return "1"
    try:
        normalized = Decimal(value).normalize()
    except (InvalidOperation, ValueError):
        return text(value) or "1"
    result = format(normalized, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def bounded_sort_order(value, default, label):
    raw_value = default if value is None or value == "" else value
    if isinstance(raw_value, bool):
        raise ValueError(f"{label}必须是0到2147483647之间的整数")
    if isinstance(raw_value, int):
        result = raw_value
    elif isinstance(raw_value, str) and re.fullmatch(r"[+-]?\d+", raw_value.strip()):
        result = int(raw_value.strip())
    else:
        raise ValueError(f"{label}必须是0到2147483647之间的整数")
    if result < 0 or result > 2147483647:
        raise ValueError(f"{label}必须是0到2147483647之间的整数")
    return result


def item_revision(item):
    updated_at = getattr(item, "updated_at", None)
    return updated_at.isoformat() if updated_at else ""


def revision_conflict_response(payload, item):
    expected = text((payload or {}).get("revision"))
    if not expected:
        return bad_request("缺少数据修订号，请刷新后重试", status=409)
    if expected != item_revision(item):
        return bad_request("数据已被其他用户更新，请刷新后重试", status=409)
    return None


def required_revision_conflict_response(payload, item):
    return revision_conflict_response(payload, item)


def list_value(value):
    return value if isinstance(value, list) else []


def truthy_query_param(value):
    return text(value).lower() in {"1", "true", "yes", "y", "on"}


def truthy_value(value):
    if isinstance(value, bool):
        return value
    return text(value).lower() in {"1", "true", "yes", "y", "on"}


def normalize_permission_scopes(value):
    raw = value if isinstance(value, dict) else {}

    def normalize_items(items, id_keys):
        result = []
        seen = set()
        for item in list_value(items):
            include_sub_departments = False
            if isinstance(item, dict):
                item_id = ""
                for key in id_keys:
                    item_id = text(item.get(key))
                    if item_id:
                        break
                item_name = text(item.get("name") or item.get("label"))
                include_sub_departments = truthy_value(
                    item.get("includeSubDepartments")
                    or item.get("include_sub_departments")
                    or item.get("includeChildren")
                    or item.get("include_children")
                )
            else:
                item_id = text(item)
                item_name = ""
            if not item_id or item_id in seen:
                continue
            seen.add(item_id)
            payload = {"id": item_id, "name": item_name}
            if include_sub_departments and "deptId" in id_keys:
                payload["includeSubDepartments"] = True
            result.append(payload)
        return result

    return {
        "departments": normalize_items(raw.get("departments"), ("id", "deptId", "targetId")),
        "employees": normalize_items(raw.get("employees"), ("id", "userId", "targetId")),
        PRODUCT_MANAGED_DOMAIN_SCOPE_KEY: normalize_items(
            raw.get(PRODUCT_MANAGED_DOMAIN_SCOPE_KEY) or raw.get(LEGACY_PRODUCT_MANAGED_DOMAIN_SCOPE_KEY),
            ("id", "domainId", "categoryId", "targetId"),
        ),
    }


def normalize_bom_group_scopes(value):
    scopes = normalize_permission_scopes(value)
    return {
        "departments": scopes["departments"],
        "employees": scopes["employees"],
    }


def normalize_bom_permission_scopes(value):
    raw = value if isinstance(value, dict) else {}
    scopes = normalize_bom_group_scopes(raw)
    excluded = normalize_permission_scopes({"employees": raw.get("excludedEmployees")})
    return {
        **scopes,
        "excludedEmployees": excluded["employees"],
    }


def bom_group_to_dict(group, *, include_scopes=True):
    data = {
        "id": str(group.id),
        "name": group.name,
        "sortOrder": group.sort_order,
        "createdBy": group.created_by,
        "updatedBy": group.updated_by,
        "updatedAt": group.updated_at.isoformat(),
    }
    if include_scopes:
        data["scopes"] = normalize_bom_group_scopes(group.scopes)
    else:
        data["scopes"] = {"departments": [], "employees": []}
    return data


def list_bom_groups():
    return [bom_group_to_dict(item) for item in ProductArchiveBomGroup.objects.all()]


def bom_group_matches_subject(group, subject, request=None):
    scopes = normalize_bom_group_scopes(group.scopes)
    return permission_scopes_match_subject(scopes, subject, request)


def accessible_bom_groups_for_request(request):
    cache_attribute = "_product_archive_accessible_bom_groups"
    cached = getattr(request, cache_attribute, None)
    if isinstance(cached, list):
        return cached
    groups = list(ProductArchiveBomGroup.objects.all())
    if request_is_product_archive_admin(request):
        setattr(request, cache_attribute, groups)
        return groups
    subject = request_product_archive_subject(request, include_departments=True)
    result = [
        group
        for group in groups
        if bom_group_matches_subject(group, subject, request)
    ]
    setattr(request, cache_attribute, result)
    return result


def bom_group_settings_payload(request):
    can_manage = request_is_product_archive_admin(request)
    groups = list_bom_groups() if can_manage else [
        bom_group_to_dict(item, include_scopes=False)
        for item in accessible_bom_groups_for_request(request)
    ]
    return {
        "revision": configuration_revision_value(PRODUCT_BOM_GROUP_CONFIGURATION_KEY),
        "groups": groups,
        "canManage": can_manage,
    }


def bom_permission_record(*, lock=False):
    queryset = ProductArchiveBomPermission.objects
    if lock:
        queryset = queryset.select_for_update()
    record, _created = queryset.get_or_create(
        key="default",
        defaults={
            "administrator_scopes": normalize_bom_permission_scopes({}),
            "viewer_scopes": normalize_bom_permission_scopes({}),
        },
    )
    return record


def bom_permission_settings_payload(request):
    can_manage = request_is_product_archive_admin(request)
    record = ProductArchiveBomPermission.objects.filter(key="default").first()
    administrator_scopes = (
        normalize_bom_permission_scopes(record.administrator_scopes)
        if can_manage and record is not None
        else normalize_bom_permission_scopes({})
    )
    viewer_scopes = (
        normalize_bom_permission_scopes(record.viewer_scopes)
        if can_manage and record is not None
        else normalize_bom_permission_scopes({})
    )
    return {
        "revision": configuration_revision_value(PRODUCT_BOM_PERMISSION_CONFIGURATION_KEY),
        "permissions": [
            {"key": "administrator", "name": "管理员", "scopes": administrator_scopes},
            {"key": "viewer", "name": "普通人员", "scopes": viewer_scopes},
        ],
        "automaticAdministratorScopes": automatic_bom_administrator_scopes() if can_manage else normalize_bom_group_scopes({}),
        "canManage": can_manage,
        "canMaintain": request_can_maintain_bom(request),
        "canView": request_can_view_bom(request),
        "updatedBy": record.updated_by if record is not None else "",
        "updatedAt": record.updated_at.isoformat() if record is not None else "",
    }


def validate_bom_group_scope_shape(group, *, label="BOM分组"):
    scopes = group.get("scopes")
    if scopes is None:
        scopes = group.get("sources")
    if scopes is None:
        return {}
    if not isinstance(scopes, dict):
        raise ValueError(f"{label}来源必须是对象")
    if scopes.get("roles"):
        raise ValueError(f"{label}不支持角色来源")
    for scope_key in ("departments", "employees"):
        if scope_key not in scopes:
            continue
        items = scopes.get(scope_key)
        if not isinstance(items, list):
            raise ValueError(f"{scope_key} 必须是数组")
        if len(items) > 200:
            raise ValueError(f"单个{label}来源不能超过200项")
        if any(not isinstance(item, dict) for item in items):
            raise ValueError(f"{scope_key} 数组中的每一项都必须是对象")
        id_keys = {
            "departments": ("id", "deptId", "targetId"),
            "employees": ("id", "userId", "targetId"),
        }[scope_key]
        scope_ids = []
        for item in items:
            item_id = next((text(item.get(key)) for key in id_keys if text(item.get(key))), "")
            if not item_id:
                raise ValueError(f"{scope_key} 中存在缺少编号的项目")
            scope_ids.append(item_id)
        if len(scope_ids) != len(set(scope_ids)):
            raise ValueError(f"{scope_key} 中存在重复项目")
    return scopes


def validate_bom_permission_scope_shape(scopes, *, label):
    if not isinstance(scopes, dict):
        raise ValueError(f"{label}人员配置必须是对象")
    validate_bom_group_scope_shape({"scopes": scopes}, label=label)
    excluded = scopes.get("excludedEmployees") or []
    if not isinstance(excluded, list):
        raise ValueError("excludedEmployees 必须是数组")
    if len(excluded) > 200:
        raise ValueError(f"单个{label}排除人员不能超过200项")
    excluded_ids = []
    for item in excluded:
        if not isinstance(item, dict):
            raise ValueError("excludedEmployees 数组中的每一项都必须是对象")
        item_id = text(item.get("id") or item.get("userId") or item.get("targetId"))
        if not item_id:
            raise ValueError("excludedEmployees 中存在缺少编号的项目")
        excluded_ids.append(item_id)
    if len(excluded_ids) != len(set(excluded_ids)):
        raise ValueError("excludedEmployees 中存在重复项目")
    employee_ids = {
        text(item.get("id") or item.get("userId") or item.get("targetId"))
        for item in scopes.get("employees") or []
    }
    if employee_ids.intersection(excluded_ids):
        raise ValueError(f"{label}中同一人员不能同时直接添加和排除")
    return scopes


def normalize_bom_group_payload_groups(groups):
    if len(groups) > 100:
        raise ValueError("BOM部门数量不能超过100个")
    normalized = []
    names = []
    for index, group in enumerate(groups):
        if not isinstance(group, dict):
            raise ValueError("groups 数组中的每一项都必须是对象")
        name = bounded_text(
            text(group.get("name")) or f"BOM部门{index + 1}",
            128,
            "BOM部门名称",
            required=True,
        )
        names.append(name.casefold())
        scopes = normalize_bom_group_scopes(validate_bom_group_scope_shape(group))
        raw_id = text(group.get("id"))
        group_id = None
        if raw_id and not raw_id.startswith("LOCAL-BOM-GROUP-"):
            if not raw_id.isdigit() or int(raw_id) <= 0:
                raise ValueError("BOM分组编号无效")
            group_id = int(raw_id)
        if group_id and any(row["id"] == group_id for row in normalized):
            raise ValueError("BOM分组编号不能重复")
        normalized.append({
            "id": group_id,
            "name": name,
            "scopes": scopes,
            "sortOrder": bounded_sort_order(group.get("sortOrder"), index, "BOM部门排序值"),
        })
    if len(names) != len(set(names)):
        raise ValueError("BOM部门名称不能重复")
    return normalized


def normalize_bom_permission_payload(payload):
    permissions = payload.get("permissions")
    if not isinstance(permissions, list):
        raise ValueError("BOM权限保存必须包含完整的 permissions 数组")
    definitions = {
        "administrator": "BOM管理员权限",
        "viewer": "BOM普通人员权限",
    }
    normalized = {}
    for permission in permissions:
        if not isinstance(permission, dict):
            raise ValueError("permissions 数组中的每一项都必须是对象")
        key = text(permission.get("key"))
        if key not in definitions:
            raise ValueError("BOM权限类型无效")
        if key in normalized:
            raise ValueError("BOM权限类型不能重复")
        scopes = permission.get("scopes")
        if scopes is None:
            scopes = {}
        normalized[key] = normalize_bom_permission_scopes(
            validate_bom_permission_scope_shape(scopes, label=definitions[key])
        )
    if set(normalized) != set(definitions):
        raise ValueError("BOM权限必须同时包含管理员和普通人员")
    return normalized


def archive_history_summary(title, lines=None):
    clean_lines = [text(line) for line in (lines or []) if text(line)]
    return "\n".join([text(title), *clean_lines]) if clean_lines else text(title)


def archive_history_display(value):
    if value is None:
        return "-"
    if isinstance(value, list):
        parts = [archive_history_display(item) for item in value]
        return "、".join(part for part in parts if part and part != "-") or "-"
    if isinstance(value, dict):
        parts = [text(value.get(key)) for key in ("name", "id", "type", "tag", "label") if text(value.get(key))]
        return " / ".join(parts) or (json.dumps(value, ensure_ascii=False, sort_keys=True) if value else "-")
    value_text = text(value)
    return value_text or "-"


def archive_history_detail_line(label, value):
    return f"【{label}】{archive_history_display(value)}"


@csrf_exempt
def bom_permissions(request):
    if request.method == "GET":
        return json_response({"ok": True, **bom_permission_settings_payload(request)})
    if request.method not in {"POST", "PUT"}:
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        if getattr(request, "_product_archive_body_too_large", False):
            return bad_request("本次保存内容过大，请刷新后重试")
        return bad_request("请求数据格式错误")
    try:
        permissions = normalize_bom_permission_payload(payload)
        has_auth_scopes = any(
            scopes[scope_key]
            for scopes in permissions.values()
            for scope_key in ("departments", "employees", "excludedEmployees")
        )
        current_org_revision = None
        if has_auth_scopes:
            supplied_org_revision = payload.get("orgRevision")
            if supplied_org_revision in (None, ""):
                return bad_request("缺少 Auth 组织架构版本，请重新打开BOM权限")
            try:
                expected_org_revision = int(supplied_org_revision)
            except (TypeError, ValueError):
                raise ValueError("orgRevision 必须是整数")
            department_rows, employees, current_org_revision = get_auth_organization_snapshot()
            if expected_org_revision != current_org_revision:
                return bad_request("Auth 组织架构已更新，请重新打开BOM权限", status=409)
            department_ids = {
                text(item.get("deptId") or item.get("id"))
                for item in department_rows
                if isinstance(item, dict)
            }
            employee_ids = {
                text(item.get("userId") or item.get("id"))
                for item in employees
                if isinstance(item, dict)
            }
            if any(
                item["id"] not in department_ids
                for scopes in permissions.values()
                for item in scopes["departments"]
            ):
                return bad_request("BOM权限中包含已不存在的部门，请重新选择", status=409)
            if any(
                item["id"] not in employee_ids
                for scopes in permissions.values()
                for scope_key in ("employees", "excludedEmployees")
                for item in scopes[scope_key]
            ):
                return bad_request("BOM权限中包含已不存在的人员，请重新选择", status=409)
        actor = bounded_text(request_user_id(request), 64, "操作人编号")
        with transaction.atomic():
            configuration_state, conflict = lock_configuration_revision(
                payload,
                PRODUCT_BOM_PERMISSION_CONFIGURATION_KEY,
            )
            if conflict is not None:
                return conflict
            record = bom_permission_record(lock=True)
            record.administrator_scopes = permissions["administrator"]
            record.viewer_scopes = permissions["viewer"]
            record.updated_by = actor
            record.save(update_fields=["administrator_scopes", "viewer_scopes", "updated_by", "updated_at"])
            advance_configuration_revision(configuration_state)
    except AuthOrgClientError as exc:
        return json_response({
            "ok": False,
            "error": str(exc),
            "message": "Auth 组织架构暂时不可用，请稍后重试",
        }, status=exc.status_code)
    except (TypeError, ValueError) as exc:
        return bad_request(str(exc))
    response_payload = bom_permission_settings_payload(request)
    if current_org_revision is not None:
        response_payload["orgRevision"] = current_org_revision
    return json_response({"ok": True, **response_payload})


@csrf_exempt
def bom_groups(request):
    if request.method == "GET":
        return json_response({"ok": True, **bom_group_settings_payload(request)})
    if request.method not in {"POST", "PUT"}:
        return method_not_allowed()
    denied = require_product_archive_permission_admin(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        if getattr(request, "_product_archive_body_too_large", False):
            return bad_request("本次保存内容过大，请刷新后重试")
        return bad_request("请求数据格式错误")
    if not isinstance(payload.get("groups"), list):
        return bad_request("BOM分组保存必须包含完整的 groups 数组")
    try:
        groups = normalize_bom_group_payload_groups(payload["groups"])
        has_auth_scopes = any(
            group["scopes"][scope_key]
            for group in groups
            for scope_key in ("departments", "employees")
        )
        current_org_revision = None
        if has_auth_scopes:
            supplied_org_revision = payload.get("orgRevision")
            if supplied_org_revision in (None, ""):
                return bad_request("缺少 Auth 组织架构版本，请重新打开BOM分组设置")
            try:
                expected_org_revision = int(supplied_org_revision)
            except (TypeError, ValueError):
                raise ValueError("orgRevision 必须是整数")
            department_rows, employees, current_org_revision = get_auth_organization_snapshot()
            if expected_org_revision != current_org_revision:
                return bad_request("Auth 组织架构已更新，请重新打开BOM分组设置", status=409)
            department_ids = {
                text(item.get("deptId") or item.get("id"))
                for item in department_rows
                if isinstance(item, dict)
            }
            employee_ids = {
                text(item.get("userId") or item.get("id"))
                for item in employees
                if isinstance(item, dict)
            }
            for group in groups:
                if any(item["id"] not in department_ids for item in group["scopes"]["departments"]):
                    return bad_request("BOM分组中包含已不存在的部门，请重新选择", status=409)
                if any(item["id"] not in employee_ids for item in group["scopes"]["employees"]):
                    return bad_request("BOM分组中包含已不存在的人员，请重新选择", status=409)
        actor = bounded_text(request_user_id(request), 64, "操作人编号")
        with transaction.atomic():
            configuration_state, conflict = lock_configuration_revision(
                payload,
                PRODUCT_BOM_GROUP_CONFIGURATION_KEY,
            )
            if conflict is not None:
                return conflict
            existing = {row.pk: row for row in ProductArchiveBomGroup.objects.select_for_update()}
            retained = {row["id"] for row in groups if row["id"]}
            if retained - existing.keys():
                return bad_request("BOM分组已变更，请刷新后重试", status=409)
            removed = existing.keys() - retained
            if ProductArchiveProductBomCombination.objects.filter(bom_group_id__in=removed).exists():
                return bad_request("BOM分组仍有关联物料组合，不能删除", status=409)
            ProductArchiveBomGroup.objects.filter(pk__in=removed).delete()
            for group in groups:
                item = existing.get(group["id"]) or ProductArchiveBomGroup(created_by=actor)
                item.name = group["name"]
                item.scopes = group["scopes"]
                item.sort_order = group["sortOrder"]
                item.updated_by = actor
                item.save()
            advance_configuration_revision(configuration_state)
    except AuthOrgClientError as exc:
        return json_response({
            "ok": False,
            "error": str(exc),
            "message": "Auth 组织架构暂时不可用，请稍后重试",
        }, status=exc.status_code)
    except (TypeError, ValueError) as exc:
        return bad_request(str(exc))
    response_payload = bom_group_settings_payload(request)
    if current_org_revision is not None:
        response_payload["orgRevision"] = current_org_revision
    return json_response({"ok": True, **response_payload})


BASE_BOM_MATERIAL_CATEGORY_OPTIONS = ("组件", "零件", "原材料")


BASE_BOM_SUPPLY_TYPE_OPTIONS = ("自制", "外购", "委外")


BASE_BOM_STATUS_OPTIONS = ("启用", "废弃")


BASE_BOM_GROSS_WEIGHT_RATIO = Decimal("1.3")


BASE_BOM_WEIGHT_QUANTUM = Decimal("0.000001")


BASE_BOM_GROSS_WEIGHT_MAX = Decimal("999999999999")


BOM_CONFIRMATION_VALID_MONTHS = 6


BOM_CONFIRMATION_SPECS = (
    {
        "prefix": "drawing",
        "label": "图纸确认",
        "confirmed_field": "drawing_confirmed",
        "confirmed_at_field": "drawing_confirmed_at",
        "confirmed_by_field": "drawing_confirmed_by",
        "confirmed_by_name_field": "drawing_confirmed_by_name",
    },
    {
        "prefix": "workshopSample",
        "label": "车间打样确认",
        "confirmed_field": "workshop_sample_confirmed",
        "confirmed_at_field": "workshop_sample_confirmed_at",
        "confirmed_by_field": "workshop_sample_confirmed_by",
        "confirmed_by_name_field": "workshop_sample_confirmed_by_name",
    },
)


def add_calendar_months(value, months):
    """Add calendar months while keeping the date valid at month end."""
    if value is None:
        return None
    month_index = value.month - 1 + int(months)
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def bom_confirmation_expiration(confirmed_at):
    if confirmed_at is None:
        return None
    if timezone.is_naive(confirmed_at):
        confirmed_at = timezone.make_aware(confirmed_at, timezone.get_current_timezone())
    return add_calendar_months(confirmed_at, BOM_CONFIRMATION_VALID_MONTHS)


def normalize_bom_confirmation_flag(value, label):
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in {0, 1}:
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "y", "on"}:
            return True
        if normalized in {"0", "false", "no", "n", "off"}:
            return False
    raise ValueError(f"{label}必须是布尔值")


def normalize_bom_confirmation_request(payload, *, partial=True):
    result = {}
    payload = payload or {}
    for spec in BOM_CONFIRMATION_SPECS:
        key = f"{spec['prefix']}Confirmed"
        if partial and key not in payload:
            continue
        if not partial and key not in payload:
            result[spec["prefix"]] = False
            continue
        result[spec["prefix"]] = normalize_bom_confirmation_flag(payload.get(key), spec["label"])
    return result


def expire_bom_confirmations(item, now=None):
    """Lazily persist expired flags without changing the material revision."""
    if item is None:
        return set()
    now = now or timezone.now()
    if timezone.is_naive(now):
        now = timezone.make_aware(now, timezone.get_current_timezone())
    expired = set()
    updates = {}
    for spec in BOM_CONFIRMATION_SPECS:
        confirmed_at = getattr(item, spec["confirmed_at_field"], None)
        if timezone.is_naive(confirmed_at) if confirmed_at is not None else False:
            confirmed_at = timezone.make_aware(confirmed_at, timezone.get_current_timezone())
        expires_at = bom_confirmation_expiration(confirmed_at)
        if not bool(getattr(item, spec["confirmed_field"], False)):
            continue
        if confirmed_at is not None and expires_at is not None and now >= expires_at:
            expired.add(spec["prefix"])
            updates[spec["confirmed_field"]] = False
        elif confirmed_at is None:
            updates[spec["confirmed_field"]] = False
    if updates and getattr(item, "pk", None):
        for field, value in updates.items():
            if bom_writes_active():
                spec = next(spec for spec in BOM_CONFIRMATION_SPECS if spec['confirmed_field'] == field)
                ProductArchiveBaseBomMaterial.objects.filter(pk=item.pk, **{
                    field: True, spec['confirmed_at_field']: getattr(item, spec['confirmed_at_field']),
                }).update(**{field: value})
            setattr(item, field, value)
    return expired


def bom_confirmation_payload(item, now=None):
    now = now or timezone.now()
    if timezone.is_naive(now):
        now = timezone.make_aware(now, timezone.get_current_timezone())
    expire_bom_confirmations(item, now)
    data = {"bomConfirmationValidityMonths": BOM_CONFIRMATION_VALID_MONTHS}
    for spec in BOM_CONFIRMATION_SPECS:
        confirmed_at = getattr(item, spec["confirmed_at_field"], None)
        if timezone.is_naive(confirmed_at) if confirmed_at is not None else False:
            confirmed_at = timezone.make_aware(confirmed_at, timezone.get_current_timezone())
        expires_at = bom_confirmation_expiration(confirmed_at)
        expired = bool(confirmed_at and expires_at and now >= expires_at)
        confirmed = bool(getattr(item, spec["confirmed_field"], False)) and not expired and confirmed_at is not None
        status = "已确认" if confirmed else ("已过期" if expired else "未确认")
        prefix = spec["prefix"]
        data.update({
            f"{prefix}Confirmed": confirmed,
            f"{prefix}ConfirmedAt": timezone.localtime(confirmed_at).isoformat() if confirmed_at else "",
            f"{prefix}ConfirmationExpiresAt": timezone.localtime(expires_at).isoformat() if expires_at else "",
            f"{prefix}ConfirmationStatus": status,
            f"{prefix}ConfirmedBy": text(getattr(item, spec["confirmed_by_name_field"], "") or getattr(item, spec["confirmed_by_field"], "")),
            f"{prefix}ConfirmedById": text(getattr(item, spec["confirmed_by_field"], "")),
            f"{prefix}ConfirmationExpired": expired,
        })
    return data


def apply_bom_confirmation_request(item, payload, user_id, user_name, now=None, *, partial=True):
    requested = normalize_bom_confirmation_request(payload, partial=partial)
    if not requested:
        return []
    now = now or timezone.now()
    if timezone.is_naive(now):
        now = timezone.make_aware(now, timezone.get_current_timezone())
    changed_fields = []
    for spec in BOM_CONFIRMATION_SPECS:
        prefix = spec["prefix"]
        if prefix not in requested:
            continue
        confirmed = requested[prefix]
        if confirmed:
            current_at = getattr(item, spec["confirmed_at_field"], None)
            current_expires_at = bom_confirmation_expiration(current_at)
            current_is_valid = bool(getattr(item, spec["confirmed_field"], False)) and bool(
                current_at and current_expires_at and now < current_expires_at
            )
            desired = {
                spec["confirmed_field"]: True,
                spec["confirmed_at_field"]: current_at if current_is_valid else now,
                spec["confirmed_by_field"]: getattr(item, spec["confirmed_by_field"], "") if current_is_valid else user_id,
                spec["confirmed_by_name_field"]: getattr(item, spec["confirmed_by_name_field"], "") if current_is_valid else user_name,
            }
        else:
            desired = {
                spec["confirmed_field"]: False,
                spec["confirmed_at_field"]: None,
                spec["confirmed_by_field"]: "",
                spec["confirmed_by_name_field"]: "",
            }
        for field, value in desired.items():
            if getattr(item, field) != value:
                setattr(item, field, value)
                changed_fields.append(field)
    return changed_fields


def optional_decimal_to_text(value):
    if value is None:
        return ""
    try:
        normalized = Decimal(value).normalize()
    except (InvalidOperation, ValueError):
        return text(value)
    result = format(normalized, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def normalize_base_bom_choice(value, options, label, *, required=False, default=""):
    raw = text(value)
    if not raw and default:
        raw = default
    if not raw and not required:
        return ""
    if raw not in options:
        raise ValueError(f"{label}必须是{'、'.join(options)}")
    return raw


def normalize_base_bom_workshop_processes(value, label="车间工艺"):
    if value in (None, ""):
        return []
    if isinstance(value, (list, tuple)):
        raw_values = value
    elif isinstance(value, str):
        raw_values = value.replace("->", "→").split("→")
    else:
        raise ValueError(f"{label}必须是有序列表")
    result = []
    for raw_value in raw_values:
        process = bounded_text(raw_value, 16, label)
        if not process:
            continue
        if process not in BASE_BOM_WORKSHOP_PROCESS_OPTIONS:
            raise ValueError(f"{label}必须是{'、'.join(BASE_BOM_WORKSHOP_PROCESS_OPTIONS)}")
        if process not in result:
            result.append(process)
    return result


def base_bom_workshop_process_text(value):
    return " → ".join(normalize_base_bom_workshop_processes(value))


def normalize_base_bom_decimal(value, label):
    raw = text(value)
    if not raw:
        return None
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not result.is_finite() or result < 0:
        raise ValueError(f"{label}不能小于0")
    if result > Decimal("999999999999"):
        raise ValueError(f"{label}不能超过999999999999")
    if result.as_tuple().exponent < -6:
        raise ValueError(f"{label}最多保留6位小数")
    return result.quantize(Decimal("0.000001"))


def default_base_bom_gross_weight(net_weight):
    """Return the default gross weight for a BOM material's net weight."""
    if net_weight is None or net_weight == "":
        return None
    try:
        net = Decimal(net_weight)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("净重必须是有效数字") from None
    if not net.is_finite() or net < 0:
        raise ValueError("净重不能小于0")
    gross = (net * BASE_BOM_GROSS_WEIGHT_RATIO).quantize(
        BASE_BOM_WEIGHT_QUANTUM,
        rounding=ROUND_HALF_UP,
    )
    if gross > BASE_BOM_GROSS_WEIGHT_MAX:
        raise ValueError("净重换算后的毛重不能超过999999999999")
    return gross


def base_bom_related_product_rows_to_dicts(item, request=None):
    if item is None:
        return []
    nodes = list(
        ProductArchiveStandardBomNode.objects.select_related("bom__product")
        .filter(material_id=item.pk, bom__product__deleted_at__isnull=True)
        .order_by("created_at", "id")
    )
    if not nodes:
        return []
    first_node_by_product_id = {}
    for node in nodes:
        first_node_by_product_id.setdefault(node.bom.product_id, node)
    related_nodes = list(first_node_by_product_id.values())
    allowed_product_ids = None
    if request is not None:
        product_ids = [node.bom.product_id for node in related_nodes]
        allowed_product_ids = set(
            filter_product_queryset_by_managed_domains(
                ProductArchiveProduct.objects.filter(pk__in=product_id_ints(product_ids), deleted_at__isnull=True),
                request,
            ).values_list("pk", flat=True)
        )
    permission_cache = {} if request is not None else None
    rows = []
    for index, node in enumerate(related_nodes):
        product = node.bom.product
        if allowed_product_ids is not None and product.pk not in allowed_product_ids:
            continue
        product_data = product_directory_to_dict(
            product,
            field_permissions=product_field_permissions_for_item(request, product, cache=permission_cache),
        )
        is_initial = index == 0
        product_data.update({
            "productId": product.pk,
            "standardBomId": node.bom_id,
            "boundAt": node.created_at.isoformat() if node.created_at else "",
            "relationType": "新增件" if is_initial else "借用件",
            "isInitialBomProduct": is_initial,
        })
        rows.append(product_data)
    return rows


def base_bom_material_status(item):
    return "废弃" if item.deleted_at is not None else "启用"


def base_bom_material_to_dict(item, *, include_related=False, request=None):
    data = {
        "id": item.pk,
        "materialCode": item.material_code,
        "drawingNumber": item.drawing_number or "",
        "materialName": item.material_name,
        "materialSpec": item.material_spec,
        "unit": item.unit,
        "materialCategory": item.material_category,
        "supplyType": item.supply_type,
        "subjectLevelOne": item.subject_level_one,
        "subjectLevelTwo": item.subject_level_two,
        "subjectLevelThree": item.subject_level_three,
        "materialStatus": base_bom_material_status(item),
        "workshopProcess": normalize_base_bom_workshop_processes(item.workshop_process),
        "newMaterialCode": item.new_material_code,
        "materialFullName": item.material_full_name,
        "materialShortName": item.material_short_name,
        "materialMaterial": item.material_material,
        "netWeight": optional_decimal_to_text(item.net_weight),
        "grossWeight": optional_decimal_to_text(item.gross_weight),
        "timedWorkHours": optional_decimal_to_text(item.timed_work_hours),
        "timedWorkPrice": optional_decimal_to_text(item.timed_work_price),
        "pieceWorkHours": optional_decimal_to_text(item.piece_work_hours),
        "pieceWorkPrice": optional_decimal_to_text(item.piece_work_price),
        "partCycleDays": optional_decimal_to_text(item.part_cycle_days),
        "processingTimeHours": optional_decimal_to_text(item.processing_time_hours),
        "remark": item.remark,
        "createdBy": item.created_by_name or item.created_by,
        "createdById": item.created_by,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedBy": item.updated_by_name or item.updated_by or item.created_by_name or item.created_by,
        "updatedById": item.updated_by,
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "deleted": item.deleted_at is not None,
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "revision": item_revision(item),
    }
    data.update(bom_confirmation_payload(item))
    if include_related:
        data["relatedProducts"] = base_bom_related_product_rows_to_dicts(item, request=request)
    return data


def product_bom_material_rows_to_dicts(product):
    if product is None:
        return []
    bom = ProductArchiveStandardBom.objects.filter(product_id=product.pk).first()
    if bom is None:
        return []
    rows = []
    for index, raw_row in enumerate(standard_bom_exploded_rows(bom)):
        row = dict(raw_row)
        row.update({
            "id": row["materialId"],
            "nodeId": raw_row.get("id"),
            "productId": product.pk,
            "sortOrder": index + 1,
            "revision": row.get("materialRevision", ""),
        })
        rows.append(row)
    return rows


def product_bom_combination_item_to_dict(item):
    data = base_bom_material_to_dict(item.material)
    data.update({
        "materialId": item.material_id,
        "combinationItemId": item.pk,
        "combinationItemRevision": item_revision(item),
        "quantity": decimal_quantity_to_text(item.quantity),
    })
    return data


def product_bom_available_quantities(product):
    return {
        int(row["materialId"]): Decimal(str(row["quantity"]))
        for row in product_bom_material_rows_to_dicts(product)
    }


def product_bom_combination_quantity_warnings(items, available_quantities):
    warnings = []
    for item in items:
        required_quantity = item.quantity
        material = item.material
        missing_from_product_bom = item.material_id not in available_quantities
        material_discarded = material.deleted_at is not None
        available_quantity = (
            Decimal("0")
            if missing_from_product_bom or material_discarded
            else available_quantities[item.material_id]
        )
        if required_quantity <= available_quantity:
            continue
        warnings.append({
            "materialId": material.pk,
            "materialCode": material.material_code,
            "materialName": material.material_name,
            "availableQuantity": decimal_quantity_to_text(available_quantity),
            "requiredQuantity": decimal_quantity_to_text(required_quantity),
            "shortageQuantity": decimal_quantity_to_text(required_quantity - available_quantity),
            "missingFromProductBom": missing_from_product_bom,
            "materialDiscarded": material_discarded,
        })
    return warnings


def request_can_edit_bom_combination(request, combination):
    if request is None:
        return True
    if request_is_product_archive_admin(request):
        return True
    if not combination.bom_group_id:
        return False
    accessible_ids = {
        group.pk
        for group in accessible_bom_groups_for_request(request)
    }
    return combination.bom_group_id in accessible_ids


def product_bom_combination_to_dict(combination, request=None, available_quantities=None):
    items = list(getattr(combination, "prefetched_items", None) or combination.items.select_related("material").all())
    if available_quantities is None:
        available_quantities = product_bom_available_quantities(combination.product)
    bom_group = getattr(combination, "bom_group", None)
    return {
        "id": combination.pk,
        "productId": combination.product_id,
        "bomGroupId": str(combination.bom_group_id or ""),
        "bomGroupName": bom_group.name if bom_group is not None else "",
        "name": combination.name,
        "remark": combination.remark,
        "sortOrder": combination.sort_order,
        "createdBy": combination.created_by_name or combination.created_by,
        "createdById": combination.created_by,
        "createdAt": combination.created_at.isoformat() if combination.created_at else "",
        "updatedBy": combination.updated_by_name or combination.updated_by or combination.created_by_name or combination.created_by,
        "updatedById": combination.updated_by,
        "updatedAt": combination.updated_at.isoformat() if combination.updated_at else "",
        "revision": item_revision(combination),
        "items": [product_bom_combination_item_to_dict(item) for item in items],
        "quantityWarnings": product_bom_combination_quantity_warnings(items, available_quantities),
        "canEdit": request_can_edit_bom_combination(request, combination),
    }


STANDARD_BOM_NODE_TYPE_LABELS = dict(ProductArchiveStandardBomNode.NODE_TYPE_CHOICES)


STANDARD_BOM_NODE_TYPES = set(STANDARD_BOM_NODE_TYPE_LABELS)


STANDARD_BOM_MAX_NODES = 1000


STANDARD_BOM_IMPORT_MAX_SIZE = 5 * 1024 * 1024


STANDARD_BOM_IMPORT_COLUMNS = (
    ("sourceLevel", "层次"),
    ("materialCode", "物料代码"),
    ("materialName", "物料名称"),
    ("materialSpec", "物料规格"),
    ("materialCategory", "物料分类"),
    ("supplyType", "来源类型"),
    ("unit", "单位"),
    ("quantity", "基本数量"),
    ("workshopProcess", "车间工艺"),
    ("remark", "备注"),
)


STANDARD_BOM_IMPORT_LABELS = tuple(label for _key, label in STANDARD_BOM_IMPORT_COLUMNS)


STANDARD_BOM_IMPORT_MATERIAL_TEXT_FIELDS = (
    ("new_material_code", "物料新代码（新BOM系统）", 128, True),
    ("material_full_name", "物料全称", 255, False),
    ("material_short_name", "物料简称", 255, False),
    ("material_material", "材料", 255, False),
    ("subject_level_one", "一级科目", 128, False),
    ("subject_level_two", "二级科目", 128, False),
    ("subject_level_three", "三级科目", 128, False),
)


STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS = (
    ("net_weight", "净重"),
    ("gross_weight", "毛重"),
    ("timed_work_hours", "计时工时（时）"),
    ("timed_work_price", "计时工价（元）"),
    ("piece_work_hours", "计件工时（时）"),
    ("piece_work_price", "计件工价（元）"),
    ("part_cycle_days", "零件周期（天）"),
    ("processing_time_hours", "加工时间（小时）"),
)


STANDARD_BOM_IMPORT_MATERIAL_LABELS = tuple(
    label
    for _field, label, *_rest in (
        *STANDARD_BOM_IMPORT_MATERIAL_TEXT_FIELDS,
        *STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS,
    )
)


STANDARD_BOM_IMPORT_RECOGNIZED_LABELS = (
    *STANDARD_BOM_IMPORT_LABELS,
    *STANDARD_BOM_IMPORT_MATERIAL_LABELS,
)


STANDARD_BOM_IMPORT_RECOGNIZED_LABEL_SET = set(STANDARD_BOM_IMPORT_RECOGNIZED_LABELS)


STANDARD_BOM_IMPORT_HEADER_LABEL_SET = {
    *STANDARD_BOM_IMPORT_RECOGNIZED_LABEL_SET,
    "合计数量",
    "物料名称 / 规格",
}


STANDARD_BOM_IMPORT_LABEL_ALIASES = {
    "序号": "层次",
    "本级数量": "基本数量",
    "累计数量": "合计数量",
}


STANDARD_BOM_EXPORT_LABELS = (
    "层次",
    "物料名称",
    "物料代码",
    "物料规格",
    "物料分类",
    "来源类型",
    "一级科目",
    "二级科目",
    "三级科目",
    "单位",
    "基本数量",
    "合计数量",
    "车间工艺",
    "备注",
)


STANDARD_BOM_EXPORT_COLUMN_WIDTHS = {
    "层次": 10,
    "物料名称": 34,
    "物料代码": 22,
    "物料规格": 34,
    "物料分类": 14,
    "来源类型": 14,
    "一级科目": 18,
    "二级科目": 20,
    "三级科目": 24,
    "单位": 12,
    "基本数量": 14,
    "合计数量": 14,
    "车间工艺": 16,
    "备注": 28,
}


STANDARD_BOM_IMPORT_TEMPLATE_LABELS = (
    "层次",
    "物料名称",
    "物料代码",
    "物料规格",
    "物料分类",
    "来源类型",
    "一级科目",
    "二级科目",
    "三级科目",
    "单位",
    "基本数量",
    "合计数量",
    "车间工艺",
    "物料新代码（新BOM系统）",
    "物料全称",
    "物料简称",
    "材料",
    "净重",
    "毛重",
    "计时工时（时）",
    "计时工价（元）",
    "计件工时（时）",
    "计件工价（元）",
    "备注",
)


def standard_bom_export_filename(product):
    def safe_part(value):
        part = re.sub(r'[\\/:*?"<>|]+', "_", text(value)).strip(" .")
        return part or "-"

    kingdee_code = safe_part(product_kingdee_code(product, getattr(product, "payload", None)) or str(getattr(product, "pk", "")))
    short_name = safe_part(getattr(product, "short_name", "") or getattr(product, "name", ""))
    model = safe_part(getattr(product, "model", ""))
    return f"BOM_{kingdee_code}_{short_name}_{model}.xlsx"


STANDARD_BOM_SOURCE_TEXT_FIELDS = {
    "层次": ("source_level", 32, "层次"),
    "辅助属性": ("auxiliary_property", 500, "辅助属性"),
    "物料属性": ("material_property", 64, "物料属性"),
    "常用单位": ("common_unit", 64, "常用单位"),
    "位置号": ("position_number", 255, "位置号"),
    "坯料尺寸": ("blank_size", 500, "坯料尺寸"),
    "子项类型": ("child_item_type", 64, "子项类型"),
    "工序号": ("operation_number", 128, "工序号"),
    "工序": ("operation_name", 255, "工序"),
    "工位": ("workstation", 255, "工位"),
    "发料仓库": ("issue_warehouse", 255, "发料仓库"),
    "关键件标志": ("critical_part_flag", 32, "关键件标志"),
    "使用状态": ("usage_status", 64, "使用状态"),
    "是否禁用": ("disabled_flag", 32, "是否禁用"),
    "备注1": ("remark_1", 5000, "备注1"),
    "备注2": ("remark_2", 5000, "备注2"),
    "备注3": ("remark_3", 5000, "备注3"),
    "是否倒冲": ("backflush_flag", 32, "是否倒冲"),
    "跳层": ("skip_level_flag", 32, "跳层"),
    "存在替代关系": ("substitute_relation_flag", 32, "存在替代关系"),
}


STANDARD_BOM_SOURCE_DECIMAL_FIELDS = {
    "基本单位用量": ("base_unit_quantity", "基本单位用量", Decimal("99999999999999")),
    "用量": ("usage_quantity", "用量", Decimal("99999999999999")),
    "常用用量": ("common_quantity", "常用用量", Decimal("99999999999999")),
    "计划百分比(%)": ("plan_percentage", "计划百分比", Decimal("999999")),
    "损耗率(%)": ("scrap_rate", "损耗率", Decimal("999999")),
    "坯料数": ("blank_quantity", "坯料数", Decimal("99999999999999")),
}


STANDARD_BOM_SOURCE_DATE_FIELDS = {
    "生效日期": ("effective_date", "生效日期"),
    "失效日期": ("expiry_date", "失效日期"),
}


STANDARD_BOM_MATERIAL_IDENTITY_FIELDS = {
    "material_code": "物料代码",
    "drawing_number": "图号",
    "material_spec": "物料规格",
    "unit": "单位",
    "material_category": "物料分类",
    "supply_type": "来源类型",
    "material_status": "启用状态",
}


def normalize_standard_bom_quantity(value, label="数量"):
    raw = text(value)
    if not raw:
        raise ValueError(f"{label}必填")
    try:
        quantity = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not quantity.is_finite() or quantity <= 0:
        raise ValueError(f"{label}必须大于0")
    if quantity > Decimal("9999999999"):
        raise ValueError(f"{label}不能超过9999999999")
    if quantity.normalize().as_tuple().exponent < -6:
        raise ValueError(f"{label}最多保留6位小数")
    return quantity.quantize(Decimal("0.000001"))


def normalize_standard_bom_source_decimal(value, label, max_value):
    raw = text(value)
    if not raw:
        return None
    try:
        result = Decimal(raw)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}必须是有效数字") from None
    if not result.is_finite() or result < 0:
        raise ValueError(f"{label}必须是大于或等于0的有效数字")
    if result > max_value:
        raise ValueError(f"{label}数值过大")
    if result.normalize().as_tuple().exponent < -6:
        raise ValueError(f"{label}最多保留6位小数")
    return result.quantize(Decimal("0.000001"))


def normalize_standard_bom_source_date(value, label):
    raw = text(value)
    if not raw:
        return None
    for date_format in ("%Y/%m/%d", "%Y-%m-%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(raw, date_format).date()
        except ValueError:
            continue
    try:
        serial = Decimal(raw)
        if serial == serial.to_integral_value() and Decimal("1") <= serial <= Decimal("2958465"):
            return date_type(1899, 12, 30) + timedelta(days=int(serial))
    except (InvalidOperation, ValueError, OverflowError):
        pass
    raise ValueError(f"{label}格式无效，请使用YYYY/MM/DD")


def normalize_standard_bom_source_payload(value):
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        raise ValueError("BOM导入字段格式错误")
    normalized = {}
    for raw_label, raw_value in value.items():
        label = STANDARD_BOM_IMPORT_LABEL_ALIASES.get(raw_label, raw_label)
        if label not in set(STANDARD_BOM_IMPORT_LABELS) | set(STANDARD_BOM_SOURCE_TEXT_FIELDS) | set(STANDARD_BOM_SOURCE_DECIMAL_FIELDS) | set(STANDARD_BOM_SOURCE_DATE_FIELDS):
            continue
        normalized[label] = bounded_text(raw_value, 5000, label)
    return normalized


def standard_bom_source_model_fields(source_payload):
    normalized = normalize_standard_bom_source_payload(source_payload)
    if not normalized:
        return {}
    fields = {"source_payload": normalized}
    for label, (model_field, max_length, field_label) in STANDARD_BOM_SOURCE_TEXT_FIELDS.items():
        fields[model_field] = bounded_text(normalized.get(label), max_length, field_label)
    for label, (model_field, field_label, max_value) in STANDARD_BOM_SOURCE_DECIMAL_FIELDS.items():
        fields[model_field] = normalize_standard_bom_source_decimal(
            normalized.get(label),
            field_label,
            max_value,
        )
    for label, (model_field, field_label) in STANDARD_BOM_SOURCE_DATE_FIELDS.items():
        fields[model_field] = normalize_standard_bom_source_date(normalized.get(label), field_label)
    return fields


def material_has_standard_bom_reference(material):
    if material is None:
        return False
    return (
        ProductArchiveStandardBomNode.objects.filter(material_id=material.pk).exists()
        or ProductArchiveProductBomCombinationItem.objects.filter(material_id=material.pk).exists()
    )


def changed_standard_bom_material_identity_labels(material, fields):
    if material is None or not isinstance(fields, dict):
        return []
    return [
        label
        for field, label in STANDARD_BOM_MATERIAL_IDENTITY_FIELDS.items()
        if field in fields and getattr(material, field) != fields[field]
    ]


def standard_bom_node_source_fields(node):
    fields = dict(node.source_payload or {})
    for mapping in (STANDARD_BOM_SOURCE_TEXT_FIELDS, STANDARD_BOM_SOURCE_DECIMAL_FIELDS, STANDARD_BOM_SOURCE_DATE_FIELDS):
        for label, spec in mapping.items():
            value = getattr(node, spec[0])
            if label not in fields and value not in (None, ""):
                fields[label] = value.isoformat() if hasattr(value, "isoformat") else str(value)
    return fields


def standard_bom_node_base_payload(node):
    material = node.material
    return {
        "id": node.pk,
        "parentId": node.parent_id,
        "materialId": material.pk,
        "materialRevision": item_revision(material),
        "materialCode": material.material_code,
        "drawingNumber": material.drawing_number or "",
        "materialName": material.material_name,
        "materialSpec": material.material_spec,
        "unit": material.unit,
        "materialCategory": material.material_category,
        "supplyType": material.supply_type,
        "subjectLevelOne": material.subject_level_one,
        "subjectLevelTwo": material.subject_level_two,
        "subjectLevelThree": material.subject_level_three,
        "materialStatus": base_bom_material_status(material),
        "deleted": material.deleted_at is not None,
        "deletedAt": material.deleted_at.isoformat() if material.deleted_at else "",
        "workshopProcess": normalize_base_bom_workshop_processes(material.workshop_process),
        "newMaterialCode": material.new_material_code,
        "materialFullName": material.material_full_name,
        "materialShortName": material.material_short_name,
        "materialMaterial": material.material_material,
        "netWeight": optional_decimal_to_text(material.net_weight),
        "grossWeight": optional_decimal_to_text(material.gross_weight),
        "timedWorkHours": optional_decimal_to_text(material.timed_work_hours),
        "timedWorkPrice": optional_decimal_to_text(material.timed_work_price),
        "pieceWorkHours": optional_decimal_to_text(material.piece_work_hours),
        "pieceWorkPrice": optional_decimal_to_text(material.piece_work_price),
        "partCycleDays": optional_decimal_to_text(material.part_cycle_days),
        "processingTimeHours": optional_decimal_to_text(material.processing_time_hours),
        **bom_confirmation_payload(material),
        "nodeType": node.node_type,
        "nodeTypeLabel": STANDARD_BOM_NODE_TYPE_LABELS.get(node.node_type, node.node_type),
        "quantity": decimal_quantity_to_text(node.quantity),
        "sortOrder": node.sort_order,
        "remark": node.remark,
        "sourceFields": standard_bom_node_source_fields(node),
    }


def standard_bom_tree_state(bom):
    prefetched_nodes = getattr(bom, "_prefetched_objects_cache", {}).get("nodes")
    if prefetched_nodes is None:
        nodes = list(
            bom.nodes.select_related("material", "parent")
            .order_by("parent_id", "sort_order", "id")
        )
    else:
        nodes = list(prefetched_nodes)
    children_by_parent = {}
    for node in nodes:
        children_by_parent.setdefault(node.parent_id, []).append(node)
    for children in children_by_parent.values():
        children.sort(key=lambda node: (
            node.material.deleted_at is not None,
            node.sort_order,
            node.pk,
        ))
    return nodes, children_by_parent


def standard_bom_tree_rows(bom):
    nodes, children_by_parent = standard_bom_tree_state(bom)
    visited = set()
    tree = []
    stack = [
        (node, Decimal("1"), 0, [], tree)
        for node in reversed(children_by_parent.get(None, []))
    ]
    while stack:
        node, parent_quantity, depth, path_names, destination = stack.pop()
        if node.pk in visited:
            continue
        visited.add(node.pk)
        total_quantity = parent_quantity * node.quantity
        path = [*path_names, node.material.material_name or node.material.material_code]
        child_nodes = children_by_parent.get(node.pk, [])
        data = standard_bom_node_base_payload(node)
        data.update({
            "depth": depth,
            "pathText": " / ".join(path),
            "extendedQuantity": decimal_quantity_to_text(total_quantity),
            "hasChildren": bool(child_nodes),
            "effectiveLeaf": not child_nodes,
            "children": [],
        })
        destination.append(data)
        for child in reversed(child_nodes):
            stack.append((child, total_quantity, depth + 1, path, data["children"]))
    return tree, nodes


def standard_bom_exploded_rows(bom):
    _nodes, children_by_parent = standard_bom_tree_state(bom)
    aggregated = {}
    order = []

    def add_leaf(node, quantity, path):
        material_id = node.material_id
        if material_id not in aggregated:
            payload = standard_bom_node_base_payload(node)
            payload.update({
                "quantity": "0",
                "occurrenceCount": 0,
                "paths": [],
            })
            aggregated[material_id] = {"payload": payload, "quantity": Decimal("0")}
            order.append(material_id)
        entry = aggregated[material_id]
        entry["quantity"] += quantity
        entry["payload"]["occurrenceCount"] += 1
        if len(entry["payload"]["paths"]) < 20:
            entry["payload"]["paths"].append(" / ".join(path))

    visited = set()
    stack = [
        (node, Decimal("1"), [])
        for node in reversed(children_by_parent.get(None, []))
    ]
    while stack:
        node, parent_quantity, path_names = stack.pop()
        if node.pk in visited:
            continue
        visited.add(node.pk)
        quantity = parent_quantity * node.quantity
        path = [*path_names, node.material.material_name or node.material.material_code]
        children = children_by_parent.get(node.pk, [])
        if not children:
            add_leaf(node, quantity, path)
            continue
        for child in reversed(children):
            stack.append((child, quantity, path))
    rows = []
    for material_id in order:
        entry = aggregated[material_id]
        entry["payload"]["quantity"] = decimal_quantity_to_text(entry["quantity"])
        rows.append(entry["payload"])
    return rows


def standard_bom_to_dict(bom, *, request=None, include_structure=False):
    node_count = getattr(bom, "node_count", None)
    if node_count is None:
        node_count = bom.nodes.count()
    top_level_count = getattr(bom, "top_level_count", None)
    if top_level_count is None:
        top_level_count = bom.nodes.filter(parent__isnull=True).count()
    can_maintain = request is None or request_can_maintain_bom(request)
    data = {
        "id": bom.pk,
        "productId": bom.product_id,
        "remark": bom.remark,
        "nodeCount": node_count,
        "topLevelCount": top_level_count,
        "createdBy": bom.created_by_name or bom.created_by,
        "createdById": bom.created_by,
        "createdAt": bom.created_at.isoformat() if bom.created_at else "",
        "updatedBy": bom.updated_by_name or bom.updated_by or bom.created_by_name or bom.created_by,
        "updatedById": bom.updated_by,
        "updatedAt": bom.updated_at.isoformat() if bom.updated_at else "",
        "revision": item_revision(bom),
        "canEdit": bool(can_maintain),
    }
    if include_structure:
        tree_rows, _nodes = standard_bom_tree_rows(bom)
        data.update({
            "treeRows": tree_rows,
            "explodedRows": standard_bom_exploded_rows(bom),
        })
    return data


def normalize_standard_bom_node_rows(raw_nodes):
    if not isinstance(raw_nodes, list):
        raise ValueError("BOM结构格式错误")
    if len(raw_nodes) > STANDARD_BOM_MAX_NODES:
        raise ValueError(f"单个标准BOM最多{STANDARD_BOM_MAX_NODES}个节点")
    normalized = []
    by_client_id = {}
    for index, raw in enumerate(raw_nodes):
        if not isinstance(raw, dict):
            raise ValueError(f"第{index + 1}个BOM节点格式错误")
        client_id = bounded_text(raw.get("clientId") or raw.get("id") or f"row-{index + 1}", 80, "节点编号", required=True)
        if client_id in by_client_id:
            raise ValueError("BOM节点编号重复，请刷新后重试")
        parent_client_id = bounded_text(raw.get("parentClientId") or raw.get("parentId"), 80, "上级节点编号")
        try:
            material_id = int(raw.get("materialId"))
        except (TypeError, ValueError):
            raise ValueError(f"第{index + 1}个节点未选择有效物料") from None
        node_type = text(raw.get("nodeType")) or ProductArchiveStandardBomNode.NODE_PART
        if node_type not in STANDARD_BOM_NODE_TYPES:
            raise ValueError(f"第{index + 1}个节点类型无效")
        row = {
            "client_id": client_id,
            "parent_client_id": parent_client_id,
            "material_id": material_id,
            "material_revision": text(raw.get("materialRevision")),
            "node_type": node_type,
            "quantity": normalize_standard_bom_quantity(raw.get("quantity"), f"第{index + 1}个节点数量"),
            "sort_order": bounded_sort_order(raw.get("sortOrder"), index + 1, "节点顺序"),
            "remark": bounded_text(raw.get("remark"), 1000, "节点备注"),
            "source_model_fields": standard_bom_source_model_fields(raw.get("sourceFields")),
        }
        normalized.append(row)
        by_client_id[client_id] = row
    for row in normalized:
        parent_id = row["parent_client_id"]
        if parent_id and parent_id not in by_client_id:
            raise ValueError("BOM节点引用了不存在的上级")
        if parent_id and parent_id == row["client_id"]:
            raise ValueError("BOM节点不能把自己设为上级")
    children_by_parent = {}
    for row in normalized:
        children_by_parent.setdefault(row["parent_client_id"], []).append(row)
    roots = children_by_parent.get("", [])
    visited = set()
    stack = list(reversed(roots))
    while stack:
        row = stack.pop()
        client_id = row["client_id"]
        if client_id in visited:
            raise ValueError("BOM结构存在循环引用")
        visited.add(client_id)
        stack.extend(reversed(children_by_parent.get(client_id, [])))
    if len(visited) != len(normalized):
        raise ValueError("BOM结构存在循环或孤立节点")
    return normalized, children_by_parent


def validate_standard_bom_materials(node_rows, *, lock=False, allowed_deleted_material_ids=None):
    material_ids = sorted({row["material_id"] for row in node_rows})
    allowed_deleted_material_ids = set(allowed_deleted_material_ids or ())
    queryset = ProductArchiveBaseBomMaterial.objects.filter(pk__in=material_ids)
    if lock:
        queryset = queryset.select_for_update()
    materials = {item.pk: item for item in queryset.order_by("id")}
    for row in node_rows:
        material = materials.get(row["material_id"])
        if material is None:
            raise ValueError("BOM中存在不存在的物料")
        if material.deleted_at is not None and material.pk not in allowed_deleted_material_ids:
            raise ValueError("不能向BOM新增已进入回收站的物料")
        if not row["material_revision"]:
            raise ValueError(f"物料「{material.material_name or material.material_code}」缺少修订号")
        if row["material_revision"] != item_revision(material):
            raise RuntimeError("BOM物料已被其他用户更新，请刷新后重试")
    return materials


def replace_standard_bom_nodes(bom, node_rows, children_by_parent, materials):
    bom.nodes.all().delete()
    created_by_client_id = {}
    pending_parents = [("", None)]
    while pending_parents:
        parent_client_id, parent = pending_parents.pop()
        rows = sorted(
            children_by_parent.get(parent_client_id, []),
            key=lambda row: (
                materials[row["material_id"]].deleted_at is not None,
                row["sort_order"],
                row["client_id"],
            ),
        )
        created_children = []
        for index, row in enumerate(rows):
            node = ProductArchiveStandardBomNode.objects.create(
                bom=bom,
                parent=parent,
                material=materials[row["material_id"]],
                node_type=row["node_type"],
                quantity=row["quantity"],
                sort_order=index + 1,
                remark=row["remark"],
                **row.get("source_model_fields", {}),
            )
            created_by_client_id[row["client_id"]] = node
            created_children.append((row["client_id"], node))
        pending_parents.extend(reversed(created_children))
    return created_by_client_id


def standard_bom_product_for_request(request, product_id, *, edit=False):
    denied = bom_permission(request, edit=edit)
    if denied is not None:
        return None, denied
    raw_product_id = text(product_id)
    if not raw_product_id:
        return None, bad_request("productId 必填")
    normalized_product_id = product_id_int(raw_product_id)
    if normalized_product_id is None:
        return None, bad_request("productId 必须是正整数")
    refresh_product_references(request, product_ids=[normalized_product_id])
    product = ProductArchiveProduct.objects.filter(pk=normalized_product_id, deleted_at__isnull=True).first()
    if product is None:
        return None, bad_request("产品不存在或已删除", status=404)
    denied = require_product_managed_domain_access(request, item=product)
    if denied is not None:
        return None, denied
    return product, None


def standard_bom_product_payload(product, request):
    return product_directory_to_dict(
        product,
        field_permissions=product_field_permissions_for_item(request, product),
    )


def normalize_base_bom_material_payload(payload, *, partial=False):
    fields = {}
    definitions = (
        ("materialCode", "material_code", 128, "物料代码", True),
        ("drawingNumber", "drawing_number", 128, "图号", False),
        ("materialName", "material_name", 255, "物料名称", True),
        ("materialSpec", "material_spec", 500, "物料规格", False),
        ("unit", "unit", 32, "单位", False),
        ("newMaterialCode", "new_material_code", 128, "物料新代码（新BOM系统）", False),
        ("materialFullName", "material_full_name", 255, "物料全称", False),
        ("materialShortName", "material_short_name", 255, "物料简称", False),
        ("materialMaterial", "material_material", 255, "材料", False),
        ("subjectLevelOne", "subject_level_one", 128, "一级科目", False),
        ("subjectLevelTwo", "subject_level_two", 128, "二级科目", False),
        ("subjectLevelThree", "subject_level_three", 128, "三级科目", False),
        ("remark", "remark", 5000, "备注", False),
    )
    for payload_key, model_key, max_length, label, required in definitions:
        if partial and payload_key not in payload:
            continue
        value = bounded_text(payload.get(payload_key), max_length, label, required=required)
        if payload_key in {"materialCode", "drawingNumber", "newMaterialCode"}:
            value = value.upper()
        fields[model_key] = value or None if payload_key == "drawingNumber" else value
    for payload_key, model_key, label in (
        ("netWeight", "net_weight", "净重"),
        ("grossWeight", "gross_weight", "毛重"),
        ("timedWorkHours", "timed_work_hours", "计时工时（时）"),
        ("timedWorkPrice", "timed_work_price", "计时工价（元）"),
        ("pieceWorkHours", "piece_work_hours", "计件工时（时）"),
        ("pieceWorkPrice", "piece_work_price", "计件工价（元）"),
        ("partCycleDays", "part_cycle_days", "零件周期（天）"),
        ("processingTimeHours", "processing_time_hours", "加工时间（小时）"),
    ):
        if partial and payload_key not in payload:
            continue
        value = payload.get(payload_key)
        fields[model_key] = normalize_base_bom_decimal(str(value) if value is not None else None, label)
    choice_definitions = (
        ("materialCategory", "material_category", BASE_BOM_MATERIAL_CATEGORY_OPTIONS, "物料分类", False, ""),
        ("supplyType", "supply_type", BASE_BOM_SUPPLY_TYPE_OPTIONS, "来源类型", False, ""),
    )
    for payload_key, model_key, options, label, required, default in choice_definitions:
        if partial and payload_key not in payload:
            continue
        fields[model_key] = normalize_base_bom_choice(
            payload.get(payload_key),
            options,
            label,
            required=required,
            default=default,
        )
    if not partial or "workshopProcess" in payload:
        fields["workshop_process"] = normalize_base_bom_workshop_processes(payload.get("workshopProcess"))
    if not partial:
        fields["material_status"] = "启用"
    return fields


def base_bom_request_creator(request):
    user_id = bounded_text(request_user_id(request), 64, "创建人编号")
    user_name = bounded_text(getattr(request, "auth_user_name", ""), 128, "创建人")
    return user_id, user_name or user_id


def bom_permission(request, *, edit=False):
    allowed = request_can_maintain_bom(request) if edit else request_can_view_bom(request)
    if allowed:
        return None
    message = "当前无BOM维护权限" if edit else "当前无BOM查看权限"
    return json_response({"ok": False, "error": message, "message": message}, status=403)


def xlsx_column_name(index):
    value = int(index)
    result = ""
    while value > 0:
        value, remainder = divmod(value - 1, 26)
        result = chr(ord("A") + remainder) + result
    return result or "A"


def xlsx_inline_cell(row_index, column_index, value):
    cell_ref = f"{xlsx_column_name(column_index)}{row_index}"
    content = xml_escape(text(value))
    return f'<c r="{cell_ref}" t="inlineStr"><is><t>{content}</t></is></c>'


def xlsx_sheet_xml(rows, *, data_validations=""):
    sheet_rows = []
    for row_index, row in enumerate(rows, start=1):
        cells = [
            xlsx_inline_cell(row_index, column_index, value)
            for column_index, value in enumerate(row, start=1)
            if text(value)
        ]
        if cells:
            sheet_rows.append(f'<row r="{row_index}">{"".join(cells)}</row>')
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
        f'<sheetData>{"".join(sheet_rows)}</sheetData>'
        f'{data_validations}'
        '</worksheet>'
    )


def base_bom_import_template_xlsx():
    headers = [label for _key, label in BASE_BOM_IMPORT_COLUMNS]
    option_rows = [
        ("物料分类", "来源类型"),
        ("组件", "自制"),
        ("零件", "外购"),
        ("原材料", "委外"),
    ]
    validations = (
        '<dataValidations count="2">'
        '<dataValidation type="list" allowBlank="1" showErrorMessage="1" '
        'errorTitle="选项错误" error="请从模板列出的选项中选择" sqref="D2:D1001">'
        "<formula1>'选项说明'!$A$2:$A$4</formula1>"
        '</dataValidation>'
        '<dataValidation type="list" allowBlank="1" showErrorMessage="1" '
        'errorTitle="选项错误" error="请从模板列出的选项中选择" sqref="E2:E1001">'
        "<formula1>'选项说明'!$B$2:$B$4</formula1>"
        '</dataValidation>'
        '</dataValidations>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>'
        ))
        package.writestr("_rels/.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'
        ))
        package.writestr("xl/workbook.xml", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets>'
            '<sheet name="导入模板" sheetId="1" r:id="rId1"/>'
            '<sheet name="选项说明" sheetId="2" r:id="rId2"/>'
            '</sheets>'
            '</workbook>'
        ))
        package.writestr("xl/_rels/workbook.xml.rels", (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
            '</Relationships>'
        ))
        package.writestr("xl/worksheets/sheet1.xml", xlsx_sheet_xml([headers], data_validations=validations))
        package.writestr("xl/worksheets/sheet2.xml", xlsx_sheet_xml(option_rows))
    return buffer.getvalue()


@csrf_exempt
def base_bom_import_template(request):
    if request.method != "GET":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    filename = "产品BOM导入模板.xlsx"
    response = HttpResponse(
        base_bom_import_template_xlsx(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f"attachment; filename=base-bom-import-template.xlsx; filename*=UTF-8''{quote(filename)}"
    )
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@csrf_exempt
def base_bom_materials(request):
    if request.method == "GET":
        denied = bom_permission(request)
        if denied is not None:
            return denied
        try:
            page = max(1, int(request.GET.get("page") or 1))
            page_size = max(1, min(100, int(request.GET.get("pageSize") or 20)))
        except (TypeError, ValueError):
            return bad_request("分页参数无效")

        deleted = truthy_query_param(request.GET.get("deleted"))
        queryset = ProductArchiveBaseBomMaterial.objects.filter(deleted_at__isnull=not deleted)
        keyword = text(request.GET.get("q"))[:255]
        if keyword:
            process_ids = [
                pk
                for pk, processes in queryset.values_list("pk", "workshop_process").iterator()
                if keyword.casefold() in base_bom_workshop_process_text(processes).casefold()
            ]
            queryset = queryset.filter(
                Q(material_code__icontains=keyword)
                | Q(drawing_number__icontains=keyword)
                | Q(material_name__icontains=keyword)
                | Q(material_spec__icontains=keyword)
                | Q(new_material_code__icontains=keyword)
                | Q(material_full_name__icontains=keyword)
                | Q(material_short_name__icontains=keyword)
                | Q(material_material__icontains=keyword)
                | Q(unit__icontains=keyword)
                | Q(material_category__icontains=keyword)
                | Q(supply_type__icontains=keyword)
                | Q(subject_level_one__icontains=keyword)
                | Q(subject_level_two__icontains=keyword)
                | Q(subject_level_three__icontains=keyword)
                | Q(material_status__icontains=keyword)
                | Q(remark__icontains=keyword)
                | Q(created_by_name__icontains=keyword)
                | Q(created_by__icontains=keyword)
                | Q(pk__in=process_ids)
            )
        material_text = text(request.GET.get("materialText"))[:500]
        if material_text:
            queryset = queryset.filter(
                Q(material_name__icontains=material_text)
                | Q(material_spec__icontains=material_text)
            )
        for query_key, field_name in (
            ("materialCode", "material_code"),
            ("materialName", "material_name"),
            ("materialSpec", "material_spec"),
            ("subjectLevelOne", "subject_level_one"),
            ("subjectLevelTwo", "subject_level_two"),
            ("subjectLevelThree", "subject_level_three"),
            ("remark", "remark"),
        ):
            value = text(request.GET.get(query_key))[:500]
            if value:
                queryset = queryset.filter(**{f"{field_name}__icontains": value})
        for query_key, field_name, options, label in (
            ("materialCategory", "material_category", BASE_BOM_MATERIAL_CATEGORY_OPTIONS, "物料分类"),
            ("supplyType", "supply_type", BASE_BOM_SUPPLY_TYPE_OPTIONS, "来源类型"),
        ):
            value = text(request.GET.get(query_key))
            if value:
                try:
                    normalized_value = normalize_base_bom_choice(value, options, label, required=True)
                except ValueError as exc:
                    return bad_request(str(exc))
                queryset = queryset.filter(**{field_name: normalized_value})
        workshop_process = text(request.GET.get("workshopProcess"))
        if workshop_process:
            try:
                normalized_process = normalize_base_bom_workshop_processes([workshop_process])[0]
            except (IndexError, ValueError) as exc:
                return bad_request(str(exc) or "车间工艺筛选无效")
            if connection.features.supports_json_field_contains:
                queryset = queryset.filter(workshop_process__contains=[normalized_process])
            else:
                process_ids = [
                    pk
                    for pk, processes in queryset.values_list("pk", "workshop_process").iterator()
                    if normalized_process in normalize_base_bom_workshop_processes(processes)
                ]
                queryset = queryset.filter(pk__in=process_ids)
        requested_status = text(request.GET.get("materialStatus"))
        if requested_status:
            try:
                requested_status = normalize_base_bom_choice(
                    requested_status,
                    BASE_BOM_STATUS_OPTIONS,
                    "启用状态",
                    required=True,
                )
            except ValueError as exc:
                return bad_request(str(exc))
            current_status = "废弃" if deleted else "启用"
            if requested_status != current_status:
                queryset = queryset.none()
        creator = text(request.GET.get("createdBy"))[:128]
        if creator:
            queryset = queryset.filter(Q(created_by_name__icontains=creator) | Q(created_by__icontains=creator))
        created_date = text(request.GET.get("createdDate"))
        if created_date:
            try:
                normalized_date = date_type.fromisoformat(created_date)
            except ValueError:
                return bad_request("创建日期格式无效")
            queryset = queryset.filter(created_at__date=normalized_date)

        total = queryset.count()
        total_pages = max(1, (total + page_size - 1) // page_size)
        page = min(page, total_pages)
        start = (page - 1) * page_size
        rows = queryset[start:start + page_size]
        return json_response({
            "ok": True,
            "materialTimingFieldsSupported": True,
            "items": [base_bom_material_to_dict(item) for item in rows],
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": total_pages,
            "deleted": deleted,
        })

    if request.method != "POST":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    try:
        fields = normalize_base_bom_material_payload(payload)
        if fields.get("net_weight") is not None and fields.get("gross_weight") is None:
            fields["gross_weight"] = default_base_bom_gross_weight(fields["net_weight"])
        if ProductArchiveBaseBomMaterial.objects.filter(material_code__iexact=fields["material_code"]).exists():
            return bad_request("物料代码已存在", status=409)
        if fields.get("drawing_number") and ProductArchiveBaseBomMaterial.objects.filter(drawing_number__iexact=fields["drawing_number"]).exists():
            return bad_request("图号已存在", status=409)
        creator_id, creator_name = base_bom_request_creator(request)
        item = ProductArchiveBaseBomMaterial(
            **fields,
            created_by=creator_id,
            created_by_name=creator_name,
            updated_by=creator_id,
            updated_by_name=creator_name,
        )
        apply_bom_confirmation_request(
            item,
            payload,
            creator_id,
            creator_name,
            partial=False,
        )
        item.save()
    except IntegrityError:
        return bad_request("物料代码或图号已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({"ok": True, "item": base_bom_material_to_dict(item)}, status=201)


@csrf_exempt
def base_bom_material_detail(request, pk):
    if request.method == "GET":
        denied = bom_permission(request)
        if denied is not None:
            return denied
        item = ProductArchiveBaseBomMaterial.objects.filter(pk=pk).first()
        if item is None:
            return bad_request("产品BOM物料不存在", status=404)
        return json_response({"ok": True, "item": base_bom_material_to_dict(item, include_related=True, request=request)})

    if request.method not in {"PATCH", "PUT", "DELETE"}:
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    changed = False
    try:
        with transaction.atomic():
            item = ProductArchiveBaseBomMaterial.objects.select_for_update().filter(pk=pk).first()
            if item is None:
                return bad_request("产品BOM物料不存在", status=404)
            conflict = required_revision_conflict_response(payload, item)
            if conflict is not None:
                return conflict
            user_id, user_name = base_bom_request_creator(request)
            if request.method == "DELETE":
                update_fields = []
                if item.deleted_at is None:
                    item.deleted_at = timezone.now()
                    item.deleted_by = user_id
                    update_fields.extend(["deleted_at", "deleted_by"])
                if item.material_status != "废弃":
                    item.material_status = "废弃"
                    update_fields.append("material_status")
                if update_fields:
                    item.updated_by = user_id
                    item.updated_by_name = user_name
                    update_fields.extend(["updated_by", "updated_by_name", "updated_at"])
                    item.save(update_fields=update_fields)
                return json_response({"ok": True, "item": base_bom_material_to_dict(item, include_related=True, request=request)})
            if item.deleted_at is not None:
                return bad_request("请先恢复该物料后再编辑", status=409)
            now = timezone.now()
            expire_bom_confirmations(item, now)
            fields = normalize_base_bom_material_payload(payload, partial=True)
            confirmation_fields = apply_bom_confirmation_request(
                item,
                payload,
                user_id,
                user_name,
                now=now,
            )
            for field in confirmation_fields:
                fields[field] = getattr(item, field)
            net_weight_changed = (
                "net_weight" in fields
                and fields["net_weight"] != item.net_weight
            )
            gross_weight_override = (
                "gross_weight" in fields
                and fields["gross_weight"] is not None
                and fields["gross_weight"] != item.gross_weight
            )
            if net_weight_changed and not gross_weight_override:
                # Reset stale or blank gross weight; an explicit new value remains editable.
                fields["gross_weight"] = default_base_bom_gross_weight(fields["net_weight"])
            elif (
                "gross_weight" not in fields
                and item.net_weight is not None
                and item.gross_weight is None
            ):
                fields["gross_weight"] = default_base_bom_gross_weight(item.net_weight)
            protected_changes = changed_standard_bom_material_identity_labels(item, fields)
            if protected_changes and material_has_standard_bom_reference(item):
                return bad_request(
                    "该物料已用于标准BOM，"
                    f"{'、'.join(protected_changes)}不能直接修改，请新增物料并在BOM中替换",
                    status=409,
                )
            next_code = fields.get("material_code", item.material_code)
            if ProductArchiveBaseBomMaterial.objects.exclude(pk=pk).filter(material_code__iexact=next_code).exists():
                return bad_request("物料代码已存在", status=409)
            next_drawing_number = fields.get("drawing_number", item.drawing_number)
            if next_drawing_number and ProductArchiveBaseBomMaterial.objects.exclude(pk=pk).filter(drawing_number__iexact=next_drawing_number).exists():
                return bad_request("图号已存在", status=409)
            # apply_bom_confirmation_request updates the locked instance before
            # the common field comparison below. Keep its explicit change list
            # so confirmation-only edits are persisted as well.
            changed = bool(confirmation_fields) or any(
                getattr(item, key) != value
                for key, value in fields.items()
                if key not in confirmation_fields
            )
            if changed:
                for key, value in fields.items():
                    setattr(item, key, value)
                item.updated_by = user_id
                item.updated_by_name = user_name
                item.save()
    except IntegrityError:
        return bad_request("物料代码或图号已存在", status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({
        "ok": True,
        "changed": changed,
        "item": base_bom_material_to_dict(item, include_related=True, request=request),
    })


@csrf_exempt
def base_bom_material_restore(request, pk):
    if request.method != "POST":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    with transaction.atomic():
        item = ProductArchiveBaseBomMaterial.objects.select_for_update().filter(pk=pk).first()
        if item is None:
            return bad_request("产品BOM物料不存在", status=404)
        conflict = required_revision_conflict_response(payload, item)
        if conflict is not None:
            return conflict
        update_fields = []
        if item.deleted_at is not None:
            user_id, user_name = base_bom_request_creator(request)
            item.deleted_at = None
            item.deleted_by = ""
            update_fields.extend(["deleted_at", "deleted_by"])
        if item.material_status != "启用":
            if not update_fields:
                user_id, user_name = base_bom_request_creator(request)
            item.material_status = "启用"
            update_fields.append("material_status")
        if update_fields:
            item.updated_by = user_id
            item.updated_by_name = user_name
            update_fields.extend(["updated_by", "updated_by_name", "updated_at"])
            item.save(update_fields=update_fields)
    return json_response({"ok": True, "item": base_bom_material_to_dict(item, include_related=True, request=request)})


def normalize_product_bom_combination_payload(payload):
    name = bounded_text(payload.get("name"), 128, "组合名称", required=True)
    remark = bounded_text(payload.get("remark"), 5000, "备注")
    bom_group_id = text(payload.get("bomGroupId") or payload.get("bom_group_id") or payload.get("groupId"))
    if bom_group_id:
        try:
            bom_group_id = str(int(bom_group_id))
        except (TypeError, ValueError):
            raise ValueError("BOM部门编号无效")
    raw_items = payload.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("组合物料必填")
    if len(raw_items) > 200:
        raise ValueError("单个组合最多包含200种物料")
    result = []
    seen = set()
    for raw_item in raw_items:
        if not isinstance(raw_item, dict):
            raise ValueError("组合物料格式无效")
        try:
            material_id = int(raw_item.get("materialId") or raw_item.get("id") or 0)
        except (TypeError, ValueError):
            raise ValueError("组合物料编号必须是数字")
        if material_id <= 0:
            raise ValueError("组合物料编号无效")
        if material_id in seen:
            continue
        seen.add(material_id)
        result.append({
            "material_id": material_id,
            "quantity": normalize_decimal_quantity(raw_item.get("quantity"), "组合数量"),
        })
    if not result:
        raise ValueError("组合物料必填")
    return {"bom_group_id": bom_group_id, "name": name, "remark": remark, "items": result}


def resolve_product_bom_group_for_combination(request, bom_group_id):
    accessible_groups = accessible_bom_groups_for_request(request)
    if bom_group_id:
        group = ProductArchiveBomGroup.objects.filter(pk=bom_group_id).first()
        if group is None:
            return None, bad_request("BOM部门不存在，请刷新后重试", status=404)
        if request_is_product_archive_admin(request) or any(item.pk == group.pk for item in accessible_groups):
            return group, None
        return None, json_response({
            "ok": False,
            "error": "当前账号不能维护该BOM部门的组合",
            "message": "当前账号不能维护该BOM部门的组合",
        }, status=403)
    if len(accessible_groups) == 1:
        return accessible_groups[0], None
    if accessible_groups:
        return None, bad_request("请选择BOM部门")
    return None, json_response({
        "ok": False,
        "error": "当前账号未分配可维护的BOM部门",
        "message": "当前账号未分配可维护的BOM部门",
    }, status=403)


def require_product_bom_combination_permission(request, combination):
    if request_can_edit_bom_combination(request, combination):
        return None
    return json_response({
        "ok": False,
        "error": "当前账号不能维护该BOM部门的组合",
        "message": "当前账号不能维护该BOM部门的组合",
    }, status=403)


BASE_BOM_IMPORT_COLUMNS = (
    ("materialCode", "物料代码"),
    ("materialName", "物料名称"),
    ("materialSpec", "物料规格"),
    ("materialCategory", "物料分类"),
    ("supplyType", "来源类型"),
    ("subjectLevelOne", "一级科目"),
    ("subjectLevelTwo", "二级科目"),
    ("subjectLevelThree", "三级科目"),
    ("quantity", "数量"),
    ("remark", "备注"),
)


def xlsx_column_index(cell_ref):
    letters = "".join(ch for ch in text(cell_ref) if ch.isalpha()).upper()
    index = 0
    for ch in letters:
        index = index * 26 + (ord(ch) - ord("A") + 1)
    return max(0, index - 1)


def xlsx_shared_strings(package):
    try:
        raw = package.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    root = ElementTree.fromstring(raw)
    namespace = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    result = []
    for item in root.findall(f"{namespace}si"):
        pieces = [node.text or "" for node in item.findall(f".//{namespace}t")]
        result.append("".join(pieces))
    return result


def base_bom_import_row_values_from_xlsx(uploaded):
    try:
        with zipfile.ZipFile(uploaded) as package:
            shared_strings = xlsx_shared_strings(package)
            try:
                sheet_raw = package.read("xl/worksheets/sheet1.xml")
            except KeyError:
                raise ValueError("Excel文件缺少第一个工作表") from None
    except zipfile.BadZipFile:
        raise ValueError("Excel文件格式无效")
    namespace = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    root = ElementTree.fromstring(sheet_raw)
    rows = []
    for row_node in root.findall(f".//{namespace}sheetData/{namespace}row"):
        values_by_index = {}
        max_index = -1
        for cell in row_node.findall(f"{namespace}c"):
            index = xlsx_column_index(cell.attrib.get("r"))
            max_index = max(max_index, index)
            cell_type = cell.attrib.get("t")
            value_node = cell.find(f"{namespace}v")
            inline_node = cell.find(f"{namespace}is/{namespace}t")
            if cell_type == "s":
                try:
                    value = shared_strings[int(value_node.text or "0")]
                except (IndexError, TypeError, ValueError):
                    value = ""
            elif cell_type == "inlineStr":
                value = inline_node.text if inline_node is not None else ""
            else:
                value = value_node.text if value_node is not None else ""
            values_by_index[index] = text(value)
        if max_index >= 0:
            rows.append([values_by_index.get(index, "") for index in range(max_index + 1)])
    return rows


def xls_cell_text(cell, xlrd):
    cell_type = cell.ctype
    if cell_type in {xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK, xlrd.XL_CELL_ERROR}:
        return ""
    if cell_type == xlrd.XL_CELL_BOOLEAN:
        return "1" if cell.value else "0"
    if cell_type == xlrd.XL_CELL_NUMBER:
        try:
            number = Decimal(str(cell.value))
        except (InvalidOperation, ValueError):
            return ""
        if not number.is_finite():
            return ""
        if number == number.to_integral_value():
            return str(int(number))
        return format(number, "f").rstrip("0").rstrip(".")
    return text(cell.value)


def base_bom_import_row_values_from_xls(uploaded):
    try:
        import xlrd
        from xlrd.biffh import XLRDError
    except ImportError:
        raise ValueError("服务器暂不支持XLS文件，请联系管理员安装XLS解析组件") from None

    uploaded.seek(0)
    raw = uploaded.read()
    try:
        workbook = xlrd.open_workbook(
            file_contents=raw,
            on_demand=False,
            ragged_rows=True,
        )
        if workbook.nsheets < 1:
            raise ValueError("Excel文件缺少第一个工作表")
        worksheet = workbook.sheet_by_index(0)
        rows = []
        for row_index in range(worksheet.nrows):
            # With ragged_rows enabled, old BIFF sheets may have fewer cells
            # on a row than worksheet.ncols. Reading the sheet-wide width
            # raises IndexError on otherwise valid .xls files.
            row_length = worksheet.row_len(row_index)
            values = [
                xls_cell_text(worksheet.cell(row_index, column_index), xlrd)
                for column_index in range(row_length)
            ]
            while values and not values[-1]:
                values.pop()
            if not any(values):
                continue
            rows.append(values)
            if len(rows) > STANDARD_BOM_MAX_NODES + 1:
                raise ValueError(f"单个BOM最多{STANDARD_BOM_MAX_NODES}个数据行")
        return rows
    except ValueError:
        raise
    except (XLRDError, IndexError, OSError, TypeError):
        raise ValueError("Excel文件格式无效") from None


def standard_bom_import_rows_from_upload(uploaded):
    if uploaded is None:
        raise ValueError("请选择导入文件")
    if int(getattr(uploaded, "size", 0) or 0) > STANDARD_BOM_IMPORT_MAX_SIZE:
        raise ValueError("导入文件不能超过5MB")
    suffix = Path(str(uploaded.name or "")).suffix.lower()
    if suffix == ".xls":
        raw_rows = base_bom_import_row_values_from_xls(uploaded)
    elif suffix == ".xlsx":
        try:
            with zipfile.ZipFile(uploaded) as package:
                members = package.infolist()
                if len(members) > 100 or sum(member.file_size for member in members) > 25 * 1024 * 1024:
                    raise ValueError("Excel解压后的内容过大")
        except zipfile.BadZipFile:
            raise ValueError("Excel文件格式无效") from None
        uploaded.seek(0)
        raw_rows = base_bom_import_row_values_from_xlsx(uploaded)
    else:
        raise ValueError("标准BOM结构导入仅支持XLS或XLSX文件")
    header = None
    header_row_number = 0
    header_indexes = {}
    data_rows = []
    for raw_index, raw_row in enumerate(raw_rows, start=1):
        normalized = [text(cell) for cell in raw_row]
        if not any(normalized):
            continue
        if header is None:
            header = [STANDARD_BOM_IMPORT_LABEL_ALIASES.get(label, label) for label in normalized]
            header_row_number = raw_index
            duplicates = [
                label
                for label, count in Counter(header).items()
                if label in STANDARD_BOM_IMPORT_HEADER_LABEL_SET and count > 1
            ]
            if duplicates:
                raise ValueError(f"导入表头存在重复列：{'、'.join(duplicates)}")
            header_indexes = {label: index for index, label in enumerate(header) if label}
            combined_name_spec = "物料名称 / 规格" in header_indexes
            missing = [
                label
                for label in STANDARD_BOM_IMPORT_LABELS
                if label not in header_indexes
                and not (combined_name_spec and label in {"物料名称", "物料规格"})
                and label != "备注"
            ]
            if missing:
                raise ValueError(f"导入表缺少字段：{'、'.join(missing)}")
            continue
        source_fields = {
            label: normalized[index] if index < len(normalized) else ""
            for label, index in header_indexes.items()
            if label in STANDARD_BOM_IMPORT_RECOGNIZED_LABEL_SET
        }
        combined_index = header_indexes.get("物料名称 / 规格")
        if combined_index is not None:
            combined = normalized[combined_index] if combined_index < len(normalized) else ""
            full_name = text(source_fields.get("物料全称"))
            if full_name and combined == full_name:
                source_fields["物料名称"] = full_name
                source_fields["物料规格"] = ""
            elif full_name and combined.startswith(f"{full_name} / "):
                source_fields["物料名称"] = full_name
                source_fields["物料规格"] = combined[len(full_name) + 3:]
            else:
                name, separator, material_spec = combined.partition(" / ")
                source_fields["物料名称"] = full_name or name
                source_fields["物料规格"] = material_spec if separator else ""
        if any(text(value) for value in source_fields.values()):
            data_rows.append({"row_number": raw_index, "source_fields": source_fields})
    if header is None:
        raise ValueError("导入文件为空")
    if not data_rows:
        raise ValueError(f"表头位于第{header_row_number}行，但没有可导入的数据")
    if len(data_rows) > STANDARD_BOM_MAX_NODES:
        raise ValueError(f"单个标准BOM最多{STANDARD_BOM_MAX_NODES}个节点")

    stack_by_depth = {}
    sibling_counts = Counter()
    previous_depth = 0
    for index, row in enumerate(data_rows, start=1):
        source_fields = row["source_fields"]
        errors = []
        material_errors = []
        level = text(source_fields.get("层次"))
        match = re.fullmatch(r"(\.+)(\d+)", level)
        depth = len(match.group(1)) if match else 0
        if not match:
            errors.append("层次必须使用.1、..2、...3格式")
        elif int(match.group(2)) != depth:
            errors.append("层次数值必须和前面的点号数量一致")
        if depth and depth > previous_depth + 1:
            errors.append("层级不能跨级，必须先出现直属上级")
        if index == 1 and depth != 1:
            errors.append("第一条数据必须从.1开始")
        parent = stack_by_depth.get(depth - 1) if depth > 1 else None
        if depth > 1 and parent is None:
            errors.append("当前层级找不到直属上级")
        if depth:
            for stale_depth in [item for item in stack_by_depth if item >= depth]:
                stack_by_depth.pop(stale_depth, None)
            stack_by_depth[depth] = row
            previous_depth = depth

        client_id = f"import-row-{row['row_number']}"
        parent_client_id = parent.get("client_id", "") if parent else ""
        sibling_counts[parent_client_id] += 1
        material_code = text(source_fields.get("物料代码")).upper()
        material_name = text(source_fields.get("物料名称"))
        try:
            material_code = bounded_text(material_code, 128, "物料代码", required=True).upper()
        except ValueError as exc:
            errors.append(str(exc))
        try:
            material_name = bounded_text(material_name, 255, "物料名称")
        except ValueError as exc:
            material_errors.append(str(exc))
        try:
            material_spec = bounded_text(source_fields.get("物料规格"), 500, "物料规格")
            material_category = bounded_text(source_fields.get("物料分类"), 16, "物料分类")
            supply_type = bounded_text(source_fields.get("来源类型"), 16, "来源类型")
            unit = bounded_text(source_fields.get("单位"), 32, "单位")
            workshop_process = normalize_base_bom_workshop_processes(source_fields.get("车间工艺"))
            if material_category and material_category not in BASE_BOM_MATERIAL_CATEGORY_OPTIONS:
                raise ValueError(f"物料分类必须是{'、'.join(BASE_BOM_MATERIAL_CATEGORY_OPTIONS)}")
            if supply_type and supply_type not in BASE_BOM_SUPPLY_TYPE_OPTIONS:
                raise ValueError(f"来源类型必须是{'、'.join(BASE_BOM_SUPPLY_TYPE_OPTIONS)}")
        except ValueError as exc:
            material_errors.append(str(exc))
            material_spec = text(source_fields.get("物料规格"))[:500]
            material_category = text(source_fields.get("物料分类"))[:16]
            supply_type = text(source_fields.get("来源类型"))[:16]
            unit = text(source_fields.get("单位"))[:32]
            workshop_process = []
        try:
            quantity = normalize_standard_bom_quantity(
                source_fields.get("基本数量"),
                f"第{row['row_number']}行基本数量",
            )
        except ValueError as exc:
            errors.append(str(exc))
            quantity = Decimal("1.000000")
        material_extended_fields = {}
        for field, label, max_length, uppercase in STANDARD_BOM_IMPORT_MATERIAL_TEXT_FIELDS:
            try:
                value = bounded_text(source_fields.get(label), max_length, label)
                material_extended_fields[field] = value.upper() if uppercase else value
            except ValueError as exc:
                material_errors.append(str(exc))
                material_extended_fields[field] = text(source_fields.get(label))[:max_length]
        for field, label in STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS:
            try:
                material_extended_fields[field] = normalize_base_bom_decimal(
                    source_fields.get(label),
                    label,
                )
            except ValueError as exc:
                material_errors.append(str(exc))
                material_extended_fields[field] = None
        ancestor_material_codes = set(parent.get("ancestor_material_codes", ())) if parent else set()
        if parent and parent.get("material_code"):
            ancestor_material_codes.add(parent["material_code"])
        if material_code and material_code in ancestor_material_codes:
            errors.append("同一物料不能出现在自己的下级层级中")
        node_source_fields = {
            label: source_fields.get(label, "")
            for label in ("层次", "物料代码", "基本数量", "备注")
            if label in source_fields
        }
        try:
            source_model_fields = standard_bom_source_model_fields(node_source_fields)
        except ValueError as exc:
            errors.append(str(exc))
            source_model_fields = {}
        row.update({
            "client_id": client_id,
            "parent_client_id": parent_client_id,
            "depth": depth,
            "sort_order": sibling_counts[parent_client_id],
            "material_code": material_code,
            "material_name": material_name,
            "material_spec": material_spec,
            "material_category": material_category,
            "unit": unit,
            "supply_type": supply_type,
            "workshop_process": workshop_process,
            "material_status": "启用",
            "quantity": quantity,
            "remark": text(source_fields.get("备注"))[:5000],
            "ancestor_material_codes": tuple(sorted(ancestor_material_codes)),
            "source_model_fields": source_model_fields,
            "errors": errors,
            "material_errors": material_errors,
            **material_extended_fields,
        })
    return data_rows


def standard_bom_export_source_fields(node, depth, cumulative_quantity):
    material = node.material
    return {
        "层次": f"{'.' * depth}{depth}",
        "物料代码": material.material_code,
        "物料名称": material.material_name,
        "物料规格": material.material_spec,
        "物料分类": material.material_category,
        "来源类型": material.supply_type,
        "一级科目": material.subject_level_one,
        "二级科目": material.subject_level_two,
        "三级科目": material.subject_level_three,
        "单位": material.unit,
        "基本数量": decimal_quantity_to_text(node.quantity),
        "合计数量": decimal_quantity_to_text(cumulative_quantity),
        "车间工艺": base_bom_workshop_process_text(material.workshop_process),
        "备注": node.remark,
    }


def standard_bom_export_rows(bom):
    nodes, children_by_parent = standard_bom_tree_state(bom)
    rows = []
    visited = set()
    stack = [
        (node, 1, Decimal("1"))
        for node in reversed(children_by_parent.get(None, []))
    ]
    while stack:
        node, depth, parent_quantity = stack.pop()
        if node.pk in visited:
            raise ValueError("标准BOM层级存在循环，无法导出")
        visited.add(node.pk)
        cumulative_quantity = parent_quantity * node.quantity
        source_fields = standard_bom_export_source_fields(node, depth, cumulative_quantity)
        rows.append([source_fields[label] for label in STANDARD_BOM_EXPORT_LABELS])
        for child in reversed(children_by_parent.get(node.pk, [])):
            stack.append((child, depth + 1, cumulative_quantity))
    if len(visited) != len(nodes):
        raise ValueError("标准BOM存在无法定位上级的节点，无法导出")
    return rows


def standard_bom_export_xlsx(product, bom):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Protection, Side
    from openpyxl.utils import get_column_letter

    headers = list(STANDARD_BOM_EXPORT_LABELS)
    rows = standard_bom_export_rows(bom)
    workbook = Workbook()
    workbook.properties.title = standard_bom_export_filename(product)[:-5]
    worksheet = workbook.active
    worksheet.title = "产品BOM"
    worksheet.freeze_panes = "B2"
    worksheet.sheet_view.showGridLines = False

    header_fill = PatternFill("solid", fgColor="DCE8F5")
    header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="1F2937")
    value_font = Font(name="Microsoft YaHei", size=10, color="334155")
    border_side = Side(style="thin", color="D9E2EC")
    cell_border = Border(left=border_side, right=border_side, top=border_side, bottom=border_side)

    for column_index, label in enumerate(headers, start=1):
        cell = worksheet.cell(row=1, column=column_index, value=label)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = cell_border
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.protection = Protection(locked=True)
        worksheet.column_dimensions[get_column_letter(column_index)].width = STANDARD_BOM_EXPORT_COLUMN_WIDTHS.get(label, 16)
    worksheet.row_dimensions[1].height = 28

    for row_index, values in enumerate(rows, start=2):
        worksheet.row_dimensions[row_index].height = 22
        for column_index, (label, value) in enumerate(zip(headers, values), start=1):
            cell = worksheet.cell(row=row_index, column=column_index, value=text(value))
            cell.data_type = "s"
            cell.number_format = "@"
            cell.font = value_font
            cell.border = cell_border
            cell.alignment = Alignment(
                horizontal="center" if label in {"层次", "物料代码", "物料分类", "来源类型", "单位", "基本数量", "合计数量", "车间工艺"} else "left",
                vertical="center",
            )
            cell.protection = Protection(locked=False)

    last_row = max(1, len(rows) + 1)
    worksheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{last_row}"
    worksheet.protection.sheet = False

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue(), len(rows)


def standard_bom_import_template_xlsx():
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.workbook.defined_name import DefinedName

    instruction_rows = (
        ("字段", "表头", "填写说明", "示例"),
        ("层次", "必须保留", "使用.1、..2、...3表示层级，第一行必须为.1", ".1"),
        ("物料名称", "必须保留", "仅新增物料时使用且必填；代码已存在时忽略", "桌腿组件"),
        ("物料代码", "必须保留", "填写物料代码", "MAT-001"),
        ("物料规格", "必须保留", "仅新增物料时使用；代码已存在时忽略", "1200*600"),
        ("物料分类", "必须保留", "仅新增物料时使用；从下拉选项中选择", "组件"),
        ("来源类型", "必须保留", "仅新增物料时使用；从下拉选项中选择", "自制"),
        ("一级科目", "可选", "仅新增物料时使用；代码已存在时忽略", "组件"),
        ("二级科目", "可选", "仅新增物料时使用；代码已存在时忽略", "自制组件"),
        ("三级科目", "可选", "仅新增物料时使用；代码已存在时忽略", "钣金组件"),
        ("单位", "必须保留", "仅新增物料时使用；代码已存在时忽略", "件"),
        ("基本数量", "必须保留", "填写当前节点相对于直接上级的用量", "2"),
        ("合计数量", "可选", "系统自动计算；导入时忽略此列", "4"),
        ("车间工艺", "必须保留", "仅新增物料时使用；多个工艺按“ → ”分隔", "钣金下料 → 钣金折弯"),
        ("物料新代码（新BOM系统）", "可选", "仅新增物料时使用；代码已存在时忽略", "NBOM-001"),
        ("物料全称", "可选", "仅新增物料时使用；代码已存在时忽略", "讲台桌腿焊接组件"),
        ("物料简称", "可选", "仅新增物料时使用；代码已存在时忽略", "桌腿组件"),
        ("材料", "可选", "仅新增物料时使用；代码已存在时忽略", "Q235B"),
        ("净重", "可选", "仅新增物料时使用，填写非负数", "12.5"),
        ("毛重", "可选", "仅新增物料时使用，填写非负数", "13.2"),
        ("计时工时（时）", "可选", "仅新增物料时使用，填写非负数", "1.5"),
        ("计时工价（元）", "可选", "仅新增物料时使用，填写非负数", "35"),
        ("计件工时（时）", "可选", "仅新增物料时使用，填写非负数", "1.2"),
        ("计件工价（元）", "可选", "仅新增物料时使用，填写非负数", "28"),
        ("备注", "必须保留", "BOM节点备注，最多5000字", "用于桌腿组件"),
    )
    option_rows = (
        ("物料分类", "来源类型", "车间工艺"),
        ("组件", "自制", "钣金下料"),
        ("零件", "外购", "钣金折弯"),
        ("原材料", "委外", "钣金五金"),
        ("", "", "钣金焊接"),
        ("", "", "钣金喷塑"),
        ("", "", "木工"),
        ("", "", "装配"),
    )

    headers = list(STANDARD_BOM_IMPORT_TEMPLATE_LABELS)
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "产品BOM模板"
    worksheet.freeze_panes = "A2"
    option_sheet = workbook.create_sheet("填写说明")
    option_sheet.sheet_view.showGridLines = False
    option_sheet.sheet_view.zoomScale = 90

    header_fill = PatternFill("solid", fgColor="2563EB")
    header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="FFFFFF")
    for column_index, label in enumerate(headers, start=1):
        cell = worksheet.cell(row=1, column=column_index, value=label)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if label == "车间工艺":
            cell.comment = Comment("多个工艺请使用“ → ”连接，完整选项见填写说明页。", "产品档案")

    value_font = Font(name="Microsoft YaHei", size=10, color="334155")
    instruction_fill = PatternFill("solid", fgColor="EFF6FF")
    instruction_header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="1E3A8A")
    border_side = Side(style="thin", color="D9E2EC")
    cell_border = Border(left=border_side, right=border_side, top=border_side, bottom=border_side)
    for row_index, values in enumerate(instruction_rows, start=1):
        for column_index, value in enumerate(values, start=1):
            cell = option_sheet.cell(row=row_index, column=column_index, value=value)
            cell.font = instruction_header_font if row_index == 1 else value_font
            cell.fill = instruction_fill if row_index == 1 else PatternFill(fill_type=None)
            cell.border = cell_border
            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    for row_index, values in enumerate(option_rows, start=1):
        for column_index, value in enumerate(values, start=6):
            cell = option_sheet.cell(row=row_index, column=column_index, value=value)
            cell.font = instruction_header_font if row_index == 1 else value_font
            cell.fill = instruction_fill if row_index == 1 else PatternFill(fill_type=None)
            cell.border = cell_border
            cell.alignment = Alignment(horizontal="center", vertical="center")
    for column, width in {"A": 24, "B": 14, "C": 58, "D": 28, "F": 16, "G": 16, "H": 24}.items():
        option_sheet.column_dimensions[column].width = width
    option_sheet.freeze_panes = "A2"

    workbook.defined_names.add(DefinedName(
        "ProductBomMaterialCategories",
        attr_text="'填写说明'!$F$2:$F$4",
    ))
    workbook.defined_names.add(DefinedName(
        "ProductBomSupplyTypes",
        attr_text="'填写说明'!$G$2:$G$4",
    ))

    category_column = headers.index("物料分类") + 1
    category_validation = DataValidation(type="list", allow_blank=True)
    category_validation.formula1 = "=ProductBomMaterialCategories"
    category_validation.errorTitle = "选项错误"
    category_validation.error = "请从填写说明中的物料分类中选择"
    category_validation.showErrorMessage = True
    worksheet.add_data_validation(category_validation)
    category_validation.add(f"{get_column_letter(category_column)}2:{get_column_letter(category_column)}1001")

    supply_column = headers.index("来源类型") + 1
    supply_validation = DataValidation(type="list", allow_blank=True)
    supply_validation.formula1 = "=ProductBomSupplyTypes"
    supply_validation.errorTitle = "选项错误"
    supply_validation.error = "请从填写说明中的来源类型中选择"
    supply_validation.showErrorMessage = True
    worksheet.add_data_validation(supply_validation)
    supply_validation.add(f"{get_column_letter(supply_column)}2:{get_column_letter(supply_column)}1001")

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@csrf_exempt
def standard_bom_import_template(request):
    if request.method != "GET":
        return method_not_allowed()
    denied = bom_permission(request, edit=True)
    if denied is not None:
        return denied
    response = HttpResponse(
        standard_bom_import_template_xlsx(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        "attachment; filename=standard-bom-import-template.xlsx; "
        f"filename*=UTF-8''{quote('产品BOM导入模板.xlsx')}"
    )
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def append_standard_bom_import_error(rows, message):
    for row in rows:
        if message not in row["errors"]:
            row["errors"].append(message)


def standard_bom_material_field_present(field, value):
    if field == "workshop_process":
        return bool(value)
    if field in {item[0] for item in STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS}:
        return value is not None
    return bool(text(value))


def standard_bom_material_field_text(field, value):
    if field == "workshop_process":
        return base_bom_workshop_process_text(value)
    if field in {item[0] for item in STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS}:
        return optional_decimal_to_text(value)
    return text(value)


def build_standard_bom_import_plan(product, rows, *, lock=False):
    rows_by_code = {}
    for row in rows:
        code = row["material_code"]
        if code:
            rows_by_code.setdefault(code, []).append(row)
    material_codes = sorted(rows_by_code)
    materials_query = (
        ProductArchiveBaseBomMaterial.objects
        .annotate(import_material_code=Upper("material_code"))
        .filter(import_material_code__in=material_codes)
    )
    if lock:
        materials_query = materials_query.select_for_update()
    existing_by_code = {item.material_code.upper(): item for item in materials_query.order_by("id")}

    core_fields = (
        ("material_name", "物料名称"),
        ("material_spec", "物料规格"),
        ("material_category", "物料分类"),
        ("supply_type", "来源类型"),
        ("unit", "单位"),
        ("workshop_process", "车间工艺"),
    )
    material_fields = (
        *core_fields,
        *((field, label) for field, label, _max_length, _uppercase in STANDARD_BOM_IMPORT_MATERIAL_TEXT_FIELDS),
        *STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS,
    )
    material_plans = []
    material_plan_by_code = {}
    summary = {
        "currentNodeCount": ProductArchiveStandardBomNode.objects.filter(
            bom__product_id=product.pk,
        ).count(),
        "nodeCount": len(rows),
        "topLevelCount": sum(1 for row in rows if row["depth"] == 1),
        "materialCount": len(material_codes),
        "created": 0,
        "reused": 0,
        "unlinked": 0,
        "errorRows": 0,
        "recognizedFieldCount": len(STANDARD_BOM_IMPORT_RECOGNIZED_LABELS),
    }
    summary["nodeCountDelta"] = summary["nodeCount"] - summary["currentNodeCount"]
    imported_code_counts = Counter(row["material_code"] for row in rows if row["material_code"])
    current_code_counts = Counter(
        text(code).upper()
        for code in ProductArchiveStandardBomNode.objects.filter(
            bom__product_id=product.pk,
        ).values_list("material__material_code", flat=True)
        if text(code)
    )
    summary["unlinked"] = sum(
        max(0, count - imported_code_counts.get(code, 0))
        for code, count in current_code_counts.items()
    )
    for code in material_codes:
        code_rows = rows_by_code[code]
        representative = code_rows[0]
        existing = existing_by_code.get(code)
        desired_fields = {}
        if existing is None:
            action = "create"
            summary["created"] += 1
            for row in code_rows:
                for message in row.get("material_errors") or []:
                    append_standard_bom_import_error([row], message)
            for field, label in material_fields:
                values = {
                    standard_bom_material_field_text(field, row.get(field))
                    for row in code_rows
                    if standard_bom_material_field_present(field, row.get(field))
                }
                if len(values) > 1:
                    append_standard_bom_import_error(code_rows, f"同一物料代码的{label}不一致")
                if field == "workshop_process":
                    empty_value = []
                elif field in {item[0] for item in STANDARD_BOM_IMPORT_MATERIAL_DECIMAL_FIELDS}:
                    empty_value = None
                else:
                    empty_value = ""
                desired_fields[field] = next(
                    (
                        row[field]
                        for row in code_rows
                        if standard_bom_material_field_present(field, row.get(field))
                    ),
                    empty_value,
                )
            if desired_fields.get("net_weight") is not None and desired_fields.get("gross_weight") is None:
                try:
                    desired_fields["gross_weight"] = default_base_bom_gross_weight(
                        desired_fields["net_weight"]
                    )
                except ValueError as exc:
                    append_standard_bom_import_error(code_rows, str(exc))
            desired_fields["material_status"] = representative["material_status"]
            if not desired_fields["material_name"]:
                append_standard_bom_import_error(code_rows, "新增物料时物料名称必填")
        else:
            action = "reuse"
            summary["reused"] += 1
        plan = {
            "code": code,
            "existing": existing,
            "desired_fields": desired_fields,
            "action": action,
            "changes": [],
            "rows": code_rows,
        }
        material_plans.append(plan)
        material_plan_by_code[code] = plan

    for plan in material_plans:
        plan["shared_product_count"] = 0
        plan["shared_node_count"] = 0

    children_by_parent = Counter(row["parent_client_id"] for row in rows if row["parent_client_id"])
    for row in rows:
        material_plan = material_plan_by_code.get(row["material_code"])
        existing = material_plan.get("existing") if material_plan else None
        desired_fields = material_plan.get("desired_fields", {}) if material_plan else {}
        material_category = text(desired_fields.get("material_category")) or (
            text(existing.material_category) if existing is not None else ""
        )
        supply_type = text(desired_fields.get("supply_type")) or (
            text(existing.supply_type) if existing is not None else ""
        )
        if children_by_parent[row["client_id"]] or material_category == "组件":
            row["node_type"] = ProductArchiveStandardBomNode.NODE_COMPONENT
        elif material_category == "原材料":
            row["node_type"] = ProductArchiveStandardBomNode.NODE_MATERIAL
        elif supply_type == "外购":
            row["node_type"] = ProductArchiveStandardBomNode.NODE_PURCHASED
        else:
            row["node_type"] = ProductArchiveStandardBomNode.NODE_PART
    summary["errorRows"] = sum(1 for row in rows if row["errors"])
    return {
        "product": product,
        "rows": rows,
        "material_plans": material_plans,
        "material_plan_by_code": material_plan_by_code,
        "summary": summary,
        "has_errors": summary["errorRows"] > 0,
    }


def standard_bom_import_plan_fingerprint(plan):
    payload = {
        "rows": [
            {
                "rowNumber": row["row_number"],
                "parentClientId": row["parent_client_id"],
                "sourceFields": row["source_fields"],
            }
            for row in plan["rows"]
        ],
        "materials": [
            {
                "code": material_plan["code"],
                "existingId": material_plan["existing"].pk if material_plan["existing"] is not None else None,
                "action": material_plan["action"],
                "desiredFields": material_plan["desired_fields"],
            }
            for material_plan in plan["material_plans"]
        ],
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def standard_bom_import_preview_payload(plan, *, will_create_bom=False):
    action_labels = {
        "create": "新增物料",
        "reuse": "引用物料",
    }
    entries = []
    for row in plan["rows"]:
        material_plan = plan["material_plan_by_code"].get(row["material_code"], {})
        action = material_plan.get("action", "reuse")
        existing = material_plan.get("existing")
        desired_fields = material_plan.get("desired_fields", {})

        def effective_value(field):
            imported_value = desired_fields.get(field)
            if standard_bom_material_field_present(field, imported_value):
                return imported_value
            return getattr(existing, field, imported_value) if existing is not None else imported_value

        entries.append({
            "rowNumber": row["row_number"],
            "level": text(row["source_fields"].get("层次")),
            "depth": row["depth"],
            "parentRowNumber": int(row["parent_client_id"].replace("import-row-", "") or 0) if row["parent_client_id"] else None,
            "materialCode": row["material_code"],
            "materialName": standard_bom_material_field_text("material_name", effective_value("material_name")),
            "materialSpec": standard_bom_material_field_text("material_spec", effective_value("material_spec")),
            "quantity": optional_decimal_to_text(row["quantity"]),
            "unit": standard_bom_material_field_text("unit", effective_value("unit")),
            "supplyType": standard_bom_material_field_text("supply_type", effective_value("supply_type")),
            "nodeType": row["node_type"],
            "nodeTypeLabel": STANDARD_BOM_NODE_TYPE_LABELS.get(row["node_type"], row["node_type"]),
            "materialAction": action,
            "materialActionLabel": action_labels[action],
            "changes": list(material_plan.get("changes") or []),
            "sharedProductCount": int(material_plan.get("shared_product_count") or 0),
            "sharedNodeCount": int(material_plan.get("shared_node_count") or 0),
            "errors": list(row["errors"]),
            "sourceFields": dict(row["source_fields"]),
        })
    return {
        "hasErrors": plan["has_errors"],
        "willCreateBom": bool(will_create_bom),
        "fingerprint": standard_bom_import_plan_fingerprint(plan),
        "columns": [label for _key, label in STANDARD_BOM_IMPORT_COLUMNS],
        "summary": dict(plan["summary"]),
        "entries": entries,
    }


def apply_standard_bom_import_plan(request, bom, plan):
    user_id, user_name = base_bom_request_creator(request)
    material_by_code = {}
    changed_material_count = 0
    for material_plan in plan["material_plans"]:
        existing = material_plan["existing"]
        desired_fields = material_plan["desired_fields"]
        if existing is None:
            material = ProductArchiveBaseBomMaterial.objects.create(
                material_code=material_plan["code"],
                created_by=user_id,
                created_by_name=user_name,
                updated_by=user_id,
                updated_by_name=user_name,
                **desired_fields,
            )
            changed_material_count += 1
        else:
            material = existing
        material_by_code[material_plan["code"]] = material

    bom.nodes.all().delete()
    created_by_client_id = {}
    for row in plan["rows"]:
        parent = created_by_client_id.get(row["parent_client_id"])
        node = ProductArchiveStandardBomNode.objects.create(
            bom=bom,
            parent=parent,
            material=material_by_code[row["material_code"]],
            node_type=row["node_type"],
            quantity=row["quantity"],
            sort_order=row["sort_order"],
            remark=row["remark"],
            **row["source_model_fields"],
        )
        created_by_client_id[row["client_id"]] = node
    return {
        "changedMaterialCount": changed_material_count,
        "nodeCount": len(created_by_client_id),
    }


@csrf_exempt
def standard_bom_export(request):
    if request.method != "GET":
        return method_not_allowed()
    product_id = text(request.GET.get("productId"))
    if not product_id:
        return bad_request("productId 必填")
    product, denied = standard_bom_product_for_request(request, product_id, edit=True)
    if denied is not None:
        return denied
    bom = ProductArchiveStandardBom.objects.filter(product_id=product.pk).first()
    if bom is None:
        return bad_request("当前产品暂无标准BOM", status=404)
    # File names and workbook metadata must also respect the caller's live field permissions.
    directory_row = product_field_permissions_for_item(request, product) or {}
    for attr, key in [('name', 'name'), ('short_name', 'shortName'), ('model', 'model'), ('kingdee_code', 'kingdeeCode')]:
        setattr(product, attr, str(directory_row.get(key) or ''))
    try:
        content, node_count = standard_bom_export_xlsx(product, bom)
    except ValueError as exc:
        return bad_request(str(exc), status=409)
    filename = standard_bom_export_filename(product)
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f"attachment; filename=BOM.xlsx; filename*=UTF-8''{quote(filename)}"
    )
    response["Cache-Control"] = "no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["X-BOM-Node-Count"] = str(node_count)
    return response


@csrf_exempt
def standard_bom_import(request):
    if request.method != "POST":
        return method_not_allowed()
    product_id = text(request.POST.get("productId"))
    product, denied = standard_bom_product_for_request(request, product_id, edit=True)
    if denied is not None:
        return denied
    action = text(request.POST.get("action") or "preview")
    if action not in {"preview", "confirm"}:
        return bad_request("导入操作类型无效")
    try:
        rows = standard_bom_import_rows_from_upload(
            (request.FILES.getlist("files") or request.FILES.getlist("file") or [None])[0]
        )
    except (ElementTree.ParseError, ValueError) as exc:
        return bad_request(str(exc))

    current_bom = ProductArchiveStandardBom.objects.filter(product_id=product.pk).first()
    if action == "preview":
        plan = build_standard_bom_import_plan(product, rows)
        return json_response({
            "ok": True,
            "productRevision": item_revision(product),
            "bomRevision": item_revision(current_bom) if current_bom is not None else "",
            "preview": standard_bom_import_preview_payload(
                plan,
                will_create_bom=current_bom is None,
            ),
        })

    product_revision = text(request.POST.get("productRevision"))
    bom_revision = text(request.POST.get("bomRevision"))
    preview_fingerprint = text(request.POST.get("previewFingerprint"))
    if not product_revision:
        return bad_request("缺少产品修订号，请重新解析预览", status=409)
    if not preview_fingerprint:
        return bad_request("缺少导入预览校验，请重新解析预览", status=409)
    try:
        with transaction.atomic():
            product = ProductArchiveProduct.objects.select_for_update().filter(pk=product.pk).first()
            if product is None or product.deleted_at is not None:
                return bad_request("产品不存在或已删除", status=409)
            if product_revision != item_revision(product):
                return bad_request("产品已被其他用户更新，请重新解析预览", status=409)
            bom = (
                ProductArchiveStandardBom.objects.select_for_update()
                .filter(product_id=product.pk)
                .first()
            )
            if bom is not None:
                if not bom_revision:
                    return bad_request("缺少BOM修订号，请重新解析预览", status=409)
                if bom_revision != item_revision(bom):
                    return bad_request("标准BOM已被其他用户更新，请重新解析预览", status=409)
            elif bom_revision:
                return bad_request("标准BOM状态已变化，请重新解析预览", status=409)
            plan = build_standard_bom_import_plan(product, rows, lock=True)
            preview = standard_bom_import_preview_payload(plan, will_create_bom=bom is None)
            if preview_fingerprint != preview["fingerprint"]:
                return bad_request("导入文件或物料资料已变化，请重新解析预览", status=409)
            if plan["has_errors"]:
                return json_response({
                    "ok": False,
                    "error": "导入文件存在错误，请修改后重新解析",
                    "message": "导入文件存在错误，请修改后重新解析",
                    "preview": preview,
                }, status=400)
            user_id, user_name = base_bom_request_creator(request)
            if bom is None:
                bom = ProductArchiveStandardBom.objects.create(
                    product=product,
                    created_by=user_id,
                    created_by_name=user_name,
                    updated_by=user_id,
                    updated_by_name=user_name,
                )
            result = apply_standard_bom_import_plan(request, bom, plan)
            bom.updated_by = user_id
            bom.updated_by_name = user_name
            bom.save()
            product.save(update_fields=["updated_at"])
            target_name = archive_item_history_name("product", product)
            history_item = record_archive_history(
                request,
                "product",
                product.pk,
                "导入标准BOM",
                archive_history_summary(
                    f"导入标准BOM「{target_name}」",
                    [
                        archive_history_detail_line("节点数", result["nodeCount"]),
                        archive_history_detail_line("物料数", plan["summary"]["materialCount"]),
                    ],
                ),
                target_name,
            )
            response_item = standard_bom_to_dict(bom, request=request, include_structure=True)
    except IntegrityError:
        return bad_request("导入数据与现有物料代码或图号冲突，请重新解析预览", status=409)
    return json_response({
        "ok": True,
        "productRevision": item_revision(product),
        "item": response_item,
        "summary": {
            **plan["summary"],
            **result,
        },
        "preview": preview,
        "historyItems": [history_to_dict(history_item, request)],
    })


@csrf_exempt
def standard_bom(request):
    if request.method == "GET":
        product_id = text(request.GET.get("productId"))
        if not product_id:
            return bad_request("productId 必填")
        product, denied = standard_bom_product_for_request(request, product_id)
        if denied is not None:
            return denied
        bom = ProductArchiveStandardBom.objects.filter(product_id=product.pk).first()
        return json_response({
            "ok": True,
            "product": standard_bom_product_payload(product, request),
            "productRevision": item_revision(product),
            "item": standard_bom_to_dict(bom, request=request, include_structure=True) if bom is not None else None,
        })
    if request.method not in {"POST", "PATCH", "PUT"}:
        return method_not_allowed()
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    product_id = text(payload.get("productId"))
    product, denied = standard_bom_product_for_request(request, product_id, edit=True)
    if denied is not None:
        return denied
    product_revision = text(payload.get("productRevision"))
    if not product_revision:
        return bad_request("缺少产品修订号，请刷新后重试", status=409)
    node_rows = None
    children_by_parent = None
    if request.method == "POST" and "nodes" in payload:
        try:
            node_rows, children_by_parent = normalize_standard_bom_node_rows(payload.get("nodes"))
            validate_standard_bom_materials(node_rows)
        except RuntimeError as exc:
            return bad_request(str(exc), status=409)
        except ValueError as exc:
            return bad_request(str(exc))
    user_id, user_name = base_bom_request_creator(request)
    if request.method == "POST":
        try:
            with transaction.atomic():
                product = ProductArchiveProduct.objects.select_for_update().filter(pk=product.pk).first()
                if product is None or product.deleted_at is not None:
                    return bad_request("产品不存在或已删除", status=409)
                if product_revision != item_revision(product):
                    return bad_request("产品已被其他用户更新，请刷新后重试", status=409)
                if ProductArchiveStandardBom.objects.filter(product_id=product.pk).exists():
                    return bad_request("该产品已经存在标准BOM，请直接编辑", status=409)
                bom = ProductArchiveStandardBom.objects.create(
                    product=product,
                    remark=bounded_text(payload.get("remark"), 5000, "备注"),
                    created_by=user_id,
                    created_by_name=user_name,
                    updated_by=user_id,
                    updated_by_name=user_name,
                )
                if node_rows is not None:
                    materials = validate_standard_bom_materials(node_rows, lock=True)
                    replace_standard_bom_nodes(bom, node_rows, children_by_parent, materials)
                product.save(update_fields=["updated_at"])
                target_name = archive_item_history_name("product", product)
                history_item = record_archive_history(
                    request,
                    "product",
                    product.pk,
                    "创建标准BOM",
                    archive_history_summary(f"创建标准BOM「{target_name}」"),
                    target_name,
                )
                response_item = standard_bom_to_dict(bom, request=request, include_structure=True)
        except IntegrityError:
            return bad_request("该产品已经存在标准BOM，请刷新后直接编辑", status=409)
        except RuntimeError as exc:
            return bad_request(str(exc), status=409)
        except ValueError as exc:
            return bad_request(str(exc))
        return json_response({
            "ok": True,
            "productRevision": item_revision(product),
            "item": response_item,
            "historyItems": [history_to_dict(history_item, request)],
        }, status=201)

    bom_revision = text(payload.get("revision"))
    if not bom_revision:
        return bad_request("缺少BOM修订号，请刷新后重试", status=409)
    try:
        node_rows, children_by_parent = normalize_standard_bom_node_rows(payload.get("nodes"))
        allowed_deleted_material_ids = set(
            ProductArchiveStandardBomNode.objects.filter(
                bom__product_id=product.pk,
            ).values_list("material_id", flat=True)
        )
        validate_standard_bom_materials(
            node_rows,
            allowed_deleted_material_ids=allowed_deleted_material_ids,
        )
        remark = bounded_text(payload.get("remark"), 5000, "备注") if "remark" in payload else None
    except RuntimeError as exc:
        return bad_request(str(exc), status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    try:
        with transaction.atomic():
            product = ProductArchiveProduct.objects.select_for_update().filter(pk=product.pk).first()
            if product is None or product.deleted_at is not None:
                return bad_request("产品不存在或已删除", status=409)
            bom = (
                ProductArchiveStandardBom.objects.select_for_update()
                .filter(product_id=product.pk)
                .first()
            )
            if bom is None:
                return bad_request("标准BOM不存在，请先创建", status=404)
            if product_revision != item_revision(product) or bom_revision != item_revision(bom):
                return bad_request("标准BOM已被其他用户更新，请刷新后重试", status=409)
            allowed_deleted_material_ids = set(
                bom.nodes.values_list("material_id", flat=True)
            )
            materials = validate_standard_bom_materials(
                node_rows,
                lock=True,
                allowed_deleted_material_ids=allowed_deleted_material_ids,
            )
            replace_standard_bom_nodes(bom, node_rows, children_by_parent, materials)
            if remark is not None:
                bom.remark = remark
            bom.updated_by = user_id
            bom.updated_by_name = user_name
            bom.save()
            product.save(update_fields=["updated_at"])
            target_name = archive_item_history_name("product", product)
            history_item = record_archive_history(
                request,
                "product",
                product.pk,
                "保存标准BOM",
                archive_history_summary(
                    f"保存标准BOM「{target_name}」",
                    [archive_history_detail_line("节点数", len(node_rows))],
                ),
                target_name,
            )
            response_item = standard_bom_to_dict(bom, request=request, include_structure=True)
    except RuntimeError as exc:
        return bad_request(str(exc), status=409)
    except ValueError as exc:
        return bad_request(str(exc))
    return json_response({
        "ok": True,
        "productRevision": item_revision(product),
        "item": response_item,
        "historyItems": [history_to_dict(history_item, request)],
    })


@csrf_exempt
def product_bom_combinations(request):
    if request.method != "POST":
        return method_not_allowed()
    denied = bom_permission(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    product_id = text(payload.get("productId"))
    product_revision = text(payload.get("productRevision"))
    if not product_id or not product_revision:
        return bad_request("productId 和 productRevision 必填")
    try:
        fields = normalize_product_bom_combination_payload(payload)
    except ValueError as exc:
        return bad_request(str(exc))
    bom_group, denied = resolve_product_bom_group_for_combination(request, fields["bom_group_id"])
    if denied is not None:
        return denied
    product = ProductArchiveProduct.objects.filter(pk=product_id_int(product_id), deleted_at__isnull=True).first()
    if product is None:
        return bad_request("关联产品不存在或已删除")
    denied = require_product_managed_domain_access(request, item=product)
    if denied is not None:
        return denied
    user_id, user_name = base_bom_request_creator(request)
    with transaction.atomic():
        product = ProductArchiveProduct.objects.select_for_update().filter(pk=product.pk).first()
        if product is None or product.deleted_at is not None:
            return bad_request("关联产品不存在或已删除", status=409)
        if product_revision != item_revision(product):
            return bad_request("产品已被其他用户更新，请刷新后重试", status=409)
        material_ids = [item["material_id"] for item in fields["items"]]
        available_material_ids = set(product_bom_available_quantities(product))
        active_material_ids = set(
            ProductArchiveBaseBomMaterial.objects.filter(
                pk__in=material_ids,
                deleted_at__isnull=True,
            ).values_list("pk", flat=True)
        )
        missing_ids = [
            item_id
            for item_id in material_ids
            if item_id not in available_material_ids or item_id not in active_material_ids
        ]
        if missing_ids:
            return bad_request(f"组合物料必须来自当前产品BOM：{', '.join(str(item_id) for item_id in missing_ids[:5])}")
        next_sort_order = (
            ProductArchiveProductBomCombination.objects.filter(product_id=product.pk, bom_group=bom_group)
            .order_by("-sort_order")
            .values_list("sort_order", flat=True)
            .first()
            or 0
        )
        combination = ProductArchiveProductBomCombination.objects.create(
            product_id=product.pk,
            bom_group=bom_group,
            name=fields["name"],
            remark=fields["remark"],
            sort_order=next_sort_order + 1,
            created_by=user_id,
            created_by_name=user_name,
            updated_by=user_id,
            updated_by_name=user_name,
        )
        ProductArchiveProductBomCombinationItem.objects.bulk_create([
            ProductArchiveProductBomCombinationItem(
                combination=combination,
                material_id=item["material_id"],
                quantity=item["quantity"],
                sort_order=index + 1,
            )
            for index, item in enumerate(fields["items"])
        ])
        product.save(update_fields=["updated_at"])
        target_name = archive_item_history_name("product", product)
        summary = archive_history_summary(
            f"新增BOM组合「{target_name}」",
            [archive_history_detail_line("BOM组合", fields["name"])],
        )
        history_item = record_archive_history(
            request,
            "product",
            product.pk,
            "新增BOM组合",
            summary,
            target_name,
        )
        product_payload = product_detail_to_dict(
            product,
            field_permissions=product_field_permissions_for_item(request, product),
            request=request,
        )
        combination_payload = product_bom_combination_to_dict(combination, request=request)
    return json_response({
        "ok": True,
        "product": product_payload,
        "item": combination_payload,
        "historyItems": [history_to_dict(history_item, request)],
    }, status=201)


@csrf_exempt
def product_bom_combination_detail(request, pk):
    if request.method not in {"PATCH", "PUT", "DELETE"}:
        return method_not_allowed()
    denied = bom_permission(request)
    if denied is not None:
        return denied
    payload = parse_body(request)
    if payload is None:
        return bad_request("请求数据格式错误")
    combination = ProductArchiveProductBomCombination.objects.select_related("product", "bom_group").filter(pk=pk).first()
    if combination is None:
        return bad_request("BOM组合不存在", status=404)
    denied = require_product_bom_combination_permission(request, combination)
    if denied is not None:
        return denied
    denied = require_product_managed_domain_access(request, item=combination.product)
    if denied is not None:
        return denied
    product_revision = text(payload.get("productRevision"))
    combination_revision = text(payload.get("revision") or payload.get("combinationRevision"))
    if not product_revision or not combination_revision:
        return bad_request("缺少产品或组合修订号，请刷新后重试", status=409)
    fields = None
    if request.method != "DELETE":
        try:
            fields = normalize_product_bom_combination_payload(payload)
        except ValueError as exc:
            return bad_request(str(exc))
        bom_group, denied = resolve_product_bom_group_for_combination(
            request,
            fields["bom_group_id"] or str(combination.bom_group_id or ""),
        )
        if denied is not None:
            return denied
    else:
        bom_group = None
    user_id, user_name = base_bom_request_creator(request)
    with transaction.atomic():
        combination = ProductArchiveProductBomCombination.objects.select_for_update(of=("self",)).select_related("product", "bom_group").filter(pk=pk).first()
        if combination is None:
            return bad_request("BOM组合不存在", status=404)
        denied = require_product_bom_combination_permission(request, combination)
        if denied is not None:
            return denied
        product = ProductArchiveProduct.objects.select_for_update().filter(pk=combination.product.pk).first()
        if product is None or product.deleted_at is not None:
            return bad_request("关联产品不存在或已删除", status=409)
        if product_revision != item_revision(product) or combination_revision != item_revision(combination):
            return bad_request("BOM组合已被其他用户更新，请刷新后重试", status=409)
        action = "删除BOM组合"
        detail_name = combination.name
        if request.method == "DELETE":
            combination.delete()
        else:
            material_ids = [item["material_id"] for item in fields["items"]]
            existing_material_ids = set(
                ProductArchiveProductBomCombinationItem.objects.filter(
                    combination=combination,
                ).values_list("material_id", flat=True)
            )
            materials = {
                item.pk: item
                for item in ProductArchiveBaseBomMaterial.objects.select_for_update()
                .filter(pk__in=material_ids)
            }
            available_material_ids = set(product_bom_available_quantities(product))
            missing_ids = [
                item_id
                for item_id in material_ids
                if item_id not in materials
                or (
                    (
                        item_id not in available_material_ids
                        or materials[item_id].deleted_at is not None
                    )
                    and item_id not in existing_material_ids
                )
            ]
            if missing_ids:
                return bad_request(f"组合物料必须来自当前产品BOM：{', '.join(str(item_id) for item_id in missing_ids[:5])}")
            combination.name = fields["name"]
            combination.remark = fields["remark"]
            combination.bom_group = bom_group
            combination.updated_by = user_id
            combination.updated_by_name = user_name
            combination.save()
            ProductArchiveProductBomCombinationItem.objects.filter(combination=combination).delete()
            ProductArchiveProductBomCombinationItem.objects.bulk_create([
                ProductArchiveProductBomCombinationItem(
                    combination=combination,
                    material_id=item["material_id"],
                    quantity=item["quantity"],
                    sort_order=index + 1,
                )
                for index, item in enumerate(fields["items"])
            ])
            action = "编辑BOM组合"
            detail_name = fields["name"]
        product.save(update_fields=["updated_at"])
        target_name = archive_item_history_name("product", product)
        summary = archive_history_summary(
            f"{action}「{target_name}」",
            [archive_history_detail_line("BOM组合", detail_name)],
        )
        history_item = record_archive_history(
            request,
            "product",
            product.pk,
            action,
            summary,
            target_name,
        )
        product_payload = product_detail_to_dict(
            product,
            field_permissions=product_field_permissions_for_item(request, product),
            request=request,
        )
    return json_response({
        "ok": True,
        "product": product_payload,
        "historyItems": [history_to_dict(history_item, request)],
    })


def product_bom_combination_rows_to_dicts(product, request=None):
    if product is None:
        return []
    queryset = ProductArchiveProductBomCombination.objects.filter(product_id=product.pk).select_related("bom_group", "product")
    if request is not None and not request_is_product_archive_admin(request):
        accessible_ids = [group.pk for group in accessible_bom_groups_for_request(request)]
        if not accessible_ids:
            return []
        queryset = queryset.filter(bom_group_id__in=accessible_ids)
    combinations = list(queryset.order_by("bom_group__sort_order", "sort_order", "id"))
    if not combinations:
        return []
    items_by_combination_id = {}
    items = (
        ProductArchiveProductBomCombinationItem.objects
        .select_related("material")
        .filter(combination_id__in=[item.pk for item in combinations])
        .order_by("sort_order", "id")
    )
    for item in items:
        items_by_combination_id.setdefault(item.combination_id, []).append(item)
    for combination in combinations:
        combination.prefetched_items = items_by_combination_id.get(combination.pk, [])
    available_quantities = product_bom_available_quantities(product)
    return [
        product_bom_combination_to_dict(
            combination,
            request=request,
            available_quantities=available_quantities,
        )
        for combination in combinations
    ]
