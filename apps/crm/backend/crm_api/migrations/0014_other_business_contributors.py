from decimal import Decimal

import django.db.models.deletion
from django.db import migrations, models


MONTH_FIELDS = tuple(
    (month, f"month_{month:02d}_amount")
    for month in range(1, 13)
)


def lock_existing_nonzero_months(apps, schema_editor):
    other_business_year = apps.get_model("crm_api", "CrmOtherBusinessYear")
    for record in other_business_year.objects.all().iterator():
        locked_months = [
            str(month)
            for month, field_name in MONTH_FIELDS
            if Decimal(str(getattr(record, field_name, 0) or 0)) != 0
        ]
        if locked_months:
            record.locked_months = locked_months
            record.save(update_fields=["locked_months"])


def clear_migrated_locks(apps, schema_editor):
    other_business_year = apps.get_model("crm_api", "CrmOtherBusinessYear")
    other_business_year.objects.update(locked_months=[])


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0013_crmopportunitydailysnapshot"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmotherbusinessyear",
            name="locked_months",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.CreateModel(
            name="CrmOtherBusinessContributorYear",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("business_type", models.CharField(choices=[("other", "其他业务"), ("non_funnel", "非漏斗业务")], default="other", max_length=32)),
                ("year", models.PositiveSmallIntegerField()),
                ("month_01_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_02_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_03_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_04_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_05_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_06_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_07_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_08_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_09_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_10_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_11_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("month_12_amount", models.DecimalField(decimal_places=2, default=0, max_digits=16)),
                ("revision", models.PositiveBigIntegerField(default=0)),
                ("created_by", models.CharField(blank=True, default="", max_length=64)),
                ("updated_by", models.CharField(blank=True, default="", max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("employee", models.ForeignKey(db_column="employee_id", on_delete=django.db.models.deletion.PROTECT, related_name="crm_other_business_years", to="crm_api.employee")),
            ],
            options={
                "db_table": "crm_other_business_contributor_years",
                "ordering": ["business_type", "-year", "employee_id"],
            },
        ),
        migrations.AddConstraint(
            model_name="crmotherbusinesscontributoryear",
            constraint=models.UniqueConstraint(fields=("business_type", "year", "employee"), name="uniq_crm_other_business_contributor_year"),
        ),
        migrations.RunPython(lock_existing_nonzero_months, clear_migrated_locks),
    ]
