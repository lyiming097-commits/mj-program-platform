"""Task maps own positions; TaskItem owns shared business content."""
import uuid

from django.db import models
from django.contrib.postgres.indexes import GinIndex


class TaskMindMapDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Stable namespace, independent of the editable tab/root name.
    key = models.CharField(max_length=255, unique=True)
    kind = models.CharField(max_length=16, default="tree")
    scope = models.CharField(max_length=16)
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    department = models.ForeignKey("TaskDepartment", null=True, blank=True, on_delete=models.PROTECT)
    view = models.ForeignKey("TaskUserView", null=True, blank=True, on_delete=models.PROTECT)
    effective_date = models.DateField(null=True, blank=True)
    document = models.JSONField(default=dict)
    revision = models.PositiveBigIntegerField(default=0)
    # Query index only. The validated JSON nodes remain the structural authority.
    task_ids = models.JSONField(default=list)
    deleted_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.CharField(max_length=64, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "task_mindmap_documents"
        indexes = [
            GinIndex(fields=["task_ids"], name="idx_task_map_task_ids"),
            models.Index(fields=["scope", "department", "deleted_at"], name="idx_task_map_scope"),
            models.Index(fields=["owner_user_id", "kind", "effective_date"], name="idx_task_map_owner_date"),
        ]

    @property
    def namespace(self):
        return self.scope, self.department_id, self.owner_user_id, self.view_id


class TaskMindMapOperation(models.Model):
    """Permanent idempotency/audit receipt; not a node or task content table."""
    operation_id = models.UUIDField()
    user_id = models.CharField(max_length=64)
    actor_id = models.CharField(max_length=64)
    fingerprint = models.CharField(max_length=64)
    result = models.JSONField(default=dict)
    undo_state = models.JSONField(default=dict)
    undone_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "task_mindmap_operations"
        constraints = [models.UniqueConstraint(fields=["user_id", "actor_id", "operation_id"],
            name="uniq_task_map_operation")]
