"""Background compensation; opening an order never starts cross-App sync."""
from datetime import timedelta
from uuid import uuid4
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from .models import ProcurementProjection
from .protocol import require, VERSION, FEATURES
from .transport import call
from .inbound import accept


def pages(path):
    page=1;initial=None;items=[]
    while True:
        result=call(path+f'?page={page}&pageSize=100')
        boundary=(result.get('progressVersion'),result.get('asOf'))
        if initial is None:initial=boundary
        require(boundary==initial,'采购进度在分页期间变化，下次重新核对','VERSION_CONFLICT',409,retryable=True)
        items.extend(result['items'])
        if page>=result['totalPages']:return items,boundary
        page+=1
        require(page<=10000,'对账记录超过单次上限','PAYLOAD_TOO_LARGE',413)


def reconcile_one(order_id):
    with transaction.atomic():
        projection=ProcurementProjection.objects.select_for_update().get(pk=order_id)
        if projection.lease_until and projection.lease_until>timezone.now():return
        token=uuid4();projection.lease_token=token;projection.lease_until=timezone.now()+timedelta(seconds=300);projection.save()
    try:
        capability=call('capabilities')
        require(capability.get('contractVersion')==VERSION and all(capability.get('features',{}).get(k) is True for k in FEATURES),
                '采购接口能力不完整，尚未接通','CAPABILITY_REQUIRED',503)
        prefix='orders/'+str(order_id)
        events,_=pages(prefix+'/events')
        for event in events:
            require(event['payload']['sourceOrderId']==str(order_id),'采购对账来源不一致','SNAPSHOT_CONFLICT',409)
            accept(event['payload'],event['kind'])
        returns,_=pages(prefix+'/intake-returns')
        for row in returns:
            original=row['originalEvent'];require(original['sourceOrderId']==str(order_id),'采购退回来源不一致','SNAPSHOT_CONFLICT',409)
            accept(original,'intake')
        header=call(prefix)['item']
        lines,boundary=pages(prefix+'/lines')
        require((header.get('progressVersion'),header.get('asOf'))==boundary,'采购进度已更新，下次重新核对','VERSION_CONFLICT',409,retryable=True)
        with transaction.atomic():
            projection=ProcurementProjection.objects.select_for_update().get(pk=order_id)
            if projection.lease_token!=token:return
            require(not projection.task_id or str(projection.task_id)==header['procurementTaskId'],'采购任务映射不一致','SNAPSHOT_CONFLICT',409)
            projection.progress={**header,'lines':lines};projection.last_reconciled_at=timezone.now()
            projection.last_error='';projection.lease_token=None;projection.lease_until=None
            projection.next_attempt_at=timezone.now()+timedelta(seconds=60);projection.save()
    except Exception as exc:
        ProcurementProjection.objects.filter(pk=order_id,lease_token=token).update(last_error=str(exc)[:1000],lease_token=None,lease_until=None,
            next_attempt_at=timezone.now()+timedelta(seconds=60))


def tick(limit=20):
    ids=list(ProcurementProjection.objects.filter(next_attempt_at__lte=timezone.now()).filter(
        Q(lease_until__isnull=True)|Q(lease_until__lte=timezone.now())).order_by('next_attempt_at').values_list('pk',flat=True)[:limit])
    for ident in ids:reconcile_one(ident)
