from __future__ import annotations

import uuid
from django.utils import timezone
from prototype_management_api.shared.authentication import principal_from_request


def public_no(prefix: str) -> str:
    return f"{prefix}-{timezone.localdate():%Y%m}-{uuid.uuid4().hex[:8].upper()}"


def actor_id(request) -> str:
    principal = principal_from_request(request)
    return principal.user_id if principal else ""


def actor_name(request) -> str:
    principal = principal_from_request(request)
    if not principal:
        return "当前用户"
    return principal.name or principal.user_id


def actor_context(request) -> dict[str, str]:
    principal = principal_from_request(request)
    if not principal:
        return {"subject_user_id": "", "actor_user_id": "", "actor_name": ""}
    return {
        "subject_user_id": principal.user_id,
        "actor_user_id": principal.actor_user_id or principal.user_id,
        "actor_name": principal.actor_name or principal.name or principal.user_id,
    }
