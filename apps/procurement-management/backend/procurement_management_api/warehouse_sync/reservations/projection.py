"""Project material readiness separately from actual final issue consumption."""
from decimal import Decimal
from .models import WarehouseReservationOwner, WarehouseReservationCommand, ACTIVE
from .state import representation
from .stock_identity import registration_keys
from ...shared.reading import read_rows


def task_facts(task, *, scope=None, visible_product_ids=None):
    owners = WarehouseReservationOwner.objects.filter(task=task)
    commands = WarehouseReservationCommand.objects.filter(task=task, status__in=ACTIVE)
    if scope is not None:
        product_id, split_key = scope
        owners = owners.filter(product_id=product_id, split_key=split_key)
    if visible_product_ids is not None:
        owners = owners.filter(product_id__in=visible_product_ids)
    return {'warehouseReservations': [row.facts for row in owners.order_by('created_at', 'pk')],
        'reservationCommands': [representation(row) if visible_product_ids is None else {
            'reservationCommandId': str(row.pk), 'reservationStatus': row.status}
            for row in commands.order_by('created_at')]}


def ready_quantity(owner):
    """Final-use holds are ready once confirmed; transfer stock must arrive first.

    Warehouse consumedQuantity includes historical issues across replacements.
    It remains ready after remaining holds are released, without counting any
    transfer dispatch or adding the same issued quantity to held stock again.
    """
    consumed = max(Decimal(0), Decimal(owner.facts.get('consumedQuantity', '0')))
    held = sum((max(Decimal(0), Decimal(row.get('heldQuantity', '0')))
                for row in owner.facts.get('allocations', []) if row.get('kind') == 'outbound'), Decimal(0))
    return consumed + (held if owner.status == 'active' else Decimal(0))


def stock_plan(product, split_key, registrations):
    owners = [row for row in read_rows(product, "reservation_owners", WarehouseReservationOwner.objects.filter(
        product=product, split_key=split_key, owner_key__startswith='stock:'))
        if row.split_key == split_key and row.owner_key.startswith('stock:')]
    keys = {row.owner_key for row in owners}
    rows = [row for row in registrations if row.action == 'stock']
    registrations_by_key = registration_keys(rows, commands=getattr(product, '_read_stock_commands', None))
    # Old local plans still occupy task demand until reconciled. They cannot
    # become ready without a real receipt, and must not be counted twice after
    # historical reconciliation creates their matching warehouse owners.
    legacy = sum((row.quantity for row in rows if registrations_by_key[row.pk] not in keys), Decimal(0))
    # Keep consumed demand in the quota; only true released demand can be planned
    # again. Registration rows remain immutable historical evidence.
    planned = sum((Decimal(row.facts.get('consumedQuantity', '0')) if row.status in ('cancelled','pending-disposal')
        else max(Decimal(0), Decimal(row.facts.get('requestedQuantity', '0'))
        - Decimal(row.facts.get('releasedQuantity', '0'))) for row in owners), Decimal(0))
    return {'planned': planned + legacy, 'ready': sum((ready_quantity(row) for row in owners), Decimal(0)),
        'legacyQuantity': legacy}


def disposition_consumed(disposition):
    row = WarehouseReservationOwner.objects.filter(ledger_id=disposition.ledger_id, owner_key='bom:'+disposition.source_key).first()
    return Decimal(row.facts.get('consumedQuantity', '0')) if row else Decimal(0)
