"""Shared source scope for assembly compilation and workshop order entries."""
from django.db.models import Q

from ..access.permissions import visible_tasks
from ..tasks.models import TaskProduct


def readable_sheets(ctx):
    from ..access.reserve_scope import linked_records
    from .models import AssemblySheet
    return linked_records(ctx, AssemblySheet.objects.filter(task__in=visible_tasks(ctx)),
                          task_path='task_id', product_path='lines__target__task_product')


def eligible_products(ctx, *, ledger_id=None, task_id=None):
    from ..access.reserve_scope import products
    query = TaskProduct.objects.filter(
        execution_mode="product_flow", task__in=visible_tasks(ctx), task__received_at__isnull=False,
        task__status__in=['received', 'running', 'partially_received'])
    if ledger_id:
        query = query.filter(ledger_id=ledger_id)
    if task_id:
        query = query.filter(task_id=task_id)
    return products(ctx, query).filter(Q(taskassignment__received_at__isnull=False) |
        (Q(taskassignment__isnull=True) & ~Q(task__status='partially_received'))).distinct()
