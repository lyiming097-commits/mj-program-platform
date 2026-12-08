from django.db import migrations, models
from django.utils import timezone


def complete_registered_payments(apps, schema_editor):
    payment_record = apps.get_model("crm_api", "CrmPaymentRecord")
    records = payment_record.objects.filter(status="收款登记")
    for record in records.iterator():
        if not record.payment_date:
            record.payment_date = timezone.localtime(record.created_at).date().isoformat()
        record.status = "已收款"
        record.save(update_fields=["status", "payment_date"])


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0035_crm_payment_records"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmpaymentrecord",
            name="attachment",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.RunPython(complete_registered_payments, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="crmpaymentrecord",
            name="status",
            field=models.CharField(
                choices=[("已收款", "已收款"), ("已作废", "已作废")],
                db_index=True,
                default="已收款",
                max_length=16,
            ),
        ),
    ]
