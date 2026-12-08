"""Stage-owned handoff notes. Clients may only change their current stage text."""
from copy import deepcopy
from django.utils import timezone


def update_remarks(request, existing, stage, payload):
    result = deepcopy(existing or {})
    if "remark" not in payload:
        return result
    value = payload["remark"]
    if not isinstance(value, str) or len(value) > 2000 or "\x00" in value:
        raise ValueError("备注须为不超过2000字的文本")
    text = value.strip()
    if text == result.get(stage, {}).get("text", ""):
        return result
    if text:
        from . import views
        result[stage] = {"text": text, "authorId": views.request_user_id(request),
                         "authorName": str(getattr(request, "auth_user_name", "") or "")[:128],
                         "updatedAt": timezone.now().isoformat()}
    else:
        result.pop(stage, None)
    return result
