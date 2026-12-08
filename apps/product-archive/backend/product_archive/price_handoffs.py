"""Protect saved work in the receiving stage before a batch handoff."""
from .price_modifications import _error, _same


def handoff_conflict(product, target, incoming, incoming_remarks=None):
    if not target or not target.locally_edited or not (target.price_info or target.remarks.get(target.stage)):
        return None
    if target.remarks == (incoming_remarks or {}) and set(target.price_info) == set(incoming) and all(_same(value, incoming[key]) for key, value in target.price_info.items()):
        return None
    label, action = ("价格校验", "提交审核") if target.stage == "validation" else ("价格审核", "发版")
    return _error(f"产品 #{product.pk} 的{label}已有本阶段保存的修改或备注。请由该阶段负责人核对，{action}或重置价格、清空本阶段备注并保存后再重新提交；本批次尚未提交。", 409)
