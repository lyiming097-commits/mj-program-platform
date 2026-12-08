from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP

from django.db import migrations


REMOVED_APPROVED_KEYS = {
    "a0Approved",
    "salespersonApproved",
    "dealerApproved",
    "marketApproved",
}
REMOVED_FIELD_KEYS = {f"priceInfo.{key}" for key in REMOVED_APPROVED_KEYS}
AUTOMATIC_KEYS = {
    "a0Auto",
    "a1Auto",
    "salespersonAuto",
    "dealerAuto",
    "budgetAuto",
    "marketAuto",
}
BUDGET_FIELD_INHERITANCE = (
    ("priceInfo.budgetFactor", "priceInfo.marketFactor"),
    ("priceInfo.budgetAuto", "priceInfo.marketAuto"),
)


def _present(value):
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def _decimal(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value).strip().replace(",", ""))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() else None


def _round_automatic(value):
    if value < Decimal("10"):
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if value < Decimal("100"):
        step = Decimal("1")
    elif value < Decimal("1000"):
        step = Decimal("10")
    elif value < Decimal("10000"):
        step = Decimal("100")
    else:
        step = Decimal("1000")
    return (value / step).to_integral_value(rounding=ROUND_CEILING) * step


def _json_number(value):
    return int(value) if value == value.to_integral_value() else float(value)


def _migration_a1_auto(price_info):
    bom_price = _decimal(price_info.get("bomPrice"))
    a0_factor = _decimal(price_info.get("a0Factor"))
    a1_factor = _decimal(price_info.get("a1Factor"))
    if bom_price is None or a0_factor in {None, Decimal("0")}:
        return None
    a0_auto = _round_automatic(bom_price / a0_factor)
    if a1_factor in {None, Decimal("0")}:
        return None
    return _json_number(_round_automatic(a0_auto / a1_factor))


def _clean_field_list(raw_fields):
    fields = [field for field in raw_fields if field not in REMOVED_FIELD_KEYS]
    for field, source_field in BUDGET_FIELD_INHERITANCE:
        if field in fields or source_field not in fields:
            continue
        fields.insert(fields.index(source_field), field)
    return fields


def _clean_permission_map(raw_permissions):
    permissions = {
        key: value
        for key, value in raw_permissions.items()
        if key not in REMOVED_FIELD_KEYS
    }
    for field, source_field in BUDGET_FIELD_INHERITANCE:
        if field not in permissions and source_field in permissions:
            permissions[field] = permissions[source_field]
    if permissions.get("priceInfo.budgetAuto") == "edit":
        permissions["priceInfo.budgetAuto"] = "readonly"
    return permissions


def migrate_single_approved_price_and_budget_tier(apps, schema_editor):
    Product = apps.get_model("product_archive", "ProductArchiveProduct")
    DomainConfig = apps.get_model("product_archive", "ProductArchiveDomainFieldConfig")
    FieldDefinition = apps.get_model("product_archive", "ProductArchiveFieldDefinition")
    PermissionGroup = apps.get_model("product_archive", "ProductArchiveFieldPermissionGroup")
    PricePreference = apps.get_model("product_archive", "ProductArchivePriceReviewPreference")

    changed_products = []
    for product in Product.objects.all().only("id", "payload").iterator(chunk_size=500):
        payload = dict(product.payload or {})
        raw_price_info = payload.get("priceInfo")
        price_info = dict(raw_price_info) if isinstance(raw_price_info, dict) else {}

        if not _present(price_info.get("a1Approved")):
            a1_auto = _migration_a1_auto(price_info)
            if a1_auto is not None:
                price_info["a1Approved"] = a1_auto
        if not _present(price_info.get("budgetFactor")):
            price_info["budgetFactor"] = 1

        for key in REMOVED_APPROVED_KEYS | AUTOMATIC_KEYS:
            price_info.pop(key, None)

        if price_info != raw_price_info:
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
                next_fields = _clean_field_list(raw_fields)
            elif isinstance(raw_fields, dict):
                next_fields = _clean_permission_map(raw_fields)
            else:
                continue
            changed = changed or next_fields != raw_fields
            items[domain] = next_fields
        if changed:
            config.items = items
            config.save(update_fields=["items", "updated_at"])

    for group in PermissionGroup.objects.all().iterator():
        field_permissions = _clean_permission_map(dict(group.field_permissions or {}))
        payload = dict(group.payload or {})
        raw_domain_permissions = payload.get("domainFieldPermissions")
        if isinstance(raw_domain_permissions, dict):
            payload["domainFieldPermissions"] = {
                domain: _clean_permission_map(dict(raw_permissions))
                if isinstance(raw_permissions, dict)
                else raw_permissions
                for domain, raw_permissions in raw_domain_permissions.items()
            }
        if field_permissions != (group.field_permissions or {}) or payload != (group.payload or {}):
            group.field_permissions = field_permissions
            group.payload = payload
            group.save(update_fields=["field_permissions", "payload", "updated_at"])

    for preference in PricePreference.objects.all().iterator():
        hidden_fields = preference.hidden_fields if isinstance(preference.hidden_fields, list) else []
        cleaned = [field for field in hidden_fields if field not in REMOVED_FIELD_KEYS]
        if cleaned != hidden_fields:
            preference.hidden_fields = cleaned
            preference.save(update_fields=["hidden_fields", "updated_at"])

    FieldDefinition.objects.filter(key__in=REMOVED_FIELD_KEYS).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("product_archive", "0058_price_review_preferences"),
    ]

    operations = [
        migrations.RunPython(
            migrate_single_approved_price_and_budget_tier,
            migrations.RunPython.noop,
        ),
    ]
