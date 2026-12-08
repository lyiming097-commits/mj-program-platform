"""Keep demand-only handoffs owned by production after restoring local execution."""
from ..shared.errors import require
from .models import ProductionReleaseIntent

MESSAGE = '该需求已下发至独立生产端，采购仅查看，不可重复下达或登记完工'


def require_local_target(product, split_key=''):
    require(not ProductionReleaseIntent.objects.filter(
        product=product, split_key=split_key, config__has_key='demandDispatch').exists(),
        MESSAGE, code='EXTERNAL_EXECUTION_READ_ONLY', status=409)


def require_local_order(order):
    require(not order.progress_snapshot.get('demandDeliveryId'),
        MESSAGE, code='EXTERNAL_EXECUTION_READ_ONLY', status=409)
    if order.disposition_id:
        run = order.disposition.bom_run_line.run
        require_local_target(run.task_product, run.split_key)
