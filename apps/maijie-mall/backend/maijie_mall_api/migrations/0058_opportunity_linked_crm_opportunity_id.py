from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0057_expand_solution_summary_rate_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="opportunity",
            name="linked_crm_opportunity_id",
            field=models.CharField(blank=True, db_index=True, default="", max_length=64),
        ),
    ]
