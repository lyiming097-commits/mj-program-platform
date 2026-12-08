"""Recover durable commands and refresh actual warehouse facts via the existing worker."""
import logging
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from ...shared.errors import require
from .models import ACTIVE, WarehouseReservationCommand, WarehouseReservationOwner
from .client import ReservationClient
from .coordinator import recover

logger = logging.getLogger(__name__)


@transaction.atomic
def apply_facts(owner_id, fact):
    from ...catalogs.models import Ledger
    ledger_id = WarehouseReservationOwner.objects.values_list('ledger_id', flat=True).get(pk=owner_id)
    Ledger.objects.select_for_update().get(pk=ledger_id)
    row = WarehouseReservationOwner.objects.select_for_update().get(pk=owner_id)
    # An older in-flight refresh must not overwrite replacement or command results.
    if str(fact.get('id')) != row.remote_id or int(fact.get('version', 0)) != row.remote_version:
        return
    if WarehouseReservationCommand.objects.filter(task_id=row.task_id, status__in=ACTIVE).exists():
        return
    require(str(fact.get('taskId')) == str(row.task_id) and str(fact.get('productId')) == str(row.product_id)
        and fact.get('ownerKey') == row.owner_key, '仓储预留事实与采购依据不一致', code='RESERVATION_FACT_MISMATCH', status=409)
    if int(fact.get('factRevision', 0)) < int(row.facts.get('factRevision', 0)):
        return
    row.status, row.facts = fact['status'], fact
    row.save(update_fields=['status', 'facts', 'updated_at'])
    from ...workshops.contract_coverage import bind_pending
    bind_pending(row)
    from types import SimpleNamespace
    from ...workshops.coverage_records import reconcile
    # This is a recorded external fact refresh, not a user impersonation.
    operator = SimpleNamespace(user_id='warehouse-sync', actor_user_id='warehouse-sync', is_proxy=False)
    reconcile(operator, row.product, row.split_key, reason='warehouse-fact:' + str(fact.get('factRevision', '')))


def tick(*, client=None, heartbeat=lambda: None):
    client = client or ReservationClient()
    now = timezone.now()
    due = WarehouseReservationCommand.objects.filter(status__in=ACTIVE).filter(
        Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now)).filter(
        Q(lease_until__isnull=True) | Q(lease_until__lte=now))
    for key in list(due.order_by('created_at').values_list('pk', flat=True)[:100]):
        heartbeat()
        if WarehouseReservationCommand.objects.filter(pk=key, operation='historical-cutover').exists():
            from .history.cutover import resume
            resume(key, client=client)
        elif WarehouseReservationCommand.objects.filter(pk=key, operation='cancel-demand').exists():
            from .cancellation import recover as recover_cancel
            recover_cancel(key, client=client)
        else:
            recover(key, client=client)
    tasks = WarehouseReservationOwner.objects.exclude(remote_id='').values_list('ledger_id', 'task_id').distinct()
    for ledger, task in tasks:
        heartbeat()
        if WarehouseReservationCommand.objects.filter(task_id=task, status__in=ACTIVE).exists():
            continue
        owners = list(WarehouseReservationOwner.objects.filter(ledger_id=ledger, task_id=task))
        company = next((row.facts.get('companyId') for row in owners if row.facts.get('companyId')), None)
        if not company:
            continue
        try:
            facts = {str(fact['id']): fact for fact in client.facts(ledger, company, taskId=str(task))}
            for owner in owners:
                if owner.remote_id in facts:
                    apply_facts(owner.pk, facts[owner.remote_id])
        except Exception:
            # Preserve the last complete facts; never interpret an unreachable service as zero.
            logger.exception('Warehouse reservation refresh failed for task %s', task)
