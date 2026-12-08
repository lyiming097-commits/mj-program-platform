"""Free-text task metadata, independent of tree labels and legacy tag ACLs."""
from .task_permissions import TaskDomainError


def normalize_task_labels(value):
    if not isinstance(value, list) or any(not isinstance(label, str) for label in value):
        raise TaskDomainError("任务标签须为文本列表", code="INVALID_TASK_LABELS")
    # Whitespace around a label is not part of its name. Keep punctuation,
    # internal spaces, case and user order; never interpret labels as HTML.
    labels = list(dict.fromkeys(label.strip() for label in value if label.strip()))
    return labels
