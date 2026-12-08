"""Validate combined demand before executing any document in a batch."""
from collections import defaultdict
from decimal import Decimal

from ...inventory.models import InventoryBalance
from ...source_documents.selectors.progress import line_progress
from ..common import get_object, require_active
from ...companies.scope import validate_payload_company
from ..contracts import parse_decimal
from ..errors import DomainError
from ...inventory.availability import available_quantity
from ...inventory.reservations.readiness import own_credit


def requests(kind, stage, rows, documents):
    for index, (row, doc) in enumerate(zip(rows, documents)):
        stored = {str(line.pk): line for line in doc.lines.all()} if doc else {}
        if kind == 'production':
            if stage not in ('create', 'save', 'prepare', 'post'):
                continue
            lines = row.get('lines', []) if stage != 'prepare' else [{'id': key} for key in stored]
            for line_index, entry in enumerate(lines):
                line = stored.get(str(entry.get('id')))
                feeding = str(line.feeding_line_id) if line else entry.get('feedingLineId')
                if stage == 'post':
                    quantity = parse_decimal(entry.get('actualQuantity'))
                else:
                    prepared = parse_decimal(entry.get('preparedQuantity', line.prepared_quantity if line else '0'))
                    quantity = prepared - (line.actual_issued_quantity if line else Decimal('0'))
                if quantity < 0:
                    raise DomainError('备货数量不能少于已实领数量', code='INVALID_QUANTITY')
                balance = entry.get('balanceId', line.balance_id if line else None)
                if quantity:
                    yield index, line_index, entry.get('id') or feeding, balance, quantity, feeding
        elif kind == 'sales':
            if stage == 'prepare':
                for line_index, entry in enumerate(row.get('lines', [])):
                    line = stored.get(str(entry.get('id')))
                    if line:
                        yield index, line_index, line.pk, entry.get('balanceId'), line.quantity, None
            elif stage == 'post':
                for line_index, line in enumerate(stored.values()):
                    yield index, line_index, line.pk, line.balance_id, line.quantity, None
        elif kind == 'other' and stage in ('create', 'post'):
            if stage == 'create':
                for line_index, entry in enumerate(row.get('lines', [])):
                    yield index, line_index, None, entry.get('balanceId'), parse_decimal(entry.get('quantity')), None
            else:
                for line_index, line in enumerate(stored.values()):
                    yield index, line_index, line.pk, line.balance_id, line.quantity, None
        elif kind == 'transfer' and stage in ('create', 'approve', 'prepare', 'dispatch'):
            if stage == 'create':
                for line_index, entry in enumerate(row.get('lines', [])):
                    yield index, line_index, None, entry.get('sourceBalanceId', entry.get('balanceId')), parse_decimal(entry.get('quantity')), None
            else:
                for line_index, line in enumerate(stored.values()):
                    yield index, line_index, line.pk, line.source_balance_id, line.quantity, None


def validate_stock(kind, stage, rows, documents, company_id):
    demands = list(requests(kind, stage, rows, documents))
    totals, feeding_totals = defaultdict(Decimal), defaultdict(Decimal)
    references, feeding_references = defaultdict(list), defaultdict(list)
    credits = defaultdict(Decimal)
    for index, line_index, line_id, balance_id, quantity, feeding_id in demands:
        reference = {'index': index, 'id': rows[index].get('id'), 'clientKey': rows[index].get('clientKey'),
                     'lineIndex': line_index, 'lineId': str(line_id) if line_id else None}
        try:
            if not balance_id:
                raise DomainError('请选择备货库存批次', code='INVENTORY_SELECTION_REQUIRED')
            balance = get_object(InventoryBalance, balance_id)
            validate_payload_company({'companyId': company_id}, balance, required=True)
        except DomainError as error:
            error.details = reference
            raise
        balance_id = balance.pk
        totals[balance_id] += quantity
        if line_id and documents[index] and kind in ('other', 'transfer'):
            linked = documents[index].lines.get(pk=line_id)
            credits[balance_id] += own_credit(linked)
        references[balance_id].append(reference)
        if feeding_id:
            feeding_totals[feeding_id] += quantity
            feeding_references[feeding_id].append(reference)
    balances = InventoryBalance.objects.select_for_update(of=('self',)).filter(pk__in=totals).select_related(
        'material', 'warehouse', 'location').order_by('pk')
    for balance in balances:
        validate_payload_company({'companyId': company_id}, balance, required=True)
        try:
            require_active(balance.warehouse, balance.material, balance.location)
        except DomainError as error:
            error.details = {'balanceId': str(balance.pk), 'items': references[balance.pk]}
            raise
        if totals[balance.pk] > available_quantity(balance) + credits[balance.pk]:
            error = DomainError('本批多单共用批次的合计数量超过可用库存，或库存已锁定', code='INSUFFICIENT_STOCK', status_code=409)
            error.details = {'balanceId': str(balance.pk), 'quantity': format(totals[balance.pk], '.6f'),
                             'items': references[balance.pk]}
            raise error
    for feeding_id, quantity in feeding_totals.items():
        if quantity > Decimal(line_progress('production_feeding', feeding_id)['remaining']):
            error = DomainError('本批合计备货或实领超过生产剩余需求', code='SOURCE_QUANTITY_EXCEEDED', status_code=409)
            error.details = {'feedingLineId': str(feeding_id), 'items': feeding_references[feeding_id]}
            raise error
