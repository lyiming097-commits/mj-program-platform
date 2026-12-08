"""Private archive positions. Moving or recycling these never mutates tasks."""
from django.utils import timezone

from .task_permissions import TaskDomainError

PENDING_ID = "00000000-0000-4000-8000-000000000001"
TRASH_ID = "00000000-0000-4000-8000-000000000002"
SYSTEM_IDS = {PENDING_ID, TRASH_ID}
MAX_DEPTH = 128


def system_labels():
    return [{"id": PENDING_ID, "parentId": None, "title": "待归档", "sortOrder": -2, "systemRole": "pending"},
            {"id": TRASH_ID, "parentId": None, "title": "回收站", "sortOrder": -1, "systemRole": "trash"}]


def labels_by_id(archive):
    return {row["id"]: row for row in [*system_labels(), *archive.labels]}


def is_trashed(archive, label_id):
    labels = labels_by_id(archive)
    seen = set()
    while label_id and label_id not in seen:
        if label_id == TRASH_ID:
            return True
        seen.add(label_id)
        label_id = labels.get(label_id, {}).get("parentId")
    return False


def descendants(archive, label_id):
    found, pending = set(), [label_id]
    while pending:
        current = pending.pop()
        if current in found:
            continue
        found.add(current)
        pending.extend(row["id"] for row in archive.labels if row.get("parentId") == current)
    return found


def entry(archive, kind, entry_id):
    if kind == "label" and entry_id in SYSTEM_IDS:
        raise TaskDomainError("固定分类不能移动、重命名或删除", code="ARCHIVE_FIXED_LABEL")
    rows = archive.labels if kind == "label" else archive.records if kind == "record" else []
    row = next((row for row in rows if row["id"] == entry_id), None)
    if row is None:
        raise TaskDomainError("归档节点不存在，请刷新后重试", code="ARCHIVE_ENTRY_NOT_FOUND", status=404)
    return row


def parent_key(kind):
    return "parentId" if kind == "label" else "labelId"


def validate_parent(archive, kind, parent_id):
    if parent_id and parent_id not in labels_by_id(archive):
        raise TaskDomainError("归档分类不存在", code="ARCHIVE_LABEL_NOT_FOUND", status=404)
    if kind == "record" and not parent_id:
        raise TaskDomainError("归档记录必须放在归档分类下", code="ARCHIVE_RECORD_NEEDS_LABEL")
    if kind == "label" and parent_id == PENDING_ID:
        raise TaskDomainError("待归档只收录任务记录，分类请建在任务归档下", code="ARCHIVE_LABEL_PARENT")


def siblings(archive, parent_id):
    rows = [("label", row) for row in archive.labels if row.get("parentId") == parent_id]
    rows += [("record", row) for row in archive.records if row.get("labelId") == parent_id]
    return sorted(rows, key=lambda pair: pair[1].get("sortOrder", 0))


def relocate(archive, kind, row, parent_id):
    validate_parent(archive, kind, parent_id)
    key = parent_key(kind)
    was_trashed = is_trashed(archive, row.get(key))
    now_trashed = is_trashed(archive, parent_id)
    if now_trashed and not was_trashed:
        row["trashedFrom"] = row.get(key)
        row["trashedAt"] = timezone.now().isoformat()
    elif not now_trashed:
        row.pop("trashedFrom", None)
        row.pop("trashedAt", None)
    row[key] = parent_id


def move_entries(archive, payload):
    sources = payload.get("entries")
    if not isinstance(sources, list) or not sources or len(sources) > 1000:
        raise TaskDomainError("请选择要移动的归档节点", code="INVALID_ARCHIVE_MOVE")
    selected = {}
    for source in sources:
        if not isinstance(source, dict) or source.get("kind") not in {"label", "record"} or not isinstance(source.get("id"), str):
            raise TaskDomainError("归档节点无效", code="INVALID_ARCHIVE_MOVE")
        kind, row_id = source["kind"], source["id"]
        selected[(kind, row_id)] = entry(archive, kind, row_id)
    covered = set()
    for (kind, row_id) in selected:
        if kind == "label":
            covered.update(descendants(archive, row_id))
    # A selected parent carries its branch; do not extract selected descendants.
    selected = {key: row for key, row in selected.items() if row.get(parent_key(key[0])) not in covered}
    target = payload.get("target")
    placement = payload.get("placement", "inside")
    if not isinstance(target, dict) or placement not in {"inside", "before", "after"}:
        raise TaskDomainError("归档落点无效", code="INVALID_ARCHIVE_MOVE")
    target_kind, target_id = target.get("kind"), target.get("id")
    if target_kind == "root" and placement == "inside":
        parent_id, target_row = None, None
    else:
        if target_kind not in {"label", "record"} or not isinstance(target_id, str):
            raise TaskDomainError("归档落点无效", code="INVALID_ARCHIVE_MOVE")
        if target_id in SYSTEM_IDS:
            if target_kind != "label" or placement != "inside":
                raise TaskDomainError("固定分类不能参与排序", code="ARCHIVE_FIXED_LABEL")
            target_row = labels_by_id(archive)[target_id]
        else:
            target_row = entry(archive, target_kind, target_id)
        if placement == "inside" and target_kind != "label":
            raise TaskDomainError("归档记录不能作为归档分类", code="ARCHIVE_RECORD_NEEDS_LABEL")
        parent_id = target_id if placement == "inside" else target_row.get(parent_key(target_kind))
    for (kind, row_id), row in selected.items():
        validate_parent(archive, kind, parent_id)
        if (target_kind, target_id) in selected or parent_id in covered:
            raise TaskDomainError("不能移动到自己或自己的下级", code="ARCHIVE_MOVE_CYCLE")
        relocate(archive, kind, row, parent_id)
    # Validate the whole branch depth after changes. API transaction rolls back
    # the document as a unit on any failure, including multi-selection moves.
    labels = labels_by_id(archive)
    for row in archive.labels:
        seen, current = set(), row["id"]
        while current:
            if current in seen or len(seen) >= MAX_DEPTH:
                raise TaskDomainError("归档分类层级过深或循环", code="ARCHIVE_DEPTH_LIMIT")
            seen.add(current)
            current = labels[current].get("parentId")
    ordered = [(kind, row) for kind, row in siblings(archive, parent_id) if (kind, row["id"]) not in selected]
    index = len(ordered)
    if placement != "inside":
        index = next(i for i, (kind, row) in enumerate(ordered) if kind == target_kind and row["id"] == target_id)
        index += placement == "after"
    ordered[index:index] = [(kind, row) for (kind, _), row in selected.items()]
    for index, (_, row) in enumerate(ordered):
        row["sortOrder"] = index
    return {"movedIds": [row_id for _, row_id in selected], "parentId": parent_id}


def recycle(archive, kind, row_id, *, restore=False, purge=False):
    row = entry(archive, kind, row_id)
    trashed = is_trashed(archive, row.get(parent_key(kind)))
    if restore or purge:
        if not trashed:
            raise TaskDomainError("只能恢复或彻底删除回收站中的内容", code="ARCHIVE_NOT_TRASHED")
    if purge:
        removed = descendants(archive, row_id) if kind == "label" else set()
        archive.labels = [item for item in archive.labels if item["id"] not in removed]
        archive.records = [item for item in archive.records if item.get("labelId") not in removed
            and not (kind == "record" and item["id"] == row_id)]
    else:
        if not restore and trashed:
            return {"id": row_id}
        parent_id = TRASH_ID
        if restore:
            parent_id = row.get("trashedFrom")
            if not parent_id or parent_id not in labels_by_id(archive) or is_trashed(archive, parent_id):
                parent_id = None if kind == "label" else PENDING_ID
        relocate(archive, kind, row, parent_id)
        row["sortOrder"] = max((item.get("sortOrder", 0) for _, item in siblings(archive, parent_id)), default=-1) + 1
    return {"id": row_id}
