"""Line applicability is independent of catalog identity; headers summarize it."""
from ..shared.errors import require

def is_direct(task):
    return task.execution_mode == "direct_purchase"


def has_direct(task):
    return task.execution_mode in {"direct_purchase", "mixed"}


def nodes_for(task):
    from .flow_nodes import DEFINITIONS
    return DEFINITIONS


def require_product_flow(task):
    require(not is_direct(task), "辅料直接采购不适用 BOM、备料、生产或装配操作",
            code="EXECUTION_MODE_MISMATCH", status=409)


def require_node(task, node_id):
    if is_direct(task):
        require(node_id not in {"purchase", "assembly", "bom"},
                "该节点不适用于辅料直接采购", code="EXECUTION_MODE_MISMATCH", status=409)
