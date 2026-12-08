from ...operations.models import OutboundOrder, OutboundOrderEvent, ProductionRequisition, ProductionRequisitionEvent, TransferOrder, TransferOrderEvent
from ...source_documents.models import ProductionTask
from ..errors import DomainError

STAGES = {
    'sales': ('approve', 'prepare', 'post', 'archive'),
    'production': ('create', 'save', 'prepare', 'post', 'defer', 'reopen'),
    'transfer': ('create', 'approve', 'prepare', 'dispatch', 'arrive', 'receive'),
    'other': ('create', 'approve', 'post', 'archive'),
}
LABELS = {'create': '创建', 'save': '保存草稿', 'approve': '审核', 'prepare': '备货完成',
          'post': '确认出库', 'archive': '归档', 'defer': '转待补领', 'reopen': '返回修改',
          'dispatch': '确认发出', 'arrive': '确认到达', 'receive': '确认接收'}
MAX_DOCUMENTS, MAX_LINES = 200, 2000


def check_stage(kind, stage):
    if kind not in STAGES or stage not in STAGES[kind]:
        raise DomainError('本批类型不支持该办理阶段', code='INVALID_BATCH_STAGE')


def document_spec(kind):
    if kind == 'production':
        return ProductionRequisition, ProductionRequisitionEvent, 'requisition'
    if kind == 'transfer':
        return TransferOrder, TransferOrderEvent, 'transfer_order'
    return OutboundOrder, OutboundOrderEvent, 'outbound_order'


def record_kind(kind, stage=None):
    return 'production' if kind == 'production' and stage == 'create' else {
        'production': 'requisition', 'transfer': 'transfer', 'sales': 'outbound', 'other': 'outbound'}[kind]


def candidate_model(kind, stage):
    return ProductionTask if kind == 'production' and stage == 'create' else document_spec(kind)[0]
