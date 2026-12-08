"""Persist applicant-entered accounting amounts without rewriting receipt fields."""
from .approval_amounts import apply_approval_amounts
from .services import optional_decimal_value


def apply_application_amounts(values, raw, previous, *, receipt_uploaded=False, strict=True, company_changed=False):
    from .draft_fields import financial_unchanged, MONEY_MODEL_FIELDS
    if not strict and not receipt_uploaded and not company_changed and financial_unchanged(raw, previous):
        for field in MONEY_MODEL_FIELDS:
            values[field] = getattr(previous, field)
        return
    stored = (previous.recognition_data or {}).get("approvalAmounts", {}) if previous else {}
    requested = raw.get("approvalAmounts", stored)
    if previous:
        source_fields = ("invoice_type", "invoice_no", "invoice_amount", "amount_without_tax",
                         "tax_amount", "buyer_name", "requires_invoice")
        source_changed = receipt_uploaded or any(values[field] != getattr(previous, field) for field in source_fields)
        if "receiptFiles" in raw:
            prior_receipts = {str(pk) for pk in previous.attachments.filter(kind="receipt").values_list("pk", flat=True)}
            source_changed |= {str(row["id"]) for row in raw["receiptFiles"] if row.get("id")} != prior_receipts
        if source_changed and isinstance(requested, dict) and set(requested) == set(stored):
            if all(not isinstance(requested[key], bool) and optional_decimal_value(requested[key], "核算金额") == optional_decimal_value(stored[key], "核算金额") for key in stored):
                requested = {}
    values["recognition_data"].pop("approvalAmounts", None)
    values["recognition_data"].pop("accountingAmountsEnteredBy", None)
    apply_approval_amounts(values, {}, requested, strict=strict)
    updated = values["recognition_data"].get("approvalAmounts", {})
    if updated:
        same = set(updated) == set(stored) and all(
            optional_decimal_value(updated[key], "核算金额") == optional_decimal_value(stored[key], "核算金额") for key in updated)
        values["recognition_data"]["accountingAmountsEnteredBy"] = (
            (previous.recognition_data or {}).get("accountingAmountsEnteredBy", "reviewer") if previous and same else "applicant")
