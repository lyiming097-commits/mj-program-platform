from __future__ import annotations

import uuid
from prototype_management_api.audit.models import AuditLog
from prototype_management_api.shared.authentication import raw_request, principal_from_request
from prototype_management_api.shared.identity import actor_context


AUDIT_DETAIL_VERSION = 1


def _request_id(request) -> str:
    source = raw_request(request)
    cached = str(getattr(source, "_prototype_sw_request_id", "") or "").strip()
    if cached:
        return cached
    value = str(source.headers.get("X-Request-Id", "") or "").strip()[:128] or uuid.uuid4().hex
    setattr(source, "_prototype_sw_request_id", value)
    return value


def audit_changes(before=None, after=None) -> tuple[dict, dict]:
    from prototype_management_api.audit.normalization import normalize_audit_value

    normalized_before = normalize_audit_value(before if isinstance(before, dict) else {})
    normalized_after = normalize_audit_value(after if isinstance(after, dict) else {})
    keys = list(dict.fromkeys([*normalized_before.keys(), *normalized_after.keys()]))
    changed_keys = [
        key
        for key in keys
        if key not in normalized_before
        or key not in normalized_after
        or normalized_before[key] != normalized_after[key]
    ]
    return (
        {key: normalized_before[key] for key in changed_keys if key in normalized_before},
        {key: normalized_after[key] for key in changed_keys if key in normalized_after},
    )


def record_audit(
    request,
    *,
    object_type: str,
    object_id,
    object_label_snapshot: str | None = None,
    action: str,
    summary: str = "",
    before=None,
    after=None,
    detail_version: int | None = None,
):
    from prototype_management_api.audit.presentation import extract_object_label

    context = actor_context(request)
    normalized_before, normalized_after = audit_changes(before, after)
    resolved_object_label = (
        extract_object_label(object_type, before, after, summary)
        if object_label_snapshot is None
        else str(object_label_snapshot or "").strip()[:255]
    )
    resolved_detail_version = (
        AUDIT_DETAIL_VERSION
        if detail_version is None and (normalized_before or normalized_after)
        else max(0, int(detail_version or 0))
    )
    AuditLog.objects.create(
        object_type=object_type,
        object_id=str(object_id),
        object_label_snapshot=resolved_object_label,
        action=action,
        summary=summary,
        subject_user_id=context["subject_user_id"],
        subject_name_snapshot=(principal_from_request(request).name if principal_from_request(request) else "")[:128],
        actor_user_id=context["actor_user_id"],
        actor_name_snapshot=context["actor_name"][:128],
        before_values=normalized_before,
        after_values=normalized_after,
        detail_version=resolved_detail_version,
        request_id=_request_id(request),
    )


def record_audit_change(request, *, before=None, after=None, **kwargs):
    from prototype_management_api.audit.presentation import extract_object_label

    resolved_object_label = kwargs.pop("object_label_snapshot", None)
    if resolved_object_label is None:
        resolved_object_label = extract_object_label(
            kwargs.get("object_type"),
            before,
            after,
            kwargs.get("summary", ""),
        )
    normalized_before, normalized_after = audit_changes(before, after)
    if not normalized_before and not normalized_after:
        return None
    return record_audit(
        request,
        before=normalized_before,
        after=normalized_after,
        object_label_snapshot=resolved_object_label,
        detail_version=AUDIT_DETAIL_VERSION,
        **kwargs,
    )
