from decimal import Decimal

from django.db import migrations, models


PRODUCT_ORDER_TYPES = {"产品销售", "产品业务", "产品订单"}
OWN_PRODUCT_BRAND_KEYWORDS = ("迈杰", "优学", "定制")


def _classroom_count(solution, classroom_type):
    configs = solution.classroom_configs or {}
    config = configs.get(classroom_type or "未分组", {})
    raw_count = config.get("count", 1) if isinstance(config, dict) else config
    try:
        return max(int(raw_count or 1), 1)
    except (TypeError, ValueError):
        return 1


def _effective_brand(item):
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    is_custom_option_product = bool(snapshot.get("custom_option_product"))
    match_resolution = snapshot.get("manual_match_resolution")
    retained_fields = {
        str(field)
        for field in (
            match_resolution.get("retained_fields", [])
            if isinstance(match_resolution, dict)
            else []
        )
    }
    if item.product_id and not is_custom_option_product and "brand" not in retained_fields:
        return item.product.brand or snapshot.get("brand", "")
    return snapshot.get("brand", "")


def backfill_own_product_a1_total(apps, schema_editor):
    Opportunity = apps.get_model("maijie_mall_api", "Opportunity")
    Solution = apps.get_model("maijie_mall_api", "Solution")
    opportunities = []
    for opportunity in Opportunity.objects.filter(is_deleted=False).iterator():
        solution = Solution.objects.filter(
            opportunity_id=opportunity.id,
            is_deleted=False,
            review_status="approved",
            is_current=True,
        ).prefetch_related("items__product").order_by("-version_no", "-id").first()
        if not solution:
            continue
        total = Decimal("0")
        is_product_business = str(opportunity.order_type or "").strip() in PRODUCT_ORDER_TYPES
        for item in solution.items.all():
            brand = str(_effective_brand(item) or "").strip()
            if not any(keyword in brand for keyword in OWN_PRODUCT_BRAND_KEYWORDS):
                continue
            a1_unit = item.a1_unit_price
            if a1_unit is None:
                a1_unit = item.cost_price or Decimal("0")
            classroom_count = 1 if is_product_business else _classroom_count(solution, item.classroom_type)
            total += a1_unit * (item.quantity or Decimal("0")) * classroom_count
        opportunity.own_product_a1_total = total.quantize(Decimal("0.01"))
        opportunities.append(opportunity)
    if opportunities:
        Opportunity.objects.bulk_update(opportunities, ["own_product_a1_total"], batch_size=200)


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0055_alter_cartitem_quantity_alter_solutionitem_quantity"),
    ]

    operations = [
        migrations.AddField(
            model_name="opportunity",
            name="own_product_a1_total",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.RunPython(backfill_own_product_a1_total, migrations.RunPython.noop),
    ]
