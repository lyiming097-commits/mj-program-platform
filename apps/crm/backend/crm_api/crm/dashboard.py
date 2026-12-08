from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from django.utils import timezone

from ..models import CrmShipmentItem
from .visit_counting import effective_visits, visit_local_date


DASHBOARD_STAGE_ORDER = (
    "在跟线索",
    "确认商机",
    "方案渗透",
    "标前准备",
    "挂网投标",
    "中标待签",
    "待审合同",
    "已签合同",
)
DASHBOARD_FAILED_STATUS = "失败/放弃"
_YEAR_MONTH_PATTERN = re.compile(r"(?P<year>19\d{2}|20\d{2})(?:[-/.年](?P<month>\d{1,2}))?")
_FULL_DATE_PATTERN = re.compile(
    r"(?P<year>19\d{2}|20\d{2})[-/.年](?P<month>\d{1,2})[-/.月](?P<day>\d{1,2})",
)


def _decimal(value) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except Exception:
        return Decimal("0")


def _money(value) -> float:
    return float(_decimal(value).quantize(Decimal("0.01")))


def _date_parts(*values, fallback=None) -> tuple[int | None, int | None]:
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        match = _YEAR_MONTH_PATTERN.search(text)
        if not match:
            continue
        year = int(match.group("year"))
        month_text = match.group("month")
        month = int(month_text) if month_text else None
        if month is not None and not 1 <= month <= 12:
            month = None
        return year, month
    if fallback:
        value = fallback
        if isinstance(value, datetime) and timezone.is_aware(value):
            value = timezone.localtime(value)
        return int(value.year), int(value.month)
    return None, None


def _record_matches_year(year: int, *values, fallback=None) -> bool:
    record_year, _ = _date_parts(*values, fallback=fallback)
    return record_year == year


def _date_key(*values, fallback=None) -> tuple[int, int, int]:
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        match = _FULL_DATE_PATTERN.search(text)
        if not match:
            continue
        year = int(match.group("year"))
        month = int(match.group("month"))
        day = int(match.group("day"))
        if 1 <= month <= 12 and 1 <= day <= 31:
            return year, month, day
    year, month = _date_parts(*values)
    if year:
        return int(year), int(month or 0), 0
    if fallback:
        value = fallback
        if isinstance(value, datetime) and timezone.is_aware(value):
            value = timezone.localtime(value)
        return int(value.year), int(value.month), int(value.day)
    return 0, 0, 0


def _format_date_key(value: tuple[int, int, int]) -> str:
    year, month, day = value
    if not year or not month or not day:
        return ""
    return f"{year:04d}-{month:02d}-{day:02d}"


def _month_bucket(rows, value_getter) -> list[dict]:
    totals = [Decimal("0") for _ in range(12)]
    for row in rows:
        month, value = value_getter(row)
        if month and 1 <= month <= 12:
            totals[month - 1] += _decimal(value)
    return [
        {"month": index + 1, "value": _money(value)}
        for index, value in enumerate(totals)
    ]


def _count_month_bucket(rows, month_getter) -> list[dict]:
    totals = [0 for _ in range(12)]
    for row in rows:
        month = month_getter(row)
        if month and 1 <= month <= 12:
            totals[month - 1] += 1
    return [{"month": index + 1, "count": value} for index, value in enumerate(totals)]


def _department_name(item, user_label: str = "") -> str:
    rows = getattr(item, "_crm_departments", None) or []
    if rows:
        return str(rows[0].get("name") or "").strip() or "未分配部门"
    return "未分配部门" if user_label else "未分配部门"


def _visit_summary(rows) -> dict:
    rows = list(rows)
    customer_counts = defaultdict(int)
    people: dict[str, dict] = {}
    departments: dict[str, dict] = {}

    for item in rows:
        customer_name = str(item.customer_name or "").strip() or "未填写客户"
        customer_key = str(getattr(item, "customer_id", "") or "").strip() or customer_name
        customer_counts[customer_name] += 1
        date_key = _date_key(item.start_time, fallback=item.created_at)

        person_key = str(item.visitor_user_id or "").strip() or str(item.visitor or "").strip() or "__unassigned__"
        person = people.setdefault(person_key, {
            "id": person_key,
            "name": str(item.visitor or "").strip() or "未分配人员",
            "count": 0,
            "customerKeys": set(),
            "latestKey": (0, 0, 0),
        })
        person["count"] += 1
        person["customerKeys"].add(customer_key)
        if date_key > person["latestKey"]:
            person["latestKey"] = date_key

        department_name = _department_name(item, person["name"])
        department = departments.setdefault(department_name, {
            "id": department_name,
            "name": department_name,
            "count": 0,
            "customerKeys": set(),
            "latestKey": (0, 0, 0),
        })
        department["count"] += 1
        department["customerKeys"].add(customer_key)
        if date_key > department["latestKey"]:
            department["latestKey"] = date_key

    def ranking(grouped):
        result = [{
            "id": row["id"],
            "name": row["name"],
            "count": row["count"],
            "customerCount": len(row["customerKeys"]),
            "latest": _format_date_key(row["latestKey"]),
        } for row in grouped.values()]
        result.sort(key=lambda row: (-row["count"], row["name"]))
        return result[:10]

    customer_ranking = [
        {"name": name, "count": count}
        for name, count in customer_counts.items()
    ]
    customer_ranking.sort(key=lambda row: (-row["count"], row["name"]))
    return {
        "total": len(rows),
        "customerCount": len({
            str(getattr(item, "customer_id", "") or "").strip()
            or str(item.customer_name or "").strip()
            or "未填写客户"
            for item in rows
        }),
        "peopleCount": len(people),
        "customerRanking": customer_ranking[:10],
        "departmentRanking": ranking(departments),
        "personRanking": ranking(people),
        "hasData": bool(rows),
    }


def _opportunity_date_parts(item) -> tuple[int | None, int | None]:
    stage = str(getattr(item, "_dashboard_stage", None) or item.stage or "").strip()
    if stage == "已签合同":
        return _date_parts(
            item.order_time,
            item.contract_signing_date,
            item.project_time,
            item.expected_close_date,
            fallback=item.created_at,
        )
    return _date_parts(
        item.project_time,
        item.expected_close_date,
        item.order_time,
        item.contract_signing_date,
        fallback=item.created_at,
    )


def _opportunity_year(item) -> int | None:
    return _opportunity_date_parts(item)[0]


def _opportunity_month(item) -> int | None:
    return _opportunity_date_parts(item)[1]


def _ranking_rows(opportunities, key_getter, name_getter) -> list[dict]:
    grouped: dict[str, dict] = {}
    for item in opportunities:
        key = str(key_getter(item) or "").strip() or "__unassigned__"
        name = str(name_getter(item) or "").strip() or "未分配"
        row = grouped.setdefault(key, {
            "id": key,
            "name": name,
            "opportunityCount": 0,
            "signedAmount": Decimal("0"),
            "pipelineAmount": Decimal("0"),
        })
        row["opportunityCount"] += 1
        amount = _decimal(item.our_amount)
        stage = str(getattr(item, "_dashboard_stage", None) or item.stage or "").strip()
        if stage == "已签合同":
            row["signedAmount"] += amount
        else:
            row["pipelineAmount"] += amount
    result = []
    for row in grouped.values():
        signed = row.pop("signedAmount")
        pipeline = row.pop("pipelineAmount")
        result.append({
            **row,
            "signedAmount": _money(signed),
            "pipelineAmount": _money(pipeline),
            "totalAmount": _money(signed + pipeline),
        })
    result.sort(key=lambda row: (-row["signedAmount"], -row["totalAmount"], row["name"]))
    return result


def _available_years(
    current_year: int,
    opportunities,
    visits,
    contracts,
    invoices,
    payments,
    shipments,
    expenses,
) -> list[int]:
    years = {current_year}
    for item in opportunities:
        value = _opportunity_year(item)
        if value:
            years.add(value)
    dated_groups = (
        (visits, lambda item: _date_parts(item.start_time, fallback=item.created_at)[0]),
        (contracts, lambda item: _date_parts(item.signing_date, fallback=item.created_at)[0]),
        (invoices, lambda item: _date_parts(item.invoice_date, fallback=item.created_at)[0]),
        (payments, lambda item: _date_parts(item.payment_date, fallback=item.created_at)[0]),
        (shipments, lambda item: _date_parts(item.shipment_date, fallback=item.created_at)[0]),
        (expenses, lambda item: _date_parts(item.expense_date, fallback=item.created_at)[0]),
    )
    for rows, getter in dated_groups:
        for item in rows:
            value = getter(item)
            if value:
                years.add(value)
    return sorted((value for value in years if 2000 <= value <= 2100), reverse=True)


def build_crm_dashboard_payload(
    *,
    year: int,
    current_year: int,
    generated_at: str,
    scope_label: str,
    is_company_wide: bool,
    opportunities,
    customers,
    visits,
    contracts,
    invoices,
    payments,
    shipments,
    expenses,
    solution_products=(),
    solution_products_error="",
    visit_user_ids=None,
    visit_comparison_groups=(),
) -> dict:
    opportunities = list(opportunities)
    customers = list(customers)
    visible_visits = effective_visits(visits)
    visits = visible_visits if visit_user_ids is None else [
        item for item in visible_visits if item.visitor_user_id in visit_user_ids
    ]
    contracts = list(contracts)
    invoices = list(invoices)
    payments = list(payments)
    shipments = list(shipments)
    expenses = list(expenses)
    solution_products = list(solution_products)

    available_years = _available_years(
        current_year,
        opportunities,
        visits,
        contracts,
        invoices,
        payments,
        shipments,
        expenses,
    )
    if year not in available_years:
        available_years.append(year)
        available_years.sort(reverse=True)

    year_opportunities = [
        item for item in opportunities
        if _opportunity_year(item) == year
        and str(item.status or "").strip() != DASHBOARD_FAILED_STATUS
        and str(getattr(item, "_dashboard_stage", None) or item.stage or "").strip() in DASHBOARD_STAGE_ORDER
    ]
    failed_count = sum(
        1 for item in opportunities
        if _opportunity_year(item) == year and str(item.status or "").strip() == DASHBOARD_FAILED_STATUS
    )
    stage_rows = []
    for stage in DASHBOARD_STAGE_ORDER:
        rows = [
            item for item in year_opportunities
            if str(getattr(item, "_dashboard_stage", None) or item.stage or "").strip() == stage
        ]
        stage_rows.append({
            "stage": stage,
            "count": len(rows),
            "amount": _money(sum((_decimal(item.our_amount) for item in rows), Decimal("0"))),
        })

    signed_opportunities = [
        item for item in year_opportunities
        if str(getattr(item, "_dashboard_stage", None) or item.stage or "").strip() == "已签合同"
    ]
    pipeline_opportunities = [item for item in year_opportunities if item not in signed_opportunities]
    signed_project_amount = sum((_decimal(item.our_amount) for item in signed_opportunities), Decimal("0"))
    pipeline_amount = sum((_decimal(item.our_amount) for item in pipeline_opportunities), Decimal("0"))

    year_contracts = [
        item for item in contracts
        if _record_matches_year(year, item.signing_date, fallback=item.created_at)
        and str(item.status or "").strip() != "已作废"
    ]
    contract_amount = sum((_decimal(item.contract_amount) for item in year_contracts), Decimal("0"))
    year_invoices = [
        item for item in invoices
        if _record_matches_year(year, item.invoice_date, fallback=item.created_at)
        and str(item.status or "").strip() != "已作废"
    ]
    pending_invoices = [item for item in year_invoices if str(item.status or "").strip() == "申请开票"]
    issued_invoices = [item for item in year_invoices if str(item.status or "").strip() == "已开票"]
    pending_invoice_amount = sum((_decimal(item.total_amount) for item in pending_invoices), Decimal("0"))
    issued_invoice_amount = sum((_decimal(item.total_amount) for item in issued_invoices), Decimal("0"))
    year_payments = [
        item for item in payments
        if _record_matches_year(year, item.payment_date, fallback=item.created_at)
        and str(item.status or "").strip() != "已作废"
    ]
    payment_amount = sum((_decimal(item.total_amount) for item in year_payments), Decimal("0"))
    year_shipments = [
        item for item in shipments
        if _record_matches_year(year, item.shipment_date, fallback=item.created_at)
        and str(item.status or "").strip() == "有效"
    ]
    shipment_ids = [item.shipment_id for item in year_shipments]
    shipment_quantity = sum((
        _decimal(value)
        for value in CrmShipmentItem.objects.filter(
            shipment_id__in=shipment_ids,
        ).values_list("shipped_quantity", flat=True)
    ), Decimal("0")) if shipment_ids else Decimal("0")

    signed_monthly = _month_bucket(
        signed_opportunities,
        lambda item: (_opportunity_month(item), item.our_amount),
    )
    contract_monthly = _month_bucket(
        year_contracts,
        lambda item: (_date_parts(item.signing_date, fallback=item.created_at)[1], item.contract_amount),
    )

    channel_counts = defaultdict(int)
    for item in customers:
        channel_counts[str(item.category_level1 or "").strip() or "未分类"] += 1
    channel_rows = [
        {"name": name, "count": count}
        for name, count in channel_counts.items()
    ]
    channel_rows.sort(key=lambda row: (-row["count"], row["name"]))

    year_visits = [
        item for item in visits
        if _record_matches_year(year, item.start_time, fallback=item.created_at)
    ]
    visit_monthly = _count_month_bucket(
        year_visits,
        lambda item: _date_parts(item.start_time, fallback=item.created_at)[1],
    )
    try:
        reference_date = datetime.fromisoformat(str(generated_at or ""))
    except (TypeError, ValueError):
        reference_date = timezone.localtime()
    visit_comparison_counts = defaultdict(int)
    comparison_members = set().union(*(group["userIds"] for group in visit_comparison_groups))
    reference_day = reference_date.date()
    comparison_years = {group["year"] for group in visit_comparison_groups}
    for item in visible_visits:
        if item.visitor_user_id not in comparison_members:
            continue
        try:
            day = date.fromisoformat(visit_local_date(item.start_time))
        except ValueError:
            continue
        if day <= reference_day and day.year in comparison_years:
            visit_comparison_counts[item.visitor_user_id, day.year, day.month] += 1

    def visit_series(group):
        members = group["userIds"]
        series_year = group["year"]
        denominator = len(members) if group.get("average") else 1

        def month_value(month):
            total = sum(visit_comparison_counts[user_id, series_year, month] for user_id in members)
            if not members or (series_year, month) > (reference_day.year, reference_day.month):
                return None
            return round(total / denominator, 2)

        return {
            "id": group["id"],
            "year": series_year,
            "label": group["label"],
            "peopleCount": len(members),
            "unit": "次/人" if group.get("average") else "次",
            "months": [
                {"month": month, "count": month_value(month), "reward": None}
                for month in range(1, 13)
            ],
        }
    month_visits = [
        item for item in year_visits
        if _date_key(item.start_time, fallback=item.created_at)[:2]
        == (year, reference_date.month)
    ]
    day_visits = [
        item for item in month_visits
        if _date_key(item.start_time, fallback=item.created_at)[2] == reference_date.day
    ]
    visit_periods = {
        "year": _visit_summary(year_visits),
        "month": _visit_summary(month_visits),
        "day": _visit_summary(day_visits),
    }
    visit_summary = visit_periods["year"]

    selected_opportunity_ids = {item.opportunity_id for item in year_opportunities}
    product_rows = [
        row for row in solution_products
        if str(row.get("opportunityId") or "") in selected_opportunity_ids
    ]
    product_totals = defaultdict(Decimal)
    product_detail_totals: dict[str, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    product_opportunity_ids = set()
    for row in product_rows:
        category = str(row.get("categoryA") or "").strip() or "未分类"
        amount = _decimal(row.get("lineAmount"))
        product_totals[category] += amount
        product_name = str(row.get("productName") or "").strip() or "未命名产品"
        product_detail_totals[category][product_name] += amount
        product_opportunity_ids.add(str(row.get("opportunity_id") or ""))
    product_distribution = [
        {
            "name": name,
            "amount": _money(amount),
            "details": sorted(
                (
                    {"name": product_name, "amount": _money(product_amount)}
                    for product_name, product_amount in product_detail_totals[name].items()
                ),
                key=lambda row: (-row["amount"], row["name"]),
            ),
        }
        for name, amount in product_totals.items()
    ]
    product_distribution.sort(key=lambda row: (-row["amount"], row["name"]))
    product_total_amount = sum(product_totals.values(), Decimal("0"))

    department_ranking = _ranking_rows(
        year_opportunities,
        lambda item: _department_name(item, str(item.owner or "")),
        lambda item: _department_name(item, str(item.owner or "")),
    )
    person_ranking = _ranking_rows(
        year_opportunities,
        lambda item: str(item.owner_user_id or "").strip() or str(item.owner or "").strip(),
        lambda item: str(item.owner or "").strip() or "未分配业务员",
    )

    year_expenses = [
        item for item in expenses
        if _record_matches_year(year, item.expense_date, fallback=item.created_at)
    ]
    expense_type_totals = defaultdict(Decimal)
    expense_type_counts = defaultdict(int)
    expense_total = Decimal("0")
    for item in year_expenses:
        amount = _decimal(item.total_amount)
        expense_total += amount
        expense_type = str(item.expense_type or "").strip() or "其他"
        expense_type_totals[expense_type] += amount
        expense_type_counts[expense_type] += 1
    sales_expense_rows = [
        {"name": name, "amount": _money(amount), "count": expense_type_counts[name]}
        for name, amount in expense_type_totals.items()
    ]
    sales_expense_rows.sort(key=lambda row: (-row["amount"], row["name"]))

    return {
        "year": year,
        "currentYear": current_year,
        "availableYears": available_years,
        "generatedAt": generated_at,
        "scope": {
            "label": scope_label,
            "isCompanyWide": bool(is_company_wide),
        },
        "annualPerformance": {
            "pipelineAmount": _money(pipeline_amount),
            "pipelineCount": len(pipeline_opportunities),
            "signedProjectAmount": _money(signed_project_amount),
            "signedProjectCount": len(signed_opportunities),
            "contractLedgerAmount": _money(contract_amount),
            "contractLedgerCount": len(year_contracts),
            "pendingInvoiceAmount": _money(pending_invoice_amount),
            "pendingInvoiceCount": len(pending_invoices),
            "issuedInvoiceAmount": _money(issued_invoice_amount),
            "issuedInvoiceCount": len(issued_invoices),
            "paymentAmount": _money(payment_amount),
            "paymentCount": len(year_payments),
            "shipmentCount": len(year_shipments),
            "shipmentQuantity": _money(shipment_quantity),
            "signedMonthly": signed_monthly,
            "contractMonthly": contract_monthly,
        },
        "funnel": {
            "stages": stage_rows,
            "totalAmount": _money(pipeline_amount + signed_project_amount),
            "totalCount": len(year_opportunities),
            "excludedFailedCount": failed_count,
        },
        "channels": {
            "totalCustomers": len(customers),
            "rows": channel_rows,
            "hasData": bool(customers),
        },
        "visits": {
            **visit_summary,
            "monthly": visit_monthly,
            "periods": visit_periods,
            "monthlyComparison": [visit_series(group) for group in visit_comparison_groups],
        },
        "products": {
            "rows": product_distribution,
            "totalAmount": _money(product_total_amount),
            "opportunityCount": len(product_opportunity_ids),
            "opportunityCoverage": (
                round(len(product_opportunity_ids) / len(year_opportunities) * 100, 1)
                if year_opportunities else 0
            ),
            "hasData": bool(product_rows),
            "message": str(solution_products_error or ""),
        },
        "periodExpenses": {
            "available": False,
            "totalAmount": 0,
            "recordCount": 0,
            "rows": [],
            "hasData": False,
            "message": "当前 CRM 尚无公司期间费用数据源",
        },
        "salesExpenses": {
            "available": True,
            "totalAmount": _money(expense_total),
            "recordCount": len(year_expenses),
            "rows": sales_expense_rows,
            "hasData": bool(sales_expense_rows),
        },
        "departmentPerformance": {
            "rows": department_ranking[:10],
            "hasData": bool(department_ranking),
        },
        "personPerformance": {
            "rows": person_ranking[:10],
            "hasData": bool(person_ranking),
        },
        "commission": {
            "available": False,
            "hasData": False,
            "message": "当前 CRM 尚无已确认的提成规则与结算数据源",
        },
        "sourceCoverage": {
            "opportunities": len(year_opportunities),
            "customers": len(customers),
            "visits": len(year_visits),
            "products": len(product_rows),
            "contracts": len(year_contracts),
            "invoices": len(year_invoices),
            "payments": len(year_payments),
            "shipments": len(year_shipments),
            "expenses": len(year_expenses),
        },
    }
