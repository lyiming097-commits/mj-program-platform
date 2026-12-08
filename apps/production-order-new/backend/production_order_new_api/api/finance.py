import hashlib
import uuid
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db.models import Q
from django.http import FileResponse, JsonResponse
from django.utils import timezone

from ..models import BonusSettlement, Expense, ExpenseAllocation, FinanceAttachment, FinanceTask, PaymentAllocation, PaymentReceipt, ProductionOrder
from ..serializers import (
    serialize_expense,
    serialize_finance_attachment,
    serialize_finance_task,
    serialize_order,
    serialize_receipt,
)
from ..services.finance import (
    advance_finance_task,
    allocate_expense,
    allocate_receipt,
    bonus_summary,
    confirm_order_expenses,
    create_bonus_settlement,
    create_expense,
    create_expense_with_allocations,
    create_finance_task,
    create_receipt,
    create_receipt_with_allocations,
    delete_expense,
    delete_receipt,
    issue_finance_task,
    refund_payment_allocation,
    pay_bonus_settlement,
    register_order_expense,
    simulate_bonus_settlement,
    update_expense,
    update_expense_with_allocations,
    update_finance_task,
    update_receipt_with_allocations,
    void_finance_task,
)
from ..services import DomainError
from ..services.orders import parse_date
from .crm_guards import (
    inherit_order_customer,
    require_crm_company_entity,
    require_crm_customer,
    require_order_crm_for_write,
)
from .common import (
    actor,
    api_endpoint,
    authorized_orders,
    body,
    positive_int,
    request_business_role,
    require_authorized_order_numbers,
    require_authorized_payload_orders,
    require_business_roles,
    resolved_business_roles,
)


def _finance_queryset(request=None):
    queryset = FinanceTask.objects.prefetch_related("items__order", "items__product")
    if request is None or resolved_business_roles(request).intersection({"manager", "finance"}):
        return queryset
    current_actor = actor(request)
    own_non_order = Q(detail__nonOrder=True, requested_by_id=current_actor["actor_id"])
    if current_actor["actor_id"]:
        own_non_order |= Q(detail__nonOrder=True, detail__ownerId=current_actor["actor_id"])
        own_non_order |= Q(detail__nonOrder=True, requested_by_id="", requested_by=current_actor["actor_name"])
        own_non_order |= Q(detail__nonOrder=True, detail__ownerId="", detail__owner=current_actor["actor_name"])
    else:
        own_non_order = Q(detail__nonOrder=True, requested_by=current_actor["actor_name"])
        own_non_order |= Q(detail__nonOrder=True, detail__owner=current_actor["actor_name"])
    return queryset.filter(Q(items__order__in=authorized_orders(request)) | own_non_order).distinct()


def _expense_queryset(request):
    queryset = Expense.objects.prefetch_related("allocations__order")
    if resolved_business_roles(request).intersection({"manager", "finance"}):
        return queryset
    current_actor = actor(request)
    own = Q(created_by_id=current_actor["actor_id"])
    if current_actor["actor_id"]:
        own |= Q(created_by_id="", created_by=current_actor["actor_name"])
    else:
        own = Q(created_by=current_actor["actor_name"])
    assigned = Q(pk__in=[])
    if current_actor["actor_id"]:
        assigned |= Q(
            allocations__target_level="salesperson",
            allocations__target_id=current_actor["actor_id"],
        )
        assigned |= Q(
            allocations__target_level="customer",
            allocations__target_snapshot__ownerUserId=current_actor["actor_id"],
        )
        assigned |= Q(
            allocations__target_level="customer",
            allocations__target_snapshot__ownerId=current_actor["actor_id"],
        )
    return queryset.filter(
        own | assigned | Q(allocations__order__in=authorized_orders(request)),
    ).distinct()


def _receipt_queryset(request):
    queryset = PaymentReceipt.objects.prefetch_related("allocations__order", "allocations__product")
    if resolved_business_roles(request).intersection({"manager", "finance"}):
        return queryset
    current_actor = actor(request)
    own = Q(created_by_id=current_actor["actor_id"])
    if current_actor["actor_id"]:
        own |= Q(created_by_id="", created_by=current_actor["actor_name"])
    else:
        own = Q(created_by=current_actor["actor_name"])
    return queryset.filter(
        (own & Q(allocated_amount=0))
        | Q(allocations__order__in=authorized_orders(request)),
    ).distinct()


def _paginate(request, queryset, *, default_page_size):
    page = positive_int(request.GET.get("page"), 1, 1000000)
    page_size = positive_int(
        request.GET.get("pageSize") or request.GET.get("limit"),
        default_page_size,
        300,
    )
    total = queryset.count()
    start = (page - 1) * page_size
    return queryset[start:start + page_size], {
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": max(1, (total + page_size - 1) // page_size),
    }


def _authorized_payload_orders(request, payload, *, items_key="items"):
    rows = payload.get(items_key, [])
    rows = rows if isinstance(rows, list) else []
    order_numbers = {
        str(
            item.get("orderNo")
            or (item.get("targetId") if str(item.get("targetLevel") or "order").lower() in {"order", "contract"} else "")
            or ""
        ).strip()
        for item in rows
        if isinstance(item, dict) and str(
            item.get("orderNo")
            or (item.get("targetId") if str(item.get("targetLevel") or "order").lower() in {"order", "contract"} else "")
            or ""
        ).strip()
    }
    require_authorized_order_numbers(request, order_numbers)
    if not order_numbers:
        return []
    orders = list(authorized_orders(request).filter(order_no__in=order_numbers).select_related("contract"))
    by_no = {order.order_no: order for order in orders}
    return [by_no[order_no] for order_no in order_numbers if order_no in by_no]


def _inherit_payload_order_customer(payload, request, orders):
    if not orders:
        return payload
    for order in orders:
        require_order_crm_for_write(order)
    return inherit_order_customer(payload, request, orders[0], required=False)


def _verify_expense_allocation_customers(payload, request):
    allocations = payload.get("allocations")
    if not isinstance(allocations, list):
        return payload
    verified_rows = []
    for row in allocations:
        if not isinstance(row, dict) or str(row.get("targetLevel") or "order").lower() != "customer":
            verified_rows.append(row)
            continue
        target_id = str(row.get("targetId") or row.get("customerId") or row.get("crmCustomerId") or "").strip()
        verified = require_crm_customer({
            "crmCustomerId": target_id,
            "crmCustomerSnapshot": row.get("targetSnapshot") if isinstance(row.get("targetSnapshot"), dict) else {},
        }, request, required=True)
        verified_rows.append({
            **row,
            "targetId": verified["crmCustomerId"],
            "targetSnapshot": verified["crmCustomerSnapshot"],
        })
    return {**payload, "allocations": verified_rows}


FINANCE_ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024
FINANCE_ATTACHMENT_EXTENSIONS = {
    ".bmp", ".csv", ".doc", ".docx", ".gif", ".jpeg", ".jpg", ".pdf",
    ".png", ".ppt", ".pptx", ".rar", ".txt", ".webp", ".xls", ".xlsx", ".zip",
}


def _finance_attachment_root():
    try:
        root = Path(settings.FINANCE_ATTACHMENT_ROOT).resolve()
        root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise DomainError(
            "财务附件上传失败",
            code="ATTACHMENT_UPLOAD_FAILED",
            status=500,
        ) from exc
    return root


def _finance_attachment_owner(request, owner_type, owner_id, *, for_write=False):
    owner_type = str(owner_type or "").strip()
    owner_id = str(owner_id or "").strip()
    if owner_type == FinanceAttachment.OWNER_FINANCE_TASK:
        owner = _finance_queryset(request).get(pk=owner_id)
    elif owner_type == FinanceAttachment.OWNER_PAYMENT_RECEIPT:
        owner = _receipt_queryset(request).get(pk=owner_id)
        if for_write:
            require_business_roles(request, "finance", "manager")
    elif owner_type == FinanceAttachment.OWNER_EXPENSE:
        owner = _expense_queryset(request).get(pk=owner_id)
        if for_write and resolved_business_roles(request).isdisjoint({"finance", "manager"}):
            current_actor = actor(request)
            own = (
                owner.created_by_id == current_actor["actor_id"]
                if current_actor["actor_id"]
                else owner.created_by == current_actor["actor_name"]
            )
            if not own:
                raise DomainError("只能维护本人费用的附件", code="EXPENSE_SCOPE_FORBIDDEN", status=403)
    else:
        raise DomainError("附件所属类型无效", code="INVALID_ATTACHMENT_OWNER")
    return owner


def _attachment_owner_kwargs(owner_type, owner):
    return {
        "finance_task": owner if owner_type == FinanceAttachment.OWNER_FINANCE_TASK else None,
        "payment_receipt": owner if owner_type == FinanceAttachment.OWNER_PAYMENT_RECEIPT else None,
        "expense": owner if owner_type == FinanceAttachment.OWNER_EXPENSE else None,
    }


@api_endpoint(["GET", "POST"])
def finance_attachments(request):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    owner_type = request.POST.get("ownerType") if request.method == "POST" else request.GET.get("ownerType")
    owner_id = request.POST.get("ownerId") if request.method == "POST" else request.GET.get("ownerId")
    owner = _finance_attachment_owner(
        request,
        owner_type,
        owner_id,
        for_write=request.method == "POST",
    )
    if request.method == "GET":
        queryset = FinanceAttachment.objects.filter(
            owner_type=owner_type,
            deleted_at__isnull=True,
            **{f"{owner_type}_id": owner.pk},
        )
        return JsonResponse({
            "ok": True,
            "items": [serialize_finance_attachment(item) for item in queryset],
        })

    uploaded = request.FILES.get("file")
    if uploaded is None:
        raise DomainError("请选择附件文件", code="ATTACHMENT_REQUIRED")
    filename = Path(str(uploaded.name or "")).name.strip()
    extension = Path(filename).suffix.lower()
    if not filename or extension not in FINANCE_ATTACHMENT_EXTENSIONS:
        raise DomainError("附件格式不支持", code="ATTACHMENT_TYPE_NOT_ALLOWED")
    if uploaded.size <= 0:
        raise DomainError("附件不能为空", code="ATTACHMENT_EMPTY")
    if uploaded.size > FINANCE_ATTACHMENT_MAX_SIZE:
        raise DomainError("附件不能超过10 MB", code="ATTACHMENT_TOO_LARGE")
    owner_filter = {f"{owner_type}_id": owner.pk}
    stored_count = FinanceAttachment.objects.filter(
        owner_type=owner_type,
        deleted_at__isnull=True,
        **owner_filter,
    ).count()
    legacy_count = len(owner.attachments) if isinstance(getattr(owner, "attachments", None), list) else 0
    if stored_count + legacy_count >= 30:
        raise DomainError("单条记录最多上传30个附件", code="ATTACHMENT_LIMIT_EXCEEDED")
    stored_name = f"{uuid.uuid4().hex}{extension}"
    disk_path = _finance_attachment_root() / stored_name
    digest = hashlib.sha256()
    try:
        with disk_path.open("xb") as destination:
            for chunk in uploaded.chunks():
                digest.update(chunk)
                destination.write(chunk)
        attachment = FinanceAttachment.objects.create(
            owner_type=owner_type,
            name=filename[:255],
            stored_name=stored_name,
            content_type=str(uploaded.content_type or "")[:128],
            size=uploaded.size,
            sha256=digest.hexdigest(),
            uploaded_by_id=actor(request)["actor_id"],
            uploaded_by=actor(request)["actor_name"],
            **_attachment_owner_kwargs(owner_type, owner),
        )
    except Exception as exc:
        try:
            disk_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise DomainError(
            "财务附件上传失败",
            code="ATTACHMENT_UPLOAD_FAILED",
            status=500,
        ) from exc
    return JsonResponse({
        "ok": True,
        "created": True,
        "item": serialize_finance_attachment(attachment),
    }, status=201)


@api_endpoint(["GET", "DELETE"])
def finance_attachment_detail(request, attachment_id):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    attachment = FinanceAttachment.objects.get(pk=attachment_id, deleted_at__isnull=True)
    owner_id = attachment.finance_task_id or attachment.payment_receipt_id or attachment.expense_id
    _finance_attachment_owner(
        request,
        attachment.owner_type,
        owner_id,
        for_write=request.method == "DELETE",
    )
    if request.method == "DELETE":
        attachment.deleted_at = timezone.now()
        attachment.deleted_by = actor(request)["actor_name"] or actor(request)["actor_id"]
        attachment.save(update_fields=["deleted_at", "deleted_by"])
        return JsonResponse({"ok": True, "deleted": True, "id": str(attachment.id)})
    disk_path = (_finance_attachment_root() / attachment.stored_name).resolve()
    if disk_path.parent != _finance_attachment_root() or not disk_path.is_file():
        raise DomainError("附件文件不存在", code="ATTACHMENT_NOT_FOUND", status=404)
    return FileResponse(
        disk_path.open("rb"),
        as_attachment=True,
        filename=attachment.name,
        content_type=attachment.content_type or "application/octet-stream",
    )


def _requested_order_no(request):
    return request.GET.get("orderNo", "").strip()


def _filter_finance_order(queryset, request):
    """Narrow an already authorized task queryset to one exact order id."""
    order_no = _requested_order_no(request)
    return queryset.filter(items__order_id=order_no).distinct() if order_no else queryset


def _task_items_for_order(task, order_no):
    items = list(task.items.all())
    return [item for item in items if item.order_id == order_no] if order_no else items


def _serialize_finance_task(task, order_no):
    payload = serialize_finance_task(task)
    if not order_no:
        return payload
    payload["items"] = [item for item in payload["items"] if item["orderNo"] == order_no]
    payload["amount"] = float(sum(
        (item.amount for item in _task_items_for_order(task, order_no)),
        Decimal("0"),
    ))
    return payload


def _serialize_receipt_for_order(receipt, order_no):
    payload = serialize_receipt(receipt)
    if order_no:
        payload["allocations"] = [
            allocation
            for allocation in payload["allocations"]
            if allocation["orderNo"] == order_no
        ]
    return payload


def _finance_statistics(request, kind):
    queryset = _filter_finance_order(_finance_queryset(request), request).filter(kind=kind).exclude(
        items__order__deleted_at__isnull=False,
    ).distinct()
    order_no = _requested_order_no(request)
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    if crm_customer_id:
        # Order-level legacy finance tasks may have been created before the
        # task CRM columns were introduced. Their effective customer identity
        # lives on the linked order item, and ``serialize_finance_task``
        # exposes that same inherited identity to the client. Keep the
        # statistics query aligned with the serializer so a CRM handoff never
        # drops those rows.
        queryset = queryset.filter(
            Q(crm_customer_id=crm_customer_id)
            | Q(items__order__crm_customer_id=crm_customer_id),
        ).distinct()
    non_order = request.GET.get("nonOrder", "").strip().lower()
    if non_order in {"1", "true", "yes"}:
        queryset = queryset.filter(detail__nonOrder=True)
    elif non_order in {"0", "false", "no"}:
        queryset = queryset.exclude(detail__nonOrder=True)
    scope = request.GET.get("statsScope", "").strip()
    customer = request.GET.get("statsCustomer", "").strip()
    owner = request.GET.get("statsOwner", "").strip()
    sales = request.GET.get("statsSales", "").strip()
    attribute = request.GET.get("statsAttribute", "").strip()
    date_from = request.GET.get("statsDateFrom", "").strip()
    date_to = request.GET.get("statsDateTo", "").strip()
    if scope == "non_order":
        queryset = queryset.filter(detail__nonOrder=True)
    elif scope == "order":
        queryset = queryset.exclude(detail__nonOrder=True)
    if customer:
        queryset = queryset.filter(customer__icontains=customer)
    if owner:
        queryset = queryset.filter(Q(requested_by__icontains=owner) | Q(detail__owner__icontains=owner))
    if sales:
        queryset = queryset.filter(items__order__sales__icontains=sales).distinct()
    if attribute:
        field = "invoice_attribute" if kind == "invoice" else "payment_attribute"
        queryset = queryset.filter(**{field: attribute})
    if date_from:
        queryset = queryset.filter(requested_at__date__gte=parse_date(date_from, "统计开始日期"))
    if date_to:
        queryset = queryset.filter(requested_at__date__lte=parse_date(date_to, "统计结束日期"))

    rows = list(queryset)
    customers = {}
    owners = set()
    order_numbers = set()
    applied_amount = Decimal("0")
    requested_amount = Decimal("0")
    completed_count = 0
    for task in rows:
        items = _task_items_for_order(task, order_no)
        task_applied = sum((item.completed_amount for item in items), Decimal("0"))
        task_requested = (
            sum((item.amount for item in items), Decimal("0"))
            if order_no
            else task.amount
        )
        requested_amount += task_requested
        applied_amount += task_applied
        if task.status == "completed":
            completed_count += 1
        owner_name = str((task.detail or {}).get("owner") or task.requested_by or "").strip()
        if owner_name:
            owners.add(owner_name)
        task_orders = {item.order_id for item in items if item.order_id}
        order_numbers.update(task_orders)
        current = customers.setdefault(task.customer, {
            "customer": task.customer,
            "taskCount": 0,
            "requestedAmount": Decimal("0"),
            "completedAmount": Decimal("0"),
            "orders": set(),
        })
        current["taskCount"] += 1
        current["requestedAmount"] += task_requested
        current["completedAmount"] += task_applied
        current["orders"].update(task_orders)
    return {
        "taskCount": len(rows),
        "completedTaskCount": completed_count,
        "customerCount": len(customers),
        "ownerCount": len(owners),
        "orderCount": len(order_numbers),
        "requestedAmount": float(requested_amount),
        "completedAmount": float(applied_amount),
        "pendingAmount": float(max(Decimal("0"), requested_amount - applied_amount)),
        "byCustomer": [{
            **{key: value for key, value in row.items() if key != "orders"},
            "requestedAmount": float(row["requestedAmount"]),
            "completedAmount": float(row["completedAmount"]),
            "orderCount": len(row["orders"]),
        } for row in sorted(customers.values(), key=lambda item: (-item["completedAmount"], item["customer"]))],
    }


def _expense_statistics(request):
    allocations = ExpenseAllocation.objects.filter(
        expense__in=_expense_queryset(request),
    ).select_related("expense", "order")
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    if crm_customer_id:
        # Order-linked legacy expenses may not carry their own CRM reference;
        # scope them through either side of the allocation relationship.
        allocations = allocations.filter(
            Q(expense__crm_customer_id=crm_customer_id)
            | Q(order__crm_customer_id=crm_customer_id)
            | Q(target_level="customer", target_id=crm_customer_id),
        ).distinct()
    sales = request.GET.get("statsSales", "").strip()
    customer = request.GET.get("statsCustomer", "").strip()
    category = request.GET.get("statsCategory", "").strip()
    date_from = request.GET.get("statsDateFrom", "").strip()
    date_to = request.GET.get("statsDateTo", "").strip()
    order_no = request.GET.get("orderNo", "").strip()
    if order_no:
        allocations = allocations.filter(order_id=order_no)
    if sales:
        allocations = allocations.filter(
            Q(order__sales__icontains=sales)
            | Q(
                target_level="salesperson",
                target_snapshot__name__icontains=sales,
            )
            | Q(
                target_level="salesperson",
                target_snapshot__salespersonName__icontains=sales,
            )
            | Q(target_level="salesperson", target_id__icontains=sales),
        )
    if customer:
        allocations = allocations.filter(
            Q(order__customer__icontains=customer)
            | Q(
                target_level="customer",
                target_snapshot__name__icontains=customer,
            )
            | Q(
                target_level="customer",
                target_snapshot__customerName__icontains=customer,
            )
            | Q(target_level="customer", target_id__icontains=customer),
        )
    if category:
        allocations = allocations.filter(expense__category=category)
    if date_from:
        allocations = allocations.filter(expense__incurred_at__date__gte=parse_date(date_from, "统计开始日期"))
    if date_to:
        allocations = allocations.filter(expense__incurred_at__date__lte=parse_date(date_to, "统计结束日期"))

    rows = list(allocations)
    categories = {}
    sales_names = set()
    customers = set()
    order_numbers = set()
    total_amount = Decimal("0")
    for allocation in rows:
        total_amount += allocation.amount
        order = allocation.order
        snapshot = allocation.target_snapshot if isinstance(allocation.target_snapshot, dict) else {}
        if order and order.sales:
            sales_names.add(order.sales)
        elif allocation.target_level == "salesperson":
            sales_name = str(snapshot.get("name") or snapshot.get("salespersonName") or "").strip()
            if sales_name:
                sales_names.add(sales_name)
        if order and order.customer:
            customers.add(order.customer)
        elif allocation.target_level == "customer":
            customer_name = str(snapshot.get("name") or snapshot.get("customerName") or "").strip()
            if customer_name:
                customers.add(customer_name)
        if allocation.order_id:
            order_numbers.add(allocation.order_id)
        current = categories.setdefault(allocation.expense.category, {
            "category": allocation.expense.category,
            "amount": Decimal("0"),
            "count": 0,
            "orders": set(),
        })
        current["amount"] += allocation.amount
        current["count"] += 1
        if allocation.order_id:
            current["orders"].add(allocation.order_id)
    return {
        "allocationCount": len(rows),
        "salesCount": len(sales_names),
        "customerCount": len(customers),
        "orderCount": len(order_numbers),
        "totalAmount": float(total_amount),
        "byCategory": [{
            "category": row["category"],
            "amount": float(row["amount"]),
            "count": row["count"],
            "orderCount": len(row["orders"]),
        } for row in sorted(categories.values(), key=lambda item: (-item["amount"], item["category"]))],
    }


@api_endpoint(["GET", "POST"])
def finance_tasks(request, kind):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    if request.method == "POST":
        payload = body(request)
        if payload.get("directIssue") is True:
            require_business_roles(request, "finance", "manager")
        orders = _authorized_payload_orders(request, payload)
        if not orders:
            # New non-order finance records always point at a CRM customer.
            # The display name is a snapshot only; the CRM service verifies the
            # submitted id before anything is persisted. Historical rows that
            # predate this contract remain readable through the GET path.
            payload = require_crm_customer(payload, request, required=True)
        else:
            payload = _inherit_payload_order_customer(payload, request, orders)
        payload = require_crm_company_entity(
            payload,
            request,
            orders=orders,
            required="companyEntityId" in payload,
        )
        task = create_finance_task(kind, payload, **actor(request))
        task = _finance_queryset(request).get(pk=task.pk)
        return JsonResponse({"ok": True, "created": True, "item": serialize_finance_task(task)}, status=201)
    queryset = _filter_finance_order(_finance_queryset(request), request).filter(kind=kind).exclude(
        items__order__deleted_at__isnull=False,
    ).distinct()
    order_no = _requested_order_no(request)
    phase = request.GET.get("phase", "")
    status = request.GET.get("status", "")
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    non_order = request.GET.get("nonOrder", "").lower()
    if phase:
        queryset = queryset.filter(phase=phase)
    if status:
        queryset = queryset.filter(status=status)
    if crm_customer_id:
        # A task can be created against a legacy order before task-level CRM
        # columns existed.  In that case the order is still the authoritative
        # customer relation and the serializer exposes its effective id.
        # Match both sides so CRM handoffs do not silently hide those tasks.
        queryset = queryset.filter(
            Q(crm_customer_id=crm_customer_id)
            | Q(items__order__crm_customer_id=crm_customer_id),
        ).distinct()
    if non_order in {"1", "true", "yes"}:
        queryset = queryset.filter(detail__nonOrder=True)
    elif non_order in {"0", "false", "no"}:
        queryset = queryset.exclude(detail__nonOrder=True)
    term = request.GET.get("q", "").strip()
    if term:
        queryset = queryset.filter(
            Q(task_no__icontains=term)
            | Q(customer__icontains=term)
            | Q(requested_by__icontains=term)
            | Q(handled_by__icontains=term)
            | Q(note__icontains=term)
            | Q(detail__owner__icontains=term)
            | Q(detail__title__icontains=term)
            | Q(detail__payer__icontains=term)
            | Q(detail__invoiceNo__icontains=term)
            | Q(detail__receiptNo__icontains=term)
            | Q(detail__signRecord__icontains=term)
            | Q(detail__contents__icontains=term)
            | Q(items__order__order_no__icontains=term)
            | Q(items__product__product_no__icontains=term)
            | Q(items__note__icontains=term)
        ).distinct()
    page_rows, pagination = _paginate(request, queryset, default_page_size=100)
    items = [
        _serialize_finance_task(task, order_no)
        for task in page_rows
    ]
    return JsonResponse({
        "ok": True,
        "items": items,
        **pagination,
        "statistics": _finance_statistics(request, kind),
    })


@api_endpoint(["POST"])
def finance_task_action(request, task_no, action):
    allowed = ("finance", "manager") if action in {"start", "execute", "issue"} else ("sales", "handler", "finance", "manager")
    require_business_roles(request, *allowed)
    _finance_queryset(request).get(pk=task_no)
    task = (
        issue_finance_task(task_no, body(request), **actor(request))
        if action == "issue"
        else advance_finance_task(task_no, action, body(request), **actor(request))
    )
    task = _finance_queryset(request).get(pk=task.pk)
    return JsonResponse({"ok": True, "item": serialize_finance_task(task)})


@api_endpoint(["GET", "PATCH", "DELETE"])
def finance_task_detail(request, task_no):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    task = _finance_queryset(request).get(pk=task_no)
    if request.method == "GET":
        return JsonResponse({"ok": True, "item": serialize_finance_task(task)})
    payload = body(request)
    if request.method == "DELETE":
        task = void_finance_task(
            task_no,
            note=str(payload.get("note") or payload.get("reason") or ""),
            **actor(request),
        )
        return JsonResponse({"ok": True, "deleted": True, "item": serialize_finance_task(task)})
    orders = _authorized_payload_orders(request, payload) if "items" in payload else [
        item.order for item in task.items.all() if item.order_id
    ]
    if orders:
        payload = _inherit_payload_order_customer(payload, request, orders)
    else:
        if task.crm_customer_id and "crmCustomerId" not in payload:
            payload = {
                **payload,
                "customer": payload.get("customer", task.customer),
                "crmCustomerId": task.crm_customer_id,
                "crmCustomerSnapshot": task.crm_customer_snapshot,
            }
        payload = require_crm_customer(payload, request, required=bool(task.crm_customer_id))
    if task.company_entity_id and "companyEntityId" not in payload:
        payload = {
            **payload,
            "companyEntityId": task.company_entity_id,
            "companyEntitySnapshot": task.company_entity_snapshot,
        }
    payload = require_crm_company_entity(
        payload,
        request,
        orders=orders,
        required=bool(task.company_entity_id),
    )
    task = update_finance_task(task_no, payload, **actor(request))
    task = _finance_queryset(request).get(pk=task.pk)
    return JsonResponse({"ok": True, "item": serialize_finance_task(task)})


@api_endpoint(["GET", "POST"])
def receipts_collection(request):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    if request.method == "POST":
        require_business_roles(request, "finance", "manager")
        payload = body(request)
        orders = _authorized_payload_orders(request, payload, items_key="allocations")
        if orders:
            payload = _inherit_payload_order_customer(payload, request, orders)
        else:
            payload = require_crm_customer(payload, request)
        payload = require_crm_company_entity(
            payload,
            request,
            orders=orders,
            required="companyEntityId" in payload,
        )
        receipt = create_receipt_with_allocations(
            payload,
            require_crm=bool(orders),
            **actor(request),
        )
        receipt = _receipt_queryset(request).get(pk=receipt.pk)
        return JsonResponse({"ok": True, "created": True, "item": serialize_receipt(receipt)}, status=201)
    queryset = _receipt_queryset(request)
    order_no = _requested_order_no(request)
    if order_no:
        queryset = queryset.filter(allocations__order_id=order_no).distinct()
    status = request.GET.get("status", "")
    if status:
        queryset = queryset.filter(status=status)
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    if crm_customer_id:
        # Include historical expenses whose CRM identity is inherited from an
        # allocated order rather than stored on the expense itself.
        queryset = queryset.filter(
            Q(crm_customer_id=crm_customer_id)
            | Q(allocations__order__crm_customer_id=crm_customer_id),
        ).distinct()
    page_rows, pagination = _paginate(request, queryset, default_page_size=200)
    return JsonResponse({
        "ok": True,
        "items": [_serialize_receipt_for_order(item, order_no) for item in page_rows],
        **pagination,
    })


@api_endpoint(["GET", "PATCH", "DELETE"])
def receipt_detail(request, receipt_no):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    receipt = _receipt_queryset(request).get(pk=receipt_no)
    if request.method == "GET":
        return JsonResponse({"ok": True, "item": serialize_receipt(receipt)})
    require_business_roles(request, "finance", "manager")
    payload = body(request)
    if request.method == "DELETE":
        delete_receipt(receipt_no, **actor(request))
        return JsonResponse({"ok": True, "deleted": True, "receiptNo": receipt_no})
    orders = (
        _authorized_payload_orders(request, payload, items_key="allocations")
        if "allocations" in payload
        else [allocation.order for allocation in receipt.allocations.all() if allocation.order_id]
    )
    if orders:
        payload = _inherit_payload_order_customer(payload, request, orders)
    else:
        payload = {
            **payload,
            "customer": payload.get("customer", receipt.customer),
            "crmCustomerId": payload.get("crmCustomerId", receipt.crm_customer_id),
            "crmCustomerSnapshot": payload.get("crmCustomerSnapshot", receipt.crm_customer_snapshot),
        }
        payload = require_crm_customer(payload, request)
    payload = {
        **payload,
        "companyEntityId": payload.get("companyEntityId", receipt.company_entity_id),
        "companyEntitySnapshot": payload.get("companyEntitySnapshot", receipt.company_entity_snapshot),
    }
    payload = require_crm_company_entity(
        payload,
        request,
        orders=orders,
        required=bool(receipt.company_entity_id or payload.get("companyEntityId")),
    )
    receipt = update_receipt_with_allocations(
        receipt_no,
        payload,
        require_crm=bool(orders),
        **actor(request),
    )
    receipt = _receipt_queryset(request).get(pk=receipt.pk)
    return JsonResponse({"ok": True, "item": serialize_receipt(receipt)})


@api_endpoint(["POST"])
def receipt_allocate(request, receipt_no):
    require_business_roles(request, "finance", "manager")
    payload = body(request)
    _authorized_payload_orders(request, payload, items_key="allocations")
    _receipt_queryset(request).get(pk=receipt_no)
    allocate_receipt(receipt_no, payload.get("allocations"), require_crm=True, **actor(request))
    receipt = PaymentReceipt.objects.prefetch_related("allocations__order", "allocations__product").get(pk=receipt_no)
    return JsonResponse({"ok": True, "item": serialize_receipt(receipt)})


@api_endpoint(["POST"])
def payment_refund(request, allocation_id):
    require_business_roles(request, "finance", "manager")
    allocation = PaymentAllocation.objects.select_related("order").get(pk=allocation_id)
    require_authorized_order_numbers(request, [allocation.order_id])
    refund_payment_allocation(allocation_id, body(request), **actor(request))
    allocation = PaymentAllocation.objects.select_related("receipt").get(pk=allocation_id)
    receipt = PaymentReceipt.objects.prefetch_related("allocations__order", "allocations__product").get(pk=allocation.receipt_id)
    return JsonResponse({"ok": True, "item": serialize_receipt(receipt)})


@api_endpoint(["GET", "POST"])
def expenses_collection(request):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    if request.method == "POST":
        payload = body(request)
        orders = _authorized_payload_orders(request, payload, items_key="allocations")
        if orders:
            payload = _inherit_payload_order_customer(payload, request, orders)
        else:
            payload = require_crm_customer(payload, request, required=False)
        payload = require_crm_company_entity(
            payload,
            request,
            orders=orders,
            required="name" in payload or "companyEntityId" in payload,
        )
        payload = _verify_expense_allocation_customers(payload, request)
        expense = create_expense_with_allocations(
            payload,
            require_crm=bool(orders),
            **actor(request),
        )
        expense = _expense_queryset(request).get(pk=expense.pk)
        return JsonResponse({"ok": True, "created": True, "item": serialize_expense(expense)}, status=201)
    queryset = _expense_queryset(request)
    status = request.GET.get("status", "")
    if status:
        queryset = queryset.filter(status=status)
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    if crm_customer_id:
        # Keep the list query consistent with ``serialize_expense`` and the
        # statistics endpoint for order-linked legacy expenses whose own CRM
        # column is empty.
        queryset = queryset.filter(
            Q(crm_customer_id=crm_customer_id)
            | Q(allocations__order__crm_customer_id=crm_customer_id)
            | Q(
                allocations__target_level="customer",
                allocations__target_id=crm_customer_id,
            ),
        ).distinct()
    order_no = request.GET.get("orderNo", "").strip()
    if order_no:
        # Keep the expense workspace aligned with order-detail handoffs while
        # retaining expenses that are allocated at order level.
        queryset = queryset.filter(allocations__order_id=order_no).distinct()
    page_rows, pagination = _paginate(request, queryset, default_page_size=20)
    return JsonResponse({
        "ok": True,
        "items": [serialize_expense(item) for item in page_rows],
        **pagination,
        "statistics": _expense_statistics(request),
    })


@api_endpoint(["GET", "PATCH", "DELETE"])
def expense_detail(request, expense_no):
    require_business_roles(request, "sales", "handler", "finance", "manager")
    expense = _expense_queryset(request).get(pk=expense_no)
    if request.method == "GET":
        return JsonResponse({"ok": True, "item": serialize_expense(expense)})
    payload = body(request)
    if request.method == "DELETE":
        delete_expense(expense_no, **actor(request))
        return JsonResponse({"ok": True, "deleted": True, "expenseNo": expense_no})
    orders = (
        _authorized_payload_orders(request, payload, items_key="allocations")
        if "allocations" in payload
        else [allocation.order for allocation in expense.allocations.all() if allocation.order_id]
    )
    if orders:
        payload = _inherit_payload_order_customer(payload, request, orders)
    elif expense.crm_customer_id:
        payload = {
            **payload,
            "customer": payload.get("customer", expense.customer),
            "crmCustomerId": payload.get("crmCustomerId", expense.crm_customer_id),
            "crmCustomerSnapshot": payload.get("crmCustomerSnapshot", expense.crm_customer_snapshot),
        }
        payload = require_crm_customer(payload, request)
    else:
        payload = require_crm_customer(payload, request, required=False)
    if expense.company_entity_id and "companyEntityId" not in payload:
        payload = {
            **payload,
            "companyEntityId": expense.company_entity_id,
            "companyEntitySnapshot": expense.company_entity_snapshot,
        }
    payload = require_crm_company_entity(
        payload,
        request,
        orders=orders,
        required=bool(expense.company_entity_id or payload.get("companyEntityId")),
    )
    payload = _verify_expense_allocation_customers(payload, request)
    expense = update_expense_with_allocations(
        expense_no,
        payload,
        require_crm=bool(orders),
        **actor(request),
    )
    expense = _expense_queryset(request).get(pk=expense.pk)
    return JsonResponse({"ok": True, "item": serialize_expense(expense)})


@api_endpoint(["POST"])
def expense_allocate(request, expense_no):
    roles = require_business_roles(request, "sales", "handler", "finance", "manager")
    payload = body(request)
    expense = _expense_queryset(request).get(pk=expense_no)
    if roles.isdisjoint({"finance", "manager"}):
        current_actor = actor(request)
        own = (
            expense.created_by_id == current_actor["actor_id"]
            if current_actor["actor_id"]
            else expense.created_by == current_actor["actor_name"]
        )
        if not own:
            raise DomainError("只能分摊本人创建的费用", code="EXPENSE_SCOPE_FORBIDDEN", status=403)
    _authorized_payload_orders(request, payload, items_key="allocations")
    payload = _verify_expense_allocation_customers(payload, request)
    allocate_expense(expense_no, payload.get("allocations"), require_crm=True, **actor(request))
    expense = Expense.objects.prefetch_related("allocations__order").get(pk=expense_no)
    return JsonResponse({"ok": True, "item": serialize_expense(expense)})


@api_endpoint(["POST"])
def order_expense_register(request, order_no):
    require_business_roles(request, "handler", "finance", "manager")
    order = authorized_orders(request).get(pk=order_no)
    # New customer-bearing expenses on external orders must use the order's
    # verified CRM identity once execution has started. Contract-stage legacy
    # rows retain the narrow double-unbound reconciliation path.
    is_internal = str(order.order_type or "").strip().lower() in {"internal", "内部", "内部订单"}
    # Keep the same narrow reconciliation window as order-linked finance tasks
    # and shipments: an imported external row may receive a double-unbound
    # expense while it is still at contract/contract, but execution rows must
    # already carry a CRM identity.
    require_order_crm_for_write(order)
    payload = inherit_order_customer(body(request), request, order, required=False)
    expense = register_order_expense(order_no, payload, **actor(request))
    return JsonResponse({"ok": True, "created": True, "item": serialize_expense(expense)}, status=201)


@api_endpoint(["POST"])
def order_expenses_confirm(request, order_no):
    require_business_roles(request, "handler", "finance", "manager")
    authorized_orders(request).get(pk=order_no)
    payload = body(request)
    order = confirm_order_expenses(order_no, note=str(payload.get("note") or ""), **actor(request))
    order = type(order).objects.prefetch_related("products").get(pk=order.pk)
    return JsonResponse({"ok": True, "item": serialize_order(order, include_detail=True)})


def _settlement_payload(item, *, crm_customer_id="", allowed_order_nos=None):
    settlement_items = list(item.items.all())
    customer_scope = str(crm_customer_id or "").strip()
    authorized_scope = None if allowed_order_nos is None else {
        str(order_no or "").strip()
        for order_no in allowed_order_nos
        if str(order_no or "").strip()
    }
    scoped = authorized_scope is not None or bool(customer_scope)
    if authorized_scope is not None:
        settlement_items = [
            row for row in settlement_items
            if row.order_id and str(row.order_id) in authorized_scope
        ]
    if customer_scope:
        # A legacy settlement can contain orders from more than one CRM
        # customer. When a customer handoff is active, never return another
        # customer's order rows or aggregate amounts in that history card.
        settlement_items = [
            row for row in settlement_items
            if row.order and str(row.order.crm_customer_id or "").strip() == customer_scope
        ]

    def scoped_total(field, fallback):
        if not scoped:
            return fallback
        return sum((getattr(row, field) for row in settlement_items), Decimal("0"))

    # Settlement rows persist the source amount and cost.  Derive the same
    # tax-excluded profitability fields exposed by the live bonus projection so
    # the historical table can show the complete prototype column set without
    # changing the settlement schema.
    def row_profitability(row):
        sales = row.amount / Decimal("1.13")
        cost = row.cost_amount / Decimal("1.13")
        gross = sales - cost
        net = gross - row.expense_amount
        return sales, cost, gross, net

    source_sales = scoped_total("amount", item.sales_amount)
    source_cost = scoped_total("cost_amount", item.cost_amount)
    source_expense = scoped_total("expense_amount", item.expense_amount)
    tax_excluded_sales = source_sales / Decimal("1.13")
    tax_excluded_cost = source_cost / Decimal("1.13")
    gross_profit = tax_excluded_sales - tax_excluded_cost
    net_profit_before_floor = gross_profit - source_expense

    total_bonus = (
        sum(
            (
                row.sales_bonus + row.own_product_bonus + row.net_profit_bonus
                for row in settlement_items
            ),
            Decimal("0"),
        )
        if scoped
        else item.total_bonus
    )

    return {
        "settlementNo": item.settlement_no,
        "sales": item.sales,
        "periodStart": item.period_start.isoformat(),
        "periodEnd": item.period_end.isoformat(),
        "status": item.status,
        "statusLabel": item.get_status_display(),
        "salesAmount": float(source_sales),
        "costAmount": float(source_cost),
        "taxExcludedSalesAmount": float(tax_excluded_sales),
        "taxExcludedCostAmount": float(tax_excluded_cost),
        "grossProfitAmount": float(gross_profit),
        "expenseAmount": float(source_expense),
        "netProfitBeforeFloorAmount": float(net_profit_before_floor),
        "netProfitAmount": float(max(Decimal("0"), net_profit_before_floor)),
        "ownFactoryAmount": float(scoped_total("own_factory_amount", item.own_factory_amount)),
        "rateSnapshot": item.rate_snapshot,
        "totalBonus": float(total_bonus),
        "reviewer": item.reviewer,
        "settledAt": item.settled_at.isoformat() if item.settled_at else "",
        "paidAt": item.paid_at.isoformat() if item.paid_at else "",
        "paidBy": item.paid_by,
        "paymentReference": item.payment_reference,
        "note": item.note,
        "items": [{
            "id": row.id,
            "orderNo": row.order_id or "",
            "orderLabel": row.order_label,
            "title": row.order.title if row.order else "",
            "customer": row.order.customer if row.order else "",
            "sales": row.order.sales if row.order else item.sales,
            "status": row.order.stage if row.order else "",
            "statusLabel": row.order.get_stage_display() if row.order else "",
            "amount": float(row.amount),
            "costAmount": float(row.cost_amount),
            "taxExcludedSalesAmount": float(row_profitability(row)[0]),
            "taxExcludedCostAmount": float(row_profitability(row)[1]),
            "grossProfitAmount": float(row_profitability(row)[2]),
            "netProfitBeforeFloorAmount": float(row_profitability(row)[3]),
            "expenseAmount": float(row.expense_amount),
            "ownFactoryAmount": float(row.own_factory_amount),
            "netProfitAmount": float(row.net_profit_amount),
            "salesBonus": float(row.sales_bonus),
            "ownProductBonus": float(row.own_product_bonus),
            "netProfitBonus": float(row.net_profit_bonus),
        } for row in settlement_items],
    }


@api_endpoint(["GET", "POST"])
def bonuses(request):
    require_business_roles(request, "sales", "finance", "manager")
    scoped_orders = authorized_orders(request)
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    if request.method == "POST":
        # A customer handoff is optional for the cross-customer bonus board,
        # but when the client supplies one its id/snapshot must still be
        # resolved through CRM before it is used to scope or create a batch.
        payload = require_crm_customer(body(request), request, required=False)
        selected_order_nos = {
            str(value or "").strip()
            for value in (payload.get("orderNos") or [])
            if str(value or "").strip()
        }
        require_authorized_order_numbers(request, selected_order_nos)
        payload_crm_customer_id = str(payload.get("crmCustomerId") or "").strip()
        if payload_crm_customer_id:
            scoped_for_settlement = scoped_orders.filter(crm_customer_id=payload_crm_customer_id)
            visible = set(
                scoped_for_settlement.filter(order_no__in=selected_order_nos)
                .values_list("order_no", flat=True)
            )
            if visible != selected_order_nos:
                raise DomainError("结算订单与CRM客户不一致", code="CRM_CUSTOMER_MISMATCH", status=409)
        settlement = create_bonus_settlement(payload, **actor(request))
        settlement = BonusSettlement.objects.prefetch_related("items__order").get(pk=settlement.pk)
        return JsonResponse({"ok": True, "created": True, "item": _settlement_payload(settlement)}, status=201)
    if crm_customer_id:
        scoped_orders = scoped_orders.filter(crm_customer_id=crm_customer_id)
    allowed_order_nos = set(scoped_orders.values_list("order_no", flat=True))
    settlements = BonusSettlement.objects.filter(items__order__in=scoped_orders).prefetch_related("items__order").distinct()[:100]
    period_start = request.GET.get("periodStart", "")
    period_end = request.GET.get("periodEnd", "")
    try:
        parsed_start = __import__("datetime").date.fromisoformat(period_start) if period_start else None
        parsed_end = __import__("datetime").date.fromisoformat(period_end) if period_end else None
    except ValueError as exc:
        raise DomainError("结算周期必须使用 YYYY-MM-DD 格式", code="INVALID_DATE") from exc
    return JsonResponse({
        "ok": True,
        "summary": bonus_summary(
            request.GET.get("sales", ""),
            parsed_start,
            parsed_end,
            orders=scoped_orders,
        ),
        "history": [
            _settlement_payload(
                item,
                crm_customer_id=crm_customer_id,
                allowed_order_nos=allowed_order_nos,
            )
            for item in settlements
        ],
    })


@api_endpoint(["GET", "POST"])
def bonus_simulate(request):
    """Return a non-persistent bonus calculation for the current scope."""
    require_business_roles(request, "sales", "finance", "manager")
    payload = (
        require_crm_customer(body(request), request, required=False)
        if request.method == "POST"
        else request.GET
    )
    period_start = parse_date(payload.get("periodStart"), "结算开始日期")
    period_end = parse_date(payload.get("periodEnd"), "结算结束日期")
    selected = payload.get("orderNos")
    if request.method == "GET":
        selected = request.GET.getlist("orderNos")
        if not selected and payload.get("orderNos"):
            selected = [
                value.strip()
                for value in str(payload.get("orderNos")).split(",")
                if value.strip()
            ]
    elif selected is not None and not isinstance(selected, list):
        raise DomainError("模拟结算订单范围格式不正确", code="INVALID_BONUS_ORDERS")
    scoped_orders = authorized_orders(request)
    crm_customer_id = str(payload.get("crmCustomerId") or "").strip()
    if crm_customer_id:
        scoped_orders = scoped_orders.filter(crm_customer_id=crm_customer_id)
    summary = simulate_bonus_settlement(
        sales=payload.get("sales", ""),
        period_start=period_start,
        period_end=period_end,
        selected_order_nos=selected if selected else None,
        orders=scoped_orders,
    )
    return JsonResponse({"ok": True, **summary})


@api_endpoint(["POST"])
def bonus_pay(request, settlement_no):
    require_business_roles(request, "finance", "manager")
    settlement_scope = BonusSettlement.objects.prefetch_related("items__order").get(pk=settlement_no)
    require_authorized_order_numbers(request, settlement_scope.items.values_list("order_id", flat=True))
    payload = require_crm_customer(body(request), request, required=False)
    crm_customer_id = str(payload.get("crmCustomerId") or "").strip()
    if crm_customer_id:
        scoped_orders = [
            row.order for row in settlement_scope.items.all()
            if row.order and str(row.order.crm_customer_id or "").strip() == crm_customer_id
        ]
        all_orders = [row.order for row in settlement_scope.items.all() if row.order]
        if not scoped_orders or len(scoped_orders) != len(all_orders):
            raise DomainError("提成批次包含其他CRM客户，不能在当前客户上下文发放", code="CRM_CUSTOMER_MISMATCH", status=409)
    settlement = pay_bonus_settlement(settlement_no, payload, **actor(request))
    settlement = BonusSettlement.objects.prefetch_related("items__order").get(pk=settlement.pk)
    return JsonResponse({"ok": True, "item": _settlement_payload(settlement)})
