from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_expense_api", "0024_expenseapprovalaction_changes_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="expenseitem",
            name="cash_subject",
            field=models.CharField(blank=True, choices=[("cash", "现金"), ("mj-cmb", "MJ-CMB")], default="", max_length=12),
        ),
    ]
