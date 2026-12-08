from decimal import Decimal

from django.db import migrations, models


def backfill_invoice_tax_fields(apps, schema_editor):
    ExpenseItem = apps.get_model("maijie_expense_api", "ExpenseItem")
    ExpenseClaim = apps.get_model("maijie_expense_api", "ExpenseClaim")
    non_deductible_categories = {"餐费", "业务招待费", "福利费", "娱乐费"}

    items = list(ExpenseItem.objects.select_related("claim").all())
    for item in items:
        if not item.requires_invoice:
            invoice_type = ""
        elif item.category == "飞机":
            invoice_type = "航空运输电子客票"
        elif item.category in {"火车", "高铁票"}:
            invoice_type = "铁路电子客票"
        else:
            invoice_type = "增值税电子普通发票"
        invoice_amount = max(Decimal("0.00"), item.amount)
        amount_without_tax = max(Decimal("0.00"), invoice_amount - item.tax_amount)
        deductible_tax = item.tax_amount if invoice_type in {"铁路电子客票", "航空运输电子客票"} and item.category not in non_deductible_categories else Decimal("0.00")
        item.invoice_type = invoice_type
        item.invoice_amount = invoice_amount
        item.amount_without_tax = amount_without_tax
        item.deductible_tax = deductible_tax

    if items:
        ExpenseItem.objects.bulk_update(items, ["invoice_type", "invoice_amount", "amount_without_tax", "deductible_tax"])
    for claim in ExpenseClaim.objects.all():
        claim.deductible_tax = sum(
            ExpenseItem.objects.filter(claim_id=claim.pk).values_list("deductible_tax", flat=True),
            Decimal("0.00"),
        )
        claim.save(update_fields=["deductible_tax"])


class Migration(migrations.Migration):
    dependencies = [("maijie_expense_api", "0009_expenseclaimccrecord")]

    operations = [
        migrations.AddField(
            model_name="expenseitem",
            name="invoice_type",
            field=models.CharField(blank=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="expenseitem",
            name="invoice_amount",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name="expenseitem",
            name="amount_without_tax",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name="expenseitem",
            name="deductible_tax",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.RunPython(backfill_invoice_tax_fields, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name="expenseitem",
            constraint=models.CheckConstraint(condition=models.Q(invoice_amount__gte=0), name="expense_item_invoice_amount_non_negative"),
        ),
        migrations.AddConstraint(
            model_name="expenseitem",
            constraint=models.CheckConstraint(condition=models.Q(amount_without_tax__gte=0), name="expense_item_untaxed_non_negative"),
        ),
        migrations.AddConstraint(
            model_name="expenseitem",
            constraint=models.CheckConstraint(condition=models.Q(deductible_tax__gte=0), name="expense_item_deductible_tax_non_negative"),
        ),
    ]
