from django.db import models
from django.db.models import Q, F
from ..shared.models import Record, LedgerRecord, ItemFields, ref, stock_quantity as qty

class Ledger(Record):
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    subject_id = models.CharField(max_length=128)
    subject_snapshot = models.JSONField(default=dict)
    enabled = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = "ledgers"

class Item(Record):
    origin = models.CharField(max_length=32, default="catalog")
    external_item_id = models.CharField(max_length=128, blank=True, default="")
    code = models.CharField(max_length=128, blank=True, default="")
    name = models.CharField(max_length=255)
    model = models.CharField(max_length=500, blank=True, default="")
    brand = models.CharField(max_length=100, blank=True, default="")
    specification = models.TextField(blank=True, default="")
    unit = models.CharField(max_length=32)
    kind = models.CharField(
        max_length=32,
        choices=[(x, x) for x in ["finished", "semi_finished", "material"]],
    )
    default_supply = models.CharField(
        max_length=16, choices=[(x, x) for x in ["buy", "make", "outsource", "pending"]]
    )
    enabled = models.BooleanField(default=True)

    class Meta(Record.Meta):
        db_table = "items"
        constraints = [
            models.UniqueConstraint(
                fields=["code", "unit"], condition=~models.Q(code=""), name="item_nonempty_code_unit_unique"
            ),
            models.CheckConstraint(condition=~models.Q(code=""), name="item_code_required")
        ]
