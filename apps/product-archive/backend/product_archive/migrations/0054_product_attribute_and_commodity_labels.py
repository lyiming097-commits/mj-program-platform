from django.db import migrations, models


PRODUCT_ATTRIBUTE_NORMAL = "普通产品"
PRODUCT_ATTRIBUTE_VALUES = {
    PRODUCT_ATTRIBUTE_NORMAL,
    "推荐产品",
    "流量产品",
    "明细产品",
}
COMMODITY_ATTRIBUTE_NORMAL = "普通商品"
COMMODITY_ATTRIBUTE_RENAMES = {
    "普通产品": "普通商品",
    "推荐产品": "推荐商品",
    "流量产品": "流量商品",
    "明星产品": "明星商品",
}
COMMODITY_ATTRIBUTE_REVERSE_RENAMES = {
    value: key for key, value in COMMODITY_ATTRIBUTE_RENAMES.items()
}
PERMISSION_VALUES = {"hidden", "readonly", "edit"}
PERMISSION_RANK = {"hidden": 0, "readonly": 1, "edit": 2}
INHERIT_PERMISSION_FIELDS = ("name", "shortName", "brand", "lifecycle")
PRODUCT_ATTRIBUTE_FIELD = "productAttribute"


def text(value):
    return str(value or "").strip()


def inherited_permission(source, fallback="hidden"):
    source = source if isinstance(source, dict) else {}
    values = [source.get(key) for key in INHERIT_PERMISSION_FIELDS]
    values = [value for value in values if value in PERMISSION_VALUES]
    if not values:
        return fallback if fallback in PERMISSION_VALUES else "hidden"
    return max(values, key=lambda value: PERMISSION_RANK[value])


def add_product_attribute_permissions(config, permission_groups):
    if config is not None and isinstance(config.items, dict):
        next_items = {}
        changed = False
        for domain, raw_fields in config.items.items():
            if isinstance(raw_fields, list):
                fields = list(raw_fields)
                if (
                    PRODUCT_ATTRIBUTE_FIELD not in fields
                    and any(field in fields for field in INHERIT_PERMISSION_FIELDS)
                ):
                    fields.append(PRODUCT_ATTRIBUTE_FIELD)
                    changed = True
                next_items[domain] = fields
            elif isinstance(raw_fields, dict):
                fields = dict(raw_fields)
                if PRODUCT_ATTRIBUTE_FIELD not in fields:
                    enabled = any(
                        bool(fields.get(field))
                        for field in INHERIT_PERMISSION_FIELDS
                    )
                    fields[PRODUCT_ATTRIBUTE_FIELD] = enabled
                    changed = True
                next_items[domain] = fields
            else:
                next_items[domain] = raw_fields
        if changed:
            config.items = next_items
            config.save(update_fields=["items", "updated_at"])

    for group in permission_groups:
        changed = False
        field_permissions = dict(group.field_permissions or {})
        if PRODUCT_ATTRIBUTE_FIELD not in field_permissions:
            field_permissions[PRODUCT_ATTRIBUTE_FIELD] = inherited_permission(field_permissions)
            changed = True

        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(domain_permissions, dict):
            next_domain_permissions = {}
            for domain, raw_source in domain_permissions.items():
                source = dict(raw_source) if isinstance(raw_source, dict) else {}
                if PRODUCT_ATTRIBUTE_FIELD not in source:
                    source[PRODUCT_ATTRIBUTE_FIELD] = inherited_permission(
                        source,
                        field_permissions.get(PRODUCT_ATTRIBUTE_FIELD, "hidden"),
                    )
                    changed = True
                next_domain_permissions[domain] = source
            if next_domain_permissions != domain_permissions:
                payload["domainFieldPermissions"] = next_domain_permissions
                changed = True

        if text(group.name) == "系统管理员":
            if field_permissions.get(PRODUCT_ATTRIBUTE_FIELD) != "edit":
                field_permissions[PRODUCT_ATTRIBUTE_FIELD] = "edit"
                changed = True
            if isinstance(payload.get("domainFieldPermissions"), dict):
                next_domain_permissions = {
                    domain: {
                        **(source if isinstance(source, dict) else {}),
                        PRODUCT_ATTRIBUTE_FIELD: "edit",
                    }
                    for domain, source in payload["domainFieldPermissions"].items()
                }
                if next_domain_permissions != payload["domainFieldPermissions"]:
                    payload["domainFieldPermissions"] = next_domain_permissions
                    changed = True

        if changed:
            group.field_permissions = field_permissions
            group.payload = payload
            group.save(update_fields=["field_permissions", "payload", "updated_at"])


def forwards(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    Commodity = apps.get_model("product_archive", "ProductArchiveCommodity")
    DomainFieldConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    for product in Product.objects.all().iterator():
        payload = dict(product.payload) if isinstance(product.payload, dict) else {}
        value = text(payload.get(PRODUCT_ATTRIBUTE_FIELD))
        if value not in PRODUCT_ATTRIBUTE_VALUES:
            value = PRODUCT_ATTRIBUTE_NORMAL
        if product.product_attribute != value or payload.get(PRODUCT_ATTRIBUTE_FIELD) != value:
            product.product_attribute = value
            payload[PRODUCT_ATTRIBUTE_FIELD] = value
            product.payload = payload
            product.save(update_fields=["product_attribute", "payload", "updated_at"])

    for commodity in Commodity.objects.all().iterator():
        value = COMMODITY_ATTRIBUTE_RENAMES.get(
            text(commodity.commodity_attribute),
            COMMODITY_ATTRIBUTE_NORMAL,
        )
        if commodity.commodity_attribute != value:
            commodity.commodity_attribute = value
            commodity.save(update_fields=["commodity_attribute", "updated_at"])

    add_product_attribute_permissions(
        DomainFieldConfig.objects.filter(key="default").first(),
        PermissionGroup.objects.all().iterator(),
    )


def backwards(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    Commodity = apps.get_model("product_archive", "ProductArchiveCommodity")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")

    for product in Product.objects.all().iterator():
        payload = dict(product.payload) if isinstance(product.payload, dict) else {}
        if PRODUCT_ATTRIBUTE_FIELD in payload:
            payload.pop(PRODUCT_ATTRIBUTE_FIELD, None)
            product.payload = payload
            product.save(update_fields=["payload", "updated_at"])

    for commodity in Commodity.objects.all().iterator():
        value = COMMODITY_ATTRIBUTE_REVERSE_RENAMES.get(
            text(commodity.commodity_attribute),
            "普通产品",
        )
        if commodity.commodity_attribute != value:
            commodity.commodity_attribute = value
            commodity.save(update_fields=["commodity_attribute", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        field_permissions = dict(group.field_permissions or {})
        field_permissions.pop(PRODUCT_ATTRIBUTE_FIELD, None)
        payload = dict(group.payload or {})
        domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(domain_permissions, dict):
            payload["domainFieldPermissions"] = {
                domain: {
                    key: value
                    for key, value in (source.items() if isinstance(source, dict) else [])
                    if key != PRODUCT_ATTRIBUTE_FIELD
                }
                for domain, source in domain_permissions.items()
            }
        group.field_permissions = field_permissions
        group.payload = payload
        group.save(update_fields=["field_permissions", "payload", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0053_commodity_attribute"),
    ]

    operations = [
        migrations.AddField(
            model_name="productarchiveproduct",
            name="product_attribute",
            field=models.CharField(
                choices=[
                    ("普通产品", "普通产品"),
                    ("推荐产品", "推荐产品"),
                    ("流量产品", "流量产品"),
                    ("明细产品", "明细产品"),
                ],
                db_index=True,
                default="普通产品",
                max_length=16,
            ),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name="productarchivecommodity",
            name="commodity_attribute",
            field=models.CharField(
                choices=[
                    ("普通商品", "普通商品"),
                    ("推荐商品", "推荐商品"),
                    ("流量商品", "流量商品"),
                    ("明星商品", "明星商品"),
                ],
                db_index=True,
                default="普通商品",
                max_length=16,
            ),
        ),
    ]
