"""Bulk, read-only dispatch facts for the exact production sources of one task."""
from ..shared.serializers import wire
from ..workshops.production_sheets.models import ProductionTaskSheetLine
from .models import ProductionSheetClaim
from .services import ACTIVE


def production_dispatches(task):
    lines = ProductionTaskSheetLine.objects.filter(sheet__task=task, ledger_id=task.ledger_id)
    sources = {row['id']: row for row in lines.values(
        'id', 'sheet_id', 'production_line_id', 'sheet__number',
        'sheet__workshop__code', 'sheet__workshop__name')}
    # Do not load frozen BOM JSON or perform a query per material/sheet.
    claims = ProductionSheetClaim.objects.filter(
        sheet_line_id__in=lines.values('id'), ledger_id=task.ledger_id,
        dispatch__ledger_id=task.ledger_id, dispatch__freeze__ledger_id=task.ledger_id,
        dispatch__freeze__sheet_id__in=lines.values('sheet_id'),
        dispatch__freeze__kind='production').order_by('-active', '-created_at', '-id').values(
            'sheet_line_id', 'source_key', 'active', 'dispatch_id',
            'dispatch__freeze__sheet_id', 'dispatch__status', 'dispatch__row_version',
            'dispatch__received_at', 'dispatch__remote_sheet_id', 'dispatch__withdrawal',
            'dispatch__delivery__error')
    result = {}
    for claim in claims:
        source = sources[claim['sheet_line_id']]
        ident = str(source['production_line_id'])
        status = claim['dispatch__status']
        if (ident in result or claim['source_key'] != 'production:' + ident
                or claim['dispatch__freeze__sheet_id'] != source['sheet_id']
                or claim['active'] != (status in ACTIVE)):
            continue
        active = claim['active']
        result[ident] = wire({
            'id': claim['dispatch_id'], 'version': str(claim['dispatch__row_version']),
            'productionLineId': ident, 'sheetId': source['sheet_id'],
            'sheetNumber': source['sheet__number'], 'status': status, 'active': active,
            'receivedAt': claim['dispatch__received_at'],
            'remoteSheetId': claim['dispatch__remote_sheet_id'],
            'workshopCode': source['sheet__workshop__code'] if active else '',
            'workshopName': source['sheet__workshop__name'] if active else '',
            'error': claim['dispatch__withdrawal'].get('error', '') or claim['dispatch__delivery__error'],
        })
    return result
