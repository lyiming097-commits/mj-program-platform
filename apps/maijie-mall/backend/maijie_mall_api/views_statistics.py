import hashlib
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.cache import cache
from django.db.models import OuterRef, Prefetch, Q, Subquery
from django.utils import timezone

from .api_utils import ApiError, api_view, can_manage, current_user, date_or_none, int_or_none, method, ok
from .crm_source import CrmSourceError, sync_crm_opportunities
from .models import Opportunity, Product, Solution, SolutionItem, TempProduct
from .serializers import _opportunity_owner_name, refresh_category_snapshot
from .views_sales import (
    STAGES,
    _auxiliary_solution_total,
    _classroom_count,
    _is_excel_import_item,
    _is_product_order_type,
    _local_visible_opportunity_ids,
    _solution_order_type,
)


ZERO = Decimal("0")
STATISTICS_CACHE_VERSION = "v5"
STATISTICS_CACHE_SECONDS = max(int(getattr(settings, "STATISTICS_CACHE_SECONDS", 60)), 0)
PRODUCT_RANKING_RESPONSE_LIMIT = 30
OPERATION_STATISTICS_IMPORT = "operation_statistics_import"
EXCEL_DATE_EPOCH = date(1899, 12, 30)


def _money(value):
    return float(Decimal(value or 0).quantize(Decimal("0.01")))


def _quantity(value):
    return float(Decimal(value or 0).quantize(Decimal("0.001")))


def _rate(numerator, denominator):
    denominator = Decimal(denominator or 0)
    if denominator == 0:
        return 0.0
    return float((Decimal(numerator or 0) / denominator * Decimal("100")).quantize(Decimal("0.01")))


def _parse_date_filter(request, name):
    raw_value = str(request.GET.get(name) or "").strip()
    if not raw_value:
        return None
    try:
        return date_or_none(raw_value)
    except (TypeError, ValueError):
        raise ApiError(f"{name} 日期格式无效", 422, "INVALID_DATE_RANGE")


def _statistics_date_value(value):
    if isinstance(value, datetime):
        return timezone.localdate(value) if timezone.is_aware(value) else value.date()
    if isinstance(value, date):
        return value
    normalized = str(value or "").strip()
    if not normalized:
        return None
    try:
        parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
        return timezone.localdate(parsed) if timezone.is_aware(parsed) else parsed.date()
    except ValueError:
        pass
    for pattern in ("%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(normalized, pattern).date()
        except ValueError:
            continue
    try:
        serial = Decimal(normalized)
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not serial.is_finite() or serial < 1 or serial > 100000:
        return None
    return EXCEL_DATE_EPOCH + timedelta(days=int(serial))


def _solution_statistics_date(solution):
    source_dates = []
    solution_snapshot = (
        solution.opportunity_snapshot
        if isinstance(solution.opportunity_snapshot, dict)
        else {}
    )
    solution_marker = solution_snapshot.get(OPERATION_STATISTICS_IMPORT)
    if isinstance(solution_marker, dict):
        for key in ("order_date", "business_date"):
            parsed = _statistics_date_value(solution_marker.get(key))
            if parsed:
                source_dates.append(parsed)

    for item in solution.items.all():
        snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
        marker = snapshot.get(OPERATION_STATISTICS_IMPORT)
        if not isinstance(marker, dict):
            continue
        for key in ("order_date", "business_date"):
            parsed = _statistics_date_value(marker.get(key))
            if parsed:
                source_dates.append(parsed)
        raw_cells = marker.get("raw_cells")
        if isinstance(raw_cells, dict):
            parsed = _statistics_date_value(raw_cells.get("B"))
            if parsed:
                source_dates.append(parsed)

    if source_dates:
        return min(source_dates)
    return timezone.localdate(solution.updated_at)


def _visible_opportunity_query(request, user):
    crm_snapshot_ids = None
    crm_syncing = False
    try:
        sync_result = sync_crm_opportunities(request, user, background=True)
        if isinstance(sync_result, tuple):
            crm_snapshot_ids, crm_syncing = sync_result
        else:
            crm_snapshot_ids = sync_result
    except CrmSourceError as exc:
        raise ApiError(str(exc), 502, "CRM_SOURCE_UNAVAILABLE") from exc

    query = Opportunity.objects.filter(is_deleted=False).select_related("owner", "crm_owner_override")
    if crm_snapshot_ids is not None:
        if not user.can_use_system_admin:
            local_ids = _local_visible_opportunity_ids(user, local_only=True)
            query = query.filter(Q(id__in=crm_snapshot_ids) | Q(id__in=local_ids))
    elif not can_manage(user):
        query = query.filter(id__in=_local_visible_opportunity_ids(user))
    return query, crm_syncing


def _owner_options(query):
    rows = []
    seen = set()
    values = query.order_by("owner_id", "id").values(
        "owner_id",
        "owner__auth_user_id",
        "owner__name",
        "source_opportunity_id",
        "crm_owner_override_id",
        "crm_owner_name",
    )
    for opportunity in values:
        owner_id = opportunity["owner_id"]
        if owner_id in seen or not owner_id:
            continue
        seen.add(owner_id)
        owner_name = str(opportunity["owner__name"] or "").strip() or "未分配"
        if (
            opportunity["source_opportunity_id"]
            and opportunity["crm_owner_override_id"]
            and str(opportunity["crm_owner_name"] or "").strip()
        ):
            owner_name = str(opportunity["crm_owner_name"]).strip()
        rows.append({
            "id": owner_id,
            "user_id": str(opportunity["owner__auth_user_id"] or ""),
            "name": owner_name,
        })
    return sorted(rows, key=lambda row: (row["name"], row["id"]))


def _effective_solution_unit_price(item):
    value = item.actual_factory_unit_price
    if value is None:
        value = ZERO if _is_excel_import_item(item) else item.dealer_unit_price
    if value is None:
        value = item.unit_price or ZERO
    return Decimal(value or 0)


def _snapshot_temp_product_id(snapshot):
    try:
        temp_product_id = int_or_none(snapshot.get("temp_product_id"))
    except (AttributeError, TypeError, ValueError):
        return None
    return temp_product_id if temp_product_id and temp_product_id > 0 else None


def _product_identity(item, snapshot, valid_temp_product_ids=None):
    product = item.product
    commodity = product.commodity_info if product and isinstance(product.commodity_info, dict) else {}
    commodity_id = commodity.get("id")
    temp_product_id = _snapshot_temp_product_id(snapshot) if not product else None
    if valid_temp_product_ids is not None and temp_product_id not in valid_temp_product_ids:
        temp_product_id = None
    if commodity_id:
        name = str(
            commodity.get("shortName")
            or commodity.get("short_name")
            or commodity.get("name")
            or product.name
            or snapshot.get("short_name")
            or snapshot.get("name")
            or "未命名商品"
        ).strip()
        key = f"commodity:{commodity_id}"
    elif temp_product_id:
        name = str(
            snapshot.get("short_name")
            or snapshot.get("name")
            or "未命名临时商品"
        ).strip()
        key = f"temp:{temp_product_id}"
    else:
        name = str(
            (product.name if product else "")
            or snapshot.get("short_name")
            or snapshot.get("name")
            or "未命名产品"
        ).strip()
        key = f"product:{item.product_id}" if item.product_id else (
            f"snapshot:{name.casefold()}|"
            f"{str(snapshot.get('model') or '').strip().casefold()}|"
            f"{str(snapshot.get('brand') or '').strip().casefold()}"
        )
    model = str(snapshot.get("model") or (product.model if product else "") or "").strip()
    brand = str(snapshot.get("brand") or (product.brand if product else "") or "").strip()
    detail_product_id = (
        item.product_id
        if item.product_id and product and not product.is_deleted
        else temp_product_id
    )
    detail_product_type = "product" if item.product_id and product and not product.is_deleted else (
        "temp" if temp_product_id else ""
    )
    is_representative = bool(
        commodity_id
        and (
            commodity.get("isRepresentative") is True
            or commodity.get("is_representative") is True
        )
    )
    category_path = snapshot.get("category_path")
    if isinstance(category_path, list):
        category = next((str(value).strip() for value in reversed(category_path) if str(value).strip()), "")
    else:
        category = ""
    category = category or str(snapshot.get("category_name") or snapshot.get("category") or "未分类").strip()
    return (
        key,
        name or "未命名产品",
        model,
        brand,
        category or "未分类",
        detail_product_id,
        detail_product_type,
        is_representative,
    )


def _is_rankable_product(item, snapshot):
    """Keep imported project-total placeholders out of product statistics."""
    import_metadata = snapshot.get("operation_statistics_import")
    product_name = str(snapshot.get("name") or "").strip()
    return not (
        not item.product_id
        and isinstance(import_metadata, dict)
        and product_name == "项目"
    )


def _statistics_item_snapshot(item):
    """Refresh only the current product fields consumed by statistics."""
    snapshot = dict(item.snapshot_json or {})
    product = item.product
    if not product or snapshot.get("custom_option_product"):
        return snapshot
    match_resolution = snapshot.get("manual_match_resolution")
    retained_fields = {
        str(field)
        for field in (
            match_resolution.get("retained_fields", [])
            if isinstance(match_resolution, dict)
            else []
        )
    }
    if "name" not in retained_fields:
        snapshot["name"] = product.name
    for field in ("model", "brand", "unit"):
        if field not in retained_fields:
            value = getattr(product, field, "")
            if value:
                snapshot[field] = value
    refresh_category_snapshot(snapshot, product.category)
    return snapshot


def _solution_rows(solution, valid_temp_product_ids=None):
    items = list(solution.items.all())
    is_product_business = _is_product_order_type(_solution_order_type(solution))
    rows = []
    base_cost_total = ZERO
    quantity_total = ZERO
    for item in items:
        snapshot = _statistics_item_snapshot(item)
        quantity = Decimal(item.quantity or 0)
        classroom_count = 1 if is_product_business else _classroom_count(solution, item.classroom_type)
        total_quantity = quantity * Decimal(classroom_count)
        a1_unit_price = Decimal(item.a1_unit_price if item.a1_unit_price is not None else item.cost_price or 0)
        sales_amount = _effective_solution_unit_price(item) * total_quantity
        base_cost = a1_unit_price * total_quantity
        key, name, model, brand, category, detail_product_id, detail_product_type, is_representative = _product_identity(
            item,
            snapshot,
            valid_temp_product_ids,
        )
        row = {
            "key": key,
            "name": name,
            "model": model,
            "brand": brand,
            "category": category,
            "unit": str(snapshot.get("unit") or (item.product.unit if item.product else "") or "").strip(),
            "quantity": total_quantity,
            "sales_amount": sales_amount,
            "base_cost": base_cost,
            "auxiliary_cost": ZERO,
            "is_rankable_product": _is_rankable_product(item, snapshot),
            "detail_product_id": detail_product_id,
            "detail_product_type": detail_product_type,
            "is_representative": is_representative,
        }
        rows.append(row)
        base_cost_total += base_cost
        quantity_total += total_quantity

    auxiliary_total = _auxiliary_solution_total(
        solution.auxiliary_fees,
        solution,
        solution_items=items,
    )
    if auxiliary_total > 0 and rows:
        divisor = base_cost_total if base_cost_total > 0 else quantity_total
        allocated = ZERO
        for index, row in enumerate(rows):
            if index == len(rows) - 1:
                share = auxiliary_total - allocated
            elif divisor > 0:
                weight = row["base_cost"] if base_cost_total > 0 else row["quantity"]
                share = auxiliary_total * weight / divisor
                allocated += share
            else:
                share = auxiliary_total / Decimal(len(rows))
                allocated += share
            row["auxiliary_cost"] = share
    return rows


def _bucket_granularity(start_date, end_date):
    days = max((end_date - start_date).days, 0)
    if days <= 45:
        return "day"
    if days <= 730:
        return "month"
    return "year"


def _bucket_key(value, granularity):
    if granularity == "day":
        return value.strftime("%Y-%m-%d")
    if granularity == "year":
        return value.strftime("%Y")
    return value.strftime("%Y-%m")


def _bucket_label(key, granularity):
    if granularity == "day":
        return f"{int(key[5:7])}月{int(key[8:10])}日"
    if granularity == "year":
        return f"{key}年"
    return f"{int(key[:4])}年{int(key[5:7])}月"


def _bucket_keys(start_date, end_date, granularity):
    values = []
    cursor = start_date
    while cursor <= end_date:
        values.append(_bucket_key(cursor, granularity))
        if granularity == "day":
            cursor += timedelta(days=1)
        elif granularity == "year":
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year + (1 if cursor.month == 12 else 0), 1 if cursor.month == 12 else cursor.month + 1, 1)
    return values


def _rank_rows(values, *, limit=None):
    rows = []
    for value in values:
        sales_amount = value["sales_amount"]
        cost_amount = value["cost_amount"]
        profit_amount = sales_amount - cost_amount
        row = {
            **{key: item for key, item in value.items() if key not in {"sales_amount", "cost_amount", "quantity", "project_ids"}},
            "quantity": _quantity(value.get("quantity")),
            "sales_amount": _money(sales_amount),
            "cost_amount": _money(cost_amount),
            "profit_amount": _money(profit_amount),
            "gross_margin_rate": _rate(profit_amount, sales_amount),
            "project_count": len(value.get("project_ids") or []),
        }
        rows.append(row)
    rows.sort(key=lambda row: (row["sales_amount"], row["quantity"]), reverse=True)
    return rows[:limit] if limit else rows


def _multi_metric_rank_rows(
    values,
    *,
    limit,
    metrics=("project_count", "sales_amount", "profit_amount"),
):
    rows = _rank_rows(values)
    selected = {}
    for metric in metrics:
        ranked = sorted(
            rows,
            key=lambda row: (row[metric], row["sales_amount"], row["project_count"]),
            reverse=True,
        )[:limit]
        for row in ranked:
            identity = (row.get("id"), row.get("key"), row.get("name"))
            selected[identity] = row
    return sorted(
        selected.values(),
        key=lambda row: (row["sales_amount"], row["project_count"]),
        reverse=True,
    )


def _product_ranking_rows(values):
    rows = _rank_rows(values)
    selected = {}
    for metric in ("sales_amount", "quantity", "profit_amount"):
        ranked = sorted(
            rows,
            key=lambda row: (row[metric], row["sales_amount"], row["quantity"]),
            reverse=True,
        )[:PRODUCT_RANKING_RESPONSE_LIMIT]
        for row in ranked:
            selected[row["key"]] = row
    return sorted(
        selected.values(),
        key=lambda row: (row["sales_amount"], row["quantity"]),
        reverse=True,
    )


def _statistics_cache_key(user, request):
    payload = {
        "fees_generation": cache.get("maijie-mall:statistics-fees-generation", "0"),
        "user": str(user.auth_user_id or user.pk),
        "start_date": str(request.GET.get("start_date") or ""),
        "end_date": str(request.GET.get("end_date") or ""),
        "owner_id": str(request.GET.get("owner_id") or ""),
        "order_type": str(request.GET.get("order_type") or ""),
        "stage": str(request.GET.get("stage") or ""),
    }
    digest = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return f"maijie-mall:opportunity-statistics:{STATISTICS_CACHE_VERSION}:{digest}"


@api_view
def opportunity_statistics(request):
    method(request, "GET")
    user = current_user(request)
    if not can_manage(user):
        raise ApiError("仅商城管理员可查看统计视图", 403, "FORBIDDEN")
    start_date = _parse_date_filter(request, "start_date")
    end_date = _parse_date_filter(request, "end_date")
    if start_date and end_date and start_date > end_date:
        raise ApiError("开始日期不能晚于结束日期", 422, "INVALID_DATE_RANGE")

    cache_key = _statistics_cache_key(user, request)
    force_refresh = str(request.GET.get("refresh") or "").strip().casefold() in {"1", "true", "yes"}
    if STATISTICS_CACHE_SECONDS and not force_refresh:
        cached = cache.get(cache_key)
        if isinstance(cached, dict):
            return ok(cached)

    visible_query, crm_syncing = _visible_opportunity_query(request, user)
    owner_options = _owner_options(visible_query)
    stage_values = sorted({value for value in visible_query.values_list("stage", flat=True) if value})
    order_type_values = sorted({value for value in visible_query.values_list("order_type", flat=True) if value})

    current_solution = Solution.objects.filter(
        opportunity_id=OuterRef("pk"),
        is_deleted=False,
        review_status="approved",
        version_no__gt=0,
    ).order_by("-is_current", "-version_no", "-updated_at", "-id")
    filtered_query = visible_query.annotate(
        statistics_solution_id=Subquery(current_solution.values("id")[:1]),
    )

    owner_id = int_or_none(request.GET.get("owner_id"))
    if request.GET.get("owner_id") and not owner_id:
        raise ApiError("负责人筛选值无效", 422, "INVALID_OWNER")
    if owner_id:
        filtered_query = filtered_query.filter(owner_id=owner_id)
    order_type = str(request.GET.get("order_type") or "").strip()
    if order_type:
        filtered_query = filtered_query.filter(order_type=order_type)
    stage = str(request.GET.get("stage") or "").strip()
    if stage:
        filtered_query = filtered_query.filter(stage=stage)

    solution_ids = [
        value for value in filtered_query.values_list("statistics_solution_id", flat=True) if value
    ]
    product_query = Product.objects.select_related(
        "category__parent__parent", "category__parent__parent__parent",
    ).only(
        "id", "name", "model", "brand", "unit", "commodity_info", "is_deleted",
        "installation_fee", "debugging_fee", "category_id",
        "category__id", "category__name", "category__display_order", "category__parent_id",
        "category__parent__id", "category__parent__name", "category__parent__display_order",
        "category__parent__parent_id", "category__parent__parent__id", "category__parent__parent__parent_id", "category__parent__parent__parent__id",
        "category__parent__parent__name", "category__parent__parent__display_order", "category__parent__parent__parent__name", "category__parent__parent__parent__display_order",
    )
    item_query = SolutionItem.objects.only(
        "id", "solution_id", "product_id", "snapshot_json", "quantity", "unit_price",
        "cost_price", "a1_unit_price", "dealer_unit_price", "actual_factory_unit_price",
        "classroom_type", "lineage_key",
    ).prefetch_related(Prefetch("product", queryset=product_query))
    solution_query = Solution.objects.filter(id__in=solution_ids)
    solutions = list(solution_query.select_related(
        "opportunity", "opportunity__owner", "opportunity__crm_owner_override",
    ).only(
        "id", "updated_at", "opportunity_id", "classroom_configs", "opportunity_snapshot", "auxiliary_fees",
        "opportunity__id", "opportunity__source_opportunity_id", "opportunity__customer_name",
        "opportunity__order_type", "opportunity__stage", "opportunity__owner_id",
        "opportunity__crm_owner_override_id", "opportunity__crm_owner_name",
        "opportunity__owner__id", "opportunity__owner__name",
        "opportunity__crm_owner_override__id",
    ).prefetch_related(Prefetch("items", queryset=item_query)))
    solution_dates = {
        solution.id: _solution_statistics_date(solution)
        for solution in solutions
    }
    solutions = [
        solution
        for solution in solutions
        if (not start_date or solution_dates[solution.id] >= start_date)
        and (not end_date or solution_dates[solution.id] <= end_date)
    ]

    temp_product_ids = {
        temp_product_id
        for solution in solutions
        for item in solution.items.all()
        for temp_product_id in [_snapshot_temp_product_id(item.snapshot_json)]
        if temp_product_id
    }
    valid_temp_product_ids = set(
        TempProduct.objects.filter(id__in=temp_product_ids).values_list("id", flat=True)
    )

    product_totals = {}
    owner_totals = {}
    customer_totals = {}
    category_totals = {}
    order_type_totals = {}
    stage_totals = {}
    trend_source = defaultdict(lambda: {
        "sales_amount": ZERO,
        "cost_amount": ZERO,
        "quantity": ZERO,
        "project_ids": set(),
    })
    total_sales = ZERO
    total_cost = ZERO
    total_quantity = ZERO
    project_ids = set()

    for solution in solutions:
        opportunity = solution.opportunity
        rows = _solution_rows(solution, valid_temp_product_ids)
        solution_sales = sum((row["sales_amount"] for row in rows), ZERO)
        solution_cost = sum((row["base_cost"] + row["auxiliary_cost"] for row in rows), ZERO)
        solution_quantity = sum(
            (row["quantity"] for row in rows if row["is_rankable_product"]),
            ZERO,
        )
        total_sales += solution_sales
        total_cost += solution_cost
        total_quantity += solution_quantity
        project_ids.add(opportunity.id)

        owner_key = str(opportunity.owner_id or "unassigned")
        owner_row = owner_totals.setdefault(owner_key, {
            "id": opportunity.owner_id,
            "name": _opportunity_owner_name(opportunity),
            "sales_amount": ZERO,
            "cost_amount": ZERO,
            "quantity": ZERO,
            "project_ids": set(),
        })
        customer_name = str(opportunity.customer_name or "未填写客户").strip() or "未填写客户"
        customer_row = customer_totals.setdefault(customer_name, {
            "name": customer_name,
            "sales_amount": ZERO,
            "cost_amount": ZERO,
            "quantity": ZERO,
            "project_ids": set(),
        })
        solution_order_type = str(_solution_order_type(solution) or opportunity.order_type or "未设置").strip() or "未设置"
        order_type_row = order_type_totals.setdefault(solution_order_type, {
            "name": solution_order_type,
            "sales_amount": ZERO,
            "cost_amount": ZERO,
            "quantity": ZERO,
            "project_ids": set(),
        })
        stage_key = str(opportunity.stage or "").strip()
        stage_row = stage_totals.setdefault(stage_key or "unset", {
            "key": stage_key,
            "name": dict(STAGES).get(stage_key, stage_key or "未设置"),
            "sales_amount": ZERO,
            "cost_amount": ZERO,
            "quantity": ZERO,
            "project_ids": set(),
        })
        aggregate_rows = (owner_row, customer_row, order_type_row, stage_row)
        for aggregate in aggregate_rows:
            aggregate["sales_amount"] += solution_sales
            aggregate["cost_amount"] += solution_cost
            aggregate["quantity"] += solution_quantity
            aggregate["project_ids"].add(opportunity.id)

        trend_date = solution_dates[solution.id]
        trend_row = trend_source[trend_date]
        trend_row["sales_amount"] += solution_sales
        trend_row["cost_amount"] += solution_cost
        trend_row["quantity"] += solution_quantity
        trend_row["project_ids"].add(opportunity.id)

        for row in rows:
            if not row["is_rankable_product"]:
                continue
            product = product_totals.setdefault(row["key"], {
                "key": row["key"],
                "name": row["name"],
                "model": row["model"],
                "brand": row["brand"],
                "category": row["category"],
                "unit": row["unit"],
                "detail_product_id": row["detail_product_id"],
                "detail_product_type": row["detail_product_type"],
                "sales_amount": ZERO,
                "cost_amount": ZERO,
                "quantity": ZERO,
                "project_ids": set(),
            })
            if row["detail_product_id"] and (
                row["is_representative"] or not product["detail_product_id"]
            ):
                product["detail_product_id"] = row["detail_product_id"]
                product["detail_product_type"] = row["detail_product_type"]
            product["sales_amount"] += row["sales_amount"]
            product["cost_amount"] += row["base_cost"] + row["auxiliary_cost"]
            product["quantity"] += row["quantity"]
            product["project_ids"].add(opportunity.id)
            category_row = category_totals.setdefault(row["category"], {
                "name": row["category"],
                "sales_amount": ZERO,
                "cost_amount": ZERO,
                "quantity": ZERO,
                "project_ids": set(),
            })
            category_row["sales_amount"] += row["sales_amount"]
            category_row["cost_amount"] += row["base_cost"] + row["auxiliary_cost"]
            category_row["quantity"] += row["quantity"]
            category_row["project_ids"].add(opportunity.id)

    included_dates = [solution_dates[solution.id] for solution in solutions]
    range_start = start_date or (min(included_dates) if included_dates else timezone.localdate())
    range_end = end_date or (max(included_dates) if included_dates else range_start)
    granularity = _bucket_granularity(range_start, range_end)
    trend_buckets = defaultdict(lambda: {
        "sales_amount": ZERO,
        "cost_amount": ZERO,
        "quantity": ZERO,
        "project_ids": set(),
    })
    for trend_date, value in trend_source.items():
        bucket = trend_buckets[_bucket_key(trend_date, granularity)]
        bucket["sales_amount"] += value["sales_amount"]
        bucket["cost_amount"] += value["cost_amount"]
        bucket["quantity"] += value["quantity"]
        bucket["project_ids"].update(value["project_ids"])
    trend = []
    for key in _bucket_keys(range_start, range_end, granularity):
        value = trend_buckets[key]
        profit = value["sales_amount"] - value["cost_amount"]
        trend.append({
            "key": key,
            "label": _bucket_label(key, granularity),
            "sales_amount": _money(value["sales_amount"]),
            "profit_amount": _money(profit),
            "quantity": _quantity(value["quantity"]),
            "project_count": len(value["project_ids"]),
        })

    total_profit = total_sales - total_cost
    payload = {
        "summary": {
            "project_count": len(project_ids),
            "product_count": len(product_totals),
            "quantity": _quantity(total_quantity),
            "sales_amount": _money(total_sales),
            "cost_amount": _money(total_cost),
            "profit_amount": _money(total_profit),
            "gross_margin_rate": _rate(total_profit, total_sales),
            "average_project_amount": _money(total_sales / Decimal(len(project_ids)) if project_ids else ZERO),
        },
        "trend": trend,
        "products": _product_ranking_rows(product_totals.values()),
        "owners": _rank_rows(owner_totals.values()),
        "customers": _multi_metric_rank_rows(customer_totals.values(), limit=10),
        "categories": _multi_metric_rank_rows(
            category_totals.values(),
            limit=12,
            metrics=("quantity", "sales_amount", "profit_amount"),
        ),
        "order_types": _multi_metric_rank_rows(order_type_totals.values(), limit=10),
        "stages": _multi_metric_rank_rows(stage_totals.values(), limit=20),
        "filter_options": {
            "owners": owner_options,
            "order_types": [{"value": value, "label": value} for value in order_type_values],
            "stages": [
                {"value": value, "label": dict(STAGES).get(value, value)}
                for value in stage_values
            ],
        },
        "meta": {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
            "granularity": granularity,
            "syncing": crm_syncing,
            "generated_at": timezone.now().isoformat(),
        },
    }
    if STATISTICS_CACHE_SECONDS and not crm_syncing:
        cache.set(cache_key, payload, timeout=STATISTICS_CACHE_SECONDS)
    return ok(payload)
