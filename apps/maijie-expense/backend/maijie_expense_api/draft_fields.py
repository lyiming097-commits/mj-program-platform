"""Compare wire values with saved snapshots before recalculating draft fields."""
from decimal import Decimal, InvalidOperation

FINANCIAL_FIELDS = {"amount": "amount", "invoiceAmount": "invoice_amount", "amountWithoutTax": "amount_without_tax", "taxAmount": "tax_amount"}
RECEIPT_FIELDS = {"invoiceType": "invoice_type", "invoiceNo": "invoice_no", "buyerName": "buyer_name"}
MONEY_MODEL_FIELDS = (*FINANCIAL_FIELDS.values(), "deductible_tax")


def same_decimal(left, right):
    if left in (None, "") or right in (None, ""):
        return left in (None, "") and right in (None, "")
    try:
        return not isinstance(left, bool) and Decimal(str(left)) == Decimal(str(right))
    except (InvalidOperation, ValueError):
        return False


def financial_unchanged(raw, previous):
    if not previous:
        return False
    if any(key in raw and not same_decimal(raw[key], getattr(previous, field)) for key, field in FINANCIAL_FIELDS.items()):
        return False
    if any(key in raw and (raw[key] or "") != getattr(previous, field) for key, field in RECEIPT_FIELDS.items()):
        return False
    metadata = previous.recognition_data or {}
    if "invoiceTaxMeta" in raw and raw["invoiceTaxMeta"] != metadata.get("invoiceTaxMeta"):
        return False
    old, new = metadata.get("approvalAmounts", {}), raw.get("approvalAmounts", metadata.get("approvalAmounts", {}))
    return isinstance(new, dict) and new.keys() == old.keys() and all(same_decimal(new[key], old[key]) for key in old)
