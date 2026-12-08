"""Compare production plans by their identity across BOM rounds."""
from ..bom.disposition_services import disposition_source
from ..bom.models import MaterialDisposition
from ..production.models import ProductionOrder
from ..purchases.models import PurchaseOrderLine
from ..shared.errors import require


def require_changed_plan(lines, items):
    requested = [(disposition_source(lines[str(row['runLineId'])]), row) for row in items]
    previous = {(row.source_key, row.action): row for row in MaterialDisposition.objects.filter(
        source_key__in=[key for key, _ in requested])}
    for key, row in requested:
        old = previous.get((key, row['action']))
        if not old or old.quantity != row['quantity'] or old.extra_stock_quantity != row['extraStockQuantity']:
            return
    ids = [row.pk for row in previous.values()]
    production = set(ProductionOrder.objects.filter(disposition_id__in=ids).exclude(
        status='cancelled').values_list('disposition_id', flat=True))
    outsourcing = {row.disposition_id: row for row in PurchaseOrderLine.objects.filter(
        disposition_id__in=ids).exclude(order__status='cancelled').select_related('order')}
    for key, row in requested:
        old = previous[key, row['action']]
        if row['action'] == 'production':
            if old.pk not in production:
                return
        elif row['action'] == 'outsource':
            intent = old.pre_purchases.filter(status='active', kind='outsource').first()
            if not intent or intent.required_date != row['requiredDate']:
                return
        else:
            purchase = outsourcing.get(old.pk)
            if not purchase or (purchase.order.supplier_profile_id, purchase.unit_price, purchase.order.required_date) != (
                row['supplierProfileId'], row['unitPrice'], row['requiredDate']):
                return
    require(False, '所选生产计划已登记且内容未变化，请选择待办理物料；历史备注请通过编辑执行登记更正。',
            code='PREPARATION_UNCHANGED', status=409)
