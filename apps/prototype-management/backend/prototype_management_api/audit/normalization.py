from datetime import date, datetime
from decimal import Decimal
from uuid import UUID


SENSITIVE_KEY_PARTS = (
    "authorization",
    "cookie",
    "password",
    "secret",
    "storagekey",
    "token",
)


def _is_sensitive_key(key) -> bool:
    normalized = "".join(character for character in str(key or "").lower() if character.isalnum())
    return any(part in normalized for part in SENSITIVE_KEY_PARTS)


def normalize_audit_value(value):
    if isinstance(value, dict):
        return {
            str(key): "[已隐藏]" if _is_sensitive_key(key) else normalize_audit_value(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [normalize_audit_value(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return [normalize_audit_value(item) for item in sorted(value, key=lambda item: str(item))]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _ref(identifier, label="", **extra):
    if not identifier:
        return None
    result = {"id": identifier, "label": str(label or identifier)}
    result.update({key: value for key, value in extra.items() if value not in (None, "")})
    return result


def _refs(rows):
    return [item for item in rows if item is not None]
