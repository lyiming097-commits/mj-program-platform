"""Procurement owns demand; all network delivery happens outside business locks."""
from decimal import Decimal
from uuid import UUID, uuid5
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from ..tasks.models import TaskProduct, ProcurementTask, TaskAssignment
from ..tasks.receipts import product_received
from ..catalogs.models import Ledger
from ..bom.models import BomRun
from ..assembly.requirements import target_requirement
from ..production_bridge.models import ProductionReleaseBatch
from ..production_bridge.delivery import enqueue, receive
from ..shared.errors import require
from ..shared.services import signature
from ..shared.serializers import wire
from .models import ProductionMasterSource

ZERO = Decimal(0)


def mark(product, actor='service:production-bridge'):
    if not BomRun.objects.filter(task_product=product, confirmed_at__isnull=False).exists(): return None
    row, _ = ProductionMasterSource.objects.get_or_create(product=product, defaults={
        'ledger_id': product.ledger_id, 'created_by_user_id': actor})
    ProductionMasterSource.objects.filter(pk=row.pk).update(pending=True, updated_by_user_id=actor)
    return row


def item(row):
    return {'code': row.item_code, 'name': row.item_name, 'model': row.model, 'unit': row.unit}


def snapshot(product, previous=None):
    from ..production_bridge.planner import production_requirements
    from ..assembly.services import totals
    from ..task_handoff.models import ProductionSheetClaim
    runs = {}
    for run in product.bom_runs.filter(confirmed_at__isnull=False).order_by('split_key', '-run_no'):
        runs.setdefault(run.split_key, run)
    require(runs and product_received(product), '产品尚无有效确认备料需求', status=409)
    targets = {t.split_key: t for t in product.assembly_targets.all()}
    demands, blockers = {}, []
    # Product demand is never the sum of historical component/split quantities.
    required = target_requirement(product)['requiredQuantity']
    primary = runs.get('')
    if primary and primary.lines.filter(parent_line__isnull=True, item_code=product.item_code, unit=product.unit, source_type='outsource').exists():
        required = ZERO
    for split, run in runs.items():
        if run.missing_bom:
            blockers.append('BOM 待补齐'); continue
        target = targets.get(split)
        committed = Decimal(totals(target)['allocated']) if target else ZERO
        basis = target_requirement(product, target, committed_quantity=committed)['requiredQuantity'] if target else required
        production = production_requirements(run)
        direct_final = any(actual and actual.item_code == product.item_code and actual.unit == product.unit
                           and not line.parent_line_id for line, _, actual in production)
        # A simple finished-item manufacturing route is itself the final output;
        # do not invent an additional assembly requirement for it.
        assembly = bool(basis and (target or not direct_final))
        if assembly:
            key = 'assembly:' + split
            demands[key] = {'key': key, 'kind': 'assembly', 'splitKey': split, 'quantity': str(basis),
                            'item': {'code': target.item_code, 'name': target.name, 'model': target.model, 'unit': target.unit} if target else item(product),
                            'finalOutput': not split or bool(target and target.item_code == product.item_code and target.unit == product.unit)}
        for bom_line, amount, actual in production:
            if actual is None:
                blockers.append('制造需求草稿待准备：' + bom_line.item_name); continue
            # True source UUID, not SCRW/X labels, identifies a demand node.
            key = 'production:' + str(actual.pk)
            final = not assembly and actual.item_code == product.item_code and actual.unit == product.unit and not bom_line.parent_line_id
            demands[key] = {'key': key, 'kind': 'production', 'splitKey': split, 'quantity': str(amount),
                            'item': item(actual), 'finalOutput': bool(final)}
    # Keep the admitted frozen origin of previous versions. Withdrawal-unknown
    # claims remain active until the existing two-phase withdrawal completes.
    claims = ProductionSheetClaim.objects.filter(active=True, dispatch__freeze__ledger_id=product.ledger_id,
        dispatch__freeze__snapshot__header__taskId=str(product.task_id)).select_related('dispatch__freeze')
    committed, frozen_demands = {}, {}
    delivery_states, claimed_batches = set(), set()
    for claim in claims:
        for line in claim.dispatch.freeze.snapshot.get('lines', []):
            if line.get('sheetLineId') == str(claim.sheet_line_id) and line.get('productId') == str(product.pk):
                key = 'assembly:' + line.get('splitKey', '') if line['kind'] == 'assembly' else 'production:' + line['sourceId']
                committed[key] = committed.get(key, ZERO) + claim.quantity
                if isinstance(line.get('item'), dict) and all(line['item'].get(k) for k in ('code', 'name', 'unit')):
                    frozen_demands[key] = {'key': key, 'kind': line['kind'], 'splitKey': line.get('splitKey', ''),
                        'quantity': str(committed[key]), 'item': line['item'], 'finalOutput': False}
                delivery_states.add(claim.dispatch.status)
                if claim.batch_id: claimed_batches.add(claim.batch_id)
    for batch in ProductionReleaseBatch.objects.filter(intent__product=product).exclude(status='cancelled').exclude(pk__in=claimed_batches):
        delivery_states.add('received' if batch.status == 'accepted' else 'withdrawing' if batch.status == 'cancelling' else 'pending')
        for line in batch.payload.get('lines', []):
            key = 'assembly:' + batch.intent.split_key if line['kind'] == 'assembly' else 'production:' + line['sourceLineId']
            committed[key] = committed.get(key, ZERO) + Decimal(line['quantity'])
    for old in (previous or {}).get('demands', []):
        used = committed.get(old['key'], ZERO)
        if used:
            row = dict(old)
            row['quantity'] = str(max(used, Decimal(demands.get(old['key'], {}).get('quantity', '0'))))
            demands[old['key']] = row
    # First-time history sync can retain a verified frozen requirement without
    # guessing that an old manufacturing output is the final finished product.
    for key, row in frozen_demands.items():
        if key not in demands:
            demands[key] = {**row, 'quantity': str(committed[key])}
    final_committed = sum((v for k, v in committed.items() if demands.get(k, {}).get('finalOutput')), ZERO)
    if required == 0 and (any(row['splitKey'] for row in demands.values()) or committed and not final_committed):
        # Historical component units cannot be converted into finished-product units.
        required = None
        blockers.append('内部生产需求量待核对')
    if required == 0:
        demands = {key: row for key, row in demands.items() if committed.get(key, ZERO)}
    required = max(required, final_committed) if required is not None else None
    assignment = TaskAssignment.objects.filter(task_product=product).first()
    due = (assignment.confirmed_delivery_date if assignment else None) or product.required_date or product.task.confirmed_delivery_date or product.task.required_delivery_date
    if not due: blockers.append('产品交期待确认')
    # Pure finished purchases/whole-product outsourcing do not become internal output.
    if not any(d['finalOutput'] for d in demands.values()) and demands:
        blockers.append('最终成品完成依据待配置')
    active = product.task.status != 'cancelled' and bool(required or demands or committed)
    return wire({'orderNumber': product.task.number, 'contractName': product.task.title, 'product': item(product),
                 'requiredQuantity': str(required) if required is not None else None, 'productDueDate': due,
                 'confirmedAt': (previous or {}).get('confirmedAt') or min(r.confirmed_at for r in runs.values()), 'active': active,
                 'withdrawn': product.task.status == 'cancelled',
                 'owner': {'userId': assignment.purchaser_user_id, 'name': assignment.purchaser_name} if assignment else {},
                 'demands': [demands[key] for key in sorted(demands)], 'blockers': sorted(set(blockers)),
                 'deliveryState': 'withdrawing' if 'withdrawing' in delivery_states else 'pending' if 'pending' in delivery_states else 'received' if delivery_states else None})


@transaction.atomic
def refresh(ident):
    basis = ProductionMasterSource.objects.values('ledger_id', 'product__task_id').get(pk=ident)
    Ledger.objects.select_for_update().get(pk=basis['ledger_id'])
    ProcurementTask.objects.select_for_update().get(pk=basis['product__task_id'])
    row = ProductionMasterSource.objects.select_for_update().select_related('product__task').get(pk=ident)
    data = snapshot(row.product, row.snapshot)
    digest = signature(data)
    if digest != row.signature:
        row.revision += 1; row.signature, row.snapshot = digest, data
        enqueue('master-tasks', {'sourceApp': 'procurement-management', 'sourceLedgerId': str(row.ledger_id),
            'sourceOrderId': str(row.product.task_id), 'sourceProductId': str(row.product_id),
            'sourceRevision': row.revision, 'sourceSignature': digest, 'payload': data,
            'actor': {'userId': row.updated_by_user_id or row.created_by_user_id}},
            ident=uuid5(row.pk, 'master-source:' + str(row.revision)))
    row.pending, row.error, row.checked_at = False, '', timezone.now()
    row.save()
    return {'id': str(row.pk), 'sourceRevision': row.revision}


def tick(limit=20):
    import logging
    # Refresh existing admitted products as well as explicit transaction markers:
    # product dates, finished-supply allocation and warehouse facts may change separately.
    ids = list(ProductionMasterSource.objects.order_by('-pending', F('checked_at').asc(nulls_first=True), 'id').values_list('pk', flat=True)[:limit])
    for ident in ids:
        try: refresh(ident)
        except Exception as exc:
            ProductionMasterSource.objects.filter(pk=ident).update(error=str(exc)[:2000], checked_at=timezone.now(), pending=False)
            logging.getLogger(__name__).warning('总任务需求同步 %s: %s', ident, exc)


def accept_progress(data):
    from decimal import InvalidOperation
    try:
        UUID(str(data['operationId'])); ledger_id = UUID(str(data['sourceLedgerId']))
        product_id = UUID(str(data['sourceProductId'])); order_id = UUID(str(data['sourceOrderId']))
    except (KeyError, ValueError, TypeError): require(False, '总任务进度身份无效')
    require(type(data.get('revision')) is int and data['revision'] > 0 and isinstance(data.get('progress'), dict), '总任务进度格式无效')
    digest = signature(data['progress'])
    require(digest == data.get('signature'), '总任务进度签名不一致', status=409)
    for field in ('producedQuantity', 'storedQuantity'):
        value = data['progress'].get(field)
        try:
            amount = Decimal(value) if value is not None else None
            valid = amount is None or amount.is_finite() and amount >= 0 and amount.as_tuple().exponent >= -6
        except (InvalidOperation, TypeError, ValueError): valid = False
        require(valid, '总任务进度数量无效')
    with transaction.atomic():
        Ledger.objects.select_for_update().get(pk=ledger_id)
        obj = ProductionMasterSource.objects.select_for_update().filter(ledger_id=ledger_id, product_id=product_id, product__task_id=order_id).first()
        require(obj, '总任务来源尚未同步', status=409)
        def apply():
            if data['revision'] < obj.progress_revision: return {'ignoredOlder': True}
            if data['revision'] == obj.progress_revision:
                require(obj.progress_signature == digest, '同版本总任务进度冲突', status=409)
            else:
                obj.progress_revision, obj.progress_signature, obj.progress = data['revision'], digest, data['progress']
                obj.save(update_fields=['progress_revision', 'progress_signature', 'progress'])
            return {'revision': obj.progress_revision}
        return receive('master-progress', data, apply)


def projections(products):
    """Read-only procurement projection, batched once for the order detail."""
    return {str(row.product_id): {'sourceRevision': str(row.revision), 'progressRevision': str(row.progress_revision),
        'pendingSync': row.pending, 'syncError': row.error, 'progress': row.progress or None,
        'observedAt': row.checked_at,
        'progressPending': not row.progress or str(row.progress.get('sourceRevision', '')) != str(row.revision)}
        for row in ProductionMasterSource.objects.filter(product__in=products)}
