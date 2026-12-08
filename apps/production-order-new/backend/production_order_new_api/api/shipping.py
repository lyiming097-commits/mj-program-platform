import hashlib
import uuid
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Max, Prefetch, Q, Sum
from django.http import FileResponse, JsonResponse
from django.utils import timezone

from ..models import ProductionOrder, Shipment, ShipmentAttachment, ShipmentItem
from ..serializers import serialize_shipment, serialize_shipment_attachment
from ..services.shipping import (
    close_shipment,
    confirm_arrival,
    create_shipment,
    update_non_order_shipment,
    update_shipment,
    void_shipment,
)
from ..services import DomainError
from ..services.orders import parse_date
from .crm_guards import inherit_order_customer, require_crm_customer, require_order_crm_for_write
from .common import (
    actor,
    api_endpoint,
    authorized_orders,
    body,
    crm_customer_reference_present,
    positive_int,
    request_business_role,
    require_authorized_payload_orders,
    require_authorized_order_numbers,
    require_business_roles,
    resolved_business_roles,
)


def _queryset(request):
    queryset = Shipment.objects.filter(
        Q(order__isnull=True) | Q(order__deleted_at__isnull=True),
    ).select_related("order", "order__contract").prefetch_related(
        "items__product",
        "revisions",
        Prefetch(
            "stored_attachments",
            queryset=ShipmentAttachment.objects.filter(deleted_at__isnull=True),
            to_attr="_active_stored_attachments",
        ),
    )
    role = request_business_role(request)
    roles = {role} if request.GET.get("role") else resolved_business_roles(request)
    if "manager" in roles:
        return queryset
    orders = authorized_orders(request)
    if "handler" in roles:
        current_actor = actor(request)
        own_non_order = Q(order__isnull=True, created_by_id=current_actor["actor_id"])
        if current_actor["actor_id"]:
            own_non_order |= Q(order__isnull=True, created_by_id="", created_by=current_actor["actor_name"])
        else:
            own_non_order = Q(order__isnull=True, created_by=current_actor["actor_name"])
        return queryset.filter(Q(order__in=orders) | own_non_order)
    return queryset.filter(order__in=orders)


def _filter_order(queryset, request):
    """Apply the order-detail handoff without widening the role-based scope."""
    order_no = request.GET.get("orderNo", "").strip()
    return queryset.filter(order_id=order_no) if order_no else queryset


def _shipment_statistics(request):
    queryset = _filter_order(_queryset(request), request).exclude(status="void")
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    if crm_customer_id:
        queryset = queryset.filter(
            Q(crm_customer_id=crm_customer_id)
            | Q(order__crm_customer_id=crm_customer_id)
        )
    kind = request.GET.get("statsKind", "").strip()
    customer = request.GET.get("statsCustomer", "").strip()
    owner = request.GET.get("statsOwner", "").strip()
    sales = request.GET.get("statsSales", "").strip()
    date_from = request.GET.get("statsDateFrom", "").strip()
    date_to = request.GET.get("statsDateTo", "").strip()
    if kind:
        queryset = queryset.filter(kind=kind)
    if customer:
        queryset = queryset.filter(customer__icontains=customer)
    if owner:
        queryset = queryset.filter(owner__icontains=owner)
    if sales:
        queryset = queryset.filter(order__sales__icontains=sales)
    if date_from:
        queryset = queryset.filter(shipped_at__date__gte=parse_date(date_from, "统计开始日期"))
    if date_to:
        queryset = queryset.filter(shipped_at__date__lte=parse_date(date_to, "统计结束日期"))

    rows = list(queryset)
    customer_rows = {}
    order_numbers = set()
    owners = set()
    total_quantity = Decimal("0")
    total_freight = Decimal("0")
    item_count = 0
    missing_freight = 0
    for shipment in rows:
        items = list(shipment.items.all())
        quantity = sum((item.quantity for item in items), Decimal("0"))
        item_count += len(items)
        total_quantity += quantity
        if shipment.freight_amount is not None:
            total_freight += shipment.freight_amount
        elif shipment.fee_owner in {"我方承担", "供方承担"}:
            missing_freight += 1
        if shipment.order_id:
            order_numbers.add(shipment.order_id)
        if shipment.owner:
            owners.add(shipment.owner)
        current = customer_rows.setdefault(shipment.customer, {
            "customer": shipment.customer,
            "batchCount": 0,
            "itemCount": 0,
            "quantity": Decimal("0"),
            "freightAmount": Decimal("0"),
            "orders": set(),
        })
        current["batchCount"] += 1
        current["itemCount"] += len(items)
        current["quantity"] += quantity
        current["freightAmount"] += shipment.freight_amount or Decimal("0")
        if shipment.order_id:
            current["orders"].add(shipment.order_id)
    return {
        "batchCount": len(rows),
        "itemCount": item_count,
        "customerCount": len(customer_rows),
        "ownerCount": len(owners),
        "orderCount": len(order_numbers),
        "totalQuantity": float(total_quantity),
        "totalFreight": float(total_freight),
        "missingFreightCount": missing_freight,
        "byCustomer": [{
            **{key: value for key, value in row.items() if key != "orders"},
            "quantity": float(row["quantity"]),
            "freightAmount": float(row["freightAmount"]),
            "orderCount": len(row["orders"]),
        } for row in sorted(customer_rows.values(), key=lambda item: (-item["batchCount"], item["customer"]))],
    }


def _can_write_shipments(request):
    return bool(resolved_business_roles(request).intersection({"handler", "manager"}))


def _product_code(product):
    custom = product.custom_requirements if isinstance(product.custom_requirements, dict) else {}
    sources = [custom]
    for key in ("catalogSnapshot", "crmSolutionProduct", "crmProjectProduct", "crmProduct"):
        value = custom.get(key)
        if isinstance(value, dict):
            sources.append(value)
    for source in sources:
        for key in ("productCode", "kingdeeCode", "kingdee", "code", "itemCode"):
            value = str(source.get(key) or "").strip()
            if value:
                return value
    return ""


def _business_date(value):
    if not value:
        return ""
    if hasattr(value, "hour"):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        value = value.date()
    return value.isoformat()


def _shipment_order_summary(order, totals, statistics, *, can_write):
    products = list(order.products.all())
    product_rows = []
    total_quantity = Decimal("0")
    shipped_quantity = Decimal("0")
    can_ship_product = False
    for product in products:
        ordered = Decimal(product.quantity or 0)
        shipped = max(Decimal("0"), totals.get(str(product.product_no), Decimal("0")))
        remaining = max(Decimal("0"), ordered - shipped)
        total_quantity += ordered
        shipped_quantity += min(ordered, shipped)
        can_ship_product = can_ship_product or bool(
            remaining > 0 and product.current_step in {"warehouse", "shipped"}
        )
        custom = product.custom_requirements if isinstance(product.custom_requirements, dict) else {}
        product_rows.append({
            "productLineId": product.product_no,
            "productNo": product.product_no,
            "productId": product.product_no,
            "kingdeeCode": _product_code(product),
            "productName": product.name,
            "specModel": product.specification,
            "specification": product.specification,
            "brandModel": str(custom.get("brandModel") or ""),
            "unit": product.unit,
            "currentStep": product.current_step,
            "currentStepLabel": product.get_current_step_display(),
            "contractQuantity": float(ordered),
            "shippedQuantity": float(shipped),
            "remainingQuantity": float(remaining),
            "fullyShipped": bool(ordered > 0 and remaining <= 0),
        })
    remaining_quantity = max(Decimal("0"), total_quantity - shipped_quantity)
    has_products = bool(product_rows)
    fully_shipped = bool(has_products and total_quantity > 0 and remaining_quantity <= 0)
    shipment_status = "已发完" if fully_shipped else "待发货" if has_products else "未配置产品"
    contract = order.contract if hasattr(order, "contract") else None
    contract_no = str(getattr(contract, "contract_no", "") or "")
    contract_status = str(getattr(contract, "status", "") or "")
    order_meta = (
        order.extra.get("orderMeta")
        if isinstance(order.extra, dict) and isinstance(order.extra.get("orderMeta"), dict)
        else {}
    )
    project_name = str(order_meta.get("projectName") or order.title or "")
    delivery_info = (
        contract.delivery_info
        if contract and isinstance(contract.delivery_info, dict)
        else {}
    )
    stats = statistics.get(str(order.order_no), {})
    return {
        "id": order.order_no,
        "orderNo": order.order_no,
        "contractId": order.order_no,
        "contractNo": contract_no,
        "signingDate": _business_date(
            getattr(contract, "sign_date", None)
            or getattr(contract, "signed_at", None)
            or getattr(contract, "proposed_sign_date", None)
        ),
        "name": project_name,
        "projectName": project_name,
        "customer": order.customer,
        "customerName": order.customer,
        "crmCustomerId": str(order.crm_customer_id or ""),
        "crmCustomerSnapshot": order.crm_customer_snapshot if isinstance(order.crm_customer_snapshot, dict) else {},
        "owner": order.owner,
        "businessUserName": order.sales,
        "sales": order.sales,
        "status": order.stage,
        "statusLabel": order.get_stage_display(),
        "shipmentStatus": shipment_status,
        "hasProducts": has_products,
        "fullyShipped": fully_shipped,
        "canShip": bool(
            can_write
            and order.stage not in {ProductionOrder.STAGE_VOID, ProductionOrder.STAGE_DONE}
            and contract_status != "void"
            and can_ship_product
        ),
        "totalProductQuantity": float(total_quantity),
        "shippedProductQuantity": float(shipped_quantity),
        "remainingProductQuantity": float(remaining_quantity),
        "shipmentCount": int(stats.get("count") or 0),
        "lastShipmentDate": _business_date(stats.get("last_date")),
        "shipmentProducts": product_rows,
        "contractDetails": {"delivery": delivery_info},
        "details": {"delivery": delivery_info},
        "updatedAt": order.updated_at.isoformat() if order.updated_at else "",
    }


@api_endpoint(["GET"])
def shipment_orders_collection(request):
    require_business_roles(request, "sales", "handler", "manager")
    queryset = authorized_orders(request).select_related("contract").prefetch_related("products")
    order_no = request.GET.get("orderNo", "").strip()
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    if order_no:
        queryset = queryset.filter(order_no=order_no)
    if crm_customer_id:
        queryset = queryset.filter(crm_customer_id=crm_customer_id)
    keyword = str(request.GET.get("q") or "").strip()
    if keyword:
        queryset = queryset.filter(
            Q(order_no__icontains=keyword)
            | Q(title__icontains=keyword)
            | Q(customer__icontains=keyword)
            | Q(owner__icontains=keyword)
            | Q(sales__icontains=keyword)
            | Q(products__name__icontains=keyword)
            | Q(products__specification__icontains=keyword)
            | Q(contract__contract_no__icontains=keyword)
        ).distinct()
    page = positive_int(request.GET.get("page"), 1, 1000000)
    page_size = positive_int(
        request.GET.get("pageSize") or request.GET.get("limit"),
        20,
        100,
    )
    total = queryset.count()
    start = (page - 1) * page_size
    orders = list(queryset[start:start + page_size])
    order_numbers = [order.order_no for order in orders]
    totals = {
        str(row["product_id"]): Decimal(row["total"] or 0)
        for row in ShipmentItem.objects.filter(
            shipment__order_id__in=order_numbers,
        ).exclude(
            shipment__status="void",
        ).exclude(
            product_id__isnull=True,
        ).values("product_id").annotate(total=Sum("quantity"))
    }
    statistics = {
        str(row["order_id"]): {"count": row["count"], "last_date": row["last_date"]}
        for row in Shipment.objects.filter(order_id__in=order_numbers).exclude(
            status="void",
        ).values("order_id").annotate(count=Count("shipment_no"), last_date=Max("shipped_at"))
    }
    can_write = _can_write_shipments(request)
    return JsonResponse({
        "ok": True,
        "items": [
            _shipment_order_summary(order, totals, statistics, can_write=can_write)
            for order in orders
        ],
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": max(1, (total + page_size - 1) // page_size),
    })


@api_endpoint(["GET", "POST"])
def shipments_collection(request):
    require_business_roles(request, "sales", "handler", "manager")
    if request.method == "POST":
        require_business_roles(request, "handler", "manager")
        payload = body(request)
        kind = str(payload.get("kind") or "order")
        if kind == "order":
            order_no = str(payload.get("orderNo") or payload.get("contractId") or "").strip()
            payload = {**payload, "orderNo": order_no}
            require_authorized_payload_orders(request, payload)
            order = authorized_orders(request).filter(order_no=order_no).first() if order_no else None
            # Contract-stage legacy rows may still be reconciled. Modern
            # execution orders must already carry a CRM identity before a new
            # HTTP shipment can be recorded.
            if order:
                require_order_crm_for_write(order)
                payload = inherit_order_customer(payload, request, order, required=False)
            else:
                payload = require_crm_customer(payload, request)
        else:
            # Every new non-order shipment is tied to a CRM customer. The
            # customer picker supplies the id and the server verifies it before
            # creating the logistics record; old unbound rows remain readable.
            payload = require_crm_customer(payload, request, required=True)
            attribution_order_no = str(payload.get("boundOrderNo") or "").strip()
            attribution_enabled = str(payload.get("orderAttribution") or "").strip().lower() in {
                "yes", "true", "1", "y", "是", "绑定订单",
            }
            if attribution_enabled:
                if not attribution_order_no:
                    raise DomainError("选择绑定订单后必须选择归属订单", code="ATTRIBUTION_ORDER_REQUIRED")
                require_authorized_order_numbers(request, {attribution_order_no})
        shipment = create_shipment(payload, **actor(request))
        shipment = _queryset(request).get(pk=shipment.pk)
        return JsonResponse({
            "ok": True,
            "created": True,
            "item": serialize_shipment(shipment, can_edit=True),
        }, status=201)
    queryset = _filter_order(_queryset(request), request)
    status = request.GET.get("status", "")
    kind = request.GET.get("kind", "")
    crm_customer_id = request.GET.get("crmCustomerId", "").strip()
    contract_id = request.GET.get("contractId", "").strip()
    term = request.GET.get("q", "").strip()
    if status:
        queryset = queryset.filter(status=status)
    if kind:
        queryset = queryset.filter(kind=kind)
    if crm_customer_id:
        queryset = queryset.filter(
            Q(crm_customer_id=crm_customer_id)
            | Q(order__crm_customer_id=crm_customer_id)
        )
    if contract_id:
        queryset = queryset.filter(order_id=contract_id)
    if term:
        queryset = queryset.filter(
            Q(shipment_no__icontains=term)
            | Q(tracking_no__icontains=term)
            | Q(customer__icontains=term)
            | Q(carrier__icontains=term)
            | Q(order__title__icontains=term)
            | Q(items__product_name__icontains=term)
            | Q(items__specification__icontains=term)
        ).distinct()
    page = positive_int(request.GET.get("page"), 1, 1000000)
    page_size = positive_int(
        request.GET.get("pageSize") or request.GET.get("limit"),
        100,
        300,
    )
    total = queryset.count()
    start = (page - 1) * page_size
    can_write = _can_write_shipments(request)
    items = [
        serialize_shipment(item, can_edit=can_write)
        for item in queryset[start:start + page_size]
    ]
    return JsonResponse({
        "ok": True,
        "items": items,
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": max(1, (total + page_size - 1) // page_size),
        "statistics": _shipment_statistics(request),
    })


@api_endpoint(["GET", "PUT", "PATCH", "DELETE"])
def shipment_detail(request, shipment_no):
    require_business_roles(request, "sales", "handler", "manager")
    if request.method == "PATCH":
        require_business_roles(request, "handler", "manager")
        shipment = _queryset(request).get(pk=shipment_no)
        raw_payload = body(request)
        # A PATCH that touches customer identity must carry an authoritative
        # CRM reference. A logistics-only PATCH may omit identity fields and
        # keeps the stored customer snapshot intact for legacy records.
        customer_fields = {"customer", "customerName", "crmCustomerId", "crmCustomerSnapshot", "crmCustomer"}
        touches_customer = bool(customer_fields.intersection(raw_payload))
        stored_snapshot = shipment.crm_customer_snapshot if isinstance(shipment.crm_customer_snapshot, dict) else {}
        stored_crm_id = str(shipment.crm_customer_id or "").strip() or str(
            stored_snapshot.get("id") or stored_snapshot.get("customerId") or ""
        ).strip()
        attribution_order_no = str(raw_payload.get("boundOrderNo") or shipment.attribution_order_no or "").strip()
        attribution_enabled = str(raw_payload.get("orderAttribution") or ("yes" if shipment.attribution_order_no else "no")).strip().lower() in {
            "yes", "true", "1", "y", "是", "绑定订单",
        }
        attribution_order = None
        if attribution_enabled and attribution_order_no:
            attribution_order = authorized_orders(request).filter(order_no=attribution_order_no).first()
        attribution_crm_id = str(getattr(attribution_order, "crm_customer_id", "") or "").strip()
        # A bound shipment keeps its existing CRM identity when a logistics
        # edit omits the picker fields.  If an explicit new reference is
        # supplied, ``require_crm_customer`` verifies it and the service checks
        # that it matches the stored identity. Attribution to a CRM-bound
        # order still requires a reference because it changes the business
        # relationship.
        customer_reference_required = bool(attribution_crm_id and touches_customer)
        payload = require_crm_customer(raw_payload, request, required=customer_reference_required)
        attribution_order_no = str(payload.get("boundOrderNo") or "").strip()
        attribution_enabled = str(payload.get("orderAttribution") or "").strip().lower() in {
            "yes", "true", "1", "y", "是", "绑定订单",
        }
        if attribution_enabled:
            if not attribution_order_no:
                raise DomainError("选择绑定订单后必须选择归属订单", code="ATTRIBUTION_ORDER_REQUIRED")
            require_authorized_order_numbers(request, {attribution_order_no})
        update_non_order_shipment(shipment_no, payload, **actor(request))
    elif request.method == "PUT":
        require_business_roles(request, "handler", "manager")
        _queryset(request).get(pk=shipment_no)
        update_shipment(shipment_no, body(request), **actor(request))
    elif request.method == "DELETE":
        require_business_roles(request, "handler", "manager")
        _queryset(request).get(pk=shipment_no)
        void_shipment(shipment_no, **actor(request))
    item = _queryset(request).get(pk=shipment_no)
    return JsonResponse({
        "ok": True,
        "item": serialize_shipment(item, can_edit=_can_write_shipments(request)),
        "voided": item.status == "void",
    })


SHIPMENT_ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024
SHIPMENT_ATTACHMENT_MAX_FILES = 30
SHIPMENT_ATTACHMENT_MAX_FILES_PER_REQUEST = 10
SHIPMENT_ATTACHMENT_MAX_TOTAL_SIZE = 100 * 1024 * 1024
SHIPMENT_ATTACHMENT_EXTENSIONS = {
    ".bmp", ".csv", ".doc", ".docx", ".gif", ".jpeg", ".jpg", ".pdf",
    ".png", ".ppt", ".pptx", ".rar", ".txt", ".webp", ".xls", ".xlsx", ".zip",
}


def _shipment_attachment_root():
    root = Path(settings.SHIPMENT_ATTACHMENT_ROOT).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _shipment_attachment_write_allowed(shipment):
    if shipment.status == "void":
        raise DomainError("已作废发货记录不能修改附件", code="SHIPMENT_VOID", status=409)
    if shipment.status == "closed":
        raise DomainError("已关闭发货记录不能修改附件", code="SHIPMENT_CLOSED", status=409)


@api_endpoint(["GET", "POST"])
def shipment_attachments(request, shipment_no):
    require_business_roles(request, "sales", "handler", "manager")
    shipment = _queryset(request).get(pk=shipment_no)
    if request.method == "GET":
        rows = ShipmentAttachment.objects.filter(
            shipment=shipment,
            deleted_at__isnull=True,
        )
        return JsonResponse({
            "ok": True,
            "items": [serialize_shipment_attachment(item) for item in rows],
        })

    require_business_roles(request, "handler", "manager")
    _shipment_attachment_write_allowed(shipment)
    uploads = request.FILES.getlist("files") or request.FILES.getlist("file")
    if not uploads:
        raise DomainError("请选择要上传的发货附件", code="ATTACHMENT_REQUIRED")
    if len(uploads) > SHIPMENT_ATTACHMENT_MAX_FILES_PER_REQUEST:
        raise DomainError(
            f"单次最多上传{SHIPMENT_ATTACHMENT_MAX_FILES_PER_REQUEST}个附件",
            code="ATTACHMENT_REQUEST_LIMIT_EXCEEDED",
        )
    existing = list(ShipmentAttachment.objects.filter(
        shipment=shipment,
        deleted_at__isnull=True,
    ))
    legacy_count = len(shipment.attachments) if isinstance(shipment.attachments, list) else 0
    if len(existing) + legacy_count + len(uploads) > SHIPMENT_ATTACHMENT_MAX_FILES:
        raise DomainError("单笔发货最多保留30个附件", code="ATTACHMENT_LIMIT_EXCEEDED")
    incoming_size = 0
    normalized = []
    for upload in uploads:
        filename = Path(str(upload.name or "")).name.strip()
        extension = Path(filename).suffix.lower()
        size = int(getattr(upload, "size", 0) or 0)
        if not filename or extension not in SHIPMENT_ATTACHMENT_EXTENSIONS:
            raise DomainError(f"附件「{filename or '未命名文件'}」格式不支持", code="ATTACHMENT_TYPE_NOT_ALLOWED")
        if size <= 0:
            raise DomainError(f"附件「{filename}」不能为空", code="ATTACHMENT_EMPTY")
        if size > SHIPMENT_ATTACHMENT_MAX_SIZE:
            raise DomainError(f"附件「{filename}」不能超过10 MB", code="ATTACHMENT_TOO_LARGE")
        incoming_size += size
        normalized.append((upload, filename, extension, size))
    if sum(item.size for item in existing) + incoming_size > SHIPMENT_ATTACHMENT_MAX_TOTAL_SIZE:
        raise DomainError("单笔发货附件总容量不能超过100 MB", code="ATTACHMENT_TOTAL_TOO_LARGE")

    created_paths = []
    created_rows = []
    try:
        with transaction.atomic():
            locked = Shipment.objects.select_for_update().get(pk=shipment_no)
            _shipment_attachment_write_allowed(locked)
            stored_count = ShipmentAttachment.objects.filter(
                shipment=locked,
                deleted_at__isnull=True,
            ).count()
            locked_legacy_count = len(locked.attachments) if isinstance(locked.attachments, list) else 0
            if stored_count + locked_legacy_count + len(normalized) > SHIPMENT_ATTACHMENT_MAX_FILES:
                raise DomainError("单笔发货最多保留30个附件", code="ATTACHMENT_LIMIT_EXCEEDED")
            stored_size = ShipmentAttachment.objects.filter(
                shipment=locked,
                deleted_at__isnull=True,
            ).aggregate(total=Sum("size"))["total"] or 0
            if stored_size + incoming_size > SHIPMENT_ATTACHMENT_MAX_TOTAL_SIZE:
                raise DomainError("单笔发货附件总容量不能超过100 MB", code="ATTACHMENT_TOTAL_TOO_LARGE")
            for upload, filename, extension, size in normalized:
                stored_name = f"{uuid.uuid4().hex}{extension}"
                disk_path = _shipment_attachment_root() / stored_name
                digest = hashlib.sha256()
                with disk_path.open("xb") as destination:
                    for chunk in upload.chunks():
                        digest.update(chunk)
                        destination.write(chunk)
                created_paths.append(disk_path)
                created_rows.append(ShipmentAttachment.objects.create(
                    shipment=locked,
                    name=filename[:255],
                    stored_name=stored_name,
                    content_type=str(getattr(upload, "content_type", "") or "")[:128],
                    size=size,
                    sha256=digest.hexdigest(),
                    uploaded_by_id=actor(request)["actor_id"],
                    uploaded_by=actor(request)["actor_name"],
                ))
    except DomainError:
        for disk_path in created_paths:
            disk_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        for disk_path in created_paths:
            disk_path.unlink(missing_ok=True)
        raise DomainError(
            "发货附件上传失败",
            code="ATTACHMENT_UPLOAD_FAILED",
            status=500,
        ) from exc
    all_rows = ShipmentAttachment.objects.filter(shipment_id=shipment_no, deleted_at__isnull=True)
    return JsonResponse({
        "ok": True,
        "created": True,
        "items": [serialize_shipment_attachment(item) for item in created_rows],
        "attachments": [serialize_shipment_attachment(item) for item in all_rows],
    }, status=201)


@api_endpoint(["GET", "DELETE"])
def shipment_attachment_detail(request, shipment_no, attachment_id):
    require_business_roles(request, "sales", "handler", "manager")
    shipment = _queryset(request).get(pk=shipment_no)
    attachment = ShipmentAttachment.objects.get(
        pk=attachment_id,
        shipment=shipment,
        deleted_at__isnull=True,
    )
    if request.method == "DELETE":
        require_business_roles(request, "handler", "manager")
        _shipment_attachment_write_allowed(shipment)
        attachment.deleted_at = timezone.now()
        attachment.deleted_by = actor(request)["actor_name"] or actor(request)["actor_id"]
        attachment.save(update_fields=["deleted_at", "deleted_by"])
        return JsonResponse({"ok": True, "deleted": True, "id": str(attachment.id)})
    disk_path = (_shipment_attachment_root() / attachment.stored_name).resolve()
    if disk_path.parent != _shipment_attachment_root() or not disk_path.is_file():
        raise DomainError("发货附件不存在", code="ATTACHMENT_NOT_FOUND", status=404)
    return FileResponse(
        disk_path.open("rb"),
        as_attachment=True,
        filename=attachment.name,
        content_type=attachment.content_type or "application/octet-stream",
    )


@api_endpoint(["POST"])
def shipment_arrival(request, shipment_no):
    require_business_roles(request, "handler", "manager")
    _queryset(request).get(pk=shipment_no)
    confirm_arrival(shipment_no, body(request), **actor(request))
    return JsonResponse({"ok": True, "item": serialize_shipment(_queryset(request).get(pk=shipment_no))})


@api_endpoint(["POST"])
def shipment_close(request, shipment_no):
    require_business_roles(request, "handler", "manager")
    _queryset(request).get(pk=shipment_no)
    close_shipment(shipment_no, **actor(request))
    return JsonResponse({"ok": True, "item": serialize_shipment(_queryset(request).get(pk=shipment_no))})
