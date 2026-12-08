"""Frozen 0062 data conversion. Never import mutable application services."""
from copy import deepcopy
from datetime import date


def merge_versions(versions, tasks):
    """Latest saved relationships win; only proven rollover lineage is merged.

    Stable IDs and explicit references are preserved. Ambiguous copied labels
    are kept rather than merged by title. The caller archives all input rows.
    """
    versions = sorted(versions, key=lambda v: (v.effective_date, v.pk))
    by_day = {v.effective_date.isoformat(): v for v in versions}
    by_id = {}
    for v in versions:
        for row in v.categories:
            by_id.setdefault(str(row["id"]), (v, row))
    aliases = {}

    def raw_parent(row, category=True):
        cid = row.get("parentId" if category else "categoryId")
        return (("c", str(cid)) if cid else ("t", str(row["parentTaskId"])) if row.get("parentTaskId")
                else ("other" if row.get("parentOther") or (not category and not row.get("inDay")) else "root", ""))

    def resolve(ref, seen=frozenset()):
        if ref[0] != "c" or ref[1] not in by_id or ref in seen:
            return ref
        if ref in aliases:
            return aliases[ref]
        v, row = by_id[ref[1]]
        pk = str(row.get("contentTaskId") or "")
        task = tasks.get(pk)
        if task and row.get("displayType") == "task" and (
                row.get("isOriginal") is True or str(task.original_todo_category_id or "") == ref[1]):
            target = ("c", str(task.original_todo_category_id)) if task.original_todo_category_id else ("t", pk)
            aliases[ref] = target
            return target
        source = by_day.get(row.get("rolledFromDate"))
        if source:
            parent = resolve(raw_parent(row), seen | {ref})
            def same_parent(candidate):
                return candidate == parent or (candidate[0] in {"root", "other"} and parent[0] in {"root", "other"})
            matches = []
            for candidate in source.categories:
                same = (str(candidate.get("contentTaskId") or "") == pk
                        and candidate.get("displayType", "label") == row.get("displayType", "label")) if pk else (
                            not candidate.get("contentTaskId") and candidate.get("name") == row.get("name"))
                if same and same_parent(resolve(raw_parent(candidate), seen | {ref})):
                    matches.append(("c", str(candidate["id"])))
            if pk and pk in source.task_placements and not source.task_placements[pk].get("hidden"):
                if same_parent(resolve(raw_parent(source.task_placements[pk], False), seen | {ref})):
                    matches.append(("t", pk))
            targets = {resolve(candidate, seen | {ref}) for candidate in matches if candidate != ref}
            if len(targets) == 1:
                aliases[ref] = targets.pop()
                return aliases[ref]
        aliases[ref] = ref
        return ref

    for key in by_id:
        resolve(("c", key))
    nodes, parents, hidden = {}, {}, {}
    for v in sorted(versions, key=lambda v: (v.updated_at, v.effective_date, v.pk)):
        placements = deepcopy(v.task_placements)
        for pk, cid in v.assignments.items():
            placements.setdefault(str(pk), {"categoryId": cid, "sortOrder": 100000})
        candidates = [(('t', str(pk)), row, False) for pk, row in placements.items()]
        candidates += [(('c', str(row['id'])), row, True) for row in v.categories]
        for ref, original, category in candidates:
            ref = resolve(ref)
            row = deepcopy(original)
            if not category and row.get("hidden"):
                hidden[ref[1]] = row
                continue
            parent = resolve(raw_parent(row, category))
            for flag in ("rolledFromDate", "keepVisible", "keepSubtree", "labelBeforeStart"):
                row.pop(flag, None)
            if ref[0] == "t":
                row = {"sortOrder": row.get("sortOrder", 0)}
            else:
                row["id"] = ref[1]
            nodes[ref], parents[ref] = row, parent

    # Some earlier snapshots only stored labels below implicitly shown tasks.
    # Materialize those parent positions once before checking merged paths.
    for parent in list(parents.values()):
        if parent[0] == "t" and parent not in nodes and parent[1] in tasks:
            nodes[parent] = {"sortOrder": 100000}
            parents[parent] = ("root", "")
    # Contradictory historical links never discard a branch. Break an invalid
    # edge at the root, including repeated task content through references.
    def content(ref):
        return ref[1] if ref[0] == "t" else str(nodes.get(ref, {}).get("contentTaskId") or "")
    for ref in nodes:
        current, seen, task_path = ref, set(), set()
        for _ in range(129):
            if current not in nodes:
                break
            pk = content(current)
            if current in seen or (pk and pk in task_path) or len(seen) >= 128:
                parents[ref] = ("root", "")
                break
            seen.add(current)
            if pk:
                task_path.add(pk)
            parent = parents.get(current, ("root", ""))
            if parent[0] in {"c", "t"} and parent not in nodes:
                parents[current] = ("root", "")
                break
            current = parent
    categories, placements = [], {}
    for ref, row in nodes.items():
        kind, pk = parents.get(ref, ("root", ""))
        if ref[0] == "c":
            row.update(parentId=pk if kind == "c" else "", parentTaskId=pk if kind == "t" else "")
            row["parentOther"] = kind == "other"
            categories.append(row)
        else:
            row.update(categoryId=int(pk) if kind == "c" else None,
                       parentTaskId=int(pk) if kind == "t" else None, inDay=kind == "root")
            placements[ref[1]] = row
    for pk, row in hidden.items():
        placements.setdefault(pk, {"hidden": True, "sortOrder": row.get("sortOrder", 0)})
    for row in categories:
        pk = str(row.get("contentTaskId") or "")
        if pk and row.get("isOriginal") is True:
            placements[pk] = {"hidden": True, "sortOrder": 0}
    return sorted(categories, key=lambda row: (row.get("sortOrder", 0), int(row["id"]))), placements


def consolidate(apps, schema_editor):
    alias = schema_editor.connection.alias
    Version = apps.get_model('task_management_api', 'TaskTodoTimelineVersion')
    Task = apps.get_model('task_management_api', 'TaskItem')
    tasks = {str(t.pk): t for t in Task.objects.using(alias).all()}
    owners = set(Version.objects.using(alias).filter(is_archived=False).values_list('owner_user_id', flat=True))
    for owner in sorted(owners):
        old = list(Version.objects.using(alias).filter(owner_user_id=owner, is_archived=False))
        categories, placements = merge_versions(old, tasks)
        Version.objects.using(alias).filter(pk__in=[v.pk for v in old]).update(is_archived=True)
        Version.objects.using(alias).create(owner_user_id=owner, effective_date=date.min,
            categories=categories, task_placements=placements,
            assignments={pk: str(row['categoryId']) for pk, row in placements.items() if row.get('categoryId')},
            version=max(v.version for v in old) + 1, date_only=False, updated_by='shared-tree-migration')


def reverse_empty_database(apps, schema_editor):
    """Allow schema-only test resets; never pretend a live merge is reversible."""
    from django.db.migrations.exceptions import IrreversibleError
    Version = apps.get_model('task_management_api', 'TaskTodoTimelineVersion')
    if Version.objects.using(schema_editor.connection.alias).exists():
        raise IrreversibleError('Shared personal trees require the verified pre-cutover backup to downgrade.')
