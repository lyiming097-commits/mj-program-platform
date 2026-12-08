from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Q, Sum
from django.utils import timezone

from ..models import (
    OrderProduct,
    ProductionOrder,
    AppBusinessRoleAssignment,
    UrgeTask,
    WorkflowStage,
    WorkflowRecord,
    WorkshopFault,
    WorkshopReservation,
    WorkshopResource,
    WorkshopTask,
)
from ..org_client import AuthOrgClientError, get_auth_organization_snapshot
from . import DomainError
from .codes import next_code
from .orders import (
    as_decimal,
    parse_date,
    parse_datetime,
    sync_workshop_handoff,
    workshop_production_target,
    workshop_task_materials_ready,
)
from .settings import setting_value, workshop_capacity_snapshot


# The sheet-metal workbench in the original production order prototype uses
# a dedicated seven-step axis.  Keep the axis data on the task detail so it
# can evolve independently from the generic order stages while still sharing
# the task API and audit trail.
SHEET_PROCESS_STEPS = (
    "下料",
    "折弯",
    "五金",
    "焊接",
    "抛光",
    "喷塑",
    "完成",
)


# Derived workshop tasks are created while an order is being prepared so the
# workbench can show the complete plan. Resource reservations and execution,
# however, must wait until the order has been formally accepted.
WORKSHOP_EXECUTION_ACTIONS = frozenset({
    "start",
    "complete",
    "inspect",
    "rework",
    "handoff",
    "block",
    "resume",
    "sheet_process",
})


def workshop_order_is_accepted(order):
    """Return whether an order task may consume workshop capacity.

    ``accepted_at`` is authoritative for newly-created records. The stage
    fallback keeps legacy rows (which predate the timestamp) operational once
    they have already moved beyond the contract/pool stages.
    """
    if order is None:
        return True
    return bool(order.accepted_at) or str(order.stage or "") not in {"contract", "pool"}


def ensure_workshop_order_accepted(task, *, operation="办理"):
    if task.order_id and not workshop_order_is_accepted(task.order):
        raise DomainError(
            f"关联订单尚未正式接单，不能{operation}车间任务",
            code="WORKSHOP_ORDER_NOT_ACCEPTED",
            status=409,
        )


def _record_task_workflow(task, *, action, actor_id="", actor_name="", note="", after_state=None, attachments=None):
    """Keep the existing order audit trail, while allowing text-only task sheets."""
    if not task.order_id:
        return None
    # WorkflowRecord has no direct foreign key to a workshop task.  Persist the
    # task number in every task event so order detail and the workshop workbench
    # can reconstruct an exact, per-task history without guessing from text.
    state = dict(after_state or {}) if isinstance(after_state, dict) else {}
    state.setdefault("taskNo", task.task_no)
    state.setdefault("workshop", task.workshop)
    return WorkflowRecord.objects.create(
        order=task.order,
        product=task.product if task.product_id else None,
        split_item=task.split_item if task.split_item_id else None,
        step_id="assembly" if task.workshop == "assembly" else "purchase",
        action=action,
        actor_id=actor_id,
        actor_name=actor_name,
        note=note,
        after_state=state,
        attachments=attachments or [],
    )


def _active_employee(employee_id):
    employee_id = str(employee_id or "").strip()
    if not employee_id:
        raise DomainError("必须选择平台组织架构中的在职人员", code="URGE_RECIPIENT_REQUIRED")
    try:
        _departments, employees, _revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        raise DomainError(str(exc), code="AUTH_ORG_UNAVAILABLE", status=exc.status_code) from exc
    for item in employees:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("userId") or item.get("id") or "").strip()
        if item_id == employee_id:
            return employee_id, str(item.get("rawName") or item.get("name") or employee_id).strip()
    raise DomainError("催办接收人不存在、已离职或账号已停用", code="INVALID_URGE_RECIPIENT")


def _automatic_recipient(stage):
    if stage.owner_id and stage.owner:
        return stage.owner_id, stage.owner
    order = stage.order
    if order.owner_id and order.owner:
        return order.owner_id, order.owner
    if order.sales_id and order.sales:
        return order.sales_id, order.sales
    role_by_step = {
        "contract": "sales", "pending": "handler", "purchase": "production",
        "assembly": "production", "quality": "production", "warehouse": "production",
        "shipping": "handler", "invoice": "finance", "payment": "finance",
        "expense": "finance", "archive": "handler",
    }
    assignment = AppBusinessRoleAssignment.objects.filter(
        role=role_by_step.get(stage.step_id, "handler"),
    ).first()
    if assignment:
        return assignment.employee_id, assignment.employee_name
    return "", ""


def _close_completed_automatic_urges():
    closed = 0
    tasks = UrgeTask.objects.select_for_update().filter(source="automatic", status="open")
    for task in tasks:
        stage = WorkflowStage.objects.filter(
            order=task.order,
            product=task.product,
            step_id=task.step_id,
        ).first()
        if not stage or stage.status != "completed":
            continue
        task.status = "done"
        task.completion_note = "关联节点已完成，系统自动办结提醒"
        task.completed_by = "系统"
        task.completed_at = timezone.now()
        task.save(update_fields=["status", "completion_note", "completed_by", "completed_at"])
        WorkflowRecord.objects.create(
            order=task.order,
            product=task.product,
            step_id=task.step_id,
            action="automatic_urge_closed",
            actor_name="系统",
            note=task.completion_note,
            after_state={"ticketNo": task.ticket_no, "status": "done"},
        )
        closed += 1
    return closed


@transaction.atomic
def sync_automatic_urges(*, today=None):
    today = today or timezone.localdate()
    closed = _close_completed_automatic_urges()
    created = 0
    escalated = 0
    stages = WorkflowStage.objects.select_for_update(of=("self",)).select_related("order", "product").filter(
        order__deleted_at__isnull=True,
        status__in=["pending", "in_progress", "rework", "blocked"],
        planned_date__isnull=False,
    ).exclude(order__stage__in=["done", "void"])
    for stage in stages:
        recipient_id, recipient = _automatic_recipient(stage)
        if not recipient_id or not recipient:
            continue
        detail = stage.detail if isinstance(stage.detail, dict) else {}
        configured = detail.get("reminderDays")
        if isinstance(configured, (int, float)):
            reminder_days = [max(0, int(configured))]
        elif isinstance(configured, list):
            reminder_days = sorted({max(0, int(value)) for value in configured}, reverse=True)
        else:
            reminder_days = []
        days_left = (stage.planned_date - today).days
        if days_left >= 0 and (not reminder_days or days_left > max(reminder_days)):
            continue
        scope = stage.product_id or "order"
        source_key = f"stage:{stage.id}:{stage.planned_date.isoformat()}"
        stale_tasks = UrgeTask.objects.select_for_update().filter(
            source="automatic",
            source_key__startswith=f"stage:{stage.id}:",
            status="open",
        ).exclude(source_key=source_key)
        for stale in stale_tasks:
            stale.status = "cancelled"
            stale.completion_note = "节点计划日期已调整，原自动提醒取消"
            stale.completed_by = "系统"
            stale.completed_at = timezone.now()
            stale.save(update_fields=["status", "completion_note", "completed_by", "completed_at"])
            WorkflowRecord.objects.create(
                order=stage.order,
                product=stage.product,
                step_id=stage.step_id,
                action="automatic_urge_cancelled",
                actor_name="系统",
                note=stale.completion_note,
                after_state={"ticketNo": stale.ticket_no, "status": "cancelled"},
            )
        level = "overdue" if days_left < 0 else "reminder"
        content = (
            f"重点催办：{stage.get_step_id_display()}节点已逾期 {abs(days_left)} 天，请立即处理"
            if level == "overdue"
            else f"节点提醒：{stage.get_step_id_display()}计划在 {stage.planned_date.isoformat()} 完成"
        )
        task = UrgeTask.objects.select_for_update().filter(source_key=source_key).first()
        if task:
            changed = False
            if task.status == "open" and level == "overdue" and task.level != "overdue":
                task.level = "overdue"
                task.content = content
                changed = True
                escalated += 1
            if task.status == "open" and (task.recipient_id != recipient_id or task.recipient != recipient):
                task.recipient_id = recipient_id
                task.recipient = recipient
                changed = True
            if changed:
                task.save(update_fields=["level", "content", "recipient_id", "recipient"])
                WorkflowRecord.objects.create(
                    order=stage.order,
                    product=stage.product,
                    step_id=stage.step_id,
                    action="automatic_urge_escalated",
                    actor_name="系统",
                    note=content,
                    after_state={"ticketNo": task.ticket_no, "level": level, "scope": scope},
                )
            continue
        task = UrgeTask.objects.create(
            ticket_no=next_code("URGE", UrgeTask, "ticket_no"),
            order=stage.order,
            product=stage.product,
            step_id=stage.step_id,
            source="automatic",
            source_key=source_key,
            level=level,
            sender="系统",
            recipient_id=recipient_id,
            recipient=recipient,
            content=content,
            due_date=stage.planned_date,
        )
        WorkflowRecord.objects.create(
            order=stage.order,
            product=stage.product,
            step_id=stage.step_id,
            action="automatic_urge",
            actor_name="系统",
            note=content,
            after_state={"ticketNo": task.ticket_no, "level": level, "scope": scope},
        )
        created += 1
    return {"created": created, "escalated": escalated, "closed": closed}


@transaction.atomic
def create_urge(payload, *, actor_id="", actor_name=""):
    order = ProductionOrder.objects.get(
        order_no=payload.get("orderNo"),
        deleted_at__isnull=True,
    )
    recipient_id, recipient = _active_employee(payload.get("recipientId"))
    content = str(payload.get("content") or "").strip()
    if not recipient or not content:
        raise DomainError("催办接收人和内容不能为空", code="URGE_FIELDS_REQUIRED")
    product_no = str(payload.get("productNo") or "").strip()
    product = order.products.filter(product_no=product_no).first() if product_no else None
    if product_no and not product:
        raise DomainError("催办产品不属于当前订单", code="INVALID_URGE_PRODUCT")
    step_id = str(payload.get("stepId") or order.current_step)
    if step_id not in dict(ProductionOrder.STEP_CHOICES):
        raise DomainError("催办节点无效", code="INVALID_URGE_STEP")
    due_date = parse_date(payload.get("dueDate"), "催办期限")
    if due_date and order.ship_date and due_date > order.ship_date:
        raise DomainError("催办要求日期不能超过订单交付日期", code="URGE_DUE_DATE_EXCEEDED")
    task = UrgeTask.objects.create(
        ticket_no=str(payload.get("ticketNo") or next_code("URGE", UrgeTask, "ticket_no")),
        order=order,
        product=product,
        step_id=step_id,
        sender_id=actor_id,
        sender=actor_name or str(payload.get("sender") or actor_id),
        recipient_id=recipient_id,
        recipient=recipient,
        content=content,
        due_date=due_date,
        attachments=payload.get("attachments") if isinstance(payload.get("attachments"), list) else [],
    )
    WorkflowRecord.objects.create(
        order=order,
        product=product,
        step_id=task.step_id,
        action="urge",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"催办 {recipient}：{content}",
        attachments=task.attachments,
    )
    return task


@transaction.atomic
def complete_urge(ticket_no, note="", *, actor_id="", actor_name="", actor_roles=None):
    task = UrgeTask.objects.select_for_update().select_related("order").get(ticket_no=ticket_no)
    if task.order.deleted_at:
        raise DomainError("关联订单已移入回收站，恢复后才能继续办理", code="ORDER_DELETED", status=409)
    if task.status != "open":
        raise DomainError("催办任务已处理", code="URGE_CLOSED", status=409)
    if task.source == "automatic":
        raise DomainError("系统提醒随关联节点完成自动办结，不能手工办结", code="AUTOMATIC_URGE_CANNOT_COMPLETE", status=409)
    is_recipient = (
        task.recipient_id == actor_id
        if task.recipient_id
        else task.recipient == (actor_name or actor_id)
    )
    if not is_recipient and "manager" not in set(actor_roles or []):
        raise DomainError("只有催办接收人或管理人员可以办结", code="URGE_COMPLETE_FORBIDDEN", status=403)
    if not str(note or "").strip():
        raise DomainError("催办办结必须填写完成说明", code="URGE_COMPLETION_NOTE_REQUIRED")
    task.status = "done"
    task.completion_note = str(note or "")
    task.completed_by = actor_name or actor_id
    task.completed_at = timezone.now()
    task.save()
    WorkflowRecord.objects.create(
        order=task.order,
        product=task.product,
        step_id=task.step_id,
        action="complete_urge",
        actor_id=actor_id,
        actor_name=actor_name,
        note=task.completion_note or "催办任务已办结",
    )
    return task


@transaction.atomic
def create_workshop_task(payload, *, actor_id="", actor_name=""):
    order_no = str(payload.get("orderNo") or "").strip()
    product_no = str(payload.get("productNo") or "").strip()
    if bool(order_no) != bool(product_no):
        raise DomainError("订单和产品必须同时填写，或都留空创建文本任务单", code="WORKSHOP_RELATION_PAIR_REQUIRED")
    order = None
    product = None
    if order_no and product_no:
        order = ProductionOrder.objects.get(order_no=order_no, deleted_at__isnull=True)
        product = OrderProduct.objects.get(order=order, product_no=product_no)
    workshop = str(payload.get("workshop") or "")
    if workshop not in {"sheet", "wood", "assembly"}:
        raise DomainError("车间类型无效", code="INVALID_WORKSHOP")
    position = WorkshopTask.objects.filter(workshop=workshop).aggregate(max=Max("queue_position"))["max"] or 0
    split_item = None
    if product and payload.get("splitItemId") not in {None, ""}:
        split_item = product.split_items.filter(pk=payload.get("splitItemId")).first()
        if not split_item:
            raise DomainError("拆单项不属于当前产品", code="INVALID_SPLIT_ITEM")
    if product and product.split_mode == "split" and not split_item:
        raise DomainError("拆单产品的车间任务必须关联具体拆单项", code="SPLIT_ITEM_REQUIRED")
    if product and product.split_mode == "no_split" and split_item:
        raise DomainError("不拆单产品不能关联拆单项车间任务", code="INVALID_SPLIT_ITEM")
    if product and not workshop_production_target(product, split_item):
        raise DomainError(
            "外购或库存产品不能创建自制车间任务",
            code="WORKSHOP_EXTERNAL_PRODUCT",
            status=409,
        )
    sheet = payload.get("productionTaskSheet") or payload.get("sheet") or {}
    if not isinstance(sheet, dict):
        sheet = {}
    sheet_products = sheet.get("products") if isinstance(sheet.get("products"), list) else []
    target = split_item or product
    quantity = as_decimal(payload.get("quantity") or (target.quantity if target else (sheet_products[0].get("quantity") if sheet_products else 1)), "生产数量", minimum=Decimal("0.001"))
    if target and quantity != target.quantity:
        raise DomainError("车间任务数量必须与对应产品或拆单项需求数量一致", code="WORKSHOP_QUANTITY_MISMATCH")
    standard_hours = as_decimal(payload.get("standardHours") or 0, "标准工时")
    normalized_products = []
    for item in sheet_products:
        if not isinstance(item, dict):
            continue
        normalized_products.append({str(key): str(value or "").strip() for key, value in item.items() if key != "quantity"} | {"quantity": str(item.get("quantity") or "")})
    if not normalized_products:
        normalized_products = [{
            "productCode": product.product_no if product else str(payload.get("productCode") or ""),
            "makeBuy": str(payload.get("makeBuy") or ""),
            "productName": product.name if product else str(payload.get("productName") or ""),
            "specification": product.specification if product else str(payload.get("specification") or ""),
            "unit": product.unit if product else str(payload.get("unit") or "件"),
            "quantity": str(quantity),
            "dueDate": str(payload.get("dueDate") or ""),
            "customized": str(payload.get("customized") or ""),
            "shippingMethod": str(payload.get("shippingMethod") or ""),
            "labelContent": str(payload.get("labelContent") or ""),
            "brandModel": str(payload.get("brandModel") or ""),
            "customContent": str(payload.get("customContent") or ""),
        }]
    # Keep the verified CRM identity inside the persisted production sheet.
    # Standalone external tasks have no order row from which the serializer can
    # recover the customer after a reload, so dropping these fields here would
    # make a valid CRM selection disappear as soon as the task is reopened.
    crm_customer_id = str(
        payload.get("crmCustomerId")
        or (payload.get("crmCustomerSnapshot") or {}).get("id")
        or (payload.get("crmCustomerSnapshot") or {}).get("customerId")
        or ""
    ).strip()
    crm_customer_snapshot = payload.get("crmCustomerSnapshot")
    if not isinstance(crm_customer_snapshot, dict):
        crm_customer_snapshot = {}
    production_sheet = {
        "customerName": str(sheet.get("customerName") or payload.get("customerName") or (order.customer if order else "")).strip(),
        "contract": str(sheet.get("contract") or payload.get("contract") or "").strip(),
        "taskDate": str(sheet.get("taskDate") or payload.get("taskDate") or "").strip(),
        "projectName": str(sheet.get("projectName") or payload.get("projectName") or (order.title if order else "")).strip(),
        "sales": str(sheet.get("sales") or payload.get("sales") or (order.sales if order else "")).strip(),
        "createdBy": str(sheet.get("createdBy") or payload.get("createdBy") or actor_name).strip(),
        "orderType": str(sheet.get("orderType") or payload.get("orderType") or "").strip(),
        "warrantyPeriod": str(sheet.get("warrantyPeriod") or payload.get("warrantyPeriod") or "").strip(),
        "packagingMethod": str(sheet.get("packagingMethod") or payload.get("packagingMethod") or "").strip(),
        "products": normalized_products,
    }
    if crm_customer_id:
        production_sheet["crmCustomerId"] = crm_customer_id
        production_sheet["crmCustomerSnapshot"] = crm_customer_snapshot
        # The CRM-verified display name wins over a stale/free-form sheet
        # value.  This keeps the visible customer consistent with its ID.
        verified_name = str(
            payload.get("customer")
            or payload.get("customerName")
            or crm_customer_snapshot.get("name")
            or crm_customer_snapshot.get("customerName")
            or ""
        ).strip()
        if verified_name:
            production_sheet["customerName"] = verified_name
    task = WorkshopTask.objects.create(
        task_no=str(payload.get("taskNo") or next_code("WS", WorkshopTask, "task_no")),
        order=order,
        product=product,
        split_item=split_item,
        workshop=workshop,
        process_name=str(payload.get("processName") or "生产加工"),
        priority=int(payload.get("priority") or 100),
        queue_position=position + 1,
        quantity=quantity,
        unit=str(payload.get("unit") or (target.unit if target else (normalized_products[0].get("unit") or "件"))),
        standard_hours=standard_hours,
        owner=str(payload.get("owner") or actor_name),
        device=str(payload.get("device") or ""),
        assembly_group=str(payload.get("assemblyGroup") or ""),
        note=str(payload.get("note") or ""),
        detail={
            **(payload.get("detail") if isinstance(payload.get("detail"), dict) else {}),
            "productionTaskSheet": production_sheet,
            "capacitySnapshot": workshop_capacity_snapshot(workshop, standard_hours, quantity),
        },
    )
    _record_task_workflow(
        task,
        action="workshop_create",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"创建{task.get_workshop_display()}任务 {task.task_no}",
        after_state={"taskNo": task.task_no, "workshop": workshop, "quantity": float(task.quantity)},
    )
    return task


@transaction.atomic
def create_workshop_resource(payload, *, actor_id="", actor_name=""):
    workshop = str(payload.get("workshop") or "")
    resource_type = str(payload.get("resourceType") or "")
    name = str(payload.get("name") or "").strip()
    if workshop not in {"sheet", "wood", "assembly"} or resource_type not in {"device", "group", "staff"} or not name:
        raise DomainError("车间资源类型、车间和名称不能为空", code="INVALID_WORKSHOP_RESOURCE")
    capacity_setting = setting_value("workshop_capacity", {}).get(workshop) or {}
    if workshop == "assembly" and resource_type == "group" and name not in (capacity_setting.get("groups") or []):
        raise DomainError("装配班组不在当前车间设置中", code="INVALID_ASSEMBLY_GROUP")
    default_daily_hours = capacity_setting.get("dailyHours") or 8
    resource_no = str(payload.get("resourceNo") or "").strip() or next_code("WSR", WorkshopResource, "resource_no")
    if WorkshopResource.objects.filter(resource_no=resource_no).exists():
        raise DomainError("资源编号已存在", code="RESOURCE_EXISTS", status=409)
    try:
        capacity = max(1, int(payload.get("capacity") or 1))
    except (TypeError, ValueError) as exc:
        raise DomainError("并行容量必须是正整数", code="INVALID_WORKSHOP_RESOURCE") from exc
    daily_hours = as_decimal(payload.get("dailyHours") or default_daily_hours, "每日工时", minimum=Decimal("0.01"))
    now = timezone.now().isoformat()
    detail = {
        **(payload.get("detail") if isinstance(payload.get("detail"), dict) else {}),
        "capacitySettingSnapshot": {
            "totalStaff": int(capacity_setting.get("totalStaff") or 0),
            "dailyHours": float(capacity_setting.get("dailyHours") or 0),
            "continuationDays": float(capacity_setting.get("continuationDays") or 0),
            "groups": list(capacity_setting.get("groups") or []),
        },
        "createdBy": actor_name or actor_id,
        "lifecycleHistory": [{
            "action": "create",
            "at": now,
            "by": actor_name or actor_id,
            "active": True,
        }],
    }
    if daily_hours > 24:
        raise DomainError("每日工时不能超过 24 小时", code="INVALID_WORKSHOP_RESOURCE")
    return WorkshopResource.objects.create(
        resource_no=resource_no,
        workshop=workshop,
        resource_type=resource_type,
        name=name,
        capacity=capacity,
        daily_hours=daily_hours,
        detail=detail,
    )


def _resource_is_deleted(resource):
    if not isinstance(resource.detail, dict):
        return False
    value = resource.detail.get("deleted")
    return value is True or str(value).strip().lower() in {"1", "true", "yes"}


def _resource_active_reservations(resource):
    return resource.reservations.filter(
        status__in=["planned", "locked", "delayed"],
        planned_end__gt=timezone.now(),
    )


def _append_resource_history(detail, *, action, actor_id="", actor_name="", before=None, after=None):
    current = dict(detail or {}) if isinstance(detail, dict) else {}
    history = current.get("lifecycleHistory") if isinstance(current.get("lifecycleHistory"), list) else []
    history = [*history, {
        "action": action,
        "at": timezone.now().isoformat(),
        "by": actor_name or actor_id,
        "before": before or {},
        "after": after or {},
    }]
    current["lifecycleHistory"] = history[-100:]
    return current


def _validate_workshop_resource_fields(payload, *, current=None):
    current = current or {}
    workshop = str(payload.get("workshop", current.get("workshop")) or "")
    resource_type = str(payload.get("resourceType", current.get("resourceType")) or "")
    name = str(payload.get("name", current.get("name")) or "").strip()
    if workshop not in {"sheet", "wood", "assembly"} or resource_type not in {"device", "group", "staff"} or not name:
        raise DomainError("车间资源类型、车间和名称不能为空", code="INVALID_WORKSHOP_RESOURCE")
    capacity_setting = setting_value("workshop_capacity", {}).get(workshop) or {}
    if workshop == "assembly" and resource_type == "group" and name not in (capacity_setting.get("groups") or []):
        raise DomainError("装配班组不在当前车间设置中", code="INVALID_ASSEMBLY_GROUP")
    try:
        capacity = max(1, int(payload.get("capacity", current.get("capacity", 1)) or 1))
    except (TypeError, ValueError) as exc:
        raise DomainError("并行容量必须是正整数", code="INVALID_WORKSHOP_RESOURCE") from exc
    daily_hours = as_decimal(payload.get("dailyHours", current.get("dailyHours", 8)), "每日工时", minimum=Decimal("0.01"))
    if daily_hours > 24:
        raise DomainError("每日工时不能超过 24 小时", code="INVALID_WORKSHOP_RESOURCE")
    return workshop, resource_type, name, capacity, daily_hours, capacity_setting


@transaction.atomic
def update_workshop_resource(resource_no, payload, *, actor_id="", actor_name=""):
    resource = WorkshopResource.objects.select_for_update().get(resource_no=resource_no)
    if _resource_is_deleted(resource):
        raise DomainError("资源已移入回收站，恢复后才能编辑", code="RESOURCE_DELETED", status=409)
    current = {
        "workshop": resource.workshop,
        "resourceType": resource.resource_type,
        "name": resource.name,
        "capacity": resource.capacity,
        "dailyHours": resource.daily_hours,
    }
    workshop, resource_type, name, capacity, daily_hours, capacity_setting = _validate_workshop_resource_fields(payload, current=current)
    active_reservations = _resource_active_reservations(resource)
    if active_reservations.exists():
        if workshop != resource.workshop:
            raise DomainError("资源存在有效预约，不能切换所属车间", code="RESOURCE_HAS_RESERVATIONS", status=409)
        if resource_type != resource.resource_type or capacity < resource.capacity or daily_hours < resource.daily_hours:
            raise DomainError("资源存在有效预约，不能降低容量或改变资源类型", code="RESOURCE_HAS_RESERVATIONS", status=409)
    before = {"workshop": resource.workshop, "resourceType": resource.resource_type, "name": resource.name, "capacity": resource.capacity, "dailyHours": float(resource.daily_hours)}
    resource.workshop = workshop
    resource.resource_type = resource_type
    resource.name = name
    resource.capacity = capacity
    resource.daily_hours = daily_hours
    detail = {**(resource.detail if isinstance(resource.detail, dict) else {})}
    if isinstance(payload.get("detail"), dict):
        detail.update(payload["detail"])
    detail["capacitySettingSnapshot"] = {
        "totalStaff": int(capacity_setting.get("totalStaff") or 0),
        "dailyHours": float(capacity_setting.get("dailyHours") or 0),
        "continuationDays": float(capacity_setting.get("continuationDays") or 0),
        "groups": list(capacity_setting.get("groups") or []),
    }
    detail["updatedBy"] = actor_name or actor_id
    detail = _append_resource_history(detail, action="update", actor_id=actor_id, actor_name=actor_name, before=before, after={"workshop": workshop, "resourceType": resource_type, "name": name, "capacity": capacity, "dailyHours": float(daily_hours)})
    resource.detail = detail
    resource.save(update_fields=["workshop", "resource_type", "name", "capacity", "daily_hours", "detail", "updated_at"])
    return resource


@transaction.atomic
def set_workshop_resource_active(resource_no, active, *, actor_id="", actor_name=""):
    resource = WorkshopResource.objects.select_for_update().get(resource_no=resource_no)
    active = bool(active)
    if _resource_is_deleted(resource):
        raise DomainError("资源已移入回收站，不能直接启用", code="RESOURCE_DELETED", status=409)
    if resource.active == active:
        return resource
    if not active and _resource_active_reservations(resource).exists():
        raise DomainError("资源存在未来有效预约，释放预约后才能停用", code="RESOURCE_HAS_RESERVATIONS", status=409)
    before = {"active": resource.active}
    resource.active = active
    detail = _append_resource_history(resource.detail, action="activate" if active else "deactivate", actor_id=actor_id, actor_name=actor_name, before=before, after={"active": active})
    detail["updatedBy"] = actor_name or actor_id
    resource.detail = detail
    resource.save(update_fields=["active", "detail", "updated_at"])
    return resource


@transaction.atomic
def delete_workshop_resource(resource_no, *, actor_id="", actor_name=""):
    resource = WorkshopResource.objects.select_for_update().get(resource_no=resource_no)
    if _resource_is_deleted(resource):
        raise DomainError("资源已经在回收站", code="RESOURCE_DELETED", status=409)
    if _resource_active_reservations(resource).exists():
        raise DomainError("资源存在未来有效预约，释放预约后才能删除", code="RESOURCE_HAS_RESERVATIONS", status=409)
    if resource.faults.filter(recovered_at__isnull=True).exists():
        raise DomainError("资源存在未恢复故障，恢复故障后才能删除", code="RESOURCE_FAULT_ACTIVE", status=409)
    now = timezone.now()
    detail = _append_resource_history(resource.detail, action="delete", actor_id=actor_id, actor_name=actor_name, before={"active": resource.active, "deleted": False}, after={"active": False, "deleted": True})
    detail.update({"deleted": True, "deletedAt": now.isoformat(), "deletedBy": actor_name or actor_id, "updatedBy": actor_name or actor_id})
    resource.active = False
    resource.detail = detail
    resource.save(update_fields=["active", "detail", "updated_at"])
    return resource


@transaction.atomic
def restore_workshop_resource(resource_no, *, actor_id="", actor_name=""):
    resource = WorkshopResource.objects.select_for_update().get(resource_no=resource_no)
    if not _resource_is_deleted(resource):
        raise DomainError("资源不在回收站", code="RESOURCE_NOT_DELETED", status=409)
    detail = dict(resource.detail or {})
    detail["deleted"] = False
    detail["restoredAt"] = timezone.now().isoformat()
    detail["restoredBy"] = actor_name or actor_id
    detail = _append_resource_history(detail, action="restore", actor_id=actor_id, actor_name=actor_name, before={"active": resource.active, "deleted": True}, after={"active": True, "deleted": False})
    resource.active = True
    resource.detail = detail
    resource.save(update_fields=["active", "detail", "updated_at"])
    return resource


def _sync_task_reservation_schedule(task):
    active = list(
        task.reservations.exclude(status="released")
        .select_related("resource")
        .order_by("planned_start")
    )
    task.planned_start = active[0].planned_start if active else None
    reservation_end = max((item.planned_end for item in active), default=None)
    continuation_days = float(task.detail.get("capacitySnapshot", {}).get("continuationDays") or 0)
    task.expected_finish = reservation_end + timedelta(days=continuation_days) if reservation_end else None
    task.device = next((item.resource.name for item in active if item.resource.resource_type == "device"), "")
    task.assembly_group = next((item.resource.name for item in active if item.resource.resource_type == "group"), "")
    scheduled_hours = sum((item.hours * item.quantity for item in active), Decimal("0"))
    required_hours = Decimal(str(task.detail.get("capacitySnapshot", {}).get("estimatedHours") or 0))
    task.detail = {
        **task.detail,
        "capacityPlan": {
            "requiredHours": float(required_hours),
            "scheduledHours": float(scheduled_hours),
            "coveragePercent": round(float(scheduled_hours / required_hours * 100), 2) if required_hours else 100,
            "fullyScheduled": not required_hours or scheduled_hours >= required_hours,
        },
    }
    task.save(update_fields=["planned_start", "expected_finish", "device", "assembly_group", "detail", "updated_at"])


@transaction.atomic
def reserve_workshop_resource(task_no, payload, *, actor_id="", actor_name=""):
    task = WorkshopTask.objects.select_for_update(of=("self",)).select_related("order").get(task_no=task_no)
    if task.order_id and task.order.deleted_at:
        raise DomainError("关联订单已移入回收站，恢复后才能预约", code="ORDER_DELETED", status=409)
    ensure_workshop_order_accepted(task, operation="预约")
    resource = WorkshopResource.objects.select_for_update().get(resource_no=payload.get("resourceNo"), active=True)
    if _resource_is_deleted(resource):
        raise DomainError("资源已移入回收站，不能预约", code="RESOURCE_DELETED", status=409)
    if resource.workshop != task.workshop:
        raise DomainError("资源不属于当前任务车间", code="RESOURCE_WORKSHOP_MISMATCH")
    if not isinstance(task.detail, dict) or not task.detail.get("capacitySnapshot"):
        task.detail = {
            **(task.detail if isinstance(task.detail, dict) else {}),
            "capacitySnapshot": workshop_capacity_snapshot(task.workshop, task.standard_hours, task.quantity),
            "capacitySnapshotBackfilled": True,
        }
        task.save(update_fields=["detail", "updated_at"])
    start = parse_datetime(payload.get("plannedStart"), "预约开始时间")
    end = parse_datetime(payload.get("plannedEnd"), "预约结束时间")
    if not start or not end or start >= end:
        raise DomainError("预约时间范围无效", code="INVALID_RESERVATION_RANGE")
    if resource.faults.filter(recovered_at__isnull=True, started_at__lt=end).exists():
        raise DomainError("资源存在未恢复故障，不能预约", code="RESOURCE_FAULT_ACTIVE", status=409)
    conflicts = resource.reservations.select_for_update().filter(
        status__in=["planned", "locked", "delayed"],
        planned_start__lt=end,
        planned_end__gt=start,
    ).aggregate(total=Sum("quantity"))["total"] or 0
    quantity = max(1, int(payload.get("quantity") or 1))
    if conflicts + quantity > resource.capacity:
        raise DomainError("该资源预约时段容量已满", code="RESERVATION_CONFLICT", status=409)
    capacity_snapshot = task.detail.get("capacitySnapshot", {}) if isinstance(task.detail, dict) else {}
    workshop_capacity = int(capacity_snapshot.get("totalStaff") or 0)
    workshop_conflicts = WorkshopReservation.objects.select_for_update().filter(
        resource__workshop=task.workshop,
        status__in=["planned", "locked", "delayed"],
        planned_start__lt=end,
        planned_end__gt=start,
    ).aggregate(total=Sum("quantity"))["total"] or 0
    if workshop_capacity <= 0:
        raise DomainError("当前车间设置的可用人数或设备数为 0，不能预约", code="WORKSHOP_CAPACITY_UNAVAILABLE", status=409)
    if workshop_conflicts + quantity > workshop_capacity:
        raise DomainError("该时段已超过车间设置的可用人数或设备数", code="WORKSHOP_CAPACITY_EXCEEDED", status=409)
    elapsed_hours = Decimal(str((end - start).total_seconds())) / Decimal("3600")
    calendar_days = max(1, (end.date() - start.date()).days + 1)
    hours = min(elapsed_hours, resource.daily_hours * calendar_days)
    reservation = WorkshopReservation.objects.create(
        task=task,
        resource=resource,
        planned_start=start,
        planned_end=end,
        hours=hours,
        quantity=quantity,
        status="locked",
        locked_by=actor_name or actor_id,
        locked_at=timezone.now(),
        detail={
            **(payload.get("detail") if isinstance(payload.get("detail"), dict) else {}),
            "capacitySnapshot": task.detail.get("capacitySnapshot", {}),
            "resourceSnapshot": {
                "resourceNo": resource.resource_no,
                "capacity": resource.capacity,
                "dailyHours": float(resource.daily_hours),
            },
            "elapsedHours": float(elapsed_hours),
            "effectiveHours": float(hours),
        },
    )
    _sync_task_reservation_schedule(task)
    _record_task_workflow(
        task,
        action="workshop_reserve",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"预约资源 {resource.name}：{start.isoformat()} 至 {end.isoformat()}",
        after_state={"reservationId": reservation.id, "resourceNo": resource.resource_no},
    )
    return reservation


@transaction.atomic
def release_workshop_reservation(reservation_id, *, actor_id="", actor_name=""):
    reservation = WorkshopReservation.objects.select_for_update(of=("self",)).select_related("task__order", "resource").get(pk=reservation_id)
    if reservation.status == "released":
        raise DomainError("预约已经释放", code="RESERVATION_RELEASED", status=409)
    reservation.status = "released"
    reservation.released_at = timezone.now()
    reservation.detail = {**reservation.detail, "releasedBy": actor_name or actor_id}
    reservation.save()
    task = reservation.task
    _sync_task_reservation_schedule(task)
    _record_task_workflow(
        task,
        action="workshop_reservation_release",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"释放资源预约 {reservation.resource.name}",
        after_state={"reservationId": reservation.id, "status": "released"},
    )
    return reservation


@transaction.atomic
def create_workshop_fault(payload, *, actor_id="", actor_name=""):
    resource = WorkshopResource.objects.select_for_update().get(resource_no=payload.get("resourceNo"))
    if _resource_is_deleted(resource) or not resource.active:
        raise DomainError("资源已停用，不能登记故障", code="RESOURCE_INACTIVE", status=409)
    if resource.faults.filter(recovered_at__isnull=True).exists():
        raise DomainError("该资源已有未恢复故障", code="FAULT_ALREADY_ACTIVE", status=409)
    reason = str(payload.get("reason") or "").strip()
    if not reason:
        raise DomainError("故障原因不能为空", code="FAULT_REASON_REQUIRED")
    started_at = parse_datetime(payload.get("startedAt"), "故障开始时间") or timezone.now()
    action = str(payload.get("impactAction") or "delay")
    delay_hours = as_decimal(payload.get("delayHours") or 0, "顺延小时")
    if action == "delay" and delay_hours <= 0:
        raise DomainError("故障顺延必须填写顺延小时", code="FAULT_DELAY_REQUIRED")
    reservations = list(resource.reservations.select_for_update().filter(
        status__in=["planned", "locked", "delayed"],
        planned_end__gt=started_at,
    ))
    impacted = []
    for reservation in reservations:
        if action == "release":
            reservation.status = "released"
            reservation.released_at = timezone.now()
        else:
            delta = timedelta(hours=float(delay_hours))
            reservation.planned_start += delta
            reservation.planned_end += delta
            reservation.status = "delayed"
        reservation.detail = {**reservation.detail, "faultReason": reason}
        reservation.save()
        impacted.append(reservation.id)
    fault = WorkshopFault.objects.create(
        resource=resource,
        reason=reason,
        started_at=started_at,
        recorded_by=actor_name or actor_id,
        impact_detail={"action": action, "delayHours": float(delay_hours), "reservationIds": impacted},
    )
    for task in WorkshopTask.objects.filter(reservations__id__in=impacted).distinct():
        task.status = "blocked"
        task.detail = {**task.detail, "faultId": fault.id, "fault": reason}
        _sync_task_reservation_schedule(task)
        task.save()
        _record_task_workflow(
            task,
            action="workshop_fault",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"资源 {resource.name} 故障：{reason}",
            after_state={"faultId": fault.id, "impactAction": action},
        )
    return fault


@transaction.atomic
def recover_workshop_fault(fault_id, note="", *, actor_id="", actor_name=""):
    fault = WorkshopFault.objects.select_for_update().select_related("resource").get(pk=fault_id)
    if fault.recovered_at:
        raise DomainError("故障已经恢复", code="FAULT_RECOVERED", status=409)
    fault.recovered_at = timezone.now()
    fault.recovery_note = str(note or "")
    fault.save()
    tasks = WorkshopTask.objects.filter(detail__faultId=fault.id, status="blocked")
    for task in tasks:
        task.status = "in_progress" if task.started_at else "queued"
        task.detail = {**task.detail, "faultRecoveredAt": fault.recovered_at.isoformat(), "faultRecoveredBy": actor_name or actor_id}
        task.save()
        _record_task_workflow(
            task,
            action="workshop_fault_recover",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"资源 {fault.resource.name} 故障恢复：{str(note or '').strip() or '已恢复'}",
            after_state={"faultId": fault.id, "status": task.status},
        )
    return fault


@transaction.atomic
def reorder_workshop(workshop, task_numbers, *, actor_id="", actor_name=""):
    if not isinstance(task_numbers, list):
        raise DomainError("排产顺序格式错误", code="INVALID_QUEUE")
    # ``order`` is nullable for standalone planning tasks.  The visibility
    # predicate below therefore introduces a LEFT OUTER JOIN on PostgreSQL;
    # lock only the task rows so the database does not try to apply FOR UPDATE
    # to the nullable order side of that join.
    tasks = {
        task.task_no: task
        for task in WorkshopTask.objects.select_for_update(of=("self",)).filter(
            workshop=workshop,
            task_no__in=task_numbers,
        ).filter(Q(order__isnull=True) | Q(order__deleted_at__isnull=True))
    }
    if len(tasks) != len(set(task_numbers)):
        raise DomainError("排产任务不存在或不属于当前车间", code="INVALID_QUEUE_TASK")
    for task in tasks.values():
        ensure_workshop_order_accepted(task, operation="调整排产")
    for position, task_no in enumerate(task_numbers, 1):
        task = tasks[task_no]
        task.queue_position = position
        task.save(update_fields=["queue_position", "updated_at"])
        _record_task_workflow(
            task,
            action="workshop_reorder",
            actor_id=actor_id,
            actor_name=actor_name,
            note=f"{task.get_workshop_display()}任务调整到第 {position} 位",
            after_state={"taskNo": task.task_no, "queuePosition": position},
        )
    return WorkshopTask.objects.filter(
        workshop=workshop,
    ).filter(Q(order__isnull=True) | Q(order__deleted_at__isnull=True)).select_related("order", "product")


@transaction.atomic
def advance_workshop_task(task_no, action, payload, *, actor_id="", actor_name=""):
    task = WorkshopTask.objects.select_for_update(of=("self",)).select_related("order", "product", "split_item").get(task_no=task_no)
    if task.order_id and task.order.deleted_at:
        raise DomainError("关联订单已移入回收站，恢复后才能继续办理", code="ORDER_DELETED", status=409)
    if action in WORKSHOP_EXECUTION_ACTIONS:
        ensure_workshop_order_accepted(task, operation="办理")
    task_step = "assembly" if task.workshop == "assembly" else "purchase"
    if task.product_id and action in {"start", "complete", "inspect", "rework", "handoff", "sheet_process"}:
        target = task.split_item or task.product
        if task.product.split_mode == "split" and not task.split_item:
            raise DomainError("拆单产品的车间任务未关联拆单项，不能继续办理", code="SPLIT_ITEM_REQUIRED", status=409)
        if target.current_step != task_step:
            raise DomainError(
                f"车间任务属于{task.get_workshop_display()}阶段，当前产品尚未进入对应节点",
                code="WORKSHOP_STAGE_NOT_REACHED",
                status=409,
            )
    if action == "start" and task.product_id and task.product.split_mode == "none":
        # Legacy rows used ``none`` for the prototype's no-split state.  Treat
        # it as an alias and normalize on first operation for deployments that
        # have not applied migration 0029 yet.
        task.product.split_mode = "no_split"
        task.product.save(update_fields=["split_mode", "updated_at"])
    if action == "start" and task.product_id and not workshop_task_materials_ready(task):
        raise DomainError("内部生产所需零部件尚未全部合格到货，不能开始生产", code="MATERIALS_NOT_READY", status=409)
    now = timezone.now()
    if action == "sheet_process":
        if task.workshop != "sheet":
            raise DomainError("只有钣金车间任务支持工序轴登记", code="SHEET_PROCESS_WORKSHOP_REQUIRED")

        # Process registrations are intentionally integer quantities: the
        # prototype models sheet-metal pieces moving between stations.  The
        # normal task quantity may still be decimal for other workshops.
        try:
            process_index = int(payload.get("processIndex"))
        except (TypeError, ValueError) as exc:
            raise DomainError("钣金工序节点无效", code="INVALID_SHEET_PROCESS") from exc
        if process_index < 0 or process_index >= len(SHEET_PROCESS_STEPS):
            raise DomainError("钣金工序节点无效", code="INVALID_SHEET_PROCESS")

        detail = dict(task.detail) if isinstance(task.detail, dict) else {}
        raw_axis = detail.get("sheetAxis") if isinstance(detail.get("sheetAxis"), dict) else {}
        raw_records = raw_axis.get("records") if isinstance(raw_axis.get("records"), list) else []
        records = [record for record in raw_records if isinstance(record, dict)]
        completed = raw_axis.get("completed") if isinstance(raw_axis.get("completed"), dict) else {}
        completed = {str(key): bool(value) for key, value in completed.items()}
        try:
            active_index = int(raw_axis.get("activeIndex", 0) or 0)
        except (TypeError, ValueError):
            active_index = 0
        active_index = max(0, min(active_index, len(SHEET_PROCESS_STEPS) - 1))
        handed = bool(raw_axis.get("handed")) or task.status == "handoff"
        if handed:
            raise DomainError("该钣金任务已经完成移交", code="SHEET_PROCESS_ALREADY_HANDED", status=409)
        if process_index != active_index:
            if process_index < active_index:
                raise DomainError("该钣金工序已经完成，不能重复登记", code="SHEET_PROCESS_ALREADY_COMPLETED", status=409)
            raise DomainError("前道钣金工序尚未完成，暂不能登记当前节点", code="SHEET_PROCESS_PREVIOUS_REQUIRED", status=409)

        demand = Decimal(str(task.quantity or 0))

        def completed_quantity(index):
            total = Decimal("0")
            for record in records:
                raw_index = record.get("processIndex")
                if raw_index is None:
                    raw_index = record.get("nodeIndex")
                try:
                    record_index = int(raw_index)
                except (TypeError, ValueError):
                    continue
                if record_index == index:
                    total += Decimal(str(record.get("quantity") or 0))
            # Older rows may only contain the boolean axis state.  Treat a
            # completed predecessor as having moved the full task quantity.
            if total <= 0 and (completed.get(str(index)) or active_index > index or handed):
                return demand
            return total

        current_completed = completed_quantity(process_index)
        capacity = demand if process_index == 0 else min(demand, completed_quantity(process_index - 1))
        remaining = max(Decimal("0"), capacity - current_completed)
        if remaining <= 0:
            raise DomainError("当前钣金工序没有可登记的剩余数量", code="SHEET_PROCESS_NO_REMAINING", status=409)
        try:
            quantity = as_decimal(payload.get("quantity"), "工序完成数量", minimum=Decimal("0.001"))
        except DomainError:
            raise
        if quantity != quantity.to_integral_value():
            raise DomainError("钣金工序完成数量必须是整数", code="SHEET_PROCESS_INTEGER_REQUIRED")
        if quantity > remaining:
            raise DomainError(
                f"本次完成数量不能超过当前可交付剩余数 {remaining}",
                code="SHEET_PROCESS_QUANTITY_EXCEEDED",
            )

        next_completed = current_completed + quantity
        node_done = next_completed >= capacity
        records.append({
            "processIndex": process_index,
            "nodeIndex": process_index,
            "nodeName": SHEET_PROCESS_STEPS[process_index],
            "quantity": float(quantity),
            "completedQty": float(next_completed),
            "ratio": float(next_completed / demand) if demand > 0 else 0,
            "note": str(payload.get("note") or "").strip(),
            "by": actor_name or actor_id,
            "actorId": actor_id,
            "time": now.isoformat(),
        })
        completed[str(process_index)] = node_done
        next_index = process_index + 1 if node_done and process_index < len(SHEET_PROCESS_STEPS) - 1 else process_index
        axis = {
            "version": 1,
            "steps": list(SHEET_PROCESS_STEPS),
            "activeIndex": next_index,
            "completed": completed,
            "handed": bool(process_index == len(SHEET_PROCESS_STEPS) - 1 and node_done),
            "records": records[-200:],
        }
        detail["sheetAxis"] = axis
        task.detail = detail
        if axis["handed"]:
            # A completed final station is the sheet-metal equivalent of a
            # normal workshop handoff.  Promote the generic task state too so
            # order/product projections and the existing handoff sync remain
            # consistent with the axis shown on the workbench.
            task.status = "handoff"
            task.completed_quantity = task.quantity
            task.completed_at = now
            task.handed_off_at = now
            task.inspection_result = "检验合格"
            handoff_records = detail.get("handoffRecords") if isinstance(detail.get("handoffRecords"), list) else []
            handoff_records.append({
                "handoffAt": now.isoformat(),
                "handoffBy": actor_name or actor_id or task.owner,
                "conclusion": "检验合格",
                "note": str(payload.get("note") or "").strip(),
                "attachments": payload.get("attachments") if isinstance(payload.get("attachments"), list) else [],
                "source": "sheetAxis",
            })
            task.detail["handoffRecords"] = handoff_records[-100:]
    elif action == "save_sheet":
        sheet = payload.get("productionTaskSheet")
        if not isinstance(sheet, dict):
            raise DomainError("生产任务单资料格式无效", code="INVALID_PRODUCTION_TASK_SHEET")
        products = sheet.get("products") if isinstance(sheet.get("products"), list) else []
        if not products:
            raise DomainError("生产任务单至少需要一条产品明细", code="PRODUCTION_TASK_PRODUCT_REQUIRED")
        # Preserve CRM identity and keep its verified display name stable even
        # when a caller submits an older sheet containing a stale customer
        # label. The HTTP boundary performs the upstream verification; this
        # service-level normalization protects internal callers and retries.
        sheet = dict(sheet)
        sheet_snapshot = sheet.get("crmCustomerSnapshot")
        if not isinstance(sheet_snapshot, dict):
            sheet_snapshot = {}
        sheet_customer_id = str(
            sheet.get("crmCustomerId")
            or sheet_snapshot.get("id")
            or sheet_snapshot.get("customerId")
            or ""
        ).strip()
        if sheet_customer_id:
            sheet["crmCustomerId"] = sheet_customer_id
            sheet["crmCustomerSnapshot"] = sheet_snapshot
            verified_name = str(
                sheet_snapshot.get("name")
                or sheet_snapshot.get("customerName")
                or sheet_snapshot.get("fullName")
                or sheet_snapshot.get("shortName")
                or ""
            ).strip()
            if verified_name:
                sheet["customerName"] = verified_name
        task.detail = {**(task.detail if isinstance(task.detail, dict) else {}), "productionTaskSheet": sheet}
    elif action == "set_wage":
        wage = task.detail.get("wage", {}) if isinstance(task.detail, dict) else {}
        entered_at = parse_datetime(wage.get("enteredAt"), "工资登记时间") if wage.get("enteredAt") else None
        change = task.detail.get("wageChangeRequest", {}) if isinstance(task.detail, dict) else {}
        if entered_at and now >= entered_at + timedelta(hours=24) and change.get("status") != "approved":
            raise DomainError("工资已锁定，必须先提交并通过变更申请", code="WAGE_LOCKED", status=409)
        method = str(payload.get("method") or "").strip()
        value = as_decimal(payload.get("value"), "工资金额", minimum=Decimal("0.01"))
        if not method:
            raise DomainError("工资计算方式不能为空", code="WAGE_METHOD_REQUIRED")
        task.detail = {**task.detail, "wage": {"method": method, "value": float(value), "enteredAt": now.isoformat(), "enteredBy": actor_name or actor_id}, "wageChangeRequest": {}}
    elif action == "request_wage_change":
        reason = str(payload.get("reason") or "").strip()
        if not reason:
            raise DomainError("工资变更原因不能为空", code="WAGE_CHANGE_REASON_REQUIRED")
        task.detail = {**task.detail, "wageChangeRequest": {
            "status": "pending",
            "reason": reason,
            "requestedAt": now.isoformat(),
            "requestedById": actor_id,
            "requestedBy": actor_name or actor_id,
        }}
    elif action == "approve_wage_change":
        request = task.detail.get("wageChangeRequest", {})
        if request.get("status") != "pending":
            raise DomainError("没有待审批的工资变更申请", code="WAGE_CHANGE_NOT_PENDING", status=409)
        same_actor = (
            bool(actor_id and request.get("requestedById"))
            and str(actor_id) == str(request.get("requestedById"))
        ) or (
            not request.get("requestedById")
            and bool(actor_name and request.get("requestedBy"))
            and str(actor_name) == str(request.get("requestedBy"))
        )
        if same_actor:
            raise DomainError("工资变更申请不能由申请人自己审批", code="WAGE_CHANGE_SELF_APPROVAL", status=403)
        task.detail = {**task.detail, "wageChangeRequest": {**request, "status": "approved", "approvedAt": now.isoformat(), "approvedBy": actor_name or actor_id}}
    elif action == "start" and task.status == "queued":
        if not task.reservations.filter(status__in=["locked", "delayed"]).exists():
            raise DomainError("车间资源预约未锁定，不能开始生产", code="RESERVATION_REQUIRED", status=409)
        capacity_plan = task.detail.get("capacityPlan", {}) if isinstance(task.detail, dict) else {}
        if not capacity_plan.get("fullyScheduled", True):
            raise DomainError("车间任务预约工时尚未覆盖预计工时，不能开始生产", code="WORKSHOP_CAPACITY_PLAN_INCOMPLETE", status=409)
        task.status = "in_progress"
        task.started_at = now
    elif action == "complete" and task.status == "in_progress":
        quantity = as_decimal(payload.get("completedQuantity"), "累计完成数量", minimum=Decimal("0.001"))
        ratio = setting_value("workshop_capacity", {}).get("completionRatio") or {}
        minimum_ratio = Decimal(str(ratio.get("minPercent", 100))) / Decimal("100")
        maximum_ratio = Decimal(str(ratio.get("maxPercent", 105))) / Decimal("100")
        if quantity >= task.quantity * maximum_ratio:
            raise DomainError("累计完成数量达到或超过设置上限", code="QUANTITY_EXCEEDED")
        if quantity < task.completed_quantity:
            raise DomainError("累计完成数量不能小于已完成数量", code="QUANTITY_REVERSED")
        task.completed_quantity = quantity
        completed = quantity >= task.quantity * minimum_ratio
        task.status = "inspection" if completed else "in_progress"
        task.completed_at = now if completed else None
        task.inspection_result = "待检验" if completed else ""
    elif action == "inspect" and task.status == "inspection":
        conclusion = str(payload.get("conclusion") or "").strip()
        if conclusion not in {"检验合格", "检验不合格，返工处理"}:
            raise DomainError("车间检验必须选择合格或不合格", code="WORKSHOP_INSPECTION_REQUIRED")
        attachments = payload.get("attachments") if isinstance(payload.get("attachments"), list) else []
        if not attachments:
            raise DomainError("车间检验必须上传检验照片或报告", code="WORKSHOP_INSPECTION_FILE_REQUIRED")
        note = str(payload.get("note") or "").strip()
        if conclusion == "检验不合格，返工处理" and not note:
            raise DomainError("检验不合格必须填写返工原因", code="WORKSHOP_REWORK_REASON_REQUIRED")
        records = task.detail.get("inspectionRecords", []) if isinstance(task.detail, dict) else []
        task.detail = {**task.detail, "inspectionRecords": [*records, {
            "conclusion": conclusion,
            "note": note,
            "attachments": attachments,
            "inspectedAt": now.isoformat(),
            "inspectedBy": actor_name or actor_id,
        }]}
        task.inspection_result = conclusion
        task.status = "completed" if conclusion == "检验合格" else "rework"
    elif action == "rework" and task.status == "rework":
        task.status = "in_progress"
        task.completed_quantity = Decimal("0")
        task.completed_at = None
        task.inspection_result = "返工处理中"
    elif action == "handoff" and task.status == "completed":
        handoff_at = parse_datetime(payload.get("handoffAt"), "交接时间") if payload.get("handoffAt") else now
        handoff_by = str(
            payload.get("handoffBy")
            or payload.get("owner")
            or task.owner
            or actor_name
            or actor_id
        ).strip()
        conclusion = str(payload.get("conclusion") or task.inspection_result or "").strip()
        if not handoff_by:
            raise DomainError("交接人员不能为空", code="HANDOFF_PERSON_REQUIRED")
        if conclusion and conclusion != "检验合格":
            raise DomainError("只有检验合格的任务才能完成交接", code="HANDOFF_INSPECTION_REQUIRED", status=409)
        handoff_record = {
            "handoffAt": handoff_at.isoformat(),
            "handoffBy": handoff_by,
            "conclusion": conclusion or "检验合格",
            "note": str(payload.get("note") or "").strip(),
            "attachments": payload.get("attachments") if isinstance(payload.get("attachments"), list) else [],
        }
        previous_handoffs = task.detail.get("handoffRecords", []) if isinstance(task.detail, dict) else []
        if not isinstance(previous_handoffs, list):
            previous_handoffs = []
        task.detail = {
            **(task.detail if isinstance(task.detail, dict) else {}),
            "handoff": handoff_record,
            "handoffRecords": [*previous_handoffs, handoff_record],
        }
        task.status = "handoff"
        task.handed_off_at = handoff_at
        task.inspection_result = handoff_record["conclusion"]
    elif action == "block" and task.status in {"queued", "in_progress"}:
        task.status = "blocked"
        task.detail = {**task.detail, "fault": str(payload.get("fault") or "设备故障")}
    elif action == "resume" and task.status == "blocked":
        task.status = "in_progress" if task.started_at else "queued"
    else:
        raise DomainError("车间任务当前不能执行该操作", code="INVALID_WORKSHOP_ACTION", status=409)
    task.owner = str(payload.get("owner") or task.owner or actor_name)
    task.note = str(payload.get("note") or task.note)
    task.save()
    handoff_sync = sync_workshop_handoff(task, payload, actor_id=actor_id, actor_name=actor_name) if action == "handoff" and task.order_id and task.product_id else None
    if action == "sheet_process" and task.status == "handoff" and task.order_id and task.product_id:
        handoff_sync = sync_workshop_handoff(task, payload, actor_id=actor_id, actor_name=actor_name)
    _record_task_workflow(
        task,
        action=f"workshop_{action}",
        actor_id=actor_id,
        actor_name=actor_name,
        note=f"{task.get_workshop_display()} {task.process_name}：{task.get_status_display()}",
        after_state={
            "taskNo": task.task_no,
            "status": task.status,
            "inspectionResult": task.inspection_result,
            **({"orderSynchronization": handoff_sync} if handoff_sync else {}),
        },
        attachments=payload.get("attachments") if isinstance(payload.get("attachments"), list) else [],
    )
    return task
