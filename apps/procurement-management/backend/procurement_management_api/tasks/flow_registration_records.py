"""Preparation history owns its files independently of the node chat list."""
from collections import defaultdict

from ..shared.serializers import record


def preparation_records(task, node_records, person_name, *, scope=None):
    from ..warehouse.finished_inbounds.services import representation
    from ..warehouse_sync.reservations.stock_identity import registration_keys
    from ..warehouse_sync.reservations.models import WarehouseReservationOwner
    rows = task.preparation_registrations.order_by('created_at')
    dispatch_rows = task.finished_inbound_dispatches.all()
    owners = WarehouseReservationOwner.objects.filter(task=task, owner_key__startswith='stock:')
    if scope is not None:
        product_id, split_key = scope
        rows = rows.filter(task_product_id=product_id, split_key=split_key)
        dispatch_rows = dispatch_rows.filter(registration__in=rows)
        owners = owners.filter(product_id=product_id, split_key=split_key)
    dispatches = {row.registration_id: representation(row) for row in dispatch_rows}
    registrations = list(rows)
    keys = registration_keys(registrations)
    reserved = set(owners.values_list('owner_key', flat=True))
    attachments = defaultdict(dict)
    for node in node_records.get("purchase", []):
        registration_id = (node.get("resultObject") or {}).get("registrationId")
        if registration_id:
            for file in node.get("attachments", []):
                attachments[str(registration_id)][file["id"]] = file
    return [{**record(row), "handlerName": person_name(row.handler_user_id), "warehouseDispatch": dispatches.get(row.pk),
             "warehouseReservationKey": keys.get(row.pk, '') if keys.get(row.pk) in reserved else '',
             "attachments": list(attachments[str(row.pk)].values())}
            for row in registrations]
