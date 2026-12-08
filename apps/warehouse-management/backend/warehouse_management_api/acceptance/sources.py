from warehouse_management_api.source_documents.models import ProductionTask, PurchaseOrder, SalesRequest
from ..application.errors import DomainError
from ..source_documents.services.snapshots import load_source_snapshot


def seed_sources(data, warehouses, materials, actor):
    company=next(iter(warehouses.values())).company
    result = {}

    def lines(rows, quantity_field, baseline_field=None):
        return [{"sourceLineId": row["id"], "materialId": materials[row["code"]].pk,
                 quantity_field: str(row["quantity"]),
                 **({baseline_field: str(row.get("historicalReceived", 0))} if baseline_field else {})} for row in rows]

    def load(kind, model, field, number, payload):
        if model.objects.filter(company=company,**{field: number}).exists():
            raise DomainError(f"来源单据 {number} 已存在；未覆盖已有业务来源", code="ACCEPTANCE_CONFLICT")
        result[number] = load_source_snapshot(kind, {**payload,"companyId":str(company.pk)}, actor=actor)

    for row in data["sources"]["purchaseOrders"]:
        load("purchase", PurchaseOrder, "document_no", row["id"], {
            "documentNo": row["id"], "taskNo": row["taskNo"], "supplierName": row["supplier"],
            "orderDate": row["date"], "dueDate": row["dueDate"], "buyerName": row["buyer"],
            "sourceApprovalFlag": True, "sourceClosedFlag": False, "note": row["note"],
            "warehouseIds": [warehouses["原材料一库"].pk],
            "lines": lines(row["lines"], "orderedQuantity", "historicalReceivedQuantity"),
        })
    for row in data["sources"]["productionTasks"]:
        load("production", ProductionTask, "task_no", row["id"], {
            "taskNo": row["id"], "workshopName": row["workshop"], "taskDate": row["date"],
            "dueDate": row["dueDate"], "ownerName": row["owner"], "sourceValid": row["sourceValid"], "sourceDocumentStatus":"已下达", "releasedDate":row["date"],
            "lines": lines(row["lines"], "plannedQuantity", "historicalQualifiedReceivedQuantity"),
            "feedingLines": lines(row["feedingLines"], "plannedQuantity"),
        })
    for row in data["sources"]["salesRequests"]:
        payload = {"requestNo": row["id"], "salesOrderNo": row["salesOrderNo"],
                   "customerName": row["customer"], "applicantName": row["applicant"],
                   "requestDate": row["date"], "currentApprovalStatus": row["approvalStatus"],
                   "revision": row["revision"], "lines": lines(row["lines"], "requestedQuantity")}
        if row["approver"]:
            payload["approval"] = {"status": row["approvalStatus"], "approverName": row["approver"],
                                   "decidedAt": row["approvalDate"].replace(" ", "T") + ":00+08:00", "opinion": row["approvalOpinion"]}
        load("sales", SalesRequest, "request_no", row["id"], payload)
    return result
