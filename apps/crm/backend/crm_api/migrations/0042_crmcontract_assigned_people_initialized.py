from django.db import migrations, models
from django.db.models import Q


def mark_existing_assigned_people(apps, schema_editor):
    CrmContract = apps.get_model("crm_api", "CrmContract")
    CrmContract.objects.filter(
        Q(opportunity__isnull=True)
        | ~Q(owner_user_id="")
        | ~Q(business_user_id=""),
    ).update(assigned_people_initialized=True)


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0041_crmcontract_assigned_people"),
    ]

    operations = [
        migrations.AddField(
            model_name="crmcontract",
            name="assigned_people_initialized",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(mark_existing_assigned_people, migrations.RunPython.noop),
    ]
