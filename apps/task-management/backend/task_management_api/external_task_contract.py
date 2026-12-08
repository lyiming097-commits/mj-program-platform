"""Version 1 provider contract. Validate whole responses before writing anything."""
import hashlib
import json
import re
from datetime import date

from django.utils.dateparse import parse_datetime
from django.utils import timezone

from .task_permissions import TaskDomainError

STATUSES = {"not_started", "processing", "pending_confirmation", "completed", "terminated"}
EDITABLE_FIELDS = {"title", "assignee", "startDate", "dueDate"}
ACTIONS = {"complete", "reopen", "terminate"}
APP_ID = re.compile(r"[a-z][a-z0-9-]{0,49}\Z")


def invalid(message="来源系统返回的数据不符合任务接口规范"):
    raise TaskDomainError(message, code="EXTERNAL_CONTRACT_INVALID", status=502)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def string(value, maximum, *, empty=False):
    if (not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip())
            or re.search(r"[\x00-\x1f\ud800-\udfff]", value)):
        invalid()
    return value


def integer(value, *, minimum=1, maximum=2**53 - 1):
    if type(value) is not int or not minimum <= value <= maximum:
        invalid()
    return value


def person(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"userId", "name"}:
        invalid()
    return {"userId": string(value["userId"], 64), "name": string(value["name"], 255, empty=True)}


def day(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        invalid()
    try:
        return date.fromisoformat(value)
    except ValueError:
        invalid()


def stamp(value):
    if value is None:
        return None
    try:
        result = parse_datetime(value) if isinstance(value, str) else None
    except ValueError:
        result = None
    if result is None or timezone.is_naive(result):
        invalid()
    return result


def access(value, *, revoked=False):
    if not isinstance(value, dict) or type(value.get("canView")) is not bool:
        invalid()
    version = integer(value.get("version"))
    ttl = integer(value.get("ttlSeconds"), minimum=0, maximum=300)
    fields, actions = value.get("editableFields", []), value.get("actions", [])
    if (not isinstance(fields, list) or any(not isinstance(f, str) or f not in EDITABLE_FIELDS for f in fields)
            or not isinstance(actions, list) or any(not isinstance(a, str) or a not in ACTIONS for a in actions)
            or type(value.get("canLocate", False)) is not bool):
        invalid()
    can_view = value["canView"]
    if revoked == can_view or (not can_view and (fields or actions or value.get("canLocate"))):
        invalid()
    return {"version": version, "ttl": ttl, "canView": can_view,
            "capabilities": {"editableFields": sorted(set(fields)), "actions": sorted(set(actions)),
                             "canLocate": value.get("canLocate", False)}}


def item(raw):
    if not isinstance(raw, dict):
        invalid()
    external_id = string(raw.get("id"), 191)
    kind = raw.get("kind", "upsert")
    if not isinstance(kind, str) or kind not in {"upsert", "deleted", "revoked"}:
        invalid()
    value = {"id": external_id, "kind": kind}
    if kind == "revoked":
        return {**value, "access": access(raw.get("access"), revoked=True)}
    value["version"] = integer(raw.get("version"))
    if kind == "deleted":
        return {**value, "fingerprint": digest(value)}
    status = raw.get("status")
    if not isinstance(status, str) or status not in STATUSES or "assignee" not in raw:
        invalid()
    start, due, ended = day(raw.get("startDate")), day(raw.get("dueDate")), stamp(raw.get("endedAt"))
    if start and due and start > due:
        invalid("来源任务的开始日期晚于预计完成日期")
    unknown_end = raw.get("endedAtUnknown", False)
    if type(unknown_end) is not bool or (unknown_end and (status not in {"completed", "terminated"} or ended is not None)):
        invalid("结束时间未记录标记只能用于缺少实际结束时间的已结束任务")
    if (status in {"completed", "terminated"}) != (ended is not None or unknown_end):
        invalid("来源任务的结束状态必须与实际结束时间一致")
    pending_action = raw.get("pendingAction", "")
    if not isinstance(pending_action, str) or ((status == "pending_confirmation" and pending_action not in {"complete", "terminate"})
            or (status != "pending_confirmation" and pending_action)):
        invalid()
    # Only normalized source-owned fields enter the shared fingerprint. Access
    # is user-specific and local layout/tags are deliberately not source fields.
    value.update(title=string(raw.get("title"), 2000), status=status,
                 statusLabel=string(raw.get("statusLabel", ""), 128, empty=True),
                 assignee=person(raw["assignee"]), creator=person(raw.get("creator")),
                 startDate=start.isoformat() if start else None, dueDate=due.isoformat() if due else None,
                 endedAt=ended.isoformat() if ended else None, pendingAction=pending_action,
                 createdAt=stamp(raw.get("createdAt")), updatedAt=stamp(raw.get("updatedAt")))
    for name in ("createdAt", "updatedAt"):
        value[name] = value[name].isoformat() if value[name] else None
    if unknown_end:
        value["endedAtUnknown"] = True
    value["fingerprint"] = digest(value)
    value["access"] = access(raw.get("access"))
    return value


def command(raw):
    if not isinstance(raw, dict) or set(raw) - {"action", "fields"}:
        invalid("任务操作格式错误")
    action = raw.get("action")
    if action == "update":
        fields = raw.get("fields")
        if not isinstance(fields, dict) or not fields or set(fields) - EDITABLE_FIELDS:
            invalid("包含不支持的外来任务字段")
        result = {}
        for key, value in fields.items():
            if key == "title":
                result[key] = string(value, 2000)
            elif key == "assignee":
                result[key] = person(value)
            else:
                parsed = day(value)
                result[key] = parsed.isoformat() if parsed else None
        return {"action": action, "fields": result}
    if not isinstance(action, str) or action not in ACTIONS or set(raw) != {"action"}:
        invalid("不支持的外来任务操作")
    return {"action": action}
