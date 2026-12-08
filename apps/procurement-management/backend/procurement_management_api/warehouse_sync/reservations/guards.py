from contextlib import contextmanager
from contextvars import ContextVar
from django.db.models import Exists, OuterRef
from ...shared.errors import require
from .models import WarehouseReservationCommand, WarehouseReservationHistory, ACTIVE

_command = ContextVar('procurement_reservation_command', default=None)
_source = ContextVar('procurement_reservation_bom_source', default=None)


def current_command():
    return _command.get()


def prepared_source():
    return _source.get()


@contextmanager
def with_source(source):
    token = _source.set(source)
    try:
        yield
    finally:
        _source.reset(token)


def require_idle(task_id):
    from ...tasks.models import ProcurementTask
    cutover = WarehouseReservationHistory.objects.filter(ledger_id=OuterRef('ledger_id'), cutover_key__isnull=False)
    active = WarehouseReservationCommand.objects.filter(task_id=task_id, status__in=ACTIVE)
    current = _command.get()
    if current:
        cutover = cutover.exclude(cutover_key=current)
        active = active.exclude(pk=current)
    changing, busy = ProcurementTask.objects.filter(pk=task_id).annotate(
        warehouse_cutover=Exists(cutover), warehouse_busy=Exists(active)
    ).values_list('warehouse_cutover', 'warehouse_busy').first() or (False, False)
    require(not changing, '该账套正在历史预留切换或恢复，计划变更已冻结，请先核对原切换命令', code='WAREHOUSE_CUTOVER_BUSY', status=409)
    require(not busy, '仓储预留正在处理或等待恢复，请先核对原命令结果；不能重复修改此任务',
        code='WAREHOUSE_RESERVATION_BUSY', status=409)


@contextmanager
def applying(key):
    token = _command.set(str(key))
    try:
        yield
    finally:
        _command.reset(token)
