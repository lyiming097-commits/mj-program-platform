from django.db import migrations


KEYS = tuple(f"developmentVersions.{kind}" for kind in ("structure", "circuit", "firmware", "schematic"))


def add_version_fields(apps, _schema_editor):
    Config = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    Group = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")
    Revision = apps.get_model("product_archive", "ProductArchiveConfigurationRevision")
    config = Config.objects.filter(key="default").first()
    if config and isinstance(config.items, dict):
        items = dict(config.items)
        for domain, fields in items.items():
            if isinstance(fields, list):
                items[domain] = list(dict.fromkeys([*fields, *KEYS]))
            elif isinstance(fields, dict):
                items[domain] = {**fields, **{key: fields.get(key, True) for key in KEYS}}
        config.items = items
        config.save(update_fields=["items", "updated_at"])
    for group in Group.objects.all().iterator():
        is_admin = group.name == "系统管理员"

        def extend(source):
            result = dict(source or {})
            for key in KEYS:
                result[key] = "readonly" if is_admin or result.get(key) in {"readonly", "edit"} else "hidden"
            return result

        group.field_permissions = extend(group.field_permissions)
        payload = dict(group.payload or {})
        if isinstance(payload.get("domainFieldPermissions"), dict):
            payload["domainFieldPermissions"] = {
                domain: extend(fields) for domain, fields in payload["domainFieldPermissions"].items()
            }
        group.payload = payload
        group.save(update_fields=["field_permissions", "payload", "updated_at"])
    revision = Revision.objects.filter(key="product-field-permissions").first()
    if revision:
        revision.revision += 1
        revision.save(update_fields=["revision", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("product_archive", "0070_product_list_preferences")]
    operations = [migrations.RunPython(add_version_fields, migrations.RunPython.noop)]
