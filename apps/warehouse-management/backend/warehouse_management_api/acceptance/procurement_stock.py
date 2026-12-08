"""Seed identified stock through normal receipt and inventory posting commands."""
from ..application.actor import Actor
from ..application.inbound_posting import create_inbound, verify_arrival, assign_putaway, complete_inbound
from ..operations.models import InboundOrder
from uuid import NAMESPACE_URL, uuid5

DATASET = "procurement-development-v1"


def prepare_stock(company, warehouse, location, materials, data):
    marker = DATASET + ":initial-stock"
    existing = InboundOrder.objects.filter(company=company, source_document_id=marker).first()
    actor_spec = next(p for p in data["employees"] if "warehouse" in p["roles"])
    actor = Actor(actor_spec["id"], actor_spec["name"], actor_spec["id"], actor_spec["name"])
    if existing:
        if not existing.stock_posted:
            raise ValueError("开发期初入库单被人工修改或未完成，请核对原单")
        return {"id": str(existing.pk), "number": existing.document_no, "preserved": True}
    product_codes = {p["code"] for p in data["products"]}
    # Alternate normal stock, partial stock and no stock; do not force all demands to be sufficient.
    specs = sorted((p for p in data["materials"] if p["code"] not in product_codes), key=lambda p: p["code"])
    lines = [{"materialId": str(materials[p["code"]].pk), "quantity": "20" if i % 3 == 0 else "3",
              "unit": p["unit"], "unitCost": "1", "batchNo": "DEV-PROC-V1", "locationId": str(location.pk)}
             for i, p in enumerate(specs) if i % 3 != 2]
    if not lines:
        return None
    doc = create_inbound({"key": str(uuid5(NAMESPACE_URL, marker + ":create")), "companyId": str(company.pk), "warehouseId": str(warehouse.pk),
        "inboundType": "其他入库", "sourceDocumentId": marker, "sourceDisplay": "联调期初库存（开发模拟）",
        "note": marker + "；成本 1 仅用于开发联调", "date": "2026-11-02", "lines": lines}, actor=actor)
    doc = verify_arrival(doc.pk, {"companyId": str(company.pk), "lines": [
        {"id": str(line.pk), "actualQuantity": str(line.actual_quantity)} for line in doc.lines.all()]}, actor=actor, version=doc.updated_at)
    doc = assign_putaway(doc.pk, {"companyId": str(company.pk), "assigneeName": actor.name, "assigneeUserId": actor.user_id,
        "lines": [{"id": str(line.pk), "locationId": str(location.pk)} for line in doc.lines.all()]}, actor=actor, version=doc.updated_at)
    doc = complete_inbound(doc.pk, actor=actor, key=str(uuid5(NAMESPACE_URL, marker + ":post")))
    return {"id": str(doc.pk), "number": doc.document_no, "preserved": False}
