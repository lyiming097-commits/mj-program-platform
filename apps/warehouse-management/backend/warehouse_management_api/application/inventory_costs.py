"""Explicit inventory costs and per-command acknowledgement of zero valuation."""
import re
from decimal import Decimal, localcontext, ROUND_HALF_UP
from .contracts import parse_decimal
from .errors import DomainError


def inventory_cost(value, *, label='库存单位成本'):
    if value is None or (isinstance(value, str) and not value.strip()):
        raise DomainError(f'{label}必须明确填写（可填写 0）', code='COST_REQUIRED')
    if isinstance(value, (bool, float)) or not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', str(value)):
        raise DomainError(f'{label}必须为最多六位小数的非负数', code='INVALID_DECIMAL')
    return parse_decimal(value, places=6, max_digits=22)


def confirmation_flag(value=False):
    if type(value) is not bool:
        raise DomainError('zeroCostConfirmed 必须是布尔值', code='INVALID_FIELD')
    return value


def require_zero_cost_confirmation(lines, confirmed=False):
    """Call after replay checks; lines describe actual positive quantities only."""
    confirmed = confirmation_flag(confirmed)
    zero_lines = [line for line in lines if inventory_cost(line['unitCost']) == 0]
    if zero_lines and not confirmed:
        raise DomainError('存在零成本明细，请确认按零成本办理',
                          code='ZERO_COST_CONFIRMATION_REQUIRED',
                          details={'lines': zero_lines})


def validate_confirmation_replay(entries, confirmed=False):
    confirmed = confirmation_flag(confirmed)
    if not confirmed and entries.filter(zero_cost_confirmed=True).exists():
        raise DomainError('同一操作令牌的零成本确认已改变', code='DUPLICATE_IDEMPOTENCY_KEY', status_code=409)


def cost_line(doc, line, quantity, cost=None):
    return {'companyId': str(doc.company_id), 'companyName': doc.company.name,
            'documentNo': getattr(doc, 'document_no', getattr(doc, 'task_no', str(doc.pk))),
            'lineId': str(line.pk), 'materialId': str(line.material_id),
            'materialCode': getattr(line, 'material_code', line.material.code), 'materialName': getattr(line, 'material_name', line.material.name),
            'batchNo': getattr(line, 'batch_no', ''), 'quantity': str(quantity),
            'unitCost': str(line.lot.unit_cost if cost is None else cost)}


def inventory_value(quantity, unit_cost):
    """Read projection: round each cost line once without changing saved facts."""
    with localcontext() as context:
        context.prec = 64
        return (Decimal(quantity) * Decimal(unit_cost)).quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)
