from django.db.models import Prefetch, Q
from django.http import JsonResponse

from ..models import UrgeTask, WorkflowRecord, WorkshopFault, WorkshopResource, WorkshopTask
from ..serializers import (
    serialize_urge_task,
    serialize_workshop_fault,
    serialize_workshop_reservation,
    serialize_workshop_resource,
    serialize_workshop_task,
)
from ..services import DomainError
from ..services.crm_customers import assert_customer_match
from ..services.tasks import (
    advance_workshop_task,
    complete_urge,
    create_urge,
    create_workshop_task,
    create_workshop_fault,
    create_workshop_resource,
    delete_workshop_resource,
    recover_workshop_fault,
    restore_workshop_resource,
    release_workshop_reservation,
    reserve_workshop_resource,
    reorder_workshop,
    set_workshop_resource_active,
    update_workshop_resource,
)
from .common import actor, api_endpoint, authorized_orders, body, require_business_roles, resolved_business_roles
from .crm_guards import inherit_order_customer, require_crm_customer


def _workshop_task_customer_payload(payload, request, order=None, *, existing_sheet=None):
    """Normalize the customer source for a manually created task sheet.

    Order-derived tasks inherit the order's CRM identity.  Standalone external
    task sheets must provide a CRM reference, while internal production work
    is explicitly marked as an internal demand and intentionally has no CRM
    customer. Existing legacy sheets without a reference remain readable and
    editable when no new identity is supplied.
    """
    result = dict(payload or {})
    sheet = result.get("productionTaskSheet")
    if not isinstance(sheet, dict):
        sheet = {}
    # ``None`` means this is a new standalone task.  A dict (including an
    # empty one) means an existing task sheet is being edited; that distinction
    # keeps legacy, unbound text sheets editable while making all new external
    # sheets CRM-backed.
    editing_existing = existing_sheet is not None
    existing = existing_sheet if isinstance(existing_sheet, dict) else {}
    existing_customer_snapshot = existing.get("crmCustomerSnapshot") if isinstance(existing.get("crmCustomerSnapshot"), dict) else {}
    existing_customer_id = str(existing.get("crmCustomerId") or existing_customer_snapshot.get("id") or existing_customer_snapshot.get("customerId") or "").strip()
    order_type = str(
        result.get("orderType")
        or sheet.get("orderType")
        or existing.get("orderType")
        or ""
    ).strip().lower()
    is_internal = order_type in {"internal", "内部", "内部订单", "内部需求"}

    if order is not None:
        result = inherit_order_customer(result, request, order, required=True)
        is_internal = str(getattr(order, "order_type", "") or "").strip().lower() in {"internal", "内部", "内部订单"}
    elif is_internal:
        if order is None and editing_existing and existing_customer_id:
            raise DomainError(
                "生产任务单已绑定CRM客户，不能改为内部任务",
                code="CRM_CUSTOMER_CHANGE_FORBIDDEN",
                status=409,
            )
        result["orderType"] = "内部订单"
        result["customerName"] = "内部需求"
        result["customer"] = "内部需求"
        result.pop("crmCustomerId", None)
        result.pop("crmCustomerSnapshot", None)
        result.pop("crmCustomer", None)
    else:
        # New standalone external task sheets are CRM-backed. If an existing
        # sheet already carries a verified reference, allow omitted fields to
        # preserve the legacy edit flow.
        sheet_snapshot = existing_customer_snapshot
        sheet_id = existing_customer_id
        payload_snapshot = sheet.get("crmCustomerSnapshot") if isinstance(sheet.get("crmCustomerSnapshot"), dict) else {}
        payload_id = str(result.get("crmCustomerId") or payload_snapshot.get("id") or payload_snapshot.get("customerId") or "").strip()
        has_existing = bool(sheet_id)
        has_explicit = bool(
            str(result.get("crmCustomerId") or "").strip()
            or isinstance(result.get("crmCustomerSnapshot"), dict)
            or isinstance(result.get("crmCustomer"), dict)
            or payload_id
        )
        if payload_id and not result.get("crmCustomerId"):
            result["crmCustomerId"] = payload_id
        if payload_snapshot and not result.get("crmCustomerSnapshot"):
            result["crmCustomerSnapshot"] = payload_snapshot
        if has_explicit or not editing_existing:
            result = require_crm_customer(result, request, required=True)
            # A task sheet is a durable production document. Once it has a
            # CRM customer, editing other fields must not silently reassign
            # the document to a different customer.
            if has_existing:
                verified_id = str(result.get("crmCustomerId") or "").strip()
                verified_snapshot = result.get("crmCustomerSnapshot") if isinstance(result.get("crmCustomerSnapshot"), dict) else {}
                if existing_customer_id and verified_id and existing_customer_id != verified_id:
                    raise DomainError(
                        "生产任务单已绑定CRM客户，客户主数据不能切换",
                        code="CRM_CUSTOMER_CHANGE_FORBIDDEN",
                        status=409,
                    )
                assert_customer_match(
                    existing_customer_id,
                    existing_customer_snapshot,
                    verified_id,
                    verified_snapshot,
                    message="生产任务单已绑定CRM客户，客户主数据不能切换",
                )
        elif has_existing:
            # Keep the verified identity when an edit only changes other
            # fields in the task sheet.
            result["crmCustomerId"] = sheet_id
            result["crmCustomerSnapshot"] = sheet_snapshot
        # Existing legacy text-only sheets intentionally retain their
        # free-form customer label until the user chooses to bind a CRM
        # customer. New sheets never take this path because ``editing_existing``
        # is false for creation requests.

    normalized_sheet = dict(sheet)
    if result.get("crmCustomerId") or result.get("crmCustomerSnapshot"):
        normalized_sheet["crmCustomerId"] = result.get("crmCustomerId") or ""
        normalized_sheet["crmCustomerSnapshot"] = result.get("crmCustomerSnapshot") or {}
        normalized_sheet["customerName"] = result.get("customer") or result.get("customerName") or normalized_sheet.get("customerName") or ""
    elif is_internal:
        normalized_sheet["orderType"] = "内部订单"
        normalized_sheet["customerName"] = "内部需求"
    result["productionTaskSheet"] = normalized_sheet
    return result


@api_endpoint(["GET", "POST"])
def urge_tasks(request):
    if request.method == "POST":
        require_business_roles(request, "sales", "handler", "production", "finance", "manager")
        payload = body(request)
        authorized_orders(request).get(order_no=payload.get("orderNo"))
        task = create_urge(payload, **actor(request))
        task = UrgeTask.objects.select_related("order", "product").get(
            pk=task.pk,
            order__deleted_at__isnull=True,
        )
        return JsonResponse({"ok": True, "created": True, "item": serialize_urge_task(task)}, status=201)
    from ..services.tasks import sync_automatic_urges
    sync_automatic_urges()
    require_business_roles(request, "sales", "handler", "production", "finance", "manager")
    queryset = UrgeTask.objects.filter(order__deleted_at__isnull=True).select_related("order", "product")
    roles = resolved_business_roles(request)
    current = actor(request)
    actor_id = current["actor_id"]
    actor_name = current["actor_name"] or actor_id
    sent_scope = Q(sender_id=actor_id) if actor_id else Q(sender=actor_name)
    received_scope = Q(recipient_id=actor_id) if actor_id else Q(recipient=actor_name)
    if actor_id:
        sent_scope |= Q(sender_id="", sender=actor_name)
        received_scope |= Q(recipient_id="", recipient=actor_name)
    view = request.GET.get("view", "all")
    if view == "sent":
        queryset = queryset.filter(sent_scope)
    elif view == "received":
        queryset = queryset.filter(received_scope)
    elif view == "mine" or "manager" not in roles:
        queryset = queryset.filter(sent_scope | received_scope)
    status = request.GET.get("status", "")
    if status:
        queryset = queryset.filter(status=status)
    step_id = request.GET.get("stepId", "").strip()
    if step_id:
        queryset = queryset.filter(step_id=step_id)
    person = request.GET.get("person", "").strip()
    if person:
        queryset = queryset.filter(Q(sender__icontains=person) | Q(recipient__icontains=person))
    term = request.GET.get("q", "").strip()
    if term:
        queryset = queryset.filter(
            Q(ticket_no__icontains=term)
            | Q(order__order_no__icontains=term)
            | Q(order__title__icontains=term)
            | Q(order__customer__icontains=term)
            | Q(content__icontains=term)
            | Q(sender__icontains=term)
            | Q(recipient__icontains=term)
        )
    items = []
    for task in queryset[:300]:
        item = serialize_urge_task(task)
        item["canComplete"] = bool(
            task.status == "open"
            and task.source == "manual"
            and (
                "manager" in roles
                or (actor_id and task.recipient_id == actor_id)
                or (not task.recipient_id and task.recipient == actor_name)
            )
        )
        items.append(item)
    return JsonResponse({"ok": True, "items": items, "total": queryset.count()})


@api_endpoint(["POST"])
def urge_complete(request, ticket_no):
    require_business_roles(request, "sales", "handler", "production", "finance", "manager")
    payload = body(request)
    task = complete_urge(
        ticket_no,
        str(payload.get("note") or ""),
        actor_roles=resolved_business_roles(request),
        **actor(request),
    )
    task = UrgeTask.objects.select_related("order", "product").get(
        pk=task.pk,
        order__deleted_at__isnull=True,
    )
    return JsonResponse({"ok": True, "item": serialize_urge_task(task)})


@api_endpoint(["GET", "POST"])
def workshop_tasks(request):
    require_business_roles(request, "production", "manager")
    if request.method == "POST":
        payload = body(request)
        order = None
        if payload.get("orderNo"):
            order = authorized_orders(request).get(order_no=payload.get("orderNo"))
        payload = _workshop_task_customer_payload(payload, request, order)
        task = create_workshop_task(payload, **actor(request))
        task = WorkshopTask.objects.select_related("order", "product", "split_item").prefetch_related("reservations__resource").get(
            pk=task.pk,
        )
        return JsonResponse({"ok": True, "created": True, "item": serialize_workshop_task(task)}, status=201)
    workflow_events = WorkflowRecord.objects.filter(action__startswith="workshop_").order_by("-created_at", "-id")
    # A production role may see only tasks projected from orders inside its
    # verified order scope. Standalone task sheets remain visible separately;
    # they have no order relation to authorize against.
    visible_orders = authorized_orders(request)
    queryset = WorkshopTask.objects.filter(
        Q(order__isnull=True) | Q(order_id__in=visible_orders.values("pk"))
    ).select_related("order", "product", "split_item").prefetch_related(
        "reservations__resource",
        Prefetch("order__workflow_records", queryset=workflow_events, to_attr="_workshop_workflow_records"),
    )
    workshop = request.GET.get("workshop", "")
    status = request.GET.get("status", "")
    if workshop:
        queryset = queryset.filter(workshop=workshop)
    if status:
        queryset = queryset.filter(status=status)
    return JsonResponse({"ok": True, "items": [serialize_workshop_task(item) for item in queryset[:500]], "total": queryset.count()})


@api_endpoint(["PUT"])
def workshop_reorder(request, workshop):
    require_business_roles(request, "production", "manager")
    tasks = reorder_workshop(workshop, body(request).get("taskNumbers"), **actor(request))
    tasks = tasks.prefetch_related(
        "reservations__resource",
        Prefetch("order__workflow_records", queryset=WorkflowRecord.objects.filter(action__startswith="workshop_").order_by("-created_at", "-id"), to_attr="_workshop_workflow_records"),
    )
    return JsonResponse({"ok": True, "items": [serialize_workshop_task(item) for item in tasks]})


@api_endpoint(["POST"])
def workshop_action(request, task_no, action):
    if action == "approve_wage_change":
        require_business_roles(request, "manager")
    else:
        require_business_roles(request, "production", "manager")
    task_scope = WorkshopTask.objects.select_related("order").get(pk=task_no)
    if task_scope.order_id:
        authorized_orders(request).get(pk=task_scope.order_id)
    payload = body(request)
    if action == "save_sheet":
        current_sheet = (task_scope.detail or {}).get("productionTaskSheet", {}) if isinstance(task_scope.detail, dict) else {}
        payload = _workshop_task_customer_payload(payload, request, task_scope.order, existing_sheet=current_sheet)
    task = advance_workshop_task(task_no, action, payload, **actor(request))
    task = WorkshopTask.objects.select_related("order", "product", "split_item").prefetch_related(
        "reservations__resource",
        Prefetch("order__workflow_records", queryset=WorkflowRecord.objects.filter(action__startswith="workshop_").order_by("-created_at", "-id"), to_attr="_workshop_workflow_records"),
    ).get(
        pk=task.pk,
    )
    return JsonResponse({"ok": True, "item": serialize_workshop_task(task)})


@api_endpoint(["GET", "POST", "PATCH"])
def workshop_resources(request):
    require_business_roles(request, "production", "manager")
    if request.method == "POST":
        resource = create_workshop_resource(body(request), **actor(request))
        resource = WorkshopResource.objects.prefetch_related("faults", "reservations").get(pk=resource.pk)
        return JsonResponse({"ok": True, "created": True, "item": serialize_workshop_resource(resource)}, status=201)
    if request.method == "PATCH":
        payload = body(request)
        resource_no = str(payload.get("resourceNo") or "").strip()
        if not resource_no:
            raise DomainError("资源编号不能为空", code="RESOURCE_NO_REQUIRED")
        resource = update_workshop_resource(resource_no, payload, **actor(request))
        resource = WorkshopResource.objects.prefetch_related("faults", "reservations").get(pk=resource.pk)
        return JsonResponse({"ok": True, "item": serialize_workshop_resource(resource)})
    include_deleted = request.GET.get("includeDeleted", "").lower() in {"1", "true", "yes"}
    queryset = WorkshopResource.objects.prefetch_related("faults", "reservations")
    if not include_deleted:
        queryset = queryset.exclude(detail__deleted=True)
    if request.GET.get("workshop"):
        queryset = queryset.filter(workshop=request.GET["workshop"])
    active = request.GET.get("active", "").lower()
    if active in {"1", "true", "yes"}:
        queryset = queryset.filter(active=True)
    elif active in {"0", "false", "no"}:
        queryset = queryset.filter(active=False)
    status = str(request.GET.get("status") or "").strip().lower()
    if status in {"active", "available"}:
        queryset = queryset.filter(active=True).exclude(detail__deleted=True)
    elif status in {"inactive", "disabled"}:
        queryset = queryset.filter(active=False).exclude(detail__deleted=True)
    elif status == "deleted":
        queryset = queryset.filter(detail__deleted=True)
    elif status in {"fault", "blocked"}:
        queryset = queryset.filter(active=True, faults__recovered_at__isnull=True).distinct()
    return JsonResponse({"ok": True, "items": [serialize_workshop_resource(item) for item in queryset], "total": queryset.count()})


@api_endpoint(["POST"])
def workshop_resource_toggle(request, resource_no, action):
    require_business_roles(request, "production", "manager")
    if action not in {"activate", "deactivate"}:
        raise DomainError("资源状态操作无效", code="INVALID_RESOURCE_ACTION")
    resource = set_workshop_resource_active(resource_no, action == "activate", **actor(request))
    resource = WorkshopResource.objects.prefetch_related("faults", "reservations").get(pk=resource.pk)
    return JsonResponse({"ok": True, "item": serialize_workshop_resource(resource)})


@api_endpoint(["DELETE"])
def workshop_resource_delete(request, resource_no):
    require_business_roles(request, "production", "manager")
    resource = delete_workshop_resource(resource_no, **actor(request))
    resource = WorkshopResource.objects.prefetch_related("faults", "reservations").get(pk=resource.pk)
    return JsonResponse({"ok": True, "item": serialize_workshop_resource(resource)})


@api_endpoint(["POST"])
def workshop_resource_restore(request, resource_no):
    require_business_roles(request, "production", "manager")
    resource = restore_workshop_resource(resource_no, **actor(request))
    resource = WorkshopResource.objects.prefetch_related("faults", "reservations").get(pk=resource.pk)
    return JsonResponse({"ok": True, "item": serialize_workshop_resource(resource)})


@api_endpoint(["POST"])
def workshop_reserve(request, task_no):
    require_business_roles(request, "production", "manager")
    task_scope = WorkshopTask.objects.select_related("order").get(pk=task_no)
    if task_scope.order_id:
        authorized_orders(request).get(pk=task_scope.order_id)
    reservation = reserve_workshop_resource(task_no, body(request), **actor(request))
    reservation = type(reservation).objects.select_related("task", "resource").get(pk=reservation.pk)
    return JsonResponse({"ok": True, "item": serialize_workshop_reservation(reservation)}, status=201)


@api_endpoint(["POST"])
def workshop_reservation_release(request, reservation_id):
    require_business_roles(request, "production", "manager")
    from ..models import WorkshopReservation
    reservation_scope = WorkshopReservation.objects.select_related("task__order").get(pk=reservation_id)
    if reservation_scope.task.order_id:
        authorized_orders(request).get(pk=reservation_scope.task.order_id)
    reservation = release_workshop_reservation(reservation_id, **actor(request))
    reservation = type(reservation).objects.select_related("task", "resource").get(pk=reservation.pk)
    return JsonResponse({"ok": True, "item": serialize_workshop_reservation(reservation)})


@api_endpoint(["GET", "POST"])
def workshop_faults(request):
    require_business_roles(request, "production", "manager")
    if request.method == "POST":
        fault = create_workshop_fault(body(request), **actor(request))
        fault = WorkshopFault.objects.select_related("resource").get(pk=fault.pk)
        return JsonResponse({"ok": True, "created": True, "item": serialize_workshop_fault(fault)}, status=201)
    queryset = WorkshopFault.objects.select_related("resource")
    if request.GET.get("resourceNo"):
        queryset = queryset.filter(resource_id=request.GET["resourceNo"])
    return JsonResponse({"ok": True, "items": [serialize_workshop_fault(item) for item in queryset[:300]], "total": queryset.count()})


@api_endpoint(["POST"])
def workshop_fault_recover(request, fault_id):
    require_business_roles(request, "production", "manager")
    payload = body(request)
    fault = recover_workshop_fault(fault_id, str(payload.get("note") or ""), **actor(request))
    fault = WorkshopFault.objects.select_related("resource").get(pk=fault.pk)
    return JsonResponse({"ok": True, "item": serialize_workshop_fault(fault)})
