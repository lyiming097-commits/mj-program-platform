"""Remove ledger-scoped procurement settings after switching to one public scope."""

from hashlib import sha256

from django.db import migrations


def remove_ledger_overrides(apps, schema_editor):
    alias = schema_editor.connection.alias
    Settings = apps.get_model("procurement_management_api", "ProcurementSettings")
    Global = apps.get_model("procurement_management_api", "GlobalProcurementSettings")
    Action = apps.get_model("procurement_management_api", "BusinessAction")

    rows = list(Settings.objects.using(alias).values("ledger_id", "data"))
    common = Global.objects.using(alias).filter(key="global").first()
    if common is None:
        return

    Action.objects.using(alias).create(
        object_type="globalprocurementsettings",
        object_id=common.pk,
        action="settings_scope_reset",
        effective_user_id="system:public-settings",
        actor_user_id="system:public-settings",
        detail={
            "deletedSettingsCount": len(rows),
            "ledgerIdCount": len(rows),
            "ledgerIdsSha256": sha256("\n".join(sorted(str(row["ledger_id"]) for row in rows)).encode("utf-8")).hexdigest(),
            "scope": "public",
            "reason": "采购设置统一为公共设置，账套覆盖停止生效",
        },
        created_by_user_id="system:public-settings",
    )
    Settings.objects.using(alias).all().delete()


class Migration(migrations.Migration):
    dependencies = [("procurement_management_api", "0026_productionorder_target_date_snapshot")]

    operations = [
        migrations.RunPython(remove_ledger_overrides, migrations.RunPython.noop),
        migrations.DeleteModel(name="ProcurementSettings"),
    ]
