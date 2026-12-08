from ..access.permissions import visible_tasks
from ..shared.serializers import record
from .models import ProductionOrder


def visible_production(ctx):
    return ProductionOrder.objects.filter(task__in=visible_tasks(ctx))


def production_detail(order, ctx):
    return {**record(order), 'lines': [record(line) for line in order.lines.all()]}
