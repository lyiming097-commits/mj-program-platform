from django.utils import timezone

from .api_utils import date_or_none, int_or_none
from .models import AppUser, PresalesRecord, Task


PRESALES_WORKFLOW_NODES = (
    ("presales_apply", "售前申请"),
    ("requirement_confirm", "需求确认"),
    ("solution_design", "方案设计"),
    ("quotation_review", "报价评审"),
    ("delivery_handover", "交付移交"),
)
PRESALES_WORKFLOW_LABELS = dict(PRESALES_WORKFLOW_NODES)
TASK_STATUSES = {"pending", "doing", "done"}
TASK_PRIORITIES = {"low", "normal", "high"}


def normalize_task_status(value, default="pending"):
    status = str(value or default).strip()
    return status if status in TASK_STATUSES else default


def _task_for_reference(task_type, reference_type, reference_id):
    return Task.objects.filter(
        task_type=task_type,
        reference_type=reference_type,
        reference_id=reference_id,
    ).order_by("id").first()


def sync_presales_record_to_task(record):
    payload = record.payload or {}
    assignee_id = int_or_none(payload.get("assigned_to_id") or payload.get("assigned_to"))
    assignee = AppUser.objects.filter(id=assignee_id, status="active").first() if assignee_id else record.created_by
    task = _task_for_reference("presales_workflow", "presales_record", record.id)
    if task is None:
        task = Task(
            task_type="presales_workflow",
            reference_type="presales_record",
            reference_id=record.id,
            created_by=record.created_by,
        )
    task.opportunity = record.opportunity
    task.title = str(payload.get("title") or "售前节点任务")[:200]
    task.content = str(payload.get("content") or "")
    task.due_date = date_or_none(payload.get("due_date"))
    priority = str(payload.get("priority") or "normal")
    task.priority = priority if priority in TASK_PRIORITIES else "normal"
    task.status = normalize_task_status(record.status)
    task.workflow_node = str(payload.get("node_key") or payload.get("workflow_node") or "presales_apply")
    task.reject_count = int(payload.get("reject_count") or 0)
    task.redo_count = int(payload.get("redo_count") or 0)
    task.history = list(payload.get("history") or [])
    task.assigned_to = assignee
    task.save()
    return task


def sync_task_to_presales_record(task):
    if task.task_type != "presales_workflow" or task.reference_type != "presales_record" or not task.reference_id:
        return None
    record = PresalesRecord.objects.filter(id=task.reference_id, kind="task").first()
    if record is None:
        return None
    payload = dict(record.payload or {})
    payload.update({
        "title": task.title,
        "content": task.content,
        "priority": task.priority,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "history": list(task.history or []),
    })
    record.status = normalize_task_status(task.status)
    record.payload = payload
    record.save(update_fields=["status", "payload", "updated_at"])
    recalculate_presales_completion(record.opportunity)
    return record


def recalculate_presales_completion(opportunity):
    statuses = {key: [] for key, _label in PRESALES_WORKFLOW_NODES}
    for record in opportunity.presales_records.filter(kind="task").only("status", "payload"):
        payload = record.payload or {}
        key = str(payload.get("node_key") or payload.get("workflow_node") or "presales_apply")
        if key in statuses:
            statuses[key].append(normalize_task_status(record.status))
    completed = all(node_statuses and all(status == "done" for status in node_statuses) for node_statuses in statuses.values())
    if opportunity.presales_completed != completed:
        opportunity.presales_completed = completed
        opportunity.save(update_fields=["presales_completed", "updated_at"])
    return completed


def sync_conversion_request_to_task(item):
    task = _task_for_reference("temp_product_conversion", "temp_product", item.id)
    if task is None:
        task = Task(
            task_type="temp_product_conversion",
            reference_type="temp_product",
            reference_id=item.id,
            created_by=item.conversion_requested_by or item.created_by,
        )
    task.title = f"审核商品：{item.name}"[:200]
    task.content = item.conversion_note or ""
    task.priority = "high"
    task.status = "pending"
    task.history = [
        *(task.history or []),
        {"action": "submit", "operator": (item.conversion_requested_by or item.created_by).name if (item.conversion_requested_by or item.created_by) else "系统", "at": timezone.now().isoformat()},
    ]
    task.save()
    return task


def close_conversion_task(item, action, operator, operator_name=""):
    task = _task_for_reference("temp_product_conversion", "temp_product", item.id)
    if task is None:
        return None
    task.status = "done"
    task.history = [
        *(task.history or []),
        {
            "action": action,
            "operator": operator.name if operator else (operator_name or "系统"),
            "at": timezone.now().isoformat(),
            "status": "done",
        },
    ]
    task.save(update_fields=["status", "history", "updated_at"])
    return task
