"""Independent public fee persistence; item snapshots remain versioned/private."""

from decimal import Decimal

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone

from .api_utils import ApiError, api_view, audit, body, current_user, ok, require_permission
from .models import Solution, SolutionAuxiliaryFees


def public_fee_state(solution):
    record = SolutionAuxiliaryFees.objects.select_related("updated_by").filter(
        repository_id=solution.repository_id,
    ).first()
    if record:
        return {
            "auxiliary_fees": record.payload, "revision": record.revision,
            "updated_at": record.updated_at.isoformat(),
            "updated_by": record.updated_by.name if record.updated_by else None,
        }
    # Old saved fees remain visible until the first independent write. Never
    # use another user's working draft as a public fallback.
    latest = Solution.objects.filter(repository_id=solution.repository_id, is_deleted=False).only("auxiliary_fees").order_by(
        "-is_current", "-version_no",
    ).first()
    return {"auxiliary_fees": (latest or solution).auxiliary_fees or {}, "revision": 0,
            "updated_at": None, "updated_by": None}


def lock_repository(solution, *, with_items=False):
    # All fee/version writers acquire the same ordered locks, including the V0
    # anchor, before touching the public record (also serializes first writes).
    # Lock the stable first row before starting the repository query. A single
    # SELECT over all rows can wait for a concurrent version writer yet retain
    # a statement snapshot that omits its newly inserted version. The second
    # query runs after the anchor lock and includes that committed version.
    Solution.objects.select_for_update().filter(
        repository_id=solution.repository_id,
    ).order_by("id").only("id").first()
    query = Solution.objects.select_for_update().filter(
        repository_id=solution.repository_id,
    ).order_by("id")
    return list(query.prefetch_related("items") if with_items else query.only("id"))


def save_public_fees(request, solution, value, revision, user):
    from .views_sales import (
        _auxiliary_solution_total, _normalize_auxiliary_fees,
        _refresh_opportunity_solution_totals, _solution_actual_factory_total,
        _is_product_order_type, _solution_order_type,
    )
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise ApiError("请读取最新辅助费用后再保存", 422, "INVALID_FEE_REVISION")
    if not isinstance(value, dict):
        raise ApiError("请提交完整的辅助费用明细", 422, "VALIDATION_ERROR")
    fees = _normalize_auxiliary_fees(value)
    if fees.get("mode") != "manual":
        raise ApiError("辅助费用请使用费用明细填写", 422, "VALIDATION_ERROR")
    if len(fees["items"]) > 1000 or sum(Decimal(str(row["amount"] or 0)) for row in fees["items"]) > Decimal("999999999999.99"):
        raise ApiError("辅助费用金额或明细数量超出范围", 422, "VALIDATION_ERROR")
    with transaction.atomic():
        versions = lock_repository(solution, with_items=True)
        active = [row for row in versions if not row.is_deleted]
        if not active:
            raise ApiError("方案不存在", 404, "NOT_FOUND")
        latest = max(active, key=lambda row: (row.is_current, row.version_no))
        if latest.review_status == "pending":
            raise ApiError("方案正在审核，暂不能修改辅助费用", 409, "IMMUTABLE_SOLUTION_VERSION")
        before = public_fee_state(latest)
        if revision != before["revision"]:
            raise ApiError("辅助费用已被其他人更新，请重新读取后再修改", 409, "AUXILIARY_FEES_CONFLICT")
        record, _ = SolutionAuxiliaryFees.objects.update_or_create(
            repository_id=solution.repository_id,
            defaults={"opportunity_id": solution.opportunity_id, "payload": fees,
                      "revision": revision + 1, "updated_by": user},
        )
        # This projection keeps existing CRM/export/statistics consumers on the
        # same public fees. Recompute only fee-dependent totals; never rewrite
        # products, matching flags, quantities or price snapshots.
        now = timezone.now()
        changed_fee_ids = []
        for row in active:
            old_total = _auxiliary_solution_total(row.auxiliary_fees, row)
            quote = _solution_actual_factory_total(row) - old_total
            new_total = _auxiliary_solution_total(fees, row)
            cost = row.a1_total + new_total
            base_amount = (row.total_amount - old_total if row.total_amount is not None else
                           quote if _is_product_order_type(_solution_order_type(row)) else
                           row.bid_adjusted_total if row.bid_price is not None else row.dealer_total)
            amount = base_amount + new_total
            margin = ((quote - cost) / quote * 100).quantize(Decimal("0.0001")) if quote else Decimal("0")
            if abs(cost) > Decimal("999999999999.99") or abs(amount) > Decimal("999999999999.99") or abs(margin) > Decimal("9999999999.9999"):
                raise ApiError("辅助费用导致方案金额超出范围", 422, "VALIDATION_ERROR")
            if row.auxiliary_fees != fees:
                changed_fee_ids.append(row.pk)
            Solution.objects.filter(pk=row.pk).update(
                auxiliary_fees=fees, total_cost=cost,
                total_amount=amount,
                # Statistics date follows the saved product version's
                # updated_at. A separate fee edit must not move its sales into
                # today's trend bucket; the public record has its own time.
                sales_margin_rate=margin,
            )
        from .solution_anomalies import invalidate_reviews
        invalidate_reviews(changed_fee_ids)
        _refresh_opportunity_solution_totals(solution.opportunity)
        # Cache keys use this generation; no broad cache clearing is needed.
        transaction.on_commit(lambda: cache.set("maijie-mall:statistics-fees-generation", now.isoformat(), None))
        audit(request, object_type="solution", object_id=solution.id, action="update_auxiliary_fees",
              before=before, after={"auxiliary_fees": fees, "revision": record.revision},
              summary="自动保存公共辅助费用")
    return public_fee_state(solution)


def public_fee_response(data, message="操作成功"):
    response = ok(data, message)
    response["Cache-Control"] = "private, no-store"
    return response


@api_view
def solution_auxiliary_fees(request, solution_id):
    from .views_sales import _crm_visible_opportunity_ids
    user = current_user(request)
    solution = Solution.objects.select_related("opportunity").filter(
        pk=solution_id, is_deleted=False,
        opportunity_id__in=_crm_visible_opportunity_ids(request, user),
    ).first()
    if not solution:
        raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
    if request.method == "GET":
        return public_fee_response(public_fee_state(solution))
    if request.method == "PUT":
        require_permission(request, "solution.edit")
        payload = body(request)
        return public_fee_response(save_public_fees(request, solution, payload.get("auxiliary_fees"),
                                   payload.get("revision"), user), "辅助费用已自动保存并共享")
    raise ApiError("请求方法不受支持", 405)


@api_view
def opportunity_auxiliary_fees(request, opportunity_id):
    from .views_sales import _crm_visible_opportunity_ids
    user = current_user(request)
    if request.method != "GET":
        raise ApiError("请求方法不受支持", 405)
    if opportunity_id not in _crm_visible_opportunity_ids(request, user):
        raise ApiError("项目不存在或无权访问", 404, "NOT_FOUND")
    # Fees alone are public even before V1 exists. No workspace name, product
    # snapshots or personal drafts are disclosed by this endpoint.
    records = SolutionAuxiliaryFees.objects.filter(
        opportunity_id=opportunity_id,
        repository_id__in=Solution.objects.filter(is_deleted=False).values("repository_id"),
    ).order_by("id")
    return public_fee_response([{"repository_id": str(row.repository_id), "auxiliary_fees": row.payload,
                "revision": row.revision} for row in records])
