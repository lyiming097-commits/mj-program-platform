from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0038_app_user_canvas_preferences")]

    operations = [
        migrations.CreateModel(
            name="ProductComment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("product_source", models.CharField(choices=[("archive", "产品档案"), ("custom", "自定义产品树")], max_length=16)),
                ("product_archive_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("product_name_snapshot", models.CharField(max_length=255)),
                ("content", models.TextField()),
                ("author_user_id", models.CharField(max_length=64)),
                ("author_name_snapshot", models.CharField(max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("deleted_at", models.DateTimeField(blank=True, null=True)),
                (
                    "custom_product",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="comments",
                        to="dev_management_api.customproductnode",
                    ),
                ),
            ],
            options={
                "db_table": "dev_product_comments",
                "ordering": ["-created_at", "-id"],
                "indexes": [
                    models.Index(
                        fields=["product_source", "product_archive_id", "deleted_at", "created_at"],
                        name="idx_dev_comment_archive",
                    ),
                    models.Index(
                        fields=["custom_product", "deleted_at", "created_at"],
                        name="idx_dev_comment_custom",
                    ),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="productcomment",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        product_source="archive",
                        product_archive_id__isnull=False,
                        custom_product__isnull=True,
                    )
                    | models.Q(
                        product_source="custom",
                        product_archive_id__isnull=True,
                        custom_product__isnull=False,
                    )
                ),
                name="chk_dev_comment_target",
            ),
        ),
    ]
