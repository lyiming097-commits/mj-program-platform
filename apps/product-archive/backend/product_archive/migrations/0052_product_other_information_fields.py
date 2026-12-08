from django.db import migrations


OTHER_INFO_FIELDS = (
    "hasDebuggingFee",
    "debuggingFee",
    "hasInstallationFee",
    "installationFee",
)
PRICE_PERMISSION_FIELDS = (
    "priceInfo.bomPrice",
    "priceInfo.a0Factor",
    "priceInfo.a1Factor",
    "priceInfo.dealerFactor",
    "priceInfo.marketFactor",
    "priceInfo.a0Approved",
    "priceInfo.a1Approved",
    "priceInfo.dealerApproved",
    "priceInfo.marketApproved",
    "priceInfo.bomLink",
    "priceInfo.costDescription",
)
PERMISSION_RANK = {"hidden": 0, "readonly": 1, "edit": 2}


def inherited_price_permission(source):
    source = source if isinstance(source, dict) else {}
    values = [
        source.get(key)
        for key in PRICE_PERMISSION_FIELDS
        if source.get(key) in PERMISSION_RANK
    ]
    if not values:
        return "hidden"
    return max(values, key=lambda value: PERMISSION_RANK[value])


def add_product_other_information_fields(apps, schema_editor):
    DomainFieldConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    config = DomainFieldConfig.objects.filter(key="default").first()
    if config is not None and isinstance(config.items, dict):
        items = {}
        changed = False
        for domain, raw_fields in config.items.items():
            fields = list(raw_fields) if isinstance(raw_fields, list) else []
            if any(field in fields for field in PRICE_PERMISSION_FIELDS):
                for field in OTHER_INFO_FIELDS:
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
        permission = inherited_price_permission(field_permissions)
        for field in OTHER_INFO_FIELDS:
            if field not in field_permissions:
                field_permissions[field] = permission
                changed = True

        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(domain_permissions, dict):
            next_domain_permissions = {}
            for domain, raw_source in domain_permissions.items():
                source = dict(raw_source) if isinstance(raw_source, dict) else {}
                domain_permission = inherited_price_permission(source)
                for field in OTHER_INFO_FIELDS:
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
        ("product_archive", "0051_unify_bom_permissions"),
    ]

    operations = [
        migrations.RunPython(
            add_product_other_information_fields,
            migrations.RunPython.noop,
        ),
    ]
