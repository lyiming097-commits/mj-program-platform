import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


def migrate_existing_acceptances(apps, schema_editor):
    ProductComment = apps.get_model("dev_management_api", "ProductComment")
    ProductCommentAcceptance = apps.get_model(
        "dev_management_api",
        "ProductCommentAcceptance",
    )
    database = schema_editor.connection.alias
    acceptances = []
    comments = (
        ProductComment.objects.using(database)
        .filter(accepted_at__isnull=False)
        .only(
            "id",
            "accepted_by_user_id",
            "accepted_by_name_snapshot",
            "accepted_by_actor_user_id",
            "accepted_at",
        )
    )
    for comment in comments.iterator():
        acceptances.append(ProductCommentAcceptance(
            comment_id=comment.id,
            acceptor_user_id=(comment.accepted_by_user_id or "")[:64],
            acceptor_name_snapshot=(comment.accepted_by_name_snapshot or "")[:128],
            acceptor_actor_user_id=(
                comment.accepted_by_actor_user_id
                or comment.accepted_by_user_id
                or ""
            )[:64],
            accepted_at=comment.accepted_at,
        ))
    if acceptances:
        ProductCommentAcceptance.objects.using(database).bulk_create(
            acceptances,
            batch_size=500,
        )


def restore_single_acceptances(apps, schema_editor):
    ProductComment = apps.get_model("dev_management_api", "ProductComment")
    ProductCommentAcceptance = apps.get_model(
        "dev_management_api",
        "ProductCommentAcceptance",
    )
    database = schema_editor.connection.alias
    first_by_comment = {}
    rows = (
        ProductCommentAcceptance.objects.using(database)
        .order_by("accepted_at", "id")
        .values(
            "comment_id",
            "acceptor_user_id",
            "acceptor_name_snapshot",
            "acceptor_actor_user_id",
            "accepted_at",
        )
    )
    for row in rows.iterator():
        first_by_comment.setdefault(row["comment_id"], row)
    updates = []
    for comment in ProductComment.objects.using(database).filter(
        id__in=first_by_comment,
    ).iterator():
        acceptance = first_by_comment[comment.id]
        comment.accepted_by_user_id = acceptance["acceptor_user_id"]
        comment.accepted_by_name_snapshot = acceptance["acceptor_name_snapshot"]
        comment.accepted_by_actor_user_id = acceptance["acceptor_actor_user_id"]
        comment.accepted_at = acceptance["accepted_at"]
        updates.append(comment)
    if updates:
        ProductComment.objects.using(database).bulk_update(
            updates,
            [
                "accepted_by_user_id",
                "accepted_by_name_snapshot",
                "accepted_by_actor_user_id",
                "accepted_at",
            ],
            batch_size=500,
        )


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0041_product_comment_acceptance")]

    operations = [
        migrations.CreateModel(
            name="ProductCommentAcceptance",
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
                ("acceptor_user_id", models.CharField(max_length=64)),
                ("acceptor_name_snapshot", models.CharField(max_length=128)),
                ("acceptor_actor_user_id", models.CharField(max_length=64)),
                ("accepted_at", models.DateTimeField(default=django.utils.timezone.now)),
                (
                    "comment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="acceptances",
                        to="dev_management_api.productcomment",
                    ),
                ),
            ],
            options={
                "db_table": "dev_product_comment_acceptances",
                "ordering": ["accepted_at", "id"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("comment", "acceptor_actor_user_id"),
                        name="uniq_dev_comment_accept_actor",
                    ),
                ],
            },
        ),
        migrations.RunPython(
            migrate_existing_acceptances,
            restore_single_acceptances,
        ),
        migrations.RemoveField(
            model_name="productcomment",
            name="accepted_by_user_id",
        ),
        migrations.RemoveField(
            model_name="productcomment",
            name="accepted_by_name_snapshot",
        ),
        migrations.RemoveField(
            model_name="productcomment",
            name="accepted_by_actor_user_id",
        ),
        migrations.RemoveField(
            model_name="productcomment",
            name="accepted_at",
        ),
    ]
