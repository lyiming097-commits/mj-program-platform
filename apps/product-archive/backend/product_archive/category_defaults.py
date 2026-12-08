"""Stable, protected fallback categories for each sibling list."""
from copy import deepcopy
from hashlib import sha256

DEFAULT_CATEGORY_NAME = "默认分类"
DEFAULT_CATEGORY_KEY_PREFIX = "DEFAULT-CATEGORY-"


def default_category_key(parent_key=""):
    return DEFAULT_CATEGORY_KEY_PREFIX + sha256(str(parent_key).encode()).hexdigest()[:32]


def is_default_category(row):
    return str(row.get("name") or "").strip() == DEFAULT_CATEGORY_NAME


def with_default_categories(items):
    from .domains.context import installed
    split = installed()
    def complete(rows, level, parent_key=""):
        rows = deepcopy(rows or [])
        if level == 1 and split:
            return [{**row, "children": complete(row.get("children"), 2, row["id"])} for row in rows if not is_default_category(row)]
        fallback = next((row for row in rows if is_default_category(row)), None)
        if fallback is None:
            fallback = {"id": default_category_key(parent_key), "name": DEFAULT_CATEGORY_NAME}
        result = [row for row in rows if not is_default_category(row)] + [fallback]
        for row in result:
            row.pop("isDefault", None)
            if is_default_category(row):
                row["isDefault"] = True
            if level < 4:
                row["children"] = complete(row.get("children"), level + 1, row["id"])
            else:
                row.pop("children", None)
        return result
    return complete(items, 1)


def category_nodes_by_key(items):
    result = {}
    def visit(rows, parent="", path=()):
        for row in rows or []:
            result[row["id"]] = {"row": row, "parent": parent, "path": (*path, row["name"])}
            visit(row.get("children"), row["id"], (*path, row["name"]))
    visit(items)
    return result


def validate_default_category_changes(previous, proposed):
    old, new = category_nodes_by_key(previous), category_nodes_by_key(proposed)
    for key, entry in old.items():
        if not is_default_category(entry["row"]):
            continue
        # A default belonging to an entirely removed parent is removed with it.
        if entry["parent"] and entry["parent"] not in new and key not in new:
            continue
        replacement = new.get(key)
        if not replacement or not is_default_category(replacement["row"]) or replacement["parent"] != entry["parent"]:
            raise ValueError("默认分类是固定兜底分类，不能删除、改名或移动")
    for key, entry in new.items():
        if key.startswith(DEFAULT_CATEGORY_KEY_PREFIX) and (
            key != default_category_key(entry["parent"]) or not is_default_category(entry["row"])
        ):
            raise ValueError("默认分类编号不能用于其他分类或层级")
