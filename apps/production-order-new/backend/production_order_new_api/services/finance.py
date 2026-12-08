from decimal import Decimal

from django.db import models, transaction
from django.db.models import Sum
from django.utils import timezone

from ..models import (
    BonusSettlement,
    BonusSettlementItem,
    BusinessSetting,
    Expense,
    ExpenseAllocation,
    FinanceAttachment,
    FinanceTask,
    FinanceTaskItem,
    PaymentAllocation,
    PaymentReceipt,
    OrderProduct,
    ProductionOrder,
    WorkflowRecord,
)
from . import DomainError
from .codes import next_code
from .crm_customers import assert_customer_match, model_customer_identity, normalize_customer_identity
from .orders import as_decimal, parse_date, sync_order_stage, validate_active_employee
from .settings import setting_value


def _validate_item_rows(rows, label, code):
    """Reject malformed JSON rows before any row field is accessed."""
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise DomainError(f"{label}第{index + 1}项必须是对象", code=code)


def _require_payload(payload, label="财务请求"):
    if not isinstance(payload, dict):
        raise DomainError(f"{label}必须是对象", code="INVALID_FINANCE_PAYLOAD")
    return payload


def _product_finance_field(kind):
    return "invoice_completed_amount" if kind == "invoice" else "payment_completed_amount"


def _effective_payment_amount(allocation):
    return max(Decimal("0"), allocation.amount - allocation.refunded_amount)


def _order_completed_amount(order, kind):
    field = _product_finance_field(kind)
    return sum((getattr(product, field) for product in order.products.all()), Decimal("0"))


def _order_target_amount(order):
    products = list(order.products.all())
    if products:
        return sum((product.amount for product in products), Decimal("0"))
    return order.total_amount


def _active_requested_amount(order, kind, product=None, exclude_task=None, *, all_scopes=False):
    queryset = FinanceTaskItem.objects.filter(
        task__kind=kind,
        task__status__in=["pending", "processing", "completed"],
        order=order,
    )
    if all_scopes:
        pass
    elif product:
        queryset = queryset.filter(product=product)
    else:
        queryset = queryset.filter(product__isnull=True)
    if exclude_task:
        queryset = queryset.exclude(task=exclude_task)
    return sum((item.amount - item.completed_amount for item in queryset), Decimal("0"))


def _company_entity_identity(payload):
    payload = payload if isinstance(payload, dict) else {}
    snapshot = payload.get("companyEntitySnapshot")
    snapshot = dict(snapshot) if isinstance(snapshot, dict) else {}
    identifiers = [
        str(value or "").strip()
        for value in (
            payload.get("companyEntityId"),
            payload.get("company_entity_id"),
            snapshot.get("id"),
            snapshot.get("companyEntityId"),
            snapshot.get("entityId"),
        )
        if str(value or "").strip()
    ]
    if identifiers and any(value != identifiers[0] for value in identifiers[1:]):
        raise DomainError(
            "我司主体引用不一致",
            code="CRM_COMPANY_ENTITY_MISMATCH",
            status=409,
        )
    entity_id = identifiers[0] if identifiers else ""
    company_name = str(snapshot.get("companyName") or snapshot.get("fullName") or "").strip()
    return entity_id, snapshot, company_name


def _optional_amount(value, label):
    if value in (None, ""):
        return Decimal("0")
    return as_decimal(value, label, minimum=Decimal("0"))


def _allocation_order_no(item):
    """Normalize the legacy contract target onto the production-order key."""
    order_no = str(item.get("orderNo") or "").strip()
    target_level = str(item.get("targetLevel") or "order").strip().lower()
    if not order_no and target_level in {"order", "contract"}:
        order_no = str(item.get("targetId") or "").strip()
    return order_no


def _assert_updated_at(payload, instance, label):
    submitted = payload.get("updatedAt") if isinstance(payload, dict) else None
    if submitted in (None, ""):
        return
    try:
        value = timezone.datetime.fromisoformat(str(submitted))
        value = timezone.make_aware(value) if timezone.is_naive(value) else value
    except ValueError as exc:
        raise DomainError(f"{label}更新时间格式不正确", code="INVALID_DATETIME") from exc
    current = getattr(instance, "updated_at", None)
    if current and value != current:
        raise DomainError(f"{label}已被其他人修改，请刷新后重试", code="REVISION_CONFLICT", status=409)


def _apply_product_amount(order, product, field, amount, *, reverse=False):
    products = [product] if product else list(order.products.select_for_update().order_by("sequence", "product_no"))
    remaining = amount
    for target in (reversed(products) if reverse else products):
        if remaining <= 0:
            break
        current = getattr(target, field)
        capacity = current if reverse else max(Decimal("0"), target.amount - current)
        applied = min(capacity, remaining)
        setattr(target, field, current - applied if reverse else current + applied)
        target.save(update_fields=[field, "updated_at"])
        remaining -= applied
    if remaining > 0:
        raise DomainError("金额超过产品剩余可处理金额", code="PRODUCT_FINANCE_AMOUNT_EXCEEDED")
    if hasattr(order, "_prefetched_objects_cache"):
        order._prefetched_objects_cache.pop("products", None)


def _apply_order_level_invoice_amount(order, amount, *, exclude_task=None):
    """Apply a flexible order row without consuming other exact reservations."""
    products = list(order.products.select_for_update().order_by("sequence", "product_no"))
    remaining = amount
    for product in products:
        if remaining <= 0:
            break
        reserved_exact = _active_requested_amount(
            order,
            "invoice",
            product,
            exclude_task=exclude_task,
        )
        capacity = max(
            Decimal("0"),
            product.amount - product.invoice_completed_amount - reserved_exact,
        )
        applied = min(capacity, remaining)
        if applied > 0:
            product.invoice_completed_amount += applied
            product.save(update_fields=["invoice_completed_amount", "updated_at"])
            remaining -= applied
    if remaining > 0:
        raise DomainError("金额超过订单剩余可开票金额", code="PRODUCT_FINANCE_AMOUNT_EXCEEDED")
    if hasattr(order, "_prefetched_objects_cache"):
        order._prefetched_objects_cache.pop("products", None)


def _sync_order_finance_status(order):
    products = list(order.products.all())
    invoice_total = sum((item.invoice_completed_amount for item in products), Decimal("0"))
    payment_total = sum((item.payment_completed_amount for item in products), Decimal("0"))
    order.invoice_status = "已开票" if products and all(item.invoice_completed_amount >= item.amount for item in products) else "部分开票" if invoice_total else "未开票"
    order.payment_status = "全款已收" if products and all(item.payment_completed_amount >= item.amount for item in products) else "部分收款" if payment_total else "未收款"
    order.version += 1
    order.save(update_fields=["invoice_status", "payment_status", "version", "updated_at"])
    # Finance operations are often the last write after all products have
    # already been delivered. Refresh the order-level projection here so the
    # closing workbench immediately moves from invoice -> payment -> expense
    # instead of waiting for a later shipping or task update.
    sync_order_stage(order)


@transaction.atomic
def create_finance_task(kind, payload, *, actor_id="", actor_name=""):
    _require_payload(payload)
    if kind not in {"invoice", "payment"}:
        raise DomainError("财务任务类型无效", code="INVALID_FINANCE_KIND")
    items = payload.get("items", [])
    if not isinstance(items, list):
        raise DomainError("财务明细必须是数组", code="INVALID_FINANCE_ITEMS")
    _validate_item_rows(items, "财务明细", "INVALID_FINANCE_ITEM")
    simple_non_order_rows = [item for item in items if item.get("nonOrder") is True]
    order_items = [item for item in items if item.get("nonOrder") is not True]
    legacy_non_order = payload.get("nonOrder") is True and bool(items) and any(
        str(item.get("name") or item.get("unit") or item.get("code") or "").strip()
        or item.get("unitPrice") not in (None, "")
        for item in items
    )
    row_non_order_amount = sum(
        (_optional_amount(item.get("amount"), "非订单金额") for item in simple_non_order_rows),
        Decimal("0"),
    )
    submitted_non_order_amount = _optional_amount(payload.get("nonOrderAmount"), "非订单金额")
    if submitted_non_order_amount and row_non_order_amount and submitted_non_order_amount != row_non_order_amount:
        raise DomainError("非订单金额与明细合计不一致", code="NON_ORDER_AMOUNT_MISMATCH")
    simple_non_order_amount = submitted_non_order_amount or row_non_order_amount
    if legacy_non_order:
        order_items = []
        simple_non_order_amount = Decimal("0")
    if not items and simple_non_order_amount <= 0:
        raise DomainError("必须选择至少一个订单或填写非订单金额", code="FINANCE_ITEMS_REQUIRED")
    if items and not order_items and not legacy_non_order and simple_non_order_amount <= 0:
        raise DomainError("必须选择至少一个订单或填写非订单金额", code="FINANCE_ITEMS_REQUIRED")
    non_order_only = not order_items and (legacy_non_order or simple_non_order_amount > 0)
    customer = str(payload.get("customer") or payload.get("customerName") or "").strip()
    crm_customer_id, crm_customer_snapshot, crm_customer_name = normalize_customer_identity(
        payload,
        fallback_name=customer,
        # HTTP callers perform the strict CRM selection/verification before
        # entering the service.  Keep direct service calls tolerant of
        # historical non-order rows so malformed field errors remain specific
        # and old data can still be reconciled.
        required=False,
    )
    if crm_customer_name:
        # CRM's display name is authoritative; never persist a browser-edited
        # customer name when an id/snapshot is present.
        customer = crm_customer_name
    if non_order_only and not customer:
        raise DomainError("非订单业务必须填写客户或往来对象", code="CUSTOMER_REQUIRED")
    company_entity_id, company_entity_snapshot, _company_name = _company_entity_identity(payload)
    owner_id = str(payload.get("ownerId") or "").strip()
    owner = str(payload.get("owner") or "").strip()
    if non_order_only:
        if owner_id:
            owner_id, owner = validate_active_employee(owner_id, owner, "非订单业务经办人")
        else:
            owner_id, owner = str(actor_id or "").strip(), str(actor_name or actor_id or "").strip()
        if not owner_id:
            raise DomainError("非订单业务必须选择经办人或使用有效登录身份", code="NON_ORDER_OWNER_REQUIRED")
    if kind == "invoice":
        invoice_types = setting_value("invoice_types", [])
        invoice_attributes = setting_value("invoice_attributes", [])
        invoice_type = str(payload.get("invoiceType") or invoice_types[0]).strip()
        invoice_attribute = str(payload.get("invoiceAttribute") or invoice_attributes[0]).strip()
        if invoice_type not in invoice_types:
            raise DomainError("发票类型不在当前设置选项中", code="INVALID_INVOICE_TYPE")
        if invoice_attribute not in invoice_attributes:
            raise DomainError("开票属性不在当前设置选项中", code="INVALID_INVOICE_ATTRIBUTE")
        payload = {**payload, "invoiceType": invoice_type, "invoiceAttribute": invoice_attribute}
    else:
        payment_attributes = setting_value("payment_attributes", [])
        payment_methods = setting_value("payment_methods", [])
        payment_method = str(payload.get("paymentMethod") or payment_methods[0]).strip()
        payment_attribute = str(payload.get("paymentAttribute") or payment_attributes[0]).strip()
        if payment_method not in payment_methods:
            raise DomainError("收款方式不在当前设置选项中", code="INVALID_PAYMENT_METHOD")
        if payment_attribute not in payment_attributes:
            raise DomainError("收款属性不在当前设置选项中", code="INVALID_PAYMENT_ATTRIBUTE")
        payload = {**payload, "paymentAttribute": payment_attribute, "paymentMethod": payment_method}
    rows = []
    non_order_contents = []
    total = Decimal("0")
    # Do not fail an unbound historical order before validating its concrete
    # product/amount rows.  This preserves useful errors such as
    # FINANCE_PRODUCT_REQUIRED and MIXED_CUSTOMERS, while still rejecting a
    # valid write against a modern unbound external order below.
    unbound_external_requires_crm = False
    # A single request may contain repeated rows for the same product (for
    # example when a browser retries or an operator splits a line).  Reserve
    # the sum of this request while validating each row; otherwise every row
    # would independently see the same database balance and overbook it.
    requested_total_by_order = {}
    requested_by_product = {}
    locked_orders = {}
    for index, item in enumerate(items):
        if item.get("nonOrder") is True and not legacy_non_order:
            continue
        if legacy_non_order:
            name = str(item.get("name") or item.get("note") or "").strip()
            if not name:
                raise DomainError("非订单业务必须填写内容明细", code="NON_ORDER_CONTENT_REQUIRED")
            quantity = as_decimal(item.get("quantity") or 1, "业务数量", minimum=Decimal("0.001"))
            unit = str(item.get("unit") or "").strip()
            if not unit:
                raise DomainError("非订单业务必须填写计量单位", code="NON_ORDER_UNIT_REQUIRED")
            supplied_amount = as_decimal(item.get("amount"), "业务金额", minimum=Decimal("0.01"))
            unit_price = as_decimal(item.get("unitPrice", supplied_amount / quantity), "业务单价", minimum=Decimal("0"))
            amount = (quantity * unit_price).quantize(Decimal("0.01"))
            if amount <= 0:
                raise DomainError("非订单业务金额必须大于 0", code="INVALID_NON_ORDER_AMOUNT")
            if supplied_amount != amount:
                raise DomainError("非订单业务金额必须等于数量乘以单价", code="NON_ORDER_AMOUNT_MISMATCH")
            tax_rate = as_decimal(item.get("taxRate") or 0, "税率", minimum=Decimal("0"))
            if tax_rate > Decimal("100"):
                raise DomainError("税率不能超过 100%", code="INVALID_TAX_RATE")
            content = {
                "sequence": index,
                "name": name,
                "code": str(item.get("code") or "").strip(),
                # Preserve the origin chosen in the non-order finance
                # content picker (company inventory, temporary procurement,
                # or manual entry) for audit and downstream reporting.
                "source": str(item.get("source") or "").strip(),
                "category": str(item.get("category") or "").strip(),
                "quantity": float(quantity),
                "unit": unit,
                "unitPrice": float(unit_price),
                "amount": float(amount),
                "taxRate": float(tax_rate),
                "note": str(item.get("note") or "").strip(),
            }
            non_order_contents.append(content)
            rows.append((None, None, amount, {**item, "note": name}))
            total += amount
            continue
        order_no = _allocation_order_no(item)
        order = locked_orders.get(order_no)
        if order is None:
            order = ProductionOrder.objects.select_for_update().prefetch_related("products").get(
                order_no=order_no,
                deleted_at__isnull=True,
            )
            locked_orders[order_no] = order
        order_customer_id, order_customer_snapshot, order_customer_name = model_customer_identity(order)
        is_external_order = order.order_type != ProductionOrder.TYPE_INTERNAL
        if is_external_order and not order_customer_id:
            # Contract-stage rows are the explicit legacy compatibility path.
            # A running/closing row with no CRM identity is a data-integrity
            # error and must not accept new financial facts.
            if crm_customer_id or not (
                str(order.stage or "").strip().lower() == ProductionOrder.STAGE_CONTRACT
                and str(order.current_step or "").strip().lower() == ProductionOrder.STEP_CONTRACT
            ):
                unbound_external_requires_crm = True
            if crm_customer_id:
                # A CRM reference cannot be attached to only the new task;
                # bind the source order first so downstream records share one
                # immutable customer identity.
                raise DomainError(
                    "外部订单财务申请必须绑定订单的CRM客户",
                    code="CRM_CUSTOMER_REQUIRED",
                )
        if is_external_order:
            if crm_customer_id:
                assert_customer_match(
                    crm_customer_id,
                    crm_customer_snapshot,
                    order_customer_id,
                    order_customer_snapshot,
                    message="财务明细订单的CRM客户不一致",
                )
            elif order_customer_id:
                crm_customer_id = order_customer_id
                crm_customer_snapshot = order_customer_snapshot
                crm_customer_name = order_customer_name
            # The order's CRM snapshot is authoritative for the task's display
            # name, even when the submitted name is stale.
            # Preserve the first customer name for mixed-customer detection;
            # the CRM snapshot wins only after the comparison.
            if order_customer_name:
                if customer and customer != order_customer_name and not (
                    crm_customer_id and order_customer_id and crm_customer_id == order_customer_id
                ):
                    raise DomainError("一次申请只能包含同一客户的订单", code="MIXED_CUSTOMERS")
                customer = order_customer_name
            else:
                customer = customer or order.customer
        elif crm_customer_id:
            # Internal demand has no customer counterparty. Do not let a CRM
            # context from a mixed request silently attach to it.
            raise DomainError(
                "内部订单不能绑定CRM客户",
                code="CRM_CUSTOMER_MISMATCH",
                status=409,
            )
        customer = customer or order_customer_name or order.customer
        product = None
        if "productNo" not in item:
            raise DomainError("订单开票和收款申请必须选择具体产品", code="FINANCE_PRODUCT_REQUIRED")
        product_no = str(item.get("productNo") or "").strip()
        if product_no:
            product = order.products.select_for_update().filter(product_no=product_no).first()
        if product_no and not product:
            raise DomainError("财务明细产品不属于当前订单", code="INVALID_FINANCE_PRODUCT")
        amount = as_decimal(item.get("amount"), "申请金额", minimum=Decimal("0.01"))
        requested_total_by_order[order.order_no] = requested_total_by_order.get(order.order_no, Decimal("0")) + amount
        if product:
            target_key = (order.order_no, product.product_no)
            requested_by_product[target_key] = requested_by_product.get(target_key, Decimal("0")) + amount
        rows.append((order, product, amount, item))
        total += amount
    for (order_no, product_no), requested in requested_by_product.items():
        order = locked_orders[order_no]
        product = order.products.get(product_no=product_no)
        remaining = (
            product.amount
            - getattr(product, _product_finance_field(kind))
            - _active_requested_amount(order, kind, product)
        )
        if requested > max(Decimal("0"), remaining):
            raise DomainError(
                f"{product.name}申请金额超过剩余可申请金额",
                code="FINANCE_AMOUNT_EXCEEDED",
            )
    for order_no, requested in requested_total_by_order.items():
        order = locked_orders[order_no]
        remaining = (
            _order_target_amount(order)
            - _order_completed_amount(order, kind)
            - _active_requested_amount(order, kind, all_scopes=True)
        )
        if requested > max(Decimal("0"), remaining):
            raise DomainError(
                f"{order.order_no}申请金额超过剩余可申请金额",
                code="FINANCE_AMOUNT_EXCEEDED",
            )
    if simple_non_order_amount > 0:
        rows.append((None, None, simple_non_order_amount, {"note": "非订单金额"}))
        total += simple_non_order_amount
    if unbound_external_requires_crm:
        raise DomainError(
            "外部订单财务申请必须绑定CRM客户",
            code="CRM_CUSTOMER_REQUIRED",
        )
    requested_at = timezone.now()
    if non_order_only:
        register_date = parse_date(payload.get("registerDate") or payload.get("businessDate"), "登记日期") or timezone.localdate()
        operation_date = parse_date(
            payload.get("invoiceDate") if kind == "invoice" else payload.get("receivedAt"),
            "开票日期" if kind == "invoice" else "收款日期",
        ) or register_date
        requested_at = timezone.make_aware(timezone.datetime.combine(operation_date, timezone.datetime.min.time()))
        invoice_files = payload.get("invoiceFiles") if isinstance(payload.get("invoiceFiles"), list) else []
        receipt_files = payload.get("receiptFiles") if isinstance(payload.get("receiptFiles"), list) else []
        sign_files = payload.get("signFiles") if isinstance(payload.get("signFiles"), list) else []
        request_files = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
        attachments = _merge_attachments(request_files, invoice_files, receipt_files, sign_files)
    else:
        invoice_files = []
        receipt_files = []
        sign_files = []
        attachments = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
    task = FinanceTask.objects.create(
        task_no=str(payload.get("taskNo") or next_code("INV" if kind == "invoice" else "PAY", FinanceTask, "task_no")),
        kind=kind,
        phase="handoff" if legacy_non_order else "application",
        status="completed" if legacy_non_order else "pending",
        customer=customer,
        amount=total,
        invoice_type=str(payload.get("invoiceType") or ""),
        invoice_attribute=str(payload.get("invoiceAttribute") or ""),
        payment_attribute=str(payload.get("paymentAttribute") or ""),
        payment_method=str(payload.get("paymentMethod") or ""),
        requested_at=requested_at,
        executed_at=timezone.now() if legacy_non_order else None,
        handed_off_at=timezone.now() if legacy_non_order else None,
        requested_by_id=actor_id,
        requested_by=actor_name or actor_id,
        handled_by=actor_name or actor_id if legacy_non_order else "",
        note=str(payload.get("remark") or payload.get("note") or ""),
        attachments=attachments,
        crm_customer_id=crm_customer_id,
        crm_customer_snapshot=crm_customer_snapshot,
        company_entity_id=company_entity_id,
        company_entity_snapshot=company_entity_snapshot,
        detail={
            **(payload.get("detail") if isinstance(payload.get("detail"), dict) else {}),
            "nonOrder": non_order_only,
            "nonOrderAmount": float(simple_non_order_amount),
            "companyName": _company_name,
            **({
                "owner": owner,
                "ownerId": owner_id,
                "registerDate": register_date.isoformat(),
                "businessDate": operation_date.isoformat(),
                "invoiceDate": operation_date.isoformat() if kind == "invoice" else "",
                "receivedAt": operation_date.isoformat() if kind == "payment" else "",
                "contents": non_order_contents,
                "title": str(payload.get("title") or customer).strip(),
                "payer": str(payload.get("payer") or customer).strip(),
                "invoiceNo": str(payload.get("invoiceNo") or "").strip(),
                "receiptNo": str(payload.get("receiptNo") or "").strip(),
                "signRecord": str(payload.get("signRecord") or "").strip(),
                "invoiceFiles": invoice_files,
                "receiptFiles": receipt_files,
                "signFiles": sign_files,
            } if non_order_only else {}),
        },
    )
    for order, product, amount, item in rows:
        FinanceTaskItem.objects.create(
            task=task,
            order=order,
            product=product,
            amount=amount,
            completed_amount=amount if legacy_non_order else Decimal("0"),
            note=str(item.get("note") or ""),
        )
        if order:
            WorkflowRecord.objects.create(
                order=order,
                step_id=kind,
                action="apply",
                actor_id=actor_id,
                actor_name=actor_name,
                note=f"发起{task.get_kind_display()}申请 {task.task_no}，金额 {amount}",
            )
    if kind == "invoice" and payload.get("directIssue") is True:
        task = issue_finance_task(
            task.task_no,
            {
                "invoiceNo": payload.get("invoiceNo"),
                "invoiceDate": payload.get("invoiceDate"),
                "invoiceType": payload.get("invoiceType"),
                "invoiceAttribute": payload.get("invoiceAttribute"),
                "attachments": attachments,
                "note": payload.get("note") or payload.get("remark") or "",
                "directIssue": True,
            },
            actor_id=actor_id,
            actor_name=actor_name,
        )
    return task


def _merge_attachments(*collections):
    merged = []
    for collection in collections:
        if not isinstance(collection, list):
            continue
        for item in collection:
            if item in (None, "") or item in merged:
                continue
            merged.append(item)
    return merged


@transaction.atomic
def issue_finance_task(task_no, payload, *, actor_id="", actor_name=""):
    """Issue one pending invoice and apply every amount in one transaction."""
    _require_payload(payload, "开票请求")
    task = FinanceTask.objects.select_for_update().prefetch_related(
        "items__order__products",
        "items__product",
    ).get(task_no=task_no)
    _assert_updated_at(payload, task, "财务任务")
    if task.kind != "invoice":
        raise DomainError("只有开票任务可以执行开票", code="FINANCE_TASK_KIND_MISMATCH", status=409)
    if task.status not in {"pending", "processing"}:
        raise DomainError("任务当前不能开票", code="FINANCE_TASK_CLOSED", status=409)
    if task.items.filter(order__deleted_at__isnull=False).exists():
        raise DomainError("关联订单已移入回收站，恢复后才能开票", code="ORDER_DELETED", status=409)

    submitted_detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}
    invoice_no = str(
        payload.get("invoiceNo")
        or submitted_detail.get("invoiceNo")
        or (task.detail or {}).get("invoiceNo")
        or ""
    ).strip()
    invoice_date_value = (
        payload.get("invoiceDate")
        or submitted_detail.get("invoiceDate")
        or (task.detail or {}).get("invoiceDate")
    )
    invoice_date = (
        parse_date(invoice_date_value, "开票日期")
        if str(invoice_date_value or "").strip()
        else None
    )
    if invoice_no:
        duplicate = FinanceTask.objects.filter(
            kind="invoice",
            detail__invoiceNo=invoice_no,
        ).exclude(pk=task.pk).exclude(status="cancelled").exists()
        if duplicate:
            raise DomainError("发票号码已存在", code="INVOICE_NUMBER_CONFLICT", status=409)

    invoice_type = str(payload.get("invoiceType") or task.invoice_type or "").strip()
    invoice_attribute = str(payload.get("invoiceAttribute") or task.invoice_attribute or "").strip()
    if invoice_type not in setting_value("invoice_types", []):
        raise DomainError("发票类型不在当前设置选项中", code="INVALID_INVOICE_TYPE")
    if invoice_attribute not in setting_value("invoice_attributes", []):
        raise DomainError("开票属性不在当前设置选项中", code="INVALID_INVOICE_ATTRIBUTE")
    submitted_attachments = payload.get("attachments")
    if not isinstance(submitted_attachments, list):
        submitted_attachments = []
    stored_attachments = [{
        "id": str(item.id),
        "name": item.name,
        "size": int(item.size or 0),
        "contentType": item.content_type,
        "url": f"/api/production-order-new/finance-attachments/{item.id}",
        "uploadedAt": item.uploaded_at.isoformat() if item.uploaded_at else "",
        "uploadedBy": item.uploaded_by,
    } for item in FinanceAttachment.objects.filter(
        finance_task=task,
        owner_type=FinanceAttachment.OWNER_FINANCE_TASK,
        deleted_at__isnull=True,
    )]
    attachments = _merge_attachments(task.attachments, submitted_attachments, stored_attachments)
    if not stored_attachments:
        raise DomainError("开票必须上传真实发票凭证", code="FINANCE_EVIDENCE_REQUIRED")

    now = timezone.now()
    task_items = sorted(task.items.all(), key=lambda item: item.product_id is None)
    for item in task_items:
        remaining = item.amount - item.completed_amount
        if remaining <= 0:
            continue
        order = item.order
        if order:
            if item.product:
                _apply_product_amount(order, item.product, "invoice_completed_amount", remaining)
            else:
                _apply_order_level_invoice_amount(order, remaining, exclude_task=task)
            _sync_order_finance_status(order)
            WorkflowRecord.objects.create(
                order=order,
                product=item.product,
                step_id="invoice",
                action="issue",
                actor_id=actor_id,
                actor_name=actor_name,
                note=f"开票任务 {task.task_no} 已开票，金额 {remaining}",
                attachments=attachments,
                after_state={
                    "invoiceNo": invoice_no,
                    "invoiceDate": invoice_date.isoformat() if invoice_date else "",
                },
            )
        item.completed_amount = item.amount
        item.save(update_fields=["completed_amount"])

    task.invoice_type = invoice_type
    task.invoice_attribute = invoice_attribute
    task.phase = "handoff"
    task.status = "completed"
    task.executed_at = now
    task.handed_off_at = now
    task.handled_by = actor_name or actor_id
    task.attachments = attachments
    task.note = str(payload.get("note") or task.note or "")
    task.detail = {
        **(task.detail if isinstance(task.detail, dict) else {}),
        **submitted_detail,
        "invoiceNo": invoice_no,
        "invoiceDate": invoice_date.isoformat() if invoice_date else "",
        "directIssue": payload.get("directIssue") is True,
        "issuedBy": actor_name or actor_id,
        "issuedAt": now.isoformat(),
    }
    task.save()
    return task


@transaction.atomic
def update_finance_task(task_no, payload, *, actor_id="", actor_name=""):
    """Replace an application-stage task after validating the full request."""
    _require_payload(payload)
    task = FinanceTask.objects.select_for_update().prefetch_related(
        "items__order__products",
        "items__product",
    ).get(task_no=task_no)
    _assert_updated_at(payload, task, "财务任务")
    if task.phase != "application" or task.status not in {"draft", "pending", "rejected"}:
        raise DomainError("只有申请阶段的任务可以编辑", code="FINANCE_TASK_NOT_EDITABLE", status=409)

    existing_detail = task.detail if isinstance(task.detail, dict) else {}
    existing_items = []
    non_order_amount = Decimal("0")
    for item in task.items.all():
        if item.order_id:
            existing_items.append({
                "orderNo": item.order_id,
                "productNo": item.product_id or "",
                "amount": item.amount,
                "note": item.note,
            })
        else:
            non_order_amount += item.amount
    legacy_contents = existing_detail.get("contents") if isinstance(existing_detail.get("contents"), list) else []
    legacy_non_order = bool(existing_detail.get("nonOrder") and legacy_contents and not existing_items)
    base_payload = {
        "customer": task.customer,
        "crmCustomerId": task.crm_customer_id,
        "crmCustomerSnapshot": task.crm_customer_snapshot,
        "companyEntityId": task.company_entity_id,
        "companyEntitySnapshot": task.company_entity_snapshot,
        "invoiceType": task.invoice_type,
        "invoiceAttribute": task.invoice_attribute,
        "paymentAttribute": task.payment_attribute,
        "paymentMethod": task.payment_method,
        "items": legacy_contents if legacy_non_order else existing_items,
        "nonOrder": legacy_non_order,
        "nonOrderAmount": Decimal("0") if legacy_non_order else non_order_amount,
        "owner": existing_detail.get("owner", ""),
        "ownerId": existing_detail.get("ownerId", ""),
        "attachments": task.attachments,
        "note": task.note,
        "detail": existing_detail,
    }
    candidate_payload = {**base_payload, **payload, "directIssue": False}

    original_status = task.status
    task.status = "cancelled"
    task.save(update_fields=["status", "updated_at"])
    candidate = create_finance_task(
        task.kind,
        candidate_payload,
        actor_id=actor_id,
        actor_name=actor_name,
    )
    WorkflowRecord.objects.filter(
        action="apply",
        note__contains=candidate.task_no,
    ).delete()
    task.items.all().delete()
    FinanceTaskItem.objects.filter(task=candidate).update(task=task)
    for field in (
        "customer", "crm_customer_id", "crm_customer_snapshot",
        "company_entity_id", "company_entity_snapshot", "amount",
        "invoice_type", "invoice_attribute", "payment_attribute",
        "payment_method", "note", "attachments", "detail",
    ):
        setattr(task, field, getattr(candidate, field))
    candidate.delete()
    task.phase = "application"
    task.status = "pending" if original_status != "draft" else "draft"
    task.executed_at = None
    task.handed_off_at = None
    task.handled_by = ""
    task.save()
    return task


@transaction.atomic
def void_finance_task(task_no, *, actor_id="", actor_name="", note=""):
    task = FinanceTask.objects.select_for_update().prefetch_related("items__order").get(task_no=task_no)
    if task.phase != "application" or task.status not in {"draft", "pending", "rejected"}:
        raise DomainError("只有未执行的申请可以作废", code="FINANCE_TASK_NOT_VOIDABLE", status=409)
    task.status = "cancelled"
    task.handled_by = actor_name or actor_id
    task.note = str(note or task.note or "")
    task.save(update_fields=["status", "handled_by", "note", "updated_at"])
    for item in task.items.all():
        if item.order:
            WorkflowRecord.objects.create(
                order=item.order,
                product=item.product,
                step_id=task.kind,
                action="cancel",
                actor_id=actor_id,
                actor_name=actor_name,
                note=f"{task.get_kind_display()}申请 {task.task_no} 已作废：{task.note}",
            )
    return task


@transaction.atomic
def advance_finance_task(task_no, action, payload, *, actor_id="", actor_name=""):
    _require_payload(payload)
    task = FinanceTask.objects.select_for_update().prefetch_related("items__order__products", "items__product").get(task_no=task_no)
    if task.items.filter(order__deleted_at__isnull=False).exists():
        raise DomainError("关联订单已移入回收站，恢复后才能继续办理", code="ORDER_DELETED", status=409)
    now = timezone.now()
    if action == "start":
        if task.status != "pending":
            raise DomainError("任务当前不能开始处理", code="FINANCE_TASK_NOT_PENDING", status=409)
        task.phase = "execution"
        task.status = "processing"
    elif action == "execute":
        if task.phase != "execution" or task.status != "processing":
            raise DomainError("任务不在财务执行阶段", code="FINANCE_TASK_NOT_EXECUTING", status=409)
        attachments = payload.get("attachments") if isinstance(payload.get("attachments"), list) else task.attachments
        if not attachments:
            raise DomainError("财务执行必须上传凭证", code="FINANCE_EVIDENCE_REQUIRED")
        submitted_detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}
        if task.kind == "invoice":
            invoice_no = str(submitted_detail.get("invoiceNo") or task.detail.get("invoiceNo") or "").strip()
            invoice_date = str(submitted_detail.get("invoiceDate") or task.detail.get("invoiceDate") or "").strip()
            if not invoice_no or not invoice_date:
                raise DomainError("开票执行必须填写发票号码和开票日期", code="INVOICE_EXECUTION_FIELDS_REQUIRED")
            parse_date(invoice_date, "开票日期")
        if "items" in payload:
            submitted_items = payload.get("items")
            if not isinstance(submitted_items, list):
                raise DomainError("财务执行明细必须是数组", code="INVALID_FINANCE_EXECUTION_ITEMS")
            _validate_item_rows(submitted_items, "财务执行明细", "INVALID_FINANCE_EXECUTION_ITEM")
        else:
            submitted_items = []
        submitted_by_id = {int(row["id"]): row for row in submitted_items if str(row.get("id") or "").isdigit()}
        for item in sorted(task.items.all(), key=lambda value: value.product_id is None):
            order = item.order
            if not order:
                remaining = item.amount - item.completed_amount
                row = submitted_by_id.get(item.id, {})
                completed = as_decimal(row.get("completedAmount", remaining), "本次完成金额", minimum=Decimal("0.01"))
                if completed > remaining:
                    raise DomainError("本次完成金额超过任务剩余金额", code="FINANCE_EXECUTION_EXCEEDED")
                item.completed_amount += completed
                item.save(update_fields=["completed_amount"])
                continue
            remaining = item.amount - item.completed_amount
            row = submitted_by_id.get(item.id, {})
            completed = as_decimal(row.get("completedAmount", remaining), "本次完成金额", minimum=Decimal("0.01"))
            if completed > remaining:
                raise DomainError("本次完成金额超过任务剩余金额", code="FINANCE_EXECUTION_EXCEEDED")
            field = _product_finance_field(task.kind)
            if task.kind == "payment":
                already_matched = FinanceTaskItem.objects.filter(
                    task__kind="payment",
                    task__status__in=["pending", "processing", "completed"],
                    order=order,
                ).exclude(pk=item.pk).aggregate(total=Sum("completed_amount"))["total"] or Decimal("0")
                paid = _order_completed_amount(order, "payment")
                if completed > max(Decimal("0"), paid - already_matched - item.completed_amount):
                    raise DomainError("收款任务完成金额超过实际到账核销金额", code="PAYMENT_ALLOCATION_REQUIRED", status=409)
            else:
                if item.product:
                    _apply_product_amount(order, item.product, field, completed)
                else:
                    _apply_order_level_invoice_amount(order, completed, exclude_task=task)
            item.completed_amount += completed
            item.save(update_fields=["completed_amount"])
            _sync_order_finance_status(order)
        all_done = not task.items.exclude(completed_amount__gte=models.F("amount")).exists()
        task.phase = "handoff" if all_done else "execution"
        task.status = "pending" if all_done else "processing"
        task.executed_at = now if all_done else task.executed_at
        task.attachments = attachments
        task.detail = {**task.detail, **submitted_detail}
    elif action == "handoff":
        if task.phase != "handoff" or task.status != "pending":
            raise DomainError("任务不在交接阶段", code="FINANCE_TASK_NOT_HANDOFF", status=409)
        if task.items.exclude(completed_amount__gte=models.F("amount")).exists():
            raise DomainError("仍有财务明细未完成，不能交接", code="FINANCE_ITEMS_INCOMPLETE", status=409)
        handoff_files = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
        if not handoff_files:
            raise DomainError("业务交接必须上传交接凭证", code="FINANCE_HANDOFF_EVIDENCE_REQUIRED")
        task.status = "completed"
        task.handed_off_at = now
        task.attachments = list(dict.fromkeys([*task.attachments, *handoff_files]))
        task.detail = {
            **task.detail,
            "handoff": {
                **(payload.get("detail") if isinstance(payload.get("detail"), dict) else {}),
                "attachments": handoff_files,
                "handedOffBy": actor_name or actor_id,
                "handedOffAt": now.isoformat(),
            },
        }
    elif action == "reject":
        if task.status not in {"pending", "processing"}:
            raise DomainError("任务不能退回", code="FINANCE_TASK_CLOSED", status=409)
        task.status = "rejected"
    else:
        raise DomainError("财务任务操作无效", code="INVALID_FINANCE_ACTION")
    task.handled_by = actor_name or actor_id
    task.note = str(payload.get("note") or task.note)
    task.save()
    for item in task.items.all():
        if item.order:
            WorkflowRecord.objects.create(
                order=item.order,
                step_id=task.kind,
                action=action,
                actor_id=actor_id,
                actor_name=actor_name,
                note=f"{task.get_kind_display()}任务 {task.task_no}：{task.get_phase_display()} / {task.get_status_display()}",
                attachments=task.attachments,
            )
    return task


@transaction.atomic
def create_receipt(payload, *, actor_id="", actor_name=""):
    _require_payload(payload, "收款请求")
    payment_method = str(payload.get("paymentMethod") or "银行转账").strip()
    if payment_method not in setting_value("payment_methods", []):
        raise DomainError("收款方式不在当前设置选项中", code="INVALID_PAYMENT_METHOD")
    amount = as_decimal(payload.get("amount"), "收款金额", minimum=Decimal("0.01"))
    customer = str(payload.get("customer") or payload.get("customerName") or "").strip()
    if not customer:
        raise DomainError("收款单位不能为空", code="CUSTOMER_REQUIRED")
    crm_customer_id, crm_customer_snapshot, crm_customer_name = normalize_customer_identity(
        payload,
        fallback_name=customer,
    )
    if crm_customer_name:
        customer = crm_customer_name
    company_entity_id, company_entity_snapshot, _company_name = _company_entity_identity(payload)
    received_at = payload.get("receivedAt")
    try:
        received_at = timezone.datetime.fromisoformat(str(received_at)) if received_at else timezone.now()
        if timezone.is_naive(received_at):
            received_at = timezone.make_aware(received_at)
    except ValueError as exc:
        raise DomainError("收款时间格式不正确", code="INVALID_DATETIME") from exc
    return PaymentReceipt.objects.create(
        receipt_no=str(payload.get("receiptNo") or next_code("RCPT", PaymentReceipt, "receipt_no")),
        customer=customer,
        crm_customer_id=crm_customer_id,
        crm_customer_snapshot=crm_customer_snapshot,
        company_entity_id=company_entity_id,
        company_entity_snapshot=company_entity_snapshot,
        amount=amount,
        received_at=received_at,
        payment_method=payment_method,
        bank_reference=str(payload.get("bankReference") or ""),
        created_by_id=actor_id,
        created_by=actor_name or actor_id,
        note=str(payload.get("note") or ""),
        attachments=payload.get("attachments") if isinstance(payload.get("attachments"), list) else [],
    )


@transaction.atomic
def create_receipt_with_allocations(payload, *, actor_id="", actor_name="", require_crm=False):
    _require_payload(payload, "收款请求")
    allocations = payload.get("allocations", [])
    if not isinstance(allocations, list):
        raise DomainError("核销明细必须是数组", code="INVALID_ALLOCATION_ITEMS")
    _validate_item_rows(allocations, "核销明细", "INVALID_ALLOCATION_ITEM")
    allocation_total = sum(
        (as_decimal(item.get("amount"), "核销金额", minimum=Decimal("0.01")) for item in allocations),
        Decimal("0"),
    )
    non_order_amount = _optional_amount(payload.get("nonOrderAmount"), "非订单金额")
    prepared = dict(payload)
    if prepared.get("amount") in (None, ""):
        prepared["amount"] = allocation_total + non_order_amount
    elif payload.get("nonOrderAmount") not in (None, ""):
        submitted_total = as_decimal(prepared.get("amount"), "收款金额", minimum=Decimal("0.01"))
        if submitted_total != allocation_total + non_order_amount:
            raise DomainError("收款总额必须等于订单核销与非订单金额合计", code="PAYMENT_TOTAL_MISMATCH")
    receipt = create_receipt(prepared, actor_id=actor_id, actor_name=actor_name)
    if allocations:
        receipt = allocate_receipt(
            receipt.receipt_no,
            allocations,
            actor_id=actor_id,
            actor_name=actor_name,
            require_crm=require_crm,
        )
    return receipt


@transaction.atomic
def update_receipt(receipt_no, payload, *, actor_id="", actor_name="", _allow_allocated=False):
    _require_payload(payload, "收款请求")
    receipt = PaymentReceipt.objects.select_for_update().get(receipt_no=receipt_no)
    _assert_updated_at(payload, receipt, "到账记录")
    if not _allow_allocated and (receipt.allocated_amount > 0 or receipt.allocations.exists()):
        raise DomainError("已核销到账记录不能编辑", code="PAYMENT_RECEIPT_ALLOCATED", status=409)
    customer = str(payload.get("customer") or payload.get("customerName") or receipt.customer).strip()
    crm_customer_id, crm_customer_snapshot, crm_customer_name = normalize_customer_identity(
        payload,
        fallback_id=receipt.crm_customer_id,
        fallback_snapshot=receipt.crm_customer_snapshot,
        fallback_name=customer,
    )
    company_payload = {
        "companyEntityId": payload.get("companyEntityId", receipt.company_entity_id),
        "companyEntitySnapshot": payload.get("companyEntitySnapshot", receipt.company_entity_snapshot),
    }
    company_entity_id, company_entity_snapshot, _company_name = _company_entity_identity(company_payload)
    payment_method = str(payload.get("paymentMethod") or receipt.payment_method).strip()
    if payment_method not in setting_value("payment_methods", []):
        raise DomainError("收款方式不在当前设置选项中", code="INVALID_PAYMENT_METHOD")
    received_at = payload.get("receivedAt")
    if received_at not in (None, ""):
        try:
            parsed_received_at = timezone.datetime.fromisoformat(str(received_at))
            receipt.received_at = timezone.make_aware(parsed_received_at) if timezone.is_naive(parsed_received_at) else parsed_received_at
        except ValueError as exc:
            raise DomainError("收款时间格式不正确", code="INVALID_DATETIME") from exc
    if payload.get("amount") not in (None, ""):
        receipt.amount = as_decimal(payload.get("amount"), "收款金额", minimum=Decimal("0.01"))
    receipt.customer = crm_customer_name or customer
    receipt.crm_customer_id = crm_customer_id
    receipt.crm_customer_snapshot = crm_customer_snapshot
    receipt.company_entity_id = company_entity_id
    receipt.company_entity_snapshot = company_entity_snapshot
    receipt.payment_method = payment_method
    receipt.bank_reference = str(payload.get("bankReference", receipt.bank_reference) or "")
    receipt.note = str(payload.get("note", receipt.note) or "")
    if "attachments" in payload:
        if not isinstance(payload.get("attachments"), list):
            raise DomainError("附件必须是数组", code="INVALID_ATTACHMENTS")
        receipt.attachments = payload.get("attachments")
    receipt.created_by_id = receipt.created_by_id or actor_id
    receipt.created_by = receipt.created_by or actor_name or actor_id
    receipt.save()
    return receipt


@transaction.atomic
def update_receipt_with_allocations(
    receipt_no,
    payload,
    *,
    actor_id="",
    actor_name="",
    require_crm=False,
):
    existing = PaymentReceipt.objects.select_for_update().prefetch_related(
        "allocations__order__products",
        "allocations__product",
    ).get(receipt_no=receipt_no)
    existing_allocations = list(existing.allocations.all())
    if any(allocation.refunded_amount > 0 for allocation in existing_allocations):
        raise DomainError("已有退款的到账记录不能替换核销", code="PAYMENT_RECEIPT_REFUNDED", status=409)
    receipt = update_receipt(
        receipt_no,
        payload,
        actor_id=actor_id,
        actor_name=actor_name,
        _allow_allocated=True,
    )
    if "allocations" not in payload:
        if receipt.amount < receipt.allocated_amount:
            raise DomainError("收款金额不能小于已核销金额", code="ALLOCATION_EXCEEDED")
        receipt.status = "claimed" if receipt.allocated_amount == receipt.amount else "partial" if receipt.allocated_amount else "unclaimed"
        receipt.save(update_fields=["status", "updated_at"])
        return receipt

    allocations = payload.get("allocations")
    if not isinstance(allocations, list):
        raise DomainError("核销明细必须是数组", code="INVALID_ALLOCATION_ITEMS")
    impacted_orders = {}
    for allocation in existing_allocations:
        order = ProductionOrder.objects.select_for_update().get(pk=allocation.order_id)
        impacted_orders[order.pk] = order
        _apply_product_amount(
            order,
            allocation.product,
            "payment_completed_amount",
            _effective_payment_amount(allocation),
            reverse=True,
        )
        _sync_order_finance_status(order)
        WorkflowRecord.objects.create(
            order=order,
            product=allocation.product,
            step_id="payment",
            action="reallocate",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"收款 {receipt.receipt_no} 撤销原核销 {allocation.amount}",
        )
    receipt.allocations.all().delete()
    receipt.allocated_amount = Decimal("0")
    receipt.status = "unclaimed"
    receipt.save(update_fields=["allocated_amount", "status", "updated_at"])
    if allocations:
        receipt = allocate_receipt(
            receipt.receipt_no,
            allocations,
            actor_id=actor_id,
            actor_name=actor_name,
            require_crm=require_crm,
        )
        impacted_orders.update({allocation.order_id: allocation.order for allocation in receipt.allocations.all()})
    for order in impacted_orders.values():
        matched = FinanceTaskItem.objects.filter(
            task__kind="payment",
            task__status__in=["pending", "processing", "completed"],
            order=order,
        ).aggregate(total=Sum("completed_amount"))["total"] or Decimal("0")
        if matched > _order_completed_amount(order, "payment"):
            raise DomainError(
                f"订单 {order.order_no} 的收款已被财务任务引用，不能减少核销金额",
                code="PAYMENT_RECEIPT_IN_USE",
                status=409,
            )
    return receipt


@transaction.atomic
def delete_receipt(receipt_no, *, actor_id="", actor_name=""):
    receipt = PaymentReceipt.objects.select_for_update().prefetch_related(
        "allocations__order__products",
        "allocations__product",
    ).get(receipt_no=receipt_no)
    allocations = list(receipt.allocations.all())
    if any(allocation.refunded_amount > 0 for allocation in allocations):
        raise DomainError("已有退款的到账记录不能删除", code="PAYMENT_RECEIPT_REFUNDED", status=409)
    impacted_orders = {}
    for allocation in allocations:
        order = ProductionOrder.objects.select_for_update().get(pk=allocation.order_id)
        impacted_orders[order.pk] = order
        _apply_product_amount(
            order,
            allocation.product,
            "payment_completed_amount",
            _effective_payment_amount(allocation),
            reverse=True,
        )
        _sync_order_finance_status(order)
    for order in impacted_orders.values():
        matched = FinanceTaskItem.objects.filter(
            task__kind="payment",
            task__status__in=["pending", "processing", "completed"],
            order=order,
        ).aggregate(total=Sum("completed_amount"))["total"] or Decimal("0")
        if matched > _order_completed_amount(order, "payment"):
            raise DomainError("该到账已被收款任务引用，不能删除", code="PAYMENT_RECEIPT_IN_USE", status=409)
        WorkflowRecord.objects.create(
            order=order,
            step_id="payment",
            action="delete",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"到账 {receipt.receipt_no} 已删除并撤销核销",
        )
    receipt.delete()


@transaction.atomic
def allocate_receipt(receipt_no, allocations, *, actor_id="", actor_name="", require_crm=False):
    receipt = PaymentReceipt.objects.select_for_update().get(receipt_no=receipt_no)
    if not isinstance(allocations, list) or not allocations:
        raise DomainError("核销明细不能为空", code="ALLOCATION_REQUIRED")
    _validate_item_rows(allocations, "核销明细", "INVALID_ALLOCATION_ITEM")
    # Resolve and lock every order/product once.  A request can contain
    # repeated rows (or mix order-level and product-level rows); loading a new
    # model instance for each row would make each validation see the same
    # stale balance and later saves could overwrite one another.
    orders_by_no = {}
    parsed = []
    total = Decimal("0")
    for item in allocations:
        order_no = _allocation_order_no(item)
        order = orders_by_no.get(order_no)
        if order is None:
            order = ProductionOrder.objects.select_for_update().get(
                order_no=order_no,
                deleted_at__isnull=True,
            )
            orders_by_no[order_no] = order
        order_customer_id, order_customer_snapshot, order_customer_name = model_customer_identity(order)
        assert_customer_match(
            receipt.crm_customer_id,
            receipt.crm_customer_snapshot,
            order_customer_id,
            order_customer_snapshot,
            message="收款单位与订单CRM客户不一致",
        )
        if require_crm and order.order_type != ProductionOrder.TYPE_INTERNAL and (
            bool(receipt.crm_customer_id) != bool(order_customer_id)
        ):
            raise DomainError("外部订单核销必须绑定CRM客户", code="CRM_CUSTOMER_REQUIRED")
        if order_customer_id and receipt.crm_customer_id:
            # CRM ids are authoritative, so aliases/renames do not block a
            # valid allocation.  Legacy records continue to compare names.
            pass
        elif order.customer != receipt.customer:
            raise DomainError("收款单位与订单客户不一致", code="CUSTOMER_MISMATCH")
        amount = as_decimal(item.get("amount"), "核销金额", minimum=Decimal("0.01"))
        parsed.append({
            "order": order,
            "product_no": str(item.get("productNo") or "").strip(),
            "amount": amount,
        })
        total += amount
    remaining = receipt.amount - receipt.allocated_amount
    if total > remaining:
        raise DomainError("核销总额超过收款未分配金额", code="ALLOCATION_EXCEEDED")

    products_by_order = {}
    products_by_key = {}
    available_by_key = {}
    for order in orders_by_no.values():
        products = list(order.products.select_for_update().order_by("sequence", "product_no"))
        products_by_order[order.pk] = products
        for product in products:
            products_by_key[(order.pk, product.product_no)] = product
            available_by_key[(order.pk, product.product_no)] = max(
                Decimal("0"), product.amount - product.payment_completed_amount
            )

    # Product rows reserve their exact product first.  Order-level rows then
    # consume the remaining product capacities in the same reverse product
    # order used by _apply_product_amount.  This makes mixed-scope requests
    # deterministic and prevents an order-level row from overbooking a product
    # already named by another row in this request.
    for row in parsed:
        row["product"] = products_by_key.get((row["order"].pk, row["product_no"])) if row["product_no"] else None
        if row["product_no"] and row["product"] is None:
            raise DomainError("核销产品不属于当前订单", code="INVALID_PAYMENT_PRODUCT")
        if row["product"] is None:
            continue
        key = (row["order"].pk, row["product"].product_no)
        capacity = available_by_key[key]
        if row["amount"] > capacity:
            raise DomainError("核销金额超过产品或订单剩余应收金额", code="PAYMENT_AMOUNT_EXCEEDED")
        available_by_key[key] = capacity - row["amount"]
        row["distribution"] = [(row["product"], row["amount"])]

    for row in parsed:
        if row["product"] is not None:
            continue
        remaining_amount = row["amount"]
        distribution = []
        for product in reversed(products_by_order.get(row["order"].pk, [])):
            key = (row["order"].pk, product.product_no)
            applied = min(available_by_key[key], remaining_amount)
            if applied > 0:
                distribution.append((product, applied))
                available_by_key[key] -= applied
                remaining_amount -= applied
            if remaining_amount <= 0:
                break
        if remaining_amount > 0:
            raise DomainError("核销金额超过产品或订单剩余应收金额", code="PAYMENT_AMOUNT_EXCEEDED")
        row["distribution"] = distribution

    for row in parsed:
        order = row["order"]
        product = row["product"]
        amount = row["amount"]
        allocation, created = PaymentAllocation.objects.get_or_create(
            receipt=receipt,
            order=order,
            product=product,
            defaults={"amount": amount, "allocated_by": actor_name or actor_id},
        )
        if not created:
            allocation.amount += amount
            allocation.allocated_by = actor_name or actor_id
            allocation.save()
        for target_product, target_amount in row["distribution"]:
            _apply_product_amount(order, target_product, "payment_completed_amount", target_amount)
        _sync_order_finance_status(order)
        WorkflowRecord.objects.create(
            order=order,
            step_id="payment",
            action="allocate",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"收款 {receipt.receipt_no} 核销 {amount}",
        )
    receipt.allocated_amount += total
    receipt.status = "claimed" if receipt.allocated_amount >= receipt.amount else "partial"
    receipt.save()
    return receipt


@transaction.atomic
def refund_payment_allocation(allocation_id, payload, *, actor_id="", actor_name=""):
    _require_payload(payload, "退款请求")
    # Lock the allocation, receipt, and order explicitly.  Relying on a
    # joined select_related() row lock is backend-specific and can allow two
    # refunds on different allocations of the same receipt to overwrite its
    # aggregate allocated_amount.
    allocation = PaymentAllocation.objects.select_for_update().get(pk=allocation_id)
    receipt = PaymentReceipt.objects.select_for_update().get(pk=allocation.receipt_id)
    order = ProductionOrder.objects.select_for_update().get(pk=allocation.order_id)
    product = (
        OrderProduct.objects.select_for_update().get(pk=allocation.product_id)
        if allocation.product_id
        else None
    )
    if order.deleted_at:
        raise DomainError("关联订单已移入回收站，恢复后才能退款", code="ORDER_DELETED", status=409)
    amount = as_decimal(payload.get("amount"), "退款金额", minimum=Decimal("0.01"))
    remaining = allocation.amount - allocation.refunded_amount
    if amount > remaining:
        raise DomainError("退款金额超过该笔核销可退金额", code="REFUND_AMOUNT_EXCEEDED")
    note = str(payload.get("note") or "").strip()
    if not note:
        raise DomainError("退款必须填写原因", code="REFUND_NOTE_REQUIRED")
    _apply_product_amount(order, product, "payment_completed_amount", amount, reverse=True)
    allocation.refunded_amount += amount
    allocation.refunded_by = actor_name or actor_id
    allocation.refunded_at = timezone.now()
    allocation.refund_note = note
    allocation.save()
    receipt.allocated_amount = max(Decimal("0"), receipt.allocated_amount - amount)
    receipt.status = "unclaimed" if receipt.allocated_amount == 0 else "partial"
    receipt.save(update_fields=["allocated_amount", "status"])
    _sync_order_finance_status(order)
    WorkflowRecord.objects.create(
        order=order,
        product=product,
        step_id="payment",
        action="refund",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"退款 {amount}：{note}",
        after_state={"allocationId": allocation.id, "refundedAmount": float(allocation.refunded_amount)},
    )
    return allocation


@transaction.atomic
def create_expense(payload, *, actor_id="", actor_name="", _allow_historical_subject=False):
    """Create a standalone expense after validating its configured options.

    ``_allow_historical_subject`` is intentionally private to the service
    layer.  Imported contract-stage orders may carry a subject that predates
    the current editable settings catalogue (for example ``物流运费``).  The
    order-linked compatibility path can preserve that value, while direct
    expense creation remains strict and continues to reject removed options.
    """
    _require_payload(payload, "费用请求")
    incurred_at = payload.get("incurredAt")
    try:
        incurred_at = timezone.datetime.fromisoformat(str(incurred_at)) if incurred_at else timezone.now()
        if timezone.is_naive(incurred_at):
            incurred_at = timezone.make_aware(incurred_at)
    except ValueError as exc:
        raise DomainError("费用日期格式不正确", code="INVALID_DATETIME") from exc
    category = str(payload.get("category") or "").strip()
    if not category:
        raise DomainError("费用类别不能为空", code="EXPENSE_CATEGORY_REQUIRED")
    if category not in setting_value("expense_categories", []):
        raise DomainError("费用类别不在当前设置选项中", code="INVALID_EXPENSE_CATEGORY")
    subject = str(payload.get("subject") or "").strip()
    if subject and subject not in setting_value("expense_subjects", []) and not _allow_historical_subject:
        raise DomainError("费用科目不在当前设置选项中", code="INVALID_EXPENSE_SUBJECT")
    customer = str(payload.get("customer") or payload.get("customerName") or "").strip()
    crm_customer_id, crm_customer_snapshot, crm_customer_name = normalize_customer_identity(
        payload,
        fallback_name=customer,
    )
    if crm_customer_name:
        customer = crm_customer_name
    company_entity_id, company_entity_snapshot, _company_name = _company_entity_identity(payload)
    name = str(payload.get("name") or category).strip()
    if len(name) > 255:
        raise DomainError("费用名称不能超过255个字符", code="INVALID_EXPENSE_NAME")
    return Expense.objects.create(
        expense_no=str(payload.get("expenseNo") or next_code("EXP", Expense, "expense_no")),
        name=name,
        category=category,
        subject=subject,
        customer=customer,
        crm_customer_id=crm_customer_id,
        crm_customer_snapshot=crm_customer_snapshot,
        company_entity_id=company_entity_id,
        company_entity_snapshot=company_entity_snapshot,
        sales=str(payload.get("sales") or ""),
        amount=as_decimal(payload.get("amount"), "费用金额", minimum=Decimal("0.01")),
        incurred_at=incurred_at,
        note=str(payload.get("note") or ""),
        attachments=payload.get("attachments") if isinstance(payload.get("attachments"), list) else [],
        created_by_id=actor_id,
        created_by=actor_name or actor_id,
    )


@transaction.atomic
def create_expense_with_allocations(payload, *, actor_id="", actor_name="", require_crm=False):
    _require_payload(payload, "费用请求")
    allocations = payload.get("allocations", [])
    if not isinstance(allocations, list):
        raise DomainError("分摊明细必须是数组", code="INVALID_ALLOCATION_ITEMS")
    _validate_item_rows(allocations, "分摊明细", "INVALID_ALLOCATION_ITEM")
    expense = create_expense(payload, actor_id=actor_id, actor_name=actor_name)
    if allocations:
        expense = allocate_expense(
            expense.expense_no,
            allocations,
            actor_id=actor_id,
            actor_name=actor_name,
            require_crm=require_crm,
        )
    return expense


@transaction.atomic
def update_expense(expense_no, payload, *, actor_id="", actor_name="", _allow_allocated=False):
    _require_payload(payload, "费用请求")
    expense = Expense.objects.select_for_update().get(expense_no=expense_no)
    _assert_updated_at(payload, expense, "费用记录")
    if not _allow_allocated and (expense.allocated_amount > 0 or expense.allocations.exists()):
        raise DomainError("已分摊费用不能编辑", code="EXPENSE_ALLOCATED", status=409)
    merged = {
        "name": payload.get("name", expense.name),
        "category": payload.get("category", expense.category),
        "subject": payload.get("subject", expense.subject),
        "customer": payload.get("customer", expense.customer),
        "crmCustomerId": payload.get("crmCustomerId", expense.crm_customer_id),
        "crmCustomerSnapshot": payload.get("crmCustomerSnapshot", expense.crm_customer_snapshot),
        "companyEntityId": payload.get("companyEntityId", expense.company_entity_id),
        "companyEntitySnapshot": payload.get("companyEntitySnapshot", expense.company_entity_snapshot),
        "sales": payload.get("sales", expense.sales),
        "amount": payload.get("amount", expense.amount),
        "incurredAt": payload.get("incurredAt", expense.incurred_at.isoformat()),
        "note": payload.get("note", expense.note),
        "attachments": payload.get("attachments", expense.attachments),
    }
    replacement = create_expense(merged, actor_id=actor_id, actor_name=actor_name)
    # Reuse the creation validator, then copy its normalized values back while
    # retaining the original id and audit timestamps.
    for field in (
        "name", "category", "subject", "customer", "crm_customer_id",
        "crm_customer_snapshot", "company_entity_id", "company_entity_snapshot",
        "sales", "amount", "incurred_at", "note", "attachments",
    ):
        setattr(expense, field, getattr(replacement, field))
    replacement.delete()
    expense.save()
    return expense


@transaction.atomic
def update_expense_with_allocations(
    expense_no,
    payload,
    *,
    actor_id="",
    actor_name="",
    require_crm=False,
):
    existing = Expense.objects.select_for_update().prefetch_related("allocations__order").get(expense_no=expense_no)
    existing_allocations = list(existing.allocations.all())
    locked_orders = [allocation.order for allocation in existing_allocations if allocation.order_id]
    if any(order.bonus_items.filter(settlement__status__in=["settled", "paid"]).exists() for order in locked_orders):
        raise DomainError("关联订单已提取奖金，不能修改费用分摊", code="BONUS_SETTLED_EXPENSE_FORBIDDEN", status=409)
    expense = update_expense(
        expense_no,
        payload,
        actor_id=actor_id,
        actor_name=actor_name,
        _allow_allocated=True,
    )
    if "allocations" not in payload:
        if expense.amount < expense.allocated_amount:
            raise DomainError("费用金额不能小于已分摊金额", code="ALLOCATION_EXCEEDED")
        expense.status = (
            "allocated"
            if expense.allocated_amount >= expense.amount
            else "partial" if expense.allocated_amount else "pending"
        )
        expense.save(update_fields=["status", "updated_at"])
        return expense

    allocations = payload.get("allocations")
    if not isinstance(allocations, list):
        raise DomainError("分摊明细必须是数组", code="INVALID_ALLOCATION_ITEMS")
    expense.allocations.all().delete()
    expense.allocated_amount = Decimal("0")
    expense.status = "pending"
    expense.save(update_fields=["allocated_amount", "status", "updated_at"])
    for order in locked_orders:
        if order.expenses_confirmed_at is not None:
            order.expenses_confirmed_at = None
            order.version += 1
            order.save(update_fields=["expenses_confirmed_at", "version", "updated_at"])
    if allocations:
        expense = allocate_expense(
            expense.expense_no,
            allocations,
            actor_id=actor_id,
            actor_name=actor_name,
            require_crm=require_crm,
        )
    return expense


@transaction.atomic
def delete_expense(expense_no, *, actor_id="", actor_name=""):
    expense = Expense.objects.select_for_update().prefetch_related("allocations__order").get(expense_no=expense_no)
    allocations = list(expense.allocations.all())
    orders = [allocation.order for allocation in allocations if allocation.order_id]
    if any(order.bonus_items.filter(settlement__status__in=["settled", "paid"]).exists() for order in orders):
        raise DomainError("关联订单已提取奖金，不能删除费用", code="BONUS_SETTLED_EXPENSE_FORBIDDEN", status=409)
    for allocation in allocations:
        if allocation.order:
            WorkflowRecord.objects.create(
                order=allocation.order,
                product=allocation.product,
                step_id="expense",
                action="delete",
                actor_id=actor_id,
                actor_name=actor_name,
                note=f"费用 {expense.expense_no} 已删除，撤销分摊 {allocation.amount}",
            )
            if allocation.order.expenses_confirmed_at is not None:
                allocation.order.expenses_confirmed_at = None
                allocation.order.version += 1
                allocation.order.save(update_fields=["expenses_confirmed_at", "version", "updated_at"])
    expense.delete()


@transaction.atomic
def allocate_expense(expense_no, allocations, *, actor_id="", actor_name="", require_crm=False):
    expense = Expense.objects.select_for_update().get(expense_no=expense_no)
    if not isinstance(allocations, list) or not allocations:
        raise DomainError("费用分摊明细不能为空", code="ALLOCATION_REQUIRED")
    _validate_item_rows(allocations, "费用分摊明细", "INVALID_ALLOCATION_ITEM")
    parsed = []
    total = Decimal("0")
    for item in allocations:
        target_level = str(item.get("targetLevel") or "order").strip().lower()
        if target_level == "contract":
            target_level = "order"
        if target_level not in {"salesperson", "customer", "order"}:
            raise DomainError("费用分摊精度不正确", code="INVALID_EXPENSE_TARGET_LEVEL")
        target_snapshot = item.get("targetSnapshot") if isinstance(item.get("targetSnapshot"), dict) else {}
        amount = as_decimal(item.get("amount"), "分摊金额", minimum=Decimal("0.01"))
        if target_level == "salesperson":
            target_id = str(
                item.get("targetId") or item.get("salespersonId") or item.get("salespersonUserId") or ""
            ).strip()
            if not target_id:
                raise DomainError("请选择分摊业务员", code="EXPENSE_TARGET_REQUIRED")
            employee_id, employee_name = validate_active_employee(
                target_id,
                str(target_snapshot.get("name") or item.get("salespersonName") or "").strip(),
                "分摊业务员",
            )
            parsed.append({
                "target_level": target_level,
                "target_id": employee_id,
                "target_snapshot": {"id": employee_id, "name": employee_name},
                "order": None,
                "product": None,
                "amount": amount,
            })
            total += amount
            continue
        if target_level == "customer":
            target_id = str(
                item.get("targetId") or item.get("customerId") or item.get("crmCustomerId") or ""
            ).strip()
            snapshot_id = str(
                target_snapshot.get("id") or target_snapshot.get("customerId") or ""
            ).strip()
            if not target_id:
                raise DomainError("请选择分摊客户", code="EXPENSE_TARGET_REQUIRED")
            if snapshot_id and snapshot_id != target_id:
                raise DomainError("分摊客户编号与快照不一致", code="CRM_CUSTOMER_MISMATCH", status=409)
            parsed.append({
                "target_level": target_level,
                "target_id": target_id,
                "target_snapshot": {**target_snapshot, "id": target_id, "customerId": target_id},
                "order": None,
                "product": None,
                "amount": amount,
            })
            total += amount
            continue

        order_no = str(item.get("orderNo") or item.get("targetId") or "").strip()
        order = ProductionOrder.objects.select_for_update().get(
            order_no=order_no,
            deleted_at__isnull=True,
        )
        expense_customer_id, expense_customer_snapshot, _ = model_customer_identity(expense)
        order_customer_id, order_customer_snapshot, _ = model_customer_identity(order)
        assert_customer_match(
            expense_customer_id,
            expense_customer_snapshot,
            order_customer_id,
            order_customer_snapshot,
            message="费用与订单CRM客户不一致",
        )
        if require_crm and order.order_type != ProductionOrder.TYPE_INTERNAL and (
            bool(expense_customer_id) != bool(order_customer_id)
        ):
            raise DomainError("外部订单分摊费用必须绑定CRM客户", code="CRM_CUSTOMER_REQUIRED")
        # Legacy expenses historically could be distributed across orders with
        # different display names.  Once both records carry CRM ids, the id
        # comparison above is the authoritative cross-customer guard.
        if order.bonus_items.filter(settlement__status__in=["settled", "paid"]).exists():
            raise DomainError(
                f"订单 {order.order_no} 已提取奖金，不能再分摊费用",
                code="BONUS_SETTLED_EXPENSE_FORBIDDEN",
                status=409,
            )
        product = None
        if item.get("productNo"):
            product = order.products.filter(product_no=item.get("productNo")).first()
            if not product:
                raise DomainError("费用分摊产品不属于当前订单", code="INVALID_EXPENSE_PRODUCT")
        parsed.append({
            "target_level": "order",
            "target_id": order.order_no,
            "target_snapshot": {
                "orderNo": order.order_no,
                "projectName": order.title,
                "customer": order.customer,
                "crmCustomerId": order.crm_customer_id,
            },
            "order": order,
            "product": product,
            "amount": amount,
        })
        total += amount
    if total > expense.amount - expense.allocated_amount:
        raise DomainError("分摊总额超过费用未分摊金额", code="ALLOCATION_EXCEEDED")
    for row in parsed:
        order = row["order"]
        product = row["product"]
        amount = row["amount"]
        allocation, created = ExpenseAllocation.objects.get_or_create(
            expense=expense,
            target_level=row["target_level"],
            target_id=row["target_id"],
            order=order,
            product=product,
            defaults={
                "target_snapshot": row["target_snapshot"],
                "amount": amount,
                "allocated_by": actor_name or actor_id,
            },
        )
        if not created:
            allocation.amount += amount
            allocation.target_snapshot = row["target_snapshot"]
            allocation.allocated_by = actor_name or actor_id
            allocation.save()
        if order:
            WorkflowRecord.objects.create(
                order=order,
                step_id="expense",
                action="allocate",
                actor_id=actor_id,
                actor_name=actor_name,
                note=f"费用 {expense.expense_no} 分摊 {amount}",
            )
            if order.expenses_confirmed_at is not None:
                order.expenses_confirmed_at = None
                order.version += 1
                order.save(update_fields=["expenses_confirmed_at", "version", "updated_at"])
    expense.allocated_amount += total
    expense.status = (
        "allocated"
        if expense.allocated_amount >= expense.amount
        else "partial" if expense.allocated_amount else "pending"
    )
    expense.save()
    return expense


@transaction.atomic
def register_order_expense(order_no, payload, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.select_for_update().get(
        order_no=order_no,
        deleted_at__isnull=True,
    )
    order_crm_id, order_crm_snapshot, _ = model_customer_identity(order)
    is_internal_order = str(order.order_type or "").strip().lower() in {"internal", "内部", "内部订单"}
    legacy_contract_order = (
        str(order.stage or "").strip().lower() == ProductionOrder.STAGE_CONTRACT
        and str(order.current_step or "").strip().lower() == ProductionOrder.STEP_CONTRACT
    )
    # A contract-stage compatibility row is only allowed to append a
    # historical, explicitly identified expense.  Requiring a non-empty
    # subject prevents a plain ORM row that merely inherited the model's
    # ``contract`` defaults from becoming an unbound write path.
    historical_subject = str(payload.get("subject") or "").strip()
    allow_historical_expense = legacy_contract_order and bool(historical_subject)
    if not is_internal_order and not order_crm_id and not allow_historical_expense:
        raise DomainError(
            "外部订单登记费用必须绑定CRM客户",
            code="CRM_CUSTOMER_REQUIRED",
        )
    expense_payload = {
        **payload,
        "customer": order.customer,
        "sales": order.sales,
        "note": str(payload.get("note") or f"订单 {order.order_no} 节点登记费用"),
    }
    if order_crm_id and not expense_payload.get("crmCustomerId") and not expense_payload.get("crmCustomerSnapshot"):
        expense_payload["crmCustomerId"] = order_crm_id
        expense_payload["crmCustomerSnapshot"] = order_crm_snapshot
    expense = create_expense(
        expense_payload,
        actor_id=actor_id,
        actor_name=actor_name,
        _allow_historical_subject=allow_historical_expense,
    )
    allocate_expense(expense.expense_no, [{
        "orderNo": order.order_no,
        "productNo": payload.get("productNo") or "",
        "amount": expense.amount,
    }], actor_id=actor_id, actor_name=actor_name, require_crm=True)
    return Expense.objects.prefetch_related("allocations__order", "allocations__product").get(pk=expense.pk)


@transaction.atomic
def confirm_order_expenses(order_no, *, actor_id="", actor_name="", note=""):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    if Expense.objects.filter(allocations__order=order).exclude(status="allocated").exists():
        raise DomainError("订单仍有关联费用尚未全部分摊", code="EXPENSE_ALLOCATION_INCOMPLETE", status=409)
    if order.shipments.filter(fee_owner__in=["我方承担", "供方承担"], freight_amount__isnull=True).exists():
        raise DomainError("存在我方承担但未登记金额的运费", code="FREIGHT_INCOMPLETE", status=409)
    contract = getattr(order, "contract", None)
    if contract and contract.fees.filter(owner="我方承担", amount__isnull=True).exists():
        raise DomainError("合同中我方承担费用预算尚未补齐", code="CONTRACT_FEE_INCOMPLETE", status=409)
    order.expenses_confirmed_at = timezone.now()
    order.version += 1
    order.save(update_fields=["expenses_confirmed_at", "version", "updated_at"])
    WorkflowRecord.objects.create(
        order=order,
        step_id="expense",
        action="confirm",
        actor_id=actor_id,
        actor_name=actor_name,
        note=note or "订单费用登记确认完成",
    )
    return order


def _reward_rates():
    raw = BusinessSetting.objects.filter(key="reward_rates").values_list("value", flat=True).first() or {}
    return {
        "salesRate": Decimal(str(raw.get("sales", 1.2))),
        "ownRate": Decimal(str(raw.get("ownProduct", 2))),
        "profitRate": Decimal(str(raw.get("netProfit", 5))),
    }


def _eligible_bonus_orders(sales="", period_start=None, period_end=None, orders=None):
    orders = (orders if orders is not None else ProductionOrder.objects.all()).filter(
        stage="done", deleted_at__isnull=True,
    ).prefetch_related("products")
    if sales:
        orders = orders.filter(sales=sales)
    if period_start:
        orders = orders.filter(completed_at__date__gte=period_start)
    if period_end:
        orders = orders.filter(completed_at__date__lte=period_end)
    return orders.exclude(bonus_items__settlement__status__in=["settled", "paid"]).distinct()


def _bonus_unsettled_orders(sales="", orders=None):
    """Return the complete unsettled order pool used by the bonus tabs.

    The prototype exposes three different order views: all unsettled orders,
    orders that have not reached archive yet, and archived orders that can be
    settled.  The old API only returned the last projection, which made the
    first two tabs impossible to reproduce in Vue.  Keep this query separate
    from ``_eligible_bonus_orders`` because period filters apply to settlement
    calculations, not to the operational backlog tabs.
    """
    queryset = orders if orders is not None else ProductionOrder.objects.all()
    queryset = queryset.filter(deleted_at__isnull=True).exclude(stage="void")
    if sales:
        queryset = queryset.filter(sales=sales)
    return queryset.exclude(
        bonus_items__settlement__status__in=["settled", "paid"],
    ).distinct().prefetch_related("products")


def _bonus_order_values(order, rates):
    sales_amount = _order_target_amount(order)
    product_cost = sum((item.quantity * item.cost_price for item in order.products.all()), Decimal("0"))
    cost_amount = max(order.cost_amount, product_cost)
    expense_amount = ExpenseAllocation.objects.filter(order=order).aggregate(total=Sum("amount"))["total"] or Decimal("0")
    tax_excluded_sales = sales_amount / Decimal("1.13")
    tax_excluded_cost = cost_amount / Decimal("1.13")
    # Keep the raw profitability measures alongside the existing floored
    # ``netProfitAmount`` used for bonus calculation.  The prototype exposes
    # both gross profit and net profit in its order table; callers need the
    # pre-expense gross value even when expenses make net profit negative.
    gross_profit = tax_excluded_sales - tax_excluded_cost
    net_profit_before_floor = gross_profit - expense_amount
    own_factory_amount = sum(
        (item.quantity * item.cost_price / Decimal("1.13") for item in order.products.all() if item.product_type == "standard"),
        Decimal("0"),
    )
    sales_bonus = tax_excluded_sales * rates["salesRate"] / 100
    own_bonus = own_factory_amount * rates["ownRate"] / 100
    net_profit = max(Decimal("0"), net_profit_before_floor)
    profit_bonus = net_profit * rates["profitRate"] / 100
    return {
        "salesAmount": sales_amount,
        "costAmount": cost_amount,
        "taxExcludedSalesAmount": tax_excluded_sales,
        "taxExcludedCostAmount": tax_excluded_cost,
        "grossProfitAmount": gross_profit,
        "netProfitBeforeFloorAmount": net_profit_before_floor,
        "expenseAmount": expense_amount,
        "ownFactoryAmount": own_factory_amount,
        "netProfitAmount": net_profit,
        "salesBonus": sales_bonus,
        "ownProductBonus": own_bonus,
        "netProfitBonus": profit_bonus,
        "totalBonus": sales_bonus + own_bonus + profit_bonus,
    }


def _bonus_order_row(order, rates):
    """Serialize one order for every bonus order projection."""
    values = _bonus_order_values(order, rates)
    return {
        "orderNo": order.order_no,
        "title": order.title,
        "customer": order.customer,
        "crmCustomerId": str(order.crm_customer_id or ""),
        "sales": order.sales,
        "stage": order.stage,
        "stageLabel": order.get_stage_display(),
        "currentStep": order.current_step,
        "currentStepLabel": order.get_current_step_display(),
        "completedAt": order.completed_at.isoformat() if order.completed_at else "",
        "createdAt": order.created_at.isoformat() if order.created_at else "",
        "status": "settle" if order.stage == ProductionOrder.STAGE_DONE else "unreached",
        "statusLabel": "已归档，可结算" if order.stage == ProductionOrder.STAGE_DONE else order.get_stage_display(),
        **{key: float(value) for key, value in values.items()},
    }


def _bonus_expense_entries(sales="", orders=None):
    """Project expense records relevant to the selected salesperson.

    An expense can be linked to a sales person directly, or only through one
    or more order allocations.  For an allocation-backed row we report the
    amount belonging to the selected order scope, avoiding cross-customer or
    cross-sales leakage in the CRM handoff view.
    """
    order_queryset = orders if orders is not None else ProductionOrder.objects.all()
    order_ids = set(order_queryset.values_list("order_no", flat=True))
    expense_queryset = Expense.objects.prefetch_related("allocations__order")
    if sales:
        expense_queryset = expense_queryset.filter(
            models.Q(sales=sales) | models.Q(allocations__order__sales=sales)
        ).distinct()
    rows = []
    for expense in expense_queryset:
        allocations = [
            allocation for allocation in expense.allocations.all()
            if allocation.order_id in order_ids
            and (not sales or allocation.order.sales == sales)
        ]
        direct_match = not sales or expense.sales == sales
        if not direct_match and not allocations:
            continue
        amount = (
            sum((allocation.amount for allocation in allocations), Decimal("0"))
            if allocations and not direct_match
            else expense.amount
        )
        if amount <= 0:
            continue
        rows.append({
            "expenseNo": expense.expense_no,
            "date": expense.incurred_at.isoformat() if expense.incurred_at else "",
            "category": expense.category,
            "subject": expense.subject,
            "customer": expense.customer,
            "crmCustomerId": str(expense.crm_customer_id or ""),
            "sales": expense.sales or (allocations[0].order.sales if allocations else ""),
            "amount": float(amount),
            "allocatedAmount": float(expense.allocated_amount),
            "remainingAmount": float(max(Decimal("0"), expense.amount - expense.allocated_amount)),
            "status": expense.status,
            "statusLabel": expense.get_status_display(),
            "note": expense.note,
            "source": "费用管理" if direct_match else "订单费用分摊",
            "orders": [allocation.order_id for allocation in allocations],
        })
    rows.sort(key=lambda item: (item.get("date") or "", item.get("expenseNo") or ""), reverse=True)
    return rows


def bonus_summary(
    sales="",
    period_start=None,
    period_end=None,
    *,
    orders=None,
    selected_order_nos=None,
):
    rates = _reward_rates()
    all_queryset = _bonus_unsettled_orders(sales, orders=orders)
    unreached_queryset = all_queryset.exclude(stage=ProductionOrder.STAGE_DONE)
    eligible_queryset = _eligible_bonus_orders(sales, period_start, period_end, orders=orders)
    if selected_order_nos is not None:
        selected = {
            str(order_no).strip()
            for order_no in selected_order_nos
            if str(order_no).strip()
        }
        eligible_queryset = eligible_queryset.filter(order_no__in=selected)
    eligible_orders = list(eligible_queryset)
    all_orders = list(all_queryset)
    unreached_orders = list(unreached_queryset)
    rows = [(order, _bonus_order_values(order, rates)) for order in eligible_orders]

    def total(key):
        return sum((values[key] for _, values in rows), Decimal("0"))

    return {
        "sales": sales,
        "orderCount": len(eligible_orders),
        # ``eligibleOrders`` is retained for existing clients. The explicit
        # projections below mirror the prototype's 全部 / 未达成 / 可结算 /
        # 费用列表 tabs and are additive API fields.
        "eligibleOrders": [_bonus_order_row(order, rates) for order in eligible_orders],
        "allOrders": [_bonus_order_row(order, rates) for order in all_orders],
        "unreachedOrders": [_bonus_order_row(order, rates) for order in unreached_orders],
        "expenseEntries": _bonus_expense_entries(sales, orders=orders),
        "salesAmount": float(total("salesAmount")),
        "costAmount": float(total("costAmount")),
        # Keep both tax-inclusive source amounts (used by the settlement
        # schema) and the tax-excluded profitability figures shown by the
        # prototype bonus board.  These additive keys let clients render the
        # same columns without reimplementing the tax rule.
        "taxExcludedSalesAmount": float(total("taxExcludedSalesAmount")),
        "taxExcludedCostAmount": float(total("taxExcludedCostAmount")),
        "grossProfitAmount": float(total("grossProfitAmount")),
        "expenseAmount": float(total("expenseAmount")),
        "netProfitBeforeFloorAmount": float(total("netProfitBeforeFloorAmount")),
        "netProfitAmount": float(total("netProfitAmount")),
        "ownFactoryAmount": float(total("ownFactoryAmount")),
        "salesBonus": float(total("salesBonus")),
        "ownProductBonus": float(total("ownProductBonus")),
        "netProfitBonus": float(total("netProfitBonus")),
        "totalBonus": float(total("totalBonus")),
        "rates": {key: float(value) for key, value in rates.items()},
    }


def simulate_bonus_settlement(
    *,
    sales="",
    period_start=None,
    period_end=None,
    selected_order_nos=None,
    orders=None,
):
    """Calculate a bonus settlement without creating or mutating records.

    The formal settlement path intentionally remains separate because it
    freezes the current rate snapshot and claims the selected orders.  This
    helper only reuses the same eligibility and calculation code so the
    preview cannot drift from the eventual settlement result.
    """
    sales = str(sales or "").strip()
    if not sales:
        raise DomainError("模拟结算必须先选择业务员", code="BONUS_SALES_REQUIRED")
    if not period_start or not period_end or period_start > period_end:
        raise DomainError("结算周期无效", code="INVALID_BONUS_PERIOD")
    if selected_order_nos is not None and not isinstance(selected_order_nos, (list, tuple, set)):
        raise DomainError("模拟结算订单范围格式不正确", code="INVALID_BONUS_ORDERS")
    summary = bonus_summary(
        sales,
        period_start,
        period_end,
        orders=orders,
        selected_order_nos=selected_order_nos,
    )
    return {
        **summary,
        "simulation": True,
        "selectedOrderNos": [item["orderNo"] for item in summary["eligibleOrders"]],
    }


@transaction.atomic
def create_bonus_settlement(payload, *, actor_id="", actor_name=""):
    sales = str(payload.get("sales") or "").strip()
    reviewer = str(payload.get("reviewer") or "").strip()
    if not sales or not reviewer:
        raise DomainError("提成结算必须填写业务员和审核人", code="BONUS_FIELDS_REQUIRED")
    period_start = parse_date(payload.get("periodStart"), "结算开始日期")
    period_end = parse_date(payload.get("periodEnd"), "结算结束日期")
    if not period_start or not period_end or period_start > period_end:
        raise DomainError("结算周期无效", code="INVALID_BONUS_PERIOD")
    selected = payload.get("orderNos")
    if not isinstance(selected, list) or not selected:
        raise DomainError("至少选择一个待结算订单", code="BONUS_ORDERS_REQUIRED")
    selected_order_nos = set(selected)
    orders = list(
        ProductionOrder.objects.select_for_update()
        .filter(order_no__in=selected_order_nos)
        .prefetch_related("products")
    )
    eligible_order_nos = set(
        _eligible_bonus_orders(sales, period_start, period_end)
        .filter(order_no__in=selected_order_nos)
        .values_list("order_no", flat=True)
    )
    if len(orders) != len(selected_order_nos) or eligible_order_nos != selected_order_nos:
        raise DomainError("包含不可结算、已结算或不属于该业务员的订单", code="INVALID_BONUS_ORDER", status=409)
    rates = _reward_rates()
    rows = [(order, _bonus_order_values(order, rates)) for order in orders]

    def total(key):
        return sum((values[key] for _, values in rows), Decimal("0"))

    settlement = BonusSettlement.objects.create(
        settlement_no=str(payload.get("settlementNo") or next_code("BONUS", BonusSettlement, "settlement_no")),
        sales=sales,
        period_start=period_start,
        period_end=period_end,
        status="settled",
        sales_amount=total("salesAmount"),
        cost_amount=total("costAmount"),
        own_factory_amount=total("ownFactoryAmount"),
        expense_amount=total("expenseAmount"),
        sales_bonus=total("salesBonus"),
        own_product_bonus=total("ownProductBonus"),
        net_profit_bonus=total("netProfitBonus"),
        total_bonus=total("totalBonus"),
        rate_snapshot={key: float(value) for key, value in rates.items()},
        reviewer=reviewer,
        settled_at=timezone.now(),
        note=str(payload.get("note") or ""),
    )
    for order, values in rows:
        BonusSettlementItem.objects.create(
            settlement=settlement,
            order=order,
            order_label=f"{order.order_no} {order.title}",
            amount=values["salesAmount"],
            cost_amount=values["costAmount"],
            expense_amount=values["expenseAmount"],
            own_factory_amount=values["ownFactoryAmount"],
            net_profit_amount=values["netProfitAmount"],
            sales_bonus=values["salesBonus"],
            own_product_bonus=values["ownProductBonus"],
            net_profit_bonus=values["netProfitBonus"],
        )
        WorkflowRecord.objects.create(
            order=order,
            step_id="archive",
            action="bonus_settle",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"纳入提成结算 {settlement.settlement_no}",
        )
    return settlement


@transaction.atomic
def pay_bonus_settlement(settlement_no, payload, *, actor_id="", actor_name=""):
    settlement = BonusSettlement.objects.select_for_update().prefetch_related("items__order").get(settlement_no=settlement_no)
    if settlement.status != "settled":
        raise DomainError("只有已结算记录可以登记发放", code="BONUS_NOT_SETTLED", status=409)
    reference = str(payload.get("paymentReference") or "").strip()
    if not reference:
        raise DomainError("提成发放必须填写凭证或流水号", code="BONUS_PAYMENT_REFERENCE_REQUIRED")
    settlement.status = "paid"
    settlement.paid_at = timezone.now()
    settlement.paid_by = actor_name or actor_id
    settlement.payment_reference = reference
    settlement.save()
    for item in settlement.items.all():
        if item.order:
            WorkflowRecord.objects.create(
                order=item.order,
                step_id="archive",
                action="bonus_pay",
                actor_id=actor_id,
                actor_name=actor_name,
                note=f"提成结算 {settlement.settlement_no} 已发放，凭证 {reference}",
                after_state={"settlementNo": settlement.settlement_no, "status": "paid"},
            )
    return settlement
