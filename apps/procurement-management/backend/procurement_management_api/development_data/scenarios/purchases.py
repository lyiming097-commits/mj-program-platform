from ...purchases import services
from ...purchases.serializers import AllocationsInput, PurchaseInput
from ..rebuild.common import validated
from ...warehouse.publications import dispatch
from .common import NOTE, identity


def advance(suite, order, status):
    buyer, manager = suite.ctxs["purchaser"], suite.ctxs["manager"]
    if status == "draft":
        return order
    order = services.generate_contract(buyer, order.pk, {"expectedVersion": order.row_version})
    if status == "generated":
        return order
    order = services.submit(buyer, order.pk, {"expectedVersion": order.row_version,
        "contractId": order.generated_contract_id})
    if status == "pending":
        return order
    order = services.review(manager, order.pk, {"expectedVersion": order.row_version,
        "contractId": order.generated_contract_id, "decision": "return" if status == "returned" else "approve",
        "note": NOTE + "；核对单价和交期"})
    if status in {"returned", "approved"}:
        return order
    return services.place_order(buyer, order.pk, {"expectedVersion": order.row_version,
        "contractId": order.generated_contract_id})


def create(suite, key, title, *, status="draft", kind="purchase", count=1,
           profile=0, purpose="task", task=None, quantity=10, price="12.50", category="purchases"):
    buyer = suite.ctxs["purchaser"]
    items = (suite.materials * count)[:count]
    task = task or suite.task(key, title, category=category,
        lines=[suite.line(item=item, quantity=quantity, supply="outsource" if kind == "outsource" else "buy") for item in items],
        operations=["查看采购来源", "办理关联采购合同"])
    lines = [{"itemId": str(item.pk), "itemName": item.name, "unit": item.unit,
        "quantity": str(quantity), "unitPrice": price, "note": NOTE} for item in items]
    order = services.save_purchase(buyer, validated(PurchaseInput, {
        "ledgerId": str(suite.ledger.pk), "kind": kind, "purpose": purpose,
        "supplierProfileId": str(suite.profiles[profile].pk), "buyerUserId": buyer.user_id,
        "approverUserId": suite.ctxs["manager"].user_id, "requiredDate": suite.due.isoformat(),
        "note": NOTE + "；" + title, "lines": lines,
        "header": {"deliveryAddress": "开发模拟收货地址", "qualityTerms": "按图纸及双方确认标准验收",
                   "settlementTerms": "开发模拟结算约定，不用于实际支付"},
    }))
    if purpose == "task":
        products = list(task.products.order_by("line_no"))
        order = services.allocate(buyer, order.pk, validated(AllocationsInput, {
            "expectedVersion": order.row_version, "items": [
                {"orderLineId": str(line.pk), "taskId": str(task.pk),
                 "taskProductId": str(products[index].pk), "quantity": str(line.quantity)}
                for index, line in enumerate(order.lines.order_by("line_no"))],
        }))
    order = advance(suite, order, status)
    operations = {
        "draft": ["编辑合同", "生成版本", "提交采购审批"],
        "generated": ["合同预览", "导出合同", "提交采购审批"],
        "pending": ["采购审批通过", "采购审批退回"],
        "returned": ["编辑退回合同", "重新生成版本", "重新提交审批"],
        "approved": ["确认下单"],
        "ordered": ["下推仓库", "到货跟进", "付款申请", "发票分摊"],
    }[status]
    suite.record(key + ":order", title, category, order, operations, taskId=str(task.pk))
    return order


def prepare(suite):
    suite.orders = {}
    for key, title, status, count in [
        ("contract-draft", "14 单行合同草稿", "draft", 1),
        ("contract-multi", "15 多行合同草稿", "draft", 4),
        ("contract-generated", "16 已生成合同待提交", "generated", 1),
        ("contract-pending", "17 采购审批待办", "pending", 2),
        ("contract-returned", "18 采购审批退回待修订", "returned", 1),
        ("contract-approved", "19 审批通过待下单", "approved", 1),
        ("contract-ordered", "20 已下单待下推", "ordered", 2),
        ("contract-published", "21 已下推待仓储收货", "ordered", 3),
    ]:
        suite.orders[key] = create(suite, key, title, status=status, count=count)
    order = suite.orders["contract-published"]
    dispatch(suite.ctxs["purchaser"], {"key": str(identity("dispatch")), "items": [{
        "orderId": str(order.pk), "contractId": str(order.ordered_contract_id),
        "expectedVersion": order.row_version,
        "lineIds": list(map(str, order.lines.values_list("pk", flat=True))),
    }]})
    services.followup(suite.ctxs["purchaser"], order.pk, {
        "expectedVersion": order.row_version, "orderLineId": order.lines.first().pk,
        "expectedArrivalDate": suite.due, "nextFollowupDate": suite.today,
        "delayReason": "开发模拟：供应商排期调整", "note": NOTE,
    })
    for status, title in [("draft", "22 委外合同草稿"), ("pending", "23 委外审批待办"),
                          ("ordered", "24 委外已下单待加工")]:
        suite.orders["outsource-" + status] = create(suite, "outsource-" + status, title,
            kind="outsource", status=status, profile=1, count=2)
    create(suite, "stock-contract", "27 备库采购合同", purpose="stock", profile=2)
