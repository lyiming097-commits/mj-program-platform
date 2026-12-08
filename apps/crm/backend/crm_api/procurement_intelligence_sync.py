from __future__ import annotations

import hashlib
import json
import os
import time
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from crm_api.crm.permissions import (
    crm_sales_org_is_configured,
    get_crm_enabled_department_ids,
    get_crm_sales_org_user_ids_for_department_ids,
)
from crm_api.models import (
    CrmOpportunity,
    CrmProcurementAnnouncement,
    CrmProcurementAnnouncementArchive,
    CrmProcurementAnnouncementRecipient,
    CrmProcurementAnnouncementRuleEvaluation,
    CrmProcurementProcessedAnnouncement,
    CrmProcurementRuleSetting,
    CrmProcurementUserRule,
    DepartmentEmployee,
    Employee,
)
from crm_api.procurement_credentials import decrypt_api_key


SOURCE = "procurement-intelligence"
LECAI_SOURCE = "乐采"
LECAI_SOURCE_NAMESPACES = frozenset({LECAI_SOURCE, SOURCE})
SETTING_KEY = "default"
RULE_KEYS = (
    "title",
    "content",
    "purchaser",
    "excludeTitle",
    "excludeContent",
    "excludePurchaser",
)
DEFAULT_KEYWORDS = {
    "title": "教室、教学楼、报告厅、礼堂、多功能厅、智慧教室、多媒体教室、录播教室、智慧黑板、电子白板、触控一体机、交互智能平板、大屏、显示屏、投影、讲台、课桌椅、教学家具",
    "content": "教室、教学楼、报告厅、课桌椅、教学家具、智慧黑板、纳米黑板、电子白板、触控一体机、教学一体机、交互智能平板、LED显示屏、投影仪、录播系统",
    "purchaser": "学校、大学、学院、中学、小学、职业学校、教育局、教育委员会、党校",
    "excludeTitle": "商铺租赁权、房屋出租、产权转让、废旧资产拍卖",
    "excludeContent": "",
    "excludePurchaser": "",
}
DEFAULT_ENABLED = {key: True for key in RULE_KEYS}
DEFAULT_API_BASE_URL = "http://procurement-intelligence-backend:8000"
INTERNAL_API_SERVICE_HOST = "procurement-intelligence-backend"
INTERNAL_API_HTTP_HOST = "oa.hzmaijie.com"
PUBLIC_API_PATH = "/api/procurement-intelligence/open/v1/announcements"
MAX_ERROR_LENGTH = 1000
BEIJING_TIMEZONE = ZoneInfo("Asia/Shanghai")
PROVINCE_SUFFIXES = (
    "壮族自治区",
    "回族自治区",
    "维吾尔自治区",
    "特别行政区",
    "自治区",
    "省",
    "市",
)


class ProcurementSyncError(RuntimeError):
    pass


class ProcurementReplayError(RuntimeError):
    pass


class ProcurementPoolIdentityConflict(RuntimeError):
    pass


def _source_key(item: dict) -> str:
    """Return the upstream source namespace used for de-duplication.

    The public procurement service currently reports ``乐采`` in ``source``.
    Older payloads did not include it, so the CRM service name remains the
    deterministic fallback.  Trimming here keeps a malformed upstream value
    from violating the archive column length.
    """

    value = item.get("source") or item.get("sourceKey") or item.get("sourceName") or SOURCE
    return str(value or SOURCE).strip()[:64] or SOURCE


def _existing_lecai_opportunity_announcement_ids(announcement_ids: Any) -> set[str]:
    normalized_ids = {
        str(announcement_id or "").strip()
        for announcement_id in announcement_ids
        if str(announcement_id or "").strip()
    }
    if not normalized_ids:
        return set()
    return set(
        CrmOpportunity.objects.filter(
            lead_source=LECAI_SOURCE,
            lecai_announcement_id__in=normalized_ids,
        ).values_list("lecai_announcement_id", flat=True)
    )


def _hash_text(value: Any) -> str:
    return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()


def _json_safe_payload(item: dict) -> dict:
    """Copy an API item into JSON storage without retaining mutable input."""

    try:
        return json.loads(json.dumps(item, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        # The public API is JSON, but a defensive fallback prevents one bad
        # mock/custom caller from aborting an otherwise valid sync.
        return {str(key): str(value or "") for key, value in item.items()}


def _hash_payload(item: dict, _source: str) -> str:
    # ``payload_hash`` is intentionally the filtering-input hash. Display-only
    # metadata and source lifecycle timestamps must not replay an announcement.
    payload = {
        "title": str(item.get("title") or "").strip().casefold(),
        "content": str(item.get("content") or "").casefold(),
        "purchaser": str(item.get("purchaserOrgName") or "").strip().casefold(),
        "province": _province_hash_key(item.get("provinceName")),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return _hash_text(encoded)


def _archive_source_payload(item: dict) -> dict:
    payload = _json_safe_payload(item)
    # The body can be large and already has its own indexed archive column.
    # Retain all remaining upstream metadata without storing the body twice.
    payload.pop("content", None)
    return payload


def _bool_value(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().casefold() in {"1", "true", "yes", "y", "是"}


def get_or_create_settings() -> CrmProcurementRuleSetting:
    settings, _ = CrmProcurementRuleSetting.objects.get_or_create(
        setting_key=SETTING_KEY,
        defaults={
            "keywords": dict(DEFAULT_KEYWORDS),
            "enabled": dict(DEFAULT_ENABLED),
        },
    )
    return settings


def keyword_list(value: Any) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        raw_items = value
    else:
        normalized = str(value or "")
        for separator in ("\r", "\n", ",", "，", ";", "；"):
            normalized = normalized.replace(separator, "、")
        raw_items = normalized.split("、")
    result: list[str] = []
    seen: set[str] = set()
    for value in raw_items:
        text = str(value or "").strip()
        key = text.casefold()
        if not text or key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


def _field_matches(value: Any, keywords: Any) -> bool:
    text = str(value or "").casefold()
    return bool(text) and any(keyword.casefold() in text for keyword in keyword_list(keywords))


def evaluate_announcement(item: dict, *, keywords: dict, enabled: dict) -> str:
    decision, _matched_fields = evaluate_announcement_with_matches(
        item,
        keywords=keywords,
        enabled=enabled,
    )
    return decision


def evaluate_announcement_with_matches(item: dict, *, keywords: dict, enabled: dict) -> tuple[str, list[str]]:
    content = str(item.get("content") or "")
    if not content.strip():
        return "empty_content", []

    fields = {
        "title": item.get("title"),
        "content": content,
        "purchaser": item.get("purchaserOrgName"),
    }
    matched_fields = [
        key
        for key in ("title", "content", "purchaser")
        if bool(enabled.get(key, True)) and _field_matches(fields[key], keywords.get(key))
    ]
    if not matched_fields:
        return "unmatched", []

    exclude_fields = {
        "excludeTitle": item.get("title"),
        "excludeContent": content,
        "excludePurchaser": item.get("purchaserOrgName"),
    }
    excluded = any(
        bool(enabled.get(key, True)) and _field_matches(exclude_fields[key], keywords.get(key))
        for key in ("excludeTitle", "excludeContent", "excludePurchaser")
    )
    return ("excluded", matched_fields) if excluded else ("keep", matched_fields)


def _datetime_or_none(value: Any):
    normalized = str(value or "").strip()
    if not normalized:
        return None
    parsed = parse_datetime(normalized)
    if parsed is None:
        try:
            parsed = datetime.fromisoformat(normalized.replace("Z", "+00:00"))
        except ValueError:
            return None
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _decimal_or_none(value: Any):
    normalized = str(value or "").replace(",", "").strip()
    if not normalized:
        return None
    try:
        return Decimal(normalized)
    except (InvalidOperation, ValueError):
        return None


def _province_match_key(value: Any) -> str:
    from .crm.region_directory import get_snapshot, resolve_source_province
    snapshot = get_snapshot()
    row = resolve_source_province(value, snapshot=snapshot)
    return row["code"] if row else ""


def _rule_province_keys(rule, *, directory=None, assignments=None) -> set[str]:
    from .crm.sales_territories import assigned_provinces
    return {row['code'] for row in assigned_provinces(
        rule.user_id, directory=directory, assignments=assignments,
    )}


def _province_hash_key(value: Any) -> str:
    # Preserve the existing source fingerprint: changing directory identity
    # must not make unchanged announcements look like newly revised content.
    text = "".join(str(value or "").split()).casefold()
    for suffix in PROVINCE_SUFFIXES:
        normalized_suffix = suffix.casefold()
        if text.endswith(normalized_suffix):
            return text[: -len(normalized_suffix)]
    return text


def _eligible_crm_user_ids() -> set[str]:
    department_ids = get_crm_enabled_department_ids()
    if not department_ids:
        return set()
    if crm_sales_org_is_configured():
        candidate_ids = get_crm_sales_org_user_ids_for_department_ids(department_ids)
    else:
        candidate_ids = set(
            DepartmentEmployee.objects.filter(
                department_id__in=department_ids,
                employee__status=Employee.STATUS_ACTIVE,
                employee__account_status=Employee.ACCOUNT_ENABLED,
            )
            .values_list("employee_id", flat=True)
        )
    return {
        str(user_id or "").strip()
        for user_id in Employee.objects.filter(
            user_id__in=candidate_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("user_id", flat=True)
        if str(user_id or "").strip()
    }


def _personal_rules_by_province() -> dict[str, list[CrmProcurementUserRule]]:
    from .crm.region_directory import get_snapshot
    from .crm.sales_territories import assignment_map
    eligible_user_ids = _eligible_crm_user_ids()
    if not eligible_user_ids:
        return {}
    rules = (
        CrmProcurementUserRule.objects.select_for_update()
        .select_related("user")
        .filter(
            mode=CrmProcurementUserRule.MODE_CUSTOM,
            user_id__in=eligible_user_ids,
            user__status=Employee.STATUS_ACTIVE,
            user__account_status=Employee.ACCOUNT_ENABLED,
        )
        .order_by("user_id")
    )
    rules_by_province: dict[str, list[CrmProcurementUserRule]] = {}
    directory = get_snapshot()
    assignments = assignment_map(directory)
    for rule in rules:
        for province_key in _rule_province_keys(rule, directory=directory, assignments=assignments):
            rules_by_province.setdefault(province_key, []).append(rule)
    return rules_by_province


def _announcement_model(item: dict) -> CrmProcurementAnnouncement:
    from .crm.procurement_regions import source_item_regions
    first_type = str(item.get("firstAnnTypeName") or "").strip()
    content = str(item.get("content") or "")
    return CrmProcurementAnnouncement(
        announcement_id=str(item.get("announcementId") or "").strip(),
        source=_source_key(item),
        subscription_name=str(item.get("subscriptionName") or "").strip(),
        title=str(item.get("title") or "").strip(),
        project_code=str(item.get("projectCode") or "").strip(),
        project_name=str(item.get("projectName") or "").strip(),
        purchaser_org_name=str(item.get("purchaserOrgName") or "").strip(),
        bid_supplier_org_name=str(item.get("bidSupplierOrgName") or "").strip(),
        purchase_way_name=str(item.get("purchaseWayName") or "").strip(),
        first_ann_type_name=first_type,
        second_ann_type_name=str(item.get("secondAnnTypeName") or "").strip(),
        **source_item_regions(item),
        announcement_url=str(item.get("announcementUrl") or "").strip(),
        released_time=_datetime_or_none(item.get("releasedTime")),
        apply_expire_time=_datetime_or_none(item.get("applyExpireTime")),
        tender_expire_time=_datetime_or_none(item.get("tenderExpireTime")),
        budget_amount=_decimal_or_none(item.get("budgetAmount")),
        bid_amount=_decimal_or_none(item.get("bidAmount")),
        content=content,
        content_hash=_hash_text(content),
        pool_stage=(
            CrmProcurementAnnouncement.POOL_RESULT
            if first_type == "采购结果"
            else CrmProcurementAnnouncement.POOL_PRE_ANNOUNCEMENT
        ),
        process_status=CrmProcurementAnnouncement.PROCESS_PENDING,
    )


def _archive_values(item: dict, target_date: date) -> dict:
    """Map an API item to the source-of-truth archive columns."""

    from .crm.procurement_regions import source_item_regions
    source = _source_key(item)
    content = str(item.get("content") or "")
    return {
        "source": source,
        "announcement_id": str(item.get("announcementId") or "").strip(),
        "subscription_name": str(item.get("subscriptionName") or "").strip(),
        "title": str(item.get("title") or "").strip(),
        "project_code": str(item.get("projectCode") or "").strip(),
        "project_name": str(item.get("projectName") or "").strip(),
        "purchaser_org_name": str(item.get("purchaserOrgName") or "").strip(),
        "bid_supplier_org_name": str(item.get("bidSupplierOrgName") or "").strip(),
        "purchase_way_name": str(item.get("purchaseWayName") or "").strip(),
        "first_ann_type_name": str(item.get("firstAnnTypeName") or "").strip(),
        "second_ann_type_name": str(item.get("secondAnnTypeName") or "").strip(),
        **source_item_regions(item),
        "announcement_url": str(item.get("announcementUrl") or "").strip(),
        "released_time": _datetime_or_none(item.get("releasedTime")),
        "apply_expire_time": _datetime_or_none(item.get("applyExpireTime")),
        "tender_expire_time": _datetime_or_none(item.get("tenderExpireTime")),
        "budget_amount": _decimal_or_none(item.get("budgetAmount")),
        "bid_amount": _decimal_or_none(item.get("bidAmount")),
        "content": content,
        "content_is_full": _bool_value(item.get("contentIsFull")),
        "source_payload": _archive_source_payload(item),
        "content_hash": _hash_text(content),
        "payload_hash": _hash_payload(item, source),
        "last_source_date": target_date,
    }


def _upsert_archive(
    item: dict,
    target_date: date,
    *,
    seen_at=None,
) -> tuple[CrmProcurementAnnouncementArchive, bool, bool, bool]:
    """Persist one item; report (created, content changed, payload changed).

    The synchronizer runs under an advisory/transaction lock, but the row is
    still selected for update so a manually-triggered sync cannot race a
    future implementation that uses another worker.
    """

    values = _archive_values(item, target_date)
    source = values.pop("source")
    announcement_id = values.pop("announcement_id")
    incoming_payload_hash = values["payload_hash"]
    incoming_content_hash = values["content_hash"]
    archive = CrmProcurementAnnouncementArchive.objects.select_for_update().filter(
        source=source,
        announcement_id=announcement_id,
    ).first()
    if archive is None and source != SOURCE:
        # Migration 0046 can only infer the old pool's service namespace.  On
        # first contact with an upstream source (currently 乐采), adopt the
        # concrete namespace instead of creating a duplicate archive row.
        legacy_archive = CrmProcurementAnnouncementArchive.objects.select_for_update().filter(
            source=SOURCE,
            announcement_id=announcement_id,
        ).first()
        if legacy_archive is not None:
            legacy_archive.source = source
            legacy_archive.save(update_fields=["source"])
            archive = legacy_archive
    if archive is None:
        archive = CrmProcurementAnnouncementArchive.objects.create(
            source=source,
            announcement_id=announcement_id,
            **values,
        )
        return archive, True, True, True

    old_content_hash = str(archive.content_hash or "")
    old_payload_hash = str(archive.payload_hash or "")
    content_changed = bool(old_content_hash and old_content_hash != incoming_content_hash)
    payload_changed = old_payload_hash != incoming_payload_hash
    incoming_source_payload = values.pop("source_payload")
    changed_fields = []
    canonical_changed = False
    for field_name, value in values.items():
        if getattr(archive, field_name) == value:
            continue
        setattr(archive, field_name, value)
        changed_fields.append(field_name)
        if field_name != "last_source_date":
            canonical_changed = True
    # Do not rewrite source_payload just because upstream fetch/import clocks
    # changed. Canonical columns remain current and the body is stored once.
    if (
        (canonical_changed or not archive.source_payload)
        and archive.source_payload != incoming_source_payload
    ):
        archive.source_payload = incoming_source_payload
        changed_fields.append("source_payload")
    if seen_at is not None and archive.last_seen_at != seen_at:
        archive.last_seen_at = seen_at
        changed_fields.append("last_seen_at")
    if changed_fields:
        archive.save(update_fields=changed_fields)
    return archive, False, content_changed, payload_changed


def _validate_payload(payload: Any, target_date: date) -> list[dict]:
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ProcurementSyncError("招采公开接口返回格式错误")
    if str(payload.get("date") or "") != target_date.isoformat():
        raise ProcurementSyncError("招采公开接口返回日期与请求日期不一致")
    items = payload.get("items")
    count = payload.get("count")
    if not isinstance(items, list) or isinstance(count, bool) or not isinstance(count, int):
        raise ProcurementSyncError("招采公开接口缺少有效的 count 或 items")
    if count != len(items):
        raise ProcurementSyncError("招采公开接口返回数量不完整，本次未写入")
    for index, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            raise ProcurementSyncError(f"招采公开接口第 {index} 条记录格式错误")
        announcement_id = str(item.get("announcementId") or "").strip()
        if not announcement_id or len(announcement_id) > 128:
            raise ProcurementSyncError(f"招采公开接口第 {index} 条记录缺少有效 ID")
    return items


def _source_timestamp_score(item: dict) -> float:
    timestamps = []
    for key in ("updatedAt", "contentFetchedAt", "sourceImportedAt"):
        parsed = _datetime_or_none(item.get(key))
        if parsed is None:
            continue
        try:
            timestamps.append(parsed.timestamp())
        except (OverflowError, OSError, ValueError):
            continue
    return max(timestamps, default=float("-inf"))


def _duplicate_item_priority(item: dict, response_index: int) -> tuple[bool, bool, float, int, int]:
    content = str(item.get("content") or "")
    return (
        bool(content.strip()),
        _bool_value(item.get("contentIsFull")),
        _source_timestamp_score(item),
        len(content),
        response_index,
    )


def _unique_response_items(source_items: list[dict]) -> tuple[list[dict], int]:
    """Choose the best version when one response repeats a source ID."""

    selected: dict[tuple[str, str], tuple[tuple[bool, bool, float, int, int], dict]] = {}
    duplicate_count = 0
    for response_index, item in enumerate(source_items):
        identity = (
            _source_key(item),
            str(item.get("announcementId") or "").strip(),
        )
        priority = _duplicate_item_priority(item, response_index)
        existing = selected.get(identity)
        if existing is not None:
            duplicate_count += 1
        if existing is None or priority > existing[0]:
            selected[identity] = (priority, item)
    return [item for _priority, item in selected.values()], duplicate_count


def _acquire_procurement_write_lock() -> None:
    """Serialize scheduled sync, replay, and their denormalized pool writes."""

    from django.db import connection

    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [2026081201])


def _fetch_payload(
    target_date: date,
    api_key: str,
    *,
    session=None,
    attempts: int = 3,
) -> dict:
    base_url = str(os.getenv("CRM_PROCUREMENT_API_BASE_URL") or DEFAULT_API_BASE_URL).strip().rstrip("/")
    url = f"{base_url}{PUBLIC_API_PATH}"
    request_headers = {"Authorization": f"Bearer {api_key}"}
    if urlparse(base_url).hostname == INTERNAL_API_SERVICE_HOST:
        request_headers["Host"] = INTERNAL_API_HTTP_HOST
    client = session or requests.Session()
    close_client = session is None
    last_error: Exception | None = None
    try:
        for attempt in range(max(1, attempts)):
            try:
                response = client.get(
                    url,
                    params={"date": target_date.isoformat()},
                    headers=request_headers,
                    timeout=(10, 180),
                )
                if response.status_code in {429, 500, 502, 503, 504} and attempt + 1 < attempts:
                    time.sleep(1 + attempt)
                    continue
                if response.status_code != 200:
                    raise ProcurementSyncError(f"招采公开接口请求失败（HTTP {response.status_code}）")
                try:
                    return response.json()
                except ValueError as exc:
                    raise ProcurementSyncError("招采公开接口没有返回有效 JSON") from exc
            except (requests.Timeout, requests.ConnectionError) as exc:
                last_error = exc
                if attempt + 1 >= attempts:
                    break
                time.sleep(1 + attempt)
    finally:
        if close_client:
            client.close()
    raise ProcurementSyncError("招采公开接口连接失败") from last_error


def _mark_sync_failed(settings_id: int, error: Exception) -> None:
    CrmProcurementRuleSetting.objects.filter(pk=settings_id).update(
        sync_status="failed",
        last_sync_finished_at=timezone.now(),
        last_sync_error=str(error)[:MAX_ERROR_LENGTH],
    )


def _user_pairs(ids: Any, names: Any) -> list[tuple[str, str]]:
    """Normalize parallel user ID/name JSON arrays while preserving order."""

    raw_ids = ids if isinstance(ids, (list, tuple)) else []
    raw_names = names if isinstance(names, (list, tuple)) else []
    result: list[tuple[str, str]] = []
    seen: set[str] = set()
    for index, raw_id in enumerate(raw_ids):
        user_id = str(raw_id or "").strip()
        if not user_id or user_id in seen:
            continue
        seen.add(user_id)
        name = str(raw_names[index] if index < len(raw_names) else "").strip()
        result.append((user_id, name or user_id))
    return result


def _merge_user_pairs(
    existing_ids: Any,
    existing_names: Any,
    additions: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    result = _user_pairs(existing_ids, existing_names)
    seen = {user_id for user_id, _name in result}
    for user_id, name in additions:
        normalized_id = str(user_id or "").strip()
        if not normalized_id or normalized_id in seen:
            continue
        seen.add(normalized_id)
        result.append((normalized_id, str(name or normalized_id).strip() or normalized_id))
    return result


def _source_fields_for_pool(item: dict) -> dict:
    """Return fields copied from the archive into the user-facing pool."""

    model = _announcement_model(item)
    return {
        "source": model.source,
        "subscription_name": model.subscription_name,
        "title": model.title,
        "project_code": model.project_code,
        "project_name": model.project_name,
        "purchaser_org_name": model.purchaser_org_name,
        "bid_supplier_org_name": model.bid_supplier_org_name,
        "purchase_way_name": model.purchase_way_name,
        "first_ann_type_name": model.first_ann_type_name,
        "second_ann_type_name": model.second_ann_type_name,
        "province_name": model.province_name,
        "city_name": model.city_name,
        "district": model.district,
        "province_code": model.province_code,
        "city_code": model.city_code,
        "district_code": model.district_code,
        "region_revision": model.region_revision,
        "region_resolution": model.region_resolution,
        "announcement_url": model.announcement_url,
        "released_time": model.released_time,
        "apply_expire_time": model.apply_expire_time,
        "tender_expire_time": model.tender_expire_time,
        "budget_amount": model.budget_amount,
        "bid_amount": model.bid_amount,
        "content": model.content,
        "content_hash": model.content_hash,
        "pool_stage": model.pool_stage,
    }


def _compatible_pool_source(existing_source: Any, incoming_source: Any, announcement_id: str) -> str:
    existing = str(existing_source or "").strip()
    incoming = str(incoming_source or "").strip()
    concrete_sources = {
        value
        for value in (existing, incoming)
        if value and value != SOURCE
    }
    if len(concrete_sources) > 1:
        raise ProcurementPoolIdentityConflict(
            f"公告 ID {announcement_id} 已属于其他数据源，未写入情报池"
        )
    if existing and existing != SOURCE and incoming == SOURCE:
        return existing
    return incoming or existing or SOURCE


def _upsert_pool_announcement(
    item: dict,
    matched_recipients: list[dict],
    *,
    seen_at=None,
) -> tuple[CrmProcurementAnnouncement, bool, bool]:
    """Create/update a matched pool row without resetting user decisions.

    ``related`` and ``pending`` arrays are legacy denormalizations used by the
    existing CRM API.  Recipient rows are authoritative for each person's
    status; this helper keeps those arrays in sync while preserving ignored or
    converted users when source content is refreshed.
    """

    announcement_id = str(item.get("announcementId") or "").strip()
    source_fields = _source_fields_for_pool(item)
    pool_item = CrmProcurementAnnouncement.objects.select_for_update().filter(
        announcement_id=announcement_id,
    ).first()
    created = pool_item is None
    if created:
        pool_item = _announcement_model(item)
        pool_item.related_user_ids = []
        pool_item.related_user_names = []
        pool_item.pending_user_ids = []
        pool_item.pending_user_names = []
    else:
        source_fields["source"] = _compatible_pool_source(
            pool_item.source,
            source_fields.get("source"),
            announcement_id,
        )

    update_fields = []
    source_changed = False
    for field_name, value in source_fields.items():
        if getattr(pool_item, field_name) == value:
            continue
        setattr(pool_item, field_name, value)
        update_fields.append(field_name)
        source_changed = True
    if seen_at is not None and pool_item.last_seen_at != seen_at:
        pool_item.last_seen_at = seen_at
        update_fields.append("last_seen_at")

    old_related_ids = list(pool_item.related_user_ids or [])
    old_related_names = list(pool_item.related_user_names or [])
    additions = [
        (
            str(row.get("userId") or "").strip(),
            str(row.get("name") or row.get("userId") or "").strip(),
        )
        for row in matched_recipients
        if str(row.get("userId") or "").strip()
    ]
    related_pairs = _merge_user_pairs(
        pool_item.related_user_ids,
        pool_item.related_user_names,
        additions,
    )
    pool_item.related_user_ids = [user_id for user_id, _name in related_pairs]
    pool_item.related_user_names = [name for _user_id, name in related_pairs]
    if pool_item.related_user_ids != old_related_ids:
        update_fields.append("related_user_ids")
    if pool_item.related_user_names != old_related_names:
        update_fields.append("related_user_names")

    # Add only recipients that are currently pending.  Existing ignored or
    # converted rows intentionally remain out of the pending arrays.
    pending_additions = []
    processed_user_ids = set()
    for row in matched_recipients:
        user_id = str(row.get("userId") or "").strip()
        if not user_id:
            continue
        recipient = CrmProcurementAnnouncementRecipient.objects.filter(
            announcement_id=announcement_id,
            user_id=user_id,
        ).first()
        if recipient is None or recipient.status == CrmProcurementAnnouncementRecipient.STATUS_PENDING:
            pending_additions.append((user_id, str(row.get("name") or user_id).strip() or user_id))
        else:
            processed_user_ids.add(user_id)
    old_pending_ids = list(pool_item.pending_user_ids or [])
    old_pending_names = list(pool_item.pending_user_names or [])
    pending_pairs = _merge_user_pairs(
        pool_item.pending_user_ids,
        pool_item.pending_user_names,
        pending_additions,
    )
    if processed_user_ids:
        pending_pairs = [pair for pair in pending_pairs if pair[0] not in processed_user_ids]
    pool_item.pending_user_ids = [user_id for user_id, _name in pending_pairs]
    pool_item.pending_user_names = [name for _user_id, name in pending_pairs]
    if pool_item.pending_user_ids != old_pending_ids:
        update_fields.append("pending_user_ids")
    if pool_item.pending_user_names != old_pending_names:
        update_fields.append("pending_user_names")

    # The legacy pool status is global, while recipient status is per person.
    # Any pending recipient must keep the pool visible in "我的待处理"; existing
    # converted/ignored recipient rows themselves are never changed here.
    old_process_status = pool_item.process_status
    if created:
        pool_item.process_status = CrmProcurementAnnouncement.PROCESS_PENDING
    elif pool_item.pending_user_ids:
        pool_item.process_status = CrmProcurementAnnouncement.PROCESS_PENDING
    elif CrmProcurementAnnouncementRecipient.objects.filter(
        announcement_id=announcement_id,
        status=CrmProcurementAnnouncementRecipient.STATUS_PENDING,
    ).exists():
        pool_item.process_status = CrmProcurementAnnouncement.PROCESS_PENDING
    elif pool_item.process_status == CrmProcurementAnnouncement.PROCESS_PENDING:
        has_converted_recipient = CrmProcurementAnnouncementRecipient.objects.filter(
            announcement_id=announcement_id,
            status=CrmProcurementAnnouncementRecipient.STATUS_CONVERTED,
        ).exists()
        pool_item.process_status = (
            CrmProcurementAnnouncement.PROCESS_CONVERTED
            if has_converted_recipient
            else CrmProcurementAnnouncement.PROCESS_INVALID
        )
    if pool_item.process_status != old_process_status:
        update_fields.append("process_status")
    if created:
        pool_item.save(force_insert=True)
    elif update_fields:
        pool_item.save(update_fields=update_fields)
    return pool_item, created, source_changed


def _upsert_recipient(
    announcement: CrmProcurementAnnouncement,
    row: dict,
    *,
    content_hash: str,
    preserve_existing: bool = False,
) -> tuple[CrmProcurementAnnouncementRecipient, bool]:
    """Record a keep decision while preserving a user's manual status."""

    user_id = str(row.get("userId") or "").strip()
    user_name = str(row.get("name") or user_id).strip() or user_id
    recipient, created = CrmProcurementAnnouncementRecipient.objects.select_for_update().get_or_create(
        announcement=announcement,
        user_id=user_id,
        defaults={
            "user_name": user_name,
            "status": CrmProcurementAnnouncementRecipient.STATUS_PENDING,
            "rule_mode": str(row.get("ruleMode") or CrmProcurementAnnouncementRecipient.RULE_CUSTOM),
            "rule_revision": int(row.get("ruleRevision") or 1),
            "matched_fields": list(row.get("matchedFields") or []),
            "content_hash": content_hash,
        },
    )
    if created:
        return recipient, True
    if preserve_existing and recipient.status != CrmProcurementAnnouncementRecipient.STATUS_PENDING:
        return recipient, False

    recipient.user_name = recipient.user_name or user_name
    recipient.rule_mode = str(row.get("ruleMode") or recipient.rule_mode or CrmProcurementAnnouncementRecipient.RULE_CUSTOM)
    recipient.rule_revision = int(row.get("ruleRevision") or recipient.rule_revision or 1)
    recipient.matched_fields = list(row.get("matchedFields") or [])
    recipient.content_hash = content_hash
    recipient.save(update_fields=[
        "user_name",
        "rule_mode",
        "rule_revision",
        "matched_fields",
        "content_hash",
        "updated_at",
    ])
    return recipient, False


def _upsert_rule_evaluation(
    archive: CrmProcurementAnnouncementArchive,
    rule: CrmProcurementUserRule,
    decision: str,
    matched_fields: list[str],
) -> CrmProcurementAnnouncementRuleEvaluation:
    rule_revision = int(rule.revision or 1)
    evaluation, _created = CrmProcurementAnnouncementRuleEvaluation.objects.select_for_update().get_or_create(
        archive=archive,
        user_id=str(rule.user_id),
        content_hash=str(archive.content_hash or ""),
        match_hash=str(archive.payload_hash or ""),
        rule_revision=rule_revision,
        defaults={
            "decision": decision,
            "rule_mode": str(rule.mode or CrmProcurementAnnouncementRuleEvaluation._meta.get_field("rule_mode").default or "custom"),
            "matched_fields": list(matched_fields or []),
        },
    )
    if not _created:
        next_mode = str(
            rule.mode
            or CrmProcurementAnnouncementRuleEvaluation._meta.get_field("rule_mode").default
            or "custom"
        )
        next_matches = list(matched_fields or [])
        if (
            evaluation.decision != decision
            or evaluation.rule_mode != next_mode
            or evaluation.matched_fields != next_matches
        ):
            evaluation.decision = decision
            evaluation.rule_mode = next_mode
            evaluation.matched_fields = next_matches
            evaluation.save(update_fields=["decision", "rule_mode", "matched_fields", "evaluated_at"])
    return evaluation


def _upsert_processed_summary(
    *,
    source: str,
    announcement_id: str,
    target_date: date,
    decision: str,
    rule_revision: int,
    content_hash: str,
    payload_hash: str,
    evaluated: bool,
    seen_at=None,
) -> CrmProcurementProcessedAnnouncement:
    defaults = {
        "released_date": target_date,
        "decision": decision,
        "rule_revision": int(rule_revision or 1),
        "content_hash": content_hash,
        "payload_hash": payload_hash,
        "last_seen_at": seen_at,
        "last_evaluated_at": seen_at if evaluated else None,
    }
    row = CrmProcurementProcessedAnnouncement.objects.select_for_update().filter(
        source=source,
        announcement_id=announcement_id,
    ).first()
    if row is None and source != SOURCE:
        legacy_row = CrmProcurementProcessedAnnouncement.objects.select_for_update().filter(
            source=SOURCE,
            announcement_id=announcement_id,
        ).first()
        if legacy_row is not None:
            legacy_row.source = source
            legacy_row.save(update_fields=["source"])
            row = legacy_row
    if row is None:
        row = CrmProcurementProcessedAnnouncement.objects.create(
            source=source,
            announcement_id=announcement_id,
            **defaults,
        )
        return row
    row.released_date = target_date
    if evaluated:
        row.decision = decision
        row.rule_revision = int(rule_revision or 1)
        row.last_evaluated_at = seen_at
    row.content_hash = content_hash
    row.payload_hash = payload_hash
    row.last_seen_at = seen_at
    update_fields = ["released_date", "content_hash", "payload_hash", "last_seen_at"]
    if evaluated:
        update_fields.extend(["decision", "rule_revision", "last_evaluated_at"])
    row.save(update_fields=update_fields)
    return row


def _archive_as_source_item(archive: CrmProcurementAnnouncementArchive) -> dict:
    # Replay uses only normalized archive columns.  In particular, do not
    # touch the deferred source_payload JSON field and accidentally issue one
    # extra query for every archived announcement.
    return {
        "announcementId": archive.announcement_id,
        "source": archive.source,
        "subscriptionName": archive.subscription_name,
        "title": archive.title,
        "projectCode": archive.project_code,
        "projectName": archive.project_name,
        "purchaserOrgName": archive.purchaser_org_name,
        "bidSupplierOrgName": archive.bid_supplier_org_name,
        "purchaseWayName": archive.purchase_way_name,
        "firstAnnTypeName": archive.first_ann_type_name,
        "secondAnnTypeName": archive.second_ann_type_name,
        "provinceName": archive.province_name,
        "cityName": archive.city_name,
        "provinceCode": archive.province_code,
        "cityCode": archive.city_code,
        "districtCode": archive.district_code,
        "regionResolution": archive.region_resolution,
        "announcementUrl": archive.announcement_url,
        "releasedTime": archive.released_time.isoformat() if archive.released_time else "",
        "applyExpireTime": archive.apply_expire_time.isoformat() if archive.apply_expire_time else "",
        "tenderExpireTime": archive.tender_expire_time.isoformat() if archive.tender_expire_time else "",
        "budgetAmount": str(archive.budget_amount) if archive.budget_amount is not None else "",
        "bidAmount": str(archive.bid_amount) if archive.bid_amount is not None else "",
        "content": archive.content,
        "contentIsFull": archive.content_is_full,
    }


def _replay_date_boundaries(start_date: date, end_date: date) -> tuple[datetime, datetime]:
    if type(start_date) is not date or type(end_date) is not date:
        raise ProcurementReplayError("历史筛选日期必须是 date")
    if start_date > end_date:
        raise ProcurementReplayError("开始日期不能晚于结束日期")
    if (end_date - start_date).days > 365:
        raise ProcurementReplayError("历史筛选日期范围不能超过 366 天")
    if end_date > timezone.localdate(timezone=BEIJING_TIMEZONE):
        raise ProcurementReplayError("结束日期不能晚于今天")
    start_at = datetime.combine(start_date, datetime.min.time(), tzinfo=BEIJING_TIMEZONE)
    end_at = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), tzinfo=BEIJING_TIMEZONE)
    return start_at, end_at


def _replay_archive_batch(
    rule: CrmProcurementUserRule,
    archives: list[CrmProcurementAnnouncementArchive],
    preferred_keys: set[str],
    ambiguous_announcement_ids: set[str],
    stats: dict,
) -> tuple[set[str], set[str]]:
    user_id = str(rule.user_id)
    rule_revision = int(rule.revision or 1)
    existing_opportunity_ids = _existing_lecai_opportunity_announcement_ids(
        archive.announcement_id
        for archive in archives
        if archive.source in LECAI_SOURCE_NAMESPACES
    )
    matched_announcement_ids = set()
    protected_announcement_ids = set()
    evaluated_rows: list[tuple[CrmProcurementAnnouncementArchive, dict, str, list[str]]] = []
    for archive in archives:
        stats["scannedCount"] += 1
        province_matched = archive.province_code in preferred_keys
        if province_matched:
            stats["provinceMatchedCount"] += 1
        if archive.announcement_id in ambiguous_announcement_ids:
            protected_announcement_ids.add(archive.announcement_id)
            continue
        if (
            archive.source in LECAI_SOURCE_NAMESPACES
            and archive.announcement_id in existing_opportunity_ids
        ):
            if province_matched:
                stats["existingOpportunityCount"] += 1
            protected_announcement_ids.add(archive.announcement_id)
            continue
        if not province_matched:
            continue
        item = _archive_as_source_item(archive)
        decision, matched_fields = evaluate_announcement_with_matches(
            item,
            keywords=rule.keywords or {},
            enabled=rule.enabled or {},
        )
        evaluated_rows.append((archive, item, decision, matched_fields))
        if decision == "keep":
            stats["matchedCount"] += 1
            matched_announcement_ids.add(archive.announcement_id)
        elif decision == "excluded":
            stats["excludedCount"] += 1
        else:
            stats["unmatchedCount"] += 1

    archive_ids = [archive.pk for archive, _item, _decision, _fields in evaluated_rows]
    existing_evaluations = {
        (
            evaluation.archive_id,
            str(evaluation.content_hash or ""),
            str(evaluation.match_hash or ""),
        ): evaluation
        for evaluation in CrmProcurementAnnouncementRuleEvaluation.objects.select_for_update().filter(
            archive_id__in=archive_ids,
            user_id=user_id,
            rule_revision=rule_revision,
        )
    }
    evaluation_now = timezone.now()
    new_evaluations = []
    changed_evaluations = []
    for archive, _item, decision, matched_fields in evaluated_rows:
        evaluation_key = (
            archive.pk,
            str(archive.content_hash or ""),
            str(archive.payload_hash or ""),
        )
        evaluation = existing_evaluations.get(evaluation_key)
        if evaluation is None:
            new_evaluations.append(CrmProcurementAnnouncementRuleEvaluation(
                archive=archive,
                user_id=user_id,
                decision=decision,
                rule_mode=CrmProcurementUserRule.MODE_CUSTOM,
                rule_revision=rule_revision,
                matched_fields=list(matched_fields or []),
                content_hash=str(archive.content_hash or ""),
                match_hash=str(archive.payload_hash or ""),
            ))
            continue
        next_matches = list(matched_fields or [])
        if evaluation.decision == decision and evaluation.matched_fields == next_matches:
            continue
        evaluation.decision = decision
        evaluation.rule_mode = CrmProcurementUserRule.MODE_CUSTOM
        evaluation.matched_fields = next_matches
        evaluation.evaluated_at = evaluation_now
        changed_evaluations.append(evaluation)
    if new_evaluations:
        CrmProcurementAnnouncementRuleEvaluation.objects.bulk_create(
            new_evaluations,
            batch_size=500,
            ignore_conflicts=True,
        )
    if changed_evaluations:
        CrmProcurementAnnouncementRuleEvaluation.objects.bulk_update(
            changed_evaluations,
            ["decision", "rule_mode", "matched_fields", "evaluated_at"],
            batch_size=500,
        )

    matched_rows = [row for row in evaluated_rows if row[2] == "keep"]
    matched_ids = {archive.announcement_id for archive, _item, _decision, _fields in matched_rows}
    pool_sources = dict(
        CrmProcurementAnnouncement.objects.filter(announcement_id__in=matched_ids)
        .values_list("announcement_id", "source")
    )
    for archive, item, _decision, matched_fields in matched_rows:
        try:
            _compatible_pool_source(
                pool_sources.get(archive.announcement_id),
                archive.source,
                archive.announcement_id,
            )
        except ProcurementPoolIdentityConflict:
            stats["sourceConflictCount"] += 1
            protected_announcement_ids.add(archive.announcement_id)
            continue
        recipient_row = {
            "userId": user_id,
            "name": str(rule.user.name or user_id),
            "ruleMode": CrmProcurementAnnouncementRecipient.RULE_CUSTOM,
            "ruleRevision": rule_revision,
            "matchedFields": matched_fields,
        }
        try:
            pool_item, _pool_created, _pool_changed = _upsert_pool_announcement(
                item,
                [recipient_row],
                seen_at=archive.last_seen_at,
            )
        except ProcurementPoolIdentityConflict:
            stats["sourceConflictCount"] += 1
            protected_announcement_ids.add(archive.announcement_id)
            continue
        pool_sources[archive.announcement_id] = pool_item.source
        recipient, recipient_created = _upsert_recipient(
            pool_item,
            recipient_row,
            content_hash=archive.content_hash,
            preserve_existing=True,
        )
        if recipient_created:
            stats["addedCount"] += 1
        else:
            stats["existingRecipientCount"] += 1
        if recipient.status == CrmProcurementAnnouncementRecipient.STATUS_PENDING:
            stats["matchedPendingCount"] += 1
        else:
            stats["preservedProcessedCount"] += 1
    return matched_announcement_ids, protected_announcement_ids


def _remove_stale_pending_recipient(
    announcement: CrmProcurementAnnouncement,
    user_id: str,
    *,
    expected_source: str,
) -> str:
    recipient = (
        CrmProcurementAnnouncementRecipient.objects.select_for_update()
        .filter(announcement=announcement, user_id=user_id)
        .first()
    )
    related_pairs = _user_pairs(announcement.related_user_ids, announcement.related_user_names)
    pending_pairs = _user_pairs(announcement.pending_user_ids, announcement.pending_user_names)
    has_pending_marker = user_id in {row_id for row_id, _name in pending_pairs}
    processed_recipient = recipient is not None and recipient.status != CrmProcurementAnnouncementRecipient.STATUS_PENDING
    if processed_recipient and not has_pending_marker:
        return "preserved"
    if not processed_recipient and recipient is None and not has_pending_marker:
        return "none"

    try:
        _compatible_pool_source(announcement.source, expected_source, announcement.announcement_id)
    except ProcurementPoolIdentityConflict:
        return "none"

    announcement.pending_user_ids = [row_id for row_id, _name in pending_pairs if row_id != user_id]
    announcement.pending_user_names = [name for row_id, name in pending_pairs if row_id != user_id]
    if not processed_recipient:
        if recipient is not None:
            recipient.delete()
        announcement.related_user_ids = [row_id for row_id, _name in related_pairs if row_id != user_id]
        announcement.related_user_names = [name for row_id, name in related_pairs if row_id != user_id]

    has_pending_recipient = CrmProcurementAnnouncementRecipient.objects.filter(
        announcement=announcement,
        status=CrmProcurementAnnouncementRecipient.STATUS_PENDING,
    ).exists()
    if announcement.pending_user_ids or has_pending_recipient:
        announcement.process_status = CrmProcurementAnnouncement.PROCESS_PENDING
    else:
        has_converted_recipient = CrmProcurementAnnouncementRecipient.objects.filter(
            announcement=announcement,
            status=CrmProcurementAnnouncementRecipient.STATUS_CONVERTED,
        ).exists()
        if announcement.process_status == CrmProcurementAnnouncement.PROCESS_PENDING:
            announcement.process_status = (
                CrmProcurementAnnouncement.PROCESS_CONVERTED
                if has_converted_recipient
                else CrmProcurementAnnouncement.PROCESS_INVALID
            )

    announcement.save(update_fields=[
        "related_user_ids",
        "related_user_names",
        "pending_user_ids",
        "pending_user_names",
        "process_status",
    ])
    return "repaired" if processed_recipient else "removed"


def _remove_unmatched_pending_recipients(
    user_id: str,
    archive_sources: dict[str, str],
    matched_announcement_ids: set[str],
    protected_announcement_ids: set[str],
    stats: dict,
) -> None:
    candidate_ids = sorted(set(archive_sources) - matched_announcement_ids - protected_announcement_ids)
    if not candidate_ids:
        return
    for offset in range(0, len(candidate_ids), 5000):
        batch_ids = candidate_ids[offset : offset + 5000]
        for announcement in (
            CrmProcurementAnnouncement.objects.select_for_update()
            .filter(announcement_id__in=batch_ids)
            .order_by("announcement_id")
        ):
            change = _remove_stale_pending_recipient(
                announcement,
                user_id,
                expected_source=archive_sources[announcement.announcement_id],
            )
            if change == "removed":
                stats["removedPendingCount"] += 1
            elif change == "repaired":
                stats["preservedProcessedCount"] += 1
                stats["repairedProcessedPendingIndexCount"] += 1
            elif change == "preserved":
                stats["preservedProcessedCount"] += 1
            if (
                change == "removed"
                and not announcement.related_user_ids
                and not announcement.pending_user_ids
                and not CrmProcurementAnnouncementRecipient.objects.filter(announcement=announcement).exists()
            ):
                announcement.delete()


def _count_pending_recipients(user_id: str, announcement_ids: set[str]) -> int:
    ordered_ids = sorted(announcement_ids)
    return sum(
        CrmProcurementAnnouncementRecipient.objects.filter(
            user_id=user_id,
            status=CrmProcurementAnnouncementRecipient.STATUS_PENDING,
            announcement_id__in=ordered_ids[offset : offset + 5000],
        ).count()
        for offset in range(0, len(ordered_ids), 5000)
    )


def replay_archived_announcements_for_user(
    user: Employee,
    start_date: date,
    end_date: date,
) -> dict:
    """Re-evaluate archived announcements without changing prior decisions."""

    start_at, end_at = _replay_date_boundaries(start_date, end_date)
    user_id = str(getattr(user, "user_id", "") or "").strip()
    if not user_id:
        raise ProcurementReplayError("重新筛选人员无效")

    with transaction.atomic():
        _acquire_procurement_write_lock()
        rule = (
            CrmProcurementUserRule.objects.select_for_update()
            .select_related("user")
            .filter(user_id=user_id)
            .first()
        )
        preferred_keys = (
            _rule_province_keys(rule)
            if rule is not None and rule.mode == CrmProcurementUserRule.MODE_CUSTOM
            else set()
        )

        archive_queryset = (
            CrmProcurementAnnouncementArchive.objects
            .defer("source_payload")
            .filter(
                released_time__gte=start_at,
                released_time__lt=end_at,
            )
            .order_by("released_time", "source", "announcement_id")
        )
        archive_sources: dict[str, str] = {}
        ambiguous_announcement_ids: set[str] = set()
        for announcement_id, source in archive_queryset.values_list("announcement_id", "source").iterator(chunk_size=1000):
            announcement_id = str(announcement_id or "").strip()
            if not announcement_id:
                continue
            try:
                archive_sources[announcement_id] = _compatible_pool_source(
                    archive_sources.get(announcement_id),
                    source,
                    announcement_id,
                )
            except ProcurementPoolIdentityConflict:
                ambiguous_announcement_ids.add(announcement_id)

        stats = {
            "userId": user_id,
            "userName": str((rule.user.name if rule is not None else user.name) or user_id),
            "startDate": start_date.isoformat(),
            "endDate": end_date.isoformat(),
            "scannedCount": 0,
            "provinceMatchedCount": 0,
            "matchedCount": 0,
            "unmatchedCount": 0,
            "excludedCount": 0,
            "existingRecipientCount": 0,
            "existingOpportunityCount": 0,
            "sourceConflictCount": 0,
            "addedCount": 0,
            "removedPendingCount": 0,
            "matchedPendingCount": 0,
            "preservedProcessedCount": 0,
            "repairedProcessedPendingIndexCount": 0,
        }
        stats["sourceConflictCount"] = len(ambiguous_announcement_ids)
        archive_batch = []
        matched_announcement_ids = set()
        protected_announcement_ids = set()
        if preferred_keys:
            for archive in archive_queryset.iterator(chunk_size=500):
                archive_batch.append(archive)
                if len(archive_batch) < 500:
                    continue
                matched_ids, protected_ids = _replay_archive_batch(
                    rule,
                    archive_batch,
                    preferred_keys,
                    ambiguous_announcement_ids,
                    stats,
                )
                matched_announcement_ids.update(matched_ids)
                protected_announcement_ids.update(protected_ids)
                archive_batch = []
            if archive_batch:
                matched_ids, protected_ids = _replay_archive_batch(
                    rule,
                    archive_batch,
                    preferred_keys,
                    ambiguous_announcement_ids,
                    stats,
                )
                matched_announcement_ids.update(matched_ids)
                protected_announcement_ids.update(protected_ids)
        else:
            stats["scannedCount"] = archive_queryset.count()
            existing_opportunity_ids = _existing_lecai_opportunity_announcement_ids(
                archive_queryset.filter(source__in=LECAI_SOURCE_NAMESPACES)
                .values_list("announcement_id", flat=True)
            )
            protected_announcement_ids.update(existing_opportunity_ids)
            stats["existingOpportunityCount"] = len(existing_opportunity_ids)

        _remove_unmatched_pending_recipients(
            user_id,
            archive_sources,
            matched_announcement_ids,
            protected_announcement_ids | ambiguous_announcement_ids,
            stats,
        )
        stats["remainingPendingCount"] = _count_pending_recipients(user_id, matched_announcement_ids)
        return stats


def sync_announcements_for_date(
    target_date: date,
    settings: CrmProcurementRuleSetting | None = None,
    session=None,
) -> dict:
    if not isinstance(target_date, date):
        raise ProcurementSyncError("同步日期必须是 date")
    settings = settings or get_or_create_settings()
    initial_revision = int(settings.revision or 1)
    initial_ciphertext = str(settings.api_key_ciphertext or "")
    api_key = decrypt_api_key(initial_ciphertext)
    if not api_key:
        raise ProcurementSyncError("请先在情报设置中填写接口密钥")

    started_at = timezone.now()
    CrmProcurementRuleSetting.objects.filter(pk=settings.pk).update(
        sync_status="running",
        last_sync_started_at=started_at,
        last_sync_finished_at=None,
        last_sync_error="",
    )
    try:
        payload = _fetch_payload(target_date, api_key, session=session)
        source_items = _validate_payload(payload, target_date)
        stats = {
            "date": target_date.isoformat(),
            "received": len(source_items),
            "responseDuplicate": 0,
            "alreadyProcessed": 0,
            "emptyContent": 0,
            "unmatched": 0,
            "excluded": 0,
            "noAssignee": 0,
            "existingPool": 0,
            "existingOpportunity": 0,
            "saved": 0,
            "archived": 0,
            "archivedExisting": 0,
            "archiveUpdated": 0,
            "evaluationSkipped": 0,
            "sourceConflicts": 0,
            "recipientCandidates": 0,
            "recipientMatched": 0,
            "recipientUnmatched": 0,
            "recipientExcluded": 0,
        }

        with transaction.atomic():
            _acquire_procurement_write_lock()
            locked_settings = CrmProcurementRuleSetting.objects.select_for_update().get(pk=settings.pk)
            if (
                int(locked_settings.revision or 1) != initial_revision
                or str(locked_settings.api_key_ciphertext or "") != initial_ciphertext
            ):
                raise ProcurementSyncError("情报设置在同步期间已修改，请重新同步")

            unique_items, stats["responseDuplicate"] = _unique_response_items(source_items)
            existing_opportunity_ids = _existing_lecai_opportunity_announcement_ids(
                item.get("announcementId")
                for item in unique_items
                if _source_key(item) in LECAI_SOURCE_NAMESPACES
            )

            rules_by_province = _personal_rules_by_province()
            sync_seen_at = timezone.now()
            for item in unique_items:
                announcement_id = str(item.get("announcementId") or "").strip()
                content = str(item.get("content") or "")
                if not content.strip():
                    # Empty source rows do not enter either the archive or the
                    # processed ledger.  A later three-day pull can therefore
                    # ingest them once the source app has fetched the body.
                    stats["emptyContent"] += 1
                    continue

                source = _source_key(item)
                legacy_processed = CrmProcurementProcessedAnnouncement.objects.select_for_update().filter(
                    source=source,
                    announcement_id=announcement_id,
                ).first()
                # Deployments before the source field existed stored all rows
                # under SOURCE even though the payload already said 乐采.
                if legacy_processed is None and source != SOURCE:
                    legacy_processed = CrmProcurementProcessedAnnouncement.objects.select_for_update().filter(
                        source=SOURCE,
                        announcement_id=announcement_id,
                    ).first()

                archive, archive_created, _content_changed, payload_changed = _upsert_archive(
                    item,
                    target_date,
                    seen_at=sync_seen_at,
                )
                if archive_created:
                    stats["archived"] += 1
                else:
                    stats["archivedExisting"] += 1
                    stats["alreadyProcessed"] += 1
                    if payload_changed:
                        stats["archiveUpdated"] += 1

                if (
                    source in LECAI_SOURCE_NAMESPACES
                    and announcement_id in existing_opportunity_ids
                ):
                    stats["existingOpportunity"] += 1
                    _upsert_processed_summary(
                        source=source,
                        announcement_id=announcement_id,
                        target_date=target_date,
                        decision="converted_opportunity",
                        rule_revision=int(locked_settings.revision or 1),
                        content_hash=archive.content_hash,
                        payload_hash=archive.payload_hash,
                        evaluated=True,
                        seen_at=sync_seen_at,
                    )
                    continue

                pool_item = CrmProcurementAnnouncement.objects.select_for_update().filter(
                    announcement_id=announcement_id,
                ).first()
                if pool_item is not None:
                    stats["existingPool"] += 1

                # A legacy unmatched/excluded/no-assignee row proves this
                # announcement existed before the archive table.  Archive it
                # now but do not replay it through today's edited rules.
                legacy_seen_without_pool = (
                    archive_created
                    and legacy_processed is not None
                    and pool_item is None
                    and str(legacy_processed.decision or "") != "empty_content"
                )
                # The stable payload hash includes every rule input (title,
                # body, purchaser, and province) but ignores crawler/import
                # timestamps.  Therefore metadata corrections are evaluated,
                # while a routine three-day refresh is not replayed.
                should_evaluate = archive_created or payload_changed
                if legacy_seen_without_pool:
                    should_evaluate = False

                if not should_evaluate:
                    stats["evaluationSkipped"] += 1
                    if pool_item is not None:
                        source_fields = _source_fields_for_pool(item)
                        try:
                            source_fields["source"] = _compatible_pool_source(
                                pool_item.source,
                                source_fields.get("source"),
                                announcement_id,
                            )
                        except ProcurementPoolIdentityConflict:
                            stats["sourceConflicts"] += 1
                        else:
                            update_fields = []
                            for field_name, value in source_fields.items():
                                if getattr(pool_item, field_name) == value:
                                    continue
                                setattr(pool_item, field_name, value)
                                update_fields.append(field_name)
                            if pool_item.last_seen_at != sync_seen_at:
                                pool_item.last_seen_at = sync_seen_at
                                update_fields.append("last_seen_at")
                            if update_fields:
                                pool_item.save(update_fields=update_fields)
                    _upsert_processed_summary(
                        source=source,
                        announcement_id=announcement_id,
                        target_date=target_date,
                        decision=str(legacy_processed.decision if legacy_processed else "archived"),
                        rule_revision=int(legacy_processed.rule_revision if legacy_processed else locked_settings.revision or 1),
                        content_hash=archive.content_hash,
                        payload_hash=archive.payload_hash,
                        evaluated=False,
                        seen_at=sync_seen_at,
                    )
                    continue

                personal_rules = rules_by_province.get(
                    _province_match_key(item.get("provinceName")),
                    [],
                )
                if not personal_rules:
                    stats["noAssignee"] += 1
                    _upsert_processed_summary(
                        source=source,
                        announcement_id=announcement_id,
                        target_date=target_date,
                        decision="no_assignee",
                        rule_revision=int(locked_settings.revision or 1),
                        content_hash=archive.content_hash,
                        payload_hash=archive.payload_hash,
                        evaluated=True,
                        seen_at=sync_seen_at,
                    )
                    continue

                stats["recipientCandidates"] += len(personal_rules)
                matched_recipients = []
                recipient_decisions = []
                for personal_rule in personal_rules:
                    decision, matched_fields = evaluate_announcement_with_matches(
                        item,
                        keywords=personal_rule.keywords or {},
                        enabled=personal_rule.enabled or {},
                    )
                    recipient_decisions.append(decision)
                    _upsert_rule_evaluation(
                        archive,
                        personal_rule,
                        decision,
                        matched_fields,
                    )
                    if decision == "keep":
                        stats["recipientMatched"] += 1
                        matched_recipients.append({
                            "userId": personal_rule.user_id,
                            "name": personal_rule.user.name or personal_rule.user_id,
                            "ruleMode": CrmProcurementAnnouncementRecipient.RULE_CUSTOM,
                            "ruleRevision": int(personal_rule.revision or 1),
                            "matchedFields": matched_fields,
                        })
                    elif decision == "excluded":
                        stats["recipientExcluded"] += 1
                    else:
                        stats["recipientUnmatched"] += 1

                if not matched_recipients:
                    decision = "excluded" if "excluded" in recipient_decisions else "unmatched"
                    stats[decision] += 1
                    _upsert_processed_summary(
                        source=source,
                        announcement_id=announcement_id,
                        target_date=target_date,
                        decision=decision,
                        rule_revision=int(locked_settings.revision or 1),
                        content_hash=archive.content_hash,
                        payload_hash=archive.payload_hash,
                        evaluated=True,
                        seen_at=sync_seen_at,
                    )
                    continue

                try:
                    pool_item, pool_created, _pool_changed = _upsert_pool_announcement(
                        item,
                        matched_recipients,
                        seen_at=sync_seen_at,
                    )
                except ProcurementPoolIdentityConflict:
                    stats["sourceConflicts"] += 1
                    _upsert_processed_summary(
                        source=source,
                        announcement_id=announcement_id,
                        target_date=target_date,
                        decision="source_conflict",
                        rule_revision=int(locked_settings.revision or 1),
                        content_hash=archive.content_hash,
                        payload_hash=archive.payload_hash,
                        evaluated=True,
                        seen_at=sync_seen_at,
                    )
                    continue
                if pool_created:
                    stats["saved"] += 1
                for row in matched_recipients:
                    _upsert_recipient(
                        pool_item,
                        row,
                        content_hash=archive.content_hash,
                    )
                _upsert_processed_summary(
                    source=source,
                    announcement_id=announcement_id,
                    target_date=target_date,
                    decision="keep",
                    rule_revision=int(locked_settings.revision or 1),
                    content_hash=archive.content_hash,
                    payload_hash=archive.payload_hash,
                    evaluated=True,
                    seen_at=sync_seen_at,
                )

            finished_at = timezone.now()
            locked_settings.sync_status = "success"
            locked_settings.last_sync_finished_at = finished_at
            locked_settings.last_sync_success_at = finished_at
            locked_settings.last_sync_stats = stats
            locked_settings.last_sync_error = ""
            locked_settings.save(update_fields=[
                "sync_status",
                "last_sync_finished_at",
                "last_sync_success_at",
                "last_sync_stats",
                "last_sync_error",
            ])
        return stats
    except Exception as exc:
        _mark_sync_failed(settings.pk, exc)
        raise
