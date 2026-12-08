from django.db import models
from django.db.models.functions import Lower


class CrmBorrowingOrder(models.Model):
    id = models.CharField(max_length=64, primary_key=True)
    owner_user_id = models.CharField(max_length=64, db_index=True)
    token = models.CharField(max_length=160)
    no = models.CharField(max_length=120)
    title = models.CharField(max_length=240)
    customer = models.CharField(max_length=240)
    order_amount = models.DecimalField(max_digits=12, decimal_places=2)
    a1_amount = models.DecimalField(max_digits=12, decimal_places=2)
    paid_amount = models.DecimalField(max_digits=12, decimal_places=2)
    initial_due_date = models.DateField()
    due_date = models.DateField()
    status = models.CharField(max_length=16, default="open")
    revision = models.PositiveIntegerField(default=1)
    events = models.JSONField(default=list, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "crm_workbench_borrowing_orders"
        ordering = ["due_date", "no", "id"]
        constraints = [
            models.UniqueConstraint(fields=["owner_user_id", "token"], name="uq_crm_borrow_owner_token"),
            models.UniqueConstraint(Lower("no"), "owner_user_id", name="uq_crm_borrow_owner_number"),
        ]


class CrmBorrowingApplication(models.Model):
    id = models.CharField(max_length=64, primary_key=True)
    order = models.ForeignKey(CrmBorrowingOrder, on_delete=models.PROTECT, related_name="applications")
    type = models.CharField(max_length=16)
    status = models.CharField(max_length=16, default="pending")
    reason = models.TextField()
    note = models.TextField(blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    previous_due_date = models.DateField()
    requested_date = models.DateField(null=True, blank=True)
    reviewer_user_id = models.CharField(max_length=64, blank=True)
    expense = models.OneToOneField("CrmExpenseRecord", on_delete=models.PROTECT, null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "crm_workbench_borrowing_applications"
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["order"], condition=models.Q(status="pending"), name="uq_crm_borrow_pending"),
        ]
