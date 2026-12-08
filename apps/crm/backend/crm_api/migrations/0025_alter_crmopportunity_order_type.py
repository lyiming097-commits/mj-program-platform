from django.db import migrations, models


OLD_PRODUCT = "产品业务"
OLD_PROJECT = "集成业务"
NEW_PRODUCT = "产品销售"
NEW_PROJECT = "项目销售"


def rename_order_types(apps, schema_editor):
    opportunity = apps.get_model("crm_api", "CrmOpportunity")
    snapshot = apps.get_model("crm_api", "CrmOpportunityDailySnapshot")
    opportunity.objects.filter(order_type=OLD_PRODUCT).update(order_type=NEW_PRODUCT)
    opportunity.objects.filter(order_type=OLD_PROJECT).update(order_type=NEW_PROJECT)
    snapshot.objects.filter(order_type=OLD_PRODUCT).update(order_type=NEW_PRODUCT)
    snapshot.objects.filter(order_type=OLD_PROJECT).update(order_type=NEW_PROJECT)


def restore_order_types(apps, schema_editor):
    opportunity = apps.get_model("crm_api", "CrmOpportunity")
    snapshot = apps.get_model("crm_api", "CrmOpportunityDailySnapshot")
    opportunity.objects.filter(order_type=NEW_PRODUCT).update(order_type=OLD_PRODUCT)
    opportunity.objects.filter(order_type=NEW_PROJECT).update(order_type=OLD_PROJECT)
    snapshot.objects.filter(order_type=NEW_PRODUCT).update(order_type=OLD_PRODUCT)
    snapshot.objects.filter(order_type=NEW_PROJECT).update(order_type=OLD_PROJECT)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0024_crm_company_entities"),
    ]

    operations = [
        migrations.AlterField(
            model_name="crmopportunity",
            name="order_type",
            field=models.CharField(blank=True, default="产品销售", max_length=64),
        ),
        migrations.RunPython(rename_order_types, restore_order_types),
    ]
