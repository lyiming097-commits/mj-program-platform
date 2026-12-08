from django.db import migrations, models

from product_archive.domains.schema import RunDomainSQL


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0098_product_list_view_details")]
    operations = [
        migrations.AddField("productarchiveproductlistview", "hidden", models.BooleanField(default=False)),
        migrations.AddField("productarchiveproductlistview", "deleted", models.BooleanField(default=False)),
        migrations.AddField("productarchiveproductlistview", "sort_order", models.PositiveIntegerField(null=True, blank=True)),
        RunDomainSQL(
            """ALTER TABLE {schema}.product_archive_product_list_view
                ADD COLUMN hidden boolean NOT NULL DEFAULT false,
                ADD COLUMN deleted boolean NOT NULL DEFAULT false,
                ADD COLUMN sort_order integer CHECK (sort_order >= 0);
            ALTER TABLE {schema}.product_archive_product_list_view
                ALTER COLUMN hidden DROP DEFAULT, ALTER COLUMN deleted DROP DEFAULT;""",
            """ALTER TABLE {schema}.product_archive_product_list_view
                DROP COLUMN hidden, DROP COLUMN deleted, DROP COLUMN sort_order;""",
            domains=("self-equipment", "self-furniture", "partner-equipment", "partner-furniture",
                     "supporting-projects", "classroom-cables", "software", "services"),
        ),
    ]
