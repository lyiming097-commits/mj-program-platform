from decimal import Decimal

from django.db.models import Q, Sum
from django.http import JsonResponse

from ..models import (
    Contract,
    ExpenseAllocation,
    FinanceTaskItem,
    ProductionOrder,
    SalesShipmentRecord,
    UrgeTask,
)
from ..permissions import APP_PERMISSION_ADMIN, get_request_app_permission
from ..serializers import serialize_contract, serialize_order, serialize_shipment, serialize_urge_task
from ..services.orders import parse_date
from .common import api_endpoint, authorized_orders, require_business_roles
from .finance import _finance_queryset
from .shipping import _queryset as _shipment_queryset


def _sales_shipment_queryset(request):
    """Return local sales shipments visible to the effective user."""
    queryset = SalesShipmentRecord.objects.filter(
        Q(order__isnull=True) | Q(order__deleted_at__isnull=True),
    ).select_related("order").prefetch_related("lines")
    if get_request_app_permission(request) == APP_PERMISSION_ADMIN:
        return queryset

    user_id = str(getattr(request, "auth_user_id", "") or "").strip()
    if not user_id:
        return queryset.none()
    return queryset.filter(
        Q(order__isnull=False, order__owner_user_id=user_id)
        | Q(order__isnull=False, order__business_user_id=user_id)
        | Q(order__isnull=False, order__created_by_id=user_id)
        | Q(order__isnull=True, owner_user_id=user_id)
        | Q(order__isnull=True, owner_user_id="", created_by_id=user_id)
    ).distinct()


def _sales_shipment_subject(item):
    order = item.order
    shipment_id = str(item.id)
    customer_snapshot = (
        item.crm_customer_snapshot
        if isinstance(item.crm_customer_snapshot, dict) and item.crm_customer_snapshot
        else order.crm_customer_snapshot
        if order is not None and isinstance(order.crm_customer_snapshot, dict)
        else {}
    )
    customer_id = str(
        item.crm_customer_id
        or getattr(order, "crm_customer_id", "")
        or ""
    )
    customer_name = str(
        item.customer_name
        or getattr(order, "customer_name", "")
        or ""
    )
    owner_id = str(
        getattr(order, "owner_user_id", "")
        or item.owner_user_id
        or item.created_by_id
        or ""
    )
    owner_name = str(
        getattr(order, "owner_name", "")
        or item.owner_name
        or item.created_by_name
        or item.created_by_id
        or ""
    )
    rows = list(item.lines.all())
    line_items = [{
        "id": str(row.id),
        "productNo": row.crm_product_line_id or row.kingdee_code or "",
        "productLineId": row.crm_product_line_id or "",
        "productId": row.crm_product_id or None,
        "kingdeeCode": row.kingdee_code or "",
        "productName": row.product_name or "",
        "specification": row.specification or "",
        "specModel": row.specification or "",
        "brandModel": row.brand_model or "",
        "quantity": float(row.shipped_quantity or 0),
        "shippedQuantity": float(row.shipped_quantity or 0),
        # This workflow has no receipt confirmation state. Do not represent a
        # dispatched quantity as delivered; the client renders shippedQuantity
        # for records whose recordSource is ``sales``.
        "deliveredQuantity": None,
        "unit": row.unit or "",
    } for row in rows]
    is_contract_shipment = order is not None
    shipment_date = item.shipment_date.isoformat() if item.shipment_date else ""
    return {
        "id": shipment_id,
        "shipmentId": shipment_id,
        "shipmentNo": shipment_id,
        "recordSource": "sales",
        "salesContractId": str(order.id) if order is not None else "",
        "contractId": str(order.id) if order is not None else "",
        # orderNo belongs to the retired ProductionOrder domain. Supplying a
        # SalesOrderRecord id here would make the client open the wrong API.
        "orderNo": "",
        "contractNo": str(getattr(order, "order_no", "") or ""),
        "projectName": str(getattr(order, "project_name", "") or ""),
        "hasContract": is_contract_shipment,
        "isContractShipment": is_contract_shipment,
        "kind": "order" if is_contract_shipment else "non_order",
        "kindLabel": "订单发货" if is_contract_shipment else "无合同发货",
        "customer": customer_name,
        "customerName": customer_name,
        "crmCustomerId": customer_id,
        "crmCustomerSnapshot": customer_snapshot,
        "companyEntityId": item.crm_company_entity_id or "",
        "companyName": item.company_name or "",
        "ownerId": owner_id,
        "owner": owner_name,
        "ownerName": owner_name,
        "carrier": item.logistics_company or "",
        "logisticsCompany": item.logistics_company or "",
        "trackingNo": item.tracking_no or "",
        "actualFreight": float(item.actual_freight or 0),
        "freightAmount": float(item.actual_freight or 0),
        "shippingAddress": item.delivery_address or "",
        "deliveryAddress": item.delivery_address or "",
        "shipmentDate": shipment_date,
        "shippedAt": shipment_date,
        "receivedAt": "",
        "status": item.status,
        "statusLabel": item.status,
        "note": item.note or "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "totalQuantity": float(sum((row.shipped_quantity for row in rows), Decimal("0"))),
        "items": line_items,
    }


def _merge_shipment_subjects(sales_rows, legacy_rows):
    merged = []
    seen = set()
    for row in [*sales_rows, *legacy_rows]:
        key = (
            str(row.get("recordSource") or "legacy"),
            str(row.get("shipmentId") or row.get("shipmentNo") or row.get("id") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        merged.append(row)
    return sorted(
        merged,
        key=lambda row: (
            str(row.get("shipmentDate") or row.get("shippedAt") or row.get("createdAt") or ""),
            str(row.get("shipmentNo") or ""),
        ),
        reverse=True,
    )


def _filter_orders_by_relation_date(queryset, date_from, date_to):
    if not date_from and not date_to:
        return queryset

    def bounded(field):
        lookups = {}
        if date_from:
            lookups[f"{field}__gte"] = date_from
        if date_to:
            lookups[f"{field}__lte"] = date_to
        return Q(**lookups)

    signed_at = Q(contract__signed_at__isnull=False) & bounded("contract__signed_at__date")
    sign_date = (
        Q(contract__signed_at__isnull=True, contract__sign_date__isnull=False)
        & bounded("contract__sign_date")
    )
    created_at = (
        Q(contract__signed_at__isnull=True, contract__sign_date__isnull=True)
        & bounded("created_at__date")
    )
    return queryset.filter(signed_at | sign_date | created_at)


def _finance_subject(task, item):
    detail = task.detail if isinstance(task.detail, dict) else {}
    order = getattr(item, "order", None)
    # Finance rows created before the CRM columns were introduced can have an
    # empty task-level identity even though their linked order is already
    # bound.  Expose the same effective identity used by the query filter so
    # a CRM customer view remains self-consistent after reload.
    effective_crm_id = str(task.crm_customer_id or getattr(order, "crm_customer_id", "") or "")
    task_snapshot = task.crm_customer_snapshot if isinstance(task.crm_customer_snapshot, dict) else {}
    order_snapshot = getattr(order, "crm_customer_snapshot", {})
    effective_snapshot = task_snapshot or (order_snapshot if isinstance(order_snapshot, dict) else {})
    non_order = detail.get("nonOrder") is True
    return {
        "taskNo": task.task_no,
        "kind": task.kind,
        "kindLabel": task.get_kind_display(),
        "nonOrder": non_order,
        "orderNo": item.order_id or "",
        "productNo": item.product_id or "",
        "customer": task.customer,
        "crmCustomerId": effective_crm_id,
        "crmCustomerSnapshot": effective_snapshot,
        "owner": str(detail.get("owner") or task.requested_by or ""),
        "businessDate": str(detail.get("businessDate") or ""),
        "amount": float(item.amount),
        "completedAmount": float(item.completed_amount),
        "phase": task.phase,
        "phaseLabel": task.get_phase_display(),
        "status": task.status,
        "statusLabel": task.get_status_display(),
        "attribute": task.invoice_attribute if task.kind == "invoice" else task.payment_attribute,
        "invoiceType": task.invoice_type,
        "paymentMethod": task.payment_method,
        "number": str(detail.get("invoiceNo") or detail.get("receiptNo") or ""),
        "counterparty": str(
            detail.get("title") or task.customer
            if task.kind == "invoice"
            else detail.get("payer") or task.customer
        ),
        "signRecord": str(detail.get("signRecord") or ""),
        "contents": detail.get("contents") if isinstance(detail.get("contents"), list) else [],
        "note": task.note,
        "attachments": task.attachments,
        "requestedAt": task.requested_at.isoformat() if task.requested_at else "",
    }


@api_endpoint(["GET"])
def customer_relations(request):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    customer = request.GET.get("customer", "").strip()
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    sales = request.GET.get("sales", "").strip()
    term = request.GET.get("q", "").strip()
    date_from_text = request.GET.get("dateFrom", "").strip()
    date_to_text = request.GET.get("dateTo", "").strip()
    date_from = parse_date(date_from_text, "开始日期") if date_from_text else None
    date_to = parse_date(date_to_text, "结束日期") if date_to_text else None
    if date_from and date_to and date_from > date_to:
        date_from, date_to = date_to, date_from

    scoped_orders = authorized_orders(
        request,
        ProductionOrder.objects.prefetch_related("products", "bonus_items__settlement"),
    )
    scoped_shipments = _shipment_queryset(request)
    scoped_sales_shipments = _sales_shipment_queryset(request)
    scoped_finance = _finance_queryset(request)

    customer_options = set(scoped_orders.values_list("customer", flat=True))
    customer_options.update(scoped_shipments.values_list("customer", flat=True))
    customer_options.update(scoped_sales_shipments.values_list("customer_name", flat=True))
    customer_options.update(
        scoped_sales_shipments.filter(customer_name="", order__isnull=False)
        .exclude(order__customer_name="")
        .values_list("order__customer_name", flat=True)
    )
    customer_options.update(scoped_finance.values_list("customer", flat=True))
    sales_options = set(scoped_orders.exclude(sales="").values_list("sales", flat=True))
    for task in scoped_finance:
        detail = task.detail if isinstance(task.detail, dict) else {}
        owner = str(detail.get("owner") or task.requested_by or "").strip()
        if owner:
            sales_options.add(owner)
    sales_options.update(scoped_shipments.exclude(owner="").values_list("owner", flat=True))
    sales_options.update(
        scoped_sales_shipments.filter(order__isnull=False)
        .exclude(order__owner_name="")
        .values_list("order__owner_name", flat=True)
    )
    sales_options.update(
        scoped_sales_shipments.filter(order__isnull=False, order__owner_name="")
        .exclude(owner_name="")
        .values_list("owner_name", flat=True)
    )
    sales_options.update(
        scoped_sales_shipments.filter(order__isnull=True)
        .exclude(owner_name="")
        .values_list("owner_name", flat=True)
    )

    related_orders = scoped_orders
    if customer:
        related_orders = related_orders.filter(customer=customer)
    if crm_customer_id:
        related_orders = related_orders.filter(crm_customer_id=crm_customer_id)
    if sales:
        related_orders = related_orders.filter(sales=sales)
    related_orders = related_orders.distinct()
    related_order_ids = list(related_orders.values_list("order_no", flat=True))

    orders = related_orders
    if term:
        orders = orders.filter(Q(customer__icontains=term) | Q(sales__icontains=term))
    orders = _filter_orders_by_relation_date(orders, date_from, date_to).distinct()
    order_ids = list(orders.values_list("order_no", flat=True))

    shipments = scoped_shipments.filter(Q(order_id__in=related_order_ids) | Q(order__isnull=True))
    if customer:
        shipments = shipments.filter(customer=customer)
    if crm_customer_id:
        # A shipment created before CRM binding may have an empty
        # ``Shipment.crm_customer_id`` while its order already carries the
        # authoritative customer reference.  The shipping collection endpoint
        # treats that order identity as effective; customer relations must use
        # the same rule or a CRM handoff silently loses historical logistics.
        shipments = shipments.filter(
            Q(crm_customer_id=crm_customer_id)
            | Q(order__crm_customer_id=crm_customer_id),
        )
    if sales:
        shipments = shipments.filter(Q(order__sales=sales) | Q(order__isnull=True, owner=sales))
    if term:
        shipments = shipments.filter(Q(customer__icontains=term) | Q(owner__icontains=term))
    if date_from:
        shipments = shipments.filter(shipped_at__date__gte=date_from)
    if date_to:
        shipments = shipments.filter(shipped_at__date__lte=date_to)
    shipments = shipments.distinct()

    sales_shipments = scoped_sales_shipments
    if customer:
        sales_shipments = sales_shipments.filter(
            Q(customer_name=customer)
            | Q(customer_name="", order__customer_name=customer),
        )
    if crm_customer_id:
        sales_shipments = sales_shipments.filter(
            Q(crm_customer_id=crm_customer_id)
            | Q(crm_customer_id="", order__crm_customer_id=crm_customer_id),
        )
    if sales:
        sales_shipments = sales_shipments.filter(
            Q(order__isnull=False, order__owner_name=sales)
            | Q(order__isnull=False, order__owner_name="", owner_name=sales)
            | Q(order__isnull=True, owner_name=sales),
        )
    if term:
        sales_shipments = sales_shipments.filter(
            Q(customer_name__icontains=term)
            | Q(order__customer_name__icontains=term)
            | Q(owner_name__icontains=term)
            | Q(registrar__icontains=term)
            | Q(logistics_company__icontains=term)
            | Q(tracking_no__icontains=term)
            | Q(order__order_no__icontains=term)
            | Q(order__project_name__icontains=term)
            | Q(order__owner_name__icontains=term)
            | Q(lines__product_name__icontains=term)
            | Q(lines__specification__icontains=term)
        )
    if date_from:
        sales_shipments = sales_shipments.filter(shipment_date__gte=date_from)
    if date_to:
        sales_shipments = sales_shipments.filter(shipment_date__lte=date_to)
    sales_shipments = sales_shipments.distinct()

    finance_tasks = scoped_finance.filter(Q(items__order_id__in=related_order_ids) | Q(detail__nonOrder=True))
    if customer:
        finance_tasks = finance_tasks.filter(customer=customer)
    if crm_customer_id:
        # Finance tasks have the same legacy shape as shipments: order-linked
        # rows can predate the task-level CRM column.  Include them through
        # the linked order, while retaining the direct identity for non-order
        # tasks and newer rows.
        finance_tasks = finance_tasks.filter(
            Q(crm_customer_id=crm_customer_id)
            | Q(items__order__crm_customer_id=crm_customer_id),
        )
    if sales:
        finance_tasks = finance_tasks.filter(
            Q(items__order__sales=sales)
            | Q(detail__nonOrder=True, detail__owner=sales)
            | Q(detail__nonOrder=True, requested_by=sales)
        )
    if term:
        finance_tasks = finance_tasks.filter(
            Q(customer__icontains=term)
            | Q(requested_by__icontains=term)
            | Q(items__order__sales__icontains=term)
        )
    if date_from:
        finance_tasks = finance_tasks.filter(requested_at__date__gte=date_from)
    if date_to:
        finance_tasks = finance_tasks.filter(requested_at__date__lte=date_to)
    finance_tasks = finance_tasks.distinct().prefetch_related("items__order", "items__product")

    contracts = Contract.objects.filter(order_id__in=order_ids).select_related("order").prefetch_related("lines", "fees", "reviews__levels__tasks")
    expenses = ExpenseAllocation.objects.filter(order_id__in=related_order_ids).select_related("expense", "order", "product")
    if term:
        expenses = expenses.filter(
            Q(order__customer__icontains=term)
            | Q(order__sales__icontains=term)
            | Q(expense__customer__icontains=term)
            | Q(expense__sales__icontains=term)
        )
    if date_from:
        expenses = expenses.filter(expense__incurred_at__date__gte=date_from)
    if date_to:
        expenses = expenses.filter(expense__incurred_at__date__lte=date_to)
    urges = UrgeTask.objects.filter(order_id__in=related_order_ids).select_related("order", "product")
    if term:
        urges = urges.filter(Q(order__customer__icontains=term) | Q(order__sales__icontains=term))
    if date_from:
        urges = urges.filter(created_at__date__gte=date_from)
    if date_to:
        urges = urges.filter(created_at__date__lte=date_to)
    products = [product for order in orders for product in order.products.all()]
    order_amount = sum((product.amount for product in products), Decimal("0"))
    shipment_done = sum((
        product.amount * min(product.quantity, product.shipped_quantity) / product.quantity
        for product in products if product.quantity
    ), Decimal("0"))
    invoice_done = sum((min(product.amount, product.invoice_completed_amount) for product in products), Decimal("0"))
    payment_done = sum((min(product.amount, product.payment_completed_amount) for product in products), Decimal("0"))

    finance_subjects = {"invoice": [], "payment": []}
    for task in finance_tasks:
        for item in task.items.all():
            if item.order_id and item.order_id not in related_order_ids:
                continue
            finance_subjects[task.kind].append(_finance_subject(task, item))

    sales_shipment_count = sales_shipments.count()
    legacy_shipment_count = shipments.count()
    shipment_subjects = _merge_shipment_subjects(
        [
            _sales_shipment_subject(item)
            for item in sales_shipments.order_by("-shipment_date", "-created_at")[:200]
        ],
        [
            {**serialize_shipment(item), "recordSource": "legacy"}
            for item in shipments.order_by("-shipped_at", "-created_at")[:200]
        ],
    )

    return JsonResponse({
        "ok": True,
        "filters": {
            "customers": sorted(value for value in customer_options if value),
            "sales": sorted(value for value in sales_options if value),
        },
        "summary": {
            "orderCount": len(order_ids),
            "orderAmount": float(order_amount),
            "shipmentCount": sales_shipment_count + legacy_shipment_count,
            "shipmentDue": float(order_amount),
            "shipmentDone": float(shipment_done),
            "shipmentPending": float(max(Decimal("0"), order_amount - shipment_done)),
            "invoiceAmount": float(invoice_done),
            "invoiceDue": float(order_amount),
            "invoiceDone": float(invoice_done),
            "invoicePending": float(max(Decimal("0"), order_amount - invoice_done)),
            "paymentAmount": float(payment_done),
            "paymentDue": float(order_amount),
            "paymentDone": float(payment_done),
            "paymentPending": float(max(Decimal("0"), order_amount - payment_done)),
            "expenseAmount": float(expenses.aggregate(total=Sum("amount"))["total"] or 0),
        },
        "orders": [serialize_order(order) for order in orders[:200]],
        "subjects": {
            "contracts": [serialize_contract(item) for item in contracts[:200]],
            "shipments": shipment_subjects[:200],
            "invoices": finance_subjects["invoice"][:300],
            "payments": finance_subjects["payment"][:300],
            "expenses": [{
                "expenseNo": item.expense_id,
                "orderNo": item.order_id,
                "productNo": item.product_id or "",
                "category": item.expense.category,
                "subject": item.expense.subject,
                "customer": item.order.customer,
                "crmCustomerId": str(item.expense.crm_customer_id or item.order.crm_customer_id or ""),
                "crmCustomerSnapshot": item.expense.crm_customer_snapshot if isinstance(item.expense.crm_customer_snapshot, dict) and item.expense.crm_customer_snapshot else (item.order.crm_customer_snapshot if isinstance(item.order.crm_customer_snapshot, dict) else {}),
                "sales": item.order.sales or item.expense.sales,
                "amount": float(item.amount),
                "incurredAt": item.expense.incurred_at.isoformat(),
                "note": item.expense.note,
                "attachments": item.expense.attachments,
                "allocatedAt": item.allocated_at.isoformat(),
            } for item in expenses[:300]],
            "urges": [serialize_urge_task(item) for item in urges[:300]],
        },
    })
