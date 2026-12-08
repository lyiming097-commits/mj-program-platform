"""One durable production page per worker tick, independent of contract cursors."""
from datetime import timedelta
from uuid import uuid4
from django.db import transaction
from django.utils import timezone
from ....application.errors import DomainError
from ..client import ProcurementClient
from ..sync import _renew_connection
from ..models import ProcurementConnection
from .importer import apply_source, source_failed


@transaction.atomic
def claim(connection_id, purpose='receipt'):
    row = ProcurementConnection.objects.select_for_update().get(pk=connection_id)
    now = timezone.now()
    if not row.enabled or row.lease_until and row.lease_until > now:
        return None
    prefix = 'feeding' if purpose == 'feeding' else 'production'
    last = getattr(row, prefix+'_last_success_at')
    if not getattr(row, prefix+'_cursor') and last and now-last < timedelta(seconds=60):
        return None
    row.lease_owner, row.lease_until = uuid4().hex, now+timedelta(minutes=5)
    setattr(row, prefix+'_window_until', getattr(row, prefix+'_window_until') or now)
    row.save()
    return row


def sync_production(connection_id, client=None, *, purpose='receipt'):
    # Share the connection lease with contract import and UI configuration.
    row = claim(connection_id, purpose)
    if not row:
        return False
    prefix = 'feeding' if purpose == 'feeding' else 'production'
    until = getattr(row, prefix+'_window_until') or timezone.now()
    try:
        transport = client or ProcurementClient()
        params = {'ledgerId':str(row.ledger_id), 'syncUntil':until.isoformat(), 'cursor':getattr(row, prefix+'_cursor') or None, 'limit':200}
        if purpose == 'feeding':
            params['purpose'] = 'feeding'
        page = transport.production_sources(**params)
        if page.get('syncUntil') != until.isoformat() or not isinstance(page.get('items'), list):
            raise DomainError('生产来源同步窗口无效', code='PROCUREMENT_INVALID_PAGE', status_code=503)
        for source in page['items']:
            if not _renew_connection(row):
                return False
            try:
                with transaction.atomic():
                    from ..locking import lock_connection
                    current = lock_connection(row.pk)
                    if not current.enabled or current.version != row.version or current.lease_owner != row.lease_owner:
                        return False
                    if purpose == 'feeding':
                        from .feeding_importer import apply_feeding_source
                        apply_feeding_source(row.pk, source)
                    else:
                        apply_source(row.pk, source)
            except DomainError as exc:
                if purpose == 'feeding':
                    from .feeding_importer import source_failed as feeding_failed
                    feeding_failed(row.pk, source, exc.message)
                else:
                    source_failed(row.pk, source, exc.message)
        with transaction.atomic():
            current = ProcurementConnection.objects.select_for_update().get(pk=row.pk)
            if current.lease_owner != row.lease_owner:
                return False
            setattr(current, prefix+'_cursor', page.get('nextCursor') or '')
            setattr(current, prefix+'_window_until', until if page.get('nextCursor') else None)
            setattr(current, prefix+'_last_success_at', timezone.now())
            setattr(current, prefix+'_error', '')
            current.lease_owner, current.lease_until = '', None
            current.save()
        return True
    except (DomainError, ValueError, KeyError, TypeError) as exc:
        ProcurementConnection.objects.filter(pk=row.pk, lease_owner=row.lease_owner).update(**{prefix+'_error':str(exc)[:2000]},
            lease_owner='', lease_until=timezone.now()+timedelta(seconds=30))
        return False
