"""Merge registration receipts and existing assembly facts into the unique product receipt."""
from decimal import Decimal
from types import SimpleNamespace
from django.utils.dateparse import parse_datetime
from ...warehouse_sync.models import WarehouseExternalFact
from ...warehouse.models import WarehouseFeedback
from ...shared.errors import require
from ...shared.reading import read_rows

ZERO = Decimal(0)
ACTOR = 'service:procurement-warehouse-sync'


def counted(fact, key):
    value = Decimal(fact.payload[key])
    if fact.kind == 'finished_inbound':
        value = min(value, Decimal(fact.payload['allocationQuantity']))
    return value


def aggregate(product):
    """Caller holds the ledger lock shared by push, pull and legacy execution sync."""
    facts = list(WarehouseExternalFact.objects.filter(ledger_id=product.ledger_id,
        target_kind='assembly_product', target_id=product.pk, kind__in=('receipt', 'finished_inbound', 'production_fact')))
    current = WarehouseFeedback.objects.filter(task_product=product, kind='finished_receipt', is_current=True).first()
    legacy = (current.source_snapshot or {}).get('legacyReceipt') if current else None
    if current and not current.source_snapshot.get('finishedInboundAggregate') and not any(row.kind == 'receipt' for row in facts):
        legacy = {'receivedQuantity': str(current.received_quantity), 'postedQuantity': str(current.qualified_quantity),
                  'asOf': current.as_of.isoformat(), 'snapshot': current.source_snapshot}
    received = sum((counted(row, 'receivedQuantity') for row in facts), ZERO)
    posted = sum((counted(row, 'postedQuantity') for row in facts), ZERO)
    dates = [parse_datetime(row.payload['asOf']) for row in facts]
    if legacy:
        received += Decimal(legacy['receivedQuantity'])
        posted += Decimal(legacy['postedQuantity'])
        dates.append(parse_datetime(legacy['asOf']))
    require(not current or current.source_app == 'warehouse-management' and max(dates) >= current.as_of,
            '成品入库事实的来源或时间与现有回执冲突', status=409)
    WarehouseFeedback.objects.filter(task_product=product, kind='finished_receipt', is_current=True).update(is_current=False)
    feedback = WarehouseFeedback.objects.create(ledger_id=product.ledger_id, task_product=product,
        kind='finished_receipt', source_app='warehouse-management', external_id=str(product.pk),
        source_revision=current.source_revision + 1 if current else 1, received_quantity=received,
        qualified_quantity=posted, inspected_quantity=0, inspection_required=False,
        status='completed' if posted >= product.quantity else 'partial' if received else 'pending',
        as_of=max(dates), source_snapshot={'finishedInboundAggregate': True, 'legacyReceipt': legacy,
            'postedQuantity': str(posted), 'facts': [row.payload for row in facts]}, created_by_user_id=ACTOR)
    from ...tasks.flow_timing import sync_task
    sync_task(SimpleNamespace(user_id=ACTOR), product.task, at=feedback.as_of)
    return feedback


def split_received(product, split_key):
    facts = WarehouseExternalFact.objects.filter(ledger_id=product.ledger_id, target_kind='assembly_product',
        target_id=product.pk, kind__in=('finished_inbound', 'production_fact'), payload__splitKey=split_key)
    return sum((counted(row, 'postedQuantity') for row in read_rows(product, 'split_inbound_facts', facts)
                if row.payload.get('splitKey') == split_key), ZERO)
