from ..access.permissions import visible_tasks
from ..shared.serializers import record
from .models import ProductionOrder


def visible_production(ctx):
    from ..access.reserve_scope import linked_records
    rows = ProductionOrder.objects.filter(task__in=visible_tasks(ctx))
    return linked_records(ctx, rows, task_path="task_id", product_path="disposition__bom_run_line__run__task_product")


def production_detail(obj, ctx):
    result = record(obj)
    from ..workshops.arrival_refresh import read_many
    lines=list(obj.lines.all())
    arrivals=read_many([line.pk for line in lines])
    result["lines"] = [{**record(x), **arrivals.get(str(x.pk), {})} for x in lines]
    result['executionOwner']='production-scheduling'
    return result
