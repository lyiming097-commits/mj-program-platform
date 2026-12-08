from django.db import migrations, models
from django.db.models import F


def backfill_expense_owners(apps, schema_editor):
    Expense = apps.get_model("production_order_new_api", "SalesExpenseRecord")
    Expense.objects.filter(owner_user_id="").update(
        owner_user_id=F("created_by_id"),
        owner_name=F("created_by_name"),
    )


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0037_normalize_sales_record_storage"),
    ]

    operations = [
        migrations.AddField(
            model_name="salesexpenserecord",
            name="owner_name",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddField(
            model_name="salesexpenserecord",
            name="owner_user_id",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.RunPython(backfill_expense_owners, migrations.RunPython.noop),
        migrations.AddIndex(
            model_name="salesexpenserecord",
            index=models.Index(
                fields=["owner_user_id", "deleted_at"],
                name="idx_sales_exp_owner",
            ),
        ),
    ]
