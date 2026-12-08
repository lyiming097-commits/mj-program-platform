from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from ...attachments.storage import store_file
from ...demands.serializers import DemandInput
from ...demands.services import save_demand
from ..commerce import seed_commerce_order
from ...tasks.intake import receive_task, review_task
from ...tasks.queries import task_signature
from ..rebuild.common import validated

DATASET = "procurement-operation-scenarios-v1"
NOTE = "【开发场景】仅供开发调试，非真实合同、订单、发票或付款"


def identity(key):
    return uuid5(NAMESPACE_URL, DATASET + ":" + key)


class Scenarios:
    dataset = DATASET
    number_prefix = "DEV-SC-"
    title_marker = "【开发场景】"
    note = NOTE

    def identity(self, key):
        return uuid5(NAMESPACE_URL, self.dataset + ":" + key)

    def __init__(self, source, contexts, series, product):
        self.source, self.ctxs, self.series, self.product = source, contexts, series, product
        self.ledger = source["ledger"]
        self.today = timezone.localdate()
        self.due = self.today + timedelta(days=30)
        self.rows, self.paths, self.profiles, self.resources = [], [], [], {}

    def record(self, key, title, category, obj, operations, **extra):
        row = {
            "key": key, "title": title, "category": category,
            "model": obj._meta.label_lower, "id": str(obj.pk),
            "number": getattr(obj, "number", ""), "ledgerId": str(obj.ledger_id),
            "initialStatus": getattr(obj, "status", ""),
            "operations": operations, **extra,
        }
        self.rows.append(row)
        return obj

    def line(self, *, item=None, quantity=10, supply="make", due=None, **extra):
        item = item or self.product
        return {
            "itemId": str(item.pk), "itemCode": item.code, "itemName": item.name,
            "model": item.model, "unit": item.unit, "quantity": str(quantity),
            "supply": supply, "requestedDueDate": (due or self.due).isoformat(),
            "note": self.note, **extra,
        }

    def task(self, key, title, *, status="running", kind="sales", lines=None,
             ledger=None, due=None, category="tasks", operations=None):
        ledger, due = ledger or self.ledger, due or self.due
        lines = lines or [self.line(due=due)]
        buyer, manager = self.ctxs["purchaser"], self.ctxs["manager"]
        common = {
            "ledgerId": str(ledger.pk), "title": title + self.title_marker,
            "requesterUserId": buyer.user_id, "handlerUserId": self.ctxs["handler"].user_id,
            "requestedDueDate": due.isoformat(), "note": self.note + "；" + key, "lines": lines,
        }
        if kind == "sales":
            payload = {
                **common, "id": str(self.identity("sales:" + key)), "sourceApp": self.dataset,
                "externalDocumentId": key, "number": self.number_prefix + key.upper(),
                "salesUserId": buyer.user_id, "customerName": "开发场景客户（模拟）",
                "contractNumber": self.number_prefix + key.upper(), "projectName": title,
                "packagingMethod": "独立包装（模拟）", "orderType": "开发模拟",
                "warrantyPeriod": "12个月", "documentDate": self.today.isoformat(),
            }
            doc = seed_commerce_order(manager, payload)
        else:
            common.update(kind=kind, duplicateStockConfirmed=True)
            if kind == "purchase":
                from ...settings.resolver import effective_data
                options = effective_data(ledger.pk)["options"]
                department = buyer.departments[0] if buyer.departments else None
                if department is None:
                    raise ValueError("采购需求场景需要现有 Auth 部门")
                common.update(
                    detailMode="table",
                    departmentId=str(department.get("deptId") or department.get("id")),
                    demandType=next(r["label"] for r in options["demandTypes"] if r.get("enabled", True)),
                    materialType=next(r["label"] for r in options["materialTypes"] if r.get("enabled", True)),
                )
            doc = save_demand(buyer, validated(DemandInput, common))
            doc.source_app, doc.external_document_id = self.dataset, key
            doc.save(update_fields=["source_app", "external_document_id"])
        task = doc.task_links.get().task
        # Source material identity stays authoritative; task-level series uses
        # the existing configured purchasing responsibility, as in the v2 seed.
        task.products.update(series=self.series)
        task.reviews.update(source_signature=task_signature(task))
        if status != "pending_review":
            task = review_task(manager, task.pk, {
                "expectedVersion": task.row_version, "sourceSignature": task_signature(task),
                "decision": "return" if status == "returned" else "approve",
                "note": self.note + "；校对合同与交期" if status == "returned" else self.note,
                "assignments": [{"productId": str(p.pk), "purchaserUserId": buyer.user_id}
                                for p in task.products.all()],
            })
            if status in {"running", "partially_received"}:
                receipt = {"expectedVersion": task.row_version,
                    "sourceSignature": task_signature(task), "note": self.note}
                if status == "partially_received":
                    receipt["productIds"] = [str(task.products.order_by("line_no").first().pk)]
                task = receive_task(buyer, task.pk, receipt)
        return self.record(key, title, category, task,
            operations or ["查看来源", "查看流程详情"], demandId=str(doc.pk))

    def pdf(self, obj, kind, title, lines=()):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((45, 50), "DEVELOPMENT ONLY - NOT A VALID BUSINESS DOCUMENT", fontsize=12)
            page.insert_text((45, 90), title, fontname="china-s", fontsize=16)
            for index, text in enumerate([self.note, *lines]):
                page.insert_text((45, 130 + index * 24), str(text), fontname="china-s", fontsize=11)
            file = SimpleUploadedFile(title + "（开发模拟）.pdf", pdf.tobytes(), content_type="application/pdf")
        return store_file(self.ctxs["purchaser"], obj, kind, file, self.paths, content_type="application/pdf")
