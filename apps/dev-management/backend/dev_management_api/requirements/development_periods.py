from __future__ import annotations

from django.utils import timezone


MIN_DEVELOPMENT_YEAR = 2000
MAX_DEVELOPMENT_YEAR = 9999
DEVELOPMENT_WINDOW_MONTHS = 12


def development_month_number(value: str) -> int:
    text = str(value or "").strip()
    if not text.endswith("月"):
        raise ValueError("invalid development month")
    month = int(text[:-1])
    if month < 1 or month > 12:
        raise ValueError("invalid development month")
    return month


def current_development_period(today=None) -> tuple[int, int]:
    current = today or timezone.localdate()
    return current.year, current.month


def add_development_months(year: int, month: int, offset: int) -> tuple[int, int]:
    absolute_month = int(year) * 12 + int(month) - 1 + int(offset)
    next_year, zero_based_month = divmod(absolute_month, 12)
    return next_year, zero_based_month + 1


def selectable_development_periods(today=None) -> tuple[tuple[int, int], ...]:
    year, month = current_development_period(today)
    return tuple(
        add_development_months(year, month, offset)
        for offset in range(DEVELOPMENT_WINDOW_MONTHS)
    )


def infer_upcoming_development_year(development_month: str, today=None) -> int:
    month = development_month_number(development_month)
    for year, candidate_month in selectable_development_periods(today):
        if candidate_month == month:
            return year
    raise ValueError("development month is outside the selectable window")


def is_selectable_development_period(year: int, development_month: str, today=None) -> bool:
    try:
        period = int(year), development_month_number(development_month)
    except (TypeError, ValueError):
        return False
    return period in selectable_development_periods(today)


def validate_development_period(data, *, original_period=None, creating=False):
    """Validate a complete period, preserving omitted fields on updates."""
    original_year, original_month = original_period or (None, None)
    year = data.get("development_year", original_year)
    month = data.get("development_month", original_month)
    if creating and "development_year" not in data and month is not None:
        year = infer_upcoming_development_year(month)
        data["development_year"] = year
    if year is None and month is None:
        if creating:
            data.setdefault("development_year", None)
            data.setdefault("development_month", None)
        return
    if year is None or month is None:
        raise ValueError("执行年份和月份必须同时填写或同时设为待规划")
    if (year, month) != original_period and not is_selectable_development_period(year, month):
        raise ValueError("执行月份必须为当前月或未来 11 个月")


def format_development_period(year: int | None, development_month: str | None) -> str:
    if year is None or not str(development_month or "").strip():
        return ""
    return f"{int(year)}·{development_month_number(development_month)}"


def current_development_year() -> int:
    return current_development_period()[0]


__all__ = [
    "DEVELOPMENT_WINDOW_MONTHS",
    "MAX_DEVELOPMENT_YEAR",
    "MIN_DEVELOPMENT_YEAR",
    "add_development_months",
    "current_development_period",
    "current_development_year",
    "development_month_number",
    "format_development_period",
    "infer_upcoming_development_year",
    "is_selectable_development_period",
    "selectable_development_periods",
    "validate_development_period",
]
