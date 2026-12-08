"""Task/category operation-history helpers.

History is deliberately written by command handlers instead of model signals:
tree operations use bulk updates extensively, and a signal-based audit would
both miss those writes and turn automatic sibling reindexing into user events.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping

from .models import TaskHistoryLog
from .task_permissions import request_actor_id, request_actor_name


MAX_HISTORY_DISPLAY_LENGTH = 240


def _canonical(value) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return str(value or "")


def format_history_value(value) -> str:
    if value is None or value == "":
        return "-"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, Mapping):
        text = "、".join(
            str(candidate).strip()
            for candidate in value.values()
            if candidate not in (None, "") and str(candidate).strip()
        )
    elif isinstance(value, (list, tuple, set)):
        text = "、".join(
            format_history_value(candidate)
            for candidate in value
            if candidate not in (None, "")
        )
    else:
        text = str(value).strip()
    if not text:
        return "-"
    return text if len(text) <= MAX_HISTORY_DISPLAY_LENGTH else f"{text[:MAX_HISTORY_DISPLAY_LENGTH]}..."


def history_changes(
    before: Mapping,
    after: Mapping,
    fields: Iterable[tuple[str, str]],
) -> list[dict]:
    changes = []
    for field, label in fields:
        before_value = before.get(field)
        after_value = after.get(field)
        if _canonical(before_value) == _canonical(after_value):
            continue
        changes.append({
            "field": field,
            "label": label,
            "before": format_history_value(before_value),
            "after": format_history_value(after_value),
        })
    return changes


def history_summary(
    title: str,
    *,
    changes: Iterable[Mapping] = (),
    lines: Iterable[str] = (),
) -> str:
    result = [str(title or "").strip()]
    result.extend(
        f"【{item.get('label') or item.get('field') or '内容'}】"
        f"{item.get('before') or '-'} > {item.get('after') or '-'}"
        for item in changes
    )
    result.extend(str(line or "").strip() for line in lines)
    return "\n".join(line for line in result if line)


def record_history(
    request,
    *,
    target_type: str,
    target_id,
    target_name: str,
    action: str,
    action_label: str,
    summary: str,
    node_id=None,
    details: Mapping | None = None,
) -> TaskHistoryLog:
    return TaskHistoryLog.objects.create(
        target_type=str(target_type or "").strip(),
        target_id=str(target_id or "").strip(),
        target_name=str(target_name or "").strip()[:255],
        node_id=str(node_id or "").strip(),
        action=str(action or "").strip()[:64],
        action_label=str(action_label or "").strip()[:128],
        summary=str(summary or "").strip(),
        details=dict(details or {}),
        actor_user_id=request_actor_id(request),
        actor_name=request_actor_name(request),
    )


def record_histories(request, entries: Iterable[Mapping]) -> list[TaskHistoryLog]:
    """Write a bounded set of related history rows without per-row inserts."""
    actor_user_id = request_actor_id(request)
    actor_name = request_actor_name(request)
    rows = [
        TaskHistoryLog(
            target_type=str(entry.get("target_type") or "").strip(),
            target_id=str(entry.get("target_id") or "").strip(),
            target_name=str(entry.get("target_name") or "").strip()[:255],
            node_id=str(entry.get("node_id") or "").strip(),
            action=str(entry.get("action") or "").strip()[:64],
            action_label=str(entry.get("action_label") or "").strip()[:128],
            summary=str(entry.get("summary") or "").strip(),
            details=dict(entry.get("details") or {}),
            actor_user_id=actor_user_id,
            actor_name=actor_name,
        )
        for entry in entries
    ]
    if not rows:
        return []
    return TaskHistoryLog.objects.bulk_create(rows, batch_size=500)


def _without_permission_details(value):
    if isinstance(value, dict):
        return {
            key: _without_permission_details(candidate)
            for key, candidate in value.items()
            if key != "permissions"
        }
    if isinstance(value, list):
        return [
            _without_permission_details(candidate)
            for candidate in value
            if not (
                isinstance(candidate, dict)
                and candidate.get("field") == "permissions"
            )
        ]
    return value


def serialize_history(item: TaskHistoryLog, *, redact_details: bool = False) -> dict:
    summary = item.summary
    details = dict(item.details) if isinstance(item.details, dict) else {}
    # Undo state is an internal replay contract. It can include locations the
    # current history viewer is not authorized to inspect and is never a UI
    # history field.
    details.pop("undo", None)
    if redact_details:
        summary_lines = [
            line
            for line in str(summary or "").splitlines()
            if not line.strip().startswith("【权限】")
        ]
        summary = "\n".join(summary_lines)
        details = _without_permission_details(details)
        if item.action == "permissions_updated":
            summary = item.action_label or "修改标签权限"
    return {
        "id": str(item.pk),
        "targetType": item.target_type,
        "targetId": item.target_id,
        "targetName": item.target_name,
        "nodeId": item.node_id,
        "action": item.action,
        "actionLabel": item.action_label or item.action,
        "summary": summary,
        "details": details,
        "changes": details.get("changes", []) if isinstance(details, dict) else [],
        "actorUserId": item.actor_user_id,
        "actorName": item.actor_name or item.actor_user_id,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
    }
