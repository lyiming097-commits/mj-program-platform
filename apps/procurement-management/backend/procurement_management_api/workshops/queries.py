from django.db.models import F, Q
from ..shared.serializers import record
from ..attachments.models import Attachment
from .task_services import readable_tasks
from .schedule_projection import with_order_gate, order_schedule, schedule_state

SCOPES = {"pending": "current_pending", "scheduled": "current_running", "running": "current_running", "done": "current_done", "handed_off": "handoff_done"}


def summary(task):
    result = record(task)
    if task.external_batch_id:
        result.update(externalExecution=True,executionApp="production-scheduling")
    if task.production_line_id and not task.external_batch_id:
        from .arrival_models import ProductionArrival
        from .arrival_refresh import serialize
        try:result.update(serialize(task.production_line.automatic_arrival))
        except ProductionArrival.DoesNotExist:pass
    result["plannedStart"] = task.plan_details.get('plannedStart')
    result.update(task._order_projection if hasattr(task, '_order_projection') else order_schedule(task))
    result.update({"orderNumber": task.procurement_task.number, "orderName": task.procurement_task.title, "workshopCode": task.workshop.code, "products": [dict(id=str(x.task_product_id), name=x.task_product.item_name) for x in task.allocations.all()], "scheduleState": schedule_state(task), "estimatedFinish": task.plan_details.get("plannedEnd"), "scope": "current_running" if task.status == "done" and task.workshop.code == "sheet" else SCOPES[task.status]})
    if task.status in ("pending", "scheduled"):
        result["scope"] = "current_running" if result["orderScheduleState"] == "full" else "current_pending"
    return result


def board(ctx, params):
    query = with_order_gate(readable_tasks(ctx)).select_related("workshop", "procurement_task", "production_line__automatic_arrival").prefetch_related("allocations__task_product")
    if params.get("ledgerId"):
        query = query.filter(ledger_id=params["ledgerId"])
    if params.get("workshop"):
        query = query.filter(workshop__code=params["workshop"])
    if params.get("q"):
        q = params["q"]
        query = query.filter(Q(item_name__icontains=q) | Q(item_code__icontains=q) | Q(procurement_task__number__icontains=q) | Q(procurement_task__title__icontains=q))
    if params.get("date"):
        query = query.filter(required_date=params["date"])
    if params.get("person"):
        query = query.filter(reports__worker_user_id=params["person"]).distinct()
    scope = params.get("scope")
    if scope == "current_pending":
        query = query.filter(status__in=["pending", "scheduled"], order_incomplete=True)
    elif scope == "current_running":
        query = query.filter(Q(status__in=["pending", "scheduled"], order_incomplete=False) | Q(status="running") | Q(status="done", workshop__code="sheet"))
    elif scope == "current_done":
        query = query.filter(status="done").exclude(workshop__code="sheet")
    elif scope == "handoff_done":
        query = query.filter(status="handed_off")
    if params.get("view", "date") == "date":
        return query.order_by(F("plan_details__plannedStart").asc(nulls_last=True), "required_date", "sequence", "id")
    return query.order_by("sequence", "procurement_task__number", "id")


def configuration(workshop, ctx):
    return {**record(workshop), "operations": [record(x) for x in workshop.operations.order_by("position")],
        "resources": [record(x) for x in workshop.resources.all()] if workshop.code == 'assembly' else []}


def detail(ctx, task):
    from ..assembly.kitting import ready_quantity
    result = summary(task)
    from .receipt_progress import execution_fields
    result.update(execution_fields(task))
    from .planning import statistics
    result['statistics'] = statistics(task)
    result['executionSteps'] = [record(x) for x in task.execution_steps.all()]
    result['canConvert']=False
    requests = []
    for request in task.warehouse_requests.select_related("receipt"):
        row = record(request)
        if request.receipt_id and not request.receipt.is_current:
            row.update(status="pending_receipt", receiptInvalidated=True)
        requests.append(row)
    result.update({"reports": [record(x) for x in task.reports.all()], "handoffs": [record(x) for x in task.handoffs.all()], "warehouseRequests": requests})
    result["validWarehouseReceipts"] = [record(x) for x in task.production_line.warehouse_feedbacks.filter(is_current=True)] if task.production_line_id else []
    if not ctx.can_use_business:
        for row in result["reports"]:
            for key in ("rate", "wageAmount", "hours"):
                row.pop(key, None)
    if task.assembly_line_id:
        ready, reasons = ready_quantity(task.assembly_line.target)
        result["kit"] = {"readyQuantity": str(ready), "reasons": reasons}
    ids = [task.procurement_task_id, task.production_line_id]
    ids.extend(task.allocations.values_list("task_product_id", flat=True))
    result["attachments"] = [record(x) for x in Attachment.objects.filter(ledger_id=task.ledger_id, links__object_id__in=[x for x in ids if x]).distinct()]
    from .feeding_services import detail as feeding_detail
    result.update(feeding_detail(task))
    from .material_readiness import readiness
    result['materialReadiness'] = readiness(task)
    return result
