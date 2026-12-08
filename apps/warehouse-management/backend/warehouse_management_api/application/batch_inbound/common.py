from ..common import record_event
from ..contracts import command_key, signature
from ..errors import DomainError
from ..inbound_commands import command_event
from ...companies.scope import get_company, validate_payload_company
from ...inventory.locking import lock_command
from ...operations.models import InboundOrderEvent

MAX_DOCUMENTS = 200
MAX_LINES = 2000
INBOUND_TYPES = ('采购入库', '生产完工入库', '委外入库', '退料入库', '其他入库')


def batch_rows(payload, field, *, id_field=None):
    # Only validate here: taking the company row before command locks would
    # invert the order used by a concurrent single-document command.
    get_company(payload.get('companyId'), required=True, active=True)
    rows = payload.get(field, [])
    if not isinstance(rows, list) or not rows or len(rows) > MAX_DOCUMENTS or any(not isinstance(row, dict) for row in rows):
        raise DomainError('每批需要 1–200 个单据组', code='INVALID_BATCH_SIZE')
    if any(not isinstance(row.get('lines', []), list) for row in rows):
        raise DomainError('单据明细必须为列表', code='INVALID_LINES')
    if sum(len(row.get('lines', [])) for row in rows) > MAX_LINES:
        raise DomainError('每批明细合计不能超过 2000 行', code='INVALID_BATCH_SIZE')
    if id_field:
        ids = [str(row.get(id_field)) for row in rows]
        if len(ids) != len(set(ids)):
            raise DomainError('同批单据不能重复', code='INVALID_LINES')
    keys = [str(command_key(row['key'])) for row in rows if row.get('key')]
    if payload.get('key') and len(keys) != len(rows):
        raise DomainError('本批各单据都需要独立操作令牌', code='INVALID_IDEMPOTENCY_KEY')
    if len(keys) != len(set(keys)) or (payload.get('key') and str(command_key(payload['key'])) in keys):
        raise DomainError('批次与各单据必须使用独立令牌', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)
    for row in rows:
        if row.get('companyId') not in (None, payload['companyId']):
            raise DomainError('同批单据必须属于当前公司', code='COMPANY_MISMATCH')
    return rows


def run_batch(payload, stage, *, actor, execute):
    """The outer caller owns the transaction, including this receipt marker."""
    key = command_key(payload['key']) if payload.get('key') else None
    fingerprint = signature({'stage': stage, 'actor': actor.user_id, 'payload': payload})
    previous = None
    # Single commands acquire their command lock before the company and
    # document/source rows. Legacy batches without a root key follow it too.
    keys = {key} if key else set()
    for field in ('orders', 'documents', 'receipts'):
        keys.update(command_key(row['key']) for row in payload.get(field, []) if row.get('key'))
    for token in sorted(keys, key=str):
        lock_command('inbound_command', token)
    validate_payload_company(payload, required=True)
    if key:
        previous = command_event(key, fingerprint, 'batch_' + stage)
    documents = execute()
    if not documents or len(documents) > MAX_DOCUMENTS:
        raise DomainError('分单后最多生成 200 张入库单，请缩小本批范围', code='INVALID_BATCH_SIZE')
    if key and not previous:
        label = {'receive_purchase':'采购收货','receive_production_output':'生产完工登记','receive_outsourced':'委外收货',
                 'create':'入库登记','quality':'质检','verify-arrival':'到货核验','putaway':'上架分配','post':'确认入库'}[stage]
        event = record_event(InboundOrderEvent, 'inbound_order', documents[0], actor,
                             f'批量{label}：{len(documents)} 张单据，整批已提交', event_type='batch_' + stage)
        event.command_token, event.command_signature = key, fingerprint
        event.save(update_fields=['command_token', 'command_signature'])
    return documents
