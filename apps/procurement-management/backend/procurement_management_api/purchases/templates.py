"""Preserve document snapshots using the fixed standard template definitions."""
from copy import deepcopy
from ..shared.errors import require
from ..shared.business_definitions import ORDER_TEMPLATES


def freeze_template(order, previous):
    templates = ORDER_TEMPLATES
    key = order.header.get("templateKey") or previous.get("templateKey") or next((row["id"] for row in templates if row["enabled"]), "")
    old_snapshot = previous.get("templateSnapshot")
    if old_snapshot and old_snapshot.get("id") == key:
        template = old_snapshot
    else:
        template = next((row for row in templates if row["id"] == key and row["enabled"]), None)
        require(template is not None, "采购明细模板不存在或已停用", code="TEMPLATE_UNAVAILABLE")
    order.header = {**order.header, "templateKey": key, "templateSnapshot": deepcopy(template)}


