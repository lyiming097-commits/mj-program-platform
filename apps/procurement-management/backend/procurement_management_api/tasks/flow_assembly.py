"""Assembly delivery uses workshop reports; planning notes cannot create output."""
from decimal import Decimal
from datetime import timedelta
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from ..shared.errors import require
from ..shared.services import check_version, touch, line_total
from ..shared.serializers import record, wire
from ..workshops.models import WorkshopTask, ProductionReport
from ..workshops.execution import report
from ..assembly.kitting import ready_quantity
from .models import TaskNodeRecord


def piece_rate(delivery, metadata):
    # V2.3 assemblyPieceWageUnitPrice uses 3 when no product rate exists.
    # Preserve a registered historical piece rate when reopening its record.
    if metadata.get('wage', {}).get('mode') == 'piece':
        return Decimal(str(metadata['wage']['rate']))
    if metadata.get('wageRegistered') and not metadata.get('wage') and delivery.wage_mode == 'piece':
        return delivery.rate
    return Decimal('3')


def wage_fields(delivery, metadata):
    wage = metadata.get('wage') or {}
    return {'wageMode': wage.get('mode', delivery.wage_mode),
            'hours': wage.get('hours', str(delivery.hours)),
            'rate': wage.get('rate', str(delivery.rate)),
            'wageAmount': wage.get('amount', str(delivery.wage_amount))}


def _wage_locked(node):
    if not node.result_object.get('wageRegistered'):
        return False
    recorded = parse_datetime(node.result_object.get('wageAt') or '')
    if not recorded:
        return True
    if timezone.is_naive(recorded):
        recorded = timezone.make_aware(recorded)
    return timezone.now() - recorded >= timedelta(hours=24)


def projection(task, ctx):
    from ..workshops.receipt_progress import completed_quantity, execution_fields, direct_receipt
    from .execution_detail import _person
    from .closeout_projection import files
    from .flow_timeline import timeline
    from ..assembly.completion_inbounds import projection as inbound_projection
    from ..assembly.completion_recovery import pending
    inbounds = inbound_projection(task)
    missing_inbounds = pending(task)
    rows = []
    from ..access.reserve_scope import products
    for target in products(ctx, task.products.all()):
        children = list(target.assembly_targets.all())
        for child in children:
            tasks = list(WorkshopTask.objects.filter(assembly_line__target=child).exclude(status='cancelled').select_related('workshop').prefetch_related('warehouse_requests'))
            history = list(TaskNodeRecord.objects.filter(task=task, node_id='assembly', kind__in=['assembly-plan','assembly-delivery'], result_object__productId=str(target.pk), result_object__splitKey=child.split_key).order_by('created_at'))
            latest = history[-1].result_object if history else {}
            records = []
            for production in tasks:
                for delivery in production.reports.order_by('created_at'):
                    node = next((x for x in history if x.result_object.get('reportId') == str(delivery.pk)), None)
                    from ..warehouse.models import WarehouseFeedback
                    inspections = WarehouseFeedback.objects.filter(task_product=target, is_current=True, kind='finished_receipt', source_snapshot__reportId=str(delivery.pk))
                    metadata = node.result_object if node else {}
                    registered = bool(metadata.get('wageRegistered'))
                    locked = bool(node and _wage_locked(node))
                    overdue = not registered and timezone.now() - delivery.created_at > timedelta(hours=48)
                    requests = metadata.get('wageChangeRequests') or []
                    records.append({**record(delivery), **wage_fields(delivery, metadata), 'inspections':[record(x) for x in inspections], 'by': _person(ctx, delivery.created_by_user_id),
                        'wageRegistered': registered, 'wageLocked': locked, 'wageOverdue': metadata.get('wageOverdue', overdue),
                        'wageAt': metadata.get('wageAt'), 'wageUpdatedAt': metadata.get('wageUpdatedAt'),
                        'wageByName': _person(ctx, metadata.get('wageByUserId')) if registered else None,
                        'wageWorkerUserId': metadata.get('wageWorkerUserId') or delivery.worker_user_id,
                        'wageWorkerName': _person(ctx, metadata.get('wageWorkerUserId') or delivery.worker_user_id),
                        'wageNote': metadata.get('wageNote') or '',
                        'pieceWageRate': str(piece_rate(delivery, metadata)),
                        'wageChangeRequests': [{**request, 'byName': _person(ctx, request.get('byUserId'))} for request in requests],
                        'inspection': metadata.get('inspection'),
                        'canInspect': False,
                        'canRegisterWage': False,
                        'canRequestWageChange': False,
                        'files': files('task-node-record', node.pk) if node else []})
            records.sort(key=lambda x: x['createdAt'])
            delivery_times = [parse_datetime(row['createdAt']) for row in records]
            for production in tasks:
                receipt = direct_receipt(production)
                facts = receipt.warehouse_snapshot.get('facts', {}) if receipt else {}
                if Decimal(facts.get('postedQuantity', '0')) > 0:
                    delivery_times.append(parse_datetime(facts.get('asOf', '')))
            if child.manual_completed_quantity and child.manual_completion.get('completedDate'):
                from datetime import datetime, time
                delivery_times.append(timezone.make_aware(datetime.combine(
                    parse_date(child.manual_completion['completedDate']), time.min)))
            actual = max((stamp for stamp in delivery_times if stamp), default=None)
            actual_date = timezone.localdate(actual) if actual else timezone.localdate()
            ready, reasons = ready_quantity(child)
            delivered = child.completed_before_first_issue + sum((completed_quantity(x) for x in tasks), Decimal(0))
            delivered = max(delivered, child.manual_completed_quantity)
            from ..assembly.requirements import target_requirement
            requirement = target_requirement(target, child, committed_quantity=
                child.completed_before_first_issue + sum((x.quantity for x in tasks), Decimal(0)))
            required = requirement['requiredQuantity']
            due = task.confirmed_delivery_date or task.required_delivery_date
            rows.append({'productId': str(target.pk), 'productName': child.name, 'unit': child.unit, 'splitKey': child.split_key, 'quantity': str(required),
                'completedQuantity': str(delivered), 'remainingQuantity': str(max(Decimal(0), required-delivered)),
                'readyQuantity': str(min(required, ready)), 'reasons': reasons, 'deliveries': records,
                'manualCompletedQuantity': str(child.manual_completed_quantity),
                'manualCompletion': child.manual_completion,
                'completionInbounds': inbounds.get(child.pk, []),
                'pendingCompletionInbounds': missing_inbounds.get(str(child.pk), []),
                'plan': latest, 'standardDate': timeline(task, 'assembly', 0).get('deadline'),
                'actualDeliveryAt': actual.isoformat() if actual else None,
                'actualDeliveryDate': timezone.localdate(actual).isoformat() if actual else None,
                'countdownDays': (due-timezone.localdate()).days if due else None,
                'durationDays': (actual_date-parse_date(latest['startDate'])).days if latest.get('startDate') else None,
                'overtimeDays': max(0,(actual_date-due).days) if due else None,
                'tasks': [{**record(x), **execution_fields(x)} for x in tasks]})
    return rows
