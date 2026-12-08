"""Local-only, batch SQL accumulation of ordered line facts; never join allocations."""
from contextlib import contextmanager
from decimal import Decimal
from django.db import connection, transaction
from django.db.models import Q, Exists, OuterRef, Subquery, Sum, Max, Value, DecimalField, DateField, F
from django.db.models.functions import Cast, Coalesce
from django.db.models.fields.json import KeyTextTransform
from django.utils import timezone
from ..shared.serializers import record
from ..purchases.models import PurchaseOrderLine, ReturnRequest
from ..warehouse.models import WarehouseFeedback
from ..attachments.models import AttachmentLink
from .models import SupplierAgreement, ReturnControlMaterial
from .queries import supplier_profiles

ZERO = Decimal('0')
NUMBER = DecimalField(max_digits=28, decimal_places=6)
# Only actual confirmed orders. Approval without ordered_at is deliberately excluded.
EXCLUDED = ['draft', 'pending_approval', 'approved', 'rejected', 'returned', 'cancelled', 'canceled', 'void']


@contextmanager
def consistent_read():
    outer = connection.in_atomic_block
    with transaction.atomic():
        if connection.vendor == 'postgresql' and not outer:
            with connection.cursor() as cursor:
                cursor.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        yield timezone.now()


def visible_controls(ctx):
    ctx.require_business()
    allowed = supplier_profiles(ctx).filter(supplier_id=OuterRef('supplier_id'))
    return SupplierAgreement.objects.exclude(return_category='').filter(Exists(allowed)).select_related('supplier')


def controls_query(ctx, params):
    query = visible_controls(ctx)
    if params.get('supplierId'): query = query.filter(supplier_id=params['supplierId'])
    if params.get('ownerUserId'): query = query.filter(owner_user_id=params['ownerUserId'])
    if params.get('category'): query = query.filter(return_category=params['category'])
    if params.get('status', 'open') == 'open': query = query.exclude(status='closed')
    if params.get('status') == 'closed': query = query.filter(status='closed')
    if params.get('q'):
        term = params['q']
        query = query.filter(Q(supplier__name__icontains=term) | Q(supplier__code__icontains=term) | Q(item_name__icontains=term) | Q(item_code__icontains=term) | Q(contact_name__icontains=term) | Q(basis__icontains=term))
    return query.select_related('supplier').order_by('-created_at', '-id')


def material_totals(agreement_ids):
    ordered = PurchaseOrderLine.objects.filter(item_id=OuterRef('item_id'), unit=OuterRef('unit'),
        order__supplier_profile__supplier_id=OuterRef('agreement__supplier_id'),
        order__ordered_at__isnull=False, order__ordered_at__date__gte=OuterRef('agreement__effective_from'))
    ordered = ordered.exclude(order__status__in=EXCLUDED)
    # A nullable end date means an ongoing agreement, without substituting creation time.
    ordered = ordered.annotate(end=Cast(OuterRef('agreement__effective_to'), DateField())).filter(Q(end__isnull=True) | Q(order__ordered_at__date__lte=F('end')))
    sums = ordered.order_by().values('item_id').annotate(total=Sum('quantity')).values('total')[:1]
    facts = WarehouseFeedback.objects.filter(is_current=True, order_line__item_id=OuterRef('item_id'), order_line__unit=OuterRef('unit'),
        order_line__order__supplier_profile__supplier_id=OuterRef('agreement__supplier_id'),
        order_line__order__ordered_at__isnull=False, order_line__order__ordered_at__date__gte=OuterRef('agreement__effective_from'))
    facts = facts.exclude(order_line__order__status__in=EXCLUDED).annotate(end=Cast(OuterRef('agreement__effective_to'), DateField())).filter(Q(end__isnull=True) | Q(order_line__order__ordered_at__date__lte=F('end')))
    facts = facts.annotate(returned=Coalesce(Cast(KeyTextTransform('returnedPostedQuantity','source_snapshot'), NUMBER), Value(ZERO), output_field=NUMBER)
        + Coalesce(Cast(KeyTextTransform('returnedUnpostedQuantity','source_snapshot'), NUMBER), Value(ZERO), output_field=NUMBER))
    returns = facts.order_by().values('order_line__item_id').annotate(total=Sum('returned')).values('total')[:1]
    incomplete_facts = facts.annotate(posted_text=KeyTextTransform('returnedPostedQuantity','source_snapshot'), unposted_text=KeyTextTransform('returnedUnpostedQuantity','source_snapshot')).filter(Q(posted_text__isnull=True) | Q(unposted_text__isnull=True))
    # A completed return receipt without cumulative receipt quantities is unknown,
    # rather than silently claiming a zero deduction.
    missing = ReturnRequest.objects.filter(order_line__item_id=OuterRef('item_id'), order_line__unit=OuterRef('unit'),
        order__supplier_profile__supplier_id=OuterRef('agreement__supplier_id'), warehouse_return_snapshot__status='已退回',
        order__ordered_at__date__gte=OuterRef('agreement__effective_from')).exclude(order__status__in=EXCLUDED)
    missing = missing.annotate(end=Cast(OuterRef('agreement__effective_to'), DateField())).filter(Q(end__isnull=True) | Q(order__ordered_at__date__lte=F('end')))
    valid_fact = WarehouseFeedback.objects.filter(order_line_id=OuterRef('order_line_id'), is_current=True).annotate(
        posted_text=KeyTextTransform('returnedPostedQuantity', 'source_snapshot'),
        unposted_text=KeyTextTransform('returnedUnpostedQuantity', 'source_snapshot')).filter(posted_text__isnull=False, unposted_text__isnull=False)
    valid_fact = valid_fact.annotate(total=Cast('posted_text', NUMBER) + Cast('unposted_text', NUMBER))
    missing = missing.order_by().values('order_line_id').annotate(required=Sum('quantity'),
        available=Subquery(valid_fact.values('total')[:1], output_field=NUMBER)).filter(Q(available__isnull=True) | Q(available__lt=F('required')))
    return ReturnControlMaterial.objects.filter(agreement_id__in=agreement_ids).select_related('item').annotate(
        ordered=Coalesce(Subquery(sums, output_field=NUMBER), Value(ZERO), output_field=NUMBER),
        returned=Coalesce(Subquery(returns, output_field=NUMBER), Value(ZERO), output_field=NUMBER), unknown_return=Exists(missing), incomplete_fact=Exists(incomplete_facts))


def rows_for(agreements, statistics_at, *, include_history=False):
    agreements = list(agreements)
    ids = [x.pk for x in agreements]
    materials, attachments = {}, {}
    for link in material_totals(ids):
        unknown = link.unknown_return or link.incomplete_fact or link.returned < 0 or link.returned > link.ordered or link.unit != link.item.unit
        materials.setdefault(link.agreement_id, []).append({'id': str(link.item_id), 'code': link.item.code,
            'name': link.item.name, 'model': link.item.model, 'unit': link.unit, 'orderedQuantity': str(link.ordered),
            'returnedQuantity': str(link.returned), 'netQuantity': None if unknown else str(link.ordered-link.returned),
            'error': '退货事实不完整或单位已变化，请核对' if unknown else ''})
    for link in AttachmentLink.objects.filter(object_type='supplier-agreement', object_id__in=ids).select_related('attachment'):
        a=link.attachment
        attachments.setdefault(link.object_id, []).append({'id':str(a.pk), 'filename':a.filename, 'size':a.size, 'contentType':a.content_type})
    from .models import ReturnControlFollowup
    history = {}
    totals = {x['agreement_id']: x for x in ReturnControlFollowup.objects.filter(agreement_id__in=ids).order_by().values('agreement_id').annotate(
        returned=Sum('amount'), completed_at=Max('occurred_on', filter=Q(kind='completed')))}
    if include_history:
        for followup in ReturnControlFollowup.objects.filter(agreement_id__in=ids).order_by('created_at','id'):
            history.setdefault(followup.agreement_id, []).append(record(followup))
    result=[]
    for row in agreements:
        links=materials.get(row.pk, [])
        valid=bool(links) and all(x['netQuantity'] is not None for x in links)
        current=row.opening_quantity + sum((Decimal(x['netQuantity']) for x in links), ZERO) if valid else None
        achieved=(current >= row.quantity_limit if row.quantity_limit is not None and current is not None else row.manually_achieved if row.quantity_limit is None else None)
        entries=history.get(row.pk, [])
        returned=totals.get(row.pk, {}).get('returned', ZERO)
        completed_at=totals.get(row.pk, {}).get('completed_at')
        completed=completed_at is not None
        result.append({**record(row), 'supplierName':row.supplier.name, 'supplierCode':row.supplier.code,
            'materials':links, 'attachments':attachments.get(row.pk, []), 'currentQuantity':str(current) if current is not None else None,
            'progressQuantity':str(current) if current is not None else None, 'progress':str(current) if current is not None else None,
            'achieved':achieved, 'statisticsAt':statistics_at.isoformat(), 'returnedAmount':str(returned),
            'returnCompletedAt':completed_at.isoformat() if completed_at else None,
            'summaryStatus':'closed' if row.status=='closed' else 'completed' if completed else 'partial' if returned else 'eligible' if achieved else 'tracking',
            'displayStatus':row.status, 'calculationStatus':'ready' if valid else 'unlinked' if not links else 'unknown',
            'followups':entries if include_history else []})
    return result
