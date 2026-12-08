"""Optimistic concurrency for personal solution and template workspaces."""
from .api_utils import ApiError


def draft_revision(draft, template=None):
    # Include identity and timestamp so deleting/recreating a draft cannot reuse
    # a revision. Template edits also invalidate pages opened before that save.
    base = f"template:{template.updated_at.isoformat()}:" if template else ""
    return f"{base}{draft.pk}:{draft.updated_at.isoformat()}" if draft else (base or "0")


def check_draft_revision(draft, expected, template=None):
    if str(expected if expected is not None else "0") != draft_revision(draft, template):
        raise ApiError("工作草稿已在其他页面更新，请重新读取后核对修改", 409, "WORKING_DRAFT_CONFLICT")
