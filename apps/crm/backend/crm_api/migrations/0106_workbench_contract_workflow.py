from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0105_workbench_activities")]

    operations = [
        migrations.CreateModel(
            name="CrmWorkbenchContractWorkflow",
            fields=[
                ("contract", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True,
                                                  related_name="workbench_workflow", serialize=False, to="crm_api.crmcontract")),
                ("state", models.CharField(db_index=True, default="draft", max_length=16)),
                ("preorder_state", models.CharField(default="none", max_length=16)),
                ("revision", models.PositiveIntegerField(default=0)),
                ("history", models.JSONField(default=list)),
                ("submitted_contract_revision", models.DateTimeField(null=True)),
                ("submitted_source_revision", models.DateTimeField(null=True)),
            ],
            options={"db_table": "crm_workbench_contract_workflows"},
        ),
    ]
