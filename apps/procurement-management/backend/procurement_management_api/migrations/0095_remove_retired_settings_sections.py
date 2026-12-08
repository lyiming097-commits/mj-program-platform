"""Retire settings editors while preserving documents and an audit of removed values."""
from copy import deepcopy

from django.db import migrations
from django.utils import timezone


def retire_settings_sections(apps, schema_editor):
    alias = schema_editor.connection.alias
    Settings = apps.get_model("procurement_management_api", "GlobalProcurementSettings")
    Action = apps.get_model("procurement_management_api", "BusinessAction")
    actor = "migration:retire-settings-sections"
    for row in Settings.objects.using(alias).select_for_update():
        data, removed = deepcopy(row.data), {}
        for key in ("orders", "finance", "warehouse"):
            if key in data:
                removed[key] = data.pop(key)
        if isinstance(data.get("options"), dict):
            options = data["options"]
            retired_options = {key: options.pop(key) for key in (
                "purchaseExpenseCategories", "paymentMethods", "paymentTerms", "invoiceTypes"
            ) if key in options}
            if retired_options:
                removed["options"] = retired_options
        if not removed:
            continue
        row.data = data
        row.row_version += 1
        row.updated_by_user_id, row.updated_at = actor, timezone.now()
        row.save(using=alias, update_fields=["data", "row_version", "updated_by_user_id", "updated_at"])
        Action.objects.using(alias).create(
            object_type="globalprocurementsettings", object_id=row.pk,
            action="settings_sections_removed", effective_user_id=actor,
            actor_user_id=actor, created_by_user_id=actor,
            detail={"removed": removed, "version": row.row_version},
        )


class Migration(migrations.Migration):
    dependencies = [("procurement_management_api", "0094_inactive_external_resource_zero_capacity")]
    # A rollback uses the release backup; historic documents and audits are untouched.
    operations = [migrations.RunPython(retire_settings_sections, migrations.RunPython.noop)]
