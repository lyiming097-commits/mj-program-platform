from django.db.models import Count, Q, Sum
from django.http import JsonResponse
from platform_auth.client import extract_request_auth_token

from ..crm_client import (
    CrmProjectClientError,
    get_crm_opportunity,
    get_crm_opportunity_contracts,
    get_crm_opportunity_solution_products,
    list_crm_opportunities,
    verify_crm_customer_payload,
    verify_crm_order_payload,
    verify_crm_signing_unit_payload,
)
from ..models import (
    CrmOpportunityControl,
    CrmOpportunityOrderAllocation,
    ProductionOrder,
    UrgeTask,
    WorkshopTask,
)
from ..serializers import serialize_order, serialize_product
from ..services import DomainError
from ..services.orders import (
    accept_order,
    archive_order,
    create_order,
    delete_order,
    filter_orders,
    replace_product_splits,
    restore_order,
    set_product_split_mode,
    transition_product,
    update_product,
    update_stage_plan,
    update_order,
)
from ..services.crm_opportunities import (
    crm_opportunity_lock_enabled,
    lock_opportunity,
    opportunity_control_snapshot,
    unlock_opportunity,
)
from ..services.settings import ensure_default_settings
from .common import (
    actor,
    api_endpoint,
    authorized_orders,
    body,
    can_view_financials,
    crm_customer_reference_present,
    positive_int,
    request_business_role,
    require_business_roles,
)
from .crm_guards import inherit_order_customer


def _request_identity(request):
    return str(actor(request)["actor_name"] or actor(request)["actor_id"])


def _request_identity_id(request):
    return str(actor(request)["actor_id"])


def _request_id(request):
    return str(request.headers.get("X-Request-Id") or "").strip()[:64]


def _crm_upstream_error(exc):
    return DomainError(str(exc), code=exc.code or "CRM_SERVICE_ERROR", status=exc.status_code)


def _order_requires_crm_customer(payload: dict) -> bool:
    """External-facing orders must reference CRM's customer master.

    Internal demand orders are deliberately allowed to remain customer-less;
    all other order types (including the historical default of ``external``)
    are customer-facing and must carry a CRM customer reference.
    """
    order_type = str(payload.get("orderType") or "external").strip().lower()
    return order_type not in {"internal", "内部", "内部订单"}


@api_endpoint(["GET"])
def crm_project_opportunities(request):
    try:
        payload = list_crm_opportunities(
            {
                "view": "list-lite",
                "q": request.GET.get("q", ""),
                "page": request.GET.get("page", ""),
                "pageSize": request.GET.get("pageSize", "20"),
            },
            extract_request_auth_token(request) or "",
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _crm_upstream_error(exc) from exc
    return JsonResponse(payload)


@api_endpoint(["GET"])
def crm_project_opportunity_detail(request, opportunity_id):
    try:
        payload = get_crm_opportunity(
            opportunity_id,
            extract_request_auth_token(request) or "",
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _crm_upstream_error(exc) from exc
    return JsonResponse(payload)


@api_endpoint(["GET"])
def crm_project_opportunity_solution_products(request, opportunity_id):
    try:
        payload = get_crm_opportunity_solution_products(
            opportunity_id,
            extract_request_auth_token(request) or "",
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _crm_upstream_error(exc) from exc
    return JsonResponse(payload)


@api_endpoint(["GET"])
def crm_project_opportunity_contracts(request, opportunity_id):
    try:
        payload = get_crm_opportunity_contracts(
            opportunity_id,
            extract_request_auth_token(request) or "",
            request_id=_request_id(request),
        )
    except CrmProjectClientError as exc:
        raise _crm_upstream_error(exc) from exc
    return JsonResponse(payload)


@api_endpoint(["POST"])
def order_record_add(request, order_no):
    require_business_roles(request, "sales", "handler", "production", "finance", "manager")
    from ..models import WorkflowRecord
    from ..serializers import serialize_workflow_record
    payload = body(request)
    order = authorized_orders(request).get(order_no=order_no)
    text = str(payload.get("note") or "").strip()
    attachments = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
    if not text and not attachments:
        raise DomainError("过程记录内容和附件至少填写一项", code="WORKFLOW_RECORD_REQUIRED")
    product_no = str(payload.get("productNo") or "").strip()
    product = order.products.filter(product_no=product_no).first() if product_no else None
    if product_no and not product:
        raise DomainError("过程记录产品不属于当前订单", code="INVALID_RECORD_PRODUCT")
    visibility = str(payload.get("visibility") or "internal")
    if visibility not in {"internal", "customer"}:
        raise DomainError("过程记录可见范围无效", code="INVALID_RECORD_VISIBILITY")
    step_id = str(payload.get("stepId") or order.current_step)
    if step_id not in dict(ProductionOrder.STEP_CHOICES):
        raise DomainError("过程记录节点无效", code="INVALID_RECORD_STEP")
    record = WorkflowRecord.objects.create(
        order=order,
        product=product,
        step_id=step_id,
        action="comment",
        actor_id=actor(request)["actor_id"],
        actor_name=actor(request)["actor_name"],
        note=text or "上传过程附件",
        after_state={"visibility": visibility},
        attachments=attachments,
    )
    return JsonResponse({"ok": True, "item": serialize_workflow_record(record)}, status=201)


def _order_queryset():
    return ProductionOrder.objects.prefetch_related(
        "products__split_items",
        "products__split_items__workflow_records",
        "products__split_items__execution_batches",
        "products__workflow_stages",
        "products__execution_batches",
        "products__workshop_tasks__reservations__resource",
        "bonus_items__settlement",
    )


@api_endpoint(["GET"])
def dashboard(request):
    ensure_default_settings()
    role = request_business_role(request)
    actor_name = _request_identity(request)
    orders = (
        filter_orders(ProductionOrder.objects.all(), role=role, actor=actor_name, actor_id=_request_identity_id(request))
        if request.GET.get("role")
        else authorized_orders(request)
    )
    stage_counts = {row["stage"]: row["count"] for row in orders.values("stage").annotate(count=Count("order_no"))}
    step_counts = {row["current_step"]: row["count"] for row in orders.values("current_step").annotate(count=Count("order_no"))}
    return JsonResponse({
        "ok": True,
        "role": role,
        "totalOrders": orders.count(),
        "stageCounts": stage_counts,
        "stepCounts": step_counts,
        "overdueCount": orders.filter(ship_date__lt=__import__("datetime").date.today()).exclude(stage__in=["done", "void"]).count(),
        "openUrges": UrgeTask.objects.filter(status="open", order__in=orders).count(),
        "activeWorkshopTasks": WorkshopTask.objects.filter(order__in=orders).exclude(status__in=["completed", "handoff", "cancelled"]).count(),
        "amountSummary": float(orders.aggregate(total=Sum("total_amount"))["total"] or 0) if can_view_financials(request) else None,
        "filters": {
            "sales": list(orders.exclude(sales="").values_list("sales", flat=True).distinct().order_by("sales")),
            "owners": list(orders.exclude(owner="").values_list("owner", flat=True).distinct().order_by("owner")),
            "customers": list(orders.exclude(customer="").values_list("customer", flat=True).distinct().order_by("customer")),
        },
    })


@api_endpoint(["GET"])
def crm_opportunities(request):
    """Return the production-order view grouped by CRM opportunity.

    CRM remains the source of opportunity truth.  This endpoint only exposes
    the local production-order snapshots and allocation ledger, which keeps
    the opportunity view useful even when CRM is temporarily unavailable.
    """
    visible_orders = authorized_orders(request, ProductionOrder.objects.all())
    term = str(request.GET.get("q") or "").strip().lower()
    sales = str(request.GET.get("sales") or "").strip()
    owner = str(request.GET.get("owner") or "").strip()
    if sales:
        visible_orders = visible_orders.filter(sales=sales)
    if owner:
        visible_orders = visible_orders.filter(owner=owner)
    visible_order_ids = set(visible_orders.values_list("order_no", flat=True))
    allocations = list(
        CrmOpportunityOrderAllocation.objects.select_related("control", "order", "product")
        .filter(order_id__in=visible_order_ids)
        .order_by("control_id", "created_at", "id")
    )
    grouped = {}
    lock_enabled = crm_opportunity_lock_enabled()
    for allocation in allocations:
        control = allocation.control
        snapshot = control.snapshot if isinstance(control.snapshot, dict) else {}
        if term and term not in " ".join([
            control.opportunity_id,
            control.opportunity_name,
            control.customer_name,
            str(snapshot.get("stage") or ""),
        ]).lower():
            continue
        row = grouped.setdefault(control.opportunity_id, {
            "opportunityId": control.opportunity_id,
            "opportunityName": control.opportunity_name or snapshot.get("opportunityName") or control.opportunity_id,
            "customerName": control.customer_name or snapshot.get("customerName") or "",
            "stage": snapshot.get("stage") or "",
            "status": snapshot.get("status") or "",
            "owner": snapshot.get("owner") or "",
            "amount": snapshot.get("totalAmount") or snapshot.get("amount") or 0,
            "lockEnabled": lock_enabled,
            "lockStatus": control.lock_status if lock_enabled else CrmOpportunityControl.LOCK_OPEN,
            "lockStatusLabel": control.get_lock_status_display() if lock_enabled else "可下单",
            "canCreateOrder": not lock_enabled or control.lock_status != CrmOpportunityControl.LOCKED,
            "orderCount": 0,
            "totalAmount": 0,
            "products": {},
            "orders": {},
        })
        order = allocation.order
        row["orders"][order.order_no] = {
            "orderNo": order.order_no,
            "title": order.title,
            "customer": order.customer,
            "stage": order.stage,
            "stageLabel": order.get_stage_display(),
            "currentStep": order.current_step,
            "currentStepLabel": order.get_current_step_display(),
            "shipDate": order.ship_date.isoformat() if order.ship_date else "",
            "totalAmount": float(order.total_amount or 0),
            "deleted": bool(order.deleted_at),
        }
        row["totalAmount"] = sum(item["totalAmount"] for item in row["orders"].values())
        product_snapshot = allocation.product_snapshot if isinstance(allocation.product_snapshot, dict) else {}
        product_id = allocation.crm_product_item_id
        product = row["products"].setdefault(product_id, {
            "itemId": product_id,
            "label": product_snapshot.get("label") or allocation.product.name,
            "unit": product_snapshot.get("unit") or allocation.product.unit,
            "referenceQuantity": float(product_snapshot.get("quantity") or 0),
            "orderedQuantity": 0,
        })
        if order.stage != "void":
            product["orderedQuantity"] += float(allocation.quantity or 0)

    items = []
    for row in grouped.values():
        row["orders"] = list(row["orders"].values())
        row["orderCount"] = len(row["orders"])
        products = []
        for product in row["products"].values():
            reference = product["referenceQuantity"]
            product["remainingQuantity"] = max(0, reference - product["orderedQuantity"])
            product["overOrdered"] = bool(reference and product["orderedQuantity"] > reference)
            products.append(product)
        row["products"] = products
        items.append(row)
    items.sort(key=lambda item: (item["opportunityName"], item["opportunityId"]))
    return JsonResponse({"ok": True, "items": items, "total": len(items)})


@api_endpoint(["GET", "POST"])
def orders_collection(request):
    if request.method == "POST":
        require_business_roles(request, "sales", "handler", "manager")
        payload = body(request)
        if (
            str(payload.get("orderSource") or payload.get("sourceType") or "").strip() in {"crm_project", "crmProject", "crm"}
            or payload.get("crmOpportunityId")
            or payload.get("crmProjectSnapshot")
            or payload.get("crmProject")
        ):
            try:
                payload = verify_crm_order_payload(payload, extract_request_auth_token(request) or "")
            except CrmProjectClientError as exc:
                raise DomainError(
                    str(exc),
                    # Preserve the CRM-specific code so the UI can explain
                    # actionable project/customer/product validation errors.
                    code=exc.code or "CRM_PROJECT_VERIFY_FAILED",
                    status=exc.status_code,
                ) from exc
        elif _order_requires_crm_customer(payload) or payload.get("crmCustomerId") or payload.get("crmCustomerSnapshot") or payload.get("crmCustomer"):
            # Manual orders may still be created for internal/legacy data, but
            # external orders must carry a CRM customer reference.  Resolve it
            # through CRM so the user-provided name/snapshot is ignored.
            if _order_requires_crm_customer(payload) and not crm_customer_reference_present(payload):
                raise DomainError("请选择CRM客户", code="CRM_CUSTOMER_REQUIRED")
            try:
                payload = verify_crm_customer_payload(
                    payload,
                    extract_request_auth_token(request) or "",
                    request_id=_request_id(request),
                )
                payload = verify_crm_signing_unit_payload(
                    payload,
                    extract_request_auth_token(request) or "",
                )
            except CrmProjectClientError as exc:
                raise DomainError(
                    str(exc),
                    code=exc.code or "CRM_CUSTOMER_VERIFY_FAILED",
                    status=exc.status_code,
                ) from exc
        order = create_order(payload, **actor(request))
        order = _order_queryset().get(order_no=order.order_no)
        return JsonResponse({"ok": True, "created": True, "item": serialize_order(order, include_detail=True)}, status=201)
    page = positive_int(request.GET.get("page"), 1)
    page_size = positive_int(request.GET.get("pageSize"), 30, 100)
    role = request_business_role(request)
    only_deleted = request.GET.get("onlyDeleted", "").lower() in {"1", "true", "yes"}
    scoped_queryset = _order_queryset() if request.GET.get("role") else authorized_orders(request, _order_queryset(), only_deleted=only_deleted)
    queryset = filter_orders(
        scoped_queryset,
        role=role if request.GET.get("role") else "manager",
        actor=_request_identity(request),
        actor_id=_request_identity_id(request),
        stage=request.GET.get("stage", ""),
        step=request.GET.get("step", ""),
        term=request.GET.get("q", "").strip(),
        sales=request.GET.get("sales", ""),
        owner=request.GET.get("owner", ""),
        only_deleted=only_deleted,
    )
    customer = request.GET.get("customer", "").strip()
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    completed_from = request.GET.get("completedFrom", "").strip()
    completed_to = request.GET.get("completedTo", "").strip()
    if customer:
        queryset = queryset.filter(customer=customer)
    if crm_customer_id:
        # CRM identity is authoritative for cross-module handoffs.  Keep the
        # display-name filter above for legacy callers, but never substitute a
        # name comparison for an explicit CRM customer ID.
        queryset = queryset.filter(crm_customer_id=crm_customer_id)
    if completed_from:
        from ..services.orders import parse_date
        queryset = queryset.filter(completed_at__date__gte=parse_date(completed_from, "完成开始日期"))
    if completed_to:
        from ..services.orders import parse_date
        queryset = queryset.filter(completed_at__date__lte=parse_date(completed_to, "完成结束日期"))
    total = queryset.count()
    start = (page - 1) * page_size
    include_detail = request.GET.get("includeDetail", "").lower() in {"1", "true", "yes"}
    items = [
        serialize_order(
            order,
            include_detail=include_detail,
            include_financials=can_view_financials(request),
        )
        for order in queryset[start:start + page_size]
    ]
    return JsonResponse({"ok": True, "items": items, "total": total, "page": page, "pageSize": page_size})


@api_endpoint(["GET", "PATCH", "POST", "DELETE"])
def order_detail(request, order_no):
    if request.method == "DELETE":
        require_business_roles(request, "handler", "manager")
        authorized_orders(request).get(order_no=order_no)
        delete_order(order_no, **actor(request))
        order = _order_queryset().get(order_no=order_no)
        return JsonResponse({"ok": True, "deleted": True, "item": serialize_order(order, include_detail=True)})
    if request.method == "POST":
        require_business_roles(request, "handler", "manager")
        payload = body(request)
        if payload.get("restore") is not True:
            raise DomainError("订单操作无效", code="INVALID_ORDER_ACTION")
        authorized_orders(request, include_deleted=True).get(order_no=order_no, deleted_at__isnull=False)
        restore_order(order_no, **actor(request))
        order = _order_queryset().get(order_no=order_no)
        return JsonResponse({"ok": True, "restored": True, "item": serialize_order(order, include_detail=True)})
    if request.method == "PATCH":
        require_business_roles(request, "sales", "handler", "manager")
        order = authorized_orders(request).get(order_no=order_no)
        payload = body(request)
        # Customer changes are always resolved against CRM at the HTTP
        # boundary.  A payload containing only ``customer`` must not be able
        # to replace the authoritative CRM name with arbitrary text.
        customer_fields = {"customer", "customerName", "crmCustomerId", "crmCustomerSnapshot", "crmCustomer"}
        if customer_fields.intersection(payload):
            try:
                payload = inherit_order_customer(
                    payload,
                    request,
                    order,
                    required=str(order.order_type or "external").strip().lower() not in {"internal", "内部", "内部订单"},
                )
            except CrmProjectClientError as exc:
                raise DomainError(
                    str(exc),
                    code=exc.code or "CRM_CUSTOMER_VERIFY_FAILED",
                    status=exc.status_code,
                ) from exc
        update_order(order_no, payload, **actor(request))
    role = request_business_role(request)
    queryset = ProductionOrder.objects.prefetch_related(
        "products__split_items",
        "products__split_items__workflow_records",
        "products__split_items__execution_batches",
        "products__workflow_stages",
        "products__execution_batches",
        "products__workshop_tasks__reservations__resource",
        "workflow_stages",
        "workflow_records",
        "contract__lines",
        "contract__fees",
        "contract__reviews__levels__tasks",
        "bonus_items__settlement",
    )
    include_deleted = request.GET.get("includeDeleted", "").lower() in {"1", "true", "yes"}
    order = (
        filter_orders(
            queryset,
            role=role,
            actor=_request_identity(request),
            actor_id=_request_identity_id(request),
            include_deleted=include_deleted,
        )
        if request.GET.get("role")
        else authorized_orders(request, queryset, include_deleted=include_deleted)
    ).get(order_no=order_no)
    data = serialize_order(order, include_detail=True, include_financials=can_view_financials(request))
    if role in {"sales", "finance"}:
        data["records"] = [item for item in data["records"] if item.get("visibility") != "internal"]
    return JsonResponse({"ok": True, "item": data})


@api_endpoint(["POST"])
def order_accept(request, order_no):
    require_business_roles(request, "handler", "manager")
    authorized_orders(request).get(order_no=order_no)
    payload = body(request)
    # Keep the acceptance form's explicit fields at the HTTP boundary.  The
    # aliases are accepted for compatibility with the original prototype's
    # `recordText`/`acceptUrgency` controls.
    note = payload.get("note") or payload.get("confirmationText") or payload.get("recordText") or ""
    urgency = payload.get("urgency") if "urgency" in payload else payload.get("acceptUrgency")
    attachments = payload.get("attachments") if "attachments" in payload else None
    accept_order(
        order_no,
        note=str(note),
        urgency=urgency,
        attachments=attachments,
        **actor(request),
    )
    order = _order_queryset().get(order_no=order_no)
    return JsonResponse({"ok": True, "item": serialize_order(order, include_detail=True)})


@api_endpoint(["POST"])
def order_archive(request, order_no):
    require_business_roles(request, "handler", "manager")
    authorized_orders(request).get(order_no=order_no)
    payload = body(request)
    archive_order(
        order_no,
        note=str(payload.get("note") or ""),
        evidence=payload.get("evidence"),
        **actor(request),
    )
    order = _order_queryset().get(order_no=order_no)
    return JsonResponse({"ok": True, "item": serialize_order(order, include_detail=True)})


@api_endpoint(["POST"])
def product_transition(request, order_no, product_no):
    require_business_roles(request, "handler", "production", "manager")
    authorized_orders(request).get(order_no=order_no)
    transition_product(order_no, product_no, body(request), **actor(request))
    product = ProductionOrder.objects.get(order_no=order_no).products.prefetch_related(
        "split_items__workflow_records", "split_items__execution_batches", "workflow_stages", "execution_batches", "workshop_tasks__reservations__resource"
    ).get(product_no=product_no)
    return JsonResponse({"ok": True, "item": serialize_product(product, include_detail=True)})


@api_endpoint(["PATCH"])
def product_detail(request, order_no, product_no):
    """Update editable product information from the order detail drawer."""
    require_business_roles(request, "sales", "handler", "production", "manager")
    authorized_orders(request).get(order_no=order_no)
    update_product(order_no, product_no, body(request), **actor(request))
    product = ProductionOrder.objects.get(order_no=order_no).products.prefetch_related(
        "split_items__workflow_records",
        "split_items__execution_batches",
        "workflow_stages",
        "execution_batches",
        "workshop_tasks__reservations__resource",
    ).get(product_no=product_no)
    return JsonResponse({"ok": True, "item": serialize_product(product, include_detail=True)})


@api_endpoint(["PUT"])
def product_splits(request, order_no, product_no):
    require_business_roles(request, "handler", "production", "manager")
    authorized_orders(request).get(order_no=order_no)
    payload = body(request)
    product = replace_product_splits(order_no, product_no, payload.get("items"), **actor(request))
    product = type(product).objects.prefetch_related(
        "split_items__workflow_records", "split_items__execution_batches", "workflow_stages", "execution_batches", "workshop_tasks__reservations__resource"
    ).get(pk=product.pk)
    return JsonResponse({"ok": True, "item": serialize_product(product, include_detail=True)})


@api_endpoint(["POST"])
def product_split_mode(request, order_no, product_no):
    require_business_roles(request, "handler", "production", "manager")
    authorized_orders(request).get(order_no=order_no)
    product = set_product_split_mode(
        order_no,
        product_no,
        str(body(request).get("mode") or ""),
        **actor(request),
    )
    product = type(product).objects.prefetch_related(
        "split_items__workflow_records", "split_items__execution_batches", "workflow_stages", "execution_batches", "workshop_tasks__reservations__resource"
    ).get(pk=product.pk)
    return JsonResponse({"ok": True, "item": serialize_product(product, include_detail=True)})


@api_endpoint(["PUT"])
def stage_plan(request, order_no):
    require_business_roles(request, "handler", "production", "finance", "manager")
    authorized_orders(request).get(order_no=order_no)
    stage = update_stage_plan(order_no, body(request), **actor(request))
    from ..serializers import serialize_workflow_stage
    return JsonResponse({"ok": True, "item": serialize_workflow_stage(stage)})


@api_endpoint(["GET"])
def crm_opportunity_control(request, opportunity_id):
    require_business_roles(request, "sales", "handler", "manager")
    item = opportunity_control_snapshot(opportunity_id)
    return JsonResponse({"ok": True, "item": item})


@api_endpoint(["POST"])
def crm_opportunity_lock(request, opportunity_id):
    require_business_roles(request, "sales", "handler", "manager")
    payload = body(request)
    lock_opportunity(
        opportunity_id,
        note=str(payload.get("note") or ""),
        **actor(request),
    )
    return JsonResponse({"ok": True, "item": opportunity_control_snapshot(opportunity_id)})


@api_endpoint(["POST"])
def crm_opportunity_unlock(request, opportunity_id):
    require_business_roles(request, "sales", "handler", "manager")
    payload = body(request)
    unlock_opportunity(
        opportunity_id,
        note=str(payload.get("note") or ""),
        **actor(request),
    )
    return JsonResponse({"ok": True, "item": opportunity_control_snapshot(opportunity_id)})
