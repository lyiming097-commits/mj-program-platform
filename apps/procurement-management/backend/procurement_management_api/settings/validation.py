from __future__ import annotations

from copy import deepcopy
import math


from .assignment_categories import assignment_category_nodes, category_needs_purchaser
from ..shared.errors import require
from .defaults import default_data
from .resolver import merge_data


LIST_KEYS = {
    "demandTypes",
    "materialTypes",
}
NUMBER_GROUPS = {
    "nodeDays": {"min": 0, "max": 3650},
    "reminderRules": {"min": 0, "max": 365},
    "targetDateRules": {"min": 0, "max": 3650},
}


def _text(value):
    return str(value or "").strip()


def _copy(value):
    return deepcopy(value)


def _normalize_option_list(items, key):
    require(isinstance(items, list), f"{key} 必须是列表")
    result, seen = [], set()
    for index, item in enumerate(items):
        require(isinstance(item, dict), f"{key} 第 {index + 1} 项格式无效")
        option_id = _text(item.get("id")) or f"{key}-{index + 1}"
        require(isinstance(item.get("enabled", True), bool), f"{key} 的启用值必须是布尔值")
        label = _text(item.get("label"))
        require(label, f"{key} 第 {index + 1} 项缺少显示名称")
        require(len(label) <= 100, f"{key} 第 {index + 1} 项名称过长")
        require(option_id not in seen, f"{key} 存在重复标识")
        seen.add(option_id)
        try:
            sort_order = int(item.get("sortOrder", index))
        except (TypeError, ValueError):
            require(False, f"{key} 第 {index + 1} 项排序值无效")
        require(0 <= sort_order <= 2_147_483_647, f"{key} 第 {index + 1} 项排序值无效")
        result.append({"id": option_id, "label": label, "enabled": item.get("enabled", True), "sortOrder": sort_order, **({"system": True} if item.get("system") else {})})
    labels = [row["label"] for row in result if row["enabled"]]
    require(len(labels) == len(set(labels)), f"{key} 存在重复启用名称")
    return result


def _normalize_number_map(values, key):
    require(isinstance(values, dict), f"{key} 必须是对象")
    bounds = NUMBER_GROUPS[key]
    result = {}
    for name, value in values.items():
        require(name in default_data()["workflow"][key], f"{key}.{name} 不支持")
        require(not isinstance(value, bool), f"{key}.{name} 必须是整数")
        try:
            number = float(value)
        except (TypeError, ValueError):
            require(False, f"{key}.{name} 必须是数字")
        require(math.isfinite(number) and number.is_integer(), f"{key}.{name} 必须是整数")
        number = int(number)
        require(bounds["min"] <= number <= bounds["max"], f"{key}.{name} 超出允许范围")
        result[str(name)] = number
    return result


def _normalize_data(data, *, ctx, previous=None):
    require(isinstance(data, dict), "配置快照必须是对象")
    allowed = {"schemaVersion", "options", "productRules", "workflow", "supplier"}
    options = data.get("options")
    option_keys = set(options) if isinstance(options, dict) else set()
    removed = sorted(set(data).intersection({"finance", "orders", "warehouse"})
                     | option_keys.intersection({"purchaseExpenseCategories", "paymentMethods", "paymentTerms", "invoiceTypes"}))
    require(not removed, "以下设置已移除，不能再维护：" + "、".join(removed), code="SETTINGS_SECTION_REMOVED")
    require(not (set(data) - allowed), "配置快照包含不支持的字段")
    shape = default_data()
    for group in allowed - {"schemaVersion"}:
        if group in data:
            require(isinstance(data[group], dict), f"{group} 必须是对象")
            require(set(data[group]) <= set(shape[group]), f"{group} 包含不支持的字段")
            for key, value in data[group].items():
                if isinstance(shape[group].get(key), dict):
                    require(isinstance(value, dict), f"{group}.{key} 必须是对象")
    for group in NUMBER_GROUPS:
        if group in data.get("workflow", {}):
            _normalize_number_map(data["workflow"][group], group)
    source = merge_data(default_data(), data)
    if "categoryPurchasers" in data.get("productRules", {}):
        source["productRules"]["categoryPurchasers"] = _copy(data["productRules"]["categoryPurchasers"])
    elif previous:
        source["productRules"]["categoryPurchasers"] = _copy(
            ((previous or {}).get("productRules") or {}).get("categoryPurchasers", [])
        )
    if "materialPurchasers" not in data.get("productRules", {}) and previous:
        source["productRules"]["materialPurchasers"] = _copy(previous.get("productRules", {}).get("materialPurchasers", []))
    source["schemaVersion"] = 2

    options = source.get("options") or {}
    require(isinstance(options, dict), "options 必须是对象")
    for key in LIST_KEYS:
        source["options"][key] = _normalize_option_list(options.get(key, []), key)
        old_rows = ((previous or {}).get("options") or {}).get(key, []) if isinstance(previous, dict) else []
        source["options"][key] = _preserve_removed_rows(source["options"][key], old_rows)

    product_rules = source.get("productRules") or {}
    require(isinstance(product_rules, dict), "productRules 必须是对象")
    source["productRules"] = {}

    category_assignments = product_rules.get("categoryPurchasers", [])
    require(isinstance(category_assignments, list), "分类采购负责人规则必须是列表")
    nodes = assignment_category_nodes(include_non_purchasing=True)
    active_categories = {(row["level"], row["categoryId"]) for row in nodes
                         if category_needs_purchaser(row["categoryPath"])}
    excluded_categories = {(row["level"], row["categoryId"]) for row in nodes
                           if not category_needs_purchaser(row["categoryPath"])}
    previous_categories = (previous or {}).get("productRules", {}).get("categoryPurchasers", [])
    previous_by_key = {
        (int(row["level"]), int(row["categoryId"])): row
        for row in previous_categories
        if isinstance(row, dict) and str(row.get("level", "")).isdigit()
        and str(row.get("categoryId", "")).isdigit()
    }
    employees = {str(row.get("userId") or row.get("id")) for row in ctx.employees if isinstance(row, dict)}
    normalized_categories, seen_categories = [], set()
    for index, row in enumerate(category_assignments):
        require(isinstance(row, dict), f"分类负责人规则第 {index + 1} 项格式无效")
        try:
            level, category_id = int(row.get("level")), int(row.get("categoryId"))
        except (TypeError, ValueError):
            require(False, f"分类负责人规则第 {index + 1} 项分类标识无效")
        user_id = _text(row.get("userId"))
        key = (level, category_id)
        require(level in (1, 2, 3) and category_id > 0 and user_id,
                f"分类负责人规则第 {index + 1} 项缺少标识")
        unchanged = {"categoryId": category_id, "level": level, "userId": user_id} == previous_by_key.get(key)
        if key in excluded_categories:
            require(unchanged, "配套工程无需配置采购负责人")
            # Old clients may echo an unchanged retired rule. Drop it on save;
            # its original value remains in the normal settings audit snapshot.
            continue
        require(key in active_categories or unchanged, "仅可配置已同步且启用的一级至三级分类")
        require(unchanged or user_id in employees, "采购负责人不存在、已离职或账号已停用")
        require(key not in seen_categories, "同一分类只能配置一名采购负责人")
        seen_categories.add(key)
        if not unchanged:
            ctx.employee(user_id, business=True)
            require(bool(ctx.employee_roles(user_id).intersection({"admin", "supervisor", "purchaser"})), "采购负责人需要采购岗位资格")
        normalized_categories.append({"categoryId": category_id, "level": level, "userId": user_id})
    normalized_categories.extend(
        _copy(row) for key, row in previous_by_key.items()
        if key not in seen_categories and key not in active_categories and key not in excluded_categories
    )
    source["productRules"]["categoryPurchasers"] = normalized_categories
    from uuid import UUID
    from ..catalogs.models import Item
    material_rules = product_rules.get("materialPurchasers", [])
    require(isinstance(material_rules, list) and len(material_rules) <= 5000, "固定物料规则必须是列表且不超过 5000 项")
    normalized_materials, seen_materials = [], set()
    previous_materials = {row['itemId']: row['userIds'] for row in (previous or {}).get('productRules', {}).get('materialPurchasers', [])}
    for row in material_rules:
        require(isinstance(row, dict) and set(row) <= {'itemId', 'userIds'}, "固定物料规则格式无效")
        try:
            item_id = str(UUID(str(row.get('itemId'))))
        except (ValueError, TypeError, AttributeError):
            require(False, "固定物料标识无效")
        users = row.get('userIds')
        require(isinstance(users, list) and 0 < len(users) <= 100 and all(isinstance(user, str) and user.strip() and len(user) <= 64 for user in users), "每种固定物料须配置有效的允许采购名单")
        require(len(set(users)) == len(users), "允许采购人员不能重复")
        require(item_id not in seen_materials, "同一物料只能配置一条规则")
        unchanged = sorted(users) == sorted(previous_materials.get(item_id, []))
        require(Item.objects.filter(pk=item_id).exists(), "固定物料不存在")
        if not unchanged:
            require(Item.objects.filter(pk=item_id, enabled=True).exists(), "不能新增已停用物料规则")
            for user in users:
                ctx.employee(user, business=True)
        normalized_materials.append({'itemId': item_id, 'userIds': sorted(users)})
        seen_materials.add(item_id)
    source['productRules']['materialPurchasers'] = sorted(normalized_materials, key=lambda row: row['itemId'])

    workflow = source.get("workflow") or {}
    require(isinstance(workflow, dict), "workflow 必须是对象")
    source["workflow"] = {
        "nodeDays": _normalize_number_map(workflow.get("nodeDays", {}), "nodeDays"),
        "reminderRules": _normalize_number_map(workflow.get("reminderRules", {}), "reminderRules"),
        "targetDateRules": _normalize_number_map(workflow.get("targetDateRules", {}), "targetDateRules"),
    }

    supplier = source.get("supplier") or {}
    require(isinstance(supplier, dict), "supplier 必须是对象")
    statuses = supplier.get("statuses", [])
    supplier_statuses = _normalize_option_list(statuses, "supplier.statuses")
    old_supplier_statuses = ((previous or {}).get("supplier") or {}).get("statuses", []) if isinstance(previous, dict) else []
    matching = supplier.get("matching") or {}
    require(isinstance(matching, dict) and set(matching) <= set(default_data()["supplier"]["matching"]), "供应商匹配规则无效")
    require(all(isinstance(value, bool) for value in matching.values()), "供应商匹配规则必须是布尔值")
    source["supplier"] = {"statuses": _preserve_removed_rows(supplier_statuses, old_supplier_statuses), "matching": {key: matching.get(key, default_data()["supplier"]["matching"][key]) for key in default_data()["supplier"]["matching"]}}
    return source


def normalize_global(data, *, ctx, previous=None):
    return _normalize_data(data, ctx=ctx, previous=previous)


def _preserve_removed_rows(rows, previous):
    """Keep omitted option rows as disabled historical values."""
    existing = {str(row.get("id")) for row in rows if isinstance(row, dict)}
    result = list(rows)
    for row in previous if isinstance(previous, list) else []:
        if not isinstance(row, dict) or str(row.get("id")) in existing:
            continue
        result.append({**row, "enabled": False})
    for index, row in enumerate(result):
        row["sortOrder"] = index
    return result
