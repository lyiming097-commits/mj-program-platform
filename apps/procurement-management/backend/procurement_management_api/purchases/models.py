from django.db import models
from django.db.models import Q, F
from ..shared.models import LedgerRecord, ItemFields, quantity as qty, stock_quantity, amount, ref, price


class PurchaseOrder(LedgerRecord):
    number = models.CharField(max_length=100)
    contract_number = models.CharField(max_length=100, blank=True, default="")
    document_origin = models.CharField(max_length=24, default="legacy")
    kind = models.CharField(max_length=16, default="purchase")
    purpose = models.CharField(max_length=16, default="task")
    status = models.CharField(max_length=16, default="draft")
    supplier_profile = ref("SupplierLedgerProfile", null=True)
    buyer_user_id = models.CharField(max_length=64, blank=True, default="")
    approver_user_id = models.CharField(max_length=64, blank=True, default="")
    required_date = models.DateField(null=True)
    target_date_snapshot = models.JSONField(default=dict)
    header = models.JSONField(default=dict)
    note = models.TextField(blank=True, default="")
    generated_contract = ref("PurchaseContractVersion", null=True, related_name="+")
    ordered_contract = ref("PurchaseContractVersion", null=True, related_name="+")
    ordered_at = models.DateTimeField(null=True)
    contract_source = models.CharField(max_length=24, default="generated")
    supplier_contract_number = models.CharField(max_length=100, blank=True, default="")
    supplier_contract_original = ref("Attachment", null=True, related_name="supplier_contract_orders")
    supplier_contract_snapshot = models.JSONField(default=dict)
    material_purchasing_snapshot = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "purchase_orders"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(fields=["ledger", "contract_number"], condition=~Q(contract_number=""), name="purchase_contract_number_unique"),
            models.UniqueConstraint(
                fields=["ledger", "number"], name="purchase_number_unique"
            ),
            models.CheckConstraint(condition=Q(contract_source="generated", supplier_contract_original__isnull=True)
                | Q(contract_source="supplier_upload", supplier_contract_original__isnull=False), name="purchase_contract_source_valid"),
        ]


class PurchaseOrderLine(LedgerRecord, ItemFields):
    order = ref("PurchaseOrder", related_name="lines")
    line_no = models.PositiveIntegerField()
    disposition = ref("MaterialDisposition", null=True, related_name="purchase_lines")
    unit_price = price(0)
    line_amount = amount(0)
    extra_stock_quantity = stock_quantity(0)
    required_date = models.DateField(null=True)
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "purchase_order_lines"
        constraints = (
            LedgerRecord.Meta.constraints
            + ItemFields.Meta.constraints
            + [
                models.UniqueConstraint(
                    fields=["order", "line_no"], name="purchase_line_unique"
                ),
                models.UniqueConstraint(
                    fields=["ledger", "order", "id"], name="purchase_line_parent"
                ),
                models.CheckConstraint(
                    condition=Q(
                        unit_price__gte=0,
                        line_amount__gte=0,
                        extra_stock_quantity__gte=0,
                    )
                    & Q(extra_stock_quantity__lte=F("quantity")),
                    name="purchase_line_amounts_valid",
                ),
            ]
        )


class PurchaseAllocation(LedgerRecord):
    order = ref("PurchaseOrder", related_name="allocations")
    order_line = ref("PurchaseOrderLine", related_name="allocations")
    task = ref("ProcurementTask", related_name="purchase_allocations")
    task_product = ref("TaskProduct")
    disposition = ref("MaterialDisposition", null=True)
    pre_purchase = ref("PrePurchase", null=True, related_name="allocations")
    source_required_date = models.DateField(null=True)
    source_registered_at = models.DateTimeField(null=True)
    quantity = stock_quantity()
    allocation_kind = models.CharField(max_length=16, default="task")

    class Meta(LedgerRecord.Meta):
        db_table = "purchase_allocations"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["order_line", "task_product", "allocation_kind"],
                condition=Q(pre_purchase__isnull=True),
                name="purchase_allocation_legacy_unique",
            ),
            models.UniqueConstraint(fields=["order_line", "pre_purchase", "allocation_kind"], condition=Q(pre_purchase__isnull=False), name="purchase_allocation_source_unique"),
            models.CheckConstraint(
                condition=Q(
                    quantity__gt=0, allocation_kind__in=["task", "extra_stock"]
                ),
                name="purchase_allocation_valid",
            ),
        ]


class PurchaseContractVersion(LedgerRecord):
    order = ref("PurchaseOrder", related_name="contract_versions")
    version_no = models.PositiveIntegerField()
    content_signature = models.CharField(max_length=128)
    header_snapshot = models.JSONField()
    lines_snapshot = models.JSONField()
    total_amount = amount()
    source = models.CharField(max_length=24, default="generated")
    original_attachment = ref("Attachment", null=True, related_name="purchase_contract_versions")

    class Meta(LedgerRecord.Meta):
        db_table = "purchase_contract_versions"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["order", "version_no"], name="contract_version_unique"
            ),
            models.UniqueConstraint(
                fields=["ledger", "order", "id"], name="contract_version_parent"
            ),
            models.CheckConstraint(
                condition=Q(total_amount__gte=0), name="contract_total_nonnegative"
            ),
            models.CheckConstraint(condition=Q(source="generated", original_attachment__isnull=True)
                | Q(source="supplier_upload", original_attachment__isnull=False), name="contract_original_valid"),
        ]


class PurchaseReview(LedgerRecord):
    order = ref("PurchaseOrder", related_name="reviews")
    contract = ref("PurchaseContractVersion")
    round_no = models.PositiveIntegerField()
    status = models.CharField(max_length=16, default="pending")
    submitted_by_user_id = models.CharField(max_length=64)
    approver_user_id = models.CharField(max_length=64)
    reviewed_at = models.DateTimeField(null=True)
    reviewed_by_user_id = models.CharField(max_length=64, blank=True, default="")
    reason = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "purchase_reviews"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["order", "round_no"], name="purchase_review_round_unique"
            ),
        ]


class ArrivalFollowup(LedgerRecord):
    order = ref("PurchaseOrder", related_name="followups")
    order_line = ref("PurchaseOrderLine", related_name="followups")
    expected_arrival_date = models.DateField(null=True)
    next_followup_date = models.DateField(null=True)
    delay_reason = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "arrival_followups"
        indexes = [models.Index(fields=["order_line","-created_at","-id"],name="arrival_latest_line")]


class ReturnRequest(LedgerRecord):
    number = models.CharField(max_length=100)
    order = ref("PurchaseOrder", related_name="returns")
    order_line = ref("PurchaseOrderLine", related_name="returns")
    warehouse_feedback = ref("WarehouseFeedback")
    quantity = models.DecimalField(max_digits=22, decimal_places=6)
    warehouse_return_line_id = models.CharField(max_length=128, null=True, blank=True, unique=True)
    warehouse_return_snapshot = models.JSONField(default=dict)
    reason = models.CharField(max_length=255)
    issue_description = models.TextField(blank=True, default="")
    source_snapshot = models.JSONField()
    status = models.CharField(max_length=16, default="requested")
    transport = models.CharField(max_length=32, blank=True, default="")
    carrier = models.CharField(max_length=160, blank=True, default="")
    tracking_number = models.CharField(max_length=160, blank=True, default="")
    handover_contact = models.CharField(max_length=100, blank=True, default="")
    handover_phone = models.CharField(max_length=100, blank=True, default="")
    return_address = models.TextField(blank=True, default="")
    freight_amount = amount(null=True)
    freight_bearer = models.CharField(max_length=64, blank=True, default="")
    logistics_note = models.TextField(blank=True, default="")
    shipped_at = models.DateTimeField(null=True)
    cancel_reason = models.TextField(blank=True, default="")
    cancelled_at = models.DateTimeField(null=True)

    class Meta(LedgerRecord.Meta):
        db_table = "return_requests"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["ledger", "number"], name="return_number_unique"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="return_quantity_positive"
            ),
            models.CheckConstraint(
                condition=Q(freight_amount__isnull=True) | Q(freight_amount__gte=0),
                name="return_freight_nonnegative",
            ),
        ]


class ReturnResolution(LedgerRecord):
    return_request = ref(
        "ReturnRequest", related_name="resolutions", db_column="return_id"
    )
    method = models.CharField(max_length=32)
    expected_refund_amount = amount(null=True)
    note = models.TextField()
    closed = models.BooleanField(default=False)
    warehouse_feedback = ref("WarehouseFeedback", null=True)

    class Meta(LedgerRecord.Meta):
        db_table = "return_resolutions"
        indexes = [models.Index(fields=["return_request","-created_at","-id"],name="return_latest_resolution")]
        constraints = LedgerRecord.Meta.constraints + [
            models.CheckConstraint(
                condition=Q(
                    method__in=[
                        "refund",
                        "resend",
                        "exchange",
                        "repair",
                        "discount_accept",
                    ]
                ),
                name="return_method_valid",
            ),
            models.CheckConstraint(
                condition=Q(expected_refund_amount__isnull=True)
                | Q(expected_refund_amount__gte=0),
                name="return_refund_nonnegative",
            ),
        ]


class SupplierContractCommand(LedgerRecord):
    """Historical upload idempotency and audit records; new uploads are retired."""
    operation_id = models.UUIDField(unique=True)
    order = ref("PurchaseOrder", related_name="supplier_contract_commands")
    content_signature = models.CharField(max_length=128)
    result = models.JSONField()

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_contract_commands"
