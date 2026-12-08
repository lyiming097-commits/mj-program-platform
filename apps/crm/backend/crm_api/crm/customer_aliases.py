"""Resolve reviewed customer merges without bypassing the caller's permissions."""
from ..models import CrmCustomerMergeAlias

CUSTOMER_ID_KEYS = frozenset({"customerId", "customer_id", "dealerCustomerId", "signingCustomerId", "buyerCustomerId"})


def resolve_customer_id(value):
    customer_id = str(value or "").strip()
    if not customer_id:
        return customer_id
    return CrmCustomerMergeAlias.objects.filter(source_id=customer_id).values_list("target_id", flat=True).first() or customer_id


def normalize_customer_references(payload):
    """Resolve only customer-ID fields, in one query, preserving unrelated IDs/text."""
    ids = set()

    def walk(value, mapping=None):
        if isinstance(value, list):
            return [walk(item, mapping) for item in value]
        if not isinstance(value, dict):
            return value
        result = {}
        for key, item in value.items():
            if key in CUSTOMER_ID_KEYS and isinstance(item, str):
                ids.add(item)
                result[key] = mapping.get(item, item) if mapping is not None else item
            elif key == "customerIds" and isinstance(item, list):
                ids.update(v for v in item if isinstance(v, str))
                result[key] = [mapping.get(v, v) if isinstance(v, str) else v for v in item] if mapping is not None else item
            else:
                result[key] = walk(item, mapping)
        return result

    walk(payload)
    if not ids:
        return payload
    mapping = dict(CrmCustomerMergeAlias.objects.filter(source_id__in=ids).values_list("source_id", "target_id"))
    return walk(payload, mapping) if mapping else payload
