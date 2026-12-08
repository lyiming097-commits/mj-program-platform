"""Read-only differences for current approved project schemes."""
from collections import Counter

from .price_lookup import completion_values, item_kingdee_code, lookup_prices
from .project_product_prices import price_values, row_revision


def build_price_completion_report(items):
    references = lookup_prices([item_kingdee_code(item) for item in items])
    counts = Counter(); rows = []
    for item in items:
        code = item_kingdee_code(item)
        result = references.get(code, {"status": "no_code", "prices": {}, "source": {}, "conflicts": []})
        changes, sources = completion_values(item, result, admin=True)
        current, _ = price_values(item, admin=True)
        counts[result["status"]] += 1
        counts["rows"] += 1
        if changes:
            counts["rows_to_complete"] += 1
            for field in changes:
                counts[field] += 1
        rows.append({"project_id": item.solution.opportunity_id, "project_name": item.solution.opportunity.name,
                     "solution_id": item.solution_id, "item_id": item.pk, "kingdee_code": code,
                     "name": (item.snapshot_json or {}).get("name") or (item.product.name if item.product_id else ""),
                     "revision": row_revision(item, item.solution), "status": result["status"],
                     "current": current, "reference": result["prices"], "changes": changes,
                     "sources": sources, "conflicts": result["conflicts"]})
    return {"schema_version": 1, "read_only": True,
            "scope": "未删除项目的当前已审核方案；不含历史版本、个人草稿和模板",
            "summary": dict(counts), "rows": rows}
