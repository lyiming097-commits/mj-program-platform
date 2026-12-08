from django.db import migrations


FIELD_SOURCES = {
    "productSize": "packageSize",
    "netWeight": "grossWeight",
}
FALLBACK_PERMISSION_FIELDS = ("packageInfo", "configInfo")
PERMISSION_RANK = {"hidden": 0, "readonly": 1, "edit": 2}


def inherited_permission(source, primary_field):
    direct = source.get(primary_field)
    if direct in PERMISSION_RANK:
        return direct
    values = [
        source.get(key)
        for key in FALLBACK_PERMISSION_FIELDS
        if source.get(key) in PERMISSION_RANK
    ]
    if not values:
        return None
    return max(values, key=lambda value: PERMISSION_RANK[value])


def add_product_size_and_net_weight_permissions(apps, _schema_editor):
    DomainFieldConfig = apps.get_model(
        "product_archive",
        "ProductArchiveDomainFieldConfig",
    )
    PermissionGroup = apps.get_model(
        "product_archive",
        "ProductArchiveFieldPermissionGroup",
    )

    config = DomainFieldConfig.objects.filter(key="default").first()
    if config is not None and isinstance(config.items, dict):
        changed = False
        items = {}
        for domain, raw_fields in config.items.items():
            fields = list(raw_fields) if isinstance(raw_fields, list) else []
            enabled_fields = set(fields)
            for new_field, source_field in FIELD_SOURCES.items():
                if source_field in enabled_fields and new_field not in enabled_fields:
                    fields.append(new_field)
                    enabled_fields.add(new_field)
                    changed = True
            items[domain] = fields
        if changed:
            config.items = items
            config.save(update_fields=["items", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        changed = False
        field_permissions = dict(group.field_permissions or {})
        for new_field, source_field in FIELD_SOURCES.items():
            if new_field in field_permissions:
                continue
            permission = inherited_permission(field_permissions, source_field)
            if permission:
                field_permissions[new_field] = permission
                changed = True

        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(domain_permissions, dict):
            next_domain_permissions = {}
            for domain, raw_source in domain_permissions.items():
                source = dict(raw_source) if isinstance(raw_source, dict) else {}
                for new_field, source_field in FIELD_SOURCES.items():
                    if new_field in source:
                        continue
                    permission = inherited_permission(source, source_field)
                    if permission:
                        source[new_field] = permission
                        changed = True
                next_domain_permissions[domain] = source
            payload["domainFieldPermissions"] = next_domain_permissions

        if changed:
            group.field_permissions = field_permissions
            group.payload = payload
            group.save(
                update_fields=["field_permissions", "payload", "updated_at"],
            )


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0064_commodity_attribute_labels"),
    ]

    operations = [
        migrations.RunPython(
            add_product_size_and_net_weight_permissions,
            migrations.RunPython.noop,
        ),
    ]
