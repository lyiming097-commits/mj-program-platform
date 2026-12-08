from django.db import migrations


def backfill_contract_products(apps, schema_editor):
    contract_model = apps.get_model("crm_api", "CrmContract")
    product_model = apps.get_model("crm_api", "CrmOpportunityProduct")
    for contract in contract_model.objects.filter(deleted_at__isnull=True).iterator(chunk_size=200):
        details = contract.details if isinstance(contract.details, dict) else {}
        if isinstance(details.get("productLines"), list) and details.get("productLines"):
            continue
        product_lines = []
        products = product_model.objects.filter(opportunity_id=contract.opportunity_id).order_by("sort_order", "item_id")
        for product in products:
            product_lines.append({
                "id": product.item_id,
                "sourceProductId": product.source_product_id,
                "productName": product.product_label,
                "productCode": product.product_kingdee,
                "specModel": product.product_model,
                "brandModel": product.product_brand,
                "unit": product.quantity_unit,
                "salePrice": float(product.unit_price or 0),
                "quantity": product.quantity,
                "remark": "",
            })
        if product_lines:
            details["productLines"] = product_lines
            contract.details = details
            contract.save(update_fields=["details", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [
        ("crm_api", "0026_crm_contracts"),
    ]

    operations = [
        migrations.RunPython(backfill_contract_products, migrations.RunPython.noop),
    ]
