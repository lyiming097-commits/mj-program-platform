from django.db import models

from ..catalogs.models import Ledger
from ..shared.models import Record


class GlobalProcurementSettings(Record):
    key = models.CharField(max_length=16, default="global", unique=True, editable=False)
    schema_version = models.PositiveIntegerField(default=2)
    data = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = "procurement_global_settings"
        constraints = [models.CheckConstraint(condition=models.Q(key="global"), name="procurement_settings_singleton")]


class ProcurementNodePlan(Record):
    """Persist the planned dates separately from actual execution timestamps."""

    ledger = models.ForeignKey(Ledger, on_delete=models.PROTECT)
    object_type = models.CharField(max_length=32)
    object_id = models.UUIDField()
    node_key = models.CharField(max_length=32)
    cycle_key = models.CharField(max_length=100, default="initial")
    planned_start_date = models.DateField(null=True)
    started_at = models.DateTimeField(null=True)
    standard_days = models.PositiveIntegerField()
    due_date = models.DateField()
    completed_at = models.DateTimeField(null=True)
    rules_snapshot = models.JSONField(default=dict)

    class Meta(Record.Meta):
        db_table = "procurement_node_plans"
        constraints = [models.UniqueConstraint(fields=["object_type", "object_id", "node_key", "cycle_key"], name="procurement_node_cycle_unique")]
        indexes = [models.Index(fields=["ledger", "due_date"], name="procurement_node_due")]
