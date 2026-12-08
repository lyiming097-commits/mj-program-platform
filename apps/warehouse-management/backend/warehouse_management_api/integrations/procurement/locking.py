"""Configuration and source import share company → connection lock order."""
from ...companies.models import WarehouseCompany
from .models import ProcurementConnection


def lock_connection(connection_id):
    from ...master_data.categories.numbering import lock_catalog
    lock_catalog()
    company_id=ProcurementConnection.objects.values_list('company_id',flat=True).get(pk=connection_id)
    WarehouseCompany.objects.select_for_update().get(pk=company_id)
    return ProcurementConnection.objects.select_for_update().select_related('company').get(pk=connection_id)
