from django.db import migrations, models


def preserve_received_submissions(apps, schema_editor):
    Submission = apps.get_model("product_archive", "ProductArchivePriceSubmission")
    Submission.objects.using(schema_editor.connection.alias).filter(source="upstream").update(review_ready=True)


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0083_price_stage_remarks")]
    operations = [
        migrations.AddField(model_name="productarchivepricemodification", name="review_ready", field=models.BooleanField(default=False)),
        migrations.AddField(model_name="productarchivepricesubmission", name="review_ready", field=models.BooleanField(default=False)),
        migrations.RunPython(preserve_received_submissions, migrations.RunPython.noop),
    ]
