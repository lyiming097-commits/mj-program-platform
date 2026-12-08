"""Explicit, additive local demo catalog from the final prototype snapshot."""
import json
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, transaction

from ..application.errors import DomainError
from ..companies.models import WarehouseCompany
from ..configuration.catalog import seed_configuration
from ..inventory.locking import lock_command
from ..master_data.models import Warehouse, WarehouseLocation


DATASET = "warehouse-prototype-catalog-v1"


def demo_catalog_data():
    return json.loads((Path(__file__).parent / "fixtures" / "demo_catalog.json").read_text(encoding="utf-8"))


def _preview(data):
    pending = {"companies": 0, "warehouses": 0, "locations": 0}
    conflicts = []
    companies, warehouses = {}, {}
    for row in data["companies"]:
        company = WarehouseCompany.objects.filter(code=row["code"]).first()
        companies[row["code"]] = company
        if company is None:
            pending["companies"] += 1
            if WarehouseCompany.objects.filter(name=row["name"]).exists():
                conflicts.append(f"公司 {row['name']} 已使用其他编码，请先核对；不自动合并归属")
        elif company.name != row["name"]:
            conflicts.append(f"公司编码 {row['code']} 已被 {company.name} 使用；不覆盖原名称")
    for row in data["warehouses"]:
        company = companies[row["companyCode"]]
        warehouse = Warehouse.objects.filter(company=company, code=row["code"]).first() if company else None
        warehouses[(row["companyCode"], row["code"])] = warehouse
        if warehouse is None:
            pending["warehouses"] += 1
            if company and company.status != "启用":
                conflicts.append(f"公司 {company.name} 已停用，不能补建仓库")
            if company and Warehouse.objects.filter(company=company, name=row["name"]).exists():
                conflicts.append(f"公司 {company.name} 的仓库 {row['name']} 已使用其他编码")
        elif warehouse.name != row["name"]:
            conflicts.append(f"仓库编码 {row['companyCode']}/{row['code']} 已被 {warehouse.name} 使用")
    for row in data["locations"]:
        warehouse = warehouses[(row["companyCode"], row["warehouseCode"])]
        if not warehouse or not WarehouseLocation.objects.filter(warehouse=warehouse, code=row["code"]).exists():
            pending["locations"] += 1
            company = companies[row["companyCode"]]
            if company and company.status != "启用":
                conflicts.append(f"公司 {company.name} 已停用，不能补建库位")
    return {
        "dataset": DATASET, "preview": True,
        "totals": {key: len(data[key]) for key in pending}, "toCreate": pending,
        "companies": [{"code": row["code"], "name": row["name"]} for row in data["companies"]],
        "conflicts": conflicts,
    }


def initialize_demo_catalog(*, apply=False):
    if not settings.DEBUG:
        raise DomainError("演示资料初始化仅允许本地 DEBUG 环境", code="LOCAL_ONLY")
    data = demo_catalog_data()
    if not apply:
        return _preview(data)
    try:
        return _apply(data)
    except IntegrityError:
        raise DomainError("演示资料与并发修改发生冲突，整批已回滚；请重新预览", code="DEMO_CATALOG_CONFLICT") from None


@transaction.atomic
def _apply(data):
    lock_command("local_demo_catalog", DATASET)
    # Lock existing roots before checking their identity or creating children.
    list(WarehouseCompany.objects.select_for_update().filter(code__in=[row["code"] for row in data["companies"]]).order_by("pk"))
    list(Warehouse.objects.select_for_update().filter(company__code__in=[row["code"] for row in data["companies"]]).order_by("pk"))
    report = _preview(data)
    if report["conflicts"]:
        raise DomainError("；".join(report["conflicts"]), code="DEMO_CATALOG_CONFLICT")
    companies, warehouses = {}, {}
    created = {"companies": 0, "warehouses": 0, "locations": 0}
    for row in data["companies"]:
        company, new = WarehouseCompany.objects.get_or_create(code=row["code"], defaults={
            "name": row["name"], "short_name": row["shortName"], "status": row["status"],
        })
        if new:
            seed_configuration(company=company)
            created["companies"] += 1
        companies[row["code"]] = company
    for row in data["warehouses"]:
        warehouse, new = Warehouse.objects.get_or_create(company=companies[row["companyCode"]], code=row["code"], defaults={
            "name": row["name"], "warehouse_type": row["warehouseType"],
            "location_description": row["locationDescription"], "capacity": row["capacity"],
            "manager_name": row["managerName"], "status": row["status"],
        })
        created["warehouses"] += int(new)
        warehouses[(row["companyCode"], row["code"])] = warehouse
    for row in data["locations"]:
        _, new = WarehouseLocation.objects.get_or_create(
            warehouse=warehouses[(row["companyCode"], row["warehouseCode"])], code=row["code"], defaults={
                "zone": row["zone"], "category": row["category"], "carrier": row["carrier"],
                "allocation_strategy": row["allocationStrategy"], "smart_features": row["smartFeatures"],
                "picking_route": row["pickingRoute"], "capacity": row["capacity"],
                "occupied": row["occupied"], "status": row["status"],
            },
        )
        created["locations"] += int(new)
    return {**report, "preview": False, "created": created}
