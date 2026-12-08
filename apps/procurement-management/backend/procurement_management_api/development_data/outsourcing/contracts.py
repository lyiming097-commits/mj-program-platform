"""Create confirmed BOM-backed outsourcing and exercise real contract commands."""
from datetime import timedelta
from decimal import Decimal

from django.core.management.base import CommandError

from ...bom import services as bom
from ...purchases import services
from ...purchases.models import PurchaseOrder
from ...purchases.serializers import PurchaseUpdate
from ...tasks.flow_inputs import PreparationInput
from ..rebuild.common import flow, validated
from ..scenarios.purchases import advance
from .common import NOTE


def edit(suite, order, *, header=None, note=None, price=None):
    payload = {"ledgerId": str(order.ledger_id), "kind": "outsource", "purpose": order.purpose,
        "expectedVersion": order.row_version, "supplierProfileId": str(order.supplier_profile_id),
        "buyerUserId": order.buyer_user_id, "approverUserId": suite.ctxs["manager"].user_id,
        "requiredDate": order.required_date, "note": note if note is not None else order.note,
        "header": header if header is not None else {key: value for key, value in order.header.items()
            if key in PurchaseUpdate().fields["header"].fields},
        "lines": [{"id": str(line.pk), "itemId": str(line.item_id), "itemName": line.item_name,
            "unit": line.unit, "quantity": str(line.quantity), "unitPrice": str(price if price is not None else line.unit_price),
            "extraStockQuantity": str(line.extra_stock_quantity), "requestedDueDate": line.required_date,
            "note": line.note} for line in order.lines.order_by("line_no")]}
    return services.save_purchase(suite.ctxs["purchaser"], validated(PurchaseUpdate, payload), order.pk)


def create(suite, key, title, *, status="draft", count=1, profile=0, due=None, long=False, staggered=False):
    due = due or suite.due
    task = suite.task(key, title, due=due, category="outsourcing", operations=["打开备料车间生产", "查看委外合同"])
    task.refresh_from_db()
    run = bom.calculate(suite.ctxs["purchaser"], {
        "taskProductId": task.products.get().pk, "expectedVersion": task.row_version})
    # Select sibling/non-overlapping outsource nodes. Parent and child may not
    # both execute; the normal confirmation command independently enforces it.
    selected, selected_ids = [], set()
    for line in run.lines.filter(source_type="outsource", item__isnull=False).order_by("line_no"):
        if line.item not in suite.materials or line.quantity <= 0:
            continue
        parent = line.parent_line
        overlaps = False
        while parent:
            overlaps |= parent.pk in selected_ids
            parent = parent.parent_line
        if not overlaps:
            selected.append(line)
            selected_ids.add(line.pk)
        if len(selected) >= count:
            break
    if not selected:
        raise CommandError("拆料结果中没有可执行的真实委外节点")
    result = flow(suite.ctxs["purchaser"], task, "preparation", PreparationInput,
        productId=str(task.products.get().pk), action="production", quantity=str(run.product_quantity),
        registeredDate=suite.today.isoformat(), handlerUserId=suite.ctxs["purchaser"].user_id,
        requiredDate=due.isoformat(), runId=str(run.pk), runVersion=run.row_version,
        purchaseOrderMode="by_supplier", note=NOTE + "；" + title,
        items=[{"runLineId": str(line.pk), "action": "outsource", "quantity": str(line.quantity),
            "supplierProfileId": str(suite.profiles[profile].pk), "unitPrice": str(Decimal("12.50") + index),
            "requiredDate": (due + timedelta(days=index * 3 if staggered else 0)).isoformat(),
            "note": NOTE + ("；贴皮方向、色号、外观、包装和交接要求逐项核对。" * 12 if long else "；按图加工")}
            for index, line in enumerate(selected)])
    ids = {row["id"] for row in result["executionRefs"] if row["type"] == "purchase"}
    if len(ids) != 1:
        raise CommandError("委外场景应按供应商生成一张合同")
    order = PurchaseOrder.objects.get(pk=next(iter(ids)))
    terms = "开发模拟加工要求：按确认图纸和封样制作，颜色与孔位验收，单件防护包装。"
    order = edit(suite, order, header={"signedDate": suite.today.isoformat(),
        "buyerAgent": suite.ctxs["purchaser"].user_id, "deliveryAddress": "模拟收货地址，非实际物流指令",
        "qualityTerms": terms * (14 if long else 1), "packaging": "单件防护包装（模拟）",
        "acceptance": "仓储按实际到货数量验收，不以供应商反馈代替入库",
        "settlementTerms": "按约定结算；发票及付款为开发模拟资料",
        "otherTerms": NOTE}, note=NOTE + "；" + title)
    order = advance(suite, order, status)
    suite.record(key + ":order", title, "outsourcing", order,
        ["查看委外合同", "预览导出加工合同", "查看审批及版本历史"], taskId=str(task.pk))
    return order


def prepare(suite):
    suite.orders = {}
    for key, title, status, count, profile in [
        ("draft-single", "01 单项委外草稿", "draft", 1, 0),
        ("draft-multi", "02 多项同供应商委外草稿", "draft", 3, 1),
        ("draft-long", "03 长条款多项加工合同", "generated", 8, 2),
        ("generated", "04 合同已生成待提交", "generated", 2, 0),
        ("pending", "05 委外待审批", "pending", 2, 1),
        ("returned", "06 审批退回待修订", "returned", 2, 2),
        ("revised", "07 退回改价后二次审批", "returned", 2, 0),
        ("approved", "08 审批通过待下单", "approved", 2, 1),
        ("ordered", "09 已下单待加工到货", "ordered", 3, 2),
        ("late", "10 委外逾期待催交", "ordered", 2, 0),
        ("staggered", "11 多明细分期交货计划", "ordered", 3, 1),
        ("supplier-ready", "12 供应商反馈完工待仓储实收", "ordered", 2, 2),
    ]:
        order = create(suite, key, title, status=status, count=count, profile=profile,
            due=suite.today - timedelta(days=7) if key == "late" else None,
            long=key == "draft-long", staggered=key == "staggered")
        if key == "revised":
            order = edit(suite, order, price="15.75", note=NOTE + "；根据退回意见修订加工单价，保留首版")
            order = advance(suite, order, "pending")
            suite.rows[-1]["initialStatus"] = order.status
        if key in {"late", "staggered", "supplier-ready"}:
            for index, line in enumerate(order.lines.order_by("line_no")):
                services.followup(suite.ctxs["purchaser"], order.pk, {
                    "expectedVersion": order.row_version, "orderLineId": line.pk,
                    "expectedArrivalDate": suite.today + timedelta(days=index + 2),
                    "nextFollowupDate": suite.today + timedelta(days=1),
                    "delayReason": "模拟：供应商排期延期，待确认补交计划" if key == "late" else "",
                    "note": NOTE + ("；供应商口头反馈加工完成，尚未由仓储实际收货" if key == "supplier-ready" else "；逐项跟进交货")})
                order.refresh_from_db()
        suite.orders[key] = order
