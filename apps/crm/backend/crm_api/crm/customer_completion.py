"""Read-only, live completion requirements derived from the customer's actual visits."""
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Prefetch
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from ..models import CrmCustomer, CrmCustomerCategory, CrmCustomerContact, CrmVisit
from .customer_completeness import completeness

ZONE = ZoneInfo("Asia/Shanghai")
TARGETS = (20, 40, 60, 80)


def visit_time(value):
    try:
        stamp = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    return (stamp.replace(tzinfo=ZONE) if stamp.tzinfo is None else stamp.astimezone(ZONE))


def evaluate(score, visit_times, now=None):
    now = now or timezone.now()
    dates = {}
    for value in visit_times:
        stamp = visit_time(value)
        if stamp is None or stamp > now:
            continue
        key = stamp.date()
        dates[key] = min(dates.get(key, stamp), stamp)
    dates = sorted(dates.values())
    stages = []
    for index, stamp in enumerate(dates[:4]):
        target = TARGETS[index]
        due = stamp + timedelta(hours=48)
        # Compare actual field counts, not a rounded display percentage (79.6% is not 80%).
        met = score["total"] > 0 and score["filled"] * 100 >= score["total"] * target
        stages.append({"stage": index + 1, "targetPercent": target, "visitedAt": stamp.isoformat(),
            "dueAt": due.isoformat(), "status": "met" if met else "overdue" if now >= due else "pending"})
    outstanding = [row for row in stages if row["status"] != "met"]
    current = outstanding[0] if outstanding else stages[-1] if stages else None
    return {"visitCount": len(dates), "stage": min(4, len(dates)), "targetPercent": TARGETS[min(4, len(dates)) - 1] if dates else 0,
        "completeness": score, "stages": stages, "status": current["status"] if current else "unvisited",
        "dueAt": current["dueAt"] if outstanding else "", "dueTargetPercent": current["targetPercent"] if outstanding else 0,
        "requiredFieldCount": (score["total"] * (TARGETS[min(4, len(dates)) - 1] if dates else 0) + 99) // 100,
        "evaluatedAt": now.isoformat(), "ruleVersion": 1}


def customer_queryset(query):
    return query.select_related("registry_profile", "portrait_record", "work_log_rating").prefetch_related(
        Prefetch("contacts", queryset=CrmCustomerContact.objects.all()))


def progress_rows(customers, *, now=None):
    """Batch all linked data; never persist or send from GET."""
    from .views import _customer_category_display
    customers = list(customers)
    if not customers:
        return []
    categories = {row.pk: row for row in CrmCustomerCategory.objects.all()}
    visits = defaultdict(list)
    for customer_id, stamp in CrmVisit.objects.filter(customer_id__in=[row.pk for row in customers], deleted_at__isnull=True).values_list("customer_id", "start_time"):
        visits[customer_id].append(stamp)
    result = []
    for row in customers:
        registry = getattr(row, "registry_profile", None)
        portrait = getattr(row, "portrait_record", None)
        rating = getattr(row, "work_log_rating", None)
        source = {"name": row.name, "registryProfile": {"source": registry.source, "creditNo": registry.credit_no} if registry else {},
            **_customer_category_display(row, categories), "province": row.province, "city": row.city, "address": row.address,
            "addressScope": row.address_scope, "countryCode": row.country_code}
        contacts = [{field: getattr(contact, field) for field in ("name", "phone", "wechat", "position", "remark")}
            for contact in row.contacts.all()]
        score = completeness(source, contacts, portrait.data if portrait else {}, rating.profile if rating else {})
        result.append({"customerId": row.pk, "customerName": row.name, "ownerUserId": row.owner_user_id,
            "ownerName": row.owner, **evaluate(score, visits[row.pk], now)})
    return result


@require_GET
def completion_progress(request, customer_id):
    from . import views
    from .customer_portraits import _customer
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    customer = _customer(request, customer_id)
    if customer is None:
        return JsonResponse({"error": "客户不存在或无权查看"}, status=404)
    row = progress_rows(customer_queryset(CrmCustomer.objects.filter(pk=customer.pk)))[0]
    row["canEdit"] = views._can_edit_customer(request, customer)
    return JsonResponse({"item": row})


@require_GET
def completion_queue(request):
    from . import views
    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    try:
        page = max(1, int(request.GET.get("page", 1)))
        size = min(100, max(1, int(request.GET.get("pageSize", 20))))
    except (ValueError, TypeError):
        return JsonResponse({"error": "分页格式错误"}, status=400)
    query = views._filter_customer_management_queryset_for_crm(request, CrmCustomer.objects.filter(
        deleted_at__isnull=True, visits__deleted_at__isnull=True, visits__isnull=False)).distinct()
    keyword = str(request.GET.get("q", "")).strip()[:255]
    if keyword:
        query = query.filter(name__icontains=keyword)
    # No per-customer lookups, and only records within the existing customer's ACL.
    customers = list(customer_queryset(query))
    rows = progress_rows(customers)
    customer_map = {row.pk: row for row in customers}
    rows = [row for row in rows if row["status"] in {"pending", "overdue"}]
    if request.GET.get("status") == "overdue":
        rows = [row for row in rows if row["status"] == "overdue"]
    rows.sort(key=lambda row: (row["dueAt"], row["customerName"], row["customerId"]))
    items = rows[(page - 1) * size:page * size]
    for row in items:
        row["canEdit"] = views._can_edit_customer(request, customer_map[row["customerId"]])
    return JsonResponse({"items": items, "total": len(rows),
        "page": page, "pageSize": size, "ruleVersion": 1})
