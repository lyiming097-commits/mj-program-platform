from decimal import Decimal

from django.db import migrations, models


def backfill_quote_prices(apps, schema_editor):
    Product = apps.get_model("maijie_mall_api", "Product")
    Solution = apps.get_model("maijie_mall_api", "Solution")
    SolutionItem = apps.get_model("maijie_mall_api", "SolutionItem")

    Product.objects.all().update(
        a1_price=models.F("cost_price"),
        dealer_price=models.F("guide_price"),
    )
    for item in SolutionItem.objects.all().iterator():
        item.a1_unit_price = item.cost_price
        base_price = item.unit_price or Decimal("0")
        item.dealer_unit_price = base_price * (item.discount or Decimal("1"))
        item.bid_unit_price = item.dealer_unit_price
        item.bid_adjustment = Decimal("0")
        item.save(update_fields=[
            "a1_unit_price", "dealer_unit_price", "bid_unit_price", "bid_adjustment",
        ])

    for solution in Solution.objects.prefetch_related("items").iterator(chunk_size=200):
        configs = solution.classroom_configs or {}
        a1_total = Decimal("0")
        dealer_total = Decimal("0")
        bid_total = Decimal("0")
        for item in solution.items.all():
            config = configs.get(item.classroom_type or "未分组", {})
            raw_count = config.get("count", 1) if isinstance(config, dict) else config
            try:
                room_count = max(int(raw_count or 1), 1)
            except (TypeError, ValueError):
                room_count = 1
            multiplier = item.quantity * room_count
            a1_total += (item.a1_unit_price or Decimal("0")) * multiplier
            dealer_total += (item.dealer_unit_price or Decimal("0")) * multiplier
            bid_total += (item.bid_unit_price or Decimal("0")) * multiplier
        solution.a1_total = a1_total
        solution.dealer_total = dealer_total
        solution.bid_adjusted_total = bid_total
        solution.total_cost = a1_total
        solution.total_amount = dealer_total
        solution.save(update_fields=[
            "a1_total", "dealer_total", "bid_adjusted_total", "total_cost", "total_amount",
        ])


class Migration(migrations.Migration):
    dependencies = [("maijie_mall_api", "0017_correct_role_permissions")]

    operations = [
        migrations.AddField(
            model_name="product",
            name="a1_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="product",
            name="dealer_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="solution",
            name="a1_total",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name="solution",
            name="dealer_total",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name="solution",
            name="bid_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="solution",
            name="budget_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.AddField(
            model_name="solution",
            name="bid_adjusted_total",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.AddField(
            model_name="solutionitem",
            name="a1_unit_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="solutionitem",
            name="dealer_unit_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="solutionitem",
            name="bid_unit_price",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name="solutionitem",
            name="bid_adjustment",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14),
        ),
        migrations.RunPython(backfill_quote_prices, migrations.RunPython.noop),
    ]
