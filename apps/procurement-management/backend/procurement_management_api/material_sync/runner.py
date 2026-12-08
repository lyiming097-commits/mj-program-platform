"""Resumable replication. Remote reads never hold database locks."""

import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from ..bom.product_archive_client import ProductArchiveClient, ProductArchiveClientError
from .models import MaterialSyncState
from .writer import apply_materials, locked_state, validate_envelope

LEASE_SECONDS = 120


def _page(client, params):
    snapshot = client.get_materials(params)
    if snapshot.stale:
        raise ProductArchiveClientError("过期物料缓存不能写入采购主档", code="STALE_MATERIAL_SOURCE")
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
        raise ProductArchiveClientError("物料分页窗口或游标无效", code="PRODUCT_ARCHIVE_INVALID_RESPONSE") from None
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
        if not state.mode:
            is_full = full or state.last_full_at is None or now - state.last_full_at >= timedelta(hours=24)
            state.mode = "full" if is_full else "incremental"
            state.window_since = None if is_full or state.checkpoint is None else state.checkpoint - timedelta(minutes=5)
            state.window_until = None
            state.cursor = ""
            state.counts = {}
        state.lease_owner = owner
        state.lease_until = now + timedelta(seconds=LEASE_SECONDS)
        state.save()
    try:
        while True:
            heartbeat()
            state = MaterialSyncState.objects.get(pk="product-archive")
            params = {"cursor": state.cursor, "updatedSince": state.window_since.isoformat() if state.window_since else None, "syncUntil": state.window_until.isoformat() if state.window_until else None}
            payload = _page(client, params)
            with transaction.atomic():
                state = locked_state()
                if state.lease_owner != owner:
                    return {"status": "lease_lost"}
                counts = apply_materials(payload["items"])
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
        MaterialSyncState.objects.filter(pk="product-archive", lease_owner=owner).update(last_error=str(exc)[:1000], lease_owner="", lease_until=None)
        raise


def ensure_materials(rows, *, client=None):
    """Refresh exactly the BOM's source IDs; callers must authorize before entry."""
    ids = sorted({int(row["materialId"]) for row in rows if str(row.get("materialId") or "").isdigit()})
    client = client or ProductArchiveClient()
    try:
        for offset in range(0, len(ids), 500):
            requested = set(ids[offset:offset + 500])
            received, material_rows, cursor, until = set(), [], None, None
            while True:
                payload = _page(client, {"materialIds": ",".join(map(str, sorted(requested))), "cursor": cursor, "syncUntil": until})
                material_rows.extend(payload["items"])
                received.update(int(row["id"]) for row in payload["items"])
                cursor, until = payload["nextCursor"], payload["syncUntil"]
                if not cursor:
                    break
            if not received <= requested:
                raise ProductArchiveClientError("物料响应包含未请求的来源 ID", code="PRODUCT_ARCHIVE_INVALID_RESPONSE")
            apply_materials(material_rows)
            if requested - received:
                return {"status": "blocked", "code": "SOURCE_MATERIAL_NOT_FOUND", "message": "部分 BOM 物料在产品档案中不存在，请核对来源物料"}
        return {"status": "ready"}
    except ProductArchiveClientError as exc:
        return {"status": "unavailable", "code": exc.code, "message": str(exc)}
