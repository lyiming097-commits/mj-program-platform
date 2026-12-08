"""Protect text-based payment identities while suppliers can be deleted."""
from uuid import UUID
from django.db.models import Q
from .models import Supplier
from ..shared.errors import require


def lock_payment_supplier(data):
    identity = Q(name__iexact=data.get("supplierName", ""))
    try:
        supplier_id = UUID(str(data.get("supplierId") or ""))
    except ValueError:
        supplier_id = None  # Preserve legacy external identifiers/free-text payees.
    if supplier_id:
        identity |= Q(pk=supplier_id)
    rows = list(Supplier.objects.select_for_update().filter(identity).order_by("pk"))
    require(not supplier_id or any(row.pk == supplier_id for row in rows),
            "供应商已删除或不存在，请重新选择", code="SUPPLIER_NOT_FOUND", status=409)
