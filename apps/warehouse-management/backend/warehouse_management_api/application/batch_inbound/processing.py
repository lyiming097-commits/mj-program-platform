from django.db import transaction

from ..common import get_object
from ..errors import DomainError, command_context
from ..inbound_posting import verify_arrival, assign_putaway, complete_inbound, posting_quantity
from ..inventory_costs import require_zero_cost_confirmation, cost_line
from ...companies.scope import validate_payload_company
from ...operations.models import InboundOrder
from .common import batch_rows, run_batch, INBOUND_TYPES


@transaction.atomic
def process_receipts(stage, payload, *, actor):
    rows = batch_rows(payload, 'receipts', id_field='id')
    kind = payload.get('inboundType')
    if kind not in INBOUND_TYPES:
        raise DomainError('请选择本批入库类型', code='INVALID_INBOUND_TYPE')
    def execute():
        documents = {}
        for row in sorted(rows, key=lambda entry: str(entry['id'])):
            doc = get_object(InboundOrder, row['id'], lock=True)
            validate_payload_company(payload, doc, required=True)
            if doc.inbound_type != kind:
                raise DomainError('同批只能处理一种入库类型', code='MIXED_INBOUND_TYPES')
            documents[str(doc.pk)] = doc
        if sum(doc.lines.count() for doc in documents.values()) > 2000:
            raise DomainError('每批实际明细合计不能超过 2000 行', code='INVALID_BATCH_SIZE')
        if stage == 'post':
            require_zero_cost_confirmation([
                cost_line(doc, line, posting_quantity(line))
                for doc in documents.values() if not doc.stock_posted
                for line in doc.lines.all() if posting_quantity(line) > 0
            ], payload.get('zeroCostConfirmed', False))
        result = []
        for row in sorted(rows, key=lambda entry: str(entry['id'])):
            doc = documents[str(row['id'])]
            data = {**row, 'companyId': payload['companyId']}
            if stage == 'post' and 'zeroCostConfirmed' in payload:
                data['zeroCostConfirmed'] = payload['zeroCostConfirmed']
            version = row.get('version')
            with command_context(f'入库单 {doc.document_no}'):
                if stage == 'post':
                    result.append(complete_inbound(doc.pk, actor=actor, key=row.get('key'), version=version, payload=data))
                else:
                    command = {'verify-arrival': verify_arrival, 'putaway': assign_putaway}[stage]
                    result.append(command(doc.pk, data, actor=actor, version=version))
        return result
    return run_batch(payload, stage, actor=actor, execute=execute)
