"""Category shares of permitted offline CRM visits in the selected map area."""

from collections import Counter, defaultdict
from datetime import date

from django.db.models import Count
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from ..models import CrmCustomer, CrmCustomerCategory, CrmVisit
from .region_directory import get_snapshot
from .visit_counting import visit_local_date, visit_participants


MUNICIPALITY_CODES = {"110000", "120000", "310000", "500000"}


def _percentages(counts):
    total = sum(counts)
    if not total:
        return [0] * len(counts)
    divisions = [divmod(count * 1000, total) for count in counts]
    tenths = [quotient for quotient, _ in divisions]
    extra = 1000 - sum(tenths)
    by_remainder = sorted(range(len(divisions)), key=lambda index: -divisions[index][1])
    for index in by_remainder[:extra]:
        tenths[index] += 1
    return [value / 10 for value in tenths]


def _area(query):
    province_code = query.get("provinceCode", "")
    city_code = query.get("cityCode", "")
    if not province_code:
        if city_code:
            raise ValueError("请选择有效的地图地区")
        return {}, "全国"
    snapshot = get_snapshot()
    province = snapshot.by_code.get(province_code)
    if not province or province["level"] != "province":
        raise ValueError("请选择有效的地图地区")
    filters = {"province_code": province_code}
    if not city_code or (province_code in MUNICIPALITY_CODES and city_code == province_code):
        return filters, province["name"]
    if city_code == "unmatched" and province_code not in MUNICIPALITY_CODES:
        return {**filters, "city_code": ""}, f'{province["name"]} · 未匹配城市'
    city = snapshot.by_code.get(city_code)
    if not city or city["level"] != "city" or city["parentCode"] != province_code:
        raise ValueError("请选择有效的地图地区")
    return {**filters, "city_code": city_code}, city["name"]


def _category_shares(counts, distinct_customers, population, categories):
    roots = [row for row in categories if not row.parent_id]
    root_ids = {row.pk for row in roots}
    children = defaultdict(list)
    for category in categories:
        if category.parent_id in root_ids:
            children[category.parent_id].append(category)
    parent_counts = Counter()
    for (parent_id, _), count in counts.items():
        parent_counts[parent_id] += count
    unclassified = sum(count for parent_id, count in parent_counts.items() if parent_id not in root_ids)
    percentages = _percentages([parent_counts[root.pk] for root in roots] + [unclassified])
    items = []
    for root, percent in zip(roots, percentages):
        child_rows = children[root.pk]
        child_counts = [counts[(root.pk, row.pk)] for row in child_rows]
        remainder = parent_counts[root.pk] - sum(child_counts)
        child_percentages = _percentages(child_counts + [remainder])
        items.append({
            "id": root.pk, "count": parent_counts[root.pk], "percent": percent,
            "visitedCustomers": len(distinct_customers[(root.pk, "")]),
            "customerCount": population.get(root.pk, 0),
            "children": [{"id": row.pk, "count": count, "percent": part,
                          "visitedCustomers": len(distinct_customers[(root.pk, row.pk)])}
                         for row, count, part in zip(child_rows, child_counts, child_percentages)],
            "unclassified": {"count": remainder, "percent": child_percentages[-1]},
        })
    return items, {"count": unclassified, "percent": percentages[-1]}


@require_GET
def customer_map_visit_shares(request):
    from . import views

    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    context = views._crm_request_context(request)
    if (
        context.get("permission") == views.CRM_PERMISSION_ATTENDANCE
        or views._context_is_opportunity_readonly_only(context)
        or views._context_is_solution_only(context)
    ):
        return JsonResponse({"error": "当前账号无权查看拜访占比"}, status=403)
    try:
        filters, area = _area(request.GET)
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)

    employee = request.GET.get("employeeUserId", "").strip()
    global_visits = context["is_admin"] or context.get("can_view_all_visits", False)
    allowed = {str(user_id) for user_id in context["accessible_user_ids"] if user_id}
    if context.get("user_id"):
        allowed.add(str(context["user_id"]))
    if employee and employee != "all":
        if global_visits:
            allowed.update(str(row["userId"]) for row in views._crm_visible_employee_profiles(request))
        if employee not in allowed:
            return JsonResponse({"error": "当前账号无权查看该业务员的拜访占比"}, status=403)
        allowed = {employee}
    elif global_visits:
        allowed = None

    # A visit can retain its original participant access after a transfer. Require
    # access to the current customer as well before exposing its current category.
    customers = views._filter_customer_management_queryset_for_crm(request, CrmCustomer.objects.filter(
        deleted_at__isnull=True, **filters,
    ).exclude(address_scope="overseas"))
    visits = views._filter_visit_stats_queryset_for_crm(request, CrmVisit.objects.filter(
        customer_id__in=customers.order_by().values("pk"), deleted_at__isnull=True,
    )).order_by().values(
        "customer_id", "customer__category_level1_id", "customer__category_level2_id",
        "customer__owner_user_id", "visitor_user_id", "visitor", "participant_user_ids", "start_time",
    )
    today = timezone.localdate()
    counts = Counter()
    distinct_customers = defaultdict(set)
    seen = set()
    for row in visits.iterator(chunk_size=2000):
        try:
            day = date.fromisoformat(visit_local_date(row["start_time"]))
        except ValueError:
            continue
        if day > today:
            continue
        for participant in visit_participants(row):
            user_id = participant["userId"]
            if allowed is not None and user_id not in allowed:
                continue
            person_key = ("id", user_id) if user_id else ("name", participant["name"])
            key = (person_key, day, row["customer_id"])
            if key not in seen:
                seen.add(key)
                parent = row["customer__category_level1_id"]
                child = row["customer__category_level2_id"]
                counts[(parent, child)] += 1
                if not employee or employee == "all" or row["customer__owner_user_id"] == employee:
                    distinct_customers[(parent, "")].add(row["customer_id"])
                    distinct_customers[(parent, child)].add(row["customer_id"])

    categories = CrmCustomerCategory.objects.order_by("parent_id", "sort_order", "created_at", "category_id")
    coverage_customers = customers.filter(owner_user_id=employee) if employee and employee != "all" else customers
    population = dict(coverage_customers.order_by().values("category_level1_id").annotate(
        count=Count("customer_id", distinct=True),
    ).values_list("category_level1_id", "count"))
    items, unclassified = _category_shares(counts, distinct_customers, population, list(categories))
    response = JsonResponse({"items": items, "total": len(seen), "area": area, "unclassified": unclassified})
    response["Cache-Control"] = "private, no-store"
    return response
