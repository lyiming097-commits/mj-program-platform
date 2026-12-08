"""Durable manual refresh signals for the existing commerce worker."""
from django.db import transaction

from .intake import intake_block_reason
from .models import CommerceInbox, CommerceSyncState
from .protocol import require


@transaction.atomic
def request_refresh():
    state, _ = CommerceSyncState.objects.select_for_update().get_or_create(key='v1')
    started = state.manual_active_generation or state.manual_completed_generation
    if state.manual_requested_generation == started:
        state.manual_requested_generation += 1
        state.save(update_fields=['manual_requested_generation'])
    return state.manual_requested_generation


def refresh_status(generation):
    state = CommerceSyncState.objects.filter(pk='v1').first()
    require(state is not None and 0 < generation <= state.manual_requested_generation,
            '同步请求不存在', 'NOT_FOUND', 404)
    if generation <= state.manual_completed_generation:
        return 'completed'
    if intake_block_reason():
        return 'unavailable'
    if generation != state.manual_active_generation:
        return 'queued'
    return 'retrying' if state.last_error else 'running'


@transaction.atomic
def complete_refresh():
    state = CommerceSyncState.objects.select_for_update().filter(
        pk='v1', manual_apply_through__isnull=False,
    ).first()
    if state is None:
        return
    # Pending stays pending while a worker has the inbox lease. A recorded
    # failure counts as an attempt and will follow the normal inbox retry policy.
    if CommerceInbox.objects.filter(status='pending', created_at__lte=state.manual_apply_through).exists():
        return
    state.manual_completed_generation = state.manual_active_generation
    state.manual_active_generation = 0
    state.manual_apply_through = None
    state.save(update_fields=['manual_completed_generation', 'manual_active_generation', 'manual_apply_through'])
