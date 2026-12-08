"""Intake approval and receipt, independent of execution-node authorization."""
from django.db import transaction
from django.utils import timezone
from ..access.permissions import visible_tasks
from ..audit.services import log
from ..demands.models import DemandDocument
from ..demands.services import invalidate
from ..shared.errors import DomainError, require
from ..shared.services import get_locked, touch
from .models import SourceChangeRequest, TaskAssignment
from .queries import task_signature
from ..settings.resolver import purchaser_for
from ..shared.reading import read_rows
from .classification import intake_product_series
from ..commerce_bridge.events import commerce_intake


def intake_series(ctx, task, *, products=None, series_by_product=None):
    """Separate catalog blockers from optional default-assignee guidance."""
    groups = {}
    products = list(products if products is not None else read_rows(task, "products", task.products.select_related("series").order_by("line_no")))
    series_by_product = series_by_product if series_by_product is not None else intake_product_series(task, products)
    for product in products:
        if product.execution_mode == "direct_purchase":
            groups[f"direct:{product.pk}"] = {"seriesId": "", "seriesName": product.item_name,
                "executionMode": "direct_purchase", "productIds": [str(product.pk)],
                "defaultPurchaserUserId": "", "defaultPurchaserName": "", "issues": [], "warnings": []}
            continue
        series = series_by_product[product.pk]
        key = str(series.pk) if series else f"missing:{product.pk}"
        if key in groups:
            groups[key]["productIds"].append(str(product.pk))
            continue
        default_purchaser = purchaser_for(task.ledger_id, series.pk) if series else ""
        group = {
            "seriesId": str(series.pk) if series else "",
            "seriesName": series.name if series else "未分配系列",
            "productIds": [str(product.pk)],
            "defaultPurchaserUserId": default_purchaser,
            "defaultPurchaserName": "",
            "issues": [],
            "warnings": [],
        }
        if not series:
            group["issues"].append(f"{product.item_name}：缺少产品系列（产品档案三级分类），请补齐分类资料")
        elif not series.enabled:
            group["issues"].append(f"{series.name}：产品系列已停用")
        elif task.status == "pending_review" and series.source_category_id and series.source_category_level != 3:
            group["issues"].append(f"{series.name}：产品档案分类尚未同步，请补齐分类资料并等待同步")
        elif not default_purchaser:
            group["warnings"].append("未配置默认采购负责人，请在本次审批指定")
        else:
            try:
                employee = ctx.employee(default_purchaser, business=True)
                group["defaultPurchaserName"] = employee.get("rawName") or employee.get("name") or ""
            except DomainError as error:
                # Invalid defaults must not be preselected or block a valid
                # explicit assignment. validate_assignments checks that choice.
                group["defaultPurchaserUserId"] = ""
                group["warnings"].append(f"默认采购负责人无效（{error}），请重新指定")
        groups[key] = group
    return list(groups.values())


def validate_assignments(ctx, task, rows, *, approved=False):
    products = list(task.products.select_related("series").order_by("line_no"))
    require(products, "请先补齐结构化产品明细")
    series_by_product = intake_product_series(task, products) if not approved else {product.pk: product.series for product in products}
    issues = ([f"{product.item_name}：产品系列缺失或已停用" for product in products if product.execution_mode != "direct_purchase" and (not product.series or not product.series.enabled)]
              if approved else [issue for group in intake_series(ctx, task, products=products, series_by_product=series_by_product) for issue in group["issues"]])
    require(not issues, "；".join(issues), code="INTAKE_CATALOG_INCOMPLETE")
    require(
        len(rows) == len(products)
        and {str(p.pk) for p in products} == {str(row["productId"]) for row in rows},
        "逐产品分工必须完整且不能重复",
    )
    choices = {str(row["productId"]): row.get("supply") for row in rows}
    by_product = {str(row["productId"]): row["purchaserUserId"] for row in rows}
    by_series, prepared = {}, []
    for product in products:
        product.series = series_by_product[product.pk]
        user_id = by_product[str(product.pk)]
        supply = choices[str(product.pk)]
        require(product.supply != "pending" or (not approved and supply in {"make", "buy", "outsource"}),
                f"{product.item_name}：请明确选择自制、外购或委外", code="PRODUCT_SUPPLY_REQUIRED")
        require(not supply or product.supply == "pending" or supply == product.supply,
                "办理方式已由产品默认值或审批确定，不能直接更改", code="PRODUCT_SUPPLY_FROZEN")
        # Approval validates every assignee and series consistency. Receipt
        # validates selected live purchasers separately and can split a series.
        employee = {} if approved else ctx.employee(user_id, business=True)
        require(approved or product.execution_mode == "direct_purchase" or product.series_id not in by_series or by_series[product.series_id] == user_id,
                "同一系列必须指定同一采购负责人")
        if product.execution_mode != "direct_purchase":
            by_series[product.series_id] = user_id
        prepared.append((product, user_id, employee.get("rawName") or employee.get("name") or ""))
    return prepared


def install_assignments(ctx, task, data):
    prepared = validate_assignments(ctx, task, data["assignments"])
    choices = {str(row["productId"]): row.get("supply") for row in data["assignments"]}
    for product, _, _ in prepared:
        if product.supply == "pending":
            product.supply = choices[str(product.pk)]
        # Freeze the resolved classification together with the approval's supply.
        touch(product, ctx)
    task.assignments.all().delete()
    TaskAssignment.objects.bulk_create([
        TaskAssignment(ledger=task.ledger, task=task, task_product=product,
                       purchaser_user_id=user_id, purchaser_name=name, created_by_user_id=ctx.user_id)
        for product, user_id, name in prepared
    ])
    return [dict(task_product_id=str(product.pk), product_name=product.item_name,
                 product_code=product.item_code, supply=product.supply, series_id=str(product.series_id) if product.series_id else "",
                 series_name=product.series.name if product.series else "", purchaser_user_id=user_id, purchaser_name=name)
            for product, user_id, name in prepared]


@commerce_intake("review")
@transaction.atomic
def review_task(ctx, pk, data):
    ctx.require_approve()
    task = get_locked(visible_tasks(ctx), pk, data["expectedVersion"])
    require(task.status == "pending_review" and not task.received_at, "任务不在待审批状态")
    intake_product_series(task, list(task.products.select_related("series")), lock=True)
    require(task_signature(task) == data["sourceSignature"], "来源或分工已变化", code="SOURCE_CHANGED", status=409)
    review = task.reviews.order_by("-round_no").first()
    require(review is not None and review.status == "pending", "没有待审批轮次")
    note = data.get("note", "").strip()
    if data["decision"] == "return":
        require(note, "请填写退回原因")
        review.status, task.status = "returned", "returned"
        DemandDocument.objects.filter(task_links__task=task).update(status="returned")
    else:
        review.assignment_snapshot = install_assignments(ctx, task, data)
        review.status, task.status = "approved", "pending_receive"
        review.source_signature = task_signature(task)
    review.reason, review.reviewer_user_id, review.reviewed_at = note, ctx.user_id, timezone.now()
    review.save()
    touch(task, ctx)
    log(ctx, task, "intake_" + data["decision"], {"reviewId": str(review.pk), "note": note})
    return task


def require_pending_receipt(ctx, task, source_signature, *, allow_partial=False):
    ctx.require_business()
    require(task.status == "pending_receive" or allow_partial and task.status == "partially_received", "任务未审批或已全部接收")
    review = task.reviews.order_by("-round_no").first()
    require(review and review.status == "approved"
            and review.source_signature == task_signature(task) == source_signature,
            "来源或分工变化使审批失效", code="APPROVAL_INVALIDATED", status=409)
    return review


@commerce_intake("receive")
@transaction.atomic
def receive_task(ctx, pk, data):
    task = get_locked(visible_tasks(ctx), pk, data["expectedVersion"])
    review = require_pending_receipt(ctx, task, data["sourceSignature"], allow_partial=True)
    require(task.ledger.enabled, "账套已停用，不能办理业务", code="LEDGER_DISABLED", status=409)
    prepared = validate_assignments(ctx, task, [
        {"productId": a.task_product_id, "purchaserUserId": a.purchaser_user_id}
        for a in task.assignments.all()
    ], approved=True)
    # Older snapshots only carried product/person IDs; new snapshots also freeze series.
    require(all(not row.get("supply") or task.products.filter(pk=row.get("taskProductId") or row.get("task_product_id"), supply=row["supply"]).exists() for row in review.assignment_snapshot),
            "任务办理方式已变化，请重新审批", code="APPROVAL_INVALIDATED", status=409)
    series_snapshot = {
        str(row.get("taskProductId") or row.get("task_product_id")): row.get("seriesId") or row.get("series_id")
        for row in review.assignment_snapshot
    }
    require(all(product.execution_mode == "direct_purchase" or not series_snapshot.get(str(product.pk))
                or str(series_snapshot[str(product.pk)]) == str(product.series_id)
                for product, _, _ in prepared),
            "产品系列已变化，请重新审批", code="APPROVAL_INVALIDATED", status=409)
    from .receipts import receive_products
    product_ids, assignment_changes = receive_products(ctx, task, data)
    touch(task, ctx)
    note = data.get("note", "").strip()
    if assignment_changes:
        log(ctx, task, "receipt_reassigned", {"assignmentChanges": assignment_changes, "note": note})
    if product_ids:
        DemandDocument.objects.filter(task_links__task=task).update(status="accepted" if task.status == "running" else "submitted")
        log(ctx, task, "receive", {"productIds": product_ids, "note": note})
    return task


@commerce_intake("source-change")
@transaction.atomic
def request_source_change(ctx, pk, data):
    task = get_locked(visible_tasks(ctx), pk, data["expectedVersion"])
    require_pending_receipt(ctx, task, data["sourceSignature"])
    require(data["note"].strip(), "请填写退回原因")
    SourceChangeRequest.objects.create(ledger=task.ledger, task=task, source_signature=data["sourceSignature"],
                                       reason=data["note"], created_by_user_id=ctx.user_id)
    invalidate(task, "采购要求来源修改")
    task.status = "returned"
    DemandDocument.objects.filter(task_links__task=task).update(status="returned")
    touch(task, ctx)
    log(ctx, task, "source_change_request", {"note": data["note"]})
    return task
