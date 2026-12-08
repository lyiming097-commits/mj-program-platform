from django.db import migrations


PRICE_FIELD_INHERITANCE = (
    ("priceInfo.salespersonFactor", "priceInfo.dealerFactor"),
    ("priceInfo.salespersonAuto", "priceInfo.dealerAuto"),
    ("priceInfo.salespersonApproved", "priceInfo.dealerApproved"),
)


def value_is_present(value):
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def insert_before(items, field, before_field):
    result = list(items)
    if field in result:
        return result
    try:
        index = result.index(before_field)
    except ValueError:
        return result
    result.insert(index, field)
    return result


def add_salesperson_price_tier(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    DomainConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    changed_products = []
    for product in Product.objects.all().only("id", "payload").iterator(chunk_size=500):
        payload = dict(product.payload or {})
        raw_price_info = payload.get("priceInfo")
        if not isinstance(raw_price_info, dict):
            continue
        price_info = dict(raw_price_info)
        changed = False
        a1_price = price_info.get("a1Approved")
        if value_is_present(a1_price):
            if not value_is_present(price_info.get("salespersonFactor")):
                price_info["salespersonFactor"] = 1
                changed = True
            if not value_is_present(price_info.get("salespersonApproved")):
                price_info["salespersonApproved"] = a1_price
                changed = True
        if "salespersonAuto" in price_info:
            price_info.pop("salespersonAuto", None)
            changed = True
        if changed:
            payload["priceInfo"] = price_info
            product.payload = payload
            changed_products.append(product)
    if changed_products:
        Product.objects.bulk_update(changed_products, ["payload"], batch_size=500)

    for config in DomainConfig.objects.all().iterator():
        if not isinstance(config.items, dict):
            continue
        items = dict(config.items)
        changed = False
        for domain, raw_fields in list(items.items()):
            if isinstance(raw_fields, list):
                fields = list(raw_fields)
                for field, source_field in PRICE_FIELD_INHERITANCE:
                    next_fields = insert_before(fields, field, source_field)
                    changed = changed or next_fields != fields
                    fields = next_fields
                items[domain] = fields
            elif isinstance(raw_fields, dict):
                fields = dict(raw_fields)
                for field, source_field in PRICE_FIELD_INHERITANCE:
                    if field not in fields and source_field in fields:
                        fields[field] = fields[source_field]
                        changed = True
                items[domain] = fields
        if changed:
            config.items = items
            config.save(update_fields=["items", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        changed = False
        permissions = dict(group.field_permissions or {})
        for field, source_field in PRICE_FIELD_INHERITANCE:
            if field not in permissions:
                permissions[field] = permissions.get(source_field, "hidden")
                changed = True

        payload = dict(group.payload or {})
        raw_domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(raw_domain_permissions, dict):
            domain_permissions = dict(raw_domain_permissions)
            for domain, raw_permissions in list(domain_permissions.items()):
                if not isinstance(raw_permissions, dict):
                    continue
                next_permissions = dict(raw_permissions)
                for field, source_field in PRICE_FIELD_INHERITANCE:
                    if field not in next_permissions:
                        next_permissions[field] = next_permissions.get(source_field, "hidden")
                        changed = True
                domain_permissions[domain] = next_permissions
            payload["domainFieldPermissions"] = domain_permissions

        if changed:
            group.field_permissions = permissions
            group.payload = payload
            group.save(update_fields=["field_permissions", "payload", "updated_at"])


def remove_salesperson_price_tier(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    DomainConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")
    field_keys = {field for field, _source_field in PRICE_FIELD_INHERITANCE}
    payload_keys = {field.split(".", 1)[1] for field in field_keys}

    changed_products = []
    for product in Product.objects.all().only("id", "payload").iterator(chunk_size=500):
        payload = dict(product.payload or {})
        raw_price_info = payload.get("priceInfo")
        if not isinstance(raw_price_info, dict):
            continue
        price_info = dict(raw_price_info)
        if not any(key in price_info for key in payload_keys):
            continue
        for key in payload_keys:
            price_info.pop(key, None)
        payload["priceInfo"] = price_info
        product.payload = payload
        changed_products.append(product)
    if changed_products:
        Product.objects.bulk_update(changed_products, ["payload"], batch_size=500)

    for config in DomainConfig.objects.all().iterator():
        if not isinstance(config.items, dict):
            continue
        items = dict(config.items)
        changed = False
        for domain, raw_fields in list(items.items()):
            if isinstance(raw_fields, list):
                fields = [field for field in raw_fields if field not in field_keys]
            elif isinstance(raw_fields, dict):
                fields = {key: value for key, value in raw_fields.items() if key not in field_keys}
            else:
                continue
            changed = changed or fields != raw_fields
            items[domain] = fields
        if changed:
            config.items = items
            config.save(update_fields=["items", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        permissions = dict(group.field_permissions or {})
        next_permissions = {key: value for key, value in permissions.items() if key not in field_keys}
        payload = dict(group.payload or {})
        raw_domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(raw_domain_permissions, dict):
            payload["domainFieldPermissions"] = {
                domain: (
                    {key: value for key, value in source.items() if key not in field_keys}
                    if isinstance(source, dict)
                    else source
                )
                for domain, source in raw_domain_permissions.items()
            }
        if next_permissions != permissions or payload != (group.payload or {}):
            group.field_permissions = next_permissions
            group.payload = payload
            group.save(update_fields=["field_permissions", "payload", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0056_commodity_representative_product"),
    ]

    operations = [
        migrations.RunPython(add_salesperson_price_tier, remove_salesperson_price_tier),
    ]
