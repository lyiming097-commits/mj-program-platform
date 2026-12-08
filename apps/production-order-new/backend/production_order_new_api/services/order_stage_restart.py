"""Local stage confirmations and dispositions derived from the order audit log."""

from decimal import Decimal

from . import DomainError
from .order_execution import execution_history

STAGES = {
    "application": "订单申请", "contract": "订单确认", "agreements": "合同录入",
    "split": "拆单", "design": "设计定制", "procurement": "采购备料",
    "production": "计划生产", "shipping": "发货", "invoice": "开票",
    "payment": "收款", "expense": "费用登记", "archive": "归档",
}
OPTIONAL_STAGES = {"design", "procurement"}
INDEPENDENT_MODE = "independent"
CONFIRMATION_ACTIONS = {"restart_stage", "confirm_stage", "record_stage_disposition"}


def stage_events(order):
    latest, dispositions = {}, {}
    for event in order.execution_history or []:
        if not isinstance(event, dict):
            continue
        data = event.get("after") or {}
        stage = data.get("stage")
        if not isinstance(stage, str) or stage not in STAGES:
            continue
        action = event.get("action")
        if action in {"restart_stage", "confirm_stage"}:
            latest[stage] = event
        elif action == "record_stage_disposition" and stage in OPTIONAL_STAGES:
            dispositions[stage] = data.get("disposition")
    return latest, dispositions


def is_restarted(order, stage):
    return stage_events(order)[0].get(stage, {}).get("action") == "restart_stage"


def confirmed_stage(order, stage, event):
    if event.get("action") == "restart_stage":
        return False
    # These historical timestamps were created by explicit user actions.
    timestamps = {
        "contract": order.locked_at,
        "split": order.split_locked_at,
        "archive": order.archived_at,
    }
    if stage in timestamps:
        return bool(timestamps[stage])
    return event.get("after", {}).get("confirmed") is True


def stage_progress(order, business):
    from .order_stage_access import application_snapshot

    latest, dispositions = stage_events(order)
    details = order.details or {}
    has_data = {
        "application": bool(application_snapshot(order)),
        "contract": bool(order.locked_at or details or order.crm_company_entity_id or order.contract_amount),
        "agreements": bool(order.order_no or business.get("contractAttachment") or business.get("hasRegisteredContract")),
        "split": bool(order.split_locked_at or order.split_product_lines or details.get("splitProductLines")),
        "procurement": any(isinstance(event,dict) and event.get("action")=="save_procurement_preparation" for event in order.execution_history or []),
        "production": order.production_status != "pending",
        "shipping": bool(business.get("shipmentCount")),
        "invoice": bool(business.get("invoiceCompletedAmount") or business.get("invoicePendingAmount")),
        "payment": bool(business.get("paymentCompletedAmount")),
        "expense": bool(business.get("expenseCompletedAmount")),
        "archive": bool(order.archived_at),
    }
    stages = {}
    for stage in STAGES:
        event = latest.get(stage, {})
        restarted = event.get("action") == "restart_stage"
        confirmed = confirmed_stage(order, stage, event)
        disposition = dispositions.get(stage, "")
        started = bool(has_data.get(stage) or restarted or disposition)
        stages[stage] = {
            "state": "completed" if confirmed else "current" if started else "pending",
            "restarted": restarted,
            "confirmed": confirmed,
            "hasData": started,
            "disposition": disposition,
        }
        if confirmed and event.get("after", {}).get("confirmed") is True:
            stages[stage]["confirmedAt"] = event.get("createdAt", "")
            stages[stage]["confirmedByName"] = event.get("actorName", "")
    return stages


def can_manage_stage(request, order, stage):
    if request is None or stage not in STAGES or order.deleted_at or order.lifecycle == "cancelled":
        return False
    from .order_stage_access import can_enter_order, stage_access, application_snapshot
    from ..api.sales_records import _can_edit_order
    user_id, roles = stage_access(request)
    if stage in {"contract", "agreements"}:
        return can_enter_order(request, order)
    if "manager" in roles:
        return True
    if stage == "application":
        applicant = (application_snapshot(order) or {}).get("applicantUserId")
        return bool(roles & {"sales", "handler"} and
                    (user_id == applicant or _can_edit_order(request, order)))
    return bool(roles & {"sales", "handler", "finance"} and _can_edit_order(request, order))


def completion_requirements(order, business, stages):
    def amount(key):
        return Decimal(str(business.get(key) or 0))

    total = amount("contractAmount")
    quantity = amount("totalProductQuantity")
    return {
        "application": (stages["application"]["hasData"], "请先保存订单申请"),
        # The first confirmation uses the existing review, split and archive handlers.
        "contract": (bool(order.locked_at), "请先核验订单资料"),
        "split": (bool(order.split_locked_at), "请先确认拆单结果"),
        "archive": (bool(order.archived_at), "请先登记归档"),
        "agreements": (bool(order.order_no and order.contract_type and business.get("contractAttachment")), "请补齐合同编号、种类和附件"),
        "design": (bool(stages["design"]["disposition"]), "请先登记办理情况"),
        "procurement": (bool(stages["procurement"]["disposition"]), "请先登记办理情况"),
        "production": (order.production_status in {"completed", "not_required"}, "请先保存生产完成或无需生产"),
        "shipping": (quantity > 0 and amount("shippedProductQuantity") >= quantity
                     and not business.get("requiresShipmentReconciliation")
                     and not any(row.get("remainingQuantity", 0) > 0 for row in business.get("shipmentProducts", [])), "请先完成发货和发货对账"),
        "invoice": (total > 0 and total - amount("invoiceCompletedAmount") < Decimal("0.005")
                    and amount("invoicePendingAmount") == 0, "请先完成开票"),
        "payment": (total > 0 and total - amount("paymentCompletedAmount") < Decimal("0.005"), "请先完成收款"),
        "expense": (stages["expense"]["hasData"], "请先保存费用记录"),
    }


def workflow_state(order, request, business):
    stages = stage_progress(order, business)
    requirements = completion_requirements(order, business, stages)
    for stage, item in stages.items():
        ready, reason = requirements[stage]
        allowed = can_manage_stage(request, order, stage)
        item.update({
            "label": STAGES[stage],
            "canManage": allowed,
            "canRestart": allowed and item["confirmed"],
            "canConfirm": allowed and not item["confirmed"] and ready,
            "canRecord": allowed and stage in OPTIONAL_STAGES and not item["confirmed"]
                         and order.lifecycle != "completed" and not order.archived_at,
            "completionHint": "" if ready else reason,
        })
    return {"mode": INDEPENDENT_MODE, "stages": stages}


def stage_restart_details(stage):
    return {"stage": stage, "stageLabel": STAGES[stage], "confirmed": False, "affectedStages": [stage]}


def record_stage_action(order, request, action, stage, business, disposition="", *, return_resolution=None):
    if stage not in STAGES:
        raise DomainError("请选择有效订单阶段", code="ORDER_STAGE_INVALID")
    state = business["stageWorkflow"]["stages"][stage]
    if not state["canManage"]:
        raise DomainError("当前身份无权办理此订单阶段", status=403, code="ORDER_STAGE_FORBIDDEN")
    before = {"confirmed": state["confirmed"]}
    after = {"stage": stage, "stageLabel": STAGES[stage]}
    if action == "restart_stage":
        if not state["canRestart"]:
            raise DomainError("此阶段尚未完成，不能重启", status=409, code="ORDER_STAGE_NOT_COMPLETED")
        after = stage_restart_details(stage)
    elif action == "confirm_stage":
        if not state["canConfirm"]:
            raise DomainError(state["completionHint"] or "此阶段已完成，请刷新订单", status=409, code="ORDER_STAGE_NOT_READY")
        after["confirmed"] = True
        if return_resolution:
            after["procurementReturnResolution"] = return_resolution
    else:
        if stage not in OPTIONAL_STAGES or disposition not in ("handled", "not_required"):
            raise DomainError("请选择有效的阶段办理情况", code="ORDER_STAGE_DISPOSITION_INVALID")
        if not state["canRecord"]:
            raise DomainError("此阶段当前不可登记", status=409, code="ORDER_STAGE_NOT_EDITABLE")
        if disposition == state["disposition"]:
            return
        before["disposition"] = state["disposition"]
        after["disposition"] = disposition
    execution_history(order, request, action, before, after)
