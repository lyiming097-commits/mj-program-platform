"""Publish approved contract lines; publication never creates inventory facts."""
from uuid import UUID
from django.db import transaction
from django.utils import timezone
from ..access.permissions import visible_purchases, require_purchase_writer
from ..shared.errors import require
from ..shared.services import signature, get_locked
from ..shared.serializers import record
from ..purchases.models import PurchaseOrder
from ..purchases.queries import contract_content
from .collaboration_models import WarehousePublication, WarehouseDispatchCommand


def eligible(order):
    contract = order.ordered_contract
    return bool(order.status == 'ordered' and order.ledger.enabled and contract
                and order.generated_contract_id == contract.pk
                and contract.content_signature == signature(contract_content(order))
                and order.reviews.filter(contract=contract, status='approved', approver_user_id=order.approver_user_id).exists())


def publish(order, line_ids, ctx):
    require(eligible(order), '必须有有效审批合同并已确认下单', code='WAREHOUSE_SOURCE_NOT_READY', status=409)
    require(isinstance(line_ids, list) and 0 < len(line_ids) <= 2000, '请选择1至2000条采购明细')
    ids = list(map(str, line_ids))
    require(ids and len(ids) == len(set(ids)) and set(ids) <= set(map(str, order.lines.values_list('pk', flat=True))), '下推明细不属于当前订单或重复')
    publication, created = WarehousePublication.objects.get_or_create(order=order, defaults={'ledger':order.ledger, 'created_by_user_id':ctx.user_id})
    merged = sorted(set(publication.line_ids) | set(ids))
    if created or merged != publication.line_ids:
        publication.line_ids = merged
        if not created:
            publication.publication_version += 1
        names = {str(x.get('userId')):str(x.get('rawName') or x.get('name') or '') for x in ctx.employees}
        publication.published_by_name = names.get(ctx.user_id, '')
        publication.buyer_name = names.get(order.buyer_user_id, '')
        publication.approver_name = names.get(order.approver_user_id, '')
        publication.sync_status, publication.sync_error = 'pending', ''
        publication.save()
        from ..audit.services import log
        log(ctx, publication, 'warehouse_dispatch', {'lineIds':ids, 'contractId':str(order.ordered_contract_id)})
    return publication


@transaction.atomic
def dispatch(ctx, payload):
    ctx.require_business()
    require(isinstance(payload, dict), '下推请求必须为对象')
    try:
        key = UUID(str(payload.get('key')))
    except (ValueError, TypeError):
        require(False, '需要有效幂等键')
    # A fixed mutex also serializes first creation of a command key.
    from ..models import AppConfigurationRevision
    AppConfigurationRevision.objects.select_for_update().get(key='snapshot-imports')
    digest = signature({'payload':payload, 'userId':ctx.user_id})
    previous = WarehouseDispatchCommand.objects.filter(command_key=key).first()
    if previous:
        require(previous.content_signature == digest, '相同幂等键的内容不同', code='IDEMPOTENCY_CONFLICT', status=409)
        return previous.result
    rows = payload.get('items')
    require(isinstance(rows, list) and 0 < len(rows) <= 200, '请选择1至200张采购单')
    require(all(isinstance(row, dict) for row in rows), '下推单据格式无效')
    try:
        for row in rows:
            UUID(str(row.get('orderId')))
            if row.get('contractId') is not None:
                UUID(str(row['contractId']))
    except (ValueError, TypeError):
        require(False, '采购单或合同ID格式无效')
    ids = [str(x.get('orderId')) for x in rows]
    require(len(ids) == len(set(ids)), '采购单重复')
    result, ledger = [], None
    for row in sorted(rows, key=lambda x:str(x.get('orderId'))):
        order = get_locked(visible_purchases(ctx), row['orderId'], row.get('expectedVersion'))
        require_purchase_writer(ctx, order)
        require(order.kind == 'purchase', '委外确认下单后自动同步')
        require(str(order.ordered_contract_id) == str(row.get('contractId')), '下推合同版本不一致', status=409)
        require(ledger is None or ledger == order.ledger_id, '批量下推不能跨账套')
        ledger = order.ledger_id
        publication = publish(order, row.get('lineIds', []), ctx)
        result.append({'orderId':str(order.pk), 'publicationId':str(publication.pk), 'status':publication.sync_status})
    response = {'items':result}
    WarehouseDispatchCommand.objects.create(command_key=key, content_signature=digest, result=response, created_by_user_id=ctx.user_id)
    return response


def source_payload(publication):
    order = publication.order
    contract = order.ordered_contract
    lines = list(order.lines.filter(pk__in=publication.line_ids).select_related('item').order_by('line_no'))
    review = order.reviews.filter(contract=contract, status='approved', approver_user_id=order.approver_user_id).order_by('-round_no').first() if contract else None
    valid = eligible(order) and bool(lines) and all(line.item_id and line.item.enabled and
        line.item.code == line.item_code and line.item.unit == line.unit for line in lines)
    supplier = (contract.header_snapshot.get('header', {}).get('supplierSnapshot', {}) if contract else {}) or order.header.get('supplierSnapshot', {})
    return {
        'id':str(order.pk), 'ledgerId':str(order.ledger_id), 'kind':order.kind,
        'number':order.number, 'publicationVersion':str(publication.publication_version),
        'contractId':str(contract.pk) if contract else None, 'contractVersion':contract.version_no if contract else None,
        'active':valid, 'disabledReason':'' if valid else '来源审批、下单、账套或物料已失效',
        'orderDate':timezone.localdate(order.ordered_at).isoformat() if order.ordered_at else None,
        'dueDate':order.required_date.isoformat() if order.required_date else None,
        'supplierId':str(order.supplier_profile_id or ''), 'supplierName':supplier.get('name', ''),
        'buyerUserId':order.buyer_user_id, 'buyerName':publication.buyer_name,
        'approvedById':review.approver_user_id if review else '', 'approvedByName':publication.approver_name,
        'approvedAt':review.reviewed_at.isoformat() if review and review.reviewed_at else None,
        'note':order.note,
        'lines':[{'id':str(line.pk), 'itemId':str(line.item_id) if line.item_id else None,
                  'code':line.item_code, 'name':line.item_name, 'specification':line.model, 'unit':line.unit,
                  'quantity':str(line.quantity), 'unitPrice':str(line.unit_price), 'amount':str(line.line_amount)} for line in lines],
    }
