"""Read node records and their attachments in two queries per task."""
from collections import defaultdict

from ..attachments.models import AttachmentLink
from ..shared.serializers import record
from .models import TaskNodeRecord


def records_by_node(task, people, *, registrations=None, ctx=None):
    query = TaskNodeRecord.objects.filter(task=task).exclude(kind="technical")
    if ctx is not None:
        from ..access.reserve_scope import node_records
        query = node_records(ctx, query)
    if registrations is not None:
        query = query.filter(node_id="purchase", result_object__registrationId__in=registrations)
    records = list(query.order_by("-created_at", "-id"))
    attachments = defaultdict(list)
    if records:
        for link in AttachmentLink.objects.filter(
            object_type="task-node-record", object_id__in=[row.pk for row in records],
        ).select_related("attachment").order_by("created_at", "id"):
            attachments[link.object_id].append({"id": str(link.attachment_id), "filename": link.attachment.filename})
    groups = defaultdict(list)
    for row in records:
        groups[row.node_id].append({
            **record(row), "recordId": str(row.pk),
            "createdByName": people.get(row.created_by_user_id, ""),
            "attachments": attachments[row.pk],
        })
    return groups


def chat_records(rows):
    """Keep messages and legacy unstructured chat; never expose operation results."""
    return [
        {key: value for key, value in row.items() if key != "resultObject"}
        for row in rows
        if (row["kind"] == "chat" or (row["kind"] == "note" and not row.get("resultObject")))
        and (row["note"].strip() or row["attachments"])
    ]
