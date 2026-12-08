from __future__ import annotations

import json
import logging
import math
import os
import socket
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from datetime import datetime


MALL_AMOUNT_BATCH_SIZE = 250
MALL_AMOUNT_MAX_WORKERS = 3
MALL_SOLUTION_PRODUCT_BATCH_SIZE = 100
MALL_SOLUTION_PRODUCT_MAX_WORKERS = 2

logger = logging.getLogger(__name__)


class MallOpportunityAmountError(RuntimeError):
    pass


class MallSolutionProductsError(RuntimeError):
    pass


def _base_url() -> str:
    return os.getenv(
        "MAIJIE_MALL_INTERNAL_URL",
        "http://maijie-mall-backend:8000/api/internal/maijie-mall/v1/",
    ).strip().rstrip("/")


def _timeout_seconds() -> float:
    try:
        return max(float(os.getenv("MAIJIE_MALL_INTERNAL_TIMEOUT_SECONDS", "5") or "5"), 0.5)
    except (TypeError, ValueError):
        return 5.0


def _request_headers() -> dict[str, str]:
    service_name = os.getenv("SERVICE_NAME", "crm-backend").strip() or "crm-backend"
    secret = os.getenv("AUTH_SERVICE_INTROSPECTION_SECRET", "").strip()
    if not secret:
        raise MallOpportunityAmountError("CRM 内部服务凭据未配置")
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Internal-Service": service_name,
        "X-Internal-Auth-Secret": secret,
        "X-Request-Id": uuid.uuid4().hex,
    }


def _error_message(raw_body: bytes) -> str:
    try:
        payload = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("error") or payload.get("message") or "").strip()


def _amount_or_none(value, field_name: str):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise MallOpportunityAmountError(f"商城返回的{field_name}格式异常")
    try:
        amount = float(value)
    except (TypeError, ValueError) as exc:
        raise MallOpportunityAmountError(f"商城返回的{field_name}格式异常") from exc
    if not math.isfinite(amount):
        raise MallOpportunityAmountError(f"商城返回的{field_name}格式异常")
    return amount


def _boolean_or_none(value, field_name: str):
    if value is None or value == "":
        return None
    if not isinstance(value, bool):
        raise MallOpportunityAmountError(f"商城返回的{field_name}格式异常")
    return value


def _anomaly_text_list(value, field_name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise MallOpportunityAmountError(f"商城返回的{field_name}格式异常")
    return list(dict.fromkeys(item.strip() for item in value if item.strip()))


ANOMALY_NOTE_ROLES = {"sales_manager", "sales_supervisor", "business", "finance"}


def _anomaly_role_notes(value):
    if not isinstance(value, dict) or set(value) - ANOMALY_NOTE_ROLES:
        raise MallOpportunityAmountError("商城返回的异常说明岗位格式异常")
    notes = {}
    for role, note in value.items():
        if not isinstance(note, dict) or any(not isinstance(note.get(key), str) for key in ("content", "userId", "userName", "writtenAt")):
            raise MallOpportunityAmountError("商城返回的异常说明内容格式异常")
        content = note["content"].strip()
        if not content or len(content) > 2000 or len(note["userId"]) > 128 or len(note["userName"]) > 80:
            raise MallOpportunityAmountError("商城返回的异常说明内容格式异常")
        try:
            written_at = datetime.fromisoformat(note["writtenAt"].replace("Z", "+00:00"))
            if written_at.tzinfo is None:
                raise ValueError("missing timezone")
        except ValueError as exc:
            raise MallOpportunityAmountError("商城返回的异常说明时间格式异常") from exc
        notes[role] = {**note, "content": content}
    return notes


def _anomaly_reviews(value) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise MallOpportunityAmountError("商城返回的异常说明格式异常")
    result = []
    for review in value:
        if (
            not isinstance(review, dict)
            or not isinstance(review.get("solutionId"), int)
            or isinstance(review.get("solutionId"), bool)
            or review["solutionId"] <= 0
            or any(not isinstance(review.get(field), str) for field in ("solutionName", "projectName", "reason"))
            or review.get("status") not in ("pending", "confirmed_normal", "invalidated", "revoked")
        ):
            raise MallOpportunityAmountError("商城返回的异常说明格式异常")
        notes = _anomaly_role_notes(review["roleNotes"]) if "roleNotes" in review else None
        if notes is not None and review["status"] == "confirmed_normal" and set(notes) != ANOMALY_NOTE_ROLES:
            raise MallOpportunityAmountError("商城返回的异常说明未全部填写")
        if review["reason"].strip() or notes:
            result.append({
                "solutionId": review["solutionId"],
                **{field: review[field].strip() for field in ("solutionName", "projectName", "reason", "status")},
                **({"roleNotes": notes} if notes is not None else {}),
            })
    return result


def _fetch_mall_batch(endpoint, opportunity_ids, *, parse_rows, error_type, label, **fields):
    started = time.monotonic()
    request_id = ""
    status = None
    failure = "configuration"
    exception_type = ""
    try:
        try:
            headers = _request_headers()
        except MallOpportunityAmountError as exc:
            raise error_type(str(exc)) from exc
        request_id = headers["X-Request-Id"]
        request = urllib.request.Request(
            f"{_base_url()}/{endpoint}",
            data=json.dumps({"opportunityIds": opportunity_ids, **fields}, separators=(",", ":")).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        failure = "connection"
        try:
            with urllib.request.urlopen(request, timeout=_timeout_seconds()) as response:
                status = getattr(response, "status", 200)
                payload = json.loads(response.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            failure = "http_error"
            status = exc.code
            message = _error_message(exc.read()) or f"商城拒绝了 CRM {label}读取请求"
            raise error_type(message) from exc
        except (urllib.error.URLError, socket.timeout, TimeoutError) as exc:
            reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            failure = "timeout" if isinstance(reason, (socket.timeout, TimeoutError)) else "connection"
            raise error_type(f"商城{label}服务暂不可用") from exc
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            failure = "invalid_json"
            raise error_type(f"商城{label}服务暂不可用") from exc
        failure = "invalid_payload"
        rows = parse_rows(payload, opportunity_ids)
        failure = "none"
        return rows
    except Exception as exc:
        # Never log the response body, headers, credentials or project IDs.
        cause = exc.__cause__ or exc
        exception_type = type(cause).__name__
        raise
    finally:
        elapsed_ms = round((time.monotonic() - started) * 1000, 1)
        level = logging.WARNING if failure != "none" or elapsed_ms >= 1000 else logging.DEBUG
        logger.log(
            level,
            "Mall batch endpoint=%s request_id=%s batch_size=%s elapsed_ms=%s "
            "http_status=%s failure=%s exception_type=%s",
            endpoint, request_id, len(opportunity_ids), elapsed_ms,
            status, failure, exception_type,
        )


def _fetch_amount_batch(opportunity_ids: list[str]) -> list[dict]:
    return _fetch_mall_batch(
        "crm-opportunity-amounts", opportunity_ids,
        parse_rows=_parse_amount_rows, error_type=MallOpportunityAmountError, label="金额",
    )


def _parse_amount_rows(payload, opportunity_ids):
    data = payload.get("data") if isinstance(payload, dict) else None
    items = data.get("items") if isinstance(data, dict) else None
    if (
        not isinstance(payload, dict)
        or payload.get("ok") is not True
        or not isinstance(items, list)
    ):
        raise MallOpportunityAmountError("商城金额服务返回格式异常")

    requested_ids = set(opportunity_ids)
    result = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise MallOpportunityAmountError("商城金额服务返回格式异常")
        opportunity_id = str(item.get("sourceOpportunityId") or "").strip()
        if not opportunity_id or opportunity_id not in requested_ids or opportunity_id in seen:
            raise MallOpportunityAmountError("商城金额服务返回了异常项目")
        seen.add(opportunity_id)
        expected_order_total = item.get("expectedOrderTotal")
        if expected_order_total is None:
            expected_order_total = item.get("salespersonQuoteTotal")
        result.append({
            "opportunityId": opportunity_id,
            **({"projectDetailUrl": item["projectDetailUrl"]}
               if isinstance(item.get("projectDetailUrl"), str) and item["projectDetailUrl"].strip() else {}),
            "hasPricingAnomaly": _boolean_or_none(item.get("hasPricingAnomaly"), "价格异常标记"),
            "pricingAnomalyCodes": _anomaly_text_list(item.get("pricingAnomalyCodes"), "价格异常编码"),
            "pricingAnomalyReasons": _anomaly_text_list(item.get("pricingAnomalyReasons"), "价格异常原因"),
            "pricingAnomalyReviews": _anomaly_reviews(item.get("pricingAnomalyReviews")),
            **({"pricingAnomalyReviewHistory": _anomaly_reviews(item["pricingAnomalyReviewHistory"])}
               if item.get("pricingAnomalyReviewHistory") else {}),
            "orderType": str(item.get("orderType") or "").strip() or None,
            "breakdownComplete": _boolean_or_none(
                item.get("breakdownComplete"),
                "金额拆分状态",
            ),
            "expectedOrderTotal": _amount_or_none(
                expected_order_total,
                "预订单总金额",
            ),
            "salespersonQuoteTotal": _amount_or_none(
                item.get("salespersonQuoteTotal"),
                "业务员报价合计",
            ),
            "ownProductAmount": _amount_or_none(
                item.get("ownProductAmount"),
                "自有产品金额",
            ),
            "cooperativeProductAmount": _amount_or_none(
                item.get("cooperativeProductAmount"),
                "合作产品金额",
            ),
            "a1Total": _amount_or_none(
                item.get("a1Total"),
                "A1金额合计",
            ),
            "auxiliaryFeeApplicable": _boolean_or_none(
                item.get("auxiliaryFeeApplicable"),
                "辅助费用适用状态",
            ),
            "auxiliaryFeeTotal": _amount_or_none(
                item.get("auxiliaryFeeTotal"),
                "辅助费用合计",
            ),
            "grossProfit": _amount_or_none(
                item.get("grossProfit"),
                "毛利润",
            ),
            "grossMarginRate": _amount_or_none(
                item.get("grossMarginRate"),
                "毛利率",
            ),
            "ownProductA1Total": _amount_or_none(
                item.get("ownProductA1Total"),
                "自有产品A1价合计",
            ),
        })
    return result


def fetch_mall_opportunity_amounts(opportunity_ids) -> list[dict]:
    normalized_ids = []
    seen = set()
    for raw_id in opportunity_ids:
        opportunity_id = str(raw_id or "").strip()
        if not opportunity_id or opportunity_id in seen:
            continue
        seen.add(opportunity_id)
        normalized_ids.append(opportunity_id)

    batches = [
        normalized_ids[offset:offset + MALL_AMOUNT_BATCH_SIZE]
        for offset in range(0, len(normalized_ids), MALL_AMOUNT_BATCH_SIZE)
    ]
    if not batches:
        return []
    if len(batches) == 1:
        return _fetch_amount_batch(batches[0])
    # Keep the request bounded for the Mall's three workers. executor.map keeps
    # source order, and any failed batch fails the whole response (never zeros).
    with ThreadPoolExecutor(max_workers=min(MALL_AMOUNT_MAX_WORKERS, len(batches)), thread_name_prefix="mall-amounts") as executor:
        return [item for batch in executor.map(_fetch_amount_batch, batches) for item in batch]


def _fetch_solution_product_batch(
    opportunity_ids: list[str],
    *,
    include_all_current_solutions: bool = False,
) -> list[dict]:
    return _fetch_mall_batch(
        "crm-solution-products", opportunity_ids,
        parse_rows=_parse_solution_product_rows, error_type=MallSolutionProductsError,
        label="方案产品", includeAllCurrentSolutions=bool(include_all_current_solutions),
    )


def _parse_solution_product_rows(payload, opportunity_ids):
    data = payload.get("data") if isinstance(payload, dict) else None
    items = data.get("items") if isinstance(data, dict) else None
    if (
        not isinstance(payload, dict)
        or payload.get("ok") is not True
        or not isinstance(items, list)
    ):
        raise MallSolutionProductsError("商城方案产品服务返回格式异常")

    requested_ids = set(opportunity_ids)
    result = []
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            raise MallSolutionProductsError("商城方案产品服务返回格式异常")
        opportunity_id = str(item.get("sourceOpportunityId") or "").strip()
        products = item.get("products")
        solution = item.get("solution")
        if (
            not opportunity_id
            or opportunity_id not in requested_ids
            or opportunity_id in seen
            or not isinstance(products, list)
            or (solution is not None and not isinstance(solution, dict))
        ):
            raise MallSolutionProductsError("商城方案产品服务返回了异常项目")
        if any(not isinstance(product, dict) for product in products):
            raise MallSolutionProductsError("商城方案产品服务返回格式异常")
        seen.add(opportunity_id)
        result.append({
            "opportunityId": opportunity_id,
            "solution": solution,
            "products": products,
            "projectDetailUrl": str(item.get("projectDetailUrl") or "").strip(),
        })
    return result


def fetch_mall_solution_products(
    opportunity_ids,
    *,
    include_all_current_solutions: bool = False,
) -> list[dict]:
    normalized_ids = []
    seen = set()
    for raw_id in opportunity_ids:
        opportunity_id = str(raw_id or "").strip()
        if not opportunity_id or opportunity_id in seen:
            continue
        seen.add(opportunity_id)
        normalized_ids.append(opportunity_id)

    batches = [
        normalized_ids[offset:offset + MALL_SOLUTION_PRODUCT_BATCH_SIZE]
        for offset in range(0, len(normalized_ids), MALL_SOLUTION_PRODUCT_BATCH_SIZE)
    ]
    if not batches:
        return []
    batch_loader = partial(
        _fetch_solution_product_batch,
        include_all_current_solutions=include_all_current_solutions,
    )
    if len(batches) == 1:
        return batch_loader(batches[0])

    # Bound each bulk lookup; concurrent CRM requests still share Mall capacity.
    worker_count = min(MALL_SOLUTION_PRODUCT_MAX_WORKERS, len(batches))
    with ThreadPoolExecutor(max_workers=worker_count, thread_name_prefix="mall-products") as executor:
        batch_results = executor.map(batch_loader, batches)
        return [item for batch in batch_results for item in batch]


def fetch_mall_solution_product(opportunity_id) -> dict:
    normalized_id = str(opportunity_id or "").strip()
    rows = fetch_mall_solution_products([normalized_id]) if normalized_id else []
    if rows:
        return rows[0]
    return {
        "opportunityId": normalized_id,
        "solution": None,
        "products": [],
        "projectDetailUrl": "",
    }
