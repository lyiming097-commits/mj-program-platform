"""Cash requires a receipt; CMB permits expenses without invoice evidence.

Keep this separate from requires_invoice, which also selects the existing
category-specific accounting and deduction behavior.
"""
from decimal import Decimal


def value(item, key, default=None):
    return item.get(key, default) if isinstance(item, dict) else getattr(item, key, default)


def receipt_required(item):
    subject = value(item, "cash_subject")
    if subject == "cash":
        return True
    if subject == "mj-cmb":
        return False
    return value(item, "requires_invoice", True)


def invoice_details_required(item, *, has_receipt=False):
    overrides = (value(item, "recognition_data", {}) or {}).get("approvalAmounts", {}) or {}
    evidence = has_receipt or bool(value(item, "invoice_no")) or any(
        Decimal(str(amount or 0)) > 0 for amount in (
            value(item, "invoice_amount"), value(item, "tax_amount"), value(item, "deductible_tax"), overrides.get("deductibleTax")))
    return value(item, "requires_invoice", True) and (receipt_required(item) or evidence)
