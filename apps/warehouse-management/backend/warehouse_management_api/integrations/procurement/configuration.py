"""Explicit administrator bindings; never infer a company from an order's name."""
from uuid import UUID
from django.db import transaction

from ...application.errors import DomainError
from ...companies.scope import get_company
from ...master_data.models import Warehouse
from .models import ProcurementConnection


@transaction.atomic
def configure(payload, ledgers):
    company = get_company(payload.get('companyId'), required=True, active=True, lock=True)
    try:
        ledger_id = UUID(str(payload.get('ledgerId')))
    except (ValueError, TypeError):
        raise DomainError('请选择真实采购账套', code='PROCUREMENT_LEDGER_REQUIRED') from None
    ledger = next((row for row in ledgers if row['id'] == str(ledger_id) and row['enabled']), None)
    if not ledger:
        raise DomainError('采购账套不存在或已停用', code='PROCUREMENT_LEDGER_INACTIVE', status_code=409)
    ids = payload.get('warehouseIds')
    if not isinstance(ids, list) or not ids or any(not str(x).isdigit() for x in ids) or len(set(map(str,ids))) != len(ids):
        raise DomainError('请明确选择不重复的允许收货仓库', code='INVALID_WAREHOUSE_SCOPE')
    if Warehouse.objects.filter(company=company, pk__in=ids, status='在用').count() != len(ids):
        raise DomainError('允许收货仓库必须属于当前公司且在用', code='INVALID_WAREHOUSE_SCOPE')
    row = ProcurementConnection.objects.select_for_update().filter(company=company).first()
    expected = str(payload.get('expectedVersion', '0'))
    if expected != str(row.version if row else 0):
        raise DomainError('采购绑定已被修改，请重新加载', code='REVISION_CONFLICT', status_code=409)
    if row and str(row.ledger_id) != str(ledger_id) and (row.sources.exists() or row.production_sources.exists()):
        raise DomainError('已有来源的绑定不能更换采购账套', code='PROCUREMENT_BINDING_IMMUTABLE', status_code=409)
    if ProcurementConnection.objects.filter(ledger_id=ledger_id).exclude(company=company).exists():
        raise DomainError('该采购账套已绑定其他仓储公司', code='PROCUREMENT_COMPANY_CONFLICT', status_code=409)
    if row is None:
        row = ProcurementConnection(company=company, ledger_id=ledger_id)
    else:
        row.version += 1
    if row.pk and row.ledger_id != ledger_id:
        row.checkpoint, row.last_success_at, row.last_error = None, None, ''
    row.ledger_id, row.ledger_name = ledger_id, ledger['name']
    row.warehouse_ids, row.enabled, row.retry_requested = list(map(str, ids)), True, True
    row.last_full_at = None
    # A response read under the previous scope cannot commit a cursor or source.
    row.window_since, row.window_until, row.cursor = None, None, ''
    row.production_cursor, row.production_window_until, row.production_last_success_at = '', None, None
    row.feeding_cursor, row.feeding_window_until, row.feeding_last_success_at = '', None, None
    row.lease_owner, row.lease_until = '', None
    row.save()
    return row


@transaction.atomic
def retry(company_id):
    company = get_company(company_id, required=True, active=True, lock=True)
    row = ProcurementConnection.objects.select_for_update().filter(company=company, enabled=True).first()
    if row is None:
        raise DomainError('请先保存采购绑定以启用对接', code='PROCUREMENT_CONNECTION_REQUIRED')
    row.retry_requested = True
    row.production_last_success_at = None
    row.feeding_last_success_at = None
    row.save(update_fields=['retry_requested', 'production_last_success_at', 'feeding_last_success_at', 'updated_at'])
    row.messages.filter(status='blocked').update(status='pending', next_attempt_at=None)
    return row
