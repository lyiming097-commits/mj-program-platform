from django.db import models
from django.db.models import Q, F
from ..shared.models import Record, LedgerRecord, ItemFields, ref, stock_quantity as qty

class ProductionSource(LedgerRecord):
    execution_mode = models.CharField(max_length=32, default="product_flow", choices=[("product_flow", "product_flow"), ("direct_purchase", "direct_purchase"), ("mixed", "mixed")])
    number = models.CharField(max_length=100)
    title = models.CharField(max_length=255)
    status = models.CharField(max_length=32, default="running")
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
        db_table = "production_sources"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["ledger", "number"], name="task_number_unique"
            )
        ]

class SourceProduct(LedgerRecord, ItemFields):
    source_signature = models.CharField(max_length=128)
    source_product_id = models.PositiveBigIntegerField(null=True)
    source_product_snapshot = models.JSONField(default=dict)
    execution_mode = models.CharField(max_length=32, default="product_flow", choices=[("product_flow", "product_flow"), ("direct_purchase", "direct_purchase")])
    task = ref("ProductionSource", related_name="products")
    line_no = models.PositiveIntegerField()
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


class SourceDocument(LedgerRecord):
    customer_name = models.CharField(max_length=255, blank=True, default='')
    contract_number = models.CharField(max_length=100, blank=True, default='')
    sales_user_id = models.CharField(max_length=64, blank=True, default='')
    source_snapshot = models.JSONField(default=dict)
    class Meta(LedgerRecord.Meta):
        db_table = 'production_source_documents'


class SourceLink(LedgerRecord):
    task = ref('ProductionSource', related_name='sources')
    document = ref('SourceDocument', related_name='source_links')
    class Meta(LedgerRecord.Meta):
        db_table = 'production_source_links'
        constraints = LedgerRecord.Meta.constraints + [models.UniqueConstraint(fields=['task', 'document'], name='source_document_unique')]
