"""Rebuild replaceable procurement catalog projections without resetting fact versions."""
from ...integrations.procurement.models import ProcurementConnection, ProcurementReadFact
from ...integrations.procurement.read_api import projections
from ...integrations.procurement.read_api.views import versioned_rows
from ..models import Warehouse


def rebuild_catalog_facts(deleted_ids):
    ProcurementReadFact.objects.filter(resource__in=('inventory','bindings'),
        payload__materialId__in=[str(value) for value in deleted_ids]).delete()
    counts = {}
    for connection in ProcurementConnection.objects.select_for_update().filter(enabled=True,company__status='启用'):
        warehouses = list(Warehouse.objects.filter(company=connection.company,pk__in=connection.warehouse_ids,status='在用').order_by('pk'))
        if not warehouses or {str(row.pk) for row in warehouses} != set(map(str,connection.warehouse_ids)):
            continue
        for resource in ('inventory','bindings'):
            rows = versioned_rows(connection,resource,getattr(projections,resource)(connection,warehouses))
            counts[resource] = counts.get(resource,0)+len(rows)
    return counts
