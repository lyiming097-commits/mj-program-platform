"""Two fixed receipt batches; reruns verify posted documents without reposting."""
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from django.core.management.base import CommandError
from django.db import transaction
from django.db.models import Sum

from ..application.actor import Actor
from ..application.source_receiving import register_receiving
from ..application.inbound_quality import inspect_receipt
from ..application.inbound_posting import assign_putaway, complete_inbound
from ..integrations.procurement.models import ProcurementSourceBinding
from ..inventory.models import InventoryLedgerEntry
from ..master_data.models import Warehouse, WarehouseLocation
from ..operations.models import InboundOrder
from .procurement_data import DATASET


def prepare_source(data, *, apply=False):
    """Reconcile only the marked case through the same importer as the worker."""
    from ..integrations.procurement.client import ProcurementClient
    from ..integrations.procurement.importer import apply_source
    from ..integrations.procurement.models import ProcurementConnection
    case = data['caseResults']['cases']['purchase-receipts']
    source = ProcurementClient().source(case['orderId'])
    if DATASET + ':purchase-receipts' not in source.get('note', ''):
        raise CommandError('拒绝同步未标记的历史采购单据')
    connection = ProcurementConnection.objects.get(ledger_id=source['ledgerId'], enabled=True)
    if apply:
        binding = apply_source(connection.pk, source)
        if binding.status != 'ready':
            raise CommandError('联调采购来源未就绪：' + binding.error)
    return {'applied': apply, 'orderId': source['id'], 'companyId': str(connection.company_id)}


@transaction.atomic
def prepare_receipts(data, *, apply=False):
    case = data.get('caseResults', {}).get('cases', {}).get('purchase-receipts')
    if not case:
        raise CommandError('缺少采购原生命令生成的明确联调单据标识')
    binding = ProcurementSourceBinding.objects.select_related('connection__company', 'purchase_order').filter(order_id=case['orderId']).first()
    if not binding or not binding.purchase_order_id or binding.status != 'ready':
        raise CommandError('采购来源尚未通过正式同步导入仓储')
    if DATASET + ':purchase-receipts' not in binding.source_snapshot.get('note', ''):
        raise CommandError('拒绝办理未标记的历史采购单据')
    company = binding.connection.company
    warehouse = Warehouse.objects.filter(company=company, pk__in=binding.connection.warehouse_ids, status='在用').order_by('pk').first()
    location = WarehouseLocation.objects.get(warehouse=warehouse, code='DEV-PROC-01')
    line = binding.purchase_order.lines.get(source_line_id=case['orderLineId'])
    person = next(p for p in data['employees'] if 'warehouse' in p['roles'])
    actor = Actor(person['id'], person['name'], person['id'], person['name'])
    results = []
    for index, quantity in enumerate(('4', '6'), 1):
        marker = DATASET + ':receipt-' + str(index)
        key = str(uuid5(NAMESPACE_URL, marker + ':register'))
        doc = InboundOrder.objects.filter(registration_token=key).first()
        if doc:
            if (doc.purchase_order_id != binding.purchase_order_id or not doc.stock_posted
                    or doc.lines.get().actual_quantity != Decimal(quantity) or marker not in doc.note):
                raise CommandError('联调收货单已被人工修改或未完成，请核对原单后续跑')
        elif apply:
            docs = register_receiving('purchase', binding.purchase_order_id, {'companyId': str(company.pk),
                'date': '2026-11-02', 'warehouseId': str(warehouse.pk), 'locationId': str(location.pk),
                'note': marker + '；开发模拟', 'revision': str(binding.purchase_order.revision),
                'lines': [{'lineId': str(line.pk), 'quantity': quantity, 'unitCost': '1',
                           'batchNo': 'DEV-PROC-RECEIPT-' + str(index)}]}, actor=actor, key=key)
            doc = docs[0]
            doc = inspect_receipt(doc.pk, {'companyId': str(company.pk), 'version': doc.updated_at.isoformat(),
                'lines': [{'id': str(row.pk), 'actualQuantity': quantity, 'acceptedQuantity': quantity,
                           'rejectedQuantity': '0', 'note': marker} for row in doc.lines.all()]}, actor=actor)
            doc = assign_putaway(doc.pk, {'companyId': str(company.pk), 'assigneeName': actor.name,
                'assigneeUserId': actor.user_id, 'lines': [{'id': str(row.pk), 'locationId': str(location.pk)}
                                                       for row in doc.lines.all()]}, actor=actor, version=doc.updated_at)
            doc = complete_inbound(doc.pk, actor=actor, key=str(uuid5(NAMESPACE_URL, marker + ':post')))
        results.append({'id': str(doc.pk) if doc else None, 'number': doc.document_no if doc else None,
                        'quantity': quantity, 'posted': bool(doc and doc.stock_posted), 'marker': marker})
    ids = [r['id'] for r in results if r['id']]
    posted = InventoryLedgerEntry.objects.filter(inbound_order_line__inbound_order_id__in=ids).aggregate(total=Sum('quantity_delta'))['total'] or Decimal(0)
    if apply and posted != Decimal('10'):
        raise CommandError(f'联调入库流水异常：{posted}，预期累计 10')
    return {'applied': apply, 'companyId': str(company.pk), 'warehouseId': str(warehouse.pk),
            'inbounds': results, 'postedQuantity': str(posted)}
