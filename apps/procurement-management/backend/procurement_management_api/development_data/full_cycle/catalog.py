from datetime import timedelta
from copy import deepcopy

from django.core.management.base import CommandError
from django.utils import timezone

from ...catalogs.models import Item, Ledger, ProductSeries, Supplier, SupplierLedgerProfile
from ...audit.services import log
from ...shared.imports import import_snapshots, source_key
from ..commerce import seed_commerce_order
from ...settings.services import _lock_global
from ...settings.models import GlobalProcurementSettings
from ...settings.resolver import invalidate_read_cache
from ...tasks.intake import review_task, receive_task
from ...tasks.queries import task_signature
from ..sample_categories import sample_category_rule
from .common import DATASET, LEDGER_CODE, NOTE, CASE_LABELS, identity


def prepare_catalog(source, ctxs):
    buyer = ctxs["purchaser"]
    subject = source["subject"]
    ledger = Ledger.objects.create(id=identity("ledger"), code=LEDGER_CODE,
        name="采购闭环联调（模拟）", subject_id="development:" + str(identity("ledger")),
        subject_snapshot={"developmentDataset": DATASET, "subject": subject}, created_by_user_id=DATASET)
    series = ProductSeries.objects.create(id=identity("series"), code="DEV-PROC-CYCLE",
        name="闭环联调产品（模拟）", default_purchaser_user_id=buyer.user_id, created_by_user_id=DATASET)
    settings = _lock_global()
    if settings is None:
        settings = GlobalProcurementSettings(key="global", created_by_user_id=DATASET)
    before = deepcopy(settings.data)
    rules = settings.data.setdefault("productRules", {}).setdefault("categoryPurchasers", [])
    rules.append(sample_category_rule(series, buyer.user_id))
    settings.row_version += 1
    settings.save()
    invalidate_read_cache()
    log(ctxs["manager"], settings, "development-dataset-prepare", {
        "developmentDataset": DATASET, "before": before, "after": settings.data})
    supplier = Supplier.objects.create(id=identity("supplier"), code="DEV-PROC-CYCLE",
        name="闭环联调供应商（模拟）", contact_name="联调联系人", contact_phone="开发模拟",
        address=NOTE, created_by_user_id=DATASET)
    profile = SupplierLedgerProfile.objects.create(ledger=ledger, supplier=supplier,
        settlement_snapshot={"developmentDataset": DATASET, "bankAccount": "SIMULATED-NO-BANK-ACCOUNT"},
        created_by_user_id=DATASET)
    p = source["product"]
    item = Item.objects.filter(code=p["kingdeeCode"], unit=p["unit"]).first()
    if item and (not item.enabled or item.default_supply != "make"):
        raise CommandError("采购侧同编码产品已停用或供给方式不同，未覆盖现有档案")
    if not item:
        item = Item.objects.create(code=p["kingdeeCode"], unit=p["unit"], name=p["name"],
            model=p.get("model", ""), external_item_id=str(p["id"]), series=series,
            kind="finished", default_supply="make", created_by_user_id=DATASET)
    # The tasks use this fixture's series without changing an existing item master.
    items = Item.objects.filter(material_binding__source_material_id__in=[row["materialId"] for row in source["rows"]]).distinct()
    envelopes = []
    for part in items:
        payload = {"ledgerId": str(ledger.pk), "itemId": str(part.pk), "sourceApp": DATASET,
            "warehouseExternalId": "simulated-only", "warehouseName": "开发模拟库存（非仓储实账）",
            "qualifiedOnHand": "0", "reservedQuantity": "0", "pendingInspectionQuantity": "0",
            "asOf": timezone.now().isoformat()}
        envelopes.append({"kind": "inventory", "key": source_key("inventory", payload), "revision": 1, "payload": payload})
    import_snapshots(ctxs["manager"], envelopes, apply=True)
    return {"ledger": ledger, "series": series, "profile": profile, "item": item,
            "due": timezone.localdate() + timedelta(days=30)}


def make_task(case, catalog, ctxs, *, approve=False):
    ledger, item, due = catalog["ledger"], catalog["item"], catalog["due"]
    key = identity("sales:" + case)
    payload = {"id": str(key), "ledgerId": str(ledger.pk), "sourceApp": DATASET,
        "externalDocumentId": f"{DATASET}:{case}", "number": "DEV-SALES-" + case.upper(),
        "title": CASE_LABELS[case] + "【开发模拟】", "requesterUserId": ctxs["purchaser"].user_id,
        "salesUserId": ctxs["purchaser"].user_id, "handlerUserId": ctxs["handler"].user_id,
        "customerName": "闭环联调客户（模拟）", "contractNumber": "DEV-CONTRACT-" + case.upper(),
        "projectName": "采购完整流程联调", "packagingMethod": "模拟标准包装", "orderType": "标准订单",
        "warrantyPeriod": "12个月", "requestedDueDate": due.isoformat(),
        "documentDate": timezone.localdate().isoformat(), "note": NOTE,
        "lines": [{"itemId": str(item.pk), "itemCode": item.code, "itemName": item.name,
                   "model": item.model, "unit": item.unit, "quantity": "10", "supply": "make",
                   "requestedDueDate": due.isoformat(), "shippingMethod": "模拟配送", "note": NOTE}]}
    doc = seed_commerce_order(ctxs["manager"], payload)
    task = doc.task_links.get().task
    task.products.update(series=catalog["series"])
    # Series assignment is part of initial fixture preparation, before any approval.
    task.reviews.update(source_signature=task_signature(task))
    if approve:
        task = review_task(ctxs["manager"], task.pk, {"expectedVersion": task.row_version,
            "sourceSignature": task_signature(task), "decision": "approve", "note": NOTE,
            "assignments": [{"productId": str(p.pk), "purchaserUserId": ctxs["purchaser"].user_id}
                            for p in task.products.all()]})
        task = receive_task(ctxs["purchaser"], task.pk, {"expectedVersion": task.row_version,
            "sourceSignature": task_signature(task),
            "note": NOTE})
    return task
