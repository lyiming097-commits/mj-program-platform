from django.db import models
from django.db.models import Q
from ..shared.models import LedgerRecord, ItemFields, ref, stock_quantity as qty


class ProcurementTask(LedgerRecord):
    execution_mode = models.CharField(max_length=32, default="product_flow", choices=[("product_flow", "product_flow"), ("direct_purchase", "direct_purchase"), ("mixed", "mixed")])
    number = models.CharField(max_length=100)
    title = models.CharField(max_length=255)
    status = models.CharField(max_length=32, default="pending_review")
    # Deprecated: retained solely for legacy source-signature compatibility.
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    handler_user_id = models.CharField(max_length=64, blank=True, default="")
    required_delivery_date = models.DateField(null=True)
    confirmed_delivery_date = models.DateField(null=True)
    procurement_target_date = models.DateField(null=True)
    target_date_snapshot = models.JSONField(default=dict)
    note = models.TextField(blank=True, default="")
    received_note = models.TextField(blank=True, default="")
    received_at = models.DateTimeField(null=True)
    received_by_user_id = models.CharField(max_length=64, blank=True, default="")
    delivered_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = "procurement_tasks"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["ledger", "number"], name="task_number_unique"
            )
        ]


class TaskSource(LedgerRecord):
    task = ref("ProcurementTask", related_name="sources")
    document = ref("DemandDocument", related_name="task_links")
    source_signature = models.CharField(max_length=128)

    class Meta(LedgerRecord.Meta):
        db_table = "task_sources"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["ledger", "task", "document"], name="task_source_unique"
            )
        ]


class TaskProduct(LedgerRecord, ItemFields):
    source_product_id = models.PositiveBigIntegerField(null=True)
    source_product_snapshot = models.JSONField(default=dict)
    execution_mode = models.CharField(max_length=32, default="product_flow", choices=[("product_flow", "product_flow"), ("direct_purchase", "direct_purchase")])
    task = ref("ProcurementTask", related_name="products")
    line_no = models.PositiveIntegerField()
    series = ref("ProductSeries", null=True)
    supply = models.CharField(max_length=16, default="buy")
    is_custom = models.BooleanField(default=False)
    custom_requirements = models.JSONField(default=dict)
    required_date = models.DateField(null=True)
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "task_products"
        constraints = (
            LedgerRecord.Meta.constraints
            + ItemFields.Meta.constraints
            + [
                models.UniqueConstraint(
                    fields=["ledger", "task", "line_no"],
                    name="task_product_line_unique",
                ),
                models.UniqueConstraint(
                    fields=["ledger", "task", "id"], name="task_product_parent"
                ),
            ]
        )


class TaskProductSource(LedgerRecord):
    task = ref("ProcurementTask")
    task_product = ref("TaskProduct", related_name="source_allocations")
    document = ref("DemandDocument")
    demand_line = ref("DemandLine")
    quantity = qty()

    class Meta(LedgerRecord.Meta):
        db_table = "task_product_sources"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["task_product", "demand_line"], name="product_source_unique"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="source_quantity_positive"
            ),
        ]


class IntakeReview(LedgerRecord):
    task = ref("ProcurementTask", related_name="reviews")
    round_no = models.PositiveIntegerField()
    status = models.CharField(max_length=16, default="pending")
    source_signature = models.CharField(max_length=128)
    source_versions = models.JSONField(default=list)
    assignment_snapshot = models.JSONField(default=list)
    submitted_by_user_id = models.CharField(max_length=64)
    reviewer_user_id = models.CharField(max_length=64, blank=True, default="")
    reviewed_at = models.DateTimeField(null=True)
    reason = models.TextField(blank=True, default="")
    invalidation_reason = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "intake_reviews"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["task", "round_no"], name="intake_round_unique"
            )
        ]


class TaskAssignment(LedgerRecord):
    task = ref("ProcurementTask", related_name="assignments")
    task_product = ref("TaskProduct")
    purchaser_user_id = models.CharField(max_length=64)
    purchaser_name = models.CharField(max_length=100)
    # Set once before a receipt override; keeps the approved task/BOM hash stable.
    signature_purchaser_user_id = models.CharField(max_length=64, null=True, default=None)
    received_at = models.DateTimeField(null=True)
    received_by_user_id = models.CharField(max_length=64, blank=True, default="")
    confirmed_delivery_date = models.DateField(null=True)
    received_note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "task_assignments"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["task_product"], name="task_assignment_unique"
            )
        ]


class SourceChangeRequest(LedgerRecord):
    task = ref("ProcurementTask", related_name="source_changes")
    source_signature = models.CharField(max_length=128)
    reason = models.TextField()
    origin = models.CharField(max_length=16, default="procurement")
    status = models.CharField(max_length=16, default="pending")
    response_note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "source_change_requests"


class TaskNodeOperation(LedgerRecord):
    """可审计的节点操作行；业务事实仍由各领域模型提供。"""

    task = ref("ProcurementTask", related_name="node_operations")
    node_id = models.CharField(max_length=32)
    operation_key = models.CharField(max_length=64)
    operation_label = models.CharField(max_length=255)
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    owner_name = models.CharField(max_length=255, blank=True, default="")
    result_object = models.JSONField(null=True, blank=True)
    status = models.CharField(max_length=24, default="pending")
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "task_node_operations"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["ledger", "task", "node_id", "operation_key"],
                name="task_node_operation_unique",
            ),
        ]
        indexes = [
            models.Index(fields=["ledger", "task", "node_id"], name="task_node_operation_node"),
        ]


class TaskNodeRecord(LedgerRecord):
    """节点备注、办理结果和附件的持久化记录。"""

    task = ref("ProcurementTask", related_name="node_records")
    node_id = models.CharField(max_length=32)
    kind = models.CharField(max_length=32, default="note")
    note = models.TextField(blank=True, default="")
    result_object = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "task_node_records"
        indexes = [
            models.Index(fields=["ledger", "task", "node_id", "created_at"], name="task_node_record_node"),
        ]


class TaskArchive(LedgerRecord):
    """采购任务归档结论；附件通过 AttachmentLink 关联。"""

    task = ref("ProcurementTask", related_name="archive_record")
    checklist = models.JSONField(default=list)
    conclusion = models.TextField(blank=True, default="")
    archived_by_user_id = models.CharField(max_length=64, blank=True, default="")
    archived_at = models.DateTimeField(null=True)
    status = models.CharField(max_length=24, default="pending")

    class Meta(LedgerRecord.Meta):
        db_table = "task_archives"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["ledger", "task"], name="task_archive_unique"
            ),
        ]
        indexes = [
            models.Index(fields=["ledger", "status"], name="task_archive_status"),
        ]


class TaskFlowState(LedgerRecord):
    task = ref("ProcurementTask", related_name="flow_state")
    expense_confirmed_at = models.DateTimeField(null=True)
    expense_confirmed_by_user_id = models.CharField(max_length=64, blank=True, default="")
    no_external_purchase = models.BooleanField(default=False)
    no_external_confirmed_by_user_id = models.CharField(max_length=64, blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "task_flow_states"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["task"], name="task_flow_state_unique")]


class TaskTechnicalState(LedgerRecord):
    task_product = ref("TaskProduct", related_name="technical_states")
    split_key = models.CharField(max_length=128, blank=True, default="")
    drawing = models.BooleanField(default=False)
    bom = models.BooleanField(default=False)

    class Meta(LedgerRecord.Meta):
        db_table = "task_technical_states"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["task_product", "split_key"], name="task_technical_target_unique")]


class TaskPreparationRegistration(LedgerRecord):
    """办理登记与执行单关联；仓库实物数量及生产完工仍由对应领域提供。"""
    task = ref("ProcurementTask", related_name="preparation_registrations")
    task_product = ref("TaskProduct", related_name="preparation_registrations")
    split_key = models.CharField(max_length=128, blank=True, default="")
    action = models.CharField(max_length=24)
    quantity = qty()
    reserve_quantity = qty(0)
    registered_date = models.DateField()
    handler_user_id = models.CharField(max_length=64)
    note = models.TextField(blank=True, default="")
    details = models.JSONField(default=dict)
    execution_refs = models.JSONField(default=list)
    node_record = ref("TaskNodeRecord", null=True)

    class Meta(LedgerRecord.Meta):
        db_table = "task_preparation_registrations"
        constraints = LedgerRecord.Meta.constraints + [
            models.CheckConstraint(condition=Q(quantity__gt=0, reserve_quantity__gte=0), name="task_preparation_qty_positive"),
            models.CheckConstraint(condition=Q(action__in=["stock", "finished", "parts", "production"]), name="task_preparation_action_valid"),
        ]


class TaskFlowCommand(LedgerRecord):
    task = ref("ProcurementTask")
    operation_id = models.UUIDField()
    signature = models.CharField(max_length=128)
    result = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "task_flow_commands"
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=["task", "operation_id"], name="task_flow_command_unique")]
