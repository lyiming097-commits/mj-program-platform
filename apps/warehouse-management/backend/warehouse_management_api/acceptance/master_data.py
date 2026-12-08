from warehouse_management_api.inventory.models import InitialStockImportRow, InventoryLot
from warehouse_management_api.master_data.models import BarcodeRule, Material, MaterialCompanyProfile, MaterialTreeRelation, Warehouse, WarehouseLocation
from ..application.initial_stock_import import preview_initial_stock, confirm_initial_stock
from ..master_data.barcodes_service import generate_label
from ..application.errors import DomainError
from .catalog import MARKER, operation_key


def seed_master(data, actor,company):
    warehouses = {}
    for row in data["master"]["warehouses"]:
        warehouse, _ = Warehouse.objects.get_or_create(company=company,code=row["code"], defaults={
            "name": row["name"], "warehouse_type": row["type"], "location_description": row["location"],
            "capacity": str(row["capacity"]), "manager_name": row["manager"], "status": row["status"],
        })
        if warehouse.name != row["name"]:
            raise DomainError("验收仓库编码已被其他仓库使用；未覆盖已有记录", code="ACCEPTANCE_CONFLICT")
        warehouses[row["name"]] = warehouse
    locations = {}
    for row in data["master"]["locations"]:
        location, _ = WarehouseLocation.objects.get_or_create(warehouse=warehouses[row["warehouse"]], code=row["code"], defaults={
            "zone": row["zone"], "category": row["category"], "carrier": row["carrier"],
            "allocation_strategy": row["strategy"], "smart_features": row["smart"], "picking_route": row["route"],
            "capacity": str(row["capacity"]), "occupied": str(row["occupied"]), "status": row["status"],
        })
        locations[(row["warehouse"], row["code"])] = location
    materials = {}
    for row in data["master"]["materials"]:
        material, _ = Material.objects.get_or_create(code=row["code"], defaults={
            "name": row["name"], "category": row["category"], "specification": row["spec"], "unit": row["unit"],
        })
        if material.unit != row["unit"]:
            raise DomainError("验收物料单位与已有记录不一致；未覆盖已有记录", code="ACCEPTANCE_CONFLICT")
        from .catalog_fixture import bind_fixture
        bind_fixture(material)
        materials[row["code"]] = material
        MaterialCompanyProfile.objects.get_or_create(company=company, material=material,
            defaults={'default_warehouse': warehouses[row['defaultWarehouse']]})
    for row in data["inventory"]["productTree"]:
        for index, code in enumerate(row["children"]):
            MaterialTreeRelation.objects.get_or_create(parent_material=materials[row["code"]], component_material=materials[code], defaults={"sort_order": index})
    for row in data["master"]["barcodeRules"]:
        BarcodeRule.objects.get_or_create(company=company,barcode_type=row["type"], defaults={
            "prefix": row["prefix"], "format_pattern": row["format"], "scene": row["scene"],
            "template": row["template"], "binding_rule": row["binding"], "status": row["status"],
        })
    return warehouses, locations, materials


def seed_stock(data, warehouses, actor):
    stocks = {}
    for row in data["inventory"]["stock"]:
        cutoff = row["receivedDate"]
        batch = f"AC-{row['batch']}"
        company=warehouses[row["warehouse"]].company
        if InventoryLot.objects.filter(company=company,material__code=row["code"], batch_no=batch).exists():
            raise DomainError("验收批次已存在且初始化标记缺失；未覆盖库存", code="ACCEPTANCE_CONFLICT")
        job = preview_initial_stock({
            "companyId":str(company.pk),
            "warehouseId": warehouses[row["warehouse"]].pk, "balanceAsOfDate": cutoff,
            "fiscalYear": int(cutoff[:4]), "fiscalPeriod": int(cutoff[5:7]), "fileName": MARKER,
            "rows": [{"code": row["code"], "name": row["name"], "category": row["category"], "spec": row["spec"],
                      "unit": row["unit"], "locationCode": row["location"], "batchNo": batch,
                      "onHandQuantity": str(row["onHand"]), "lockedQuantity": str(row["locked"]),
                      "safetyQuantity": str(row["safety"]), "unitCost": str(row["unitCost"])}],
        }, actor=actor)
        if job.error_rows:
            raise DomainError("验收期初数据无效；所有初始化写入已回滚", code="ACCEPTANCE_CONFLICT")
        confirm_initial_stock(job.pk, actor=actor, key=operation_key(f"{company.pk}:{row['id']}"))
        balance = InitialStockImportRow.objects.get(import_job=job).applied_balance
        stocks[row["id"]] = balance
    for balance in stocks.values():
        generate_label("物料条码", "material", balance.material_id, actor=actor, company_id=balance.warehouse.company_id)
        generate_label("批次条码", "lot", balance.lot_id, actor=actor)
        generate_label("库位条码", "location", balance.location_id, actor=actor)
    return stocks
