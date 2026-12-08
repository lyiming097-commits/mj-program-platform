"""Source snapshots accept JSON booleans, never coercible truthy values."""
from ...application.errors import DomainError


def validate_snapshot_booleans(kind, payload):
    for names in (('sourceValid', 'source_valid'), ('sourceApprovalFlag', 'source_approval_flag'),
                  ('sourceClosedFlag', 'source_closed_flag'), ('sourceVoidFlag', 'source_void_flag'),
                  ('sourcePostedFlag', 'source_posted_flag')):
        for name in names:
            if name not in payload:
                continue
            value = payload[name]
            nullable = names[0] in ('sourceVoidFlag', 'sourcePostedFlag') or (kind == 'purchase' and names[0] != 'sourceValid') or (kind in ('production', 'sales') and names[0] == 'sourceApprovalFlag')
            if type(value) is not bool and not (value is None and nullable):
                raise DomainError(name+' 必须为 JSON 布尔值'+('或 null' if nullable else ''), code='INVALID_SOURCE_BOOLEAN')


def delivery_validity(row):
    value = row.get('sourceValid', True)
    if type(value) is not bool:
        raise DomainError('销售下推 sourceValid 必须为 JSON 布尔值', code='INVALID_SOURCE_BOOLEAN')
    return value
