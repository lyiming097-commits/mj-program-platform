"""Keep the approved manual input sets separate from the full API snapshot contract."""
from ...operations.models import InboundOrder, OutboundOrder, TransferOrder
from ...source_documents.field_snapshots import BusinessLineSnapshot


HEADER_FIELDS = ('source_document_type_name', 'document_category', 'summary', 'purpose', 'department_name',
                 'salesperson_name', 'acceptor_name', 'custodian_name', 'issuer_name', 'receiver_name')
LINE_FIELDS = tuple(field.name for field in BusinessLineSnapshot._meta.fields) + ('project_name',)
KEEP = {
    'other-inbound': {
        'header': ('department_name', 'salesperson_name', 'acceptor_name', 'custodian_name'),
        'line': ('auxiliary_unit', 'planned_unit_price', 'planned_amount', 'planning_mode', 'line_note'),
    },
    'other-outbound': {
        'header': ('purpose', 'department_name', 'salesperson_name', 'issuer_name', 'receiver_name'),
        'line': ('project_name', 'auxiliary_attribute', 'planning_mode', 'line_note'),
    },
    'transfer': {
        'header': ('department_name', 'salesperson_name', 'acceptor_name', 'custodian_name'),
        'line': ('auxiliary_attribute', 'auxiliary_unit', 'conversion_rate', 'auxiliary_quantity',
                 'planned_unit_price', 'planned_amount', 'line_note'),
    },
}
SPECS = (
    (InboundOrder, 'other-inbound', {'inbound_type': '其他入库'},
     ('purchase_order', 'production_task', 'outsourced_order'),
     ('purchase_order_line', 'production_output_line', 'outsourced_order_line', 'original_issue_line')),
    (OutboundOrder, 'other-outbound', {'outbound_type': '其他出库'},
     ('production_requisition', 'production_task', 'sales_request', 'sales_delivery_push', 'sales_approval', 'transfer_order', 'outsourced_receipt'),
     ('production_feeding_line', 'production_requisition_line', 'sales_request_line', 'sales_delivery_push_line', 'transfer_order_line', 'outsourced_feeding_line')),
    (TransferOrder, 'transfer', {}, (), ()),
)


def conflict_reason(document, profile, lines, header_links, line_links):
    links = [name for name in header_links if getattr(document, name + '_id') is not None]
    links += [f'line#{line.pk}.{name}' for line in lines for name in line_links if getattr(line, name + '_id') is not None]
    if profile == 'other-inbound' and document.purchase_returns.exists():
        links.append('purchase_returns')
    if profile == 'other-outbound' and hasattr(document, 'purchase_return'):
        links.append('purchase_return')
    # source_display/source_document_id are optional manual explanation fields;
    # actual upstream line identities are not part of that manual convention.
    links += [f'line#{line.pk}.source_line_id' for line in lines if line.source_line_id]
    if links:
        return '业务类型与真实来源关联冲突：' + ', '.join(links)
    return ''


def obsolete_values(instance, profile, *, line=False):
    candidates = LINE_FIELDS if line else HEADER_FIELDS
    keep = KEEP[profile]['line' if line else 'header']
    fields = {field.name: field for field in instance._meta.fields}
    result = {}
    for name in candidates:
        if name in keep or name not in fields:
            continue
        field = fields[name]
        empty = None if field.null else ''
        value = getattr(instance, name)
        if value != empty:
            result[name] = {'from': value, 'to': empty}
    return result
