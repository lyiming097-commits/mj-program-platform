from django.db.models import Count, Q
from ..settings.timing import timing_payload, filter_deadlines
from ..attachments.models import Attachment
from ..permissions import _employee_directory
from ..shared.serializers import record
from .permissions import (
    NODE_CATALOGS, node_catalog, can_complete, can_create, person_name, recipient_candidates,
    source_for, visible_reminders,
)


def base_query(ctx, data):
    query = visible_reminders(ctx)
    if data.get("ledgerId"):
        query = query.filter(ledger_id=data["ledgerId"])
    return query.select_related("task", "purchase_order__supplier_profile__supplier")


def filtered_query(ctx, data):
    query = base_query(ctx, data)
    scope, status = data.get("scope", "mine"), data.get("status", "open")
    if scope == "received":
        query = query.filter(recipient_user_id=ctx.user_id)
    elif scope == "sent":
        query = query.filter(sender_user_id=ctx.user_id)
    elif scope == "mine":
        query = query.filter(Q(sender_user_id=ctx.user_id) | Q(recipient_user_id=ctx.user_id))
    if status != "all":
        query = query.filter(status=status)
    if data.get("taskId"):
        query = query.filter(task_id=data["taskId"])
    if data.get("purchaseOrderId"):
        query = query.filter(purchase_order_id=data["purchaseOrderId"])
    if data.get("node", "all") != "all":
        kind, _, key = data["node"].partition(":")
        if not key:
            query = query.filter(node_key=kind)
        elif kind in NODE_CATALOGS and key in NODE_CATALOGS[kind]:
            query = query.filter(node_key=key, **({"task__isnull": False} if kind == "task" else {"purchase_order__isnull": False}))
        else:
            query = query.none()
    if data.get("person"):
        query = query.filter(Q(sender_user_id=data["person"]) | Q(recipient_user_id=data["person"]))
    if data.get("q"):
        term = data["q"]
        query = query.filter(Q(number__icontains=term) | Q(content__icontains=term)
                             | Q(sender_name__icontains=term) | Q(recipient_name__icontains=term)
                             | Q(task__number__icontains=term) | Q(task__title__icontains=term)
                             | Q(purchase_order__number__icontains=term)
                             | Q(purchase_order__supplier_profile__supplier__name__icontains=term))
    return query.order_by("-created_at", "-id")


def scope_counts(ctx, data):
    query = filtered_query(ctx, {**data, "scope": "all"}).order_by()
    return query.aggregate(
        received=Count("pk", filter=Q(recipient_user_id=ctx.user_id)),
        sent=Count("pk", filter=Q(sender_user_id=ctx.user_id)),
        mine=Count("pk", filter=Q(sender_user_id=ctx.user_id) | Q(recipient_user_id=ctx.user_id)),
        all=Count("pk"),
    )


def reminder_detail(obj, ctx):
    kind = "task" if obj.task_id else "purchase"
    source = obj.task if obj.task_id else obj.purchase_order
    result = {**record(obj), **timing_payload(obj)}
    result.update(
        targetType=kind, targetId=str(source.pk), targetNumber=source.number,
        targetTitle=source.title if kind == "task" else source.number,
        supplierName=source.supplier_profile.supplier.name if kind == "purchase" and source.supplier_profile_id else "",
        nodeLabel=node_catalog(kind, source).get(obj.node_key, obj.node_key),
        nodeFilterValue=f"{kind}:{obj.node_key}",
        capabilities={"complete": can_complete(ctx, obj), "continue": can_create(source), "viewOrder": True},
        attachments=[{"id": str(file.pk), "filename": file.filename, "size": file.size}
                     for file in Attachment.objects.filter(links__object_type="reminder", links__object_id=obj.pk).order_by("created_at", "id")],
    )
    return result


def summary(ctx, data):
    query = base_query(ctx, data)
    mine = query.filter(Q(sender_user_id=ctx.user_id) | Q(recipient_user_id=ctx.user_id))
    open_query = mine.filter(status="open")
    return {**{key: filter_deadlines(open_query, "due_date", [key]).count() for key in ["dueSoon", "grace", "overdue"]},
            "open": open_query.count(),
            "received": query.filter(status="open", recipient_user_id=ctx.user_id).count(),
            "sent": query.filter(status="open", sender_user_id=ctx.user_id).count(),
            "done": mine.filter(status="done").count()}


def filter_options(ctx, data):
    query = base_query(ctx, data)
    people = {}
    employees = _employee_directory(ctx.employees)
    for row in query.values("sender_user_id", "sender_name", "recipient_user_id", "recipient_name"):
        for prefix in ("sender", "recipient"):
            user_id = row[f"{prefix}_user_id"]
            employee = employees.get(user_id, {})
            people[user_id] = {"value": user_id, "label": row[f"{prefix}_name"] or person_name(ctx, user_id),
                               "searchText": " ".join([user_id, employee.get("pinyin", ""), employee.get("pinyinInitials", "")])}
    return {"nodes": [{"value": f"{kind}:{key}", "label": f"{'采购任务' if kind == 'task' else '采购合同'} · {label}"}
                      for kind, nodes in NODE_CATALOGS.items() for key, label in nodes.items()],
            "people": sorted(people.values(), key=lambda row: (row["label"], row["value"]))}


def options(ctx, data):
    kind, obj = source_for(ctx, data)
    deadline = (obj.confirmed_delivery_date or obj.required_delivery_date) if kind == "task" else obj.required_date
    return {"targetType": kind, "targetId": str(obj.pk), "targetNumber": obj.number,
            "dueDate": deadline.isoformat() if deadline else None,
            "nodes": [{"value": key, "label": label} for key, label in node_catalog(kind, obj).items()],
            "recipients": recipient_candidates(ctx, kind, obj), "orgRevision": str(ctx.org_revision),
            "canCreate": can_create(obj)}
