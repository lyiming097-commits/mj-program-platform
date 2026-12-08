"""Warehouse-owned preparation of explicit procurement development mappings."""
from collections import Counter
from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction
from ..access.models import AppPermissionRule, AppConfigurationRevision
from ..companies.models import WarehouseCompany
from ..master_data.models import Material, MaterialCompanyProfile, Warehouse, WarehouseLocation
from ..integrations.procurement.client import ProcurementClient
from ..integrations.procurement.configuration import configure
from ..integrations.procurement.models import ProcurementConnection, ProcurementMaterialBinding
from .demo_catalog import initialize_demo_catalog
from .procurement_stock import prepare_stock

DATASET = "procurement-development-v1"


@transaction.atomic
def prepare(data, *, apply=False):
    if not settings.DEBUG or data.get("dataset") != DATASET or data.get("version") != 1:
        raise CommandError("仅允许本地 DEBUG 环境及版本化联调清单")
    report = initialize_demo_catalog(apply=False)
    if report["conflicts"]:
        raise CommandError("；".join(report["conflicts"]))
    for spec in data["materials"]:
        row = Material.objects.filter(code=spec["code"]).first()
        if row and (row.unit != spec["unit"] or row.status != "启用"):
            raise CommandError(f"仓储全局物料单位或状态冲突：{spec['code']}")
    if apply:
        initialize_demo_catalog(apply=True)
    ledgers = ProcurementClient().ledgers()
    counts, materials, bindings = Counter(), {}, []
    for spec in data["materials"]:
        row = Material.objects.filter(code=spec["code"]).first()
        if not row and apply:
            row = Material.objects.create(code=spec["code"], name=spec["name"], specification=spec["model"], unit=spec["unit"], category="采购联调（开发）")
            counts["materialsCreated"] += 1
        if row:
            if apply:
                from .catalog_fixture import bind_fixture
                bind_fixture(row)
            materials[spec["code"]] = row
    if apply:
        for p in data["employees"]:
            if "warehouse" in p["roles"]:
                _, new = AppPermissionRule.objects.get_or_create(permission="admin", scope_type="employee", target_id=p["id"],
                    defaults={"target_name": p["name"], "created_by": DATASET})
                if new:
                    revision, _ = AppConfigurationRevision.objects.get_or_create(key="permissions")
                    revision.revision += 1
                    revision.save()
    stock = None
    item_specs = {r["code"]: r for r in data.get("procurement", {}).get("items", [])}
    for spec in data["ledgers"]:
        company = WarehouseCompany.objects.filter(code=spec["companyCode"]).first()
        ledger = next((r for r in ledgers if r["code"] == spec["code"] and r["enabled"]), None)
        if not ledger or not company:
            if apply:
                raise CommandError(f"公司或有效采购账套不存在：{spec['code']}")
            bindings.append({"ledgerCode": spec["code"], "pending": True})
            continue
        connection = ProcurementConnection.objects.filter(company=company).first()
        incomplete = bool(connection and not connection.enabled and not connection.warehouse_ids and not connection.sources.exists())
        if connection and (str(connection.ledger_id) != ledger["id"] or (not connection.enabled and not incomplete)):
            raise CommandError(f"已有采购连接冲突或被停用，未覆盖：{company.code}")
        if company.status != "启用":
            raise CommandError(f"公司已停用：{company.code}")
        warehouse = Warehouse.objects.filter(company=company, code="DEV-PROC-WH").first()
        if warehouse and warehouse.status != "在用":
            raise CommandError(f"开发仓库已停用：{company.code}")
        if not warehouse and apply:
            warehouse = Warehouse.objects.create(company=company, code="DEV-PROC-WH", name="采购联调仓（开发）", warehouse_type="综合仓")
        if apply:
            if not connection or incomplete:
                connection = configure({"companyId": str(company.pk), "ledgerId": ledger["id"],
                    "warehouseIds": [str(warehouse.pk)], "enabled": True,
                    "expectedVersion": str(connection.version) if connection else "0"}, ledgers)
                counts["completedEmptyBindings"] += int(incomplete)
            # Preserve existing receive scopes. Stock and test receipts use an allowed warehouse.
            warehouse = Warehouse.objects.filter(company=company, pk__in=connection.warehouse_ids, status="在用").order_by("pk").first()
            if not warehouse:
                raise CommandError(f"已有连接没有有效允许仓库：{company.code}")
            location, _ = WarehouseLocation.objects.get_or_create(warehouse=warehouse, code="DEV-PROC-01", defaults={"zone": "采购联调（开发）"})
            if location.status != "在用":
                raise CommandError(f"开发库位已停用：{company.code}")
            for code, material in materials.items():
                MaterialCompanyProfile.objects.get_or_create(company=company, material=material, defaults={"default_warehouse": warehouse})
                item = item_specs.get(code)
                if not item or item["unit"] != material.unit:
                    raise CommandError(f"缺少明确采购物料映射：{code}")
                existing = ProcurementMaterialBinding.objects.filter(connection=connection, item_id=item["id"]).first()
                if existing and existing.material_id != material.pk:
                    raise CommandError(f"已有物料映射冲突：{code}")
                ProcurementMaterialBinding.objects.get_or_create(connection=connection, item_id=item["id"], defaults={
                    "material": material, "source_code": code, "source_unit": material.unit})
            if company.code == "mj":
                stock = prepare_stock(company, warehouse, location, materials, data)
        bindings.append({"companyCode": company.code, "companyId": str(company.pk), "ledgerCode": ledger["code"],
            "ledgerId": ledger["id"], "warehouseId": str(warehouse.pk) if warehouse else None})
    return {"dataset": DATASET, "applied": apply, "counts": dict(counts), "bindings": bindings, "stock": stock}
