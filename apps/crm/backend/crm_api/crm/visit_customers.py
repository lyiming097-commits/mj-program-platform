"""Minimal customer directory for sales activities, independent of profile access."""
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from ..models import CrmCustomer, Employee
from .permissions import CRM_PERMISSION_USER


def can_use_visit_directory(request):
    from .views import _crm_request_context
    context = _crm_request_context(request)
    return bool(context.get("can_access_crm") and context.get("user_id")
                and (context.get("is_admin") or context.get("permission") == CRM_PERMISSION_USER))


def activity_customers(request):
    """Reference permission only. Never use this queryset to expose/edit profiles."""
    rows = CrmCustomer.objects.filter(deleted_at__isnull=True, merge_alias__isnull=True)
    return rows if can_use_visit_directory(request) else rows.none()


@require_GET
def visit_customer_directory(request):
    from .views import _crm_request_context, _filter_customer_management_queryset_for_crm
    if not can_use_visit_directory(request):
        return JsonResponse({"error": "无权查询拜访客户", "code": "FORBIDDEN"}, status=403)
    query = str(request.GET.get("q") or "").strip()
    if len(query) > 255:
        return JsonResponse({"error": "客户搜索词最多255字"}, status=400)
    try:
        limit = max(1, min(int(request.GET.get("limit") or 20), 50))
        offset = max(0, min(int(request.GET.get("offset") or 0), 100000))
    except (TypeError, ValueError):
        return JsonResponse({"error": "客户分页参数无效"}, status=400)
    user_id = str(_crm_request_context(request)["user_id"])
    rows = activity_customers(request).exclude(name="")
    if query:
        owner_ids = Employee.objects.filter(name__icontains=query).values("user_id")
        rows = rows.filter(Q(name__icontains=query) | Q(customer_id__icontains=query)
                           | Q(owner__icontains=query) | Q(owner_user_id__in=owner_ids)
                           | Q(province__icontains=query) | Q(city__icontains=query))
    rows = list(rows.annotate(_own_order=Case(When(owner_user_id=user_id, then=Value(0)),
                                            default=Value(1), output_field=IntegerField()))
                .order_by("_own_order", "name", "customer_id")
                .only("customer_id", "name", "owner", "owner_user_id", "province", "city",
                      "category_level1", "category_level2")[offset:offset + limit + 1])
    has_more = len(rows) > limit
    rows = rows[:limit]
    owner_names = dict(Employee.objects.filter(user_id__in={row.owner_user_id for row in rows if row.owner_user_id})
                       .values_list("user_id", "name"))
    visible_ids = set(_filter_customer_management_queryset_for_crm(
        request, CrmCustomer.objects.filter(pk__in=[row.pk for row in rows]),
    ).values_list("pk", flat=True)) if rows else set()
    return JsonResponse({"items": [{
        "id": row.pk, "name": row.name,
        "owner": owner_names.get(row.owner_user_id) or row.owner,
        "ownerUserId": row.owner_user_id,
        "province": row.province, "city": row.city,
        "categoryLevel1": row.category_level1, "categoryLevel2": row.category_level2,
        "isOwnCustomer": row.owner_user_id == user_id,
        "isPublic": not bool(row.owner_user_id),
        "canViewCustomer": row.pk in visible_ids,
    } for row in rows], "hasMore": has_more, "offset": offset, "limit": limit})
