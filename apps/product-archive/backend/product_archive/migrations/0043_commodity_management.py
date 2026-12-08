from django.db import migrations, models
import django.db.models.deletion
import product_archive.models


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0042_product_optional_products"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveCommodity",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=255)),
                ("short_name", models.CharField(max_length=128)),
                (
                    "key",
                    models.CharField(
                        default=product_archive.models.generate_product_archive_commodity_key,
                        editable=False,
                        max_length=96,
                        unique=True,
                    ),
                ),
                ("status", models.CharField(db_index=True, default="启用", max_length=16)),
                ("deleted_at", models.DateTimeField(blank=True, db_index=True, null=True)),
            ],
            options={
                "db_table": "product_archive_commodity",
                "ordering": ["short_name", "name", "id"],
                "indexes": [
                    models.Index(
                        fields=["deleted_at", "short_name"],
                        name="idx_pa_commodity_active_name",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="ProductArchiveCommodityField",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "key",
                    models.CharField(
                        default=product_archive.models.generate_product_archive_commodity_field_key,
                        max_length=96,
                    ),
                ),
                ("name", models.CharField(max_length=128)),
                (
                    "field_type",
                    models.CharField(
                        choices=[("single_select", "单选")],
                        default="single_select",
                        max_length=32,
                    ),
                ),
                ("required", models.BooleanField(default=True)),
                ("enabled", models.BooleanField(db_index=True, default=True)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                (
                    "commodity",
                    models.ForeignKey(
                        db_column="commodity_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="fields",
                        to="product_archive.productarchivecommodity",
                    ),
                ),
            ],
            options={
                "db_table": "product_archive_commodity_field",
                "ordering": ["sort_order", "id"],
                "indexes": [
                    models.Index(
                        fields=["commodity", "enabled", "sort_order"],
                        name="idx_pa_commodity_fields",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="ProductArchiveCommodityOption",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "key",
                    models.CharField(
                        default=product_archive.models.generate_product_archive_commodity_option_key,
                        max_length=96,
                    ),
                ),
                ("label", models.CharField(max_length=128)),
                ("enabled", models.BooleanField(db_index=True, default=True)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                (
                    "field",
                    models.ForeignKey(
                        db_column="field_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="options",
                        to="product_archive.productarchivecommodityfield",
                    ),
                ),
            ],
            options={
                "db_table": "product_archive_commodity_option",
                "ordering": ["sort_order", "id"],
                "indexes": [
                    models.Index(
                        fields=["field", "enabled", "sort_order"],
                        name="idx_pa_commodity_options",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="ProductArchiveCommodityProduct",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("is_active", models.BooleanField(db_index=True, default=True)),
                (
                    "commodity",
                    models.ForeignKey(
                        db_column="commodity_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="product_bindings",
                        to="product_archive.productarchivecommodity",
                    ),
                ),
                (
                    "product",
                    models.ForeignKey(
                        db_column="product_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="commodity_bindings",
                        to="product_archive.productarchiveproduct",
                    ),
                ),
            ],
            options={
                "db_table": "product_archive_commodity_product",
                "ordering": ["sort_order", "id"],
                "indexes": [
                    models.Index(
                        fields=["commodity", "is_active", "sort_order"],
                        name="idx_pa_commodity_products",
                    ),
                    models.Index(
                        fields=["product", "is_active"],
                        name="idx_pa_product_commodity",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="ProductArchiveProductCommodityValue",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "field",
                    models.ForeignKey(
                        db_column="field_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="product_values",
                        to="product_archive.productarchivecommodityfield",
                    ),
                ),
                (
                    "option",
                    models.ForeignKey(
                        db_column="option_id",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="product_values",
                        to="product_archive.productarchivecommodityoption",
                    ),
                ),
                (
                    "product",
                    models.ForeignKey(
                        db_column="product_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="commodity_values",
                        to="product_archive.productarchiveproduct",
                    ),
                ),
            ],
            options={
                "db_table": "product_archive_product_commodity_value",
                "ordering": ["field__sort_order", "field_id", "id"],
                "indexes": [
                    models.Index(
                        fields=["product", "field"],
                        name="idx_pa_product_comm_values",
                    ),
                    models.Index(
                        fields=["option"],
                        name="idx_pa_commodity_value_option",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="productarchivecommodityfield",
            constraint=models.UniqueConstraint(
                fields=("commodity", "key"),
                name="uq_pa_commodity_field_key",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchivecommodityfield",
            constraint=models.UniqueConstraint(
                fields=("commodity", "name"),
                name="uq_pa_commodity_field_name",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchivecommodityoption",
            constraint=models.UniqueConstraint(
                fields=("field", "key"),
                name="uq_pa_commodity_option_key",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchivecommodityoption",
            constraint=models.UniqueConstraint(
                fields=("field", "label"),
                name="uq_pa_commodity_option_label",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchivecommodityproduct",
            constraint=models.UniqueConstraint(
                fields=("commodity", "product"),
                name="uq_pa_commodity_product_pair",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchivecommodityproduct",
            constraint=models.UniqueConstraint(
                condition=models.Q(("is_active", True)),
                fields=("product",),
                name="uq_pa_active_commodity_product",
            ),
        ),
        migrations.AddConstraint(
            model_name="productarchiveproductcommodityvalue",
            constraint=models.UniqueConstraint(
                fields=("product", "field"),
                name="uq_pa_product_commodity_field",
            ),
        ),
    ]
