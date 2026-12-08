"""Shared source scope for assembly compilation and workshop order entries."""
from django.db.models import Q

from ..access.permissions import visible_tasks
from ..tasks.models import SourceProduct


def eligible_products(ctx, *, ledger_id=None, task_id=None):
    query = SourceProduct.objects.filter(
        execution_mode="product_flow", task__in=visible_tasks(ctx), task__received_at__isnull=False,
        task__status__in=['received', 'running', 'partially_received'])
    if ledger_id:
        query = query.filter(ledger_id=ledger_id)
    if task_id:
        query = query.filter(task_id=task_id)
    return query.distinct()
