from django.db.models import Count, Q
from ..access.permissions import visible_tasks
from ..shared.serializers import record
from ..purchases.models import PurchaseOrder
from .serializers import FIELDS


def filtered_tasks(ctx, params):
    query = visible_tasks(ctx)
    if params.get("ledgerId"):
        query = query.filter(ledger_id=params["ledgerId"])
    if params.get("q"):
        query = query.filter(
            Q(title__icontains=params["q"]) | Q(number__icontains=params["q"])
        )
    return query


def product_projection(product, ctx):
    from ..prototype_seed.queries import task_view
    from ..production.queries import visible_production
    from ..access.permissions import visible_purchases

    task = product.task
    source = task.sources.select_related("document").first()
    doc = source.document if source else None
    assignment = task.assignments.filter(task_product=product).first()
    result = {x["key"]: None for x in FIELDS}
    result.update(
        id=str(product.pk),
        executionMode=product.execution_mode,
        demandExecutionMode=task.execution_mode,
        executionLabel="直接采购" if product.execution_mode == "direct_purchase" else "产品执行",
        demandType={"product_flow": "产品需求", "direct_purchase": "辅料直接采购", "mixed": "混合需求"}[task.execution_mode],
        taskId=str(task.pk),
        ledgerId=str(task.ledger_id),
        version=str(task.row_version),
        orderDate=doc.document_date.isoformat() if doc else None,
        customer=doc.customer_name if doc else None,
        business=doc.handler_user_id if doc else None,
        sales=doc.sales_user_id if doc else None,
        docNo=doc.number if doc else task.number,
        code=product.item_code,
        product=product.item_name,
        model=product.model,
        quantity=str(product.quantity),
        due=task.confirmed_delivery_date.isoformat()
        if task.confirmed_delivery_date
        else (product.required_date.isoformat() if product.required_date else None),
        buyer=assignment.purchaser_user_id if assignment else "",
        custom=product.is_custom,
        category=product.supply,
    )
    result["facts"] = {
        "taskStatus": task.status,
        "production": [
            record(x, exclude=("progress_snapshot",))
            for x in visible_production(ctx).filter(task=task)
        ],
        "purchaseStatuses": list(
            visible_purchases(ctx).filter(allocations__task_product=product)
            .values_list("status", flat=True)
            .distinct()
        ),
    }
    original = task_view(task, ctx)
    if original:
        line = original["products"][product.line_no - 1]
        snapshot = line.get("progressSnapshot", {})
        result.update({field["key"]: snapshot[field["key"]] for field in FIELDS if field["key"] in snapshot})
    else:
        from ..workshops.progress import progress_fields
        result.update(progress_fields(product))
    return result


def technical_projection(task, ctx):
    from ..access.reserve_scope import products
    # Read facts only: no invented technical conclusion, reviewer or completed state.
    return {
        "taskId": str(task.pk),
        "title": task.title,
        "products": [
            {
                "productId": str(x.pk),
                "itemName": x.item_name,
                "isCustom": x.is_custom,
                "requirements": x.custom_requirements,
            }
            for x in products(ctx, task.products.filter(execution_mode="product_flow"))
        ],
        "assessment": None,
    }


def summary(query):
    return {
        "total": query.count(),
        "byStatus": list(
            query.values("status")
            .annotate(total=Count("pk", distinct=True))
            .order_by("status")
        ),
    }
