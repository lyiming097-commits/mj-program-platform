"""Explicit, auditable conversion of legacy positions to document trees.

Schema migration does not change live data. The management command previews a
fingerprint and only applies an exact, revalidated plan inside one transaction.
Legacy rows remain as recovery history, never the authority for migrated maps.
"""
from collections import defaultdict
from datetime import date
from types import SimpleNamespace
import hashlib
import json
import uuid

from django.db import transaction

from . import task_document as graph
from .models import (TaskItem, TaskMindMapDocument, TaskTreeNode, TaskTodoTimelineVersion, TaskWorkspace,
    TaskCategory, TaskDepartment, TaskUserView, TaskPoolState)
from .task_document_service import document_key


NAMESPACE = uuid.UUID("b313a9b3-18ca-4622-a29e-25ed38fec9db")


def _entry(key, *, scope, owner="", department_id=None, view_id=None, kind="tree", day=None, title="总目录"):
    return {"id": str(uuid.uuid5(NAMESPACE, key)), "key": key, "scope": scope, "owner_user_id": owner,
        "department_id": department_id, "view_id": view_id, "kind": kind,
        "effective_date": day.isoformat() if day else None, "document": graph.new_document(title)}


def timeline_document(version, tasks, *, deleted_ids=(), text_ids=(), adjustments=None):
    """Preserve every explicit occurrence, including repeated references."""
    data = graph.new_document("我的工作计划" if version.date_only else "全部计划")
    rows = data["nodes"]
    categories = {str(row["id"]): row for row in version.categories}
    placements = {str(key): value for key, value in version.task_placements.items()}
    for task_id, category_id in version.assignments.items():
        placements.setdefault(str(task_id), {"categoryId": str(category_id), "sortOrder": 100000})
    def parent(row, *, category=False):
        category_id = str(row.get("parentId" if category else "categoryId") or "")
        task_id = str(row.get("parentTaskId") or "")
        if category_id in categories:
            return "c:" + category_id
        if task_id in placements and not placements[task_id].get("hidden"):
            return "t:" + task_id
        return "root"
    ordered, removed = [], []
    for key, source in categories.items():
        task_id = str(source.get("contentTaskId") or "")
        task = tasks.get(task_id)
        kind = "text" if not task_id or task_id in text_ids or (task and not task.is_task) or source.get("displayType", "task") == "label" else (
            "task" if source.get("isOriginal") is True else "reference")
        if task_id and not task and task_id not in deleted_ids:
            raise graph.DocumentError(f"日期位置 {key} 对应任务 {task_id} 不存在")
        row = {"id": "c:" + key, "parentId": parent(source, category=True), "type": kind, "version": 1,
            "meta": {"legacyCategoryId": key, **{name: source[name] for name in (
                "startDate", "defaultRole", "rolledFromDate", "keepVisible", "keepSubtree", "parentOther",
                "legacyMemoNodeId", "labelBeforeStart") if name in source}}}
        row["text" if kind == "text" else "taskId"] = (
            task.content if task and not task.is_task else source.get("name", "")) if kind == "text" else task_id
        if task_id in deleted_ids and kind != "text":
            removed.append(row["id"])
        ordered.append((int(source.get("sortOrder", 0)), "c", key, row))
    for task_id, source in placements.items():
        if source.get("hidden"):
            continue
        task = tasks.get(task_id)
        if not task and task_id not in deleted_ids:
            raise graph.DocumentError(f"日期位置对应任务 {task_id} 不存在")
        kind = "task" if source.get("isOriginal") is True else "reference"
        row = {"id": "t:" + task_id, "parentId": parent(source), "type": kind,
            "taskId": task_id, "version": 1, "meta": {"legacyTaskPlacement": task_id,
                **{name: source[name] for name in ("inDay", "retainInOther", "otherSortOrder") if name in source}}}
        if task_id in deleted_ids:
            removed.append(row["id"])
        elif not task.is_task or task_id in text_ids:
            row.update(type="text", text=task.content)
            row.pop("taskId")
        ordered.append((int(source.get("sortOrder", 0)), "t", task_id, row))
    rows.extend(row for _, _, _, row in sorted(ordered, key=lambda value: value[:3]))
    if removed:
        data = graph.remove(data, removed)
        if adjustments is not None:
            adjustments.append({"kind": "remove_deleted_task_positions", "count": len(removed)})
    return graph.validate(data)


def build_plan(*, orphan_policy="block"):
    if orphan_policy not in {"block", "restore", "delete", "text"}:
        raise graph.DocumentError("无本体任务处理方式无效")
    tasks = {str(task.pk): task for task in TaskItem.objects.filter(is_deleted=False).select_related("original_node").order_by("pk")}
    deleted_ids = set(map(str, TaskItem.objects.filter(is_deleted=True).values_list("pk", flat=True)))
    text_ids = {str(task.pk) for task in tasks.values() if task.original_node_id
        and task.original_node.display_type == "label" and not task.original_node.is_deleted}
    entries, problems, orders, adjustments = {}, [], {}, []
    views = list(TaskUserView.objects.filter(is_deleted=False).order_by("pk"))
    entries["company"] = _entry("company", scope="company", title="公司")
    for department in TaskDepartment.objects.order_by("pk"):
        key = document_key("department", department.pk)
        entries[key] = _entry(key, scope="department", department_id=department.pk, title=department.name)
    for view in views:
        if view.key == "":
            key = document_key("person", owner=view.owner_user_id, view_id=view.pk)
            entries[key] = _entry(key, scope="person", owner=view.owner_user_id, view_id=view.pk, title=view.root_name)
    categories = list(TaskCategory.objects.filter(is_active=True).order_by("sort_order", "pk"))
    category_ids = {row.pk for row in categories}
    nodes = list(TaskTreeNode.objects.filter(is_deleted=False, task__is_deleted=False).select_related("tree_view").order_by("sort_order", "pk"))
    by_id = {node.pk: node for node in nodes}
    for node in nodes:
        if node.tree_view_id and node.tree_view.is_deleted:
            problems.append(f"节点 {node.pk} 仍指向已删除视图 {node.tree_view_id}，需先确认处置")
            continue
        key = document_key(node.tree_scope, node.tree_department_id, node.tree_user_id, node.tree_view_id)
        if key not in entries:
            entries[key] = _entry(key, scope=node.tree_scope, owner=node.tree_user_id,
                department_id=node.tree_department_id, view_id=node.tree_view_id,
                title=node.tree_view.root_name if node.tree_view_id else "公司" if node.tree_scope == "company" else "总目录")
        task = tasks[str(node.task_id)]
        kind = "text" if node.display_type == "label" or not task.is_task or str(task.pk) in text_ids else (
            "task" if task.original_node_id == node.pk else "reference")
        parent = (str(node.parent_node_id) if node.parent_node_id in by_id else
            f"legacy-category:{node.category_id}" if node.category_id in category_ids else "root")
        row = {"id": str(node.pk), "parentId": parent, "type": kind, "version": node.version,
            "meta": {"legacyNodeId": str(node.pk)}}
        row["text" if kind == "text" else "taskId"] = task.content if kind == "text" else str(task.pk)
        entries[key]["document"]["nodes"].append(row)
        orders[row["id"]] = (node.sort_order, 1, node.pk)
    for category in categories:
        key = document_key(category.tree_scope, category.tree_department_id, category.tree_user_id, category.tree_view_id)
        if key not in entries:
            entries[key] = _entry(key, scope=category.tree_scope, owner=category.tree_user_id,
                department_id=category.tree_department_id, view_id=category.tree_view_id)
        parent = str(category.parent_node_id) if category.parent_node_id in by_id else (
            f"legacy-category:{category.parent_id}" if category.parent_id in category_ids else "root")
        entries[key]["document"]["nodes"].append({"id": f"legacy-category:{category.pk}", "parentId": parent,
            "type": "text", "text": category.name, "version": 1})
        orders[f"legacy-category:{category.pk}"] = (category.sort_order, 0, category.pk)
    for entry in entries.values():
        entry["document"]["nodes"][1:] = sorted(entry["document"]["nodes"][1:], key=lambda row: orders[row["id"]])
    versions = list(TaskTodoTimelineVersion.objects.filter(is_archived=False).order_by("owner_user_id", "effective_date", "pk"))
    for version in versions:
        kind = "daily" if version.date_only else "collection"
        day = version.effective_date if version.date_only else None
        key = document_key("person", owner=version.owner_user_id, kind=kind, day=day)
        if key in entries:
            problems.append(f"个人结构存在重复版本：{key}")
            continue
        entry = _entry(key, scope="person", owner=version.owner_user_id, kind=kind, day=day)
        try:
            entry["document"] = timeline_document(version, tasks, deleted_ids=deleted_ids,
                text_ids=text_ids, adjustments=adjustments)
        except graph.DocumentError as exc:
            problems.append(f"{key}: {exc}")
            continue
        entry["legacyTimelineId"] = version.pk
        entry["legacyVersion"] = version.version
        entries[key] = entry
    for pool in TaskPoolState.objects.exclude(categories=[]).order_by("pk"):
        key = document_key("person", owner=pool.owner_user_id, kind="pool")
        entry = _entry(key, scope="person", owner=pool.owner_user_id, kind="pool", title="任务池")
        try:
            entry["document"] = timeline_document(SimpleNamespace(date_only=False,
                categories=pool.categories, assignments={}, task_placements={}), tasks,
                deleted_ids=deleted_ids, text_ids=text_ids, adjustments=adjustments)
        except graph.DocumentError as exc:
            problems.append(f"{key}: {exc}")
            continue
        entry["legacyVersion"] = pool.version
        entries[key] = entry
    # The personal backing TaskTreeNode and the actual day position used to
    # describe one original. Prefer that explicit day identity, preserving the
    # task ID and leaving the hidden backing position out of the live map.
    timeline_originals = defaultdict(list)
    for entry in entries.values():
        if entry["kind"] != "tree":
            for row in entry["document"]["nodes"]:
                if row["type"] == "task":
                    timeline_originals[row["taskId"]].append((entry["key"], row["id"]))
    for task_id, positions in timeline_originals.items():
        task = tasks[task_id]
        dated = [(key, node) for key, node in positions if entries[key]["kind"] in {"daily", "pool"}]
        if len(dated) == 1 and task.personal_work_owner_id and all(
                entries[key]["owner_user_id"] == task.personal_work_owner_id for key, _ in positions):
            for key, node in positions:
                if (key, node) != dated[0] and entries[key]["kind"] == "collection":
                    graph.index(entries[key]["document"])[node]["type"] = "reference"
                    adjustments.append({"kind": "collection_backing_becomes_reference", "taskId": task_id,
                        "documentKey": key, "nodeId": node})
            positions = dated
        if len(positions) > 1:
            problems.append(f"任务 {task_id} 有多个显式日期本体：{positions}")
            continue
        if task.personal_work_owner_id:
            for entry in entries.values():
                if entry["kind"] == "tree":
                    for row in entry["document"]["nodes"]:
                        if row.get("taskId") == task_id and row["type"] == "task":
                            entry["document"] = graph.remove(entry["document"], [row["id"]])
    # A date document is now the actual original location, rather than a
    # display layered over a hidden personal tree node. Merge the remaining
    # personal tree into its collection, preserving explicit occurrences.
    mapped_original_ids = {row["taskId"] for entry in entries.values()
        for row in entry["document"]["nodes"] if row["type"] == "task"}
    orphan_text_ids = {task_id for task_id, task in tasks.items() if orphan_policy == "text"
        and task.is_task and task.record_origin != "external" and task_id not in mapped_original_ids
        and task_id not in text_ids}
    owners = {view.owner_user_id for view in views}
    owners.update(entry["owner_user_id"] for entry in entries.values() if entry["scope"] == "person")
    memo_views = {view.pk: view.owner_user_id for view in views if view.key == "memo"}
    for owner in sorted(owners):
        if not owner:
            continue
        collection_key = document_key("person", owner=owner, kind="collection")
        collection = entries.setdefault(collection_key, _entry(collection_key, scope="person", owner=owner,
            kind="collection", title="全部计划"))
        backing = entries.pop(document_key("person", owner=owner), None)
        if backing:
            collection["document"]["nodes"].extend(backing["document"]["nodes"][1:])
        memo_key = document_key("person", owner=owner, kind="memo")
        memo = entries.setdefault(memo_key, _entry(memo_key, scope="person", owner=owner, kind="memo", title="备忘录"))
        for view_id, memo_owner in memo_views.items():
            if memo_owner != owner:
                continue
            old = entries.pop(f"view:{view_id}", None)
            if old:
                memo["document"]["nodes"].extend(old["document"]["nodes"][1:])
        data = collection["document"]
        roots = [row["id"] for row in data["nodes"] if row.get("meta", {}).get("defaultRole") == "memo"]
        if roots:
            included = graph.descendants(data, roots)
            for row in data["nodes"]:
                if row["id"] not in included or row["id"] in roots:
                    continue
                row = dict(row)
                if row["parentId"] in roots:
                    row["parentId"] = memo["document"]["rootId"]
                memo["document"]["nodes"].append(row)
            collection["document"] = graph.remove(data, roots, subtree=True)
        for entry in (collection, memo):
            for row in list(entry["document"]["nodes"]):
                if row.get("meta", {}).get("defaultRole") not in {"incoming", "external-created"}:
                    continue
                ids = graph.descendants(entry["document"], [row["id"]], include_roots=False)
                orphan_nodes = [child["id"] for child in entry["document"]["nodes"]
                    if child["id"] in ids and child.get("taskId") in orphan_text_ids]
                if orphan_nodes:
                    # The user's orphan-text choice also applies to historical
                    # references inside retired intake containers. Keep their
                    # whole subtrees and parent paths as ordinary text layout.
                    retained = graph.descendants(entry["document"], orphan_nodes)
                    index = graph.index(entry["document"])
                    for node_id in orphan_nodes:
                        parent_id = index[node_id]["parentId"]
                        while parent_id and parent_id != row["id"]:
                            retained.add(parent_id)
                            parent_id = index[parent_id]["parentId"]
                    unrelated = ids - retained
                    if any(index[node_id]["type"] != "reference" for node_id in unrelated):
                        problems.append(f"{entry['key']} 旧自动收纳分支包含人工内容，需核对处理")
                        continue
                    row["meta"].pop("defaultRole", None)
                    entry["document"] = graph.remove(entry["document"], list(unrelated)) if unrelated else entry["document"]
                    adjustments.append({"kind": "orphan_intake_preserved_as_text", "documentKey": entry["key"],
                        "nodeId": row["id"], "retainedCount": len(retained), "removedReferenceCount": len(unrelated)})
                    continue
                if any(child["type"] != "reference" for child in entry["document"]["nodes"] if child["id"] in ids):
                    problems.append(f"{entry['key']} 旧自动收纳分支包含人工内容，需核对处理")
                    continue
                entry["document"] = graph.remove(entry["document"], [row["id"]], subtree=True)
                adjustments.append({"kind": "retired_automatic_intake", "documentKey": entry["key"],
                    "nodeId": row["id"], "referenceCount": len(ids)})
    originals = {}
    for entry in entries.values():
        try:
            graph.validate(entry["document"])
        except graph.DocumentError as exc:
            problems.append(f"{entry['key']}: {exc}")
        for row in entry["document"]["nodes"]:
            if row["type"] == "task":
                if row["taskId"] in originals:
                    problems.append(f"任务 {row['taskId']} 存在重复本体")
                originals[row["taskId"]] = [entry["id"], row["id"]]
    orphans = {task_id for task_id, task in tasks.items() if task.is_task and task.record_origin != "external"
        and task_id not in originals and task_id not in text_ids}
    retired = set(text_ids)
    for task_id in sorted(orphans, key=int):
        task = tasks[task_id]
        if orphan_policy == "restore" and task.original_node_id:
            old = task.original_node
            key = document_key(old.tree_scope, old.tree_department_id, old.tree_user_id, old.tree_view_id)
            if old.tree_scope == "person" and not old.tree_view_id:
                key = document_key("person", owner=old.tree_user_id, kind="collection")
            entry = entries.get(key)
            if entry and str(old.pk) not in graph.index(entry["document"]):
                parent = str(old.parent_node_id) if str(old.parent_node_id) in graph.index(entry["document"]) else "root"
                entry["document"] = graph.insert(entry["document"], [{"id": str(old.pk), "parentId": "", "type": "task",
                    "taskId": task_id, "version": old.version}], target_id=parent)
                originals[task_id] = [entry["id"], str(old.pk)]
                adjustments.append({"kind": "restore_missing_original", "taskId": task_id, "documentKey": key})
                continue
        elif orphan_policy in {"delete", "text"}:
            retired.add(task_id)
            positions = []
            for entry in entries.values():
                ids = [row["id"] for row in entry["document"]["nodes"] if row.get("taskId") == task_id]
                positions.extend({"documentKey": entry["key"], "nodeId": node_id} for node_id in ids)
                if ids and orphan_policy == "text":
                    for row in entry["document"]["nodes"]:
                        if row["id"] in ids:
                            row.pop("taskId")
                            row.update(type="text", text=task.content, version=row.get("version", 1) + 1)
                elif ids:
                    entry["document"] = graph.remove(entry["document"], ids)
            adjustments.append({"kind": "orphan_references_to_text" if orphan_policy == "text" else "retire_missing_original",
                "taskId": task_id, "positionCount": len(positions), "positions": positions})
            continue
        problems.append(f"任务 {task_id} 没有可迁移的本体位置，禁止静默丢弃")
    data = {"documents": list(entries.values()), "originals": originals,
        "orphanPolicy": orphan_policy, "orphanTaskIds": sorted(orphans, key=int),
        "retiredTaskIds": sorted(retired, key=int), "adjustments": adjustments,
        "workspaceVersions": list(TaskWorkspace.objects.order_by("pk").values_list("pk", "revision")),
        "taskVersions": {key: task.version for key, task in tasks.items()}, "problems": problems}
    encoded = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return {**data, "fingerprint": hashlib.sha256(encoded).hexdigest()}


def apply_plan(expected_fingerprint, *, activate=False, orphan_policy="block"):
    if not activate:
        raise graph.DocumentError("必须同时指定 --activate，文档转换与切换须在同一事务完成；预检不使用 --apply")
    with transaction.atomic():
        list(TaskWorkspace.objects.select_for_update().order_by("pk"))
        plan = build_plan(orphan_policy=orphan_policy)
        if plan["fingerprint"] != expected_fingerprint:
            raise graph.DocumentError("数据已变化，请重新预检迁移清单")
        if plan["problems"]:
            raise graph.DocumentError("存在未解决的位置冲突，未执行迁移")
        if TaskMindMapDocument.objects.exists():
            raise graph.DocumentError("文档结构已存在，禁止重新覆盖")
        for entry in plan["documents"]:
            fields = {key: value for key, value in entry.items() if not key.startswith("legacy")}
            if fields["effective_date"]:
                fields["effective_date"] = date.fromisoformat(fields["effective_date"])
            TaskMindMapDocument.objects.create(**fields, revision=entry.get("legacyVersion", 0),
                task_ids=graph.task_ids(fields["document"]), updated_by="document-migration")
        for task_id, (document_id, node_id) in plan["originals"].items():
            TaskItem.objects.filter(pk=task_id).update(original_document_id=document_id, original_document_node_id=node_id)
        if activate:
            # Keep the old values for recoverable release rollback, but retire
            # every legacy structural authority in the same transaction.
            TaskTreeNode.objects.filter(is_deleted=False).update(is_deleted=True)
            TaskCategory.objects.filter(is_active=True).update(is_active=False)
            TaskTodoTimelineVersion.objects.filter(is_archived=False).update(is_archived=True)
            TaskItem.objects.filter(is_task=False, is_deleted=False).update(is_deleted=True)
            TaskItem.objects.filter(pk__in=plan["retiredTaskIds"]).update(is_deleted=True)
            TaskWorkspace.objects.update(document_storage_version=1)
        return plan
