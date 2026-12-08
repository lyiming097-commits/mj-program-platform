"""Derive purchase target dates from linked tasks."""

def derive_target(order):
    if order.required_date or order.target_date_snapshot:
        return
    from ..tasks.models import ProcurementTask
    from django.db.models import Q
    tasks = ProcurementTask.objects.filter(
        Q(purchase_allocations__order=order) | Q(products__bom_runs__lines__dispositions__purchase_lines__order=order),
        procurement_target_date__isnull=False)
    entries = list(tasks.distinct().order_by("procurement_target_date", "id"))
    if entries:
        order.required_date = entries[0].procurement_target_date
        order.target_date_snapshot = {"source": "task", "targetDate": order.required_date.isoformat(),
                                      "sources": [{"taskId": str(task.pk), **task.target_date_snapshot} for task in entries]}
