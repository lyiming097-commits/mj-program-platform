"""Collection and daily arrangement snapshots with independent optimistic revisions."""

from datetime import date
from types import SimpleNamespace

from django.utils import timezone

from .models import TaskTodoCategory, TaskTodoCategoryAssignment, TaskTodoTimelineVersion
from .personal_tree_fallback import FALLBACK_NAMES
from .task_permissions import TaskDomainError


BASELINE_DATE = date.min


def active_versions(user_id):
    return TaskTodoTimelineVersion.objects.filter(owner_user_id=user_id, is_archived=False)


def structure_date(day, *, daily=False):
    return day if daily else BASELINE_DATE


def require_task_creation_date(day):
    if day < timezone.localdate():
        raise TaskDomainError("过去日期不能新增任务，可新增标签或整理已有任务", code="TODO_PAST_TASK_CREATION_FORBIDDEN")


class TimelineAssignments(dict):
    """Shared placements and optimistic revision through existing API callers."""

    def __init__(self, values=(), *, placements=None, revision=None, daily=False):
        super().__init__(values)
        self.daily = daily
        self.placements = placements or {}
        self.revision = revision or {"baseEffectiveDate": BASELINE_DATE.isoformat(), "baseVersion": 0}


def effective_date(value=None):
    if value is None:
        return timezone.localdate()
    try:
        result = date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise TaskDomainError("请选择有效的时序日期", code="INVALID_TODO_DATE") from None
    if result == BASELINE_DATE or result.isoformat() != str(value):
        raise TaskDomainError("请选择有效的时序日期", code="INVALID_TODO_DATE")
    return result


def category_payload(category):
    result = {
        "id": str(category.pk),
        "parentId": str(category.parent_id) if category.parent_id else "",
        "parentTaskId": str(category.parent_task_id) if category.parent_task_id else "",
        "name": category.name,
        "sortOrder": category.sort_order,
    }
    if getattr(category, "parent_other", False):
        result["parentOther"] = True
    if getattr(category, "start_date", None):
        result["startDate"] = category.start_date.isoformat()
    if getattr(category, "default_role", ""):
        result["defaultRole"] = category.default_role
    if getattr(category, "content_task_id", None):
        result.update(contentTaskId=str(category.content_task_id),
                      displayType=getattr(category, "display_type", "task"))
        if getattr(category, "label_before_start", False):
            result["labelBeforeStart"] = True
    for field, attribute in (("isOriginal", "is_original"), ("rolledFromDate", "rolled_from_date"),
                             ("keepVisible", "keep_visible"), ("keepSubtree", "keep_subtree"),
                             ("legacyMemoNodeId", "legacy_memo_node_id")):
        value = getattr(category, attribute, None)
        if value is not None:
            result[field] = value
    return result


def legacy_state(user_id):
    categories = list(TaskTodoCategory.objects.filter(owner_user_id=user_id, is_deleted=False))
    ids = {category.pk for category in categories}
    assignments = {
        str(task_id): str(category_id)
        for task_id, category_id in TaskTodoCategoryAssignment.objects.filter(
            owner_user_id=user_id, category_id__in=ids,
        ).values_list("task_id", "category_id")
    }
    return [category_payload(category) for category in categories], assignments


def ensure_baseline(user_id):
    # Caller holds the user's tree lock. Capture legacy labels once.
    if not active_versions(user_id).filter(effective_date=BASELINE_DATE).exists():
        categories, assignments = legacy_state(user_id)
        TaskTodoTimelineVersion.objects.create(
            owner_user_id=user_id, effective_date=BASELINE_DATE,
            categories=categories, assignments=assignments,
            version=0,
            date_only=False,
        )


def state_for_date(user_id, day, *, daily=False):
    key = structure_date(day, daily=daily)
    version = active_versions(user_id).filter(effective_date=key).first()
    return _state(user_id, key, version, daily=daily)


def state_from_version(version):
    return _state(version.owner_user_id, version.effective_date, version, daily=version.date_only)


def _state(user_id, key, version, *, daily):
    raw, assignments = (version.categories, version.assignments) if version else ([], {}) if daily else legacy_state(user_id)
    categories = [SimpleNamespace(
        pk=int(item["id"]), name=item["name"], sort_order=int(item.get("sortOrder", 0)),
        parent_id=int(item["parentId"]) if item.get("parentId") else None,
        parent_task_id=int(item["parentTaskId"]) if item.get("parentTaskId") else None,
        parent_other=bool(item.get("parentOther")),
        start_date=date.fromisoformat(item["startDate"]) if item.get("startDate") else None,
        content_task_id=int(item["contentTaskId"]) if item.get("contentTaskId") else None,
        display_type=item.get("displayType", "label"),
        label_before_start=bool(item.get("labelBeforeStart")),
        is_original=item.get("isOriginal"),
        rolled_from_date=item.get("rolledFromDate"),
        keep_visible=item.get("keepVisible"),
        keep_subtree=item.get("keepSubtree", False),
        default_role=item.get("defaultRole", ""),
        legacy_memo_node_id=item.get("legacyMemoNodeId"),
    ) for item in raw]
    placements = {int(key): {
        "parentTaskId": int(value["parentTaskId"]) if value.get("parentTaskId") else None,
        "categoryId": int(value["categoryId"]) if value.get("categoryId") else None,
        "sortOrder": int(value.get("sortOrder", 0)),
        **({"inDay": True} if value.get("inDay") is True else {}),
        **({"hidden": True} if value.get("hidden") is True else {}),
        **({"isOriginal": value["isOriginal"]} if isinstance(value.get("isOriginal"), bool) else {}),
        **({"retainInOther": True, "otherSortOrder": int(value.get("otherSortOrder", value.get("sortOrder", 0)))}
           if value.get("retainInOther") is True else {}),
    } for key, value in (version.task_placements if version else {}).items()}
    for task_id, category_id in assignments.items():
        placements.setdefault(int(task_id), {"parentTaskId": None, "categoryId": int(category_id), "sortOrder": 100000})
    state = TimelineAssignments(
        {int(task_id): int(category_id) for task_id, category_id in assignments.items()},
        placements=placements,
        revision={"baseEffectiveDate": key.isoformat(), "baseVersion": version.version if version else 0},
        daily=daily,
    )
    pin_incoming_last(categories, state)
    return categories, state


def check_revision(assignments, payload, *, required=False):
    supplied = "baseVersion" in payload or "baseEffectiveDate" in payload
    if required or supplied:
        if any(payload.get(key) != value for key, value in assignments.revision.items()):
            raise TaskDomainError("时序结构已发生变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)


def placement_payload(task_id, placement):
    return {"taskId": str(task_id),
            "parentTaskId": str(placement.get("parentTaskId") or ""),
            "categoryId": str(placement.get("categoryId") or ""),
            "sortOrder": placement.get("sortOrder", 0),
            **({"inDay": True} if placement.get("inDay") is True else {}),
            **({"hidden": True} if placement.get("hidden") is True else {}),
            **({"isOriginal": placement["isOriginal"]} if isinstance(placement.get("isOriginal"), bool) else {}),
            **({"retainInOther": True, "otherSortOrder": placement.get("otherSortOrder", 0)}
               if placement.get("retainInOther") is True else {})}


def parents(categories, assignments, *, include_other_references=False):
    result = {}
    for category in categories:
        result[("category", category.pk)] = (
            ("category", category.parent_id) if category.parent_id else
            ("task", category.parent_task_id) if category.parent_task_id else
            ("other", None) if getattr(category, "parent_other", False) else ("day", None)
        )
    for task_id, placement in assignments.placements.items():
        result[("task", task_id)] = (
            ("task", placement["parentTaskId"]) if placement.get("parentTaskId") else
            ("category", placement["categoryId"]) if placement.get("categoryId") else
            ("day", None) if placement.get("inDay") else ("other", None)
        )
        if include_other_references and placement.get("retainInOther") and result[("task", task_id)] != ("other", None):
            result[("other-task", task_id)] = ("other", None)
    return result


def retain_other_entry(assignments, task_id):
    placement = assignments.placements.setdefault(task_id, {"parentTaskId": None, "categoryId": None, "sortOrder": 100000})
    if not placement.get("parentTaskId") and not placement.get("categoryId") and not placement.get("inDay"):
        placement.update(retainInOther=True, otherSortOrder=placement.get("sortOrder", 0))


def validate_structure(categories, assignments, max_depth=128):
    parent_map = parents(categories, assignments)
    category_ids = {category.pk for category in categories}
    for child in parent_map:
        seen = set()
        current = child
        while current[0] not in {"day", "other"}:
            if current in seen:
                raise TaskDomainError("标签和任务的父级不能形成循环", code="TODO_CATEGORY_CYCLE")
            seen.add(current)
            if len(seen) > max_depth:
                raise TaskDomainError(f"节点层级不能超过 {max_depth} 层", code="TODO_CATEGORY_DEPTH_EXCEEDED")
            if current[0] == "category" and current[1] not in category_ids:
                raise TaskDomainError("时间图标签不存在或已删除", code="TODO_CATEGORY_NOT_FOUND", status=404)
            current = parent_map.get(current, ("other", None))


def set_parent(categories_by_id, assignments, node, parent):
    kind, node_id = node
    if kind == "category":
        category = categories_by_id[node_id]
        category.parent_id = parent[1] if parent[0] == "category" else None
        category.parent_task_id = parent[1] if parent[0] == "task" else None
        category.parent_other = parent[0] == "other"
    else:
        placement = assignments.placements.setdefault(node_id, {"sortOrder": 0})
        placement.pop("hidden", None)
        placement.update(parentTaskId=parent[1] if parent[0] == "task" else None,
                         categoryId=parent[1] if parent[0] == "category" else None)
        if parent[0] == "day":
            placement["inDay"] = True
        else:
            placement.pop("inDay", None)
        if placement["categoryId"]:
            assignments[node_id] = placement["categoryId"]
        else:
            assignments.pop(node_id, None)


def move_nodes(categories, assignments, sources, target, placement, max_depth=128):
    """Move mixed roots in the user's shared tree; external trees stay intact."""
    fixed = {('category', row.pk) for row in categories if getattr(row, 'default_role', '') == 'memo'}
    if fixed.intersection(sources) or (target in fixed and placement != 'inside'):
        raise TaskDomainError('备忘录是固定分支，只能整理其内容', code='PERSONAL_MEMO_FIXED')
    by_id = {category.pk: category for category in categories}
    parent_map = parents(categories, assignments)
    selected = set(sources)
    roots = []
    for source in sources:
        current = parent_map.get(source, ("other", None))
        seen = set()
        while current not in selected and current in parent_map and current not in seen:
            seen.add(current)
            current = parent_map[current]
        if current not in selected:
            roots.append(source)
    if not roots or target in selected:
        raise TaskDomainError("不能移动到选中的节点自身", code="TODO_CATEGORY_CYCLE")
    if placement not in {"inside", "before", "after"}:
        raise TaskDomainError("无效的移动位置", code="INVALID_TODO_PLACEMENT")
    if placement != "inside" and target[0] in {"day", "other"}:
        raise TaskDomainError("固定节点不能参与排序", code="INVALID_TODO_PLACEMENT")
    destination = target if placement == "inside" else parent_map.get(target, ("other", None))
    if target[0] == "other-task":
        if target not in parents(categories, assignments, include_other_references=True):
            raise TaskDomainError("其他中的任务入口已变化，请刷新后重试", code="TODO_TIMELINE_CONFLICT", status=409)
        if ("task", target[1]) in selected:
            raise TaskDomainError("不能移动到选中的节点自身", code="TODO_CATEGORY_CYCLE")
        destination = ("task", target[1]) if placement == "inside" else ("other", None)
    for kind, node_id in roots:
        if kind == "task" and destination[0] not in {"other", "day"}:
            retain_other_entry(assignments, node_id)
    sibling_parents = parents(categories, assignments, include_other_references=True)
    def order(node):
        return (by_id[node[1]].sort_order if node[0] == "category" else
                assignments.placements.get(node[1], {}).get("otherSortOrder" if node[0] == "other-task" else "sortOrder", 0), node[0], node[1])
    siblings = sorted([node for node, parent in sibling_parents.items() if parent == destination
                       and node not in selected and not (node[0] == "other-task" and ("task", node[1]) in selected)], key=order)
    index = len(siblings) if placement == "inside" else siblings.index(target) + (placement == "after")
    for source in roots:
        set_parent(by_id, assignments, source, destination)
    siblings[index:index] = roots
    for index, node in enumerate(siblings):
        if node[0] == "category":
            by_id[node[1]].sort_order = index
        else:
            assignments.placements[node[1]]["otherSortOrder" if node[0] == "other-task" else "sortOrder"] = index
    validate_structure(categories, assignments, max_depth)
    return roots


def pin_incoming_last(categories, assignments):
    """Keep generated inboxes last among physical siblings, not by title.

    Normalize in memory on read and before writes so relative drag targets and
    new siblings agree with the canvas. Do not move parents or other siblings.
    """
    pinned_roles = {*FALLBACK_NAMES, 'memo'}
    inboxes = [row for row in categories if getattr(row, "default_role", "") in pinned_roles
               and not getattr(row, "content_task_id", None)]
    if not inboxes:
        return
    inbox_ids = {row.pk for row in inboxes}
    parent_map = parents(categories, assignments)
    def parent_key(ref):
        parent = parent_map.get(ref, ("day", None))
        return ("day", None) if parent[0] in {"day", "other"} else parent
    maximums = {}
    orders = [(('category', row.pk), row.sort_order) for row in categories if row.pk not in inbox_ids]
    orders += [(('task', pk), int(value.get('sortOrder', 0)))
               for pk, value in assignments.placements.items() if not value.get('hidden')]
    for ref, order in orders:
        key = parent_key(ref)
        maximums[key] = max(maximums.get(key, -1), order)
    role_order = {role: index for index, role in enumerate([*FALLBACK_NAMES, 'memo'])}
    for row in sorted(inboxes, key=lambda item: (role_order[item.default_role], item.sort_order, item.pk)):
        key = parent_key(('category', row.pk))
        row.sort_order = maximums.get(key, -1) + 1
        maximums[key] = row.sort_order


def save_state(user_id, day, categories, assignments, actor_id):
    from .personal_master_tree import prune_empty_inboxes
    prune_empty_inboxes(categories, assignments)
    pin_incoming_last(categories, assignments)
    daily = getattr(assignments, "daily", False)
    day = structure_date(day, daily=daily)
    revision = getattr(assignments, "revision", {"baseVersion": 0})
    placements = getattr(assignments, "placements", {})
    version, _ = TaskTodoTimelineVersion.objects.update_or_create(
        owner_user_id=user_id, is_archived=False, effective_date=day,
        defaults={
            "effective_date": day,
            "categories": [category_payload(category) for category in sorted(
                categories, key=lambda row: (row.sort_order, row.pk),
            )],
            "assignments": {str(task_id): str(category_id) for task_id, category_id in assignments.items()},
            "task_placements": {str(task_id): placement for task_id, placement in placements.items()},
            "version": revision["baseVersion"] + 1,
            "updated_by": actor_id,
            "date_only": daily,
        },
    )
    # All callers must filter this full snapshot before returning it to a client.
    return {**version_payload(version), "preservedVersions": []}


def version_payload(version):
    return {"effectiveDate": version.effective_date.isoformat(), "version": version.version,
            "dateOnly": version.date_only, "sharedTree": not version.date_only,
            "dailyArrangement": version.date_only,
            "categories": version.categories,
            "taskPlacements": [placement_payload(pk, placement) for pk, placement in version.task_placements.items()],
            "taskCategories": [{"taskId": str(pk), "categoryId": str(category_id)}
                               for pk, category_id in version.assignments.items()]}


def version_task_ids(version):
    result = {str(row[key]) for row in version.get("categories", [])
              for key in ("parentTaskId", "contentTaskId") if row.get(key)}
    for row in version.get("taskPlacements", []) + version.get("taskCategories", []):
        result.update(str(row[key]) for key in ("taskId", "parentTaskId") if row.get(key))
    for boundary in version.get("preservedVersions", []):
        result.update(version_task_ids(boundary))
    return result


def visible_version(version, visible_task_ids):
    visible = {str(pk) for pk in visible_task_ids}
    result = {**version, "categories": visible_categories(version["categories"], visible)}
    if "taskPlacements" in version:
        result["taskPlacements"] = [{**row, "parentTaskId": row.get("parentTaskId", "")
                                    if str(row.get("parentTaskId")) in visible else ""}
                                   for row in version["taskPlacements"] if str(row["taskId"]) in visible]
    if "taskCategories" in version:
        result["taskCategories"] = [row for row in version["taskCategories"] if str(row["taskId"]) in visible]
    if "preservedVersions" in version:
        result["preservedVersions"] = [visible_version(row, visible) for row in version["preservedVersions"]]
    return result


def visible_categories(categories, visible_task_ids):
    visible = {str(value) for value in visible_task_ids}
    removed = {str(row["id"]) for row in categories if row.get("contentTaskId")
               and str(row["contentTaskId"]) not in visible}
    return [{**row,
             "parentId": "" if str(row.get("parentId")) in removed else row.get("parentId", ""),
             "parentTaskId": row.get("parentTaskId", "") if str(row.get("parentTaskId")) in visible else ""}
            for row in categories if str(row["id"]) not in removed]


def workspace_versions(user_id, visible_task_ids):
    versions = list(active_versions(user_id))
    if not versions:
        categories, assignments = legacy_state(user_id)
        versions = [SimpleNamespace(effective_date=BASELINE_DATE, categories=categories, assignments=assignments,
                                    task_placements={}, version=0, date_only=False)]
    visible = {str(task_id) for task_id in visible_task_ids}
    return [{
        "effectiveDate": version.effective_date.isoformat(),
        "version": version.version,
        "dateOnly": version.date_only, "sharedTree": not version.date_only,
        "dailyArrangement": version.date_only,
        "categories": visible_categories(version.categories, visible),
        "taskPlacements": [placement_payload(task_id, {
            **placement, "parentTaskId": placement.get("parentTaskId")
            if str(placement.get("parentTaskId")) in visible else None,
        }) for task_id, placement in version.task_placements.items() if task_id in visible],
        "taskCategories": [
            {"taskId": task_id, "categoryId": category_id}
            for task_id, category_id in version.assignments.items() if task_id in visible
        ],
    } for version in versions]
