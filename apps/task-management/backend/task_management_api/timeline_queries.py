"""Select affected JSON trees before loading or locking their contents."""
from django.db import connections
from django.db.models import BooleanField, CharField
from django.db.models.expressions import RawSQL
from django.db.models.functions import Cast

from .models import TaskTodoTimelineVersion


def versions_with_live_tasks(tasks, *, queryset):
    """Filter saved positions by a task subquery without loading every old tree.

    Task predicates are compiled by Django with bound parameters. Comparing text
    IDs also tolerates unrelated legacy JSON keys without unsafe integer casts.
    """
    connection = connections[queryset.db]
    table = connection.ops.quote_name(TaskTodoTimelineVersion._meta.db_table)
    task_sql, task_params = tasks.order_by().annotate(
        position_task_id=Cast('pk', output_field=CharField()),
    ).values('position_task_id').query.get_compiler(using=queryset.db).as_sql()
    postgres = connection.vendor == 'postgresql'
    each = 'jsonb_each' if postgres else 'json_each'
    array_each = 'jsonb_array_elements' if postgres else 'json_each'

    def value(field):
        return f"entry.value->>'{field}'" if postgres else f"CAST(json_extract(entry.value, '$.{field}') AS TEXT)"

    key = 'entry.key' if postgres else 'CAST(entry.key AS TEXT)'
    placement = (f"EXISTS (SELECT 1 FROM {each}({table}.task_placements) entry "
                 f"WHERE COALESCE({value('hidden')}, '') NOT IN ('true', '1') "
                 f"AND {key} IN ({task_sql}))")
    category = (f"EXISTS (SELECT 1 FROM {array_each}({table}.categories) entry "
                f"WHERE {value('displayType')} = 'task' AND {value('contentTaskId')} IN ({task_sql}))")
    return queryset.filter(RawSQL(f'{placement} OR {category}',
                                 (*task_params, *task_params), output_field=BooleanField()))


def versions_for_tasks(task_ids, *, queryset=None, include_parents=False):
    queryset = queryset if queryset is not None else TaskTodoTimelineVersion.objects.filter(is_archived=False)
    ids = sorted({str(int(pk)) for pk in task_ids})
    if not ids:
        return queryset.none()
    connection = connections[queryset.db]
    table = connection.ops.quote_name(TaskTodoTimelineVersion._meta.db_table)
    params = []

    def matches(expression):
        params.extend(ids)
        return f"{expression} IN ({', '.join(['%s'] * len(ids))})"

    postgres = connection.vendor == "postgresql"
    each = "jsonb_each" if postgres else "json_each"
    array_each = "jsonb_array_elements" if postgres else "json_each"

    def value(field):
        return f"entry.value->>'{field}'" if postgres else f"CAST(json_extract(entry.value, '$.{field}') AS TEXT)"

    placement = [matches("entry.key" if postgres else "CAST(entry.key AS TEXT)")]
    if include_parents:
        placement.append(matches(value("parentTaskId")))
    conditions = [f"EXISTS (SELECT 1 FROM {each}({table}.task_placements) entry WHERE {' OR '.join(placement)})"]
    category = [matches(value("contentTaskId"))]
    if include_parents:
        category.append(matches(value("parentTaskId")))
    conditions.append(f"EXISTS (SELECT 1 FROM {array_each}({table}.categories) entry WHERE {' OR '.join(category)})")
    if include_parents:
        assignment = matches("entry.key" if postgres else "CAST(entry.key AS TEXT)")
        conditions.append(f"EXISTS (SELECT 1 FROM {each}({table}.assignments) entry WHERE {assignment})")
    return queryset.filter(RawSQL(" OR ".join(conditions), params, output_field=BooleanField()))
