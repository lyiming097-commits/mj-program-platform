from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0093_customer_category_descriptions")]

    operations = [
        migrations.AddField(
            model_name="crmcustomercontact",
            name="remark",
            field=models.CharField(blank=True, default="", max_length=255),
        ),
    ]
