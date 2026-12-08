"""Audited finance values are separate from the original receipt/OCR fields."""
from .invoice_requirement import invoice_details_required
from .services import ExpenseValidationError, optional_decimal_value


FIELDS = {"invoiceAmount": "价税合计", "amountWithoutTax": "不含税价", "deductibleTax": "抵扣税额"}


def apply_approval_amounts(values, before, requested, *, strict=True):
    if not isinstance(requested, dict) or set(requested) - FIELDS.keys():
        raise ExpenseValidationError("审核核定金额格式错误")
    if not values["requires_invoice"]:
        if requested:
            raise ExpenseValidationError("无需发票的费用不能修改票据核算金额")
        return
    stored = {field: optional_decimal_value(value, FIELDS[field])
              for field, value in (before.get("approvalAmounts") or {}).items()}
    original = {"invoiceAmount": values["invoice_amount"], "amountWithoutTax": values["amount_without_tax"],
                "deductibleTax": values["deductible_tax"]}
    for field, value in requested.items():
        if isinstance(value, bool):
            raise ExpenseValidationError(f"{FIELDS[field]}必须填写有效金额")
        amount = optional_decimal_value(value, FIELDS[field])
        if amount is None or (strict and field == "invoiceAmount" and amount <= 0):
            raise ExpenseValidationError(f"{FIELDS[field]}必须填写有效金额")
        if amount == original[field]:
            stored.pop(field, None)
        else:
            stored[field] = amount
    approved = {**original, **stored}
    gross, tax = approved["invoiceAmount"], approved["deductibleTax"]
    # Legacy net overrides remain readable for audit/history, but no longer
    # determine accounting net or constrain the reimbursement/tax relationship.
    if strict and tax > values["amount"]:
        raise ExpenseValidationError("抵扣税额不能超过报销金额")
    if strict and invoice_details_required(values) and values["amount"] > gross:
        raise ExpenseValidationError("报销金额不能超过价税合计")
    values["deductible_tax"] = tax
    if stored:
        values["recognition_data"]["approvalAmounts"] = {field: str(value) for field, value in stored.items()}
