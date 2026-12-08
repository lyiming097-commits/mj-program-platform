from django.db import migrations


def remove_version_status_from_audits(apps, schema_editor):
    AuditLog = apps.get_model("dev_management_api", "AuditLog")
    alias = schema_editor.connection.alias
    queryset = AuditLog.objects.using(alias).filter(object_type="version").only(
        "id", "before_values", "after_values",
    ).order_by("id")
    batch = []

    for audit in queryset.iterator(chunk_size=500):
        changed = False
        for field in ("before_values", "after_values"):
            snapshot = getattr(audit, field)
            if isinstance(snapshot, dict) and "status" in snapshot:
                snapshot = dict(snapshot)
                snapshot.pop("status", None)
                setattr(audit, field, snapshot)
                changed = True
        if changed:
            batch.append(audit)
        if len(batch) >= 500:
            AuditLog.objects.using(alias).bulk_update(batch, ("before_values", "after_values"), batch_size=500)
            batch.clear()

    if batch:
        AuditLog.objects.using(alias).bulk_update(batch, ("before_values", "after_values"), batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0077_software_defect_archive_scopes")]

    operations = [
        migrations.RunPython(remove_version_status_from_audits, migrations.RunPython.noop),
        migrations.RemoveField(model_name="versionlog", name="status"),
    ]
