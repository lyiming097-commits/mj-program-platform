import uuid

from django.core.validators import MinValueValidator
from django.db import models

from .orders import OrderProduct, ProductionOrder


class Shipment(models.Model):
    STATUS_CHOICES = [
        ("draft", "待发货"),
        ("in_transit", "运输中"),
        ("signed", "已签收"),
        ("closed", "已关闭"),
        ("returned", "已退回"),
        ("void", "已作废"),
    ]
    KIND_CHOICES = [("order", "订单发货"), ("non_order", "非订单发货")]

    shipment_no = models.CharField(max_length=64, primary_key=True)
    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default="order")
    order = models.ForeignKey(ProductionOrder, null=True, blank=True, related_name="shipments", on_delete=models.SET_NULL)
    customer = models.CharField(max_length=255)
    crm_customer_id = models.CharField(max_length=128, blank=True, default="")
    crm_customer_snapshot = models.JSONField(default=dict, blank=True)
    owner_id = models.CharField(max_length=64, blank=True, default="")
    owner = models.CharField(max_length=128, blank=True, default="")
    contact = models.CharField(max_length=128, blank=True, default="")
    phone = models.CharField(max_length=64, blank=True, default="")
    shipping_address = models.CharField(max_length=500)
    # Date-only registration/sign-off fields mirror the non-order shipping
    # workflow.  Keep them separate from the event timestamps so a user can
    # correct the business date without rewriting the audit clock.
    register_date = models.DateField(null=True, blank=True)
    attribution_order_no = models.CharField(max_length=64, blank=True, default="")
    attribution_order_name = models.CharField(max_length=255, blank=True, default="")
    logistics_mode = models.CharField(max_length=64, default="物流发货")
    carrier = models.CharField(max_length=128, blank=True, default="")
    tracking_no = models.CharField(max_length=128, blank=True, default="")
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="draft")
    fee_owner = models.CharField(max_length=32, default="客户承担")
    freight_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    unload_requirement = models.CharField(max_length=128, blank=True, default="无需卸货")
    upstairs_requirement = models.CharField(max_length=128, blank=True, default="无需上楼")
    installation_requirement = models.CharField(max_length=128, blank=True, default="无需安装")
    shipped_at = models.DateTimeField(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    received_by = models.CharField(max_length=128, blank=True, default="")
    signed_at = models.DateField(null=True, blank=True)
    signer = models.CharField(max_length=128, blank=True, default="")
    sign_record = models.TextField(blank=True, default="")
    closed_at = models.DateTimeField(null=True, blank=True)
    arrival_package_status = models.CharField(max_length=80, blank=True, default="")
    arrival_note = models.TextField(blank=True, default="")
    note = models.TextField(blank=True, default="")
    attachments = models.JSONField(default=list, blank=True)
    receipt_files = models.JSONField(default=list, blank=True)
    created_by_id = models.CharField(max_length=64, blank=True, default="")
    created_by = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_shipments"
        ordering = ["-created_at", "shipment_no"]
        indexes = [
            models.Index(fields=["status", "shipped_at"], name="idx_shipment_status_date"),
            models.Index(fields=["customer"], name="idx_shipment_customer"),
            models.Index(fields=["crm_customer_id"], name="idx_shipment_crm_customer"),
            models.Index(fields=["tracking_no"], name="idx_shipment_tracking"),
        ]


class ShipmentItem(models.Model):
    shipment = models.ForeignKey(Shipment, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(OrderProduct, null=True, blank=True, related_name="shipment_items", on_delete=models.SET_NULL)
    product_name = models.CharField(max_length=255)
    content_mode = models.CharField(max_length=80, blank=True, default="")
    content_source = models.CharField(max_length=128, blank=True, default="")
    content_code = models.CharField(max_length=128, blank=True, default="")
    specification = models.CharField(max_length=500, blank=True, default="")
    quantity = models.DecimalField(max_digits=14, decimal_places=3, validators=[MinValueValidator(0.001)])
    unit = models.CharField(max_length=24, default="件")
    delivered_quantity = models.DecimalField(max_digits=14, decimal_places=3, default=0)
    package_status = models.CharField(max_length=80, blank=True, default="")
    arrival_note = models.CharField(max_length=500, blank=True, default="")
    note = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        db_table = "production_shipment_items"
        ordering = ["shipment_id", "id"]


class ShipmentRevision(models.Model):
    shipment = models.ForeignKey(Shipment, related_name="revisions", on_delete=models.CASCADE)
    actor_id = models.CharField(max_length=64, blank=True, default="")
    actor_name = models.CharField(max_length=128, blank=True, default="")
    before_state = models.JSONField(default=dict, blank=True)
    after_state = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_shipment_revisions"
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["shipment", "created_at"], name="idx_ship_revision")]


class ShipmentAttachment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    shipment = models.ForeignKey(
        Shipment,
        related_name="stored_attachments",
        on_delete=models.CASCADE,
    )
    name = models.CharField(max_length=255)
    stored_name = models.CharField(max_length=255, unique=True)
    content_type = models.CharField(max_length=128, blank=True, default="")
    size = models.PositiveBigIntegerField()
    sha256 = models.CharField(max_length=64)
    uploaded_by_id = models.CharField(max_length=64, blank=True, default="")
    uploaded_by = models.CharField(max_length=128, blank=True, default="")
    uploaded_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    deleted_by = models.CharField(max_length=128, blank=True, default="")

    class Meta:
        db_table = "production_shipment_attachments"
        ordering = ["uploaded_at", "id"]
        indexes = [
            models.Index(fields=["shipment", "deleted_at"], name="idx_ship_attach_owner"),
        ]
