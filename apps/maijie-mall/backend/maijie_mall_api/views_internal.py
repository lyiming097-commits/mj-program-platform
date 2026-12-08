from __future__ import annotations

import copy
import ipaddress
import json
import logging
import mimetypes
import uuid
from decimal import Decimal
from functools import wraps
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.db import models, transaction
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt

from .models import AppUser, AuditLog, Opportunity, Product, Solution, SolutionItem, TempProductConversionRequest
from .opportunity_matching import (
    canonical_crm_opportunity_for_legacy_alias,
    is_legacy_excel_crm_source,
)
from .service_auth import InternalServiceAuthError, validate_internal_service_request
from .serializers import product_out, solution_item_out, solution_out
from .task_sync import close_conversion_task
from .solution_anomalies import (
    PRICING_ANOMALIES as CRM_PRICING_ANOMALIES,
    ANOMALY_LABELS as CRM_PRICING_ANOMALY_LABELS,
    solution_pricing_anomalies,
    review_is_effective,
    review_matches_current_version, role_notes, role_notes_summary, review_has_notes, review_output,
)


CONVERSION_INTERNAL_SERVICES = ("product-archive-backend",)
CRM_INTERNAL_SERVICES = ("crm-backend",)
CONVERSION_STATUSES = {"pending", "approved", "rejected"}
logger = logging.getLogger(__name__)


class InternalApiError(RuntimeError):
    def __init__(self, message, status=400, code="INVALID_REQUEST"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def _trace_id(request):
    return str(request.META.get("HTTP_X_REQUEST_ID") or "").strip()[:64] or uuid.uuid4().hex


def _success(request, data, status=200):
    return JsonResponse({
        "ok": True,
        "data": data,
        "requestId": request.internal_request_id,
    }, status=status)


def _failure(message, status, code, request_id):
    return JsonResponse({
        "ok": False,
        "code": code,
        "error": message,
        "requestId": request_id,
    }, status=status)


def _internal_api_view(view, *, allowed_services):
    @wraps(view)
    @csrf_exempt
    def wrapped(request, *args, **kwargs):
        trace_id = _trace_id(request)
        request.META["HTTP_X_REQUEST_ID"] = trace_id
        request.internal_request_id = trace_id
        try:
            request.internal_service = validate_internal_service_request(
                request,
                allowed_services=allowed_services,
            )
            return view(request, *args, **kwargs)
        except InternalServiceAuthError as exc:
            return _failure(
                str(exc),
                exc.status_code,
                exc.code,
                exc.request_id or trace_id,
            )
        except InternalApiError as exc:
            return _failure(exc.message, exc.status, exc.code, trace_id)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            return _failure(str(exc) or "Invalid request", 422, "VALIDATION_ERROR", trace_id)
        except Exception:
            logger.exception("Unhandled internal Mall API error: %s %s", request.method, request.path)
            return _failure(
                "Internal server error",
                500,
                "INTERNAL_SERVER_ERROR",
                trace_id,
            )
    return wrapped


def internal_api_view(view):
    return _internal_api_view(view, allowed_services=CONVERSION_INTERNAL_SERVICES)


def internal_crm_api_view(view):
    return _internal_api_view(view, allowed_services=CRM_INTERNAL_SERVICES)


def _json_body(request):
    if not request.body:
        return {}
    try:
        value = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InternalApiError("Request body must be a JSON object", 400, "INVALID_JSON") from exc
    if not isinstance(value, dict):
        raise InternalApiError("Request body must be a JSON object", 400, "INVALID_JSON")
    return value


def _iso(value):
    return value.isoformat() if value else None


def _request_output(item, *, include_snapshot=True, idempotent=False):
    snapshot = copy.deepcopy(item.snapshot or {})
    media = snapshot.get("media") if isinstance(snapshot, dict) else None
    if isinstance(media, list):
        for index, entry in enumerate(media):
            if not isinstance(entry, dict):
                continue
            media_index = entry.get("index", index)
            entry["downloadPath"] = (
                f"/api/internal/maijie-mall/v1/product-conversion-requests/"
                f"{item.request_id}/media/{media_index}"
            )
    result = {
        "requestId": str(item.request_id),
        "tempProductId": item.temp_product_id,
        "revision": item.revision,
        "status": item.status,
        "submission": {
            "note": item.submission_note,
            "submittedAt": _iso(item.submitted_at),
            "submitter": {
                "userId": item.submitted_user_id,
                "name": item.submitted_user_name,
            },
        },
        "decision": None,
        "createdAt": _iso(item.created_at),
        "updatedAt": _iso(item.updated_at),
    }
    if include_snapshot:
        result["snapshot"] = snapshot
    if item.status in {"approved", "rejected"}:
        result["decision"] = {
            "decision": item.status,
            "note": item.review_note,
            "reviewer": {
                "userId": item.reviewer_user_id,
                "name": item.reviewer_name,
                "actorUserId": item.reviewer_actor_user_id,
                "actorName": item.reviewer_actor_name,
            },
            "archiveProduct": item.archive_product or None,
            "decidedAt": _iso(item.decided_at),
        }
    if idempotent:
        result["idempotent"] = True
    return result


def _conversion_request(request_id, *, lock=False):
    query = TempProductConversionRequest.objects.select_related("temp_product")
    if lock:
        query = query.select_for_update()
    item = query.filter(request_id=request_id).first()
    if item is None:
        raise InternalApiError(
            "Product conversion request not found",
            404,
            "CONVERSION_REQUEST_NOT_FOUND",
        )
    return item


def _list_requests(request):
    status = str(request.GET.get("status") or "pending").strip().lower()
    if status != "all" and status not in CONVERSION_STATUSES:
        raise InternalApiError("Invalid conversion status", 422, "INVALID_CONVERSION_STATUS")
    try:
        cursor = max(int(request.GET.get("cursor") or 0), 0)
        limit = min(max(int(request.GET.get("limit") or 50), 1), 200)
    except (TypeError, ValueError) as exc:
        raise InternalApiError("cursor and limit must be integers", 422, "INVALID_PAGINATION") from exc
    query = TempProductConversionRequest.objects.select_related("temp_product").filter(id__gt=cursor)
    if status == "all":
        query = query.filter(status__in=CONVERSION_STATUSES)
    else:
        query = query.filter(status=status)
    if status == "pending":
        # During the integration window the legacy Mall review page still
        # exists. Never offer Product Archive a request already resolved by
        # that legacy path.
        query = query.filter(
            temp_product__conversion_status="pending",
            temp_product__converted=False,
        )
    updated_after = str(request.GET.get("updated_after") or request.GET.get("updatedAfter") or "").strip()
    if updated_after:
        parsed = parse_datetime(updated_after)
        if parsed is None:
            raise InternalApiError("updatedAfter must be an ISO-8601 timestamp", 422, "INVALID_UPDATED_AFTER")
        if timezone.is_naive(parsed):
            parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
        query = query.filter(updated_at__gt=parsed)
    rows = list(query.order_by("id")[:limit + 1])
    has_more = len(rows) > limit
    rows = rows[:limit]
    return _success(request, {
        "items": [_request_output(item) for item in rows],
        "nextCursor": str(rows[-1].id) if has_more and rows else None,
    })


def _media_source(item, media_index):
    snapshot = item.snapshot or {}
    media = snapshot.get("media") if isinstance(snapshot, dict) else None
    if not isinstance(media, list):
        raise InternalApiError("Conversion request media not found", 404, "CONVERSION_MEDIA_NOT_FOUND")
    for index, entry in enumerate(media):
        if not isinstance(entry, dict):
            continue
        try:
            entry_index = int(entry.get("index", index))
        except (TypeError, ValueError):
            continue
        if entry_index == media_index:
            return str(entry.get("sourceUrl") or "").strip()
    raise InternalApiError("Conversion request media not found", 404, "CONVERSION_MEDIA_NOT_FOUND")


def _serve_media(request_id, media_index):
    item = _conversion_request(request_id)
    source_url = _media_source(item, media_index)
    source_path = unquote(urlsplit(source_url).path)
    media_prefix = str(settings.MEDIA_URL or "/maijie-mall-media/")
    if not media_prefix.startswith("/"):
        media_prefix = f"/{media_prefix}"
    if not media_prefix.endswith("/"):
        media_prefix = f"{media_prefix}/"
    if not source_path.startswith(media_prefix):
        raise InternalApiError(
            "Only Mall-managed media can be downloaded through this endpoint",
            409,
            "CONVERSION_MEDIA_NOT_LOCAL",
        )
    relative_path = source_path[len(media_prefix):].lstrip("/")
    root = Path(settings.MEDIA_ROOT).resolve()
    candidate = (root / relative_path).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        raise InternalApiError("Conversion request media not found", 404, "CONVERSION_MEDIA_NOT_FOUND")
    content_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
    return FileResponse(candidate.open("rb"), content_type=content_type, filename=candidate.name)


def _required_text(value, field, max_length):
    text = str(value or "").strip()
    if not text:
        raise InternalApiError(f"{field} is required", 422, "REVIEWER_REQUIRED")
    if len(text) > max_length:
        raise InternalApiError(f"{field} is too long", 422, "VALIDATION_ERROR")
    return text


def _normalize_decision(payload):
    try:
        revision = int(payload.get("revision"))
    except (TypeError, ValueError) as exc:
        raise InternalApiError("revision is required", 422, "REVISION_REQUIRED") from exc
    decision = str(payload.get("decision") or "").strip().lower()
    if decision not in {"approved", "rejected"}:
        raise InternalApiError("decision must be approved or rejected", 422, "INVALID_DECISION")
    reviewer = payload.get("reviewer")
    if not isinstance(reviewer, dict):
        raise InternalApiError("reviewer is required", 422, "REVIEWER_REQUIRED")
    normalized_reviewer = {
        "userId": _required_text(reviewer.get("userId"), "reviewer.userId", 128),
        "name": _required_text(reviewer.get("name"), "reviewer.name", 80),
        "actorUserId": str(reviewer.get("actorUserId") or "").strip()[:128],
        "actorName": str(reviewer.get("actorName") or "").strip()[:80],
    }
    note = str(payload.get("note") or "").strip()
    archive_product = payload.get("archiveProduct")
    if decision == "approved":
        if not isinstance(archive_product, dict):
            raise InternalApiError(
                "archiveProduct.id is required for approval",
                422,
                "ARCHIVE_PRODUCT_ID_REQUIRED",
            )
        try:
            archive_product_id = int(archive_product.get("id"))
        except (TypeError, ValueError) as exc:
            raise InternalApiError(
                "archiveProduct.id is required for approval",
                422,
                "ARCHIVE_PRODUCT_ID_REQUIRED",
            ) from exc
        if archive_product_id <= 0:
            raise InternalApiError(
                "archiveProduct.id is required for approval",
                422,
                "ARCHIVE_PRODUCT_ID_REQUIRED",
            )
        normalized_archive_product = copy.deepcopy(archive_product)
        normalized_archive_product["id"] = archive_product_id
    else:
        if not note:
            raise InternalApiError("note is required for rejection", 422, "REVIEW_NOTE_REQUIRED")
        archive_product_id = None
        normalized_archive_product = None
    return {
        "revision": revision,
        "decision": decision,
        "reviewer": normalized_reviewer,
        "note": note,
        "archiveProduct": normalized_archive_product,
    }, archive_product_id


def _same_terminal_decision(item, payload, archive_product_id):
    if item.status != payload["decision"]:
        return False
    if item.status == "approved":
        return item.archive_product_id == archive_product_id
    return item.status == "rejected"


def _crm_opportunity_ids(payload):
    raw_ids = payload.get("opportunityIds")
    if not isinstance(raw_ids, list):
        raise InternalApiError("opportunityIds must be an array", 422, "INVALID_OPPORTUNITY_IDS")
    if len(raw_ids) > 500:
        raise InternalApiError("At most 500 opportunityIds are allowed", 422, "TOO_MANY_OPPORTUNITY_IDS")

    result = []
    seen = set()
    for raw_id in raw_ids:
        if not isinstance(raw_id, (str, int)) or isinstance(raw_id, bool):
            raise InternalApiError("opportunityIds contains an invalid value", 422, "INVALID_OPPORTUNITY_IDS")
        opportunity_id = str(raw_id).strip()
        if not opportunity_id or len(opportunity_id) > 64:
            raise InternalApiError("opportunityIds contains an invalid value", 422, "INVALID_OPPORTUNITY_IDS")
        if opportunity_id in seen:
            continue
        seen.add(opportunity_id)
        result.append(opportunity_id)
    return result


def _legacy_crm_amount_aliases(opportunity_ids):
    legacy_by_source = {
        row.source_opportunity_id: row
        for row in Opportunity.objects.filter(
            source_opportunity_id__in=[
                source_id for source_id in opportunity_ids
                if is_legacy_excel_crm_source(source_id)
            ],
            is_deleted=True,
        ).select_related("owner")
    }
    if not legacy_by_source:
        return {}

    names = {row.name for row in legacy_by_source.values()}
    customer_names = {row.customer_name for row in legacy_by_source.values()}
    candidates_by_identity = {}
    for candidate in Opportunity.objects.filter(
        name__in=names,
        customer_name__in=customer_names,
        source_opportunity_id__isnull=False,
        is_deleted=False,
    ).select_related("owner"):
        candidates_by_identity.setdefault(
            (candidate.name, candidate.customer_name), [],
        ).append(candidate)

    aliases = {}
    for source_id, legacy in legacy_by_source.items():
        canonical = canonical_crm_opportunity_for_legacy_alias(
            legacy,
            candidates_by_identity.get((legacy.name, legacy.customer_name), []),
        )
        if canonical is not None:
            aliases[source_id] = canonical
    return aliases


def _money(value):
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _current_solution_amount_breakdowns(opportunity_ids):
    from .solution_admin_prices import effective_unit_price
    # Import the established sales calculation helpers lazily so the internal
    # API follows the solution editor's product ownership and price fallbacks.
    from .views_sales import (
        _auxiliary_solution_total,
        _classroom_count,
        _is_excel_import_item,
        _is_product_order_type,
        _product_ownership_from_brand,
        _solution_item_effective_brand,
        _solution_order_type,
    )

    breakdowns = {}
    solutions = (
        Solution.objects.filter(
            opportunity_id__in=opportunity_ids,
            is_deleted=False,
            review_status="approved",
            is_current=True,
        )
        .select_related("opportunity", "anomaly_review")
        .prefetch_related("items__product")
        .order_by("pk")
    )
    for solution in solutions:
        order_type = _solution_order_type(solution)
        is_product_sales = _is_product_order_type(order_type)
        solution_items = list(solution.items.all())
        anomaly_review_effective = review_is_effective(solution, solution_items)
        solution_totals = {
            "quote_total": Decimal("0"),
            "own_product_amount": Decimal("0"),
            "cooperative_product_amount": Decimal("0"),
            "a1_total": Decimal("0"),
            "a0_total": Decimal("0"),
            "bom_total": Decimal("0"),
            "own_product_a1_total": Decimal("0"),
            "auxiliary_fee_total": Decimal("0"),
            "order_types": {order_type} if order_type else set(),
            "pricing_anomaly_codes": set(),
        }
        for item in solution_items:
            quantity = Decimal(str(item.quantity or 0))
            classroom_count = 1 if is_product_sales else _classroom_count(solution, item.classroom_type)
            multiplier = quantity * Decimal(str(classroom_count))

            a1_unit_price = item.a1_unit_price
            if a1_unit_price is None:
                a1_unit_price = item.cost_price or Decimal("0")
            quote_unit_price = item.actual_factory_unit_price
            if quote_unit_price is None:
                quote_unit_price = Decimal("0") if _is_excel_import_item(item) else item.dealer_unit_price
            if quote_unit_price is None:
                quote_unit_price = item.unit_price or Decimal("0")

            a1_amount = Decimal(str(a1_unit_price)) * multiplier
            quote_amount = Decimal(str(quote_unit_price)) * multiplier
            is_own_product = (
                _product_ownership_from_brand(_solution_item_effective_brand(item)) == "自有"
            )
            solution_totals["a1_total"] += a1_amount
            for price_field in ("a0", "bom"):
                solution_totals[f"{price_field}_total"] += (
                    effective_unit_price(item, f"{price_field}_unit_price") or Decimal("0")
                ) * multiplier
            solution_totals["quote_total"] += quote_amount
            if is_own_product:
                solution_totals["own_product_amount"] += quote_amount
                solution_totals["own_product_a1_total"] += a1_amount
            else:
                solution_totals["cooperative_product_amount"] += quote_amount

        solution_totals["auxiliary_fee_total"] = _auxiliary_solution_total(
            solution.auxiliary_fees,
            solution,
            solution_items=solution_items,
        )
        if not anomaly_review_effective:
            solution_totals["pricing_anomaly_codes"].update(
                code
                for anomaly in solution_pricing_anomalies(solution, solution_items)
                for code in anomaly["codes"]
            )

        totals = breakdowns.setdefault(solution.opportunity_id, {
            "has_current_solution": False,
            "quote_total": Decimal("0"),
            "own_product_amount": Decimal("0"),
            "cooperative_product_amount": Decimal("0"),
            "a1_total": Decimal("0"),
            "a0_total": Decimal("0"),
            "bom_total": Decimal("0"),
            "own_product_a1_total": Decimal("0"),
            "auxiliary_fee_total": Decimal("0"),
            "order_types": set(),
            "has_product_sales": False,
            "pricing_anomaly_codes": set(),
            "pricing_anomaly_reviews": [],
        })
        review = getattr(solution, "anomaly_review", None)
        if review_has_notes(review):
            totals["pricing_anomaly_reviews"].append({
                "solutionId": solution.id,
                "solutionName": solution.name,
                "projectName": solution.opportunity.name,
                "reason": role_notes_summary(role_notes(review)) if review.historical_role_notes else review.reason.strip(),
                "roleNotes": role_notes(review),
                "historicalRoleNotes": review_output(review, anomaly_review_effective,
                    review_matches_current_version(solution, solution_items))["historicalRoleNotes"],
                "status": (
                    "revoked" if review.revoked_at
                    else "confirmed_normal" if anomaly_review_effective
                    else "pending" if review_matches_current_version(solution, solution_items)
                    else "invalidated"
                ),
            })
        totals["has_current_solution"] = True
        if "navigation_solution" not in totals or _solution_rank(solution) > _solution_rank(totals["navigation_solution"]):
            totals["navigation_solution"] = solution
        for field in (
            "quote_total",
            "own_product_amount",
            "cooperative_product_amount",
            "a1_total",
            "a0_total", "bom_total",
            "own_product_a1_total",
            "auxiliary_fee_total",
        ):
            totals[field] += solution_totals[field]
        totals["order_types"].update(solution_totals["order_types"])
        totals["has_product_sales"] = totals["has_product_sales"] or is_product_sales
        totals["pricing_anomaly_codes"].update(solution_totals["pricing_anomaly_codes"])

    # Superseded decisions remain available for traceability, but never exempt
    # the current version from pricing checks. Only follow a current repository.
    current_repositories = {row.repository_id: row for row in solutions}
    historical_reviews = Solution.objects.filter(
        repository_id__in=current_repositories,
        is_current=False,
        is_deleted=False,
        anomaly_review__isnull=False,
    ).select_related("opportunity", "anomaly_review").order_by("pk")
    for previous in historical_reviews:
        current = current_repositories[previous.repository_id]
        if previous.opportunity_id != current.opportunity_id:
            continue
        review = previous.anomaly_review
        if not review_has_notes(review):
            continue
        breakdowns[current.opportunity_id].setdefault("pricing_anomaly_review_history", []).append({
            "solutionId": previous.id,
            "solutionName": f"{previous.name}（第{previous.version_no}版）",
            "projectName": previous.opportunity.name,
            "reason": role_notes_summary(role_notes(review)) if review.historical_role_notes else review.reason.strip(),
            "roleNotes": role_notes(review),
            "historicalRoleNotes": review_output(review, False)["historicalRoleNotes"],
            "status": "revoked" if review.revoked_at else "invalidated",
        })

    # A public fee may exist before the first product version is saved. Return
    # that fee independently, without publishing the private workspace or
    # pretending its product quote/costs have been approved.
    from .models import SolutionAuxiliaryFees
    fee_only_records = SolutionAuxiliaryFees.objects.filter(
        opportunity_id__in=opportunity_ids,
        repository_id__in=Solution.objects.filter(is_deleted=False).values("repository_id"),
    ).exclude(repository_id__in=current_repositories)
    for record in fee_only_records:
        totals = breakdowns.setdefault(record.opportunity_id, {
            "has_current_solution": False, "quote_total": Decimal("0"),
            "own_product_amount": Decimal("0"), "cooperative_product_amount": Decimal("0"),
            "a1_total": Decimal("0"), "a0_total": Decimal("0"), "bom_total": Decimal("0"),
            "own_product_a1_total": Decimal("0"), "auxiliary_fee_total": Decimal("0"),
            "order_types": set(), "has_product_sales": False,
            "pricing_anomaly_codes": set(), "pricing_anomaly_reviews": [],
        })
        totals["has_public_fees"] = True
        totals["auxiliary_fee_total"] += _auxiliary_solution_total(record.payload)

    for totals in breakdowns.values():
        for field in (
            "quote_total",
            "own_product_amount",
            "cooperative_product_amount",
            "a1_total",
            "a0_total", "bom_total",
            "own_product_a1_total",
            "auxiliary_fee_total",
        ):
            totals[field] = _money(totals[field])
    return breakdowns


def _crm_amount_output(opportunity_id, opportunities, breakdowns):
    quote_total = Decimal("0")
    own_product_a1_total = Decimal("0")
    has_quote_total = False
    has_own_product_a1_total = False
    has_current_solution = False
    breakdown_complete = True
    detail_totals = {
        "quote_total": Decimal("0"),
        "own_product_amount": Decimal("0"),
        "cooperative_product_amount": Decimal("0"),
        "a1_total": Decimal("0"),
        "a0_total": Decimal("0"),
        "bom_total": Decimal("0"),
        "auxiliary_fee_total": Decimal("0"),
    }
    order_types = set()
    has_product_sales = False
    pricing_anomaly_codes = set()
    pricing_anomaly_reviews = []
    pricing_anomaly_review_history = []
    public_fees_available = False

    for opportunity in opportunities:
        totals = breakdowns.get(opportunity.id)
        if totals and totals.get("has_public_fees"):
            public_fees_available = True
            if not totals["has_current_solution"]:
                detail_totals["auxiliary_fee_total"] += totals["auxiliary_fee_total"]
        if totals and totals["has_current_solution"]:
            has_current_solution = True
            has_quote_total = True
            has_own_product_a1_total = True
            quote_total += totals["quote_total"]
            own_product_a1_total += totals["own_product_a1_total"]
            for field in detail_totals:
                detail_totals[field] += totals[field]
            order_types.update(totals["order_types"])
            has_product_sales = has_product_sales or totals["has_product_sales"]
            pricing_anomaly_codes.update(totals["pricing_anomaly_codes"])
            pricing_anomaly_reviews.extend(totals["pricing_anomaly_reviews"])
            pricing_anomaly_review_history.extend(totals.get("pricing_anomaly_review_history", []))
            continue

        # Preserve the original two projected values for legacy rows that do
        # not expose a current solution. Their detailed split is unknowable, so
        # the new breakdown fields intentionally remain unavailable.
        if opportunity.solution_amount is not None:
            quote_total += opportunity.solution_amount
            has_quote_total = True
            breakdown_complete = False
        if opportunity.own_product_a1_total is not None:
            own_product_a1_total += opportunity.own_product_a1_total
            has_own_product_a1_total = True
            breakdown_complete = False
        if opportunity.order_type:
            order_types.add(opportunity.order_type)

    breakdown_complete = breakdown_complete and has_current_solution
    quote_value = _money(quote_total) if has_quote_total else None
    own_a1_value = _money(own_product_a1_total) if has_own_product_a1_total else None
    order_type = None
    if len(order_types) == 1:
        order_type = next(iter(order_types))
    elif len(order_types) > 1:
        order_type = "混合"

    ordered_anomaly_codes = [
        code for code, _label in CRM_PRICING_ANOMALIES
        if code in pricing_anomaly_codes
    ]

    result = {
        "sourceOpportunityId": opportunity_id,
        "orderType": order_type,
        "breakdownComplete": breakdown_complete,
        "expectedOrderTotal": float(quote_value) if quote_value is not None else None,
        # Kept as the compatibility name consumed by the current CRM client.
        "salespersonQuoteTotal": float(quote_value) if quote_value is not None else None,
        "ownProductAmount": None,
        "cooperativeProductAmount": None,
        "a1Total": None,
        "a0Total": None,
        "bomTotal": None,
        "auxiliaryFeeApplicable": None,
        "auxiliaryFeeTotal": None,
        "grossProfit": None,
        "grossMarginRate": None,
        "hasPricingAnomaly": bool(ordered_anomaly_codes),
        "pricingAnomalyCodes": ordered_anomaly_codes,
        "pricingAnomalyReasons": [
            CRM_PRICING_ANOMALY_LABELS[code] for code in ordered_anomaly_codes
        ],
        "pricingAnomalyReviews": pricing_anomaly_reviews,
        # Deprecated compatibility value; this is a cost subtotal, not the
        # self-owned product amount requested by the CRM card.
        "ownProductA1Total": float(own_a1_value) if own_a1_value is not None else None,
    }
    # Reuse the already-loaded approved versions; navigation must not serialize
    # every product just to discover an address. A project with no approved
    # version still opens its existing solution workspace, without creating one.
    navigation_solution = max(
        (breakdowns[row.id]["navigation_solution"] for row in opportunities
         if breakdowns.get(row.id, {}).get("navigation_solution") is not None),
        key=_solution_rank,
        default=None,
    )
    navigation_project = (
        navigation_solution.opportunity if navigation_solution is not None
        else _crm_primary_opportunity(opportunity_id, opportunities)
    )
    result["projectDetailUrl"] = _crm_project_detail_url(navigation_project.id, navigation_solution)
    if pricing_anomaly_review_history:
        result["pricingAnomalyReviewHistory"] = pricing_anomaly_review_history
    if not breakdown_complete:
        if public_fees_available:
            result["auxiliaryFeeApplicable"] = True
            result["auxiliaryFeeTotal"] = float(_money(detail_totals["auxiliary_fee_total"]))
        return result

    expected_total = _money(detail_totals["quote_total"])
    own_product_amount = _money(detail_totals["own_product_amount"])
    cooperative_product_amount = _money(detail_totals["cooperative_product_amount"])
    a1_total = _money(detail_totals["a1_total"])
    auxiliary_total = _money(detail_totals["auxiliary_fee_total"])
    gross_profit = _money(expected_total - a1_total - auxiliary_total)
    gross_margin_rate = (
        (gross_profit / expected_total * Decimal("100")).quantize(Decimal("0.0001"))
        if expected_total != 0
        else Decimal("0")
    )
    result.update({
        "expectedOrderTotal": float(expected_total),
        "salespersonQuoteTotal": float(expected_total),
        "ownProductAmount": float(own_product_amount),
        "cooperativeProductAmount": float(cooperative_product_amount),
        "a1Total": float(a1_total),
        "a0Total": float(_money(detail_totals["a0_total"])),
        "bomTotal": float(_money(detail_totals["bom_total"])),
        "auxiliaryFeeApplicable": True,
        "auxiliaryFeeTotal": float(auxiliary_total),
        "grossProfit": float(gross_profit),
        "grossMarginRate": float(gross_margin_rate),
        "ownProductA1Total": float(_money(own_product_a1_total)),
    })
    return result


def _crm_opportunity_groups(opportunity_ids):
    requested_ids = set(opportunity_ids)
    groups = {opportunity_id: [] for opportunity_id in opportunity_ids}
    matched_ids = set()
    rows = list(Opportunity.objects.filter(
        models.Q(source_opportunity_id__in=opportunity_ids)
        | models.Q(linked_crm_opportunity_id__in=opportunity_ids),
        is_deleted=False,
    ))
    for row in rows:
        candidate_ids = {
            str(row.source_opportunity_id or "").strip(),
            str(row.linked_crm_opportunity_id or "").strip(),
        }
        for opportunity_id in candidate_ids & requested_ids:
            groups[opportunity_id].append(row)
            matched_ids.add(opportunity_id)

    aliases = _legacy_crm_amount_aliases([
        source_id for source_id in opportunity_ids if source_id not in matched_ids
    ])
    if aliases:
        canonical_source_ids = {
            str(opportunity.source_opportunity_id or "").strip()
            for opportunity in aliases.values()
            if str(opportunity.source_opportunity_id or "").strip()
        }
        canonical_rows = list(Opportunity.objects.filter(
            models.Q(id__in={opportunity.id for opportunity in aliases.values()})
            | models.Q(linked_crm_opportunity_id__in=canonical_source_ids),
            is_deleted=False,
        ))
        rows_by_canonical_id = {}
        for row in canonical_rows:
            canonical_id = str(row.linked_crm_opportunity_id or row.source_opportunity_id or "").strip()
            if canonical_id:
                rows_by_canonical_id.setdefault(canonical_id, []).append(row)
        for requested_id, opportunity in aliases.items():
            canonical_id = str(opportunity.source_opportunity_id or "").strip()
            resolved_rows = rows_by_canonical_id.get(canonical_id, [])
            if resolved_rows:
                groups[requested_id] = resolved_rows
                matched_ids.add(requested_id)
    return groups, matched_ids


def _solution_rank(solution):
    return (
        1 if solution.is_current else 0,
        1 if solution.total_amount is not None else 0,
        Decimal(str(solution.total_amount or 0)),
        int(solution.version_no or 0),
        int(solution.id or 0),
    )


def _crm_primary_opportunity(source_opportunity_id, opportunities):
    source_id = str(source_opportunity_id or "").strip()
    return max(
        opportunities,
        key=lambda opportunity: (
            str(opportunity.source_opportunity_id or "").strip() == source_id,
            bool(str(opportunity.source_opportunity_id or "").strip()),
            -int(opportunity.id or 0),
        ),
        default=None,
    )


def _crm_project_detail_url(opportunity_reference, solution=None):
    base = str(getattr(settings, "MALL_PUBLIC_BASE_URL", "") or "").rstrip("/")
    path = f"/#/opportunity/{opportunity_reference}/solution"
    if solution is not None:
        path += f"/{solution.id}"
    return f"{base}{path}"


def _crm_solution_product_output(
    source_opportunity_id,
    opportunities,
    solutions_by_opportunity,
    *,
    include_all_current_solutions=False,
):
    candidates = [
        solution
        for opportunity in opportunities
        for solution in solutions_by_opportunity.get(opportunity.id, [])
    ]
    selected_solutions = (
        sorted(
            [solution for solution in candidates if solution.is_current],
            key=_solution_rank,
            reverse=True,
        )
        if include_all_current_solutions
        else ([max(candidates, key=_solution_rank)] if candidates else [])
    )
    solution = selected_solutions[0] if selected_solutions else None
    if solution is None:
        project_opportunity = _crm_primary_opportunity(source_opportunity_id, opportunities)
        return {
            "sourceOpportunityId": source_opportunity_id,
            "solution": None,
            "products": [],
            "projectDetailUrl": _crm_project_detail_url(project_opportunity.id),
        }

    from .views_sales import (
        _classroom_count,
        _is_excel_import_item,
        _is_product_order_type,
        _product_ownership_from_brand,
        _solution_item_effective_brand,
        _solution_order_type,
    )

    products = []
    for selected_solution in selected_solutions:
        product_business = _is_product_order_type(_solution_order_type(selected_solution))
        # The internal endpoint prefetches items in database order. Adding
        # order_by here discards that cache, including every product relation.
        for item in selected_solution.items.all():
            row = solution_item_out(item)
            row["solution_name"] = selected_solution.name
            row["solution_version_no"] = selected_solution.version_no
            row["product"] = product_out(item.product, show_sensitive=False) if item.product else None
            snapshot = row.get("snapshot_json") if isinstance(row.get("snapshot_json"), dict) else {}
            product_payload = row.get("product") if isinstance(row.get("product"), dict) else {}
            raw_category_path = product_payload.get("category_path") or snapshot.get("category_path") or []
            category_path = [
                str(value or "").strip()
                for value in raw_category_path
                if str(value or "").strip()
            ] if isinstance(raw_category_path, list) else []
            row["category_path"] = category_path
            row["product_domain"] = category_path[0] if category_path else ""
            row["product_ownership"] = _product_ownership_from_brand(
                _solution_item_effective_brand(item)
            )
            classroom_count = (
                1
                if product_business
                else _classroom_count(selected_solution, item.classroom_type)
            )
            row["classroom_count"] = classroom_count
            effective_quantity = Decimal(str(item.quantity or 0)) * classroom_count
            quote_unit_price = item.actual_factory_unit_price
            if quote_unit_price is None:
                quote_unit_price = (
                    Decimal("0")
                    if _is_excel_import_item(item)
                    else item.dealer_unit_price
                )
            if quote_unit_price is None:
                quote_unit_price = item.unit_price or Decimal("0")
            row["effective_quantity"] = float(effective_quantity)
            row["quote_unit_price"] = float(quote_unit_price)
            row["quote_amount"] = float(_money(quote_unit_price * effective_quantity))
            products.append(row)

    project_opportunity = solution.opportunity
    project_url = _crm_project_detail_url(project_opportunity.id, solution)
    payload = solution_out(solution, False)
    payload["source_opportunity_id"] = source_opportunity_id
    result = {
        "sourceOpportunityId": source_opportunity_id,
        "solution": payload,
        "products": products,
        "projectDetailUrl": project_url,
    }
    if include_all_current_solutions:
        result["solutions"] = [solution_out(item, False) for item in selected_solutions]
    return result


@internal_crm_api_view
def internal_crm_solution_products(request):
    if request.method != "POST":
        raise InternalApiError("Method not allowed", 405, "METHOD_NOT_ALLOWED")

    request_payload = _json_body(request)
    opportunity_ids = _crm_opportunity_ids(request_payload)
    include_all_current_solutions = request_payload.get("includeAllCurrentSolutions") is True
    groups, matched_ids = _crm_opportunity_groups(opportunity_ids)
    opportunity_pk_set = {
        opportunity.id
        for rows in groups.values()
        for opportunity in rows
    }
    solution_queryset = Solution.objects.filter(
        opportunity_id__in=opportunity_pk_set,
        is_deleted=False,
        review_status="approved",
    )
    if include_all_current_solutions:
        solution_queryset = solution_queryset.filter(is_current=True)
    solutions = (
        solution_queryset
        .select_related("opportunity", "created_by", "submitted_by", "reviewed_by", "base_version")
        .prefetch_related(
            models.Prefetch(
                "items",
                queryset=SolutionItem.objects.order_by("classroom_type", "sort_order", "id"),
            ),
            "items__product__category__parent__parent", "items__product__category__parent__parent__parent",
            "items__product__mall_catalog",
            "items__product__media",
            "items__product__attributes",
        )
    )
    solutions_by_opportunity = {}
    for solution in solutions:
        solutions_by_opportunity.setdefault(solution.opportunity_id, []).append(solution)

    rows = [
        _crm_solution_product_output(
            opportunity_id,
            groups.get(opportunity_id, []),
            solutions_by_opportunity,
            include_all_current_solutions=include_all_current_solutions,
        )
        for opportunity_id in opportunity_ids
        if opportunity_id in matched_ids
    ]
    return _success(request, {"items": rows})


@internal_crm_api_view
def internal_crm_opportunity_amounts(request):
    if request.method != "POST":
        raise InternalApiError("Method not allowed", 405, "METHOD_NOT_ALLOWED")

    opportunity_ids = _crm_opportunity_ids(_json_body(request))
    opportunities_by_id = {}
    matched_ids = set()
    amount_rows = list(Opportunity.objects.filter(
        models.Q(source_opportunity_id__in=opportunity_ids)
        | models.Q(linked_crm_opportunity_id__in=opportunity_ids),
        is_deleted=False,
    ))
    for row in amount_rows:
        source_id = row.linked_crm_opportunity_id or row.source_opportunity_id
        if not source_id:
            continue
        matched_ids.add(source_id)
        opportunities_by_id.setdefault(source_id, []).append(row)

    aliases = _legacy_crm_amount_aliases([
        source_id for source_id in opportunity_ids if source_id not in matched_ids
    ])
    if aliases:
        canonical_source_ids = {
            opportunity.source_opportunity_id for opportunity in aliases.values()
        }
        canonical_rows = list(Opportunity.objects.filter(
            models.Q(id__in={opportunity.id for opportunity in aliases.values()})
            | models.Q(linked_crm_opportunity_id__in=canonical_source_ids),
            is_deleted=False,
        ))
        canonical_opportunities = {}
        for row in canonical_rows:
            canonical_source_id = row.linked_crm_opportunity_id or row.source_opportunity_id
            if canonical_source_id not in canonical_source_ids:
                continue
            canonical_opportunities.setdefault(canonical_source_id, []).append(row)
        for source_id, opportunity in aliases.items():
            rows = canonical_opportunities.get(opportunity.source_opportunity_id)
            if rows is None:
                continue
            opportunities_by_id[source_id] = rows
            matched_ids.add(source_id)

    all_opportunity_ids = {
        opportunity.id
        for opportunities in opportunities_by_id.values()
        for opportunity in opportunities
    }
    breakdowns = _current_solution_amount_breakdowns(all_opportunity_ids)
    rows = []
    for opportunity_id in opportunity_ids:
        opportunities = opportunities_by_id.get(opportunity_id)
        if opportunity_id not in matched_ids or opportunities is None:
            continue
        rows.append(_crm_amount_output(
            opportunity_id,
            opportunities,
            breakdowns,
        ))
    return _success(request, {"items": rows})


def _remote_ip(request):
    raw = str(request.META.get("HTTP_X_FORWARDED_FOR") or "").split(",")[0].strip()
    raw = raw or str(request.META.get("REMOTE_ADDR") or "").strip()
    try:
        return str(ipaddress.ip_address(raw)) if raw else None
    except ValueError:
        return None


def _record_decision_audit(request, item, local_reviewer, before):
    AuditLog.objects.create(
        object_type="temp_product_conversion_request",
        object_id=item.id,
        action=f"conversion_{item.status}",
        operator=local_reviewer,
        operator_name=item.reviewer_name,
        before_json=before,
        after_json={
            "status": item.status,
            "callerService": item.caller_service,
            "callerAppId": item.caller_app_id,
            "requestId": item.callback_request_id,
            "idempotencyKey": item.idempotency_key,
            "reviewer": item.decision_payload.get("reviewer", {}),
            "archiveProductId": item.archive_product_id,
        },
        change_summary=(
            f"产品档案审核通过，产品编号 {item.archive_product_id}"
            if item.status == "approved"
            else f"产品档案驳回：{item.review_note}"
        ),
        ip_address=_remote_ip(request),
        user_agent=str(request.META.get("HTTP_USER_AGENT") or "")[:500],
    )


def _apply_decision(request, request_id):
    idempotency_key = str(request.headers.get("Idempotency-Key") or "").strip()
    if not idempotency_key:
        raise InternalApiError("Idempotency-Key is required", 422, "IDEMPOTENCY_KEY_REQUIRED")
    if len(idempotency_key) > 128:
        raise InternalApiError("Idempotency-Key is too long", 422, "INVALID_IDEMPOTENCY_KEY")
    payload, archive_product_id = _normalize_decision(_json_body(request))
    with transaction.atomic():
        item = _conversion_request(request_id, lock=True)
        if payload["revision"] != item.revision:
            raise InternalApiError(
                "Conversion request revision does not match",
                409,
                "STALE_CONVERSION_REVISION",
            )
        if item.idempotency_key == idempotency_key:
            if item.decision_payload == payload:
                return _success(request, _request_output(item, idempotent=True))
            raise InternalApiError(
                "Idempotency-Key was already used with another payload",
                409,
                "IDEMPOTENCY_KEY_REUSED",
            )
        if item.status != "pending":
            if _same_terminal_decision(item, payload, archive_product_id):
                return _success(request, _request_output(item, idempotent=True))
            raise InternalApiError(
                "Conversion request was already decided",
                409,
                "CONVERSION_ALREADY_DECIDED",
            )
        latest_revision = (
            TempProductConversionRequest.objects.filter(temp_product_id=item.temp_product_id)
            .order_by("-revision")
            .values_list("revision", flat=True)
            .first()
        )
        if latest_revision != item.revision:
            raise InternalApiError(
                "A newer conversion request revision exists",
                409,
                "STALE_CONVERSION_REVISION",
            )
        temp_product = item.temp_product
        if temp_product.conversion_status != "pending" or temp_product.converted:
            raise InternalApiError(
                "Mall conversion state no longer accepts this decision",
                409,
                "CONVERSION_STATE_MISMATCH",
            )

        reviewer = payload["reviewer"]
        local_reviewer = AppUser.objects.filter(auth_user_id=reviewer["userId"]).first()
        now = timezone.now()
        before = {"status": item.status, "tempProductStatus": temp_product.conversion_status}
        item.status = payload["decision"]
        item.reviewer_user_id = reviewer["userId"]
        item.reviewer_name = reviewer["name"]
        item.reviewer_actor_user_id = reviewer["actorUserId"]
        item.reviewer_actor_name = reviewer["actorName"]
        item.review_note = payload["note"]
        item.archive_product_id = archive_product_id
        item.archive_product = payload["archiveProduct"] or {}
        item.caller_service = str(request.internal_service.get("serviceName") or "")[:100]
        item.caller_app_id = str(request.internal_service.get("appId") or "")[:128]
        item.callback_request_id = request.internal_request_id
        item.idempotency_key = idempotency_key
        item.decision_payload = payload
        item.decided_at = now
        item.save()

        temp_product.conversion_review_note = payload["note"]
        temp_product.conversion_reviewed_by = local_reviewer
        temp_product.conversion_reviewed_at = now
        if payload["decision"] == "approved":
            synced_product = Product.objects.filter(product_archive_id=archive_product_id).first()
            temp_product.converted = True
            temp_product.conversion_status = "converted"
            temp_product.converted_product_archive_id = archive_product_id
            temp_product.converted_product = synced_product
            task_action = "approve"
        else:
            temp_product.converted = False
            temp_product.conversion_status = "rejected"
            temp_product.converted_product_archive_id = None
            temp_product.converted_product = None
            task_action = "reject"
        temp_product.save()
        close_conversion_task(
            temp_product,
            task_action,
            local_reviewer,
            operator_name=reviewer["name"],
        )
        _record_decision_audit(request, item, local_reviewer, before)
    return _success(request, _request_output(item))


@internal_api_view
def internal_conversion_requests(request, request_id=None, action=None, media_index=None):
    if request_id is None and action is None and request.method == "GET":
        return _list_requests(request)
    if request_id is not None and action is None and request.method == "GET":
        return _success(request, _request_output(_conversion_request(request_id)))
    if request_id is not None and action == "media" and request.method == "GET":
        return _serve_media(request_id, media_index)
    if request_id is not None and action == "decision" and request.method == "PUT":
        return _apply_decision(request, request_id)
    raise InternalApiError("Method not allowed", 405, "METHOD_NOT_ALLOWED")
