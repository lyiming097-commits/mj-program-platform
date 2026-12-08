"""Idempotent receipts post stock through the existing warehouse commands."""

from decimal import Decimal
from django.core.management.base import CommandError
from django.db import transaction
from ...application.source_receiving import register_receiving
from ...application.inbound_quality import inspect_receipt
from ...application.inbound_posting import assign_putaway, complete_inbound
from ...integrations.procurement.client import ProcurementClient
from ...integrations.procurement.importer import apply_source
from ...integrations.procurement.models import ProcurementMaterialBinding
from ...source_documents.services.snapshots import load_source_snapshot
from ...operations.models import InboundOrder
from .common import scope, key, NOTE, DATASET


def validate_posted(doc, marker):
    if not doc.stock_posted or doc.note != NOTE + " " + marker:
        raise CommandError("联调收货已被人工修改或尚未完成：" + marker)


def receive(kind, source, lines, data, marker):
    company, warehouse, location, connection, actor = scope(data)
    token = key(marker + ":receive")
    existing = InboundOrder.objects.filter(registration_token=token).first()
    if existing:
        validate_posted(existing, marker)
        return existing
    docs = register_receiving(
        kind,
        source.pk,
        {
            "companyId": str(company.pk),
            "date": data["day"],
            "warehouseId": str(warehouse.pk),
            "locationId": str(location.pk),
            "revision": str(source.revision),
            "note": NOTE + " " + marker,
            "lines": [
                {
                    "lineId": str(line.pk),
                    "quantity": str(qty),
                    "unitCost": "1",
                    "batchNo": "DEV-V2-" + key(marker)[:12],
                }
                for line, qty in lines
            ],
        },
        actor=actor,
        key=token,
    )
    for doc in docs:
        if kind == "purchase":
            doc = inspect_receipt(
                doc.pk,
                {
                    "companyId": str(company.pk),
                    "version": doc.updated_at.isoformat(),
                    "lines": [
                        {
                            "id": str(line.pk),
                            "actualQuantity": str(line.actual_quantity),
                            "acceptedQuantity": str(line.actual_quantity),
                            "rejectedQuantity": "0",
                            "note": NOTE,
                        }
                        for line in doc.lines.all()
                    ],
                },
                actor=actor,
            )
        doc = assign_putaway(
            doc.pk,
            {
                "companyId": str(company.pk),
                "assigneeName": actor.name,
                "assigneeUserId": actor.user_id,
                "lines": [
                    {"id": str(line.pk), "locationId": str(location.pk)}
                    for line in doc.lines.all()
                ],
            },
            actor=actor,
            version=doc.updated_at,
        )
        doc = complete_inbound(
            doc.pk, actor=actor, key=key(marker + ":post"), version=doc.updated_at
        )
    return docs[0]


def purchases(data):
    _, _, _, connection, _ = scope(data)
    result = []
    execution = [row for row in data["orders"] if row["case"] == "execution"]
    partial = (
        max(execution, key=lambda r: Decimal(r["quantity"])) if execution else None
    )
    for row in data["orders"]:
        # Fetch via official API after procurement commit, outside the write transaction.
        remote = ProcurementClient().source(row["id"])
        if remote.get("note") != NOTE:
            raise CommandError("拒绝办理未标记的采购来源")
        with transaction.atomic():
            binding = apply_source(connection.pk, remote)
            if binding.status != "ready":
                raise CommandError("采购来源未就绪：" + binding.error)
            if row["case"] == "execution" and row != partial:
                continue
            qty = Decimal(row["quantity"])
            if row["case"] == "execution":
                qty = (qty / 2).quantize(Decimal(".0001"))
            parent = binding.purchase_order
            line = parent.lines.get(source_line_id=row["lineId"])
            # Complete-case receipts are split into two real batches.
            amounts = [qty] if row["case"] == "execution" else [qty / 2, qty - qty / 2]
            for index, amount in enumerate(amounts):
                marker = DATASET + ":purchase:" + row["lineId"] + ":" + str(index)
                doc = receive("purchase", parent, [(line, amount)], data, marker)
                result.append(
                    {
                        "id": str(doc.pk),
                        "lineId": row["lineId"],
                        "quantity": str(amount),
                    }
                )
    return {"receipts": result}


def production(data, *, finished=False):
    company, warehouse, location, connection, actor = scope(data)
    rows = (
        data["finished"]
        if finished
        else [row for row in data["production"] if row["case"] == "closeout"]
    )
    result = []
    for row in rows:
        marker = (
            DATASET
            + (":" + "finished" if finished else ":production")
            + ":"
            + row["id"]
        )
        existing = InboundOrder.objects.filter(
            registration_token=key(marker + ":receive")
        ).first()
        if existing:
            validate_posted(existing, marker)
            result.append(
                {
                    "id": str(existing.pk),
                    "sourceLineId": row["id"],
                    "quantity": row["quantity"],
                }
            )
            continue
        material = ProcurementMaterialBinding.objects.get(
            connection=connection, item_id=row["itemId"]
        ).material
        with transaction.atomic():
            parent = load_source_snapshot(
                "production",
                {
                    "companyId": str(company.pk),
                    "taskNo": "DV2-" + row["id"],
                    "sourceDocumentId": row.get("taskId", row.get("orderId")),
                    "sourceValid": True,
                    "taskDate": data["day"],
                    "dueDate": data["due"],
                    "sourceDocumentStatus": "已下达",
                    "workshopName": (
                        "联调装配（开发模拟）" if finished else "联调车间（开发模拟）"
                    ),
                    "note": NOTE,
                    "lines": [
                        {
                            "sourceLineId": row["id"],
                            "materialId": str(material.pk),
                            "plannedQuantity": row["quantity"],
                            "unit": material.unit,
                        }
                    ],
                },
                actor=actor,
            )
            line = parent.output_lines.get()
            doc = receive(
                "production_output",
                parent,
                [(line, Decimal(row["quantity"]))],
                data,
                marker,
            )
            result.append(
                {
                    "id": str(doc.pk),
                    "sourceLineId": row["id"],
                    "quantity": row["quantity"],
                }
            )
    return {"receipts": result}
