from decimal import Decimal

from django.db import migrations, models


def _classroom_count(solution, classroom_type):
    configs = solution.classroom_configs or {}
    config = configs.get(classroom_type or "未分组", {})
    raw_count = config.get("count", 1) if isinstance(config, dict) else config
    try:
        return max(int(raw_count or 1), 1)
    except (TypeError, ValueError):
        return 1


def backfill_solution_amount(apps, schema_editor):
    Opportunity = apps.get_model("maijie_mall_api", "Opportunity")
    Solution = apps.get_model("maijie_mall_api", "Solution")
    opportunities = []
    for opportunity in Opportunity.objects.filter(is_deleted=False).iterator():
        solution = Solution.objects.filter(
            opportunity_id=opportunity.id,
            is_deleted=False,
            review_status="approved",
            is_current=True,
        ).prefetch_related("items").first()
        if not solution:
            continue
        total = Decimal("0")
        for item in solution.items.all():
            actual = item.actual_factory_unit_price or item.dealer_unit_price or item.unit_price or Decimal("0")
            total += actual * (item.quantity or 0) * _classroom_count(solution, item.classroom_type)
        opportunity.solution_amount = total.quantize(Decimal("0.01"))
        opportunities.append(opportunity)
    if opportunities:
        Opportunity.objects.bulk_update(opportunities, ["solution_amount"], batch_size=200)


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0030_mark_legacy_local_categories"),
    ]

    operations = [
        migrations.AddField(
            model_name="opportunity",
            name="solution_amount",
            field=models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True),
        ),
        migrations.RunPython(backfill_solution_amount, migrations.RunPython.noop),
    ]
