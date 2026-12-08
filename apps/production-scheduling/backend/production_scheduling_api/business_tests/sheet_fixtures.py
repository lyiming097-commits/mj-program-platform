"""Isolated document fixtures backed by real execution relationships."""
from django.utils import timezone

from ..workshops.production_sheets.models import ProductionSheetExecution, ProductionTaskSheet, ProductionTaskSheetLine


def production_document(number, source, workshop, lines, *, issued_at=None):
    sheet = ProductionTaskSheet.objects.create(
        ledger=source.ledger, task=source, workshop=workshop, number=number,
        document_date=timezone.localdate(), contract_name='隔离测试合同', order_number=source.number,
        leader_user_id='production', leader_name='测试组长', compiler_user_id='manager', compiler_name='测试编制人',
        task_type='standard', purposes=['订单生产'], notes='隔离环境明细', issued_at=issued_at,
        created_by_user_id='manager',
    )
    for index, (line, tasks) in enumerate(lines, 1):
        document_line = ProductionTaskSheetLine.objects.create(
            ledger=source.ledger, sheet=sheet, production_line=line, line_no=index, level_path=f'1.{index}',
            item=line.item, item_code=line.item_code, item_name=line.item_name, model=line.model,
            unit=line.unit, quantity=line.quantity, production_number=line.order.number, due_date=line.order.required_date,
            created_by_user_id='manager',
        )
        ProductionSheetExecution.objects.bulk_create(
            [ProductionSheetExecution(line=document_line, task=task) for task in tasks]
        )
    return sheet
