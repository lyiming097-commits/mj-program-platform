from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("crm_api", "0051_crmsalesdeparturehandoverplan"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmsalesdeparturehandoverplan",
            name="handover_counts",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
