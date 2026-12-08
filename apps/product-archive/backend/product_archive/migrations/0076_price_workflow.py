from copy import deepcopy
from django.db import migrations, models


def copy_draft_snapshot(apps, schema_editor):
    Submission = apps.get_model("product_archive", "ProductArchivePriceSubmission")
    for row in Submission.objects.using(schema_editor.connection.alias).all().iterator():
        row.draft_price_info = deepcopy(row.price_info)
        row.save(using=schema_editor.connection.alias, update_fields=["draft_price_info"])


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0075_price_submission")]
    operations = [
        migrations.AddField(model_name="productarchivepricesubmission", name="draft_price_info", field=models.JSONField(default=dict)),
        migrations.AddField(model_name="productarchivepricesubmission", name="stage", field=models.CharField(choices=[("validation", "价格校验"), ("approval", "价格审核")], db_index=True, default="validation", max_length=16)),
        migrations.CreateModel(
            name="ProductArchivePriceWorkflowSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("owners", models.JSONField(default=dict)),
                ("updated_by", models.CharField(blank=True, max_length=128)),
            ],
            options={"db_table": "product_archive_price_workflow_settings"},
        ),
        migrations.RunPython(copy_draft_snapshot, migrations.RunPython.noop),
    ]
