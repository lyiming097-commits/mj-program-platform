"""Historical position counts, never used to filter the pending inbox."""
from collections import Counter

from .models import TaskMindMapDocument


def counts(owner, kinds):
    result = Counter()
    for data in TaskMindMapDocument.objects.filter(owner_user_id=owner, scope="person", deleted_at=None,
            kind__in=kinds).values_list("document", flat=True):
        result.update(int(row["taskId"]) for row in data["nodes"] if row["type"] != "text")
    return result
