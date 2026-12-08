from uuid import NAMESPACE_URL, uuid5
from django.conf import settings
from django.core.management.base import CommandError
from ...application.actor import Actor
from ...companies.models import WarehouseCompany
from ...master_data.models import Warehouse, WarehouseLocation
from ...integrations.procurement.models import ProcurementConnection

DATASET = "procurement-warehouse-development-v2"
NOTE = "【开发模拟】采购仓储联调；非真实订单、成本或付款"


def key(value):
    return str(uuid5(NAMESPACE_URL, DATASET + ":" + value))


def scope(data):
    if not settings.DEBUG or data.get("dataset") != DATASET or data.get("version") != 2:
        raise CommandError("仅允许 DEBUG 环境及版本化联调清单")
    company = WarehouseCompany.objects.get(code="mj", status="启用")
    warehouse = Warehouse.objects.get(company=company, code="WH-001", status="在用")
    location = (
        WarehouseLocation.objects.filter(warehouse=warehouse, status="在用")
        .order_by("pk")
        .first()
    )
    connection = ProcurementConnection.objects.get(company=company, enabled=True)
    if (
        not location
        or str(connection.ledger_id) != data["ledgerId"]
        or str(warehouse.pk) not in list(map(str, connection.warehouse_ids))
    ):
        raise CommandError("迈杰账套或仓库范围无效")
    user = data["people"]["purchaser"]
    return (
        company,
        warehouse,
        location,
        connection,
        Actor(user, "联调办理（开发模拟）", user, "联调办理（开发模拟）"),
    )
