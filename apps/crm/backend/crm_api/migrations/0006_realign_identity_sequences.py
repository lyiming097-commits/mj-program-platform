from django.db import migrations


def realign_identity_sequences(apps, schema_editor):
    connection = schema_editor.connection
    if connection.vendor != "postgresql":
        return

    quote_name = connection.ops.quote_name
    with connection.cursor() as cursor:
        for model in apps.get_app_config("crm_api").get_models():
            primary_key = model._meta.pk
            if not primary_key.get_internal_type().endswith("AutoField"):
                continue

            table_name = model._meta.db_table
            column_name = primary_key.column
            cursor.execute(
                "SELECT pg_get_serial_sequence(%s, %s)",
                [table_name, column_name],
            )
            sequence_name = cursor.fetchone()[0]
            if not sequence_name:
                continue
            sequence_sql = ".".join(
                quote_name(part) for part in sequence_name.split(".", 1)
            )

            cursor.execute(
                f"SELECT MAX({quote_name(column_name)}) FROM {quote_name(table_name)}"
            )
            maximum_id = cursor.fetchone()[0]
            if maximum_id is None:
                continue

            cursor.execute(
                f"SELECT last_value, is_called FROM {sequence_sql}"
            )
            last_value, is_called = cursor.fetchone()
            if is_called and int(last_value) >= int(maximum_id):
                continue
            if not is_called and int(last_value) > int(maximum_id):
                continue

            cursor.execute(
                "SELECT setval(%s::regclass, %s, true)",
                [sequence_name, maximum_id],
            )


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0005_materialize_sales_org_departments"),
    ]

    operations = [
        migrations.RunPython(realign_identity_sequences, migrations.RunPython.noop),
    ]
