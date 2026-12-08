from django.db.models import Q, Exists, OuterRef, Subquery, CharField
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast
from .models import ProcurementSourceBinding, ProcurementOutbox


def binding_query():
    messages=ProcurementOutbox.objects.alias(order_identity=KeyTextTransform('orderId','payload')).filter(
        connection_id=OuterRef('connection_id'),order_identity=Cast(OuterRef('order_id'),output_field=CharField()))
    pending=messages.exclude(status='sent')
    return ProcurementSourceBinding.objects.select_related('connection').annotate(
        feedback_pending=Exists(pending),
        feedback_error=Subquery(pending.exclude(last_error='').order_by('-pk').values('last_error')[:1]),
        feedback_sent_at=Subquery(messages.filter(status='sent').order_by('-sent_at').values('sent_at')[:1]))


def source_identity(instance):
    kind=instance._meta.model_name
    if kind=='purchaseorder':return ('purchase_order_id',instance.pk)
    if kind=='outsourcedorder':return ('outsourced_order_id',instance.pk)
    if kind in ('inboundorder','purchasereturn'):
        if instance.purchase_order_id:return ('purchase_order_id',instance.purchase_order_id)
        if kind=='inboundorder' and instance.outsourced_order_id:return ('outsourced_order_id',instance.outsourced_order_id)
    return None


def prefetch_collaboration(rows):
    """One bounded lookup for the current page, including absent bindings."""
    purchases,outsourced=set(),set()
    for row in rows:
        identity=source_identity(row)
        if identity:(purchases if identity[0]=='purchase_order_id' else outsourced).add(identity[1])
    found={}
    if purchases or outsourced:
        for binding in binding_query().filter(Q(purchase_order_id__in=purchases)|Q(outsourced_order_id__in=outsourced)):
            field='purchase_order_id' if binding.purchase_order_id else 'outsourced_order_id'
            found[(field,getattr(binding,field))]=binding
    for row in rows:
        row._procurement_binding=found.get(source_identity(row))
    return rows


def collaboration_status(instance):
    identity=source_identity(instance)
    binding=getattr(instance,'_procurement_binding',None) if hasattr(instance,'_procurement_binding') else (
        binding_query().filter(**{identity[0]:identity[1]}).first() if identity else None)
    if binding is None:
        return None
    return {'orderId':str(binding.order_id), 'ledgerId':str(binding.connection.ledger_id),
        'sourceStatus':binding.status if binding.connection.enabled else 'disabled',
        'sourceError':binding.error if binding.connection.enabled else '采购对接已停用',
        'lastSourceSyncedAt':binding.last_success_at.isoformat() if binding.last_success_at else None,
        'feedbackStatus':'failed' if binding.feedback_error else 'pending' if binding.feedback_pending else 'sent',
        'feedbackError':binding.feedback_error or '',
        'lastFeedbackAt':binding.feedback_sent_at.isoformat() if binding.feedback_sent_at else None}
