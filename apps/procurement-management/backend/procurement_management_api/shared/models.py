"""Common persistence contracts; all domain tables retain the original app label."""

import uuid
from django.db import models
from django.db.models import Q

APP = "procurement_management_api"


def quantity(default=None, *, null=False):
    options = {"max_digits": 20, "decimal_places": 4, "null": null}
    if default is not None:
        options["default"] = default
    return models.DecimalField(**options)


def stock_quantity(default=None, *, null=False):
    """Physical demand and stock quantities; prices, hours and ratios stay separate."""
    options = {'max_digits':22, 'decimal_places':6, 'null':null}
    if default is not None:
        options['default'] = default
    return models.DecimalField(**options)


def amount(default=None, *, null=False):
    options = {"max_digits": 24, "decimal_places": 6, "null": null}
    if default is not None:
        options["default"] = default
    return models.DecimalField(**options)


def price(default=None, *, null=False):
    options = {"max_digits": 22, "decimal_places": 6, "null": null}
    if default is not None:
        options['default'] = default
    return models.DecimalField(**options)


def ref(model, **kw):
    return models.ForeignKey(f"{APP}.{model}", on_delete=models.PROTECT, **kw)


class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by_user_id = models.CharField(max_length=64)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by_user_id = models.CharField(max_length=64, blank=True, default="")
    row_version = models.PositiveBigIntegerField(default=1)

    class Meta:
        abstract = True
        app_label = APP
        ordering = ["created_at", "id"]


class LedgerRecord(Record):
    ledger = ref("Ledger")

    class Meta(Record.Meta):
        abstract = True
        constraints = [
            models.UniqueConstraint(fields=["ledger", "id"], name="%(class)s_ledger_pk")
        ]


class ItemFields(models.Model):
    item = ref("Item", null=True)
    item_code = models.CharField(max_length=128, blank=True, default="")
    item_name = models.CharField(max_length=255)
    model = models.CharField(max_length=500, blank=True, default="")
    brand = models.CharField(max_length=100, blank=True, default="")
    unit = models.CharField(max_length=32)
    quantity = stock_quantity()

    class Meta:
        abstract = True
        app_label = APP
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="%(class)s_quantity_positive"
            )
        ]
