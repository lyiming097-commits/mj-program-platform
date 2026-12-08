import django.db.models.deletion
from django.db import migrations, models


def backfill_comment_actor(apps, schema_editor):
    ProductComment = apps.get_model("dev_management_api", "ProductComment")
    AuditLog = apps.get_model("dev_management_api", "AuditLog")
    database = schema_editor.connection.alias

    audit_actor_by_comment_id = {}
    audit_rows = (
        AuditLog.objects.using(database)
        .filter(object_type="product_comment", action="create")
        .exclude(actor_user_id="")
        .order_by("created_at", "id")
        .values_list("object_id", "actor_user_id")
    )
    for object_id, actor_user_id in audit_rows.iterator():
        audit_actor_by_comment_id.setdefault(
            str(object_id),
            str(actor_user_id or "").strip()[:64],
        )

    updates = []
    comments = ProductComment.objects.using(database).all().only("id", "author_user_id")
    for comment in comments.iterator():
        comment.author_actor_user_id = (
            audit_actor_by_comment_id.get(str(comment.id))
            or comment.author_user_id
            or ""
        )[:64]
        updates.append(comment)
    if updates:
        ProductComment.objects.using(database).bulk_update(
            updates,
            ["author_actor_user_id"],
            batch_size=500,
        )


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0039_product_comments")]

    operations = [
        migrations.AddField(
            model_name="productcomment",
            name="author_actor_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.RunPython(backfill_comment_actor, migrations.RunPython.noop),
        migrations.CreateModel(
            name="ProductCommentAcknowledgement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("user_id", models.CharField(max_length=64)),
                ("product_source", models.CharField(choices=[("archive", "产品档案"), ("custom", "自定义产品树")], max_length=16)),
                ("product_archive_id", models.PositiveBigIntegerField(blank=True, null=True)),
                ("confirmed_through_comment_id", models.PositiveBigIntegerField(default=0)),
                ("confirmed_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "custom_product",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="comment_acknowledgements",
                        to="dev_management_api.customproductnode",
                    ),
                ),
            ],
            options={
                "db_table": "dev_product_comment_acknowledgements",
                "indexes": [
                    models.Index(fields=["user_id", "product_source", "product_archive_id"], name="idx_dev_comment_ack_archive"),
                    models.Index(fields=["user_id", "product_source", "custom_product"], name="idx_dev_comment_ack_custom"),
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=(
                            models.Q(product_source="archive", product_archive_id__isnull=False, custom_product__isnull=True)
                            | models.Q(product_source="custom", product_archive_id__isnull=True, custom_product__isnull=False)
                        ),
                        name="chk_dev_comment_ack_target",
                    ),
                    models.UniqueConstraint(
                        fields=("user_id", "product_archive_id"),
                        condition=models.Q(product_source="archive"),
                        name="uniq_dev_comment_ack_archive",
                    ),
                    models.UniqueConstraint(
                        fields=("user_id", "custom_product"),
                        condition=models.Q(product_source="custom"),
                        name="uniq_dev_comment_ack_custom",
                    ),
                ],
            },
        ),
    ]
