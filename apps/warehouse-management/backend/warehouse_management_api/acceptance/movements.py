
from ..application.inbound_posting import create_inbound, verify_arrival, assign_putaway, complete_inbound
from ..application.outbound_posting import create_outbound, approve_outbound, post_outbound, archive_outbound, ship_sales
from ..application.production_receipt import receive_production
from ..application.purchase_receipt import receive_purchase
from ..application.requisition_posting import save_requisition, prepare_requisition, post_requisition
from ..source_documents.services.sales_pushes import load_delivery_pushes
from ..application.sales_shipments import prepare_sales_shipment
from django.utils import timezone
from ..application.common import business_time
from .catalog import MARKER, operation_key as base_key


def seed_movements(data, warehouses, locations, materials, stocks, sources, actor, day):
    company=next(iter(warehouses.values())).company
    operation_key=lambda label:base_key(f"{company.pk}:{label}")
    date = day.isoformat()
    raw = warehouses["原材料一库"]
    finished = warehouses["成品库"]
    order = sources[data["sources"]["purchaseOrders"][0]["id"]]
    receive_purchase(order.pk, {"companyId":str(company.pk),"date": date, "note": MARKER, "lines": [{
        "lineId": order.lines.first().pk, "warehouseId": raw.pk,
        "locationId": locations[(raw.name, "A-03-02")].pk, "quantity": "5", "unitCost": "18.6000",
    }]}, actor=actor, key=operation_key("purchase"))
    task = sources[data["sources"]["productionTasks"][0]["id"]]
    receive_production(task.pk, {"companyId":str(company.pk),"date": date, "note": MARKER, "warehouseId": finished.pk,
        "locationId": locations[(finished.name, "C-02-04")].pk,
        "lines": [{"lineId": task.output_lines.first().pk, "quantity": "5", "unitCost": "32.0000"}]}, actor=actor, key=operation_key("production"))
    sales = sources[data["sources"]["salesRequests"][0]["id"]]
    load_delivery_pushes(sales, [{'pushNo':'AC-SALES-PUSH', 'pushedAt':business_time(date).isoformat(),
        'lines':[{'sourceLineId':sales.lines.first().source_line_id,'quantity':'5'}]}], actor=actor)
    shipment = sales.delivery_pushes.get().outbound_order
    approve_outbound(shipment.pk, actor=actor, version=shipment.updated_at)
    shipment.refresh_from_db()
    prepare_sales_shipment(shipment.pk, {'companyId':str(company.pk),'lines':[
        {'id':str(shipment.lines.get().pk),'balanceId':str(stocks['ST-008'].pk)}]},actor=actor,version=shipment.updated_at)
    post_outbound(shipment.pk,actor=actor,key=operation_key('sales'))
    feeding_task = sources[data["sources"]["productionTasks"][1]["id"]]
    draft = save_requisition({"companyId":str(company.pk),"taskId": feeding_task.pk, "warehouseId": raw.pk, "date": date,
        "note": MARKER, "receiverName": "王师傅", "lines": [{"feedingLineId": feeding_task.feeding_lines.first().pk,
        "balanceId": stocks["ST-001"].pk, "preparedQuantity": "5"}]}, actor=actor, version=None)
    draft = prepare_requisition(draft.pk,actor=actor,version=draft.revision)
    post_requisition(draft.pk, actor=actor, key=operation_key("requisition"),version=draft.revision,
        payload={'companyId':str(company.pk),'lines':[{'id':str(draft.lines.get().pk),'actualQuantity':'5','unissuedReason':'分批领料'}]})
    save_requisition({"companyId":str(company.pk),"taskId": feeding_task.pk, "warehouseId": raw.pk, "date": date, "note": MARKER,
        "receiverName": "王师傅", "lines": [{"feedingLineId": feeding_task.feeding_lines.first().pk,
        "balanceId": stocks["ST-001"].pk}]}, actor=actor, version=None)

    def inbound(index, stamp, state):
        kind = "其他入库"
        doc = create_inbound({"companyId":str(company.pk),"inboundType": kind, "warehouseId": raw.pk, "date": stamp,
            "partyName": "嘉兴精密外协" if kind == "委外入库" else "装配车间 B", "note": MARKER,
            "lines": [{"materialId": materials["RM-1008"].pk, "quantity": "2",
                       "batchNo": f"AC-{stamp}-{index:03}", "unitCost": "18.6"}]}, actor=actor)
        if state:
            verify_arrival(doc.pk, {"lines": [{"id": line.pk, "actualQuantity": "2"} for line in doc.lines.all()]}, actor=actor, version=doc.updated_at.isoformat())
            doc.refresh_from_db()
        if state >= 2:
            assign_putaway(doc.pk, {"assigneeName": "李强", "lines": [{"id": line.pk,
                "locationId": locations[(raw.name, "A-03-02")].pk} for line in doc.lines.all()]}, actor=actor, version=doc.updated_at.isoformat())
        if state >= 3:
            complete_inbound(doc.pk, actor=actor, key=operation_key(f"inbound:{stamp}:{index}"))

    def outbound(index, stamp, state):
        doc = create_outbound({"companyId":str(company.pk),"warehouseId": finished.pk, "date": stamp, "targetName": "客户服务部",
            "note": MARKER, "lines": [{"balanceId": stocks["ST-008"].pk, "quantity": "1"}]}, actor=actor)
        if state:
            approve_outbound(doc.pk, actor=actor, version=doc.updated_at.isoformat())
            doc.refresh_from_db()
        if state >= 2:
            post_outbound(doc.pk, actor=actor, key=operation_key(f"outbound:{stamp}:{index}"))
            doc.refresh_from_db()
        if state >= 3:
            archive_outbound(doc.pk, actor=actor, version=doc.updated_at.isoformat())

    # Explicit source receipts above count towards today's prototype density.
    for index in range(18):
        inbound(index, date, index % 4)
        outbound(index, date, index % 4)
    for index, stamp in enumerate(("2026-09-08", "2026-09-09", "2026-09-11"), 100):
        inbound(index, stamp, 3)
        outbound(index, stamp, 3)
