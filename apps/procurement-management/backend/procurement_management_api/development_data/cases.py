"""Identified development examples, executed through normal procurement commands."""
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.core.management.base import CommandError
from django.db import transaction

from ..access.queries import AccessContext, roles_for
from ..bom.models import BomRun
from ..bom.serializers import ConfirmInput
from ..bom.services import calculate, confirm
from ..catalogs.models import Item, Ledger, SupplierLedgerProfile
from ..demands.models import DemandDocument
from ..demands.serializers import DemandInput
from ..demands.services import save_demand
from ..org_client import get_auth_organization_snapshot
from ..purchases import services as purchases
from ..purchases.models import PurchaseOrder
from ..purchases.serializers import PurchaseInput, AllocationsInput
from ..tasks.intake import review_task, receive_task
from ..tasks.queries import task_signature
from ..warehouse.models import WarehouseFeedback
from ..warehouse.publications import dispatch
from .repair import DATASET


def validated(serializer, payload):
    value = serializer(data=payload)
    value.is_valid(raise_exception=True)
    return value.validated_data


def contexts(data):
    deps, employees, revision = get_auth_organization_snapshot()
    result = {}
    for role in ('manager', 'purchaser', 'handler', 'sales'):
        person = next(p for p in data['employees'] if role in p['roles'])
        user = person['id']
        ctx = AccessContext(user, user, False, False, roles_for(user, deps, employees), deps, employees, revision)
        ctx.employee(user, business=True)
        result[role] = ctx
    return result


def marker(case):
    return DATASET + ':' + case


def case_document(case):
    return DemandDocument.objects.filter(source_app=DATASET, external_document_id=marker(case)).first()


def make_demand(data, ctxs, case, code, *, receive):
    existing = case_document(case)
    if existing:
        return existing, False
    spec = data['cases']
    item = Item.objects.get(code=code)
    payload = {'ledgerId': str(Ledger.objects.get(code=spec['ledgerCode']).pk), 'kind': 'internal',
        'title': {'bom-stock': 'BOM 与库存匹配', 'purchase-receipts': '外购分两次入库', 'manual': '待人工审批与接收'}[case] + '（开发联调）',
        'requesterUserId': ctxs['sales'].user_id, 'handlerUserId': ctxs['handler'].user_id,
        'requestedBuyerUserId': ctxs['purchaser'].user_id, 'requestedDueDate': spec['dueDate'],
        'note': marker(case) + '；开发模拟，保留原型产品身份',
        'lines': [{'itemId': str(item.pk), 'itemName': item.name, 'unit': item.unit,
                   'quantity': spec['quantity'], 'supply': item.default_supply}]}
    doc = save_demand(ctxs['purchaser'], validated(DemandInput, payload))
    doc.source_app, doc.external_document_id = DATASET, marker(case)
    doc.source_snapshot = {'developmentDataset': DATASET, 'case': case, 'simulated': True}
    doc.save(update_fields=['source_app', 'external_document_id', 'source_snapshot'])
    if receive:
        task = doc.task_links.get().task
        task = review_task(ctxs['manager'], task.pk, {'expectedVersion': task.row_version,
            'sourceSignature': task_signature(task), 'decision': 'approve',
            'assignments': [{'productId': p.pk, 'purchaserUserId': ctxs['purchaser'].user_id} for p in task.products.all()]})
        receive_task(ctxs['purchaser'], task.pk, {'expectedVersion': task.row_version,
            'sourceSignature': task_signature(task),
            'note': marker(case)})
    return doc, True


def describe(doc):
    task = doc.task_links.get().task
    return {'demandId': str(doc.pk), 'demandNumber': doc.number, 'taskId': str(task.pk),
            'taskNumber': task.number, 'status': task.status, 'marker': doc.external_document_id}


@transaction.atomic
def prepare_cases(data, *, apply=False):
    if not apply:
        cases = {key: describe(doc) if (doc := case_document(key)) else {'pending': True}
                 for key in ('bom-stock', 'purchase-receipts', 'manual')}
        purchase = cases['purchase-receipts']
        if not purchase.get('pending'):
            order = PurchaseOrder.objects.filter(allocations__task_id=purchase['taskId']).first()
            if order:
                purchase.update(orderId=str(order.pk), orderNumber=order.number, orderLineId=str(order.lines.get().pk))
        return {'applied': False, 'cases': cases}
    ctxs, spec = contexts(data), data['cases']
    # The per-ledger lock serializes concurrent reruns before checking fixed markers.
    Ledger.objects.select_for_update(no_key=True).get(code=spec['ledgerCode'])
    bom_doc, new = make_demand(data, ctxs, 'bom-stock', spec['bomProductCode'], receive=True)
    task = bom_doc.task_links.get().task
    if new:
        run = calculate(ctxs['purchaser'], {'taskProductId': task.products.get().pk, 'expectedVersion': task.row_version})
        line = run.lines.filter(source_type='buy').first()
        if not line:
            raise CommandError('联调 BOM 没有外购物料，请核对版本化清单')
        confirm(ctxs['purchaser'], run.pk, validated(ConfirmInput, {'expectedVersion': run.row_version,
            'note': marker('bom-stock'), 'items': [{'runLineId': str(line.pk), 'action': 'purchase', 'quantity': str(line.quantity)}]}))
    purchase_doc, new = make_demand(data, ctxs, 'purchase-receipts', spec['purchaseProductCode'], receive=True)
    purchase_task = purchase_doc.task_links.get().task
    if new:
        product = purchase_task.products.get()
        profile = SupplierLedgerProfile.objects.order_by('supplier__code').first()
        if not profile:
            raise CommandError('联调账套没有供应商资料')
        payload = {'ledgerId': str(purchase_task.ledger_id), 'kind': 'purchase', 'purpose': 'task',
            'supplierProfileId': str(profile.pk), 'buyerUserId': ctxs['purchaser'].user_id,
            'approverUserId': ctxs['manager'].user_id, 'requiredDate': spec['dueDate'],
            'note': marker('purchase-receipts') + '；开发模拟成本单价 1',
            'lines': [{'itemId': str(product.item_id), 'itemName': product.item_name, 'unit': product.unit,
                       'quantity': spec['quantity'], 'unitPrice': '1'}]}
        order = purchases.save_purchase(ctxs['purchaser'], validated(PurchaseInput, payload))
        order = purchases.allocate(ctxs['purchaser'], order.pk, validated(AllocationsInput, {
            'expectedVersion': order.row_version, 'items': [{'orderLineId': str(order.lines.get().pk),
            'taskId': str(purchase_task.pk), 'taskProductId': str(product.pk), 'quantity': spec['quantity']}]}))
        order = purchases.generate_contract(ctxs['purchaser'], order.pk, {'expectedVersion': order.row_version})
        order = purchases.submit(ctxs['purchaser'], order.pk, {'expectedVersion': order.row_version, 'contractId': order.generated_contract_id})
        order = purchases.review(ctxs['manager'], order.pk, {'expectedVersion': order.row_version,
            'contractId': order.generated_contract_id, 'decision': 'approve', 'note': marker('purchase-receipts')})
        order = purchases.place_order(ctxs['purchaser'], order.pk, {'expectedVersion': order.row_version, 'contractId': order.generated_contract_id})
        dispatch(ctxs['purchaser'], {'key': str(uuid5(NAMESPACE_URL, marker('dispatch'))), 'items': [{
            'orderId': str(order.pk), 'expectedVersion': order.row_version, 'contractId': str(order.ordered_contract_id),
            'lineIds': [str(order.lines.get().pk)]}]})
    manual, _ = make_demand(data, ctxs, 'manual', spec['bomProductCode'], receive=False)
    order = PurchaseOrder.objects.get(allocations__task=purchase_task)
    return {'applied': True, 'cases': {'bom-stock': describe(bom_doc), 'purchase-receipts': {
        **describe(purchase_doc), 'orderId': str(order.pk), 'orderNumber': order.number,
        'orderLineId': str(order.lines.get().pk)}, 'manual': describe(manual)}}


def verify_cases(data):
    results = prepare_cases(data)
    if any(value.get('pending') for value in results['cases'].values()):
        raise CommandError('固定联调案例尚未创建')
    doc = case_document('bom-stock')
    task = doc.task_links.get().task
    preview = calculate(contexts(data)['purchaser'], {'taskProductId': task.products.get().pk,
        'expectedVersion': task.row_version}, preview=True)
    if not preview['canConfirm'] or not BomRun.objects.filter(task_product__task=task, confirmed_at__isnull=False).exists():
        raise CommandError('联调 BOM 拆料未完成或当前数据不可用')
    if not any(Decimal(row['availableOwnQuantity']) > 0 for row in preview['lines']):
        raise CommandError('联调 BOM 尚未读取到真实仓储库存')
    purchase_task = case_document('purchase-receipts').task_links.get().task
    order = PurchaseOrder.objects.get(allocations__task=purchase_task)
    fact = WarehouseFeedback.objects.filter(order_line=order.lines.get(), is_current=True).first()
    if not fact or fact.received_quantity != Decimal('10') or fact.qualified_quantity != Decimal('10'):
        raise CommandError('两次入库事实尚未完整回传，预期累计 10')
    fields = ('itemCode', 'unit', 'quantity', 'availableOwnQuantity', 'availableOtherQuantity', 'shortageQuantity', 'suggestedAction')
    results['bom'] = {'canConfirm': preview['canConfirm'], 'lines': [{key: row[key] for key in fields} for row in preview['lines']]}
    results['receipts'] = {'orderId': str(order.pk), 'receivedQuantity': str(fact.received_quantity),
        'qualifiedQuantity': str(fact.qualified_quantity), 'source': fact.source_app,
        'postedQuantity': fact.source_snapshot.get('postedQuantity')}
    return results
