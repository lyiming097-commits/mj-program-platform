from django.db import migrations, models


SCHEMAS = (
    "pa_self_equipment", "pa_self_furniture", "pa_partner_equipment", "pa_partner_furniture",
    "pa_supporting_projects", "pa_classroom_cables", "pa_software", "pa_services",
)
TABLE = "product_archive_product_list_view"


def create_domain_tables(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    for schema in SCHEMAS:
        schema_editor.execute(f'CREATE TABLE "{schema}"."{TABLE}" (LIKE "public"."{TABLE}" INCLUDING ALL)')


def drop_domain_tables(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    for schema in SCHEMAS:
        schema_editor.execute(f'DROP TABLE "{schema}"."{TABLE}"')


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0096_module_settings")]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveProductListView",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("key", models.CharField(max_length=40, unique=True)),
                ("name", models.CharField(max_length=40)),
                ("column_keys", models.JSONField(blank=True, default=list)),
                ("hidden_column_keys", models.JSONField(blank=True, default=list)),
                ("revision", models.PositiveBigIntegerField(default=1)),
            ],
            options={"db_table": TABLE, "ordering": ["id"]},
        ),
        migrations.RunPython(create_domain_tables, drop_domain_tables),
    ]
