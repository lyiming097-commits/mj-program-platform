from decimal import Decimal

from django.db import migrations


def classroom_count(configs, classroom_type):
    config = (configs or {}).get(classroom_type or "未分组", {})
    raw_count = config.get("count", 1) if isinstance(config, dict) else config
    try:
        return max(int(raw_count or 1), 1)
    except (TypeError, ValueError):
        return 1


def recalculate_solution_totals(apps, _schema_editor):
    Solution = apps.get_model("maijie_mall_api", "Solution")
    for solution in Solution.objects.prefetch_related("items").iterator(chunk_size=100):
        total_amount = Decimal("0")
        total_cost = Decimal("0")
        for item in solution.items.all():
            count = classroom_count(solution.classroom_configs, item.classroom_type)
            subtotal = (
                (item.unit_price or Decimal("0"))
                * item.quantity
                * (item.discount or Decimal("1"))
            )
            total_amount += subtotal * count
            total_cost += (item.cost_price or Decimal("0")) * item.quantity * count
        solution.total_amount = total_amount * (solution.discount or Decimal("1"))
        solution.total_cost = total_cost
        solution.save(update_fields=["total_amount", "total_cost"])


class Migration(migrations.Migration):
    dependencies = [
        ("maijie_mall_api", "0014_opportunity_crm_status"),
    ]

    operations = [
        migrations.RunPython(recalculate_solution_totals, migrations.RunPython.noop),
    ]
