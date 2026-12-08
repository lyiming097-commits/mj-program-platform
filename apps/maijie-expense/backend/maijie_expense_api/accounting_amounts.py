"""Expense accounting amounts, separate from the original invoice tax base."""
from decimal import Decimal


def accounting_net_amount(amount, deductible_tax, override=None):
    if override is not None:
        return Decimal(str(override)).quantize(Decimal("0.01"))
    return (Decimal(str(amount)) - Decimal(str(deductible_tax))).quantize(Decimal("0.01"))


def apply_accounting_net_override(values, raw):
    """Persist explicit applicant input independently of invoice/OCR money."""
    from .services import ExpenseValidationError, decimal_value

    key = "accountingNetAmountOverride"
    if key not in raw:
        return  # Cached/mobile editors preserve the stored value.
    value = raw[key]
    if value is None:
        values["recognition_data"].pop(key, None)
    elif isinstance(value, (bool, dict, list)):
        raise ExpenseValidationError("不含税价格式错误")
    else:
        values["recognition_data"][key] = str(decimal_value(value, "不含税价"))
