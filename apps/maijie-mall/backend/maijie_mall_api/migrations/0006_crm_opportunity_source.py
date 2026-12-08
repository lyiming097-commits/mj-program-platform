from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0005_backfill_workflow_tasks")]

    operations = [
        migrations.AddField(
            model_name="opportunity",
            name="source_customer_id",
            field=models.CharField(blank=True, db_index=True, max_length=64),
        ),
        migrations.AddField(
            model_name="opportunity",
            name="source_opportunity_id",
            field=models.CharField(blank=True, max_length=64, null=True, unique=True),
        ),
    ]
