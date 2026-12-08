"""Historical rows for compatibility tests; new issue APIs never create them."""
from django.utils import timezone
from ..workshops.models import Workshop, WorkshopTask, ProductionAllocation


def historical_order(order, product, codes):
    ids = []
    for line in order.lines.all():
        previous = None
        for code in codes:
            workshop = Workshop.objects.get(ledger=order.ledger, code=code)
            from .process_fixtures import SAMPLES
            names = [name for shop, name in SAMPLES.values() if shop == code]
            task = WorkshopTask.objects.create(ledger=order.ledger, workshop=workshop,
                procurement_task=order.task, production_line=line, predecessor=previous,
                item_name=line.item_name, item_code=line.item_code, unit=line.unit, quantity=line.quantity,
                operations=names, operation_totals=['0']*len(names), required_date=order.required_date,
                issued_at=timezone.now(), sequence=WorkshopTask.objects.filter(workshop=workshop).count(), created_by_user_id='manager')
            ProductionAllocation.objects.create(ledger=order.ledger, workshop_task=task, task_product=product,
                quantity=line.quantity, created_by_user_id='manager')
            previous = task
            ids.append(str(task.pk))
    order.status, order.progress_authority = 'issued', 'local'
    order.save()
    return {'taskIds': ids}
