from django.db import models
from django.db.models import Q
from ..shared.models import LedgerRecord, ItemFields, ref, quantity as qty, amount, price


class DemandDocument(LedgerRecord):
    execution_mode = models.CharField(max_length=32, default="product_flow", choices=[("product_flow", "product_flow"), ("direct_purchase", "direct_purchase"), ("mixed", "mixed")])
    number = models.CharField(max_length=100)
    kind = models.CharField(max_length=16)
    title = models.CharField(max_length=255)
    status = models.CharField(max_length=16, default="submitted")
    source_app = models.CharField(max_length=100, blank=True, default="")
    external_document_id = models.CharField(max_length=160, null=True)
    external_revision = models.PositiveBigIntegerField(null=True)
    source_snapshot = models.JSONField(default=dict)
    document_date = models.DateField()
    department_id = models.CharField(max_length=64, blank=True, default="")
    department_name = models.CharField(max_length=100, blank=True, default="")
    requester_user_id = models.CharField(max_length=64)
    requester_name = models.CharField(max_length=100, blank=True, default="")
    sales_user_id = models.CharField(max_length=64, blank=True, default="")
    business_user_id = models.CharField(max_length=64, blank=True, default="")
    handler_user_id = models.CharField(max_length=64, blank=True, default="")
    customer_name = models.CharField(max_length=255, blank=True, default="")
    contract_number = models.CharField(max_length=100, blank=True, default="")
    project_name = models.CharField(max_length=255, blank=True, default="")
    packaging_method = models.CharField(max_length=255, blank=True, default="")
    order_type = models.CharField(max_length=100, blank=True, default="")
    warranty_period = models.CharField(max_length=100, blank=True, default="")
    demand_type = models.CharField(max_length=100, blank=True, default="")
    material_type = models.CharField(max_length=100, blank=True, default="")
    intended_supplier = models.CharField(max_length=255, blank=True, default="")
    requested_buyer_user_id = models.CharField(max_length=64, blank=True, default="")
    detail_mode = models.CharField(max_length=16, default="table")
    detail_template_key = models.CharField(
        max_length=64, blank=True, default="standard"
    )
    detail_remark = models.TextField(blank=True, default="")
    detail_template_snapshot = models.JSONField(default=dict)
    requested_due_date = models.DateField()
    note = models.TextField(blank=True, default="")
    change_note = models.TextField(blank=True, default="")
    stock_origin = models.CharField(max_length=32, blank=True, default="")
    duplicate_stock_confirmed = models.BooleanField(default=False)
    related_task = ref("ProcurementTask", null=True, related_name="extra_demands")

    class Meta(LedgerRecord.Meta):
        db_table = "demand_documents"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["ledger", "number"], name="demand_number_unique"
            ),
            models.UniqueConstraint(
                fields=["ledger", "source_app", "external_document_id"],
                name="demand_external_unique",
            ),
            models.CheckConstraint(
                condition=Q(detail_mode__in=["table", "remark"]),
                name="demand_detail_mode",
            ),
            models.CheckConstraint(
                condition=Q(kind__in=["sales", "internal", "stock", "purchase"]),
                name="demand_kind_valid",
            ),
        ]


class DemandSubmission(models.Model):
    id = models.UUIDField(primary_key=True)
    signature = models.CharField(max_length=64)
    document = models.OneToOneField(DemandDocument, on_delete=models.PROTECT, related_name="submission")

    class Meta:
        db_table = "demand_submissions"


class DemandLine(LedgerRecord, ItemFields):
    entry_source = models.CharField(max_length=16, default="catalog", choices=[("catalog", "catalog"), ("manual", "manual")])
    execution_mode = models.CharField(max_length=32, default="product_flow", choices=[("product_flow", "product_flow"), ("direct_purchase", "direct_purchase")])
    is_custom = models.BooleanField(default=False)
    custom_requirements = models.JSONField(default=dict)
    document = ref("DemandDocument", related_name="lines")
    line_no = models.PositiveIntegerField()
    unit_price = price(null=True)
    line_amount = amount(null=True)
    requested_due_date = models.DateField(null=True)
    preferred_supplier = ref("Supplier", null=True)
    supply = models.CharField(max_length=16, default="buy")
    item_category = models.CharField(max_length=32, default="finished")
    material_attribute = models.CharField(max_length=100, blank=True, default="")
    sales_type = models.CharField(max_length=100, blank=True, default="")
    shipping_method = models.CharField(max_length=100, blank=True, default="")
    label_content = models.TextField(blank=True, default="")
    customization_content = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "demand_lines"
        constraints = (
            LedgerRecord.Meta.constraints
            + ItemFields.Meta.constraints
            + [
                models.UniqueConstraint(
                    fields=["ledger", "document", "line_no"], name="demand_line_unique"
                ),
                models.UniqueConstraint(
                    fields=["ledger", "document", "id"], name="demand_line_parent"
                ),
                models.CheckConstraint(
                    condition=Q(unit_price__isnull=True) | Q(unit_price__gte=0),
                    name="demand_price_nonnegative",
                ),
            ]
        )
