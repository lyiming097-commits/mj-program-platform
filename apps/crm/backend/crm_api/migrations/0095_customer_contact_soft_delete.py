from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0094_customer_contact_remark")]

    operations = [
        migrations.AddField(
            model_name="crmcustomercontact",
            name="deleted_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
