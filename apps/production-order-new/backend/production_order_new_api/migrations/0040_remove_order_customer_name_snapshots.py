from django.db import migrations


CUSTOMER_NAME_KEYS = {
    "name",
    "shortName",
    "customerName",
    "customerShortName",
}
OPPORTUNITY_CUSTOMER_NAME_KEYS = {
    "customerName",
    "customerShortName",
    "customerFullName",
    "dealerName",
    "dealerShortName",
    "dealerFullName",
    "dealerCustomerName",
    "dealerCustomerShortName",
    "dealerCustomerFullName",
}


def _without_keys(value, keys):
    result = dict(value) if isinstance(value, dict) else {}
    for key in keys:
        result.pop(key, None)
    return result


def _customer_snapshot(value):
    result = _without_keys(value, CUSTOMER_NAME_KEYS)
    if isinstance(result.get("businessInfo"), dict):
        result["businessInfo"] = _without_keys(
            result["businessInfo"],
            CUSTOMER_NAME_KEYS,
        )
    return result


def _opportunity_snapshot(value):
    result = _without_keys(value, OPPORTUNITY_CUSTOMER_NAME_KEYS)
    for key in ("customerBusinessInfo", "dealerCustomerBusinessInfo"):
        if isinstance(result.get(key), dict):
            result[key] = _without_keys(result[key], CUSTOMER_NAME_KEYS)
    return result


def remove_order_customer_name_snapshots(apps, schema_editor):
    Order = apps.get_model("production_order_new_api", "SalesOrderRecord")
    for order in Order.objects.only(
        "id",
        "crm_customer_snapshot",
        "crm_opportunity_snapshot",
    ).iterator(chunk_size=500):
        customer = _customer_snapshot(order.crm_customer_snapshot)
        opportunity = _opportunity_snapshot(order.crm_opportunity_snapshot)
        updates = {}
        if customer != order.crm_customer_snapshot:
            updates["crm_customer_snapshot"] = customer
        if opportunity != order.crm_opportunity_snapshot:
            updates["crm_opportunity_snapshot"] = opportunity
        if updates:
            Order.objects.filter(pk=order.pk).update(**updates)


class Migration(migrations.Migration):
    dependencies = [
        ("production_order_new_api", "0039_salesorderrecord_archive"),
    ]

    operations = [
        migrations.RunPython(
            remove_order_customer_name_snapshots,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
