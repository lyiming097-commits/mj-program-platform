from collections import defaultdict
from uuid import uuid5

from django.db import transaction

from ..common import get_object
from ..contracts import command_key
from ..errors import DomainError, command_context
from ..source_receiving import SOURCES, register_receiving
from ..inbound_posting import create_inbound
from ...companies.scope import validate_payload_company
from ...operations.models import OutboundOrderLine
from .common import batch_rows, run_batch


@transaction.atomic
def receive_sources(kind, payload, *, actor):
    rows = batch_rows(payload, 'orders', id_field='orderId')
    model, _, _, _, label, number_field = SOURCES[kind]
    if payload.get('inboundType', label) != label:
        raise DomainError('同批只能处理一种入库类型', code='MIXED_INBOUND_TYPES')
    if payload.get('key') and any(row.get('revision') is None for row in rows):
        raise DomainError('请提供各来源的当前版本', code='REVISION_CONFLICT', status_code=409)

    def execute():
        documents = []
        for row in sorted(rows, key=lambda entry: str(entry['orderId'])):
            source = get_object(model, row['orderId'], lock=True)
            with command_context(f'{label}来源 {getattr(source, number_field)}'):
                documents.extend(register_receiving(kind, source.pk, {**row, 'companyId': payload['companyId'], 'zeroCostConfirmed': payload.get('zeroCostConfirmed',False)},
                                                    actor=actor, key=row.get('key')))
        return documents
    return run_batch(payload, 'receive_' + kind, actor=actor, execute=execute)


@transaction.atomic
def create_receipts(payload, *, actor):
    rows = batch_rows(payload, 'documents')
    kind = payload.get('inboundType')
    if kind not in ('退料入库', '其他入库'):
        raise DomainError('批量创建仅支持退料或其他入库，请分别从真实来源登记', code='INVALID_INBOUND_TYPE')

    def execute():
        documents = []
        seen = set()
        for index, row in enumerate(rows, 1):
            if row.get('inboundType', kind) != kind:
                raise DomainError('同批只能处理一种入库类型', code='MIXED_INBOUND_TYPES')
            with command_context(f'第 {index} 组{kind}'):
                data = {**row, 'companyId': payload['companyId'], 'inboundType': kind, 'zeroCostConfirmed': payload.get('zeroCostConfirmed',False)}
                if kind == '其他入库':
                    documents.append(create_inbound(data, actor=actor))
                    continue
                groups = defaultdict(list)
                for line in row.get('lines', []):
                    original = get_object(OutboundOrderLine, line.get('originalIssueLineId'), lock=True)
                    validate_payload_company(payload, original, required=True)
                    if original.pk in seen:
                        raise DomainError('同批原领料行不能重复', code='INVALID_LINES')
                    seen.add(original.pk)
                    warehouse = line.get('warehouseId', row.get('warehouseId'))
                    location = line.get('locationId')
                    groups[(original.outbound_order_id, str(warehouse), str(location))].append(line)
                if not groups:
                    raise DomainError('请选择真实原领料明细', code='INVALID_LINES')
                for group, lines in sorted(groups.items()):
                    child = {**data, 'warehouseId': group[1], 'lines': [
                        {k: value for k, value in line.items() if k != 'warehouseId'} for line in lines],
                        'key': str(uuid5(command_key(row.get('key')), ':'.join(map(str, group))))}
                    documents.append(create_inbound(child, actor=actor))
        return documents
    return run_batch(payload, 'create', actor=actor, execute=execute)
