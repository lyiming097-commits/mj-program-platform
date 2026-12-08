"""Shared receipt quota for preparation, assembly completion and workshop sources."""
from decimal import Decimal
from django.db.models import Q

from .models import FinishedInboundDispatch


def for_product(product, split_key):
    return FinishedInboundDispatch.objects.filter(
        Q(registration__task_product=product, registration__split_key=split_key)
        | Q(assembly_target__task_product=product, assembly_target__split_key=split_key))


def allocated_quantity(product, split_key, *, exclude_registration=None):
    rows = for_product(product, split_key)
    if exclude_registration:
        rows = rows.exclude(registration=exclude_registration)
    # Actual manual output keeps its entitlement even when a binding needs repair.
    rows = rows.filter(Q(assembly_completion__isnull=False) | ~Q(status='failed'))
    return sum((Decimal(row.payload['quantity']) for row in rows), Decimal(0))
