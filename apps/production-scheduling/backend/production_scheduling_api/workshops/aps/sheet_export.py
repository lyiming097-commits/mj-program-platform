"""Frozen, whole-document exports; independent of routing and stock readiness."""
from ...documents.production_excel import assembly_document, production_document
from .sheet_list import locate


def document(ctx, kind, pk):
    sheet, incoming = locate(ctx, kind, pk)
    if not incoming:
        if kind == 'production':
            return production_document(sheet, lines=sheet.lines.order_by('line_no', 'id'))
        return assembly_document(sheet, lines=sheet.lines.order_by('created_at', 'id'))

    # Only accepted and still effective lines belong to this canonical document.
    # Multiple dispatches may extend the sheet; execution preparation is optional.
    lines = []
    for line in sheet.lines.filter(active=True).order_by('line_no', 'id'):
        raw = line.payload
        item = raw['item']
        lines.append({
            'levelPath': raw.get('levelPath', ''), 'itemCode': item['code'],
            'itemName': item['name'], 'model': item.get('model', ''), 'unit': item['unit'],
            'quantity': raw['quantity'], 'arrivalDate': raw.get('arrivalDate'),
            'productionNumber': raw.get('productionNumber', ''), 'dueDate': raw.get('dueDate'),
            'remark': raw.get('remark', ''),
        })
    return {**sheet.header, 'lines': lines}
