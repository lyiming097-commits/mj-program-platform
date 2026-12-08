"""Resumable replication. Remote reads never hold database locks."""

import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..bom.product_archive_client import ProductArchiveClient, ProductArchiveClientError
from .models import ProductSyncState
from .writer import apply_products, locked_state, validate_envelope

LEASE_SECONDS = 120


def _page(client, params):
    snapshot = client.get_products_sync(params)
    if snapshot.stale:
        raise ProductArchiveClientError("过期产品缓存不能写入采购主档", code="STALE_PRODUCT_SOURCE")
    payload = snapshot.payload
    try:
        until = parse_datetime(payload["syncUntil"])
        cursor = payload["nextCursor"]
        if until is None or timezone.is_naive(until) or not isinstance(payload["items"], list):
            raise ValueError()
        if cursor is not None and (not isinstance(cursor, str) or not cursor or cursor == params.get("cursor")):
            raise ValueError()
        if params.get("syncUntil") and parse_datetime(params["syncUntil"]) != until:
            raise ValueError()
        for row in payload["items"]:
            if validate_envelope(row)[1] > until:
                raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise ProductArchiveClientError("产品分页窗口或游标无效", code="PRODUCT_ARCHIVE_INVALID_RESPONSE") from None
    return payload


def run_sync(*, full=False, dry_run=False, client=None, heartbeat=lambda: None):
    client = client or ProductArchiveClient()
    if dry_run:
        count, cursor, until = 0, None, None
        while True:
            heartbeat()
            payload = _page(client, {"cursor": cursor, "syncUntil": until})
            count += len(payload["items"])
            cursor, until = payload["nextCursor"], payload["syncUntil"]
            if not cursor:
                return {"dryRun": True, "sourceCount": count, "syncUntil": until}
    owner = uuid.uuid4().hex
    with transaction.atomic():
        state = locked_state()
        now = timezone.now()
        if state.lease_until and state.lease_until > now:
            return {"status": "busy"}
        if not state.mode or (state.window_until and now - state.window_until >= timedelta(hours=23)):
            # Signed cursors expire after a day. A new full pass keeps all prior
            # successful rows; absence is never a deletion instruction.
            state.mode = "full"
            state.window_since = None
            state.window_until = None
            state.cursor = ""
            state.counts = {}
        state.lease_owner = owner
        state.lease_until = now + timedelta(seconds=LEASE_SECONDS)
        state.save()
    seen = set()
    try:
        while True:
            heartbeat()
            state = ProductSyncState.objects.get(pk="product-archive")
            params = {"cursor": state.cursor, "syncUntil": state.window_until.isoformat() if state.window_until else None}
            payload = _page(client, params)
            if payload["nextCursor"] and payload["nextCursor"] in seen:
                raise ProductArchiveClientError("产品同步游标重复", code="PRODUCT_ARCHIVE_INVALID_RESPONSE")
            seen.add(payload["nextCursor"])
            with transaction.atomic():
                state = locked_state()
                if state.lease_owner != owner:
                    return {"status": "lease_lost"}
                counts = apply_products(payload["items"])
                state.counts = {key: state.counts.get(key, 0) + count for key, count in counts.items()}
                state.window_until = parse_datetime(payload["syncUntil"])
                state.cursor = payload["nextCursor"] or ""
                state.last_error = ""
                state.lease_until = timezone.now() + timedelta(seconds=LEASE_SECONDS)
                if not state.cursor:
                    state.checkpoint = state.window_until
                    state.last_success_at = timezone.now()
                    if state.mode == "full":
                        state.last_full_at = state.last_success_at
                    result = {"status": "complete", "mode": state.mode, **state.counts}
                    state.mode = ""
                    state.lease_owner = ""
                    state.lease_until = None
                state.save()
            if not state.cursor:
                return result
    except Exception as exc:
        # Preserve the last committed page and release only our own lease.
        ProductSyncState.objects.filter(pk="product-archive", lease_owner=owner).update(last_error=str(exc)[:1000], lease_owner="", lease_until=None)
        raise
