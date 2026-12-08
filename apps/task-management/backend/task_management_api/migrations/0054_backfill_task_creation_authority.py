from collections import defaultdict

from django.db import migrations, models


def namespace(snapshot):
    if not isinstance(snapshot, dict):
        return None
    scope = snapshot.get("treeScope")
    if scope not in {"company", "department", "person"}:
        return None
    department = int(snapshot["treeDepartmentId"]) if snapshot.get("treeDepartmentId") else None
    view = int(snapshot["treeViewId"]) if snapshot.get("treeViewId") else None
    return (scope, department, str(snapshot.get("treeUserId") or ""), view)


def backfill(apps, schema_editor):
    db = schema_editor.connection.alias
    Task = apps.get_model("task_management_api", "TaskItem")
    Node = apps.get_model("task_management_api", "TaskTreeNode")
    History = apps.get_model("task_management_api", "TaskHistoryLog")
    Category = apps.get_model("task_management_api", "TaskTodoCategory")
    Timeline = apps.get_model("task_management_api", "TaskTodoTimelineVersion")
    Workspace = apps.get_model("task_management_api", "TaskWorkspace")
    nodes = defaultdict(list)
    for node in Node.objects.using(db).order_by("created_at", "pk").iterator():
        nodes[node.task_id].append(node)
    creations, first_positions, dated_originals = {}, {}, {}
    for event in History.objects.using(db).order_by("created_at", "pk").iterator():
        details = event.details if isinstance(event.details, dict) else {}
        if event.target_type != "task" or not str(event.target_id).isdigit():
            continue
        task_id = int(event.target_id)
        if event.action in {"created", "created_from_category", "created_from_copy", "task_duplicated"}:
            creations.setdefault(task_id, details)
        before = details.get("before")
        node_id = str(event.node_id or details.get("nodeId") or "")
        if isinstance(before, dict):
            node_id = str(before.get("nodeId") or node_id)
        if node_id.isdigit() and namespace(before):
            first_positions.setdefault(int(node_id), namespace(before))
        after = details.get("after")
        if event.action in {"timeline_copy", "timeline_convert"} and isinstance(after, dict):
            # A fresh copied/converted identity is an original; referencing an
            # existing task never establishes a new original. Materializing a
            # task-id placement as a label preserves the same original.
            if (not before or not before.get("contentTaskId")) and str(after.get("contentTaskId") or "") == str(task_id):
                category_id = after.get("id")
                if str(category_id or "").isdigit():
                    dated_originals.setdefault(task_id, int(category_id))
    category_owners = dict(Category.objects.using(db).values_list("pk", "owner_user_id"))
    category_created = dict(Category.objects.using(db).values_list("pk", "created_at"))
    dated_candidates = defaultdict(list)
    for version in Timeline.objects.using(db).order_by("created_at", "pk").iterator():
        for row in version.categories:
            if row.get("contentTaskId") and row.get("id"):
                item = (version.owner_user_id, int(row["id"]))
                if item not in dated_candidates[int(row["contentTaskId"])]:
                    dated_candidates[int(row["contentTaskId"])].append(item)
    changed = []
    for task in Task.objects.using(db).all().iterator():
        evidence = creations.get(task.pk, {})
        source = namespace(evidence.get("location")) or namespace(evidence.get("after"))
        evidence_node = str(evidence.get("nodeId") or (evidence.get("location") or {}).get("nodeId") or "")
        candidates = nodes[task.pk]
        original = next((node for node in candidates if str(node.pk) == evidence_node), None)
        if original is None:
            # Include soft-deleted originals. A surviving reference must never
            # be promoted merely because it is the only visible occurrence.
            original = next((node for node in candidates
                if abs((node.created_at - task.created_at).total_seconds()) <= 10
                or node.legacy_category_id is not None), None)
        if source is None and original:
            source = first_positions.get(original.pk) or (
                original.tree_scope, original.tree_department_id, original.tree_user_id, original.tree_view_id)
        if task.personal_work_owner_id:
            source = ("person", None, task.personal_work_owner_id, None)
        if source is None:
            source = (task.origin_scope or "person", task.origin_department_id,
                      task.origin_user_id if task.origin_scope != "company" and not task.origin_department_id else "", None)
        task.source_scope, task.source_department_id, task.source_user_id, task.source_view_id = source
        task.original_node_id = original.pk if original else None
        dated = dated_originals.get(task.pk)
        if dated is None and not candidates and task.personal_work_owner_id:
            # Before dated history was introduced, copy/convert wrote only a
            # task creation event. Recover its first dated content identity;
            # a later unrelated reference is not creation evidence.
            own = [pk for owner, pk in dated_candidates[task.pk] if owner == task.personal_work_owner_id]
            concurrent = [pk for pk in own if pk in category_created
                          and abs((category_created[pk] - task.created_at).total_seconds()) <= 10]
            if concurrent:
                dated = concurrent[0]
            elif evidence.get("effectiveDate") and own:
                dated = own[0]
        if dated and category_owners.get(dated) == task.personal_work_owner_id:
            task.original_todo_category_id = dated
        changed.append(task)
    Task.objects.using(db).bulk_update(changed, ["source_scope", "source_department", "source_user_id",
        "source_view", "original_node", "original_todo_category"], batch_size=500)
    Workspace.objects.using(db).update(revision=models.F("revision") + 1)


class Migration(migrations.Migration):
    dependencies = [("task_management_api", "0053_task_creation_authority")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
