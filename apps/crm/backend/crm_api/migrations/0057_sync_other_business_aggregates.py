from decimal import Decimal

from django.db import migrations


CONTRIBUTOR_USER_IDS = (
    "206514330527487610",
    "02451107558808",
    "0948391413839855",
    "066417351920640805",
)
MONTH_FIELDS = tuple(
    (month, f"month_{month:02d}_amount")
    for month in range(1, 13)
)


def sync_other_business_aggregates(apps, schema_editor):
    other_business_year = apps.get_model("crm_api", "CrmOtherBusinessYear")
    contributor_year = apps.get_model("crm_api", "CrmOtherBusinessContributorYear")
    employee = apps.get_model("crm_api", "Employee")
    active_user_ids = set(
        employee.objects.filter(
            user_id__in=CONTRIBUTOR_USER_IDS,
            status="在职",
            account_status="启用",
        ).values_list("user_id", flat=True)
    )

    for record in other_business_year.objects.all().iterator():
        totals = {month: Decimal("0") for month, _field_name in MONTH_FIELDS}
        contributors = contributor_year.objects.filter(
            business_type=record.business_type,
            year=record.year,
            employee_id__in=active_user_ids,
        )
        for contributor in contributors.iterator():
            for month, field_name in MONTH_FIELDS:
                totals[month] += Decimal(str(getattr(contributor, field_name, 0) or 0))
        for month, field_name in MONTH_FIELDS:
            setattr(record, field_name, totals[month])
        record.save(update_fields=[field_name for _month, field_name in MONTH_FIELDS])


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0056_remove_crmotherbusinessyear_locked_months"),
    ]

    operations = [
        migrations.RunPython(sync_other_business_aggregates, migrations.RunPython.noop),
    ]
