from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0078_employee_search_fields")]
    operations = [
        migrations.AddField(
            model_name="crmworklogvisitdetail",
            name="entry_details",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
