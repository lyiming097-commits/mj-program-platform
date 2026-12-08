"""Paginated audit + process history, after the caller has applied location ACLs."""

from django.core import signing
from django.db.models import CharField, Exists, Max, OuterRef, Value
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast

from .models import TaskHistoryLog, TaskProcessRecord
from .task_history import serialize_history
from .task_permissions import TaskDomainError


def history_snapshot(raw, *, context, history_query=None, process_query=None):
    """Freeze both append-only feeds without turning a cursor into authority."""
    salt = "task-management.history-pagination.v1"
    if raw:
        try:
            if not isinstance(raw, str) or len(raw) > 4096:
                raise ValueError
            state = signing.loads(raw, salt=salt)
            if not isinstance(state, dict) or state.get("context") != context:
                raise ValueError
            for field in ("history", "process"):
                value = state.get(field)
                if type(value) is not int or not 0 <= value < 2**63:
                    raise ValueError
        except (signing.BadSignature, ValueError, TypeError):
            raise TaskDomainError("记录分页已失效，请刷新后重试", code="INVALID_HISTORY_SNAPSHOT") from None
        return state, raw
    def upper_bound(query):
        return (query.aggregate(latest=Max("pk"))["latest"] or 0) if query is not None else 0

    state = {"context": context, "history": upper_bound(history_query), "process": upper_bound(process_query)}
    return state, signing.dumps(state, salt=salt, compress=True)


def _process_id(details):
    raw = details.get("processRecordId") if isinstance(details, dict) else None
    value = str(raw)
    if value.isascii() and value.isdigit() and len(value) <= 19:
        parsed = int(value)
        if 0 < parsed <= 9223372036854775807:
            return parsed
    return None


def detailed_task_history(queryset, task_id, *, offset, page_size, serialize_process, process_through_id=None):
    processes = TaskProcessRecord.objects.filter(task_id=task_id)
    if process_through_id is not None:
        processes = processes.filter(pk__lte=process_through_id)
    # Match explicit record IDs, never timestamps or identical written content.
    linked = queryset.filter(
        target_type=TaskHistoryLog.TARGET_TASK, target_id=str(task_id),
    ).annotate(process_record_key=KeyTextTransform("processRecordId", "details")).filter(
        process_record_key=Cast(OuterRef("pk"), CharField()),
    )
    unmatched = processes.annotate(has_history=Exists(linked)).filter(has_history=False)
    # Older creation handlers wrote both records without the explicit link.
    if queryset.filter(target_type="task", target_id=str(task_id),
                       action__in=("created", "created_from_copy")).exists():
        unmatched = unmatched.exclude(action=TaskProcessRecord.ACTION_CREATED)

    def keys(rows, source):
        return rows.order_by().annotate(event_source=Value(source, output_field=CharField())).values(
            "id", "created_at", "event_source",
        )

    combined = keys(queryset, "history").union(keys(unmatched, "process"), all=True)
    total = combined.count()
    page = list(combined.order_by("-created_at", "-id", "event_source")[offset:offset + page_size])
    history_rows = {row.pk: row for row in queryset.filter(pk__in=[
        item["id"] for item in page if item["event_source"] == "history"
    ])}
    process_ids = {item["id"] for item in page if item["event_source"] == "process"}
    for row in history_rows.values():
        record_id = _process_id(row.details)
        if record_id is not None:
            process_ids.add(record_id)
    # Restrict linked records to this task even if legacy details contain a bad ID.
    process_rows = {row.pk: row for row in processes.filter(pk__in=process_ids)}
    result = []
    for key in page:
        if key["event_source"] == "process":
            record = serialize_process(process_rows[key["id"]])
            result.append({
                "id": f"process-{record['id']}", "action": record["action"],
                "actionLabel": record["actionLabel"], "summary": record["actionLabel"],
                "actorUserId": record["actorUserId"], "actorName": record["actorName"],
                "createdAt": record["createdAt"], "processRecord": record,
            })
        else:
            row = history_rows[key["id"]]
            item = serialize_history(row, redact_details=row.target_type == TaskHistoryLog.TARGET_CATEGORY)
            record = process_rows.get(_process_id(item["details"]))
            if record is not None and row.target_type == "task" and row.target_id == str(task_id):
                item["processRecord"] = serialize_process(record)
                # Human notes render once with the original rich text. New
                # workflow rows separately retain their dates/people metadata.
                system_summary = item["details"].get("systemSummary")
                item["summary"] = system_summary if isinstance(system_summary, str) and system_summary else item["actionLabel"]
            result.append(item)
    return result, total
