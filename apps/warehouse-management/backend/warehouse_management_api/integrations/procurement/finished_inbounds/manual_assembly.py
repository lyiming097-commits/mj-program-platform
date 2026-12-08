"""Bind confirmed assembly output to an actual production receipt source."""
from decimal import Decimal
from uuid import UUID

from ....application.common import record_event
from ....operations.models import InboundOrderEvent, InboundPutawayAssignment
from ....source_documents.models import ProductionTask, ProductionOutputLine
from .services import require

INBOUND_TYPE = '生产完工入库'
SOURCE_TYPE = '采购人工装配完成'


def validate_production(doc, data):
    source = doc.production_task
    lines = list(doc.lines.select_related('production_output_line'))
    require(doc.inbound_type == INBOUND_TYPE and source is not None and len(lines) == 1,
            '人工装配入库单缺少真实生产来源', 'ASSEMBLY_SOURCE_CONFLICT')
    output = lines[0].production_output_line
    require(source.source_type == SOURCE_TYPE and source.source_document_id == data['registrationId']
        and source.company_id == doc.company_id and output is not None
        and output.production_task_id == source.pk and output.source_line_id == data['registrationId']
        and output.material_id == lines[0].material_id and output.unit == data['item']['unit']
        and output.planned_quantity == Decimal(data['quantity'])
        and output.receipt_limit_quantity == Decimal(data['quantity'])
        and lines[0].registered_quantity == Decimal(data['quantity'])
        and lines[0].actual_quantity <= Decimal(data['quantity'])
        and doc.source_revision == source.revision and doc.source_document_id == data['registrationId'],
        '人工装配入库的生产来源、产出行或额度已变化', 'ASSEMBLY_SOURCE_CONFLICT')


def attach_source(doc, data, *, actor):
    """Called under the registration, connection and document locks/transaction.

    Existing other-inbound drafts are repairable only before any warehouse work.
    The same document and line IDs survive the correction and its audit event.
    """
    if doc.production_task_id:
        validate_production(doc, data)
        return False
    lines = list(doc.lines.select_related('material', 'lot').select_for_update())
    require(doc.inbound_type == '其他入库' and doc.status == '草稿'
        and not doc.arrival_verified and not doc.stock_posted and not doc.quality_checked
        and not doc.receipt_token and not doc.purchase_order_id and not doc.outsourced_order_id
        and doc.manual_receipt and not InboundPutawayAssignment.objects.filter(inbound_order=doc).exists(),
        '原入库单已办理，不能自动补正生产来源', 'ASSEMBLY_INBOUND_ALREADY_HANDLED')
    require(len(lines) == 1, '原入库单明细与完工登记不一致', 'ASSEMBLY_SOURCE_CONFLICT')
    line = lines[0]
    require(str(doc.company_id) == data['companyId'] and str(doc.warehouse_id) == data['warehouseId']
        and doc.source_document_id == data['registrationId'] and doc.task_no == data['taskNumber']
        and doc.document_date.isoformat() == data['registeredDate'] and doc.note == data.get('note', '')
        and line.material.code == data['item']['code'] and line.unit == data['item']['unit']
        and line.registered_quantity == line.actual_quantity == Decimal(data['quantity'])
        and line.lot.unit_cost == Decimal(data['unitCost']) and not line.location_id
        and not line.production_output_line_id and not line.purchase_order_line_id
        and not line.outsourced_order_line_id and not line.original_issue_line_id,
        '原入库草稿已变化，禁止重新绑定生产来源', 'ASSEMBLY_SOURCE_CONFLICT')
    number = 'ZP-' + UUID(data['registrationId']).hex.upper()
    require(not ProductionTask.objects.filter(company=doc.company, task_no=number).exists(),
            '人工装配生产来源已存在但未关联，请核对原单', 'ASSEMBLY_SOURCE_CONFLICT')
    source = ProductionTask.objects.create(company=doc.company, task_no=number,
        task_date=doc.document_date, due_date=None, source_type=SOURCE_TYPE,
        source_document_id=data['registrationId'], source_document_status='已下达',
        source_execution_status='已完工', feeding_source_valid=False, receipt_source_valid=True,
        source_valid=True, owner_user_id=data.get('handlerUserId', ''), owner_name=data.get('handlerName', ''),
        created_by_id=actor.user_id, created_by_name=actor.name,
        note=f'采购任务：{data["taskNumber"]}\n人工装配完成登记：{data["registrationId"]}\n{doc.note}')
    output = ProductionOutputLine.objects.create(production_task=source, line_no=1,
        source_line_id=data['registrationId'], material=line.material, material_code=line.material_code,
        material_name=line.material_name, specification=line.specification, unit=line.unit,
        planned_quantity=line.registered_quantity, qualified_output_quantity=Decimal(0),
        receipt_limit_quantity=line.registered_quantity)
    doc.production_task, doc.inbound_type = source, INBOUND_TYPE
    doc.source_display, doc.source_revision, doc.source_valid = source.task_no, source.revision, True
    doc.save(update_fields=['production_task', 'inbound_type', 'source_display', 'source_revision', 'source_valid', 'updated_at'])
    line.production_output_line, line.source_line_id = output, data['registrationId']
    line.save(update_fields=['production_output_line', 'source_line_id', 'updated_at'])
    record_event(InboundOrderEvent, 'inbound_order', doc, actor,
        f'关联人工装配完成生产来源 {source.task_no}，补正为生产完工入库；尚未增加库存', before=doc.status, after=doc.status)
    return True
