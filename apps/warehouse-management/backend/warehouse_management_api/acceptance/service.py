from django.conf import settings
from django.db import transaction

from warehouse_management_api.inventory.models import InitialStockImport, InventoryBalance, InventoryLedgerEntry
from warehouse_management_api.master_data.models import Material, Warehouse
from warehouse_management_api.operations.models import InboundOrder, OutboundOrder
from ..configuration.catalog import seed_configuration
from ..inventory.locking import lock_command
from ..application.errors import DomainError
from .catalog import MARKER, prototype_data
from .master_data import seed_master, seed_stock
from .movements import seed_movements
from .operations import seed_operations
from .sources import seed_sources


def acceptance_status(*, company):
    return {
        "dataset": MARKER,
        "companyId":str(company.pk),
        "initialized": InitialStockImport.objects.filter(company=company,file_name=MARKER, status="已导入").exists(),
        "warehouses": Warehouse.objects.filter(company=company).count(), "materials": Material.objects.all().count(),
        "balances": InventoryBalance.objects.filter(warehouse__company=company).count(), "inbound": InboundOrder.objects.filter(company=company).count(),
        "outbound": OutboundOrder.objects.filter(company=company).count(), "ledger": InventoryLedgerEntry.objects.filter(warehouse__company=company).count(),
    }


@transaction.atomic
def initialize_acceptance(*, actor, day, company):
    if not settings.DEBUG:
        raise DomainError("验收数据命令仅允许本地 DEBUG 环境", code="LOCAL_ONLY")
    lock_command("local_acceptance", f"{company.pk}:{MARKER}")
    if acceptance_status(company=company)["initialized"]:
        return {**acceptance_status(company=company), "created": False}
    data = prototype_data()
    seed_configuration(company=company)
    warehouses, locations, materials = seed_master(data, actor,company)
    stocks = seed_stock(data, warehouses, actor)
    sources = seed_sources(data, warehouses, materials, actor)
    seed_movements(data, warehouses, locations, materials, stocks, sources, actor, day)
    seed_operations(warehouses, locations, stocks, actor, day)
    return {**acceptance_status(company=company), "created": True}
