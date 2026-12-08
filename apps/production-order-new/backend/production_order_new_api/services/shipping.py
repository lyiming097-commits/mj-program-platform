from decimal import Decimal

from django.db import models, transaction
from django.utils import timezone

from ..models import Expense, ExpenseAllocation, OrderProduct, ProductionOrder, Shipment, ShipmentItem, ShipmentRevision, StageExecutionBatch, WorkflowRecord
from . import DomainError
from .codes import next_code
from .crm_customers import assert_customer_match, model_customer_identity, normalize_customer_identity
from .orders import as_decimal, parse_date, parse_datetime, sync_order_stage, validate_active_employee
from .settings import setting_value, validate_setting_option


def _validate_item_rows(rows, label, code):
    """Reject malformed JSON rows before any row field is accessed."""
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise DomainError(f"{label}第{index + 1}项必须是对象", code=code)


def _require_payload(payload, label="发货请求"):
    if not isinstance(payload, dict):
        raise DomainError(f"{label}必须是对象", code="INVALID_SHIPMENT_PAYLOAD")
    return payload


def _resolve_attribution(payload, *, current_no="", current_name=""):
    """Resolve the optional order attribution carried by a non-order shipment.

    The shipment remains a separate logistics record, but keeping the selected
    order number/name makes the prototype's attribution workflow durable.  The
    actual customer identity is still CRM-backed and is checked by the caller.
    """
    raw = payload.get("orderAttribution")
    if raw is None:
        # Older clients did not send the toggle but did send a selected order;
        # infer the intended binding instead of silently discarding it.
        enabled = bool(current_no or str(payload.get("boundOrderNo") or "").strip())
    else:
        normalized = str(raw).strip().lower()
        enabled = normalized in {"yes", "true", "1", "y", "是", "绑定订单"}
        if normalized not in {"yes", "true", "1", "y", "是", "绑定订单", "no", "false", "0", "n", "否", "不绑定订单", ""}:
            raise DomainError("订单归属选项无效", code="INVALID_ORDER_ATTRIBUTION")
    if not enabled:
        return "", "", None
    order_no = str(payload.get("boundOrderNo", current_no) or "").strip()
    if not order_no:
        raise DomainError("选择绑定订单后必须选择归属订单", code="ATTRIBUTION_ORDER_REQUIRED")
    order = ProductionOrder.objects.filter(order_no=order_no, deleted_at__isnull=True).first()
    if not order:
        raise DomainError("归属订单不存在或已移入回收站", code="ATTRIBUTION_ORDER_NOT_FOUND", status=404)
    order_name = str(payload.get("boundOrderName", current_name) or "").strip()
    if not order_name:
        order_name = str(order.title or order.customer or order.order_no).strip()
    return order_no, order_name, order


def _optional_date(payload, key, label, fallback=None):
    if key not in payload:
        return fallback
    value = payload.get(key)
    return parse_date(value, label) if value else None


def _warehouse_available_quantity(product):
    """Return the quantity documented as入库 for a product.

    New execution records are authoritative.  ``None`` is returned for legacy
    rows that predate warehouse batches so existing migrated orders remain
    shippable; modern rows are quantity-gated here as well as in the order
    transition endpoint.
    """
    base = StageExecutionBatch.objects.filter(
        product=product,
        step_id="warehouse",
        action="warehouse_entry",
    ).exclude(status__in=["failed", "returned"])
    if not base.exists():
        return None
    if product.split_mode == "split":
        total = Decimal("0")
        split_ids = list(product.split_items.values_list("id", flat=True))
        for split_id in split_ids:
            latest = base.filter(split_item_id=split_id).order_by("-sequence", "-id").first()
            if latest:
                total += latest.cumulative_quantity
        # A malformed/legacy split row may still have a parent-level batch;
        # include it rather than silently reporting zero available stock.
        parent_latest = base.filter(split_item__isnull=True).order_by("-sequence", "-id").first()
        if parent_latest:
            total = max(total, parent_latest.cumulative_quantity)
        return total
    latest = base.filter(split_item__isnull=True).order_by("-sequence", "-id").first()
    return latest.cumulative_quantity if latest else Decimal("0")


def _sync_freight_expense(shipment, actor_id="", actor_name=""):
    expense_no = f"FREIGHT-{shipment.shipment_no}"[:64]
    existing = Expense.objects.filter(expense_no=expense_no).first()
    if shipment.fee_owner not in {"我方承担", "供方承担"} or shipment.freight_amount is None:
        if existing:
            if existing.allocations.exists():
                raise DomainError(
                    "运费已分摊，不能取消我方承担或清空运费",
                    code="FREIGHT_EXPENSE_ALLOCATED",
                    status=409,
                )
            existing.delete()
        return None
    if existing and existing.allocations.exists() and existing.amount != shipment.freight_amount:
        raise DomainError(
            "运费已分摊，不能修改运费金额",
            code="FREIGHT_EXPENSE_ALLOCATED",
            status=409,
        )
    expense, created = Expense.objects.update_or_create(
        expense_no=expense_no,
        defaults={
            "category": "运输费用",
            "subject": "物流运费",
            "customer": shipment.customer,
            "crm_customer_id": shipment.crm_customer_id,
            "crm_customer_snapshot": shipment.crm_customer_snapshot,
            "sales": shipment.order.sales if shipment.order else "",
            "amount": shipment.freight_amount,
            "incurred_at": shipment.shipped_at or timezone.now(),
            "note": f"发货批次 {shipment.shipment_no} 自动同步运费",
            "attachments": shipment.attachments,
            "created_by_id": actor_id,
            "created_by": actor_name or actor_id,
        },
    )
    # Keep a generated freight expense aligned with a shipment snapshot when
    # an existing unallocated record is revisited.
    if (
        expense.customer != shipment.customer
        or expense.crm_customer_id != shipment.crm_customer_id
        or expense.crm_customer_snapshot != shipment.crm_customer_snapshot
    ):
        expense.customer = shipment.customer
        expense.crm_customer_id = shipment.crm_customer_id
        expense.crm_customer_snapshot = shipment.crm_customer_snapshot
        expense.save(update_fields=["customer", "crm_customer_id", "crm_customer_snapshot"])
    if shipment.order:
        allocation, _ = ExpenseAllocation.objects.update_or_create(
            expense=expense,
            order=shipment.order,
            product=None,
            defaults={"amount": shipment.freight_amount, "allocated_by": actor_name or actor_id},
        )
        expense.allocated_amount = allocation.amount
        expense.status = "allocated"
        expense.save(update_fields=["allocated_amount", "status"])
    elif created:
        expense.status = "pending"
        expense.save(update_fields=["status"])
    return expense


def _shipment_edit_snapshot(shipment):
    return {
        "customer": shipment.customer,
        "crmCustomerId": shipment.crm_customer_id,
        "crmCustomerSnapshot": shipment.crm_customer_snapshot,
        "ownerId": shipment.owner_id,
        "owner": shipment.owner,
        "contact": shipment.contact,
        "phone": shipment.phone,
        "shippingAddress": shipment.shipping_address,
        "registerDate": shipment.register_date.isoformat() if shipment.register_date else "",
        "orderAttribution": "yes" if shipment.attribution_order_no else "no",
        "boundOrderNo": shipment.attribution_order_no,
        "boundOrderName": shipment.attribution_order_name,
        "logisticsMode": shipment.logistics_mode,
        "carrier": shipment.carrier,
        "trackingNo": shipment.tracking_no,
        "feeOwner": shipment.fee_owner,
        "freightAmount": None if shipment.freight_amount is None else float(shipment.freight_amount),
        "shippedAt": shipment.shipped_at.isoformat() if shipment.shipped_at else "",
        "signedAt": shipment.signed_at.isoformat() if shipment.signed_at else "",
        "signer": shipment.signer,
        "signRecord": shipment.sign_record,
        "note": shipment.note,
        "attachments": shipment.attachments,
        "items": [{
            "id": item.id,
            "productName": item.product_name,
            "contentMode": item.content_mode,
            "contentSource": item.content_source,
            "contentCode": item.content_code,
            "specification": item.specification,
            "quantity": float(item.quantity),
            "unit": item.unit,
            "note": item.note,
        } for item in shipment.items.all()],
    }


def _assert_shipment_revision(shipment, payload):
    submitted = str(payload.get("updatedAt") or "").strip()
    if not submitted:
        return
    submitted_at = parse_datetime(submitted, "发货记录更新时间")
    if submitted_at != shipment.updated_at:
        raise DomainError(
            "发货记录已被其他用户更新，请刷新后重试",
            code="SHIPMENT_VERSION_CONFLICT",
            status=409,
        )


def _normalize_shipment_update_payload(payload):
    normalized = dict(payload)
    for alias, canonical in (
        ("customerName", "customer"),
        ("deliveryAddress", "shippingAddress"),
        ("logisticsCompany", "carrier"),
        ("shipmentDate", "shippedAt"),
    ):
        if alias in normalized and canonical not in normalized:
            normalized[canonical] = normalized[alias]
    return normalized


def _assert_shipment_editable(shipment):
    if shipment.status == "void":
        raise DomainError("已作废发货记录不能修改", code="SHIPMENT_VOID", status=409)
    if (
        shipment.status not in {"draft", "in_transit"}
        or shipment.items.filter(delivered_quantity__gt=0).exists()
    ):
        raise DomainError(
            "已签收或已关闭发货记录不能修改",
            code="SHIPMENT_NOT_EDITABLE",
            status=409,
        )


def _shipment_text(payload, keys, fallback, label, maximum, *, required=False):
    key = next((candidate for candidate in keys if candidate in payload), "")
    value = str(payload.get(key) if key else fallback or "").strip()
    if required and not value:
        raise DomainError(f"{label}不能为空", code="SHIPMENT_FIELDS_REQUIRED")
    if len(value) > maximum:
        raise DomainError(f"{label}不能超过{maximum}个字符", code="SHIPMENT_FIELD_TOO_LONG")
    return value


def _shipment_common_values(shipment, payload):
    address = _shipment_text(
        payload,
        ("shippingAddress", "deliveryAddress"),
        shipment.shipping_address,
        "收货地址",
        500,
        required=True,
    )
    logistics_mode = validate_setting_option(
        "logistics_modes",
        payload.get("logisticsMode", shipment.logistics_mode),
        "物流方式",
        previous=shipment.logistics_mode,
        code="INVALID_LOGISTICS_MODE",
    )
    fee_owner = validate_setting_option(
        "shipping_fee_owners",
        payload.get("feeOwner", shipment.fee_owner),
        "运费承担方式",
        previous=shipment.fee_owner,
        code="INVALID_FEE_OWNER",
    )
    requirement_values = {}
    for field, key, setting_key, label in (
        ("unload_requirement", "unloadRequirement", "unload_requirements", "卸货要求"),
        ("upstairs_requirement", "upstairsRequirement", "upstairs_requirements", "上楼要求"),
        ("installation_requirement", "installationRequirement", "installation_requirements", "安装要求"),
    ):
        previous = getattr(shipment, field)
        requirement_values[field] = validate_setting_option(
            setting_key,
            payload.get(key, previous),
            label,
            previous=previous,
            code="INVALID_SHIPPING_REQUIREMENT",
        )
    freight_value = payload.get("freightAmount", shipment.freight_amount)
    shipped_value = (
        payload.get("shippedAt")
        if "shippedAt" in payload
        else payload.get("shipmentDate") if "shipmentDate" in payload else None
    )
    shipped_at = (
        parse_datetime(shipped_value, "发货日期")
        if shipped_value not in {None, ""}
        else shipment.shipped_at
    )
    if shipped_at is None:
        raise DomainError("发货日期不能为空", code="SHIPMENT_FIELDS_REQUIRED")
    legacy_attachments = shipment.attachments if isinstance(shipment.attachments, list) else []
    if "attachments" in payload:
        submitted_attachments = payload.get("attachments")
        if not isinstance(submitted_attachments, list):
            raise DomainError("发货附件格式错误", code="INVALID_ATTACHMENTS")
        # Stored attachments have their own table and endpoints. Only keep the
        # legacy string/link values supplied by older clients in this JSON field.
        legacy_attachments = [
            str(value).strip()
            for value in submitted_attachments
            if not isinstance(value, dict) and str(value).strip()
        ]
    return {
        "shipping_address": address,
        "logistics_mode": logistics_mode,
        "carrier": _shipment_text(
            payload,
            ("carrier", "logisticsCompany"),
            shipment.carrier,
            "物流公司",
            128,
        ),
        "tracking_no": _shipment_text(
            payload,
            ("trackingNo",),
            shipment.tracking_no,
            "物流单号",
            128,
        ),
        "fee_owner": fee_owner,
        "freight_amount": None if freight_value in {None, ""} else as_decimal(freight_value, "运费"),
        "shipped_at": shipped_at,
        "contact": _shipment_text(payload, ("contact", "receiver"), shipment.contact, "收货人", 128),
        "phone": _shipment_text(payload, ("phone",), shipment.phone, "联系电话", 64),
        "note": _shipment_text(payload, ("note",), shipment.note, "发货说明", 5000),
        "attachments": legacy_attachments,
        **requirement_values,
    }


def _apply_shipment_common_values(shipment, values):
    for field, value in values.items():
        setattr(shipment, field, value)


def _active_other_shipped_quantities(shipment, product_ids):
    rows = ShipmentItem.objects.filter(
        product_id__in=product_ids,
    ).exclude(
        shipment=shipment,
    ).exclude(
        shipment__status="void",
    ).values("product_id").annotate(total=models.Sum("quantity"))
    return {str(row["product_id"]): Decimal(row["total"] or 0) for row in rows}


def _refresh_product_shipping_projection(product, shipped_quantity):
    product.shipped_quantity = max(Decimal("0"), shipped_quantity)
    delivered = Decimal(product.delivered_quantity or 0)
    if delivered >= product.quantity:
        product.current_step = "delivered"
        product.step_index = 6
        product.logistics_status = "已全部签收"
    elif delivered > 0:
        product.current_step = "shipped"
        product.step_index = 5
        product.logistics_status = "部分签收"
    elif product.shipped_quantity >= product.quantity:
        product.current_step = "shipped"
        product.step_index = 5
        product.logistics_status = "已全部出库，运输中"
    elif product.shipped_quantity > 0:
        product.current_step = "shipped"
        product.step_index = 5
        product.logistics_status = "部分发货"
    else:
        product.current_step = "warehouse"
        product.step_index = 4
        product.logistics_status = "已入库，待发货"
    product.save(update_fields=[
        "shipped_quantity",
        "current_step",
        "step_index",
        "logistics_status",
        "updated_at",
    ])


def _replace_order_shipment_items(shipment, rows):
    if not isinstance(rows, list) or not rows:
        raise DomainError("发货明细不能为空", code="SHIPMENT_ITEMS_REQUIRED")
    if len(rows) > 100:
        raise DomainError("单次发货最多选择100项产品", code="SHIPMENT_ITEM_LIMIT")
    _validate_item_rows(rows, "发货明细", "INVALID_SHIPMENT_ITEM")
    order = shipment.order
    existing_items = list(shipment.items.select_related("product"))
    existing_product_ids = {
        str(item.product_id or item.content_code or "").strip()
        for item in existing_items
        if str(item.product_id or item.content_code or "").strip()
    }
    requested_product_ids = []
    seen = set()
    for row in rows:
        product_no = str(row.get("productNo") or row.get("productLineId") or "").strip()
        if not product_no:
            raise DomainError("发货产品不能为空", code="INVALID_SHIPMENT_PRODUCT")
        if product_no in seen:
            raise DomainError("同一订单产品不能重复发货", code="DUPLICATE_SHIPMENT_PRODUCT")
        seen.add(product_no)
        requested_product_ids.append(product_no)
    impacted_ids = existing_product_ids | set(requested_product_ids)
    products = {
        product.product_no: product
        for product in OrderProduct.objects.select_for_update().filter(
            order=order,
            product_no__in=impacted_ids,
        )
    }
    if set(requested_product_ids) - set(products):
        raise DomainError("发货产品不属于当前订单", code="INVALID_SHIPMENT_PRODUCT")
    other_quantities = _active_other_shipped_quantities(shipment, impacted_ids)
    requested_quantities = {}
    normalized_rows = []
    for row, product_no in zip(rows, requested_product_ids):
        product = products[product_no]
        quantity = as_decimal(row.get("quantity", row.get("shippedQuantity")), "发货数量", minimum=Decimal("0.001"))
        other_quantity = other_quantities.get(product_no, Decimal("0"))
        remaining = max(Decimal("0"), product.quantity - other_quantity)
        if quantity > remaining:
            raise DomainError(
                f"{product.name}本次发货数量超过待发数量{remaining:g}",
                code="SHIPMENT_QUANTITY_EXCEEDED",
            )
        warehouse_available = _warehouse_available_quantity(product)
        if warehouse_available is not None and other_quantity + quantity > warehouse_available:
            raise DomainError(
                f"{product.name}发货数量超过已入库数量",
                code="SHIPMENT_WAREHOUSE_QUANTITY_EXCEEDED",
                status=409,
            )
        requested_quantities[product_no] = quantity
        normalized_rows.append({
            "product": product,
            "product_name": product.name,
            "content_mode": "",
            "content_source": "订单产品",
            "content_code": product.product_no,
            "specification": product.specification,
            "quantity": quantity,
            "unit": product.unit,
            "note": str(row.get("note") or "").strip(),
        })
    shipment.items.all().delete()
    ShipmentItem.objects.bulk_create([
        ShipmentItem(shipment=shipment, **values) for values in normalized_rows
    ])
    # The shipment is prefetched by the edit path. Drop the stale relation so
    # revision/workflow snapshots capture the replacement rows.
    shipment._prefetched_objects_cache.pop("items", None)
    for product_no in impacted_ids:
        product = products.get(product_no)
        if product is None:
            continue
        _refresh_product_shipping_projection(
            product,
            other_quantities.get(product_no, Decimal("0"))
            + requested_quantities.get(product_no, Decimal("0")),
        )


@transaction.atomic
def update_shipment(shipment_no, payload, *, actor_id="", actor_name=""):
    _require_payload(payload, "发货编辑请求")
    payload = _normalize_shipment_update_payload(payload)
    shipment = Shipment.objects.select_for_update(of=("self",)).select_related("order").prefetch_related(
        "items__product",
    ).get(shipment_no=shipment_no)
    _assert_shipment_revision(shipment, payload)
    _assert_shipment_editable(shipment)
    if shipment.kind == "non_order":
        return update_non_order_shipment(
            shipment_no,
            payload,
            actor_id=actor_id,
            actor_name=actor_name,
        )
    submitted_order = str(payload.get("orderNo") or payload.get("contractId") or shipment.order_id or "").strip()
    if submitted_order != str(shipment.order_id or ""):
        raise DomainError("已保存的发货记录不能更换订单", code="SHIPMENT_ORDER_IMMUTABLE")
    before_state = _shipment_edit_snapshot(shipment)
    values = _shipment_common_values(shipment, payload)
    item_rows = payload.get("items")
    if item_rows is None:
        item_rows = [
            {"productNo": item.product_id or item.content_code, "quantity": item.quantity, "note": item.note}
            for item in shipment.items.all()
        ]
    _replace_order_shipment_items(shipment, item_rows)
    _apply_shipment_common_values(shipment, values)
    shipment.save()
    _sync_freight_expense(shipment, actor_id, actor_name)
    ShipmentRevision.objects.create(
        shipment=shipment,
        actor_id=actor_id,
        actor_name=actor_name,
        before_state=before_state,
        after_state=_shipment_edit_snapshot(shipment),
    )
    order = shipment.order
    if order:
        order.logistics_status = "已有产品发货"
        order.updated_by = actor_name or actor_id
        order.save(update_fields=["logistics_status", "updated_by", "updated_at"])
        sync_order_stage(order)
        WorkflowRecord.objects.create(
            order=order,
            step_id="shipping",
            action="edit_shipment",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"编辑发货批次 {shipment.shipment_no}",
            before_state=before_state,
            after_state=_shipment_edit_snapshot(shipment),
        )
    return shipment


@transaction.atomic
def void_shipment(shipment_no, *, actor_id="", actor_name=""):
    shipment = Shipment.objects.select_for_update(of=("self",)).select_related("order").prefetch_related(
        "items__product",
    ).get(shipment_no=shipment_no)
    if shipment.status == "void":
        raise DomainError("发货记录已作废", code="SHIPMENT_ALREADY_VOID", status=409)
    if shipment.status == "closed" or shipment.items.filter(delivered_quantity__gt=0).exists():
        raise DomainError("已有签收记录的发货批次不能作废", code="SHIPMENT_VOID_BLOCKED", status=409)
    before_state = _shipment_edit_snapshot(shipment)
    order = shipment.order
    if order:
        product_ids = {
            str(item.product_id or item.content_code or "").strip()
            for item in shipment.items.all()
            if str(item.product_id or item.content_code or "").strip()
        }
        products = {
            product.product_no: product
            for product in OrderProduct.objects.select_for_update().filter(order=order, product_no__in=product_ids)
        }
        other_quantities = _active_other_shipped_quantities(shipment, product_ids)
        for product_no, product in products.items():
            _refresh_product_shipping_projection(
                product,
                other_quantities.get(product_no, Decimal("0")),
            )
    Expense.objects.filter(expense_no=f"FREIGHT-{shipment.shipment_no}"[:64]).delete()
    shipment.status = "void"
    shipment.save(update_fields=["status", "updated_at"])
    ShipmentRevision.objects.create(
        shipment=shipment,
        actor_id=actor_id,
        actor_name=actor_name,
        before_state=before_state,
        after_state={**_shipment_edit_snapshot(shipment), "status": "void"},
    )
    if order:
        has_active_shipments = order.shipments.exclude(status="void").exclude(pk=shipment.pk).exists()
        order.logistics_status = "已有产品发货" if has_active_shipments else "待发货"
        order.updated_by = actor_name or actor_id
        order.save(update_fields=["logistics_status", "updated_by", "updated_at"])
        sync_order_stage(order)
        WorkflowRecord.objects.create(
            order=order,
            step_id="shipping",
            action="void_shipment",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"作废发货批次 {shipment.shipment_no}",
            before_state=before_state,
            after_state={"shipmentNo": shipment.shipment_no, "status": "void"},
        )
    return shipment


@transaction.atomic
def update_non_order_shipment(shipment_no, payload, *, actor_id="", actor_name=""):
    _require_payload(payload, "发货编辑请求")
    payload = _normalize_shipment_update_payload(payload)
    shipment = Shipment.objects.select_for_update().get(shipment_no=shipment_no)
    if shipment.kind != "non_order":
        raise DomainError("只有非订单发货记录可以通过此入口编辑", code="NON_ORDER_SHIPMENT_REQUIRED", status=409)
    _assert_shipment_revision(shipment, payload)
    _assert_shipment_editable(shipment)
    before_state = _shipment_edit_snapshot(shipment)
    customer_fields = {"customer", "customerName", "crmCustomerId", "crmCustomerSnapshot", "crmCustomer"}
    touches_customer = bool(customer_fields.intersection(payload))
    explicit_customer_reference = bool(
        str(payload.get("crmCustomerId") or "").strip()
        or (
            isinstance(payload.get("crmCustomerSnapshot"), dict)
            and str(
                payload["crmCustomerSnapshot"].get("id")
                or payload["crmCustomerSnapshot"].get("customerId")
                or ""
            ).strip()
        )
        or (
            isinstance(payload.get("crmCustomer"), dict)
            and str(
                payload["crmCustomer"].get("id")
                or payload["crmCustomer"].get("customerId")
                or ""
            ).strip()
        )
    )
    stored_snapshot = shipment.crm_customer_snapshot if isinstance(shipment.crm_customer_snapshot, dict) else {}
    stored_crm_id = str(shipment.crm_customer_id or "").strip() or str(
        stored_snapshot.get("id") or stored_snapshot.get("customerId") or ""
    ).strip()
    customer = str(payload.get("customer", shipment.customer) or "").strip()
    crm_customer_id, crm_customer_snapshot, crm_customer_name = normalize_customer_identity(
        payload,
        # Omitting a reference on an edit means "keep this shipment's CRM
        # identity". A supplied reference is still checked below and cannot
        # switch the shipment to another customer without an explicit match.
        fallback_id=stored_crm_id,
        fallback_snapshot=stored_snapshot,
        fallback_name=shipment.customer,
        required=False,
    )
    if touches_customer and stored_crm_id and explicit_customer_reference:
        assert_customer_match(
            crm_customer_id,
            crm_customer_snapshot,
            shipment.crm_customer_id,
            shipment.crm_customer_snapshot,
            message="已绑定发货客户不能切换CRM客户",
        )
    if crm_customer_name and explicit_customer_reference:
        customer = crm_customer_name
    elif not explicit_customer_reference and "customer" in payload:
        # Keep the existing CRM id/snapshot while allowing an operator to
        # correct the denormalized display label in a logistics edit. This is
        # not a new customer reference and does not change identity.
        customer = str(payload.get("customer") or payload.get("customerName") or "").strip()
    address = str(payload.get("shippingAddress", shipment.shipping_address) or "").strip()
    if not customer or not address:
        raise DomainError("客户和收货地址不能为空", code="SHIPMENT_FIELDS_REQUIRED")
    owner_id = str(payload.get("ownerId", shipment.owner_id) or "").strip()
    owner = str(payload.get("owner", shipment.owner) or "").strip()
    if owner_id:
        owner_id, owner = validate_active_employee(owner_id, owner, "非订单发货经办人")
    if not owner_id:
        raise DomainError("非订单发货必须选择经办人", code="NON_ORDER_SHIPMENT_OWNER_REQUIRED")
    logistics_mode = validate_setting_option(
        "logistics_modes", payload.get("logisticsMode", shipment.logistics_mode), "物流方式",
        previous=shipment.logistics_mode, code="INVALID_LOGISTICS_MODE",
    )
    fee_owner = validate_setting_option(
        "shipping_fee_owners", payload.get("feeOwner", shipment.fee_owner), "运费承担方式",
        previous=shipment.fee_owner, code="INVALID_FEE_OWNER",
    )
    freight_value = payload.get("freightAmount", shipment.freight_amount)
    freight_amount = None if freight_value in {None, ""} else as_decimal(freight_value, "运费")
    if shipment.status == "closed" and fee_owner in {"我方承担", "供方承担"} and freight_amount is None:
        raise DomainError("已关闭物流单不能清空我方承担运费", code="FREIGHT_REQUIRED", status=409)
    shipped_at = parse_datetime(payload.get("shippedAt"), "发货日期") if payload.get("shippedAt") else shipment.shipped_at
    register_date = _optional_date(
        payload,
        "registerDate",
        "登记日期",
        shipment.register_date or (shipped_at.date() if shipped_at else None),
    )
    attribution_order_no, attribution_order_name, attribution_order = _resolve_attribution(
        payload,
        current_no=shipment.attribution_order_no,
        current_name=shipment.attribution_order_name,
    )
    if attribution_order:
        order_crm_id, order_crm_snapshot, _ = model_customer_identity(attribution_order)
        if touches_customer and order_crm_id and not crm_customer_id:
            raise DomainError(
                "有归属CRM订单的发货记录必须绑定CRM客户",
                code="CRM_CUSTOMER_REQUIRED",
            )
        assert_customer_match(
            crm_customer_id,
            crm_customer_snapshot,
            order_crm_id,
            order_crm_snapshot,
            message="发货客户与归属订单CRM客户不一致",
        )
    signed_at = _optional_date(payload, "signedAt", "签收日期", shipment.signed_at)
    signer = str(payload.get("signer", shipment.signer) or "").strip()
    sign_record = str(payload.get("signRecord", shipment.sign_record) or "").strip()
    attachments = payload.get("attachments", shipment.attachments)
    if not isinstance(attachments, list):
        raise DomainError("发货附件格式错误", code="INVALID_ATTACHMENTS")

    shipment.customer = customer
    shipment.crm_customer_id = crm_customer_id
    shipment.crm_customer_snapshot = crm_customer_snapshot
    shipment.owner_id = owner_id
    shipment.owner = owner
    shipment.contact = str(payload.get("contact", payload.get("receiver", shipment.contact)) or "").strip()
    shipment.phone = str(payload.get("phone", shipment.phone) or "").strip()
    shipment.shipping_address = address
    shipment.register_date = register_date
    shipment.attribution_order_no = attribution_order_no
    shipment.attribution_order_name = attribution_order_name
    shipment.logistics_mode = logistics_mode
    shipment.carrier = str(payload.get("carrier", shipment.carrier) or "").strip()
    shipment.tracking_no = str(payload.get("trackingNo", shipment.tracking_no) or "").strip()
    shipment.fee_owner = fee_owner
    shipment.freight_amount = freight_amount
    shipment.shipped_at = shipped_at
    shipment.signed_at = signed_at
    shipment.signer = signer
    shipment.sign_record = sign_record
    shipment.note = str(payload.get("note", shipment.note) or "").strip()
    shipment.attachments = [str(item).strip() for item in attachments if str(item).strip()]
    if "contentMode" in payload:
        content_modes = setting_value("non_order_shipment_content_modes", [])
        content_mode = validate_setting_option(
            "non_order_shipment_content_modes",
            payload.get("contentMode") or (content_modes[0] if content_modes else ""),
            "非订单发货内容类型",
            previous=shipment.items.first().content_mode if shipment.items.exists() else "",
            code="INVALID_NON_ORDER_CONTENT_MODE",
        )
        for item in shipment.items.all():
            item.content_mode = content_mode
            item.save(update_fields=["content_mode"])
    item_payload = payload.get("items")
    if item_payload is not None:
        if not isinstance(item_payload, list):
            raise DomainError("发货明细必须是数组", code="INVALID_SHIPMENT_ITEM")
        _validate_item_rows(item_payload, "发货明细", "INVALID_SHIPMENT_ITEM")
        existing_items = {item.id: item for item in shipment.items.all()}
        for row in item_payload:
            item_id = row.get("id")
            if not str(item_id or "").isdigit() or int(item_id) not in existing_items:
                raise DomainError("发货明细不存在", code="INVALID_SHIPMENT_ITEM")
            item = existing_items[int(item_id)]
            for field, key in (("product_name", "productName"), ("content_source", "source"), ("content_code", "productNo"), ("specification", "specification"), ("note", "note")):
                if key in row:
                    setattr(item, field, str(row.get(key) or "").strip())
            if "contentMode" in row:
                item.content_mode = str(row.get("contentMode") or item.content_mode).strip()
            item.save(update_fields=["product_name", "content_source", "content_code", "specification", "content_mode", "note"])
    shipment.save()
    _sync_freight_expense(shipment, actor_id, actor_name)
    ShipmentRevision.objects.create(
        shipment=shipment,
        actor_id=actor_id,
        actor_name=actor_name,
        before_state=before_state,
        after_state=_shipment_edit_snapshot(shipment),
    )
    return shipment


@transaction.atomic
def create_shipment(payload, *, actor_id="", actor_name=""):
    _require_payload(payload)
    kind = str(payload.get("kind") or "order")
    order = None
    if kind == "order":
        order_no = str(payload.get("orderNo") or payload.get("contractId") or "").strip()
        if not order_no:
            raise DomainError("订单发货必须选择订单", code="ORDER_REQUIRED")
        order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    elif kind != "non_order":
        raise DomainError("发货类型无效", code="INVALID_SHIPMENT_KIND")
    customer = str(payload.get("customer") or (order.customer if order else "")).strip()
    order_crm_id, order_crm_snapshot, order_crm_name = (
        model_customer_identity(order) if order else ("", {}, "")
    )
    crm_customer_id, crm_customer_snapshot, crm_customer_name = normalize_customer_identity(
        payload,
        fallback_id=order_crm_id,
        fallback_snapshot=order_crm_snapshot,
        fallback_name=order_crm_name or customer,
    )
    # HTTP creates enforce CRM selection in ``api.shipping``. Direct service
    # calls keep the narrow compatibility window for historical records that
    # are still at the contract stage; once an order has entered execution,
    # every new logistics fact needs its durable CRM identity. Defer the gate
    # until after row-shape validation so malformed requests still receive the
    # actionable item error first.
    unbound_external_requires_crm = bool(
        order
        and order.order_type != ProductionOrder.TYPE_INTERNAL
        and not order_crm_id
        and not (
            str(order.stage or "").strip().lower() == ProductionOrder.STAGE_CONTRACT
            and str(order.current_step or "").strip().lower() == ProductionOrder.STEP_CONTRACT
        )
    )
    if order and order.order_type != ProductionOrder.TYPE_INTERNAL and not order_crm_id and crm_customer_id:
        # Do not let a new shipment become the first record carrying a CRM
        # identity. Bind the source order first so all downstream facts share
        # one immutable customer reference.
        raise DomainError(
            "外部订单发货必须绑定订单的CRM客户",
            code="CRM_CUSTOMER_REQUIRED",
        )
    if order and order.order_type == ProductionOrder.TYPE_INTERNAL and crm_customer_id:
        raise DomainError(
            "内部订单不能绑定CRM客户",
            code="CRM_CUSTOMER_MISMATCH",
            status=409,
        )
    if order_crm_id:
        assert_customer_match(
            crm_customer_id,
            crm_customer_snapshot,
            order_crm_id,
            order_crm_snapshot,
            message="发货客户与订单CRM客户不一致",
        )
        if not crm_customer_id:
            crm_customer_id, crm_customer_snapshot = order_crm_id, order_crm_snapshot
    if crm_customer_name:
        # The CRM snapshot, when present, wins over a stale form value.
        customer = crm_customer_name
    attribution_order_no = ""
    attribution_order_name = ""
    attribution_order = None
    if kind == "non_order":
        attribution_order_no, attribution_order_name, attribution_order = _resolve_attribution(payload)
        if attribution_order:
            attribution_crm_id, attribution_crm_snapshot, _ = model_customer_identity(attribution_order)
            assert_customer_match(
                crm_customer_id,
                crm_customer_snapshot,
                attribution_crm_id,
                attribution_crm_snapshot,
                message="发货客户与归属订单CRM客户不一致",
            )
    owner_id = str(payload.get("ownerId") or "").strip()
    owner = str(payload.get("owner") or "").strip()
    if kind == "non_order":
        if owner_id:
            owner_id, owner = validate_active_employee(owner_id, owner, "非订单发货经办人")
        else:
            owner_id, owner = str(actor_id or "").strip(), str(actor_name or actor_id or "").strip()
        if not owner_id:
            raise DomainError("非订单发货必须选择经办人或使用有效登录身份", code="NON_ORDER_SHIPMENT_OWNER_REQUIRED")
    elif order:
        owner_id, owner = order.owner_id, order.owner
    address = str(payload.get("shippingAddress") or payload.get("deliveryAddress") or "").strip()
    if not customer or not address:
        raise DomainError("客户和收货地址不能为空", code="SHIPMENT_FIELDS_REQUIRED")
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        raise DomainError("发货明细不能为空", code="SHIPMENT_ITEMS_REQUIRED")
    if len(items) > 100:
        raise DomainError("单次发货最多选择100项产品", code="SHIPMENT_ITEM_LIMIT")
    _validate_item_rows(items, "发货明细", "INVALID_SHIPMENT_ITEM")
    if unbound_external_requires_crm:
        raise DomainError(
            "外部订单发货必须绑定订单的CRM客户",
            code="CRM_CUSTOMER_REQUIRED",
        )
    requirements = order.shipping_requirements if order and isinstance(order.shipping_requirements, dict) else {}
    logistics_mode = validate_setting_option(
        "logistics_modes",
        payload.get("logisticsMode") or requirements.get("logisticsUnit") or setting_value("logistics_modes", ["物流发货"])[0],
        "物流方式", code="INVALID_LOGISTICS_MODE",
    )
    fee_owner = validate_setting_option(
        "shipping_fee_owners", payload.get("feeOwner") or requirements.get("feeOwner") or "客户承担",
        "运费承担方式", code="INVALID_FEE_OWNER",
    )
    unload_requirement = str(payload.get("unloadRequirement") or requirements.get("unload") or "无需卸货")
    upstairs_requirement = str(payload.get("upstairsRequirement") or requirements.get("upstairs") or "无需上楼")
    installation_requirement = str(payload.get("installationRequirement") or requirements.get("installation") or "无需安装")
    for value, key, label in [
        (unload_requirement, "unload_requirements", "卸货要求"),
        (upstairs_requirement, "upstairs_requirements", "上楼要求"),
        (installation_requirement, "installation_requirements", "安装要求"),
    ]:
        validate_setting_option(key, value, label, code="INVALID_SHIPPING_REQUIREMENT")
    freight_amount = payload.get("freightAmount")
    if freight_amount in {None, ""} and requirements and not requirements.get("feeUnknown"):
        freight_amount = requirements.get("feeAmount")
    shipped_value = payload.get("shippedAt") or payload.get("shipmentDate")
    shipped_at = parse_datetime(shipped_value, "发货日期") if shipped_value else timezone.now()
    register_date = _optional_date(
        payload,
        "registerDate",
        "登记日期",
        shipped_at.date() if shipped_at else timezone.localdate(),
    )
    signed_at = _optional_date(payload, "signedAt", "签收日期")
    shipment = Shipment.objects.create(
        shipment_no=str(payload.get("shipmentNo") or next_code("SHIP", Shipment, "shipment_no")),
        kind=kind,
        order=order,
        customer=customer,
        crm_customer_id=crm_customer_id,
        crm_customer_snapshot=crm_customer_snapshot,
        owner_id=owner_id,
        owner=owner,
        contact=str(payload.get("contact") or payload.get("receiver") or ""),
        phone=str(payload.get("phone") or ""),
        shipping_address=address,
        register_date=register_date,
        attribution_order_no=attribution_order_no,
        attribution_order_name=attribution_order_name,
        logistics_mode=logistics_mode,
        carrier=str(payload.get("carrier") or payload.get("logisticsCompany") or ""),
        tracking_no=str(payload.get("trackingNo") or ""),
        status="in_transit",
        fee_owner=fee_owner,
        freight_amount=None if freight_amount in {None, ""} else as_decimal(freight_amount, "运费"),
        unload_requirement=unload_requirement,
        upstairs_requirement=upstairs_requirement,
        installation_requirement=installation_requirement,
        shipped_at=shipped_at,
        signed_at=signed_at,
        signer=str(payload.get("signer") or "").strip(),
        sign_record=str(payload.get("signRecord") or "").strip(),
        note=str(payload.get("note") or ""),
        attachments=payload.get("attachments") if isinstance(payload.get("attachments"), list) else [],
        created_by_id=actor_id,
        created_by=actor_name or actor_id,
    )
    seen_products = set()
    for item in items:
        product = None
        quantity = as_decimal(item.get("quantity"), "发货数量", minimum=Decimal("0.001"))
        if order:
            product_no = str(item.get("productNo") or item.get("productLineId") or "").strip()
            if product_no in seen_products:
                raise DomainError("同一订单产品不能重复发货", code="DUPLICATE_SHIPMENT_PRODUCT")
            seen_products.add(product_no)
            try:
                product = OrderProduct.objects.select_for_update().get(order=order, product_no=product_no)
            except OrderProduct.DoesNotExist as exc:
                raise DomainError("发货产品不属于当前订单", code="INVALID_SHIPMENT_PRODUCT") from exc
            if product.current_step not in {"warehouse", "shipped"}:
                raise DomainError(f"{product.name}尚未完成入库", code="PRODUCT_NOT_READY", status=409)
            remaining = product.quantity - product.shipped_quantity
            if quantity > remaining:
                raise DomainError(f"{product.name}发货数量超过未发数量", code="SHIPMENT_QUANTITY_EXCEEDED")
            warehouse_available = _warehouse_available_quantity(product)
            if warehouse_available is not None and product.shipped_quantity + quantity > warehouse_available:
                raise DomainError(
                    f"{product.name}发货数量超过已入库数量",
                    code="SHIPMENT_WAREHOUSE_QUANTITY_EXCEEDED",
                    status=409,
                )
            product.shipped_quantity += quantity
            product.current_step = "shipped"
            product.step_index = 5
            product.logistics_status = "部分发货" if product.shipped_quantity < product.quantity else "已全部出库，运输中"
            product.save()
        product_name = str(item.get("productName") or (product.name if product else "")).strip()
        if not product_name:
            raise DomainError("非订单发货内容名称不能为空", code="NON_ORDER_SHIPMENT_NAME_REQUIRED")
        unit = str(item.get("unit") or (product.unit if product else "件")).strip()
        if not unit:
            raise DomainError("发货明细计量单位不能为空", code="SHIPMENT_UNIT_REQUIRED")
        content_mode = ""
        if kind == "non_order":
            content_modes = setting_value("non_order_shipment_content_modes", [])
            content_mode = validate_setting_option(
                "non_order_shipment_content_modes",
                item.get("contentMode") or payload.get("contentMode") or (content_modes[0] if content_modes else ""),
                "非订单发货内容类型", code="INVALID_NON_ORDER_CONTENT_MODE",
            )
        content_source = str(item.get("source") or ("订单产品" if product else "手工输入")).strip()
        content_code = str(item.get("contentCode") or item.get("productNo") or (product.product_no if product else "")).strip()
        specification = str(item.get("specification") or (product.specification if product else "")).strip()
        ShipmentItem.objects.create(
            shipment=shipment,
            product=product,
            product_name=product_name,
            content_mode=content_mode,
            content_source=content_source,
            content_code=content_code,
            specification=specification,
            quantity=quantity,
            unit=unit,
            note=str(item.get("note") or ""),
        )
    _sync_freight_expense(shipment, actor_id, actor_name)
    if order:
        order.logistics_status = "已有产品发货"
        order.version += 1
        order.save()
        sync_order_stage(order)
        WorkflowRecord.objects.create(
            order=order,
            step_id="shipping",
            action="ship",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"生成发货批次 {shipment.shipment_no}",
            after_state={"shipmentNo": shipment.shipment_no, "status": shipment.status},
            attachments=shipment.attachments,
        )
    return shipment


@transaction.atomic
def confirm_arrival(shipment_no, payload, *, actor_id="", actor_name=""):
    _require_payload(payload, "签收请求")
    shipment = Shipment.objects.select_for_update(of=("self",)).select_related("order").prefetch_related("items__product").get(
        shipment_no=shipment_no,
    )
    if shipment.order and shipment.order.deleted_at:
        raise DomainError("关联订单已移入回收站，恢复后才能继续办理", code="ORDER_DELETED", status=409)
    if shipment.status not in {"in_transit", "signed"}:
        raise DomainError("当前物流单不能登记签收", code="SHIPMENT_NOT_IN_TRANSIT", status=409)
    received_items = payload.get("items")
    received_by_id = {}
    if "items" in payload:
        if not isinstance(received_items, list):
            raise DomainError("签收明细必须是数组", code="INVALID_ARRIVAL_ITEMS")
        _validate_item_rows(received_items, "签收明细", "INVALID_ARRIVAL_ITEM")
        received_by_id = {
            int(item["id"]): item
            for item in received_items
            if str(item.get("id") or "").isdigit()
        }
    allowed_package_statuses = setting_value("arrival_package_statuses", [])
    for item in shipment.items.all():
        submitted = received_by_id.get(item.id, {})
        delivered = as_decimal(submitted.get("deliveredQuantity", item.delivered_quantity), "签收数量")
        if delivered > item.quantity:
            raise DomainError("签收数量不能超过发货数量", code="DELIVERY_QUANTITY_EXCEEDED")
        if delivered < item.delivered_quantity:
            raise DomainError("签收数量不能小于已登记数量", code="DELIVERY_QUANTITY_REVERSED")
        package_status = str(submitted.get("packageStatus") or item.package_status or payload.get("arrivalPackageStatus") or "包装完整").strip()
        if package_status not in allowed_package_statuses:
            raise DomainError("到货包装状态不在当前设置选项中", code="INVALID_PACKAGE_STATUS")
        arrival_note = str(submitted.get("arrivalNote") or item.arrival_note or "").strip()
        delta = delivered - item.delivered_quantity
        item.delivered_quantity = delivered
        item.package_status = package_status
        item.arrival_note = arrival_note
        item.save(update_fields=["delivered_quantity", "package_status", "arrival_note"])
        if item.product and delta:
            product = OrderProduct.objects.select_for_update().get(pk=item.product_id)
            product.delivered_quantity += delta
            if product.delivered_quantity >= product.quantity:
                product.delivered_quantity = product.quantity
                product.current_step = "delivered"
                product.step_index = 6
                product.logistics_status = "已签收交付"
            else:
                product.logistics_status = "部分签收"
            product.save()
    all_received = all(item.delivered_quantity >= item.quantity for item in shipment.items.all())
    shipment.status = "signed" if all_received else "in_transit"
    shipment.received_at = timezone.now() if all_received else None
    received_by = str(payload.get("receivedBy") or actor_name or actor_id).strip()
    shipment.received_by = received_by
    if "signedAt" in payload:
        shipment.signed_at = _optional_date(payload, "signedAt", "签收日期", shipment.signed_at)
    elif all_received and not shipment.signed_at:
        shipment.signed_at = timezone.localdate()
    if "signer" in payload:
        shipment.signer = str(payload.get("signer") or "").strip()
    elif received_by:
        shipment.signer = received_by
    shipment.arrival_package_status = str(payload.get("arrivalPackageStatus") or "包装完整")
    if shipment.arrival_package_status not in allowed_package_statuses:
        raise DomainError("整体包装状态不在当前设置选项中", code="INVALID_PACKAGE_STATUS")
    shipment.arrival_note = str(payload.get("arrivalNote") or shipment.arrival_note or "")
    if "signRecord" in payload:
        shipment.sign_record = str(payload.get("signRecord") or "").strip()
    elif shipment.arrival_note:
        shipment.sign_record = shipment.arrival_note
    # A shipment may be signed in more than one pass.  Keep previously
    # recorded proof when a later partial-sign request omits the field (or
    # sends an empty list), and de-duplicate repeated uploads.  Signature
    # evidence is an audit trail and should never disappear on a retry.
    submitted_receipt_files = payload.get("receiptFiles")
    if isinstance(submitted_receipt_files, list):
        receipt_files = [
            str(item).strip()
            for item in submitted_receipt_files
            if str(item).strip()
        ]
        shipment.receipt_files = list(dict.fromkeys([
            *(
                str(item).strip()
                for item in (shipment.receipt_files or [])
                if str(item).strip()
            ),
            *receipt_files,
        ]))
    shipment.save()
    if shipment.order:
        sync_order_stage(shipment.order)
        WorkflowRecord.objects.create(
            order=shipment.order,
            step_id="shipping",
            action="receive",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"物流批次 {shipment.shipment_no} {'已全部签收' if all_received else '部分签收'}",
            after_state={"shipmentStatus": shipment.status, "packageStatus": shipment.arrival_package_status},
            attachments=shipment.receipt_files,
        )
    return shipment


@transaction.atomic
def close_shipment(shipment_no, *, actor_id="", actor_name=""):
    shipment = Shipment.objects.select_for_update(of=("self",)).select_related("order").get(shipment_no=shipment_no)
    if shipment.order and shipment.order.deleted_at:
        raise DomainError("关联订单已移入回收站，恢复后才能继续办理", code="ORDER_DELETED", status=409)
    if shipment.status != "signed":
        raise DomainError("登记签收后才能关闭物流单", code="SHIPMENT_NOT_SIGNED", status=409)
    if not shipment.receipt_files:
        raise DomainError("关闭物流单前必须上传签收凭证", code="RECEIPT_FILE_REQUIRED")
    if not shipment.attachments:
        raise DomainError("关闭物流单前必须保留物流或发货单据", code="SHIPPING_FILE_REQUIRED")
    if shipment.items.exclude(delivered_quantity=models.F("quantity")).exists():
        raise DomainError("全部发货明细签收后才能关闭物流单", code="SHIPMENT_ITEMS_INCOMPLETE", status=409)
    if shipment.fee_owner in {"我方承担", "供方承担"} and shipment.freight_amount is None:
        raise DomainError("我方承担运费尚未登记，不能关闭物流单", code="FREIGHT_REQUIRED", status=409)
    shipment.status = "closed"
    shipment.closed_at = timezone.now()
    shipment.save()
    if shipment.order:
        WorkflowRecord.objects.create(
            order=shipment.order,
            step_id="shipping",
            action="close_shipment",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"关闭物流批次 {shipment.shipment_no}",
        )
    return shipment
