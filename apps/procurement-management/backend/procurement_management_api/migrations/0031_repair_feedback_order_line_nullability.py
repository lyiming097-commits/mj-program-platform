"""Bring legacy PostgreSQL feedback targets in line with the nullable model.

The warehouse_target_valid check still requires exactly one valid target for
each feedback kind. No records, quantities, or other constraints are changed.
"""
from django.db import migrations


def repair(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute(
            'ALTER TABLE "warehouse_feedbacks" ALTER COLUMN "order_line_id" DROP NOT NULL'
        )


class Migration(migrations.Migration):
    dependencies = [
        ("procurement_management_api", "0030_node_plan_schedule_dates"),
    ]
    operations = [migrations.RunPython(repair, migrations.RunPython.noop)]
