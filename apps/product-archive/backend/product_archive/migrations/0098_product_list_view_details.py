from django.db import migrations, models

from product_archive.domains.schema import RunDomainSQL


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0097_product_list_views")]

    operations = [
        migrations.AlterField(
            model_name="productarchiveproductlistview",
            name="column_keys",
            field=models.JSONField(blank=True, default=None, null=True),
        ),
        migrations.AddField(
            model_name="productarchiveproductlistview",
            name="detail_field_keys",
            field=models.JSONField(blank=True, default=None, null=True),
        ),
        migrations.AddField(
            model_name="productarchiveproductlistview",
            name="hidden_detail_field_keys",
            field=models.JSONField(blank=True, default=list),
        ),
        RunDomainSQL(
            """
            ALTER TABLE {schema}.product_archive_product_list_view
                ALTER COLUMN column_keys DROP NOT NULL,
                ADD COLUMN detail_field_keys jsonb,
                ADD COLUMN hidden_detail_field_keys jsonb NOT NULL DEFAULT '[]'::jsonb;
            ALTER TABLE {schema}.product_archive_product_list_view
                ALTER COLUMN hidden_detail_field_keys DROP DEFAULT;
            """,
            """
            UPDATE {schema}.product_archive_product_list_view
                SET column_keys = '[]'::jsonb WHERE column_keys IS NULL;
            ALTER TABLE {schema}.product_archive_product_list_view
                ALTER COLUMN column_keys SET NOT NULL,
                DROP COLUMN detail_field_keys,
                DROP COLUMN hidden_detail_field_keys;
            """,
            domains=(
                "self-equipment", "self-furniture", "partner-equipment", "partner-furniture",
                "supporting-projects", "classroom-cables", "software", "services",
            ),
        ),
        migrations.RunSQL(
            migrations.RunSQL.noop,
            "UPDATE product_archive_product_list_view SET column_keys = '[]' WHERE column_keys IS NULL",
        ),
    ]
