from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


_DIGITS = ("零", "壹", "贰", "叁", "肆", "伍", "陆", "柒", "捌", "玖")
_SMALL_UNITS = ("", "拾", "佰", "仟")
_BIG_UNITS = ("", "万", "亿", "兆")


def manual_contract_amount(details: dict) -> Decimal | None:
    """An absent override keeps legacy automatic totals; an empty one is invalid."""
    if "contractAmountOverride" not in details:
        return None
    raw = details["contractAmountOverride"]
    if raw is None or not str(raw).strip():
        raise ValueError("请填写合同金额")
    try:
        amount = Decimal(str(raw).strip())
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("合同金额格式不正确") from exc
    if not amount.is_finite() or amount < 0:
        raise ValueError("合同金额必须是非负数")
    if amount.as_tuple().exponent < -2:
        raise ValueError("合同金额最多保留两位小数")
    if amount > Decimal("99999999999999.99"):
        raise ValueError("合同金额超出允许范围")
    return amount.quantize(Decimal("0.01"))


def format_chinese_amount(value) -> str:
    """Format a non-negative monetary value using Chinese financial numerals."""
    try:
        amount = Decimal(str(0 if value in (None, "") else value))
    except (InvalidOperation, TypeError, ValueError):
        amount = Decimal("0")
    if not amount.is_finite() or amount < 0:
        amount = Decimal("0")
    cents = int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    integer, decimal = divmod(cents, 100)

    def section_text(section: int) -> str:
        text = ""
        position = 0
        pending_zero = False
        while section > 0:
            digit = section % 10
            if digit == 0:
                if text:
                    pending_zero = True
            else:
                text = (
                    f"{_DIGITS[digit]}{_SMALL_UNITS[position]}"
                    f"{'零' if pending_zero else ''}{text}"
                )
                pending_zero = False
            section //= 10
            position += 1
        return text

    if integer == 0:
        integer_text = _DIGITS[0]
    else:
        sections = []
        remaining = integer
        while remaining > 0:
            sections.insert(0, remaining % 10000)
            remaining //= 10000
        integer_text = ""
        for index, section in enumerate(sections):
            if section == 0:
                if integer_text and not integer_text.endswith("零"):
                    integer_text += "零"
                continue
            if integer_text and section < 1000 and not integer_text.endswith("零"):
                integer_text += "零"
            unit_index = len(sections) - index - 1
            big_unit = _BIG_UNITS[unit_index] if unit_index < len(_BIG_UNITS) else ""
            integer_text += f"{section_text(section)}{big_unit}"
        integer_text = integer_text.rstrip("零")

    jiao, fen = divmod(decimal, 10)
    if not jiao and not fen:
        return f"{integer_text}元整"
    decimal_text = f"{_DIGITS[jiao]}角" if jiao else ""
    if fen:
        decimal_text += f"{'零' if not jiao else ''}{_DIGITS[fen]}分"
    return f"{integer_text}元{decimal_text}"
