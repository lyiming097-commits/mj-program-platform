"""Separate write boundaries for a purchase document and its logical contract.

The existing aggregate/contract-version storage stays compatible with execution,
settlement and historical clients. Contract writers never change purchasing facts.
"""
from ..access.permissions import visible_purchases, require_purchase_writer
from ..audit.services import log
from ..shared.errors import require
from ..shared.services import get_locked, touch
from .draft_services import save_purchase, editable, participants
from .material_policy import policy_transaction
from .serializers import HeaderInput


def purchase_data(order):
    return {
        'expectedVersion': order.row_version, 'ledgerId': order.ledger_id,
        'kind': order.kind, 'purpose': order.purpose,
        'supplierProfileId': order.supplier_profile_id,
        'buyerUserId': order.buyer_user_id, 'approverUserId': order.approver_user_id,
        'requiredDate': order.required_date, 'header': dict(order.header), 'note': order.note,
        'lines': [{'id': line.pk, 'itemId': line.item_id, 'itemCode': line.item_code,
                   'itemName': line.item_name, 'model': line.model, 'brand': line.brand,
                   'unit': line.unit, 'quantity': line.quantity, 'unitPrice': line.unit_price,
                   'extraStockQuantity': line.extra_stock_quantity,
                   'dispositionId': line.disposition_id, 'requestedDueDate': line.required_date,
                   'note': line.note} for line in order.lines.order_by('line_no')],
    }


def require_order_unchanged(order, data):
    current = purchase_data(order)
    keys = ('supplierProfileId', 'buyerUserId', 'requiredDate', 'note')
    same = all(data.get(key) == current[key] for key in keys)
    old = {str(line['id']): line for line in current['lines']}
    line_keys = ('itemId', 'model', 'unit', 'quantity', 'extraStockQuantity', 'unitPrice', 'note')
    same = same and len(data['lines']) == len(old)
    for row in data['lines']:
        previous = old.get(str(row.get('id')))
        same = same and previous is not None and all(row.get(key) == previous[key] for key in line_keys)
        if previous is not None:
            same = same and (row.get('requestedDueDate', data.get('requiredDate')) or data.get('requiredDate')) == (previous['requestedDueDate'] or current['requiredDate'])
            same = same and row.get('dispositionId', previous['dispositionId']) == previous['dispositionId']
    name = '委外单' if order.kind == 'outsource' else '采购单'
    require(same, f'{name}信息不能在合同中修改，请使用“编辑{name}”',
            code='PURCHASE_DOCUMENT_READONLY', status=409)


def order_document(order):
    """A purchase document contains purchasing facts only, never contract fields."""
    from ..shared.serializers import wire
    data = purchase_data(order)
    for key in ('approverUserId', 'header', 'expectedVersion'):
        data.pop(key)
    return wire({'id': order.pk, 'number': order.number, 'version': order.row_version,
                 'status': 'cancelled' if order.status == 'cancelled' else 'made', **data})


def locked(ctx, pk, version):
    ctx.require_business()
    order = get_locked(visible_purchases(ctx), pk, version)
    require_purchase_writer(ctx, order)
    require(order.ledger.enabled, '账套已停用')
    require(order.kind in {'purchase', 'outsource'}, '单据类型不支持独立编辑', status=409)
    editable(order)
    return order


@policy_transaction
def save_order_document(ctx, pk, data):
    order = locked(ctx, pk, data['expectedVersion'])
    require(order.contract_source != 'supplier_upload', '已绑定供应商合同原件，请先核对原件，不能直接修改采购单', status=409)
    current = purchase_data(order)
    rows = {str(row['id']): row for row in data['lines']}
    require(len(rows) == len(data['lines']) and set(rows) == {str(row['id']) for row in current['lines']},
            '采购物料和数量已按来源冻结，增删或调整数量请撤销后重新制单', status=409)
    from ..catalogs.models import SupplierLedgerProfile
    from ..settings.policy import require_supplier
    from ..shared.services import find
    from ..supplier_relations.supply_validation import require_supplied_items
    profile = find(SupplierLedgerProfile, data['supplierProfileId'])
    require_supplier(order.ledger_id, profile.supplier_id)
    # Recheck every persisted line on every save, including an unchanged supplier
    # and legacy/direct documents. Allocations are not the complete line set.
    require_supplied_items(profile, [{'lineId': str(row['id']), 'itemId': row['itemId'],
        'itemCode': row['itemCode'], 'itemName': row['itemName'], 'unit': row['unit']}
        for row in current['lines']], kind=order.kind, lock=True)
    for row in current['lines']:
        updated = rows[str(row['id'])]
        row.update(unitPrice=updated['unitPrice'], requestedDueDate=updated['requestedDueDate'], note=updated['note'])
    for key in ('supplierProfileId', 'buyerUserId', 'note'):
        current[key] = data[key]
    current['requiredDate'] = min(row['requestedDueDate'] for row in current['lines'])
    # save_purchase validates identities, allocations, supplier, permissions and
    # invalidates only the current contract pointer; historical versions survive.
    order = save_purchase(ctx, current, pk, document_part='order')
    log(ctx, order, 'edit_purchase_document')
    return order


@policy_transaction
def save_contract_draft(ctx, pk, data):
    order = locked(ctx, pk, data['expectedVersion'])
    from .material_policy import freeze_order
    from .templates import freeze_template
    freeze_order(ctx, order)
    previous_header = dict(order.header)
    previous_approver = order.approver_user_id
    # Only explicit contract fields are accepted; snapshots remain authoritative.
    fields = set(HeaderInput().fields)
    order.header = {**previous_header, **{key: value for key, value in data['header'].items() if key in fields}}
    if 'lineNotes' in data:
        notes = {str(row['id']): row['note'] for row in data['lineNotes']}
        line_ids = {str(pk) for pk in order.lines.values_list('pk', flat=True)}
        require(len(notes) == len(data['lineNotes']) and set(notes) <= line_ids,
                '合同物料备注包含重复或不属于当前单据的明细', status=409)
        # Explicit empty strings clear a contract remark. Omitted lines retain
        # their saved override, or continue inheriting the document's remark.
        order.header['contractLineNotes'] = {**previous_header.get('contractLineNotes', {}), **notes}
    order.approver_user_id = data['approverUserId']
    participants(ctx, order, validate_approver=previous_approver != order.approver_user_id)
    freeze_template(order, previous_header)
    order.generated_contract = None
    order.reviews.filter(status__in=['pending', 'approved']).update(status='invalidated')
    touch(order, ctx)
    log(ctx, order, 'edit_contract_draft')
    return order
