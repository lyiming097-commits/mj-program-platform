"""Filtering, grouping and stable ordering of compact list values."""
import json
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from functools import cmp_to_key
from .list_collation import natural_key


def text(value):
    return str(value if value is not None else "").strip().casefold()


def number(value):
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def range_matches(actual, value, numeric=False, zone="Asia/Shanghai"):
    keys = ["min", "max"] if numeric else ["from", "to"]
    boundaries = [value[i] if isinstance(value, list) and len(value) > i else value.get(key, "") if isinstance(value, dict) else "" for i, key in enumerate(keys)]
    def parse_date(value):
        value=str(value or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?",value):
            return None
        try:
            if len(value)==10:
                return date.fromisoformat(value)
            parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
            return parsed.astimezone(ZoneInfo(zone)).date() if parsed.tzinfo else parsed.date()
        except ValueError:
            return None
    parse = number if numeric else parse_date
    actual = parse(actual)
    low, high = [parse(v) if v not in ["", None] else None for v in boundaries]
    if actual is None or any(v not in ["", None] and parsed is None for v, parsed in zip(boundaries, [low, high])) or low is not None and high is not None and low > high:
        return False
    return (low is None or actual >= low) and (high is None or actual <= high)


def filter_matches(row, filters, definitions, mode,zone="Asia/Shanghai"):
    for key, value in filters.items():
        if value in [None, "", False] or isinstance(value, (list, dict)) and not any(v not in [None, ""] for v in (value.values() if isinstance(value, dict) else value)):
            continue
        actual = row.get("quantityValue") if mode == "workflow" and key == "quantity" else row.get(key)
        kind = definitions.get(key, {}).get("type", "text")
        if mode == "workflow":
            kind = "date" if key == "due" else "number" if key == "quantity" else "select" if key in ["ledgerId", "buyer", "sales", "stageLabel", "arrival", "materialQuality", "finishedInbound", "finishedQuality", "shipping", "category"] else "text"
            if key in ["operation", "view"]:
                continue
            if key == "delivery":
                days = row.get("deliveryDays")
                if isinstance(value, (dict, list)):
                    if not range_matches(days, value, True):
                        return False
                elif not (days is not None and (value == "正常" and days >= 0 or value == "逾期" and days < 0) or text(value) == text(actual)):
                    return False
                continue
        if kind in ["date", "number"]:
            if not range_matches(actual, value, kind == "number",zone):
                return False
        elif isinstance(value, list):
            if text(actual) not in [text(v) for v in value]:
                return False
        elif kind in ["select", "person"]:
            if text(actual) != text(value):
                return False
        elif text(value) not in text(actual):
            return False
    return True


def rule_matches(row, rule, definitions):
    actual, value, op = row.get(rule["field"]), rule.get("value", ""), rule["op"]
    a, b = text(actual), text(value)
    if op == "empty": return actual is None or a == ""
    if op == "notEmpty": return actual is not None and a != ""
    if op == "contains": return b in a
    if op == "notContains": return b not in a
    if op == "in": return a in [text(v) for v in (value if isinstance(value, list) else re.split(r"[,，、]", str(value or "")))]
    if op == "eq": return a == b
    if op == "neq": return a != b
    if actual is None or a == "": return False
    if definitions.get(rule["field"], {}).get("type") == "number":
        a, b = number(actual), number(value)
        if a is None or b is None: return False
    return {"gt": lambda: a > b, "lt": lambda: a < b, "gte": lambda: a >= b, "lte": lambda: a <= b}[op]()


def view_matches(row, view, params, query=""):
    rules = view.get("rules", [])
    if query and not any(text(query) in text(v) for v in row.values() if not isinstance(v, (dict, list))):
        return False
    return filter_matches(row, view.get("columnFilters", {}), params["definitions"], "progress",params["timeZone"]) and (not rules or (any if view.get("match") == "any" else all)(rule_matches(row, r, params["definitions"]) for r in rules))


def sort_rows(rows, view):
    groups, sorts = view.get("groups", []), view.get("sorts", [])
    ordering = [next((s for s in sorts if s["field"] == key), {"field": key, "direction": "asc"}) for key in groups] + [s for s in sorts if s["field"] not in groups]
    keys={(row["id"],rule["field"]):natural_key(row.get(rule["field"]) if row.get(rule["field"]) is not None else "") for row in rows for rule in ordering}
    def compare(a, b):
        for rule in ordering:
            x, y = a.get(rule["field"]), b.get(rule["field"])
            empty_x, empty_y = x in [None, ""], y in [None, ""]
            if empty_x != empty_y:
                return 1 if empty_x else -1
            x, y = keys[a["id"],rule["field"]],keys[b["id"],rule["field"]]
            result = (x > y) - (x < y)
            if result:
                return -result if rule["direction"] == "desc" else result
        return (a["id"] > b["id"]) - (a["id"] < b["id"])
    return sorted(rows, key=cmp_to_key(compare)) if ordering else rows


def group_metadata(rows, keys):
    groups = {}
    for row in rows:
        path = []
        for field in keys:
            path.append(f"{field}:{row.get(field) if row.get(field) not in [None, ''] else '未填写'}")
            key = json.dumps(path, ensure_ascii=False, separators=(",", ":"))
            group = groups.setdefault(key, {"count": 0, "completed": 0})
            group["count"] += 1
            group["completed"] += row.get("production") == "已完成"
    return groups

