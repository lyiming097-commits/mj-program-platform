from django.db import migrations


PRICE_INFO_FIELDS = (
    "priceInfo.bomLink",
    "priceInfo.costDescription",
)


def add_price_info_fields_to_existing_configuration(apps, schema_editor):
    DomainFieldConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    config = DomainFieldConfig.objects.filter(key="default").first()
    if config is not None and isinstance(config.items, dict):
        items = dict(config.items)
        changed = False
        for domain, raw_fields in items.items():
            if not isinstance(raw_fields, list):
                continue
            next_fields = list(raw_fields)
            for field_key in PRICE_INFO_FIELDS:
                if field_key not in next_fields:
                    next_fields.append(field_key)
                    changed = True
            items[domain] = next_fields
        if changed:
            config.items = items
            config.save(update_fields=["items", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        field_permissions = dict(group.field_permissions or {})
        fallback = field_permissions.get("priceInfo.bomPrice", "hidden")
        changed = False
        for field_key in PRICE_INFO_FIELDS:
            if field_key not in field_permissions:
                field_permissions[field_key] = fallback
                changed = True

        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(domain_permissions, dict):
            next_domain_permissions = dict(domain_permissions)
            for domain, raw_permissions in domain_permissions.items():
                if not isinstance(raw_permissions, dict):
                    continue
                permissions = dict(raw_permissions)
                domain_fallback = permissions.get("priceInfo.bomPrice", fallback)
                for field_key in PRICE_INFO_FIELDS:
                    if field_key not in permissions:
                        permissions[field_key] = domain_fallback
                        changed = True
                next_domain_permissions[domain] = permissions
            payload["domainFieldPermissions"] = next_domain_permissions

        if changed:
            group.field_permissions = field_permissions
            group.payload = payload
            group.save(update_fields=["field_permissions", "payload", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0034_repair_permission_domain_scopes"),
    ]

    operations = [
        migrations.RunPython(add_price_info_fields_to_existing_configuration, migrations.RunPython.noop),
    ]
