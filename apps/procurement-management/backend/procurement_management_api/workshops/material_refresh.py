"""Refresh the relevant warehouse holds before entering an issue transaction."""
from collections import defaultdict

from ..shared.errors import require
from ..warehouse_sync.reservations.client import ReservationClient
from ..warehouse_sync.reservations.models import ACTIVE, WarehouseReservationCommand, WarehouseReservationOwner
from ..warehouse_sync.reservations.worker import apply_facts
from .models import WorkshopCommand


def refresh(task, operation_id, owner_keys):
    # Durable replays must keep working while the warehouse is offline.
    if WorkshopCommand.objects.filter(ledger_id=task.ledger_id, operation_id=operation_id).exists():
        return
    require(not WarehouseReservationCommand.objects.filter(task=task, status__in=ACTIVE).exists(),
        '本任务库存预留正在处理，请核对完成后再下发', code='WAREHOUSE_RESERVATION_BUSY', status=409)
    groups = defaultdict(list)
    for owner in WarehouseReservationOwner.objects.filter(task=task, ledger_id=task.ledger_id,
            owner_key__in=owner_keys).exclude(remote_id=''):
        company = str(owner.facts.get('companyId') or '')
        require(company, '材料预留缺少公司归属，请重新核对库存计划', code='RESERVATION_FACT_MISMATCH', status=409)
        groups[company].append(owner)
    for company, owners in groups.items():
        rows = ReservationClient().facts(task.ledger_id, company, taskId=str(task.pk))
        require(isinstance(rows, list) and all(isinstance(row, dict) and row.get('id') for row in rows),
            '仓储预留事实格式无效，请核对仓储服务', code='RESERVATION_FACT_MISMATCH', status=409)
        facts = {str(row['id']): row for row in rows}
        require(len(facts) == len(rows), '仓储预留事实重复，请刷新后核对', code='RESERVATION_FACT_MISMATCH', status=409)
        for owner in owners:
            fact = facts.get(owner.remote_id)
            expected = {'taskId': str(task.pk), 'productId': str(owner.product_id),
                'splitKey': owner.split_key, 'ownerKey': owner.owner_key, 'sourceSignature': owner.source_signature,
                'ledgerId': str(task.ledger_id), 'companyId': company, 'version': str(owner.remote_version)}
            revisions = [str(value) for value in ((fact or {}).get('factRevision', 0), owner.facts.get('factRevision', 0))]
            require(fact and all(str(fact.get(key, '')) == value for key, value in expected.items())
                and all(value.isdecimal() for value in revisions) and int(revisions[0]) >= int(revisions[1]),
                '仓储预留依据已变化，请刷新库存计划后重新下发', code='RESERVATION_FACT_MISMATCH', status=409)
            apply_facts(owner.pk, fact)
    require(not WarehouseReservationCommand.objects.filter(task=task, status__in=ACTIVE).exists(),
        '库存预留依据正在更新，请核对完成后重试', code='WAREHOUSE_RESERVATION_BUSY', status=409)
