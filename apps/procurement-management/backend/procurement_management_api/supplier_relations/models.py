from django.db import models
from django.db.models import Q

from ..shared.models import LedgerRecord, Record, amount, quantity, stock_quantity, ref


class SupplierSettlementDefault(LedgerRecord):
    ledger = ref("Ledger", null=True)
    supplier = ref("Supplier", related_name="settlement_defaults")
    settlement_method = models.CharField(max_length=100, blank=True, default="")
    settlement_terms = models.CharField(max_length=255, blank=True, default="")
    payment_method = models.CharField(max_length=100, blank=True, default="")
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_settlement_defaults"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["supplier"], name="supplier_settlement_shared_unique"
            )
        ]


class SupplierAgreement(LedgerRecord):
    ledger = ref("Ledger", null=True)
    AGREEMENT_TYPES = [
        ("rebate", "返利"),
        ("discount", "折扣"),
        ("gift", "赠品"),
        ("other", "其他"),
    ]
    METRICS = [("amount", "金额"), ("quantity", "数量")]
    STATUSES = [
        ("active", "进行中"),
        ("requested", "已申请跟进"),
        ("fulfilled", "已达标"),
        ("closed", "已关闭"),
    ]

    supplier = ref("Supplier", related_name="agreements")
    agreement_type = models.CharField(max_length=32, choices=AGREEMENT_TYPES)
    metric = models.CharField(max_length=16, choices=METRICS)
    threshold_amount = amount(null=True)
    threshold_quantity = quantity(null=True)
    item_name = models.CharField(max_length=255, blank=True, default="")
    item_code = models.CharField(max_length=128, blank=True, default="")
    model = models.CharField(max_length=500, blank=True, default="")
    unit = models.CharField(max_length=32, blank=True, default="")
    return_amount = amount(null=True)
    fulfillment_method = models.CharField(max_length=100, blank=True, default="")
    effective_from = models.DateField()
    effective_to = models.DateField(null=True)
    owner_user_id = models.CharField(max_length=64, blank=True, default="")
    basis = models.TextField(blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUSES, default="active")
    requested_at = models.DateTimeField(null=True)
    requested_by_user_id = models.CharField(max_length=64, blank=True, default="")
    closed_at = models.DateTimeField(null=True)
    closed_by_user_id = models.CharField(max_length=64, blank=True, default="")
    close_reason = models.TextField(blank=True, default="")

    # Empty category preserves legacy agreement calculation and clients.
    return_category = models.CharField(max_length=32, blank=True, default="", db_index=True)
    contact_name = models.CharField(max_length=100, blank=True, default="")
    contact_phone = models.CharField(max_length=100, blank=True, default="")
    mould_fee = amount(null=True)
    contract_date = models.DateField(null=True)
    quantity_limit = stock_quantity(null=True)
    condition_text = models.CharField(max_length=500, blank=True, default="")
    opening_quantity = stock_quantity(default=0)
    opening_basis = models.TextField(blank=True, default="")
    manually_achieved = models.BooleanField(default=False)
    achievement_note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_agreements"
        constraints = LedgerRecord.Meta.constraints + [
            models.CheckConstraint(
                condition=~Q(return_category="") | Q(threshold_amount__isnull=False) | Q(threshold_quantity__isnull=False),
                name="supplier_agreement_threshold_present",
            ),
            models.CheckConstraint(
                condition=Q(effective_to__gte=models.F("effective_from")),
                name="supplier_agreement_date_range_valid",
            ),
            models.CheckConstraint(
                condition=Q(threshold_amount__isnull=True) | Q(threshold_amount__gte=0),
                name="supplier_agreement_amount_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(threshold_quantity__isnull=True) | Q(threshold_quantity__gte=0),
                name="supplier_agreement_quantity_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(return_amount__isnull=True) | Q(return_amount__gte=0),
                name="supplier_agreement_return_nonnegative",
            ),
            models.CheckConstraint(condition=Q(return_category="") | (Q(quantity_limit__isnull=False, quantity_limit__gt=0) | ~Q(condition_text="")), name="return_condition_present"),
            models.CheckConstraint(condition=~Q(return_category="") | Q(effective_to__isnull=False), name="legacy_agreement_end_present"),
            models.CheckConstraint(condition=Q(return_category__in=["", "mould", "sample", "rebate", "other"]), name="return_category_valid"),
            models.CheckConstraint(condition=Q(quantity_limit__isnull=True) | Q(quantity_limit__gt=0), name="return_quantity_limit_positive"),
            models.CheckConstraint(condition=Q(opening_quantity__gte=0), name="return_opening_nonnegative"),
            models.CheckConstraint(condition=Q(mould_fee__isnull=True) | Q(mould_fee__gte=0), name="return_mould_nonnegative"),
        ]


class AgreementReceipt(LedgerRecord):
    ledger = ref("Ledger", null=True)
    agreement = ref("SupplierAgreement", related_name="receipts")
    receipt_type = models.CharField(max_length=32, blank=True, default="")
    source_id = models.CharField(max_length=128, blank=True, default="")
    receipt_date = models.DateField()
    amount = amount(default=0)
    quantity = quantity(default=0)
    note = models.TextField(blank=True, default="")

    class Meta(LedgerRecord.Meta):
        db_table = "agreement_receipts"
        constraints = LedgerRecord.Meta.constraints + [
            models.CheckConstraint(
                condition=Q(amount__gte=0) & Q(quantity__gte=0),
                name="agreement_receipt_values_nonnegative",
            )
        ]


class SupplierRelationCommand(LedgerRecord):
    ledger = ref("Ledger", null=True)
    operation_id = models.UUIDField()
    signature = models.CharField(max_length=128)
    result = models.JSONField(default=dict)

    class Meta(LedgerRecord.Meta):
        db_table = "supplier_relation_commands"
        constraints = LedgerRecord.Meta.constraints + [
            models.UniqueConstraint(
                fields=["operation_id"], name="supplier_relation_shared_operation_unique"
            )
        ]


class ReturnControlMaterial(Record):
    agreement = ref("SupplierAgreement", related_name="return_materials")
    item = ref("Item")
    unit = models.CharField(max_length=32)

    class Meta(Record.Meta):
        db_table = "supplier_return_materials"
        constraints = [models.UniqueConstraint(fields=["agreement", "item"], name="return_material_unique")]


class ReturnControlFollowup(Record):
    agreement = ref("SupplierAgreement", related_name="return_followups")
    kind = models.CharField(max_length=32)  # note, eligibility, partial, completed, close, edit
    amount = amount(default=0)
    occurred_on = models.DateField()
    note = models.TextField()

    class Meta(Record.Meta):
        db_table = "supplier_return_followups"
        constraints = [models.CheckConstraint(condition=Q(amount__gte=0), name="return_followup_amount_valid"),
            models.CheckConstraint(condition=Q(kind__in=["note", "eligibility", "partial", "completed", "close", "edit"]), name="return_followup_kind_valid")]
