from datetime import timedelta
from uuid import uuid4
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from ..shared.services import signature
from ..shared.errors import require
from .models import ProductionBridgeInbox, ProductionBridgeDelivery
from .transport import call


def receive(action, data, callback):
    # Call inside the owning business scope lock, including the first delivery.
    previous = ProductionBridgeInbox.objects.filter(operation_id=data['operationId']).first()
    digest = signature([action, data])
    if previous:
        require(previous.signature == digest, '操作 ID 已用于其他内容', code='IDEMPOTENCY_CONFLICT', status=409)
        return previous.result
    result = callback()
    ProductionBridgeInbox.objects.create(operation_id=data['operationId'], signature=digest, result=result)
    return result


def enqueue(action, payload, actor='service:production-bridge', ident=None):
    key = ident or uuid4()
    payload = {**payload, 'operationId':str(key)}
    row, created = ProductionBridgeDelivery.objects.get_or_create(pk=key, defaults={
        'action':action, 'payload':payload, 'created_by_user_id':actor})
    require(row.action == action and row.payload == payload, '投递内容与已有命令不一致', code='IDEMPOTENCY_CONFLICT', status=409)
    return row


def deliver(ident, sender=None):
    now, token = timezone.now(), uuid4()
    with transaction.atomic():
        row = ProductionBridgeDelivery.objects.select_for_update().get(pk=ident)
        if row.status == 'sent':
            return row.result
        if row.lease_until and row.lease_until > now:return None
        row.lease_token, row.lease_until = token, now + timedelta(seconds=90)
        row.attempts += 1
        row.save()
    try:
        result = (sender or call)(row.action, row.payload)
    except Exception as exc:
        with transaction.atomic():
            current = ProductionBridgeDelivery.objects.select_for_update().get(pk=ident)
            if current.lease_token == token:
                current.status, current.error = 'pending', str(exc)[:2000]
                current.next_attempt_at = timezone.now() + timedelta(seconds=min(300, 2 ** min(current.attempts, 8)))
                current.lease_until = None
                current.save()
        return None
    with transaction.atomic():
        current = ProductionBridgeDelivery.objects.select_for_update().get(pk=ident)
        if current.lease_token == token:
            current.status, current.result, current.error, current.lease_until = 'sent', result, '', None
            current.save()
    return result


def tick(limit=20):
    now = timezone.now()
    ids = list(ProductionBridgeDelivery.objects.exclude(status='sent').filter(
        Q(next_attempt_at=None) | Q(next_attempt_at__lte=now)).filter(
        Q(lease_until=None) | Q(lease_until__lte=now)).order_by('created_at','id').values_list('id',flat=True)[:limit])
    import time
    started=time.monotonic()
    for ident in ids:
        if time.monotonic()-started>=25:break
        if deliver(ident) is None:break
    return len(ids)
