"""Read-only finance fields derived from real events and immutable lot costs."""
from ..application.inventory_costs import inventory_value
from django.db.models import Exists, OuterRef, Subquery

from .read_models import event_rows


def review_events(events):
    return events.exclude(event_type='print').filter(from_status='待审核', to_status__in=('待出库', '待拣货', '待备货'))


def annotate_review(query):
    model = query.model
    if model._meta.model_name not in ('outboundorder', 'transferorder'):
        return query
    relation = model._meta.get_field('events')
    events = review_events(relation.related_model.objects.filter(**{relation.field.name + '_id': OuterRef('pk')})).order_by('-occurred_at', '-pk')
    return query.annotate(_warehouse_review_flag=Exists(events),
                          _warehouse_reviewer=Subquery(events.values('effective_user_name')[:1]),
                          _warehouse_reviewed_at=Subquery(events.values('occurred_at')[:1]))


def document_finance(instance):
    events = list(event_rows(instance))
    review = next((event for event in events if event.event_type != 'print' and event.from_status == '待审核'
                   and event.to_status in ('待出库', '待拣货', '待备货')), None)
    result = {}
    if instance._meta.model_name in ('outboundorder', 'transferorder'):
        result['warehouseReviewFlag'] = review is not None
        result['warehouseReview'] = {'by': review.effective_user_name or review.actor_name, 'date': review.occurred_at.isoformat()} if review else None
    if instance._meta.model_name == 'transferorder':
        result['stockPosted'] = instance.dispatched
    posted = getattr(instance, 'stock_posted', False) or getattr(instance, 'dispatched', False)
    if posted:
        post = next((event for event in reversed(events) if event.event_type != 'print'
                     and event.to_status in ('已出库', '运输中', '已完成')), None)
        result['postedByName'] = (post.effective_user_name or post.actor_name) if post else None
    return result


def line_finance(instance):
    kind = instance._meta.model_name
    if kind not in ('inboundorderline', 'outboundorderline', 'transferorderline'):
        return {}
    lot = instance.lot
    if lot is None:
        return {'unitCost': None, 'costAmount': None}
    if kind == 'inboundorderline':
        doc = instance.inbound_order
        quantity = instance.accepted_quantity if doc.workflow_version >= 2 and doc.purchase_order_id else instance.actual_quantity
    elif kind == 'outboundorderline':
        doc, quantity = instance.outbound_order, instance.quantity
    else:
        doc, quantity = instance.transfer_order, instance.quantity
    posted = getattr(doc, 'stock_posted', False) or getattr(doc, 'dispatched', False)
    cost = inventory_value(quantity, lot.unit_cost) if posted and quantity is not None else None
    return {'unitCost': format(lot.unit_cost, '.6f'), 'costAmount': format(cost, '.6f') if cost is not None else None}
