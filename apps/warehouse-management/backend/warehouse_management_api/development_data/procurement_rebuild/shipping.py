"""Sales UUIDs identify task products; actual posted stock provides issue facts."""

from django.core.management.base import CommandError
from django.db import transaction
from ...source_documents.models import SalesRequest
from ...source_documents.services.snapshots import load_source_snapshot
from ...integrations.procurement.models import ProcurementMaterialBinding
from ...inventory.models import InventoryBalance
from ...application.common import business_time
from ...application.outbound_posting import approve_outbound, post_outbound
from ...application.sales_shipments import prepare_sales_shipment
from .common import scope, key, NOTE


@transaction.atomic
def prepare(data):
    company, warehouse, location, connection, actor = scope(data)
    result = []
    for row in data["finished"]:
        material = ProcurementMaterialBinding.objects.get(
            connection=connection, item_id=row["itemId"]
        ).material
        number = "DV2-SALE-" + row["id"]
        existing = SalesRequest.objects.filter(
            company=company, request_no=number
        ).first()
        if existing:
            doc = existing.delivery_pushes.get().outbound_order
            if not doc.stock_posted or str(doc.receipt_token) != key(number + ":post"):
                raise CommandError("联调出库已被人工修改或尚未完成")
            result.append(
                {"id": str(doc.pk), "sourceLineId": row["id"], "posted": True}
            )
            continue
        source = load_source_snapshot(
            "sales",
            {
                "companyId": str(company.pk),
                "requestNo": number,
                "salesOrderNo": number,
                "sourceDocumentId": row["taskId"],
                "sourceValid": True,
                "requestDate": data["day"],
                "customerName": "联调客户（开发模拟）",
                "currentApprovalStatus": "已通过",
                "approval": {
                    "status": "已通过",
                    "approverName": "联调审批（开发模拟）",
                    "opinion": NOTE,
                },
                "lines": [
                    {
                        "sourceLineId": row["id"],
                        "materialId": str(material.pk),
                        "requestedQuantity": row["quantity"],
                    }
                ],
                "deliveryPushes": [
                    {
                        "pushNo": number + "-P",
                        "pushedAt": business_time(data["day"]).isoformat(),
                        "note": NOTE,
                        "lines": [
                            {"sourceLineId": row["id"], "quantity": row["quantity"]}
                        ],
                    }
                ],
            },
            actor=actor,
        )
        doc = source.delivery_pushes.get().outbound_order
        if doc.stock_posted:
            if str(doc.receipt_token) != key(number + ":post"):
                raise ValueError("联调出库已被人工修改")
        else:
            doc = approve_outbound(doc.pk, actor=actor, version=doc.updated_at)
            balance = InventoryBalance.objects.get(
                warehouse=warehouse,
                material=material,
                on_hand_quantity__gte=row["quantity"],
            )
            doc = prepare_sales_shipment(
                doc.pk,
                {
                    "companyId": str(company.pk),
                    "lines": [
                        {"id": str(line.pk), "balanceId": str(balance.pk)}
                        for line in doc.lines.all()
                    ],
                },
                actor=actor,
                version=doc.updated_at,
            )
            doc = post_outbound(doc.pk, actor=actor, key=key(number + ":post"))
        result.append(
            {"id": str(doc.pk), "sourceLineId": row["id"], "posted": doc.stock_posted}
        )
    return {"outbounds": result}
