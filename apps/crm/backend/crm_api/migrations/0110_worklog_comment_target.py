from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0109_crm_business_settings")]

    operations = [
        migrations.AddField(
            model_name="crmworklogcomment",
            name="activity_key",
            field=models.CharField(max_length=80, blank=True, default=""),
        ),
        migrations.AddField(
            model_name="crmworklogcomment",
            name="activity_label",
            field=models.CharField(max_length=255, blank=True, default=""),
        ),
    ]
