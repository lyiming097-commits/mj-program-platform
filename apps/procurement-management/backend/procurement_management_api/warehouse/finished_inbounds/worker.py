"""Recover ambiguous responses by stable registration identity, outside local transactions."""
from datetime import timedelta
from uuid import uuid4
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from ...shared.errors import DomainError, require
from ...tasks.models import TaskNodeRecord
from ...shared.services import signature
from .models import FinishedInboundDispatch
from .services import ACTIVE
from .client import FinishedInboundClient, AssemblyCompletionInboundClient


@transaction.atomic
def claim(ident):
    row = FinishedInboundDispatch.objects.select_for_update().get(pk=ident)
    now = timezone.now()
    if row.status not in ACTIVE or row.lease_until and row.lease_until > now or row.next_attempt_at and row.next_attempt_at > now:
        return None
    row.status, row.lease_token, row.lease_until = 'running', uuid4().hex, now + timedelta(seconds=30)
    row.attempts += 1
    row.save()
    return row


def execute(ident, client=None):
    row = claim(ident)
    if not row:
        return
    client = client or (AssemblyCompletionInboundClient() if row.assembly_completion_id else FinishedInboundClient())
    try:
        try:
            result = client.status(row.payload)
            if row.assembly_completion_id and result.get('inboundType') == '其他入库':
                # Correct an untouched historical draft in place through the owning App.
                result = client.create(row.payload)
        except DomainError as exc:
            if exc.status != 404:
                raise
            result = client.create(row.payload)
        require(str(result.get('registrationId')) == str(row.source_id)
            and str(result.get('companyId')) == row.payload['companyId']
            and str(result.get('ledgerId')) == str(row.ledger_id)
            and str(result.get('warehouseId')) == row.payload['warehouseId']
            and str(result.get('productId')) == row.payload['productId']
            and bool(result.get('documentId')) and bool(result.get('documentNumber')),
            '仓储返回的入库单与原登记不一致，请核对原请求', code='WAREHOUSE_INVALID_RESPONSE', status=502)
        require(result.get('contentSignature') == signature(row.payload),
            '仓储原单内容与下推快照不一致，请核对，禁止另建单据', code='IDEMPOTENCY_CONFLICT', status=409)
        if row.assembly_completion_id:
            from ...assembly.inbound_contract import validate_production_inbound
            validate_production_inbound(result)
        with transaction.atomic():
            current = FinishedInboundDispatch.objects.select_for_update().get(pk=ident)
            if current.lease_token != row.lease_token:
                return
            # A receipt can arrive before the HTTP response; keep that newer state.
            if current.status != 'succeeded':
                current.result = result
            current.status, current.error, current.lease_until = 'succeeded', '', None
            current.next_attempt_at = None
            current.save()
            TaskNodeRecord.objects.get_or_create(task=current.task, node_id='assembly' if current.assembly_completion_id else 'purchase', kind='finished-inbound-dispatch',
                result_object={'dispatchId': str(current.pk)}, defaults={'ledger': current.ledger,
                    'note': '成品入库下推仓库：' + result['documentNumber'], 'created_by_user_id': current.created_by_user_id})
    except Exception as exc:
        uncertain = not isinstance(exc, DomainError) or exc.status >= 500 or exc.status in (408, 429)
        FinishedInboundDispatch.objects.filter(pk=ident, lease_token=row.lease_token).exclude(status='succeeded').update(
            status='retry_wait' if uncertain else 'failed', error=str(exc)[:2000] if isinstance(exc, DomainError) else '仓储响应异常，保留原请求重试核对',
            lease_until=None, next_attempt_at=timezone.now() + timedelta(seconds=min(300, 5 * 2 ** min(row.attempts, 6))) if uncertain else None)


def tick(*, heartbeat=lambda: None, client=None):
    for ident in FinishedInboundDispatch.objects.filter(status__in=ACTIVE).filter(
            Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=timezone.now())).values_list('pk', flat=True)[:100]:
        heartbeat()
        execute(ident, client=client)
