from django.db import transaction
from ..companies.scope import validate_payload_company
from ..application.errors import DomainError
from .common import get_object, require_state


@transaction.atomic
def delete_draft(model, pk, payload, states):
    if model._meta.model_name == 'transferorder':
        from .transfer_posting import locked_transfer
        doc = locked_transfer(pk, payload.get('companyId'), 'delete')
    else:
        doc = get_object(model, pk, lock=True)
    validate_payload_company(payload, doc)
    from ..inventory.reservations.readiness import document_allocations
    if document_allocations(doc):
        raise DomainError('采购备料单据须使用取消或拆分操作，不能删除预留追溯', code='RESERVATION_LINKED', status_code=409)
    if any(getattr(doc, field, False) for field in ('stock_posted', 'dispatched', 'received', 'outbound_order_id')):
        raise DomainError('已记账作业不能删除', code='POSTED_DOCUMENT_IMMUTABLE', status_code=409)
    require_state(doc, states)
    doc.delete()
