"""Historical rows for compatibility tests; new issue APIs never create them."""
from django.utils import timezone
from ..workshops.models import Workshop, WorkshopTask, ProductionAllocation


def historical_references(ledger):
    """Isolated historical fixtures, never a production initialization API."""
    from ..workshops.models import WorkshopOperation, WorkshopResource
    names = {'sheet': ('钣金车间', ['下料', '折弯', '五金', '焊接', '抛光', '喷塑']),
             'wood': ('木工车间', ['木作']), 'assembly': ('装配车间', ['装配'])}
    for code, (name, operations) in names.items():
        workshop, created = Workshop.objects.get_or_create(ledger=ledger, code=code,
            defaults={'name': name, 'created_by_user_id': 'manager'})
        if not created:
            continue
        for position, operation in enumerate(operations):
            WorkshopOperation.objects.create(ledger=ledger, workshop=workshop, position=position,
                name=operation, created_by_user_id='manager')
        if code == 'assembly':
            for index in range(1, 4):
                WorkshopResource.objects.create(ledger=ledger, workshop=workshop, name=f'装配{index}组',
                    staff=3, enabled=False, created_by_user_id='manager')


def historical_order(order, product, codes):
    ids = []
    for line in order.lines.all():
        previous = None
        for code in codes:
            workshop = Workshop.objects.get(ledger=order.ledger, code=code)
            names = list(workshop.operations.order_by('position').values_list('name', flat=True))
            task = WorkshopTask.objects.create(ledger=order.ledger, workshop=workshop,
                procurement_task=order.task, production_line=line, predecessor=previous,
                item_name=line.item_name, item_code=line.item_code, unit=line.unit, quantity=line.quantity,
                operations=names, operation_totals=['0']*len(names), required_date=order.required_date,
                issued_at=timezone.now(), sequence=WorkshopTask.objects.filter(workshop=workshop).count(), created_by_user_id='manager')
            from ..task_handoff.models import LegacyProductionGrant
            LegacyProductionGrant.objects.create(ledger=order.ledger,task=task,manifest_signature='isolated-fixed-history',created_by_user_id='manager')
            ProductionAllocation.objects.create(ledger=order.ledger, workshop_task=task, task_product=product,
                quantity=line.quantity, created_by_user_id='manager')
            previous = task
            ids.append(str(task.pk))
    order.status, order.progress_authority = 'issued', 'local'
    order.save()
    return {'taskIds': ids}
