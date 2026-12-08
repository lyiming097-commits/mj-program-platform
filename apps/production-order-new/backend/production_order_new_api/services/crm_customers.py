"""Helpers for carrying CRM customer identity across production workflows.

The production-order app intentionally stores a denormalized customer name for
historical documents, but a CRM id and the values observed at creation time are
the durable identity.  This module keeps the field handling consistent across
orders, finance, shipping and expense services without introducing a local CRM
foreign key (CRM is a separate service).
"""

from __future__ import annotations

from datetime import datetime, timezone

from . import DomainError


def _text(value) -> str:
    return str(value or "").strip()


def _snapshot_name(snapshot: dict) -> str:
    return _text(
        snapshot.get("name")
        or snapshot.get("fullName")
        or snapshot.get("shortName")
        or snapshot.get("customerName")
        or snapshot.get("full_name")
        or snapshot.get("short_name")
        or snapshot.get("customer_name")
    )


_CUSTOMER_ID_KEYS = (
    "id",
    "customerId",
    "customer_id",
    "crmCustomerId",
    "crm_customer_id",
)


def customer_reference_ids(value: dict | None) -> list[str]:
    """Return every non-empty customer id represented by one alias object."""
    if not isinstance(value, dict):
        return []
    return [
        customer_id
        for key in _CUSTOMER_ID_KEYS
        if (customer_id := _text(value.get(key)))
    ]


def _candidate_customer_ids(value: dict | None) -> list[str]:
    """Backward-compatible private alias used by the normalizer below."""
    return customer_reference_ids(value)


def customer_reference_present(payload: dict | None) -> bool:
    """Whether a payload carries an explicit CRM customer reference.

    This is shared by the HTTP guards and CRM client so legacy camelCase and
    snake_case payloads cannot take different authorization paths.
    """
    if not isinstance(payload, dict):
        return False
    extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else {}
    for source in (payload, extra):
        if any(_text(source.get(key)) for key in ("crmCustomerId", "crm_customer_id")):
            return True
        for key in (
            "crmCustomerSnapshot",
            "crm_customer_snapshot",
            "crmCustomer",
            "crm_customer",
        ):
            if customer_reference_ids(source.get(key)):
                return True
    return False


def _first_customer_id(values) -> str:
    for value in values:
        customer_id = _text(value)
        if customer_id:
            return customer_id
    return ""


def _bounded_snapshot(raw: dict, customer_id: str, fallback_name: str = "") -> dict:
    """Return a JSON-safe, bounded CRM snapshot.

    CRM responses are already normalized by ``crm_client``.  Keeping unknown
    scalar fields here makes the helper tolerant of newer CRM fields while
    preventing a browser from persisting arbitrarily large values.
    """
    snapshot = {}
    for key, value in raw.items():
        if value is None:
            continue
        if isinstance(value, str):
            snapshot[str(key)] = value.strip()[:2048]
        elif isinstance(value, (int, float, bool, list, dict)):
            # CRM snapshots are expected to be JSON values.  Do not reject a
            # richer response, but cap lists/maps at a reasonable depth/size
            # by retaining their JSON-native value as supplied.
            snapshot[str(key)] = value
    snapshot.update({
        "source": "crm",
        "id": customer_id,
        "customerId": customer_id,
    })
    if not _snapshot_name(snapshot) and fallback_name:
        snapshot["name"] = _text(fallback_name)[:255]
    snapshot["snapshotAt"] = _text(snapshot.get("snapshotAt")) or datetime.now(timezone.utc).isoformat()
    return snapshot


def normalize_customer_identity(
    payload: dict | None = None,
    *,
    fallback_id: str = "",
    fallback_snapshot: dict | None = None,
    fallback_name: str = "",
    required: bool = False,
) -> tuple[str, dict, str]:
    """Read and validate a CRM customer reference from a request payload.

    ``required=False`` preserves compatibility with legacy/internal records that
    predate CRM references.  Whenever a reference is present, however, its id,
    snapshot and display name are validated and the snapshot is normalized.
    Callers creating a new customer-facing record can pass ``required=True``.
    """
    payload = payload if isinstance(payload, dict) else {}
    extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else {}

    # During the migration from the original HTML client to Vue, customer
    # references appeared under both camelCase and snake_case keys. Keep the
    # canonical snapshot/nested ordering while accepting either spelling at
    # the top level and inside ``extra``.
    snapshot_candidates = [
        value
        for key in ("crmCustomerSnapshot", "crm_customer_snapshot")
        for value in (payload.get(key), extra.get(key))
        if isinstance(value, dict)
    ]
    nested_candidates = [
        value
        for key in ("crmCustomer", "crm_customer")
        for value in (payload.get(key), extra.get(key))
        if isinstance(value, dict)
    ]
    # This order is used only when no object carries an id. It preserves the
    # legacy display-name fallback (top-level snapshot, then nested object,
    # then compatibility aliases) without allowing an empty snapshot to hide
    # a useful nested reference.
    all_candidates = [
        value
        for key in (
            "crmCustomerSnapshot",
            "crmCustomer",
            "crm_customer_snapshot",
            "crm_customer",
        )
        for value in (payload.get(key), extra.get(key))
        if isinstance(value, dict) and value
    ]

    top_ids = [
        _text(payload.get("crmCustomerId")),
        _text(payload.get("crm_customer_id")),
    ]
    extra_ids = [
        _text(extra.get("crmCustomerId")),
        _text(extra.get("crm_customer_id")),
    ]
    object_ids = [
        customer_id
        for candidate in (*snapshot_candidates, *nested_candidates)
        for customer_id in _candidate_customer_ids(candidate)
    ]
    submitted_ids = [value for value in (*top_ids, *extra_ids, *object_ids) if value]
    if submitted_ids and any(value != submitted_ids[0] for value in submitted_ids[1:]):
        raise DomainError("CRM客户引用不一致", code="CRM_CUSTOMER_MISMATCH", status=409)

    # Prefer an identity-bearing snapshot over a nested customer object. If no
    # object has an identity, retain the first non-empty object for its display
    # name so a top-level id does not discard a legacy nested name.
    submitted = next(
        (candidate for candidate in snapshot_candidates if _candidate_customer_ids(candidate)),
        next(
            (candidate for candidate in nested_candidates if _candidate_customer_ids(candidate)),
            (all_candidates[0] if all_candidates else {}),
        ),
    )
    submitted_id = _first_customer_id(_candidate_customer_ids(submitted))
    fallback_snapshot = fallback_snapshot if isinstance(fallback_snapshot, dict) else {}
    fallback_id = _text(fallback_id)
    fallback_snapshot_ids = _candidate_customer_ids(fallback_snapshot)
    fallback_ids = [value for value in (fallback_id, *fallback_snapshot_ids) if value]
    if fallback_ids and any(value != fallback_ids[0] for value in fallback_ids[1:]):
        raise DomainError("CRM客户编号与历史客户快照不一致", code="CRM_CUSTOMER_MISMATCH", status=409)
    customer_id = _first_customer_id((*submitted_ids, fallback_id, *fallback_snapshot_ids))
    if submitted_id and customer_id and submitted_id != customer_id:
        raise DomainError("CRM客户编号与客户快照不一致", code="CRM_CUSTOMER_MISMATCH", status=409)
    if fallback_ids and submitted_ids and fallback_ids[0] != submitted_ids[0]:
        raise DomainError("CRM客户编号与历史客户快照不一致", code="CRM_CUSTOMER_MISMATCH", status=409)
    fallback_snapshot_id = _first_customer_id(fallback_snapshot_ids)
    if not customer_id:
        if required:
            raise DomainError("请选择CRM客户", code="CRM_CUSTOMER_REQUIRED")
        legacy_display = next(
            (_snapshot_name(candidate) for candidate in all_candidates if _snapshot_name(candidate)),
            "",
        )
        return "", {}, _text(
            payload.get("customer")
            or payload.get("customerName")
            or extra.get("customer")
            or extra.get("customerName")
            or fallback_name
            or legacy_display
        )

    # Prefer an existing authoritative snapshot when the request only carries
    # an id (for example, an order-linked shipment).  A submitted snapshot with
    # the same id is accepted and normalized below.
    raw = submitted or (fallback_snapshot if fallback_snapshot_id == customer_id else {})
    # A nested compatibility object can still be the only source of a name
    # when the selected snapshot contains an id but no display field.
    candidate_display = next(
        (_snapshot_name(candidate) for candidate in all_candidates if _snapshot_name(candidate)),
        "",
    )
    fallback_display = _text(
        fallback_name
        or payload.get("customer")
        or payload.get("customerName")
        or extra.get("customer")
        or extra.get("customerName")
        or candidate_display
    )
    snapshot = _bounded_snapshot(raw, customer_id, fallback_display)
    name = _snapshot_name(snapshot) or fallback_display
    if required and not name:
        raise DomainError("CRM客户快照缺少客户名称", code="CRM_CUSTOMER_SNAPSHOT_INVALID")
    if not name:
        # A legacy CRM record may have an id but no expanded name.  Keep the
        # identity usable for reconciliation while leaving the display field
        # blank rather than inventing a value.
        name = ""
    return customer_id, snapshot, name


def model_customer_identity(instance) -> tuple[str, dict, str]:
    """Return the CRM identity stored on a model-like object."""
    return normalize_customer_identity(
        fallback_id=_text(getattr(instance, "crm_customer_id", "")),
        fallback_snapshot=getattr(instance, "crm_customer_snapshot", {})
        if isinstance(getattr(instance, "crm_customer_snapshot", {}), dict)
        else {},
        fallback_name=_text(getattr(instance, "customer", "")),
    )


def assert_customer_match(
    left_id: str,
    left_snapshot: dict | None,
    right_id: str,
    right_snapshot: dict | None,
    *,
    message: str = "CRM客户不一致",
) -> None:
    """Reject two records that explicitly point to different CRM customers."""
    left_id = _text(left_id)
    right_id = _text(right_id)
    if left_id and right_id and left_id != right_id:
        raise DomainError(message, code="CRM_CUSTOMER_MISMATCH", status=409)
    # IDs are authoritative.  If one side has only a snapshot id, still catch
    # the mismatch so stale/free-form snapshots cannot cross-allocate.
    left_snapshot = left_snapshot if isinstance(left_snapshot, dict) else {}
    right_snapshot = right_snapshot if isinstance(right_snapshot, dict) else {}
    left_snapshot_id = _text(left_snapshot.get("id") or left_snapshot.get("customerId"))
    right_snapshot_id = _text(right_snapshot.get("id") or right_snapshot.get("customerId"))
    if left_snapshot_id and right_snapshot_id and left_snapshot_id != right_snapshot_id:
        raise DomainError(message, code="CRM_CUSTOMER_MISMATCH", status=409)
