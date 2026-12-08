from django.db import migrations


SOURCE_FIELDS = ("packageSize", "productSize", "imageData")
PERMISSION_RANK = {"hidden": 0, "readonly": 1, "edit": 2}


def inherited_permission(source):
    for field_key in SOURCE_FIELDS:
        direct = source.get(field_key)
        if direct in PERMISSION_RANK:
            return direct
    return None


def add_product_size_image_permissions(apps, _schema_editor):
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
            if any(field_key in fields for field_key in SOURCE_FIELDS) and "sizeImage" not in fields:
                fields.append("sizeImage")
                changed = True
            items[domain] = fields
        if changed:
            config.items = items
            config.save(update_fields=["items", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        changed = False
        field_permissions = dict(group.field_permissions or {})
        if "sizeImage" not in field_permissions:
            permission = inherited_permission(field_permissions)
            if permission:
                field_permissions["sizeImage"] = permission
                changed = True

        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(domain_permissions, dict):
            next_domain_permissions = {}
            for domain, raw_source in domain_permissions.items():
                source = dict(raw_source) if isinstance(raw_source, dict) else {}
                if "sizeImage" not in source:
                    permission = inherited_permission(source)
                    if permission:
                        source["sizeImage"] = permission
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
        ("product_archive", "0065_product_size_and_net_weight"),
    ]

    operations = [
        migrations.RunPython(
            add_product_size_image_permissions,
            migrations.RunPython.noop,
        ),
    ]
