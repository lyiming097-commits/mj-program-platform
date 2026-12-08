"""Upstream prerequisites shared by warehouse reads and transactional commands.

Quota is intentionally separate: a fully registered source may still have valid
receipts waiting for quality/putaway. Returns use their original posted records.
"""

RELEASED_STATUSES = ('下达', '已下达')
WITHHELD_PRODUCTION_STATUSES = (
    '计划', '草稿', '未下达', '待下达', '待审核', '未审核', '待批准', '未批准',
    '撤回', '已撤回', '撤销', '已撤销', '撤销下达', '已撤销下达', '已撤回下达',
    '取消', '已取消', '取消下达', '已取消下达', '作废', '已作废',
    '关闭', '已关闭', '结案', '已结案', '驳回', '已驳回', '审核不通过', '审批不通过',
)


def production_task_allows_feeding(task):
    return source_issue(task, 'outbound') is None


def source_issue(source, direction='inbound', *, require_delivery=True):
    """Return a stable reason code/message, or None when upstream permits work."""
    if source.source_valid is not True:
        return 'SOURCE_INVALID', '来源已失效'
    if getattr(source, 'source_void_flag', None) is True:
        return 'SOURCE_VOID', '来源已作废，仅可查看历史'
    if getattr(source, 'source_red_blue', '') == 'red':
        return 'RED_SOURCE_UNSUPPORTED', '红字来源不能通过普通正向入口记账'
    kind = source._meta.model_name
    if kind == 'productiontask' and direction == 'outbound' and not source.feeding_source_valid:
        return 'SOURCE_INVALID', '生产投料来源已失效'
    if kind == 'productiontask' and direction == 'inbound' and not source.receipt_source_valid:
        return 'SOURCE_INVALID', '生产完工入库来源尚未发布或已失效'
    if kind in ('purchaseorder', 'outsourcedorder'):
        if source.source_closed_flag is True:
            return 'SOURCE_CLOSED', '来源已关闭'
        if source.source_approval_flag is None:
            return 'APPROVAL_MISSING', '来源审批信息缺失'
        if source.source_approval_flag is not True:
            return 'APPROVAL_REQUIRED', '来源未审批通过'
    elif kind == 'productiontask':
        if source.closed_date or source.source_document_status in ('关闭', '已关闭', '结案', '已结案'):
            return 'SOURCE_CLOSED', '生产任务已关闭或结案'
        if source.source_document_status in WITHHELD_PRODUCTION_STATUSES or not (
            source.released_date or source.source_document_status in RELEASED_STATUSES
        ):
            return 'RELEASE_REQUIRED', '生产任务尚未有效下达或已撤销下达'
    elif kind == 'salesrequest':
        approved = getattr(source, '_warehouse_sales_approved', None)
        if approved is None:
            approved = source.approvals.filter(revision=source.revision, status='已通过').exists()
        if source.current_approval_status != '已通过' or not approved:
            return 'APPROVAL_REQUIRED', '销售来源当前版本未审批通过'
        if require_delivery:
            pushed = getattr(source, '_warehouse_current_push', None)
            if pushed is None:
                pushed = source.delivery_pushes.filter(source_valid=True, source_revision=source.revision).exists()
            if not pushed:
                return 'DELIVERY_REQUIRED', '等待销售基于当前版本有效下推'
    return None


def require_source_eligible(source, direction='inbound', *, require_delivery=True):
    from ..application.errors import DomainError
    issue = source_issue(source, direction, require_delivery=require_delivery)
    if issue:
        raise DomainError(issue[1], code='SOURCE_DOCUMENT_INVALID', status_code=409)


def receipt_source_issue(doc, source=None):
    """Continuation ignores exhausted quota, but never rebinds a source version."""
    required = {'采购入库': 'purchase_order_id', '采购订单入库': 'purchase_order_id',
                '生产完工入库': 'production_task_id', '生产入库': 'production_task_id', '委外入库': 'outsourced_order_id'}
    relation = required.get(doc.inbound_type)
    if relation and not getattr(doc, relation, None):
        return 'SOURCE_DOCUMENT_REQUIRED', '缺少真实来源关联，历史记录可查，不能继续办理'
    if doc.inbound_type == '退料入库':
        lines = list(doc.lines.select_related('original_issue_line__outbound_order'))
        if not lines or any(not line.original_issue_line_id or not line.original_issue_line.outbound_order.stock_posted
                            or line.original_issue_line.outbound_order.outbound_type != '生产领料' for line in lines):
            return 'SOURCE_DOCUMENT_REQUIRED', '退料必须关联真实已出库的生产领料明细'
        return None
    for relation in ('purchase_order', 'production_task', 'outsourced_order'):
        if not getattr(doc, relation+'_id', None):
            continue
        current = source if source is not None else getattr(doc, relation)
        issue = source_issue(current, 'inbound')
        if issue:
            return issue
        if doc.source_revision is not None and doc.source_revision != current.revision:
            return 'REVISION_CONFLICT', '入库来源版本已变化；原记录保留，不能通过刷新重新绑定版本'
    return None
