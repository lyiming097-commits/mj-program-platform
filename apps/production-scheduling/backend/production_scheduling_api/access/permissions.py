from ..shared.errors import require
from ..tasks.models import ProductionSource


def visible_tasks(ctx):
    ctx.require_business()
    return ProductionSource.objects.filter(ledger__enabled=True)


def require_task_writer(ctx, task):
    ctx.require_business()
    require(visible_tasks(ctx).filter(pk=task.pk).exists(), '来源不存在或工作区不可用', status=404)
