import re

from django.db import migrations


VALID_NUMBER = re.compile(r"^HT-\d{8}-\d{2,}$")


def normalize_contract_numbers(apps, schema_editor):
    Contract = apps.get_model("production_order_new_api", "Contract")
    used = set(Contract.objects.exclude(contract_no__isnull=True).values_list("contract_no", flat=True))
    for contract in Contract.objects.order_by("created_at", "pk"):
        if not contract.contract_no or VALID_NUMBER.fullmatch(contract.contract_no):
            continue
        reference_date = contract.proposed_sign_date or contract.sign_date or contract.created_at.date()
        prefix = f"HT-{reference_date.strftime('%Y%m%d')}-"
        serial = 1
        candidate = f"{prefix}{serial:02d}"
        while candidate in used:
            serial += 1
            candidate = f"{prefix}{serial:02d}"
        used.discard(contract.contract_no)
        used.add(candidate)
        contract.contract_no = candidate
        contract.save(update_fields=["contract_no"])


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0012_workshoptask_derivation_key"),
    ]

    operations = [
        migrations.RunPython(normalize_contract_numbers, migrations.RunPython.noop),
    ]
