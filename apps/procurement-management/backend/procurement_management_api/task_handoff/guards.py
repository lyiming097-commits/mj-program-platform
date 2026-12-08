from ..shared.errors import require
from .models import ProductionSheetFreeze


def require_run_editable(run):
    require(not ProductionSheetFreeze.objects.filter(runs=run,dispatches__status__in=('pending','received','withdrawing')).exists(),
            '生产任务单已下发并冻结来源，请先撤回全部关联明细',code='PRODUCTION_SOURCE_FROZEN',status=409)


def require_product_editable(product):
    require(not ProductionSheetFreeze.objects.filter(runs__task_product=product,dispatches__status__in=('pending','received','withdrawing')).exists(),
            '生产任务单已下发并冻结产品来源，请先撤回全部关联明细',code='PRODUCTION_SOURCE_FROZEN',status=409)
