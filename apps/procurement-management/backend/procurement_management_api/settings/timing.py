"""Persist timing only on genuine events; reads never invent historical dates."""
from datetime import timedelta
from django.utils import timezone
from .models import ProcurementNodePlan
from .resolver import resolve, effective_data
from ..shared.reading import read_rows


def enter_node(obj, key, ctx, *, cycle="initial", due_date=None, at=None):
    if obj._meta.model_name == "procurementtask":
        from ..tasks.flow_schedule import SCHEDULE_NODES, start_delivery_node
        if key in SCHEDULE_NODES:
            return start_delivery_node(ctx, obj, key, cycle=cycle, at=at)
    settings = resolve(obj.ledger_id)
    started = at or timezone.now()
    days = settings["data"]["workflow"]["nodeDays"][key]
    return ProcurementNodePlan.objects.get_or_create(
        object_type=obj._meta.model_name, object_id=obj.pk, node_key=key, cycle_key=str(cycle),
        defaults={"ledger_id": obj.ledger_id, "planned_start_date": timezone.localdate(started),
                  "started_at": started, "standard_days": days,
                  "due_date": due_date or timezone.localdate(started) + timedelta(days=days),
                  "rules_snapshot": {"globalVersion": settings["globalVersion"], "standardDays": days, "explicitDate": bool(due_date)},
                  "created_by_user_id": ctx.user_id},
    )[0]


def finish_node(obj, key, *, cycle=None, at=None):
    plans = ProcurementNodePlan.objects.filter(
        object_type=obj._meta.model_name, object_id=obj.pk, node_key=key,
        started_at__isnull=False, completed_at__isnull=True,
    )
    if cycle is not None:
        plans = plans.filter(cycle_key=str(cycle))
    plans.update(completed_at=at or timezone.now())


def freeze_target(task, kind, base_date):
    if task.target_date_snapshot or not base_date:
        return
    settings = resolve(task.ledger_id)
    rules = settings["data"]["workflow"]["targetDateRules"]
    production = rules["salesProductionDays"] if kind == "sales" else 0
    reserve = rules[{"sales": "salesReserveDays", "stock": "stockReserveDays", "rd": "rdReserveDays"}.get(kind, "departmentReserveDays")]
    task.procurement_target_date = base_date - timedelta(days=production + reserve)
    task.target_date_snapshot = {"sourceKind": kind, "baseDate": base_date.isoformat(), "productionDays": production,
                                 "reserveDays": reserve, "targetDate": task.procurement_target_date.isoformat(),
                                 "globalVersion": settings["globalVersion"]}
    if not task._state.adding:
        task.save(update_fields=["procurement_target_date", "target_date_snapshot"])


def timeliness(due_date, ledger_id, *, completed=False, today=None, settings=None):
    if not due_date or completed:
        return {"status": "none", "dueDate": due_date.isoformat() if due_date else None}
    current = today or timezone.localdate()
    remaining = (due_date - current).days
    rules = (settings or effective_data(ledger_id))["workflow"]["reminderRules"]
    status = "overdue" if remaining < -rules["overdueGraceDays"] else "grace" if remaining < 0 else "dueSoon" if remaining <= rules["dueSoonDays"] else "normal"
    return {"status": status, "dueDate": due_date.isoformat(), "remainingDays": remaining,
            "overdueDays": max(0, -remaining), "dueSoonDays": rules["dueSoonDays"], "overdueGraceDays": rules["overdueGraceDays"]}


def timing_payload(obj):
    from ..shared.serializers import record
    plans = list(read_rows(obj, "node_plans", ProcurementNodePlan.objects.filter(object_type=obj._meta.model_name, object_id=obj.pk).order_by("started_at", "id")))
    due = (getattr(obj, "confirmed_delivery_date", None) or getattr(obj, "required_delivery_date", None)
           or getattr(obj, "required_date", None) or getattr(obj, "requested_due_date", None)
           or getattr(obj, "expected_payment_date", None) or getattr(obj, "due_date", None))
    if not due:
        due = min((row.due_date for row in plans if not row.completed_at), default=None)
    completed = bool(getattr(obj, "delivered_at", None)) or getattr(obj, "status", "") in {"completed", "archived", "cancelled", "void", "verified", "done", "paid", "closed"}
    return {"nodePlans": [record(row) for row in plans], "timeliness": timeliness(due, obj.ledger_id, completed=completed)}


def on_business_action(ctx, obj, action, detail=None):
    """Freeze separate purchase-order and task-execution plans on write events."""
    model = obj._meta.model_name
    if model == "demanddocument" and action in {"create", "resubmit"}:
        enter_node(obj, "request", ctx, cycle=obj.row_version)
        finish_node(obj, "request")
    elif model == "purchaseorder":
        if action == "create_draft":
            enter_node(obj, "quote", ctx)
        elif action == "generate_contract":
            finish_node(obj, "quote")
            enter_node(obj, "order", ctx)
        elif action == "place_order":
            finish_node(obj, "order")
            enter_node(obj, "placed", ctx)
        elif action == "arrival_followup":
            enter_node(obj, "arrival", ctx)
    elif model == "procurementtask" and action == "archive":
        enter_node(obj, "archive", ctx)
        if (detail or {}).get("status") == "completed":
            finish_node(obj, "archive")
    from ..tasks.flow_timing_events import on_action
    on_action(ctx, obj, action, detail or {})


def receipt_event(order, ctx, *, received, inspected, qualified, required):
    if received > 0:
        finish_node(order, "placed")
        enter_node(order, "arrival", ctx)
        if order.kind != "outsource":
            enter_node(order, "inspect", ctx)
    if received >= required > 0:
        finish_node(order, "arrival")
    if inspected >= required > 0:
        finish_node(order, "inspect")
    if qualified > 0:
        enter_node(order, "warehouse", ctx)
    if qualified >= required > 0:
        finish_node(order, "warehouse")


def filter_deadlines(query, field, statuses, *, active_statuses=None):
    """SQL boundaries grouped by ledger, using the same natural-day policy as labels."""
    from django.db.models import Q
    today = timezone.localdate()
    conditions = Q(pk__in=[])
    for ledger in query.order_by().values_list("ledger_id", flat=True).distinct():
        rules = effective_data(ledger)["workflow"]["reminderRules"]
        for state in statuses:
            fields = {"ledger_id": ledger}
            if state == "overdue":
                fields[field + "__lt"] = today - timedelta(days=rules["overdueGraceDays"])
            elif state == "grace":
                fields[field + "__lt"] = today
                fields[field + "__gte"] = today - timedelta(days=rules["overdueGraceDays"])
            elif state == "dueSoon":
                fields[field + "__gte"] = today
                fields[field + "__lte"] = today + timedelta(days=rules["dueSoonDays"])
            else:
                continue
            conditions |= Q(**fields)
    result = query.filter(conditions)
    return result.filter(status__in=active_statuses) if active_statuses else result
