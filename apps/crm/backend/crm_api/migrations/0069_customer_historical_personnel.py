from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0068_customer_merge_alias")]
    operations = [migrations.AddField(model_name="crmcustomer", name="historical_personnel", field=models.JSONField(default=list, blank=True))]
