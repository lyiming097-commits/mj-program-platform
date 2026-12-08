"""Maintains an expense taxonomy separately from existing expense records."""
from collections import defaultdict
import re

from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .business_settings import business_setting_response, read_business_setting


KEY = "expense-categories"
DEFAULT = {"nodes": [], "notes": ""}


def validate(settings):
    rows, notes = settings.get("nodes"), settings.get("notes", "")
    if not isinstance(rows, list) or len(rows) > 500 or not isinstance(notes, str) or len(notes) > 6000:
        raise ValueError("费用分类最多 500 项，整理说明最多 6000 字")
    result, codes = {}, set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("分类格式错误")
        id_, code, parent = row.get("id"), row.get("code"), row.get("parentId", "")
        name, note = row.get("name"), row.get("note", "")
        if not isinstance(id_, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", id_) or id_ in result:
            raise ValueError("分类标识错误或重复")
        if not isinstance(code, str) or len(code) > 32 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,7}", code) or code in codes:
            raise ValueError("分类编码应为数字或用点分隔，且不能重复")
        if not isinstance(name, str) or not name.strip() or len(name) > 100 or not isinstance(note, str) or len(note) > 1000 or not isinstance(parent, str):
            raise ValueError("请填写有效分类名称和说明")
        if type(row.get("enabled")) is not bool or type(row.get("reviewed")) is not bool:
            raise ValueError("分类状态错误")
        result[id_] = {"id": id_, "code": code, "parentId": parent, "name": name.strip(), "note": note.strip(),
                       "enabled": row["enabled"], "reviewed": row["reviewed"]}
        codes.add(code)
    siblings = set()
    for row in result.values():
        parent = result.get(row["parentId"])
        if (row["parentId"] and not parent) or (parent and row["code"].rpartition(".")[0] != parent["code"]) or (not parent and "." in row["code"]):
            raise ValueError("请核对上级分类和科目编码")
        sibling = (row["parentId"], row["name"])
        if sibling in siblings:
            raise ValueError("同级费用分类名称不能重复")
        siblings.add(sibling)
    return {"nodes": sorted(result.values(), key=lambda row: tuple(map(int, row["code"].split(".")))), "notes": notes.strip()}


def expense_tree(totals):
    """Project authorized aggregate rows onto unambiguous configured labels or codes."""
    nodes = [row for row in read_business_setting(KEY, DEFAULT)["nodes"]]
    if not nodes:
        return None
    match = defaultdict(list)
    children = defaultdict(list)
    values = defaultdict(list)
    existing = {row["id"]: row for row in nodes}
    for row in nodes:
        if row["enabled"]:
            match[row["code"]].append(row["id"])
            if row["name"] != row["code"]:
                match[row["name"]].append(row["id"])
        children[row["parentId"]].append(row["id"])
    unknown = []
    for row in totals:
        matches = match[row["name"]]
        if len(matches) == 1:
            values[matches[0]].append(row)
        else:
            unknown.append({**row, "id": f"actual:{row['name']}"})

    def group(id_):
        item = existing[id_]
        nested = [group(child) for child in children[id_]]
        return {"id": id_, "name": item["name"], "children": nested,
                "amount": round(sum(row["amount"] for row in values[id_] + nested), 2),
                "count": sum(row["count"] for row in values[id_] + nested)}

    def share(rows):
        total = sum(abs(row["amount"]) for row in rows)
        return [{**row, "share": abs(row["amount"]) / total * 100 if total else None,
                 "children": share(row.get("children", []))} for row in rows]

    return share([group(id_) for id_ in children[""]] + unknown)


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def expense_categories(request):
    return business_setting_response(request, KEY, validate, DEFAULT)
