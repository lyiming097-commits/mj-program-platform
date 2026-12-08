from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("crm_api", "0067_question_answer_knowledge_library")]
    operations = [
        migrations.CreateModel(
            name="CrmCustomerMergeAlias",
            fields=[
                ("source", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, primary_key=True, serialize=False, related_name="merge_alias", to="crm_api.crmcustomer")),
                ("target", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="merged_customers", to="crm_api.crmcustomer")),
                ("batch_id", models.CharField(max_length=64, db_index=True)),
                ("audit", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"db_table": "crm_customer_merge_aliases", "constraints": [models.CheckConstraint(condition=~models.Q(source=models.F("target")), name="crm_customer_merge_not_self")]},
        ),
    ]
