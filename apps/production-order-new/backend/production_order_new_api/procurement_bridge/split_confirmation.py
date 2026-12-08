"""Local-only prerequisites shared by split confirmation and its browser check."""
from .models import ProcurementPreparation
from .preparation import requested_due_date
from .protocol import BridgeError, business_date
from ..services.order_stage_restart import stage_events


def date_issues(order, split_rows, details):
    if stage_events(order)[1].get('procurement') == 'not_required':
        return []
    preparation = ProcurementPreparation.objects.filter(order=order).values_list('data', flat=True).first() or {}
    saved = {row['sourceLineId']: row for row in preparation.get('lines', [])}
    delivery_date = (details.get('delivery') or {}).get('date')
    issues = []
    for index, source in enumerate(split_rows, 1):
        row = saved.get(source['id'], {})
        if row.get('requiresProcurement') is False:
            continue
        value = row.get('requestedDueDate') or requested_due_date(source, delivery_date)
        try:
            business_date(value, '要求交期')
        except BridgeError:
            issues.append({
                'sourceLineId': source['id'], 'lineNumber': index,
                'itemName': source.get('productName') or source.get('label') or '未命名产品',
                'itemCode': source.get('kingdeeCode') or source.get('productCode') or '',
                'model': source.get('specModel') or '',
                'field': 'requestedDueDate',
                'message': '请补充要求交期' if not value else '要求交期须为有效的明确日期',
            })
    return issues


def validate_dates(order, split_rows, details):
    from ..api.sales_records import SalesRecordError
    issues = date_issues(order, split_rows, details)
    if issues:
        lines = '；'.join(f"第{row['lineNumber']}行 {row['itemName']}：{row['message']}" for row in issues[:10])
        raise SalesRecordError(
            f'拆单不能完成确认：{len(issues)}条采购明细的要求交期未填写或无效。{lines}。请在“采购备料 → 采购对接”补齐并保存后再确认拆单。',
            code='SPLIT_PROCUREMENT_DUE_DATE_REQUIRED',
        )
