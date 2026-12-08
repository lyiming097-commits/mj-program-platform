"""Stage-local transactions commit before the warehouse consumes published sources."""

from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from ...attachments.storage import cleanup_files
from ..commerce import seed_commerce_order, development_document
from ...tasks.intake import review_task, receive_task
from ...tasks.queries import task_signature
from ...purchases.models import PurchaseOrder
from ...warehouse.publications import dispatch
from ...settings.resolver import settings_read_scope
from .common import DATASET, NOTE, CASES, identity, checkpoint, state
from .catalog import catalog, contexts, source
from . import execution, assembly, finance


def task(case):
    return (
        development_document(identity("sales:" + case)).task_links.get().task
    )


def make_task(case, cat, ctxs):
    item = cat["item"]
    payload = {
        "id": str(identity("sales:" + case)),
        "ledgerId": str(cat["ledger"].pk),
        "sourceApp": DATASET,
        "externalDocumentId": DATASET + ":" + case,
        "number": "DEV-V2-" + case.upper(),
        "title": {
            "intake": "待接单审批",
            "bom": "待拆料",
            "execution": "部分到货与生产排单",
            "closeout": "完整闭环待归档",
        }[case]
        + "【开发模拟】",
        "requesterUserId": ctxs["purchaser"].user_id,
        "salesUserId": ctxs["purchaser"].user_id,
        "handlerUserId": ctxs["handler"].user_id,
        "customerName": "联调客户（开发模拟）",
        "contractNumber": "DEV-V2-" + case.upper(),
        "projectName": "产品档案采购仓储联调",
        "packagingMethod": "开发模拟标准包装",
        "orderType": "标准订单",
        "warrantyPeriod": "12个月",
        "requestedDueDate": cat["due"].isoformat(),
        "documentDate": state("catalog").payload["day"],
        "note": NOTE,
        "lines": [
            {
                "itemId": str(item.pk),
                "itemCode": item.code,
                "itemName": item.name,
                "model": item.model,
                "unit": item.unit,
                "quantity": "10",
                "supply": "make",
                "requestedDueDate": cat["due"].isoformat(),
                "note": NOTE,
            }
        ],
    }
    seed_commerce_order(ctxs["manager"], payload)
    obj = task(case)
    obj.products.update(series=cat["series"])
    obj.reviews.update(source_signature=task_signature(obj))
    if case != "intake":
        obj = review_task(
            ctxs["manager"],
            obj.pk,
            {
                "expectedVersion": obj.row_version,
                "sourceSignature": task_signature(obj),
                "decision": "approve",
                "note": NOTE,
                "assignments": [
                    {
                        "productId": str(p.pk),
                        "purchaserUserId": ctxs["purchaser"].user_id,
                    }
                    for p in obj.products.all()
                ],
            },
        )
        receive_task(
            ctxs["purchaser"],
            obj.pk,
            {
                "expectedVersion": obj.row_version,
                "sourceSignature": task_signature(obj),
                "note": NOTE,
            },
        )
    return obj


def prepare(stage):
    old = state(stage)
    if old:
        return old.payload
    src = source()
    if src["bom"]["revision"] != state("catalog").payload["bomRevision"]:
        raise ValueError("产品档案 BOM 已变化，请重新预览重建")
    ctxs, cat = contexts(src), catalog()
    paths = []
    try:
        with transaction.atomic(), settings_read_scope():
            # Serialize retries against the existing platform command mutex.
            from ...models import AppConfigurationRevision

            AppConfigurationRevision.objects.select_for_update().get(
                key="snapshot-imports"
            )
            old = state(stage)
            if old:
                return old.payload
            if stage == "cases":
                execution.prepare_resources(cat["ledger"], ctxs["manager"])
                for case in CASES:
                    obj = make_task(case, cat, ctxs)
                    if case in ("execution", "closeout"):
                        execution.prepare_bom(obj, cat, ctxs)
                        execution.order_purchases(obj, ctxs)
                orders = list(
                    PurchaseOrder.objects.filter(ledger=cat["ledger"], status="ordered")
                )
                dispatch(
                    ctxs["purchaser"],
                    {
                        "key": str(identity("dispatch")),
                        "items": [
                            {
                                "orderId": str(o.pk),
                                "contractId": str(o.ordered_contract_id),
                                "expectedVersion": o.row_version,
                                "lineIds": list(
                                    map(str, o.lines.values_list("pk", flat=True))
                                ),
                            }
                            for o in orders
                        ],
                    },
                )
            elif stage == "production":
                execution.produce(task("execution"), ctxs, finish=False)
                execution.produce(task("closeout"), ctxs, finish=True)
            elif stage == "assembly":
                assembly.assemble(task("closeout"), cat, ctxs)
            elif stage == "finance":
                finance.settle(task("closeout"), cat, ctxs, paths)
            else:
                raise ValueError("未知采购阶段")
            result = {"stage": stage, "dataset": DATASET, "completed": True}
            checkpoint(stage, result)
        return result
    except BaseException:
        cleanup_files(paths)
        raise
