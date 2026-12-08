"""Normalize line routes without changing catalog identities or legacy requests."""
from ..catalogs.models import Item
from ..shared.errors import require
from ..shared.services import find, number


def summary_mode(rows):
    modes = {row["executionMode"] for row in rows}
    return next(iter(modes)) if len(modes) == 1 else "mixed" if modes else "product_flow"


def normalize_lines(ctx, rows, *, kind, legacy_mode):
    result = []
    for original in rows:
        row = dict(original)
        mode = row.get("executionMode", legacy_mode)
        source = row.get("entrySource", "catalog" if row.get("itemId") or mode == "product_flow" else "manual")
        require(mode in {"product_flow", "direct_purchase"}, "明细办理类型无效")
        require(mode != "direct_purchase" or kind == "internal", "辅料直接采购仅支持内部需求")
        require(source != "manual" or mode == "direct_purchase", "手填辅料仅支持直接采购")
        if source == "manual" and row.get("itemId"):
            item = find(Item, row["itemId"])
            require(item.origin == "procurement_manual", "手填明细不能替换为公共档案")
        if mode == "direct_purchase":
            require(row.get("requestedDueDate"), "辅料明细须填写期望到货日期")
            if not row.get("itemId"):
                require(source == "manual", "请选择档案物料或使用手动填写辅料")
                item = Item.objects.create(code=number("FL"), name=row["itemName"].strip(),
                    model=row.get("model", ""), brand=row.get("brand", ""), unit=row["unit"].strip(),
                    kind="material", default_supply="buy", origin="procurement_manual", created_by_user_id=ctx.user_id)
                from ..audit.services import log
                log(ctx, item, "auxiliary_material_created")
                row["itemId"] = item.pk
            row["supply"] = "buy"
        elif "executionMode" in original or "entrySource" in original:
            require(row.get("itemId"), "产品执行须选择档案产品")
        row.update(executionMode=mode, entrySource=source)
        result.append(row)
    return result
