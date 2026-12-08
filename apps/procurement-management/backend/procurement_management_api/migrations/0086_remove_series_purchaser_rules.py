"""Retire active series rules without changing frozen task or audit snapshots."""
from copy import deepcopy

from django.db import migrations
from django.utils import timezone


def remove_series_rules(apps, schema_editor):
    alias = schema_editor.connection.alias
    Settings = apps.get_model("procurement_management_api", "GlobalProcurementSettings")
    Series = apps.get_model("procurement_management_api", "ProductSeries")
    Action = apps.get_model("procurement_management_api", "BusinessAction")
    cleared_defaults = Series.objects.using(alias).exclude(default_purchaser_user_id="").update(default_purchaser_user_id="")
    for row in Settings.objects.using(alias).select_for_update():
        data = deepcopy(row.data)
        rules = data.get("productRules")
        if not isinstance(rules, dict) or "seriesPurchasers" not in rules:
            continue
        removed = rules.pop("seriesPurchasers")
        row.data = data
        row.row_version += 1
        row.updated_by_user_id = "migration:remove-series-rules"
        row.updated_at = timezone.now()
        row.save(using=alias, update_fields=["data", "row_version", "updated_by_user_id", "updated_at"])
        Action.objects.using(alias).create(
            object_type="globalprocurementsettings", object_id=row.pk,
            action="series_purchaser_rules_removed",
            effective_user_id="migration:remove-series-rules", actor_user_id="migration:remove-series-rules",
            created_by_user_id="migration:remove-series-rules",
            detail={"removedRules": len(removed) if isinstance(removed, list) else 0,
                    "clearedSeriesDefaults": cleared_defaults, "version": row.row_version},
        )


class Migration(migrations.Migration):
    dependencies = [("procurement_management_api", "0085_warehouse_history_indexes")]
    # Deletion is intentional. Rollback requires the pre-release configuration backup.
    operations = [migrations.RunPython(remove_series_rules, migrations.RunPython.noop)]
