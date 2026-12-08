"""Export the implemented model state, including PostgreSQL-only composite references."""

import importlib
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db import connection, models
from django.db.migrations.loader import MigrationLoader


def column_type(field):
    if isinstance(field, models.ForeignKey):
        return column_type(field.target_field)
    if isinstance(field, models.UUIDField):
        return "uuid"
    if isinstance(field, models.JSONField):
        return "jsonb"
    if isinstance(field, models.DateTimeField):
        return "timestamptz"
    if isinstance(field, models.DateField):
        return "date"
    if isinstance(field, models.DecimalField):
        return f"numeric({field.max_digits},{field.decimal_places})"
    if isinstance(field, models.BooleanField):
        return "boolean"
    if isinstance(field, (models.BigIntegerField, models.BigAutoField)):
        return "bigint"
    if isinstance(field, models.IntegerField):
        return "integer"
    if isinstance(field, models.TextField):
        return "text"
    return f"varchar({field.max_length})"


class Command(BaseCommand):
    help = "输出本轮实际 Django 模型与 PostgreSQL 组合外键的 DBML；不修改数据库。"

    def handle(self, *args, **options):
        records = list(apps.get_app_config("procurement_management_api").get_models())
        from procurement_management_api.purchases.merge_models import PurchaseMergeSource
        records.append(PurchaseMergeSource.tasks.through)
        latest=max(name for app,name in MigrationLoader(None).disk_migrations if app=='procurement_management_api').split('_')[0]
        integrity = importlib.import_module(
            "procurement_management_api.migrations.0003_postgresql_integrity"
        )
        workshop_integrity = importlib.import_module("procurement_management_api.migrations.0007_workshop_integrity")
        reminder_integrity = importlib.import_module("procurement_management_api.migrations.0019_reminder_tasks")
        lines = [
            "// 已实现物理模型；由 export_procurement_dbml 生成。Django 默认值由应用写入。",
            "// 主设计基线仍见 procurement-management.dbml；只读导出不连接其他 App 数据库。",
            "Project procurement_tasks_implemented {\n  database_type: 'PostgreSQL'\n}",
            "",
        ]
        schema_editor = connection.schema_editor()
        active_tables = {model._meta.db_table for model in records}
        for model in records:
            table = model._meta.db_table
            lines.append(f"Table {table} {{")
            for field in model._meta.concrete_fields:
                attributes = []
                if field.primary_key:
                    attributes.append("pk")
                if not field.null:
                    attributes.append("not null")
                if field.unique and not field.primary_key:
                    attributes.append("unique")
                if isinstance(field, (models.AutoField, models.BigAutoField)):
                    attributes.append("increment")
                tail = " [" + ", ".join(attributes) + "]" if attributes else ""
                lines.append(f"  {field.column} {column_type(field)}{tail}")
            unique = []
            checks = []
            partial = []
            for constraint in model._meta.constraints:
                if isinstance(constraint, models.UniqueConstraint):
                    columns = [
                        model._meta.get_field(x).column for x in constraint.fields
                    ]
                    if constraint.condition is None:
                        unique.append("(" + ", ".join(columns) + ") [unique]")
                    else:
                        partial.append(constraint.name)
                elif isinstance(constraint, models.CheckConstraint):
                    checks.append(constraint._get_check_sql(model, schema_editor))
            if unique:
                lines.append("  indexes {")
                lines.extend("    " + x for x in unique)
                lines.append("  }")
            if checks:
                lines.append("  checks {")
                lines.extend("    `" + x.replace("`", "") + "`" for x in checks)
                lines.append("  }")
            notes = [f"已实现；迁移 0001–{latest}"]
            if partial:
                notes.append("PostgreSQL 条件唯一索引：" + ", ".join(partial))
            if table in integrity.IMMUTABLE:
                notes.append("PostgreSQL 触发器保护不可变内容，允许更新元数据")
            if table in workshop_integrity.IMMUTABLE:
                notes.append("PostgreSQL 触发器禁止修改或删除业务历史")
            lines.append("  Note: '" + "；".join(notes) + "'\n}\n")
        for model in records:
            for field in model._meta.concrete_fields:
                if isinstance(field, models.ForeignKey):
                    lines.append(
                        f"Ref: {model._meta.db_table}.{field.column} > {field.related_model._meta.db_table}.{field.target_field.column}"
                    )
        for table, columns, parent, targets in integrity.FOREIGN_KEYS:
            # 0003 contains historical integrity declarations for the local
            # BOM tables.  Migration 0013 removes those tables, so they must
            # not leak back into the current physical DBML export.
            if table not in active_tables or parent not in active_tables:
                continue
            # 0073 removes only the supplier profile's ledger boundary.
            if table == 'purchase_orders' and parent == 'supplier_ledger_profiles':
                continue
            lines.append(
                f"Ref: {table}.("
                + ", ".join(columns)
                + f") > {parent}.("
                + ", ".join(targets)
                + ")"
            )
        for model in records:
            if model.__name__ not in workshop_integrity.MODELS:
                continue
            for field in model._meta.fields:
                if isinstance(field, models.ForeignKey) and any(x.name == "ledger" for x in field.related_model._meta.fields):
                    lines.append(f"Ref: {model._meta.db_table}.(ledger_id, {field.column}) > {field.related_model._meta.db_table}.(ledger_id, id)")
        for table, column, parent in reminder_integrity.FOREIGN_KEYS:
            lines.append(f"Ref: {table}.(ledger_id, {column}) > {parent}.(ledger_id, id)")
        for column, parent in [('command_id','purchase_merge_commands'),('source_id','purchase_orders'),('target_id','purchase_orders')]:
            lines.append(f"Ref: purchase_merge_sources.(ledger_id, {column}) > {parent}.(ledger_id, id)")
        lines.append("// purchase_merge_sources.snapshot / command / source / target 为 PostgreSQL 不可变合单历史；tasks 关联触发器校验同账套。")
        self.stdout.write("\n".join(lines))
