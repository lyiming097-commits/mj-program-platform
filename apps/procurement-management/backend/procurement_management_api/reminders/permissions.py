"""Reminder access follows its source document; assignment grants no document access."""
from dataclasses import replace
from django.db.models import F, Q
from ..access.permissions import visible_tasks, visible_purchases
from ..access.models import BusinessRoleRule
from ..permissions import _employee_directory
from ..shared.errors import require
from .models import ReminderTask

TASK_NODES = dict([
    ("review", "接单审批"), ("pending", "任务接收"), ("purchase", "备料"),
    ("assembly", "装配"), ("quality", "检验"), ("warehouse", "入库"),
    ("shipping", "客户发货"), ("expense", "辅费登记"), ("invoice", "发票"),
    ("payment", "付款"), ("archive", "归档"),
])
PURCHASE_NODES = dict([
    ("request", "采购需求"), ("quote", "BOM拆料"), ("order", "采购合同"),
    ("placed", "订单审批"), ("arrival", "到货检验"), ("warehouse", "采购入库"),
    ("payment", "采购付款"), ("invoice", "进项发票"), ("expense", "辅费登记"), ("archive", "归档"),
])
NODE_CATALOGS = {"task": TASK_NODES, "purchase": PURCHASE_NODES}


def node_catalog(kind, obj):
    if kind == "task":
        from ..tasks.execution_modes import is_direct, nodes_for
        return {"review" if key == "intake_approval" else key: label for key, label in nodes_for(obj)
                if not is_direct(obj) or key not in {'purchase', 'assembly'}}
    return dict(NODE_CATALOGS[kind])


def source_query(ctx, kind):
    ctx.require_business()
    return (visible_tasks(ctx) if kind == "task" else visible_purchases(ctx)).filter(ledger__enabled=True)


def source_for(ctx, data, *, lock=False):
    kind = "task" if data.get("taskId") else "purchase"
    pk = data.get("taskId") or data.get("purchaseOrderId")
    query = source_query(ctx, kind)
    require(query.filter(pk=pk).exists(), "关联单据不存在或无权访问", code="NOT_FOUND", status=404)
    obj = query.model.objects.select_for_update().get(pk=pk) if lock else query.get(pk=pk)
    return kind, obj


def visible_reminders(ctx):
    ctx.require_business()
    return ReminderTask.objects.filter(ledger__enabled=True).filter(
        Q(task_id__in=source_query(ctx, "task").values("pk"))
        | Q(purchase_order_id__in=source_query(ctx, "purchase").values("pk"))
    ).filter(Q(task__ledger_id=F("ledger_id")) | Q(purchase_order__ledger_id=F("ledger_id")))


def reminder_for(ctx, pk, *, lock=False):
    query = visible_reminders(ctx)
    if lock:
        query = query.select_for_update(of=("self",))
    obj = query.filter(pk=pk).first()
    require(obj is not None, "催办不存在或无权访问", code="NOT_FOUND", status=404)
    return obj


def source_identity(reminder):
    return {"taskId": reminder.task_id} if reminder.task_id else {"purchaseOrderId": reminder.purchase_order_id}


def can_create(obj):
    return obj.status not in {"completed", "archived", "cancelled", "voided"}


def can_complete(ctx, reminder):
    return reminder.status == "open" and ctx.can_use_business


def recipient_candidates(ctx, kind, obj):
    rules = list(BusinessRoleRule.objects.all())
    result = []
    for user_id, employee in _employee_directory(ctx.employees).items():
        roles = ctx.employee_roles(user_id, rules)
        if not roles:
            continue
        candidate = replace(ctx, user_id=user_id, roles=roles)
        if source_query(candidate, kind).filter(pk=obj.pk).exists():
            result.append({"userId": user_id, "name": employee.get("rawName") or employee.get("name") or user_id,
                           "pinyin": employee.get("pinyin", ""), "pinyinInitials": employee.get("pinyinInitials", "")})
    return result


def person_name(ctx, user_id):
    employee = _employee_directory(ctx.employees).get(user_id, {})
    return employee.get("rawName") or employee.get("name") or user_id
