"""Local execution facts. Production source orders and external snapshots stay intact."""
from django.db import models
from django.db.models import Q, F
from ..shared.models import LedgerRecord, ref, quantity as qty, stock_quantity, amount, price


class Workshop(LedgerRecord):
    code = models.CharField(max_length=16, choices=[(x, x) for x in ("sheet", "wood", "assembly", "electronics")])
    name = models.CharField(max_length=100)
    staff = models.PositiveIntegerField(default=1)
    daily_hours = qty(8)
    continuation_days = qty("0.5")
    short_process_name = models.CharField(max_length=100, blank=True, default="")
    min_percent = qty(100)
    max_percent = qty(105)

    class Meta(LedgerRecord.Meta):
        db_table = "workshops"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["ledger", "code"], name="workshop_code_unique"),
            models.CheckConstraint(condition=(Q(staff__gt=0, daily_hours__gt=0, daily_hours__lte=24, continuation_days__gte=0, min_percent__gte=100) | Q(code="electronics", staff=0, daily_hours=0, continuation_days__gte=0, min_percent__gte=100)) & Q(max_percent__gt=F("min_percent")), name="workshop_capacity_valid"),
        ]


class WorkshopResource(LedgerRecord):
    workshop = ref("Workshop", related_name="resources")
    name = models.CharField(max_length=100)
    staff = models.PositiveIntegerField(default=1)
    enabled = models.BooleanField(default=True)

    class Meta(LedgerRecord.Meta):
        db_table = "workshop_resources"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["workshop", "name"], name="workshop_resource_unique"),
            models.CheckConstraint(condition=Q(staff__gt=0) | Q(enabled=False, staff=0), name="resource_capacity_positive"),
        ]


class WorkshopOperation(LedgerRecord):
    workshop = ref("Workshop", related_name="operations")
    position = models.PositiveIntegerField()
    name = models.CharField(max_length=100)

    class Meta(LedgerRecord.Meta):
        db_table = "workshop_operations"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["workshop", "position"], name="workshop_operation_unique")]


class WorkshopTask(LedgerRecord):
    workshop = ref("Workshop", related_name="tasks")
    procurement_task = ref("ProcurementTask", related_name="workshop_tasks")
    production_line = ref("ProductionLine", null=True, related_name="workshop_tasks")
    assembly_line = ref("AssemblySheetLine", null=True, related_name="workshop_tasks")
    predecessor = ref("WorkshopTask", null=True, related_name="successors")
    item_name = models.CharField(max_length=255)
    item_code = models.CharField(max_length=128, blank=True, default="")
    unit = models.CharField(max_length=32)
    quantity = stock_quantity()
    operations = models.JSONField(default=list)
    status = models.CharField(max_length=24, default="pending")
    sequence = models.PositiveIntegerField(default=0)
    required_date = models.DateField(null=True)
    issued_at = models.DateTimeField()
    cycle = models.PositiveIntegerField(default=1)
    rework_start = models.PositiveIntegerField(default=0)
    operation_totals = models.JSONField(default=list)
    completed_quantity = stock_quantity(0)
    handed_quantity = stock_quantity(0)
    plan_details = models.JSONField(default=dict)
    scheduling_mode = models.CharField(max_length=16, default='legacy')
    external_batch_id = models.UUIDField(null=True, db_index=True)
    route_segment = models.PositiveIntegerField(default=0)
    route_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "workshop_tasks"
        constraints = LedgerRecord.Meta.constraints + [
            models.CheckConstraint(condition=(Q(production_line__isnull=False, assembly_line__isnull=True) | Q(production_line__isnull=True, assembly_line__isnull=False)), name="workshop_task_one_source"),
            models.UniqueConstraint(fields=["production_line", "workshop"], condition=Q(scheduling_mode='legacy'), name="workshop_legacy_production_unique"),
            models.UniqueConstraint(fields=["production_line", "route_segment"], condition=Q(scheduling_mode='operation', external_batch_id__isnull=True), name="workshop_route_segment_unique"),
            models.UniqueConstraint(fields=["assembly_line"], name="workshop_assembly_unique"),
            models.CheckConstraint(condition=Q(quantity__gt=0, completed_quantity__gte=0, completed_quantity__lte=F("quantity"), handed_quantity__gte=0, handed_quantity__lte=F("completed_quantity")), name="workshop_task_quantities"),
            models.UniqueConstraint(fields=["production_line", "external_batch_id", "route_segment"], condition=Q(external_batch_id__isnull=False), name="workshop_external_segment_unique"),
        ]


class ProductionAllocation(LedgerRecord):
    workshop_task = ref("WorkshopTask", related_name="allocations")
    task_product = ref("TaskProduct", related_name="production_allocations")
    quantity = stock_quantity()

    class Meta(LedgerRecord.Meta):
        db_table = "production_allocations"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["workshop_task", "task_product"], name="production_allocation_unique"),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="production_allocation_positive"),
        ]






class ProductionReport(LedgerRecord):
    task = ref("WorkshopTask", related_name="reports")
    cycle = models.PositiveIntegerField()
    operation_index = models.PositiveIntegerField()
    operation_name = models.CharField(max_length=100)
    quantity = stock_quantity()
    worker_user_id = models.CharField(max_length=64)
    worker_name = models.CharField(max_length=255)
    wage_mode = models.CharField(max_length=16, blank=True, default="")
    hours = qty(0)
    rate = price(0)
    wage_amount = amount(0)
    note = models.CharField(max_length=2000, blank=True, default="")
    occurred_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = "production_reports"
        constraints = LedgerRecord.Meta.constraints + [models.CheckConstraint(condition=Q(quantity__gt=0, hours__gte=0, rate__gte=0, wage_amount__gte=0), name="production_report_positive")]


class ProductionHandoff(LedgerRecord):
    task = ref("WorkshopTask", related_name="handoffs")
    cycle = models.PositiveIntegerField()
    decision = models.CharField(max_length=16)
    quantity = stock_quantity()
    recipient_user_id = models.CharField(max_length=64)
    recipient_name = models.CharField(max_length=255)
    rework_from = models.PositiveIntegerField(default=0)
    note = models.CharField(max_length=2000, blank=True, default="")
    occurred_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = "production_handoffs"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["task", "cycle"], name="handoff_cycle_unique")]


class WorkshopCommand(LedgerRecord):
    operation_id = models.UUIDField()
    signature = models.CharField(max_length=64)
    result = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "workshop_commands"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["ledger", "operation_id"], name="workshop_command_unique")]


class WarehouseCollaboration(LedgerRecord):
    receipt_basis = models.CharField(max_length=32, default='workshop_handoff', choices=[
        ('workshop_handoff', '车间合格交接'), ('assembly_issued', '装配单已下发')])
    source_snapshot = models.JSONField(default=dict)
    task = ref("WorkshopTask", related_name="warehouse_requests")
    kind = models.CharField(max_length=32, default="production_receipt")
    quantity = stock_quantity()
    status = models.CharField(max_length=32, default="pending_send")
    receipt = ref("WarehouseFeedback", null=True, related_name="collaboration_requests")
    company_id = models.CharField(max_length=64, blank=True, default="")
    sync_error = models.TextField(blank=True, default="")
    warehouse_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "warehouse_collaborations"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["task", "kind"], name="warehouse_collaboration_unique"), models.CheckConstraint(condition=Q(quantity__gt=0), name="warehouse_request_positive")]
