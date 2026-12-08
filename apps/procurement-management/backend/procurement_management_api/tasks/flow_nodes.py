"""Stable node identifiers for task execution and node conversations."""

DEFINITIONS = (
    ("intake_approval", "接单审批"), ("pending", "任务接收"),
    ("purchase", "备料"), ("assembly", "装配"), ("quality", "检验"),
    ("warehouse", "入库"), ("shipping", "出库"), ("expense", "辅费登记"),
    ("invoice", "发票"), ("payment", "付款"), ("archive", "归档"),
)
NODE_IDS = tuple(node_id for node_id, _label in DEFINITIONS)
