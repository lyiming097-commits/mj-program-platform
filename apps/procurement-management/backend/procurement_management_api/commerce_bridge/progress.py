"""Persist only attributable local facts; browser/internal GETs are read-only."""
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from .models import CommerceSource, CommerceInbox
from .protocol import digest


def decimal_text(value):
    value=Decimal(value)
    # An allocation ratio may not have an exact six-place representation. Do
    # not silently round it into a seemingly exact source quantity.
    return format(value,'.6f') if value==value.quantize(Decimal('.000001')) else None


def line_progress(mapping):
    from ..tasks.flow_preparation import preparation_summary
    from ..tasks.direct_purchase_progress import product_facts
    product=mapping.task_product
    result={'sourceLineId':mapping.source_line_id,'taskProductId':str(product.pk),'itemName':product.item_name,
        'unit':product.unit,'demandQuantity':str(product.quantity),'prePurchasePendingQuantity':None,'madeOrderQuantity':None,
        'confirmedOrderQuantity':None,'qualifiedArrivalQuantity':None,'actualKitted':None,
        'quantityReason':'零部件与成品口径不同，未折算汇总','kitReason':'采购尚未形成有效备料事实','purchases':[]}
    if product.supply=='buy' or product.execution_mode=='direct_purchase':
        facts=product_facts(product)
        result.update({'madeOrderQuantity':decimal_text(facts['allocatedQuantity']),
            'confirmedOrderQuantity':decimal_text(facts['orderedQuantity']),
            'qualifiedArrivalQuantity':decimal_text(max(Decimal(0),facts['postedQuantity']-facts['returnedQuantity'])),
            'quantityReason':'按本来源行归属；不能精确表示为六位小数的数量留空',
            'purchases':[{'purchaseId':row['purchaseId'],'number':row['number'],'status':row['status'],
                'detailRef':{'appId':'procurement-management','objectType':'purchase','id':row['purchaseId'],'lineId':row['lineId']}} for row in facts['purchases']]})
        # PrePurchase records are BOM component intents; absent such rows means
        # this direct-product path has no unconverted intent, not a stock fact.
        intents=list(product.pre_purchases.filter(status='active'))
        if all(intent.item_id==product.item_id and not intent.source_path and not intent.split_key for intent in intents):
            result['prePurchasePendingQuantity']=decimal_text(sum((intent.task_quantity-intent.ordered_task_quantity for intent in intents),Decimal(0)))
    if product.execution_mode=='direct_purchase':
        result['actualKitted']=facts['postedQuantity']-facts['returnedQuantity']>=product.quantity
        result['kitReason']='按本来源成品合格到货归属计算'
    elif product.preparation_registrations.exists() or product.bom_runs.filter(confirmed_at__isnull=False).exists():
        targets=list(product.assembly_targets.exclude(split_key=''))
        values=[preparation_summary(product,t.split_key,t.required_quantity)['kitRatio'] for t in targets] if targets else [preparation_summary(product)['kitRatio']]
        result['actualKitted']=all(value>=1 for value in values)
        result['kitReason']='按采购现有实际库存、合格到货及生产交接齐套事实计算'
    # Include attributable component documents even when their quantities cannot
    # be converted to a finished-product quantity. No supplier or price fields.
    from ..purchases.models import PurchaseAllocation
    allocations=PurchaseAllocation.objects.filter(task_product=product,allocation_kind='task').exclude(
        order__status__in=['cancelled','merged']).select_related('order').order_by('order_id','order_line_id')
    documents={}
    for allocation in allocations:
        doc=allocation.order
        documents.setdefault(str(doc.pk),{'purchaseId':str(doc.pk),'number':doc.number,'documentKind':doc.kind,
            'status':doc.status,'contractStatus':doc.status,
            'detailRef':{'appId':'procurement-management','objectType':'purchase','id':str(doc.pk),'lineId':str(allocation.order_line_id)}})
    result['purchases']=list(documents.values())
    return result


def refresh(source_id):
    from ..catalogs.models import Ledger
    from ..tasks.models import ProcurementTask
    initial=CommerceSource.objects.filter(pk=source_id).first()
    if not initial or not initial.task_id:return
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=initial.ledger_id)
        source=CommerceSource.objects.select_for_update().get(pk=source_id)
        task=ProcurementTask.objects.select_for_update().get(pk=source.task_id)
        mappings=list(source.lines.filter(active=True).select_related('task_product__task','task_product__item').order_by('source_line_id'))
        values=[line_progress(mapping) for mapping in mappings]
        source.progress_checked_at=timezone.now();source.save(update_fields=['progress_checked_at'])
        ready=[row['actualKitted'] for row in values]
        content={'taskStatus':task.status,'actualKitted':all(ready) if ready and all(value is not None for value in ready) else None,
                 'kitReason':'按全部有效来源行判断' if ready else '暂无可归集明细',
                 'receivedAt':task.received_at.isoformat() if task.received_at else None}
        signature=digest({'header':content,'lines':values})
        if signature!=source.progress_signature:
            source.progress_version+=1;source.progress_signature=signature
            source.progress=content;source.as_of=timezone.now();source.save()
            for mapping,value in zip(mappings,values):
                mapping.progress=value;mapping.save(update_fields=['progress'])


def refresh_all(limit=20):
    ids=list(CommerceSource.objects.filter(task__isnull=False).order_by('progress_checked_at','source_order_id').values_list('pk',flat=True)[:limit])
    for ident in ids:refresh(ident)


def source_progress(source):
    latest=CommerceInbox.objects.filter(source_order_id=source.pk).order_by('-revision').first()
    return {'sourceOrderId':str(source.pk),'appliedReleaseId':str(source.applied_release_id) if source.applied_release_id else None,
        'appliedSourceRevision':str(source.applied_revision),'latestPendingRevision':str(latest.revision) if latest and latest.status!='applied' else None,
        'procurementTaskId':str(source.task_id) if source.task_id else None,'procurementDocumentId':str(source.document_id) if source.document_id else None,
        'procurementTaskNumber':source.task.number if source.task_id else '',
        'progressVersion':str(source.progress_version),'asOf':source.as_of.isoformat() if source.as_of else None,
        'intakeStatus':source.intake_status or None,'intakeResultVersion':str(source.intake_version),
        'latestReview':source.latest_review or None,'currentReturn':return_info(source.returns.filter(pk=source.current_return_id).select_related('delivery').first()),
        'error':latest.error if latest and latest.status in ('blocked','change_required') else None,**source.progress}


def return_info(row):
    if row is None:return None
    return {**row.original['return'],'returnEventId':str(row.delivery_id),'releaseId':row.original['releaseId'],
        'sourceRevision':row.original['sourceRevision'],'returnVersion':str(row.version),'status':row.status,
        'occurredAt':row.original['occurredAt'],'operator':row.original['operator'],'reviewId':row.original['reviewId'],
        'reviewRound':row.original['reviewRound'],'resubmissions':row.resubmissions,'supersededBy':str(row.superseded_by) if row.superseded_by else None,
        'deliveryStatus':row.delivery.status,'originalEvent':row.original}
