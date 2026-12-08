from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0059_work_log_customer_full_name"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmworklog",
            name="submitted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
