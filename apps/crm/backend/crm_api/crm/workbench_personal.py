"""Read the signed-in salesperson's workbench figures from CRM ledgers."""

from calendar import monthrange
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import logging
import re
from zoneinfo import ZoneInfo

from django.db.models import Max, Min, Q, Sum
from django.db.models.functions import Substr
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from ..models import (
    CrmContract,
    CrmCustomer,
    CrmCustomerCategory,
    CrmInvoiceApplication,
    CrmOpportunity,
    CrmPaymentRecord,
    CrmShipmentItem,
    CrmShipmentRecord,
    CrmVisit,
)
from .attendance_management import valid_month_records
from .business_settings import read_business_setting
from .dashboard import DASHBOARD_FAILED_STATUS, DASHBOARD_STAGE_ORDER, _date_key
from .mall_source import (
    MallOpportunityAmountError,
    MallSolutionProductsError,
    fetch_mall_opportunity_amounts,
    fetch_mall_solution_products,
)
from .permissions import (
    CRM_PERMISSION_ATTENDANCE,
    CRM_SALES_ORG_SALES_GRADES,
    _crm_sales_org_items,
    _normalize_sales_org_items,
    build_crm_sales_org_scope,
)
from .solution_products import normalize_solution_product
from .visit_counting import effective_visits, participant_query, visit_local_date
from .worklog_quality_settings import QUALITY_SETTINGS_DEFAULT, QUALITY_SETTINGS_KEY, worklog_rewards

logger = logging.getLogger(__name__)
BEIJING = ZoneInfo("Asia/Shanghai")
MAX_YEAR = 2100
ZERO = Decimal("0")


def _decimal(value):
    if value in (None, "") or isinstance(value, bool):
        return None
    try:
        amount = Decimal(str(value))
    except (ValueError, InvalidOperation):
        return None
    return amount if amount.is_finite() else None


def _sum(values):
    total = ZERO
    for value in values:
        amount = _decimal(value)
        if amount is None:
            return None
        total += amount
    return float(total.quantize(Decimal("0.01")))


def _record_date(*values, fallback=None):
    year, month, day = next((parts for value in values if (parts := _date_key(value))[0]), (0, 0, 0))
    if not year and fallback is not None:
        year, month, day = _date_key(fallback=fallback)
    if year == 0:
        return None, False
    try:
        return date(year, month or 1, day or 1), bool(month)
    except ValueError:
        return None, False


def _same_day_previous_year(day):
    year = day.year - 1
    return date(year, day.month, min(day.day, monthrange(year, day.month)[1]))


def _in_period(value, start, end, month=None):
    day, has_month = value
    return day is not None and start <= day <= end and (not month or has_month)


def _tree(rows, *, monetary=False, expenses=False, partial_amounts=False):
    children = {}
    for path, value in rows:
        level = children
        keys = []
        for key, name in path:
            keys.append(str(key))
            node = level.setdefault(tuple(keys), {
                "id": "/".join(keys), "name": name, "values": [], "children": {},
            })
            node["values"].append(value)
            level = node["children"]

    def build(level):
        amounts = {}
        missing = {}
        if monetary:
            for key, node in level.items():
                values = node["values"]
                if partial_amounts:
                    known = [value for value in values if value is not None]
                    missing[key] = len(values) - len(known)
                    amounts[key] = _sum(known) if known else None
                else:
                    amounts[key] = _sum(values)
        if expenses:
            total = _sum(abs(amount) if amount is not None else None for amount in amounts.values())
        else:
            total = None if any(amount is None or amount < 0 for amount in amounts.values()) or any(missing.values()) else _sum(amounts.values())
        number_rows = sum(len(node["values"]) for node in level.values())
        result = []
        for key, node in level.items():
            row = {"id": node["id"], "name": node["name"], "children": build(node["children"])}
            if monetary:
                row["amount"] = amount = amounts[key]
                row["count"] = len(node["values"])
                row["share"] = None if total is None else ((abs(amount) if expenses else amount) / total * 100 if total else 0)
                if missing.get(key):
                    row["missingAmountCount"] = missing[key]
            else:
                row.update(count=len(node["values"]), newCount=sum(node["values"]),
                           share=len(node["values"]) / number_rows * 100)
            result.append(row)
        primary = "amount" if monetary else "count"
        return sorted(result, key=lambda row: (-(row.get(primary) or 0), row["name"]))

    return build(children)


def _sales_grade(actor):
    scope = build_crm_sales_org_scope()
    actor_departments = scope["employee_department_ids"].get(actor, set())
    if not actor_departments:
        return ""
    grades = set()
    for region in _crm_sales_org_items():
        if not isinstance(region, dict):
            continue
        for department in _normalize_sales_org_items(region.get("departments")):
            if not isinstance(department, dict):
                continue
            department_id = scope["department_id_by_key"].get(str(department.get("id") or ""))
            if department_id in actor_departments:
                member_grades = department.get("memberSalesGrades")
                grade = member_grades.get(actor) if isinstance(member_grades, dict) else None
                if isinstance(grade, str) and grade in CRM_SALES_ORG_SALES_GRADES:
                    grades.add(grade)
    return grades.pop() if len(grades) == 1 else ""


def _customer_channels(customers, start, end):
    categories = list(CrmCustomerCategory.objects.values("category_id", "name", "parent_id"))
    if not categories:
        return _tree([
            (((row.category_level1_id or row.category_level1, row.category_level1),
              (row.category_level2_id or row.category_level2 or "未分类", row.category_level2 or "未分类")),
             start <= row.created_at.astimezone(BEIJING).date() <= end)
            for row in customers if row.category_level1 and row.category_level1 != "未分类"
        ])

    def node(category_id, name):
        return {"id": category_id, "name": name, "count": 0, "newCount": 0, "share": 0, "children": []}

    roots = {row["category_id"]: node(row["category_id"], row["name"]) for row in categories if not row["parent_id"]}
    children = defaultdict(dict)
    for row in categories:
        parent = roots.get(row["parent_id"])
        if parent is None:
            continue
        child = node(row["category_id"], row["name"])
        children[parent["id"]][child["id"]] = child
        parent["children"].append(child)

    def unique_names(nodes):
        result = {}
        for row in nodes:
            name = row["name"]
            result[name] = None if name in result else row
        return result

    root_names = unique_names(roots.values())
    child_names = {root_id: unique_names(nodes.values()) for root_id, nodes in children.items()}
    unknown_children = {}
    for customer in customers:
        root = roots.get(customer.category_level1_id) if customer.category_level1_id else root_names.get(customer.category_level1)
        if root is None:
            continue
        root_id = root["id"]
        child = (children[root_id].get(customer.category_level2_id) if customer.category_level2_id
                 else child_names.get(root_id, {}).get(customer.category_level2))
        if child is None:
            child = unknown_children.get(root_id) or child_names.get(root_id, {}).get("未分类")
            if child is None:
                child_id = f"crm-personal-channel:unclassified:{root_id}"
                while child_id in children[root_id]:
                    child_id += ":other"
                child = unknown_children[root_id] = node(child_id, "未分类")
                root["children"].append(child)
        added = start <= customer.created_at.astimezone(BEIJING).date() <= end
        for row in (root, child):
            row["count"] += 1
            row["newCount"] += added

    def shares(rows):
        total = sum(row["count"] for row in rows)
        if not total:
            return
        parts = [divmod(row["count"] * 1000, total) for row in rows]
        remaining = 1000 - sum(part[0] for part in parts)
        extra = set(sorted(range(len(parts)), key=lambda index: -parts[index][1])[:remaining])
        for index, row in enumerate(rows):
            row["share"] = (parts[index][0] + (index in extra)) / 10
            shares(row["children"])

    result = list(roots.values())
    shares(result)
    return result


def _solution_tree(records, ids):
    rows = []
    descriptions = defaultdict(lambda: {"model": set(), "brand": set()})
    for record in records:
        if record.get("opportunityId") not in ids:
            continue
        for product in record.get("products") or []:
            if not isinstance(product, dict):
                continue
            line = normalize_solution_product(
                product, opportunity_id=record["opportunityId"], solution=record.get("solution"),
            )
            path = [(name, name) for name in line["categoryPath"]]
            path.append((line["productKey"], line["productName"]))
            description = descriptions["/".join(key for key, _ in path)]
            for key in description:
                if line[key]:
                    description[key].add(line[key])
            pricing = ("quote_unit_price", "actual_factory_unit_price", "dealer_unit_price", "unit_price")
            amount = line["lineAmount"] if (
                _decimal(product.get("quote_amount")) is not None
                or (any(_decimal(product.get(key)) is not None for key in pricing)
                    and line["quantity"] > 0)
            ) else None
            rows.append((path, amount))

    def include_descriptions(nodes):
        for node in nodes:
            for key, values in descriptions.get(node["id"], {}).items():
                node[key] = " / ".join(sorted(values))
            include_descriptions(node["children"])

    tree = _tree(rows, monetary=True, partial_amounts=True)
    include_descriptions(tree)
    return tree


def _linked_mall_data(ids):
    if not ids:
        return {}, []

    def read_amounts():
        try:
            return {row["opportunityId"]: row for row in fetch_mall_opportunity_amounts(ids)}
        except MallOpportunityAmountError as exc:
            logger.warning("CRM personal workbench Mall amounts unavailable: %s", exc)
            return {}

    def read_products():
        try:
            return fetch_mall_solution_products(ids)
        except MallSolutionProductsError as exc:
            logger.warning("CRM personal workbench Mall products unavailable: %s", exc)
            return []

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="crm-personal-mall") as pool:
        amounts = pool.submit(read_amounts)
        products = pool.submit(read_products)
        return amounts.result(), products.result()


def _allocated_billing_amount(row, contract_ids, owned_customer_ids):
    parts = [
        item.get("amount") for item in row.contract_items or []
        if isinstance(item, dict)
        and str(item.get("contractId") or item.get("contract_id") or item.get("id") or "") in contract_ids
    ]
    if not row.contract_items and row.customer_id in owned_customer_ids:
        parts.append(row.total_amount)
    return _sum(parts)


def _expenses(views, request, actor, contract_ids, owned_customer_ids):
    own_allocation = (
        Q(allocations__salesperson_user_id=actor)
        | Q(allocations__salesperson_user_id="", allocations__contract_id__in=contract_ids)
        | Q(allocations__salesperson_user_id="", allocations__contract_id__isnull=True,
            allocations__customer_id__in=owned_customer_ids)
    )
    queryset = views._expense_visible_queryset(request).filter(
        own_allocation | Q(created_by=actor, allocations__isnull=True),
    ).distinct().prefetch_related("allocations")
    for row in queryset:
        allocated = list(row.allocations.all())
        if not allocated:
            yield row, row.total_amount
            continue
        own_amounts = [
            item.amount for item in allocated
            if item.salesperson_user_id == actor or (not item.salesperson_user_id and (
                item.contract_id in contract_ids
                or (item.contract_id is None and item.customer_id in owned_customer_ids)
            ))
        ]
        if own_amounts:
            yield row, sum(own_amounts, ZERO)


@require_GET
def personal_dashboard(request):
    from . import views

    denied = views._ensure_crm_access(request)
    if denied is not None:
        return denied
    context = views._crm_request_context(request)
    actor = str(context.get("user_id") or "").strip()
    if not actor or context.get("permission") == CRM_PERMISSION_ATTENDANCE:
        return JsonResponse({"error": "当前账号无权查看个人销售看板"}, status=403)
    if set(request.GET) - {"year", "month"} or any(len(values) != 1 for _, values in request.GET.lists()):
        return JsonResponse({"error": "个人工作中台仅接受年月参数"}, status=400)
    today = datetime.now(BEIJING).date()
    year_text = request.GET.get("year") or str(today.year)
    month_text = request.GET.get("month", "")
    if (
        not re.fullmatch(r"(?:19|20)[0-9]{2}|2100", year_text)
        or month_text and not re.fullmatch(r"0?[1-9]|1[0-2]", month_text)
    ):
        return JsonResponse({"error": "请选择有效年份和月份"}, status=400)
    year, month = int(year_text), int(month_text) if month_text else None
    start = date(year, month or 1, 1)
    end = min(today, date(year, month or 12, monthrange(year, month or 12)[1]))
    previous_start = _same_day_previous_year(start)
    previous_end = _same_day_previous_year(end)
    years = {today.year, year}

    def dated(rows, field, *, fallback=True):
        result = []
        for row in rows:
            record = _record_date(getattr(row, field), fallback=row.created_at if fallback else None)
            if record[0] is not None:
                if record[0] <= today:
                    years.add(record[0].year)
                result.append((record, row))
        return result

    customer_rows = views._filter_customer_management_queryset_for_crm(
        request, CrmCustomer.objects.filter(deleted_at__isnull=True, owner_user_id=actor),
    ).only("customer_id", "category_level1_id", "category_level1", "category_level2_id", "category_level2", "created_at")
    customers = list(customer_rows)
    own_customer_ids = {row.customer_id for row in customers}
    for row in customers:
        created = row.created_at.astimezone(BEIJING).date()
        if created <= today:
            years.add(created.year)

    opportunities = views._filter_opportunity_queryset_for_crm(
        request, CrmOpportunity.objects.filter(deleted_at__isnull=True, owner_user_id=actor)
        .exclude(status=DASHBOARD_FAILED_STATUS)
        .filter(Q(customer__deleted_at__isnull=True)),
    ).only("opportunity_id", "stage", "our_amount", "order_time", "contract_signing_date",
           "project_time", "expected_close_date", "created_at")
    stages = defaultdict(list)
    signed = []
    for row in opportunities:
        stage = views._normalize_opportunity_stage(row.stage, default=row.stage)
        fields = (row.order_time, row.contract_signing_date, row.project_time, row.expected_close_date)
        if stage != "已签合同":
            fields = (row.project_time, row.expected_close_date, row.order_time, row.contract_signing_date)
        value = _record_date(*fields, fallback=row.created_at)
        if value[0] and value[0] <= today:
            years.add(value[0].year)
        if stage == "已签合同":
            signed.append((value, row))
        elif stage in DASHBOARD_STAGE_ORDER:
            stages[stage].append(row.our_amount)
    funnel = [
        {"stage": stage, "count": len(stages[stage]), "amount": _sum(stages[stage])}
        for stage in DASHBOARD_STAGE_ORDER if stage != "已签合同"
    ]

    own_contracts = views._shipment_visible_contract_queryset(
        request, CrmContract.objects.filter(deleted_at__isnull=True).exclude(status="已作废"),
    ).filter(
        Q(owner_user_id=actor)
        | Q(owner_user_id="", opportunity__owner_user_id=actor)
        | Q(owner_user_id="", opportunity__isnull=True, created_by=actor),
    ).values("contract_id")
    own_contract_ids = {row["contract_id"] for row in own_contracts}
    contracts = dated(
        CrmContract.objects.filter(contract_id__in=own_contracts).only("signing_date", "contract_amount", "created_at"),
        "signing_date", fallback=False,
    )
    related_customers = set(own_customer_ids)
    contract_customer_ids = CrmContract.objects.filter(contract_id__in=own_contracts).values_list(
        "customer_id", "opportunity__customer_id",
    )
    for direct_customer_id, opportunity_customer_id in contract_customer_ids:
        related_customers.update(value for value in (direct_customer_id, opportunity_customer_id) if value)
    invoices = dated(
        CrmInvoiceApplication.objects.filter(customer_id__in=related_customers)
        .exclude(status=CrmInvoiceApplication.STATUS_VOID)
        .only("customer_id", "invoice_date", "contract_items", "total_amount", "non_contract_amount", "status", "created_at"),
        "invoice_date",
    )
    payments = dated(
        CrmPaymentRecord.objects.filter(customer_id__in=related_customers, status=CrmPaymentRecord.STATUS_RECEIVED)
        .only("customer_id", "payment_date", "contract_items", "total_amount", "non_contract_amount", "created_at"),
        "payment_date",
    )
    shipment_rows = CrmShipmentRecord.objects.filter(
        contract_id__in=own_contracts, status=CrmShipmentRecord.STATUS_ACTIVE,
    ).only("shipment_id", "shipment_date", "created_at")
    shipments = dated(shipment_rows, "shipment_date")

    expenses = []
    for expense, amount in _expenses(views, request, actor, own_contract_ids, own_customer_ids):
        value = _record_date(expense.expense_date, fallback=expense.created_at)
        if value[0] and value[0] <= today:
            years.add(value[0].year)
        expenses.append((value, expense, amount))

    visit_source = CrmVisit.objects.filter(deleted_at__isnull=True)
    own_visits = views._filter_visit_stats_queryset_for_crm(request, visit_source).filter(
        participant_query(visit_source, {actor}),
    )
    years.update(int(value) for value in own_visits.order_by().annotate(
        recorded_year=Substr("start_time", 1, 4),
    ).values_list("recorded_year", flat=True).distinct() if value and re.fullmatch(r"[0-9]{4}", value)
                 and int(value) <= today.year)
    prior_last_day = date(year, 1, 1) - timedelta(days=1)
    next_first_day = date(year + 1, 1, 1)
    visits = own_visits.filter(
        Q(start_time__startswith=f"{year:04d}")
        | Q(start_time__startswith=prior_last_day.isoformat())
        | Q(start_time__startswith=next_first_day.isoformat()),
    ).only(
        "visit_id", "customer_id", "customer_name", "visitor", "visitor_user_id",
        "participant_user_ids", "participants", "start_time",
    )

    def eligible_visits():
        for row in visits.iterator():
            try:
                visited = date.fromisoformat(visit_local_date(row.start_time))
            except ValueError:
                continue
            if visited.year == year and visited <= today:
                row.personal_dashboard_month = visited.month
                yield row

    count_by_month = defaultdict(int)
    for row in effective_visits(eligible_visits()):
        if row.visitor_user_id == actor:
            count_by_month[row.personal_dashboard_month] += 1
    last_month = today.month if year == today.year else 12
    targets = {}
    if year <= today.year:
        targets = {
            row["month"]: row["high"] if row["low"] == row["high"] else None
            for row in valid_month_records(year, {actor}).order_by().values("month").annotate(
                low=Min("required_visit_count"), high=Max("required_visit_count"),
            )
        }
    grade = _sales_grade(actor)
    reward_settings = read_business_setting(QUALITY_SETTINGS_KEY, QUALITY_SETTINGS_DEFAULT)
    rewards_by_month = defaultdict(int)
    target_rewards = {}
    if year <= today.year and reward_settings["enabled"]:
        yearly = worklog_rewards({actor}, date(year, 1, 1), date(year, last_month, monthrange(year, last_month)[1]), reward_settings)
        for row in yearly.get(actor, {}).get("days", []):
            if row["rewardCents"] is not None:
                rewards_by_month[int(row["date"][5:7])] += row["rewardCents"]
        rate = reward_settings["ratesByGrade"].get(grade)
        if rate is not None:
            factor = reward_settings["factors"]["中"]
            target_rewards = {month: (visits * rate * factor + 50) // 100 for month, visits in targets.items() if visits is not None}

    def in_date_range(rows, low, high):
        return [row for value, row in rows if _in_period(value, low, high, month)]

    signed_current = in_date_range(signed, start, end)
    signed_previous = in_date_range(signed, previous_start, previous_end) if start <= end else []
    amounts, products = _linked_mall_data([row.opportunity_id for row in signed_current + signed_previous])

    def summarize(low, high, signed_rows):
        shipment_ids = [row.shipment_id for row in in_date_range(shipments, low, high)]
        invoice_rows = in_date_range(invoices, low, high)
        expense_rows = [(row, amount) for value, row, amount in expenses if _in_period(value, low, high, month)]
        return {
            "signedAmount": _sum(
                amounts.get(row.opportunity_id, {}).get("expectedOrderTotal")
                if amounts.get(row.opportunity_id, {}).get("expectedOrderTotal") is not None else row.our_amount
                for row in signed_rows
            ),
            "grossProfit": _sum(amounts.get(row.opportunity_id, {}).get("grossProfit") for row in signed_rows),
            "salesExpenses": _sum(amount for _, amount in expense_rows),
            "contractAmount": _sum(row.contract_amount for row in in_date_range(contracts, low, high)),
            "issuedInvoiceAmount": _sum(
                _allocated_billing_amount(row, own_contract_ids, own_customer_ids) for row in invoice_rows
                if row.status == CrmInvoiceApplication.STATUS_ISSUED
            ),
            "pendingInvoiceAmount": _sum(
                _allocated_billing_amount(row, own_contract_ids, own_customer_ids) for row in invoice_rows
                if row.status == CrmInvoiceApplication.STATUS_APPLICATION
            ),
            "paymentAmount": _sum(
                _allocated_billing_amount(row, own_contract_ids, own_customer_ids)
                for row in in_date_range(payments, low, high)
            ),
            "shipmentCount": len(shipment_ids),
            "shipmentQuantity": float(CrmShipmentItem.objects.filter(shipment_id__in=shipment_ids)
                                      .aggregate(total=Sum("shipped_quantity"))["total"] or ZERO) if shipment_ids else 0,
        }

    def expense_tree(low, high):
        entries = [
            (((row.expense_type or "其他", row.expense_type or "其他"),), amount)
            for value, row, amount in expenses if _in_period(value, low, high, month)
        ]
        return {
            "tree": _tree(entries, monetary=True, expenses=True),
            "total": {"count": len(entries), "amount": _sum(amount for _, amount in entries)},
        }

    period_label = f"{year}年{month}月" if month else f"{year}年" + ("截至今日" if year == today.year else "全年")
    return JsonResponse({
        "person": {"id": actor, "name": views._current_user_name(request) or actor},
        "period": {"year": year, "month": month, "label": period_label},
        "years": sorted((value for value in years if 1900 <= value <= MAX_YEAR), reverse=True),
        "performance": {
            "current": summarize(start, end, signed_current),
            "previous": summarize(previous_start, previous_end, signed_previous) if start <= end else None,
            "previousYear": year - 1,
        },
        "funnel": funnel,
        "channels": _customer_channels(customers, start, end),
        "visits": {"monthlyComparison": {"grade": grade, "peerCount": None, "months": [
            {"month": value, "actualVisits": count_by_month[value] if year <= today.year else None,
             "targetVisits": targets.get(value), "peerVisits": None,
             "actualReward": rewards_by_month[value] / 100 if value in rewards_by_month else None,
             "targetReward": target_rewards[value] / 100 if value in target_rewards else None, "peerReward": None}
            for value in range(1, last_month + 1)
        ]}},
        "productDistribution": {
            "tree": _solution_tree(products, {row.opportunity_id for row in signed_current}),
            "previous": {"tree": _solution_tree(products, {row.opportunity_id for row in signed_previous})},
            "year": year, "previousYear": year - 1,
        },
        "expenseTree": {**expense_tree(start, end),
                        "previous": expense_tree(previous_start, previous_end) if start <= end else None},
        "commission": {"profitBase": None, "sales": None, "ownProduct": None, "profit": None, "total": None},
    })
