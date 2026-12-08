from django.utils.dateparse import parse_datetime
from ..shared.services import find, touch
from ..shared.errors import require
from ..shared.serializers import wire
from .models import ProductionOrder


def import_production(ctx, data, revision):
    order = find(ProductionOrder, data["id"])
    order = ProductionOrder.objects.select_for_update(no_key=True).get(pk=order.pk)
    require(order.progress_authority != "local", "本地车间任务不接受外部生产快照覆盖", code="LOCAL_EXECUTION_AUTHORITY", status=409)
    previous = order.progress_snapshot.get("asOf")
    require(
        not previous or data["asOf"] >= parse_datetime(previous),
        "生产快照时间不能倒退",
        status=409,
    )
    lines = {str(x.pk): x for x in order.lines.all()}
    require(
        len(data["lines"]) == len(lines)
        and {str(x["lineId"]) for x in data["lines"]} == set(lines),
        "生产快照须完整覆盖该任务行",
    )
    for row in data["lines"]:
        line = lines[str(row["lineId"])]
        require(
            row["completedQuantity"] >= line.qualified_quantity,
            "生产完工数量不能低于已有仓库合格入库数量",
        )
        line.completed_quantity = row["completedQuantity"]
        touch(line, ctx)
    (
        order.status,
        order.workshop_id,
        order.progress_snapshot,
        order.external_revision,
    ) = data["status"], data["workshopId"], wire(data), revision
    touch(order, ctx)
    return order
