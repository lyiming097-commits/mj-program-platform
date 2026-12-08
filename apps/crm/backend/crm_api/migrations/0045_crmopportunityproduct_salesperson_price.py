from django.db import migrations, models
from django.db.models import F


def backfill_salesperson_price(apps, schema_editor):
    OpportunityProduct = apps.get_model("crm_api", "CrmOpportunityProduct")
    OpportunityProduct.objects.update(salesperson_price=F("unit_price"))


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0044_crmprocurementuserrule_preferred_provinces"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmopportunityproduct",
            name="salesperson_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.RunPython(backfill_salesperson_price, migrations.RunPython.noop),
    ]
