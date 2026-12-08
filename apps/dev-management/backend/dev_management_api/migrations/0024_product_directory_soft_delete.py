from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("dev_management_api", "0023_developmentproject_product_external_id"),
    ]

    operations = [
        migrations.AddField(
            model_name="productcompany",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="productcompany",
            name="deleted_by_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="productcamp",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="productcamp",
            name="deleted_by_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="productseries",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="productseries",
            name="deleted_by_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AlterField(
            model_name="productcompany",
            name="name",
            field=models.CharField(max_length=128),
        ),
        migrations.RemoveConstraint(
            model_name="productcamp",
            name="uniq_dev_product_camp_name",
        ),
        migrations.RemoveConstraint(
            model_name="productseries",
            name="uniq_dev_product_series_name",
        ),
        migrations.AddConstraint(
            model_name="productcompany",
            constraint=models.UniqueConstraint(
                condition=models.Q(deleted_at__isnull=True),
                fields=("name",),
                name="uniq_dev_live_product_company",
            ),
        ),
        migrations.AddConstraint(
            model_name="productcamp",
            constraint=models.UniqueConstraint(
                condition=models.Q(deleted_at__isnull=True),
                fields=("company", "name"),
                name="uniq_dev_live_product_camp",
            ),
        ),
        migrations.AddConstraint(
            model_name="productseries",
            constraint=models.UniqueConstraint(
                condition=models.Q(deleted_at__isnull=True),
                fields=("camp", "name"),
                name="uniq_dev_live_product_series",
            ),
        ),
        migrations.RemoveIndex(
            model_name="productcompany",
            name="idx_dev_prod_company_active",
        ),
        migrations.RemoveIndex(
            model_name="productcamp",
            name="idx_dev_prod_camp_active",
        ),
        migrations.RemoveIndex(
            model_name="productseries",
            name="idx_dev_prod_series_active",
        ),
        migrations.AddIndex(
            model_name="productcompany",
            index=models.Index(
                fields=["deleted_at", "is_active", "sort_order"],
                name="idx_dev_prod_company_visible",
            ),
        ),
        migrations.AddIndex(
            model_name="productcamp",
            index=models.Index(
                fields=["company", "deleted_at", "is_active", "sort_order"],
                name="idx_dev_prod_camp_visible",
            ),
        ),
        migrations.AddIndex(
            model_name="productseries",
            index=models.Index(
                fields=["camp", "deleted_at", "is_active", "sort_order"],
                name="idx_dev_prod_series_visible",
            ),
        ),
    ]
