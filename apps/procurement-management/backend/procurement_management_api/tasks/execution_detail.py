"""Server-side purchase execution node projection.

The projection deliberately reads existing domain facts.  It never fills a
missing contract, warehouse receipt, settlement document or archive with a
prototype value.
"""

from decimal import Decimal

from django.db.models import Q

from ..access.permissions import visible_tasks
from ..audit.models import BusinessAction
from ..assembly.models import AssemblySheet
from ..assembly.services import detail as assembly_sheet_detail
from ..attachments.models import AttachmentLink
from ..bom.models import BomRun
from ..purchases.models import PurchaseOrder
from ..production.models import ProductionOrder
from ..settlement.models import (
    InputInvoice,
    PaymentRequest,
    PurchaseExpense,
)
from ..shared.serializers import record, wire
from ..shared.reading import read_rows
from ..warehouse.models import WarehouseFeedback
from ..workshops.models import WorkshopTask
from .models import TaskArchive, TaskNodeOperation, IntakeReview, TaskFlowState, TaskTechnicalState
from .flow_nodes import NODE_IDS
from .node_records import records_by_node
from .archive_checks import evaluate as evaluate_archive
from .closeout_projection import project as project_closeout


NODE_DEFINITIONS = (
    ("request", "采购需求", "商务/销售", "确认需求来源、产品范围和交期。", ("采购需求确认", "产品与交期确认", "计划采购接收")),
    ("bom", "BOM拆料", "计划采购/技术", "核对 BOM、库存和物料分流。", ("BOM查询", "材料分流", "库存判断")),
    ("contract", "采购合同", "采购员", "依据拆料结果制作并提交采购合同。", ("制作采购合同", "合同条款确认", "提交订单审批")),
    ("approval", "订单审批", "采购主管", "审核采购合同和订单金额。", ("订单审批", "审批意见", "异常协调")),
    ("inspection", "到货检验", "采购/仓库/质检", "接收仓库回执并完成到货验收。", ("到货登记", "数量核对", "检验确认")),
    ("warehouse", "采购入库", "仓库", "确认采购物料入库和库存可用性。", ("采购入库", "库位确认", "库存可用")),
    ("payment", "采购付款", "财务", "完成对账、付款申请和付款凭证登记。", ("对账确认", "付款申请", "付款凭证")),
    ("invoice", "进项发票", "财务", "登记发票并匹配采购订单内容。", ("收票登记", "订单内容匹配", "认证归档")),
    ("expense", "辅费登记", "财务/采购", "登记运输、搬运和检测等辅助费用。", ("辅助费用登记", "费用分摊", "成本归集")),
    ("archive", "归档", "采购员", "收集资料并确认采购任务归档。", ("资料收集", "完整度检查", "归档确认")),
)


def _name_map(ctx):
    result = {}
    for employee in ctx.employees:
        user_id = str(employee.get("userId") or employee.get("id") or "")
        if user_id:
            result[user_id] = employee.get("rawName") or employee.get("name") or user_id
    return result


def _person(ctx, user_id):
    return _name_map(ctx).get(str(user_id or ""), "") if user_id else ""


def _value(value, empty="待回传"):
    if value is None or value == "":
        return empty
    return value


def _field(label, value, key=None):
    return {"label": label, "key": key or label, "value": value}


FIELD_LABELS = {
    "purchaseOrderNumber": "采购单编号",
    "owner": "节点负责人",
    "currentStage": "当前阶段",
    "demandSource": "需求来源",
    "demandName": "需求名称",
    "requester": "提出人员",
    "demandType": "需求类型",
    "productProject": "产品/项目",
    "demandQuantity": "需求数量",
    "demandDueDate": "需求交付日期",
    "targetArrivalDate": "目标到货日期",
    "currentStatus": "当前状态",
    "bomSource": "BOM来源",
    "productBomMatch": "产品代码/BOM匹配",
    "splitMaterials": "拆料物料",
    "materialCategory": "材料分类",
    "shortageItems": "缺料项",
    "recommendedSuppliers": "推荐供应商",
    "purchaseContractTrigger": "采购合同触发",
    "internalTasks": "内产任务",
    "bomStatus": "BOM状态",
    "buyer": "采购员",
    "supplier": "供应商",
    "contractAmount": "合同金额",
    "plannedArrival": "计划到货",
    "purchaseContract": "采购合同",
    "contractStatus": "合同状态",
    "deliveryWarehouse": "交付仓库",
    "orderAmount": "订单金额",
    "approvalStatus": "审批状态",
    "arrivalWarehouse": "到货仓库",
    "arrivalMaterial": "到货物料",
    "arrivalQuantity": "到货数量",
    "inspectionOwner": "验收负责人",
    "logisticsStatus": "物流状态",
    "inspectionStatus": "验收状态",
    "warehouse": "入库仓库",
    "targetLocation": "目标库位",
    "inboundQuantity": "入库数量",
    "inboundNumber": "入库单号",
    "inboundOperator": "入库操作人",
    "inboundStatus": "入库状态",
    "payee": "收款方",
    "payableAmount": "应付金额",
    "paymentMethod": "付款方式",
    "paymentStatus": "付款状态",
    "paymentBasis": "付款依据",
    "paymentOwner": "付款负责人",
    "invoiceType": "发票类型",
    "invoiceNumber": "发票号码",
    "matchedAmount": "已匹配金额",
    "unmatchedAmount": "待匹配金额",
    "matchStatus": "匹配状态",
    "transportFee": "运输费",
    "handlingFee": "搬运费",
    "inspectionFee": "检测费",
    "expenseTarget": "辅助费用归属",
    "expenseOwner": "辅助费用登记人",
    "expenseStatus": "辅助费用状态",
    "completeness": "资料完整度",
    "archiveMaterials": "归档资料",
    "archiver": "归档人",
    "archiveTime": "归档时间",
    "archiveStatus": "归档状态",
}


def _money(value, visible=True):
    if not visible:
        return None
    return str(value) if value is not None else None


def _supplier(order):
    profile = getattr(order, "supplier_profile", None)
    supplier = getattr(profile, "supplier", None) if profile else None
    return supplier.name if supplier else ""


def _purchase_orders(task, ctx):
    from ..access.permissions import task_purchases
    return list(
        task_purchases(ctx, task)
        .select_related("supplier_profile", "supplier_profile__supplier")
        .prefetch_related("lines", "allocations__pre_purchase", "allocations__task_product", "contract_versions", "reviews", "returns")
        .distinct()
        .order_by("created_at", "number")
    )


def _warehouse_facts(task, orders):
    order_line_ids = [line.id for order in orders for line in order.lines.all()]
    query = WarehouseFeedback.objects.filter(is_current=True).filter(
        Q(task=task) | Q(task_product__task=task) | Q(order_line_id__in=order_line_ids)
    )
    return list(query.order_by("as_of", "id"))


def _node_status(task, node_id, *, runs, orders, reviews, warehouse, payments, invoices, expenses, archive):
    if node_id == "request":
        return "completed" if task.received_at and task.status != "partially_received" else "processing"
    if node_id == "bom":
        if any(run.confirmed_at for run in runs):
            return "completed"
        return "processing" if runs else ("pending" if task.received_at else "not_reached")
    if node_id == "contract":
        if any(order.ordered_contract_id or order.ordered_at for order in orders):
            return "completed"
        return "processing" if orders else ("pending" if task.received_at else "not_reached")
    if node_id == "approval":
        if any(review.status == "approved" for order in orders for review in order.reviews.all()):
            return "completed"
        return "processing" if orders else "not_reached"
    if node_id == "inspection":
        if warehouse and all(str(item.status).lower() in {"qualified", "stored", "completed", "pass", "合格"} for item in warehouse):
            return "completed"
        return "processing" if warehouse else "not_reached"
    if node_id == "warehouse":
        if warehouse and all(item.qualified_quantity >= item.received_quantity for item in warehouse):
            return "completed"
        return "processing" if warehouse else "not_reached"
    if node_id == "payment":
        if payments and all(request.status == "done" for request in payments):
            return "completed"
        return "processing" if payments else "not_reached"
    if node_id == "invoice":
        if invoices and all(invoice.status in {"verified", "void"} for invoice in invoices):
            return "completed"
        return "processing" if invoices else "not_reached"
    if node_id == "expense":
        return "completed" if expenses else ("pending" if orders else "not_reached")
    if node_id == "archive":
        return archive.status if archive and archive.status in {"completed", "processing", "pending", "not_reached"} else ("completed" if archive and archive.archived_at else "not_reached")
    return "not_reached"


def _capabilities(ctx, task, node_id):
    can_view = ctx.can_use_business
    archived = (bool(task._read_completed_archives) if hasattr(task, "_read_completed_archives")
                else TaskArchive.objects.filter(task=task, status="completed").exists())
    mutable = not archived and task.status not in {"completed", "cancelled"}
    # Warehouse source facts remain read-only in procurement.
    can_edit = can_view and mutable and node_id not in {"inspection", "quality", "warehouse", "shipping"}
    can_comment = can_view and mutable and (
        node_id in NODE_IDS or any(item[0] == node_id for item in NODE_DEFINITIONS)
    )
    return {"canView": can_view, "canEdit": can_edit, "canComment": can_comment}


def _operations(task, node_id, labels, ctx, status):
    saved = {
        row.operation_key: row
        for row in read_rows(task, "node_operations", TaskNodeOperation.objects.filter(
            task=task, node_id=node_id).order_by("created_at")) if row.node_id == node_id
    }
    from ..access.reserve_scope import product_ids
    allowed = product_ids(ctx, task)
    if allowed is not None and len(allowed) != task.products.count():
        saved = {}
    rows = []
    for key, label in enumerate(labels):
        operation_key = f"{node_id}:{key + 1}"
        row = saved.get(operation_key)
        if row:
            rows.append({
                "id": str(row.pk),
                "operationKey": row.operation_key,
                "operation": row.operation_label,
                "owner": {"id": row.owner_user_id or None, "name": row.owner_name or _person(ctx, row.owner_user_id)},
                "result": row.result_object,
                "status": row.status,
                "note": row.note,
                "version": str(row.row_version),
            })
        else:
            rows.append({
                "id": None,
                "operationKey": operation_key,
                "operation": label,
                "owner": {"id": None, "name": ""},
                "result": None,
                "status": "completed" if status == "completed" else "pending",
                "note": "",
                "version": None,
            })
    return rows


def _table(table_id, label, columns, rows):
    return {"id": table_id, "label": label, "columns": columns, "rows": rows}


def _task_flow_projection(task, nodes, ctx, node_records):
    from .flow_projection import build
    return build(task, nodes, ctx, node_records)


def _production_subblocks(task, ctx):
    from ..production.queries import visible_production
    from ..access.permissions import visible_purchases
    from ..access.reserve_scope import product_ids
    production = list(visible_production(ctx).filter(task=task).prefetch_related("lines"))
    from ..workshops.task_services import readable_tasks
    workshop_query = readable_tasks(ctx).filter(procurement_task=task)
    allowed = product_ids(ctx, task)
    if allowed is not None:
        workshop_query = workshop_query.filter(allocations__task_product_id__in=allowed).distinct()
    workshop = list(workshop_query.select_related("workshop"))
    outsourced = list(visible_purchases(ctx).filter(kind="outsource", allocations__task=task).prefetch_related("lines").distinct())
    return {
        "internal": [
            {"taskSource": "BOM分流", "material": line.item_name, "workshop": order.workshop_id, "productionOrder": order.number, "stored": str(line.qualified_quantity), "status": order.status}
            for order in production
            for line in order.lines.all()
        ],
        "outsourcing": [
            {"material": line.item_name, "supplier": _supplier(order), "technicalAttachment": (order.header or {}).get("technicalAttachment"), "recovery": (order.header or {}).get("recoveryMethod"), "status": order.status}
            for order in outsourced for line in order.lines.all()
        ],
        "assembly": [
            {"taskSource": "车间任务", "material": item.item_name, "workshop": item.workshop.name if item.workshop_id else None, "productionOrder": None, "stored": None, "status": item.status}
            for item in workshop
        ],
    }


def build_execution_detail(task, ctx):
    from ..access.reserve_scope import product_ids
    from ..bom.queries import visible_runs
    from ..production.queries import visible_production
    from ..workshops.task_services import readable_tasks
    allowed = product_ids(ctx, task)
    partial = allowed is not None and len(allowed) != task.products.count()
    node_records = records_by_node(task, _name_map(ctx), ctx=ctx)
    source = task.sources.select_related("document").order_by("document_id").first()
    demand = source.document if source else None
    orders = _purchase_orders(task, ctx)
    order_ids = [order.id for order in orders]
    runs = list(visible_runs(ctx).filter(task_product__task=task).prefetch_related("lines", "lines__dispositions"))
    warehouse = _warehouse_facts(task, orders)
    if allowed is not None:
        warehouse = [row for row in warehouse if row.task_product_id in allowed or row.order_line_id in {line.pk for order in orders for line in order.lines.all()}]
    payments = list(PaymentRequest.objects.filter(purchase_order_id__in=order_ids).prefetch_related("transactions"))
    invoices = list(InputInvoice.objects.filter(allocations__purchase_order_id__in=order_ids).prefetch_related("allocations", "reviews").distinct())
    expense_query = PurchaseExpense.objects.filter(allocations__task=task)
    if partial:
        expense_query = expense_query.filter(Q(created_by_user_id=ctx.user_id) | Q(allocations__purchase_order_id__in=order_ids))
    expenses = list(expense_query.prefetch_related("allocations").distinct())
    archive = TaskArchive.objects.filter(task=task).first()
    flow_state = TaskFlowState.objects.filter(task=task).first()
    subblocks = _production_subblocks(task, ctx)
    order_reviews = [review for order in orders for review in order.reviews.all()]
    can_see_finance = bool(ctx.can_use_business)
    supplier_names = ", ".join(sorted({name for name in (_supplier(order) for order in orders) if name}))
    task_product_rows = [row for row in task.products.order_by("line_no") if allowed is None or row.pk in allowed]
    total_quantity = sum((product.quantity for product in task_product_rows), Decimal("0"))
    current_stage = next((label for node_id, label, *_ in NODE_DEFINITIONS if _node_status(task, node_id, runs=runs, orders=orders, reviews=order_reviews, warehouse=warehouse, payments=payments, invoices=invoices, expenses=expenses, archive=archive) == "processing"), "归档")

    common = {
        "purchaseOrderNumber": task.number,
        "currentStage": current_stage,
    }
    bom_lines = [line for run in runs for line in run.lines.all()]
    purchase_rows = [
        {"id": str(line.id), "orderId": str(order.id), "lineId": str(line.id), "orderVersion": str(order.row_version), "ledgerId": str(order.ledger_id), "purchaseOrder": order.number, "contractNumber": order.contract_number or (order.number if order.generated_contract_id else ""), "documentOrigin": order.document_origin, "supplier": _supplier(order), "supplierProfileId": str(order.supplier_profile_id) if order.supplier_profile_id else None, "item": line.item_name, "itemCode": line.item_code, "unit": line.unit, "quantity": str(line.quantity), "unitPrice": _money(line.unit_price, can_see_finance), "requiredDate": line.required_date, "amount": _money(line.line_amount, can_see_finance), "status": order.status, "generatedContractId": str(order.generated_contract_id) if order.generated_contract_id else None, "orderedContractId": str(order.ordered_contract_id) if order.ordered_contract_id else None, "orderAction": "已下单" if order.ordered_at else "待下单"}
        for order in orders for line in order.lines.all()
    ]
    orders_by_id = {str(order.pk): order for order in orders}
    for row in purchase_rows:
        order = orders_by_id[row['orderId']]
        own = [allocation for allocation in order.allocations.all() if allocation.task_id == task.pk and str(allocation.order_line_id) == row['lineId']]
        if order.document_origin == 'pre_purchase':
            row['fullQuantity'] = row['quantity']
            own_quantity = sum((allocation.quantity for allocation in own), Decimal(0))
            row['quantity'] = str(own_quantity)
            row['fullAmount'] = row['amount']
            row['amount'] = _money(own_quantity * Decimal(row['unitPrice'] or '0'), can_see_finance)
            row['sourceAllocations'] = [{'id': str(a.pk), 'productId': str(a.task_product_id), 'productName': a.task_product.item_name,
                'sourcePath': a.pre_purchase.source_path, 'quantity': str(a.quantity), 'kind': a.allocation_kind} for a in own]
    purchase_rows = [row for row in purchase_rows if row.get('documentOrigin') != 'pre_purchase' or Decimal(row['quantity']) > 0]
    warehouse_rows = [
        {"id": str(fact.id), "supplier": supplier_names or None, "logisticsNo": (fact.source_snapshot or {}).get("trackingNumber"), "arrivalDate": fact.as_of, "arrivalQuantity": str(fact.received_quantity), "inspectionResult": fact.status, "inspector": (fact.source_snapshot or {}).get("inspectorName"), "inspectionNote": (fact.source_snapshot or {}).get("note")}
        for fact in warehouse
    ]
    invoice_rows = [
        {"id": str(invoice.id), "invoiceDate": invoice.invoice_date, "number": invoice.invoice_number, "type": invoice.invoice_type, "amount": _money(invoice.total_amount, can_see_finance), "supplier": invoice.issuer_name, "status": invoice.status, "version": str(invoice.row_version), "note": invoice.note}
        for invoice in invoices
    ]
    expense_rows = [
        {"id": str(expense.id), "date": expense.registered_date, "category": expense.category, "amount": _money(expense.amount, can_see_finance), "owner": _person(ctx, expense.created_by_user_id), "note": expense.note, "status": expense.status, "version": str(expense.row_version)}
        for expense in expenses
    ]
    payment_rows = [
        {"id": str(request.id), "requestId": str(request.id), "purchaseOrderId": str(request.purchase_order_id) if request.purchase_order_id else None, "ledgerId": str(request.ledger_id), "version": str(request.row_version), "number": request.number, "supplier": request.supplier_name, "payee": request.payee_name, "bankName": request.bank_name, "bankAccount": request.bank_account, "amount": _money(request.amount, can_see_finance), "status": request.status, "date": request.expected_payment_date, "paymentMethod": request.payment_method, "paid": _money(sum((tx.amount for tx in request.transactions.filter(is_void=False)), Decimal("0")), can_see_finance), "transactions": [{"id": str(tx.id), "number": tx.number, "amount": _money(tx.amount, can_see_finance), "date": tx.payment_date, "method": tx.payment_method, "voucher": tx.bank_voucher, "status": "已作废" if tx.is_void else "有效", "note": tx.note} for tx in request.transactions.all()]}
        for request in payments
    ]
    archive_files = [
        {"objectType": link.object_type, "objectId": str(link.object_id), "attachmentId": str(link.attachment_id), "filename": link.attachment.filename}
        for link in AttachmentLink.objects.filter(
            object_type="task-archive", object_id=archive.id if archive else task.id
        ).select_related("attachment")
    ]
    if partial:
        archive_files = []
    return_rows = [
        {"id": str(return_row.id), "number": return_row.number, "status": return_row.status, "quantity": str(return_row.quantity), "reason": return_row.reason, "trackingNumber": return_row.tracking_number}
        for order in orders for return_row in order.returns.all()
    ]

    nodes = []
    for node_id, label, role, requirement, operation_labels in NODE_DEFINITIONS:
        status = _node_status(task, node_id, runs=runs, orders=orders, reviews=order_reviews, warehouse=warehouse, payments=payments, invoices=invoices, expenses=expenses, archive=archive)
        fields = []
        tables = []
        if node_id == "request":
            fields += [("demandSource", demand.kind if demand else None), ("demandName", demand.title if demand else None), ("requester", demand.requester_name if demand else None), ("demandType", demand.demand_type if demand else None), ("productProject", demand.customer_name if demand else None), ("demandQuantity", str(total_quantity) if task_product_rows else None), ("demandDueDate", demand.requested_due_date if demand else None), ("targetArrivalDate", task.confirmed_delivery_date or task.required_delivery_date), ("currentStatus", task.status)]
        elif node_id == "bom":
            fields += [("bomSource", "产品档案" if runs else None), ("productBomMatch", "; ".join(sorted({run.source_product_code or run.source_bom_revision for run in runs})) or None), ("splitMaterials", len(bom_lines) or None), ("materialCategory", ", ".join(sorted({line.source_type for line in bom_lines})) or None), ("shortageItems", str(sum((line.shortage_quantity for line in bom_lines), Decimal("0"))) if bom_lines else None), ("recommendedSuppliers", supplier_names or None), ("purchaseContractTrigger", len(orders) or None), ("internalTasks", visible_production(ctx).filter(task=task).count() or None), ("bomStatus", "已确认" if any(run.confirmed_at for run in runs) else ("待确认" if runs else None))]
            tables.append(_table("bom-lines", "拆料物料", [{"key": "item", "label": "物料"}, {"key": "category", "label": "材料分类"}, {"key": "shortage", "label": "缺料"}, {"key": "action", "label": "分流"}], [{"id": str(line.id), "item": line.item_name, "category": line.source_type, "shortage": str(line.shortage_quantity), "action": line.suggested_action} for line in bom_lines]))
            tables.append(_table("supplier-quotes", "供应商报价对比", [{"key": "supplier", "label": "供应商"}, {"key": "quote", "label": "报价"}, {"key": "leadTime", "label": "交期"}, {"key": "source", "label": "来源"}], []))
        elif node_id == "contract":
            order = orders[0] if orders else None
            fields += [("buyer", _person(ctx, order.buyer_user_id) if order else None), ("supplier", supplier_names or None), ("contractAmount", _money(sum((line.line_amount for line in order.lines.all()), Decimal("0")) if order else None, can_see_finance)), ("plannedArrival", order.required_date if order else None), ("purchaseContract", order.number if order else None), ("contractStatus", order.status if order else None), ("deliveryWarehouse", (order.header or {}).get("deliveryAddress") if order else None)]
            tables.append(_table("purchase-lines", "采购明细", [{"key": "purchaseOrder", "label": "采购合同"}, {"key": "supplier", "label": "供应商"}, {"key": "item", "label": "物料"}, {"key": "quantity", "label": "数量"}, {"key": "unitPrice", "label": "单价"}, {"key": "requiredDate", "label": "到货日期"}, {"key": "amount", "label": "金额"}, {"key": "status", "label": "状态"}, {"key": "orderAction", "label": "下单操作"}], purchase_rows))
        elif node_id == "approval":
            review = order_reviews[-1] if order_reviews else None
            fields += [("supplier", supplier_names or None), ("purchaseContract", orders[0].number if orders else None), ("orderAmount", _money(sum((line.line_amount for order in orders for line in order.lines.all()), Decimal("0")), can_see_finance) if orders else None), ("plannedArrival", orders[0].required_date if orders else None), ("buyer", _person(ctx, orders[0].buyer_user_id) if orders else None), ("approvalStatus", review.status if review else None)]
        elif node_id == "inspection":
            fields += [("arrivalWarehouse", (warehouse[0].source_snapshot or {}).get("warehouseName") if warehouse else None), ("arrivalMaterial", ", ".join(sorted({line.item_name for order in orders for line in order.lines.all()})) or None), ("arrivalQuantity", str(sum((fact.received_quantity for fact in warehouse), Decimal("0"))) if warehouse else None), ("inspectionOwner", (warehouse[0].source_snapshot or {}).get("inspectorName") if warehouse else None), ("logisticsStatus", warehouse[0].status if warehouse else None), ("inspectionStatus", warehouse[0].status if warehouse else None)]
            tables.append(_table("arrival-inspection", "到货检验记录", [{"key": "supplier", "label": "供应商"}, {"key": "logisticsNo", "label": "物流单号"}, {"key": "arrivalDate", "label": "到货日期"}, {"key": "arrivalQuantity", "label": "本次到货数量"}, {"key": "inspectionResult", "label": "验收结果"}, {"key": "inspector", "label": "验收人"}, {"key": "inspectionNote", "label": "验收说明"}], warehouse_rows))
        elif node_id == "warehouse":
            fields += [("warehouse", (warehouse[0].source_snapshot or {}).get("warehouseName") if warehouse else None), ("targetLocation", (warehouse[0].source_snapshot or {}).get("location") if warehouse else None), ("inboundQuantity", str(sum((fact.qualified_quantity for fact in warehouse), Decimal("0"))) if warehouse else None), ("inboundNumber", (warehouse[0].source_snapshot or {}).get("documentNumber") if warehouse else None), ("inboundOperator", (warehouse[0].source_snapshot or {}).get("operatorName") if warehouse else None), ("inboundStatus", "已入库" if warehouse and all(fact.qualified_quantity for fact in warehouse) else None)]
            tables.append(_table("warehouse-receipts", "入库记录", [{"key": "item", "label": "采购明细"}, {"key": "quantity", "label": "入库数量"}, {"key": "status", "label": "入库状态"}], [{"id": str(fact.id), "item": fact.source_snapshot.get("itemName"), "quantity": str(fact.qualified_quantity), "status": fact.status} for fact in warehouse]))
        elif node_id == "payment":
            fields += [("payee", ", ".join(sorted({request.payee_name for request in payments})) or None), ("payableAmount", _money(sum((request.amount for request in payments), Decimal("0")), can_see_finance) if payments else None), ("paymentMethod", ", ".join(sorted({request.payment_method for request in payments})) or None), ("paymentStatus", ", ".join(sorted({request.status for request in payments})) or None), ("paymentBasis", ", ".join(sorted({request.number for request in payments})) or None), ("paymentOwner", _person(ctx, payments[0].requester_user_id) if payments else None)]
            tables.append(_table("payments", "付款记录", [{"key": "number", "label": "付款申请"}, {"key": "payee", "label": "收款方"}, {"key": "amount", "label": "金额"}, {"key": "status", "label": "状态"}, {"key": "date", "label": "计划付款日"}, {"key": "paid", "label": "已付款"}], payment_rows))
            tables.extend([
                _table("payment-pool", "待付款申请池", [{"key": "number", "label": "付款申请"}, {"key": "payee", "label": "收款方"}, {"key": "amount", "label": "金额"}, {"key": "status", "label": "状态"}], [row for row in payment_rows if row["status"] in {"pool", "running", "partial"}]),
                _table("payment-form", "付款表单", [{"key": "field", "label": "字段"}, {"key": "value", "label": "值"}], []),
                _table("finance-tasks", "财务付款任务", [{"key": "number", "label": "任务"}, {"key": "status", "label": "状态"}, {"key": "date", "label": "日期"}], payment_rows),
                _table("payment-statistics", "付款统计", [{"key": "metric", "label": "统计项"}, {"key": "value", "label": "值"}], [{"id": "payment-count", "metric": "付款申请数", "value": len(payment_rows)}, {"id": "paid-total", "metric": "已付款金额", "value": _money(sum((Decimal(str(row.get("paid") or 0)) for row in payment_rows), Decimal("0")), can_see_finance)}]),
            ])
        elif node_id == "invoice":
            total = sum((line.line_amount for order in orders for line in order.lines.all()), Decimal("0"))
            matched = sum((allocation.amount for invoice in invoices for allocation in invoice.allocations.all() if allocation.purchase_order_id in order_ids), Decimal("0"))
            fields += [("supplier", supplier_names or None), ("invoiceType", ", ".join(sorted({invoice.invoice_type for invoice in invoices})) or None), ("invoiceNumber", ", ".join(invoice.invoice_number for invoice in invoices) or None), ("orderAmount", _money(total, can_see_finance) if orders else None), ("matchedAmount", _money(matched, can_see_finance) if invoices else None), ("unmatchedAmount", _money(max(Decimal("0"), total - matched), can_see_finance) if orders else None), ("matchStatus", "已匹配" if invoices and matched >= total else ("部分匹配" if matched else None))]
            tables.append(_table("invoices", "发票记录", [{"key": "invoiceDate", "label": "发票日期"}, {"key": "number", "label": "号码"}, {"key": "type", "label": "类型"}, {"key": "amount", "label": "金额"}, {"key": "supplier", "label": "供应商"}, {"key": "note", "label": "备注"}], invoice_rows))
            tables.extend([
                _table("invoice-entry", "发票录入", [{"key": "field", "label": "字段"}, {"key": "value", "label": "值"}], []),
                _table("invoice-purchase-orders", "采购订单", [{"key": "purchaseOrder", "label": "采购合同"}, {"key": "supplier", "label": "供应商"}, {"key": "amount", "label": "金额"}], [{"id": str(order.id), "purchaseOrder": order.number, "supplier": _supplier(order), "amount": _money(sum((line.line_amount for line in order.lines.all()), Decimal("0")), can_see_finance)} for order in orders]),
                _table("invoice-allocation", "订单明细分摊", [{"key": "invoice", "label": "发票"}, {"key": "purchaseOrder", "label": "采购合同"}, {"key": "amount", "label": "匹配金额"}], [{"id": str(allocation.id), "invoice": allocation.invoice.invoice_number, "purchaseOrder": allocation.purchase_order.number if allocation.purchase_order_id else None, "amount": _money(allocation.amount, can_see_finance)} for invoice in invoices for allocation in invoice.allocations.all()]),
                _table("invoice-statistics", "发票统计", [{"key": "metric", "label": "统计项"}, {"key": "value", "label": "值"}], [{"id": "invoice-count", "metric": "发票数", "value": len(invoice_rows)}, {"id": "matched-total", "metric": "已匹配金额", "value": _money(matched, can_see_finance)}]),
            ])
        elif node_id == "expense":
            fields += [("transportFee", _money(sum((expense.amount for expense in expenses if expense.category == "运输费"), Decimal("0")), can_see_finance) if expenses else None), ("handlingFee", _money(sum((expense.amount for expense in expenses if expense.category == "搬运费"), Decimal("0")), can_see_finance) if expenses else None), ("inspectionFee", _money(sum((expense.amount for expense in expenses if expense.category == "检测费"), Decimal("0")), can_see_finance) if expenses else None), ("expenseTarget", task.number), ("expenseOwner", _person(ctx, expenses[0].created_by_user_id) if expenses else None), ("expenseStatus", ", ".join(sorted({expense.status for expense in expenses})) or None)]
            tables.append(_table("expenses", "辅助费用记录", [{"key": "date", "label": "费用日期"}, {"key": "category", "label": "类别"}, {"key": "amount", "label": "金额"}, {"key": "owner", "label": "登记人"}, {"key": "status", "label": "状态"}, {"key": "note", "label": "说明"}], expense_rows))
            tables.extend([
                _table("expense-pool", "待分摊费用", [{"key": "date", "label": "费用日期"}, {"key": "category", "label": "类别"}, {"key": "amount", "label": "金额"}], expense_rows),
                _table("expense-form", "费用表单", [{"key": "field", "label": "字段"}, {"key": "value", "label": "值"}], []),
                _table("expense-statistics", "费用统计", [{"key": "metric", "label": "统计项"}, {"key": "value", "label": "值"}], [{"id": "expense-count", "metric": "费用数", "value": len(expense_rows)}, {"id": "expense-total", "metric": "费用合计", "value": _money(sum((expense.amount for expense in expenses), Decimal("0")), can_see_finance)}]),
            ])
        elif node_id == "archive":
            fields += [("purchaseOrderNumber", task.number), ("completeness", archive.checklist if archive and not partial else None), ("archiveMaterials", ["采购合同", "仓库回执", "退货与物流", "辅费", "发票", "付款凭证"]), ("archiver", _person(ctx, archive.archived_by_user_id) if archive else None), ("archiveTime", archive.archived_at if archive else None), ("archiveStatus", archive.status if archive else None)]
            tables.append(_table("archive-files", "归档附件", [{"key": "objectType", "label": "资料类型"}, {"key": "attachmentId", "label": "附件"}], archive_files))
            tables.extend([
                _table("archive-contract", "采购合同", [{"key": "purchaseOrder", "label": "采购合同"}, {"key": "status", "label": "状态"}], [{"id": str(order.id), "purchaseOrder": order.number, "status": order.status} for order in orders]),
                _table("archive-warehouse", "仓库回执", [{"key": "id", "label": "回执"}, {"key": "status", "label": "状态"}], [{"id": str(fact.id), "status": fact.status} for fact in warehouse]),
                _table("archive-returns", "退货与物流", [{"key": "number", "label": "退货单"}, {"key": "quantity", "label": "数量"}, {"key": "status", "label": "状态"}, {"key": "trackingNumber", "label": "物流单号"}], return_rows),
                _table("archive-expenses", "辅费", [{"key": "number", "label": "费用单"}, {"key": "amount", "label": "金额"}], [{"id": row["id"], "number": next((expense.number for expense in expenses if str(expense.id) == row["id"]), None), "amount": row["amount"]} for row in expense_rows]),
                _table("archive-invoices", "发票", [{"key": "number", "label": "发票号码"}, {"key": "amount", "label": "金额"}], [{"id": row["id"], "number": row["number"], "amount": row["amount"]} for row in invoice_rows]),
                _table("archive-payments", "付款凭证", [{"key": "number", "label": "付款申请"}, {"key": "paid", "label": "已付款"}], [{"id": row["id"], "number": row["number"], "paid": row["paid"]} for row in payment_rows]),
            ])

        operation_rows = _operations(task, node_id, operation_labels, ctx, status)
        completed_operations = sum(1 for operation in operation_rows if operation["status"] == "completed")
        percent = 100 if status == "completed" else round(completed_operations * 100 / len(operation_rows)) if completed_operations else 0
        if node_id == "request":
            from .receipts import receipt_summary
            receipts = receipt_summary(task, visible_product_ids=allowed)
            percent = min(99, round(receipts["received"] * 100 / receipts["total"])) if receipts["pending"] and receipts["total"] else percent
        nodes.append({
            "id": node_id,
            "label": label,
            "role": role,
            "requirement": requirement,
            "status": status,
            "percent": percent,
            "owner": list({operation["owner"]["id"]: operation["owner"]
                           for operation in operation_rows if operation["owner"]["id"]}.values()),
            "fields": [_field(FIELD_LABELS.get(key, key), value, key) for key, value in fields],
            "operations": operation_rows,
            "tables": tables,
            "relatedRecords": node_records.get(node_id, []),
            "archiveId": str(archive.id) if node_id == "archive" and archive else None,
            "archiveVersion": str(archive.row_version) if node_id == "archive" and archive else None,
            "archiveConclusion": archive.conclusion if node_id == "archive" and archive and not partial else "",
            "archiveChecks": evaluate_archive(task) if node_id == "archive" and not partial else [],
            "expenseConfirmed": bool(flow_state and flow_state.expense_confirmed_at) if node_id == "expense" else None,
            "noExternalPurchase": bool(flow_state and flow_state.no_external_purchase) if node_id == "archive" else None,
            "capabilities": _capabilities(ctx, task, node_id),
            "emptyState": "暂无记录" if not tables or not any(table["rows"] for table in tables) else None,
            "pendingState": "待回传" if status == "not_reached" else None,
            "subblocks": subblocks if node_id in {"bom", "inspection", "warehouse"} else {},
        })

    result = wire({
        "task": {**record(task), "title": task.title, "number": task.number},
        "summary": {**common, "supplier": supplier_names or None, "status": task.status},
        "nodes": nodes,
        "audit": [] if partial else [record(row) for row in BusinessAction.objects.filter(object_id=task.id).order_by("-created_at")[:100]],
        "reminders": {"open": task.reminders.filter(status="open").count(), "total": task.reminders.count()},
        "bomRuns": [record(run) for run in runs],
        "purchaseOrders": [record(order) for order in orders],
        "productionOrders": [record(order) for order in visible_production(ctx).filter(task=task)],
        "workshopFacts": [record(row) for row in readable_tasks(ctx).filter(procurement_task=task)],
        "warehouseFacts": [record(row) for row in warehouse],
        "settlementFacts": {"payments": payment_rows, "invoices": invoice_rows, "expenses": expense_rows},
        "errors": [],
    })
    result["taskFlow"] = _task_flow_projection(task, nodes, ctx, node_records)
    return result


def visible_task(ctx, task_id):
    return visible_tasks(ctx).filter(pk=task_id).first()
