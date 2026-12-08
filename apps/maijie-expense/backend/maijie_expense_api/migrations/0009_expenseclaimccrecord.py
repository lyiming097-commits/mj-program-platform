from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("maijie_expense_api", "0008_add_default_result_cc_node")]

    operations = [
        migrations.CreateModel(
            name="ExpenseClaimCcRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("node_id", models.CharField(max_length=64)),
                ("node_name", models.CharField(max_length=128)),
                ("recipient_id", models.CharField(db_index=True, max_length=64)),
                ("recipient_name", models.CharField(blank=True, default="", max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("read_at", models.DateTimeField(blank=True, null=True)),
                ("claim", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="cc_records", to="maijie_expense_api.expenseclaim")),
            ],
            options={
                "db_table": "maijie_expense_claim_cc_records",
                "ordering": ["-created_at", "-id"],
                "indexes": [models.Index(fields=["recipient_id", "read_at"], name="idx_expense_cc_recipient_read")],
                "constraints": [models.UniqueConstraint(fields=("claim", "node_id", "recipient_id"), name="uniq_expense_claim_cc_recipient")],
            },
        ),
    ]
