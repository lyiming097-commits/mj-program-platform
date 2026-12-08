"""Repair the known schema drift left by early development copies of 0002.

Database-only: these fields already exist in the historical model state.
Keep this repair frozen; the recovery command also uses it before pending 0003.
"""

import hashlib
import json

from django.db import migrations
from django.db.models import Count


APP = "procurement_management_api"
FIELDS = {
    "DemandLine": ("is_custom", "custom_requirements"),
    "MaterialDisposition": ("source_key",),
    "WarehouseFeedback": ("kind", "production_line", "task"),
}
# These two 0003 constraints depend on the repaired WarehouseFeedback columns.
COMPOSITE_KEYS = (
    ("pm_composite_fk_00", "production_line_id", "production_lines"),
    ("pm_composite_fk_01", "task_id", "procurement_tasks"),
)


def inspect_table(connection, table):
    with connection.cursor() as cursor:
        columns = {
            column.name: column
            for column in connection.introspection.get_table_description(cursor, table)
        }
        constraints = connection.introspection.get_constraints(cursor, table)
    return columns, constraints


def repair_plan(apps, connection, *, integrity_applied=False):
    changes = []
    for model_name, names in FIELDS.items():
        model = apps.get_model(APP, model_name)
        table = model._meta.db_table
        columns, constraints = inspect_table(connection, table)
        for name in names:
            field = model._meta.get_field(name)
            if field.column not in columns:
                changes.append(f"补齐 {table}.{field.column}")
            elif name == "source_key" and columns[field.column].null_ok:
                changes.append(f"回填 {table}.source_key 并恢复非空约束")
        if model_name not in ("MaterialDisposition", "WarehouseFeedback"):
            continue
        for constraint in model._meta.constraints:
            actual = constraints.get(constraint.name)
            if actual is None:
                changes.append(f"补齐约束 {constraint.name}")
            elif (
                constraint.name == "disposition_source_action_unique"
                and actual["columns"] != ["source_key", "action"]
            ):
                changes.append(f"修正约束 {constraint.name}")
        if integrity_applied and model_name == "WarehouseFeedback":
            changes.extend(
                f"补齐约束 {name}"
                for name, _, _ in COMPOSITE_KEYS
                if name not in constraints
            )
    return changes


def nullable_copy(field, model):
    copied = field.clone()
    copied.set_attributes_from_name(field.name)
    copied.model = model
    copied.null = True
    return copied


def backfill_source_keys(model, schema_editor):
    # Frozen equivalent of the original disposition_source algorithm. Never
    # invent keys to hide duplicate dispositions: fail and roll back instead.
    alias = schema_editor.connection.alias
    rows = (
        model.objects.using(alias)
        .filter(source_key__isnull=True)
        .select_related("bom_run_line__run", "bom_run_line__bom_line")
    )
    batch = []
    for row in rows.iterator(chunk_size=500):
        line = row.bom_run_line
        payload = {
            "product": str(line.run.task_product_id),
            "path": line.bom_line.level_path if line.bom_line_id else "direct",
            "item": str(line.item_id),
            "code": line.item_code,
            "unit": line.unit,
        }
        serialized = json.dumps(
            payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
        row.source_key = hashlib.sha256(serialized.encode()).hexdigest()
        batch.append(row)
        if len(batch) == 500:
            model.objects.using(alias).bulk_update(batch, ["source_key"])
            batch = []
    if batch:
        model.objects.using(alias).bulk_update(batch, ["source_key"])
    if (
        model.objects.using(alias)
        .values("source_key", "action")
        .annotate(total=Count("pk"))
        .filter(total__gt=1)
        .exists()
    ):
        raise RuntimeError("旧分流数据存在重复来源与处理方式；修复已回滚，需先核对重复记录。")


def repair_schema(apps, schema_editor, *, integrity_applied=False):
    connection = schema_editor.connection
    quote = schema_editor.quote_name
    if connection.vendor != "postgresql":
        return
    # Caller owns the atomic transaction. Prevent writes between backfill and
    # restoring uniqueness; all locks are released on commit or rollback.
    tables = [apps.get_model(APP, name)._meta.db_table for name in FIELDS]
    schema_editor.execute(
        f"LOCK TABLE {', '.join(map(quote, sorted(tables)))} IN ACCESS EXCLUSIVE MODE"
    )
    for model_name, names in FIELDS.items():
        model = apps.get_model(APP, model_name)
        columns, _ = inspect_table(connection, model._meta.db_table)
        for name in names:
            field = model._meta.get_field(name)
            missing = field.column not in columns
            source_key = name == "source_key"
            if missing:
                schema_editor.add_field(
                    model, nullable_copy(field, model) if source_key else field
                )
            if source_key and (missing or columns[field.column].null_ok):
                backfill_source_keys(model, schema_editor)
                schema_editor.alter_field(model, nullable_copy(field, model), field)
        if model_name not in ("MaterialDisposition", "WarehouseFeedback"):
            continue
        _, constraints = inspect_table(connection, model._meta.db_table)
        for constraint in model._meta.constraints:
            actual = constraints.get(constraint.name)
            if constraint.name == "disposition_source_action_unique" and actual:
                if actual["columns"] != ["source_key", "action"]:
                    schema_editor.remove_constraint(model, constraint)
                    actual = None
            if actual is None:
                schema_editor.add_constraint(model, constraint)
        if integrity_applied and model_name == "WarehouseFeedback":
            for name, column, parent in COMPOSITE_KEYS:
                if name not in constraints:
                    schema_editor.execute(
                        f"ALTER TABLE {quote(model._meta.db_table)} "
                        f"ADD CONSTRAINT {quote(name)} "
                        f"FOREIGN KEY (ledger_id, {quote(column)}) "
                        f"REFERENCES {quote(parent)} (ledger_id, id) "
                        "DEFERRABLE INITIALLY DEFERRED"
                    )


def forward(apps, schema_editor):
    repair_schema(apps, schema_editor, integrity_applied=True)


class Migration(migrations.Migration):
    dependencies = [(APP, "0003_postgresql_integrity")]
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
