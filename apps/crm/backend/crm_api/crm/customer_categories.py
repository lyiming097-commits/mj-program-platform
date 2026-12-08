"""Temporary holding categories for existing customers, never a creation default."""
import hashlib

UNCLASSIFIED_NAME = "未分类"


def unclassified_category_id(parent_id):
    value = f"{parent_id}-unclassified"
    if len(value) <= 64:
        return value
    return "cat-unclassified-" + hashlib.sha256(str(parent_id).encode()).hexdigest()[:40]


def is_unclassified_category(category_id, name, parent_id):
    return name == UNCLASSIFIED_NAME or category_id == unclassified_category_id(parent_id)


def protect_unclassified_categories(items, existing):
    """Preserve a fixed child for every retained/new root, including custom roots."""
    by_id = {row.category_id: row for row in existing}
    used = {row["id"] for row in items}
    used.update(child["id"] for row in items for child in row["children"])
    for root in items:
        old_root = by_id.get(root["id"])
        if old_root and old_root.parent_id and is_unclassified_category(old_root.pk, old_root.name, old_root.parent_id):
            raise ValueError("系统内置的未分类不能移动到一级分类")
        fixed_id = unclassified_category_id(root["id"])
        fixed = None
        for child in root["children"]:
            old = by_id.get(child["id"])
            if old and old.parent_id and is_unclassified_category(old.pk, old.name, old.parent_id):
                if old.parent_id != root["id"] or child["name"] != UNCLASSIFIED_NAME:
                    raise ValueError("系统内置的未分类不能改名或移动")
                fixed = child
            elif child["id"] == fixed_id or child["name"] == UNCLASSIFIED_NAME:
                if child["name"] != UNCLASSIFIED_NAME:
                    raise ValueError("系统内置的未分类不能改名")
                if child["id"] != fixed_id:
                    raise ValueError("未分类由系统维护，无需手动新增")
                fixed = child
        old_fixed = next((row for row in existing if row.parent_id == root["id"] and is_unclassified_category(row.pk, row.name, row.parent_id)), None)
        if old_fixed and fixed is None:
            raise ValueError("系统内置的未分类不能删除")
        if fixed is None:
            if fixed_id in used:
                raise ValueError("系统未分类ID与现有分类冲突")
            root["children"].append({"id": fixed_id, "name": UNCLASSIFIED_NAME, "sortOrder": len(root["children"])})
            used.add(fixed_id)
    return items
