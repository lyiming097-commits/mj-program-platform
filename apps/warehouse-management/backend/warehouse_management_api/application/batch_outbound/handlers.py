"""Dispatch to the existing domain commands; never implement a second posting path."""
from ..common import check_version
from ..outbound_posting import create_outbound, approve_outbound, post_outbound, archive_outbound
from ..sales_shipments import prepare_sales_shipment
from ..requisition_preparation import save_requisition, prepare_requisition, post_requisition, transition_requisition
from ..transfer_posting import create_transfer, transition_transfer, dispatch_transfer, receive_transfer


def sales(stage, row, doc, *, actor):
    if stage == 'prepare':
        return prepare_sales_shipment(doc.pk, row, actor=actor, version=row['version'])
    return outbound(stage, row, doc, actor=actor)


def outbound(stage, row, doc, *, actor):
    if stage == 'create':
        return create_outbound(row, actor=actor)
    if stage == 'approve':
        return approve_outbound(doc.pk, actor=actor, version=row['version'])
    if stage == 'post':
        # The legacy single-record post command has no version parameter.
        # The batch holds the document row before this check and posting.
        check_version(doc, row['version'])
        return post_outbound(doc.pk, actor=actor, key=row['key'])
    return archive_outbound(doc.pk, actor=actor, version=row['version'])


def production(stage, row, doc, *, actor):
    if stage in ('create', 'save'):
        return save_requisition(row, actor=actor, version=None if stage == 'create' else row['version'])
    if stage == 'prepare':
        return prepare_requisition(doc.pk, actor=actor, version=row['version'])
    if stage == 'post':
        return post_requisition(doc.pk, actor=actor, key=row['key'], version=row['version'], payload=row)
    return transition_requisition(doc.pk, stage, actor=actor, version=row['version'])


def transfer(stage, row, doc, *, actor):
    if stage == 'create':
        return create_transfer(row, actor=actor)
    command = {'dispatch': dispatch_transfer, 'receive': receive_transfer}.get(stage)
    if command:
        return command(doc.pk, actor=actor, key=row['key'], version=row['version'], company_id=row['companyId'], **({'zero_cost_confirmed': row.get('zeroCostConfirmed',False)} if stage == 'receive' else {}))
    return transition_transfer(doc.pk, stage, actor=actor, key=row['key'], version=row['version'], company_id=row['companyId'])


HANDLERS = {'sales': sales, 'production': production, 'transfer': transfer, 'other': outbound}
