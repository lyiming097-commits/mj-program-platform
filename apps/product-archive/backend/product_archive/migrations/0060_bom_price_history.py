from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0059_single_approved_price_and_budget_tier"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveBomPriceChange",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("previous_price", models.DecimalField(decimal_places=2, max_digits=20)),
                ("current_price", models.DecimalField(decimal_places=2, max_digits=20)),
                ("delta_amount", models.DecimalField(decimal_places=2, max_digits=20)),
                ("changed_by", models.CharField(blank=True, max_length=128)),
                ("changed_by_name", models.CharField(blank=True, max_length=128)),
                ("product", models.ForeignKey(db_column="product_id", on_delete=django.db.models.deletion.CASCADE, related_name="bom_price_changes", to="product_archive.productarchiveproduct")),
            ],
            options={
                "db_table": "product_archive_bom_price_change",
                "ordering": ["-id"],
            },
        ),
        migrations.CreateModel(
            name="ProductArchiveBomPriceReadState",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("user_id", models.CharField(max_length=128)),
                ("read_at", models.DateTimeField(blank=True, null=True)),
                ("last_read_change", models.ForeignKey(blank=True, db_column="last_read_change_id", null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="read_states", to="product_archive.productarchivebompricechange")),
                ("product", models.ForeignKey(db_column="product_id", on_delete=django.db.models.deletion.CASCADE, related_name="bom_price_read_states", to="product_archive.productarchiveproduct")),
            ],
            options={
                "db_table": "product_archive_bom_price_read_state",
                "ordering": ["product_id", "user_id"],
            },
        ),
        migrations.AddIndex(
            model_name="productarchivebompricechange",
            index=models.Index(fields=["product", "-id"], name="idx_pa_bom_price_product_id"),
        ),
        migrations.AddConstraint(
            model_name="productarchivebompricereadstate",
            constraint=models.UniqueConstraint(fields=("product", "user_id"), name="uq_pa_bom_price_read_user"),
        ),
        migrations.AddIndex(
            model_name="productarchivebompricereadstate",
            index=models.Index(fields=["user_id", "product"], name="idx_pa_bom_price_read_user"),
        ),
    ]
