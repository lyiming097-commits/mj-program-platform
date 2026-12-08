import hashlib
import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
from uuid import UUID, uuid4

from .errors import DomainError


def parse_decimal(value, *, places=6, signed=False, max_digits=20):
    if isinstance(value, (float, bool)) or value is None or value == "":
        raise DomainError("请使用有效的十进制数值", code="INVALID_QUANTITY")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise DomainError("数值格式错误", code="INVALID_QUANTITY") from None
    if not number.is_finite() or (not signed and number < 0) or abs(number) >= Decimal(10) ** (max_digits - places):
        raise DomainError("数值超出有效范围", code="INVALID_QUANTITY")
    with localcontext() as ctx:
        ctx.prec = 64
        exact = number.quantize(Decimal(1).scaleb(-places))
    if number != exact:
        raise DomainError(f"最多保留 {places} 位小数", code="INVALID_QUANTITY")
    return exact


def parse_quantity(value):
    return parse_decimal(value)


def parse_date(value):
    if type(value) is date:
        return value
    try:
        parsed = date.fromisoformat(str(value))
    except ValueError:
        raise DomainError("业务日期格式错误", code="INVALID_DATE") from None
    if str(value) != parsed.isoformat():
        raise DomainError("请使用 YYYY-MM-DD 日期", code="INVALID_DATE")
    return parsed


def assert_version(current, expected):
    if expected is None or str(current) != str(expected):
        raise DomainError("记录已变化，请重新加载后核对", code="REVISION_CONFLICT", status_code=409)


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def signature(value):
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def command_key(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError):
        raise DomainError("需要有效的操作幂等令牌", code="INVALID_IDEMPOTENCY_KEY") from None


def document_no(prefix):
    return f"{prefix}-{datetime.now():%Y%m%d}-{uuid4().hex[:16].upper()}"
