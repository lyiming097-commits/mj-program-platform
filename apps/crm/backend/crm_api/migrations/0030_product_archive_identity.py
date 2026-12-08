from __future__ import annotations

from django.db import migrations, models


LEGACY_PRODUCT_KEYS = {
    "sourceProductId": "productId",
    "source_product_id": "productId",
    "archiveProductId": "productId",
    "archive_product_id": "productId",
    "sourceProductCode": "kingdeeCode",
    "source_product_code": "kingdeeCode",
    "kingdee": "kingdeeCode",
}


def _product_id(value):
    """Normalize the old negative catalog sentinel to the archive PK."""
    if value in (None, "") or isinstance(value, bool):
        return value
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return value
    return abs(parsed) if parsed else parsed


def _rewrite_payload(value, *, parent_key=""):
    if isinstance(value, list):
        return [_rewrite_payload(item, parent_key=parent_key) for item in value]
    if not isinstance(value, dict):
        if parent_key == "productId":
            return _product_id(value)
        return value

    result = {}
    for raw_key, child in value.items():
        key = LEGACY_PRODUCT_KEYS.get(str(raw_key), str(raw_key))
        if key in result and str(raw_key) != key:
            # A payload containing both spellings already has a canonical
            # value. Do not let the legacy alias overwrite it.
            continue
        result[key] = _rewrite_payload(child, parent_key=key)
    return result


def normalize_product_identity(apps, schema_editor):
    Product = apps.get_model("crm_api", "CrmOpportunityProduct")

    # The old product archive contract used negative IDs to distinguish rows
    # from the archive. They now point directly at the archive database PK.
    rows = list(Product.objects.order_by("opportunity_id", "item_id"))
    seen = set()
    updates = []
    for row in rows:
        normalized = _product_id(row.product_archive_id)
        if not isinstance(normalized, int) or normalized <= 0:
            raise RuntimeError(
                f"CRM 产品 {row.item_id} 的产品档案主键无效：{row.product_archive_id}"
            )
        key = (row.opportunity_id, normalized)
        if key in seen:
            raise RuntimeError(
                f"CRM 项目 {row.opportunity_id} 存在重复产品档案主键：{normalized}"
            )
        seen.add(key)
        if normalized != row.product_archive_id:
            row.product_archive_id = normalized
            updates.append(row)
    if updates:
        Product.objects.bulk_update(updates, ["product_archive_id"])

    for model_name, field_name in (
        ("CrmOpportunity", "contract_details"),
        ("CrmContract", "details"),
    ):
        Model = apps.get_model("crm_api", model_name)
        for row in Model.objects.all().only("pk", field_name).iterator(chunk_size=200):
            original = getattr(row, field_name)
            rewritten = _rewrite_payload(original)
            if rewritten != original:
                setattr(row, field_name, rewritten)
                row.save(update_fields=[field_name])


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0029_crmcustomer_business_information"),
    ]

    operations = [
        migrations.RenameField(
            model_name="crmopportunityproduct",
            old_name="source_product_id",
            new_name="product_archive_id",
        ),
        migrations.RenameField(
            model_name="crmopportunityproduct",
            old_name="product_kingdee",
            new_name="product_kingdee_code",
        ),
        migrations.RemoveConstraint(
            model_name="crmopportunityproduct",
            name="uniq_crm_opp_product_source",
        ),
        migrations.AddConstraint(
            model_name="crmopportunityproduct",
            constraint=models.UniqueConstraint(
                fields=("opportunity", "product_archive_id"),
                name="uniq_crm_opp_product_archive",
            ),
        ),
        migrations.RunPython(normalize_product_identity, migrations.RunPython.noop),
    ]
