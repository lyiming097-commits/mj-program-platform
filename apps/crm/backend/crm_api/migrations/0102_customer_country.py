from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0101_visit_week_comments")]
    operations = [
        migrations.AddField(model_name="crmcustomer", name="address_scope",
            field=models.CharField(max_length=16, default="domestic", db_default="domestic", choices=[("domestic", "国内"), ("overseas", "国外")])),
        migrations.AddField(model_name="crmcustomer", name="country_code", field=models.CharField(max_length=2, blank=True, default="", db_default="")),
        migrations.AddField(model_name="crmcustomer", name="country_name", field=models.CharField(max_length=128, blank=True, default="", db_default="")),
        migrations.AddField(model_name="crmcustomer", name="country_revision", field=models.CharField(max_length=128, blank=True, default="", db_default="")),
    ]
