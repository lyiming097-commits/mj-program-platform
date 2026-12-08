import uuid

from django.db import models

from .sales_records import SalesRecordAuditFields


class ContractRegister(SalesRecordAuditFields):
    """Independent contract ledger with verified CRM opportunity references."""

    TYPE_CHOICES = [("sales", "销售合同"), ("purchase", "采购合同"), ("service", "服务合同"), ("other", "其他合同")]
    STATUS_CHOICES = [("draft", "草稿"), ("pending", "待签署"), ("signed", "已签署"), ("executing", "履行中"), ("completed", "已完成"), ("void", "已作废")]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    contract_no = models.CharField(max_length=128, unique=True)
    name = models.CharField(max_length=255)
    contract_type = models.CharField(max_length=16, choices=TYPE_CHOICES, default="sales")
    order_effect = models.CharField(max_length=16, default="base", choices=[("base", "主合同"), ("adjustment", "金额变更协议"), ("reference", "其他补充协议")])
    adjustment_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft")
    party_a = models.CharField(max_length=255)
    party_b = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    signing_date = models.DateField(null=True, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    delivery_date = models.DateField(null=True, blank=True)
    contact_name = models.CharField(max_length=128, blank=True)
    contact_phone = models.CharField(max_length=64, blank=True)
    payment_terms = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    owner_user_id = models.CharField(max_length=64)
    owner_name = models.CharField(max_length=128)
    crm_opportunity_id = models.CharField(max_length=128, blank=True, default="", db_index=True)
    crm_opportunity_snapshot = models.JSONField(default=dict, blank=True)
    order = models.ForeignKey("SalesOrderRecord", null=True, blank=True, on_delete=models.PROTECT, related_name="registered_contracts")
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "production_contract_register"
        ordering = ["-updated_at", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(amount__gte=0), name="chk_contract_register_amount")]
        indexes = [models.Index(fields=["owner_user_id", "deleted_at"], name="idx_contract_register_owner")]


class ContractRegisterAttachment(SalesRecordAuditFields):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    contract = models.ForeignKey(ContractRegister, on_delete=models.PROTECT, related_name="attachments")
    name = models.CharField(max_length=255)
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    storage_key = models.CharField(max_length=255)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "production_contract_register_attachment"
        ordering = ["created_at", "id"]
