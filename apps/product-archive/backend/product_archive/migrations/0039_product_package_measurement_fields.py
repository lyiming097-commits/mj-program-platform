from django.db import migrations


NEW_FIELDS = ("packageSize", "grossWeight")
SOURCE_FIELDS = ("packageInfo", "configInfo")
PERMISSION_RANK = {"hidden": 0, "readonly": 1, "edit": 2}


def inherited_permission(source):
    values = [source.get(key) for key in SOURCE_FIELDS if source.get(key) in PERMISSION_RANK]
    if not values:
        return None
    return max(values, key=lambda value: PERMISSION_RANK[value])


def add_product_package_measurement_fields(apps, schema_editor):
    DomainFieldConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    config = DomainFieldConfig.objects.filter(key="default").first()
    if config is not None and isinstance(config.items, dict):
        items = {}
        changed = False
        for domain, raw_fields in config.items.items():
            fields = list(raw_fields) if isinstance(raw_fields, list) else []
            if any(field in fields for field in SOURCE_FIELDS):
                for field in NEW_FIELDS:
                    if field not in fields:
                        fields.append(field)
                        changed = True
            items[domain] = fields
        if changed:
            config.items = items
            config.save(update_fields=["items", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        changed = False
        field_permissions = dict(group.field_permissions or {})
        permission = inherited_permission(field_permissions)
        if permission:
            for field in NEW_FIELDS:
                if field not in field_permissions:
                    field_permissions[field] = permission
                    changed = True

        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(domain_permissions, dict):
            next_domain_permissions = {}
            for domain, raw_source in domain_permissions.items():
                source = dict(raw_source) if isinstance(raw_source, dict) else {}
                domain_permission = inherited_permission(source)
                if domain_permission:
                    for field in NEW_FIELDS:
                        if field not in source:
                            source[field] = domain_permission
                            changed = True
                next_domain_permissions[domain] = source
            if next_domain_permissions != domain_permissions:
                payload["domainFieldPermissions"] = next_domain_permissions
                changed = True

        if changed:
            group.field_permissions = field_permissions
            group.payload = payload
            group.save(update_fields=["field_permissions", "payload", "updated_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("product_archive", "0038_repair_permission_domain_scope_ids"),
    ]

    operations = [
        migrations.RunPython(add_product_package_measurement_fields, migrations.RunPython.noop),
    ]
