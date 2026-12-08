from django.db import transaction
from django.utils import timezone
from ..catalogs.models import Ledger, Item, Supplier
from ..tasks.models import (
    ProcurementTask,
    TaskSource,
    TaskProduct,
    TaskProductSource,
    TaskAssignment,
    IntakeReview,
)
from ..tasks.queries import task_signature, source_state
from ..access.permissions import visible_demands, visible_tasks
from ..shared.services import find, number, get_locked, touch, signature, line_total
from ..shared.errors import require
from ..audit.services import log
from .models import DemandDocument, DemandLine
from ..settings.policy import demand_defaults, require_supplier


def pending_round(task, ctx):
    latest = task.reviews.order_by("-round_no").first()
    review = IntakeReview.objects.create(
        ledger_id=task.ledger_id,
        task=task,
        round_no=latest.round_no + 1 if latest else 1,
        source_signature=task_signature(task),
        source_versions=source_state(task),
        submitted_by_user_id=ctx.user_id,
        created_by_user_id=ctx.user_id,
    )
    from ..settings.timing import enter_node
    enter_node(task, "approval", ctx, cycle=review.round_no)
    return review


def invalidate(task, reason):
    task.reviews.filter(status__in=["pending", "approved"]).update(
        status="invalidated", invalidation_reason=reason
    )


def validate_demand(ctx, data):
    ctx.require_business()
    requester = ctx.employee(data["requesterUserId"])
    handler = data.get("handlerUserId", "")
    if handler:
        ctx.employee(handler, business=True)
    buyer = data.get("requestedBuyerUserId", "")
    if buyer:
        ctx.employee(buyer, business=True)
    dept = next(
        (
            d
            for d in ctx.departments
            if str(d.get("deptId") or d.get("id")) == data.get("departmentId")
        ),
        None,
    )
    require(
        not data.get("departmentId") or dept is not None, "需求部门不在 Auth 目录中"
    )
    return requester, dept


def install_lines(ctx, doc, task, rows):
    TaskProductSource.objects.filter(task=task).delete()
    TaskAssignment.objects.filter(task=task).delete()
    task.products.all().delete()
    doc.lines.all().delete()
    for index, row in enumerate(rows, 1):
        item = find(Item, row["itemId"]) if row.get("itemId") else None
        if item:
            require(row.get("sourceProductId") or item.enabled, "物料已停用")
        if row.get("preferredSupplierId"):
            require_supplier(doc.ledger_id, row["preferredSupplierId"])
        model = row.get("model", "")
        brand = row.get("brand", "")
        if item:
            model = item.model
            brand = item.brand
        values = {
            "item": item,
            "item_code": item.code if item else row.get("itemCode", ""),
            "item_name": item.name if item else row["itemName"],
            "model": model,
            "brand": brand,
            "unit": item.unit if item else row["unit"],
            "quantity": row["quantity"],
        }
        if doc.kind == "stock":
            require(
                values["item_code"]
                and values["quantity"] == values["quantity"].to_integral_value()
                and values["quantity"] <= 100000000,
                "备库须填写编码、单位和不超过一亿的正整数数量",
            )
            require(
                (row.get("requestedDueDate") or doc.requested_due_date)
                >= timezone.localdate(),
                "要求入库日期不能早于今天",
            )
            require(row["supply"] in ["buy", "make"], "备库仅支持外购或自制")
        price = row.get("unitPrice")
        line = DemandLine.objects.create(
            ledger=doc.ledger,
            document=doc,
            line_no=index,
            execution_mode=row.get("executionMode", "product_flow"),
            entry_source=row.get("entrySource", "catalog"),
            **values,
            is_custom=row["isCustom"],
            custom_requirements=row["customRequirements"],
            unit_price=price,
            line_amount=line_total(row["quantity"], price)
            if price is not None
            else None,
            requested_due_date=row.get("requestedDueDate"),
            preferred_supplier_id=row.get("preferredSupplierId"),
            supply=row["supply"],
            item_category=row["itemCategory"],
            material_attribute=row.get("materialAttribute", ""),
            sales_type=row.get("salesType", ""),
            shipping_method=row.get("shippingMethod", ""),
            label_content=row.get("labelContent", ""),
            customization_content=row.get("customizationContent", ""),
            note=row["note"],
            created_by_user_id=ctx.user_id,
        )
        product = TaskProduct.objects.create(
            ledger=doc.ledger,
            task=task,
            line_no=index,
            execution_mode=row.get("executionMode", "product_flow"),

            **values,
            source_product_id=row.get("sourceProductId"),
            source_product_snapshot=row.get("sourceProductSnapshot", {}),
            series_id=item.series_id if item else None,
            is_custom=row["isCustom"],
            custom_requirements=row["customRequirements"],
            supply=row["supply"],
            required_date=row.get("requestedDueDate") or doc.requested_due_date,
            note=row["note"],
            created_by_user_id=ctx.user_id,
        )
        TaskProductSource.objects.create(
            ledger=doc.ledger,
            task=task,
            task_product=product,
            document=doc,
            demand_line=line,
            quantity=row["quantity"],
            created_by_user_id=ctx.user_id,
        )


@transaction.atomic
def save_demand(ctx, data, pk=None, *, stock_origin=None):
    require(data.get("kind") in {"internal", "stock", "purchase"},
            "销售来源须通过商务 App 正式流转接入", code="COMMERCE_RELEASE_REQUIRED", status=409)
    requester, dept = validate_demand(ctx, data)
    from .manual_items import submission_replay, remember_submission
    from .line_modes import normalize_lines, summary_mode
    submission_data = data
    if not pk:
        replay = submission_replay(ctx, data)
        if replay is not None:
            return replay
    ledger = find(Ledger, data["ledgerId"])
    # Serializes duplicate-stock detection and concurrent demand creation per ledger.
    Ledger.objects.select_for_update(no_key=True).get(pk=ledger.pk)
    require(ledger.enabled, "账套已停用")
    if pk:
        require(
            visible_demands(ctx).filter(pk=pk).exists(),
            "来源不存在或无权访问",
            code="NOT_FOUND",
            status=404,
        )
        task_id = ProcurementTask.objects.get(sources__document_id=pk).pk
        task = ProcurementTask.objects.select_for_update(no_key=True).get(pk=task_id)
        doc = get_locked(visible_demands(ctx), pk, data["expectedVersion"])
        require(doc.kind != "sales", "销售来源须在商务 App 修改并正式发布")
        require(not task.received_at, "已接收任务的来源不能修改")
        ctx.require_business()
        require(
            str(doc.ledger_id) == str(ledger.pk) and doc.kind == data["kind"],
            "不允许修改账套或来源类型",
        )
        require(
            task.status != "returned" or data["correctionNote"],
            "退回后重提必须填写修改说明",
        )
        invalidate(task, "来源内容修改")
    else:
        doc = DemandDocument(
            ledger=ledger,
            number=number("NQ"),
            document_date=timezone.localdate(),
            requester_user_id=ctx.user_id,
            created_by_user_id=ctx.user_id,
        )
        task = ProcurementTask(
            ledger=ledger, number=number("CG"), created_by_user_id=ctx.user_id
        )
    data = demand_defaults(ctx, doc, dict(data))
    data["lines"] = normalize_lines(ctx, data["lines"], kind=data["kind"], legacy_mode=data.get("executionMode", "product_flow"))
    mode = summary_mode(data["lines"])
    doc.execution_mode = task.execution_mode = mode
    require(data["kind"] != "purchase" or data["detailMode"] != "remark" or data.get("detailRemark"), "请填写采购明细备注")
    if data["kind"] == "stock":
        codes = [r.get("itemCode") for r in data["lines"] if r.get("itemCode")]
        item_ids = [r["itemId"] for r in data["lines"] if r.get("itemId")]
        from django.db.models import Q

        duplicate = (
            DemandLine.objects.filter(
                document__kind="stock",
                document__status__in=["submitted", "returned"],
                ledger=ledger,
            )
            .filter(Q(item_id__in=item_ids) | Q(item_code__in=codes))
            .exclude(document_id=doc.pk)
            .exists()
        )
        require(
            not duplicate or data["duplicateStockConfirmed"],
            "同物品已有待落实备库申请，请核对并确认",
        )
    mapping = {
        "kind": "kind",
        "title": "title",
        "requesterUserId": "requester_user_id",
        "handlerUserId": "handler_user_id",
        "departmentId": "department_id",
        "requestedDueDate": "requested_due_date",
        "demandType": "demand_type",
        "materialType": "material_type",
        "intendedSupplier": "intended_supplier",
        "requestedBuyerUserId": "requested_buyer_user_id",
        "detailMode": "detail_mode",
        "detailTemplateKey": "detail_template_key",
        "detailRemark": "detail_remark",
        "customerName": "customer_name",
        "contractNumber": "contract_number",
        "projectName": "project_name",
        "packagingMethod": "packaging_method",
        "orderType": "order_type",
        "warrantyPeriod": "warranty_period",
        "note": "note",
        "correctionNote": "change_note",
        "duplicateStockConfirmed": "duplicate_stock_confirmed",
    }
    for key, field in mapping.items():
        if key in data:
            setattr(doc, field, data[key])
    doc.requester_name = str(requester.get("rawName") or requester.get("name") or "")
    doc.department_name = str((dept or {}).get("name") or "")
    doc.status = "submitted"
    if data.get("relatedTaskId"):
        related = (
            visible_tasks(ctx).filter(pk=data["relatedTaskId"], ledger=ledger).first()
        )
        require(related is not None, "关联任务不存在或无权访问")
        doc.related_task = related
    doc.stock_origin = stock_origin or (
        "task_extra" if doc.related_task_id else "manual" if doc.kind == "stock" else ""
    )
    if pk:
        touch(doc, ctx)
    else:
        doc.save()
    task.title, task.handler_user_id, task.required_delivery_date, task.status = (
        doc.title,
        doc.handler_user_id,
        doc.requested_due_date,
        "pending_review",
    )
    from ..settings.timing import freeze_target
    from ..settings.resolver import effective_data
    research = next((row for row in effective_data(doc.ledger_id)["options"]["demandTypes"] if row["id"] == "demand-2"), None)
    freeze_target(task, "rd" if research and doc.demand_type in (research["id"], research["label"]) else doc.kind, doc.requested_due_date)
    if pk:
        touch(task, ctx)
    else:
        task.save()
    install_lines(ctx, doc, task, data["lines"])
    TaskSource.objects.update_or_create(
        task=task,
        document=doc,
        defaults={
            "ledger": ledger,
            "source_signature": signature(
                {"document": str(doc.pk), "version": doc.row_version}
            ),
            "created_by_user_id": ctx.user_id,
        },
    )
    task.source_changes.filter(status="pending").update(
        status="resubmitted", response_note=doc.change_note
    )
    pending_round(task, ctx)
    if not pk:
        remember_submission(ctx, submission_data, doc)
    log(ctx, doc, "resubmit" if pk else "create", {"taskId": str(task.pk)})
    return doc
