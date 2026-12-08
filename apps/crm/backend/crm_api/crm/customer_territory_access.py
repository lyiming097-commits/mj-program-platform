"""Customer profile access from saved territories, without changing ownership."""
from .permissions import CRM_PERMISSION_USER
from .sales_territories import territory_paths, territory_query


def _scope(request):
    cached = getattr(request, '_crm_customer_territory_scope', None)
    if cached is None:
        from .views import _crm_request_context
        context = _crm_request_context(request)
        paths = frozenset()
        if context.get('can_access_crm') and context.get('permission') == CRM_PERMISSION_USER:
            paths = territory_paths(context.get('accessible_user_ids') or ())
        cached = (paths, territory_query(paths=paths))
        request._crm_customer_territory_scope = cached
    return cached


def customer_territory_query(request):
    return _scope(request)[1]


def has_customer_territory_access(request, customer):
    paths = _scope(request)[0]
    if not paths:
        return False
    province, city, district = customer.province_code, customer.city_code, customer.district_code
    return any(path in paths for path in ((province, '', ''), (province, city, ''), (province, city, district)))


def customer_territory_cache_scope(request):
    # Include actual coverage in cache keys. Revocation must work even when
    # global cache invalidation is delayed or a directory revision retires a code.
    return {'policy': 1, 'paths': sorted(_scope(request)[0])}
