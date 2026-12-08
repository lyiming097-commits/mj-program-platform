"""Product receipt facts, pending reassignment, and order-level summaries."""
from django.db.models import Min
from django.utils import timezone

from ..shared.errors import require
from ..shared.services import touch
from .models import TaskAssignment

def receipt_summary(task, user_id="", *, visible_product_ids=None):
    rows = list(task.assignments.all())
    products = list(task.products.all())
    if visible_product_ids is not None:
        rows = [row for row in rows if row.task_product_id in visible_product_ids]
        products = [row for row in products if row.pk in visible_product_ids]
    by_product = {row.task_product_id: row for row in rows}
    historical = task.received_at if task.status != "partially_received" else None
    received = []
    for product in products:
        row = by_product.get(product.pk)
        received_at = row.received_at if row else historical
        if received_at:
            received.append(received_at)
    total = len(products)
    pending = [row for row in rows if not row.received_at and row.purchaser_user_id == user_id]
    return {
        "total": total, "received": len(received), "pending": max(0, total - len(received)),
        "status": "received" if total and len(received) == total else "partial" if received else "pending",
        "completedAt": max(received, default=None) if total and len(received) == total else None,
        "myPendingProductIds": [str(row.task_product_id) for row in pending],
        "pendingProductIds": [str(row.task_product_id) for row in rows if not row.received_at],
    }


def product_received(product):
    assignment = TaskAssignment.objects.filter(task_product=product).first()
    # Historical execution/imports with no assignments keep their original receipt fact.
    return bool(assignment.received_at) if assignment else bool(product.task.received_at and product.task.status != "partially_received")


def require_product_received(product):
    require(product_received(product), "该产品尚未接收", code="PRODUCT_NOT_RECEIVED", status=409)


def receive_products(ctx, task, data):
    rows = list(task.assignments.select_related("task_product").order_by("task_product__line_no"))
    pending = [row for row in rows if not row.received_at and row.purchaser_user_id == ctx.user_id]
    ids = [str(value) for value in data.get("productIds", [row.task_product_id for row in pending])]
    reassignments = data.get("reassignments", [])
    if reassignments:
        require("productIds" in data and "assignments" not in data,
                "改派时请分别指定接收和改派的产品", code="RECEIPT_ASSIGNMENT_MISMATCH")
    reassignment_ids = [str(entry["productId"]) for entry in reassignments]
    requested = ids + reassignment_ids
    requested_ids = set(requested)
    require(requested and len(requested_ids) == len(requested),
            "请选择待办理的产品，同一产品只能接收或改派一次", code="RECEIPT_PRODUCTS_REQUIRED")
    require(not reassignments or len(requested) <= 500,
            "一次最多办理 500 个产品", code="RECEIPT_PRODUCTS_LIMIT")
    by_product = {str(row.task_product_id): row for row in rows}
    require(requested_ids <= by_product.keys(), "产品不属于本任务", code="RECEIPT_PRODUCT_MISMATCH")
    selected = [row for product_id, row in by_product.items() if product_id in requested_ids]
    require(all(not row.received_at for row in selected), "产品已经接收，请刷新任务", code="PRODUCT_ALREADY_RECEIVED", status=409)
    require(all(row.purchaser_user_id == ctx.user_id for row in selected),
            "只能接收或改派当前分配给本人的产品，请刷新任务核对采购分工", code="RECEIPT_NOT_ASSIGNED", status=403)
    ctx.employee(ctx.user_id, business=True)
    if (assignments := data.get("assignments")) is not None:
        require(len(assignments) == len(ids)
                and {str(entry["productId"]) for entry in assignments} == set(ids),
                "采购分工必须完整对应本次接收的产品，不能重复或修改其他产品", code="RECEIPT_ASSIGNMENT_MISMATCH")
        require(all(entry["purchaserUserId"] == ctx.user_id for entry in assignments),
                "改派须由新版接收界面提交，请更新页面后重试", code="RECEIPT_REASSIGNMENT_REQUIRED", status=409)
    transfers = []
    for product_id, entry in zip(reassignment_ids, reassignments):
        user_id = entry["purchaserUserId"]
        require(user_id != ctx.user_id, "请选择不同的新负责人", code="RECEIPT_REASSIGNMENT_UNCHANGED")
        employee = ctx.employee(user_id, business=True)
        transfers.append((by_product[product_id], user_id, employee.get("rawName") or employee.get("name") or ""))
    receive_ids = set(ids)
    receiving = [row for row in selected if str(row.task_product_id) in receive_ids]
    dates = {row.task_product_id: row.task_product.required_date or task.required_delivery_date for row in receiving}
    require(all(dates.values()), "产品缺少要求交期，请补齐来源并重新审批", code="RECEIPT_DELIVERY_DATE_REQUIRED", status=409)
    # Older clients may echo the approved date, but receipt cannot change it.
    require("confirmedDeliveryDate" not in data or all(value == data["confirmedDeliveryDate"] for value in dates.values()),
            "接收只能确认原交期，不能在接收时更改交期", code="DELIVERY_DATE_CHANGE_REQUIRES_REVIEW", status=409)
    changes = []
    for row, user_id, name in transfers:
        changes.append({"productId": str(row.task_product_id),
                        "previousPurchaserUserId": row.purchaser_user_id, "previousPurchaserName": row.purchaser_name,
                        "purchaserUserId": user_id, "purchaserName": name})
        if row.signature_purchaser_user_id is None:
            row.signature_purchaser_user_id = row.purchaser_user_id
        row.purchaser_user_id, row.purchaser_name = user_id, name
        touch(row, ctx)
    if not receiving:
        return ids, changes
    now = timezone.now()
    note = data.get("note", "").strip()
    for row in receiving:
        row.received_at, row.received_by_user_id = now, ctx.user_id
        row.confirmed_delivery_date = dates[row.task_product_id]
        row.received_note = note
        touch(row, ctx)
    summary = receipt_summary(task)
    # received_at remains the first real receipt, so accepted products can proceed.
    if not task.received_at:
        task.received_at, task.received_by_user_id = now, ctx.user_id
        task.received_note = note
    task.status = "running" if summary["pending"] == 0 else "partially_received"
    task.confirmed_delivery_date = task.assignments.filter(received_at__isnull=False).aggregate(date=Min("confirmed_delivery_date"))["date"]
    return ids, changes
