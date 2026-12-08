from __future__ import annotations

import calendar
import hashlib
import json
import logging
import mimetypes
import re
import uuid
from copy import deepcopy
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.db.models import Case, CharField, Count, Exists, F, OuterRef, Q, Sum, Value, When
from django.db.models.functions import Concat
from django.http import FileResponse, JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods
from .customer_aliases import normalize_customer_references
from .worklog_entries import normalize_entry_details, sync_contacts
from .worklog_online import normalize_entries, serialize_entries, validate_entries, replace_entries
from . import worklog_review
from . import worklog_customer_entries
from .visit_counting import participant_query, daily_customer_visit_key, visit_participants

from ..models import (
    CrmCustomer,
    CrmVisit,
    CrmWorkLog,
    CrmWorkLogAttachment,
    CrmWorkLogReportTarget,
    CrmWorkLogVisitDetail,
    CrmPermissionRule,
    Department,
    DepartmentEmployee,
    Employee,
)
from ..org.queries import get_request_permission_user_id, request_can_use_system_admin
from .permissions import (
    build_crm_sales_org_scope,
    crm_sales_org_is_configured,
    get_crm_enabled_department_ids,
    get_crm_sales_org_related_users_by_province,
    get_crm_sales_org_department_rows_for_user_ids,
    get_user_crm_scope,
)


WORK_LOG_TIME_ZONE = ZoneInfo("Asia/Shanghai")
WORK_LOG_ATTACHMENT_DIR = "crm_work_logs"
WORK_LOG_ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024
WORK_LOG_ATTACHMENT_MAX_FILES_PER_REQUEST = 10
WORK_LOG_ATTACHMENT_MAX_FILES_PER_LOG = 30
WORK_LOG_ATTACHMENT_MAX_TOTAL_SIZE = 100 * 1024 * 1024
WORK_LOG_ATTACHMENT_ALLOWED_EXTENSIONS = {
    ".bmp", ".csv", ".doc", ".docx", ".gif", ".jpeg", ".jpg", ".pdf",
    ".png", ".ppt", ".pptx", ".rar", ".txt", ".webp", ".xls", ".xlsx", ".zip",
}
WORK_LOG_ATTACHMENT_ALLOWED_CONTENT_TYPES = {
    "application/csv", "application/msword", "application/octet-stream", "application/pdf",
    "application/rtf", "application/vnd.ms-excel", "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/x-rar-compressed", "application/zip", "image/bmp", "image/gif",
    "image/jpeg", "image/png", "image/webp", "text/csv", "text/plain",
}
WORK_LOG_MAX_VISIT_ITEMS = 100
WORK_LOG_MAX_REPORT_TARGETS = 50
WORK_LOG_MAX_TEXT_LENGTH = 50_000
WORK_LOG_MAX_JSON_BYTES = 500_000
WORK_LOG_CUSTOMER_INITIAL_LIMIT = 100
WORK_LOG_CUSTOMER_SEARCH_LIMIT = 50
WORK_LOG_CUSTOMER_SEARCH_MAX_LIMIT = 100
WORK_LOG_HISTORY_SOURCE_LIMIT = 1_000
WORK_LOG_HISTORY_PER_FIELD_LIMIT = 20
WORK_LOG_HISTORY_FIELDS = (
    "people",
    "otherContent",
    "objectRecord",
    "discoveries",
    "problems",
    "nextActions",
    "dealerOrg",
    "currentYearProjects",
    "historicalRelatedProjects",
    "dealerUserRelations",
    "cooperationProducts",
)
WORK_LOG_DETAIL_ID_RE = re.compile(r"^[0-9A-Za-z._:-]{1,64}$")
WORK_LOG_SECTION_RE = re.compile(r"^[0-9A-Za-z_-]{1,32}$")
WORK_LOG_SLOT_KEY_RE = re.compile(r"^[0-9A-Za-z._:-]{1,128}$")
WORK_LOG_SALES_PERMISSIONS = {"admin", "user"}


logger = logging.getLogger(__name__)


class WorkLogPayloadError(ValueError):
    pass


def _json_response_error(message: str, status: int = 400, code: str = "") -> JsonResponse:
    payload = {"error": message}
    if code:
        payload["code"] = code
    return JsonResponse(payload, status=status)


def _request_context(request) -> dict:
    cached = getattr(request, "_crm_request_context", None)
    if isinstance(cached, dict):
        return cached
    user_id = get_request_permission_user_id(request)
    context = get_user_crm_scope(
        user_id,
        system_admin_access=request_can_use_system_admin(request),
    )
    request._crm_request_context = context
    return context


def _current_user_id(request) -> str:
    context = _request_context(request)
    return str(context.get("user_id") or get_request_permission_user_id(request) or "").strip()


def _request_actor_user_id(request) -> str:
    return str(
        getattr(request, "auth_actor_user_id", "")
        or _current_user_id(request)
        or ""
    ).strip()


def _has_work_log_sales_access(context: dict) -> bool:
    return bool(
        context.get("can_access_crm")
        and str(context.get("permission") or "").strip() in WORK_LOG_SALES_PERMISSIONS
    )


def _has_work_log_read_access(context: dict) -> bool:
    return bool(
        _has_work_log_sales_access(context)
        or (context.get("can_access_crm") and context.get("has_attendance_permission"))
    )


def _owner_can_write(request, employee_user_id: str) -> bool:
    context = _request_context(request)
    return bool(
        _has_work_log_sales_access(context)
        and _current_user_id(request)
        and (
            context.get("is_admin")
            or _current_user_id(request) == str(employee_user_id or "").strip()
        )
    )


def _can_view_employee_work_logs(request, employee_user_id: str, *, allow_attendance: bool = True) -> bool:
    context = _request_context(request)
    current_user_id = _current_user_id(request)
    normalized_employee_user_id = str(employee_user_id or "").strip()
    if not current_user_id or not normalized_employee_user_id:
        return False
    if allow_attendance and context.get("can_access_crm") and context.get("has_attendance_permission"):
        return True
    if current_user_id == normalized_employee_user_id and _has_work_log_sales_access(context):
        return True
    if not _has_work_log_sales_access(context):
        return False
    if context.get("is_admin"):
        return True
    return normalized_employee_user_id in {
        str(user_id or "").strip()
        for user_id in context.get("accessible_user_ids", set())
    }


def _can_view_work_log(request, work_log: CrmWorkLog, *, allow_attendance: bool = True) -> bool:
    access_check = _has_work_log_read_access if allow_attendance else _has_work_log_sales_access
    if not access_check(_request_context(request)):
        return False
    if _can_view_employee_work_logs(request, work_log.employee_user_id, allow_attendance=allow_attendance):
        return True
    current_user_id = _current_user_id(request)
    return bool(
        current_user_id
        and work_log.submitted_at is not None
        and work_log.report_targets.filter(target_user_id=current_user_id).exists()
    )


def _parse_work_date(value: str) -> date:
    text = str(value or "").strip()
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise WorkLogPayloadError("工作日志日期格式不正确，请使用 YYYY-MM-DD") from exc
    if parsed.isoformat() != text or not (2000 <= parsed.year <= 2100):
        raise WorkLogPayloadError("工作日志日期超出有效范围")
    return parsed


def _parse_optional_date(value, label: str) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError as exc:
        raise WorkLogPayloadError(f"{label}格式不正确，请使用 YYYY-MM-DD") from exc
    if parsed.isoformat() != text or not (2000 <= parsed.year <= 2100):
        raise WorkLogPayloadError(f"{label}超出有效范围")
    return parsed


def _parse_year_month(request) -> tuple[int, int]:
    now = datetime.now(WORK_LOG_TIME_ZONE)
    try:
        year = int(request.GET.get("year") or now.year)
        month = int(request.GET.get("month") or now.month)
    except (TypeError, ValueError) as exc:
        raise WorkLogPayloadError("年月格式不正确") from exc
    if not (2000 <= year <= 2100 and 1 <= month <= 12):
        raise WorkLogPayloadError("年月超出有效范围")
    return year, month


def _bool_value(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off", ""}:
        return False
    return default


def _json_body(request) -> dict:
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WorkLogPayloadError("请求数据不是有效的 JSON") from exc
    if not isinstance(data, dict):
        raise WorkLogPayloadError("工作日志数据格式错误")
    return normalize_customer_references(data)


def _text(value, label: str, max_length: int = WORK_LOG_MAX_TEXT_LENGTH) -> str:
    normalized = str(value or "").strip()
    if len(normalized) > max_length:
        raise WorkLogPayloadError(f"{label}不能超过{max_length}个字符")
    return normalized


def _non_negative_int(value, label: str, maximum: int = 10_000_000) -> int:
    if value in (None, ""):
        return 0
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise WorkLogPayloadError(f"{label}必须是整数") from exc
    if parsed < 0 or parsed > maximum:
        raise WorkLogPayloadError(f"{label}超出有效范围")
    return parsed


def _json_list(value, label: str, maximum_items: int = 500) -> list:
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise WorkLogPayloadError(f"{label}必须是数组")
    if len(value) > maximum_items:
        raise WorkLogPayloadError(f"{label}最多允许{maximum_items}项")
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise WorkLogPayloadError(f"{label}包含无法保存的数据") from exc
    if len(encoded.encode("utf-8")) > WORK_LOG_MAX_JSON_BYTES:
        raise WorkLogPayloadError(f"{label}内容过大")
    return value


def _json_object(value, label: str, maximum_items: int = 500) -> dict:
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        raise WorkLogPayloadError(f"{label}必须是对象")
    if len(value) > maximum_items:
        raise WorkLogPayloadError(f"{label}字段过多")
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError) as exc:
        raise WorkLogPayloadError(f"{label}包含无法保存的数据") from exc
    if len(encoded.encode("utf-8")) > WORK_LOG_MAX_JSON_BYTES:
        raise WorkLogPayloadError(f"{label}内容过大")
    return value


def _normalized_detail_id(value) -> str:
    normalized = str(value or "").strip()
    return normalized if WORK_LOG_DETAIL_ID_RE.fullmatch(normalized) else ""


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def _work_log_id(employee_user_id: str, work_date: date) -> str:
    digest = uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"crm-work-log:{employee_user_id}:{work_date.isoformat()}",
    ).hex
    return f"worklog-{digest}"


def _iso_datetime(value) -> str:
    if not value:
        return ""
    if timezone.is_naive(value):
        value = timezone.make_aware(value, WORK_LOG_TIME_ZONE)
    return value.astimezone(WORK_LOG_TIME_ZONE).isoformat()


def _visit_date_in_shanghai(value: str) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    parsed = parse_datetime(text)
    if parsed is None:
        parsed = parse_datetime(text.replace(" ", "T", 1))
    if parsed is not None:
        if timezone.is_naive(parsed):
            parsed = parsed.replace(tzinfo=WORK_LOG_TIME_ZONE)
        return parsed.astimezone(WORK_LOG_TIME_ZONE).date()
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _stable_json(value) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return str(value or "").strip()


def _visit_duplicate_key(item: CrmVisit) -> tuple[str, ...]:
    scalar_values = tuple(str(value or "").strip() for value in (
        item.customer_id,
        item.customer_name,
        item.start_time,
        item.end_time,
        item.address,
        item.province,
        item.city,
        item.purpose,
        item.summary,
        item.result,
        item.remark,
    ))
    return (*scalar_values, _stable_json(item.contacts), _stable_json(item.photos), _stable_json(item.location),
            _stable_json(visit_participants(item)))


def _contact_names(value) -> str:
    if not isinstance(value, list):
        return ""
    names = []
    for row in value:
        if isinstance(row, dict):
            name = str(row.get("name") or row.get("contactName") or "").strip()
        else:
            name = str(row or "").strip()
        if name and name not in names:
            names.append(name)
    return "、".join(names)


def _contact_details(value) -> str:
    if not isinstance(value, list):
        return ""
    details = []
    for row in value:
        if isinstance(row, dict):
            normalized = "｜".join(
                str(row.get(key) or "").strip()
                for key in ("name", "position", "phone")
                if str(row.get(key) or "").strip()
            )
        else:
            normalized = str(row or "").strip()
        if normalized and normalized not in details:
            details.append(normalized)
    return "；".join(details)


def _initial_visit_items(employee_user_id: str, work_date: date, request=None) -> list[dict]:
    """Return source check-ins for a work-log day.

    ``request`` is optional so validation, history and background callers keep
    their existing payload.  The desktop detail path passes it through to
    reuse the visit API's signed photo URLs; ``photos`` remains additive for
    older clients.
    """
    normalize_photo_urls = None
    if request is not None:
        # Lazy import avoids loading the large views module for non-HTTP
        # callers and reuses its permission-aware photo URL signer.
        from .views import _normalize_visit_photo_urls

        normalize_photo_urls = _normalize_visit_photo_urls
    prefixes = {
        work_date.isoformat(),
        (work_date - timedelta(days=1)).isoformat(),
        (work_date + timedelta(days=1)).isoformat(),
    }
    prefix_query = Q(pk__in=[])
    for prefix in prefixes:
        prefix_query |= Q(start_time__startswith=prefix)
    visits = list(
        CrmVisit.objects.select_related("customer")
        .filter(
            prefix_query,
            participant_query(CrmVisit.objects.all(), {employee_user_id}),
            deleted_at__isnull=True,
        )
        .order_by("start_time", "created_at", "visit_id")
    )
    visits = [item for item in visits if _visit_date_in_shanghai(item.start_time) == work_date]
    customer_ids = {str(item.customer_id or "").strip() for item in visits if item.customer_id}
    history_counts = {}
    if customer_ids:
        history_rows = CrmVisit.objects.filter(
            participant_query(CrmVisit.objects.all(), {employee_user_id}),
            customer_id__in=customer_ids,
            deleted_at__isnull=True,
            # Stored visit timestamps are text and may include an offset. Keep
            # the adjacent UTC day in the candidate set, then compare the
            # normalized Beijing date below.
            start_time__lt=(work_date + timedelta(days=2)).isoformat(),
        ).values("customer_id", "start_time")
        counted_history = set()
        for row in history_rows:
            visit_date = _visit_date_in_shanghai(row["start_time"])
            if visit_date is None or visit_date >= work_date:
                continue
            customer_id = str(row["customer_id"] or "").strip()
            identity = (customer_id, visit_date)
            if customer_id and identity not in counted_history:
                counted_history.add(identity)
                history_counts[customer_id] = history_counts.get(customer_id, 0) + 1
    result = []
    seen = set()
    for item in visits:
        duplicate_key = _visit_duplicate_key(item)
        if duplicate_key in seen:
            continue
        seen.add(duplicate_key)
        customer_id = str(item.customer_id or "").strip()
        raw_photos = item.photos if isinstance(item.photos, list) else []
        photos = (
            normalize_photo_urls(raw_photos, request, visit_id=item.pk)
            if normalize_photo_urls is not None
            else raw_photos
        )
        result.append({
            "id": "",
            "sourceVisitId": str(item.visit_id),
            "sourceStartTime": str(item.start_time or ""),
            "sourceEndTime": str(item.end_time or ""),
            "sourceProvince": str(item.province or ""),
            "sourceCity": str(item.city or ""),
            "sourceLocation": item.location or {},
            "photos": photos,
            "sourceParticipants": visit_participants(item),
            "customerId": customer_id,
            "customerName": str(getattr(item.customer, "name", "") or item.customer_name or ""),
            "isNewCustomer": False,
            "newCustomerDueDate": "",
            "historicalVisitCount": history_counts.get(customer_id, 0),
            "objectType": "",
            "place": str(item.address or ""),
            "purpose": str(item.purpose or ""),
            "result": str(item.result or ""),
            "objectRecord": _contact_details(item.contacts),
            "discoveries": str(item.summary or ""),
            "problems": "",
            "nextActions": str(item.remark or ""),
            "people": _contact_names(item.contacts),
            "dealerOrg": {},
            "projects": "",
            "currentYearProjects": [],
            "historicalRelatedProjects": [],
            "dealerUsers": "",
            "dealerUserRelations": [],
            "products": "",
            "salesRating": "",
            "cooperationProducts": [],
            "nextReviewDate": "",
            "ratingReason": "",
            "ratingScores": {},
            "customDimensions": [],
            "sortOrder": len(result),
        })
    return result


def _empty_field_history() -> dict[str, list[dict]]:
    return {field: [] for field in WORK_LOG_HISTORY_FIELDS}


def _history_value_has_content(value) -> bool:
    if isinstance(value, dict):
        return any(_history_value_has_content(item) for item in value.values())
    if isinstance(value, list):
        return any(_history_value_has_content(item) for item in value)
    return bool(str(value or "").strip())


def _work_log_source_customer_ids(employee_user_id: str, work_date: date | None) -> set[str]:
    if work_date is None:
        return set()
    prefixes = {
        work_date.isoformat(),
        (work_date - timedelta(days=1)).isoformat(),
        (work_date + timedelta(days=1)).isoformat(),
    }
    prefix_query = Q(pk__in=[])
    for prefix in prefixes:
        prefix_query |= Q(start_time__startswith=prefix)
    return {
        str(item.customer_id)
        for item in CrmVisit.objects.filter(
            prefix_query,
            participant_query(CrmVisit.objects.all(), {employee_user_id}),
            deleted_at__isnull=True,
        ).only("customer_id", "start_time")
        if item.customer_id and _visit_date_in_shanghai(item.start_time) == work_date
    }


def _json_customer_participant_query(queryset, user_ids: set[str]) -> Q:
    if not user_ids:
        return Q(pk__in=[])
    if connection.features.supports_json_field_contains:
        query = Q(pk__in=[])
        for user_id in user_ids:
            query |= Q(participant_user_ids__contains=[user_id])
        return query
    matching_ids = [
        customer_id
        for customer_id, participant_user_ids in queryset.order_by().values_list(
            "customer_id",
            "participant_user_ids",
        ).iterator(chunk_size=1_000)
        if isinstance(participant_user_ids, list)
        and any(str(item or "").strip() in user_ids for item in participant_user_ids)
    ]
    return Q(customer_id__in=matching_ids)


def _work_log_customer_queryset(request, source_customer_ids: set[str] | None = None):
    queryset = CrmCustomer.objects.filter(deleted_at__isnull=True)
    context = _request_context(request)
    if context.get("is_admin"):
        return queryset
    user_ids = {
        str(user_id or "").strip()
        for user_id in context.get("accessible_user_ids", set())
        if str(user_id or "").strip()
    }
    current_user_id = _current_user_id(request)
    if current_user_id:
        user_ids.add(current_user_id)
    source_customer_ids = {
        str(customer_id or "").strip()
        for customer_id in (source_customer_ids or set())
        if str(customer_id or "").strip()
    }
    visible_query = Q(customer_id__in=source_customer_ids)
    if user_ids:
        visible_query |= Q(owner_user_id__in=user_ids)
        visible_query |= _json_customer_participant_query(queryset, user_ids)
        from .sales_territories import territory_query
        visible_query |= Q(owner_user_id="") & territory_query(user_ids)
    return queryset.filter(visible_query).distinct()


def _serialize_work_log_customer(item: CrmCustomer, source_customer_ids: set[str]) -> dict:
    customer_id = str(item.customer_id)
    return {
        "id": customer_id,
        "customerId": customer_id,
        "name": item.name,
        "label": item.name,
        "owner": item.owner,
        "ownerUserId": item.owner_user_id,
        "province": item.province,
        "city": item.city,
        "categoryLevel1": item.category_level1,
        "categoryLevel2": item.category_level2,
        "sourceVisitRelated": customer_id in source_customer_ids,
    }


def _work_log_customer_options(
    request,
    employee_user_id: str,
    work_date: date | None,
    *,
    keyword: str = "",
    limit: int = WORK_LOG_CUSTOMER_INITIAL_LIMIT,
) -> tuple[list[dict], bool]:
    source_customer_ids = _work_log_source_customer_ids(employee_user_id, work_date)
    # Log references expose directory metadata only; profile permissions stay independent.
    referenced_ids = source_customer_ids | set(CrmWorkLogVisitDetail.objects.filter(
        work_log__employee_user_id=employee_user_id, work_log__work_date=work_date,
    ).exclude(customer_id=None).values_list("customer_id", flat=True)) if work_date else source_customer_ids
    queryset = _work_log_customer_queryset(request, referenced_ids)
    keyword = str(keyword or "").strip()
    if keyword:
        queryset = queryset.filter(
            Q(name__icontains=keyword)
        )
    fields = (
        "customer_id", "name", "owner", "owner_user_id",
        "province", "city", "category_level1", "category_level2",
    )
    source_rows = list(
        queryset.filter(customer_id__in=referenced_ids)
        .only(*fields)
        .order_by("name", "customer_id")
    )
    remaining_limit = max(0, limit + 1 - len(source_rows))
    other_rows = list(
        queryset.exclude(customer_id__in=referenced_ids)
        .only(*fields)
        .order_by("name", "customer_id")[:remaining_limit]
    )
    rows = [*source_rows, *other_rows]
    has_more = len(rows) > limit
    from .views import _filter_customer_management_queryset_for_crm
    visible_ids = set(_filter_customer_management_queryset_for_crm(
        request, CrmCustomer.objects.filter(pk__in=[row.pk for row in rows[:limit]]),
    ).values_list("pk", flat=True))
    return [
        {**_serialize_work_log_customer(item, source_customer_ids),
         "canViewCustomer": item.pk in visible_ids,
         "isOwnCustomer": item.owner_user_id == _current_user_id(request),
         "isPublic": not bool(item.owner_user_id)}
        for item in rows[:limit]
    ], has_more


def _history_customer_matches(
    current_customer_id: str,
    current_customer_name: str,
    historical_customer_id: str,
    historical_customer_name: str,
) -> bool:
    current_customer_id = str(current_customer_id or "").strip()
    current_customer_name = str(current_customer_name or "").strip()
    historical_customer_id = str(historical_customer_id or "").strip()
    historical_customer_name = str(historical_customer_name or "").strip()
    if current_customer_id:
        if historical_customer_id:
            return historical_customer_id == current_customer_id
        return bool(current_customer_name and historical_customer_name == current_customer_name)
    return bool(current_customer_name and historical_customer_name == current_customer_name)


def _work_log_field_history(request, employee_user_id: str, work_date: date, items: list[dict]) -> None:
    for item in items:
        item["fieldHistory"] = _empty_field_history()
        item["visitHistory"] = []
    if not items:
        return
    customer_ids = {
        str(item.get("customerId") or "").strip()
        for item in items
        if str(item.get("customerId") or "").strip()
    }
    from ..models import CrmWorkLogCompanyRating
    from .views import _filter_customer_management_queryset_for_crm
    visible_customer_ids = set(_filter_customer_management_queryset_for_crm(
        request, CrmCustomer.objects.filter(pk__in=customer_ids, deleted_at__isnull=True),
    ).values_list("pk", flat=True))
    ratings = {str(row.customer_id): row.profile.get("level", 0) for row in CrmWorkLogCompanyRating.objects.filter(customer_id__in=visible_customer_ids)}
    for item in items:
        item["companyRatingLevel"] = ratings.get(str(item.get("customerId") or ""), 0)
        item["canViewCustomer"] = str(item.get("customerId") or "") in visible_customer_ids
    customer_names = {
        str(item.get("customerName") or "").strip()
        for item in items
        if str(item.get("customerName") or "").strip()
    }
    if not customer_ids and not customer_names:
        return
    match_query = Q(pk__in=[])
    if customer_ids:
        match_query |= Q(customer_id__in=customer_ids)
    if customer_names:
        match_query |= Q(customer_name__in=customer_names)
    context = _request_context(request)
    visible_user_ids = {
        str(user_id or "").strip()
        for user_id in context.get("accessible_user_ids", set())
        if str(user_id or "").strip()
    }
    current_user_id = _current_user_id(request)
    if current_user_id:
        visible_user_ids.add(current_user_id)
    if employee_user_id:
        visible_user_ids.add(str(employee_user_id))

    detail_queryset = (
        CrmWorkLogVisitDetail.objects.select_related("work_log")
        .filter(match_query, work_log__work_date__lt=work_date)
    )
    visit_queryset = CrmVisit.objects.filter(
        match_query,
        deleted_at__isnull=True,
        start_time__lt=work_date.isoformat(),
    )
    if not context.get("is_admin"):
        detail_queryset = detail_queryset.filter(work_log__employee_user_id__in=visible_user_ids)
    from .views import _filter_visit_queryset_for_crm
    visit_queryset = _filter_visit_queryset_for_crm(request, visit_queryset)

    sources = []
    history_model_fields = {
        "people": "people",
        "objectRecord": "object_record",
        "discoveries": "discoveries",
        "problems": "problems",
        "nextActions": "next_actions",
        "dealerOrg": "dealer_org",
        "currentYearProjects": "current_year_projects",
        "historicalRelatedProjects": "historical_related_projects",
        "dealerUserRelations": "dealer_user_relations",
        "cooperationProducts": "cooperation_products",
    }
    for row in detail_queryset.order_by("-work_log__work_date", "-updated_at")[:WORK_LOG_HISTORY_SOURCE_LIMIT]:
        sources.append({
            "sortDate": row.work_log.work_date.isoformat(),
            "sortTime": _iso_datetime(row.updated_at),
            "customerId": str(row.customer_id or ""),
            "customerName": row.customer_name,
            "sourceType": "workLog",
            "sourceLabel": "线上交流" if row.activity_type == "online" else "工作日志",
            "activityType": row.activity_type,
            "sourceId": str(row.detail_id),
            "date": row.work_log.work_date.isoformat(),
            "employeeUserId": row.work_log.employee_user_id,
            "employeeName": row.work_log.employee_name,
            "values": {
                "purpose": row.purpose,
                "result": row.result,
                "otherContent": (row.entry_details or {}).get("otherContent", ""),
                **{field: getattr(row, model_field)
                   for field, model_field in history_model_fields.items()},
                "people": "\n".join("｜".join(str(person.get(key) or "") for key in ("name", "department", "position", "phone", "tag", "note")) for person in (row.entry_details or {}).get("contacts", [])) or row.people,
            },
        })
    for row in visit_queryset.order_by("-start_time", "-updated_at")[:WORK_LOG_HISTORY_SOURCE_LIMIT]:
        source_date = _visit_date_in_shanghai(row.start_time)
        if source_date is None or source_date >= work_date:
            continue
        sources.append({
            "sortDate": source_date.isoformat(),
            "sortTime": _iso_datetime(row.updated_at),
            "customerId": str(row.customer_id or ""),
            "customerName": row.customer_name,
            "sourceType": "visit",
            "sourceLabel": "拜访记录",
            "sourceId": str(row.visit_id),
            "date": source_date.isoformat(),
            "employeeUserId": row.visitor_user_id,
            "employeeName": row.visitor,
            "values": {
                "purpose": row.purpose,
                "result": row.result,
                "people": _contact_details(row.contacts),
                "otherContent": "",
                "objectRecord": _contact_details(row.contacts),
                "discoveries": row.summary,
                "problems": "",
                "nextActions": row.remark,
                "dealerOrg": {},
                "currentYearProjects": [],
                "historicalRelatedProjects": [],
                "dealerUserRelations": [],
                "cooperationProducts": [],
            },
        })
    sources.sort(
        key=lambda source: (source["sortDate"], source["sortTime"], source["sourceType"], source["sourceId"]),
        reverse=True,
    )
    for item in items:
        history = item["fieldHistory"]
        seen_by_field = {field: set() for field in WORK_LOG_HISTORY_FIELDS}
        for source in sources:
            if not _history_customer_matches(
                item.get("customerId"),
                item.get("customerName"),
                source["customerId"],
                source["customerName"],
            ):
                continue
            if source.get("activityType") != "online" and len(item["visitHistory"]) < 100:
                labels = {"purpose": "拜访目的", "result": "实际结果", "people": "见到的人",
                          "discoveries": "得到的收获", "otherContent": "其他内容",
                          "objectRecord": "关系补充", "nextActions": "下一步动作"}
                item["visitHistory"].append({key: source[key] for key in
                    ("sourceType", "sourceLabel", "sourceId", "date", "employeeUserId", "employeeName")}
                    | {"lines": [{"label": label, "value": source["values"][key]}
                        for key, label in labels.items() if source["values"].get(key)]})
            for field in WORK_LOG_HISTORY_FIELDS:
                value = source["values"].get(field)
                source_key = (source["sourceType"], source["sourceId"])
                if (
                    len(history[field]) >= WORK_LOG_HISTORY_PER_FIELD_LIMIT
                    or source_key in seen_by_field[field]
                    or not _history_value_has_content(value)
                ):
                    continue
                history[field].append({
                    "sourceType": source["sourceType"],
                    "sourceLabel": source["sourceLabel"],
                    "sourceId": source["sourceId"],
                    "date": source["date"],
                    "employeeUserId": source["employeeUserId"],
                    "employeeName": source["employeeName"],
                    "value": value,
                })
                seen_by_field[field].add(source_key)


def _normalize_visit_item(raw, index: int) -> dict:
    if not isinstance(raw, dict):
        raise WorkLogPayloadError(f"第{index + 1}条拜访明细格式错误")
    source_visit_id = _text(raw.get("sourceVisitId"), "来源拜访ID", 64)
    customer_id = _text(raw.get("customerId"), "客户ID", 64)
    try:
        entry_details = normalize_entry_details(raw["entryDetails"]) if "entryDetails" in raw else None
    except ValueError as exc:
        raise WorkLogPayloadError(str(exc)) from exc
    return {
        "requested_detail_id": _normalized_detail_id(raw.get("id") or raw.get("detailId")),
        "source_visit_id": source_visit_id,
        "customer_id": customer_id,
        "customer_name": _text(raw.get("customerName"), "拜访对象", 255),
        "original_customer_name": _text(raw.get("originalCustomerName"), "客户名称", 255)
        if "originalCustomerName" in raw else None,
        "source_start_time": _text(raw.get("sourceStartTime"), "来源拜访开始时间", 32),
        "source_end_time": _text(raw.get("sourceEndTime"), "来源拜访结束时间", 32),
        "is_new_customer": _bool_value(raw.get("isNewCustomer")),
        "new_customer_due_date": _parse_optional_date(raw.get("newCustomerDueDate"), "新客户补全日期"),
        "historical_visit_count": _non_negative_int(raw.get("historicalVisitCount"), "历史拜访次数"),
        "object_type": _text(raw.get("objectType"), "对象类型", 64),
        "place": _text(raw.get("place"), "拜访地点"),
        "purpose": _text(raw.get("purpose"), "拜访目的", 128),
        "result": _text(raw.get("result"), "拜访结果"),
        "object_record": _text(raw.get("objectRecord"), "对象记录"),
        "discoveries": _text(raw.get("discoveries"), "发现"),
        "problems": _text(raw.get("problems"), "问题"),
        "next_actions": _text(raw.get("nextActions"), "下一步行动"),
        "people": _text(raw.get("people"), "人员信息"),
        "entry_details": entry_details,
        "dealer_org": _json_object(raw.get("dealerOrg"), "经销商组织架构"),
        "projects": _text(raw.get("projects"), "项目信息"),
        "current_year_projects": _json_list(raw.get("currentYearProjects"), "今年项目信息", 200),
        "historical_related_projects": _json_list(raw.get("historicalRelatedProjects"), "历年关联项目", 200),
        "dealer_users": _text(raw.get("dealerUsers"), "经销商用户"),
        "dealer_user_relations": _json_list(raw.get("dealerUserRelations"), "经销商用户关系", 500),
        "products": _text(raw.get("products"), "产品与竞品"),
        "sales_rating": _text(raw.get("salesRating"), "销售评级", 64),
        "cooperation_products": _json_list(raw.get("cooperationProducts"), "合作产品", 500),
        "next_review_date": _parse_optional_date(raw.get("nextReviewDate"), "下次复盘日期"),
        "rating_reason": _text(raw.get("ratingReason"), "评级理由"),
        "rating_scores": _json_object(raw.get("ratingScores"), "评级明细", 100),
        "custom_dimensions": _json_list(raw.get("customDimensions"), "自定义调查维度", 100),
        "sort_order": index,
    }


def _normalize_report_targets(value) -> list[dict]:
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        raise WorkLogPayloadError("上报对象必须是数组")
    if len(value) > WORK_LOG_MAX_REPORT_TARGETS:
        raise WorkLogPayloadError(f"上报对象最多允许{WORK_LOG_MAX_REPORT_TARGETS}人")
    result = []
    seen = set()
    for index, raw in enumerate(value):
        if isinstance(raw, str):
            user_id = _text(raw, f"第{index + 1}个上报对象", 64)
            owner_opinion = ""
        elif isinstance(raw, dict):
            user_id = _text(
                raw.get("userId") or raw.get("id") or raw.get("targetUserId"),
                f"第{index + 1}个上报对象",
                64,
            )
            owner_opinion = _text(raw.get("ownerOpinion") or raw.get("myOpinion"), "我的意见", 20_000)
        else:
            raise WorkLogPayloadError(f"第{index + 1}个上报对象格式错误")
        if not user_id:
            raise WorkLogPayloadError(f"第{index + 1}个上报对象缺少人员ID")
        if user_id in seen:
            raise WorkLogPayloadError("上报对象不能重复")
        seen.add(user_id)
        result.append({"target_user_id": user_id, "owner_opinion": owner_opinion})
    return result


def _canonical_visit_items(items: list[dict]) -> list[dict]:
    visit_items = []
    for item in items:
        canonical = {
            key: (value.isoformat() if isinstance(value, date) else ({} if key == "entry_details" and value is None else value))
            for key, value in item.items()
            if key not in {"requested_detail_id", "original_customer_name"}
        }
        entry = canonical.get("entry_details")
        if entry:
            canonical["entry_details"] = {**entry, **{field: [
                {key: value for key, value in person.items() if key not in {"original", "customerContactId", "collectedAt", "incompleteDueDate"}}
                for person in entry[field]
            ] for field in ("contacts", "contactUpdates") if field in entry}}
        visit_items.append(canonical)
    return visit_items


def _canonical_payload(payload: dict) -> dict:
    return {
        "city": payload["city"],
        "companions": payload["companions"],
        "other_text": payload["other_text"],
        "attendance_explanation": payload.get("attendance_explanation") or "",
        "visit_items": _canonical_visit_items(payload["visit_items"]),
        "online_items": payload.get("online_items") or [],
        "customer_items": _canonical_visit_items(payload.get("customer_visit_items", [])),
        "report_targets": payload["report_targets"],
    }


def _payload_hash(payload: dict) -> str:
    encoded = json.dumps(
        _canonical_payload(payload),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _normalize_work_log_payload(data: dict, employee_user_id: str, work_date: date) -> dict:
    body_employee_user_id = str(data.get("employeeUserId") or "").strip()
    if body_employee_user_id and body_employee_user_id != employee_user_id:
        raise WorkLogPayloadError("请求中的人员与工作日志路径不一致")
    body_date = str(data.get("workDate") or data.get("date") or "").strip()
    if body_date and _parse_work_date(body_date) != work_date:
        raise WorkLogPayloadError("请求中的日期与工作日志路径不一致")
    other_things = data.get("otherThings") if isinstance(data.get("otherThings"), dict) else {}
    raw_visit_items = data.get("visitItems", [])
    if not isinstance(raw_visit_items, list):
        raise WorkLogPayloadError("拜访明细必须是数组")
    if len(raw_visit_items) > WORK_LOG_MAX_VISIT_ITEMS:
        raise WorkLogPayloadError(f"一天最多允许{WORK_LOG_MAX_VISIT_ITEMS}条拜访明细")
    if any(isinstance(row, dict) and row.get("activityType", "offline") != "offline" for row in raw_visit_items):
        raise WorkLogPayloadError("线上交流不能作为线下拜访保存")
    visit_items = [_normalize_visit_item(raw, index) for index, raw in enumerate(raw_visit_items)]
    source_visit_ids = [item["source_visit_id"] for item in visit_items if item["source_visit_id"]]
    if len(source_visit_ids) != len(set(source_visit_ids)):
        raise WorkLogPayloadError("同一条拜访记录不能重复加入工作日志")
    raw_report_targets = data.get("reportTargets")
    if raw_report_targets is None:
        raw_report_targets = other_things.get("reportTargetUsers", [])
    payload = {
        "city": _text(data.get("city"), "出差城市/区域", 255),
        "companions": _text(data.get("companions"), "同行人员"),
        "other_text": _text(
            data.get("otherText") if "otherText" in data else other_things.get("text"),
            "其他事项",
        ),
        "visit_items": visit_items,
        "online_items": normalize_entries(data["onlineItems"]) if "onlineItems" in data else None,
        "attendance_explanation": _text(data["attendanceExplanation"], "考勤与特殊情况说明")
            if "attendanceExplanation" in data else None,
        "report_targets": _normalize_report_targets(raw_report_targets),
    }
    payload["content_hash"] = _payload_hash(payload)
    return payload


def _meaningful_values(value) -> list[str]:
    if isinstance(value, dict):
        result = []
        for item in value.values():
            result.extend(_meaningful_values(item))
        return result
    if isinstance(value, list):
        result = []
        for item in value:
            result.extend(_meaningful_values(item))
        return result
    if isinstance(value, bool):
        return ["true"] if value else []
    normalized = str(value or "").strip()
    return [normalized] if normalized else []


def _visit_item_meaningful_values(item: dict) -> list[str]:
    values = []
    entry = item.get("entry_details") or {}
    values.extend(_meaningful_values({key: entry.get(key) for key in ("city", "companions", "otherContent")}))
    for key in ("contacts", "gains"):
        for row in entry.get(key, []):
            values.extend(_meaningful_values({field: value for field, value in row.items()
                if field not in {"id", "customerContactId", "collectedAt", "incompleteDueDate", "original"}}))
    for key in (
        "customer_name", "object_type", "place", "purpose", "result",
        "object_record", "discoveries", "problems", "next_actions", "people",
        "projects", "dealer_users", "products", "sales_rating", "rating_reason",
    ):
        values.extend(_meaningful_values(item.get(key)))
    for key in ("current_year_projects", "historical_related_projects"):
        rows = item.get(key)
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                values.extend(_meaningful_values(row))
                continue
            values.extend(_meaningful_values({
                field: field_value
                for field, field_value in row.items()
                if field not in {"id", "year"}
            }))
    relations = item.get("dealer_user_relations")
    for relation in relations if isinstance(relations, list) else []:
        if not isinstance(relation, dict):
            values.extend(_meaningful_values(relation))
            continue
        values.extend(_meaningful_values({
            field: field_value
            for field, field_value in relation.items()
            if field != "id"
        }))
    dealer_org = item.get("dealer_org")
    if isinstance(dealer_org, dict):
        values.extend(_meaningful_values(dealer_org.get("manager")))
        values.extend(_meaningful_values(dealer_org.get("legacyNote")))
        departments = dealer_org.get("departments")
        for department in departments if isinstance(departments, list) else []:
            if not isinstance(department, dict):
                continue
            values.extend(_meaningful_values(department.get("leader")))
            values.extend(_meaningful_values(department.get("employees")))
    for key in ("rating_scores", "custom_dimensions"):
        values.extend(_meaningful_values(item.get(key)))
    cooperation_products = item.get("cooperation_products")
    for product in cooperation_products if isinstance(cooperation_products, list) else []:
        if not isinstance(product, dict):
            continue
        status = str(product.get("status") or "").strip()
        competitor = str(product.get("localCompetitor") or product.get("competitor") or "").strip()
        reason = str(product.get("reason") or "").strip()
        if status in {"", "unknown"} and not competitor and not reason:
            continue
        values.extend(_meaningful_values({
            "name": product.get("name"),
            "status": status,
            "competitor": competitor,
            "reason": reason,
        }))
    return values


def _calculate_completeness(payload: dict) -> tuple[str, int]:
    visit_items = payload.get("customer_visit_items", payload["visit_items"])
    values = _meaningful_values(payload["city"]) + _meaningful_values(payload["companions"])
    values += _meaningful_values(payload["other_text"])
    values += _meaningful_values(payload["report_targets"])
    for item in visit_items:
        values += _visit_item_meaningful_values(item)
    per_visit = 24 if any(item.get("entry_details") for item in visit_items) else 19
    total = 2 + max(1, len(visit_items)) * per_visit
    percent = min(100, round((min(len(values), total) / total) * 100))
    rating = "A" if percent >= 78 else "B" if percent >= 55 else "C" if percent >= 32 else "D"
    return rating, percent


def _deduplicate_exact_source_visits(
    employee_user_id: str,
    work_date: date,
    visit_items: list[dict],
    source_visits: dict[str, CrmVisit] | None = None,
) -> list[dict]:
    source_visits = source_visits or _validate_source_visits(employee_user_id, work_date, visit_items)
    seen_source_keys = set()
    result = []
    for item in visit_items:
        source_visit = source_visits.get(item["source_visit_id"])
        if source_visit is not None:
            duplicate_key = _visit_duplicate_key(source_visit)
            if duplicate_key in seen_source_keys:
                continue
            seen_source_keys.add(duplicate_key)
        result.append(item)
    for index, item in enumerate(result):
        item["sort_order"] = index
    return result


def _hydrate_source_visit_items(visit_items: list[dict], source_visits: dict[str, CrmVisit]) -> None:
    for item in visit_items:
        source_visit = source_visits.get(item["source_visit_id"])
        if source_visit is None:
            continue
        source_customer = source_visit.customer
        item["customer_name"] = (
            item["customer_name"]
            or str(source_visit.customer_name or "")
            or str(getattr(source_customer, "name", "") or "")
        )
        item["source_start_time"] = item["source_start_time"] or str(source_visit.start_time or "")
        item["source_end_time"] = item["source_end_time"] or str(source_visit.end_time or "")
        item["place"] = item["place"] or str(source_visit.address or "")
        item["purpose"] = item["purpose"] or str(source_visit.purpose or "")
        item["result"] = item["result"] or str(source_visit.result or "")
        item["object_record"] = item["object_record"] or _contact_details(source_visit.contacts)
        item["discoveries"] = item["discoveries"] or str(source_visit.summary or "")
        item["next_actions"] = item["next_actions"] or str(source_visit.remark or "")
        item["people"] = item["people"] or _contact_names(source_visit.contacts)


def _validate_source_visits(employee_user_id: str, work_date: date, visit_items: list[dict]) -> dict[str, CrmVisit]:
    source_ids = {item["source_visit_id"] for item in visit_items if item["source_visit_id"]}
    if not source_ids:
        return {}
    source_visits = {
        str(item.visit_id): item
        for item in CrmVisit.objects.select_related("customer").filter(
            participant_query(CrmVisit.objects.all(), {employee_user_id}),
            visit_id__in=source_ids,
            deleted_at__isnull=True,
        )
    }
    if set(source_visits) != source_ids:
        raise WorkLogPayloadError("存在无效或无权引用的拜访记录")
    if any(_visit_date_in_shanghai(item.start_time) != work_date for item in source_visits.values()):
        raise WorkLogPayloadError("来源拜访记录不属于当前工作日志日期")
    return source_visits


def _validate_customers(
    request,
    employee_user_id: str,
    work_date: date,
    visit_items: list[dict],
) -> dict[str, CrmCustomer]:
    customer_ids = {item["customer_id"] for item in visit_items if item["customer_id"]}
    if not customer_ids:
        return {}
    from .visit_customers import activity_customers
    customers = {
        str(item.customer_id): item
        for item in activity_customers(request).filter(
            customer_id__in=customer_ids,
        )
    }
    if set(customers) != customer_ids:
        raise WorkLogPayloadError("存在无效或无权引用的客户记录")
    return customers


def _department_descendant_ids(root_ids: set[int]) -> set[int]:
    if not root_ids:
        return set()
    children_by_parent: dict[int | None, list[int]] = {}
    for department_id, parent_id in Department.objects.values_list("dept_id", "parent_dept_id"):
        normalized_parent = int(parent_id) if parent_id is not None else None
        children_by_parent.setdefault(normalized_parent, []).append(int(department_id))
    result = set()
    pending = list(root_ids)
    while pending:
        department_id = int(pending.pop())
        if department_id in result:
            continue
        result.add(department_id)
        pending.extend(children_by_parent.get(department_id, []))
    return result


def _work_log_candidate_user_ids() -> set[str]:
    custom_scope = build_crm_sales_org_scope()
    custom_user_ids = {
        str(user_id or "").strip()
        for user_id in custom_scope.get("user_ids", set())
        if str(user_id or "").strip()
    }
    for relation_key in (
        "supervised_user_ids_by_user",
        "leader_user_ids_by_user",
        "deputy_user_ids_by_user",
        "mentor_user_ids_by_user",
        "business_owner_user_ids_by_user",
    ):
        relation_map = custom_scope.get(relation_key, {})
        if not isinstance(relation_map, dict):
            continue
        custom_user_ids.update(
            str(user_id or "").strip()
            for user_id in relation_map
            if str(user_id or "").strip()
        )
        for related_user_ids in relation_map.values():
            custom_user_ids.update(
                str(user_id or "").strip()
                for user_id in related_user_ids or []
                if str(user_id or "").strip()
            )

    permission_user_ids = {
        CrmPermissionRule.PERMISSION_ADMIN: set(),
        CrmPermissionRule.PERMISSION_USER: set(),
    }
    excluded_user_ids = {
        CrmPermissionRule.PERMISSION_ADMIN: set(),
        CrmPermissionRule.PERMISSION_USER: set(),
    }
    department_rules: list[tuple[str, set[int]]] = []
    rules = CrmPermissionRule.objects.filter(
        permission__in=(CrmPermissionRule.PERMISSION_ADMIN, CrmPermissionRule.PERMISSION_USER),
    ).only("permission", "scope_type", "target_id")
    for rule in rules:
        target_id = str(rule.target_id or "").strip()
        if not target_id:
            continue
        if rule.scope_type == CrmPermissionRule.SCOPE_EXCLUDED_EMPLOYEE:
            excluded_user_ids[rule.permission].add(target_id)
        elif rule.scope_type == CrmPermissionRule.SCOPE_EMPLOYEE:
            permission_user_ids[rule.permission].add(target_id)
        elif rule.scope_type in {
            CrmPermissionRule.SCOPE_DEPARTMENT,
            CrmPermissionRule.SCOPE_DEPARTMENT_WITH_SUB,
        }:
            try:
                department_ids = {int(target_id)}
            except (TypeError, ValueError):
                continue
            if rule.scope_type == CrmPermissionRule.SCOPE_DEPARTMENT_WITH_SUB:
                department_ids = _department_descendant_ids(department_ids)
            department_rules.append((rule.permission, department_ids))
    for permission, department_ids in department_rules:
        permission_user_ids[permission].update(
            str(user_id or "").strip()
            for user_id in DepartmentEmployee.objects.filter(
                department_id__in=department_ids,
                employee__status=Employee.STATUS_ACTIVE,
                employee__account_status=Employee.ACCOUNT_ENABLED,
            ).values_list("employee_id", flat=True)
            if str(user_id or "").strip()
        )
    for permission in permission_user_ids:
        permission_user_ids[permission] -= excluded_user_ids[permission]
    candidate_user_ids = (
        custom_user_ids
        | permission_user_ids[CrmPermissionRule.PERMISSION_ADMIN]
        | permission_user_ids[CrmPermissionRule.PERMISSION_USER]
    )
    return {
        str(user_id or "").strip()
        for user_id in Employee.objects.filter(
            user_id__in=candidate_user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("user_id", flat=True)
        if str(user_id or "").strip()
    }


def _validate_report_target_employees(report_targets: list[dict]) -> dict[str, Employee]:
    target_ids = {item["target_user_id"] for item in report_targets}
    if not target_ids:
        return {}
    invalid_target_ids = target_ids - _work_log_candidate_user_ids()
    if invalid_target_ids:
        raise WorkLogPayloadError("上报对象不在可用的CRM人员范围内")
    employees = {
        str(item.user_id): item
        for item in Employee.objects.filter(
            user_id__in=target_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        )
    }
    if set(employees) != target_ids:
        raise WorkLogPayloadError("上报对象不存在、已离职或账号已停用")
    return employees


def _detail_model_values(
    item: dict,
    source_visits: dict[str, CrmVisit],
    customers: dict[str, CrmCustomer],
) -> dict:
    source_visit = source_visits.get(item["source_visit_id"])
    customer = customers.get(item["customer_id"])
    source_start_time = item["source_start_time"] or str(getattr(source_visit, "start_time", "") or "")
    source_end_time = item["source_end_time"] or str(getattr(source_visit, "end_time", "") or "")
    return {
        "source_visit": source_visit,
        "customer": customer,
        "customer_name": (
            item["customer_name"]
            or str(getattr(source_visit, "customer_name", "") or "")
            or str(getattr(customer, "name", "") or "")
        ),
        "source_start_time": source_start_time,
        "source_end_time": source_end_time,
        "is_new_customer": item["is_new_customer"],
        "new_customer_due_date": item["new_customer_due_date"],
        "historical_visit_count": item["historical_visit_count"],
        "object_type": item["object_type"],
        "place": item["place"] or str(getattr(source_visit, "address", "") or ""),
        "purpose": item["purpose"] or str(getattr(source_visit, "purpose", "") or ""),
        "result": item["result"] or str(getattr(source_visit, "result", "") or ""),
        "object_record": item["object_record"] or _contact_details(getattr(source_visit, "contacts", [])),
        "discoveries": item["discoveries"] or str(getattr(source_visit, "summary", "") or ""),
        "problems": item["problems"],
        "next_actions": item["next_actions"] or str(getattr(source_visit, "remark", "") or ""),
        "people": item["people"] or _contact_names(getattr(source_visit, "contacts", [])),
        "entry_details": item["entry_details"] or {},
        "dealer_org": item["dealer_org"],
        "projects": item["projects"],
        "current_year_projects": item["current_year_projects"],
        "historical_related_projects": item["historical_related_projects"],
        "dealer_users": item["dealer_users"],
        "dealer_user_relations": item["dealer_user_relations"],
        "products": item["products"],
        "sales_rating": item["sales_rating"],
        "cooperation_products": item["cooperation_products"],
        "next_review_date": item["next_review_date"],
        "rating_reason": item["rating_reason"],
        "rating_scores": item["rating_scores"],
        "custom_dimensions": item["custom_dimensions"],
        "sort_order": item["sort_order"],
    }


def preserve_omitted_rating_details(previous, values):
    """Old/mobile payloads omit the desktop-only reason and dimension rating fields."""
    scores = values.get("rating_scores")
    previous_scores = previous.rating_scores if isinstance(previous.rating_scores, dict) else {}
    if isinstance(scores, dict) and "reasons" not in scores and isinstance(previous_scores.get("reasons"), dict):
        values["rating_scores"] = {**scores, "reasons": deepcopy(previous_scores["reasons"])}

    dimensions = values.get("custom_dimensions")
    previous_dimensions = previous.custom_dimensions if isinstance(previous.custom_dimensions, list) else []
    if not isinstance(dimensions, list):
        return
    previous_by_name = {
        row.get("name"): row for row in previous_dimensions
        if isinstance(row, dict) and isinstance(row.get("name"), str) and row.get("name")
    }
    values["custom_dimensions"] = [
        {**row, "rating": previous_by_name[row["name"]]["rating"]}
        if isinstance(row, dict) and "rating" not in row
        and row.get("name") in previous_by_name
        and "rating" in previous_by_name[row["name"]]
        else row
        for row in dimensions
    ]


def _replace_visit_details(
    request,
    work_log: CrmWorkLog,
    employee_user_id: str,
    work_date: date,
    items: list[dict],
) -> None:
    _validate_offline_activity_ids(items)
    source_visits = _validate_source_visits(employee_user_id, work_date, items)
    customers = _validate_customers(
        request,
        employee_user_id,
        work_date,
        items,
    )
    existing = {
        str(item.detail_id): item
        for item in CrmWorkLogVisitDetail.objects.select_for_update(of=("self",)).filter(work_log=work_log, activity_type="offline", customer_registration__isnull=True)
    }
    if existing:
        CrmWorkLogVisitDetail.objects.filter(detail_id__in=existing).update(source_visit=None)
    keep_ids = set()
    create_rows = []
    update_rows = []
    now = timezone.now()
    used_requested_ids = set()
    update_fields = [
        "source_visit", "customer", "customer_name", "source_start_time", "source_end_time",
        "is_new_customer", "new_customer_due_date", "historical_visit_count", "object_type",
        "place", "purpose", "result", "object_record", "discoveries", "problems",
        "next_actions", "people", "entry_details", "dealer_org", "projects", "current_year_projects",
        "historical_related_projects", "dealer_users", "dealer_user_relations", "products",
        "sales_rating", "cooperation_products", "next_review_date", "rating_reason",
        "rating_scores", "custom_dimensions", "sort_order", "updated_at",
    ]
    for item in items:
        requested_id = item["requested_detail_id"]
        if requested_id and requested_id in used_requested_ids:
            raise WorkLogPayloadError("拜访明细ID不能重复")
        if requested_id:
            used_requested_ids.add(requested_id)
        detail = existing.get(requested_id) if requested_id else None
        sync_contacts(request, item, customers.get(item["customer_id"]), detail)
        values = _detail_model_values(item, source_visits, customers)
        if detail is None:
            detail = CrmWorkLogVisitDetail(
                detail_id=_new_id("worklog-detail"),
                work_log=work_log,
                **values,
            )
            create_rows.append(detail)
        else:
            preserve_omitted_rating_details(detail, values)
            for field, value in values.items():
                setattr(detail, field, value)
            detail.updated_at = now
            update_rows.append(detail)
        keep_ids.add(str(detail.detail_id))
    obsolete_ids = set(existing) - keep_ids
    removed_attachment_ids = []
    removed_attachment_paths = []
    valid_product_slots = {
        str(detail.detail_id): {
            str(product.get("slotKey") or product.get("slot_key") or product.get("id") or "").strip()
            for product in detail.cooperation_products
            if isinstance(product, dict)
            and str(product.get("slotKey") or product.get("slot_key") or product.get("id") or "").strip()
        }
        for detail in update_rows
        if isinstance(detail.cooperation_products, list)
    }
    attachment_rows = CrmWorkLogAttachment.objects.select_for_update().filter(
        visit_detail_id__in=set(obsolete_ids) | set(valid_product_slots),
    ).values("attachment_id", "visit_detail_id", "slot_key", "stored_path")
    for attachment in attachment_rows:
        detail_id = str(attachment["visit_detail_id"] or "")
        slot_key = str(attachment["slot_key"] or "").strip()
        should_remove = detail_id in obsolete_ids or (
            bool(slot_key)
            and detail_id in valid_product_slots
            and slot_key not in valid_product_slots[detail_id]
        )
        if should_remove:
            removed_attachment_ids.append(attachment["attachment_id"])
            removed_attachment_paths.append(attachment["stored_path"])
    if removed_attachment_ids:
        CrmWorkLogAttachment.objects.filter(attachment_id__in=removed_attachment_ids).delete()
    if obsolete_ids:
        CrmWorkLogVisitDetail.objects.filter(detail_id__in=obsolete_ids).delete()
    if create_rows:
        CrmWorkLogVisitDetail.objects.bulk_create(create_rows)
    if update_rows:
        CrmWorkLogVisitDetail.objects.bulk_update(update_rows, update_fields)
    _schedule_attachment_file_deletions(removed_attachment_paths)


def _replace_report_targets(
    work_log: CrmWorkLog,
    report_targets: list[dict],
    employees: dict[str, Employee],
) -> None:
    existing = {
        str(item.target_user_id): item
        for item in CrmWorkLogReportTarget.objects.select_for_update().filter(work_log=work_log)
    }
    keep_ids = set()
    for value in report_targets:
        target_user_id = value["target_user_id"]
        keep_ids.add(target_user_id)
        row = existing.get(target_user_id)
        employee = employees[target_user_id]
        if row is None:
            CrmWorkLogReportTarget.objects.create(
                work_log=work_log,
                target_user_id=target_user_id,
                target_name=employee.name,
                owner_opinion=value["owner_opinion"],
            )
            continue
        changed = False
        if row.target_name != employee.name:
            row.target_name = employee.name
            changed = True
        if row.owner_opinion != value["owner_opinion"]:
            row.owner_opinion = value["owner_opinion"]
            row.revision = int(row.revision or 1) + 1
            changed = True
        if changed:
            row.save(update_fields=["target_name", "owner_opinion", "revision", "updated_at"])
    removed_ids = set(existing) - keep_ids
    if removed_ids:
        protected = [
            row.target_name or row.target_user_id
            for target_user_id, row in existing.items()
            if target_user_id in removed_ids and (row.read_at is not None or bool(row.reply.strip()))
        ]
        if protected:
            raise WorkLogPayloadError(
                f"上报对象「{'、'.join(protected)}」已读或已回复，不能移除"
            )
        CrmWorkLogReportTarget.objects.filter(
            work_log=work_log,
            target_user_id__in=removed_ids,
        ).delete()


def _serialize_visit_detail(item: CrmWorkLogVisitDetail) -> dict:
    return {
        "id": str(item.detail_id),
        "activityType": item.activity_type,
        "sourceVisitId": str(item.source_visit_id or ""),
        "sourceStartTime": item.source_start_time,
        "sourceEndTime": item.source_end_time,
        "customerId": str(item.customer_id or ""),
        "customerName": str(getattr(item.customer, "name", "") or item.customer_name or ""),
        "isNewCustomer": bool(item.is_new_customer),
        "newCustomerDueDate": item.new_customer_due_date.isoformat() if item.new_customer_due_date else "",
        "historicalVisitCount": int(item.historical_visit_count or 0),
        "objectType": item.object_type,
        "place": item.place,
        "purpose": item.purpose,
        "result": item.result,
        "objectRecord": item.object_record,
        "discoveries": item.discoveries,
        "problems": item.problems,
        "nextActions": item.next_actions,
        "people": item.people,
        "entryDetails": item.entry_details,
        "dealerOrg": item.dealer_org if isinstance(item.dealer_org, dict) else {},
        "projects": item.projects,
        "currentYearProjects": item.current_year_projects if isinstance(item.current_year_projects, list) else [],
        "historicalRelatedProjects": item.historical_related_projects if isinstance(item.historical_related_projects, list) else [],
        "dealerUsers": item.dealer_users,
        "dealerUserRelations": item.dealer_user_relations if isinstance(item.dealer_user_relations, list) else [],
        "products": item.products,
        "salesRating": item.sales_rating,
        "cooperationProducts": item.cooperation_products if isinstance(item.cooperation_products, list) else [],
        "nextReviewDate": item.next_review_date.isoformat() if item.next_review_date else "",
        "ratingReason": item.rating_reason,
        "ratingScores": item.rating_scores if isinstance(item.rating_scores, dict) else {},
        "customDimensions": item.custom_dimensions if isinstance(item.custom_dimensions, list) else [],
        "sortOrder": int(item.sort_order or 0),
    }


def _attachment_url(item: CrmWorkLogAttachment) -> str:
    employee_user_id = quote(str(item.work_log.employee_user_id), safe="")
    work_date = item.work_log.work_date.isoformat()
    attachment_id = quote(str(item.attachment_id), safe="")
    return f"/api/crm/work-logs/{employee_user_id}/{work_date}/attachments/{attachment_id}"


def _serialize_attachment(item: CrmWorkLogAttachment) -> dict:
    return {
        "id": str(item.attachment_id),
        "name": item.original_name,
        "size": int(item.file_size or 0),
        "contentType": item.content_type,
        "section": item.section,
        "visitDetailId": str(item.visit_detail_id or ""),
        "slotKey": item.slot_key,
        "uploadedAt": _iso_datetime(item.uploaded_at),
        "uploadedBy": item.uploaded_by,
        "url": _attachment_url(item),
    }


def _serialize_report_target(
    item: CrmWorkLogReportTarget,
    current_user_id: str,
    *,
    owner_can_read: bool = False,
) -> dict:
    is_current_viewer = bool(current_user_id and current_user_id == item.target_user_id)
    owner_reply_unread = bool(
        owner_can_read
        and str(item.reply or "").strip()
        and item.owner_reply_read_at is None
    )
    return {
        "userId": item.target_user_id,
        "userName": item.target_name,
        "readAt": _iso_datetime(item.read_at),
        "reply": item.reply,
        "repliedAt": _iso_datetime(item.replied_at),
        "ownerReplyReadAt": _iso_datetime(item.owner_reply_read_at),
        "ownerReplyUnread": owner_reply_unread,
        "ownerOpinion": item.owner_opinion,
        "revision": str(int(item.revision or 1)),
        "currentViewer": is_current_viewer,
        "isUnread": bool(is_current_viewer and item.read_at is None),
    }


def _merge_late_visit_items(item: CrmWorkLog, serialized_items: list[dict], initial_items=None) -> list[dict]:
    if initial_items is None:
        initial_items = _initial_visit_items(item.employee_user_id, item.work_date)
    existing_source_ids = {
        str(row.source_visit_id or "").strip()
        for row in item.visit_details.all()
        if row.source_visit_id
    }
    existing_keys = {
        _visit_duplicate_key(row.source_visit)
        for row in item.visit_details.all()
        if row.source_visit is not None
    }
    candidate_ids = {
        str(row.get("sourceVisitId") or "").strip()
        for row in initial_items
        if str(row.get("sourceVisitId") or "").strip() not in existing_source_ids
    }
    candidates = {
        str(row.visit_id): row
        for row in CrmVisit.objects.filter(visit_id__in=candidate_ids, deleted_at__isnull=True)
    }
    merged = list(serialized_items)
    for candidate in initial_items:
        source_visit_id = str(candidate.get("sourceVisitId") or "").strip()
        source_visit = candidates.get(source_visit_id)
        if not source_visit or _visit_duplicate_key(source_visit) in existing_keys:
            continue
        candidate["sortOrder"] = len(merged)
        candidate["pendingSourceVisit"] = True
        merged.append(candidate)
        existing_keys.add(_visit_duplicate_key(source_visit))
    return merged


def _serialize_work_log(request, item: CrmWorkLog) -> dict:
    current_user_id = _current_user_id(request)
    can_edit = _owner_can_write(request, item.employee_user_id)
    initial_items = _initial_visit_items(item.employee_user_id, item.work_date, request=request)
    visit_items = _merge_late_visit_items(
        item,
        [_serialize_visit_detail(row) for row in item.visit_details.all() if row.activity_type == "offline" and not hasattr(row, "customer_registration")],
        initial_items,
    )
    customer_items = worklog_customer_entries.build_items(item, visit_items, source_items=initial_items)
    online_items = serialize_entries(item)
    _work_log_field_history(request, item.employee_user_id, item.work_date, [*visit_items, *customer_items, *online_items])
    attachments = [_serialize_attachment(row) for row in item.attachments.all()]
    report_targets = [
        _serialize_report_target(row, current_user_id, owner_can_read=can_edit)
        for row in item.report_targets.all()
    ]
    if not _has_work_log_sales_access(_request_context(request)):
        for target in report_targets:
            target["currentViewer"] = False
    current_viewer_unread = any(row["currentViewer"] and row["isUnread"] for row in report_targets)
    current_owner_reply_unread = any(row["ownerReplyUnread"] for row in report_targets)
    return {
        "id": str(item.log_id),
        "logId": str(item.log_id),
        "submitted": item.submitted_at is not None,
        "submittedAt": _iso_datetime(item.submitted_at),
        "submittedEditSupported": True,
        "employeeUserId": item.employee_user_id,
        "employeeName": item.employee_name,
        "workDate": item.work_date.isoformat(),
        "date": item.work_date.isoformat(),
        "city": item.city,
        "companions": item.companions,
        "otherText": item.other_text,
        "attendanceExplanation": item.attendance_explanation,
        **worklog_review.review_fields(item),
        "visitItems": visit_items,
        "customerItems": customer_items,
        "onlineItems": online_items,
        "unifiedActivities": True,
        "attachments": attachments,
        "reportTargets": report_targets,
        "systemRating": item.system_rating,
        "completeness": int(item.completeness or 0),
        "revision": str(int(item.revision or 1)),
        "createdAt": _iso_datetime(item.created_at),
        "updatedAt": _iso_datetime(item.updated_at),
        "canEdit": can_edit,
        "canDelete": False,
        "currentViewerUnread": current_viewer_unread,
        "currentOwnerReplyUnread": current_owner_reply_unread,
        "unread": current_viewer_unread,
    }


def _work_log_queryset():
    return CrmWorkLog.objects.prefetch_related(
        "visit_details__source_visit",
        "visit_details__customer",
        "visit_details__customer_registration",
        "attachments",
        "report_targets",
    )


def effective_visit_count_expression():
    return Count(Case(
        When(visit_details__customer_registration__isnull=False, visit_details__customer_id__isnull=False,
             then=Concat(Value("id:"), F("visit_details__customer_id"))),
        When(visit_details__customer_registration__isnull=False,
             then=Concat(Value("name:"), F("visit_details__customer_name"))),
        When(visit_details__source_visit__customer_id__isnull=False,
             then=Concat(Value("id:"), F("visit_details__source_visit__customer_id"))),
        When(~Q(visit_details__source_visit__customer_name=""),
             then=Concat(Value("name:"), F("visit_details__source_visit__customer_name"))),
        default=Concat(Value("visit:"), F("visit_details__source_visit_id")),
        output_field=CharField(),
    ), filter=Q(visit_details__activity_type="offline") & (Q(visit_details__source_visit__isnull=False, visit_details__source_visit__deleted_at__isnull=True)
               | Q(visit_details__customer_registration__source_visits__isnull=False,
                   visit_details__customer_registration__source_visits__deleted_at__isnull=True)), distinct=True)


def _work_log_status_queryset(current_user_id: str):
    from .worklog_comments import unread_recipients
    unread_target = CrmWorkLogReportTarget.objects.filter(
        work_log_id=OuterRef("pk"),
        target_user_id=current_user_id,
        read_at__isnull=True,
    )
    unread_owner_reply = (
        CrmWorkLogReportTarget.objects.filter(
            work_log_id=OuterRef("pk"),
            owner_reply_read_at__isnull=True,
        )
        .exclude(reply="")
    )
    return CrmWorkLog.objects.annotate(
        work_log_visit_count=effective_visit_count_expression(),
        work_log_current_viewer_unread=Exists(unread_target),
        work_log_current_owner_reply_unread=Exists(unread_owner_reply),
        work_log_current_viewer_comment_unread=Exists(
            unread_recipients(current_user_id).filter(comment__work_log_id=OuterRef("pk"))),
    )


def _work_log_people() -> list[dict]:
    user_ids = _work_log_candidate_user_ids()
    employees = list(
        Employee.objects.filter(
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
            user_id__in=user_ids,
        ).order_by("name", "user_id")
    )
    employee_user_ids = [str(employee.user_id) for employee in employees]
    enabled_department_ids = get_crm_enabled_department_ids()
    if crm_sales_org_is_configured():
        rows_by_user = get_crm_sales_org_department_rows_for_user_ids(
            employee_user_ids,
            department_ids=enabled_department_ids,
        )
    else:
        rows_by_user = {}
    relations = DepartmentEmployee.objects.select_related("department").filter(
        employee_id__in=employee_user_ids,
        employee__status=Employee.STATUS_ACTIVE,
        employee__account_status=Employee.ACCOUNT_ENABLED,
    )
    if enabled_department_ids:
        relations = relations.filter(department_id__in=enabled_department_ids)
    seen_departments = {
        user_id: {
            str(row.get("deptId") or row.get("id") or "").strip()
            for row in rows
        }
        for user_id, rows in rows_by_user.items()
    }
    for relation in relations.order_by("department__name", "department_id", "employee_id"):
        department = relation.department
        user_id = str(relation.employee_id)
        department_id = str(department.dept_id)
        if department_id in seen_departments.setdefault(user_id, set()):
            continue
        seen_departments[user_id].add(department_id)
        rows_by_user.setdefault(user_id, []).append({
            "deptId": department_id,
            "id": department_id,
            "name": department.name,
        })
    return [
        {
            "userId": str(employee.user_id),
            "name": employee.name,
            "pinyin": employee.pinyin,
            "pinyinInitials": employee.pinyin_initials,
            "departments": rows_by_user.get(str(employee.user_id), []),
        }
        for employee in employees
    ]


def _draft_item(request, employee: Employee, work_date: date) -> dict:
    can_edit = _owner_can_write(request, employee.user_id)
    visit_items = _initial_visit_items(str(employee.user_id), work_date, request=request)
    _work_log_field_history(request, str(employee.user_id), work_date, visit_items)
    return {
        "id": "",
        "logId": "",
        "submitted": False,
        "submittedAt": "",
        "employeeUserId": str(employee.user_id),
        "employeeName": employee.name,
        "workDate": work_date.isoformat(),
        "date": work_date.isoformat(),
        "city": "",
        "companions": "",
        "otherText": "",
        "attendanceExplanation": "",
        **worklog_review.review_fields(None),
        "visitItems": visit_items,
        "customerItems": worklog_customer_entries.build_items(None, visit_items),
        "onlineItems": [],
        "unifiedActivities": True,
        "attachments": [],
        "reportTargets": [],
        "systemRating": "",
        "completeness": 0,
        "revision": "0",
        "createdAt": "",
        "updatedAt": "",
        "canEdit": can_edit,
        "canDelete": False,
        "currentViewerUnread": False,
        "currentOwnerReplyUnread": False,
        "unread": False,
    }


def _requested_revision(data: dict, *, required: bool = True) -> int:
    if "revision" not in data:
        if required:
            raise WorkLogPayloadError("缺少工作日志版本，请刷新后重试")
        return 0
    try:
        revision = int(str(data.get("revision") or "0"))
    except (TypeError, ValueError) as exc:
        raise WorkLogPayloadError("工作日志版本格式错误") from exc
    if revision < 0:
        raise WorkLogPayloadError("工作日志版本格式错误")
    return revision


def _sync_customer_names(
    request, employee_user_id: str, work_date: date, items: list[dict], required_indexes: set[int],
) -> JsonResponse | None:
    from .views import (
        CUSTOMER_HISTORY_FIELDS,
        _bump_customer_list_cache_version,
        _can_edit_customer,
        _customer_history_snapshot,
        _history_diff_lines,
        _history_summary,
        _record_crm_history,
        _find_duplicate_customer_by_name,
        _replace_customer_name_key,
        _bump_crm_default_cache_versions,
    )
    from ..models import CrmHistoryLog
    from .customer_registry import RegistryError, save_profile
    from .customer_names import sync_customer_references

    changed_customers: dict[str, str] = {}
    for index in required_indexes:
        item = items[index]
        name = item["customer_name"]
        if not name:
            raise WorkLogPayloadError(f"第{index + 1}条拜访请填写客户名称")
        customer_id = item["customer_id"]
        if customer_id and customer_id in changed_customers and changed_customers[customer_id] != name:
            raise WorkLogPayloadError("同一客户名称不能填写不同的值")
        if customer_id:
            changed_customers[customer_id] = name

    source_ids = _work_log_source_customer_ids(employee_user_id, work_date)
    visible_customers = _work_log_customer_queryset(request, source_ids)
    processed_customers = set()
    to_update = []
    for index in sorted(required_indexes):
        item = items[index]
        if not item["customer_id"] or item["customer_id"] in processed_customers:
            continue
        processed_customers.add(item["customer_id"])
        customer = CrmCustomer.objects.select_for_update().filter(
            customer_id=item["customer_id"], deleted_at__isnull=True,
        ).first()
        if customer is None or not visible_customers.filter(pk=customer.pk).exists():
            return _json_response_error("客户不存在或无权引用", 403, "FORBIDDEN")
        if customer.name == item["customer_name"]:
            continue
        if not _can_edit_customer(request, customer):
            return _json_response_error("无权修改该客户名称，请联系客户负责人修改客户名称", 403, "FORBIDDEN")
        previous_name = item["original_customer_name"]
        if previous_name is None or previous_name != customer.name:
            return _json_response_error("客户名称已被其他人修改，请重新加载后核对", 409, "CUSTOMER_CONFLICT")
        to_update.append((customer, item["customer_name"]))
    for customer, name in to_update:
        before = _customer_history_snapshot(customer)
        if _find_duplicate_customer_by_name(name, customer.pk) is not None:
            raise WorkLogPayloadError("客户名称已存在，请选择已有客户")
        customer.name = name
        try:
            save_profile(customer, {}, request, previous_name=before["name"])
        except RegistryError as exc:
            raise WorkLogPayloadError(str(exc)) from exc
        try:
            with transaction.atomic():
                customer.save(update_fields=["name", "updated_at"])
                _replace_customer_name_key(customer)
        except IntegrityError as exc:
            raise WorkLogPayloadError("客户名称已存在，请选择已有客户") from exc
        sync_customer_references(customer)
        after = _customer_history_snapshot(customer)
        _record_crm_history(
            request, CrmHistoryLog.MODULE_CUSTOMER, customer.customer_id, customer.name, "update",
            _history_summary(
                f"通过工作日志补全客户「{customer.name}」工商信息",
                _history_diff_lines(before, after, CUSTOMER_HISTORY_FIELDS),
            ),
        )
        transaction.on_commit(_bump_crm_default_cache_versions)
    return None


def _preserve_entry_details(items, existing):
    """Old/mobile clients omit this field and must not erase desktop notes."""
    rows = list(CrmWorkLogVisitDetail.objects.filter(work_log=existing, activity_type="offline")) if existing else []
    by_id = {row.pk: row for row in rows}
    by_source = {row.source_visit_id: row for row in rows if row.source_visit_id}
    for item in items:
        if item["entry_details"] is not None:
            continue
        previous = by_id.get(item["requested_detail_id"]) or by_source.get(item["source_visit_id"])
        item["entry_details"] = previous.entry_details if previous else {}


def _validate_offline_activity_ids(items):
    ids = [item["requested_detail_id"] for item in items if item["requested_detail_id"]]
    if ids and CrmWorkLogVisitDetail.objects.filter(pk__in=ids, activity_type="online").exists():
        raise WorkLogPayloadError("线上交流不能作为线下拜访保存")


def _save_work_log(
    request, employee: Employee, work_date: date, data: dict, *, preserve_submission=False,
) -> tuple[CrmWorkLog, bool, bool] | JsonResponse:
    if data.get("submit", False) not in (True, False):
        raise WorkLogPayloadError("提交状态格式错误")
    submitting = data.get("submit") is True
    if preserve_submission and submitting:
        raise WorkLogPayloadError("已提交日志请保存修改，无需重新提交")
    payload = _normalize_work_log_payload(data, str(employee.user_id), work_date)
    customer_items = worklog_customer_entries.validate_items(str(employee.user_id), work_date, data["customerItems"]) if "customerItems" in data else None
    if customer_items is not None:
        payload["customer_visit_items"] = [{**item, "linked_source_ids": sorted(source_ids)} for _, item, source_ids in customer_items]
    source_visits = _validate_source_visits(
        str(employee.user_id),
        work_date,
        payload["visit_items"],
    )
    payload["visit_items"] = _deduplicate_exact_source_visits(
        str(employee.user_id),
        work_date,
        payload["visit_items"],
        source_visits,
    )
    _hydrate_source_visit_items(payload["visit_items"], source_visits)
    required_indexes = (
        set(range(len(payload["visit_items"]))) if submitting else {
            index for index, item in enumerate(payload["visit_items"])
            if item["customer_name"]
        }
    )
    if any(index < 0 or index >= len(payload["visit_items"]) for index in required_indexes):
        raise WorkLogPayloadError("待保存的拜访明细不存在")
    for index in sorted(required_indexes):
        if not payload["visit_items"][index]["customer_name"]:
            raise WorkLogPayloadError(f"第{index + 1}条拜访请填写客户名称")
    payload["content_hash"] = _payload_hash(payload)
    requested_revision = _requested_revision(data)
    target_employees = {} if preserve_submission else _validate_report_target_employees(payload["report_targets"])
    rating, completeness = _calculate_completeness(payload)
    actor_user_id = _request_actor_user_id(request)
    creation_attempted = False
    try:
        with transaction.atomic():
            existing = CrmWorkLog.objects.select_for_update().filter(
                employee_user_id=employee.user_id,
                work_date=work_date,
            ).first()
            if preserve_submission and (existing is None or existing.submitted_at is None):
                return _json_response_error("日志提交状态已变化，请重新加载后再保存", 409, "REVISION_CONFLICT")
            report_opinion_updates = []
            if preserve_submission:
                # Editing the content must not replace report recipients or their read/reply state.
                opinions = {row["target_user_id"]: row["owner_opinion"] for row in payload["report_targets"]}
                payload["report_targets"] = []
                for row in existing.report_targets.select_for_update().all():
                    opinion = opinions.get(row.target_user_id, row.owner_opinion)
                    payload["report_targets"].append({"target_user_id": row.target_user_id, "owner_opinion": opinion})
                    if opinion != row.owner_opinion:
                        row.owner_opinion = opinion
                        row.revision = int(row.revision or 1) + 1
                        report_opinion_updates.append(row)
            _preserve_entry_details(payload["visit_items"], existing)
            if customer_items is None and existing is not None and existing.customer_registrations.exists():
                payload["customer_visit_items"] = worklog_customer_entries.stored_items(existing)
            if payload["online_items"] is None:
                payload["online_items"] = normalize_entries(serialize_entries(existing)) if existing else []
            if payload["attendance_explanation"] is None:
                payload["attendance_explanation"] = existing.attendance_explanation if existing else ""
            explanation_holder = existing or CrmWorkLog(employee_user_id=employee.user_id, work_date=work_date)
            worklog_review.save_explanation(request, explanation_holder, payload["attendance_explanation"])
            validate_entries(request, str(employee.user_id), work_date, payload["online_items"], existing, submitting or preserve_submission)
            if (submitting or preserve_submission) and not (any(_visit_item_meaningful_values(row) for row in payload["visit_items"])
                or any(_visit_item_meaningful_values(item) for _, item, _ in (customer_items or []))
                or any(row["content"] for row in payload["online_items"]) or payload["other_text"]
                or payload["attendance_explanation"]):
                raise WorkLogPayloadError("请至少填写线下拜访、线上工作日志、当日随笔或特殊情况说明中的一项")
            payload["content_hash"] = _payload_hash(payload)
            if preserve_submission:
                rating, completeness = _calculate_completeness(payload)

            def is_idempotent(existing_log, *, allow_new_review=False):
                if payload["content_hash"] != existing_log.content_hash:
                    return False
                if not submitting:
                    return True
                # A pre-workflow submission or a returned log can be explicitly
                # resubmitted unchanged to begin a new review cycle.
                if allow_new_review and existing_log.review_status in {"", "returned"}:
                    return False
                return bool(existing_log.submitted_at)

            if existing is not None and requested_revision != int(existing.revision or 1):
                if is_idempotent(existing):
                    return existing, False, True
                return _json_response_error(
                    "工作日志已被更新，请刷新后重试",
                    409,
                    "REVISION_CONFLICT",
                )
            if existing is None and requested_revision != 0:
                return _json_response_error(
                    "工作日志状态已变化，请刷新后重试",
                    409,
                    "REVISION_CONFLICT",
                )
            if existing is not None and is_idempotent(existing, allow_new_review=True):
                return existing, False, True
            was_submitted = existing is not None and existing.submitted_at is not None
            denied = _sync_customer_names(
                request, str(employee.user_id), work_date, payload["visit_items"], required_indexes,
            )
            if denied is not None:
                return denied
            created = existing is None
            if created:
                creation_attempted = True
                work_log = CrmWorkLog.objects.create(
                    log_id=_work_log_id(str(employee.user_id), work_date),
                    employee_user_id=employee.user_id,
                    employee_name=employee.name,
                    work_date=work_date,
                    city=payload["city"],
                    companions=payload["companions"],
                    other_text=payload["other_text"],
                    attendance_explanation=payload["attendance_explanation"],
                    system_rating=rating,
                    completeness=completeness,
                    content_hash=payload["content_hash"],
                    submitted_at=timezone.now() if submitting else None,
                    review_status="pending" if submitting else "",
                    revision=1,
                    created_by=actor_user_id,
                    updated_by=actor_user_id,
                )
            else:
                work_log = existing
                work_log.employee_name = employee.name
                work_log.city = payload["city"]
                work_log.companions = payload["companions"]
                work_log.other_text = payload["other_text"]
                work_log.attendance_explanation = payload["attendance_explanation"]
                work_log.system_rating = rating
                work_log.completeness = completeness
                work_log.content_hash = payload["content_hash"]
                if not preserve_submission:
                    work_log.submitted_at = timezone.now() if submitting else None
                if submitting:
                    work_log.review_status = "pending"
                work_log.revision = int(work_log.revision or 1) + 1
                work_log.updated_by = actor_user_id
                work_log.save(update_fields=[
                    "employee_name", "city", "companions", "other_text", "attendance_explanation", "system_rating",
                    "completeness", "content_hash", "submitted_at", "review_status", "revision", "updated_by", "updated_at",
                ])
            _replace_visit_details(
                request,
                work_log,
                str(employee.user_id),
                work_date,
                payload["visit_items"],
            )
            if customer_items is not None:
                worklog_customer_entries.save_items(request, work_log, customer_items)
            replace_entries(request, work_log, payload["online_items"])
            if not preserve_submission:
                _replace_report_targets(work_log, payload["report_targets"], target_employees)
            else:
                for target in report_opinion_updates:
                    target.save(update_fields=["owner_opinion", "revision", "updated_at"])
            if submitting:
                worklog_review.record_submission(request, work_log)
            elif preserve_submission:
                worklog_review.record_submitted_edit(request, work_log)
            if submitting and not was_submitted and not created:
                CrmWorkLogReportTarget.objects.filter(work_log=work_log).update(
                    read_at=None,
                    revision=F("revision") + 1,
                    updated_at=timezone.now(),
                )
    except IntegrityError:
        if not creation_attempted:
            raise
        winner = CrmWorkLog.objects.filter(
            employee_user_id=employee.user_id,
            work_date=work_date,
        ).first()
        if winner is None:
            raise
        if is_idempotent(winner):
            return winner, False, True
        return _json_response_error(
            "工作日志已被其他请求创建，请刷新后重试",
            409,
            "REVISION_CONFLICT",
        )
    return work_log, created, False


def _save_work_log_section(
    request, employee: Employee, work_date: date, data: dict,
) -> tuple[CrmWorkLog, bool, bool, str] | JsonResponse:
    section = str(data.get("saveSection") or "").strip()
    if section == "submitted":
        if _current_user_id(request) != str(employee.user_id):
            return _json_response_error("只能编辑本人已提交的工作日志", 403, "FORBIDDEN")
        return _save_work_log(request, employee, work_date, data, preserve_submission=True)
    if section == "activity":
        raw = data.get("activityItem")
        if not isinstance(raw, dict) or raw.get("activityType") not in {"offline", "online"}:
            raise WorkLogPayloadError("销售活动类型无效")
        section = "online" if raw["activityType"] == "online" else "customer"
        data = {**data, "customerItem": raw}
    if section not in {"visit", "customer", "online", "summary", "deleteVisit", "deleteActivity"}:
        raise WorkLogPayloadError("不支持的工作日志保存范围")
    if str(data.get("employeeUserId") or employee.user_id).strip() != str(employee.user_id):
        raise WorkLogPayloadError("请求中的人员与工作日志路径不一致")
    if str(data.get("workDate") or work_date.isoformat()).strip() != work_date.isoformat():
        raise WorkLogPayloadError("请求中的日期与工作日志路径不一致")
    requested_revision = _requested_revision(data)
    with transaction.atomic():
        existing = CrmWorkLog.objects.select_for_update().filter(
            employee_user_id=employee.user_id, work_date=work_date,
        ).first()
        actual_revision = int(existing.revision or 1) if existing else 0
        if requested_revision != actual_revision:
            return _json_response_error("工作日志已被更新，请刷新后重试", 409, "REVISION_CONFLICT")

        rows = list(CrmWorkLogVisitDetail.objects.select_related("source_visit").filter(
            work_log=existing, activity_type="offline", customer_registration__isnull=True,
        )) if existing else []
        saved_detail_id = ""
        target_employees = None
        if section == "online":
            online_items = normalize_entries([data.get("activityItem")])
            validate_entries(request, str(employee.user_id), work_date, online_items, existing)
            if existing and existing.visit_details.filter(activity_type="online").exclude(pk=online_items[0]["id"]).count() >= WORK_LOG_MAX_VISIT_ITEMS:
                raise WorkLogPayloadError("线上交流最多100条")
        elif section == "customer":
            customer_items = worklog_customer_entries.validate_items(str(employee.user_id), work_date, [data.get("customerItem")])
        elif section == "visit":
            raw_item = data.get("visitItem")
            if not isinstance(raw_item, dict):
                raise WorkLogPayloadError("请提交一条拜访对象明细")
            if raw_item.get("activityType", "offline") != "offline":
                raise WorkLogPayloadError("线上交流不能作为线下拜访保存")
            incoming = _normalize_visit_item(raw_item, 0)
            _validate_offline_activity_ids([incoming])
            requested_id = incoming["requested_detail_id"]
            source_visit_id = incoming["source_visit_id"]
            id_index = next((i for i, row in enumerate(rows) if row.detail_id == requested_id), -1)
            source_index = next((i for i, row in enumerate(rows) if str(row.source_visit_id or "") == source_visit_id), -1) if source_visit_id else -1
            if id_index >= 0 and source_index >= 0 and id_index != source_index:
                raise WorkLogPayloadError("来源拜访已关联其他日志明细")
            if requested_id.startswith("worklog-detail-") and id_index < 0:
                return _json_response_error("拜访明细已变化，请重新加载后重试", 409, "REVISION_CONFLICT")
            if id_index < 0 and source_index >= 0 and requested_id:
                return _json_response_error("来源拜访已关联其他日志明细", 409, "REVISION_CONFLICT")
            row = rows[id_index if id_index >= 0 else source_index] if max(id_index, source_index) >= 0 else None
            if incoming["entry_details"] is None:
                incoming["entry_details"] = row.entry_details if row else {}
            if row is None and len(rows) >= WORK_LOG_MAX_VISIT_ITEMS:
                raise WorkLogPayloadError(f"一天最多允许{WORK_LOG_MAX_VISIT_ITEMS}条拜访明细")
            source_visits = _validate_source_visits(str(employee.user_id), work_date, [incoming])
            _hydrate_source_visit_items([incoming], source_visits)
            if not _visit_item_meaningful_values(incoming):
                raise WorkLogPayloadError("请填写拜访对象明细")
            if source_visit_id and any(
                old.detail_id != getattr(row, "detail_id", None)
                and old.source_visit is not None
                and _visit_duplicate_key(old.source_visit) == _visit_duplicate_key(source_visits[source_visit_id])
                for old in rows
            ):
                raise WorkLogPayloadError("同一条拜访记录不能重复加入工作日志")
            customers = _validate_customers(request, str(employee.user_id), work_date, [incoming])
            denied = _sync_customer_names(
                request, str(employee.user_id), work_date, [incoming], {0},
            )
            if denied is not None:
                return denied
        elif section == "summary":
            city = _text(data.get("city"), "出差城市/区域", 255)
            companions = _text(data.get("companions"), "同行人员")
            other_text = _text(data.get("otherText"), "其他事项")
            explanation_holder = existing or CrmWorkLog(employee_user_id=employee.user_id, work_date=work_date)
            if "attendanceExplanation" in data:
                worklog_review.save_explanation(request, explanation_holder, data["attendanceExplanation"])
            attendance_explanation = explanation_holder.attendance_explanation
            targets = _normalize_report_targets(data.get("reportTargets", []))
            target_employees = _validate_report_target_employees(targets)
            online_items = normalize_entries(data["onlineItems"]) if "onlineItems" in data else (normalize_entries(serialize_entries(existing)) if existing else [])
            validate_entries(request, str(employee.user_id), work_date, online_items, existing)
        elif section == "deleteActivity":
            row = existing.visit_details.filter(pk=_normalized_detail_id(data.get("detailId")), activity_type="online").first() if existing else None
            if row is None:
                return _json_response_error("线上交流已变化，请刷新后重试", 409, "REVISION_CONFLICT")
        else:
            detail_id = _normalized_detail_id(data.get("detailId"))
            row = next((detail for detail in rows if detail.detail_id == detail_id), None)
            if row is None or row.source_visit_id:
                return _json_response_error("拜访明细已变化，请重新加载后重试", 409, "REVISION_CONFLICT")

        created = existing is None
        actor_user_id = _request_actor_user_id(request)
        work_log = existing or CrmWorkLog.objects.create(
            log_id=_work_log_id(str(employee.user_id), work_date),
            employee_user_id=employee.user_id,
            employee_name=employee.name,
            work_date=work_date,
            created_by=actor_user_id,
            updated_by=actor_user_id,
        )
        if section == "online":
            replace_entries(request, work_log, online_items, replace=False)
            saved_detail_id = online_items[0]["id"]
        elif section == "customer":
            saved_detail_id = worklog_customer_entries.save_items(request, work_log, customer_items)[0]
        elif section == "visit":
            sync_contacts(request, incoming, customers.get(incoming["customer_id"]), row)
            values = _detail_model_values(incoming, source_visits, customers)
            values.pop("sort_order")
            if row is None:
                row = CrmWorkLogVisitDetail.objects.create(
                    detail_id=_new_id("worklog-detail"), work_log=work_log,
                    sort_order=max((detail.sort_order for detail in rows), default=-1) + 1,
                    **values,
                )
            else:
                for field, value in values.items():
                    setattr(row, field, value)
                row.save(update_fields=[*values, "updated_at"])
                valid_slots = {
                    str(product.get("slotKey") or product.get("slot_key") or product.get("id") or "").strip()
                    for product in row.cooperation_products
                    if isinstance(product, dict)
                } if isinstance(row.cooperation_products, list) else set()
                removed_attachments = list(row.attachments.exclude(slot_key="").exclude(
                    slot_key__in=valid_slots,
                ).values_list("attachment_id", "stored_path"))
                if removed_attachments:
                    CrmWorkLogAttachment.objects.filter(
                        attachment_id__in=[attachment_id for attachment_id, _ in removed_attachments],
                    ).delete()
                    _schedule_attachment_file_deletions([path for _, path in removed_attachments])
            saved_detail_id = str(row.detail_id)
        elif section == "summary":
            work_log.city = city
            work_log.companions = companions
            work_log.other_text = other_text
            work_log.attendance_explanation = attendance_explanation
            replace_entries(request, work_log, online_items)
            _replace_report_targets(work_log, targets, target_employees)
        else:
            stored_paths = list(row.attachments.values_list("stored_path", flat=True))
            row.delete()
            _schedule_attachment_file_deletions(stored_paths)

        persisted_visits = list(CrmWorkLogVisitDetail.objects.select_related("customer").filter(work_log=work_log, activity_type="offline", customer_registration__isnull=True))
        payload = _normalize_work_log_payload({
            "city": work_log.city,
            "companions": work_log.companions,
            "otherText": work_log.other_text,
            "attendanceExplanation": work_log.attendance_explanation,
            "onlineItems": serialize_entries(work_log),
            "visitItems": [
                {**_serialize_visit_detail(detail)}
                for detail in persisted_visits
            ],
            "reportTargets": [
                {"userId": target_id, "ownerOpinion": opinion}
                for target_id, opinion in CrmWorkLogReportTarget.objects.filter(work_log=work_log)
                .values_list("target_user_id", "owner_opinion")
            ],
        }, str(employee.user_id), work_date)
        if work_log.customer_registrations.exists():
            payload["customer_visit_items"] = worklog_customer_entries.stored_items(work_log)
            payload["content_hash"] = _payload_hash(payload)
        rating, completeness = _calculate_completeness(payload)
        work_log.employee_name = employee.name
        work_log.content_hash = payload["content_hash"]
        work_log.submitted_at = None
        work_log.system_rating = rating
        work_log.completeness = completeness
        work_log.revision = 1 if created else requested_revision + 1
        work_log.updated_by = actor_user_id
        work_log.save(update_fields=[
            "employee_name", "city", "companions", "other_text", "attendance_explanation", "system_rating",
            "completeness", "content_hash", "submitted_at", "revision", "updated_by", "updated_at",
        ])
        return work_log, created, False, saved_detail_id


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    first_day = date(year, month, 1)
    return first_day, date(year, month, calendar.monthrange(year, month)[1])


def _work_log_summary(request, item: CrmWorkLog) -> dict:
    from .worklog_comments import unread_fields
    current_user_id = _current_user_id(request)
    if hasattr(item, "work_log_current_viewer_unread"):
        unread = bool(item.work_log_current_viewer_unread)
        owner_reply_unread = bool(item.work_log_current_owner_reply_unread)
        visit_count = int(item.work_log_visit_count or 0)
    else:
        target = next(
            (row for row in item.report_targets.all() if row.target_user_id == current_user_id),
            None,
        )
        unread = bool(target is not None and target.read_at is None)
        owner_reply_unread = any(
            str(row.reply or "").strip() and row.owner_reply_read_at is None
            for row in item.report_targets.all()
        )
        visit_count = len({daily_customer_visit_key(row.source_visit, item.employee_user_id)
                           for row in item.visit_details.select_related("source_visit")
                           if row.source_visit and row.source_visit.deleted_at is None})
        if item.customer_registrations.exists():
            visit_count = len({worklog_customer_entries.customer_key(row)
                               for row in _initial_visit_items(item.employee_user_id, item.work_date)})
    if not _owner_can_write(request, item.employee_user_id):
        owner_reply_unread = False
    return {
        "logId": str(item.log_id),
        "employeeUserId": item.employee_user_id,
        "employeeName": item.employee_name,
        "workDate": item.work_date.isoformat(),
        "date": item.work_date.isoformat(),
        "saved": item.submitted_at is not None,
        "submitted": item.submitted_at is not None,
        **worklog_review.review_fields(item),
        "visitCount": visit_count,
        "completeness": int(item.completeness or 0),
        "systemRating": item.system_rating,
        "updatedAt": _iso_datetime(item.updated_at),
        "currentViewerUnread": unread and item.submitted_at is not None,
        "currentOwnerReplyUnread": owner_reply_unread,
        **unread_fields(item, current_user_id),
        "unread": unread and item.submitted_at is not None,
    }


def _work_log_rest_days(user_ids, first_day, last_day, exempt_user_ids=()):
    """Use the same personal schedule as the visit calendar; never guess on failure."""
    from . import views
    required_ids = sorted(set(user_ids) - set(exempt_user_ids))
    if not required_ids:
        return {}
    rest_days, errors = views._calendar_rest_days_for_users_month(
        required_ids, first_day.strftime("%Y-%m"), first_day, last_day)
    if errors or any(user_id not in rest_days for user_id in required_ids):
        raise WorkLogPayloadError("休息日读取失败，无法确定应交日志日期，请重试")
    return rest_days


@require_GET
def work_logs_collection(request):
    current_user_id = _current_user_id(request)
    if not current_user_id:
        return _json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    if not _has_work_log_read_access(_request_context(request)):
        return _json_response_error("当前账号无权使用工作日志", 403, "FORBIDDEN")
    try:
        year, month = _parse_year_month(request)
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    first_day, last_day = _month_bounds(year, month)
    reported_to_me = _bool_value(request.GET.get("reportedToMe"))
    status_only = _bool_value(request.GET.get("statusOnly"), True)
    base_queryset = (
        _work_log_status_queryset(current_user_id)
        if status_only
        else _work_log_queryset()
    )
    if reported_to_me:
        queryset = base_queryset.filter(
            work_date__range=(first_day, last_day),
            submitted_at__isnull=False,
            report_targets__target_user_id=current_user_id,
        ).distinct().order_by("-work_date", "-updated_at")
        employee_user_id = ""
    else:
        employee_user_id = str(request.GET.get("employeeUserId") or current_user_id).strip()
        if not _can_view_employee_work_logs(request, employee_user_id):
            return _json_response_error("当前账号无权查看该人员的工作日志", 403, "FORBIDDEN")
        queryset = base_queryset.filter(
            employee_user_id=employee_user_id,
            work_date__range=(first_day, last_day),
        ).order_by("work_date", "updated_at")
    items = [_work_log_summary(request, item) for item in queryset]
    submission_policy = {}
    if _bool_value(request.GET.get("includeSubmissionPolicy")):
        from .attendance_management import no_attendance_user_ids
        policy_user_ids = {item["employeeUserId"] for item in items}
        if employee_user_id:
            policy_user_ids.add(employee_user_id)
        exempt = no_attendance_user_ids(policy_user_ids, year, month)
        try:
            rest_days = _work_log_rest_days(policy_user_ids, first_day, last_day, exempt)
        except WorkLogPayloadError as exc:
            return _json_response_error(str(exc), 503, "WORK_LOG_CALENDAR_UNAVAILABLE")
        for item in items:
            item["logSubmissionRequired"] = (item["employeeUserId"] not in exempt
                and item["workDate"] not in rest_days.get(item["employeeUserId"], set()))
        submission_policy = {"submissionPolicyAvailable": True, "submissionCalendarAvailable": True,
                             "nonWorkdays": sorted(rest_days.get(employee_user_id, set())),
                             "logSubmissionRequired": employee_user_id not in exempt if employee_user_id else None}
    reported_to_me_count = CrmWorkLogReportTarget.objects.filter(
        target_user_id=current_user_id,
        read_at__isnull=True,
        work_log__work_date__range=(first_day, last_day),
        work_log__submitted_at__isnull=False,
    ).count()
    return JsonResponse({
        "employeeUserId": employee_user_id,
        "year": year,
        "month": month,
        "statusOnly": status_only,
        "reportedToMe": reported_to_me,
        "reportedToMeCount": reported_to_me_count,
        "commentUnreadAvailable": True,
        **submission_policy,
        "items": items,
    })


@require_GET
def work_log_customers(request):
    current_user_id = _current_user_id(request)
    if not current_user_id:
        return _json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    employee_user_id = str(request.GET.get("employeeUserId") or current_user_id).strip()
    if not _owner_can_write(request, employee_user_id):
        return _json_response_error("只能查询本人可用于工作日志的客户", 403, "FORBIDDEN")
    employee = Employee.objects.filter(
        user_id=employee_user_id,
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).only("user_id").first()
    if employee is None:
        return _json_response_error("工作日志人员不存在、已离职或账号已停用", 404, "NOT_FOUND")
    try:
        keyword = _text(request.GET.get("q") or request.GET.get("search"), "客户搜索词", 255)
        raw_limit = request.GET.get("limit")
        limit = (
            _non_negative_int(raw_limit, "客户候选数量", WORK_LOG_CUSTOMER_SEARCH_MAX_LIMIT)
            if raw_limit not in (None, "")
            else WORK_LOG_CUSTOMER_SEARCH_LIMIT
        )
        limit = max(1, limit)
        raw_work_date = str(request.GET.get("workDate") or "").strip()
        parsed_date = _parse_work_date(raw_work_date) if raw_work_date else None
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    items, has_more = _work_log_customer_options(
        request,
        employee_user_id,
        parsed_date,
        keyword=keyword,
        limit=limit,
    )
    return JsonResponse({
        "employeeUserId": employee_user_id,
        "query": keyword,
        "items": items,
        "hasMore": has_more,
    })


@csrf_exempt
@require_http_methods(["GET", "POST", "DELETE"])
def work_log_detail(request, employee_user_id: str, work_date: str):
    normalized_employee_user_id = str(employee_user_id or "").strip()
    current_user_id = _current_user_id(request)
    if not current_user_id:
        return _json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    try:
        parsed_date = _parse_work_date(work_date)
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    if request.method == "DELETE":
        return _json_response_error("工作日志不允许删除", 403, "WORK_LOG_DELETE_DISABLED")
    existing = _work_log_queryset().filter(
        employee_user_id=normalized_employee_user_id,
        work_date=parsed_date,
    ).first()
    if request.method == "GET":
        if existing is not None:
            if not _can_view_work_log(request, existing):
                return _json_response_error("当前账号无权查看该工作日志", 403, "FORBIDDEN")
            item = _serialize_work_log(request, existing)
            customers = []
            if item["canEdit"]:
                customers, _ = _work_log_customer_options(
                    request,
                    normalized_employee_user_id,
                    parsed_date,
                )
            return JsonResponse({
                "exists": True,
                "revision": item["revision"],
                "item": item,
                "people": _work_log_people() if _owner_can_write(request, normalized_employee_user_id) else [],
                "customers": customers,
            })
        if not _can_view_employee_work_logs(request, normalized_employee_user_id):
            return _json_response_error("当前账号无权查看该人员的工作日志", 403, "FORBIDDEN")
        employee = Employee.objects.filter(
            user_id=normalized_employee_user_id,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).first()
        if employee is None:
            return _json_response_error("工作日志人员不存在、已离职或账号已停用", 404, "NOT_FOUND")
        item = _draft_item(request, employee, parsed_date)
        customers, _ = _work_log_customer_options(
            request,
            normalized_employee_user_id,
            parsed_date,
        ) if item["canEdit"] else ([], False)
        return JsonResponse({
            "exists": False,
            "revision": "0",
            "item": item,
            "people": _work_log_people() if _owner_can_write(request, normalized_employee_user_id) else [],
            "customers": customers,
        })
    if not _owner_can_write(request, normalized_employee_user_id):
        return _json_response_error("只能由日志本人或CRM管理员修改", 403, "FORBIDDEN")
    employee = Employee.objects.filter(
        user_id=normalized_employee_user_id,
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).first()
    if employee is None:
        return _json_response_error("工作日志人员不存在、已离职或账号已停用", 400)
    try:
        data = _json_body(request)
        if "saveSection" in data:
            result = _save_work_log_section(request, employee, parsed_date, data)
        else:
            result = _save_work_log(request, employee, parsed_date, data)
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    if isinstance(result, JsonResponse):
        return result
    item, created, idempotent = result[:3]
    serialized = _serialize_work_log(request, _work_log_queryset().get(pk=item.pk))
    customers, _ = _work_log_customer_options(
        request,
        normalized_employee_user_id,
        parsed_date,
    )
    return JsonResponse({
        "ok": True,
        "created": created,
        "idempotent": idempotent,
        "savedDetailId": result[3] if len(result) > 3 else "",
        "revision": serialized["revision"],
        "item": serialized,
        "people": _work_log_people() if _owner_can_write(request, normalized_employee_user_id) else [],
        "customers": customers,
    }, status=201 if created else 200)


def _attachment_disk_path(stored_path: str) -> Path | None:
    root = Path(settings.MEDIA_ROOT).resolve()
    try:
        candidate = (root / str(stored_path or "")).resolve()
    except (OSError, RuntimeError):
        return None
    if candidate == root or root not in candidate.parents:
        return None
    return candidate


def _delete_attachment_file(stored_path: str) -> None:
    # Submitted/reviewed evidence must remain downloadable after a later edit.
    if stored_path and worklog_review.Event.objects.filter(snapshot__icontains=stored_path).exists():
        return
    disk_path = _attachment_disk_path(stored_path)
    if disk_path is None:
        logger.warning("Skipped unsafe CRM work-log attachment path: %r", stored_path)
        return
    try:
        if disk_path.is_file():
            disk_path.unlink()
    except OSError:
        logger.warning(
            "Failed to delete CRM work-log attachment file: %s",
            disk_path,
            exc_info=True,
        )


def _schedule_attachment_file_deletions(stored_paths) -> None:
    paths = tuple(dict.fromkeys(
        str(stored_path or "").strip()
        for stored_path in stored_paths or []
        if str(stored_path or "").strip()
    ))
    if not paths:
        return

    def delete_files_after_commit():
        for stored_path in paths:
            _delete_attachment_file(stored_path)

    transaction.on_commit(delete_files_after_commit)


def _validate_uploaded_files(uploaded_files) -> tuple[list[dict], int]:
    if not uploaded_files:
        raise WorkLogPayloadError("请选择要上传的附件")
    if len(uploaded_files) > WORK_LOG_ATTACHMENT_MAX_FILES_PER_REQUEST:
        raise WorkLogPayloadError(f"一次最多上传{WORK_LOG_ATTACHMENT_MAX_FILES_PER_REQUEST}个附件")
    normalized = []
    total_size = 0
    for uploaded in uploaded_files:
        size = int(getattr(uploaded, "size", 0) or 0)
        original_name = Path(str(getattr(uploaded, "name", "") or "工作日志附件")).name or "工作日志附件"
        original_name = original_name.replace("\r", "").replace("\n", "")[:255]
        extension = Path(original_name).suffix.lower()
        content_type = str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip().lower()
        if size <= 0:
            raise WorkLogPayloadError(f"附件「{original_name}」内容为空")
        if size > WORK_LOG_ATTACHMENT_MAX_SIZE:
            raise WorkLogPayloadError(f"附件「{original_name}」不能超过10MB")
        if extension not in WORK_LOG_ATTACHMENT_ALLOWED_EXTENSIONS:
            raise WorkLogPayloadError(f"附件「{original_name}」的文件类型不支持")
        if content_type and content_type not in WORK_LOG_ATTACHMENT_ALLOWED_CONTENT_TYPES:
            raise WorkLogPayloadError(f"附件「{original_name}」的文件类型不支持")
        total_size += size
        normalized.append({
            "uploaded": uploaded,
            "name": original_name,
            "extension": extension,
            "size": size,
            "content_type": content_type or mimetypes.guess_type(original_name)[0] or "application/octet-stream",
        })
    return normalized, total_size


def _validate_attachment_slot(visit_detail: CrmWorkLogVisitDetail | None, slot_key: str) -> None:
    if not slot_key:
        return
    if visit_detail is None:
        raise WorkLogPayloadError("产品附件必须关联拜访明细")
    allowed_slot_keys = set()
    for product in visit_detail.cooperation_products if isinstance(visit_detail.cooperation_products, list) else []:
        if not isinstance(product, dict):
            continue
        for key in ("slotKey", "slot_key", "id"):
            value = str(product.get(key) or "").strip()
            if value:
                allowed_slot_keys.add(value)
    if slot_key not in allowed_slot_keys:
        raise WorkLogPayloadError("产品附件槽位不存在或不属于该拜访明细")


@csrf_exempt
@require_http_methods(["GET", "POST"])
def work_log_attachments(request, employee_user_id: str, work_date: str):
    if not _current_user_id(request):
        return _json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    try:
        parsed_date = _parse_work_date(work_date)
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    work_log = CrmWorkLog.objects.filter(
        employee_user_id=str(employee_user_id or "").strip(),
        work_date=parsed_date,
    ).first()
    if work_log is None:
        return _json_response_error("请先保存工作日志，再上传附件", 404, "NOT_FOUND")
    if request.method == "GET":
        if not _can_view_work_log(request, work_log):
            return _json_response_error("当前账号无权查看该工作日志附件", 403, "FORBIDDEN")
        items = [
            _serialize_attachment(item)
            for item in CrmWorkLogAttachment.objects.select_related("work_log", "visit_detail").filter(work_log=work_log)
        ]
        return JsonResponse({"revision": str(work_log.revision), "items": items, "attachments": items})
    if not _owner_can_write(request, work_log.employee_user_id):
        return _json_response_error("只能由日志本人或CRM管理员上传附件", 403, "FORBIDDEN")
    uploaded_files = request.FILES.getlist("files") or request.FILES.getlist("file")
    try:
        normalized_files, incoming_size = _validate_uploaded_files(uploaded_files)
        requested_revision = _requested_revision(request.POST)
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    section = str(request.POST.get("section") or "other").strip() or "other"
    if not WORK_LOG_SECTION_RE.fullmatch(section):
        return _json_response_error("附件分组格式错误")
    visit_detail_id = str(request.POST.get("visitDetailId") or "").strip()
    slot_key = str(request.POST.get("slotKey") or "").strip()
    if slot_key and not WORK_LOG_SLOT_KEY_RE.fullmatch(slot_key):
        return _json_response_error("产品附件槽位格式错误")
    written_paths = []
    created_ids = []
    updated_revision = int(work_log.revision or 1)
    try:
        with transaction.atomic():
            locked = CrmWorkLog.objects.select_for_update().get(pk=work_log.pk)
            if requested_revision != int(locked.revision or 1):
                return _json_response_error(
                    "工作日志已被更新，请刷新后重试",
                    409,
                    "REVISION_CONFLICT",
                )
            visit_detail = None
            if visit_detail_id:
                visit_detail = CrmWorkLogVisitDetail.objects.select_for_update().filter(
                    work_log=locked,
                    detail_id=visit_detail_id,
                ).first()
                if visit_detail is None:
                    raise WorkLogPayloadError("附件对应的拜访明细不存在")
            _validate_attachment_slot(visit_detail, slot_key)
            existing = CrmWorkLogAttachment.objects.filter(work_log=locked)
            if existing.count() + len(normalized_files) > WORK_LOG_ATTACHMENT_MAX_FILES_PER_LOG:
                raise WorkLogPayloadError(f"每份工作日志最多保存{WORK_LOG_ATTACHMENT_MAX_FILES_PER_LOG}个附件")
            existing_size = existing.aggregate(total=Sum("file_size"))["total"] or 0
            if int(existing_size or 0) + incoming_size > WORK_LOG_ATTACHMENT_MAX_TOTAL_SIZE:
                raise WorkLogPayloadError("每份工作日志附件总大小不能超过100MB")
            user_bucket = hashlib.sha256(locked.employee_user_id.encode("utf-8")).hexdigest()[:16]
            relative_dir = Path(WORK_LOG_ATTACHMENT_DIR) / user_bucket / locked.work_date.isoformat()
            target_dir = Path(settings.MEDIA_ROOT) / relative_dir
            target_dir.mkdir(parents=True, exist_ok=True)
            for file_info in normalized_files:
                attachment_id = _new_id("worklog-file")
                relative_path = relative_dir / f"{uuid.uuid4().hex}{file_info['extension']}"
                disk_path = Path(settings.MEDIA_ROOT) / relative_path
                temporary_path = disk_path.with_name(f".{disk_path.name}.{uuid.uuid4().hex}.part")
                try:
                    with temporary_path.open("xb") as target:
                        for chunk in file_info["uploaded"].chunks():
                            target.write(chunk)
                    temporary_path.replace(disk_path)
                finally:
                    if temporary_path.exists():
                        temporary_path.unlink()
                written_paths.append(relative_path.as_posix())
                CrmWorkLogAttachment.objects.create(
                    attachment_id=attachment_id,
                    work_log=locked,
                    visit_detail=visit_detail,
                    section=section,
                    slot_key=slot_key,
                    original_name=file_info["name"],
                    stored_path=relative_path.as_posix(),
                    content_type=file_info["content_type"],
                    file_size=file_info["size"],
                    uploaded_by=_request_actor_user_id(request),
                )
                created_ids.append(attachment_id)
            locked.revision = int(locked.revision or 1) + 1
            locked.submitted_at = None
            locked.updated_by = _request_actor_user_id(request)
            locked.save(update_fields=["revision", "submitted_at", "updated_by", "updated_at"])
            updated_revision = int(locked.revision)
    except WorkLogPayloadError as exc:
        for stored_path in written_paths:
            _delete_attachment_file(stored_path)
        return _json_response_error(str(exc))
    except (OSError, RuntimeError, DatabaseError):
        for stored_path in written_paths:
            _delete_attachment_file(stored_path)
        return _json_response_error("工作日志附件保存失败", 500)
    items = list(
        CrmWorkLogAttachment.objects.select_related("work_log", "visit_detail")
        .filter(attachment_id__in=created_ids)
        .order_by("uploaded_at", "attachment_id")
    )
    all_items = list(
        CrmWorkLogAttachment.objects.select_related("work_log", "visit_detail")
        .filter(work_log_id=work_log.pk)
        .order_by("uploaded_at", "attachment_id")
    )
    return JsonResponse({
        "ok": True,
        "revision": str(updated_revision),
        "items": [_serialize_attachment(item) for item in items],
        "attachments": [_serialize_attachment(item) for item in all_items],
    }, status=201)


@csrf_exempt
@require_http_methods(["GET", "DELETE"])
def work_log_attachment_item(
    request,
    employee_user_id: str,
    work_date: str,
    attachment_id: str,
):
    if not _current_user_id(request):
        return _json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    try:
        parsed_date = _parse_work_date(work_date)
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    attachment = CrmWorkLogAttachment.objects.select_related("work_log", "visit_detail").filter(
        attachment_id=str(attachment_id or "").strip(),
        work_log__employee_user_id=str(employee_user_id or "").strip(),
        work_log__work_date=parsed_date,
    ).first()
    if attachment is None:
        return _json_response_error("工作日志附件不存在", 404, "NOT_FOUND")
    if request.method == "GET":
        if not _can_view_work_log(request, attachment.work_log):
            return _json_response_error("当前账号无权查看该工作日志附件", 403, "FORBIDDEN")
        disk_path = _attachment_disk_path(attachment.stored_path)
        if disk_path is None or not disk_path.is_file():
            return _json_response_error("工作日志附件文件不存在", 404, "NOT_FOUND")
        content_type = attachment.content_type or mimetypes.guess_type(attachment.original_name)[0] or "application/octet-stream"
        response = FileResponse(
            disk_path.open("rb"),
            as_attachment=True,
            filename=attachment.original_name,
            content_type=content_type,
        )
        response["Cache-Control"] = "private, no-store, no-transform"
        response["X-Content-Type-Options"] = "nosniff"
        return response
    if not _owner_can_write(request, attachment.work_log.employee_user_id):
        return _json_response_error("只能由日志本人或CRM管理员删除附件", 403, "FORBIDDEN")
    try:
        requested_revision = _requested_revision(_json_body(request))
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    stored_path = ""
    updated_revision = int(attachment.work_log.revision or 1)
    with transaction.atomic():
        locked_log = CrmWorkLog.objects.select_for_update().get(pk=attachment.work_log_id)
        if requested_revision != int(locked_log.revision or 1):
            return _json_response_error(
                "工作日志已被更新，请刷新后重试",
                409,
                "REVISION_CONFLICT",
            )
        locked = CrmWorkLogAttachment.objects.select_for_update().filter(
            pk=attachment.pk,
            work_log=locked_log,
        ).first()
        if locked is None:
            return _json_response_error("工作日志附件不存在", 404, "NOT_FOUND")
        stored_path = locked.stored_path
        locked.delete()
        locked_log.revision = int(locked_log.revision or 1) + 1
        locked_log.submitted_at = None
        locked_log.updated_by = _request_actor_user_id(request)
        locked_log.save(update_fields=["revision", "submitted_at", "updated_by", "updated_at"])
        updated_revision = int(locked_log.revision)
        _schedule_attachment_file_deletions([stored_path])
    items = [
        _serialize_attachment(item)
        for item in CrmWorkLogAttachment.objects.select_related("work_log", "visit_detail")
        .filter(work_log_id=attachment.work_log_id)
        .order_by("uploaded_at", "attachment_id")
    ]
    return JsonResponse({
        "ok": True,
        "deleted": True,
        "id": str(attachment_id),
        "revision": str(updated_revision),
        "items": items,
        "attachments": items,
    })


def _report_target_for_update(
    employee_user_id: str,
    work_date: date,
    target_user_id: str,
) -> CrmWorkLogReportTarget | None:
    return (
        CrmWorkLogReportTarget.objects.select_for_update()
        .select_related("work_log")
        .filter(
            work_log__employee_user_id=employee_user_id,
            work_log__work_date=work_date,
            work_log__submitted_at__isnull=False,
            target_user_id=target_user_id,
        )
        .first()
    )


def _validate_report_actor(request, target_user_id: str) -> JsonResponse | None:
    current_user_id = _current_user_id(request)
    if not current_user_id:
        return _json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    if not _has_work_log_sales_access(_request_context(request)):
        return _json_response_error("当前账号无权使用工作日志", 403, "FORBIDDEN")
    if current_user_id != str(target_user_id or "").strip():
        return _json_response_error("只能处理上报给本人的工作日志", 403, "FORBIDDEN")
    return None


@csrf_exempt
@require_http_methods(["POST"])
def work_log_report_read(
    request,
    employee_user_id: str,
    work_date: str,
    target_user_id: str,
):
    denied = _validate_report_actor(request, target_user_id)
    if denied is not None:
        return denied
    try:
        parsed_date = _parse_work_date(work_date)
        data = _json_body(request)
        requested_revision = _requested_revision(data, required=False)
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    with transaction.atomic():
        report = _report_target_for_update(
            str(employee_user_id or "").strip(),
            parsed_date,
            str(target_user_id or "").strip(),
        )
        if report is None:
            return _json_response_error("该工作日志没有上报给当前人员", 404, "NOT_FOUND")
        if (
            report.read_at is None
            and requested_revision
            and requested_revision != int(report.revision or 1)
        ):
            return _json_response_error(
                "上报处理记录已被更新，请刷新后重试",
                409,
                "REVISION_CONFLICT",
            )
        changed = report.read_at is None
        if report.read_at is None:
            report.read_at = timezone.now()
            report.revision = int(report.revision or 1) + 1
            report.save(update_fields=["read_at", "revision", "updated_at"])
    serialized = _serialize_report_target(report, _current_user_id(request))
    return JsonResponse({
        "ok": True,
        "idempotent": not changed,
        "revision": str(report.work_log.revision),
        "reportRevision": serialized["revision"],
        "item": serialized,
    })


@csrf_exempt
@require_http_methods(["POST"])
def work_log_owner_replies_read(request, employee_user_id: str, work_date: str):
    if not _current_user_id(request):
        return _json_response_error("登录状态已失效", 401, "UNAUTHORIZED")
    normalized_employee_user_id = str(employee_user_id or "").strip()
    try:
        parsed_date = _parse_work_date(work_date)
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    work_log = CrmWorkLog.objects.filter(
        employee_user_id=normalized_employee_user_id,
        work_date=parsed_date,
    ).first()
    if work_log is None:
        return _json_response_error("工作日志不存在", 404, "NOT_FOUND")
    if not _owner_can_write(request, normalized_employee_user_id):
        return _json_response_error("只能由日志本人或CRM管理员标记主管回复已读", 403, "FORBIDDEN")
    with transaction.atomic():
        targets = list(
            CrmWorkLogReportTarget.objects.select_for_update()
            .filter(
                work_log=work_log,
                owner_reply_read_at__isnull=True,
            )
            .exclude(reply="")
        )
        changed = bool(targets)
        if targets:
            now = timezone.now()
            for target in targets:
                target.owner_reply_read_at = now
                target.revision = int(target.revision or 1) + 1
                target.updated_at = now
            CrmWorkLogReportTarget.objects.bulk_update(
                targets,
                ["owner_reply_read_at", "revision", "updated_at"],
            )
    refreshed = list(
        CrmWorkLogReportTarget.objects.filter(work_log=work_log).order_by("created_at", "id")
    )
    items = [
        _serialize_report_target(
            target,
            _current_user_id(request),
            owner_can_read=True,
        )
        for target in refreshed
    ]
    return JsonResponse({
        "ok": True,
        "idempotent": not changed,
        "currentOwnerReplyUnread": any(item["ownerReplyUnread"] for item in items),
        "items": items,
    })


@csrf_exempt
@require_http_methods(["POST"])
def work_log_report_reply(
    request,
    employee_user_id: str,
    work_date: str,
    target_user_id: str,
):
    denied = _validate_report_actor(request, target_user_id)
    if denied is not None:
        return denied
    try:
        parsed_date = _parse_work_date(work_date)
        data = _json_body(request)
        requested_revision = _requested_revision(data)
        content = _text(data.get("content"), "回复内容", 20_000)
    except WorkLogPayloadError as exc:
        return _json_response_error(str(exc))
    if not content:
        return _json_response_error("请填写回复内容")
    with transaction.atomic():
        report = _report_target_for_update(
            str(employee_user_id or "").strip(),
            parsed_date,
            str(target_user_id or "").strip(),
        )
        if report is None:
            return _json_response_error("该工作日志没有上报给当前人员", 404, "NOT_FOUND")
        if requested_revision != int(report.revision or 1):
            if report.reply == content:
                serialized = _serialize_report_target(report, _current_user_id(request))
                return JsonResponse({
                    "ok": True,
                    "idempotent": True,
                    "revision": str(report.work_log.revision),
                    "reportRevision": serialized["revision"],
                    "item": serialized,
                })
            return _json_response_error(
                "上报处理记录已被更新，请刷新后重试",
                409,
                "REVISION_CONFLICT",
            )
        now = timezone.now()
        changed = report.reply != content
        if changed or report.read_at is None:
            report.reply = content
            report.replied_at = now
            if changed:
                report.owner_reply_read_at = None
            if report.read_at is None:
                report.read_at = now
            report.revision = int(report.revision or 1) + 1
            report.save(update_fields=[
                "reply", "replied_at", "owner_reply_read_at", "read_at", "revision", "updated_at",
            ])
    serialized = _serialize_report_target(report, _current_user_id(request))
    return JsonResponse({
        "ok": True,
        "idempotent": not changed,
        "revision": str(report.work_log.revision),
        "reportRevision": serialized["revision"],
        "item": serialized,
    })
