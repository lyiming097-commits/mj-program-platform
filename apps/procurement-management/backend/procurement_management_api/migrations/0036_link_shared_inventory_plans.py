"""Preserve historical references; only authoritative identities can be linked.

Placeholder facts are deliberately inactive and zero. Only the warehouse API
can publish current quantities. Ambiguous plans remain unlinked and block the
material's next stock arrangement until reconciliation.
"""
from datetime import datetime, timezone
from django.db import migrations


def link_plans(apps, schema_editor):
    label = 'procurement_management_api'
    Fact = apps.get_model(label, 'WarehouseInventoryFact')
    Binding = apps.get_model(label, 'WarehouseSyncBinding')
    Material = apps.get_model(label, 'WarehouseObjectBinding')
    Reservation = apps.get_model(label, 'InventoryReservation')
    Transfer = apps.get_model(label, 'InventoryTransferRequest')
    db = schema_editor.connection.alias
    for Model, field in ((Reservation, 'inventory_snapshot'), (Transfer, 'source_snapshot')):
        plans = Model.objects.using(db).filter(status='planned', warehouse_fact=None).select_related(field + '__item')
        for plan in plans:
            old = getattr(plan, field)
            if not old or old.source_app != 'warehouse-management':
                continue
            binding = Binding.objects.using(db).filter(ledger_id=old.ledger_id).first()
            if not binding or old.warehouse_external_id not in [str(value) for value in binding.warehouse_ids]:
                continue
            matches = list(Material.objects.using(db).filter(ledger_id=old.ledger_id, company_id=binding.company_id,
                kind='material', target_id=old.item_id, unit=old.item.unit))
            if len(matches) != 1 or not matches[0].external_id.isdigit():
                continue
            material = matches[0]
            if Material.objects.using(db).filter(kind='material', external_id=material.external_id).exclude(target_id=old.item_id).exists():
                continue
            # Several versions of the same position in one disposition cannot
            # be silently treated as one plan.
            if Model is Reservation and plans.filter(disposition_id=plan.disposition_id,
                    inventory_snapshot__warehouse_external_id=old.warehouse_external_id,
                    inventory_snapshot__item_id=old.item_id).count() != 1:
                continue
            fact, _ = Fact.objects.using(db).get_or_create(company_external_id=binding.company_id,
                warehouse_external_id=old.warehouse_external_id, material_external_id=material.external_id,
                defaults={'company_name': binding.company_id, 'warehouse_name': old.warehouse_name,
                    'item_id': old.item_id, 'item_code': old.item.code, 'item_name': old.item.name, 'unit': old.item.unit,
                    'qualified_on_hand': 0, 'reserved_quantity': 0, 'pending_inspection_quantity': 0,
                    'is_current': False, 'allocatable': False, 'content_signature': 'pending-authoritative-read',
                    'as_of': datetime(1970, 1, 1, tzinfo=timezone.utc), 'created_by_user_id': 'migration:shared-inventory'})
            if fact.item_id != old.item_id or fact.unit != old.item.unit:
                continue
            if Model is Reservation and Reservation.objects.using(db).filter(disposition_id=plan.disposition_id, warehouse_fact=fact).exists():
                continue
            Model.objects.using(db).filter(pk=plan.pk).update(warehouse_fact=fact)


class Migration(migrations.Migration):
    dependencies = [('procurement_management_api', '0035_warehouse_fact_quantity_constraint')]
    operations = [migrations.RunPython(link_plans, migrations.RunPython.noop)]
