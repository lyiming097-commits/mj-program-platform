from django.db import migrations, models
import django.db.models.deletion


def migrate_existing_notes(apps, _schema_editor):
    PriceChange = apps.get_model("product_archive", "ProductArchiveBomPriceChange")
    PriceChangeNote = apps.get_model("product_archive", "ProductArchiveBomPriceChangeNote")
    for change in PriceChange.objects.exclude(change_note="").iterator():
        note = PriceChangeNote.objects.create(
            change_id=change.pk,
            content=change.change_note,
            created_by=change.changed_by,
            created_by_name=change.changed_by_name,
        )
        PriceChangeNote.objects.filter(pk=note.pk).update(
            created_at=change.created_at,
            updated_at=change.updated_at,
        )


def restore_latest_note(apps, _schema_editor):
    PriceChange = apps.get_model("product_archive", "ProductArchiveBomPriceChange")
    PriceChangeNote = apps.get_model("product_archive", "ProductArchiveBomPriceChangeNote")
    for change in PriceChange.objects.all().iterator():
        latest_note = PriceChangeNote.objects.filter(change_id=change.pk).order_by("-id").first()
        if latest_note is not None:
            PriceChange.objects.filter(pk=change.pk).update(change_note=latest_note.content)


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0062_price_factor_defaults"),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductArchiveBomPriceChangeNote",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("content", models.TextField(max_length=1000)),
                ("created_by", models.CharField(blank=True, max_length=128)),
                ("created_by_name", models.CharField(blank=True, max_length=128)),
                (
                    "change",
                    models.ForeignKey(
                        db_column="change_id",
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="notes",
                        to="product_archive.productarchivebompricechange",
                    ),
                ),
            ],
            options={
                "db_table": "product_archive_bom_price_change_note",
                "ordering": ["-id"],
                "indexes": [
                    models.Index(
                        fields=["change", "-id"],
                        name="idx_pa_bom_price_note_change",
                    ),
                ],
            },
        ),
        migrations.RunPython(migrate_existing_notes, restore_latest_note),
        migrations.RemoveField(
            model_name="productarchivebompricechange",
            name="change_note",
        ),
    ]
