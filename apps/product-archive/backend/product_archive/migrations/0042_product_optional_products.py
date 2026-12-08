from django.db import migrations


FIELD_KEY = "optionalProducts"
SOURCE_FIELDS = ("name", "model", "packageInfo", "configInfo")
PERMISSION_VALUES = {"hidden", "readonly", "edit"}
PERMISSION_RANK = {"hidden": 0, "readonly": 1, "edit": 2}


def inherited_permission(source, fallback="hidden"):
    source = source if isinstance(source, dict) else {}
    values = [source.get(key) for key in SOURCE_FIELDS]
    values = [value for value in values if value in PERMISSION_VALUES]
    if values:
        # Older permission payloads could contain different values for the
        # same logical field. Keep the strongest existing permission instead
        # of depending on the historical field order.
        return max(values, key=lambda value: PERMISSION_RANK[value])
    return fallback if fallback in PERMISSION_VALUES else "hidden"


def add_optional_product_field(apps, schema_editor):
    DomainFieldConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    config = DomainFieldConfig.objects.filter(key="default").first()
    if config is not None and isinstance(config.items, dict):
        next_items = {}
        changed = False
        for domain, raw_fields in config.items.items():
            if isinstance(raw_fields, list):
                fields = list(raw_fields)
                if FIELD_KEY not in fields and any(field in fields for field in SOURCE_FIELDS):
                    fields.append(FIELD_KEY)
                    changed = True
                next_items[domain] = fields
            elif isinstance(raw_fields, dict):
                fields = dict(raw_fields)
                if FIELD_KEY not in fields and any(fields.get(field) for field in SOURCE_FIELDS):
                    fields[FIELD_KEY] = True
                    changed = True
                next_items[domain] = fields
            else:
                next_items[domain] = raw_fields
        if changed:
            config.items = next_items
            config.save(update_fields=["items", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        field_permissions = dict(group.field_permissions or {})
        changed = False
        if FIELD_KEY not in field_permissions:
            field_permissions[FIELD_KEY] = inherited_permission(field_permissions)
            changed = True

        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(domain_permissions, dict):
            next_domain_permissions = {}
            for domain, raw_source in domain_permissions.items():
                source = dict(raw_source) if isinstance(raw_source, dict) else {}
                if FIELD_KEY not in source and any(key in source for key in SOURCE_FIELDS):
                    source[FIELD_KEY] = inherited_permission(source, field_permissions.get(FIELD_KEY, "hidden"))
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
        ("product_archive", "0041_product_identity_cleanup"),
    ]

    operations = [
        migrations.RunPython(add_optional_product_field, migrations.RunPython.noop),
    ]
