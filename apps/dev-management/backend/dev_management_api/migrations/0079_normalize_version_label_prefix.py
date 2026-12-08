from django.db import migrations, transaction


def normalize_version_labels(apps, schema_editor):
    VersionLog = apps.get_model("dev_management_api", "VersionLog")
    alias = schema_editor.connection.alias
    max_length = VersionLog._meta.get_field("version_label").max_length
    with transaction.atomic(using=alias):
        # Prevent concurrent version writes between preflight and the batch update.
        if schema_editor.connection.vendor == "postgresql":
            table = schema_editor.quote_name(VersionLog._meta.db_table)
            schema_editor.execute(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE")
        seen = {}
        changed = []
        errors = []
        rows = VersionLog.objects.using(alias).only("id", "branch_id", "version_label").order_by("pk")
        for version in rows.iterator(chunk_size=500):
            label = version.version_label.strip()
            target = f"V{label[1:]}" if label.startswith(("V", "v")) else f"V{label}"
            if not label or len(target) > max_length:
                errors.append(f"version={version.pk}:invalid-label-length")
            key = (version.branch_id, target)
            if key in seen:
                errors.append(f"branch={version.branch_id}:versions={seen[key]},{version.pk}:duplicate-label")
            else:
                seen[key] = version.pk
            if version.version_label != target:
                version.version_label = target
                changed.append(version)
        if errors:
            raise RuntimeError("Version prefix migration preflight failed: " + "; ".join(errors))
        VersionLog.objects.using(alias).bulk_update(changed, ("version_label",), batch_size=500)


class Migration(migrations.Migration):
    dependencies = [("dev_management_api", "0078_remove_version_record_status")]

    operations = [
        # The original spelling cannot be inferred safely; restore it from backup.
        migrations.RunPython(normalize_version_labels, migrations.RunPython.noop),
    ]
