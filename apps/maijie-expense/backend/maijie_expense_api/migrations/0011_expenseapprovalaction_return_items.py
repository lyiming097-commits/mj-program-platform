from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("maijie_expense_api", "0010_expense_item_invoice_tax_fields"),
    ]

    operations = [
        migrations.AddField(
            model_name="expenseapprovalaction",
            name="return_items",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
