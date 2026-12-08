"""Repair control tables that may be missing in databases upgraded in place.

The two configuration models were part of the original ``0001`` migration.
Some installations, however, have that migration recorded as applied while
the tables themselves are absent (for example after an early schema-only
bootstrap).  A new migration is required because Django will never replay an
already-applied initial migration.  The operation is deliberately idempotent:
existing tables, and all data in them, are left untouched.
"""

from django.db import migrations


CONTROL_MODEL_NAMES = (
    "AppConfigurationRevision",
    "AppPermissionRule",
)


def ensure_control_tables(apps, schema_editor):
    """Create only missing control tables using the historical model state."""
    existing_tables = set(schema_editor.connection.introspection.table_names())
    for model_name in CONTROL_MODEL_NAMES:
        model = apps.get_model("production_order_new_api", model_name)
        table_name = model._meta.db_table
        if table_name in existing_tables:
            continue
        schema_editor.create_model(model)
        existing_tables.add(table_name)


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0029_normalize_default_split_mode"),
    ]

    operations = [
        migrations.RunPython(ensure_control_tables, migrations.RunPython.noop),
    ]
