"""Durable, bounded source windows and ordered delivery; no network under row locks."""
from datetime import timedelta
from uuid import uuid4

from django.db import transaction
from django.db.models import Q, Exists, OuterRef
from django.utils import timezone

from ...application.errors import DomainError
from .client import ProcurementClient
from .importer import apply_source
from .models import ProcurementConnection, ProcurementSourceBinding, ProcurementOutbox
from .outbox import enqueue, common_payload
from .locking import lock_connection


@transaction.atomic
def source_failed(connection_id, source, error):
    connection = lock_connection(connection_id)
    binding, _ = ProcurementSourceBinding.objects.select_for_update().get_or_create(
        order_id=source['id'], defaults={'connection': connection})
    if binding.connection_id != connection.pk:
        raise DomainError('采购来源已属于其他公司', code='PROCUREMENT_COMPANY_CONFLICT', status_code=409)
    binding.status, binding.error, binding.source_snapshot = 'blocked', str(error)[:2000], source
    binding.save()
    for parent in (binding.purchase_order, binding.outsourced_order):
        if parent:
            type(parent).objects.filter(pk=parent.pk).update(source_valid=False)
    enqueue(connection, 'ack', str(binding.order_id), {**common_payload(binding), 'status': 'blocked', 'error': binding.error})
    return binding


@transaction.atomic
def import_one(connection_id, source, *, lease=None):
    current=lock_connection(connection_id)
    if lease and (not current.enabled or current.version!=lease.version or current.lease_owner!=lease.lease_owner):
        return None
    try:
        return apply_source(connection_id, source)
    except DomainError as exc:
        return source_failed(connection_id, source, exc.message)


@transaction.atomic
def _claim_connection(connection_id):
    now = timezone.now()
    row = ProcurementConnection.objects.select_for_update().get(pk=connection_id)
    if not row.enabled or (row.lease_until and row.lease_until > now):
        return None
    if not row.retry_requested and not row.window_until and row.last_success_at and now - row.last_success_at < timedelta(seconds=60):
        return None
    row.lease_owner, row.lease_until = uuid4().hex, now + timedelta(minutes=5)
    if not row.window_until:
        row.window_full = not row.last_full_at or now - row.last_full_at >= timedelta(hours=24)
        row.window_since = None if row.window_full or not row.checkpoint else row.checkpoint - timedelta(minutes=5)
        row.window_until, row.cursor = now, ''
    row.retry_requested = False
    row.save()
    return row


def sync_connection(connection_id, client=None):
    client = client or ProcurementClient()
    row = _claim_connection(connection_id)
    if not row:
        return False
    try:
        page = client.sources(ledgerId=str(row.ledger_id), updatedSince=row.window_since.isoformat() if row.window_since else None,
            syncUntil=row.window_until.isoformat(), cursor=row.cursor or None, limit=200)
        if page.get('syncUntil') != row.window_until.isoformat() or not isinstance(page.get('items'), list):
            raise DomainError('采购分页响应窗口不一致，保留原游标重试', code='PROCUREMENT_INVALID_PAGE', status_code=503)
        for source in page['items']:
            if not _renew_connection(row):
                return False
            if str(source.get('ledgerId')) != str(row.ledger_id):
                raise DomainError('采购分页返回其他账套来源', code='PROCUREMENT_INVALID_PAGE', status_code=503)
            if import_one(row.pk, source, lease=row) is None:
                return False
        # Re-read blocked orders instead of blindly replaying an obsolete snapshot.
        if not row.cursor:
            for binding in row.sources.filter(status='blocked').order_by('pk')[:50]:
                if not _renew_connection(row):
                    return False
                try:
                    source=client.source(binding.order_id)
                    if import_one(row.pk, source, lease=row) is None:
                        return False
                except DomainError as exc:
                    if exc.status_code >= 500:
                        raise
        with transaction.atomic():
            current = ProcurementConnection.objects.select_for_update().get(pk=row.pk)
            if current.lease_owner != row.lease_owner:
                return False
            current.cursor = page.get('nextCursor') or ''
            if not current.cursor:
                current.checkpoint = current.window_until
                if current.window_full:
                    current.last_full_at = current.window_until
                current.window_since, current.window_until = None, None
            current.last_success_at, current.last_error = timezone.now(), ''
            current.lease_owner, current.lease_until = '', None
            current.save()
        return True
    except (DomainError, ValueError, KeyError, TypeError) as exc:
        ProcurementConnection.objects.filter(pk=row.pk, lease_owner=row.lease_owner).update(
            last_error=str(exc)[:2000], lease_until=timezone.now()+timedelta(seconds=60), lease_owner='')
        return False


def _renew_connection(row):
    return ProcurementConnection.objects.filter(pk=row.pk, lease_owner=row.lease_owner, version=row.version, enabled=True).update(
        lease_until=timezone.now()+timedelta(minutes=5)) == 1


@transaction.atomic
def _claim_message():
    now = timezone.now()
    previous = ProcurementOutbox.objects.filter(connection_id=OuterRef('connection_id'), pk__lt=OuterRef('pk')).filter(
        Q(payload__orderId=OuterRef('payload__orderId')) |
        Q(kind=OuterRef('kind'), source_key=OuterRef('source_key'))).exclude(status__in=['sent', 'exported'])
    rows = ProcurementOutbox.objects.select_for_update(skip_locked=True).filter(status='pending').filter(
        Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now)).filter(
        Q(lease_until__isnull=True) | Q(lease_until__lte=now)).alias(
            has_previous=Exists(previous)).filter(has_previous=False).order_by('pk')[:1]
    for row in rows:
        row.lease_owner, row.lease_until = uuid4().hex, now + timedelta(seconds=30)
        row.save(update_fields=['lease_owner', 'lease_until'])
        return row
    return None


def deliver_one(client=None):
    row = _claim_message()
    if not row:
        return False
    try:
        (client or ProcurementClient()).feedback({'kind': row.kind, 'key': row.source_key,
            'revision': row.revision, 'payload': row.payload})
        ProcurementOutbox.objects.filter(pk=row.pk, lease_owner=row.lease_owner).update(status='sent',
            sent_at=timezone.now(), last_error='', lease_until=None, lease_owner='')
    except DomainError as exc:
        retry = exc.status_code >= 500 or exc.status_code in (408, 429)
        ProcurementOutbox.objects.filter(pk=row.pk, lease_owner=row.lease_owner).update(
            status='pending' if retry else 'blocked', attempts=row.attempts+1, last_error=exc.message[:2000],
            next_attempt_at=timezone.now()+timedelta(seconds=min(300, 5*2**min(row.attempts, 6))),
            lease_until=None, lease_owner='')
    return True
