from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0068_category_introduction_media"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveInternalProductCreateRequest",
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
                ("source_service", models.CharField(max_length=128)),
                ("source_app_id", models.CharField(blank=True, max_length=128)),
                ("idempotency_key", models.CharField(max_length=128)),
                ("request_hash", models.CharField(max_length=64)),
                ("response_payload", models.JSONField(blank=True, default=dict)),
                (
                    "product",
                    models.ForeignKey(
                        blank=True,
                        db_column="product_id",
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="product_archive.productarchiveproduct",
                    ),
                ),
            ],
            options={
                "db_table": "product_archive_internal_product_create_request",
                "ordering": ["-id"],
                "indexes": [
                    models.Index(
                        fields=["source_service", "created_at"],
                        name="idx_pa_internal_create_service",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("source_service", "idempotency_key"),
                        name="uq_pa_internal_create_service_key",
                    ),
                ],
            },
        ),
    ]
