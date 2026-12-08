"""Compact, batched arrival facts. Never invokes purchase/task detail readers."""
from collections import defaultdict
from decimal import Decimal
from django.utils import timezone
from django.db.models import Prefetch, Count
from ..access.permissions import visible_purchases
from ..purchases.models import PurchaseOrderLine, PurchaseAllocation, ArrivalFollowup, ReturnRequest, ReturnResolution
from ..warehouse.models import WarehouseFeedback
from ..warehouse.collaboration_models import WarehousePublication
from ..settings.timing import timeliness
from ..prototype_seed.common import SOURCE

ZERO = Decimal(0)

def decimal(value):
    return Decimal(str(value or 0))


def rows(ctx, ledger_id, zone, line_ids=None, order_facts=None, *, kind="all"):
    orders = visible_purchases(ctx).exclude(status="merged")
    if kind != "all":
        orders = orders.filter(kind=kind)
    if ledger_id:
        orders = orders.filter(ledger_id=ledger_id)
    line_query=PurchaseOrderLine.objects.filter(order__in=orders)
    if line_ids is not None:
        line_query=line_query.filter(pk__in=line_ids)
    lines = list(line_query.select_related("order__supplier_profile__supplier").only(
        "id","order_id","ledger_id","row_version","item_id","item_code","item_name","model","unit","quantity","unit_price","line_amount","required_date",
        "order__id","order__ledger_id","order__row_version","order__number","order__kind","order__purpose","order__status","order__buyer_user_id","order__required_date","order__header","order__note","order__supplier_profile_id","order__supplier_profile__supplier_id","order__supplier_profile__supplier__name").order_by("id"))
    if not lines:
        return []
    ids = [line.pk for line in lines]
    order_ids = {line.order_id for line in lines}
    line_counts = {pk:fact["line_count"] for pk,fact in order_facts.items()} if order_facts is not None else dict(PurchaseOrderLine.objects.filter(order_id__in=order_ids).values("order_id").annotate(n=Count("pk")).values_list("order_id","n"))
    facts = {fact.order_line_id: fact for fact in WarehouseFeedback.objects.filter(order_line_id__in=ids, is_current=True)}
    follow_rows = list(ArrivalFollowup.objects.filter(order_line_id__in=ids).order_by("created_at", "id"))
    follows = {row.order_line_id: row for row in follow_rows}
    follow_counts = {} if order_facts is not None else defaultdict(int,ArrivalFollowup.objects.filter(order_id__in=order_ids).values("order_id").annotate(n=Count("pk")).values_list("order_id","n"))
    allocations = defaultdict(list)
    for a in PurchaseAllocation.objects.filter(order_line_id__in=ids).select_related("task").only("id","order_line_id","task_id","task__id","task__title","task__confirmed_delivery_date","task__required_delivery_date").order_by("created_at", "id"):
        allocations[a.order_line_id].append(a)
    returns = defaultdict(list)
    for row in ReturnRequest.objects.filter(order_line_id__in=ids).only("id","order_line_id","order_id","status","quantity","row_version","created_by_user_id").prefetch_related(Prefetch("resolutions",queryset=ReturnResolution.objects.only("id","return_request_id","method").order_by("created_at","id"))):
        returns[row.order_line_id].append(row)
    publications = {p.order_id: p for p in WarehousePublication.objects.filter(order_id__in=order_ids)}
    people = {str(p.get("userId")): p.get("name") or p.get("rawName") or str(p.get("userId")) for p in ctx.employees}
    if order_facts is None:
        changed_orders = set(PurchaseOrderLine.objects.filter(order_id__in=order_ids).exclude(row_version=1).values_list("order_id",flat=True))
        changed_orders.update(WarehouseFeedback.objects.filter(order_line__order_id__in=order_ids,source_revision__gt=1).values_list("order_line__order_id",flat=True))
        from django.db.models import Q
        changed_orders.update(ReturnRequest.objects.filter(order_id__in=order_ids).filter(~Q(created_by_user_id="prototype-seed:v2.3")|~Q(row_version=1)).values_list("order_id",flat=True))
    today = timezone.localdate(timezone=zone)
    result = []
    for line in lines:
        order, fact, follow = line.order, facts.get(line.pk), follows.get(line.pk)
        source = fact.source_snapshot if fact else {}
        received = fact.received_quantity if fact else ZERO
        stored = fact.qualified_quantity if fact else ZERO
        abnormal = fact.abnormal_quantity if fact else ZERO
        pending = max(ZERO, received - fact.inspected_quantity) if fact and order.kind != "outsource" else ZERO
        returned = decimal(source.get("returnedPostedQuantity")) + decimal(source.get("returnedUnpostedQuantity"))
        remaining = max(ZERO, line.quantity - received + returned)
        active = [r for r in returns[line.pk] if r.status != "cancelled"]
        opened = [r for r in active if r.status != "completed"]
        refunded = ZERO
        for r in active:
            last = list(r.resolutions.all())[-1:]
            if r.status == "completed" and last and last[0].method == "refund":
                refunded += r.quantity
        unresolved = max(ZERO, abnormal - refunded)
        due = line.required_date or (order.required_date if line_counts[order.pk] == 1 else None)
        expected = follow.expected_arrival_date if follow and follow.expected_arrival_date else due
        timing = timeliness(line.required_date or order.required_date, order.ledger_id, today=today, completed=order.status == "cancelled" or bool(fact and stored >= line.quantity))
        late = remaining > 0 and timing["status"] == "overdue"
        predicted = bool(remaining and due and expected and expected > due)
        today_expected = bool(remaining and (due == today or expected == today))
        dates = sorted(d.get("documentDate") for d in source.get("documents", []) if d.get("active") is not False and decimal(d.get("receivedQuantity")) > 0 and d.get("documentDate"))
        actual_date = dates[-1] if dates else ""
        linked = allocations[line.pk]
        publication = publications.get(order.pk)
        prototype = order_facts[order.pk]["prototype"] if order_facts is not None else order.header.get("prototype", {}) if order.row_version == 1 and order.header.get("source") == SOURCE and order.pk not in changed_orders and follow_counts[order.pk] == 1 else {}
        if prototype and not publication:
            actual_date = prototype.get("actualDate") or ""
        done = not remaining and not pending and not unresolved and not opened and stored + refunded >= line.quantity
        days_late = timing.get("overdueDays", 0) if late else 0
        priority = 0 if unresolved else 1 if late else 2 if opened else 3 if today_expected else 4 if pending else 9 if done else 5
        arrival = ("退货已处理" if abnormal else "合格入库") if done else "验货异常" if unresolved else "退货处理中" if opened else f"延期 {days_late} 天" if late else "预计延期" if predicted else "宽限期" if timing["status"] == "grace" else "临期" if timing["status"] == "dueSoon" else "待验货" if pending else "今日应到" if today_expected else "部分到货" if received else "待制单" if order.status == "draft" else "待到货"
        quality = prototype.get("quality") or ""
        if unresolved and quality == "damaged":
            arrival = "货物损坏"
        labels = [a.task.title for a in linked]
        if not labels and (prototype.get("taskLabel") or prototype.get("task")):
            labels = [prototype.get("taskLabel") or prototype["task"]]
        deadlines = [a.task.confirmed_delivery_date or a.task.required_delivery_date for a in linked]
        deadline = min((d for d in deadlines if d), default=None)
        supplier = order.header.get("supplierSnapshot") or {}
        available = max(ZERO, min(received, abnormal) - sum((r.quantity for r in active), ZERO)) if fact and not publication else ZERO
        row = dict(id=str(line.pk), kind=order.kind, number=order.number, documentId=str(order.pk), documentLineId=str(line.pk), accountId=str(order.ledger_id),
            itemId=str(line.item_id) if line.item_id else None, code=line.item_code, name=line.item_name, model=line.model, unit=line.unit,
            quantity=str(line.quantity), price=str(line.unit_price), amount=str(line.line_amount), status=order.status,
            supplier=supplier.get("name") or (order.supplier_profile.supplier.name if order.supplier_profile_id else ""),
            buyer=prototype.get("buyer") or people.get(order.buyer_user_id, order.buyer_user_id), category=prototype.get("category") or "物料",
            purpose={"task":"任务采购", "stock":"滚动备库", "independent":"独立采购"}.get(order.purpose, ""),
            taskId=str(linked[0].task_id) if linked else "", taskLabels=labels, taskLabel=" / ".join(labels),
            allocations=[dict(taskId=str(a.task_id), label=a.task.title) for a in linked],
            due=due.isoformat() if due else "", expectedDate=expected.isoformat() if expected else "", actualDate=actual_date,
            nextFollowDate=follow.next_followup_date.isoformat() if follow and follow.next_followup_date else "",
            delayReason=follow.delay_reason if follow else "", note=order.note,
            received=float(received), stored=float(stored), abnormalQty=float(abnormal), pendingInspection=float(pending), remaining=float(remaining),
            refunded=float(refunded), unresolved=float(unresolved), openReturns=[dict(id=str(r.pk), quantity=str(r.quantity)) for r in opened],
            returnAvailable=str(available), warehouseAsOf=fact.as_of.isoformat() if fact else "", inspectionApplicable=order.kind != "outsource",
            warehouseExact={k:format(v,".6f") for k,v in dict(received=received,stored=stored,abnormalQty=abnormal,pendingInspection=pending,remaining=remaining).items()},
            quality=quality, done=bool(done), late=bool(late), predictedLate=predicted, delayed=bool(late or predicted), todayExpected=today_expected,
            todayActual=bool(received and actual_date == today.isoformat()), daysLate=days_late, priority=priority, arrivalStatus=arrival,
            deliveryRisk=bool(remaining and deadline and (expected or today) > deadline), source=prototype.get("source") or ("任务生成" if linked else "手动新增"),
            server={"lineTimeliness":timing})
        result.append(row)
    return result
