from django.db import migrations, models
import django.db.models.deletion


def copy_submitted(apps, schema_editor):
    Draft = apps.get_model("product_archive", "ProductArchivePriceModification")
    Submission = apps.get_model("product_archive", "ProductArchivePriceSubmission")
    for draft in Draft.objects.using(schema_editor.connection.alias).filter(status="submitted").iterator():
        Submission.objects.using(schema_editor.connection.alias).create(
            product_id=draft.product_id, price_info=draft.price_info, base_revision=draft.base_revision,
            draft_revision=draft.updated_at.isoformat(), submitted_by=draft.submitted_by,
        )

    # Queue entries now own submission state; the working copy stays editable.
    Draft.objects.using(schema_editor.connection.alias).filter(status="submitted").update(status="draft")


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0074_price_release")]
    operations = [
        migrations.CreateModel(
            name="ProductArchivePriceSubmission",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("price_info", models.JSONField(default=dict)),
                ("base_revision", models.CharField(max_length=64)),
                ("draft_revision", models.CharField(max_length=64)),
                ("submitted_by", models.CharField(max_length=128)),
                ("submitted_by_name", models.CharField(blank=True, max_length=128)),
                ("product", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="price_submission", to="product_archive.productarchiveproduct")),
            ],
            options={"db_table": "product_archive_price_submission"},
        ),
        migrations.RunPython(copy_submitted, migrations.RunPython.noop),
    ]
