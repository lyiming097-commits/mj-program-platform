"""Project classroom taxonomy and compatibility with saved/Excel categories.

Keep the matching frontend utility classroomCategories.js in sync.
"""
from copy import deepcopy
import re

PROJECT_SALES_DEFAULT_CATEGORIES = (
    {"key": "equipment", "code": "一、", "name": "通用设备", "children": (
        {"key": "display", "code": "1.1", "name": "显示设备"},
        {"key": "console-control", "code": "1.2", "name": "集控设备"},
        {"key": "sound-reinforcement", "code": "1.3", "name": "扩声设备"},
        {"key": "recording", "code": "1.4", "name": "录播设备"},
        {"key": "network", "code": "1.5", "name": "网络设备"},
    )},
    {"key": "special-equipment", "code": "二、", "name": "专用设备", "children": (
        {"key": "class-sign", "code": "2.1", "name": "班牌设备"},
        {"key": "access-control", "code": "2.2", "name": "门禁设备"},
        {"key": "standardized-exam", "code": "2.3", "name": "标考设备"},
    )},
    {"key": "system-integration", "code": "三、", "name": "系统集成", "children": ()},
    {"key": "furniture", "code": "四、", "name": "家具", "children": ()},
    {"key": "environment", "code": "五、", "name": "环境建设", "children": ()},
)
GROUP_ALIASES = {
    "设备": "equipment", "通用设备": "equipment", "专用设备": "special-equipment",
    "系统集成": "system-integration", "家具": "furniture",
    "环境设备": "environment", "环境建设": "environment", "装修": "environment",
}
CHILD_ALIASES = {
    "电脑设备": "computer", "讲台集控": "console-control", "扩声系统": "sound-reinforcement",
    "录播系统": "recording", "标考系统": "standardized-exam",
    "专用设备（班牌、门禁等）": "special-equipment", "未分类": "",
}
CHILD_LOCATIONS = {}
for _group in PROJECT_SALES_DEFAULT_CATEGORIES:
    for _child in _group["children"]:
        CHILD_ALIASES[_child["name"]] = _child["key"]
        CHILD_LOCATIONS[_child["key"]] = (_group, _child)


def text(value):
    return str(value or "").strip()


def normalize_classroom_categories(raw_groups):
    groups = {group["key"]: {**deepcopy(group), "children": [deepcopy(c) for c in group["children"]]}
              for group in PROJECT_SALES_DEFAULT_CATEGORIES}
    if not isinstance(raw_groups, list):
        return list(groups.values())
    for index, raw in enumerate(raw_groups):
        if not isinstance(raw, dict) or not text(raw.get("name")):
            continue
        key = GROUP_ALIASES.get(text(raw.get("name"))) or text(raw.get("key")) or f"group-{index + 1}"
        group = groups.setdefault(key, {"key": key, "code": text(raw.get("code")),
                                        "name": text(raw.get("name")), "children": []})
        children = raw.get("children") if isinstance(raw.get("children"), list) else []
        for child_index, raw_child in enumerate(children):
            if not isinstance(raw_child, dict) or not text(raw_child.get("name")):
                continue
            name = text(raw_child.get("name"))
            if name == "未分类":
                continue
            child_key = CHILD_ALIASES.get(name, text(raw_child.get("key"))) or f"category-{index + 1}-{child_index + 1}"
            if key == "equipment" and child_key in {"computer", "special-equipment"}:
                continue
            if key in {"equipment", "special-equipment"} and child_key in CHILD_LOCATIONS:
                continue
            if not any(child["key"] == child_key for child in group["children"]):
                group["children"].append({"key": child_key, "code": text(raw_child.get("code")), "name": name})
    return list(groups.values())


def assignment(group, child=None):
    return {"group_key": group["key"], "group_name": group["name"],
            "child_key": child["key"] if child else "", "child_name": child["name"] if child else ""}


SPECIAL_RULES = (("class-sign", r"班牌"), ("access-control", r"门禁|门锁"), ("standardized-exam", r"标考"))


def special_category(source):
    key = next((key for key, pattern in SPECIAL_RULES if re.search(pattern, source)), None)
    return assignment(PROJECT_SALES_DEFAULT_CATEGORIES[1], CHILD_LOCATIONS[key][1] if key else None)


def classroom_item_category(snapshot, product_name=""):
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    path_values = snapshot.get("category_path")
    path = "/".join(text(value) for value in path_values) if isinstance(path_values, list) else "/".join(
        text(snapshot.get(key)) for key in ("primary_category_name", "category") if snapshot.get(key))
    source = f"{path}/{snapshot.get('name') or product_name}/{snapshot.get('model') or ''}"
    saved = snapshot.get("classroom_category")
    if isinstance(saved, dict) and text(saved.get("group_key")):
        key = GROUP_ALIASES.get(text(saved.get("group_name"))) or text(saved.get("group_key"))
        group = next((group for group in PROJECT_SALES_DEFAULT_CATEGORIES if group["key"] == key), None)
        child_key = CHILD_ALIASES.get(text(saved.get("child_name")), text(saved.get("child_key")))
        if not group:
            return {"group_key": key, "group_name": text(saved.get("group_name")),
                    "child_key": text(saved.get("child_key")), "child_name": text(saved.get("child_name"))}
        if key in {"equipment", "special-equipment"}:
            if child_key == "special-equipment":
                return special_category(source)
            if key == "equipment" and child_key == "computer":
                return assignment(group)
            if child_key in CHILD_LOCATIONS:
                return assignment(*CHILD_LOCATIONS[child_key])
        return {**assignment(group), "child_key": child_key, "child_name": text(saved.get("child_name")) if child_key else ""}
    if re.search(r"家具", path):
        return assignment(PROJECT_SALES_DEFAULT_CATEGORIES[3])
    if re.search(r"装修|配套工程|环境建设|环境设备", path):
        return assignment(PROJECT_SALES_DEFAULT_CATEGORIES[4])
    if re.search(r"线材|附件|安装|调试|服务", path):
        return assignment(PROJECT_SALES_DEFAULT_CATEGORIES[2])
    if any(re.search(pattern, source) for _, pattern in SPECIAL_RULES) or re.search(r"专用设备", path):
        return special_category(source)
    rules = (("display", r"显示|大屏|投影|电视"), ("console-control", r"讲台|中控|集控"),
             ("sound-reinforcement", r"扩声|音频|音响|麦克风"), ("recording", r"录播"),
             ("network", r"网络|交换机|路由器|无线AP|无线接入|无线网|Wi-?Fi"))
    key = next((key for key, pattern in rules if re.search(pattern, source, re.IGNORECASE)), None)
    return assignment(PROJECT_SALES_DEFAULT_CATEGORIES[0], CHILD_LOCATIONS[key][1] if key else None)
