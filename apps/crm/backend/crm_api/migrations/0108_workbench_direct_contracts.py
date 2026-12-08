from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0107_special_prices")]

    operations = [
        migrations.AddField(
            model_name="crmworkbenchcontractworkflow",
            name="board_draft",
            field=models.OneToOneField(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="contract_workflow", to="crm_api.crmopportunityboarddraft",
            ),
        ),
    ]
