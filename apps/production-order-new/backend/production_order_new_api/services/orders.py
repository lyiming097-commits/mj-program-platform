from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db import models, transaction
from django.db.models import Max, Q, Sum
from django.utils import timezone

from ..models import OrderProduct, ProductSplitItem, ProductionOrder, StageExecutionBatch, WorkflowRecord, WorkflowStage, WorkshopTask
from . import DomainError
from .codes import next_code
from .crm_customers import model_customer_identity, normalize_customer_identity
from .settings import contract_signing_unit_options, setting_value, validate_contract_product_type, validate_setting_option, workshop_capacity_snapshot


PRODUCT_STEPS = ["pending", "purchase", "assembly", "quality", "warehouse", "shipped", "delivered"]
ORDER_STEPS = ["contract", "pending", "purchase", "assembly", "quality", "warehouse", "shipping", "invoice", "payment", "expense", "archive"]
ROLE_DEFAULT_ACTORS = {
    "sales": "张敏",
    "handler": "李强",
    "production": "周工",
    "finance": "王会计",
    "manager": "陈总",
}
EXECUTION_ACTIONS = {
    "inventory_call": "库存调用",
    "purchase_order": "采购下单",
    "purchase_arrival": "采购到货",
    "workshop_production": "车间生产",
    "assembly_delivery": "装配交付",
    "inspection": "检验",
    "warehouse_entry": "入库",
}
WORKSHOP_NAMES = {"sheet": "钣金加工", "wood": "木工加工", "assembly": "装配"}
ARCHIVE_EVIDENCE_KEYS = ("contract", "inspection", "logistics", "invoice", "payment", "acceptance")

# ``makeBuy`` is carried in the product's structured customization payload
# because the production product model intentionally keeps commercial and
# execution fields separate.  Keep the source vocabulary tolerant of older
# clients that used ``source``/``ownership`` while treating only explicit
# supply markers as a reason to suppress an in-house workshop task.
_EXTERNAL_SUPPLY_MARKERS = (
    "外购",
    "外采",
    "外协",
    "供应商",
    "库存",
    "purchased",
    "purchase",
    "outsourc",
    "subcontract",
    "stock",
)
_IN_HOUSE_SUPPLY_MARKERS = ("自制", "自有", "内部产品库", "in-house", "make")


def _is_external_supply(value):
    """Return whether a legacy/source value explicitly means no production."""
    text = str(value or "").strip().lower()
    if not text:
        return False
    return any(marker in text for marker in _EXTERNAL_SUPPLY_MARKERS)


def workshop_production_target(product, split_item=None):
    """Whether an execution target should receive an in-house task.

    Empty/unknown source values remain compatible with historical rows where
    process hours were the only source of truth.  Explicit external supply
    markers, including a temporary external split item, always suppress the
    derived task.
    """
    if split_item is not None:
        if str(getattr(split_item, "category", "") or "").strip().lower() == "external":
            return False
        if _is_external_supply(getattr(split_item, "source", "")):
            return False
    custom = getattr(product, "custom_requirements", {})
    custom = custom if isinstance(custom, dict) else {}
    for key in (
        "makeBuy",
        "make_buy",
        "ownership",
        "sourceType",
        "supplyType",
        "supplyMode",
        "source",
    ):
        if _is_external_supply(custom.get(key)):
            return False
    return True


def _derived_task_key(product, split_item, workshop):
    scope = split_item.split_no if split_item else "product"
    return f"split:{product.product_no}:{scope}:{workshop}"


def _validate_derived_task_change(task, *, quantity, unit, hours, process_name, removing=False):
    changed = (
        removing
        or task.quantity != quantity
        or task.unit != unit
        or task.standard_hours != hours
        or task.process_name != process_name
    )
    if changed and (task.status != "queued" or task.reservations.exclude(status="released").exists()):
        raise DomainError(
            f"车间任务 {task.task_no} 已预约或已开始，不能修改对应拆单工时或删除拆单项",
            code="DERIVED_WORKSHOP_TASK_LOCKED",
            status=409,
        )


def sync_derived_workshop_tasks(order, product, split_item, *, actor_id="", actor_name=""):
    process_hours = split_item.process_hours if split_item else product.process_hours
    quantity = split_item.quantity if split_item else product.quantity
    unit = split_item.unit if split_item else product.unit
    name = split_item.name if split_item else product.name
    production_target = workshop_production_target(product, split_item)
    active_keys = []
    for workshop, process_name in WORKSHOP_NAMES.items():
        # Keep the source decision at the same projection boundary as process
        # hours. This also removes a previously-derived task when an editable
        # product is changed from self-made to purchased before acceptance.
        hours = as_decimal(
            process_hours.get(workshop) or 0,
            f"{process_name}工时",
        ) if production_target else Decimal("0")
        key = _derived_task_key(product, split_item, workshop)
        task = WorkshopTask.objects.select_for_update().filter(derivation_key=key).first()
        if hours <= 0:
            if task:
                _validate_derived_task_change(task, quantity=quantity, unit=unit, hours=hours, process_name=f"{name}·{process_name}", removing=True)
                task.delete()
            continue
        active_keys.append(key)
        full_process_name = f"{name}·{process_name}"
        if task:
            _validate_derived_task_change(task, quantity=quantity, unit=unit, hours=hours, process_name=full_process_name)
            capacity_inputs_changed = task.quantity != quantity or task.standard_hours != hours
            task.order = order
            task.product = product
            task.split_item = split_item
            task.quantity = quantity
            task.unit = unit
            task.standard_hours = hours
            task.process_name = full_process_name
            task.owner = split_item.owner if split_item else product.order.owner
            task.detail = {
                **task.detail,
                "derivedFrom": "split" if split_item else "product",
                "sourceProcessHours": process_hours,
                "capacitySnapshot": (
                    workshop_capacity_snapshot(workshop, hours, quantity)
                    if capacity_inputs_changed or not task.detail.get("capacitySnapshot")
                    else task.detail["capacitySnapshot"]
                ),
            }
            task.save()
            continue
        position = WorkshopTask.objects.filter(workshop=workshop).aggregate(max=Max("queue_position"))["max"] or 0
        WorkshopTask.objects.create(
            task_no=next_code("WS", WorkshopTask, "task_no"),
            derivation_key=key,
            order=order,
            product=product,
            split_item=split_item,
            workshop=workshop,
            process_name=full_process_name,
            priority=100,
            queue_position=position + 1,
            quantity=quantity,
            unit=unit,
            standard_hours=hours,
            owner=split_item.owner if split_item else order.owner,
            detail={
                "derivedFrom": "split" if split_item else "product",
                "sourceProcessHours": process_hours,
                "capacitySnapshot": workshop_capacity_snapshot(workshop, hours, quantity),
                "createdBy": actor_name or actor_id,
            },
        )
    return active_keys


def as_decimal(value, field, *, minimum=Decimal("0")):
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise DomainError(f"{field}格式不正确", code="INVALID_NUMBER") from exc
    # Decimal accepts special values such as NaN and Infinity.  They cannot
    # be persisted safely and comparisons against NaN raise InvalidOperation,
    # which would otherwise escape as a 500 response from the API.
    if not result.is_finite():
        raise DomainError(f"{field}格式不正确", code="INVALID_NUMBER")
    try:
        below_minimum = result < minimum
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise DomainError(f"{field}格式不正确", code="INVALID_NUMBER") from exc
    if below_minimum:
        raise DomainError(f"{field}不能小于{minimum}", code="INVALID_NUMBER")
    return result


def parse_date(value, field):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise DomainError(f"{field}必须使用 YYYY-MM-DD 格式", code="INVALID_DATE") from exc


def parse_datetime(value, field):
    if not value:
        return None
    try:
        result = timezone.datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise DomainError(f"{field}格式不正确", code="INVALID_DATETIME") from exc
    return timezone.make_aware(result) if timezone.is_naive(result) else result


def _clean_snapshot_text(value):
    return str(value or "").strip()


def _payload_has_crm_customer_reference(payload):
    """Return whether a payload carries a non-empty CRM customer id."""
    if not isinstance(payload, dict):
        return False
    if _clean_snapshot_text(payload.get("crmCustomerId")):
        return True
    candidates = [payload.get("crmCustomerSnapshot"), payload.get("crmCustomer")]
    extra = payload.get("extra")
    if isinstance(extra, dict):
        if _clean_snapshot_text(extra.get("crmCustomerId")):
            return True
        candidates.extend([extra.get("crmCustomerSnapshot"), extra.get("crmCustomer")])
    for value in candidates:
        if isinstance(value, dict) and _clean_snapshot_text(
            value.get("id") or value.get("customerId") or value.get("customer_id")
        ):
            return True
    return False


def _normalize_crm_customer_snapshot(payload, *, crm_project_snapshot=None):
    """Normalize the CRM customer identity attached to an order.

    The display name is intentionally copied into ``ProductionOrder.customer``
    for reporting and historical documents.  All new CRM-originated orders
    also retain the immutable CRM id and a bounded snapshot so a later CRM
    rename does not rewrite the order's historical invoice/contract context.
    Legacy/internal orders may omit this block.
    """
    raw = payload.get("crmCustomerSnapshot") or payload.get("crmCustomer")
    if not isinstance(raw, dict):
        raw = {}
    customer_id = _clean_snapshot_text(
        payload.get("crmCustomerId")
        or raw.get("id")
        or raw.get("customerId")
    )
    project_id = _clean_snapshot_text(
        (crm_project_snapshot or {}).get("customerId")
    )
    if project_id and customer_id and project_id != customer_id:
        raise DomainError(
            "CRM客户与CRM项目不一致",
            code="CRM_CUSTOMER_PROJECT_MISMATCH",
        )
    customer_id = customer_id or project_id
    source_type = _clean_snapshot_text(payload.get("orderSource") or payload.get("sourceType"))
    if source_type in {"crm_project", "crmProject", "crm"} and not customer_id:
        raise DomainError("CRM项目订单必须绑定CRM客户", code="CRM_CUSTOMER_REQUIRED")
    if not customer_id and not raw:
        return {}

    # Keep only the fields that are useful to production order documents.  A
    # hard length bound prevents a copied CRM payload from bloating the order
    # row and makes the snapshot safe to expose to downstream modules.
    text_fields = (
        "name", "shortName", "fullName", "taxNumber", "bankName", "bankAccount",
        "businessAddress", "businessPhone", "industry", "categoryLevel1",
        "categoryLevel2", "province", "city", "address", "contact", "phone",
        "level", "remark", "owner", "ownerUserId", "department", "departmentId",
    )
    snapshot = {"source": "crm", "id": customer_id, "customerId": customer_id}
    for field in text_fields:
        value = _clean_snapshot_text(raw.get(field))
        if value:
            snapshot[field] = value[:512]
    if not snapshot.get("name"):
        fallback_name = _clean_snapshot_text(
            # A CRM project snapshot is authoritative for project-originated
            # orders.  Do not let a stale/free-text browser field overwrite its
            # customer display name when the customer reference is present.
            (crm_project_snapshot or {}).get("customerName") or payload.get("customer")
        )
        if fallback_name:
            snapshot["name"] = fallback_name[:255]
    if not snapshot.get("name"):
        raise DomainError("CRM客户快照缺少客户名称", code="CRM_CUSTOMER_SNAPSHOT_INVALID")
    snapshot["snapshotAt"] = _clean_snapshot_text(raw.get("snapshotAt")) or timezone.now().isoformat()
    return snapshot


def _normalize_crm_project_snapshot(payload):
    source_type = _clean_snapshot_text(payload.get("orderSource") or payload.get("sourceType"))
    raw = payload.get("crmProjectSnapshot") or payload.get("crmProject")
    opportunity_id = _clean_snapshot_text(payload.get("crmOpportunityId"))
    if isinstance(raw, dict):
        opportunity_id = opportunity_id or _clean_snapshot_text(raw.get("opportunityId") or raw.get("id"))
    if source_type not in {"crm_project", "crmProject", "crm"} and not opportunity_id and not raw:
        return {}
    if not isinstance(raw, dict):
        raise DomainError("CRM项目下单必须包含项目快照", code="CRM_PROJECT_REQUIRED")
    if not opportunity_id:
        raise DomainError("CRM项目编号不能为空", code="CRM_PROJECT_REQUIRED")
    customer = raw.get("customer")
    customer = customer if isinstance(customer, dict) else {}
    name = _clean_snapshot_text(raw.get("opportunityName") or raw.get("name"))
    customer_id = _clean_snapshot_text(
        raw.get("customerId")
        or raw.get("customer_id")
        or customer.get("id")
        or customer.get("customerId")
        or customer.get("customer_id")
    )
    customer_name = _clean_snapshot_text(
        raw.get("customerName")
        or raw.get("customer_name")
        or (raw.get("customer") if isinstance(raw.get("customer"), str) else "")
        or customer.get("name")
        or customer.get("fullName")
        or customer.get("shortName")
    )
    customer_short_name = _clean_snapshot_text(
        raw.get("customerShortName")
        or raw.get("customer_short_name")
        or customer.get("shortName")
        or customer.get("short_name")
    )
    customer_full_name = _clean_snapshot_text(
        raw.get("customerFullName")
        or raw.get("customer_full_name")
        or customer.get("fullName")
        or customer.get("full_name")
    )
    if not name or not customer_name:
        raise DomainError("CRM项目快照缺少项目名称或客户", code="CRM_PROJECT_SNAPSHOT_INVALID")
    return {
        "source": "crm",
        "opportunityId": opportunity_id,
        "opportunityName": name,
        "customerId": customer_id,
        "customerName": customer_name,
        "customerShortName": customer_short_name,
        "customerFullName": customer_full_name,
        "stage": _clean_snapshot_text(raw.get("stage")),
        "status": _clean_snapshot_text(raw.get("status")),
        "ownerId": _clean_snapshot_text(raw.get("ownerId") or raw.get("ownerUserId")),
        "owner": _clean_snapshot_text(raw.get("owner")),
        "amount": float(as_decimal(raw.get("amount") or 0, "CRM项目金额")),
        "totalAmount": float(as_decimal(raw.get("totalAmount") or raw.get("amount") or 0, "CRM项目总金额")),
        "expectedCloseDate": _clean_snapshot_text(raw.get("expectedCloseDate")),
        "contractSigningDate": _clean_snapshot_text(raw.get("contractSigningDate")),
        "expectedCompletionStartDate": _clean_snapshot_text(raw.get("expectedCompletionStartDate")),
        "expectedCompletionEndDate": _clean_snapshot_text(raw.get("expectedCompletionEndDate")),
        "snapshotAt": _clean_snapshot_text(raw.get("snapshotAt")) or timezone.now().isoformat(),
    }


def _normalize_crm_contract_snapshot(payload, *, crm_project_snapshot):
    raw = payload.get("crmContractSnapshot") or payload.get("crmContract")
    if not raw:
        return {}
    if not crm_project_snapshot:
        raise DomainError("CRM合同必须关联CRM项目", code="CRM_PROJECT_REQUIRED")
    if not isinstance(raw, dict):
        raise DomainError("CRM订单合同快照格式不正确", code="CRM_CONTRACT_REQUIRED")
    contract_id = _clean_snapshot_text(payload.get("crmContractId") or raw.get("contractId") or raw.get("id"))
    opportunity_id = _clean_snapshot_text(raw.get("opportunityId") or crm_project_snapshot.get("opportunityId"))
    if not contract_id:
        raise DomainError("CRM订单合同编号不能为空", code="CRM_CONTRACT_REQUIRED")
    if opportunity_id != crm_project_snapshot.get("opportunityId"):
        raise DomainError("CRM合同不属于当前CRM项目", code="CRM_CONTRACT_PROJECT_MISMATCH")
    return {
        "source": "crm",
        "contractId": contract_id,
        "opportunityId": opportunity_id,
        "contractNo": _clean_snapshot_text(raw.get("contractNo")),
        "name": _clean_snapshot_text(raw.get("name") or crm_project_snapshot.get("opportunityName")),
        "status": _clean_snapshot_text(raw.get("status")),
        "contractType": _clean_snapshot_text(raw.get("contractType")),
        "ourAmount": float(as_decimal(raw.get("ourAmount") or raw.get("contractAmount") or 0, "CRM合同金额")),
        "totalAmount": float(as_decimal(raw.get("totalAmount") or raw.get("projectTotalAmount") or 0, "CRM项目总金额")),
        "signingDate": _clean_snapshot_text(raw.get("signingDate") or raw.get("contractSigningDate")),
        "snapshotAt": _clean_snapshot_text(raw.get("snapshotAt")) or timezone.now().isoformat(),
    }


def _normalize_crm_solution_product_snapshot(item, *, crm_project_snapshot, allow_exceed=False):
    raw = (
        item.get("crmSolutionProductSnapshot")
        or item.get("crmProductSnapshot")
        or item.get("crmSolutionProduct")
        or item.get("crmProjectProduct")
        or item.get("crmProduct")
    )
    if not crm_project_snapshot and not raw:
        return {}
    if raw and not crm_project_snapshot:
        raise DomainError("CRM方案产品必须关联CRM项目", code="CRM_PROJECT_REQUIRED")
    if not isinstance(raw, dict):
        raise DomainError("CRM项目下单产品必须包含CRM方案产品快照", code="CRM_PRODUCT_REQUIRED")
    item_id = _clean_snapshot_text(item.get("crmSolutionProductItemId") or item.get("crmProductItemId") or raw.get("itemId") or raw.get("id"))
    if not item_id:
        raise DomainError("CRM方案产品编号不能为空", code="CRM_PRODUCT_REQUIRED")
    label = _clean_snapshot_text(raw.get("label") or raw.get("name") or raw.get("productLabel"))
    if not label:
        raise DomainError("CRM方案产品快照缺少产品名称", code="CRM_PRODUCT_SNAPSHOT_INVALID")
    crm_quantity = as_decimal(raw.get("quantity") or raw.get("crmQuantity") or 0, "CRM方案产品数量", minimum=Decimal("0.001"))
    order_quantity = as_decimal(item.get("quantity") or 0, "产品数量", minimum=Decimal("0.001"))
    if order_quantity > crm_quantity and not allow_exceed:
        raise DomainError(
            "本次下单数量不能超过CRM方案产品数量；如需超量，请完成二次确认",
            code="CRM_PRODUCT_OVER_ORDER_CONFIRM_REQUIRED",
            status=409,
        )
    opportunity_id = _clean_snapshot_text(raw.get("opportunityId") or crm_project_snapshot.get("opportunityId"))
    if opportunity_id != crm_project_snapshot.get("opportunityId"):
        raise DomainError("CRM方案产品不属于当前CRM项目", code="CRM_PRODUCT_PROJECT_MISMATCH")
    return {
        "source": "crm",
        "itemId": item_id,
        "opportunityId": opportunity_id,
        "productId": _clean_snapshot_text(raw.get("productId")),
        "productKey": _clean_snapshot_text(raw.get("productKey")),
        "solutionId": _clean_snapshot_text(raw.get("solutionId")),
        "label": label,
        "brand": _clean_snapshot_text(raw.get("brand")),
        "model": _clean_snapshot_text(raw.get("model")),
        "abbr": _clean_snapshot_text(raw.get("abbr")),
        "kingdeeCode": _clean_snapshot_text(raw.get("kingdeeCode")),
        "categoryA": _clean_snapshot_text(raw.get("categoryA")),
        "categoryB": _clean_snapshot_text(raw.get("categoryB")),
        "unit": _clean_snapshot_text(raw.get("unit") or raw.get("quantityUnit")) or "件",
        "unitPrice": float(as_decimal(raw.get("unitPrice") or 0, "CRM方案产品单价")),
        "quantity": float(crm_quantity),
        "orderedQuantity": float(order_quantity),
        "snapshotAt": _clean_snapshot_text(raw.get("snapshotAt")) or timezone.now().isoformat(),
    }


def filter_orders(
    queryset,
    *,
    role="manager",
    actor="",
    actor_id="",
    stage="",
    step="",
    term="",
    sales="",
    owner="",
    include_deleted=False,
    only_deleted=False,
):
    if only_deleted:
        queryset = queryset.filter(deleted_at__isnull=False)
    elif not include_deleted:
        queryset = queryset.filter(deleted_at__isnull=True)
    if role == "sales":
        actor = actor or ROLE_DEFAULT_ACTORS[role]
        queryset = queryset.filter(Q(sales_id=actor_id) | Q(sales_id="", sales=actor)) if actor_id else queryset.filter(sales=actor)
    elif role == "handler":
        actor = actor or ROLE_DEFAULT_ACTORS[role]
        queryset = queryset.filter(Q(owner_id=actor_id) | Q(owner_id="", owner=actor)) if actor_id else queryset.filter(owner=actor)
    elif role == "production":
        queryset = queryset.filter(Q(stage="running") | Q(workshop_tasks__isnull=False)).distinct()
    elif role == "finance":
        queryset = queryset.filter(Q(stage__in=["closing", "done"]) | Q(products__current_step="delivered")).distinct()
    elif role != "manager":
        raise DomainError("角色参数无效", code="INVALID_ROLE")
    if stage:
        queryset = queryset.filter(stage=stage)
    if step:
        if step in {"purchase", "assembly", "quality", "warehouse"}:
            queryset = queryset.filter(products__current_step=step)
        elif step == "shipping":
            queryset = queryset.filter(
                Q(products__current_step__in=["shipped", "delivered"])
                | Q(shipments__status__in=["in_transit", "signed"])
            )
        elif step == "invoice":
            queryset = queryset.filter(
                Q(products__invoice_completed_amount__lt=models.F("products__quantity") * models.F("products__unit_price"))
                | Q(finance_task_items__task__kind="invoice", finance_task_items__task__status__in=["pending", "processing"])
            )
        elif step == "payment":
            queryset = queryset.filter(
                Q(products__payment_completed_amount__lt=models.F("products__quantity") * models.F("products__unit_price"))
                | Q(finance_task_items__task__kind="payment", finance_task_items__task__status__in=["pending", "processing"])
            )
        elif step == "expense":
            queryset = queryset.filter(expenses_confirmed_at__isnull=True)
        elif step == "archive":
            queryset = queryset.filter(stage="closing")
        else:
            queryset = queryset.filter(current_step=step)
        queryset = queryset.distinct()
    if sales:
        queryset = queryset.filter(sales=sales)
    if owner:
        queryset = queryset.filter(owner=owner)
    if term:
        queryset = queryset.filter(
            Q(order_no__icontains=term)
            | Q(title__icontains=term)
            | Q(customer__icontains=term)
            | Q(products__name__icontains=term)
        ).distinct()
    return queryset


def _create_order_stages(order):
    timing = setting_value("workflow_timing", {})
    standard_days = timing.get("standardDays") or {}
    cursor = timezone.localdate()
    stages = []
    for index, step in enumerate(ORDER_STEPS):
        cursor += timedelta(days=float(standard_days.get(step) or 0))
        planned_date = min(cursor, order.ship_date) if order.ship_date else cursor
        owner_id = order.sales_id if step == "contract" else order.owner_id
        owner = order.sales if step == "contract" else order.owner
        stages.append(WorkflowStage(
            order=order,
            step_id=step,
            sequence=index,
            status="completed" if step == order.current_step and order.stage not in {"contract", "pool"} else "pending",
            planned_date=planned_date,
            owner_id=owner_id,
            owner=owner,
            detail={"standardDays": float(standard_days.get(step) or 0), "reminderDays": timing.get("reminderDays") or []},
        ))
    WorkflowStage.objects.bulk_create(stages, ignore_conflicts=True)


def create_product_stages(product):
    timing = setting_value("workflow_timing", {})
    standard_days = timing.get("standardDays") or {}
    cursor = timezone.localdate()
    stages = []
    for index, step in enumerate(PRODUCT_STEPS[:-1]):
        step_id = "shipping" if step == "shipped" else step
        cursor += timedelta(days=float(standard_days.get(step_id) or 0))
        required_date = product.due_date or product.order.ship_date
        planned_date = min(cursor, required_date) if required_date else cursor
        stages.append(WorkflowStage(
            order=product.order,
            product=product,
            step_id=step_id,
            sequence=index,
            status="completed" if index < product.step_index else "in_progress" if index == product.step_index else "pending",
            planned_date=planned_date,
            owner_id=product.order.owner_id,
            owner=product.order.owner,
            detail={"standardDays": float(standard_days.get(step_id) or 0), "reminderDays": timing.get("reminderDays") or []},
        ))
    WorkflowStage.objects.bulk_create(stages, ignore_conflicts=True)


def _shipping_requirements(value, field="发货要求", *, previous=None):
    if not isinstance(value, dict):
        raise DomainError(f"{field}格式错误", code="INVALID_SHIPPING_REQUIREMENTS")
    result = {}
    text_fields = [
        "leadTimeText",
        "address",
        "consignee",
        "phone",
        "packageRequirement",
        "transportRequirement",
        "logisticsUnit",
        "unload",
        "upstairs",
        "installation",
        "feeOwner",
    ]
    for key in text_fields:
        if key in value:
            result[key] = str(value.get(key) or "").strip()
    if "standardLeadDays" in value:
        raw_standard_lead_days = value.get("standardLeadDays")
        try:
            standard_lead_days = Decimal(str(raw_standard_lead_days or 0))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise DomainError(
                "标准货期必须是非负整数",
                code="INVALID_STANDARD_LEAD_DAYS",
            ) from exc
        if (
            not standard_lead_days.is_finite()
            or standard_lead_days < 0
            or standard_lead_days != standard_lead_days.to_integral_value()
        ):
            raise DomainError(
                "标准货期必须是非负整数",
                code="INVALID_STANDARD_LEAD_DAYS",
            )
        result["standardLeadDays"] = int(standard_lead_days)
    for key in ["feeAmount", "unloadFeeAmount", "upstairsFeeAmount", "installationFeeAmount"]:
        if key in value:
            result[key] = float(as_decimal(value.get(key) or 0, field))
    for key in ["feeUnknown", "unloadFeeUnknown", "upstairsFeeUnknown", "installationFeeUnknown"]:
        if key in value:
            result[key] = value.get(key) is True
    previous = previous if isinstance(previous, dict) else {}
    option_fields = {
        "logisticsUnit": ("logistics_modes", "物流方式"),
        "unload": ("unload_requirements", "卸货要求"),
        "upstairs": ("upstairs_requirements", "上楼要求"),
        "installation": ("installation_requirements", "安装要求"),
        "feeOwner": ("shipping_fee_owners", "运费承担方式"),
    }
    for key, (setting_key, label) in option_fields.items():
        if key not in result:
            continue
        if key in previous:
            result[key] = validate_setting_option(setting_key, result[key], label, previous=previous.get(key))
        else:
            result[key] = validate_setting_option(setting_key, result[key], label)
    if result.get("unload") == "无需卸货":
        result.update({"unloadFeeAmount": 0, "unloadFeeUnknown": False})
    if result.get("upstairs") == "无需上楼":
        result.update({"upstairsFeeAmount": 0, "upstairsFeeUnknown": False})
    if result.get("installation") == "无需安装":
        result.update({"installationFeeAmount": 0, "installationFeeUnknown": False})
    return result


def validate_active_employee(employee_id, submitted_name, field):
    employee_id = str(employee_id or "").strip()
    submitted_name = str(submitted_name or "").strip()
    if not employee_id:
        return "", submitted_name
    from ..org_client import AuthOrgClientError, get_auth_organization_snapshot
    try:
        _departments, employees, _revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status=exc.status_code) from exc
    employee = next((
        row for row in employees
        if isinstance(row, dict)
        and str(row.get("userId") or row.get("id") or "").strip() == employee_id
    ), None)
    if employee is None:
        raise DomainError(f"{field}不存在、已离职或账号已停用", code="INVALID_ORDER_ASSIGNEE")
    return employee_id, str(employee.get("rawName") or employee.get("name") or employee_id).strip()


def _execution_owner(payload, actor_id, actor_name):
    if payload.get("ownerId"):
        return validate_active_employee(payload.get("ownerId"), payload.get("owner"), "节点经办人")
    return str(actor_id or "").strip(), str(actor_name or actor_id or "").strip()


def _contract_draft_from_order_payload(payload, order, products):
    """Normalize the optional contract draft submitted with a new order.

    The order form is intentionally saved in one request.  Keeping this
    adapter here lets the contract service remain the single writer for
    contract lines/fees while allowing older API clients (which do not send a
    ``contractDraft`` block) to keep their legacy two-step create-then-edit
    behaviour.
    """
    raw = payload.get("contractDraft")
    if not isinstance(raw, dict):
        return None

    draft = dict(raw)
    raw_products = payload.get("products") if isinstance(payload.get("products"), list) else []
    order_meta = (payload.get("extra") or {}).get("orderMeta") if isinstance(payload.get("extra"), dict) else {}
    order_meta = order_meta if isinstance(order_meta, dict) else {}

    # The browser normally sends all of these fields.  Defaults keep direct
    # API callers from creating a contract that cannot be opened or numbered.
    contract_type = str(draft.get("contractType") or "standard").strip().lower()
    draft["contractType"] = "nonstandard" if contract_type in {"nonstandard", "非标", "非标合同"} else "standard"
    if draft["contractType"] == "standard" and not str(draft.get("signingUnit") or "").strip():
        signing_units = contract_signing_unit_options()
        draft["signingUnit"] = signing_units[0] if signing_units else "迈杰教育"
    draft.setdefault("customerName", order.customer)
    draft.setdefault("projectName", str(order_meta.get("projectName") or order.title).strip())
    draft.setdefault("proposedSignDate", str(payload.get("orderDate") or timezone.localdate().isoformat()))
    draft.setdefault("deliveryDate", order.ship_date.isoformat() if order.ship_date else "")
    draft.setdefault("paymentTerms", order.payment_terms or "")
    draft.setdefault("paymentPercent", 100)
    draft.setdefault("paymentPlan", {"mode": "standard"})
    draft.setdefault("deliveryInfo", payload.get("shippingRequirements") if isinstance(payload.get("shippingRequirements"), dict) else {})
    draft.setdefault("clauses", {})
    draft.setdefault("internalData", {})
    draft.setdefault("attachments", [])
    if "crmCustomerId" not in draft and order.crm_customer_id:
        draft["crmCustomerId"] = order.crm_customer_id
    if "crmCustomerSnapshot" not in draft and isinstance(order.crm_customer_snapshot, dict):
        draft["crmCustomerSnapshot"] = order.crm_customer_snapshot

    # Product numbers are generated by create_order and are the stable link
    # between the execution product and its commercial contract line.  Fill in
    # missing line numbers by position so a hand-written API payload cannot
    # accidentally create detached contract lines.
    raw_lines = draft.get("lines")
    lines = raw_lines if isinstance(raw_lines, list) and raw_lines else []
    if not lines:
        lines = []
        for index, product in enumerate(products):
            source = raw_products[index] if index < len(raw_products) and isinstance(raw_products[index], dict) else {}
            custom = source.get("customRequirements") if isinstance(source.get("customRequirements"), dict) else {}
            lines.append({
                "productNo": product.product_no,
                "productName": product.name,
                "productCode": str(source.get("productCode") or source.get("kingdeeCode") or custom.get("productCode") or ""),
                "specification": product.specification,
                "productType": product.product_type,
                "brand": str(source.get("brand") or source.get("brandModel") or ""),
                "quantity": product.quantity,
                "unit": product.unit,
                "unitPrice": product.unit_price,
                "costPrice": product.cost_price,
                "taxRate": source.get("taxRate", 13),
                "standardLeadDays": source.get("standardLeadDays", 0),
                "description": str(source.get("requirement") or source.get("customContent") or product.requirement or ""),
                "remark": product.remark,
                "customFiles": source.get("customFiles") if isinstance(source.get("customFiles"), list) else product.attachments,
                "customRequirements": product.custom_requirements,
            })
    else:
        normalized_lines = []
        for index, line in enumerate(lines):
            item = dict(line) if isinstance(line, dict) else {}
            product = products[index] if index < len(products) else None
            item.setdefault("productNo", product.product_no if product else "")
            if product:
                item.setdefault("productName", product.name)
                item.setdefault("quantity", product.quantity)
                item.setdefault("unit", product.unit)
                item.setdefault("unitPrice", product.unit_price)
                item.setdefault("costPrice", product.cost_price)
                item.setdefault("productType", product.product_type)
            normalized_lines.append(item)
        lines = normalized_lines
    draft["lines"] = lines

    # The five fee rows are part of the prototype's contract stage.  Supplying
    # empty budgets is valid for a draft and leaves the later review gate to
    # explain what still needs to be completed.
    if "fees" not in draft:
        fee_owner_options = setting_value("contract_fee_owners", ["客户承担", "我方承担", "费用暂不确定"])
        default_owner = fee_owner_options[0] if fee_owner_options else "费用暂不确定"
        draft["fees"] = [{"name": name, "owner": default_owner, "amount": "", "budgetDetail": {}, "note": ""} for name in (
            "运输费用", "卸货费用", "搬楼费用", "安装费用", "上门调试费用",
        )]
    return draft


@transaction.atomic
def create_order(payload, *, actor_id="", actor_name=""):
    order_no = str(payload.get("orderNo") or "").strip()
    if not order_no:
        raise DomainError("订单编号不能为空", code="ORDER_NO_REQUIRED")
    if ProductionOrder.objects.filter(order_no=order_no).exists():
        raise DomainError("订单编号已存在", code="ORDER_EXISTS", status=409)
    title = str(payload.get("title") or "").strip()
    customer = str(payload.get("customer") or "").strip()
    products = payload.get("products")
    if not isinstance(products, list) or not products:
        raise DomainError("订单至少需要一个产品", code="PRODUCT_REQUIRED")
    order_type = str(payload.get("orderType") or "external").strip().lower()
    if order_type not in {"external", "internal", "preorder"}:
        raise DomainError("订单类型无效", code="INVALID_ORDER_TYPE")
    crm_project_snapshot = _normalize_crm_project_snapshot(payload)
    crm_customer_snapshot = _normalize_crm_customer_snapshot(
        payload,
        crm_project_snapshot=crm_project_snapshot,
    )
    crm_contract_snapshot = _normalize_crm_contract_snapshot(
        payload,
        crm_project_snapshot=crm_project_snapshot,
    )
    if crm_project_snapshot:
        title = crm_project_snapshot["opportunityName"]
        customer = crm_project_snapshot["customerName"]
    if crm_customer_snapshot:
        # The CRM customer name is authoritative when a customer reference is
        # present.  Keep the legacy ``customer`` field as its display value.
        customer = crm_customer_snapshot["name"]
    # CRM is the source of truth for every new customer-facing order.  This
    # check lives at the domain boundary as well as in the HTTP view so a
    # background job or another in-process caller cannot create an external or
    # preorder row with an unverified free-form customer name. Internal demand
    # is deliberately exempt because it has no customer counterparty.
    if order_type != ProductionOrder.TYPE_INTERNAL and not crm_customer_snapshot.get("id"):
        raise DomainError(
            "外部订单和预订单必须绑定CRM客户",
            code="CRM_CUSTOMER_REQUIRED",
        )
    if not title or not customer:
        raise DomainError("订单名称和客户不能为空", code="ORDER_FIELDS_REQUIRED")
    crm_control = None
    crm_over_order_confirmed = payload.get("crmOverOrderConfirmed") is True
    if crm_project_snapshot:
        from .crm_opportunities import (
            ensure_opportunity_control,
            opportunity_product_ordered_quantity,
            validate_opportunity_can_order,
        )
        crm_control = ensure_opportunity_control(
            crm_project_snapshot["opportunityId"],
            project_snapshot=crm_project_snapshot,
            lock=True,
        )
        validate_opportunity_can_order(crm_control)
    if order_type == "internal":
        # Internal demand is an internal work item, never a customer-facing
        # record. Keep both the display name and CRM identity deterministic at
        # the domain boundary, including direct service callers.
        customer = "内部需求"
        crm_customer_snapshot = {}
    internal_attribute = str(payload.get("internalAttribute") or "").strip()
    if order_type == "internal" and not internal_attribute:
        raise DomainError("内部需求订单必须填写内部订单属性", code="INTERNAL_ATTRIBUTE_REQUIRED")
    if order_type == "internal" and internal_attribute not in setting_value("internal_order_attributes", []):
        raise DomainError("内部订单属性不在当前设置选项中", code="INVALID_INTERNAL_ATTRIBUTE")
    payment_term_options = setting_value("payment_terms", [])
    payment_terms = validate_setting_option(
        "payment_terms",
        payload.get("paymentTerms") or (payment_term_options[0] if payment_term_options else ""),
        "订单付款方式", code="INVALID_PAYMENT_TERMS",
    )
    shipping_requirements = payload.get("shippingRequirements") or {}
    if shipping_requirements:
        shipping_requirements = _shipping_requirements(shipping_requirements)
    sales_id, sales_name = validate_active_employee(payload.get("salesId"), payload.get("sales"), "销售人员")
    owner_id, owner_name = validate_active_employee(payload.get("ownerId"), payload.get("owner"), "经办人员")
    stage = "contract" if order_type != "internal" else "pool"
    raw_extra = payload.get("extra") if isinstance(payload.get("extra"), dict) else {}
    raw_order_meta = raw_extra.get("orderMeta") if isinstance(raw_extra.get("orderMeta"), dict) else {}
    order_meta = {
        key: str(raw_order_meta.get(key) or "").strip()
        for key in (
            "contract",
            "contractId",
            "orderDate",
            "projectName",
            "sales",
            "createdBy",
            "orderType",
            "warrantyPeriod",
            "packagingMethod",
        )
    }
    if crm_contract_snapshot:
        order_meta["contractId"] = crm_contract_snapshot["contractId"]
        order_meta["contract"] = crm_contract_snapshot["contractNo"] or order_meta.get("contract") or crm_contract_snapshot["name"]
    order_extra = {"orderMeta": order_meta}
    if crm_project_snapshot:
        order_extra["crmProject"] = crm_project_snapshot
    if crm_contract_snapshot:
        order_extra["crmContract"] = crm_contract_snapshot
    if crm_customer_snapshot:
        order_extra["crmCustomer"] = crm_customer_snapshot
    order = ProductionOrder.objects.create(
        order_no=order_no,
        title=title,
        customer=customer,
        crm_customer_id=crm_customer_snapshot.get("id", ""),
        crm_customer_snapshot=crm_customer_snapshot,
        order_type=order_type,
        internal_attribute=internal_attribute,
        acceptance_basis="internal" if order_type == "internal" else "",
        stage=stage,
        current_step="contract" if stage == "contract" else "pending",
        sales_id=sales_id,
        sales=sales_name,
        owner_id=owner_id,
        owner=owner_name,
        urgency=str(payload.get("urgency") or "正常").strip(),
        payment_terms=payment_terms,
        ship_date=parse_date(
            payload.get("shipDate") or (crm_project_snapshot.get("expectedCompletionEndDate") if crm_project_snapshot else ""),
            "交货日期",
        ),
        total_amount=as_decimal(payload.get("totalAmount") or 0, "订单金额"),
        cost_amount=as_decimal(payload.get("costAmount") or 0, "成本金额"),
        note=str(payload.get("note") or ""),
        attachments=payload.get("attachments") if isinstance(payload.get("attachments"), list) else [],
        shipping_requirements=shipping_requirements,
        extra=order_extra,
        created_by=actor_name or actor_id,
        updated_by=actor_name or actor_id,
    )
    product_catalog = setting_value("product_catalog", {}).get("products") or []
    crm_product_item_ids = set()
    for index, item in enumerate(products):
        product_no = str(item.get("productNo") or f"{order_no}-P{index + 1:02d}").strip()
        submitted_custom_requirements = (
            item.get("customRequirements")
            if isinstance(item.get("customRequirements"), dict)
            else {}
        )
        # Internal orders carry an order-line number plus a catalog code.  Use
        # the catalog code for the authoritative snapshot lookup, while keeping
        # product_no scoped to the order so the same catalog item can be used
        # by multiple orders.
        catalog_lookup_code = next(
            (
                str(value or "").strip()
                for value in (
                    *(item.get(key) for key in ("productCode", "kingdeeCode")),
                    *(submitted_custom_requirements.get(key) for key in ("productCode", "kingdeeCode", "kingdee", "code")),
                    item.get("productNo"),
                )
                if str(value or "").strip()
            ),
            "",
        )
        catalog_product = next(
            (
                row for row in product_catalog
                if str(row.get("code") or row.get("kingdeeCode") or "").strip() == catalog_lookup_code
            ),
            {},
        )
        if order_type == "internal" and product_catalog and not catalog_product:
            raise DomainError("内部订单产品必须从当前产品库选择", code="PRODUCT_CATALOG_REQUIRED")
        submitted_hours = item.get("processHours") if isinstance(item.get("processHours"), dict) else None
        catalog_hours = catalog_product.get("processHours") if isinstance(catalog_product.get("processHours"), dict) else {}
        authoritative_hours = catalog_hours if order_type == "internal" and catalog_product else submitted_hours if submitted_hours is not None else catalog_hours
        custom_requirements = submitted_custom_requirements
        crm_product_snapshot = _normalize_crm_solution_product_snapshot(
            item,
            crm_project_snapshot=crm_project_snapshot,
            allow_exceed=crm_over_order_confirmed,
        )
        if crm_product_snapshot:
            if crm_product_snapshot["itemId"] in crm_product_item_ids:
                raise DomainError("同一个CRM方案产品不能重复下单", code="CRM_PRODUCT_DUPLICATED")
            crm_product_item_ids.add(crm_product_snapshot["itemId"])
            if crm_control is not None:
                reference_quantity = as_decimal(crm_product_snapshot.get("quantity") or 0, "CRM方案产品数量")
                ordered_quantity = opportunity_product_ordered_quantity(crm_control, crm_product_snapshot["itemId"])
                current_quantity = as_decimal(item.get("quantity") or 0, "产品数量", minimum=Decimal("0.001"))
                if reference_quantity > 0 and ordered_quantity + current_quantity > reference_quantity and not crm_over_order_confirmed:
                    raise DomainError(
                        "该CRM方案产品累计下单数量将超过参考数量；请确认二次超量下单",
                        code="CRM_PRODUCT_OVER_ORDER_CONFIRM_REQUIRED",
                        status=409,
                    )
            custom_requirements = {**custom_requirements, "crmSolutionProduct": crm_product_snapshot}
        if catalog_product:
            custom_requirements = {
                **custom_requirements,
                "catalogSnapshot": {
                    key: catalog_product.get(key)
                    for key in ["code", "name", "categoryId", "subCategory", "brand", "unit", "standardLeadDays", "processHours"]
                },
            }

        # Keep the product-library/Kingdee code in the execution row itself.
        # The product number is order-scoped, so it cannot be used as a
        # substitute for the catalog code when a line is reloaded later.
        product_code = next(
            (
                str(value or "").strip()
                for value in (
                    *(item.get(key) for key in ("productCode", "kingdeeCode")),
                    *(submitted_custom_requirements.get(key) for key in ("productCode", "kingdeeCode", "kingdee", "code")),
                    crm_product_snapshot.get("kingdeeCode") if crm_product_snapshot else "",
                    catalog_product.get("code") if catalog_product else "",
                    catalog_product.get("kingdeeCode") if catalog_product else "",
                )
                if str(value or "").strip()
            ),
            "",
        )
        if product_code:
            custom_requirements = {
                **custom_requirements,
                "productCode": product_code,
                "kingdeeCode": product_code,
            }
        submitted_name = str(item.get("name") or "").strip()
        submitted_unit = str(item.get("unit") or "").strip()
        submitted_unit_price = item.get("unitPrice")
        if submitted_unit_price is None or submitted_unit_price == "":
            submitted_unit_price = item.get("factoryPrice", 0)
        submitted_quantity = item.get("quantity")
        if submitted_quantity is None or submitted_quantity == "":
            submitted_quantity = 1
        product = OrderProduct.objects.create(
            product_no=product_no,
            order=order,
            sequence=index,
            name=str(crm_product_snapshot.get("label") or submitted_name or catalog_product.get("name") or "").strip(),
            specification=str(item.get("specification") or crm_product_snapshot.get("model") or "").strip(),
            product_type=validate_contract_product_type(item.get("productType") or "standard"),
            quantity=as_decimal(submitted_quantity, "产品数量", minimum=Decimal("0.001")),
            unit=str(crm_product_snapshot.get("unit") or submitted_unit or catalog_product.get("unit") or "件").strip(),
            unit_price=as_decimal(crm_product_snapshot.get("unitPrice") if crm_product_snapshot else submitted_unit_price, "产品单价"),
            cost_price=as_decimal(item.get("costPrice") or 0, "产品成本"),
            due_date=parse_date(item.get("dueDate"), "产品交期"),
            requirement=str(item.get("requirement") or ""),
            remark=str(item.get("remark") or ""),
            custom_requirements=custom_requirements,
            process_hours={
                workshop: float(as_decimal(authoritative_hours.get(workshop) or 0, f"{label}工时"))
                for workshop, label in WORKSHOP_NAMES.items()
            } if authoritative_hours else {},
        )
        create_product_stages(product)
        if any(Decimal(str(value or 0)) > 0 for value in product.process_hours.values()):
            sync_derived_workshop_tasks(order, product, None, actor_id=actor_id, actor_name=actor_name)
    if crm_control is not None:
        from .crm_opportunities import create_order_allocations
        create_order_allocations(crm_control, order, list(order.products.all()), actor_id=actor_id, actor_name=actor_name)
    if crm_project_snapshot:
        order.total_amount = sum((product.amount for product in order.products.all()), Decimal("0"))
        order.save(update_fields=["total_amount", "updated_at"])
    _create_order_stages(order)
    contract_draft = _contract_draft_from_order_payload(payload, order, list(order.products.order_by("sequence", "product_no")))
    if contract_draft is not None and order_type in {"external", "preorder"}:
        # Import lazily to avoid the orders/contracts service cycle.  Both
        # services participate in the surrounding atomic transaction, so a
        # malformed contract draft rolls back the order and its products too.
        from .contracts import save_contract

        contract = save_contract(order.order_no, contract_draft, actor_id=actor_id, actor_name=actor_name)
        # Keep the list projection useful without requiring a second detail
        # request.  The contract service may generate a number when the form
        # left it blank.
        order_meta = order.extra.get("orderMeta") if isinstance(order.extra, dict) else {}
        order_meta = dict(order_meta) if isinstance(order_meta, dict) else {}
        order_meta["contract"] = contract.contract_no or order_meta.get("contract", "")
        order_meta["contractId"] = str(contract.id)
        order.extra = {**(order.extra if isinstance(order.extra, dict) else {}), "orderMeta": order_meta}
        order.save(update_fields=["extra", "updated_at"])
    WorkflowRecord.objects.create(
        order=order,
        step_id=order.current_step,
        action="create",
        actor_id=actor_id,
        actor_name=actor_name,
        note="创建订单",
        after_state={"stage": order.stage, "currentStep": order.current_step},
    )
    return order


@transaction.atomic
def update_order(order_no, payload, *, actor_id="", actor_name=""):
    # Work on a copy because the HTTP layer may reuse its decoded body for
    # response/error handling.  Normalizing customer aliases below should not
    # mutate that caller-owned dictionary.
    payload = dict(payload or {})
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    expected_version = str(payload.get("version") or "").strip()
    if expected_version and expected_version != str(order.version):
        raise DomainError("订单已被其他用户更新，请刷新后重试", code="VERSION_CONFLICT", status=409)

    order_type = str(order.order_type or "").strip().lower()
    is_internal_order = order_type in {"internal", "内部", "内部订单"}
    order_crm_id, order_crm_snapshot, order_crm_name = model_customer_identity(order)
    customer_fields = {"customer", "customerName", "crmCustomerId", "crmCustomerSnapshot", "crmCustomer"}
    customer_fields_present = bool(customer_fields.intersection(payload))
    crm_reference_present = _payload_has_crm_customer_reference(payload)
    # Imported rows have a deliberately narrow reconciliation window.  Once a
    # historical external order leaves the contract node, a free-form name is
    # no longer sufficient to create/alter its cross-module identity.
    legacy_contract_customer_edit = (
        not is_internal_order
        and not order_crm_id
        and str(order.stage or "").strip().lower() == ProductionOrder.STAGE_CONTRACT
        and str(order.current_step or "").strip().lower() == ProductionOrder.STEP_CONTRACT
    )

    # ``customerName`` is an older browser alias.  Convert it before lock
    # checks so both aliases follow exactly the same CRM rules.
    if "customerName" in payload and "customer" not in payload:
        payload["customer"] = payload.get("customerName")

    normalized_customer_identity = None
    if not is_internal_order and (customer_fields_present or crm_reference_present):
        if not crm_reference_present:
            if order_crm_id or not legacy_contract_customer_edit:
                raise DomainError(
                    "外部订单和预订单必须通过CRM客户更新",
                    code="CRM_CUSTOMER_REQUIRED",
                )
            # A contract-stage legacy row may still be reconciled with the
            # historical free-text customer name.  This is intentionally the
            # only external-order exception.
        else:
            # The submitted CRM id/snapshot is the only authoritative source
            # for customer-facing orders.  ``normalize_customer_identity``
            # also rejects conflicting legacy aliases and fills an id-only
            # request from the order's existing snapshot.
            identity_payload = dict(payload)
            extra_identity = identity_payload.get("extra")
            if isinstance(extra_identity, dict):
                # A few pre-Vue clients nested the CRM block under ``extra``.
                # Promote only missing/empty aliases for normalization; keep
                # the original ``extra`` untouched for audit compatibility.
                for key in ("crmCustomerId", "crmCustomerSnapshot", "crmCustomer"):
                    current = identity_payload.get(key)
                    current_present = (
                        _payload_has_crm_customer_reference({key: current})
                        if isinstance(current, dict)
                        else bool(_clean_snapshot_text(current))
                    )
                    if current_present:
                        continue
                    if key in extra_identity and extra_identity.get(key) not in (None, "", {}):
                        identity_payload[key] = extra_identity.get(key)
            for key in ("crmCustomerSnapshot", "crmCustomer"):
                value = identity_payload.get(key)
                if isinstance(value, dict) and not _clean_snapshot_text(
                    value.get("id") or value.get("customerId")
                ) and _clean_snapshot_text(value.get("customer_id")):
                    identity_payload[key] = {
                        **value,
                        "id": _clean_snapshot_text(value.get("customer_id")),
                    }
            next_customer_id, next_customer_snapshot, next_customer_name = normalize_customer_identity(
                identity_payload,
                fallback_id=order_crm_id,
                fallback_snapshot=order_crm_snapshot,
                fallback_name=order_crm_name or order.customer,
                required=True,
            )
            if order_crm_id and next_customer_id != order_crm_id:
                raise DomainError(
                    "订单客户主数据不能切换，请新建订单",
                    code="CRM_CUSTOMER_CHANGE_FORBIDDEN",
                    status=409,
                )
            if order.accepted_at and next_customer_id != order_crm_id:
                raise DomainError(
                    "订单接单后不能修改CRM客户",
                    code="CRM_CUSTOMER_LOCKED",
                    status=409,
                )
            # Rewrite every customer alias to the normalized CRM snapshot so
            # the legacy ``customer`` column cannot overwrite its display
            # name later in the generic mapping loop.
            payload["crmCustomerId"] = next_customer_id
            payload["crmCustomerSnapshot"] = next_customer_snapshot
            payload["customer"] = next_customer_name
            payload["customerName"] = next_customer_name
            normalized_customer_identity = (
                next_customer_id,
                next_customer_snapshot,
            )
    if "internalAttribute" in payload and order.accepted_at and str(payload.get("internalAttribute") or "").strip() != order.internal_attribute:
        raise DomainError("订单接单后，接单依据和内部订单属性不能修改", code="ACCEPTANCE_BASIS_LOCKED", status=409)
    before = {
        "title": order.title,
        "customer": order.customer,
        "crmCustomerId": order.crm_customer_id,
        "sales": order.sales,
        "salesId": order.sales_id,
        "owner": order.owner,
        "ownerId": order.owner_id,
        "urgency": order.urgency,
        "paymentTerms": order.payment_terms,
        "shipDate": order.ship_date.isoformat() if order.ship_date else "",
        "note": order.note,
        "shippingRequirements": order.shipping_requirements,
    }
    locked_values = {
        "title": order.title,
        "customer": order.customer,
        "crmCustomerId": order.crm_customer_id,
        "sales": order.sales,
        "salesId": order.sales_id,
        "paymentTerms": order.payment_terms,
    }
    if order.accepted_at and any(
        field in payload and str(payload.get(field) or "").strip() != str(current or "").strip()
        for field, current in locked_values.items()
    ):
        raise DomainError("订单接单后，客户、订单名称、销售和付款依据不能直接修改", code="ORDER_BASIS_LOCKED", status=409)
    if normalized_customer_identity is not None:
        order.crm_customer_id, order.crm_customer_snapshot = normalized_customer_identity
    if "paymentTerms" in payload:
        payload = dict(payload)
        payload["paymentTerms"] = validate_setting_option(
            "payment_terms", payload.get("paymentTerms"), "订单付款方式",
            previous=order.payment_terms, code="INVALID_PAYMENT_TERMS", allow_blank=True,
        )
    if "internalAttribute" in payload:
        payload = dict(payload)
        payload["internalAttribute"] = validate_setting_option(
            "internal_order_attributes", payload.get("internalAttribute"), "内部订单属性",
            previous=order.internal_attribute, code="INVALID_INTERNAL_ATTRIBUTE", allow_blank=order.order_type != "internal",
        )
    normalized_assignees = {}
    if "salesId" in payload:
        normalized_assignees["salesId"], normalized_assignees["sales"] = validate_active_employee(
            payload.get("salesId"), payload.get("sales"), "销售人员",
        )
    if "ownerId" in payload:
        normalized_assignees["ownerId"], normalized_assignees["owner"] = validate_active_employee(
            payload.get("ownerId"), payload.get("owner"), "经办人员",
        )
    mappings = {
        "title": "title",
        "customer": "customer",
        "sales": "sales",
        "salesId": "sales_id",
        "owner": "owner",
        "ownerId": "owner_id",
        "urgency": "urgency",
        "paymentTerms": "payment_terms",
        "logisticsStatus": "logistics_status",
        "invoiceStatus": "invoice_status",
        "paymentStatus": "payment_status",
        "note": "note",
        "internalAttribute": "internal_attribute",
    }
    for source, target in mappings.items():
        if source in payload:
            setattr(order, target, str(normalized_assignees.get(source, payload[source]) or "").strip())
    if str(order.order_type or "").strip().lower() == "internal":
        order.customer = "内部需求"
        order.crm_customer_id = ""
        order.crm_customer_snapshot = {}
    for source, target in {"sales": "sales", "owner": "owner"}.items():
        if source in normalized_assignees:
            setattr(order, target, normalized_assignees[source])
    if "shipDate" in payload:
        order.ship_date = parse_date(payload.get("shipDate"), "交货日期")
    if "shippingRequirements" in payload:
        order.shipping_requirements = _shipping_requirements(
            payload.get("shippingRequirements"), previous=order.shipping_requirements,
        )
    if "archiveEvidence" in payload:
        if not isinstance(payload.get("archiveEvidence"), dict):
            raise DomainError("归档凭证格式错误", code="INVALID_ARCHIVE_EVIDENCE")
        order.archive_evidence = payload["archiveEvidence"]
    order.version += 1
    order.updated_by = actor_name or actor_id
    order.save()
    WorkflowRecord.objects.create(
        order=order,
        step_id=order.current_step,
        action="update",
        actor_id=actor_id,
        actor_name=actor_name,
        note=str(payload.get("changeNote") or "更新订单信息"),
        before_state=before,
        after_state={
            "title": order.title,
            "customer": order.customer,
            "crmCustomerId": order.crm_customer_id,
            "sales": order.sales,
            "salesId": order.sales_id,
            "owner": order.owner,
            "ownerId": order.owner_id,
            "urgency": order.urgency,
            "paymentTerms": order.payment_terms,
            "shipDate": order.ship_date.isoformat() if order.ship_date else "",
            "note": order.note,
            "shippingRequirements": order.shipping_requirements,
        },
    )
    return order


def _normalize_acceptance_urgency(value, fallback="正常"):
    """Normalize the urgency captured at the moment an order is accepted.

    The order's general urgency is editable before acceptance, while the
    acceptance record must use the small, explicit vocabulary shown in the
    original workflow.  Keeping this validation at the domain boundary means
    API callers cannot persist arbitrary status text.
    """
    normalized = str(value or fallback or "正常").strip()
    if normalized not in {"正常", "急", "紧急"}:
        raise DomainError("订单紧急程度只能是正常、急或紧急", code="INVALID_ACCEPT_URGENCY")
    return normalized


def _normalize_acceptance_attachments(value):
    """Return a bounded, de-duplicated list of attachment references."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise DomainError("接单附件格式错误", code="INVALID_ACCEPT_ATTACHMENTS")
    result = []
    for item in value:
        text = str(item or "").strip()
        if not text:
            continue
        if len(text) > 1024:
            raise DomainError("接单附件名称或链接过长", code="INVALID_ACCEPT_ATTACHMENTS")
        if text not in result:
            result.append(text)
    return result[:100]


@transaction.atomic
def accept_order(order_no, *, actor_id="", actor_name="", note="", urgency=None, attachments=None):
    order = ProductionOrder.objects.select_for_update().prefetch_related("products").get(
        order_no=order_no,
        deleted_at__isnull=True,
    )
    if order.stage not in {"pool", "contract"}:
        raise DomainError("只有未接单订单可以接单", code="ORDER_NOT_IN_POOL", status=409)
    contract = getattr(order, "contract", None)
    contract_signed = bool(contract and contract.status == "signed")
    preorder_approved = order.preorder_status == "approved"
    if order.order_type == "internal":
        basis = "internal"
    elif contract_signed:
        basis = "contract"
    elif preorder_approved:
        basis = "preorder"
    else:
        raise DomainError("合同未签订且预订单审批未通过，不能接单", code="ACCEPTANCE_BASIS_REQUIRED", status=409)
    acceptance_urgency = _normalize_acceptance_urgency(urgency, order.urgency)
    acceptance_attachments = _normalize_acceptance_attachments(attachments)
    note = str(note or "").strip()
    before = {"stage": order.stage, "currentStep": order.current_step, "urgency": order.urgency}
    order.stage = "running"
    order.current_step = "purchase"
    order.accepted_at = timezone.now()
    order.acceptance_basis = basis
    # The urgency selected during acceptance is the value that downstream
    # workshop scheduling reads.  Preserve the same references on the order
    # attachment list so the basic order view and the acceptance record agree.
    order.urgency = acceptance_urgency
    if acceptance_attachments:
        existing_attachments = order.attachments if isinstance(order.attachments, list) else []
        order.attachments = list(dict.fromkeys([*existing_attachments, *acceptance_attachments]))
    order.owner = order.owner or actor_name
    order.version += 1
    order.updated_by = actor_name or actor_id
    order.save()
    for product in order.products.all():
        product.current_step = "purchase"
        product.step_index = 1
        product.save(update_fields=["current_step", "step_index", "updated_at"])
        product.split_items.update(current_step="purchase", step_index=1)
        stage = product.workflow_stages.filter(step_id="pending").first()
        if stage:
            stage.status = "completed"
            stage.completed_at = timezone.now()
            stage.completed_quantity = product.quantity
            stage.save()
    WorkflowRecord.objects.create(
        order=order,
        step_id="pending",
        action="accept",
        actor_id=actor_id,
        actor_name=actor_name,
        note=note or ("预订单审批通过，先行接单进入备料" if basis == "preorder" else "接单资料核对完成，订单进入备料"),
        before_state=before,
        after_state={
            "stage": order.stage,
            "currentStep": order.current_step,
            "acceptanceBasis": basis,
            "acceptUrgency": acceptance_urgency,
            "acceptanceNote": note,
        },
        attachments=acceptance_attachments,
    )
    return order


def sync_order_stage(order):
    if order.deleted_at:
        raise DomainError("订单已移入回收站，恢复后才能继续办理", code="ORDER_DELETED", status=409)
    products = list(order.products.all())
    if not products or order.stage in {"contract", "pool", "void", "done"}:
        return order
    if all(product.current_step == "delivered" for product in products):
        order.stage = "closing"
        # Keep the closing projection monotonic.  Product-level amounts are
        # the normal source of truth; the denormalized labels are also honored
        # for imported/historical rows that predate finance allocations.
        invoice_complete = all(
            product.invoice_completed_amount >= product.amount
            for product in products
        ) or any(marker in str(order.invoice_status or "") for marker in ("已开票", "开票完成", "全部开票"))
        payment_complete = all(
            product.payment_completed_amount >= product.amount
            for product in products
        ) or any(marker in str(order.payment_status or "") for marker in ("全款已收", "已收款", "收款完成", "全部收款"))
        evidence = order.archive_evidence if isinstance(order.archive_evidence, dict) else {}
        archive_evidence_complete = all(
            bool(str(evidence.get(key) or "").strip())
            for key in ARCHIVE_EVIDENCE_KEYS
        )
        if not invoice_complete:
            order.current_step = "invoice"
        elif not payment_complete:
            order.current_step = "payment"
        elif not order.expenses_confirmed_at:
            order.current_step = "expense"
        else:
            # The archive action remains explicit even when all evidence has
            # already been uploaded.  ``archive_evidence_complete`` is checked
            # here so a future automatic-completion change cannot skip the
            # evidence gate accidentally.
            order.current_step = "archive"
        # Persist a small, derived checklist for list/detail consumers.  It is
        # intentionally a projection: ``archive_order`` remains the only
        # operation that can move the order to ``done``.
        current_extra = order.extra if isinstance(order.extra, dict) else {}
        order.extra = {
            **current_extra,
            "closureChecklist": {
                "invoiceComplete": bool(invoice_complete),
                "paymentComplete": bool(payment_complete),
                "expensesConfirmed": bool(order.expenses_confirmed_at),
                "archiveEvidenceComplete": bool(archive_evidence_complete),
            },
        }
        order.logistics_status = "全部产品已签收"
    else:
        order.stage = "running"
        index = min(product.step_index for product in products)
        product_step = PRODUCT_STEPS[index]
        order.current_step = "shipping" if product_step in {"shipped", "delivered"} else product_step
    order.version += 1
    order.save(update_fields=["stage", "current_step", "logistics_status", "extra", "version", "updated_at"])
    return order


@transaction.atomic
def update_stage_plan(order_no, payload, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    step_id = str(payload.get("stepId") or "")
    product_no = str(payload.get("productNo") or "")
    product = order.products.filter(product_no=product_no).first() if product_no else None
    stage = WorkflowStage.objects.select_for_update().filter(order=order, product=product, step_id=step_id).first()
    if not stage:
        raise DomainError("节点计划不存在", code="STAGE_NOT_FOUND", status=404)
    planned_date = parse_date(payload.get("plannedDate"), "计划日期")
    approval_note = str(payload.get("approvalNote") or "").strip()
    if planned_date and order.ship_date and planned_date > order.ship_date and not approval_note:
        raise DomainError("节点计划晚于订单交期时必须填写超时审批说明", code="OVERDUE_APPROVAL_REQUIRED")
    before = {"owner": stage.owner, "plannedDate": stage.planned_date.isoformat() if stage.planned_date else ""}
    owner_id = str(payload.get("ownerId") or "").strip()
    owner = str(payload.get("owner") or "").strip()
    if owner_id:
        from ..org_client import AuthOrgClientError, get_auth_organization_snapshot
        try:
            _departments, employees, _revision = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status=exc.status_code) from exc
        employee = next((
            row for row in employees
            if isinstance(row, dict)
            and str(row.get("userId") or row.get("id") or "").strip() == owner_id
        ), None)
        if employee is None:
            raise DomainError("节点负责人不存在、已离职或账号已停用", code="INVALID_STAGE_OWNER")
        owner = str(employee.get("rawName") or employee.get("name") or owner_id).strip()
    elif "ownerId" in payload or "owner" in payload:
        raise DomainError("节点负责人必须从平台组织架构选择", code="STAGE_OWNER_REQUIRED")
    stage.owner_id = owner_id or stage.owner_id
    stage.owner = owner or stage.owner or actor_name
    stage.planned_date = planned_date
    stage.approval_note = approval_note
    if isinstance(payload.get("detail"), dict):
        stage.detail = {**stage.detail, **payload["detail"]}
    stage.save()
    WorkflowRecord.objects.create(
        order=order,
        product=product,
        step_id=step_id,
        action="plan",
        actor_id=actor_id,
        actor_name=actor_name,
        note=approval_note or "更新节点负责人和计划日期",
        before_state=before,
        after_state={"ownerId": stage.owner_id, "owner": stage.owner, "plannedDate": stage.planned_date.isoformat() if stage.planned_date else ""},
    )
    return stage


def _execution_target(product, split_item):
    return split_item.quantity if split_item else product.quantity


def _execution_scope(queryset, split_item):
    return queryset.filter(split_item=split_item) if split_item else queryset.filter(split_item__isnull=True)


def _workshop_scope(product, split_item, step_id, *, lock=False):
    workshops = ["assembly"] if step_id == "assembly" else ["sheet", "wood"]
    queryset = WorkshopTask.objects.filter(product=product, workshop__in=workshops).exclude(status="cancelled")
    queryset = queryset.filter(split_item=split_item) if split_item else queryset.filter(split_item__isnull=True)
    return queryset.select_for_update() if lock else queryset


def _purchase_required_for_production(product, split_item):
    if split_item:
        source = str(split_item.source or "")
        return split_item.category not in {"finished", "external"} and any(value in source for value in ["内部", "自有", "产品库"])
    return bool(product.process_hours)


def workshop_task_materials_ready(task):
    if task.workshop == "assembly" or not _purchase_required_for_production(task.product, task.split_item):
        return True
    return _accepted_purchase_quantity(task.product, task.split_item) >= _execution_target(task.product, task.split_item)


def _cancel_workshop_tasks_for_inventory(product, split_item, actor_id, actor_name):
    tasks = list(_workshop_scope(product, split_item, "purchase", lock=True))
    blocked = [task for task in tasks if task.status != "queued" or task.reservations.exclude(status="released").exists()]
    if blocked:
        raise DomainError(
            "车间任务已预约或已开始，不能切换为库存调用：" + "、".join(task.task_no for task in blocked),
            code="WORKSHOP_TASK_STARTED",
            status=409,
        )
    now = timezone.now().isoformat()
    for task in tasks:
        task.status = "cancelled"
        task.note = "备料方式切换为库存调用，系统取消未开始的车间任务"
        task.detail = {
            **task.detail,
            "cancelledByAction": "inventory_call",
            "cancelledAt": now,
            "cancelledBy": actor_name or actor_id,
        }
        task.save(update_fields=["status", "note", "detail", "updated_at"])
        WorkflowRecord.objects.create(
            order=task.order,
            product=task.product,
            split_item=task.split_item,
            step_id="purchase",
            action="workshop_cancel",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"{task.get_workshop_display()}任务 {task.task_no} 因库存调用被取消",
            after_state={"taskNo": task.task_no, "status": "cancelled", "reason": "inventory_call"},
        )


def _execution_completion_state(product, split_item, step_id, *, lock=False):
    target = _execution_target(product, split_item)
    if step_id == "purchase":
        inventory = _execution_scope(
            StageExecutionBatch.objects.filter(
                product=product,
                step_id="purchase",
                action="inventory_call",
            ).exclude(status__in=["failed", "returned"]),
            split_item,
        ).order_by("-sequence").first()
        if inventory:
            complete = inventory.cumulative_quantity >= target and inventory.status == "completed"
            return complete, [] if complete else ["库存调用尚未完成"]

        tasks = _workshop_scope(product, split_item, "purchase", lock=lock)
        task_count = tasks.count()
        handed_off_count = tasks.filter(status="handoff", inspection_result="检验合格").count()
        purchase_started = _purchase_scope(product, split_item, "purchase_order").exclude(status="returned").exists()
        purchase_complete = _accepted_purchase_quantity(product, split_item) >= target
        blockers = []
        if task_count and handed_off_count != task_count:
            blockers.append(f"车间任务尚未全部检验合格并交接（{handed_off_count}/{task_count}）")
        purchase_required = task_count and _purchase_required_for_production(product, split_item)
        if purchase_required and not purchase_started:
            blockers.append("内部生产所需零部件采购尚未下单")
        elif purchase_started and not purchase_complete:
            blockers.append("采购合格到货数量尚未达到需求")
        return bool(task_count or purchase_started) and not blockers, blockers

    if step_id == "assembly":
        tasks = _workshop_scope(product, split_item, "assembly", lock=lock)
        task_count = tasks.count()
        if not task_count:
            batch = _execution_scope(
                StageExecutionBatch.objects.filter(
                    product=product,
                    step_id="assembly",
                    action="assembly_delivery",
                    status="completed",
                ),
                split_item,
            ).order_by("-sequence").first()
            complete = bool(batch and batch.cumulative_quantity >= target)
            return complete, [] if complete else ["装配交付尚未完成"]
        handed_off_count = tasks.filter(status="handoff", inspection_result="检验合格").count()
        complete = handed_off_count == task_count
        return complete, [] if complete else [f"装配任务尚未全部检验合格并交接（{handed_off_count}/{task_count}）"]

    return False, ["当前节点尚未完成"]


def _purchase_kind_for_target(product, split_item, *, default="part"):
    """Return the effective procurement route for a product execution target.

    A product can have several purchase orders and arrival batches (for
    partial delivery or replenishment).  The latest non-returned record is the
    authoritative route for the quantity that completed the purchase stage.
    Missing metadata is treated as a parts/self-production route for legacy
    rows, which preserves the historical assembly path.
    """
    arrivals = _purchase_scope(product, split_item, "purchase_arrival").exclude(
        status="returned",
    ).order_by("-sequence", "-id")
    for batch in arrivals:
        detail = batch.detail if isinstance(batch.detail, dict) else {}
        value = str(detail.get("purchaseKind") or "").strip().lower()
        if value in {"finished", "part"}:
            return value
    orders = _purchase_scope(product, split_item, "purchase_order").exclude(
        status="returned",
    ).order_by("-sequence", "-id")
    for batch in orders:
        detail = batch.detail if isinstance(batch.detail, dict) else {}
        value = str(detail.get("purchaseKind") or "").strip().lower()
        if value in {"finished", "part"}:
            return value
    return default


def _mark_finished_purchase_assembly_skipped(product, *, quantity, actor_name=""):
    """Close the assembly stage when a purchased finished good bypasses it."""
    stage = product.workflow_stages.select_for_update().filter(step_id="assembly").first()
    if not stage:
        return
    now = timezone.now()
    stage.status = "completed"
    stage.started_at = stage.started_at or now
    stage.completed_at = now
    stage.completed_quantity = quantity
    stage.owner = stage.owner or actor_name or product.order.owner
    stage.conclusion = "成品采购完成，跳过装配"
    stage.detail = {
        **(stage.detail if isinstance(stage.detail, dict) else {}),
        "skipped": True,
        "skipReason": "finished_purchase",
    }
    stage.save()


def _advance_execution_target(product, split_item, step_id):
    next_step = PRODUCT_STEPS[PRODUCT_STEPS.index(step_id) + 1]
    finished_purchase = step_id == "purchase" and _purchase_kind_for_target(product, split_item) == "finished"
    if finished_purchase:
        next_step = "quality"
    next_index = PRODUCT_STEPS.index(next_step)
    if split_item:
        split_item.step_index = next_index
        split_item.current_step = next_step
        split_item.save(update_fields=["step_index", "current_step", "updated_at"])
        if product.split_items.exclude(step_index__gte=next_index).exists():
            return False
    if finished_purchase:
        _mark_finished_purchase_assembly_skipped(
            product,
            quantity=_execution_target(product, split_item),
        )
    product.step_index = next_index
    product.current_step = next_step
    product.logistics_status = "已完成入库，等待出库" if step_id == "warehouse" else f"{product.get_current_step_display()}处理中"
    product.save()
    return True


def _workshop_handoff_batch(task, payload, actor_id, actor_name):
    step_id = "assembly" if task.workshop == "assembly" else "purchase"
    action = "assembly_delivery" if step_id == "assembly" else "workshop_production"
    scope = _workshop_scope(task.product, task.split_item, step_id, lock=True)
    tasks = list(scope.order_by("task_no"))
    handed_off = [item for item in tasks if item.status == "handoff" and item.inspection_result == "检验合格"]
    target = _execution_target(task.product, task.split_item)
    completed = target if len(handed_off) == len(tasks) else Decimal("0")
    batches = _execution_scope(
        StageExecutionBatch.objects.select_for_update().filter(
            product=task.product,
            step_id=step_id,
            action=action,
        ),
        task.split_item,
    )
    previous = batches.exclude(status__in=["failed", "returned"]).order_by("-sequence").first()
    previous_total = previous.cumulative_quantity if previous else Decimal("0")
    sequence = (batches.aggregate(value=Max("sequence"))["value"] or 0) + 1
    inspection_records = task.detail.get("inspectionRecords", []) if isinstance(task.detail, dict) else []
    inspection_files = inspection_records[-1].get("attachments", []) if inspection_records else []
    handoff_files = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
    batch = StageExecutionBatch.objects.create(
        order=task.order,
        product=task.product,
        split_item=task.split_item,
        step_id=step_id,
        action=action,
        sequence=sequence,
        quantity=max(Decimal("0"), completed - previous_total),
        cumulative_quantity=completed,
        target_quantity=target,
        unit=task.split_item.unit if task.split_item else task.product.unit,
        status="completed" if completed == target else "partial",
        owner_id=actor_id,
        owner=actor_name or actor_id or task.owner,
        actual_at=task.handed_off_at or timezone.now(),
        conclusion="全部车间任务已检验合格并交接" if completed == target else "车间任务部分交接",
        note=str(payload.get("note") or task.note or ""),
        detail={
            "taskNo": task.task_no,
            "workshop": task.workshop,
            "taskCompletedQuantity": float(task.completed_quantity),
            "requiredTaskNos": [item.task_no for item in tasks],
            "handedOffTaskNos": [item.task_no for item in handed_off],
            "inspectionResult": task.inspection_result,
            "synchronizedFrom": "workshop_handoff",
        },
        attachments=list(dict.fromkeys([*inspection_files, *handoff_files])),
        created_by=actor_name or actor_id,
    )
    return batch, step_id


def sync_workshop_handoff(task, payload, *, actor_id="", actor_name=""):
    if task.status != "handoff" or task.inspection_result != "检验合格":
        raise DomainError("只有检验合格并完成交接的车间任务才能回写订单", code="WORKSHOP_HANDOFF_REQUIRED", status=409)
    batch, step_id = _workshop_handoff_batch(task, payload, actor_id, actor_name)
    complete, blockers = _execution_completion_state(task.product, task.split_item, step_id, lock=True)
    advanced_parent = _advance_execution_target(task.product, task.split_item, step_id) if complete else False
    stage = task.product.workflow_stages.select_for_update().filter(step_id=step_id).first()
    if stage:
        stage.status = "completed" if advanced_parent else "in_progress"
        stage.started_at = stage.started_at or task.started_at or timezone.now()
        stage.completed_at = timezone.now() if advanced_parent else None
        stage.completed_quantity = batch.cumulative_quantity
        stage.conclusion = batch.conclusion if not blockers else "；".join(blockers)
        stage.owner = batch.owner
        stage.detail = {
            **stage.detail,
            "latestBatchId": batch.id,
            "latestAction": batch.action,
            "latestWorkshopTaskNo": task.task_no,
        }
        stage.save()
    if not complete:
        task.product.logistics_status = "；".join(blockers) or "车间任务部分交接"
        task.product.save(update_fields=["logistics_status", "updated_at"])
    sync_order_stage(task.order)
    return {
        "batchId": batch.id,
        "batchStatus": batch.status,
        "stepId": step_id,
        "advancedParent": advanced_parent,
        "blockers": blockers,
    }


def _return_completed_batches(product, split_item, step_id, action):
    queryset = StageExecutionBatch.objects.select_for_update().filter(
        product=product,
        step_id=step_id,
        action=action,
        status="completed",
    )
    queryset = _execution_scope(queryset, split_item)
    queryset.update(status="returned")


def _create_execution_batch(order, product, split_item, step_id, action, payload, actor_id, actor_name):
    target = _execution_target(product, split_item)
    queryset = _execution_scope(
        StageExecutionBatch.objects.select_for_update().filter(
            product=product,
            step_id=step_id,
            action=action,
        ),
        split_item,
    )
    previous = queryset.exclude(status__in=["failed", "returned"]).order_by("-sequence").first()
    previous_total = previous.cumulative_quantity if previous else Decimal("0")
    quantity = as_decimal(payload.get("quantity"), "本次数量", minimum=Decimal("0.001"))
    if action == "inventory_call" and quantity != quantity.to_integral_value():
        raise DomainError("库存调用数量必须是整数", code="INTEGER_QUANTITY_REQUIRED")
    if quantity > target - previous_total:
        raise DomainError("本次数量不能超过当前剩余数量", code="QUANTITY_EXCEEDED")
    attachments = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
    if action == "inspection" and not attachments:
        raise DomainError("产品检验必须上传检验照片或报告", code="INSPECTION_FILE_REQUIRED")
    if action == "warehouse_entry":
        if not str(payload.get("warehouse") or "").strip():
            raise DomainError("入库必须填写库位", code="WAREHOUSE_REQUIRED")
        if not str(payload.get("receiptNo") or "").strip():
            raise DomainError("入库必须填写入库单号", code="WAREHOUSE_RECEIPT_REQUIRED")
        if not attachments:
            raise DomainError("入库必须上传入库单或现场附件", code="WAREHOUSE_FILE_REQUIRED")
    completed = previous_total + quantity
    done = completed == target
    if payload.get("done") is True and not done:
        raise DomainError("仍有剩余数量，不能标记本节点完成", code="EXECUTION_REMAINS")
    sequence = (queryset.aggregate(value=Max("sequence"))["value"] or 0) + 1
    detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}
    for key in (
        "warehouse", "receiptNo", "parts", "processHours", "packageStatus",
        "inventoryLocation", "stockLocation", "materialIssueNo", "issueNo",
    ):
        if key in payload:
            detail[key] = payload[key]
    owner_id, owner = _execution_owner(payload, actor_id, actor_name)
    batch = StageExecutionBatch.objects.create(
        order=order,
        product=product,
        split_item=split_item,
        step_id=step_id,
        action=action,
        sequence=sequence,
        quantity=quantity,
        cumulative_quantity=completed,
        target_quantity=target,
        unit=split_item.unit if split_item else product.unit,
        status="completed" if done else "partial",
        owner_id=owner_id,
        owner=owner,
        supplier=str(payload.get("supplier") or ""),
        required_date=parse_date(payload.get("requiredDate"), "要求日期"),
        actual_at=parse_datetime(payload.get("actualAt"), "实际完成时间") or timezone.now(),
        conclusion=str(payload.get("conclusion") or ("工作完毕" if done else "部分完成")),
        note=str(payload.get("note") or ""),
        detail=detail,
        attachments=attachments,
        created_by=actor_name or actor_id,
    )
    return batch, done


def _purchase_scope(product, split_item, action):
    return _execution_scope(
        StageExecutionBatch.objects.select_for_update().filter(
            product=product,
            step_id="purchase",
            action=action,
        ),
        split_item,
    )


def _accepted_purchase_quantity(product, split_item):
    latest = _purchase_scope(product, split_item, "purchase_arrival").exclude(status="returned").order_by("-sequence").first()
    return latest.cumulative_quantity if latest else Decimal("0")


def _purchase_order(order, product, split_item, payload, actor_id, actor_name):
    target = _execution_target(product, split_item)
    supplier = str(payload.get("supplier") or "").strip()
    required_date = parse_date(payload.get("requiredDate"), "要求到货日期")
    purchase_order_no = str(payload.get("purchaseOrderNo") or "").strip()
    purchase_kind = str(payload.get("purchaseKind") or "").strip()
    # Replenishment orders commonly omit the route because it is already
    # established by an earlier batch. Inherit that route; a first purchase
    # defaults to finished-goods procurement and is still constrained by the
    # workshop/material checks below.
    if not purchase_kind:
        purchase_kind = _purchase_kind_for_target(
            product,
            split_item,
            default="finished",
        )
    if purchase_kind not in {"finished", "part"}:
        raise DomainError("采购类型无效", code="INVALID_PURCHASE_KIND")
    if _workshop_scope(product, split_item, "purchase", lock=True).exists() and _purchase_required_for_production(product, split_item) and purchase_kind != "part":
        raise DomainError("内部车间生产必须选择零部件采购", code="PART_PURCHASE_REQUIRED")
    if not supplier or not required_date or not purchase_order_no:
        raise DomainError("采购下单必须填写采购单号、供应商和要求到货日期", code="PURCHASE_FIELDS_REQUIRED")
    if StageExecutionBatch.objects.filter(
        product=product,
        action="purchase_order",
        detail__purchaseOrderNo=purchase_order_no,
    ).exists():
        raise DomainError("采购单号已存在", code="PURCHASE_ORDER_EXISTS", status=409)
    quantity = as_decimal(payload.get("quantity"), "采购数量", minimum=Decimal("0.001"))
    if quantity != quantity.to_integral_value():
        raise DomainError("采购数量必须是整数", code="INTEGER_QUANTITY_REQUIRED")
    accepted = _accepted_purchase_quantity(product, split_item)
    outstanding = Decimal("0")
    for purchase in _purchase_scope(product, split_item, "purchase_order").exclude(status="returned"):
        received = _purchase_scope(product, split_item, "purchase_arrival").filter(
            detail__purchaseBatchId=purchase.id,
        ).exclude(status="returned").aggregate(value=Sum("quantity"))["value"] or Decimal("0")
        outstanding += max(Decimal("0"), purchase.quantity - received)
    if accepted + outstanding + quantity > target:
        raise DomainError("采购数量超过当前待采购数量", code="PURCHASE_QUANTITY_EXCEEDED")
    quotes = payload.get("supplierQuotes") if isinstance(payload.get("supplierQuotes"), list) else []
    normalized_quotes = []
    for quote in quotes:
        if not isinstance(quote, dict) or not str(quote.get("supplier") or "").strip():
            continue
        normalized_quotes.append({
            "supplier": str(quote.get("supplier") or "").strip(),
            "unitPrice": float(as_decimal(quote.get("unitPrice") or 0, "供应商报价")),
            "note": str(quote.get("note") or "").strip(),
        })
    unit_price = as_decimal(payload.get("unitPrice") or 0, "采购单价")
    if not any(item["supplier"] == supplier for item in normalized_quotes):
        normalized_quotes.append({"supplier": supplier, "unitPrice": float(unit_price), "note": "最终选定"})
    comparison_note = str(payload.get("comparisonNote") or "").strip()
    if len({item["supplier"] for item in normalized_quotes}) < 2 and not comparison_note:
        raise DomainError("采购下单必须至少比较两家供应商，单一来源时填写说明", code="SUPPLIER_COMPARISON_REQUIRED")
    queryset = _purchase_scope(product, split_item, "purchase_order")
    sequence = (queryset.aggregate(value=Max("sequence"))["value"] or 0) + 1
    attachments = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
    if not attachments:
        raise DomainError("采购下单必须上传采购单或询价凭证", code="PURCHASE_ORDER_FILE_REQUIRED")
    owner_id, owner = _execution_owner(payload, actor_id, actor_name)
    batch = StageExecutionBatch.objects.create(
        order=order,
        product=product,
        split_item=split_item,
        step_id="purchase",
        action="purchase_order",
        sequence=sequence,
        quantity=quantity,
        cumulative_quantity=accepted + outstanding + quantity,
        target_quantity=target,
        unit=split_item.unit if split_item else product.unit,
        status="partial",
        owner_id=owner_id,
        owner=owner,
        supplier=supplier,
        required_date=required_date,
        actual_at=parse_datetime(payload.get("actualAt"), "下单时间") or timezone.now(),
        conclusion="采购下单已登记，等待到货",
        note=str(payload.get("note") or ""),
        detail={
            "purchaseOrderNo": purchase_order_no,
            "purchaseKind": purchase_kind,
            "unitPrice": float(unit_price),
            "supplierQuotes": normalized_quotes,
            "comparisonNote": comparison_note,
            "reminderDays": payload.get("reminderDays") if isinstance(payload.get("reminderDays"), list) else [],
        },
        attachments=attachments,
        created_by=actor_name or actor_id,
    )
    return batch, False


def _purchase_arrival(order, product, split_item, payload, actor_id, actor_name):
    try:
        purchase_batch_id = int(payload.get("purchaseBatchId"))
    except (TypeError, ValueError) as exc:
        raise DomainError("采购到货必须选择采购单", code="PURCHASE_ORDER_REQUIRED") from exc
    purchase = _purchase_scope(product, split_item, "purchase_order").filter(pk=purchase_batch_id).first()
    if not purchase or purchase.status == "returned":
        raise DomainError("采购单不存在或已失效", code="PURCHASE_ORDER_REQUIRED", status=409)
    inspection = str(payload.get("purchaseInspection") or "").strip()
    allowed = {"到货检验合格", "部分合格，需补货", "不合格，需退换"}
    if inspection not in allowed:
        raise DomainError("采购到货必须填写到货检验情况", code="PURCHASE_INSPECTION_REQUIRED")
    quantity = as_decimal(payload.get("quantity"), "本次到货数量", minimum=Decimal("0.001"))
    if quantity != quantity.to_integral_value():
        raise DomainError("本次到货数量必须是整数", code="INTEGER_QUANTITY_REQUIRED")
    arrivals = _purchase_scope(product, split_item, "purchase_arrival").exclude(status="returned")
    received_for_order = arrivals.filter(detail__purchaseBatchId=purchase.id).aggregate(value=Sum("quantity"))["value"] or Decimal("0")
    if quantity > purchase.quantity - received_for_order:
        raise DomainError("本次到货数量不能超过采购单剩余数量", code="PURCHASE_ARRIVAL_EXCEEDED")
    accepted_this = quantity if inspection == "到货检验合格" else as_decimal(payload.get("acceptedQuantity") or 0, "本次合格数量")
    if inspection == "部分合格，需补货" and (accepted_this <= 0 or accepted_this >= quantity):
        raise DomainError("部分合格时必须填写小于到货数的合格数量", code="PURCHASE_ACCEPTED_QUANTITY_REQUIRED")
    if inspection == "不合格，需退换" and accepted_this != 0:
        raise DomainError("不合格到货不能计入合格数量", code="PURCHASE_ACCEPTED_QUANTITY_INVALID")
    accepted_before = _accepted_purchase_quantity(product, split_item)
    target = _execution_target(product, split_item)
    if accepted_before + accepted_this > target:
        raise DomainError("合格到货数量超过当前需求数量", code="PURCHASE_QUANTITY_EXCEEDED")
    attachments = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
    if not attachments:
        raise DomainError("采购到货必须上传送货单或检验凭证", code="PURCHASE_ARRIVAL_FILE_REQUIRED")
    sequence = (arrivals.aggregate(value=Max("sequence"))["value"] or 0) + 1
    completed = accepted_before + accepted_this
    done = completed == target
    owner_id, owner = _execution_owner(payload, actor_id, actor_name)
    batch = StageExecutionBatch.objects.create(
        order=order,
        product=product,
        split_item=split_item,
        step_id="purchase",
        action="purchase_arrival",
        sequence=sequence,
        quantity=quantity,
        cumulative_quantity=completed,
        target_quantity=target,
        unit=split_item.unit if split_item else product.unit,
        status="completed" if done else "failed" if accepted_this == 0 and inspection == "不合格，需退换" else "partial",
        owner_id=owner_id,
        owner=owner,
        supplier=purchase.supplier,
        required_date=purchase.required_date,
        actual_at=parse_datetime(payload.get("actualAt"), "实际到货时间") or timezone.now(),
        conclusion=inspection,
        note=str(payload.get("note") or ""),
        detail={
            "purchaseBatchId": purchase.id,
            "purchaseOrderNo": purchase.detail.get("purchaseOrderNo", ""),
            "purchaseKind": purchase.detail.get("purchaseKind", "finished"),
            "acceptedQuantity": float(accepted_this),
        },
        attachments=attachments,
        created_by=actor_name or actor_id,
    )
    received_after = received_for_order + quantity
    purchase.detail = {**purchase.detail, "receivedQuantity": float(received_after)}
    if received_after == purchase.quantity:
        purchase.status = "completed" if arrivals.filter(detail__purchaseBatchId=purchase.id).exclude(status="failed").exists() or accepted_this > 0 else "failed"
    purchase.save(update_fields=["status", "detail"])
    return batch, done


@transaction.atomic
def transition_product(order_no, product_no, payload, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.select_for_update().get(order_no=order_no, deleted_at__isnull=True)
    product = OrderProduct.objects.select_for_update().get(order=order, product_no=product_no)
    action = str(payload.get("action") or "complete")
    if action in {"finished_purchase", "part_purchase"}:
        payload = {**payload, "purchaseKind": "finished" if action == "finished_purchase" else "part"}
        action = "purchase_order"
    step_id = str(payload.get("stepId") or product.current_step)
    if step_id in {"shipped", "delivered"}:
        raise DomainError("出库和签收必须通过发货管理办理", code="USE_SHIPMENT_FLOW", status=409)
    if step_id != product.current_step:
        raise DomainError("只能处理产品当前节点", code="INVALID_PRODUCT_STEP", status=409)
    stage_step = "shipping" if step_id in {"shipped", "delivered"} else step_id
    stage = product.workflow_stages.select_for_update().filter(step_id=stage_step).first()
    split_item = None
    if payload.get("splitItemId") not in {None, ""}:
        split_item = product.split_items.select_for_update().filter(pk=payload.get("splitItemId")).first()
        if not split_item:
            raise DomainError("拆单项不属于当前产品", code="INVALID_SPLIT_ITEM")
        if split_item.current_step != step_id:
            raise DomainError("只能处理拆单项当前节点", code="INVALID_SPLIT_STEP", status=409)
    if action in EXECUTION_ACTIONS and product.split_mode == "split" and not split_item:
        raise DomainError("拆单产品必须选择具体拆单项办理", code="SPLIT_ITEM_REQUIRED", status=409)
    before = {"currentStep": product.current_step, "stepIndex": product.step_index}
    now = timezone.now()
    if action == "start":
        if stage and stage.status == "completed":
            raise DomainError("该节点已完成", code="STAGE_ALREADY_COMPLETED", status=409)
        if stage:
            stage.status = "in_progress"
            stage.started_at = stage.started_at or now
            stage.owner_id, stage.owner = _execution_owner(payload, actor_id, actor_name)
            stage.detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else stage.detail
            stage.save()
    elif action == "rework":
        if step_id != "quality":
            raise DomainError("只有检验节点可以发起返工", code="REWORK_NOT_ALLOWED", status=409)
        target = split_item or product
        target.current_step = "assembly"
        target.step_index = PRODUCT_STEPS.index("assembly")
        if split_item:
            target.save(update_fields=["current_step", "step_index", "updated_at"])
            product.current_step = "assembly"
            product.step_index = PRODUCT_STEPS.index("assembly")
        else:
            target.save()
        product.logistics_status = "检验不合格，返工中"
        product.save()
        if stage:
            stage.status = "rework"
            stage.conclusion = str(payload.get("conclusion") or "检验不合格")
            stage.detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else {}
            stage.save()
        _return_completed_batches(product, split_item, "assembly", "assembly_delivery")
    elif action in EXECUTION_ACTIONS:
        expected_steps = {
            "inventory_call": "purchase",
            "purchase_order": "purchase",
            "purchase_arrival": "purchase",
            "workshop_production": "purchase",
            "assembly_delivery": "assembly",
            "inspection": "quality",
            "warehouse_entry": "warehouse",
        }
        if expected_steps[action] != step_id:
            raise DomainError("节点操作与当前节点不匹配", code="INVALID_EXECUTION_ACTION")
        # ``none`` is retained as a read-compatibility alias for databases
        # that have not run migration 0029 yet.  The prototype semantics are
        # explicit: no split means the complete product advances as one unit.
        if product.split_mode == "none":
            product.split_mode = "no_split"
            product.save(update_fields=["split_mode", "updated_at"])
        if action == "workshop_production":
            raise DomainError(
                "车间生产必须在车间排单中完成生产、检验和交接，由系统自动回写订单节点",
                code="USE_WORKSHOP_TASK_FLOW",
                status=409,
            )
        if action == "inventory_call":
            _cancel_workshop_tasks_for_inventory(product, split_item, actor_id, actor_name)
        if action == "assembly_delivery" and _workshop_scope(product, split_item, "assembly", lock=True).exists():
            raise DomainError(
                "该产品已有装配车间任务，必须完成检验和交接后由系统自动回写",
                code="USE_WORKSHOP_TASK_FLOW",
                status=409,
            )
        if action == "inventory_call":
            conflicting = {"purchase_order", "purchase_arrival", "workshop_production", "finished_purchase", "part_purchase"}
        else:
            conflicting = {"inventory_call"}
        conflicts = _execution_scope(
            StageExecutionBatch.objects.filter(product=product, step_id=step_id, action__in=conflicting),
            split_item,
        )
        if conflicts.exists():
            raise DomainError("库存调用与采购/生产方式不能同时使用", code="PURCHASE_METHOD_CONFLICT", status=409)
        if action == "purchase_order":
            batch, done = _purchase_order(order, product, split_item, payload, actor_id, actor_name)
        elif action == "purchase_arrival":
            batch, done = _purchase_arrival(order, product, split_item, payload, actor_id, actor_name)
        else:
            batch = None
            done = False
        if action == "inspection":
            source = _execution_scope(
                StageExecutionBatch.objects.filter(product=product, step_id="assembly", action="assembly_delivery", status="completed"),
                split_item,
            )
            # Purchased finished goods do not pass through our assembly
            # workshop. Their accepted arrival is the physical hand-off into
            # quality inspection and is therefore a valid inspection source.
            if not source.exists() and _purchase_kind_for_target(product, split_item) == "finished":
                source = _execution_scope(
                    StageExecutionBatch.objects.filter(
                        product=product,
                        step_id="purchase",
                        action="purchase_arrival",
                        status="completed",
                        detail__purchaseKind="finished",
                    ),
                    split_item,
                )
            if not source.exists():
                raise DomainError("装配交付或成品采购到货并提交检验后才能登记检验", code="ASSEMBLY_HANDOFF_REQUIRED", status=409)
            conclusion = str(payload.get("conclusion") or "").strip()
            if conclusion not in {"检验合格", "检验不合格，返工处理"}:
                raise DomainError("检验必须选择合格或不合格", code="INSPECTION_CONCLUSION_REQUIRED")
            if conclusion == "检验不合格，返工处理":
                batch, _ = _create_execution_batch(order, product, split_item, step_id, action, payload, actor_id, actor_name)
                batch.status = "failed"
                batch.save(update_fields=["status"])
                WorkflowRecord.objects.create(
                    order=order,
                    product=product,
                    split_item=split_item,
                    step_id="quality",
                    action="inspection",
                    actor_id=actor_id,
                    actor_name=actor_name,
                    note=str(payload.get("note") or conclusion),
                    before_state=before,
                    after_state={"batchId": batch.id, "status": "failed", "conclusion": conclusion},
                    attachments=batch.attachments,
                )
                return transition_product(order_no, product_no, {**payload, "action": "rework", "splitItemId": split_item.id if split_item else None}, actor_id=actor_id, actor_name=actor_name)
        if action == "warehouse_entry":
            inspection = _execution_scope(
                StageExecutionBatch.objects.filter(product=product, step_id="quality", action="inspection", status="completed", conclusion="检验合格"),
                split_item,
            )
            if not inspection.exists():
                raise DomainError("检验合格后才能办理入库", code="INSPECTION_REQUIRED", status=409)
            # A quality record is quantity-scoped.  Do not allow a warehouse
            # entry (and consequently a shipment) to exceed the quantity that
            # has actually passed inspection.  Check the first entry as well as
            # later partial entries against the cumulative quantity.
            inspected_quantity = inspection.order_by("-sequence", "-id").first().cumulative_quantity
            warehouse_batches = _execution_scope(
                StageExecutionBatch.objects.filter(product=product, step_id="warehouse", action="warehouse_entry")
                .exclude(status__in=["failed", "returned"]),
                split_item,
            )
            warehouse_previous = warehouse_batches.order_by("-sequence", "-id").first()
            requested_quantity = as_decimal(payload.get("quantity"), "本次入库数量", minimum=Decimal("0.001"))
            previous_warehouse_quantity = warehouse_previous.cumulative_quantity if warehouse_previous else Decimal("0")
            if previous_warehouse_quantity + requested_quantity > inspected_quantity:
                raise DomainError(
                    "本次入库数量不能超过已检验合格数量",
                    code="WAREHOUSE_QUANTITY_EXCEEDED",
                )
        if batch is None:
            batch, done = _create_execution_batch(order, product, split_item, step_id, action, payload, actor_id, actor_name)
        advanced_parent = False
        completion_blockers = []
        requirements_complete = done
        if done and step_id in {"purchase", "assembly"}:
            requirements_complete, completion_blockers = _execution_completion_state(product, split_item, step_id, lock=True)
        if requirements_complete:
            advanced_parent = _advance_execution_target(product, split_item, step_id)
        if stage:
            stage.status = "completed" if advanced_parent else "in_progress"
            stage.started_at = stage.started_at or now
            stage.completed_at = now if advanced_parent else None
            stage.completed_quantity = _accepted_purchase_quantity(product, split_item) if action in {"purchase_order", "purchase_arrival"} else batch.cumulative_quantity
            stage.conclusion = batch.conclusion
            stage.owner = batch.owner
            stage.detail = {**stage.detail, "latestBatchId": batch.id, "latestAction": action}
            stage.save()
        if not done:
            product.logistics_status = (
                f"采购已下单，等待到货：{batch.quantity} {batch.unit}"
                if action == "purchase_order"
                else f"采购部分到货，合格数量 {batch.cumulative_quantity}/{batch.target_quantity} {batch.unit}"
                if action == "purchase_arrival"
                else f"{EXECUTION_ACTIONS[action]}部分完成 {batch.cumulative_quantity}/{batch.target_quantity} {batch.unit}"
            )
            product.save(update_fields=["logistics_status", "updated_at"])
        elif not requirements_complete:
            product.logistics_status = "；".join(completion_blockers)
            product.save(update_fields=["logistics_status", "updated_at"])
    elif action == "complete":
        if step_id != "pending":
            raise DomainError(
                "该节点必须通过对应的分批业务操作办理，不能直接完成",
                code="USE_STAGE_EXECUTION_FLOW",
                status=409,
            )
        completed_quantity = as_decimal(payload.get("completedQuantity") or product.quantity, "完成数量")
        if completed_quantity > product.quantity:
            raise DomainError("完成数量不能超过产品数量", code="QUANTITY_EXCEEDED")
        if stage:
            stage.status = "completed"
            stage.started_at = stage.started_at or now
            stage.completed_at = now
            stage.completed_quantity = completed_quantity
            stage.conclusion = str(payload.get("conclusion") or "完成")
            stage.owner = str(payload.get("owner") or actor_name)
            stage.detail = payload.get("detail") if isinstance(payload.get("detail"), dict) else stage.detail
            stage.save()
        product.completed_quantity = completed_quantity
        if step_id == "warehouse":
            product.logistics_status = "已完成入库，等待出库"
        else:
            next_index = PRODUCT_STEPS.index(step_id) + 1
            product.step_index = next_index
            product.current_step = PRODUCT_STEPS[next_index]
            product.logistics_status = f"{product.get_current_step_display()}处理中"
        product.save()
    else:
        raise DomainError("节点操作无效", code="INVALID_STAGE_ACTION")
    after_state = {"currentStep": product.current_step, "stepIndex": product.step_index}
    if action in EXECUTION_ACTIONS:
        latest_batch = _execution_scope(
            StageExecutionBatch.objects.filter(product=product, step_id=stage_step, action=action),
            split_item,
        ).order_by("-sequence").first()
        if latest_batch:
            after_state.update({
                "batchId": latest_batch.id,
                "quantity": float(latest_batch.quantity),
                "cumulativeQuantity": float(latest_batch.cumulative_quantity),
                "status": latest_batch.status,
            })
    WorkflowRecord.objects.create(
        order=order,
        product=product,
        step_id=stage_step,
        action=action,
        actor_id=actor_id,
        actor_name=actor_name,
        note=str(payload.get("note") or payload.get("conclusion") or EXECUTION_ACTIONS.get(action, "")),
        before_state=before,
        after_state=after_state,
        attachments=payload.get("attachments") if isinstance(payload.get("attachments"), list) else [],
    )
    sync_order_stage(order)
    return product


@transaction.atomic
def replace_product_splits(order_no, product_no, items, *, actor_id="", actor_name=""):
    if not isinstance(items, list):
        raise DomainError("拆单数据格式错误", code="INVALID_SPLIT_ITEMS")
    order = ProductionOrder.objects.get(order_no=order_no, deleted_at__isnull=True)
    product = OrderProduct.objects.select_for_update().get(order=order, product_no=product_no)
    if product.current_step not in {"pending", "purchase"}:
        raise DomainError("产品进入装配后不能修改拆单", code="SPLIT_LOCKED", status=409)
    if (
        product.execution_batches.exists()
        or product.workshop_tasks.exclude(status__in=["queued", "cancelled"]).exists()
        or product.workshop_tasks.filter(reservations__status__in=["locked", "active"]).exists()
        or WorkflowRecord.objects.filter(
            product=product,
            action__in=[
                "workshop_reserve", "workshop_start", "workshop_complete", "workshop_inspect",
                "workshop_rework", "workshop_handoff", "inventory_call", "purchase_order", "purchase_arrival",
            ],
        ).exists()
    ):
        raise DomainError("产品已有执行、预约或车间历史，不能再替换拆单定义", code="SPLIT_ACTIVITY_LOCKED", status=409)
    parsed = []
    seen_split_numbers = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise DomainError(f"拆单项第{index + 1}项必须是对象", code="INVALID_SPLIT_ITEM")
        name = str(item.get("name") or "").strip()
        category = str(item.get("category") or "").strip()
        if not name or category not in {"finished", "module", "part", "external"}:
            raise DomainError("拆单项名称或类别无效", code="INVALID_SPLIT_ITEM")
        split_no = str(item.get("splitNo") or f"{product_no}-S{index + 1:02d}").strip()
        if split_no in seen_split_numbers:
            raise DomainError("拆单编号不能重复", code="DUPLICATE_SPLIT_NO")
        seen_split_numbers.add(split_no)
        process_hours = item.get("processHours") if isinstance(item.get("processHours"), dict) else {}
        process_hours = {workshop: float(as_decimal(process_hours.get(workshop) or 0, f"{label}工时")) for workshop, label in WORKSHOP_NAMES.items()}
        parsed.append({
            "splitNo": split_no,
            "name": name,
            "category": category,
            "quantity": as_decimal(item.get("quantity") or 1, "拆单数量", minimum=Decimal("0.001")),
            "unit": str(item.get("unit") or product.unit),
            "processHours": process_hours,
            "item": item,
            "index": index,
        })
    desired_tasks = {}
    for row in parsed:
        for workshop, label in WORKSHOP_NAMES.items():
            hours = Decimal(str(row["processHours"].get(workshop) or 0))
            if hours > 0:
                desired_tasks[f"split:{product.product_no}:{row['splitNo']}:{workshop}"] = {
                    "quantity": row["quantity"],
                    "unit": row["unit"],
                    "hours": hours,
                    "processName": f"{row['name']}·{label}",
                }
    existing_tasks = list(WorkshopTask.objects.select_for_update().filter(derivation_key__startswith=f"split:{product.product_no}:"))
    for task in existing_tasks:
        desired = desired_tasks.get(task.derivation_key)
        _validate_derived_task_change(
            task,
            quantity=desired["quantity"] if desired else task.quantity,
            unit=desired["unit"] if desired else task.unit,
            hours=desired["hours"] if desired else task.standard_hours,
            process_name=desired["processName"] if desired else task.process_name,
            removing=desired is None,
        )
    # Replacing split rows should not discard execution-facing snapshots that
    # the client did not resend. Keep the previous extra payload by splitNo and
    # merge the incoming catalog/BOM snapshots below.
    previous_extras = {
        str(item.split_no): dict(item.extra)
        for item in product.split_items.select_for_update().all()
        if isinstance(item.extra, dict)
    }
    product.split_items.all().delete()
    created = []
    for row in parsed:
        item = row["item"]
        split_extra = {
            **previous_extras.get(row["splitNo"], {}),
            **(item.get("extra") if isinstance(item.get("extra"), dict) else {}),
        }
        catalog_snapshot = item.get("catalogSnapshot")
        if not isinstance(catalog_snapshot, dict):
            catalog_snapshot = item.get("catalog_snapshot")
        if isinstance(catalog_snapshot, dict):
            split_extra["catalogSnapshot"] = catalog_snapshot
        bom_snapshot = item.get("bom")
        if not isinstance(bom_snapshot, (dict, list)):
            bom_snapshot = item.get("bomSnapshot")
        if not isinstance(bom_snapshot, (dict, list)):
            bom_snapshot = item.get("BOM")
        if not isinstance(bom_snapshot, (dict, list)) and isinstance(catalog_snapshot, dict):
            bom_snapshot = catalog_snapshot.get("bom") or catalog_snapshot.get("bomSnapshot") or catalog_snapshot.get("BOM")
        if not isinstance(bom_snapshot, (dict, list)):
            existing_bom = split_extra.get("bom") or split_extra.get("bomSnapshot") or split_extra.get("BOM")
            bom_snapshot = existing_bom if isinstance(existing_bom, (dict, list)) else None
        if isinstance(bom_snapshot, (dict, list)):
            split_extra["bom"] = bom_snapshot
        created.append(ProductSplitItem(
            split_no=row["splitNo"],
            product=product,
            sequence=row["index"],
            category=row["category"],
            sub_category=str(item.get("subCategory") or ""),
            code=str(item.get("code") or ""),
            name=row["name"],
            brand=str(item.get("brand") or ""),
            source=str(item.get("source") or ""),
            owner=str(item.get("owner") or ""),
            quantity=row["quantity"],
            unit=row["unit"],
            current_step=product.current_step,
            step_index=product.step_index,
            process_hours=row["processHours"],
            drawings=item.get("drawings") if isinstance(item.get("drawings"), list) else [],
            extra=split_extra,
        ))
    ProductSplitItem.objects.bulk_create(created)
    WorkshopTask.objects.filter(pk__in=[task.pk for task in existing_tasks if task.derivation_key not in desired_tasks]).delete()
    for split_item in product.split_items.all():
        sync_derived_workshop_tasks(order, product, split_item, actor_id=actor_id, actor_name=actor_name)
    product.split_mode = "split" if created else "no_split"
    product.save(update_fields=["split_mode", "updated_at"])
    WorkflowRecord.objects.create(
        order=order,
        product=product,
        step_id="purchase",
        action="split",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"更新产品拆单，共 {len(created)} 项",
        after_state={"splitCount": len(created), "derivedWorkshopTaskCount": len(desired_tasks)},
    )
    return product


@transaction.atomic
def set_product_split_mode(order_no, product_no, mode, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.get(order_no=order_no, deleted_at__isnull=True)
    product = OrderProduct.objects.select_for_update().get(order=order, product_no=product_no)
    if product.current_step not in {"pending", "purchase"}:
        raise DomainError("产品进入装配后不能修改拆单方式", code="SPLIT_LOCKED", status=409)
    if mode != product.split_mode and (
        product.execution_batches.exists()
        or product.workshop_tasks.exclude(status__in=["queued", "cancelled"]).exists()
        or product.workshop_tasks.filter(reservations__status__in=["locked", "active"]).exists()
    ):
        raise DomainError("产品已有执行、预约或车间历史，不能再修改拆单方式", code="SPLIT_ACTIVITY_LOCKED", status=409)
    if mode not in {"split", "no_split"}:
        raise DomainError("拆单方式无效", code="INVALID_SPLIT_MODE")
    if mode == "split" and not product.split_items.exists():
        raise DomainError("选择拆单时至少需要一个拆单项", code="SPLIT_ITEM_REQUIRED")
    if mode == "no_split" and product.split_items.exists():
        raise DomainError("已有拆单项，清空拆单项后才能选择不拆单", code="SPLIT_ITEMS_EXIST", status=409)
    product.split_mode = mode
    product.save(update_fields=["split_mode", "updated_at"])
    WorkflowRecord.objects.create(
        order=order,
        product=product,
        step_id="purchase",
        action="split_decision",
        actor_id=actor_id,
        actor_name=actor_name,
        note="选择拆单" if mode == "split" else "选择不拆单",
        after_state={"splitMode": mode},
    )
    return product


@transaction.atomic
def update_product(order_no, product_no, payload, *, actor_id="", actor_name=""):
    """Update editable product/detail fields and retain an audit trail.

    Product identity and execution-driving fields are mutable while the order is
    still a demand. Once the order has been accepted, those fields are frozen;
    otherwise a late quantity/source change could invalidate purchasing,
    workshop tasks, shipping and finance facts already recorded downstream.
    """
    if not isinstance(payload, dict):
        raise DomainError("产品资料格式错误", code="INVALID_PRODUCT_PAYLOAD")
    order = ProductionOrder.objects.select_for_update().get(
        order_no=order_no,
        deleted_at__isnull=True,
    )
    product = OrderProduct.objects.select_for_update().get(order=order, product_no=product_no)
    expected_version = str(payload.get("version") or "").strip()
    if expected_version and expected_version != str(order.version):
        raise DomainError("订单已被其他用户更新，请刷新后重试", code="VERSION_CONFLICT", status=409)

    locked_fields = {
        "name", "specification", "productType", "quantity", "unit", "dueDate",
        "requirement", "remark", "customRequirements", "processHours", "attachments",
    }
    if order.accepted_at and any(field in payload for field in locked_fields):
        raise DomainError("订单接单后产品资料已锁定，如需变更请走变更流程", code="PRODUCT_BASIS_LOCKED", status=409)

    before = {
        "name": product.name,
        "specification": product.specification,
        "productType": product.product_type,
        "quantity": str(product.quantity),
        "unit": product.unit,
        "dueDate": product.due_date.isoformat() if product.due_date else "",
        "requirement": product.requirement,
        "remark": product.remark,
        "customRequirements": product.custom_requirements,
        "processHours": product.process_hours,
        "attachments": product.attachments,
    }
    mappings = {
        "name": ("name", lambda value: str(value or "").strip()),
        "specification": ("specification", lambda value: str(value or "").strip()),
        "requirement": ("requirement", lambda value: str(value or "").strip()),
        "remark": ("remark", lambda value: str(value or "").strip()),
        "unit": ("unit", lambda value: str(value or "").strip() or product.unit),
    }
    for source, (target, cleaner) in mappings.items():
        if source in payload:
            value = cleaner(payload.get(source))
            if target == "name" and not value:
                raise DomainError("产品名称不能为空", code="PRODUCT_NAME_REQUIRED")
            setattr(product, target, value)
    if "productType" in payload:
        product.product_type = validate_contract_product_type(payload.get("productType"))
    if "quantity" in payload:
        product.quantity = as_decimal(payload.get("quantity"), "产品数量", minimum=Decimal("0.001"))
    if "dueDate" in payload:
        product.due_date = parse_date(payload.get("dueDate"), "产品交期")
    if "customRequirements" in payload:
        if not isinstance(payload.get("customRequirements"), dict):
            raise DomainError("定制要求格式错误", code="INVALID_CUSTOM_REQUIREMENTS")
        product.custom_requirements = payload["customRequirements"]
    if "processHours" in payload:
        raw_hours = payload.get("processHours")
        if not isinstance(raw_hours, dict):
            raise DomainError("生产工时格式错误", code="INVALID_PROCESS_HOURS")
        product.process_hours = {
            workshop: float(as_decimal(raw_hours.get(workshop) or 0, f"{label}工时"))
            for workshop, label in WORKSHOP_NAMES.items()
        }
    if "attachments" in payload:
        if not isinstance(payload.get("attachments"), list):
            raise DomainError("产品附件格式错误", code="INVALID_PRODUCT_ATTACHMENTS")
        product.attachments = [str(item).strip() for item in payload["attachments"] if str(item).strip()]

    product.save()
    # Process-hour edits update the derived workshop projection while it is
    # still safe to do so. The helper enforces reservation/start locks.
    if (
        {"processHours", "customRequirements"}.intersection(payload)
        and product.current_step in {"pending", "purchase"}
    ):
        sync_derived_workshop_tasks(order, product, None, actor_id=actor_id, actor_name=actor_name)
    order.version += 1
    order.updated_by = actor_name or actor_id
    order.save(update_fields=["version", "updated_by", "updated_at"])
    after = {
        "name": product.name,
        "specification": product.specification,
        "productType": product.product_type,
        "quantity": str(product.quantity),
        "unit": product.unit,
        "dueDate": product.due_date.isoformat() if product.due_date else "",
        "requirement": product.requirement,
        "remark": product.remark,
        "customRequirements": product.custom_requirements,
        "processHours": product.process_hours,
        "attachments": product.attachments,
    }
    WorkflowRecord.objects.create(
        order=order,
        product=product,
        step_id=product.current_step,
        action="product_update",
        actor_id=actor_id,
        actor_name=actor_name,
        note=str(payload.get("changeNote") or "更新产品资料、定制要求和工时"),
        before_state=before,
        after_state=after,
        attachments=product.attachments,
    )
    return product


@transaction.atomic
def archive_order(order_no, *, actor_id="", actor_name="", note="", evidence=None):
    order = ProductionOrder.objects.select_for_update().prefetch_related("products").get(
        order_no=order_no,
        deleted_at__isnull=True,
    )
    blockers = []
    products = list(order.products.all())
    if not products or any(product.current_step != "delivered" for product in products):
        blockers.append("所有产品尚未全部签收")
    active_shipments = order.shipments.exclude(status="void")
    if active_shipments.exclude(status="closed").exists() or not active_shipments.exists():
        blockers.append("所有发货批次尚未关闭")
    if any(product.invoice_completed_amount < product.amount for product in products):
        blockers.append("产品开票尚未全部完成")
    if any(product.payment_completed_amount < product.amount for product in products):
        blockers.append("产品收款尚未全部完成")
    if not order.expenses_confirmed_at:
        blockers.append("订单费用尚未确认完成")
    contract = getattr(order, "contract", None)
    if order.order_type != "internal":
        if not contract or contract.status != "signed":
            blockers.append("合同尚未签订")
        else:
            if not contract.internal_data.get("grossProfit"):
                blockers.append("合同毛利未填写")
            if not contract.internal_data.get("reviewNote"):
                blockers.append("内部补充说明未填写")
            if contract.fees.filter(owner="我方承担", amount__isnull=True).exists():
                blockers.append("我方承担费用预算尚未补齐")
    archive_evidence = evidence if isinstance(evidence, dict) else order.archive_evidence
    required_evidence = ["contract", "inspection", "logistics", "invoice", "payment", "acceptance"]
    missing_evidence = [key for key in required_evidence if not archive_evidence.get(key)]
    if missing_evidence:
        blockers.append("归档凭证不完整：" + "、".join(missing_evidence))
    if blockers:
        raise DomainError("；".join(blockers), code="ARCHIVE_BLOCKED", status=409)
    order.archive_evidence = archive_evidence
    order.stage = "done"
    order.current_step = "archive"
    order.completed_at = timezone.now()
    order.version += 1
    order.updated_by = actor_name or actor_id
    order.save()
    WorkflowRecord.objects.create(
        order=order,
        step_id="archive",
        action="complete",
        actor_id=actor_id,
        actor_name=actor_name,
        note=note or "订单资料归档完成",
        after_state={"stage": "done"},
    )
    return order


@transaction.atomic
def delete_order(order_no, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.select_for_update().get(
        order_no=order_no,
        deleted_at__isnull=True,
    )
    if order.shipments.exists():
        raise DomainError(
            "订单已有发货流水，不能移入回收站",
            code="ORDER_HAS_SHIPMENTS",
            status=409,
        )
    deleted_at = timezone.now()
    order.deleted_at = deleted_at
    order.deleted_by = actor_name or actor_id
    order.updated_by = actor_name or actor_id
    order.version += 1
    order.save(update_fields=[
        "deleted_at",
        "deleted_by",
        "updated_by",
        "version",
        "updated_at",
    ])
    WorkflowRecord.objects.create(
        order=order,
        step_id=order.current_step,
        action="delete",
        actor_id=actor_id,
        actor_name=actor_name,
        note="订单移入回收站",
        before_state={"deletedAt": None},
        after_state={"deletedAt": deleted_at.isoformat()},
    )
    return order


@transaction.atomic
def restore_order(order_no, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.select_for_update().get(
        order_no=order_no,
        deleted_at__isnull=False,
    )
    deleted_at = order.deleted_at
    order.deleted_at = None
    order.deleted_by = ""
    order.updated_by = actor_name or actor_id
    order.version += 1
    order.save(update_fields=[
        "deleted_at",
        "deleted_by",
        "updated_by",
        "version",
        "updated_at",
    ])
    WorkflowRecord.objects.create(
        order=order,
        step_id=order.current_step,
        action="restore",
        actor_id=actor_id,
        actor_name=actor_name,
        note="订单从回收站恢复",
        before_state={"deletedAt": deleted_at.isoformat()},
        after_state={"deletedAt": None},
    )
    return order
