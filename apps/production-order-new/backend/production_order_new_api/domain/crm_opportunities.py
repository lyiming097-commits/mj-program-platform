from django.db import models

from .orders import OrderProduct, ProductionOrder


class CrmOpportunityControl(models.Model):
    """Local production-order side control for a CRM opportunity.

    CRM remains the source of project/product truth.  This table only stores
    the production-order lock state and the latest display snapshot.
    """

    LOCK_OPEN = "open"
    LOCKED = "locked"
    LOCK_STATUS_CHOICES = [
        (LOCK_OPEN, "可下单"),
        (LOCKED, "已锁单"),
    ]

    opportunity_id = models.CharField(max_length=128, unique=True)
    opportunity_name = models.CharField(max_length=255, blank=True, default="")
    customer_name = models.CharField(max_length=255, blank=True, default="")
    lock_status = models.CharField(max_length=16, choices=LOCK_STATUS_CHOICES, default=LOCK_OPEN)
    locked_at = models.DateTimeField(null=True, blank=True)
    locked_by_id = models.CharField(max_length=128, blank=True, default="")
    locked_by = models.CharField(max_length=128, blank=True, default="")
    lock_note = models.TextField(blank=True, default="")
    unlocked_at = models.DateTimeField(null=True, blank=True)
    unlocked_by_id = models.CharField(max_length=128, blank=True, default="")
    unlocked_by = models.CharField(max_length=128, blank=True, default="")
    unlock_note = models.TextField(blank=True, default="")
    snapshot = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "production_crm_opportunity_controls"
        ordering = ["opportunity_id"]
        indexes = [
            models.Index(fields=["lock_status", "updated_at"], name="idx_crm_opp_lock_status"),
        ]


class CrmOpportunityOrderAllocation(models.Model):
    """One CRM product allocation made by one production order product."""

    control = models.ForeignKey(
        CrmOpportunityControl,
        related_name="allocations",
        on_delete=models.CASCADE,
    )
    opportunity_id = models.CharField(max_length=128)
    crm_product_item_id = models.CharField(max_length=128)
    order = models.ForeignKey(
        ProductionOrder,
        related_name="crm_order_allocations",
        on_delete=models.CASCADE,
    )
    product = models.OneToOneField(
        OrderProduct,
        related_name="crm_order_allocation",
        on_delete=models.CASCADE,
    )
    quantity = models.DecimalField(max_digits=14, decimal_places=3)
    product_snapshot = models.JSONField(default=dict, blank=True)
    created_by_id = models.CharField(max_length=128, blank=True, default="")
    created_by = models.CharField(max_length=128, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "production_crm_opportunity_order_allocations"
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["order", "crm_product_item_id"],
                name="uniq_crm_order_product_allocation",
            ),
        ]
        indexes = [
            models.Index(fields=["opportunity_id", "crm_product_item_id"], name="idx_crm_opp_product_alloc"),
            models.Index(fields=["order"], name="idx_crm_alloc_order"),
        ]
