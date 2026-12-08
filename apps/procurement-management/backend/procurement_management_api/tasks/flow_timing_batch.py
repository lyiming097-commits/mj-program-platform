"""Coalesce one task's timing events inside an atomic business command.

Audits and purchase-order plans remain immediate. Only the task progress
projection is delayed until all related writes have succeeded, before commit.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass
class PendingTiming:
    task_id: object
    entered: set = field(default_factory=set)
    requested: bool = False


_pending = ContextVar('procurement_task_timing_batch', default=None)


def defer_task_timing(task, entered):
    pending = _pending.get()
    if pending is None or pending.task_id != task.pk:
        return False
    pending.entered.update(entered)
    pending.requested = True
    return True


@contextmanager
def task_timing_batch(ctx, task):
    current = _pending.get()
    if current is not None and current.task_id == task.pk:
        yield
        return
    pending = PendingTiming(task.pk)
    token = _pending.set(pending)
    try:
        yield
    finally:
        _pending.reset(token)
    # An exception skips this flush; the caller's atomic command rolls back.
    if pending.requested:
        from .flow_timing import sync_task
        sync_task(ctx, task, entered=pending.entered)
