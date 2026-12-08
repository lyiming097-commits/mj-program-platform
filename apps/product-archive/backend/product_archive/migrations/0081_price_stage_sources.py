from django.db import migrations, models


def protect_existing_changes(apps, schema_editor):
    # Existing production submissions all came through the previous stage.
    # Earlier versions did not track edits, so conservatively protect their values.
    Submission = apps.get_model("product_archive", "ProductArchivePriceSubmission")
    Submission.objects.using(schema_editor.connection.alias).exclude(price_info={}).update(locally_edited=True)


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0080_price_stage_catalog")]
    operations = [
        migrations.AddField(
            model_name="productarchivepricesubmission", name="source",
            field=models.CharField(max_length=16, default="upstream", choices=(("upstream", "下级提交"), ("direct", "本阶段发起"))),
        ),
        migrations.AddField(
            model_name="productarchivepricesubmission", name="locally_edited", field=models.BooleanField(default=False),
        ),
        migrations.RunPython(protect_existing_changes, migrations.RunPython.noop),
    ]
