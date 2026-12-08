"""Domain-only action availability; commands recheck facts under locks."""
from ..source_documents.eligibility import source_issue, receipt_source_issue
from ..inventory.reservations.readiness import disabled_reason, spendable, editable_actions


def workflow_disabled_reason(doc):
    reason = disabled_reason(doc)
    if reason:
        return reason
    if doc.company.status != '启用':
        return '所属公司已停用，不能办理业务'
    kind = doc._meta.model_name
    if kind == 'transferorder' and doc.to_warehouse.company.status != '启用':
        return '调入公司已停用，不能办理业务'
    if kind == 'transferorder' and not doc.received:
        if doc.to_warehouse.status != '在用':
            return '调入仓库已停用，不能办理调拨'
        allowed = ('在用', '预警', '锁定') if doc.to_warehouse.warehouse_type in ('封存库', '隔离库') else ('在用', '预警')
        for line in doc.lines.all():
            if line.to_material.status != '启用':
                return '目标物料已停用，不能办理调拨'
            if line.to_location.status not in allowed:
                return '调入库位不可用于当前作业'
            if not line.material.unit.strip() or line.material.unit != line.to_material.unit:
                return '调出与调入物料的基本单位必须一致且不能为空'
            if not doc.dispatched:
                if doc.from_warehouse.status != '在用' or line.material.status != '启用' or line.from_location.status not in ('在用', '预警'):
                    return '来源仓库、物料或库位不可用于当前作业'
                stock = line.source_balance
                if line.quantity > spendable(stock, line):
                    return '来源可用库存不足或已锁定，不能办理调拨'
    if kind == 'inboundorder' and not doc.stock_posted:
        issue = receipt_source_issue(doc)
        return issue[1] if issue else ''
    if kind == 'outboundorder' and not doc.stock_posted and doc.sales_delivery_push_id:
        source, push, approval = doc.sales_request, doc.sales_delivery_push, doc.sales_approval
        issue = source_issue(source, 'outbound')
        if issue:
            return issue[1]
        if (not push.source_valid or source.revision != push.source_revision or not approval
                or approval.revision != source.revision or approval.status != '已通过'):
            return '销售下推或审批依据已失效、版本已变化；原备货保留'
    if kind == 'productionrequisition':
        task = doc.production_task
        issue = source_issue(task, 'outbound')
        if issue:
            return issue[1]
        if doc.source_revision is not None and task.revision != doc.source_revision:
            return '生产任务版本已变化；原领料草稿保留'
    return ''


def workflow_actions(doc):
    if doc.company.status != "启用":
        return []
    kind = doc._meta.model_name
    if kind == "inboundorder":
        if doc.stock_posted:
            return []
        blocked = workflow_disabled_reason(doc)
        if blocked:
            return []
        if doc.workflow_version >= 2 and doc.purchase_order_id:
            actions = []
            if not doc.purchase_returns.exists():
                actions.append("quality")
            if doc.status == "待上架" and not blocked:
                actions.append('putaway')
                if hasattr(doc, 'putaway_assignments'):
                    actions.append('post')
            return actions
        if doc.status == "草稿":
            return ["verify-arrival"]
        if doc.status == "待上架":
            if doc.workflow_version < 2 and (doc.purchase_order_id or doc.production_task_id):
                return ["post"]
            actions = ['verify-arrival', 'putaway']
            if hasattr(doc, 'putaway_assignments'):
                actions.append('post')
            return actions
    elif kind == "outboundorder":
        reservation_actions = editable_actions(doc)
        if doc.status == "已出库" and doc.stock_posted:
            return ["archive"]
        if doc.stock_posted:
            return []
        if workflow_disabled_reason(doc):
            return reservation_actions
        if doc.sales_delivery_push_id:
            if workflow_disabled_reason(doc):
                return []
            if doc.status == "待审核":
                return ["approve"]
            if doc.status == "待出库":
                return ["post"] if doc.prepared else ["prepare"]
        elif doc.outbound_type == "其他出库":
            return {"待审核": ["approve"], "待拣货": ["post"]}.get(doc.status, []) + reservation_actions
    elif kind == "transferorder":
        reservation_actions = editable_actions(doc)
        if workflow_disabled_reason(doc):
            return reservation_actions
        states = ({"待审核": "approve", "待备货": "prepare", "待发出": "dispatch",
                   "运输中": "arrive", "待接收确认": "receive"} if doc.workflow_version >= 2
                  else {"待审核": "dispatch", "运输中": "receive"})
        return ([states[doc.status]] if doc.status in states else []) + reservation_actions
    elif kind == "productionrequisition":
        if workflow_disabled_reason(doc):
            return []
        return {"草稿": ["save", "prepare", "defer"], "待补领": ["save", "prepare", "defer"],
                "待实领": ["post", "reopen", "defer"]}.get(doc.status, [])
    elif kind == "inventorycount":
        return {"待开始": ["start"], "盘点中": ["record", "confirm"]}.get(doc.status, [])
    elif kind == "purchasereturn":
        return {"待下推": ["handoff"], "已下推": ["confirm-return"]}.get(doc.status, [])
    return []
