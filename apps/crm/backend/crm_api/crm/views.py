from __future__ import annotations

import re
import ipaddress
import logging
import math
import socket
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO, StringIO
import hashlib
import json
import mimetypes
import os
import threading
import time
import uuid
from collections import Counter
from copy import deepcopy
from datetime import date, datetime, timedelta, time as datetime_time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

from .visit_counting import daily_customer_visit_key, participant_query, serialize_visit_participants, visit_participants, visit_local_date, visit_local_time

import requests
from django.conf import settings
from django.core import signing
from django.core.exceptions import SuspiciousFileOperation, ValidationError
from django.core.management import call_command
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.db.models import Case, Count, F, IntegerField, Max, Min, Q, Sum, Value, When
from django.http import FileResponse, HttpResponse, JsonResponse
from django.utils._os import safe_join
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods
from .customer_aliases import CUSTOMER_ID_KEYS, normalize_customer_references, resolve_customer_id
from .customer_business_lock import LOCK_FIELDS as CUSTOMER_BUSINESS_LOCK_FIELDS, assert_business_info_unchanged, lock_payload
from .customer_personnel import (
    attach_customer_personnel, current_customer_personnel, customer_personnel_history_rows,
    effective_customer_scope_ids, personnel_snapshot, retain_customer_personnel, ensure_customer_owner_participant,
)
from .customer_registry import RegistryError, save_profile, serialize_profile
from .customer_territory_access import customer_territory_query, has_customer_territory_access, customer_territory_cache_scope
from .region_directory import get_snapshot as get_region_snapshot, normalize_names as normalize_region_names, province_query

from ..models import (
    CrmCustomer,
    CrmOrganizationSyncState,
    CrmCustomerCategory,
    CrmCustomerContact,
    CrmCustomerNameKey,
    CrmContract,
    CrmExpenseAllocation,
    CrmExpenseRecord,
    CrmInvoiceApplication,
    CrmPaymentRecord,
    CrmShipmentItem,
    CrmShipmentRecord,
    CrmConfigurationRevision,
    CrmAttendanceAbnormalRecord,
    CrmAttendanceAbnormalRecordHistory,
    CrmAttendanceAbnormalRemark,
    CrmAttendanceGroupMonthSetting,
    CrmAttendanceGroupSetting,
    CrmAttendanceGroupTemplate,
    CrmHistoryLog,
    CrmOpportunity,
    CrmOpportunityBoardDraft,
    CrmOpportunityCompetitor,
    CrmOpportunityIntegrator,
    CrmOpportunityStar,
    CrmOtherBusinessContributorYear,
    CrmOtherBusinessYear,
    CrmPermissionRule,
    CrmProcurementAnnouncement,
    CrmProcurementAnnouncementRecipient,
    CrmProcurementAnnouncementRuleEvaluation,
    CrmProcurementRuleSetting,
    CrmProcurementUserRule,
    CrmSalesOrgSetting,
    CrmVisit,
    Department,
    DepartmentEmployee,
    DingTalkAttendanceRecord,
    DingTalkLeaveRecord,
    Employee,
)
from ..procurement_credentials import ProcurementCredentialError, encrypt_api_key
from ..procurement_intelligence_sync import (
    DEFAULT_ENABLED as PROCUREMENT_DEFAULT_ENABLED,
    DEFAULT_KEYWORDS as PROCUREMENT_DEFAULT_KEYWORDS,
    RULE_KEYS as PROCUREMENT_RULE_KEYS,
    ProcurementReplayError,
    _acquire_procurement_write_lock,
    get_or_create_settings as get_or_create_procurement_settings,
    keyword_list as procurement_keyword_list,
    replay_archived_announcements_for_user,
)
from ..org.queries import (
    employee_search_metadata,
    build_department_tree,
    get_request_permission_user_id,
    request_can_manage_platform_settings,
    request_can_use_system_admin,
    request_is_system_admin,
    serialize_employee_profiles,
)
from ..auth.org_client import (
    AuthOrgClientError,
    build_auth_department_tree,
    get_auth_organization_snapshot,
)
from ..org.sync import refresh_auth_organization_snapshot, sync_auth_organization_snapshot
from .permissions import (
    CRM_CUSTOM_DEPARTMENT_ID_BASE,
    CRM_PERMISSION_ADMIN,
    CRM_PERMISSION_ATTENDANCE,
    CRM_PERMISSION_OPPORTUNITY,
    CRM_PERMISSION_SOLUTION,
    CRM_PERMISSION_USER,
    CRM_PERMISSION_LABELS,
    CRM_SCOPE_EMPLOYEE,
    build_crm_sales_org_scope,
    crm_sales_org_is_configured,
    ensure_crm_sales_org_departments_materialized,
    get_crm_sales_org_department_rows,
    get_crm_sales_org_department_rows_for_user_ids,
    get_crm_sales_org_related_users_by_province,
    get_crm_sales_org_setting_items,
    get_crm_sales_org_setting_items_for_department_ids,
    get_crm_sales_org_user_ids_for_department_ids,
    get_crm_enabled_department_ids,
    get_crm_enabled_department_order,
    get_crm_permission_user_ids,
    get_legacy_crm_enabled_department_ids,
    get_user_crm_scope,
    invalidate_crm_sales_org_scope_cache,
    list_crm_permission_rules,
    replace_crm_sales_org_settings,
    replace_crm_permission_rules,
    sort_departments_by_crm_order,
)
from ..dingtalk.client import DingTalkAPIError, _get_app_access_token
from ..product_catalog_client import (
    ProductCatalogError,
    fetch_product_catalog,
    fetch_product_image,
)
from .contract_pdf import build_contract_pdf
from .company_entity_client import (
    PlatformCompanyEntity, PlatformCompanyDirectoryError,
    error_response as company_directory_error_response,
    find_company_entity, get_company_entity, list_company_entities,
    serialize_company_entity as _serialize_company_entity,
)
from .dashboard import build_crm_dashboard_payload
from .mall_source import (
    MallOpportunityAmountError,
    MallSolutionProductsError,
    fetch_mall_opportunity_amounts,
    fetch_mall_solution_product,
    fetch_mall_solution_products,
)
from .solution_products import (
    normalize_solution_product,
    normalize_solution_product_records,
    solution_products_by_opportunity,
)
from product_catalog.image_cache import product_thumb_url
from product_catalog.models import CableProduct

logger = logging.getLogger(__name__)

try:
    import redis as redis_lib
except ImportError:  # Redis is optional; local process cache is used as a fallback.
    redis_lib = None


CRM_CUSTOMER_LIST_CACHE_TTL = int(os.getenv("CRM_CUSTOMER_LIST_CACHE_TTL", "600") or "600")
CRM_CUSTOMER_LIST_CACHE_PREFIX = "crm:customer:list"
CRM_CUSTOMER_LIST_VERSION_KEY = f"{CRM_CUSTOMER_LIST_CACHE_PREFIX}:version"
CRM_VISIT_LIST_CACHE_TTL = int(os.getenv("CRM_VISIT_LIST_CACHE_TTL", "600") or "600")
CRM_VISIT_LIST_CACHE_PREFIX = "crm:visit:list:v2"
CRM_VISIT_LIST_VERSION_KEY = f"{CRM_VISIT_LIST_CACHE_PREFIX}:version"
CRM_OPPORTUNITY_LIST_CACHE_PREFIX = "crm:opportunity:list"
CRM_OPPORTUNITY_LIST_VERSION_KEY = f"{CRM_OPPORTUNITY_LIST_CACHE_PREFIX}:version"
CRM_DIRECTORY_CACHE_TTL = int(os.getenv("CRM_DIRECTORY_CACHE_TTL", "300") or "300")
CRM_ATTENDANCE_CALENDAR_CACHE_TTL = int(os.getenv("CRM_ATTENDANCE_CALENDAR_CACHE_TTL", "300") or "300")
CRM_UNASSIGNED_DEPARTMENT_LABEL = "未分配部门"
CRM_ATTENDANCE_SCHEDULE_CACHE_TTL = int(os.getenv("CRM_ATTENDANCE_SCHEDULE_CACHE_TTL", "1800") or "1800")
CRM_TODAY_ATTENDANCE_SYNC_COOLDOWN = int(os.getenv("CRM_TODAY_ATTENDANCE_SYNC_COOLDOWN", "300") or "300")
CRM_USER_TODAY_ATTENDANCE_SYNC_COOLDOWN = int(os.getenv("CRM_USER_TODAY_ATTENDANCE_SYNC_COOLDOWN", "60") or "60")
CRM_ENTRY_WARMUP_COOLDOWN = int(os.getenv("CRM_ENTRY_WARMUP_COOLDOWN", "120") or "120")
CRM_CONTRACT_ATTACHMENT_DIR = "crm_opportunity_contracts"
CRM_CONTRACT_ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024
CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_REQUEST = 10
CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY = 30
CRM_CONTRACT_ATTACHMENT_MAX_TOTAL_SIZE = 100 * 1024 * 1024
CRM_CONTRACT_ATTACHMENT_ALLOWED_EXTENSIONS = {
    ".bmp", ".csv", ".doc", ".docx", ".gif", ".jpeg", ".jpg", ".pdf",
    ".png", ".ppt", ".pptx", ".rar", ".txt", ".webp", ".xls", ".xlsx", ".zip",
}
CRM_CONTRACT_ATTACHMENT_ALLOWED_CONTENT_TYPES = {
    "application/csv", "application/msword", "application/octet-stream", "application/pdf",
    "application/rtf", "application/vnd.ms-excel", "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/x-rar-compressed", "application/zip", "image/bmp", "image/gif",
    "image/jpeg", "image/png", "image/webp", "text/csv", "text/plain",
}
CRM_INVOICE_ATTACHMENT_DIR = "crm_invoice_applications"
CRM_PAYMENT_ATTACHMENT_DIR = "crm_payment_records"
CRM_EXPENSE_ATTACHMENT_DIR = "crm_expense_records"
CRM_SHIPMENT_ATTACHMENT_DIR = "crm_shipment_records"
CRM_EXPENSE_ATTACHMENT_MAX_FILES_PER_REQUEST = 10
CRM_EXPENSE_ATTACHMENT_MAX_FILES_PER_RECORD = 30
CRM_EXPENSE_ATTACHMENT_MAX_TOTAL_SIZE = 100 * 1024 * 1024
CRM_SHIPMENT_ATTACHMENT_MAX_FILES_PER_REQUEST = 10
CRM_SHIPMENT_ATTACHMENT_MAX_FILES_PER_RECORD = 30
CRM_SHIPMENT_ATTACHMENT_MAX_TOTAL_SIZE = 100 * 1024 * 1024
CRM_OTHER_BUSINESS_ATTACHMENT_DIR = "crm_other_business"
CRM_OTHER_BUSINESS_MIN_YEAR = 2000
CRM_OTHER_BUSINESS_MAX_YEAR = 2100
CRM_OTHER_BUSINESS_MONTH_FIELDS = tuple(
    (month, f"month_{month:02d}_amount") for month in range(1, 13)
)
CRM_OTHER_BUSINESS_TYPE_LABELS = dict(CrmOtherBusinessYear.BUSINESS_TYPE_CHOICES)
CRM_OTHER_BUSINESS_CONTRIBUTORS = (
    ("206514330527487610", "售后"),
    ("02451107558808", "淘宝"),
    ("0948391413839855", "外加工"),
    ("066417351920640805", "外贸"),
)
CRM_VISIT_PHOTO_MAX_DOWNLOAD_SIZE = int(os.getenv("CRM_VISIT_PHOTO_MAX_DOWNLOAD_SIZE", str(15 * 1024 * 1024)) or str(15 * 1024 * 1024))
CRM_VISIT_PHOTO_ALLOWED_HOST_SUFFIXES = tuple(
    item.strip().lower().lstrip(".")
    for item in os.getenv(
        "CRM_VISIT_PHOTO_ALLOWED_HOST_SUFFIXES",
        "dingtalk.com,dingtalkapps.com,aliyuncs.com,alicdn.com",
    ).split(",")
    if item.strip()
)
AMAP_REGEOCODE_URL = "https://restapi.amap.com/v3/geocode/regeo"
DINGTALK_ATTENDANCE_SCHEDULE_LIST_BY_USERS_URL = "https://oapi.dingtalk.com/topapi/attendance/schedule/listbyusers"
VALID_DINGTALK_ATTENDANCE_LABELS = {"Normal", "Late", "Early"}
CRM_ATTENDANCE_REQUIRED_SECONDS = 9 * 3600
CRM_ATTENDANCE_REVIEW_ROLE_FULL_ACCESS = "白名单"
CRM_ATTENDANCE_REVIEW_ROLE_ADMIN = "管理员"
CRM_ATTENDANCE_REVIEW_ROLE_REGION_MANAGER = "大厅主管"
CRM_ATTENDANCE_REVIEW_ROLE_GROUP_LEADER = "部门组长"
CRM_ATTENDANCE_REVIEW_LEVEL_ADMIN = 30
CRM_ATTENDANCE_REVIEW_LEVEL_REGION_MANAGER = 20
CRM_ATTENDANCE_REVIEW_LEVEL_GROUP_LEADER = 10
OPPORTUNITY_ORDER_TYPE_DEFAULT = "产品销售"
OPPORTUNITY_ORDER_TYPE_CHOICES = {"产品销售", "项目销售"}
OPPORTUNITY_ORDER_TYPE_ALIASES = {
    "产品业务": "产品销售",
    "集成业务": "项目销售",
    "产品订单": "产品销售",
    "集成订单": "项目销售",
}
OPPORTUNITY_INTEGRATION_WORK_TYPE_CHOICES = ["工程", "布线", "设备", "家具"]
OPPORTUNITY_INTEGRATION_WORK_TYPE_SET = set(OPPORTUNITY_INTEGRATION_WORK_TYPE_CHOICES)
OPPORTUNITY_INTEGRATION_WORK_TYPE_PRESETS = {
    ("工程", "设备", "家具"),
    ("工程", "设备"),
    ("工程", "家具"),
    ("布线", "设备"),
    ("布线", "家具"),
    ("工程",),
}
OPPORTUNITY_STAGE_RENAME_ALIASES = {
    "中标确认": "中标待签",
    "项目待审": "待审合同",
    "项目签订": "已签合同",
}
OPPORTUNITY_STAGE_ALIASES = {
    "线索池": "采购预公告池",
    "商机线索池": "采购预公告池",
    "中标项目池": "采购结果池",
    **OPPORTUNITY_STAGE_RENAME_ALIASES,
}
OPPORTUNITY_STATUS_ACTIVE = "进行中"
OPPORTUNITY_STATUS_FAILED = "失败/放弃"
OPPORTUNITY_STATUS_CHOICES = {OPPORTUNITY_STATUS_ACTIVE, OPPORTUNITY_STATUS_FAILED}
OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER = ["在跟线索", "确认商机", "方案渗透", "标前准备", "挂网投标", "中标待签", "待审合同", "已签合同"]
OPPORTUNITY_PRE_SUCCESS_STAGES = set(OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER[:5])
OPPORTUNITY_BOARD_CREATE_STAGES = OPPORTUNITY_PRE_SUCCESS_STAGES | {"中标待签"}
OPPORTUNITY_BID_INFO_STAGES = {"方案渗透", "标前准备", "挂网投标"}
OPPORTUNITY_SUCCESS_STAGES = set(OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER[5:])
OPPORTUNITY_SYSTEM_STAGE_ORDER = ["采购预公告池", "采购结果池"]
OPPORTUNITY_SYSTEM_STAGES = set(OPPORTUNITY_SYSTEM_STAGE_ORDER)
OPPORTUNITY_STAGE_CHOICES = set(OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER) | OPPORTUNITY_SYSTEM_STAGES
CRM_PROCUREMENT_POOL_INITIAL_LIMIT = int(os.getenv("CRM_PROCUREMENT_POOL_INITIAL_LIMIT", "120") or "120")
CRM_PROCUREMENT_POOL_PAGE_LIMIT = int(os.getenv("CRM_PROCUREMENT_POOL_PAGE_LIMIT", "120") or "120")
OPPORTUNITY_PROJECT_SITUATION_CHOICES = {"主动项目", "被动项目"}
OPPORTUNITY_BID_CONTROL_LEVEL_CHOICES = {"强控标", "普通", "弱控标"}
OPPORTUNITY_BID_SCORE_LEVEL_CHOICES = {"强", "中", "弱"}
OPPORTUNITY_CABLE_INCLUDED_CHOICES = {"有需求", "无需求"}
OPPORTUNITY_CABLE_INCLUDED_ALIASES = {
    "包含": "有需求",
    "不包含": "无需求",
}
OPPORTUNITY_CABLE_PARTICIPATABLE_CHOICES = {"可以", "不可以"}
OPPORTUNITY_CONTRACT_TYPE_CHOICES = {"标准合同", "非标合同"}
OPPORTUNITY_CONTRACT_TYPE_ALIASES = {
    "标准合同（改）": "标准合同",
    "标准微调合同": "标准合同",
}
OPPORTUNITY_CONTRACT_TEMPLATE_MODE_CHOICES = {"template", "modified"}
OPPORTUNITY_CONTRACT_PRODUCT_TYPES = {"标准产品", "定制产品"}
OPPORTUNITY_CONTRACT_PAYMENT_MODES = {"standard", "manual"}
OPPORTUNITY_CONTRACT_DETAIL_MAX_PRODUCT_LINES = 100
OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT = Decimal("999999999999.99")
CRM_CONTRACT_WORKFLOW_STAGES = ("合同", "拆单")
CRM_CONTRACT_MAX_SPLIT_PRODUCT_LINES = 300
CRM_CONTRACT_SOURCE_CHOICES = {"直接新增", "绑定商机"}
OPPORTUNITY_AUXILIARY_EXPENSE_ROWS = (
    ("transport", "运输费用"),
    ("unloading", "卸货费用"),
    ("upstairs", "搬楼费用"),
    ("installation", "安装费用"),
    ("onsiteDebug", "上门调试费用"),
)
OPPORTUNITY_AUXILIARY_EXPENSE_NAMES = dict(OPPORTUNITY_AUXILIARY_EXPENSE_ROWS)
OPPORTUNITY_AUXILIARY_EXPENSE_PAYERS = {"", "客户承担", "我方承担", "费用暂不确定", "不涉及"}
CUSTOMER_REFERENCE_ONLY_FIELDS = [
    "address_scope", "country_code", "country_name", "country_revision",
    *CUSTOMER_BUSINESS_LOCK_FIELDS,
    "province_code", "city_code", "district", "district_code", "region_revision",
    "tax_number", "bank_name", "bank_account", "business_address", "business_phone",
    "customer_id",
    "name",
    "category_level1",
    "category_level2",
    "category_level1_id",
    "category_level2_id",
    "province",
    "city",
    "address",
    "owner",
    "owner_user_id",
    "participants",
    "participant_user_ids",
    "deleted_at",
]
_LOCAL_CACHE: dict[str, tuple[float, str]] = {}
_LOCAL_CACHE_VERSION = 1
_LOCAL_CACHE_VERSIONS: dict[str, int] = {}
_CUSTOMER_DEDUPE_INDEX_CACHE: dict[str, object] = {"version": None, "items": []}
_CRM_UNASSIGNED_USERS_CACHE: dict[str, object] = {"version": None, "user_ids": set()}
_CRM_ENTRY_WARMUP_STATE: dict[str, float] = {}
_CRM_ENTRY_WARMUP_LOCK = threading.Lock()
_CRM_TODAY_ATTENDANCE_SYNC_LOCK = threading.Lock()
_REDIS_CLIENT = None
_REDIS_RETRY_AT = 0.0
URL_PATTERN = re.compile(r"https?://")
CRM_VISIT_PHOTO_SIGNING_SALT = "crm.visit-photo.v1"
CRM_CONTRACT_PDF_PREVIEW_SIGNING_SALT = "crm.contract-pdf-preview.v1"
CRM_CONTRACT_PDF_PREVIEW_MAX_AGE = 10 * 60
CRM_CONFIGURATION_PERMISSIONS = "permissions"
CRM_CONFIGURATION_SALES_ORG = "sales-org"
CRM_CONFIGURATION_ATTENDANCE_GROUPS = "attendance-groups"
CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES = "attendance-group-templates"
CRM_CONFIGURATION_REGIONS = "regions"
CRM_CONFIGURATION_CUSTOMER_CATEGORIES = "customer-categories"


def _body(request) -> dict:
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return normalize_customer_references(data) if isinstance(data, dict) else {}


def _queryset_revision(queryset) -> str:
    values = queryset.aggregate(row_count=Count("pk"), latest_updated_at=Max("updated_at"))
    latest = values.get("latest_updated_at")
    raw = f"{int(values.get('row_count') or 0)}:{latest.isoformat() if latest else ''}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _configuration_revision_value(key: str) -> str:
    state, _ = CrmConfigurationRevision.objects.get_or_create(key=key, defaults={"revision": 1})
    return str(int(state.revision or 1))


def _lock_configuration_revision(data: dict, key: str, label: str):
    expected = str(data.get("revision") or "").strip()
    state, _ = CrmConfigurationRevision.objects.select_for_update().get_or_create(
        key=key,
        defaults={"revision": 1},
    )
    current_revision = str(int(state.revision or 1))
    if not expected:
        return None, JsonResponse({
            "error": f"缺少{label}版本，请刷新后重新编辑",
            "code": "REVISION_REQUIRED",
            "revision": current_revision,
        }, status=400)
    if expected != current_revision:
        return None, JsonResponse({
            "error": f"{label}已被其他人修改，请刷新后重新编辑",
            "code": "REVISION_CONFLICT",
            "revision": current_revision,
        }, status=409)
    return state, None


def _advance_configuration_revision(state: CrmConfigurationRevision) -> str:
    state.revision = max(1, int(state.revision or 1)) + 1
    state.save(update_fields=["revision", "updated_at"])
    return str(state.revision)


def _org_revision_conflict(data: dict, current_revision) -> JsonResponse | None:
    expected = str(data.get("orgRevision") or "").strip()
    current = str(current_revision if current_revision is not None else "").strip()
    if not expected:
        return JsonResponse({
            "error": "缺少组织架构版本，请重新打开选择窗口后再保存",
            "code": "ORG_REVISION_REQUIRED",
            "orgRevision": current,
        }, status=400)
    if not current or expected != current:
        return JsonResponse({
            "error": "组织架构已发生变化，请重新打开选择窗口后再保存",
            "code": "ORG_REVISION_CONFLICT",
            "orgRevision": current,
        }, status=409)
    return None


def _record_revision_conflict(data: dict, item, label: str) -> JsonResponse | None:
    expected_text = str(data.get("updatedAt") or data.get("updated_at") or "").strip()
    if not expected_text or not getattr(item, "updated_at", None):
        return None
    expected = parse_datetime(expected_text)
    actual = item.updated_at
    if expected is not None and timezone.is_naive(expected):
        expected = timezone.make_aware(expected, timezone.get_current_timezone())
    matches = expected == actual if expected is not None else expected_text == actual.isoformat()
    if matches:
        return None
    return JsonResponse({
        "error": f"{label}已被其他人修改，请刷新后重新编辑",
        "code": "REVISION_CONFLICT",
        "updatedAt": actual.isoformat(),
    }, status=409)


def _model_field_validation(item, label: str) -> JsonResponse | None:
    try:
        item.full_clean(validate_unique=False, validate_constraints=False)
    except ValidationError as exc:
        messages = [str(message) for message in exc.messages if str(message).strip()]
        return JsonResponse({"error": f"{label}字段不合法：{'；'.join(messages)}"}, status=400)
    return None


def _parse_crm_datetime_text(value: str):
    normalized = str(value or "").strip()
    if not normalized:
        return None
    try:
        parsed = parse_datetime(normalized.replace(" ", "T", 1))
    except ValueError:
        parsed = None
    if parsed is not None:
        return parsed
    for pattern in ("%Y-%m-%d", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(normalized, pattern)
        except ValueError:
            continue
    return None


def _validate_crm_date_text(value: str, label: str, *, month_only: bool = False) -> JsonResponse | None:
    normalized = str(value or "").strip()
    if not normalized:
        return None
    if month_only:
        valid = bool(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", normalized))
    else:
        try:
            datetime.strptime(normalized, "%Y-%m-%d")
            valid = True
        except ValueError:
            valid = False
    return None if valid else JsonResponse({"error": f"{label}格式不正确"}, status=400)


def _first_url(value: str) -> str:
    text = str(value or "").strip()
    match = URL_PATTERN.search(text)
    if not match:
        return ""
    next_match = URL_PATTERN.search(text, match.end())
    candidate = text[match.start():next_match.start() if next_match else len(text)].strip().rstrip(",，")
    if "{" not in candidate and "," in candidate:
        candidate = candidate.split(",", 1)[0].strip()
    return candidate.strip().strip("\"'")


def _list(value):
    return value if isinstance(value, list) else []


def _dict(value):
    return value if isinstance(value, dict) else {}


def _str(data, key, default=""):
    value = data.get(key, default)
    if value is None:
        return ""
    return resolve_customer_id(value) if key in CUSTOMER_ID_KEYS else str(value)


def _normalize_opportunity_order_type(value, default=OPPORTUNITY_ORDER_TYPE_DEFAULT):
    normalized = str(value or "").strip()
    if not normalized:
        return default
    normalized = OPPORTUNITY_ORDER_TYPE_ALIASES.get(normalized, normalized)
    return normalized if normalized in OPPORTUNITY_ORDER_TYPE_CHOICES else default


def _normalize_opportunity_integration_work_types(value) -> list[str]:
    if isinstance(value, str):
        raw_values = re.split(r"[,，、\s]+", value)
    elif isinstance(value, list):
        raw_values = value
    else:
        raw_values = []
    selected = {
        str(item or "").strip()
        for item in raw_values
        if str(item or "").strip() in OPPORTUNITY_INTEGRATION_WORK_TYPE_SET
    }
    return [item for item in OPPORTUNITY_INTEGRATION_WORK_TYPE_CHOICES if item in selected]


def _normalize_opportunity_auxiliary_expense_budget(value, name: str, *, strict: bool) -> str:
    if value is None:
        return ""
    normalized = str(value).strip()
    if not normalized:
        return ""
    if not re.fullmatch(r"\d+(?:\.\d+)?", normalized):
        if strict:
            raise ValueError(f"{name}预算必须是非负数")
        return ""
    try:
        decimal_value = Decimal(normalized)
    except (InvalidOperation, ValueError, TypeError):
        if strict:
            raise ValueError(f"{name}预算必须是非负数")
        return ""
    if not decimal_value.is_finite() or decimal_value < 0:
        if strict:
            raise ValueError(f"{name}预算必须是非负数")
        return ""
    decimal_places = max(0, -decimal_value.normalize().as_tuple().exponent)
    if decimal_places > 2:
        if strict:
            raise ValueError(f"{name}预算最多保留两位小数")
        decimal_value = decimal_value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    formatted = format(decimal_value, "f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return formatted or "0"


def _normalize_opportunity_auxiliary_expense_estimate(value, name: str, key: str, *, strict: bool) -> dict:
    if value in (None, ""):
        return {}
    if not isinstance(value, dict):
        if strict:
            raise ValueError(f"{name}估算格式不正确")
        return {}

    allowed_fields = {
        "mode", "amount", "formula", "distance", "unitPrice", "travelFee",
        "totalVolume", "totalWeight", "serviceSubtotal", "lines",
    }
    unknown_fields = sorted(set(value) - allowed_fields)
    if unknown_fields:
        if strict:
            raise ValueError(f"{name}估算包含不支持的字段：{'、'.join(unknown_fields)}")
        value = {field: field_value for field, field_value in value.items() if field in allowed_fields}

    def normalize_number(raw_value, label: str, *, decimal_places: int = 6):
        if raw_value in (None, ""):
            return ""
        if isinstance(raw_value, bool):
            if strict:
                raise ValueError(f"{label}必须是非负数")
            return ""
        try:
            number = Decimal(str(raw_value).strip())
        except (InvalidOperation, ValueError, TypeError):
            if strict:
                raise ValueError(f"{label}必须是非负数")
            return ""
        if not number.is_finite() or number < 0 or number > OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT:
            if strict:
                raise ValueError(f"{label}超出允许范围")
            return ""
        precision = max(0, -number.normalize().as_tuple().exponent)
        if precision > decimal_places:
            if strict:
                raise ValueError(f"{label}最多保留{decimal_places}位小数")
            number = number.quantize(Decimal(1).scaleb(-decimal_places), rounding=ROUND_HALF_UP)
        return float(number)

    mode_aliases = {
        "unload": "unloading",
        "stairs": "upstairs",
        "install": "installation",
        "debug": "onsiteDebug",
    }
    raw_mode = str(value.get("mode") or key).strip()
    mode = mode_aliases.get(raw_mode, raw_mode)
    if mode != key:
        if strict:
            raise ValueError(f"{name}估算类型不匹配")
        mode = key

    formula_value = value.get("formula")
    if isinstance(formula_value, (dict, list)):
        if strict:
            raise ValueError(f"{name}估算公式格式不正确")
        formula = ""
    else:
        formula = str(formula_value or "").strip()
        if len(formula) > 5000:
            if strict:
                raise ValueError(f"{name}估算公式不能超过5000个字符")
            formula = formula[:5000]

    raw_lines = value.get("lines", {})
    if not isinstance(raw_lines, dict):
        if strict:
            raise ValueError(f"{name}逐产品费用估算格式不正确")
        raw_lines = {}
    if len(raw_lines) > OPPORTUNITY_CONTRACT_DETAIL_MAX_PRODUCT_LINES:
        if strict:
            raise ValueError(f"{name}逐产品费用估算最多{OPPORTUNITY_CONTRACT_DETAIL_MAX_PRODUCT_LINES}条")
        raw_lines = dict(list(raw_lines.items())[:OPPORTUNITY_CONTRACT_DETAIL_MAX_PRODUCT_LINES])

    normalized_lines = {}
    line_fields = {"volume", "weight", "serviceUnitPrice", "quantity"}
    for raw_line_id, raw_line in raw_lines.items():
        line_id = str(raw_line_id or "").strip()
        if not line_id or len(line_id) > 128 or not isinstance(raw_line, dict):
            if strict:
                raise ValueError(f"{name}逐产品费用估算格式不正确")
            continue
        unknown_line_fields = sorted(set(raw_line) - line_fields)
        if unknown_line_fields:
            if strict:
                raise ValueError(f"{name}逐产品费用估算包含不支持的字段：{'、'.join(unknown_line_fields)}")
            raw_line = {
                field: field_value
                for field, field_value in raw_line.items()
                if field in line_fields
            }
        normalized_lines[line_id] = {
            field: normalize_number(
                raw_line.get(field),
                f"{name}逐产品费用估算{field}",
            )
            for field in line_fields
        }

    return {
        "mode": mode,
        "amount": normalize_number(value.get("amount"), f"{name}估算金额", decimal_places=2),
        "formula": formula,
        "distance": normalize_number(value.get("distance"), f"{name}运输距离"),
        "unitPrice": normalize_number(value.get("unitPrice"), f"{name}估算单价"),
        "travelFee": normalize_number(value.get("travelFee"), f"{name}差旅费", decimal_places=2),
        "totalVolume": normalize_number(value.get("totalVolume"), f"{name}总体积"),
        "totalWeight": normalize_number(value.get("totalWeight"), f"{name}总重量"),
        "serviceSubtotal": normalize_number(value.get("serviceSubtotal"), f"{name}服务费小计", decimal_places=2),
        "lines": normalized_lines,
    }


def _normalize_opportunity_auxiliary_expenses(value, *, strict: bool = False) -> list[dict]:
    if value is None or value == "":
        raw_rows = []
    elif isinstance(value, list):
        raw_rows = value
    elif strict:
        raise ValueError("辅助费用信息格式不正确")
    else:
        raw_rows = []

    rows_by_key = {}
    for raw_row in raw_rows:
        if not isinstance(raw_row, dict):
            if strict:
                raise ValueError("辅助费用信息格式不正确")
            continue
        key = str(raw_row.get("key") or "").strip()
        name = OPPORTUNITY_AUXILIARY_EXPENSE_NAMES.get(key)
        if not name:
            if strict:
                raise ValueError("辅助费用项目不合法")
            continue
        if key in rows_by_key:
            if strict:
                raise ValueError(f"{name}不能重复")
            continue

        payer = "客户承担" if "payer" not in raw_row else str(raw_row.get("payer") or "").strip()
        if payer == "暂未确定":
            if strict:
                raise ValueError(f"{name}承担方不合法")
            payer = ""
        if payer not in OPPORTUNITY_AUXILIARY_EXPENSE_PAYERS:
            if strict:
                raise ValueError(f"{name}承担方不合法")
            payer = ""

        note_value = raw_row.get("note")
        if isinstance(note_value, (dict, list)):
            if strict:
                raise ValueError(f"{name}说明/计算公式格式不正确")
            note = ""
        else:
            note = str(note_value or "").strip()

        normalized_row = {
            "key": key,
            "name": name,
            "payer": payer,
            "budget": _normalize_opportunity_auxiliary_expense_budget(
                raw_row.get("budget"),
                name,
                strict=strict,
            ),
            "note": note,
        }
        if "estimate" in raw_row:
            normalized_row["estimate"] = _normalize_opportunity_auxiliary_expense_estimate(
                raw_row.get("estimate"),
                name,
                key,
                strict=strict,
            )
        rows_by_key[key] = normalized_row

    return [
        rows_by_key.get(key, {
            "key": key,
            "name": name,
            "payer": "客户承担",
            "budget": "",
            "note": "",
        })
        for key, name in OPPORTUNITY_AUXILIARY_EXPENSE_ROWS
    ]


def _opportunity_contract_details_default() -> dict:
    return {
        "contractNo": "",
        "buyerType": "终端用户",
        "buyerSourceId": "",
        "buyerName": "",
        "buyerBusinessInfo": {
            "name": "",
            "taxNumber": "",
            "bankName": "",
            "bankAccount": "",
            "address": "",
            "phone": "",
        },
        "sellerBusinessInfo": {
            "name": "",
            "taxNumber": "",
            "bankName": "",
            "bankAccount": "",
            "address": "",
            "phone": "",
        },
        "warrantyStatus": "",
        "warrantyYears": "",
        "amountUppercase": "",
        "amountUppercaseReviewed": False,
        "templateMode": "template",
        "sectionOverrides": {},
        "attachments": [],
        "productLines": [],
        "payment": {
            "mode": "standard",
            "advancePercent": 30,
            "manualTerm": "",
        },
        "delivery": {
            "date": "",
            "standardLeadDays": "",
            "leadTimeText": "",
            "packageRequirement": "",
            "transportRequirement": "",
            "address": "",
            "consignee": "",
            "phone": "",
        },
        "clauses": {
            "quality": "",
            "invoice": "",
            "custodySignoff": "",
            "ownershipTransfer": "",
            "breach": "",
            "forceMajeure": "",
            "dispute": "",
            "other": "",
        },
        "internal": {
            "reviewNote": "",
        },
    }


def _normalize_contract_detail_object(value, label: str, *, strict: bool) -> dict:
    if value in (None, ""):
        return {}
    if isinstance(value, dict):
        return value
    if strict:
        raise ValueError(f"{label}格式不正确")
    return {}


def _reject_contract_detail_unknown_keys(value: dict, allowed: set[str], label: str, *, strict: bool) -> None:
    if not strict:
        return
    unknown = sorted(str(key) for key in value if key not in allowed)
    if unknown:
        raise ValueError(f"{label}包含不支持的字段：{'、'.join(unknown)}")


def _normalize_contract_detail_text(value, label: str, max_length: int, *, strict: bool) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        if strict:
            raise ValueError(f"{label}格式不正确")
        if isinstance(value, (dict, list, tuple, set, bool)):
            return ""
        value = str(value)
    normalized = value.strip()
    if len(normalized) > max_length:
        if strict:
            raise ValueError(f"{label}不能超过{max_length}个字符")
        return normalized[:max_length]
    return normalized


def _normalize_contract_number_text(value, *, strict: bool) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        if strict:
            raise ValueError("合同编号格式不正确")
        if isinstance(value, (dict, list, tuple, set, bool)):
            return ""
        value = str(value)
    if len(value) > 128:
        if strict:
            raise ValueError("合同编号不能超过128个字符")
        return value[:128]
    return value


def _normalize_contract_business_info(value, label: str, *, strict: bool) -> dict:
    raw = _normalize_contract_detail_object(value, label, strict=strict)
    allowed_fields = {
        "name",
        "taxNumber",
        "bankName",
        "bankAccount",
        "address",
        "phone",
    }
    _reject_contract_detail_unknown_keys(raw, allowed_fields, label, strict=strict)
    limits = {
        "name": 255,
        "taxNumber": 64,
        "bankName": 255,
        "bankAccount": 64,
        "address": 512,
        "phone": 64,
    }
    return {
        key: _normalize_contract_detail_text(
            raw.get(key),
            f"{label}{key}",
            max_length,
            strict=strict,
        )
        for key, max_length in limits.items()
    }


def _normalize_contract_detail_number(
    value,
    label: str,
    *,
    strict: bool,
    maximum: Decimal,
    decimal_places: int = 2,
    integer: bool = False,
    allow_negative: bool = False,
):
    if value in (None, ""):
        return ""
    if isinstance(value, bool):
        if strict:
            raise ValueError(f"{label}必须是数字")
        return ""
    try:
        number = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        if strict:
            raise ValueError(f"{label}必须是数字")
        return ""
    if not number.is_finite() or (not allow_negative and number < 0) or abs(number) > maximum:
        if strict:
            raise ValueError(f"{label}超出允许范围")
        return ""
    if integer and number != number.to_integral_value():
        if strict:
            raise ValueError(f"{label}必须是整数")
        number = number.to_integral_value(rounding=ROUND_HALF_UP)
    precision = max(0, -number.normalize().as_tuple().exponent)
    if not integer and precision > decimal_places:
        if strict:
            raise ValueError(f"{label}最多保留{decimal_places}位小数")
        number = number.quantize(Decimal(1).scaleb(-decimal_places), rounding=ROUND_HALF_UP)
    if integer:
        return int(number)
    return float(number)


def _normalize_contract_detail_attachment_files(value, label: str, *, strict: bool) -> list[dict]:
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        if strict:
            raise ValueError(f"{label}必须是附件对象数组")
        return []
    if len(value) > CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY:
        if strict:
            raise ValueError(f"{label}最多{CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY}个")
        value = value[:CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY]

    allowed_fields = {"id", "name", "path", "size", "uploadedAt", "uploadedBy"}
    normalized = []
    seen_paths = set()
    total_size = 0
    for index, raw_item in enumerate(value, start=1):
        item_label = f"{label}第{index}个文件"
        if not isinstance(raw_item, dict):
            if strict:
                raise ValueError(f"{item_label}格式不正确")
            continue
        _reject_contract_detail_unknown_keys(raw_item, allowed_fields, item_label, strict=strict)
        item = _normalize_contract_attachment_item(raw_item)
        if not item:
            if strict:
                raise ValueError(f"{item_label}缺少文件路径")
            continue
        normalized_path = _contract_attachment_path_key(item.get("path"))
        if not normalized_path:
            if strict:
                raise ValueError(f"{item_label}路径不合法")
            continue
        extension = Path(normalized_path).suffix.lower()
        if extension not in CRM_CONTRACT_ATTACHMENT_ALLOWED_EXTENSIONS:
            if strict:
                raise ValueError(f"{item_label}类型不支持")
            continue
        size = min(max(0, int(item.get("size") or 0)), CRM_CONTRACT_ATTACHMENT_MAX_SIZE)
        if strict and int(item.get("size") or 0) > CRM_CONTRACT_ATTACHMENT_MAX_SIZE:
            raise ValueError(f"{item_label}不能超过10MB")
        if normalized_path in seen_paths:
            continue
        seen_paths.add(normalized_path)
        total_size += size
        if total_size > CRM_CONTRACT_ATTACHMENT_MAX_TOTAL_SIZE:
            if strict:
                raise ValueError("合同定制附件总容量不能超过100MB")
            break
        raw_id = str(item.get("id") or "").strip()
        safe_id = raw_id if re.fullmatch(r"[A-Za-z0-9._-]{1,128}", raw_id) else _contract_attachment_id_for_text(normalized_path)
        raw_name = str(item.get("name") or Path(normalized_path).name).replace("\\", "/")
        normalized.append({
            "id": safe_id,
            "name": (Path(raw_name).name or Path(normalized_path).name or "合同文件")[:255],
            "path": normalized_path,
            "size": size,
            "uploadedAt": str(item.get("uploadedAt") or "").strip()[:64],
            "uploadedBy": str(item.get("uploadedBy") or "").strip()[:128],
        })
    return normalized


def _normalize_contract_finance_records(value, label: str, *, kind: str, strict: bool = False) -> list[dict]:
    """Normalize contract-level payment/invoice records stored in details JSON."""
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        if strict:
            raise ValueError(f"{label}必须是记录数组")
        return []
    if len(value) > 200:
        if strict:
            raise ValueError(f"{label}最多200条")
        value = value[:200]

    statuses = {
        "payment": {"待财务登记", "待商务确认", "已完成"},
        "invoice": {"待财务开票", "待商务交接", "已完成"},
    }.get(kind, {"待处理", "处理中", "已完成"})
    allowed_fields = {
        "id", "amount", "date", "number", "method", "type", "taxRate",
        "status", "note", "createdAt", "updatedAt",
    }
    normalized = []
    seen_ids = set()
    for index, raw_item in enumerate(value, start=1):
        item_label = f"{label}第{index}条"
        if not isinstance(raw_item, dict):
            if strict:
                raise ValueError(f"{item_label}格式不正确")
            continue
        _reject_contract_detail_unknown_keys(raw_item, allowed_fields, item_label, strict=strict)
        record_id = _normalize_contract_detail_text(raw_item.get("id"), f"{item_label}ID", 64, strict=strict)
        if not record_id:
            record_id = _id("payment" if kind == "payment" else "invoice")
        if record_id in seen_ids:
            if strict:
                raise ValueError(f"{item_label}ID不能重复")
            continue
        seen_ids.add(record_id)
        raw_status = _normalize_contract_detail_text(raw_item.get("status"), f"{item_label}状态", 32, strict=strict)
        status = raw_status if raw_status in statuses else ("待财务登记" if kind == "payment" else "待财务开票")
        if raw_status and raw_status not in statuses and strict:
            raise ValueError(f"{item_label}状态不合法")
        amount = _normalize_contract_detail_number(
            raw_item.get("amount"),
            f"{item_label}金额",
            strict=strict,
            maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT,
        )
        tax_rate = _normalize_contract_detail_number(
            raw_item.get("taxRate", 13),
            f"{item_label}税率",
            strict=strict,
            maximum=Decimal("100"),
        )
        normalized.append({
            "id": record_id,
            "amount": amount,
            "date": _normalize_contract_detail_text(raw_item.get("date"), f"{item_label}日期", 32, strict=strict),
            "number": _normalize_contract_detail_text(raw_item.get("number"), f"{item_label}编号", 128, strict=strict),
            "method": _normalize_contract_detail_text(raw_item.get("method"), f"{item_label}收款方式", 64, strict=strict),
            "type": _normalize_contract_detail_text(raw_item.get("type"), f"{item_label}发票类型", 64, strict=strict),
            "taxRate": 13 if tax_rate == "" else tax_rate,
            "status": status,
            "note": _normalize_contract_detail_text(raw_item.get("note"), f"{item_label}说明", 2000, strict=strict),
            "createdAt": _normalize_contract_detail_text(raw_item.get("createdAt"), f"{item_label}创建时间", 64, strict=strict),
            "updatedAt": _normalize_contract_detail_text(raw_item.get("updatedAt"), f"{item_label}更新时间", 64, strict=strict),
        })
    return normalized


def _normalize_opportunity_contract_details(value, *, strict: bool = False) -> dict:
    raw = _normalize_contract_detail_object(value, "合同明细", strict=strict)
    _reject_contract_detail_unknown_keys(
        raw,
        {"contractNo", "buyerType", "buyerSourceId", "buyerName", "buyerBusinessInfo", "sellerBusinessInfo", "warrantyStatus", "warrantyYears", "amountUppercase", "amountUppercaseReviewed", "templateMode", "sectionOverrides", "attachments", "productLines", "payment", "delivery", "clauses", "internal", "finance"},
        "合同明细",
        strict=strict,
    )
    normalized = _opportunity_contract_details_default()
    normalized["contractNo"] = _normalize_contract_number_text(raw.get("contractNo"), strict=strict)
    normalized["buyerType"] = _normalize_contract_detail_text(
        raw.get("buyerType") or "终端用户",
        "甲方来源",
        16,
        strict=strict,
    )
    if normalized["buyerType"] not in {"终端用户", "经销商", "其他"}:
        if strict:
            raise ValueError("甲方来源格式不正确")
        normalized["buyerType"] = "终端用户"
    normalized["buyerSourceId"] = _normalize_contract_detail_text(
        raw.get("buyerSourceId"),
        "甲方来源客户编号",
        64,
        strict=strict,
    )
    normalized["buyerName"] = _normalize_contract_detail_text(
        raw.get("buyerName"),
        "甲方名称",
        255,
        strict=strict,
    )
    normalized["buyerBusinessInfo"] = _normalize_contract_business_info(
        raw.get("buyerBusinessInfo"),
        "甲方工商信息",
        strict=strict,
    )
    normalized["sellerBusinessInfo"] = _normalize_contract_business_info(
        raw.get("sellerBusinessInfo"),
        "乙方工商信息",
        strict=strict,
    )
    normalized["warrantyYears"] = _normalize_contract_detail_number(
        raw.get("warrantyYears"),
        "质保年限",
        strict=strict,
        maximum=Decimal("100"),
        integer=True,
    )
    warranty_status = _normalize_contract_detail_text(
        raw.get("warrantyStatus"),
        "质保情况",
        8,
        strict=strict,
    )
    if "warrantyStatus" not in raw and normalized["warrantyYears"] != "":
        warranty_status = "有"
    if warranty_status not in {"", "无", "有"}:
        if strict:
            raise ValueError("质保情况不合法")
        warranty_status = ""
    normalized["warrantyStatus"] = warranty_status
    if warranty_status == "无":
        normalized["warrantyYears"] = ""
    normalized["amountUppercase"] = _normalize_contract_detail_text(
        raw.get("amountUppercase"),
        "总金额（大写）",
        256,
        strict=strict,
    )
    reviewed_value = raw.get("amountUppercaseReviewed", False)
    if strict and not isinstance(reviewed_value, bool):
        raise ValueError("总金额（大写）审核状态格式不正确")
    normalized["amountUppercaseReviewed"] = reviewed_value is True
    template_mode = str(raw.get("templateMode") or "template").strip()
    if template_mode not in OPPORTUNITY_CONTRACT_TEMPLATE_MODE_CHOICES:
        if strict:
            raise ValueError("合同模板设置格式不正确")
        template_mode = "template"
    normalized["templateMode"] = template_mode

    raw_section_overrides = _normalize_contract_detail_object(
        raw.get("sectionOverrides"),
        "合同正文条款覆盖",
        strict=strict,
    )
    section_keys = {"section2", "section3", "section4", "section5", "section6", "section7"}
    _reject_contract_detail_unknown_keys(raw_section_overrides, section_keys, "合同正文条款覆盖", strict=strict)
    normalized["sectionOverrides"] = {
        key: _normalize_contract_detail_text(
            raw_section_overrides.get(key),
            f"合同正文{key}",
            20000,
            strict=strict,
        )
        for key in section_keys
        if key in raw_section_overrides
    }
    if "attachments" in raw:
        normalized["attachments"] = _normalize_contract_detail_attachment_files(
            raw.get("attachments"),
            "合同附件",
            strict=strict,
        )
    else:
        # Keep legacy payloads byte-for-byte compatible; the field is added
        # only when a caller explicitly supplies contract-level attachments.
        normalized.pop("attachments", None)

    raw_product_lines = raw.get("productLines", [])
    if not isinstance(raw_product_lines, list):
        if strict:
            raise ValueError("合同产品明细格式不正确")
        raw_product_lines = []
    if len(raw_product_lines) > OPPORTUNITY_CONTRACT_DETAIL_MAX_PRODUCT_LINES:
        if strict:
            raise ValueError(f"合同产品明细最多{OPPORTUNITY_CONTRACT_DETAIL_MAX_PRODUCT_LINES}条")
        raw_product_lines = raw_product_lines[:OPPORTUNITY_CONTRACT_DETAIL_MAX_PRODUCT_LINES]
    line_fields = {
        "id", "productId", "productName", "productCode", "specModel", "brandModel",
        "description", "unit", "factoryPrice", "salePrice", "quantity", "taxRate",
        "productType", "remark", "custom", "kingdeeCode", "volume", "weight",
        "transportKmPrice", "unloadUnitPrice", "stairsUnitPrice", "installUnitPrice",
        "debugUnitPrice", "standardLeadDays",
    }
    product_lines = []
    seen_line_ids = set()
    for index, raw_line in enumerate(raw_product_lines, start=1):
        if not isinstance(raw_line, dict):
            if strict:
                raise ValueError(f"第{index}条合同产品明细格式不正确")
            continue
        label_prefix = f"第{index}条合同产品"
        _reject_contract_detail_unknown_keys(raw_line, line_fields, label_prefix, strict=strict)
        line_id = _normalize_contract_detail_text(raw_line.get("id"), f"{label_prefix}ID", 128, strict=strict)
        if line_id and line_id in seen_line_ids:
            if strict:
                raise ValueError("合同产品明细ID不能重复")
            continue
        if line_id:
            seen_line_ids.add(line_id)
        product_archive_id = _normalize_contract_detail_number(
            raw_line.get("productId"),
            f"{label_prefix}来源产品ID",
            strict=strict,
            maximum=Decimal("9223372036854775807"),
            integer=True,
            allow_negative=True,
        )
        product_type = _normalize_contract_detail_text(
            raw_line.get("productType") or "标准产品",
            f"{label_prefix}类型",
            16,
            strict=strict,
        )
        if product_type not in OPPORTUNITY_CONTRACT_PRODUCT_TYPES:
            if strict:
                raise ValueError(f"{label_prefix}类型不合法")
            product_type = "标准产品"
        normalized_line = {
            "id": line_id,
            "productId": product_archive_id,
            "kingdeeCode": _normalize_contract_detail_text(raw_line.get("kingdeeCode"), f"{label_prefix}产品内部编码", 128, strict=strict),
            "productName": _normalize_contract_detail_text(raw_line.get("productName"), f"{label_prefix}名称", 255, strict=strict),
            "productCode": _normalize_contract_detail_text(raw_line.get("productCode"), f"{label_prefix}代码", 128, strict=strict),
            "specModel": _normalize_contract_detail_text(raw_line.get("specModel"), f"{label_prefix}规格型号", 255, strict=strict),
            "brandModel": _normalize_contract_detail_text(raw_line.get("brandModel"), f"{label_prefix}品牌型号", 255, strict=strict),
            "description": _normalize_contract_detail_text(raw_line.get("description"), f"{label_prefix}说明", 2000, strict=strict),
            "unit": _normalize_contract_detail_text(raw_line.get("unit") or "套", f"{label_prefix}单位", 32, strict=strict),
            "factoryPrice": _normalize_contract_detail_number(raw_line.get("factoryPrice"), f"{label_prefix}出厂价", strict=strict, maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT),
            "salePrice": _normalize_contract_detail_number(raw_line.get("salePrice"), f"{label_prefix}销售价", strict=strict, maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT),
            "quantity": _normalize_contract_detail_number(raw_line.get("quantity", 1), f"{label_prefix}数量", strict=strict, maximum=Decimal("999999999"), integer=True),
            "taxRate": _normalize_contract_detail_number(raw_line.get("taxRate", 13), f"{label_prefix}税率", strict=strict, maximum=Decimal("100")),
            "productType": product_type,
            "remark": _normalize_contract_detail_text(raw_line.get("remark"), f"{label_prefix}备注", 2000, strict=strict),
            "volume": _normalize_contract_detail_number(raw_line.get("volume"), f"{label_prefix}单件体积", strict=strict, maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT, decimal_places=6),
            "weight": _normalize_contract_detail_number(raw_line.get("weight"), f"{label_prefix}单件重量", strict=strict, maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT, decimal_places=6),
            "transportKmPrice": _normalize_contract_detail_number(raw_line.get("transportKmPrice"), f"{label_prefix}运输公里单价", strict=strict, maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT),
            "unloadUnitPrice": _normalize_contract_detail_number(raw_line.get("unloadUnitPrice"), f"{label_prefix}卸货单价", strict=strict, maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT),
            "stairsUnitPrice": _normalize_contract_detail_number(raw_line.get("stairsUnitPrice"), f"{label_prefix}搬楼单价", strict=strict, maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT),
            "installUnitPrice": _normalize_contract_detail_number(raw_line.get("installUnitPrice"), f"{label_prefix}安装单价", strict=strict, maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT),
            "debugUnitPrice": _normalize_contract_detail_number(raw_line.get("debugUnitPrice"), f"{label_prefix}调试单价", strict=strict, maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT),
            "standardLeadDays": _normalize_contract_detail_number(raw_line.get("standardLeadDays"), f"{label_prefix}标准货期", strict=strict, maximum=Decimal("3650"), integer=True),
        }
        if "custom" in raw_line:
            raw_custom = _normalize_contract_detail_object(raw_line.get("custom"), f"{label_prefix}定制信息", strict=strict)
            custom_text_fields = {"size", "color", "function", "packaging", "logo", "other", "notes"}
            _reject_contract_detail_unknown_keys(
                raw_custom,
                custom_text_fields | {"confirmed", "confirmedAt", "files"},
                f"{label_prefix}定制信息",
                strict=strict,
            )
            confirmed_value = raw_custom.get("confirmed", False)
            if strict and not isinstance(confirmed_value, bool):
                raise ValueError(f"{label_prefix}客户确认状态格式不正确")
            confirmed = confirmed_value if isinstance(confirmed_value, bool) else False
            confirmed_at = _normalize_contract_detail_text(
                raw_custom.get("confirmedAt"),
                f"{label_prefix}客户确认时间",
                64,
                strict=strict,
            )
            if confirmed_at and (
                not re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", confirmed_at)
                or parse_datetime(confirmed_at) is None
            ):
                if strict:
                    raise ValueError(f"{label_prefix}客户确认时间格式不正确")
                confirmed_at = ""
            if strict:
                if confirmed and not confirmed_at:
                    raise ValueError(f"{label_prefix}客户确认时间不能为空")
                if not confirmed and confirmed_at:
                    raise ValueError(f"{label_prefix}未确认时不能填写客户确认时间")
            elif confirmed and not confirmed_at:
                confirmed = False
            elif not confirmed:
                confirmed_at = ""
            normalized_line["custom"] = {
                **{
                    key: _normalize_contract_detail_text(
                        raw_custom.get(key),
                        f"{label_prefix}定制信息{key}",
                        2000,
                        strict=strict,
                    )
                    for key in custom_text_fields
                },
                "confirmed": confirmed,
                "confirmedAt": confirmed_at,
                "files": _normalize_contract_detail_attachment_files(
                    raw_custom.get("files"),
                    f"{label_prefix}定制附件",
                    strict=strict,
                ),
            }
        product_lines.append(normalized_line)
    custom_attachments_by_path = {
        attachment["path"]: attachment
        for line in product_lines
        for attachment in (line.get("custom") or {}).get("files", [])
    }
    if len(custom_attachments_by_path) > CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY:
        if strict:
            raise ValueError(f"合同定制附件最多{CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY}个")
        allowed_paths = set(sorted(custom_attachments_by_path)[:CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY])
        for line in product_lines:
            if line.get("custom"):
                line["custom"]["files"] = [
                    item for item in line["custom"]["files"] if item["path"] in allowed_paths
                ]
        custom_attachments_by_path = {
            path: item for path, item in custom_attachments_by_path.items() if path in allowed_paths
        }
    if sum(int(item.get("size") or 0) for item in custom_attachments_by_path.values()) > CRM_CONTRACT_ATTACHMENT_MAX_TOTAL_SIZE:
        if strict:
            raise ValueError("合同定制附件总容量不能超过100MB")
        retained_paths = set()
        retained_size = 0
        for path, item in custom_attachments_by_path.items():
            next_size = retained_size + int(item.get("size") or 0)
            if next_size > CRM_CONTRACT_ATTACHMENT_MAX_TOTAL_SIZE:
                continue
            retained_paths.add(path)
            retained_size = next_size
        for line in product_lines:
            if line.get("custom"):
                line["custom"]["files"] = [
                    item for item in line["custom"]["files"] if item["path"] in retained_paths
                ]
    normalized["productLines"] = product_lines

    raw_payment = _normalize_contract_detail_object(raw.get("payment"), "合同付款方式", strict=strict)
    _reject_contract_detail_unknown_keys(raw_payment, {"mode", "advancePercent", "manualTerm"}, "合同付款方式", strict=strict)
    payment_mode = _normalize_contract_detail_text(raw_payment.get("mode") or "standard", "合同付款模式", 16, strict=strict)
    if payment_mode not in OPPORTUNITY_CONTRACT_PAYMENT_MODES:
        if strict:
            raise ValueError("合同付款模式不合法")
        payment_mode = "standard"
    advance_percent = _normalize_contract_detail_number(
        raw_payment.get("advancePercent", 30),
        "合同预付款比例",
        strict=strict,
        maximum=Decimal("100"),
    )
    normalized["payment"] = {
        "mode": payment_mode,
        "advancePercent": 30 if advance_percent == "" else advance_percent,
        "manualTerm": _normalize_contract_detail_text(raw_payment.get("manualTerm"), "合同手工付款条款", 2000, strict=strict),
    }

    raw_delivery = _normalize_contract_detail_object(raw.get("delivery"), "合同发货信息", strict=strict)
    delivery_text_fields = {
        "date": 32,
        "leadTimeText": 1000,
        "packageRequirement": 2000,
        "transportRequirement": 2000,
        "address": 1000,
        "consignee": 128,
        "phone": 64,
    }
    _reject_contract_detail_unknown_keys(
        raw_delivery,
        set(delivery_text_fields) | {"standardLeadDays"},
        "合同发货信息",
        strict=strict,
    )
    normalized_delivery = {
        key: _normalize_contract_detail_text(raw_delivery.get(key), f"合同发货信息{key}", max_length, strict=strict)
        for key, max_length in delivery_text_fields.items()
    }
    standard_lead_days = _normalize_contract_detail_number(
        raw_delivery.get("standardLeadDays"),
        "合同标准货期",
        strict=strict,
        maximum=Decimal("3650"),
        integer=True,
    )
    normalized_delivery["standardLeadDays"] = standard_lead_days
    if normalized_delivery["date"]:
        try:
            datetime.strptime(normalized_delivery["date"], "%Y-%m-%d")
        except ValueError:
            if strict:
                raise ValueError("合同交货日期格式不正确")
            normalized_delivery["date"] = ""
    normalized["delivery"] = normalized_delivery

    raw_clauses = _normalize_contract_detail_object(raw.get("clauses"), "合同格式条款", strict=strict)
    clause_fields = set(normalized["clauses"])
    _reject_contract_detail_unknown_keys(raw_clauses, clause_fields, "合同格式条款", strict=strict)
    normalized["clauses"] = {
        key: _normalize_contract_detail_text(raw_clauses.get(key), f"合同条款{key}", 5000, strict=strict)
        for key in normalized["clauses"]
    }

    raw_internal = _normalize_contract_detail_object(raw.get("internal"), "合同内部审核", strict=strict)
    _reject_contract_detail_unknown_keys(raw_internal, {"reviewNote", "grossProfit"}, "合同内部审核", strict=strict)
    normalized["internal"] = {
        "reviewNote": _normalize_contract_detail_text(raw_internal.get("reviewNote"), "合同内部审核备注", 5000, strict=strict),
    }
    if "grossProfit" in raw_internal:
        normalized["internal"]["grossProfit"] = _normalize_contract_detail_number(
            raw_internal["grossProfit"], "合同毛利", strict=strict,
            maximum=OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT, allow_negative=True,
        )
    # The same normalizer serves legacy opportunity contract details. Only
    # contract payloads that explicitly carry finance data receive this key,
    # so existing opportunity responses remain byte-for-byte compatible.
    if "finance" in raw:
        raw_finance = _normalize_contract_detail_object(raw.get("finance"), "合同财务记录", strict=strict)
        _reject_contract_detail_unknown_keys(raw_finance, {"payments", "invoices"}, "合同财务记录", strict=strict)
        normalized["finance"] = {
            "payments": _normalize_contract_finance_records(
                raw_finance.get("payments"),
                "收款记录",
                kind="payment",
                strict=strict,
            ),
            "invoices": _normalize_contract_finance_records(
                raw_finance.get("invoices"),
                "开票记录",
                kind="invoice",
                strict=strict,
            ),
        }
    return normalized


def _normalize_contract_type_with_details(contract_type, details) -> tuple[str, dict]:
    raw_contract_type = str(contract_type or "").strip()
    normalized_details = _normalize_opportunity_contract_details(details)
    normalized_contract_type = OPPORTUNITY_CONTRACT_TYPE_ALIASES.get(raw_contract_type, raw_contract_type)
    if normalized_contract_type == "标准合同":
        has_template_changes = bool(normalized_details.get("sectionOverrides"))
        normalized_details["templateMode"] = "modified" if has_template_changes else "template"
    return normalized_contract_type, normalized_details


def _valid_opportunity_integration_work_preset(value) -> bool:
    return tuple(_normalize_opportunity_integration_work_types(value)) in OPPORTUNITY_INTEGRATION_WORK_TYPE_PRESETS


def _normalize_opportunity_cable_included(value, default=""):
    normalized = str(value or "").strip()
    if not normalized:
        return default
    normalized = OPPORTUNITY_CABLE_INCLUDED_ALIASES.get(normalized, normalized)
    return normalized if normalized in OPPORTUNITY_CABLE_INCLUDED_CHOICES else default


def _normalize_opportunity_cable_participatable(value, default=""):
    normalized = str(value or "").strip()
    if not normalized:
        return default
    return normalized if normalized in OPPORTUNITY_CABLE_PARTICIPATABLE_CHOICES else default


def _normalize_opportunity_stage(value, default="在跟线索"):
    normalized = str(value or "").strip()
    if not normalized:
        return default
    normalized = OPPORTUNITY_STAGE_ALIASES.get(normalized, normalized)
    if normalized == OPPORTUNITY_STATUS_FAILED:
        return default
    return normalized


def _normalize_opportunity_status(value, default=OPPORTUNITY_STATUS_ACTIVE):
    normalized = str(value or "").strip()
    if not normalized:
        return default
    return normalized if normalized in OPPORTUNITY_STATUS_CHOICES else default


def _legacy_failed_stage_requested(value) -> bool:
    return OPPORTUNITY_STAGE_ALIASES.get(str(value or "").strip(), str(value or "").strip()) == OPPORTUNITY_STATUS_FAILED


def _opportunity_active_stage_filter() -> Q:
    return (
        ~Q(stage__in={"采购预公告池", "采购结果池", "已签合同"})
        & ~Q(status=OPPORTUNITY_STATUS_FAILED)
    )


def _opportunity_signed_filter() -> Q:
    return Q(stage="已签合同") & ~Q(status=OPPORTUNITY_STATUS_FAILED)


def _normalize_opportunity_project_situation(value, default=""):
    normalized = str(value or "").strip()
    if not normalized:
        return default
    return normalized if normalized in OPPORTUNITY_PROJECT_SITUATION_CHOICES else default


def _opportunity_project_situations_from_param(value) -> list[str]:
    values = []
    for raw in re.split(r"[,，;；|]", str(value or "")):
        text = str(raw or "").strip()
        if text in {"主动", "主动项目"}:
            values.append("主动项目")
        elif text in {"被动", "被动项目"}:
            values.append("被动项目")
        else:
            normalized = _normalize_opportunity_project_situation(text, default="")
            if normalized:
                values.append(normalized)
    return _unique_strings(values)


def _normalize_opportunity_bid_control_level(value, default=""):
    normalized = str(value or "").strip()
    if not normalized:
        return default
    return normalized if normalized in OPPORTUNITY_BID_CONTROL_LEVEL_CHOICES else default


def _normalize_opportunity_bid_score_level(value, default=""):
    normalized = str(value or "").strip()
    if not normalized:
        return default
    return normalized if normalized in OPPORTUNITY_BID_SCORE_LEVEL_CHOICES else default


def _unique_strings(values) -> list[str]:
    result = []
    seen = set()
    for value in values if isinstance(values, list) else []:
        normalized = str(value or "").strip()
        if normalized and normalized not in seen:
            result.append(normalized)
            seen.add(normalized)
    return result


def _int_or_none(value):
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value):
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _default_region_city(province: str) -> str:
    directory = get_region_snapshot()
    parent = directory.resolve(province, "province")
    children = directory.children.get(parent["code"], []) if parent else []
    return children[0]["name"] if len(children) == 1 and children[0]["name"] == parent["name"] else ""


def _normalize_crm_geo_fields(province: str, city: str, address: str = "") -> tuple[str, str, str]:
    province, city, district = normalize_region_names(province, city)
    normalized_address = str(address or "").strip()
    if district and district not in normalized_address:
        normalized_address = district + normalized_address
    return province, city, normalized_address


def _get_amap_web_key() -> str:
    return str(
        os.getenv("AMAP_WEB_KEY")
        or os.getenv("GAODE_WEB_KEY")
        or os.getenv("AMAP_KEY")
        or ""
    ).strip()


def _reverse_geocode_from_location(location: dict) -> dict:
    normalized_location = _dict(location)
    latitude = _float_or_none(normalized_location.get("latitude", normalized_location.get("lat")))
    longitude = _float_or_none(normalized_location.get("longitude", normalized_location.get("lng")))
    if latitude is None or longitude is None:
        return {}
    amap_key = _get_amap_web_key()
    if not amap_key:
        return {}
    try:
        response = requests.get(
            AMAP_REGEOCODE_URL,
            params={
                "key": amap_key,
                "location": f"{longitude:.6f},{latitude:.6f}",
                "extensions": "base",
                "batch": "false",
                "roadlevel": "0",
            },
            timeout=8,
        )
        payload = response.json()
    except (requests.RequestException, ValueError):
        return {}
    if response.status_code >= 400 or str(payload.get("status") or "") != "1":
        return {}
    regeocode = payload.get("regeocode") or {}
    address_component = regeocode.get("addressComponent") or {}
    formatted_address = str(regeocode.get("formatted_address") or "").strip()
    province = str(address_component.get("province") or "").strip()
    city_value = address_component.get("city")
    if isinstance(city_value, list):
        city = str(city_value[0] or "").strip() if city_value else ""
    else:
        city = str(city_value or "").strip()
    district = str(address_component.get("district") or "").strip()
    province, city, district = normalize_region_names(province, city, district)
    township = str(address_component.get("township") or "").strip()
    street_number = address_component.get("streetNumber") or {}
    road = str(street_number.get("street") or "").strip()
    number = str(street_number.get("number") or "").strip()
    display_address = formatted_address or "".join(part for part in [province, city, district, township, road, number] if part)
    return {
        "address": display_address,
        "province": province,
        "city": city,
        "district": district,
        "road": "".join(part for part in [township, road, number] if part),
    }


def _enrich_visit_location(item: CrmVisit) -> None:
    location = _dict(item.location)
    current_address = str(item.address or "").strip()
    if current_address and current_address != "已获取当前位置":
        return
    reverse_geo = _reverse_geocode_from_location(location)
    if not reverse_geo:
        return
    item.address = str(reverse_geo.get("address") or current_address).strip()
    item.province = str(reverse_geo.get("province") or item.province).strip()
    item.city = str(reverse_geo.get("city") or item.city).strip()
    item.district = str(reverse_geo.get("district") or item.district).strip()
    merged_location = dict(location)
    for key in ("province", "city", "district", "road"):
        value = str(reverse_geo.get(key) or "").strip()
        if value:
            merged_location[key] = value
    if item.address:
        merged_location["address"] = item.address
    item.location = merged_location


def _resolve_employee(user_id: str = "", name: str = "") -> Employee | None:
    normalized_user_id = str(user_id or "").strip()
    if normalized_user_id:
        employee = Employee.objects.filter(
            user_id=normalized_user_id,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).first()
        if employee is not None:
            return employee
    return None


def _crm_enabled_department_rows_for_user_ids(user_ids, *, department_ids: set[int] | None = None) -> dict[str, list[dict]]:
    normalized_user_ids = {
        str(user_id or "").strip()
        for user_id in user_ids
        if str(user_id or "").strip()
    }
    if not normalized_user_ids:
        return {}
    enabled_department_ids = department_ids if department_ids is not None else get_crm_enabled_department_ids()
    if not enabled_department_ids:
        return {user_id: [] for user_id in normalized_user_ids}
    if crm_sales_org_is_configured():
        return get_crm_sales_org_department_rows_for_user_ids(
            normalized_user_ids,
            department_ids=enabled_department_ids,
        )
    order_map = get_crm_enabled_department_order()
    rows_by_user: dict[str, list[dict]] = {user_id: [] for user_id in normalized_user_ids}
    relations = (
        DepartmentEmployee.objects
        .select_related("department")
        .filter(
            employee_id__in=normalized_user_ids,
            employee__status=Employee.STATUS_ACTIVE,
            employee__account_status=Employee.ACCOUNT_ENABLED,
            department_id__in=enabled_department_ids,
        )
        .order_by("department_id", "employee_id")
    )
    seen: dict[str, set[int]] = {}
    for relation in relations:
        department = relation.department
        if department is None:
            continue
        user_id = str(relation.employee_id or "").strip()
        department_id = int(department.dept_id)
        if department_id in seen.setdefault(user_id, set()):
            continue
        seen[user_id].add(department_id)
        rows_by_user.setdefault(user_id, []).append({
            "deptId": str(department_id),
            "id": str(department_id),
            "name": department.name,
            "parentDeptId": department.parent_dept_id,
            "sortOrder": order_map.get(department_id, 10_000_000),
        })
    for rows in rows_by_user.values():
        rows.sort(key=lambda row: (_sort_int(row.get("sortOrder"), 10_000_000), str(row.get("name") or ""), _sort_int(row.get("deptId"), 0)))
    return rows_by_user


def _crm_enabled_department_rows_for_user(user_id: str, *, department_ids: set[int] | None = None) -> list[dict]:
    return _crm_enabled_department_rows_for_user_ids([user_id], department_ids=department_ids).get(str(user_id or "").strip(), [])


def _crm_record_department_payload(user_id: str) -> dict:
    departments = _crm_enabled_department_rows_for_user(user_id)
    return _crm_department_payload_from_rows(departments)


def _crm_department_payload_from_rows(departments: list[dict]) -> dict:
    first = departments[0] if departments else {}
    return {
        "departments": departments,
        "department": str(first.get("name") or ""),
        "departmentId": str(first.get("deptId") or first.get("id") or ""),
    }


def _attach_crm_department_rows(items, user_id_getter, *, include_employee_search=False) -> None:
    item_list = list(items or [])
    user_ids = [user_id_getter(item) for item in item_list]
    for item in item_list:
        if isinstance(item, CrmVisit):
            user_ids.extend(person["userId"] for person in visit_participants(item))
    rows_by_user = _crm_enabled_department_rows_for_user_ids(user_ids)
    search_by_user = employee_search_metadata(user_ids) if include_employee_search else {}
    for item in item_list:
        user_id = str(user_id_getter(item) or "").strip()
        item._crm_departments = rows_by_user.get(user_id, [])
        if isinstance(item, CrmVisit):
            item._crm_participant_departments = {
                person["userId"]: rows_by_user.get(person["userId"], [])
                for person in visit_participants(item)
            }
        if include_employee_search:
            item._crm_employee_search = search_by_user.get(user_id, {})


def _crm_record_department_payload_for_item(item, user_id: str) -> dict:
    prefetched = getattr(item, "_crm_departments", None)
    if prefetched is not None:
        return _crm_department_payload_from_rows(prefetched)
    return _crm_record_department_payload(user_id)


def _crm_enabled_user_ids_for_department_ids(department_ids: set[int]) -> set[str]:
    if not department_ids:
        return set()
    if crm_sales_org_is_configured():
        return get_crm_sales_org_user_ids_for_department_ids(department_ids)
    return {
        str(user_id or "").strip()
        for user_id in DepartmentEmployee.objects.filter(
            department_id__in=department_ids,
            employee__status=Employee.STATUS_ACTIVE,
            employee__account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("employee_id", flat=True)
        if str(user_id or "").strip()
    }


def _crm_enabled_unassigned_user_ids() -> set[str]:
    if not crm_sales_org_is_configured():
        return set()
    version = _customer_cache_version()
    if _CRM_UNASSIGNED_USERS_CACHE.get("version") == version:
        cached_user_ids = _CRM_UNASSIGNED_USERS_CACHE.get("user_ids")
        if isinstance(cached_user_ids, set):
            return set(cached_user_ids)
    owner_user_ids = {
        str(user_id or "").strip()
        for user_id in Employee.objects.filter(
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
            user_id__in=(
                CrmCustomer.objects
                .exclude(owner_user_id="")
                .order_by()
                .values_list("owner_user_id", flat=True)
                .distinct()
            ),
        ).values_list("user_id", flat=True)
        if str(user_id or "").strip()
    }
    assigned_user_ids = get_crm_sales_org_user_ids_for_department_ids(get_crm_enabled_department_ids())
    unassigned_user_ids = owner_user_ids - assigned_user_ids
    _CRM_UNASSIGNED_USERS_CACHE["version"] = version
    _CRM_UNASSIGNED_USERS_CACHE["user_ids"] = set(unassigned_user_ids)
    return unassigned_user_ids


def _crm_unassigned_owner_rows(queryset) -> list[dict]:
    if not crm_sales_org_is_configured():
        return []
    unassigned_user_ids = _crm_enabled_unassigned_user_ids()
    if not unassigned_user_ids:
        return []
    return list(
        queryset
        .filter(owner_user_id__in=unassigned_user_ids)
        .exclude(owner="")
        .order_by()
        .values("owner", "owner_user_id")
        .distinct()
    )


def _crm_employee_has_enabled_department_user_id(user_id: str, department_ids: set[int] | None = None) -> bool:
    normalized_user_id = str(user_id or "").strip()
    if not normalized_user_id:
        return False
    enabled_department_ids = department_ids if department_ids is not None else get_crm_enabled_department_ids()
    if not enabled_department_ids:
        return False
    if crm_sales_org_is_configured():
        return normalized_user_id in get_crm_sales_org_user_ids_for_department_ids(enabled_department_ids)
    return DepartmentEmployee.objects.filter(
        employee_id=normalized_user_id,
        employee__status=Employee.STATUS_ACTIVE,
        employee__account_status=Employee.ACCOUNT_ENABLED,
        department_id__in=enabled_department_ids,
    ).exists()


def _resolve_participant_identity(names, user_ids) -> tuple[list[str], list[str]]:
    normalized_user_ids = _unique_strings(user_ids)

    employees_by_id = {
        employee.user_id: employee
        for employee in Employee.objects.filter(
            user_id__in=normalized_user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        )
    } if normalized_user_ids else {}
    current_user_ids = [
        user_id
        for user_id in normalized_user_ids
        if user_id in employees_by_id
    ]
    normalized_names = [
        employees_by_id[user_id].name
        for user_id in current_user_ids
        if employees_by_id[user_id].name
    ]
    return normalized_names, current_user_ids


def _merge_customer_owner_change_participants(
    item: CrmCustomer,
    before: dict | None,
    removed_user_ids,
) -> None:
    before = before or {}
    old_owner_user_id = str(before.get("ownerUserId") or "").strip()
    new_owner_user_id = str(item.owner_user_id or "").strip()
    if old_owner_user_id == new_owner_user_id:
        ensure_customer_owner_participant(item)
        return

    removed = set(_unique_strings(removed_user_ids))
    participant_user_ids = _unique_strings(item.participant_user_ids)
    participant_names = list(item.participants if isinstance(item.participants, list) else [])
    existing_ids = set(participant_user_ids)
    previous_participant_user_ids = _unique_strings(before.get("participantUserIds"))
    required_user_ids = []
    seen_required_user_ids = set()
    for user_id in [*previous_participant_user_ids, old_owner_user_id, new_owner_user_id]:
        normalized_user_id = str(user_id or "").strip()
        if (
            not normalized_user_id
            or normalized_user_id in existing_ids
            or normalized_user_id in removed
            or normalized_user_id in seen_required_user_ids
        ):
            continue
        required_user_ids.append(normalized_user_id)
        seen_required_user_ids.add(normalized_user_id)
    if not required_user_ids:
        ensure_customer_owner_participant(item)
        return

    employees_by_id = {
        employee.user_id: employee
        for employee in Employee.objects.filter(user_id__in=required_user_ids, status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED).only("user_id", "name")
    }
    for user_id in required_user_ids:
        employee = employees_by_id.get(user_id)
        if employee is None or not employee.name:
            continue
        participant_user_ids.append(user_id)
        participant_names.append(employee.name)

    item.participant_user_ids = participant_user_ids
    item.participants = participant_names
    ensure_customer_owner_participant(item)


def _json_contains_any(field_name: str, values: set[str]) -> Q:
    query = Q()
    for value in values:
        normalized = str(value or "").strip()
        if normalized:
            query |= Q(**{f"{field_name}__contains": [normalized]})
    return query


def _json_list_intersects_query(queryset, field_name: str, values: set[str]) -> Q:
    normalized_values = {
        str(value or "").strip()
        for value in values
        if str(value or "").strip()
    }
    if not normalized_values:
        return Q(pk__in=[])
    if connection.features.supports_json_field_contains:
        return _json_contains_any(field_name, normalized_values)

    matching_pks = [
        pk
        for pk, field_values in queryset.order_by().values_list("pk", field_name).iterator(chunk_size=1000)
        if _json_list_intersects_any(field_values, normalized_values)
    ]
    return Q(pk__in=matching_pks)


def _json_list_intersects_any(values, candidates: set[str]) -> bool:
    if not isinstance(values, list) or not candidates:
        return False
    return any(str(value or "").strip() in candidates for value in values)


def _public_customer_query() -> Q:
    return Q(owner_user_id="")


def _customer_has_public_owner(item: CrmCustomer) -> bool:
    return not str(item.owner_user_id or "").strip()


def _customer_ownership_status_filter(params) -> str:
    status = str(params.get("ownershipStatus") or "").strip()
    if status in {"public", "assigned"}:
        return status
    # Older clients still use publicOnly as an explicit status filter.
    return "public" if _truthy_query_param(params.get("publicOnly")) else ""


def _apply_customer_ownership_filter(queryset, params):
    status = _customer_ownership_status_filter(params)
    if status == "public":
        return queryset.filter(_public_customer_query())
    if status == "assigned":
        return queryset.exclude(_public_customer_query())
    return queryset


def _truthy_query_param(value) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def _falsey_query_param(value) -> bool:
    return str(value or "").strip().lower() in {"0", "false", "no", "n"}


def _bool_value(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value or "").strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False
    return default


def _bool_value_is_explicit(value) -> bool:
    if isinstance(value, bool):
        return True
    return str(value or "").strip().lower() in {"1", "true", "yes", "y", "on", "0", "false", "no", "n", "off"}


def _positive_int_query_param(value, default: int, *, minimum: int = 1, maximum: int = 500) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(maximum, parsed))


def _redis_client():
    global _REDIS_CLIENT, _REDIS_RETRY_AT
    if _REDIS_CLIENT is not None:
        return _REDIS_CLIENT
    now = time.time()
    if now < _REDIS_RETRY_AT:
        return None
    redis_url = os.getenv("REDIS_URL", "redis://127.0.0.1:6379/0").strip()
    if not redis_url or redis_lib is None:
        _REDIS_RETRY_AT = now + 30
        _REDIS_CLIENT = None
        return None
    try:
        client = redis_lib.Redis.from_url(redis_url, socket_connect_timeout=0.08, socket_timeout=0.25)
        client.ping()
        _REDIS_CLIENT = client
    except Exception:
        _REDIS_RETRY_AT = now + 30
        _REDIS_CLIENT = None
    return _REDIS_CLIENT


def _local_cache_get(key: str) -> str | None:
    now = time.time()
    cached = _LOCAL_CACHE.get(key)
    if not cached:
        return None
    expires_at, value = cached
    if expires_at <= now:
        _LOCAL_CACHE.pop(key, None)
        return None
    return value


def _local_cache_set(key: str, value: str, ttl: int = CRM_CUSTOMER_LIST_CACHE_TTL) -> None:
    now = time.time()
    if len(_LOCAL_CACHE) > 512:
        for cache_key, (expires_at, _) in list(_LOCAL_CACHE.items()):
            if expires_at <= now:
                _LOCAL_CACHE.pop(cache_key, None)
        if len(_LOCAL_CACHE) > 512:
            for cache_key in list(_LOCAL_CACHE.keys())[:128]:
                _LOCAL_CACHE.pop(cache_key, None)
    _LOCAL_CACHE[key] = (now + max(30, ttl), value)


def _local_cache_add(key: str, value: str, ttl: int = CRM_CUSTOMER_LIST_CACHE_TTL) -> bool:
    if _local_cache_get(key) is not None:
        return False
    _local_cache_set(key, value, ttl)
    return True


def _cache_get(key: str) -> str | None:
    client = _redis_client()
    if client is not None:
        try:
            value = client.get(key)
            if value is not None:
                return value.decode("utf-8") if isinstance(value, bytes) else str(value)
        except Exception:
            pass
    return _local_cache_get(key)


def _cache_add(key: str, value: str, ttl: int = CRM_CUSTOMER_LIST_CACHE_TTL) -> bool:
    client = _redis_client()
    if client is not None:
        try:
            return bool(client.set(key, value, ex=max(30, ttl), nx=True))
        except Exception:
            pass
    return _local_cache_add(key, value, ttl)


def _cache_set(key: str, value: str, ttl: int = CRM_CUSTOMER_LIST_CACHE_TTL) -> None:
    client = _redis_client()
    if client is not None:
        try:
            client.setex(key, max(30, ttl), value)
            return
        except Exception:
            pass
    _local_cache_set(key, value, ttl)


def _cache_delete(key: str) -> None:
    client = _redis_client()
    if client is not None:
        try:
            client.delete(key)
        except Exception:
            pass
    _LOCAL_CACHE.pop(key, None)


def _cache_delete_pattern(pattern: str) -> int:
    deleted = 0
    client = _redis_client()
    if client is not None:
        try:
            keys = list(client.scan_iter(match=pattern, count=200))
            if keys:
                deleted += int(client.delete(*keys) or 0)
        except Exception:
            pass
    if "*" in pattern:
        prefix, _, suffix = pattern.partition("*")
        local_keys = [
            key for key in list(_LOCAL_CACHE.keys())
            if key.startswith(prefix) and (not suffix or key.endswith(suffix))
        ]
    else:
        local_keys = [pattern] if pattern in _LOCAL_CACHE else []
    for key in local_keys:
        if key in _LOCAL_CACHE:
            deleted += 1
            _LOCAL_CACHE.pop(key, None)
    return deleted


def _cache_version(version_key: str) -> int:
    client = _redis_client()
    if client is not None:
        try:
            value = client.get(version_key)
            if value is None:
                client.set(version_key, "1")
                return 1
            return int(value)
        except Exception:
            pass
    return _LOCAL_CACHE_VERSIONS.setdefault(version_key, 1)


def _bump_cache_version(version_key: str) -> None:
    global _LOCAL_CACHE_VERSION
    client = _redis_client()
    if client is not None:
        try:
            client.incr(version_key)
        except Exception:
            pass
    _LOCAL_CACHE_VERSIONS[version_key] = _LOCAL_CACHE_VERSIONS.get(version_key, 1) + 1
    if version_key == CRM_CUSTOMER_LIST_VERSION_KEY:
        _LOCAL_CACHE_VERSION = _LOCAL_CACHE_VERSIONS[version_key]
    _LOCAL_CACHE.clear()


def _customer_cache_version() -> int:
    return _cache_version(CRM_CUSTOMER_LIST_VERSION_KEY)


def _visit_cache_version() -> int:
    return _cache_version(CRM_VISIT_LIST_VERSION_KEY)


def _opportunity_cache_version() -> int:
    return _cache_version(CRM_OPPORTUNITY_LIST_VERSION_KEY)


def _opportunity_star_cache_version(user_id: str) -> int:
    normalized_user_id = str(user_id or "").strip() or "anonymous"
    return _cache_version(f"{CRM_OPPORTUNITY_LIST_CACHE_PREFIX}:star-version:{normalized_user_id}")


def _bump_customer_list_cache_version() -> None:
    _bump_cache_version(CRM_CUSTOMER_LIST_VERSION_KEY)


def _bump_visit_list_cache_version() -> None:
    _bump_cache_version(CRM_VISIT_LIST_VERSION_KEY)


def _bump_opportunity_list_cache_version() -> None:
    _bump_cache_version(CRM_OPPORTUNITY_LIST_VERSION_KEY)


def _bump_opportunity_star_cache_version(user_id: str) -> None:
    normalized_user_id = str(user_id or "").strip() or "anonymous"
    _bump_cache_version(f"{CRM_OPPORTUNITY_LIST_CACHE_PREFIX}:star-version:{normalized_user_id}")


def _bump_crm_default_cache_versions() -> None:
    _bump_customer_list_cache_version()
    _bump_visit_list_cache_version()
    _bump_opportunity_list_cache_version()


def _crm_cache_request(user_id: str):
    normalized_user_id = str(user_id or "").strip()
    return SimpleNamespace(
        auth_user_id=normalized_user_id,
        auth_actor_user_id=normalized_user_id,
        auth_is_proxy=False,
        auth_is_system_admin=False,
        auth_can_use_system_admin=False,
        auth_token_claims={},
        META={},
        build_absolute_uri=lambda location="": str(location or ""),
    )


def _crm_request_user_id(request) -> str:
    return str(getattr(request, "auth_user_id", "") or "").strip()


def _crm_warmup_claim_key(user_id: str) -> str:
    return f"crm:entry_warmup:{user_id}"


def _claim_crm_entry_warmup(user_id: str) -> bool:
    normalized_user_id = str(user_id or "").strip()
    if not normalized_user_id:
        return False
    cooldown = max(30, CRM_ENTRY_WARMUP_COOLDOWN)
    client = _redis_client()
    if client is not None:
        try:
            return bool(client.set(_crm_warmup_claim_key(normalized_user_id), "1", nx=True, ex=cooldown))
        except Exception:
            pass
    now = time.time()
    with _CRM_ENTRY_WARMUP_LOCK:
        expires_at = _CRM_ENTRY_WARMUP_STATE.get(normalized_user_id, 0)
        if expires_at > now:
            return False
        _CRM_ENTRY_WARMUP_STATE[normalized_user_id] = now + cooldown
        for cached_user_id, cached_expires_at in list(_CRM_ENTRY_WARMUP_STATE.items()):
            if cached_expires_at <= now:
                _CRM_ENTRY_WARMUP_STATE.pop(cached_user_id, None)
        return True


def _run_crm_entry_warmup(user_id: str) -> None:
    try:
        warm_crm_default_cache_for_user(user_id)
    except Exception:
        pass


def _trigger_crm_entry_warmup(request) -> None:
    user_id = _crm_request_user_id(request)
    if not _claim_crm_entry_warmup(user_id):
        return
    threading.Thread(target=_run_crm_entry_warmup, args=(user_id,), daemon=True).start()


def _customer_related_visit_changed(item: CrmVisit, before: dict | None = None) -> bool:
    before = before or {}
    return bool(item.customer_id) or bool(before.get("customerId"))


def _customer_related_opportunity_changed(item: CrmOpportunity, before: dict | None = None) -> bool:
    before = before or {}
    return bool(item.customer_id) or bool(before.get("customerId"))


def _sync_customer_derived_metrics(customer_ids) -> None:
    normalized_ids = {
        str(customer_id or "").strip()
        for customer_id in customer_ids
        if str(customer_id or "").strip()
    }
    if not normalized_ids:
        return

    current_year = str(timezone.localdate().year)
    active_stage_filter = _opportunity_active_stage_filter()
    signed_stage_filter = _opportunity_signed_filter()
    signed_this_year_filter = signed_stage_filter & (
        Q(project_time__startswith=current_year)
        | (Q(project_time="") & Q(expected_close_date__startswith=current_year))
    )
    opportunity_metrics = {
        str(row["customer_id"]): row
        for row in (
            CrmOpportunity.objects
            .filter(customer_id__in=normalized_ids, deleted_at__isnull=True)
            .values("customer_id")
            .annotate(
                opportunity_count=Count("opportunity_id", filter=active_stage_filter),
                current_revenue=Sum("our_amount", filter=active_stage_filter),
                historical_revenue=Sum("our_amount", filter=signed_stage_filter),
                this_year_revenue=Sum("our_amount", filter=signed_this_year_filter),
            )
        )
    }
    visit_dates = {
        str(row["customer_id"]): str(row["last_visit_date"] or "")[:10]
        for row in (
            CrmVisit.objects
            .filter(customer_id__in=normalized_ids, deleted_at__isnull=True)
            .values("customer_id")
            .annotate(last_visit_date=Max("start_time"))
        )
    }

    for customer_id in normalized_ids:
        metrics = opportunity_metrics.get(customer_id, {})
        CrmCustomer.objects.filter(customer_id=customer_id).update(
            opportunity_count=int(metrics.get("opportunity_count") or 0),
            current_revenue=metrics.get("current_revenue") or Decimal("0"),
            historical_revenue=metrics.get("historical_revenue") or Decimal("0"),
            this_year_revenue=metrics.get("this_year_revenue") or Decimal("0"),
            last_visit_date=visit_dates.get(customer_id, ""),
        )


def _normalize_customer_name_for_dedupe(value: str) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = re.sub(r"[（）()\[\]{}【】《》〈〉\"'“”‘’.,，。;；:：、\s\-—_/\\|+·•]", "", text)
    text = re.sub(r"(有限责任公司|股份有限公司|集团有限公司|有限公司|公司)$", "", text)
    return text


def _customer_dedupe_index() -> list[tuple[str, str, str]]:
    version = _customer_cache_version()
    if _CUSTOMER_DEDUPE_INDEX_CACHE.get("version") == version:
        cached_items = _CUSTOMER_DEDUPE_INDEX_CACHE.get("items")
        if isinstance(cached_items, list):
            return cached_items
    items = [
        (item.customer_id, item.name, _normalize_customer_name_for_dedupe(item.name))
        for item in CrmCustomer.objects.filter(deleted_at__isnull=True).only("customer_id", "name")
    ]
    _CUSTOMER_DEDUPE_INDEX_CACHE["version"] = version
    _CUSTOMER_DEDUPE_INDEX_CACHE["items"] = items
    return items


def _find_duplicate_customer_by_name(name: str, exclude_customer_id: str = "") -> CrmCustomer | None:
    normalized_name = _normalize_customer_name_for_dedupe(name)
    if not normalized_name:
        return None
    exclude_customer_id = str(exclude_customer_id or "").strip()
    for customer_id, customer_name, cached_normalized_name in _customer_dedupe_index():
        if exclude_customer_id and customer_id == exclude_customer_id:
            continue
        if cached_normalized_name == normalized_name:
            return SimpleNamespace(customer_id=customer_id, name=customer_name)
    return None


def _replace_customer_name_key(item: CrmCustomer) -> None:
    active_customers = list(
        CrmCustomer.objects.filter(deleted_at__isnull=True).only("customer_id", "name")
    )
    normalized_name = _normalize_customer_name_for_dedupe(item.name)
    if not normalized_name:
        raise IntegrityError("customer normalized name is empty")
    # The list/search cache is only a fast first check. Validate against live
    # rows before claiming a key, including legacy customers without a key.
    if any(row.pk != item.pk and _normalize_customer_name_for_dedupe(row.name) == normalized_name
           for row in active_customers):
        raise IntegrityError("customer normalized name already exists")
    keyed_customer_ids = set(
        CrmCustomerNameKey.objects.filter(customer_id__in=[row.customer_id for row in active_customers])
        .values_list("customer_id", flat=True)
    )
    missing_keys = []
    for customer in active_customers:
        if customer.customer_id in keyed_customer_ids:
            continue
        key = _normalize_customer_name_for_dedupe(customer.name)
        if key:
            missing_keys.append(CrmCustomerNameKey(normalized_name=key, customer_id=customer.customer_id))
    if missing_keys:
        CrmCustomerNameKey.objects.bulk_create(missing_keys, ignore_conflicts=True)
    CrmCustomerNameKey.objects.filter(customer_id=item.customer_id).exclude(normalized_name=normalized_name).delete()
    key, created = CrmCustomerNameKey.objects.get_or_create(
        normalized_name=normalized_name,
        defaults={"customer_id": item.customer_id},
    )
    if not created and str(key.customer_id) != str(item.customer_id):
        raise IntegrityError("customer normalized name already exists")


def _decimal(value, default=0):
    if value in (None, ""):
        return Decimal(default)
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(default)


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_mobile_request(request) -> bool:
    user_agent = str(request.META.get("HTTP_USER_AGENT") or "").lower()
    return any(token in user_agent for token in ("iphone", "ipad", "ipod", "android", "mobile", "harmonyos"))


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _safe_filename_part(value: str, default: str = "unknown") -> str:
    cleaned = re.sub(r"[\\/*?\"<>|\s]+", "_", str(value or "").strip())
    cleaned = re.sub(r"_+", "_", cleaned).strip("._")
    return cleaned[:48] or default


def _other_business_attachment_files_root() -> Path:
    return settings.BASE_DIR / "files"


def _other_business_attachment_root() -> Path:
    return _other_business_attachment_files_root() / CRM_OTHER_BUSINESS_ATTACHMENT_DIR


def _other_business_attachment_disk_path(path: str) -> Path | None:
    relative_path = str(path or "").strip().replace("\\", "/").lstrip("/")
    if not relative_path:
        return None
    root = _other_business_attachment_root().resolve()
    candidate = (_other_business_attachment_files_root() / relative_path).resolve()
    if candidate != root and root not in candidate.parents:
        return None
    return candidate


def _delete_other_business_attachment(path: str) -> None:
    disk_path = _other_business_attachment_disk_path(path)
    if disk_path is None:
        return
    try:
        disk_path.unlink(missing_ok=True)
    except OSError:
        return
    root = _other_business_attachment_root().resolve()
    current = disk_path.parent
    while current != root and root in current.parents:
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent


def _contract_attachment_root() -> Path:
    return settings.BASE_DIR / "files" / CRM_CONTRACT_ATTACHMENT_DIR


def _contract_attachment_files_root() -> Path:
    return settings.BASE_DIR / "files"


def _contract_attachment_id_for_text(value: str) -> str:
    digest = hashlib.sha1(str(value or "").encode("utf-8")).hexdigest()[:12]
    return f"contract-file-{digest}"


def _normalize_contract_attachment_item(value) -> dict | None:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        return {
            "id": _contract_attachment_id_for_text(text),
            "name": Path(text).name or text,
            "path": text,
            "size": 0,
            "uploadedAt": "",
            "uploadedBy": "",
        }
    if not isinstance(value, dict):
        return None
    path = str(value.get("path") or value.get("filePath") or value.get("localPath") or "").strip()
    name = str(value.get("name") or value.get("fileName") or Path(path).name or "").strip()
    if not path:
        return None
    size = 0
    try:
        size = max(0, int(value.get("size") or 0))
    except (TypeError, ValueError):
        size = 0
    return {
        "id": str(value.get("id") or _contract_attachment_id_for_text(path)).strip(),
        "name": name or Path(path).name or "合同文件",
        "path": path,
        "size": size,
        "uploadedAt": str(value.get("uploadedAt") or "").strip(),
        "uploadedBy": str(value.get("uploadedBy") or "").strip(),
    }


def _contract_attachments_from_value(value) -> list[dict]:
    if isinstance(value, list):
        raw_items = value
    elif isinstance(value, dict):
        raw_items = [value]
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            raw_items = [text]
        else:
            return _contract_attachments_from_value(parsed)
    else:
        return []
    items = []
    seen = set()
    for raw_item in raw_items:
        item = _normalize_contract_attachment_item(raw_item)
        if not item:
            continue
        dedupe_key = item.get("id") or item.get("path")
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        items.append(item)
    return items


def _contract_detail_attachments_from_value(value) -> list[dict]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    if not isinstance(value, dict):
        return []
    raw_files = []
    contract_files = value.get("attachments")
    if isinstance(contract_files, list):
        raw_files.extend(contract_files)
    product_lines = value.get("productLines")
    if not isinstance(product_lines, list):
        return _contract_attachments_from_value(raw_files)
    for line in product_lines:
        if not isinstance(line, dict):
            continue
        custom = line.get("custom")
        if not isinstance(custom, dict):
            continue
        files = custom.get("files")
        if isinstance(files, list):
            raw_files.extend(files)
    return _contract_attachments_from_value(raw_files)


def _opportunity_contract_attachments(item: CrmOpportunity) -> list[dict]:
    attachments = [
        *_contract_attachments_from_value(getattr(item, "contract_attachment", "")),
        *_contract_detail_attachments_from_value(getattr(item, "contract_details", {})),
        *_contract_info_attachments_from_html(getattr(item, "win_record", "")),
        *_contract_info_attachments_from_html(getattr(item, "contract_info", "")),
        *_contract_info_attachments_from_html(getattr(item, "failure_reason", "")),
    ]
    opportunity_id = str(getattr(item, "opportunity_id", "") or "").strip()
    if opportunity_id:
        for contract_details in CrmContract.objects.filter(
            opportunity_id=opportunity_id,
            deleted_at__isnull=True,
        ).values_list("details", flat=True):
            attachments.extend(_contract_detail_attachments_from_value(contract_details))
    result = []
    seen = set()
    for attachment in attachments:
        key = attachment.get("path") or attachment.get("id")
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(attachment)
    return result


def _serialize_contract_attachments(value) -> str:
    return json.dumps(_contract_attachments_from_value(value), ensure_ascii=False)


def _contract_attachment_history_label(value) -> str:
    attachments = _contract_attachments_from_value(value)
    if not attachments:
        return ""
    return f"{len(attachments)}个附件"


def _html_attr_from_tag(tag: str, name: str) -> str:
    pattern = rf"\s{name}\s*=\s*(['\"])(.*?)\1"
    match = re.search(pattern, str(tag or ""), re.IGNORECASE | re.DOTALL)
    return unescape(match.group(2).strip()) if match else ""


class _CrmRichTextSanitizer(HTMLParser):
    BLOCKED_CONTENT_TAGS = {"script", "style", "iframe", "object", "embed", "link", "meta"}
    ALLOWED_TAGS = {
        "a",
        "b",
        "blockquote",
        "br",
        "div",
        "em",
        "figcaption",
        "figure",
        "i",
        "img",
        "li",
        "ol",
        "p",
        "span",
        "strong",
        "ul",
    }
    VOID_TAGS = {"br", "img"}
    ALLOWED_ATTRS = {
        "a": {"href", "target", "rel", "data-contract-info-file", "data-contract-file-id", "data-contract-file-name", "data-contract-file-path", "data-contract-file-size"},
        "img": {"src", "alt", "data-contract-info-file", "data-contract-file-id", "data-contract-file-name", "data-contract-file-path", "data-contract-file-size"},
        "span": {"data-contract-info-file", "data-contract-file-id", "data-contract-file-name", "data-contract-file-path", "data-contract-file-size"},
        "div": {"data-contract-info-file", "data-contract-file-id", "data-contract-file-name", "data-contract-file-path", "data-contract-file-size"},
    }

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts: list[str] = []
        self.open_tags: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        normalized_tag = str(tag or "").lower()
        if normalized_tag in self.BLOCKED_CONTENT_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return
        if normalized_tag not in self.ALLOWED_TAGS:
            return
        safe_attrs = []
        allowed_attrs = self.ALLOWED_ATTRS.get(normalized_tag, set())
        for raw_name, raw_value in attrs:
            name = str(raw_name or "").lower()
            if name.startswith("on") or name not in allowed_attrs:
                continue
            value = str(raw_value or "")
            if name in {"href", "src"}:
                normalized_value = value.strip().lower()
                if normalized_value.startswith(("javascript:", "vbscript:", "data:text/html")):
                    continue
            safe_attrs.append(f'{name}="{escape(value, quote=True)}"')
        attr_text = f" {' '.join(safe_attrs)}" if safe_attrs else ""
        self.parts.append(f"<{normalized_tag}{attr_text}>")
        if normalized_tag not in self.VOID_TAGS:
            self.open_tags.append(normalized_tag)

    def handle_endtag(self, tag):
        normalized_tag = str(tag or "").lower()
        if normalized_tag in self.BLOCKED_CONTENT_TAGS:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth > 0:
            return
        if normalized_tag not in self.ALLOWED_TAGS or normalized_tag in self.VOID_TAGS:
            return
        if normalized_tag in self.open_tags:
            for index in range(len(self.open_tags) - 1, -1, -1):
                current = self.open_tags.pop()
                self.parts.append(f"</{current}>")
                if current == normalized_tag:
                    break

    def handle_data(self, data):
        if self.skip_depth > 0:
            return
        self.parts.append(escape(str(data or ""), quote=False))

    def handle_entityref(self, name):
        if self.skip_depth > 0:
            return
        self.parts.append(f"&{name};")

    def handle_charref(self, name):
        if self.skip_depth > 0:
            return
        self.parts.append(f"&#{name};")

    def html(self) -> str:
        while self.open_tags:
            self.parts.append(f"</{self.open_tags.pop()}>")
        return "".join(self.parts).strip()


def _sanitize_crm_rich_text_html(value: str) -> str:
    html = str(value or "")
    if not html:
        return ""
    sanitizer = _CrmRichTextSanitizer()
    try:
        sanitizer.feed(html)
        sanitizer.close()
    except Exception:
        return escape(unescape(re.sub(r"<[^>]+>", " ", html))).strip()
    return sanitizer.html()


def _contract_info_attachments_from_html(value: str) -> list[dict]:
    html = str(value or "")
    if not html:
        return []
    items = []
    seen = set()
    tag_pattern = r"<[^>]*data-contract-info-file\s*=\s*(['\"])1\1[^>]*>"
    for tag_match in re.finditer(tag_pattern, html, re.IGNORECASE | re.DOTALL):
        tag = tag_match.group(0)
        path = _html_attr_from_tag(tag, "data-contract-file-path")
        if not path:
            continue
        item = _normalize_contract_attachment_item({
            "id": _html_attr_from_tag(tag, "data-contract-file-id"),
            "name": _html_attr_from_tag(tag, "data-contract-file-name"),
            "path": path,
            "size": _html_attr_from_tag(tag, "data-contract-file-size"),
        })
        if not item:
            continue
        key = item.get("id") or item.get("path")
        if key in seen:
            continue
        seen.add(key)
        items.append(item)
    return items


def _contract_info_has_content(value: str) -> bool:
    html = str(value or "").strip()
    if not html:
        return False
    if _contract_info_attachments_from_html(html):
        return True
    text = re.sub(r"<[^>]+>", " ", html)
    text = unescape(text).replace("\xa0", " ")
    return bool(text.strip())


def _rich_text_history_label(value: str) -> str:
    html = str(value or "").strip()
    if not html:
        return ""
    attachments = _contract_info_attachments_from_html(html)
    image_count = len(re.findall(
        r"<img\b[^>]*data-contract-info-file\s*=\s*(['\"])1\1",
        html,
        re.IGNORECASE | re.DOTALL,
    ))
    file_count = max(0, len(attachments) - image_count)
    text_html = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", html, flags=re.IGNORECASE | re.DOTALL)
    text_html = re.sub(r"<br\s*/?>|</p>|</div>|</li>|</figcaption>", " ", text_html, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text_html)
    text = re.sub(r"\s+", " ", unescape(text).replace("\xa0", " ")).strip()
    if len(text) > 120:
        text = f"{text[:120]}..."
    parts = []
    if text:
        parts.append(text)
    if image_count:
        parts.append(f"{image_count}张图片")
    if file_count:
        parts.append(f"{file_count}个附件")
    return "；".join(parts) or ("已填写" if _contract_info_has_content(html) else "")


def _contract_attachment_disk_path(path: str) -> Path | None:
    raw_path = str(path or "").strip().lstrip("/\\")
    if not raw_path:
        return None
    root = _contract_attachment_root().resolve()
    files_root = _contract_attachment_files_root().resolve()
    candidate = (files_root / raw_path).resolve()
    if candidate == root or root in candidate.parents:
        return candidate
    return None


def _contract_attachment_path_key(path: str) -> str:
    normalized = _contract_attachment_disk_path(path)
    if normalized is None:
        return ""
    try:
        return normalized.relative_to(_contract_attachment_files_root().resolve()).as_posix()
    except ValueError:
        return ""


def _opportunity_contract_attachment_paths(item: CrmOpportunity) -> set[str]:
    return {
        normalized_path
        for attachment in _opportunity_contract_attachments(item)
        if (normalized_path := _contract_attachment_path_key(attachment.get("path")))
    }


def _referenced_contract_attachment_paths() -> set[str]:
    from .workbench_historical import referenced_attachment_paths

    referenced_paths: set[str] = set()
    fields = ("contract_attachment", "contract_details", "win_record", "contract_info", "failure_reason")
    for values in CrmOpportunity.objects.order_by().values_list(*fields).iterator(chunk_size=500):
        item = SimpleNamespace(**dict(zip(fields, values)))
        referenced_paths.update(_opportunity_contract_attachment_paths(item))
    for details in CrmContract.objects.filter(deleted_at__isnull=True).order_by().values_list("details", flat=True).iterator(chunk_size=500):
        for attachment in _contract_detail_attachments_from_value(details):
            if normalized_path := _contract_attachment_path_key(attachment.get("path")):
                referenced_paths.add(normalized_path)
    referenced_paths.update(referenced_attachment_paths())
    return referenced_paths


def _prune_empty_contract_attachment_directories(start_path: Path) -> None:
    root = _contract_attachment_root().resolve()
    current = start_path.resolve()
    while current != root and root in current.parents:
        try:
            current.rmdir()
        except OSError:
            break
        current = current.parent


def _delete_contract_attachment_paths(paths) -> int:
    normalized_paths = {
        normalized_path
        for path in paths
        if (normalized_path := _contract_attachment_path_key(path))
    }
    if not normalized_paths:
        return 0
    try:
        removable_paths = normalized_paths - _referenced_contract_attachment_paths()
    except Exception:
        return 0
    deleted = 0
    for path in removable_paths:
        disk_path = _contract_attachment_disk_path(path)
        if disk_path is None or not disk_path.is_file():
            continue
        try:
            disk_path.unlink()
        except OSError:
            continue
        deleted += 1
        _prune_empty_contract_attachment_directories(disk_path.parent)
    return deleted


def _cleanup_orphan_contract_attachments(*, max_age_seconds: int = 24 * 60 * 60, force: bool = False) -> int:
    if not force and not _cache_add("crm:contract-attachments:orphan-cleanup", str(time.time()), ttl=60 * 60):
        return 0
    root = _contract_attachment_root()
    if not root.exists():
        return 0
    cutoff = time.time() - max(0, int(max_age_seconds))
    try:
        referenced_paths = _referenced_contract_attachment_paths()
    except Exception:
        return 0
    orphan_paths = []
    for disk_path in root.rglob("*"):
        if not disk_path.is_file():
            continue
        try:
            modified_at = disk_path.stat().st_mtime
            relative_path = disk_path.resolve().relative_to(_contract_attachment_files_root().resolve()).as_posix()
        except (OSError, ValueError):
            continue
        if modified_at <= cutoff and relative_path not in referenced_paths:
            orphan_paths.append(relative_path)
    return _delete_contract_attachment_paths(orphan_paths)


def _visit_photo_url_max_age() -> int:
    configured = int(getattr(settings, "CRM_VISIT_PHOTO_URL_MAX_AGE", 900) or 900)
    return max(60, CRM_VISIT_LIST_CACHE_TTL + 60, configured)


def _signed_visit_photo_url(path: str, request, *, visit_id: str = "") -> str:
    media_path = str(path or "").strip().lstrip("/")
    user_id = get_request_permission_user_id(request)
    if not media_path or not user_id or not visit_id:
        return ""
    token = signing.dumps(
        {"path": media_path, "userId": user_id, "visitId": str(visit_id)},
        salt=CRM_VISIT_PHOTO_SIGNING_SALT,
        compress=True,
    )
    relative_url = f"/images/{quote(media_path, safe='/')}?token={quote(token, safe='')}"
    return request.build_absolute_uri(relative_url)


def _media_path_from_value(value: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    if raw.startswith("images/"):
        return raw.removeprefix("images/").lstrip("/")
    if raw.startswith(settings.MEDIA_URL):
        return raw.removeprefix(settings.MEDIA_URL).lstrip("/")
    parsed = urlparse(raw)
    if parsed.path.startswith(settings.MEDIA_URL):
        return parsed.path.removeprefix(settings.MEDIA_URL).lstrip("/")
    return ""


def _normalize_visit_photo_urls(photos, request, *, visit_id: str = "") -> list:
    normalized = []
    for raw_photo in _list(photos):
        if isinstance(raw_photo, str):
            media_path = _media_path_from_value(raw_photo)
            normalized.append(_signed_visit_photo_url(media_path, request, visit_id=visit_id) if media_path else raw_photo)
            continue
        if not isinstance(raw_photo, dict):
            continue
        photo = {**raw_photo}
        media_path = ""
        for key in ("localPath", "localUrl", "url", "previewUrl", "thumbUrl", "downloadUrl"):
            media_path = _media_path_from_value(photo.get(key))
            if media_path:
                break
        if media_path:
            media_url = _signed_visit_photo_url(media_path, request, visit_id=visit_id)
            photo["url"] = media_url
            photo["localUrl"] = media_url
            photo["localPath"] = f"images/{media_path}"
        normalized.append(photo)
    return normalized


def _photo_source_url(photo: dict) -> str:
    for key in ("url", "remoteUrl", "thumbUrl", "previewUrl", "downloadUrl"):
        value = str(photo.get(key) or "").strip()
        if value.lower().startswith(("http://", "https://")):
            return value
    return ""


def _visit_photo_host_allowed(hostname: str) -> bool:
    normalized = str(hostname or "").strip().lower().rstrip(".")
    return bool(normalized) and any(
        normalized == suffix or normalized.endswith(f".{suffix}")
        for suffix in CRM_VISIT_PHOTO_ALLOWED_HOST_SUFFIXES
    )


def _validated_visit_photo_url(value: str) -> str:
    raw = str(value or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("签到照片地址不合法")
    if not _visit_photo_host_allowed(parsed.hostname):
        raise ValueError("签到照片地址不在允许的图片域名内")
    try:
        addresses = {
            row[4][0]
            for row in socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
        }
    except OSError as exc:
        raise ValueError("签到照片域名无法解析") from exc
    if not addresses:
        raise ValueError("签到照片域名无法解析")
    for address in addresses:
        try:
            parsed_ip = ipaddress.ip_address(address)
        except ValueError as exc:
            raise ValueError("签到照片域名解析结果不合法") from exc
        if not parsed_ip.is_global:
            raise ValueError("签到照片地址不能指向内网")
    return raw


def _download_visit_photo(source_url: str) -> bytes:
    current_url = _validated_visit_photo_url(source_url)
    for _redirect in range(4):
        with requests.get(
            current_url,
            timeout=(5, 15),
            stream=True,
            allow_redirects=False,
            headers={"Accept": "image/*"},
        ) as response:
            if response.is_redirect or response.is_permanent_redirect:
                location = str(response.headers.get("Location") or "").strip()
                if not location:
                    raise ValueError("签到照片重定向地址为空")
                current_url = _validated_visit_photo_url(requests.compat.urljoin(current_url, location))
                continue
            response.raise_for_status()
            content_type = str(response.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if content_type and not content_type.startswith("image/"):
                raise ValueError("签到照片地址返回的不是图片")
            content_length = _int_or_none(response.headers.get("Content-Length"))
            if content_length is not None and content_length > CRM_VISIT_PHOTO_MAX_DOWNLOAD_SIZE:
                raise ValueError("签到照片文件过大")
            chunks = []
            total_size = 0
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                total_size += len(chunk)
                if total_size > CRM_VISIT_PHOTO_MAX_DOWNLOAD_SIZE:
                    raise ValueError("签到照片文件过大")
                chunks.append(chunk)
            if not chunks:
                raise ValueError("签到照片内容为空")
            return b"".join(chunks)
    raise ValueError("签到照片重定向次数过多")


def _save_compressed_jpeg(image, output_path, target_bytes: int = 50 * 1024) -> int:
    best_content = None
    for max_side in (900, 720, 560, 440, 360, 300, 240):
        candidate = image.copy()
        candidate.thumbnail((max_side, max_side))
        for quality in (58, 48, 40, 32, 26, 20, 16, 12, 9):
            buffer = BytesIO()
            candidate.save(buffer, format="JPEG", quality=quality, optimize=True, progressive=True)
            content = buffer.getvalue()
            if best_content is None or len(content) < len(best_content):
                best_content = content
            if len(content) <= target_bytes:
                output_path.write_bytes(content)
                return len(content)
    output_path.write_bytes(best_content or b"")
    return len(best_content or b"")


def _visit_local_photo_paths(photos) -> set[str]:
    paths = set()
    for photo in _list(photos):
        values = [photo] if isinstance(photo, str) else [photo.get(key) for key in (
            "localPath", "localUrl", "url", "previewUrl", "thumbUrl", "downloadUrl",
        )] if isinstance(photo, dict) else []
        paths.update(path for value in values if (path := _media_path_from_value(value)))
    return paths


def _visit_photo_file_exists(media_path: str) -> bool:
    try:
        root = Path(settings.MEDIA_ROOT).resolve()
        path = Path(safe_join(root, media_path)).resolve()
        return path.is_relative_to(root) and path.is_file()
    except (SuspiciousFileOperation, OSError, ValueError):
        return False


def _save_visit_photo_to_local(photo: dict, *, item: CrmVisit, request, index: int) -> dict:
    for key in ("localPath", "localUrl", "url", "previewUrl", "thumbUrl", "downloadUrl"):
        media_path = _media_path_from_value(photo.get(key))
        if media_path:
            if item._state.adding or media_path not in _visit_local_photo_paths(item.photos):
                return {"storeError": "不能引用其他拜访的签到照片，请重新拍照"}
            if not _visit_photo_file_exists(media_path):
                return {"storeError": "签到照片不存在，请重新拍照"}
            canonical_path = f"images/{media_path}"
            normalized_photo = {**photo}
            for candidate_key in ("localPath", "localUrl", "url", "previewUrl", "thumbUrl", "downloadUrl"):
                if _media_path_from_value(normalized_photo.get(candidate_key)):
                    normalized_photo[candidate_key] = canonical_path
            normalized_photo.update({
                "url": canonical_path,
                "localUrl": canonical_path,
                "localPath": canonical_path,
            })
            return normalized_photo
    source_url = _photo_source_url(photo)
    if not source_url:
        return photo

    now = timezone.localtime()
    year = str(now.year)
    visitor = _safe_filename_part(item.visitor or _actor(request), "visitor")
    timestamp = f"{now:%Y%m%d}_{now.hour}:{now.minute:02d}:{now.second:02d}"
    suffix = f"_{index + 1}_{uuid.uuid4().hex[:12]}"
    relative_path = f"{year}/{visitor}_{timestamp}{suffix}.jpg"
    output_dir = settings.MEDIA_ROOT / year
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{visitor}_{timestamp}{suffix}.jpg"

    try:
        raw_content = _download_visit_photo(source_url)
        try:
            from PIL import Image, ImageOps

            image = Image.open(BytesIO(raw_content))
            if int(image.width or 0) * int(image.height or 0) > 40_000_000:
                raise ValueError("签到照片像素尺寸过大")
            image.verify()
            image = Image.open(BytesIO(raw_content))
            image = ImageOps.exif_transpose(image)
            if image.mode not in {"RGB", "L"}:
                image = image.convert("RGB")
            _save_compressed_jpeg(image, output_path)
        except ImportError as exc:
            raise ValueError("服务器缺少图片处理组件") from exc
        except Exception as exc:
            raise ValueError("签到照片内容无法识别") from exc
        return {
            **photo,
            "remoteUrl": source_url,
            "url": f"images/{relative_path}",
            "localUrl": f"images/{relative_path}",
            "localPath": f"images/{relative_path}",
            "fileName": output_path.name,
            "storedAt": now.isoformat(),
        }
    except Exception as exc:
        output_path.unlink(missing_ok=True)
        return {"storeError": str(exc)}


def _localize_visit_photos(photos, *, item: CrmVisit, request) -> list:
    localized = []
    for index, raw_photo in enumerate(_list(photos)):
        if isinstance(raw_photo, str):
            raw_photo = {"url": raw_photo}
        if not isinstance(raw_photo, dict):
            continue
        localized.append(_save_visit_photo_to_local(raw_photo, item=item, request=request, index=index))
    return localized


def _visit_submission_photo_identity(photos) -> str:
    for raw_photo in _list(photos):
        if isinstance(raw_photo, str):
            source = raw_photo.strip()
            if source:
                return source
            continue
        if not isinstance(raw_photo, dict):
            continue
        source = ""
        for key in (
            "mediaId",
            "media_id",
            "id",
            "remoteUrl",
            "url",
            "localId",
            "local_id",
            "localPath",
        ):
            source = str(raw_photo.get(key) or "").strip()
            if source:
                break
        if not source:
            raw = raw_photo.get("raw")
            if isinstance(raw, list) and raw:
                source = str(raw[0] or "").strip()
            elif isinstance(raw, str):
                source = raw.strip()
        if source:
            captured_at = str(raw_photo.get("capturedAt") or raw_photo.get("captured_at") or "").strip()
            return f"{source}|{captured_at}"
    return ""


def _visit_submission_key(data: dict, visitor_user_id: str) -> str:
    explicit_key = str(data.get("submissionKey") or data.get("submission_key") or "").strip()
    source = f"client:{explicit_key}" if explicit_key else _visit_submission_photo_identity(data.get("photos"))
    normalized_visitor_user_id = str(visitor_user_id or "").strip()
    if not source or not normalized_visitor_user_id:
        return ""
    raw = json.dumps(
        {"visitorUserId": normalized_visitor_user_id, "source": source},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _visit_create_identity(data: dict, request) -> tuple[str, str]:
    explicit_id = _str(data, "id").strip()
    visitor_user_id = _str(data, "visitorUserId").strip() or str(
        _crm_request_context(request).get("user_id") or ""
    ).strip()
    submission_key = _visit_submission_key(data, visitor_user_id)
    if explicit_id:
        return explicit_id, submission_key
    if submission_key:
        return f"visit-{submission_key[:24]}", submission_key
    return _id("visit"), ""


def _existing_visit_for_submission(data: dict, request, visit_id: str, submission_key: str) -> CrmVisit | None:
    current_user_id = str(_crm_request_context(request).get("user_id") or "").strip()
    if not current_user_id:
        return None
    existing = CrmVisit.objects.filter(visit_id=visit_id, visitor_user_id=current_user_id).first()
    if existing is not None:
        return existing
    if not submission_key or str(data.get("submissionKey") or data.get("submission_key") or "").strip():
        return None
    customer_id = _str(data, "customerId").strip()
    start_time = _str(data, "startTime").strip()
    photo_identity = _visit_submission_photo_identity(data.get("photos"))
    if not customer_id or not start_time or not photo_identity:
        return None
    candidates = CrmVisit.objects.filter(
        visitor_user_id=current_user_id,
        customer_id=customer_id,
        start_time=start_time,
        deleted_at__isnull=True,
    ).order_by("created_at")[:100]
    return next(
        (
            candidate
            for candidate in candidates
            if _visit_submission_photo_identity(candidate.photos) == photo_identity
        ),
        None,
    )


def _deduplicated_visit_response(item: CrmVisit, request) -> JsonResponse:
    return JsonResponse({
        "item": serialize_visit(item, request),
        "deduplicated": True,
    })


def _has_visit_photo(photos) -> bool:
    for photo in _list(photos):
        if isinstance(photo, str) and _media_path_from_value(photo):
            return True
        if not isinstance(photo, dict):
            continue
        for key in ("localPath", "localUrl", "url"):
            if _media_path_from_value(photo.get(key)):
                return True
    return False


@require_GET
def visit_photo_download(request, media_path: str):
    user_id = get_request_permission_user_id(request)
    token = str(request.GET.get("token") or "").strip()
    if not user_id or not token:
        return JsonResponse({"error": "签到照片链接无效或已过期"}, status=403)
    try:
        payload = signing.loads(
            token,
            salt=CRM_VISIT_PHOTO_SIGNING_SALT,
            max_age=_visit_photo_url_max_age(),
        )
    except (signing.BadSignature, signing.SignatureExpired):
        return JsonResponse({"error": "签到照片链接无效或已过期"}, status=403)
    signed_path = str(payload.get("path") or "").strip() if isinstance(payload, dict) else ""
    signed_user_id = str(payload.get("userId") or "").strip() if isinstance(payload, dict) else ""
    normalized_path = str(media_path or "").strip().lstrip("/")
    if not normalized_path or signed_path != normalized_path or signed_user_id != user_id:
        return JsonResponse({"error": "无权访问该签到照片"}, status=403)
    visit_id = str(payload.get("visitId") or "").strip()
    visit = CrmVisit.objects.filter(pk=visit_id).only("photos").first() if visit_id else None
    if visit is None or normalized_path not in _visit_local_photo_paths(visit.photos):
        return JsonResponse({"error": "签到照片链接无效，请刷新后重试"}, status=403)
    try:
        file_path = Path(safe_join(settings.MEDIA_ROOT, normalized_path))
    except (SuspiciousFileOperation, ValueError):
        return JsonResponse({"error": "签到照片不存在"}, status=404)
    if not file_path.is_file():
        return JsonResponse({"error": "签到照片不存在"}, status=404)
    content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    response = FileResponse(file_path.open("rb"), content_type=content_type)
    response["Cache-Control"] = f"private, max-age={min(_visit_photo_url_max_age(), 300)}, no-transform"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _finite_number(value) -> bool:
    if value in (None, ""):
        return False
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)


def _has_visit_location(item: CrmVisit) -> bool:
    if not str(item.address or "").strip():
        return False
    location = _dict(item.location)
    latitude = location.get("latitude", location.get("lat"))
    longitude = location.get("longitude", location.get("lng"))
    if not (_finite_number(latitude) and _finite_number(longitude)):
        return False
    return -90 <= float(latitude) <= 90 and -180 <= float(longitude) <= 180


def _actor(request) -> str:
    return str(getattr(request, "auth_user_id", "") or "")


def _actor_profile(request) -> tuple[str, str]:
    user_id = _actor(request)
    employee = Employee.objects.filter(user_id=user_id).only("user_id", "name").first() if user_id else None
    return user_id, str(getattr(employee, "name", "") or "").strip()


def _record_crm_history(request, module: str, target_id: str, target_name: str, action: str, summary: str) -> None:
    normalized_target_id = str(target_id or "").strip()
    if not normalized_target_id:
        return
    actor_user_id, actor_name = _actor_profile(request)
    CrmHistoryLog.objects.create(
        module=str(module or "").strip(),
        target_id=normalized_target_id,
        target_name=str(target_name or "").strip(),
        action=str(action or "").strip(),
        summary=str(summary or "").strip(),
        actor_user_id=actor_user_id,
        actor_name=actor_name,
    )


def _history_decimal(value) -> str:
    try:
        decimal_value = Decimal(str(value or 0))
    except (InvalidOperation, ValueError, TypeError):
        return str(value or "").strip()
    formatted = format(decimal_value.normalize(), "f")
    return formatted.rstrip("0").rstrip(".") if "." in formatted else formatted


def _history_scalar(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, Decimal):
        return _history_decimal(value)
    if isinstance(value, (int, float)):
        return _history_decimal(value)
    return str(value).strip()


def _opportunity_auxiliary_expenses_history_label(value) -> str:
    rows = []
    for row in _normalize_opportunity_auxiliary_expenses(value):
        details = []
        if row["payer"]:
            details.append(f"承担方：{row['payer']}")
        if row["budget"]:
            details.append(f"费用预算：{_history_decimal(row['budget'])}")
        if row["note"]:
            details.append(f"说明/计算公式：{' '.join(row['note'].split())}")
        if details:
            rows.append(f"{row['name']}（{'；'.join(details)}）")
    return "；".join(rows)


def _opportunity_contract_details_history_label(value) -> str:
    details = _normalize_opportunity_contract_details(value)
    sections = []
    if details["contractNo"]:
        sections.append(f"合同编号：{details['contractNo']}")
    if details["buyerName"]:
        sections.append(f"甲方名称：{details['buyerName']}")
    if details["warrantyStatus"]:
        sections.append(f"质保情况：{details['warrantyStatus']}")
    if details["warrantyYears"] != "":
        sections.append(f"质保年限：{details['warrantyYears']}年")
    product_lines = details["productLines"]
    if product_lines:
        line_field_labels = (
            ("id", "ID"),
            ("productId", "来源产品ID"),
            ("kingdeeCode", "产品内部编码"),
            ("productName", "名称"),
            ("productCode", "代码"),
            ("specModel", "规格型号"),
            ("brandModel", "品牌型号"),
            ("description", "说明"),
            ("unit", "单位"),
            ("factoryPrice", "出厂价"),
            ("salePrice", "销售价"),
            ("quantity", "数量"),
            ("taxRate", "税率"),
            ("productType", "类型"),
            ("remark", "备注"),
            ("volume", "单件体积"),
            ("weight", "单件重量"),
            ("transportKmPrice", "运输公里单价"),
            ("unloadUnitPrice", "卸货单价"),
            ("stairsUnitPrice", "搬楼单价"),
            ("installUnitPrice", "安装单价"),
            ("debugUnitPrice", "调试单价"),
            ("standardLeadDays", "标准货期天数"),
        )
        line_summaries = []
        for index, row in enumerate(product_lines, start=1):
            line_parts = []
            for key, label in line_field_labels:
                value_text = _history_scalar(row.get(key))
                if value_text:
                    suffix = "%" if key == "taxRate" else ""
                    line_parts.append(f"{label}：{value_text}{suffix}")
            custom = row.get("custom") if isinstance(row.get("custom"), dict) else None
            if custom is not None:
                custom_labels = (
                    ("size", "尺寸"),
                    ("color", "颜色"),
                    ("function", "功能"),
                    ("packaging", "包装"),
                    ("logo", "Logo"),
                    ("other", "其他"),
                    ("notes", "备注"),
                )
                custom_parts = [
                    f"{label}：{_history_scalar(custom.get(key))}"
                    for key, label in custom_labels
                    if _history_scalar(custom.get(key))
                ]
                custom_parts.append(f"客户确认：{'是' if custom.get('confirmed') is True else '否'}")
                if custom.get("confirmedAt"):
                    custom_parts.append(f"确认时间：{custom['confirmedAt']}")
                files = _contract_attachments_from_value(custom.get("files"))
                if files:
                    custom_parts.append(f"附件：{'、'.join(item['name'] for item in files)}")
                line_parts.append(f"定制信息（{'；'.join(custom_parts)}）")
            line_summaries.append(f"第{index}条（{'；'.join(line_parts)}）")
        sections.append(f"产品明细{len(product_lines)}条：{'；'.join(line_summaries)}")
    payment = details["payment"]
    if payment["mode"] == "manual":
        manual_term = f"（{payment['manualTerm']}）" if payment["manualTerm"] else ""
        sections.append(f"付款方式：手工约定{manual_term}")
    elif payment["advancePercent"] != 30:
        sections.append(f"付款方式：标准付款，预付款{_history_decimal(payment['advancePercent'])}%")
    delivery = details["delivery"]
    delivery_labels = (
        ("date", "交货日期"),
        ("standardLeadDays", "标准货期天数"),
        ("leadTimeText", "货期说明"),
        ("packageRequirement", "包装要求"),
        ("transportRequirement", "运输要求"),
        ("address", "收货地址"),
        ("consignee", "收货人"),
        ("phone", "联系电话"),
    )
    delivery_parts = [f"{label}：{delivery[key]}" for key, label in delivery_labels if delivery[key]]
    if delivery_parts:
        sections.append(f"发货信息：{'；'.join(delivery_parts)}")
    clause_labels = (
        ("quality", "质量约定"),
        ("invoice", "发票约定"),
        ("custodySignoff", "保管权交接与签收"),
        ("ownershipTransfer", "物权交接"),
        ("breach", "违约责任"),
        ("forceMajeure", "不可抗力"),
        ("dispute", "争议解决"),
        ("other", "其他条款"),
    )
    clause_parts = [f"{label}：{details['clauses'][key]}" for key, label in clause_labels if details["clauses"][key]]
    if clause_parts:
        sections.append(f"格式条款：{'；'.join(clause_parts)}")
    if details["internal"]["reviewNote"]:
        sections.append(f"内部审核：{details['internal']['reviewNote']}")
    return "；".join(sections)


def _history_compact_dict(value: dict) -> str:
    if not isinstance(value, dict):
        return _history_scalar(value)
    parts = []
    for key in ("name", "phone", "wechat", "position", "vendor", "detail", "ability", "accept", "vote", "address"):
        text = _history_scalar(value.get(key))
        if text:
            parts.append(text)
    if parts:
        return " / ".join(parts)
    return json.dumps(value, ensure_ascii=False, sort_keys=True) if value else ""


def _history_format_value(value) -> str:
    if isinstance(value, list):
        parts = []
        for item in value:
            text = _history_compact_dict(item) if isinstance(item, dict) else _history_scalar(item)
            if text:
                parts.append(text)
        return "、".join(parts)
    if isinstance(value, dict):
        return _history_compact_dict(value)
    return _history_scalar(value)


def _history_display(value) -> str:
    return _history_format_value(value) or "-"


def _history_has_value(value) -> bool:
    formatted = _history_format_value(value)
    return bool(formatted and formatted != "0")


def _history_change_line(label: str, old_value, new_value) -> str:
    return f"【{label}】{_history_display(old_value)} > {_history_display(new_value)}"


def _history_diff_lines(before: dict, after: dict, fields: list[tuple[str, str]]) -> list[str]:
    lines = []
    for key, label in fields:
        old_value = _history_format_value(before.get(key))
        new_value = _history_format_value(after.get(key))
        if old_value != new_value:
            lines.append(_history_change_line(label, old_value, new_value))
    return lines


def _history_create_lines(after: dict, fields: list[tuple[str, str]]) -> list[str]:
    return [
        _history_change_line(label, "", after.get(key))
        for key, label in fields
        if _history_has_value(after.get(key))
    ]


def _history_summary(title: str, lines: list[str]) -> str:
    clean_lines = [line for line in lines if str(line or "").strip()]
    return "\n".join([title, *clean_lines]) if clean_lines else title


def _opportunity_stage_names_for_display(value: str) -> str:
    normalized_value = str(value or "")
    for legacy_stage, current_stage in OPPORTUNITY_STAGE_RENAME_ALIASES.items():
        normalized_value = normalized_value.replace(legacy_stage, current_stage)
    return normalized_value


def _history_summary_for_display(value: str) -> str:
    lines = []
    for raw_line in str(value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        if not re.search(r"<[a-z][\s\S]*>", line, flags=re.IGNORECASE):
            lines.append(line)
            continue
        label_match = re.match(r"^(【[^】]+】)([\s\S]*)$", line)
        if label_match:
            lines.append(f"{label_match.group(1)}{_rich_text_history_label(label_match.group(2)) or '已填写'}")
        else:
            lines.append(_rich_text_history_label(line) or line)
    return "\n".join(lines)


CUSTOMER_HISTORY_FIELDS = [
    ("name", "客户名称"),
    ("addressScope", "国内/国外"),
    ("countryName", "国家"),
    ("district", "区县"),
    ("taxNumber", "税号"),
    ("bankName", "开户行"),
    ("bankAccount", "账号"),
    ("businessAddress", "工商地址"),
    ("businessPhone", "工商电话"),
    ("categoryLevel1", "客户一级分类"),
    ("categoryLevel2", "客户二级分类"),
    ("industry", "终端用户分类"),
    ("level", "客户级别"),
    ("province", "省份"),
    ("city", "城市"),
    ("address", "详细地址"),
    ("remark", "备注"),
    ("owner", "业务员"),
    ("participants", "参与人员"),
    ("historicalRevenue", "历史成交"),
    ("currentRevenue", "商机金额"),
    ("thisYearRevenue", "当年成交"),
    ("opportunityCount", "商机数"),
    ("status", "状态"),
]

CUSTOMER_TRANSFER_HISTORY_FIELDS = [
    ("owner", "业务员"),
    ("participants", "参与人员"),
]

CONTACT_HISTORY_FIELDS = [
    ("name", "姓名"),
    ("phone", "手机"),
    ("wechat", "微信"),
    ("position", "职位"),
    ("remark", "备注"),
]

VISIT_HISTORY_FIELDS = [
    ("customerName", "客户名称"),
    ("visitor", "拜访人员"),
    ("participants", "同行人员"),
    ("purpose", "拜访目的"),
    ("startTime", "拜访时间"),
    ("endTime", "结束时间"),
    ("address", "当前位置"),
    ("province", "省份"),
    ("city", "城市"),
    ("contacts", "联系人"),
    ("result", "拜访结果"),
    ("summary", "拜访总结"),
    ("remark", "备注"),
    ("photoCount", "签到凭证"),
    ("status", "状态"),
]

OPPORTUNITY_HISTORY_FIELDS = [
    ("name", "商机名称"),
    ("customerName", "客户名称"),
    ("signingCustomerName", "签订单位"),
    ("signingCustomerArea", "签订单位省市区域"),
    ("dealerCustomerName", "经销商用户"),
    ("dealerCustomerArea", "经销商省市区域"),
    ("stage", "商机阶段"),
    ("opportunityStatus", "商机状态"),
    ("owner", "业务员"),
    ("solutionOwnerName", "负责方案"),
    ("participants", "参与人员"),
    ("orderType", "订单类型"),
    ("integrationWorkTypes", "项目销售内容"),
    ("integrationEngineeringArea", "工程施工面积"),
    ("integrationWiringClassrooms", "布线教室"),
    ("integrationEquipmentClassrooms", "设备教室"),
    ("integrationFurnitureClassrooms", "家具教室"),
    ("cableIncluded", "项目是否有线缆需求"),
    ("cableParticipatable", "线缆我方是否可参与"),
    ("cableNotParticipateReason", "线缆不可参与原因"),
    ("projectSituation", "项目主被动情况"),
    ("bidControlLevel", "控标参数"),
    ("bidScoreLevel", "评分标准"),
    ("bidStrategy", "攻防逻辑"),
    ("projectTime", "项目时间"),
    ("expectedCompletionStartDate", "预计完成开始日期"),
    ("expectedCompletionEndDate", "预计完成结束日期"),
    ("deadlineMustFinish", "是否期限内必须完成"),
    ("totalAmount", "项目总金额"),
    ("ourAmount", "我方金额"),
    ("probability", "成功率"),
    ("leadSource", "线索来源"),
    ("lecaiAnnouncementId", "乐采公告ID"),
    ("keyPerson", "终端用户关键人"),
    ("overview", "项目概况"),
    ("purchaseNeed", "采购需求"),
    ("classroomCount", "涉及教室间数"),
    ("stageDesc", "当前阶段描述"),
    ("bidTime", "投标时间"),
    ("bidRemark", "投标备注"),
    ("winRecord", "中标记录"),
    ("contractInfo", "合同记录"),
    ("contractNo", "合同编号"),
    ("orderTime", "订单时间"),
    ("contractSigningDate", "签订日期"),
    ("contractType", "合同种类"),
    ("signingCompany", "签订公司"),
    ("auxiliaryExpenses", "辅助费用信息"),
    ("contractDetails", "合同明细"),
    ("failureReason", "失败放弃说明"),
    ("canParticipate", "我们能参与的产品"),
    ("cannotParticipate", "不能参与产品及原因"),
    ("source", "来源"),
    ("expectedCloseDate", "预计成交日期"),
    ("lastFollowTime", "最近跟进时间"),
    ("recordStatus", "记录状态"),
]

INTEGRATOR_HISTORY_FIELDS = [
    ("name", "名称"),
    ("ability", "渠道能力"),
    ("accept", "是否认可报价"),
    ("vote", "是否认投我们产品"),
]

COMPETITOR_HISTORY_FIELDS = [
    ("vendor", "厂商"),
    ("detail", "跟进情况及价格"),
]


def _customer_history_snapshot(item: CrmCustomer) -> dict:
    category_level1, category_level2 = _customer_category_display_names(item)
    return {
        "name": item.name,
        "addressScope": "国外" if item.address_scope == "overseas" else "国内",
        "countryName": item.country_name,
        "district": item.district,
        "taxNumber": item.tax_number,
        "bankName": item.bank_name,
        "bankAccount": item.bank_account,
        "businessAddress": item.business_address,
        "businessPhone": item.business_phone,
        "industry": item.industry,
        "categoryLevel1": category_level1,
        "categoryLevel2": category_level2,
        "level": item.level,
        "province": item.province,
        "city": item.city,
        "address": item.address,
        "remark": item.remark,
        "owner": item.owner,
        "ownerUserId": item.owner_user_id,
        "participants": deepcopy(_list(item.participants)),
        "participantUserIds": deepcopy(_list(item.participant_user_ids)),
        "historicalRevenue": item.historical_revenue,
        "currentRevenue": item.current_revenue,
        "thisYearRevenue": item.this_year_revenue,
        "opportunityCount": item.opportunity_count,
        "status": "回收站" if item.deleted_at else "正常",
    }


def _contact_history_snapshot(item: CrmCustomerContact) -> dict:
    return {
        "id": item.contact_id,
        "name": item.name,
        "phone": item.phone,
        "wechat": item.wechat,
        "position": item.position,
        "remark": item.remark,
    }


def _visit_history_snapshot(item: CrmVisit) -> dict:
    photos = _list(item.photos)
    return {
        "customerId": item.customer_id or "",
        "customerName": item.customer_name,
        "visitor": item.visitor,
        "visitorUserId": item.visitor_user_id,
        "participants": [person["name"] for person in visit_participants(item)],
        "purpose": item.purpose,
        "startTime": item.start_time,
        "endTime": item.end_time,
        "address": item.address,
        "province": item.province,
        "city": item.city,
        "contacts": deepcopy(_list(item.contacts)),
        "result": item.result,
        "summary": item.summary,
        "remark": item.remark,
        "photoCount": f"{len(photos)}张" if photos else "",
        "status": "回收站" if item.deleted_at else "正常",
    }


def _opportunity_history_snapshot(item: CrmOpportunity, *, include_children: bool = False) -> dict:
    contract_type, contract_details = _normalize_contract_type_with_details(
        item.contract_type,
        item.contract_details,
    )
    snapshot = {
        "customerId": item.customer_id or "",
        "name": item.name,
        "customerName": item.customer_name,
        "signingCustomerId": item.signing_customer_id or "",
        "signingCustomerName": item.signing_customer_name,
        "signingCustomerArea": "-".join(
            part
            for part in [
                item.signing_customer.province if item.signing_customer else "",
                item.signing_customer.city if item.signing_customer else "",
            ]
            if str(part or "").strip()
        ),
        "dealerCustomerId": item.dealer_customer_id,
        "dealerCustomerName": item.dealer_customer_name,
        "dealerCustomerArea": "-".join(
            part for part in [item.dealer_customer_province, item.dealer_customer_city] if str(part or "").strip()
        ),
        "stage": _normalize_opportunity_stage(item.stage),
        "opportunityStatus": _normalize_opportunity_status(item.status),
        "owner": item.owner,
        "ownerUserId": item.owner_user_id,
        "solutionOwnerName": item.solution_owner_name,
        "solutionOwnerUserId": item.solution_owner_user_id,
        "participants": deepcopy(_list(item.participants)),
        "participantUserIds": deepcopy(_list(item.participant_user_ids)),
        "orderType": _normalize_opportunity_order_type(item.order_type),
        "integrationWorkTypes": deepcopy(_normalize_opportunity_integration_work_types(item.integration_work_types)),
        "integrationEngineeringArea": item.integration_engineering_area,
        "integrationWiringClassrooms": item.integration_wiring_classrooms,
        "integrationEquipmentClassrooms": item.integration_equipment_classrooms,
        "integrationFurnitureClassrooms": item.integration_furniture_classrooms,
        "cableIncluded": _normalize_opportunity_cable_included(item.cable_included),
        "cableParticipatable": _normalize_opportunity_cable_participatable(item.cable_participatable),
        "cableNotParticipateReason": item.cable_not_participate_reason,
        "projectSituation": _normalize_opportunity_project_situation(item.project_situation),
        "bidControlLevel": _normalize_opportunity_bid_control_level(item.bid_control_level),
        "bidScoreLevel": _normalize_opportunity_bid_score_level(item.bid_score_level),
        "bidStrategy": item.bid_strategy,
        "projectTime": item.project_time,
        "expectedCompletionStartDate": item.expected_completion_start_date,
        "expectedCompletionEndDate": item.expected_completion_end_date,
        "deadlineMustFinish": "必须完成" if item.deadline_must_finish else "否",
        "totalAmount": item.total_amount,
        "ourAmount": item.our_amount,
        "probability": f"{item.probability}%" if item.probability not in (None, "") else "",
        "leadSource": item.lead_source,
        "lecaiAnnouncementId": item.lecai_announcement_id,
        "keyPerson": item.key_person,
        "overview": item.overview,
        "purchaseNeed": item.purchase_need,
        "classroomCount": item.classroom_count,
        "stageDesc": item.stage_desc,
        "bidTime": item.bid_time,
        "bidRemark": item.bid_remark,
        "winRecord": _rich_text_history_label(item.win_record),
        "contractAttachment": _contract_attachment_history_label(item.contract_attachment),
        "contractInfo": _rich_text_history_label(item.contract_info),
        "contractNo": item.contract_no,
        "orderTime": item.order_time,
        "contractSigningDate": item.contract_signing_date,
        "contractType": contract_type,
        "signingCompany": item.signing_company,
        "auxiliaryExpenses": _opportunity_auxiliary_expenses_history_label(item.auxiliary_expenses),
        "contractDetails": _opportunity_contract_details_history_label(contract_details),
        "failureReason": _rich_text_history_label(item.failure_reason),
        "canParticipate": item.can_participate,
        "cannotParticipate": item.cannot_participate,
        "source": item.source,
        "expectedCloseDate": item.expected_close_date,
        "lastFollowTime": item.last_follow_time,
        "recordStatus": "回收站" if item.deleted_at else "正常",
    }
    if include_children:
        snapshot["integrators"] = [_integrator_history_snapshot(row) for row in item.integrators.all()]
        snapshot["competitors"] = [_competitor_history_snapshot(row) for row in item.competitors.all()]
    return snapshot


def _integrator_history_snapshot(item: CrmOpportunityIntegrator) -> dict:
    return {
        "id": item.integrator_id,
        "name": item.name,
        "ability": item.ability,
        "accept": item.accept,
        "vote": item.vote,
    }


def _competitor_history_snapshot(item: CrmOpportunityCompetitor) -> dict:
    return {
        "id": item.competitor_id,
        "vendor": item.vendor,
        "detail": item.detail,
    }


def _child_history_name(row: dict, fallback: str) -> str:
    return _history_scalar(row.get("name") or row.get("vendor") or row.get("id")) or fallback


def _child_history_added_line(group_label: str, row: dict) -> str:
    return f"【{group_label}】新增「{_history_format_value(row)}」"


def _child_history_deleted_line(group_label: str, row: dict) -> str:
    return f"【{group_label}】删除「{_history_format_value(row)}」"


def _child_history_diff_lines(
    before_rows: list[dict],
    after_rows: list[dict],
    group_label: str,
    fields: list[tuple[str, str]],
) -> list[str]:
    lines = []
    before_by_id = {str(row.get("id") or "").strip(): row for row in before_rows if str(row.get("id") or "").strip()}
    after_by_id = {str(row.get("id") or "").strip(): row for row in after_rows if str(row.get("id") or "").strip()}
    for row_id, before in before_by_id.items():
        if row_id not in after_by_id:
            lines.append(_child_history_deleted_line(group_label, before))
    for row_id, after in after_by_id.items():
        before = before_by_id.get(row_id)
        if before is None:
            lines.append(_child_history_added_line(group_label, after))
            continue
        item_name = _child_history_name(after, _child_history_name(before, row_id))
        for key, label in fields:
            old_value = _history_format_value(before.get(key))
            new_value = _history_format_value(after.get(key))
            if old_value != new_value:
                lines.append(_history_change_line(f"{group_label}：{item_name} {label}", old_value, new_value))
    return lines


def _crm_forbidden() -> JsonResponse:
    return JsonResponse({"error": "当前账号没有CRM访问权限"}, status=403)


def _crm_admin_forbidden() -> JsonResponse:
    return JsonResponse({"error": "只有CRM管理员可以配置CRM权限"}, status=403)


def _platform_settings_forbidden() -> JsonResponse:
    return JsonResponse({"error": "只有后台管理员可以维护公司主体"}, status=403)


def _crm_opportunity_readonly_forbidden() -> JsonResponse:
    return JsonResponse({"error": "当前账号仅可查看商机和产品，不能操作此模块"}, status=403)


def _ensure_crm_access(request) -> JsonResponse | None:
    if _crm_request_context(request)["can_access_crm"]:
        return None
    return _crm_forbidden()


def _ensure_crm_admin(request) -> JsonResponse | None:
    if _crm_request_context(request)["is_admin"]:
        return None
    return _crm_admin_forbidden()


def _ensure_platform_settings_access(request) -> JsonResponse | None:
    if request_can_manage_platform_settings(request) or request_can_use_system_admin(request):
        return None
    return _platform_settings_forbidden()


def _context_has_opportunity_readonly_access(context: dict) -> bool:
    return bool(
        context.get("has_opportunity_readonly_permission")
        or context.get("permission") == CRM_PERMISSION_OPPORTUNITY
    )


def _context_is_opportunity_readonly_only(context: dict) -> bool:
    return bool(
        _context_has_opportunity_readonly_access(context)
        and not context.get("is_admin")
        and context.get("permission") != CRM_PERMISSION_USER
    )


def _context_has_solution_access(context: dict) -> bool:
    return bool(
        context.get("has_solution_permission")
        or context.get("permission") == CRM_PERMISSION_SOLUTION
    )


def _context_is_solution_only(context: dict) -> bool:
    return bool(
        _context_has_solution_access(context)
        and not context.get("is_admin")
        and context.get("permission") not in {CRM_PERMISSION_ADMIN, CRM_PERMISSION_USER}
        and not context.get("has_business_opportunity_access")
    )


def _ensure_not_opportunity_readonly(request) -> JsonResponse | None:
    context = _crm_request_context(request)
    if _context_is_opportunity_readonly_only(context):
        return _crm_opportunity_readonly_forbidden()
    if _context_is_solution_only(context):
        return JsonResponse({"error": "方案人员只能操作已分配给本人的商机"}, status=403)
    return None


def _ensure_not_limited_opportunity_role(request) -> JsonResponse | None:
    context = _crm_request_context(request)
    if _context_is_opportunity_readonly_only(context):
        return _crm_opportunity_readonly_forbidden()
    if _context_is_solution_only(context):
        return JsonResponse({"error": "方案人员只能操作已分配给本人的商机"}, status=403)
    return None


def _crm_request_context(request) -> dict:
    cached = getattr(request, "_crm_request_context", None)
    if cached is not None:
        return cached

    cached = get_user_crm_scope(
        get_request_permission_user_id(request),
        system_admin_access=request_can_use_system_admin(request),
    )
    request._crm_request_context = cached
    return cached


def _current_user_crm_accessible_department_ids(request) -> set[int]:
    return _crm_request_context(request)["accessible_department_ids"]


def _current_user_crm_accessible_names(request) -> set[str]:
    return _crm_request_context(request)["accessible_names"]


def _current_user_name(request) -> str:
    user_id = get_request_permission_user_id(request)
    employee = Employee.objects.filter(user_id=user_id).only("name").first() if user_id else None
    return str(getattr(employee, "name", "") or "").strip()


def _departments_payload(department_ids: set[int]) -> list[dict]:
    if not department_ids:
        return []
    if crm_sales_org_is_configured():
        return get_crm_sales_org_department_rows(department_ids)
    order_map = get_crm_enabled_department_order()
    departments = sort_departments_by_crm_order(Department.objects.filter(dept_id__in=department_ids))
    return [
        {
            "deptId": department.dept_id,
            "id": str(department.dept_id),
            "name": department.name,
            "parentDeptId": department.parent_dept_id,
            "managerUserId": str(department.manager_user_id or "").strip(),
            "sortOrder": order_map.get(int(department.dept_id), 10_000_000),
        }
        for department in departments
    ]


def _serialize_employee_profiles_for_crm(employees, allowed_department_ids: set[int]) -> list[dict]:
    employee_list = list(employees)
    payload = serialize_employee_profiles(
        employee_list,
        include_departments=not crm_sales_org_is_configured(),
        include_roles=False,
    )
    if crm_sales_org_is_configured():
        rows_by_user = get_crm_sales_org_department_rows_for_user_ids(
            [item.get("userId") for item in payload],
            department_ids=allowed_department_ids,
        )
        filtered = []
        for item in payload:
            user_id = str(item.get("userId") or "").strip()
            departments = rows_by_user.get(user_id, [])
            if departments:
                filtered.append({**item, "departments": departments})
        return filtered
    if not allowed_department_ids:
        return payload
    filtered = []
    for item in payload:
        departments = [
            department
            for department in item.get("departments", [])
            if int(department.get("deptId") or department.get("id") or 0) in allowed_department_ids
        ]
        if departments:
            filtered.append({**item, "departments": departments})
    return filtered


def _crm_enabled_employee_profiles() -> list[dict]:
    department_ids = get_crm_enabled_department_ids()
    if not department_ids:
        return []
    if crm_sales_org_is_configured():
        user_ids = get_crm_sales_org_user_ids_for_department_ids(department_ids)
        if not user_ids:
            return []
        employees = list(Employee.objects.filter(
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
            user_id__in=user_ids,
        ).order_by("name", "user_id"))
        return _serialize_employee_profiles_for_crm(employees, department_ids)
    queryset = Employee.objects.filter(
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).order_by("name", "user_id")
    employees = list(_filter_employees_by_crm_departments(queryset, department_ids))
    return _serialize_employee_profiles_for_crm(employees, department_ids)


def _crm_enabled_salesperson_user_ids() -> set[str]:
    department_ids = get_crm_enabled_department_ids()
    if not department_ids:
        return set()
    if crm_sales_org_is_configured():
        sales_org_user_ids = get_crm_sales_org_user_ids_for_department_ids(department_ids)
        if not sales_org_user_ids:
            return set()
        return {
            str(user_id or "").strip()
            for user_id in Employee.objects.filter(
                status=Employee.STATUS_ACTIVE,
                account_status=Employee.ACCOUNT_ENABLED,
                user_id__in=sales_org_user_ids,
            ).values_list("user_id", flat=True)
            if str(user_id or "").strip()
        }
    return {
        str(user_id or "").strip()
        for user_id in DepartmentEmployee.objects.filter(
            department_id__in=department_ids,
            employee__status=Employee.STATUS_ACTIVE,
            employee__account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("employee_id", flat=True)
        if str(user_id or "").strip()
    }


def _crm_visible_employee_profiles(request) -> list[dict]:
    context = _crm_request_context(request)
    if context["is_admin"] or context["can_view_all_visits"]:
        return _crm_enabled_employee_profiles()
    user_ids = {
        str(user_id or "").strip()
        for user_id in context["accessible_user_ids"]
        if str(user_id or "").strip()
    }
    if not user_ids:
        return []
    department_ids = context["accessible_department_ids"] or context["enabled_department_ids"]
    employees = list(
        Employee.objects
        .filter(
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
            user_id__in=user_ids,
        )
        .order_by("name", "user_id")
    )
    return _serialize_employee_profiles_for_crm(employees, department_ids)


def _crm_solution_employee_profiles() -> list[dict]:
    user_ids = get_crm_permission_user_ids(CRM_PERMISSION_SOLUTION)
    if not user_ids:
        return []
    employees = list(
        Employee.objects.filter(
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
            user_id__in=user_ids,
        ).order_by("name", "user_id")
    )
    return serialize_employee_profiles(
        employees,
        include_departments=True,
        include_roles=False,
    )


def _crm_opportunity_filter_employee_profiles(request) -> list[dict]:
    queryset = _filter_opportunity_queryset_for_crm(request, CrmOpportunity.objects.all())
    rows = list(
        queryset
        .exclude(Q(owner_user_id="") & Q(owner=""))
        .values("owner_user_id", "owner")
        .distinct()
    )
    if not rows:
        return []

    user_ids = {
        str(row.get("owner_user_id") or "").strip()
        for row in rows
        if str(row.get("owner_user_id") or "").strip()
    }
    employees_by_id = {
        employee.user_id: employee
        for employee in Employee.objects.filter(
            user_id__in=user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        )
    } if user_ids else {}

    missing_names = {
        str(row.get("owner") or "").strip()
        for row in rows
        if not str(row.get("owner_user_id") or "").strip() and str(row.get("owner") or "").strip()
    }
    employees_by_name: dict[str, Employee] = {}
    if missing_names:
        for employee in Employee.objects.filter(
            name__in=missing_names,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).order_by("name", "user_id"):
            employees_by_name.setdefault(employee.name, employee)

    profiles: dict[str, dict] = {}
    for row in rows:
        owner_user_id = str(row.get("owner_user_id") or "").strip()
        owner_name = str(row.get("owner") or "").strip()
        employee = employees_by_id.get(owner_user_id) if owner_user_id else employees_by_name.get(owner_name)
        if employee is None:
            continue
        raw_name = str(employee.name or "").strip()
        profile_user_id = str(employee.user_id or "").strip()
        if not raw_name or not profile_user_id:
            continue
        key = profile_user_id
        profile = profiles.setdefault(key, {
            "userId": profile_user_id,
            "id": profile_user_id,
            "name": raw_name,
            "rawName": raw_name,
            "pinyin": employee.pinyin,
            "pinyinInitials": employee.pinyin_initials,
            "avatarUrl": str(getattr(employee, "avatar_url", "") or ""),
            "status": str(getattr(employee, "status", "") or ""),
            "accountStatus": str(getattr(employee, "account_status", "") or ""),
            "departments": [],
        })
        if employee is not None:
            profile["userId"] = str(employee.user_id)
            profile["id"] = str(employee.user_id)
            profile["name"] = str(employee.name)
            profile["rawName"] = str(employee.name)
            profile["avatarUrl"] = str(employee.avatar_url or "")
            profile["status"] = str(employee.status or "")
            profile["accountStatus"] = str(employee.account_status or "")

    rows_by_user = _crm_enabled_department_rows_for_user_ids(
        [profile.get("userId") for profile in profiles.values()],
        department_ids=get_crm_enabled_department_ids(),
    )
    for profile in profiles.values():
        profile["departments"] = rows_by_user.get(str(profile.get("userId") or "").strip(), [])

    return sorted(profiles.values(), key=lambda item: (item.get("rawName") or item.get("name") or "", item.get("userId") or ""))


def _filter_employees_by_crm_departments(queryset, department_ids: set[int]):
    if not department_ids:
        return queryset.none()
    if crm_sales_org_is_configured():
        employee_ids = get_crm_sales_org_user_ids_for_department_ids(department_ids)
        return queryset.filter(user_id__in=employee_ids).distinct() if employee_ids else queryset.none()
    employee_ids = DepartmentEmployee.objects.filter(
        department_id__in=department_ids,
    ).values_list("employee_id", flat=True)
    return queryset.filter(user_id__in=employee_ids).distinct()


def _crm_scope_department_names(request) -> set[str]:
    return _crm_request_context(request)["accessible_department_names"]


def _filter_customer_queryset_for_crm(request, queryset):
    context = _crm_request_context(request)
    related_customer_ids = None
    has_business_opportunity_access = bool(context.get("has_business_opportunity_access"))
    if (
        (
            _context_has_opportunity_readonly_access(context)
            or _context_has_solution_access(context)
            or has_business_opportunity_access
        )
        and not context["is_admin"]
    ):
        related_customer_ids = (
            _filter_opportunity_queryset_for_crm(
                request,
                CrmOpportunity.objects.filter(deleted_at__isnull=True).exclude(customer_id=""),
            )
            .values_list("customer_id", flat=True)
            .distinct()
        )
    if _context_is_opportunity_readonly_only(context):
        return queryset.filter(customer_id__in=related_customer_ids or []).distinct()
    if _context_is_solution_only(context):
        return queryset.filter(customer_id__in=related_customer_ids or []).distinct()
    if context["permission"] == CRM_PERMISSION_ATTENDANCE:
        return queryset.none()
    if context["is_admin"]:
        return queryset.distinct()
    accessible_user_ids = effective_customer_scope_ids(request, context["accessible_user_ids"])
    territory_scope_query = customer_territory_query(request)
    if not accessible_user_ids:
        if has_business_opportunity_access and related_customer_ids is not None:
            return queryset.filter(Q(customer_id__in=related_customer_ids) | territory_scope_query).distinct()
        return queryset.filter(territory_scope_query).distinct()
    participant_id_query = _json_list_intersects_query(queryset, "participant_user_ids", accessible_user_ids)
    customer_query = (
        Q(owner_user_id__in=accessible_user_ids)
        | participant_id_query
        | territory_scope_query
    )
    if related_customer_ids is not None:
        customer_query |= Q(customer_id__in=related_customer_ids)
    return queryset.filter(customer_query).distinct()


def _filter_customer_management_queryset_for_crm(request, queryset):
    if _crm_request_context(request).get("has_business_customer_full_access"):
        return queryset.distinct()
    return _filter_customer_queryset_for_crm(request, queryset)


def _filter_visit_queryset_for_crm(request, queryset):
    context = _crm_request_context(request)
    queryset = queryset.select_related("customer")
    # Attendance managers have an explicit global visit read scope. Customer
    # ownership/participation still controls ordinary users and customer access.
    if context["is_admin"] or context.get("can_view_all_visits"):
        return queryset.distinct()
    customers = _filter_customer_management_queryset_for_crm(request, CrmCustomer.objects.all())
    visible = Q(customer_id__in=customers.order_by().values("pk"))
    user_id = str(context.get("user_id") or "").strip()
    if user_id:
        visible |= participant_query(queryset, {user_id})
    return queryset.filter(visible).distinct()


def _filter_visit_stats_queryset_for_crm(request, queryset, *, include_all: bool = False):
    # Share the explicit attendance read scope and customer/participant policy;
    # the registrar's department is never an implicit grant.
    return _filter_visit_queryset_for_crm(request, queryset).select_related(None)


def _filter_opportunity_queryset_for_crm(request, queryset):
    context = _crm_request_context(request)
    if context["is_admin"] or context.get("can_view_all_opportunities"):
        return queryset.distinct()
    accessible_user_ids = context["accessible_user_ids"]
    visible_query = Q(pk__in=[])
    if accessible_user_ids:
        participant_id_query = _json_list_intersects_query(queryset, "participant_user_ids", accessible_user_ids)
        visible_query |= Q(owner_user_id__in=accessible_user_ids) | participant_id_query

    current_user_id = str(context.get("user_id") or "").strip()
    if _context_has_solution_access(context) and current_user_id:
        visible_query |= Q(solution_owner_user_id=current_user_id)

    if "business_owner_user_ids" in context:
        business_owner_user_ids = set(context.get("business_owner_user_ids") or ())
    else:
        business_owner_user_ids = _opportunity_owner_user_ids_for_business_user(context["user_id"])
    if business_owner_user_ids:
        visible_query |= Q(owner_user_id__in=business_owner_user_ids)
    return queryset.filter(visible_query).distinct()


def _crm_record_forbidden() -> JsonResponse:
    return JsonResponse({"error": "当前账号没有此记录的操作权限"}, status=403)


def _is_crm_admin_request(request) -> bool:
    return _crm_request_context(request)["is_admin"]


def _record_owner_is_accessible(request, owner_name: str, owner_user_id: str = "") -> bool:
    if not str(owner_user_id or "").strip():
        return True
    if _is_crm_admin_request(request):
        return True
    context = _crm_request_context(request)
    normalized_user_id = str(owner_user_id or "").strip()
    return bool(normalized_user_id and normalized_user_id in context["accessible_user_ids"])


def _employee_has_enabled_crm_department(employee: Employee, department_ids: set[int] | None = None) -> bool:
    enabled_department_ids = department_ids if department_ids is not None else get_crm_enabled_department_ids()
    if not enabled_department_ids:
        return False
    if crm_sales_org_is_configured():
        return str(employee.user_id or "").strip() in get_crm_sales_org_user_ids_for_department_ids(enabled_department_ids)
    return DepartmentEmployee.objects.filter(
        employee_id=employee.user_id,
        department_id__in=enabled_department_ids,
    ).exists()


def _list_contains_any(values, candidates: set[str]) -> bool:
    if not isinstance(values, list) or not candidates:
        return False
    return any(str(value or "").strip() in candidates for value in values)


def _identity_list_contains_any(values, candidates: set[str]) -> bool:
    return _list_contains_any(values, candidates)


def _can_edit_customer(request, item: CrmCustomer) -> bool:
    context = _crm_request_context(request)
    if _context_is_opportunity_readonly_only(context) or _context_is_solution_only(context):
        return False
    if context["is_admin"] or context.get("has_business_customer_full_access"):
        return True
    if has_customer_territory_access(request, item):
        return True
    current_ids = effective_customer_scope_ids(request, context["accessible_user_ids"])
    return (
        item.owner_user_id in current_ids
        or _identity_list_contains_any(item.participant_user_ids, current_ids)
    )


def _can_edit_customer_owner(request, item: CrmCustomer) -> bool:
    context = _crm_request_context(request)
    if _context_is_opportunity_readonly_only(context) or _context_is_solution_only(context):
        return False
    if context["is_admin"] or context.get("has_business_customer_full_access"):
        return True
    if has_customer_territory_access(request, item):
        return True
    return item.owner_user_id in effective_customer_scope_ids(request, context["accessible_user_ids"])


def _can_edit_visit(request, item: CrmVisit) -> bool:
    context = _crm_request_context(request)
    if context["is_admin"]:
        return True
    if (
        context["permission"] == CRM_PERMISSION_ATTENDANCE
        or _context_is_opportunity_readonly_only(context)
        or _context_is_solution_only(context)
    ):
        return False
    user_id = str(context.get("user_id") or "").strip()
    if user_id and item.visitor_user_id == user_id:
        return True
    return bool(item.customer_id and _can_edit_customer(request, item.customer))


def _can_edit_opportunity(request, item: CrmOpportunity) -> bool:
    if _is_crm_admin_request(request):
        return True
    if _is_assigned_opportunity_business_user(request, item):
        return True
    if _normalize_opportunity_stage(item.stage, default="") == "已签合同":
        return False
    context = _crm_request_context(request)
    if _is_assigned_opportunity_solution_user(request, item):
        return True
    if _context_is_opportunity_readonly_only(context):
        return False
    return (
        item.owner_user_id in context["accessible_user_ids"]
        or _identity_list_contains_any(item.participant_user_ids, context["accessible_user_ids"])
    )


def _is_opportunity_solution_authorization_only(request, item: CrmOpportunity) -> bool:
    if not _is_assigned_opportunity_solution_user(request, item):
        return False
    if _is_crm_admin_request(request) or _is_assigned_opportunity_business_user(request, item):
        return False
    context = _crm_request_context(request)
    if _context_is_opportunity_readonly_only(context):
        return True
    return not (
        item.owner_user_id in context["accessible_user_ids"]
        or _identity_list_contains_any(item.participant_user_ids, context["accessible_user_ids"])
    )


def _can_edit_opportunity_owner(request, item: CrmOpportunity) -> bool:
    if _is_crm_admin_request(request):
        return True
    if _is_opportunity_solution_authorization_only(request, item):
        return False
    if _context_is_opportunity_readonly_only(_crm_request_context(request)):
        return False
    context = _crm_request_context(request)
    return item.owner_user_id in context["accessible_user_ids"]


def _can_edit_opportunity_solution_owner(request, item: CrmOpportunity) -> bool:
    if _is_crm_admin_request(request):
        return True
    if _is_opportunity_solution_authorization_only(request, item):
        return False
    context = _crm_request_context(request)
    if _context_is_opportunity_readonly_only(context) or _context_is_solution_only(context):
        return False
    return item.owner_user_id in context["accessible_user_ids"]


def _can_delete_opportunity(request, item: CrmOpportunity) -> bool:
    if (
        _context_is_solution_only(_crm_request_context(request))
        or _is_opportunity_solution_authorization_only(request, item)
    ):
        return False
    return _can_edit_opportunity(request, item)


def _is_assigned_opportunity_solution_user(request, item: CrmOpportunity) -> bool:
    context = _crm_request_context(request)
    current_user_id = str(context.get("user_id") or "").strip()
    return bool(
        current_user_id
        and _context_has_solution_access(context)
        and current_user_id == str(item.solution_owner_user_id or "").strip()
    )


def _is_assigned_opportunity_business_user(request, item: CrmOpportunity) -> bool:
    context = _crm_request_context(request)
    current_user_id = str(context.get("user_id") or "").strip()
    if "business_owner_user_ids" in context:
        return bool(
            current_user_id
            and str(item.owner_user_id or "").strip() in set(context.get("business_owner_user_ids") or ())
        )
    return bool(
        current_user_id
        and current_user_id == _opportunity_business_user_id(item)
    )


def _can_review_opportunity_contract(request, item: CrmOpportunity) -> bool:
    if _normalize_opportunity_stage(item.stage, default="") != "待审合同":
        return False
    return _is_crm_admin_request(request) or _is_assigned_opportunity_business_user(request, item)


def _can_view_attendance_for_user(request, user_id: str) -> bool:
    normalized_user_id = str(user_id or "").strip()
    if not normalized_user_id:
        return False
    context = _crm_request_context(request)
    return bool(context["can_view_all_visits"] or normalized_user_id in context["accessible_user_ids"])


def _attendance_abnormal_effective_q() -> Q:
    return (
        Q(review_status=CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_ABNORMAL)
        | (
            Q(is_abnormal=True)
            & (
                Q(review_status=CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING)
                | Q(review_status="")
            )
        )
    )


def _attendance_abnormal_effective_is_abnormal(record: CrmAttendanceAbnormalRecord) -> bool:
    status = str(getattr(record, "review_status", "") or "").strip()
    if status == CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_NORMAL:
        return False
    if status == CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_ABNORMAL:
        return True
    return bool(getattr(record, "is_abnormal", False))


def _employee_attendance_start_date(employee: Employee | None):
    create_time = getattr(employee, "create_time", None)
    if not create_time:
        return None
    if timezone.is_naive(create_time):
        create_time = timezone.make_aware(create_time, timezone.get_current_timezone())
    return create_time.astimezone(timezone.get_current_timezone()).date()


def _attendance_effective_first_day(first_day, employee: Employee | None):
    start_date = _employee_attendance_start_date(employee)
    if start_date is None:
        return first_day
    return max(first_day, start_date)


def _date_before_employee_attendance_start(day, employee: Employee | None) -> bool:
    start_date = _employee_attendance_start_date(employee)
    return bool(start_date and day < start_date)


def _attendance_abnormal_weekly_lock_cutoff_date(now=None):
    local_now = timezone.localtime(now or timezone.now())
    today = local_now.date()
    friday_weekday = 4
    deadline = timezone.make_aware(
        datetime.combine(today, datetime_time(23, 59, 59)),
        timezone.get_current_timezone(),
    )
    if local_now.weekday() == friday_weekday and local_now <= deadline:
        return today - timedelta(days=7)
    days_since_friday = (local_now.weekday() - friday_weekday) % 7
    return today - timedelta(days=days_since_friday)


def _attendance_abnormal_is_remark_locked(day, now=None) -> bool:
    if day is None:
        return False
    if isinstance(day, datetime):
        day = day.date()
    cutoff = _attendance_abnormal_weekly_lock_cutoff_date(now)
    return bool(cutoff and day <= cutoff)


def finalize_locked_attendance_abnormal_records(now=None, *, actor_user_id: str = "system", actor_name: str = "系统") -> dict:
    from .attendance_management import no_attendance_user_ids
    cutoff = _attendance_abnormal_weekly_lock_cutoff_date(now)
    if cutoff is None:
        return {"cutoff": "", "updated": 0, "months": []}
    now_value = timezone.now()
    with transaction.atomic():
        records = list(
            CrmAttendanceAbnormalRecord.objects
            .select_for_update()
            .select_related("employee")
            .filter(
                abnormal_date__lte=cutoff,
                is_abnormal=True,
            )
            .filter(
                Q(review_status=CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING)
                | Q(review_status="")
                | Q(review_status__isnull=True)
            )
            .only("id", "employee_id", "employee__create_time", "abnormal_date", "review_status", "remark")
        )
        records = [
            record
            for record in records
            if not _date_before_employee_attendance_start(record.abnormal_date, record.employee)
        ]
        users_by_month = {}
        for record in records:
            period = (record.abnormal_date.year, record.abnormal_date.month)
            users_by_month.setdefault(period, set()).add(str(record.employee_id))
        exempt_by_month = {period: no_attendance_user_ids(ids, *period) for period, ids in users_by_month.items()}
        records = [record for record in records if str(record.employee_id) not in
                   exempt_by_month.get((record.abnormal_date.year, record.abnormal_date.month), set())]
        if not records:
            return {"cutoff": cutoff.isoformat(), "updated": 0, "months": []}
        histories = []
        for record in records:
            before_status = str(record.review_status or CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING)
            histories.append(CrmAttendanceAbnormalRecordHistory(
                record=record,
                employee_id=record.employee_id,
                abnormal_date=record.abnormal_date,
                change_type=CrmAttendanceAbnormalRecordHistory.CHANGE_TYPE_STATUS,
                before_status=before_status,
                after_status=CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_ABNORMAL,
                before_remark=str(record.remark or ""),
                after_remark=str(record.remark or ""),
                actor_user_id=actor_user_id,
                actor_name=actor_name,
                actor_role="system",
                actor_level=0,
            ))
            record.review_status = CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_ABNORMAL
            record.reviewed_by = actor_user_id
            record.reviewed_by_name = actor_name
            record.reviewed_at = now_value
            record.reviewer_role = "system"
            record.reviewer_level = 0
            record.updated_by = actor_user_id
            record.updated_at = now_value
        CrmAttendanceAbnormalRecord.objects.bulk_update(
            records,
            ["review_status", "reviewed_by", "reviewed_by_name", "reviewed_at", "reviewer_role", "reviewer_level", "updated_by", "updated_at"],
            batch_size=500,
        )
        CrmAttendanceAbnormalRecordHistory.objects.bulk_create(histories, batch_size=500)
    months = sorted({record.abnormal_date.strftime("%Y-%m") for record in records})
    for month in months:
        _cache_delete_pattern(f"crm:attendance:abnormal:summary:v1:{month}:*")
        _invalidate_attendance_calendar_result_cache(month)
    return {"cutoff": cutoff.isoformat(), "updated": len(records), "months": months}


def _attendance_abnormal_review_status_label(status: str) -> str:
    labels = {
        CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING: "待确认",
        CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_ABNORMAL: "确认异常",
        CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_NORMAL: "确认非异常",
    }
    return labels.get(str(status or "").strip(), "待确认")


def _attendance_abnormal_review_actor(request, target_user_id: str, record: CrmAttendanceAbnormalRecord | None = None) -> dict:
    actor_user_id = str(get_request_permission_user_id(request) or _actor(request) or "").strip()
    if not actor_user_id:
        return {"canReview": False, "userId": "", "name": "", "role": "", "level": 0}
    actor_name = ""
    employee = Employee.objects.filter(user_id=actor_user_id).only("user_id", "name").first()
    if employee is not None:
        actor_name = str(employee.name or "").strip()

    context = _crm_request_context(request)
    level = 0
    role = ""
    if request_can_use_system_admin(request):
        level = CRM_ATTENDANCE_REVIEW_LEVEL_ADMIN
        role = CRM_ATTENDANCE_REVIEW_ROLE_FULL_ACCESS
    elif context["is_admin"]:
        level = CRM_ATTENDANCE_REVIEW_LEVEL_ADMIN
        role = CRM_ATTENDANCE_REVIEW_ROLE_ADMIN
    else:
        custom_scope = build_crm_sales_org_scope()
        normalized_target_user_id = str(target_user_id or "").strip()
        if normalized_target_user_id in custom_scope["supervised_user_ids_by_user"].get(actor_user_id, set()):
            level = CRM_ATTENDANCE_REVIEW_LEVEL_REGION_MANAGER
            role = CRM_ATTENDANCE_REVIEW_ROLE_REGION_MANAGER
        elif normalized_target_user_id in custom_scope["leader_user_ids_by_user"].get(actor_user_id, set()):
            level = CRM_ATTENDANCE_REVIEW_LEVEL_GROUP_LEADER
            role = CRM_ATTENDANCE_REVIEW_ROLE_GROUP_LEADER

    previous_level = int(getattr(record, "reviewer_level", 0) or 0) if record is not None else 0
    can_review = level > 0 and (level >= previous_level or level == CRM_ATTENDANCE_REVIEW_LEVEL_ADMIN)
    return {
        "canReview": can_review,
        "userId": actor_user_id,
        "name": actor_name,
        "role": role,
        "level": level,
    }


def _attendance_abnormal_can_remark(request, target_user_id: str, record: CrmAttendanceAbnormalRecord | None = None, day=None) -> bool:
    actor_user_id = str(get_request_permission_user_id(request) or _actor(request) or "").strip()
    context = _crm_request_context(request)
    lock_day = day
    if lock_day is None and record is not None:
        lock_day = record.abnormal_date
    if _attendance_abnormal_is_remark_locked(lock_day) and not (actor_user_id and context["is_admin"]):
        return False
    normalized_target_user_id = str(target_user_id or "").strip()
    if not actor_user_id or not normalized_target_user_id:
        return False
    return bool(
        context["can_view_all_visits"]
        or normalized_target_user_id in context["accessible_user_ids"]
    )


def _attendance_abnormal_remark_actor(request, target_user_id: str) -> dict:
    actor_user_id = str(get_request_permission_user_id(request) or _actor(request) or "").strip()
    actor_name = ""
    if actor_user_id:
        employee = Employee.objects.filter(user_id=actor_user_id).only("user_id", "name").first()
        actor_name = str(getattr(employee, "name", "") or "").strip()
    context = _crm_request_context(request)
    role = "CRM权限"
    if request_can_use_system_admin(request):
        role = CRM_ATTENDANCE_REVIEW_ROLE_FULL_ACCESS
    elif context["is_admin"]:
        role = CRM_ATTENDANCE_REVIEW_ROLE_ADMIN
    elif actor_user_id and actor_user_id == str(target_user_id or "").strip():
        role = "本人"
    return {
        "userId": actor_user_id,
        "name": actor_name,
        "role": role,
    }


def _serialize_attendance_abnormal_history(item: CrmAttendanceAbnormalRecordHistory) -> dict:
    return {
        "id": item.id,
        "changeType": item.change_type,
        "beforeStatus": item.before_status,
        "beforeStatusLabel": _attendance_abnormal_review_status_label(item.before_status),
        "afterStatus": item.after_status,
        "afterStatusLabel": _attendance_abnormal_review_status_label(item.after_status),
        "beforeRemark": item.before_remark,
        "afterRemark": item.after_remark,
        "actorUserId": item.actor_user_id,
        "actorName": item.actor_name,
        "actorRole": item.actor_role,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
    }


def _serialize_attendance_abnormal_record(
    item: CrmAttendanceAbnormalRecord,
    *,
    can_review: bool,
    can_remark: bool,
    histories: list[CrmAttendanceAbnormalRecordHistory] | None = None,
) -> dict:
    review_status = str(item.review_status or CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING)
    return {
        "date": item.abnormal_date.isoformat(),
        "remark": item.remark,
        "systemIsAbnormal": bool(item.is_abnormal),
        "effectiveAbnormal": _attendance_abnormal_effective_is_abnormal(item),
        "reviewStatus": review_status,
        "reviewStatusLabel": _attendance_abnormal_review_status_label(review_status),
        "reviewedBy": item.reviewed_by,
        "reviewedByName": item.reviewed_by_name,
        "reviewedAt": item.reviewed_at.isoformat() if item.reviewed_at else "",
        "reviewerRole": item.reviewer_role,
        "reviewerLevel": item.reviewer_level,
        "remarkLocked": _attendance_abnormal_is_remark_locked(item.abnormal_date),
        "canReview": can_review,
        "canRemark": can_remark,
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "history": [_serialize_attendance_abnormal_history(history) for history in (histories or [])],
    }


def _valid_attendance_record_query():
    return {
        "check_type__in": [
            DingTalkAttendanceRecord.CHECK_TYPE_ON_DUTY,
            DingTalkAttendanceRecord.CHECK_TYPE_OFF_DUTY,
        ],
        "label__in": list(VALID_DINGTALK_ATTENDANCE_LABELS),
    }


def _serialize_attendance_record(item: DingTalkAttendanceRecord) -> dict:
    actual_check_time = item.actual_check_time.astimezone(timezone.get_current_timezone()) if item.actual_check_time else None
    planned_check_time = item.planned_check_time.astimezone(timezone.get_current_timezone()) if item.planned_check_time else None
    source_type = str(item.source_type or "").strip()
    is_correction = source_type.upper() == "APPROVE"
    return {
        "id": str(item.record_id),
        "date": item.record_date.isoformat() if item.record_date else "",
        "time": actual_check_time.strftime("%H:%M:%S") if actual_check_time else "",
        "plannedTime": planned_check_time.strftime("%H:%M:%S") if planned_check_time else "",
        "checkType": item.check_type,
        "checkTypeLabel": "上班卡" if item.check_type == "OnDuty" else "下班卡" if item.check_type == "OffDuty" else item.check_type,
        "attendanceType": item.attendance_type,
        "attendanceTypeLabel": "办公室" if item.attendance_type == "office" else "外勤" if item.attendance_type == "outside" else item.attendance_type,
        "sourceType": source_type,
        "sourceTypeLabel": "补卡" if is_correction else "",
        "isCorrection": is_correction,
        "approveId": item.approve_id,
        "approveTagName": item.approve_tag_name,
        "procInstId": item.proc_inst_id,
        "label": item.label,
        "outsideRemark": item.outside_remark,
        "outsideAddress": item.outside_address,
        "outsidePhotoUrl": item.outside_photo_url,
        "longitude": float(item.outside_longitude) if item.outside_longitude is not None else None,
        "latitude": float(item.outside_latitude) if item.outside_latitude is not None else None,
    }


def _serialize_leave_record(item: DingTalkLeaveRecord) -> dict:
    start_time = item.start_time.astimezone(timezone.get_current_timezone()) if item.start_time else None
    end_time = item.end_time.astimezone(timezone.get_current_timezone()) if item.end_time else None
    return {
        "id": str(item.id),
        "userId": item.user_id,
        "startTime": start_time.strftime("%Y-%m-%d %H:%M:%S") if start_time else "",
        "endTime": end_time.strftime("%Y-%m-%d %H:%M:%S") if end_time else "",
        "startDate": start_time.date().isoformat() if start_time else "",
        "endDate": end_time.date().isoformat() if end_time else "",
        "startClock": start_time.strftime("%H:%M") if start_time else "",
        "endClock": end_time.strftime("%H:%M") if end_time else "",
        "leaveCode": item.leave_code,
        "durationPercent": item.duration_percent,
        "durationUnit": item.duration_unit,
        "durationLabel": _leave_duration_label(item.duration_percent, item.duration_unit),
    }


def _leave_duration_label(duration_percent: int, duration_unit: str) -> str:
    value = _int_or_none(duration_percent) or 0
    unit = str(duration_unit or "").strip()
    if value <= 0:
        return ""
    amount = value / 100
    text = f"{amount:g}"
    if unit == "percent_day":
        return f"{text}天"
    if unit == "percent_hour":
        return f"{text}小时"
    return text


def _invalidate_attendance_calendar_result_cache(month: str = "") -> int:
    normalized_month = str(month or "").strip()
    month_pattern = normalized_month or "*"
    return (
        _cache_delete_pattern(f"crm:attendance:calendar:v4:*:{month_pattern}")
        + _cache_delete_pattern(f"crm:attendance:calendar:v5:*:{month_pattern}")
        + _cache_delete_pattern(f"crm:attendance:calendar:v6:*:{month_pattern}")
        + _cache_delete_pattern(f"crm:attendance:calendar:v7:*:{month_pattern}:*")
        + _cache_delete_pattern(f"crm:attendance:calendar:v8:*:{month_pattern}:*")
        + _cache_delete_pattern(f"crm:attendance:calendar:v9:*:{month_pattern}:*")
        + _cache_delete_pattern(f"crm:attendance:calendar:attendance:v1:*:{month_pattern}")
        + _cache_delete_pattern(f"crm:attendance:calendar:attendance:v2:*:{month_pattern}")
        + _cache_delete_pattern(f"crm:attendance:calendar:leave:v1:*:{month_pattern}:*")
        + _cache_delete_pattern(f"crm:attendance:calendar:leave:v2:*:{month_pattern}:*")
    )


def _invalidate_visit_attendance_result(item: CrmVisit, before=None):
    months = {visit_local_date(item.start_time)[:7]}
    if before and before.get("startTime"):
        months.add(visit_local_date(before["startTime"])[:7])
    for person in visit_participants(item):
        if not person["userId"]:
            continue
        for month in months:
            if re.fullmatch(r"\d{4}-\d{2}", month):
                _cache_delete_pattern(f"crm:attendance:calendar:v8:{person['userId']}:{month}:*")
                _cache_delete_pattern(f"crm:attendance:calendar:v9:{person['userId']}:{month}:*")


def _run_today_attendance_and_leave_sync(day) -> dict:
    day_text = day.strftime("%Y-%m-%d")
    started_at = time.monotonic()
    stdout = StringIO()
    call_command(
        "sync_dingtalk_attendance",
        start_date=day_text,
        end_date=day_text,
        progress_every=0,
        stdout=stdout,
    )
    attendance_output = stdout.getvalue().strip()
    stdout = StringIO()
    call_command(
        "sync_dingtalk_leave",
        start_date=day_text,
        end_date=day_text,
        stdout=stdout,
    )
    leave_output = stdout.getvalue().strip()
    return {
        "date": day_text,
        "durationSeconds": round(time.monotonic() - started_at, 2),
        "attendanceOutput": attendance_output,
        "leaveOutput": leave_output,
        "invalidatedCalendarCaches": _invalidate_attendance_calendar_result_cache(day.strftime("%Y-%m")),
    }


def _run_user_today_attendance_and_leave_sync(day, user_id: str) -> dict:
    day_text = day.strftime("%Y-%m-%d")
    started_at = time.monotonic()
    stdout = StringIO()
    call_command(
        "sync_dingtalk_attendance",
        start_date=day_text,
        end_date=day_text,
        user_id=[user_id],
        progress_every=0,
        stdout=stdout,
    )
    attendance_output = stdout.getvalue().strip()
    stdout = StringIO()
    call_command(
        "sync_dingtalk_leave",
        start_date=day_text,
        end_date=day_text,
        user_id=[user_id],
        stdout=stdout,
    )
    leave_output = stdout.getvalue().strip()
    return {
        "date": day_text,
        "userId": user_id,
        "durationSeconds": round(time.monotonic() - started_at, 2),
        "attendanceOutput": attendance_output,
        "leaveOutput": leave_output,
        "invalidatedCalendarCaches": _invalidate_attendance_calendar_result_cache(day.strftime("%Y-%m")),
    }


def _run_user_today_attendance_and_leave_sync_async(day, user_id: str, running_key: str, cooldown_key: str, done_key: str) -> None:
    try:
        close_old_connections()
        result = _run_user_today_attendance_and_leave_sync(day, user_id)
        _cache_set(done_key, json.dumps({
            "status": "synced",
            "triggeredAt": timezone.now().isoformat(),
            **result,
        }, ensure_ascii=False), ttl=300)
    except Exception as exc:
        _cache_delete(cooldown_key)
        _cache_set(done_key, json.dumps({
            "status": "failed",
            "date": day.strftime("%Y-%m-%d"),
            "userId": user_id,
            "error": str(exc),
            "triggeredAt": timezone.now().isoformat(),
        }, ensure_ascii=False), ttl=300)
    finally:
        _cache_delete(running_key)
        close_old_connections()


def _attendance_sync_state_from_cache(raw_value: str | None, cooldown_seconds: int) -> dict:
    if not raw_value:
        return {}
    try:
        cached = json.loads(raw_value)
    except (TypeError, ValueError):
        cached = {}
    if not isinstance(cached, dict):
        cached = {}
    triggered_at = str(cached.get("triggeredAt") or cached.get("syncedAt") or "").strip()
    remaining_seconds = 0
    if triggered_at:
        try:
            triggered_dt = datetime.fromisoformat(triggered_at)
            if timezone.is_naive(triggered_dt):
                triggered_dt = timezone.make_aware(triggered_dt, timezone.get_current_timezone())
            elapsed = max(0.0, (timezone.now() - triggered_dt).total_seconds())
            remaining_seconds = max(0, int(cooldown_seconds - elapsed))
        except ValueError:
            remaining_seconds = cooldown_seconds
    return {
        "triggeredAt": triggered_at,
        "remainingSeconds": remaining_seconds,
    }


def _attendance_sync_payload_from_cache(raw_value: str | None, cooldown_seconds: int) -> dict:
    if not raw_value:
        return {}
    try:
        cached = json.loads(raw_value)
    except (TypeError, ValueError):
        cached = {}
    if not isinstance(cached, dict):
        cached = {}
    state = _attendance_sync_state_from_cache(raw_value, cooldown_seconds)
    return {
        **cached,
        **state,
    }


def _attendance_sync_state_from_running_key(raw_value: str | None, cooldown_seconds: int) -> dict:
    try:
        started_at = float(str(raw_value or "").strip())
    except (TypeError, ValueError):
        return {}
    started_dt = datetime.fromtimestamp(started_at, tz=timezone.get_current_timezone())
    elapsed = max(0.0, time.time() - started_at)
    return {
        "triggeredAt": started_dt.isoformat(),
        "remainingSeconds": max(0, int(cooldown_seconds - elapsed)),
    }


def _timestamp_ms_for_local_datetime(day, hour=0, minute=0, second=0) -> int:
    value = datetime.combine(day, datetime.min.time()).replace(hour=hour, minute=minute, second=second)
    aware = timezone.make_aware(value, timezone.get_current_timezone()) if timezone.is_naive(value) else value
    return int(aware.timestamp() * 1000)


def _request_dingtalk_schedule(payload: dict) -> dict:
    from .attendance_schedule import request_schedule
    return request_schedule(payload)


def _dingtalk_schedule_date_ranges(first_day, last_day):
    start = first_day
    while start <= last_day:
        end = min(start + timedelta(days=6), last_day)
        yield start, end
        start = end + timedelta(days=1)


def _date_from_dingtalk_schedule_value(value) -> str:
    text = str(value or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return text
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", text):
        return text[:10]
    if re.fullmatch(r"\d{10,13}", text):
        timestamp = int(text)
        if timestamp > 10_000_000_000:
            timestamp = timestamp / 1000
        return datetime.fromtimestamp(timestamp, tz=timezone.get_current_timezone()).date().isoformat()
    return ""


def _parse_dingtalk_non_workdays(rows) -> list[str]:
    rest_dates = set()
    for row in _iter_dingtalk_schedule_rows(rows):
        if not isinstance(row, dict):
            continue
        is_rest = str(row.get("is_rest", row.get("isRest", "")) or "").strip().upper()
        if is_rest not in {"Y", "TRUE", "1"}:
            continue
        day = _date_from_dingtalk_schedule_value(row.get("work_date") or row.get("workDate"))
        if day:
            rest_dates.add(day)
    return sorted(rest_dates)


def _parse_dingtalk_schedule_dates(rows) -> list[str]:
    dates = set()
    for row in _iter_dingtalk_schedule_rows(rows):
        if not isinstance(row, dict):
            continue
        day = _date_from_dingtalk_schedule_value(row.get("work_date") or row.get("workDate"))
        if day:
            dates.add(day)
    return sorted(dates)


def _dingtalk_schedule_row_user_id(row: dict) -> str:
    for key in ("user_id", "userid", "userId", "staff_id", "staffId", "employee_id", "employeeId"):
        value = str(row.get(key) or "").strip()
        if value:
            return value
    return ""


def _iter_dingtalk_schedule_rows_with_user(data, current_user_id: str = ""):
    if isinstance(data, list):
        for item in data:
            yield from _iter_dingtalk_schedule_rows_with_user(item, current_user_id)
        return
    if not isinstance(data, dict):
        return
    user_id = _dingtalk_schedule_row_user_id(data) or current_user_id
    if any(key in data for key in ("is_rest", "isRest", "work_date", "workDate")):
        yield user_id, data
    for key in ("result", "items", "list", "schedules", "scheduleList", "at_schedule_list"):
        value = data.get(key)
        if value is not None:
            yield from _iter_dingtalk_schedule_rows_with_user(value, user_id)


def _fill_future_weekend_rest_days(first_day, last_day, rest_days: set[str], scheduled_days: set[str]) -> None:
    current_day = max(first_day, timezone.localdate())
    while current_day <= last_day:
        date_text = current_day.isoformat()
        if current_day.weekday() >= 5 and date_text not in scheduled_days:
            rest_days.add(date_text)
        current_day += timedelta(days=1)


def _load_dingtalk_schedule_month(visitor_user_id: str, first_day, last_day) -> tuple[set[str], set[str]]:
    rest_days = set()
    scheduled_days = set()
    ranges = list(_dingtalk_schedule_date_ranges(first_day, last_day))
    if not ranges:
        return rest_days, scheduled_days

    def fetch_range(day_range):
        range_start, range_end = day_range
        return _request_dingtalk_schedule({
            "op_user_id": visitor_user_id,
            "userids": visitor_user_id,
            "from_date_time": _timestamp_ms_for_local_datetime(range_start, 0, 0, 0),
            "to_date_time": _timestamp_ms_for_local_datetime(range_end, 23, 59, 59),
        })

    with ThreadPoolExecutor(max_workers=min(5, len(ranges))) as executor:
        futures = [executor.submit(fetch_range, item) for item in ranges]
        for future in as_completed(futures):
            data = future.result()
            rest_days.update(_parse_dingtalk_non_workdays(data))
            scheduled_days.update(_parse_dingtalk_schedule_dates(data))
    return rest_days, scheduled_days


def _chunked(values, size: int):
    chunk = []
    for value in values:
        chunk.append(value)
        if len(chunk) >= size:
            yield chunk
            chunk = []
    if chunk:
        yield chunk


def _load_dingtalk_schedule_month_for_users(user_ids: list[str], first_day, last_day) -> dict[str, tuple[set[str], set[str]]]:
    normalized_user_ids = [str(user_id or "").strip() for user_id in user_ids if str(user_id or "").strip()]
    result = {user_id: (set(), set()) for user_id in normalized_user_ids}
    ranges = list(_dingtalk_schedule_date_ranges(first_day, last_day))
    if not normalized_user_ids or not ranges:
        return result

    tasks = [
        (user_chunk, day_range)
        for user_chunk in _chunked(normalized_user_ids, 20)
        for day_range in ranges
    ]

    def fetch_task(task):
        user_chunk, day_range = task
        range_start, range_end = day_range
        data = _request_dingtalk_schedule({
            "op_user_id": user_chunk[0],
            "userids": ",".join(user_chunk),
            "from_date_time": _timestamp_ms_for_local_datetime(range_start, 0, 0, 0),
            "to_date_time": _timestamp_ms_for_local_datetime(range_end, 23, 59, 59),
        })
        return user_chunk, data

    with ThreadPoolExecutor(max_workers=min(6, len(tasks))) as executor:
        futures = [executor.submit(fetch_task, task) for task in tasks]
        for future in as_completed(futures):
            user_chunk, data = future.result()
            fallback_user_id = user_chunk[0] if len(user_chunk) == 1 else ""
            for row_user_id, row in _iter_dingtalk_schedule_rows_with_user(data):
                user_id = str(row_user_id or fallback_user_id or "").strip()
                if user_id not in result:
                    continue
                day = _date_from_dingtalk_schedule_value(row.get("work_date") or row.get("workDate"))
                if not day:
                    continue
                rest_days, scheduled_days = result[user_id]
                scheduled_days.add(day)
                is_rest = str(row.get("is_rest", row.get("isRest", "")) or "").strip().upper()
                if is_rest in {"Y", "TRUE", "1"}:
                    rest_days.add(day)
    return result


def _iter_dingtalk_schedule_rows(data):
    if isinstance(data, list):
        for item in data:
            yield from _iter_dingtalk_schedule_rows(item)
        return
    if not isinstance(data, dict):
        return
    if any(key in data for key in ("is_rest", "isRest", "work_date", "workDate")):
        yield data
    for key in ("result", "items", "list", "schedules", "scheduleList", "at_schedule_list"):
        value = data.get(key)
        if value is not None:
            yield from _iter_dingtalk_schedule_rows(value)


def _attendance_time_ranges(value: str) -> list[tuple[int, int]]:
    ranges = []
    for item in re.split(r"[;；,，\n]+", str(value or "").strip()):
        chunk = item.strip()
        if not chunk:
            continue
        match = re.fullmatch(r"((?:[01]\d|2[0-3]):[0-5]\d)-((?:[01]\d|2[0-3]):[0-5]\d|24:00)", chunk)
        if not match:
            continue
        start_hour, start_minute = [int(part) for part in match.group(1).split(":")]
        end_hour, end_minute = [int(part) for part in match.group(2).split(":")]
        start = start_hour * 60 + start_minute
        end = end_hour * 60 + end_minute
        if end > start:
            ranges.append((start, end))
    return ranges


def _format_minute_ranges(ranges: list[tuple[int, int]]) -> str:
    return ";".join(f"{start // 60:02d}:{start % 60:02d}-{end // 60:02d}:{end % 60:02d}" for start, end in ranges)


def _attendance_config_from_setting_rows(settings: list[dict], default_attendance_time: str, default_non_attendance_time: str) -> tuple[str, str]:
    if not settings:
        return default_attendance_time, default_non_attendance_time
    ranges = []
    non_attendance_ranges = []
    for setting in settings:
        if not setting.get("attendance_enabled"):
            continue
        ranges.extend(_attendance_time_ranges(setting.get("attendance_time") or ""))
        non_attendance_ranges.extend(_attendance_time_ranges(setting.get("non_attendance_time") or ""))
    return _format_minute_ranges(_merge_minute_ranges(ranges)), _format_minute_ranges(_merge_minute_ranges(non_attendance_ranges))


def _default_attendance_time_config() -> tuple[str, str]:
    template = _default_attendance_group_template()
    if template is None:
        return DEFAULT_CRM_ATTENDANCE_TIME, ""
    return template.attendance_time, template.non_attendance_time


def _attendance_time_config_for_user(user_id: str) -> tuple[str, str]:
    from .attendance_management import effective_settings, month_start
    from crm_api.models import CrmAttendanceConfigurationVersion
    if CrmAttendanceConfigurationVersion.objects.exists() or CrmAttendanceGroupMonthSetting.objects.exists():
        current = month_start()
        return effective_settings([user_id], current.year, current.month)[user_id]
    default_attendance_time, default_non_attendance_time = _default_attendance_time_config()
    settings = list(
        CrmAttendanceGroupSetting.objects.filter(employee_id=user_id)
        .order_by("department_id", "employee_id")
        .values("attendance_enabled", "attendance_time", "non_attendance_time")
    )
    return _attendance_config_from_setting_rows(settings, default_attendance_time, default_non_attendance_time)


def _attendance_time_config_for_user_month(user_id: str, year: int, month: int) -> tuple[str, str]:
    from .attendance_management import effective_settings
    from crm_api.models import CrmAttendanceConfigurationVersion
    if CrmAttendanceConfigurationVersion.objects.exists() or CrmAttendanceGroupMonthSetting.objects.exists():
        return effective_settings([user_id], year, month)[user_id]
    default_attendance_time, default_non_attendance_time = _attendance_time_config_for_user(user_id)
    settings = list(
        CrmAttendanceGroupMonthSetting.objects.filter(employee_id=user_id, year=year, month=month)
        .order_by("department_id", "employee_id")
        .values("attendance_enabled", "attendance_time", "non_attendance_time")
    )
    return _attendance_config_from_setting_rows(settings, default_attendance_time, default_non_attendance_time)


def _merge_minute_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    normalized = sorted((start, end) for start, end in ranges if end > start)
    if not normalized:
        return []
    merged = [normalized[0]]
    for start, end in normalized[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def _merge_datetime_ranges(ranges) -> list[tuple[datetime, datetime]]:
    normalized = sorted((start, end) for start, end in ranges if start is not None and end is not None and end > start)
    if not normalized:
        return []
    merged = [normalized[0]]
    for start, end in normalized[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def _day_boundary(day):
    tz = timezone.get_current_timezone()
    return (
        timezone.make_aware(datetime.combine(day, datetime.min.time()), tz),
        timezone.make_aware(datetime.combine(day, datetime.max.time().replace(microsecond=0)), tz),
    )


def _minute_range_to_datetime(day, start: int, end: int) -> tuple[datetime, datetime]:
    tz = timezone.get_current_timezone()
    start_value = datetime.combine(day, datetime.min.time()) + timedelta(minutes=start)
    end_value = datetime.combine(day, datetime.min.time()) + timedelta(minutes=end)
    return timezone.make_aware(start_value, tz), timezone.make_aware(end_value, tz)


def _subtract_datetime_ranges(base_ranges, subtract_ranges) -> list[tuple[datetime, datetime]]:
    result = []
    subtract_ranges = _merge_datetime_ranges(subtract_ranges)
    for base_start, base_end in _merge_datetime_ranges(base_ranges):
        parts = [(base_start, base_end)]
        for sub_start, sub_end in subtract_ranges:
            next_parts = []
            for part_start, part_end in parts:
                if sub_end <= part_start or sub_start >= part_end:
                    next_parts.append((part_start, part_end))
                    continue
                if sub_start > part_start:
                    next_parts.append((part_start, min(sub_start, part_end)))
                if sub_end < part_end:
                    next_parts.append((max(sub_end, part_start), part_end))
            parts = next_parts
            if not parts:
                break
        result.extend(parts)
    return _merge_datetime_ranges(result)


def _datetime_ranges_seconds(ranges) -> float:
    return sum((end - start).total_seconds() for start, end in _merge_datetime_ranges(ranges))


def _intersection_seconds(left_ranges, right_ranges) -> float:
    total = 0.0
    for left_start, left_end in _merge_datetime_ranges(left_ranges):
        for right_start, right_end in _merge_datetime_ranges(right_ranges):
            start = max(left_start, right_start)
            end = min(left_end, right_end)
            if end > start:
                total += (end - start).total_seconds()
    return total


def _expected_attendance_ranges_for_day(day, attendance_time: str, non_attendance_time: str, leave_rows) -> list[tuple[datetime, datetime]]:
    base_ranges = [
        _minute_range_to_datetime(day, start, end)
        for start, end in _attendance_time_ranges(attendance_time)
    ]
    if not base_ranges:
        return []
    non_attendance_ranges = _non_attendance_ranges_for_day(day, non_attendance_time)
    leave_ranges = _leave_ranges_for_day(day, leave_rows)
    return _subtract_datetime_ranges(base_ranges, [*non_attendance_ranges, *leave_ranges])


def _non_attendance_ranges_for_day(day, non_attendance_time: str) -> list[tuple[datetime, datetime]]:
    return [
        _minute_range_to_datetime(day, start, end)
        for start, end in _attendance_time_ranges(non_attendance_time)
    ]


def _leave_ranges_for_day(day, leave_rows) -> list[tuple[datetime, datetime]]:
    day_start, day_end = _day_boundary(day)
    leave_ranges = []
    for leave in leave_rows:
        start_time = leave.start_time.astimezone(timezone.get_current_timezone()) if leave.start_time else None
        end_time = leave.end_time.astimezone(timezone.get_current_timezone()) if leave.end_time else None
        if start_time is None or end_time is None:
            continue
        clipped_start = max(start_time, day_start)
        clipped_end = min(end_time, day_end)
        if clipped_end > clipped_start:
            leave_ranges.append((clipped_start, clipped_end))
    return leave_ranges


def _calendar_attendance_duration_items(visitor_user_id: str, first_day, last_day) -> list[dict]:
    return _calendar_attendance_duration_items_by_user([visitor_user_id], first_day, last_day, {}).get(str(visitor_user_id), [])


def _calendar_leave_duration_items(visitor_user_id: str, first_day, last_day, rest_days: set[str]) -> list[dict]:
    return _calendar_leave_duration_items_by_user([visitor_user_id], first_day, last_day, {str(visitor_user_id): rest_days}, {}).get(str(visitor_user_id), [])


def _cached_calendar_attendance_duration_items(visitor_user_id: str, month: str, first_day, last_day) -> list[dict]:
    cache_key = f"crm:attendance:calendar:attendance:v2:{visitor_user_id}:{month}"
    cached = _cache_get(cache_key)
    if cached:
        try:
            data = json.loads(cached)
            if isinstance(data, list):
                return data
        except (TypeError, ValueError):
            pass
    items = _calendar_attendance_duration_items(visitor_user_id, first_day, last_day)
    _cache_set(
        cache_key,
        json.dumps(items, ensure_ascii=False, separators=(",", ":")),
        ttl=CRM_ATTENDANCE_CALENDAR_CACHE_TTL,
    )
    return items


def _cached_calendar_leave_duration_items(visitor_user_id: str, month: str, first_day, last_day, rest_days: set[str]) -> list[dict]:
    rest_digest = hashlib.sha1("|".join(sorted(rest_days)).encode("utf-8")).hexdigest()[:12]
    cache_key = f"crm:attendance:calendar:leave:v2:{visitor_user_id}:{month}:{rest_digest}"
    cached = _cache_get(cache_key)
    if cached:
        try:
            data = json.loads(cached)
            if isinstance(data, list):
                return data
        except (TypeError, ValueError):
            pass
    items = _calendar_leave_duration_items(visitor_user_id, first_day, last_day, rest_days)
    _cache_set(
        cache_key,
        json.dumps(items, ensure_ascii=False, separators=(",", ":")),
        ttl=CRM_ATTENDANCE_CALENDAR_CACHE_TTL,
    )
    return items


def _attendance_time_configs_for_users(user_ids: list[str], year: int | None = None, month: int | None = None) -> dict[str, tuple[str, str]]:
    normalized_user_ids = [str(user_id or "").strip() for user_id in user_ids if str(user_id or "").strip()]
    if not normalized_user_ids:
        return {}
    from .attendance_management import effective_settings, month_start
    from crm_api.models import CrmAttendanceConfigurationVersion
    if CrmAttendanceConfigurationVersion.objects.exists() or CrmAttendanceGroupMonthSetting.objects.exists():
        current = month_start()
        return effective_settings(normalized_user_ids, year or current.year, month or current.month)
    legacy_settings_by_user: dict[str, list[dict]] = {user_id: [] for user_id in normalized_user_ids}
    for setting in (
        CrmAttendanceGroupSetting.objects
        .filter(employee_id__in=normalized_user_ids)
        .order_by("employee_id", "department_id")
        .values("employee_id", "attendance_enabled", "attendance_time", "non_attendance_time")
    ):
        employee_id = str(setting.get("employee_id") or "").strip()
        if employee_id:
            legacy_settings_by_user.setdefault(employee_id, []).append(setting)

    month_settings_by_user: dict[str, list[dict]] = {user_id: [] for user_id in normalized_user_ids}
    if year and month:
        for setting in (
            CrmAttendanceGroupMonthSetting.objects
            .filter(employee_id__in=normalized_user_ids, year=year, month=month)
            .order_by("employee_id", "department_id")
            .values("employee_id", "attendance_enabled", "attendance_time", "non_attendance_time")
        ):
            employee_id = str(setting.get("employee_id") or "").strip()
            if employee_id:
                month_settings_by_user.setdefault(employee_id, []).append(setting)

    template = _default_attendance_group_template()
    default_attendance_time = template.attendance_time if template is not None else DEFAULT_CRM_ATTENDANCE_TIME
    default_non_attendance_time = template.non_attendance_time if template is not None else ""
    result = {}
    for user_id in normalized_user_ids:
        fallback = _attendance_config_from_setting_rows(
            legacy_settings_by_user.get(user_id) or [],
            default_attendance_time,
            default_non_attendance_time,
        )
        result[user_id] = _attendance_config_from_setting_rows(month_settings_by_user.get(user_id) or [], *fallback)
    return result


def _calendar_rest_days_for_user_month(visitor_user_id: str, month: str, first_day, last_day) -> tuple[set[str], set[str]]:
    from .attendance_schedule import month_schedules
    data, errors = month_schedules([visitor_user_id], month, first_day, last_day)
    if visitor_user_id in errors:
        raise DingTalkAPIError(errors[visitor_user_id])
    return data[visitor_user_id]


def _calendar_rest_days_for_users_month(user_ids: list[str], month: str, first_day, last_day) -> tuple[dict[str, set[str]], dict[str, str]]:
    from .attendance_schedule import month_schedules
    data, errors = month_schedules(user_ids, month, first_day, last_day)
    return {uid: pair[0] for uid, pair in data.items()}, errors


def _calendar_attendance_duration_items_by_user(user_ids: list[str], first_day, last_day, attendance_configs: dict[str, tuple[str, str]]) -> dict[str, list[dict]]:
    normalized_user_ids = [str(user_id or "").strip() for user_id in user_ids if str(user_id or "").strip()]
    if not normalized_user_ids:
        return {}
    attendance_rows_by_user_date = {}
    for row in DingTalkAttendanceRecord.objects.filter(
        user_id__in=normalized_user_ids,
        record_date__gte=first_day,
        record_date__lte=last_day,
        actual_check_time__isnull=False,
        **_valid_attendance_record_query(),
    ).order_by("user_id", "record_date", "actual_check_time", "record_id"):
        attendance_rows_by_user_date.setdefault(str(row.user_id), {}).setdefault(row.record_date, []).append(row)

    result = {}
    for user_id in normalized_user_ids:
        items = []
        current_day = first_day
        while current_day <= last_day:
            rows = attendance_rows_by_user_date.get(user_id, {}).get(current_day, [])
            actual_times = [
                row.actual_check_time.astimezone(timezone.get_current_timezone())
                for row in rows
                if row.actual_check_time is not None
            ]
            if not actual_times:
                current_day += timedelta(days=1)
                continue
            start_time = min(actual_times)
            end_time = max(actual_times)
            elapsed_seconds = max(0, int((end_time - start_time).total_seconds()))
            hours = elapsed_seconds / 3600
            has_outside_card = any(
                row.attendance_type == DingTalkAttendanceRecord.ATTENDANCE_TYPE_OUTSIDE
                for row in rows
            )
            attendance_type = "outside" if has_outside_card else "company"
            items.append({
                "date": current_day.isoformat(),
                "type": attendance_type,
                "typeLabel": "外勤" if attendance_type == "outside" else "公司",
                "elapsedSeconds": elapsed_seconds,
                "hours": hours,
                "hoursLabel": f"{elapsed_seconds // 36 / 100:.2f}".rstrip("0").rstrip("."),
                "startTime": start_time.strftime("%H:%M:%S"),
                "endTime": end_time.strftime("%H:%M:%S"),
            })
            current_day += timedelta(days=1)
        result[user_id] = items
    return result


def _calendar_leave_duration_items_by_user(
    user_ids: list[str],
    first_day,
    last_day,
    rest_days_by_user: dict[str, set[str]],
    attendance_configs: dict[str, tuple[str, str]],
) -> dict[str, list[dict]]:
    normalized_user_ids = [str(user_id or "").strip() for user_id in user_ids if str(user_id or "").strip()]
    if not normalized_user_ids:
        return {}
    month_start_dt, month_end_dt = _day_boundary(first_day)[0], _day_boundary(last_day)[1]
    leave_rows_by_user = {}
    for row in DingTalkLeaveRecord.objects.filter(
        user_id__in=normalized_user_ids,
        start_time__lte=month_end_dt,
        end_time__gte=month_start_dt,
    ).order_by("user_id", "start_time", "end_time", "id"):
        leave_rows_by_user.setdefault(str(row.user_id), []).append(row)

    result = {}
    for user_id in normalized_user_ids:
        leave_rows = leave_rows_by_user.get(user_id, [])
        if not leave_rows:
            result[user_id] = []
            continue
        rest_days = rest_days_by_user.get(user_id, set())
        items = []
        current_day = first_day
        while current_day <= last_day:
            date_text = current_day.isoformat()
            if date_text in rest_days:
                current_day += timedelta(days=1)
                continue
            leave_ranges = _leave_ranges_for_day(current_day, leave_rows)
            leave_seconds = _datetime_ranges_seconds(_merge_datetime_ranges(leave_ranges))
            leave_hours = round(leave_seconds / 3600, 1)
            if leave_hours <= 0:
                current_day += timedelta(days=1)
                continue
            items.append({
                "date": date_text,
                "type": "leave",
                "typeLabel": "请假",
                "hours": leave_hours,
                "hoursLabel": f"{leave_seconds / 3600:.1f}",
            })
            current_day += timedelta(days=1)
        result[user_id] = items
    return result


def _visit_dates_by_user_month(user_ids: list[str], first_day, next_month) -> dict[str, set[str]]:
    normalized_user_ids = [str(user_id or "").strip() for user_id in user_ids if str(user_id or "").strip()]
    if not normalized_user_ids:
        return {}
    visit_start, visit_end = _visit_month_start_filter(first_day, next_month)
    result = {user_id: set() for user_id in normalized_user_ids}
    queryset = CrmVisit.objects.all()
    for row in queryset.filter(
        participant_query(queryset, normalized_user_ids),
        deleted_at__isnull=True,
        start_time__gte=visit_start,
        start_time__lt=visit_end,
    ).values("visitor_user_id", "start_time", "participant_user_ids"):
        text = str(row.get("start_time") or "").strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", text):
            for person in visit_participants(row):
                if person["userId"] in result:
                    result[person["userId"]].add(visit_local_date(text))
    return result


def _calendar_attendance_abnormal_dates_from_parts(
    first_day,
    last_day,
    rest_days: set[str],
    attendance_time: str,
    non_attendance_time: str,
    visit_dates: set[str],
    attendance_items=None,
    leave_items=None,
    start_date=None,
    company_calendar=None,
    company_abnormal=None,
) -> list[str]:
    # Before the company rule takes effect use the original nine-hour clock span.
    seconds_by_date = {}
    for item in attendance_items or []:
        date_text = str(item.get("date") or "").strip()
        if not date_text:
            continue
        seconds = _float_or_none(item.get("elapsedSeconds"))
        if seconds is None:
            seconds = (_float_or_none(item.get("hours")) or 0.0) * 3600
        seconds_by_date[date_text] = max(seconds_by_date.get(date_text, 0), seconds)

    abnormal_dates = []
    current_day = max(first_day, start_date) if start_date is not None else first_day
    today = timezone.localdate()
    while current_day <= last_day:
        date_text = current_day.isoformat()
        if current_day >= today:
            current_day += timedelta(days=1)
            continue
        if date_text in rest_days:
            current_day += timedelta(days=1)
            continue
        if date_text in (company_calendar or {}):
            is_abnormal = date_text in (company_abnormal or set())
        else:
            is_abnormal = seconds_by_date.get(date_text, 0) < CRM_ATTENDANCE_REQUIRED_SECONDS
        if is_abnormal:
            abnormal_dates.append(date_text)
        current_day += timedelta(days=1)
    return abnormal_dates


def sync_crm_attendance_abnormal_records(user_ids, dates, *, actor_user_id: str = "system") -> dict:
    from .attendance_management import no_attendance_user_ids
    from .company_attendance_rules import company_abnormal_days, company_calendar
    crm_salesperson_user_ids = _crm_enabled_salesperson_user_ids()
    normalized_user_ids = [
        user_id
        for user_id in _unique_strings(user_ids)
        if user_id in crm_salesperson_user_ids
    ]
    normalized_dates = []
    seen_dates = set()
    for value in dates or []:
        if hasattr(value, "isoformat"):
            day = value
        else:
            try:
                day = datetime.strptime(str(value or "").strip(), "%Y-%m-%d").date()
            except ValueError:
                continue
        if day in seen_dates:
            continue
        seen_dates.add(day)
        normalized_dates.append(day)
    if not normalized_user_ids or not normalized_dates:
        return {"users": 0, "dates": 0, "created": 0, "updated": 0, "skipped": 0}

    employees = {
        item.user_id: item
        for item in Employee.objects.filter(
            user_id__in=normalized_user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).only("user_id", "create_time")
    }
    user_ids = [user_id for user_id in normalized_user_ids if user_id in employees]
    if not user_ids:
        return {"users": 0, "dates": len(normalized_dates), "created": 0, "updated": 0, "skipped": 0}

    dates_by_month = {}
    for day in normalized_dates:
        month_key = day.strftime("%Y-%m")
        dates_by_month.setdefault(month_key, []).append(day)

    existing_records = {
        (item.employee_id, item.abnormal_date): item
        for item in CrmAttendanceAbnormalRecord.objects.filter(
            employee_id__in=user_ids,
            abnormal_date__in=normalized_dates,
        )
    }
    to_create = []
    to_update = []
    now_value = timezone.now()
    skipped = 0

    for month, month_dates in dates_by_month.items():
        first_day = datetime.strptime(f"{month}-01", "%Y-%m-%d").date()
        next_month = (first_day.replace(day=28) + timedelta(days=4)).replace(day=1)
        last_day = next_month - timedelta(days=1)
        exempt_ids = no_attendance_user_ids(user_ids, first_day.year, first_day.month)
        scoped_user_ids = [user_id for user_id in user_ids if user_id not in exempt_ids]
        skipped += len(exempt_ids) * len(month_dates)
        if not scoped_user_ids:
            continue
        rest_days_by_user, errors = _calendar_rest_days_for_users_month(scoped_user_ids, month, first_day, last_day)
        valid_user_ids = [user_id for user_id in scoped_user_ids if user_id not in errors]
        skipped += len(errors) * len(month_dates)
        if not valid_user_ids:
            continue
        attendance_items_by_user = _calendar_attendance_duration_items_by_user(valid_user_ids, first_day, last_day, {})
        company_rules = company_calendar(first_day, last_day)
        company_abnormal = company_abnormal_days(valid_user_ids, company_rules)

        abnormal_dates_by_user = {}
        for user_id in valid_user_ids:
            effective_first_day = _attendance_effective_first_day(first_day, employees.get(user_id))
            abnormal_dates_by_user[user_id] = set(_calendar_attendance_abnormal_dates_from_parts(
                first_day,
                last_day,
                rest_days_by_user.get(user_id, set()),
                "", "", set(),
                attendance_items_by_user.get(user_id, []),
                [],
                effective_first_day,
                company_calendar=company_rules,
                company_abnormal=company_abnormal[user_id],
            ))

        for user_id in valid_user_ids:
            abnormal_dates = abnormal_dates_by_user.get(user_id, set())
            for day in month_dates:
                date_text = day.isoformat()
                is_abnormal = date_text in abnormal_dates
                existing = existing_records.get((user_id, day))
                if existing is None:
                    to_create.append(CrmAttendanceAbnormalRecord(
                        employee_id=user_id,
                        abnormal_date=day,
                        year=day.year,
                        month=day.month,
                        day=day.day,
                        is_abnormal=is_abnormal,
                        created_by=actor_user_id,
                        updated_by=actor_user_id,
                        calculated_at=now_value,
                    ))
                    continue
                if (
                    existing.is_abnormal == is_abnormal
                    and existing.calculated_at
                ):
                    continue
                existing.is_abnormal = is_abnormal
                existing.year = day.year
                existing.month = day.month
                existing.day = day.day
                existing.updated_by = actor_user_id
                existing.calculated_at = now_value
                existing.updated_at = now_value
                to_update.append(existing)

    if to_create:
        CrmAttendanceAbnormalRecord.objects.bulk_create(to_create, batch_size=500, ignore_conflicts=True)
    if to_update:
        CrmAttendanceAbnormalRecord.objects.bulk_update(
            to_update,
            ["is_abnormal", "year", "month", "day", "updated_by", "calculated_at", "updated_at"],
            batch_size=500,
        )
    finalized = finalize_locked_attendance_abnormal_records(actor_user_id="system", actor_name="系统")
    months = {day.strftime("%Y-%m") for day in normalized_dates}
    for month in months:
        _cache_delete_pattern(f"crm:attendance:abnormal:summary:v1:{month}:*")
        _invalidate_attendance_calendar_result_cache(month)
    return {
        "users": len(user_ids),
        "dates": len(normalized_dates),
        "created": len(to_create),
        "updated": len(to_update),
        "autoConfirmed": finalized["updated"],
        "skipped": skipped,
    }


def _office_attendance_ranges(rows) -> list[tuple[datetime, datetime]]:
    ranges = []
    active_start = None
    for row in sorted(rows, key=lambda item: ((item.actual_check_time.timestamp() if item.actual_check_time else -1), item.record_id)):
        if row.attendance_type == DingTalkAttendanceRecord.ATTENDANCE_TYPE_OUTSIDE:
            continue
        actual_time = row.actual_check_time.astimezone(timezone.get_current_timezone()) if row.actual_check_time else None
        if actual_time is None:
            continue
        if row.check_type == DingTalkAttendanceRecord.CHECK_TYPE_ON_DUTY:
            if active_start is None:
                active_start = actual_time
        elif row.check_type == DingTalkAttendanceRecord.CHECK_TYPE_OFF_DUTY:
            if active_start is not None and actual_time > active_start:
                ranges.append((active_start, actual_time))
            active_start = None
    return _merge_datetime_ranges(ranges)


def _visit_month_start_filter(first_day, next_month) -> tuple[str, str]:
    return f"{first_day.isoformat()} 00:00:00", f"{next_month.isoformat()} 00:00:00"


def _calendar_attendance_abnormal_dates(
    visitor_user_id: str,
    first_day,
    last_day,
    next_month,
    rest_days: set[str],
    attendance_items=None,
    leave_items=None,
    start_date=None,
) -> list[str]:
    from .attendance_management import no_attendance_user_ids
    from .company_attendance_rules import company_abnormal_days, company_calendar
    if visitor_user_id in no_attendance_user_ids([visitor_user_id], first_day.year, first_day.month):
        return []
    if attendance_items is None:
        attendance_items = _calendar_attendance_duration_items(visitor_user_id, first_day, last_day)
    company_rules = company_calendar(first_day, last_day)
    company_abnormal = company_abnormal_days([visitor_user_id], company_rules)
    return _calendar_attendance_abnormal_dates_from_parts(
        first_day, last_day, rest_days, "", "", set(), attendance_items, [], start_date,
        company_calendar=company_rules, company_abnormal=company_abnormal[visitor_user_id],
    )


def _preserve_customer_owner_fields_for_participant(
    request,
    item: CrmCustomer,
    before: dict | None = None,
    *,
    can_edit_owner: bool | None = None,
) -> None:
    if _can_edit_customer_owner(request, item) if can_edit_owner is None else can_edit_owner:
        return
    before = before or {}
    item.owner = before.get("owner", item.owner)
    item.owner_user_id = before.get("ownerUserId", item.owner_user_id)


def _preserve_opportunity_owner_fields_for_participant(
    request,
    item: CrmOpportunity,
    before: dict | None = None,
    *,
    can_edit_owner: bool | None = None,
) -> None:
    if _can_edit_opportunity_owner(request, item) if can_edit_owner is None else can_edit_owner:
        return
    before = before or {}
    item.owner = before.get("owner", item.owner)
    item.owner_user_id = before.get("ownerUserId", item.owner_user_id)


def _preserve_opportunity_solution_owner_fields(item: CrmOpportunity, before: dict) -> None:
    item.solution_owner_name = before.get("solutionOwnerName", item.solution_owner_name)
    item.solution_owner_user_id = before.get("solutionOwnerUserId", item.solution_owner_user_id)


def _preserve_opportunity_customer_fields(item: CrmOpportunity, before: dict) -> None:
    item.customer_id = before.get("customerId") or None
    item.customer_name = before.get("customerName", item.customer_name)
    item.signing_customer_id = before.get("signingCustomerId") or None
    item.signing_customer_name = before.get("signingCustomerName", item.signing_customer_name)


def _preserve_opportunity_procurement_source_fields(item: CrmOpportunity, before: dict) -> None:
    item.lead_source = before.get("leadSource", item.lead_source)
    item.lecai_announcement_id = before.get("lecaiAnnouncementId", item.lecai_announcement_id)


def _customer_owner_forbidden() -> JsonResponse:
    return JsonResponse({"error": "当前账号无权调整客户业务员"}, status=403)


def _opportunity_owner_forbidden() -> JsonResponse:
    return JsonResponse({"error": "当前账号无权调整商机业务员"}, status=403)


def _serialize_visit_participants_for_crm(item: CrmVisit) -> list[dict]:
    if not hasattr(item, "_crm_participant_departments"):
        _attach_crm_department_rows([item], lambda visit: visit.visitor_user_id)
    return [
        {**person, **_crm_department_payload_from_rows(item._crm_participant_departments.get(person["userId"], []))}
        for person in serialize_visit_participants(item)
    ]


def _serialize_visit_stat(item: CrmVisit) -> dict:
    participants = _serialize_visit_participants_for_crm(item)
    visit_date = visit_local_date(item.start_time)
    department_payload = _crm_record_department_payload_for_item(item, item.visitor_user_id)
    return {
        "id": f"stat-{item.visit_id}",
        "visitId": item.visit_id,
        "dailyCustomerVisitKey": daily_customer_visit_key(item),
        "visitParticipants": participants,
        "visitor": item.visitor,
        "visitorUserId": item.visitor_user_id,
        "visitorSearch": getattr(item, "_crm_employee_search", {}),
        "dept": department_payload["department"],
        "deptId": department_payload["departmentId"],
        "department": department_payload["department"],
        "departmentId": department_payload["departmentId"],
        "departments": department_payload["departments"],
        "startTime": visit_date,
        "date": visit_date,
        "deleted": item.deleted_at is not None,
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "statsOnly": True,
        "canOpenDetail": False,
        "canEdit": False,
    }


def _crm_history_target_visible(request, module: str, target_id: str) -> bool:
    normalized_module = str(module or "").strip()
    normalized_target_id = str(target_id or "").strip()
    if normalized_module == CrmHistoryLog.MODULE_CUSTOMER:
        return _filter_customer_management_queryset_for_crm(
            request,
            CrmCustomer.objects.filter(customer_id=normalized_target_id),
        ).exists()
    if normalized_module == CrmHistoryLog.MODULE_VISIT:
        return _filter_visit_queryset_for_crm(
            request,
            CrmVisit.objects.filter(visit_id=normalized_target_id),
        ).exists()
    if normalized_module == CrmHistoryLog.MODULE_OPPORTUNITY:
        return _filter_opportunity_queryset_for_crm(
            request,
            CrmOpportunity.objects.filter(opportunity_id=normalized_target_id),
        ).exists()
    if normalized_module == CrmHistoryLog.MODULE_COMPANY_ENTITY:
        return CrmHistoryLog.objects.filter(module=CrmHistoryLog.MODULE_COMPANY_ENTITY, target_id=normalized_target_id).exists()
    return False


def _validate_customer_assignment_identity(request, item: CrmCustomer) -> JsonResponse | None:
    owner_user_id = str(item.owner_user_id or "").strip()
    if not owner_user_id:
        return None

    context = _crm_request_context(request)
    employee = Employee.objects.filter(
        user_id=owner_user_id,
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).first()
    if employee is None:
        return JsonResponse({"error": "请选择有效业务员"}, status=400)

    if not _employee_has_enabled_crm_department(employee, context["enabled_department_ids"]):
        return JsonResponse({"error": "业务员未启用CRM"}, status=403)
    return None


def _validate_record_owner_identity(owner_user_id: str) -> JsonResponse | None:
    if str(owner_user_id or "").strip():
        return None
    return JsonResponse({"error": "业务员缺少员工ID"}, status=400)


def _validate_customer_owner_identity(owner_user_id: str) -> JsonResponse | None:
    return None


def _customer_category_map_for_items(items) -> dict[str, CrmCustomerCategory]:
    attach_customer_personnel(items)
    category_ids = set()
    for item in items:
        level1_id = str(getattr(item, "category_level1_id", "") or "").strip()
        level2_id = str(getattr(item, "category_level2_id", "") or "").strip()
        if level1_id:
            category_ids.add(level1_id)
        if level2_id:
            category_ids.add(level2_id)
    if not category_ids:
        return {}
    return {
        category.category_id: category
        for category in CrmCustomerCategory.objects.filter(category_id__in=category_ids).only("category_id", "name", "parent_id")
    }


def _customer_category_display(item: CrmCustomer, category_map: dict[str, CrmCustomerCategory] | None = None) -> dict:
    level1_id = str(item.category_level1_id or "").strip()
    level2_id = str(item.category_level2_id or "").strip()
    categories = category_map
    if categories is None:
        category_ids = [category_id for category_id in [level1_id, level2_id] if category_id]
        categories = {
            category.category_id: category
            for category in CrmCustomerCategory.objects.filter(category_id__in=category_ids).only("category_id", "name", "parent_id")
        } if category_ids else {}
    level1 = categories.get(level1_id)
    level2 = categories.get(level2_id)
    if level2 is not None and level1 is not None and str(level2.parent_id or "") != str(level1.category_id):
        level2 = None
    return {
        "categoryLevel1Id": level1.category_id if level1 is not None else level1_id,
        "categoryLevel2Id": level2.category_id if level2 is not None else "",
        "categoryLevel1": level1.name if level1 is not None else item.category_level1,
        "categoryLevel2": level2.name if level2 is not None else item.category_level2,
    }


def _customer_category_display_names(item: CrmCustomer, category_map: dict[str, CrmCustomerCategory] | None = None) -> tuple[str, str]:
    category_display = _customer_category_display(item, category_map)
    return category_display["categoryLevel1"], category_display["categoryLevel2"]


def serialize_customer(item: CrmCustomer, category_map: dict[str, CrmCustomerCategory] | None = None) -> dict:
    category_display = _customer_category_display(item, category_map)
    department_payload = _crm_record_department_payload_for_item(item, item.owner_user_id)
    return {
        "id": item.customer_id,
        "addressScope": item.address_scope,
        "countryCode": item.country_code,
        "countryName": item.country_name,
        "countryRevision": item.country_revision,
        **lock_payload(item),
        "name": item.name,
        "taxNumber": item.tax_number,
        "bankName": item.bank_name,
        "bankAccount": item.bank_account,
        "businessAddress": item.business_address,
        "businessPhone": item.business_phone,
        "industry": item.industry,
        **category_display,
        "province": item.province,
        "city": item.city,
        "provinceCode": item.province_code,
        "cityCode": item.city_code,
        "district": item.district,
        "districtCode": item.district_code,
        "regionRevision": item.region_revision,
        "address": item.address,
        "contact": item.contact,
        "phone": item.phone,
        "level": item.level,
        "remark": item.remark,
        "followStatus": item.follow_status,
        "lastFollowTime": item.last_follow_time,
        "lastVisitDate": item.last_visit_date,
        "historicalRevenue": float(item.historical_revenue or 0),
        "currentRevenue": float(item.current_revenue or 0),
        "thisYearRevenue": float(item.this_year_revenue or 0),
        "opportunityCount": item.opportunity_count,
        "owner": item.owner,
        "ownerUserId": item.owner_user_id,
        "isPublic": _customer_has_public_owner(item),
        "department": department_payload["department"],
        "departmentId": department_payload["departmentId"],
        "departments": department_payload["departments"],
        "participants": _list(item.participants),
        "participantUserIds": _list(item.participant_user_ids),
        "currentPersonnel": current_customer_personnel(item),
        "location": _dict(item.location),
        "deleted": item.deleted_at is not None,
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
    }


def serialize_customer_reference(item: CrmCustomer, category_map: dict[str, CrmCustomerCategory] | None = None) -> dict:
    category_display = _customer_category_display(item, category_map)
    department_payload = _crm_record_department_payload_for_item(item, item.owner_user_id)
    return {
        "id": item.customer_id,
        "addressScope": item.address_scope,
        "countryCode": item.country_code,
        "countryName": item.country_name,
        "countryRevision": item.country_revision,
        **lock_payload(item),
        "name": item.name,
        # Keep reference lookups useful for invoice/contract forms without
        # requiring a second customer-detail request after selection.
        "taxNumber": item.tax_number,
        "bankName": item.bank_name,
        "bankAccount": item.bank_account,
        "businessAddress": item.business_address,
        "businessPhone": item.business_phone,
        **category_display,
        "province": item.province,
        "city": item.city,
        "provinceCode": item.province_code,
        "cityCode": item.city_code,
        "district": item.district,
        "districtCode": item.district_code,
        "regionRevision": item.region_revision,
        "address": item.address,
        "owner": item.owner,
        "ownerUserId": item.owner_user_id,
        "isPublic": _customer_has_public_owner(item),
        "currentPersonnel": current_customer_personnel(item),
        "department": department_payload["department"],
        "departmentId": department_payload["departmentId"],
        "departments": department_payload["departments"],
        "deleted": item.deleted_at is not None,
    }


def serialize_customer_for_request(item: CrmCustomer, request, category_map: dict[str, CrmCustomerCategory] | None = None) -> dict:
    payload = serialize_customer(item, category_map)
    if hasattr(item, "registry_source"):
        payload["registrySource"] = item.registry_source or ""
    payload["canEdit"] = _can_edit_customer(request, item)
    payload["canEditOwner"] = _can_edit_customer_owner(request, item)
    payload["canLockBusinessInfo"] = payload["canEdit"] and item.deleted_at is None
    payload["canUnlockBusinessInfo"] = payload["canLockBusinessInfo"] and _crm_request_context(request)["is_admin"]
    return payload


CUSTOMER_LIST_ONLY_FIELDS = [
    "address_scope", "country_code", "country_name", "country_revision",
    *CUSTOMER_BUSINESS_LOCK_FIELDS,
    "province_code", "city_code", "district", "district_code", "region_revision",
    "customer_id",
    "name",
    "tax_number",
    "bank_name",
    "bank_account",
    "business_address",
    "business_phone",
    "industry",
    "category_level1",
    "category_level2",
    "category_level1_id",
    "category_level2_id",
    "province",
    "city",
    "address",
    "contact",
    "phone",
    "level",
    "remark",
    "follow_status",
    "last_follow_time",
    "last_visit_date",
    "historical_revenue",
    "current_revenue",
    "this_year_revenue",
    "opportunity_count",
    "owner",
    "owner_user_id",
    "participants",
    "participant_user_ids",
    "location",
    "deleted_at",
    "created_at",
    "updated_at",
]

CUSTOMER_SORT_FIELDS = {
    "wonAmount": "historical_revenue",
    "oppCount": "opportunity_count",
    "oppAmount": "current_revenue",
    "wonThisYear": "this_year_revenue",
    "lastActivity": "last_visit_date",
}

CUSTOMER_NAME_OPTION_LIMIT = 50
CUSTOMER_FILTER_NAME_OPTION_LIMIT = int(os.getenv("CRM_CUSTOMER_FILTER_NAME_OPTION_LIMIT", "12000") or "12000")
CUSTOMER_NAME_REFERENCE_LIMIT = int(os.getenv("CRM_CUSTOMER_NAME_REFERENCE_LIMIT", "50000") or "50000")
VISIT_LIST_ONLY_FIELDS = [
    "visit_id",
    "customer_id",
    "customer_name",
    "visitor",
    "visitor_user_id",
    "participant_user_ids",
    "participants",
    "purpose",
    "start_time",
    "end_time",
    "address",
    "province",
    "city",
    "summary",
    "result",
    "remark",
    "contacts",
    "photos",
    "location",
    "deleted_at",
    "created_at",
    "updated_at",
]


def _normalize_customer_level_filter(value: str) -> set[str]:
    normalized = str(value or "").strip()
    if not normalized:
        return set()
    if normalized == "A类客户":
        return {"A类客户", "A", "S"}
    if normalized == "B类客户":
        return {"B类客户", "B"}
    if normalized == "C类客户":
        return {"C类客户", "C"}
    if normalized == "未定级":
        return {"未定级", ""}
    return {normalized}


def _apply_customer_list_filters(queryset, params):
    department_id = _int_or_none(params.get("departmentId"))
    department = str(params.get("department") or "").strip()
    owner_user_id = str(params.get("ownerUserId") or "").strip()
    owner = str(params.get("owner") or "").strip()
    participant_user_id = str(params.get("participantUserId") or "").strip()
    province = str(params.get("province") or "").strip()
    province_missing = _truthy_query_param(params.get("provinceMissing"))
    city = str(params.get("city") or "").strip()
    registry_source = str(params.get("registrySource") or "").strip()
    city_missing = _truthy_query_param(params.get("cityMissing"))
    level = str(params.get("level") or "").strip()
    category_level1_id = str(params.get("categoryLevel1Id") or params.get("category_level1_id") or "").strip()
    category_level2_id = str(params.get("categoryLevel2Id") or params.get("category_level2_id") or "").strip()
    category_level1 = str(params.get("categoryLevel1") or "").strip()
    category_level2 = str(params.get("categoryLevel2") or "").strip()
    name = str(params.get("name") or "").strip()
    search = str(params.get("q") or params.get("search") or "").strip()

    queryset = _apply_customer_ownership_filter(queryset, params)
    if department_id is not None:
        user_ids = _crm_enabled_user_ids_for_department_ids({department_id})
        queryset = queryset.filter(owner_user_id__in=user_ids) if user_ids else queryset.none()
    elif department:
        if department == CRM_UNASSIGNED_DEPARTMENT_LABEL:
            user_ids = _crm_enabled_unassigned_user_ids()
            queryset = queryset.filter(owner_user_id__in=user_ids) if user_ids else queryset.none()
        elif crm_sales_org_is_configured():
            department_ids = {
                int(item.get("deptId") or item.get("id"))
                for item in _departments_payload(get_crm_enabled_department_ids())
                if str(item.get("name") or "").strip() == department and _int_or_none(item.get("deptId") or item.get("id")) is not None
            }
            user_ids = _crm_enabled_user_ids_for_department_ids(department_ids)
            queryset = queryset.filter(owner_user_id__in=user_ids) if user_ids else queryset.none()
        else:
            department_ids = {
                int(item)
                for item in Department.objects.filter(name=department).values_list("dept_id", flat=True)
                if _int_or_none(item) is not None
            }
            user_ids = _crm_enabled_user_ids_for_department_ids(department_ids)
            queryset = queryset.filter(owner_user_id__in=user_ids) if user_ids else queryset.none()
    if owner_user_id:
        queryset = queryset.filter(owner_user_id=owner_user_id)
    elif owner:
        queryset = queryset.filter(owner=owner)
    if participant_user_id:
        active_ids = set(Employee.objects.filter(user_id=participant_user_id, status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED).values_list("user_id", flat=True))
        queryset = queryset.filter(Q(owner_user_id__in=active_ids) | _json_list_intersects_query(queryset, "participant_user_ids", active_ids))
    if province_missing:
        queryset = queryset.filter(province="")
    elif province:
        queryset = queryset.filter(province_query([province]))
    if city_missing:
        queryset = queryset.filter(city="")
    elif city:
        queryset = queryset.filter(city=city)
    if registry_source in {"manual", "registry"}:
        queryset = queryset.filter(registry_profile__source=registry_source)
    level_values = _normalize_customer_level_filter(level)
    if level_values:
        queryset = queryset.filter(level__in=level_values)
    if category_level1_id:
        queryset = queryset.filter(category_level1_id=category_level1_id)
    elif category_level1:
        queryset = queryset.filter(category_level1__icontains=category_level1)
    if category_level2_id:
        queryset = queryset.filter(category_level2_id=category_level2_id)
    elif category_level2:
        queryset = queryset.filter(category_level2__icontains=category_level2)
    if name:
        queryset = queryset.filter(name__icontains=name)
    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(owner__icontains=search)
        )
    return queryset


def _customer_list_ordering(params) -> list[str]:
    sort_key = str(params.get("sortKey") or "").strip()
    direction = str(params.get("sortDirection") or "").strip().lower()
    sort_field = CUSTOMER_SORT_FIELDS.get(sort_key)
    if sort_field and direction in {"asc", "desc"}:
        prefix = "-" if direction == "desc" else ""
        return [f"{prefix}{sort_field}", "name", "customer_id"]
    return ["-updated_at", "customer_id"]


def _customer_list_cache_payload(request, params, *, include_deleted: bool, only_deleted: bool) -> dict:
    context = _crm_request_context(request)
    relevant_params = {
        "departmentId": str(params.get("departmentId") or ""),
        "department": str(params.get("department") or ""),
        "ownerUserId": str(params.get("ownerUserId") or ""),
        "owner": str(params.get("owner") or ""),
        "participantUserId": str(params.get("participantUserId") or ""),
        "ownershipStatus": _customer_ownership_status_filter(params),
        "province": str(params.get("province") or ""),
        "provinceMissing": "1" if _truthy_query_param(params.get("provinceMissing")) else "0",
        "city": str(params.get("city") or ""),
        "registrySource": str(params.get("registrySource") or ""),
        "cityMissing": "1" if _truthy_query_param(params.get("cityMissing")) else "0",
        "level": str(params.get("level") or ""),
        "categoryLevel1Id": str(params.get("categoryLevel1Id") or params.get("category_level1_id") or ""),
        "categoryLevel2Id": str(params.get("categoryLevel2Id") or params.get("category_level2_id") or ""),
        "categoryLevel1": str(params.get("categoryLevel1") or ""),
        "categoryLevel2": str(params.get("categoryLevel2") or ""),
        "name": str(params.get("name") or ""),
        "q": str(params.get("q") or params.get("search") or ""),
        "sortKey": str(params.get("sortKey") or ""),
        "sortDirection": str(params.get("sortDirection") or ""),
        "includeDeleted": "1" if include_deleted else "0",
        "onlyDeleted": "1" if only_deleted else "0",
    }
    return {
        "version": _customer_cache_version(),
        "userId": context["user_id"],
        "permission": context["permission"],
        "isAdmin": context["is_admin"],
        "hasAttendancePermission": context["has_attendance_permission"],
        "hasOpportunityReadOnlyPermission": context["has_opportunity_readonly_permission"],
        "hasSolutionPermission": bool(context.get("has_solution_permission")),
        "canViewAllOpportunities": context["can_view_all_opportunities"],
        "canViewAllVisits": context["can_view_all_visits"],
        "accessibleUserIds": sorted(context["accessible_user_ids"]),
        "accessibleDepartmentIds": sorted(int(item) for item in context["accessible_department_ids"]),
        "enabledDepartmentIds": sorted(int(item) for item in context["enabled_department_ids"]),
        "customerVisibilityPolicy": 2,
        "currentPersonnelVersion": 1,
        "customerTerritories": customer_territory_cache_scope(request),
        "organizationRevision": CrmOrganizationSyncState.objects.filter(state_key="auth-organization").values_list("org_revision", flat=True).first(),
        "params": relevant_params,
    }


def _customer_list_cache_key(request, params, *, include_deleted: bool, only_deleted: bool) -> str:
    payload = _customer_list_cache_payload(
        request,
        params,
        include_deleted=include_deleted,
        only_deleted=only_deleted,
    )
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"{CRM_CUSTOMER_LIST_CACHE_PREFIX}:{digest}"


def _crm_default_response_cache_payload(request, *, module: str, version: int, params: dict | None = None) -> dict:
    context = _crm_request_context(request)
    payload = {
        "module": module,
        "customerVisibilityPolicy": 2,
        "version": version,
        "userId": context["user_id"],
        "permission": context["permission"],
        "isAdmin": context["is_admin"],
        "hasAttendancePermission": context["has_attendance_permission"],
        "hasOpportunityReadOnlyPermission": context["has_opportunity_readonly_permission"],
        "hasSolutionPermission": bool(context.get("has_solution_permission")),
        "canViewAllOpportunities": context["can_view_all_opportunities"],
        "canViewAllVisits": context["can_view_all_visits"],
        "accessibleUserIds": sorted(context["accessible_user_ids"]),
        "accessibleDepartmentIds": sorted(int(item) for item in context["accessible_department_ids"]),
        "enabledDepartmentIds": sorted(int(item) for item in context["enabled_department_ids"]),
        "params": params or {},
        "customerTerritories": customer_territory_cache_scope(request),
    }
    if module in {"opportunities", "opportunity_board"}:
        payload["starVersion"] = _opportunity_star_cache_version(context["user_id"])
    if module in {"visits", "visit_stats"}:
        payload["customerPermissionScope"] = _visit_customer_permission_cache_scope(request)
        payload["participantDepartmentVersion"] = 1
    return payload


def _crm_default_response_cache_key(request, *, prefix: str, module: str, version: int, params: dict | None = None) -> str:
    payload = _crm_default_response_cache_payload(request, module=module, version=version, params=params)
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"{prefix}:response:{digest}"


def _cached_response_payload(cache_key: str) -> dict | None:
    raw = _cache_get(cache_key)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _set_cached_response_payload(cache_key: str, payload: dict) -> None:
    _cache_set(cache_key, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def _customer_cached_payload(cache_key: str) -> dict | None:
    raw = _cache_get(cache_key)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("ids"), list) else None


def _set_customer_cached_payload(cache_key: str, payload: dict) -> None:
    _cache_set(cache_key, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


def _build_customer_cached_payload(request, params, queryset, *, include_filter_options: bool = False) -> dict:
    filtered_qs = _apply_customer_list_filters(queryset, params)
    ids = list(filtered_qs.order_by(*_customer_list_ordering(params)).values_list("customer_id", flat=True))
    payload = {
        "ids": ids,
        "total": len(ids),
        "summary": _customer_list_summary(filtered_qs),
    }
    if include_filter_options:
        payload["filterOptions"] = _customer_filter_options(
            queryset,
            request,
            selected_department=str(params.get("department") or ""),
        )
    return payload


def _visit_department_user_ids_for_name(department: str) -> set[str]:
    department = str(department or "").strip()
    if not department:
        return set()
    if department == CRM_UNASSIGNED_DEPARTMENT_LABEL:
        return _crm_visit_unassigned_user_ids()
    if crm_sales_org_is_configured():
        department_ids = {
            int(item.get("deptId") or item.get("id"))
            for item in _departments_payload(get_crm_enabled_department_ids())
            if str(item.get("name") or "").strip() == department and _int_or_none(item.get("deptId") or item.get("id")) is not None
        }
        return _crm_enabled_user_ids_for_department_ids(department_ids)
    department_ids = {
        int(item)
        for item in Department.objects.filter(name=department).values_list("dept_id", flat=True)
        if _int_or_none(item) is not None
    }
    return _crm_enabled_user_ids_for_department_ids(department_ids)


def _crm_visit_unassigned_user_ids() -> set[str]:
    if not crm_sales_org_is_configured():
        return set()
    visits = CrmVisit.objects.order_by().values("visitor_user_id", "participant_user_ids").distinct()
    participant_ids = {person["userId"] for visit in visits for person in visit_participants(visit) if person["userId"]}
    visitor_user_ids = {
        str(user_id or "").strip()
        for user_id in Employee.objects.filter(
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
            user_id__in=participant_ids,
        ).values_list("user_id", flat=True)
        if str(user_id or "").strip()
    }
    assigned_user_ids = get_crm_sales_org_user_ids_for_department_ids(get_crm_enabled_department_ids())
    return visitor_user_ids - assigned_user_ids


def _apply_visit_list_filters(queryset, params):
    customer_id = resolve_customer_id(params.get("customerId"))
    customer_name = str(params.get("customerName") or params.get("name") or "").strip()
    visitor_user_id = str(params.get("visitorUserId") or "").strip()
    visitor = str(params.get("visitor") or "").strip()
    department = str(params.get("department") or "").strip()
    province = str(params.get("province") or "").strip()
    city = str(params.get("city") or "").strip()
    empty_result = _truthy_query_param(params.get("emptyResult"))
    year = str(params.get("year") or "").strip()
    month = str(params.get("month") or "").strip()
    day = str(params.get("day") or "").strip()
    search = str(params.get("q") or params.get("search") or "").strip()

    if customer_id:
        queryset = queryset.filter(customer_id=customer_id)
    if customer_name:
        queryset = queryset.filter(customer_name__icontains=customer_name)
    person_ids = {visitor_user_id} if visitor_user_id else (
        set(Employee.objects.filter(name=visitor).values_list("user_id", flat=True)) if visitor else None
    )
    if department:
        department_user_ids = _visit_department_user_ids_for_name(department)
        person_ids = department_user_ids if person_ids is None else person_ids & department_user_ids
    if person_ids is not None:
        person_query = participant_query(queryset, person_ids)
        if visitor and not visitor_user_id and not department:
            person_query |= Q(visitor=visitor, visitor_user_id="")
        queryset = queryset.filter(person_query)
    if province:
        queryset = queryset.filter(province_query([province]))
    if city:
        queryset = queryset.filter(city=city)
    if empty_result:
        queryset = queryset.filter(Q(result__isnull=True) | Q(result=""))
    if year:
        prefix = year
        if month:
            prefix = f"{year}-{month.zfill(2)}"
            if day:
                prefix = f"{prefix}-{day.zfill(2)}"
        offset_query = Q(start_time__regex=r"(?:[Zz]|[+-]\d{2}:?\d{2})$")
        offset_ids = [pk for pk, value in queryset.filter(offset_query).values_list("pk", "start_time")
                      if visit_local_date(value).startswith(prefix)]
        queryset = queryset.filter((Q(start_time__startswith=prefix) & ~offset_query) | Q(pk__in=offset_ids))
    if search:
        queryset = queryset.filter(
            Q(customer_name__icontains=search)
            | Q(visitor__icontains=search)
            | Q(address__icontains=search)
            | Q(summary__icontains=search)
            | Q(result__icontains=search)
            | Q(purpose__icontains=search)
        )
    return queryset


def _visit_list_ordering(params) -> list[str]:
    return ["-start_time", "-created_at", "visit_id"]


def _visit_list_cache_payload(request, params, *, include_deleted: bool, only_deleted: bool = False) -> dict:
    context = _crm_request_context(request)
    relevant_params = {
        "customerId": str(params.get("customerId") or ""),
        "customerName": str(params.get("customerName") or params.get("name") or ""),
        "visitorUserId": str(params.get("visitorUserId") or ""),
        "visitor": str(params.get("visitor") or ""),
        "department": str(params.get("department") or ""),
        "province": str(params.get("province") or ""),
        "city": str(params.get("city") or ""),
        "emptyResult": "1" if _truthy_query_param(params.get("emptyResult")) else "0",
        "year": str(params.get("year") or ""),
        "month": str(params.get("month") or ""),
        "day": str(params.get("day") or ""),
        "q": str(params.get("q") or params.get("search") or ""),
        "includeDeleted": "1" if include_deleted else "0",
        "onlyDeleted": "1" if only_deleted else "0",
    }
    return {
        "version": _visit_cache_version(),
        "participantDepartmentVersion": 1,
        "userId": context["user_id"],
        "permission": context["permission"],
        "isAdmin": context["is_admin"],
        "hasAttendancePermission": context["has_attendance_permission"],
        "hasOpportunityReadOnlyPermission": context["has_opportunity_readonly_permission"],
        "canViewAllOpportunities": context["can_view_all_opportunities"],
        "canViewAllVisits": context["can_view_all_visits"],
        "accessibleUserIds": sorted(context["accessible_user_ids"]),
        "accessibleDepartmentIds": sorted(int(item) for item in context["accessible_department_ids"]),
        "enabledDepartmentIds": sorted(int(item) for item in context["enabled_department_ids"]),
        "params": relevant_params,
    }


def _visit_customer_permission_cache_scope(request) -> dict:
    context = _crm_request_context(request)
    return {
        "policy": "customer-visitor-attendance-v3",
        "customerTerritories": customer_territory_cache_scope(request),
        "customerVersion": _customer_cache_version(),
        "opportunityVersion": _opportunity_cache_version(),
        "configurationRevisions": list(CrmConfigurationRevision.objects.filter(
            key__in=[CRM_CONFIGURATION_SALES_ORG, CRM_CONFIGURATION_PERMISSIONS],
        ).order_by("key").values_list("key", "revision")),
        "businessCustomerFullAccess": bool(context.get("has_business_customer_full_access")),
        "businessOpportunityAccess": bool(context.get("has_business_opportunity_access")),
        "businessOwnerUserIds": sorted(context.get("business_owner_user_ids") or []),
        "solutionPermission": bool(context.get("has_solution_permission")),
    }


def _visit_list_cache_key(request, params, *, include_deleted: bool, only_deleted: bool = False) -> str:
    payload = _visit_list_cache_payload(request, params, include_deleted=include_deleted, only_deleted=only_deleted)
    payload["customerPermissionScope"] = _visit_customer_permission_cache_scope(request)
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"{CRM_VISIT_LIST_CACHE_PREFIX}:paged:{digest}"


def _visit_cached_payload(cache_key: str) -> dict | None:
    raw = _cache_get(cache_key)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("ids"), list) else None


def _set_visit_cached_payload(cache_key: str, payload: dict) -> None:
    _cache_set(cache_key, json.dumps(payload, ensure_ascii=False, separators=(",", ":")), ttl=CRM_VISIT_LIST_CACHE_TTL)


def _build_visit_cached_payload(params, queryset) -> dict:
    filtered_qs = _apply_visit_list_filters(queryset, params)
    ids = list(filtered_qs.order_by(*_visit_list_ordering(params)).values_list("visit_id", flat=True))
    return {
        "ids": ids,
        "total": len(ids),
    }


def _visit_rows_by_ids_for_page(request, visit_ids: list[str]) -> list[CrmVisit]:
    if not visit_ids:
        return []
    order_map = {visit_id: index for index, visit_id in enumerate(visit_ids)}
    rows = list(
        _filter_visit_queryset_for_crm(
            request,
            CrmVisit.objects.filter(visit_id__in=visit_ids),
        ).only(
            *VISIT_LIST_ONLY_FIELDS,
            "customer__customer_id", "customer__owner_user_id",
            "customer__participant_user_ids", "customer__province",
        )
    )
    return sorted(rows, key=lambda item: order_map.get(item.visit_id, 10_000_000))


def _visit_light_response(
    request,
    *,
    cache_key: str,
    cached: dict,
    page: int,
    page_size: int,
    meta: dict | None = None,
) -> JsonResponse:
    ids = [str(item) for item in cached.get("ids", []) if str(item or "").strip()]
    start = (page - 1) * page_size
    end = start + page_size
    page_items = _visit_rows_by_ids_for_page(request, ids[start:end])
    _attach_crm_department_rows(page_items, lambda item: item.visitor_user_id, include_employee_search=True)
    payload = {
        "items": serialize_visits(page_items, request),
        "total": int(cached.get("total") or len(ids)),
        "page": page,
        "pageSize": page_size,
        "filterOptions": None,
        "listCacheKey": cache_key,
        "cacheHit": True,
    }
    if meta:
        payload.update(meta)
    return JsonResponse(payload)


def _warm_customer_default_cache_for_request(request) -> dict:
    qs = _filter_customer_management_queryset_for_crm(
        request,
        CrmCustomer.objects.filter(deleted_at__isnull=True),
    )
    params = {}
    cache_key = _customer_list_cache_key(request, params, include_deleted=False, only_deleted=False)
    payload = _build_customer_cached_payload(request, params, qs, include_filter_options=True)
    _set_customer_cached_payload(cache_key, payload)
    return {
        "module": "customers",
        "cacheKey": cache_key,
        "total": int(payload.get("total") or 0),
    }


def _customer_list_summary(queryset) -> dict:
    summary = queryset.aggregate(
        total=Count("customer_id"),
        public_count=Count("customer_id", filter=_public_customer_query()),
        won_amount=Sum("historical_revenue"),
        opp_count=Sum("opportunity_count"),
        opp_amount=Sum("current_revenue"),
        won_this_year=Sum("this_year_revenue"),
    )
    return {
        "totalCount": int(summary["total"] or 0),
        "publicCount": int(summary["public_count"] or 0),
        "assignedCount": int(summary["total"] or 0) - int(summary["public_count"] or 0),
        "wonAmount": float(summary["won_amount"] or 0),
        "oppCount": int(summary["opp_count"] or 0),
        "oppAmount": float(summary["opp_amount"] or 0),
        "wonThisYear": float(summary["won_this_year"] or 0),
    }


def _option_payload(values) -> list[dict]:
    return [{"value": value, "label": value} for value in values if value]


def _sort_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _sort_department_names_by_crm_order(names) -> list[str]:
    unique_names = [name for name in dict.fromkeys(str(item or "").strip() for item in names) if name]
    if not unique_names:
        return []
    if crm_sales_org_is_configured():
        order_by_name = {
            str(item.get("name") or "").strip(): _sort_int(item.get("sortOrder"), 10_000_000)
            for item in _departments_payload(get_crm_enabled_department_ids())
            if str(item.get("name") or "").strip()
        }
        return sorted(unique_names, key=lambda name: (order_by_name.get(name, 10_000_000), name))
    order_map = get_crm_enabled_department_order()
    departments = Department.objects.filter(name__in=unique_names).only("dept_id", "name")
    order_by_name = {
        department.name: order_map.get(int(department.dept_id), 10_000_000)
        for department in departments
        if department.name
    }
    return sorted(unique_names, key=lambda name: (order_by_name.get(name, 10_000_000), name))


def _sort_owner_names_by_crm_department_order(owner_rows) -> list[str]:
    normalized_rows = []
    owner_names: list[str] = []
    owner_user_ids: set[str] = set()
    for row in owner_rows:
        owner_name = str(row.get("owner") or "").strip()
        if not owner_name:
            continue
        owner_user_id = str(row.get("owner_user_id") or "").strip()
        normalized_rows.append((owner_name, owner_user_id))
        owner_names.append(owner_name)
        if owner_user_id:
            owner_user_ids.add(owner_user_id)
    unique_names = [name for name in dict.fromkeys(owner_names) if name]
    if not unique_names:
        return []

    missing_names = {name for name, user_id in normalized_rows if name and not user_id}
    employees_by_name = {}
    if missing_names:
        for employee in Employee.objects.filter(name__in=missing_names).order_by("name", "status", "user_id"):
            current = employees_by_name.get(employee.name)
            if current is None or (
                current.status != Employee.STATUS_ACTIVE
                and employee.status == Employee.STATUS_ACTIVE
            ):
                employees_by_name[employee.name] = employee
                owner_user_ids.add(str(employee.user_id))

    rows_by_user = _crm_enabled_department_rows_for_user_ids(owner_user_ids)
    order_by_name: dict[str, tuple[int, int, int, str]] = {}
    def sort_int(value, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    for owner_name, owner_user_id in normalized_rows:
        effective_user_id = owner_user_id
        if not effective_user_id:
            effective_user_id = str(getattr(employees_by_name.get(owner_name), "user_id", "") or "").strip()
        department_rows = rows_by_user.get(effective_user_id, []) if effective_user_id else []
        if department_rows:
            sort_key = min(
                (
                    sort_int(department_row.get("sortOrder"), 10_000_000),
                    sort_int(department_row.get("memberLevelOrder"), 99),
                    sort_int(department_row.get("memberOrder"), 10_000_000),
                    owner_name,
                )
                for department_row in department_rows
            )
            current_key = order_by_name.get(owner_name)
            if current_key is None or sort_key < current_key:
                order_by_name[owner_name] = sort_key
    return sorted(unique_names, key=lambda name: order_by_name.get(name, (10_000_000, 99, 10_000_000, name)))


def _customer_filter_options(queryset, request=None, *, selected_department: str = "") -> dict:
    context = _crm_request_context(request) if request is not None else None
    department_ids = context["accessible_department_ids"] if context is not None else get_crm_enabled_department_ids()
    departments = [item["name"] for item in _departments_payload(department_ids)]
    department_options = _sort_department_names_by_crm_order(departments)
    selected_department = str(selected_department or "").strip()
    if (
        crm_sales_org_is_configured()
        and queryset.filter(owner_user_id__in=_crm_enabled_unassigned_user_ids()).exists()
        and CRM_UNASSIGNED_DEPARTMENT_LABEL not in department_options
    ):
        department_options.append(CRM_UNASSIGNED_DEPARTMENT_LABEL)
    owner_rows = _crm_unassigned_owner_rows(queryset) if selected_department == CRM_UNASSIGNED_DEPARTMENT_LABEL else []
    return {
        "departments": _option_payload(department_options),
        "owners": _option_payload(_sort_owner_names_by_crm_department_order(owner_rows)),
        "customers": [],
        "provinces": [],
        "citiesByProvince": {},
    }


def _region_filter_options() -> dict:
    snapshot = get_region_snapshot()
    def option(row):
        return {**row, "value": row["name"], "label": row["name"]}
    return {
        "provinces": [option(row) for row in snapshot.items if row["level"] == "province"],
        "citiesByProvince": {row["name"]: [option(city) for city in snapshot.items
            if city["parentCode"] == row["code"]] for row in snapshot.items if row["level"] == "province"},
        "regionRevision": snapshot.revision,
    }


def _crm_visit_people_profiles_for_filter(queryset=None, request=None, *, selected_department: str = "") -> list[dict]:
    by_user_id: dict[str, dict] = {}
    employee_profiles = _crm_visible_employee_profiles(request) if request is not None else _crm_enabled_employee_profiles()
    for employee in employee_profiles:
        user_id = str(employee.get("userId") or employee.get("id") or "").strip()
        name = str(employee.get("rawName") or employee.get("name") or user_id).strip()
        if not user_id or not name:
            continue
        by_user_id[user_id] = {
            **employee,
            "userId": user_id,
            "id": user_id,
            "name": name,
            "rawName": name,
        }

    if queryset is not None:
        rows = list(
            queryset
            .exclude(Q(visitor_user_id="") & Q(visitor=""))
            .values("visitor_user_id", "visitor", "participant_user_ids", "participants")
            .distinct()
        )
        rows = [{"visitor_user_id": person["userId"], "visitor": person["name"]}
                for row in rows for person in visit_participants(row)]
        user_ids = {
            str(row.get("visitor_user_id") or "").strip()
            for row in rows
            if str(row.get("visitor_user_id") or "").strip()
        }
        employees_by_id = {
            employee.user_id: employee
            for employee in Employee.objects.filter(
                user_id__in=user_ids,
                status=Employee.STATUS_ACTIVE,
                account_status=Employee.ACCOUNT_ENABLED,
            )
        } if user_ids else {}
        missing_names = {
            str(row.get("visitor") or "").strip()
            for row in rows
            if not str(row.get("visitor_user_id") or "").strip() and str(row.get("visitor") or "").strip()
        }
        employees_by_name: dict[str, Employee] = {}
        if missing_names:
            for employee in Employee.objects.filter(
                name__in=missing_names,
                status=Employee.STATUS_ACTIVE,
                account_status=Employee.ACCOUNT_ENABLED,
            ).order_by("name", "user_id"):
                employees_by_name.setdefault(employee.name, employee)
        for row in rows:
            visitor_user_id = str(row.get("visitor_user_id") or "").strip()
            visitor_name = str(row.get("visitor") or "").strip()
            employee = employees_by_id.get(visitor_user_id) if visitor_user_id else employees_by_name.get(visitor_name)
            if employee is None:
                continue
            user_id = str(employee.user_id or "").strip()
            name = str(employee.name or "").strip()
            if not user_id or not name:
                continue
            key = user_id
            if key in by_user_id:
                continue
            by_user_id[key] = {
                "userId": user_id,
                "id": user_id or name,
                "name": name,
                "rawName": name,
                "pinyin": employee.pinyin,
                "pinyinInitials": employee.pinyin_initials,
                "avatarUrl": str(getattr(employee, "avatar_url", "") or ""),
                "status": str(getattr(employee, "status", "") or ""),
                "accountStatus": str(getattr(employee, "account_status", "") or ""),
                "departments": [],
            }

    rows_by_user = _crm_enabled_department_rows_for_user_ids(
        [profile.get("userId") for profile in by_user_id.values()],
        department_ids=get_crm_enabled_department_ids(),
    )
    for profile in by_user_id.values():
        user_id = str(profile.get("userId") or "").strip()
        if user_id:
            profile["departments"] = rows_by_user.get(user_id, profile.get("departments") or [])

    selected_department = str(selected_department or "").strip()
    profiles = list(by_user_id.values())
    if selected_department and selected_department != CRM_UNASSIGNED_DEPARTMENT_LABEL:
        profiles = [
            profile for profile in profiles
            if any(str(department.get("name") or "").strip() == selected_department for department in profile.get("departments") or [])
        ]
    elif selected_department == CRM_UNASSIGNED_DEPARTMENT_LABEL:
        unassigned_user_ids = _crm_visit_unassigned_user_ids()
        profiles = [
            profile for profile in profiles
            if str(profile.get("userId") or "").strip() in unassigned_user_ids
        ]
    return profiles


def _visit_filter_options(queryset, request=None, *, selected_department: str = "") -> dict:
    context = _crm_request_context(request) if request is not None else None
    department_ids = context["accessible_department_ids"] if context is not None else get_crm_enabled_department_ids()
    departments = [item["name"] for item in _departments_payload(department_ids)]
    all_people_profiles = _crm_visit_people_profiles_for_filter(queryset, request=request)
    department_options = _sort_department_names_by_crm_order(list(set(departments) | {
        row["name"] for person in all_people_profiles for row in person.get("departments", []) if row.get("name")
    }))
    selected_department = str(selected_department or "").strip()
    if (
        crm_sales_org_is_configured()
        and queryset.filter(participant_query(queryset, _crm_visit_unassigned_user_ids())).exists()
        and CRM_UNASSIGNED_DEPARTMENT_LABEL not in department_options
    ):
        department_options.append(CRM_UNASSIGNED_DEPARTMENT_LABEL)
    people_profiles = all_people_profiles
    if selected_department:
        people_profiles = [person for person in people_profiles if (
            any(row.get("name") == selected_department for row in person.get("departments", []))
            or (selected_department == CRM_UNASSIGNED_DEPARTMENT_LABEL and not person.get("departments"))
        )]
    search_by_name = {}
    for profile in people_profiles:
        name = str(profile.get("name") or profile.get("rawName") or "").strip()
        search = search_by_name.setdefault(name, {"searchIds": [], "pinyin": [], "pinyinInitials": []})
        search["searchIds"].append(profile.get("userId") or profile.get("id") or "")
        search["pinyin"].append(profile.get("pinyin") or "")
        search["pinyinInitials"].append(profile.get("pinyinInitials") or "")
    region_options = _region_filter_options()
    visitor_rows = [
        {
            "owner": str(profile.get("name") or profile.get("rawName") or "").strip(),
            "owner_user_id": str(profile.get("userId") or profile.get("id") or "").strip(),
        }
        for profile in people_profiles
    ]
    year_bounds = queryset.aggregate(min_start=Min("start_time"), max_start=Max("start_time"))
    years = []
    min_year = _int_or_none(str(year_bounds.get("min_start") or "")[:4])
    max_year = _int_or_none(str(year_bounds.get("max_start") or "")[:4])
    if min_year is not None and max_year is not None and 1900 <= min_year <= max_year <= 2200:
        years = [str(year) for year in range(min_year, max_year + 1)]
    return {
        "departments": _option_payload(department_options),
        "visitors": [
            {**option, **search_by_name.get(option["value"], {})}
            for option in _option_payload(_sort_owner_names_by_crm_department_order(visitor_rows))
        ],
        "customers": [],
        "years": _option_payload(years),
        "provinces": region_options["provinces"],
        "citiesByProvince": region_options["citiesByProvince"],
    }


def _customer_name_options(queryset, keyword: str = "", limit: int = CUSTOMER_NAME_OPTION_LIMIT) -> list[dict]:
    keyword = str(keyword or "").strip()
    limit = max(1, min(int(limit or CUSTOMER_NAME_OPTION_LIMIT), 200))
    rows = queryset.exclude(name="")
    if keyword:
        rows = rows.filter(Q(name__icontains=keyword))
    rows = rows.order_by("name", "customer_id").values("name")[:limit]
    return [
        {
            "value": row["name"],
            "label": row["name"],
        }
        for row in rows
        if row.get("name")
    ]


def _customer_name_reference_options(queryset, keyword: str = "", limit: int = CUSTOMER_NAME_REFERENCE_LIMIT) -> list[dict]:
    keyword = str(keyword or "").strip()
    try:
        limit_value = int(limit or CUSTOMER_NAME_REFERENCE_LIMIT)
    except (TypeError, ValueError):
        limit_value = CUSTOMER_NAME_REFERENCE_LIMIT
    limit_value = max(1, min(limit_value, CUSTOMER_NAME_REFERENCE_LIMIT))
    rows = queryset.exclude(name="")
    if keyword:
        rows = rows.filter(
            Q(name__icontains=keyword) | Q(customer_id__icontains=keyword)
            | Q(registry_profile__credit_no__icontains=keyword) | Q(tax_number__icontains=keyword)
            | Q(owner__icontains=keyword) | Q(province__icontains=keyword) | Q(city__icontains=keyword)
        )
    rows = list(rows.select_related("registry_profile").only(
        "customer_id", "name", "owner", "owner_user_id", "province", "city", "tax_number",
        "registry_profile__credit_no",
    ).order_by("name", "customer_id")[:limit_value])
    _attach_crm_department_rows(rows, lambda item: item.owner_user_id)
    return [
        {
            "id": item.customer_id,
            "name": item.name,
            "value": item.name,
            "label": item.name,
            "owner": item.owner,
            "creditNo": getattr(getattr(item, "registry_profile", None), "credit_no", "") or item.tax_number,
            "province": item.province,
            "city": item.city,
            "department": _crm_record_department_payload_for_item(item, item.owner_user_id)["department"],
            "departments": _crm_record_department_payload_for_item(item, item.owner_user_id)["departments"],
        }
        for item in rows
        if item.name
    ]


def _customer_name_duplicate_options(name: str, exclude_customer_id: str = "", limit: int = 5, queryset=None) -> list[dict]:
    keyword = str(name or "").strip()
    normalized_keyword = _normalize_customer_name_for_dedupe(keyword)
    if len(normalized_keyword) < 2:
        return []
    exclude_customer_id = str(exclude_customer_id or "").strip()
    try:
        limit_value = max(1, min(int(limit or 5), 10))
    except (TypeError, ValueError):
        limit_value = 5
    candidates = []
    allowed_customer_ids = None
    if queryset is not None:
        allowed_customer_ids = set(queryset.values_list("customer_id", flat=True))
    keyword_chars = set(normalized_keyword)
    for customer_id, customer_name, normalized_name in _customer_dedupe_index():
        if allowed_customer_ids is not None and customer_id not in allowed_customer_ids:
            continue
        if exclude_customer_id and customer_id == exclude_customer_id:
            continue
        if not normalized_name:
            continue
        exact = normalized_name == normalized_keyword
        contains = normalized_keyword in normalized_name or normalized_name in normalized_keyword
        shared = len(keyword_chars & set(normalized_name))
        if not (exact or contains or shared >= min(2, len(keyword_chars))):
            continue
        score = 1000 if exact else 0
        if contains:
            score += 360
        score += int(shared / max(1, len(keyword_chars)) * 180)
        score -= abs(len(normalized_keyword) - len(normalized_name)) * 3
        candidates.append((score, exact, customer_id, customer_name))
    candidates.sort(key=lambda item: (-int(item[1]), -item[0], item[3]))
    selected = candidates[:limit_value]
    if not selected:
        return []
    customer_ids = [customer_id for _, _, customer_id, _ in selected]
    customers_by_id = {
        item.customer_id: item
        for item in CrmCustomer.objects.filter(customer_id__in=customer_ids).only("customer_id", "name", "owner", "owner_user_id")
    }
    items = [customers_by_id.get(customer_id) for _, _, customer_id, _ in selected if customers_by_id.get(customer_id) is not None]
    _attach_crm_department_rows(items, lambda item: item.owner_user_id)
    exact_by_id = {customer_id: exact for _, exact, customer_id, _ in selected}
    score_by_id = {customer_id: score for score, _, customer_id, _ in selected}
    return [
        {
            "id": item.customer_id,
            "name": item.name,
            "value": item.name,
            "label": item.name,
            "owner": item.owner,
            "department": _crm_record_department_payload_for_item(item, item.owner_user_id)["department"],
            "departments": _crm_record_department_payload_for_item(item, item.owner_user_id)["departments"],
            "exact": bool(exact_by_id.get(item.customer_id)),
            "score": int(score_by_id.get(item.customer_id) or 0),
        }
        for item in items
        if item.name
    ]


def _customer_rows_by_ids_for_page(request, customer_ids: list[str]) -> list[CrmCustomer]:
    if not customer_ids:
        return []
    order_map = {customer_id: index for index, customer_id in enumerate(customer_ids)}
    rows = list(
        _filter_customer_management_queryset_for_crm(
            request,
            CrmCustomer.objects.filter(customer_id__in=customer_ids),
        ).only(*CUSTOMER_LIST_ONLY_FIELDS).annotate(registry_source=F("registry_profile__source"))
    )
    return sorted(rows, key=lambda item: order_map.get(item.customer_id, 10_000_000))


def _customer_light_response(
    request,
    *,
    cache_key: str,
    cached: dict,
    page: int,
    page_size: int,
    meta: dict | None = None,
) -> JsonResponse:
    ids = [str(item) for item in cached.get("ids", []) if str(item or "").strip()]
    start = (page - 1) * page_size
    end = start + page_size
    page_ids = ids[start:end]
    page_items = _customer_rows_by_ids_for_page(request, page_ids)
    _attach_crm_department_rows(page_items, lambda item: item.owner_user_id)
    category_map = _customer_category_map_for_items(page_items)
    payload = {
        "items": [serialize_customer_for_request(item, request, category_map) for item in page_items],
        "total": int(cached.get("total") or len(ids)),
        "page": page,
        "pageSize": page_size,
        "summary": cached.get("summary") or None,
        "filterOptions": None,
        "listCacheKey": cache_key,
        "cacheHit": True,
    }
    if meta:
        payload.update(meta)
    return JsonResponse(payload)


def serialize_contact(item: CrmCustomerContact) -> dict:
    return {
        "id": item.contact_id,
        "customerId": item.customer_id,
        "name": item.name,
        "phone": item.phone,
        "wechat": item.wechat,
        "position": item.position,
        "remark": item.remark,
    }


def serialize_visits(items, request=None) -> list[dict]:
    items = list(items)
    if any(not hasattr(item, "_crm_participant_departments") for item in items):
        _attach_crm_department_rows(items, lambda item: item.visitor_user_id, include_employee_search=True)
    if request is not None and items:
        customer_ids = {item.customer_id for item in items if item.customer_id}
        visible_ids = set(_filter_customer_management_queryset_for_crm(
            request, CrmCustomer.objects.filter(pk__in=customer_ids),
        ).values_list("pk", flat=True)) if customer_ids else set()
        for item in items:
            item._crm_can_view_customer = item.customer_id in visible_ids
    return [serialize_visit(item, request) for item in items]


def serialize_visit(item: CrmVisit, request=None) -> dict:
    participants = _serialize_visit_participants_for_crm(item)
    department_payload = _crm_record_department_payload_for_item(item, item.visitor_user_id)
    payload = {
        "id": item.visit_id,
        "dailyCustomerVisitKey": daily_customer_visit_key(item),
        "visitParticipants": participants,
        "participantUserIds": [person["userId"] for person in visit_participants(item) if person["userId"]],
        "participants": [person["name"] for person in visit_participants(item)],
        "customerId": item.customer_id or "",
        "customerName": item.customer_name,
        "visitor": item.visitor,
        "visitorUserId": item.visitor_user_id,
        "visitorSearch": getattr(item, "_crm_employee_search", {}),
        "dept": department_payload["department"],
        "deptId": department_payload["departmentId"],
        "department": department_payload["department"],
        "departmentId": department_payload["departmentId"],
        "departments": department_payload["departments"],
        "purpose": item.purpose,
        "startTime": visit_local_time(item.start_time),
        "endTime": visit_local_time(item.end_time),
        "address": item.address,
        "province": item.province,
        "city": item.city,
        "summary": item.summary,
        "result": item.result,
        "remark": item.remark,
        "contacts": _list(item.contacts),
        "photos": _normalize_visit_photo_urls(item.photos, request, visit_id=item.pk) if request is not None else _list(item.photos),
        "location": _dict(item.location),
        "deleted": item.deleted_at is not None,
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
    }
    if request is not None:
        payload["canEdit"] = _can_edit_visit(request, item)
        # A visible visit identifies its customer without granting customer access.
        can_view_customer = getattr(item, "_crm_can_view_customer", None)
        if can_view_customer is None:
            can_view_customer = bool(item.customer_id) and _filter_customer_management_queryset_for_crm(
                request, CrmCustomer.objects.filter(pk=item.customer_id),
            ).exists()
        payload["canViewCustomer"] = bool(can_view_customer)
    return payload


def _opportunity_star_user_id(request) -> str:
    return get_request_permission_user_id(request)


def _opportunity_starred(item: CrmOpportunity, request=None) -> bool:
    user_id = _opportunity_star_user_id(request) if request is not None else ""
    if not user_id:
        return False
    prefetched_user_ids = getattr(item, "_current_user_star_user_ids", None)
    if prefetched_user_ids is not None:
        return user_id in prefetched_user_ids
    return CrmOpportunityStar.objects.filter(opportunity=item, user_id=user_id).exists()


def _prefetch_opportunity_stars(items: list[CrmOpportunity], request) -> None:
    user_id = _opportunity_star_user_id(request)
    if not user_id or not items:
        return
    opportunity_ids = [item.opportunity_id for item in items]
    starred_ids = set(
        CrmOpportunityStar.objects.filter(
            opportunity_id__in=opportunity_ids,
            user_id=user_id,
        ).values_list("opportunity_id", flat=True)
    )
    for item in items:
        item._current_user_star_user_ids = {user_id} if item.opportunity_id in starred_ids else set()


def serialize_opportunity(item: CrmOpportunity, request=None) -> dict:
    customer = item.customer
    signing_customer = item.signing_customer
    department_payload = _crm_record_department_payload_for_item(item, item.owner_user_id)
    contract_type, contract_details = _normalize_contract_type_with_details(
        item.contract_type,
        item.contract_details,
    )
    payload = {
        "id": item.opportunity_id,
        "name": item.name,
        "customerId": item.customer_id or "",
        "customerName": item.customer_name,
        "customerProvince": customer.province if customer else "",
        "customerCity": customer.city if customer else "",
        "signingCustomerId": item.signing_customer_id or "",
        "signingCustomerName": item.signing_customer_name,
        "signingCustomerProvince": signing_customer.province if signing_customer else "",
        "signingCustomerCity": signing_customer.city if signing_customer else "",
        "dealerCustomerId": item.dealer_customer_id,
        "dealerCustomerName": item.dealer_customer_name,
        "dealerCustomerProvince": item.dealer_customer_province,
        "dealerCustomerCity": item.dealer_customer_city,
        "stage": _normalize_opportunity_stage(item.stage),
        "status": _normalize_opportunity_status(item.status),
        "owner": item.owner,
        "ownerUserId": item.owner_user_id,
        "solutionOwnerName": item.solution_owner_name,
        "solutionOwnerUserId": item.solution_owner_user_id,
        "dept": department_payload["department"],
        "deptId": department_payload["departmentId"],
        "department": department_payload["department"],
        "departmentId": department_payload["departmentId"],
        "departments": department_payload["departments"],
        "participants": _list(item.participants),
        "participantUserIds": _list(item.participant_user_ids),
        "amount": float(item.amount or 0),
        "probability": item.probability,
        "leadSource": item.lead_source,
        "lecaiAnnouncementId": item.lecai_announcement_id,
        "source": item.source,
        "competitor": item.competitor,
        "expectedCloseDate": item.expected_close_date,
        "contractNo": item.contract_no,
        "orderTime": item.order_time,
        "contractSigningDate": item.contract_signing_date,
        "contractType": contract_type,
        "signingCompany": item.signing_company,
        "auxiliaryExpenses": _normalize_opportunity_auxiliary_expenses(item.auxiliary_expenses),
        "contractDetails": contract_details,
        "lastFollowTime": item.last_follow_time,
        "starred": _opportunity_starred(item, request),
        "deleted": item.deleted_at is not None,
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "ourAmount": float(item.our_amount or 0),
        "totalAmount": float(item.total_amount or 0),
        "projectTime": item.project_time,
        "expectedCompletionStartDate": item.expected_completion_start_date,
        "expectedCompletionEndDate": item.expected_completion_end_date,
        "deadlineMustFinish": bool(item.deadline_must_finish),
        "stageDesc": item.stage_desc,
        "overview": item.overview,
        "purchaseNeed": item.purchase_need,
        "classroomCount": item.classroom_count,
        "canParticipate": item.can_participate,
        "cannotParticipate": item.cannot_participate,
        "keyPerson": item.key_person,
        "bidTime": item.bid_time,
        "bidRemark": item.bid_remark,
        "winRecord": item.win_record,
        "contractAttachment": _contract_attachments_from_value(item.contract_attachment),
        "contractInfo": item.contract_info,
        "failureReason": item.failure_reason,
        "projectSituation": _normalize_opportunity_project_situation(item.project_situation),
        "bidControlLevel": _normalize_opportunity_bid_control_level(item.bid_control_level),
        "bidScoreLevel": _normalize_opportunity_bid_score_level(item.bid_score_level),
        "bidStrategy": item.bid_strategy,
        "orderType": _normalize_opportunity_order_type(item.order_type),
        "integrationWorkTypes": _normalize_opportunity_integration_work_types(item.integration_work_types),
        "integrationEngineeringArea": item.integration_engineering_area,
        "integrationWiringClassrooms": item.integration_wiring_classrooms,
        "integrationEquipmentClassrooms": item.integration_equipment_classrooms,
        "integrationFurnitureClassrooms": item.integration_furniture_classrooms,
        "cableIncluded": _normalize_opportunity_cable_included(item.cable_included),
        "cableParticipatable": _normalize_opportunity_cable_participatable(item.cable_participatable),
        "cableNotParticipateReason": item.cable_not_participate_reason,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
    }
    payload.update(_opportunity_business_user_payload(item))
    if request is not None:
        payload["canEdit"] = _can_edit_opportunity(request, item)
        payload["canEditOwner"] = _can_edit_opportunity_owner(request, item)
        payload["canEditSolutionOwner"] = _can_edit_opportunity_solution_owner(request, item)
        payload["canEditCustomerData"] = bool(customer is not None and _can_edit_customer(request, customer))
        payload["canContractReview"] = _can_review_opportunity_contract(request, item)
    return payload


def serialize_opportunity_list_lite(item: CrmOpportunity, request=None) -> dict:
    customer = item.customer
    signing_customer = item.signing_customer
    department_payload = _crm_record_department_payload_for_item(item, item.owner_user_id)
    contract_type, contract_details = _normalize_contract_type_with_details(
        item.contract_type,
        item.contract_details,
    )
    payload = {
        "id": item.opportunity_id,
        "name": item.name,
        "customerId": item.customer_id or "",
        "customerName": item.customer_name,
        "customerProvince": customer.province if customer else "",
        "customerCity": customer.city if customer else "",
        "signingCustomerId": item.signing_customer_id or "",
        "signingCustomerName": item.signing_customer_name,
        "signingCustomerProvince": signing_customer.province if signing_customer else "",
        "signingCustomerCity": signing_customer.city if signing_customer else "",
        "dealerCustomerId": item.dealer_customer_id,
        "dealerCustomerName": item.dealer_customer_name,
        "dealerCustomerProvince": item.dealer_customer_province,
        "dealerCustomerCity": item.dealer_customer_city,
        "stage": _normalize_opportunity_stage(item.stage),
        "status": _normalize_opportunity_status(item.status),
        "owner": item.owner,
        "ownerUserId": item.owner_user_id,
        "solutionOwnerName": item.solution_owner_name,
        "solutionOwnerUserId": item.solution_owner_user_id,
        "dept": department_payload["department"],
        "deptId": department_payload["departmentId"],
        "department": department_payload["department"],
        "departmentId": department_payload["departmentId"],
        "departments": department_payload["departments"],
        "probability": item.probability,
        "leadSource": item.lead_source,
        "lecaiAnnouncementId": item.lecai_announcement_id,
        "expectedCloseDate": item.expected_close_date,
        "contractNo": item.contract_no,
        "orderTime": item.order_time,
        "contractSigningDate": item.contract_signing_date,
        "contractType": contract_type,
        "signingCompany": item.signing_company,
        "auxiliaryExpenses": _normalize_opportunity_auxiliary_expenses(item.auxiliary_expenses),
        "contractDetails": contract_details,
        "lastFollowTime": item.last_follow_time,
        "starred": _opportunity_starred(item, request),
        "deleted": item.deleted_at is not None,
        "deletedAt": item.deleted_at.isoformat() if item.deleted_at else "",
        "ourAmount": float(item.our_amount or 0),
        "totalAmount": float(item.total_amount or 0),
        "projectTime": item.project_time,
        "expectedCompletionStartDate": item.expected_completion_start_date,
        "expectedCompletionEndDate": item.expected_completion_end_date,
        "deadlineMustFinish": bool(item.deadline_must_finish),
        "stageDesc": item.stage_desc,
        "overview": item.overview,
        "purchaseNeed": item.purchase_need,
        "keyPerson": item.key_person,
        "bidTime": item.bid_time,
        "projectSituation": _normalize_opportunity_project_situation(item.project_situation),
        "bidControlLevel": _normalize_opportunity_bid_control_level(item.bid_control_level),
        "bidScoreLevel": _normalize_opportunity_bid_score_level(item.bid_score_level),
        "bidStrategy": item.bid_strategy,
        "orderType": _normalize_opportunity_order_type(item.order_type),
        "integrationWorkTypes": _normalize_opportunity_integration_work_types(item.integration_work_types),
        "integrationEngineeringArea": item.integration_engineering_area,
        "integrationWiringClassrooms": item.integration_wiring_classrooms,
        "integrationEquipmentClassrooms": item.integration_equipment_classrooms,
        "integrationFurnitureClassrooms": item.integration_furniture_classrooms,
        "cableIncluded": _normalize_opportunity_cable_included(item.cable_included),
        "cableParticipatable": _normalize_opportunity_cable_participatable(item.cable_participatable),
        "cableNotParticipateReason": item.cable_not_participate_reason,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
    }
    payload.update(_opportunity_business_user_payload(item))
    if request is not None:
        payload["canEdit"] = _can_edit_opportunity(request, item)
        payload["canEditOwner"] = _can_edit_opportunity_owner(request, item)
        payload["canEditSolutionOwner"] = _can_edit_opportunity_solution_owner(request, item)
        payload["canEditCustomerData"] = bool(customer is not None and _can_edit_customer(request, customer))
        payload["canContractReview"] = _can_review_opportunity_contract(request, item)
    return payload


def serialize_opportunity_board(item: CrmOpportunity, request=None) -> dict:
    customer = item.customer
    signing_customer = item.signing_customer
    department_payload = _crm_record_department_payload_for_item(item, item.owner_user_id)
    contract_type, contract_details = _normalize_contract_type_with_details(
        item.contract_type,
        item.contract_details,
    )
    department_names = [
        str(row.get("name") or "").strip()
        for row in department_payload["departments"]
        if str(row.get("name") or "").strip()
    ]
    payload = {
        "id": item.opportunity_id,
        "name": item.name,
        "customerId": item.customer_id or "",
        "customerName": item.customer_name,
        "customerProvince": customer.province if customer else "",
        "customerCity": customer.city if customer else "",
        "signingCustomerId": item.signing_customer_id or "",
        "signingCustomerName": item.signing_customer_name,
        "signingCustomerProvince": signing_customer.province if signing_customer else "",
        "signingCustomerCity": signing_customer.city if signing_customer else "",
        "dealerCustomerId": item.dealer_customer_id,
        "dealerCustomerName": item.dealer_customer_name,
        "dealerCustomerProvince": item.dealer_customer_province,
        "dealerCustomerCity": item.dealer_customer_city,
        "stage": _normalize_opportunity_stage(item.stage),
        "status": _normalize_opportunity_status(item.status),
        "owner": item.owner,
        "ownerUserId": item.owner_user_id,
        "solutionOwnerName": item.solution_owner_name,
        "solutionOwnerUserId": item.solution_owner_user_id,
        "departmentNames": department_names,
        "probability": item.probability,
        "leadSource": item.lead_source,
        "lecaiAnnouncementId": item.lecai_announcement_id,
        "expectedCloseDate": item.expected_close_date,
        "contractNo": item.contract_no,
        "orderTime": item.order_time,
        "contractSigningDate": item.contract_signing_date,
        "contractType": contract_type,
        "signingCompany": item.signing_company,
        "auxiliaryExpenses": _normalize_opportunity_auxiliary_expenses(item.auxiliary_expenses),
        "contractDetails": contract_details,
        "starred": _opportunity_starred(item, request),
        "ourAmount": float(item.our_amount or 0),
        "totalAmount": float(item.total_amount or 0),
        "projectTime": item.project_time,
        "expectedCompletionStartDate": item.expected_completion_start_date,
        "expectedCompletionEndDate": item.expected_completion_end_date,
        "deadlineMustFinish": bool(item.deadline_must_finish),
        "bidTime": item.bid_time,
        "bidDateHistory": getattr(item, "board_bid_date_history", []),
        "hasWinRecord": item.stage in ("挂网投标", "中标待签") and _contract_info_has_content(item.win_record),
        "winRecordText": _rich_text_history_label(item.win_record) if item.stage == "挂网投标" else "",
        "creatorName": getattr(item, "board_creator_name", ""),
        "boardOriginStage": getattr(item, "board_origin_stage", ""),
        "projectSituation": _normalize_opportunity_project_situation(item.project_situation),
        "bidControlLevel": _normalize_opportunity_bid_control_level(item.bid_control_level),
        "bidScoreLevel": _normalize_opportunity_bid_score_level(item.bid_score_level),
        "bidStrategy": item.bid_strategy,
        "orderType": _normalize_opportunity_order_type(item.order_type),
        "cableIncluded": _normalize_opportunity_cable_included(item.cable_included),
        "cableParticipatable": _normalize_opportunity_cable_participatable(item.cable_participatable),
        "cableNotParticipateReason": item.cable_not_participate_reason,
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
    }
    payload.update(_opportunity_business_user_payload(item))
    if request is not None:
        payload["canEdit"] = _can_edit_opportunity(request, item)
        payload["canEditOwner"] = _can_edit_opportunity_owner(request, item)
        payload["canEditSolutionOwner"] = _can_edit_opportunity_solution_owner(request, item)
        payload["canEditCustomerData"] = bool(customer is not None and _can_edit_customer(request, customer))
        payload["canContractReview"] = _can_review_opportunity_contract(request, item)
    return payload


def serialize_integrator_board(item: CrmOpportunityIntegrator) -> dict:
    return {
        "id": item.integrator_id,
        "opportunityId": item.opportunity_id,
        "name": item.name,
    }


def _procurement_datetime_text(value) -> str:
    if not value:
        return ""
    return timezone.localtime(value).strftime("%Y-%m-%d %H:%M:%S")


def _procurement_amount_value(value) -> float:
    if value in (None, ""):
        return 0
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0


def _procurement_content_preview(item: CrmProcurementAnnouncement, limit: int = 240) -> str:
    text = re.sub(r"<[^>]+>", "", item.content or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _procurement_short_text(value: str, limit: int = 160) -> str:
    text = re.sub(r"<[^>]+>", "", str(value or ""))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _procurement_db_field_value(item: CrmProcurementAnnouncement, field_name: str):
    value = getattr(item, field_name, "")
    if isinstance(value, Decimal):
        return _procurement_amount_value(value)
    if isinstance(value, datetime):
        return _procurement_datetime_text(value)
    if isinstance(value, dict):
        return value
    if value is None:
        return ""
    return value


def _procurement_list_field(value) -> list[str]:
    if not isinstance(value, list):
        return []
    result = []
    seen = set()
    for item in value:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result


def _procurement_ignore_reason_rows(value) -> list[dict]:
    if not isinstance(value, list):
        return []
    result = []
    for row in value:
        if not isinstance(row, dict):
            continue
        user_id = str(row.get("userId") or "").strip()
        name = str(row.get("name") or user_id).strip()
        reason = str(row.get("reason") or "").strip()
        ignored_at = str(row.get("ignoredAt") or "").strip()
        if not name and not reason:
            continue
        result.append({
            "userId": user_id,
            "name": name,
            "reason": reason,
            "ignoredAt": ignored_at,
        })
    return result


def _can_operate_procurement_announcement(request, item: CrmProcurementAnnouncement) -> bool:
    if request is None:
        return False
    context = _crm_request_context(request)
    if context["is_admin"]:
        return True
    accessible_user_ids = {
        str(user_id or "").strip()
        for user_id in context["accessible_user_ids"]
        if str(user_id or "").strip()
    }
    if not accessible_user_ids:
        return False
    pending_ids = set(_procurement_list_field(item.pending_user_ids))
    if pending_ids:
        return bool(pending_ids & accessible_user_ids)
    return bool(set(_procurement_list_field(item.related_user_ids)) & accessible_user_ids)


def _procurement_ignore_candidate_rows(request, item: CrmProcurementAnnouncement) -> list[dict]:
    if request is None:
        return []
    context = _crm_request_context(request)
    pending_ids = set(_procurement_list_field(item.pending_user_ids))
    if not pending_ids:
        return []
    if context["is_admin"]:
        allowed_user_ids = set(pending_ids)
    else:
        allowed_user_ids = {
            str(user_id or "").strip()
            for user_id in context["accessible_user_ids"]
            if str(user_id or "").strip()
        } & pending_ids
    if not allowed_user_ids:
        return []
    pending_names = _procurement_list_field(item.pending_user_names)
    pending_id_list = _procurement_list_field(item.pending_user_ids)
    related_names = _procurement_list_field(item.related_user_names)
    related_id_list = _procurement_list_field(item.related_user_ids)
    name_by_id = {
        str(row_id or "").strip(): str(name or "").strip()
        for row_id, name in zip(related_id_list, related_names)
        if str(row_id or "").strip()
    }
    name_by_id.update({
        str(row_id or "").strip(): str(name or "").strip()
        for row_id, name in zip(pending_id_list, pending_names)
        if str(row_id or "").strip()
    })
    rows = []
    seen = set()
    for user_id in pending_id_list:
        normalized_user_id = str(user_id or "").strip()
        if not normalized_user_id or normalized_user_id not in allowed_user_ids or normalized_user_id in seen:
            continue
        seen.add(normalized_user_id)
        rows.append({
            "userId": normalized_user_id,
            "name": name_by_id.get(normalized_user_id) or normalized_user_id,
        })
    return rows


def _can_ignore_procurement_announcement(request, item: CrmProcurementAnnouncement) -> bool:
    return bool(_procurement_ignore_candidate_rows(request, item))


def _procurement_visible_query_for_crm(request, queryset) -> Q:
    context = _crm_request_context(request)
    if context["is_admin"]:
        return Q()
    accessible_user_ids = {
        str(user_id or "").strip()
        for user_id in context["accessible_user_ids"]
        if str(user_id or "").strip()
    }
    if not accessible_user_ids:
        return Q(pk__in=[])
    return (
        _json_list_intersects_query(queryset, "related_user_ids", accessible_user_ids)
        | _json_list_intersects_query(queryset, "pending_user_ids", accessible_user_ids)
    )


def _filter_procurement_queryset_for_crm(request, queryset):
    context = _crm_request_context(request)
    if context["is_admin"]:
        return queryset.distinct()
    visible_query = _procurement_visible_query_for_crm(request, queryset)
    return queryset.filter(visible_query).distinct()


def serialize_procurement_announcement(
    item: CrmProcurementAnnouncement,
    *,
    include_content: bool = False,
    compact: bool = True,
    request=None,
) -> dict:
    released_time = _procurement_datetime_text(item.released_time)
    apply_expire_time = _procurement_datetime_text(item.apply_expire_time)
    tender_expire_time = _procurement_datetime_text(item.tender_expire_time)
    budget_amount = _procurement_amount_value(item.budget_amount)
    bid_amount = _procurement_amount_value(item.bid_amount)
    amount = bid_amount or budget_amount
    procurement_payload = {
        "announcementId": item.announcement_id,
        "subscriptionName": item.subscription_name,
        "title": _procurement_short_text(item.title, 180) if compact else item.title,
        "projectCode": item.project_code,
        "projectName": _procurement_short_text(item.project_name, 140) if compact else item.project_name,
        "purchaserOrgName": _procurement_short_text(item.purchaser_org_name, 120) if compact else item.purchaser_org_name,
        "bidSupplierOrgName": _procurement_short_text(item.bid_supplier_org_name, 120) if compact else item.bid_supplier_org_name,
        "purchaseWayName": item.purchase_way_name,
        "firstAnnTypeName": item.first_ann_type_name,
        "secondAnnTypeName": item.second_ann_type_name,
        "provinceName": item.province_name,
        "cityName": item.city_name,
        "announcementUrl": _first_url(item.announcement_url),
        "releasedTime": released_time,
        "applyExpireTime": apply_expire_time,
        "tenderExpireTime": tender_expire_time,
        "budgetAmount": budget_amount,
        "bidAmount": bid_amount,
        "contentPreview": _procurement_content_preview(item),
        "poolStage": item.pool_stage,
        "processStatus": item.process_status or CrmProcurementAnnouncement.PROCESS_PENDING,
        "relatedUserIds": _procurement_list_field(item.related_user_ids),
        "relatedUserNames": _procurement_list_field(item.related_user_names),
        "pendingUserIds": _procurement_list_field(item.pending_user_ids),
        "pendingUserNames": _procurement_list_field(item.pending_user_names),
        "ignoreReasons": _procurement_ignore_reason_rows(item.ignore_reasons),
        "canOperate": _can_operate_procurement_announcement(request, item) if request is not None else False,
        "canIgnore": _can_ignore_procurement_announcement(request, item) if request is not None else False,
        "ignoreCandidates": _procurement_ignore_candidate_rows(request, item) if request is not None else [],
    }
    procurement_payload["dbFields"] = {
        field.name: _procurement_db_field_value(item, field.name)
        for field in CrmProcurementAnnouncement._meta.fields
    }
    if not compact:
        procurement_payload.update({
            "content": item.content,
        })

    payload = {
        "id": f"proc_{item.announcement_id}",
        "sourceType": "lecaiProcurement",
        "readOnly": True,
        "canEdit": False,
        "canEditOwner": False,
        "starred": False,
        "name": _procurement_short_text(item.title or item.project_name or item.project_code or "未命名公告", 180) if compact else (item.title or item.project_name or item.project_code or "未命名公告"),
        "stage": item.pool_stage,
        "customerId": "",
        "customerName": _procurement_short_text(item.purchaser_org_name, 120) if compact else item.purchaser_org_name,
        "customerProvince": item.province_name,
        "customerCity": item.city_name,
        "owner": "",
        "dept": "",
        "ourAmount": amount,
        "totalAmount": amount,
        "probability": 0,
        "source": "乐采",
        "expectedCloseDate": released_time[:10],
        "lastFollowTime": released_time,
        "projectTime": released_time[:7],
        "stageDesc": item.second_ann_type_name,
        "overview": _procurement_content_preview(item),
        "purchaseNeed": "",
        "keyPerson": "",
        "bidTime": tender_expire_time[:10],
        "orderType": "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.imported_at.isoformat() if item.imported_at else "",
        "procurement": procurement_payload,
    }
    if include_content:
        payload["overview"] = item.content
        payload["procurement"]["content"] = item.content
    return payload


def serialize_crm_history(item: CrmHistoryLog) -> dict:
    summary = item.summary
    if item.module == CrmHistoryLog.MODULE_OPPORTUNITY:
        summary = _opportunity_stage_names_for_display(summary)
    return {
        "id": item.id,
        "module": item.module,
        "targetId": item.target_id,
        "targetName": item.target_name,
        "action": item.action,
        "summary": _history_summary_for_display(summary),
        "actorUserId": item.actor_user_id,
        "actorName": item.actor_name,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
    }


def _opportunity_scheme_penetration_entry_times(opportunity_ids) -> dict[str, str]:
    """Return the first audited CRM transition into 方案渗透 for each opportunity."""
    normalized_ids = {str(value or "").strip() for value in opportunity_ids if str(value or "").strip()}
    if not normalized_ids:
        return {}
    entry_times = {}
    rows = CrmHistoryLog.objects.filter(
        module=CrmHistoryLog.MODULE_OPPORTUNITY,
        target_id__in=normalized_ids,
        summary__contains="【商机阶段】",
    ).order_by("created_at", "id").values_list("target_id", "created_at", "summary")
    for target_id, created_at, summary in rows:
        for line in str(summary or "").splitlines():
            match = re.match(r"^\s*【商机阶段】\s*(.*?)\s*>\s*(.*?)\s*$", line)
            if not match:
                continue
            previous_stage = _normalize_opportunity_stage(match.group(1).strip(), default="")
            next_stage = _normalize_opportunity_stage(match.group(2).strip(), default="")
            if next_stage == "方案渗透" and previous_stage != "方案渗透":
                entry_times.setdefault(target_id, created_at.isoformat() if created_at else "")
                break
    return entry_times


def _opportunity_bid_date_histories(opportunity_ids) -> dict[str, list]:
    if not opportunity_ids:
        return {}
    histories = {}
    delays = Counter()
    entries = CrmHistoryLog.objects.filter(
        module=CrmHistoryLog.MODULE_OPPORTUNITY,
        target_id__in=opportunity_ids,
        summary__contains="【投标时间】",
    ).order_by("created_at", "id").values_list("target_id", "id", "summary", "actor_name", "created_at")
    for target_id, entry_id, summary, actor_name, created_at in entries:
        for line in summary.splitlines():
            match = re.fullmatch(r"【投标时间】(\d{4}-\d{2}-\d{2}) > (\d{4}-\d{2}-\d{2})", line.strip())
            if not match:
                continue
            try:
                previous, current = map(date.fromisoformat, match.groups())
            except ValueError:
                continue
            if previous != current:
                if current > previous:
                    delays[target_id] += 1
                histories.setdefault(target_id, []).append({
                    "id": entry_id, "oldDate": previous.isoformat(), "newDate": current.isoformat(),
                    "actorName": actor_name, "createdAt": timezone.localtime(created_at).isoformat(),
                    "delayNumber": delays[target_id] if current > previous else 0,
                })
            break
    return histories


@csrf_exempt
@require_http_methods(["GET", "POST"])
@transaction.atomic
def procurement_announcement_item(request, announcement_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    normalized_id = str(announcement_id or "").strip()
    if normalized_id.startswith("proc_"):
        normalized_id = normalized_id[5:]
    item_queryset = CrmProcurementAnnouncement.objects.filter(announcement_id=normalized_id)
    if request.method == "POST":
        item_queryset = item_queryset.select_for_update()
    item = item_queryset.first()
    if item is None:
        return JsonResponse({"error": "采购公告不存在"}, status=404)
    if not _can_operate_procurement_announcement(request, item):
        return JsonResponse({"error": "采购公告不存在或无权查看"}, status=404)
    if request.method == "POST":
        if not _can_operate_procurement_announcement(request, item):
            return _crm_record_forbidden()
        data = _body(request)
        process_status = _str(data, "processStatus") or _str(data, "process_status")
        valid_statuses = {
            CrmProcurementAnnouncement.PROCESS_PENDING,
            CrmProcurementAnnouncement.PROCESS_CONVERTED,
            CrmProcurementAnnouncement.PROCESS_INVALID,
        }
        if process_status not in valid_statuses:
            return JsonResponse({"error": "处理状态不合法"}, status=400)
        if process_status == CrmProcurementAnnouncement.PROCESS_INVALID:
            reason = _str(data, "ignoreReason") or _str(data, "reason")
            raw_ignored_user_ids = (
                data.get("ignoredUserIds")
                if "ignoredUserIds" in data
                else data.get("ignoreUserIds")
                if "ignoreUserIds" in data
                else data.get("targetUserIds")
                if "targetUserIds" in data
                else None
            )
            ignored_user_ids = []
            if isinstance(raw_ignored_user_ids, (list, tuple, set)):
                for raw_user_id in raw_ignored_user_ids:
                    normalized_user_id = str(raw_user_id or "").strip()
                    if normalized_user_id and normalized_user_id not in ignored_user_ids:
                        ignored_user_ids.append(normalized_user_id)
            elif raw_ignored_user_ids is not None:
                for raw_user_id in re.split(r"[,，]", str(raw_ignored_user_ids or "")):
                    normalized_user_id = str(raw_user_id or "").strip()
                    if normalized_user_id and normalized_user_id not in ignored_user_ids:
                        ignored_user_ids.append(normalized_user_id)
            if not ignored_user_ids:
                legacy_ignored_user_id = (
                    _str(data, "ignoredUserId")
                    or _str(data, "ignoreUserId")
                    or _str(data, "targetUserId")
                ).strip()
                if legacy_ignored_user_id:
                    ignored_user_ids.append(legacy_ignored_user_id)
            if not reason:
                return JsonResponse({"error": "请填写忽略原因"}, status=400)
            if not ignored_user_ids:
                return JsonResponse({"error": "请选择要移除的待处理人员"}, status=400)
            related_ids = _procurement_list_field(item.related_user_ids)
            related_names = _procurement_list_field(item.related_user_names)
            pending_ids = _procurement_list_field(item.pending_user_ids)
            pending_names = _procurement_list_field(item.pending_user_names)
            pending_id_set = set(pending_ids)
            if any(ignored_user_id not in pending_id_set for ignored_user_id in ignored_user_ids):
                return JsonResponse({"error": "只能移除当前待处理人员"}, status=400)
            allowed_ignore_user_ids = {
                str(row.get("userId") or "").strip()
                for row in _procurement_ignore_candidate_rows(request, item)
                if str(row.get("userId") or "").strip()
            }
            if any(ignored_user_id not in allowed_ignore_user_ids for ignored_user_id in ignored_user_ids):
                return _crm_record_forbidden()
            name_by_id = {
                str(row_id or "").strip(): str(name or "").strip()
                for row_id, name in zip(related_ids, related_names)
                if str(row_id or "").strip()
            }
            name_by_id.update({
                str(row_id or "").strip(): str(name or "").strip()
                for row_id, name in zip(pending_ids, pending_names)
                if str(row_id or "").strip()
            })
            ignored_user_id_set = set(ignored_user_ids)
            next_pending = [
                {"id": row_id, "name": pending_names[index] if index < len(pending_names) else name_by_id.get(row_id, row_id)}
                for index, row_id in enumerate(pending_ids)
                if str(row_id or "").strip() and str(row_id or "").strip() not in ignored_user_id_set
            ]
            ignored_rows = _procurement_ignore_reason_rows(item.ignore_reasons)
            ignored_rows = [
                row for row in ignored_rows
                if str(row.get("userId") or "").strip() not in ignored_user_id_set
            ]
            ignored_at = timezone.now().isoformat()
            ignored_rows.extend({
                "userId": ignored_user_id,
                "name": name_by_id.get(ignored_user_id) or ignored_user_id,
                "reason": reason,
                "ignoredAt": ignored_at,
            } for ignored_user_id in ignored_user_ids)
            item.pending_user_ids = [row["id"] for row in next_pending]
            item.pending_user_names = [row["name"] for row in next_pending]
            item.ignore_reasons = ignored_rows
            if not item.pending_user_ids:
                item.process_status = CrmProcurementAnnouncement.PROCESS_INVALID
            else:
                item.process_status = CrmProcurementAnnouncement.PROCESS_PENDING
            item.save(update_fields=["pending_user_ids", "pending_user_names", "ignore_reasons", "process_status"])
            for ignored_user_id in ignored_user_ids:
                recipient, _created = CrmProcurementAnnouncementRecipient.objects.get_or_create(
                    announcement=item,
                    user_id=ignored_user_id,
                    defaults={
                        "user_name": name_by_id.get(ignored_user_id) or ignored_user_id,
                        "rule_mode": CrmProcurementAnnouncementRecipient.RULE_LEGACY,
                    },
                )
                recipient.user_name = recipient.user_name or name_by_id.get(ignored_user_id) or ignored_user_id
                recipient.status = CrmProcurementAnnouncementRecipient.STATUS_IGNORED
                recipient.ignore_reason = reason
                recipient.ignored_at = timezone.now()
                recipient.converted_opportunity_id = ""
                recipient.save(update_fields=[
                    "user_name",
                    "status",
                    "ignore_reason",
                    "ignored_at",
                    "converted_opportunity_id",
                    "updated_at",
                ])
        else:
            if process_status == CrmProcurementAnnouncement.PROCESS_CONVERTED:
                has_active_opportunity = CrmOpportunity.objects.filter(
                    deleted_at__isnull=True,
                    lead_source="乐采",
                    lecai_announcement_id=item.announcement_id,
                ).exists()
                if not has_active_opportunity:
                    return JsonResponse({"error": "没有对应的有效商机，不能标记为已转化"}, status=400)
            item.process_status = process_status
            if process_status == CrmProcurementAnnouncement.PROCESS_PENDING and not _procurement_list_field(item.pending_user_ids):
                item.pending_user_ids = _procurement_list_field(item.related_user_ids)
                item.pending_user_names = _procurement_list_field(item.related_user_names)
                item.save(update_fields=["process_status", "pending_user_ids", "pending_user_names"])
                CrmProcurementAnnouncementRecipient.objects.filter(
                    announcement=item,
                    user_id__in=item.pending_user_ids,
                ).update(
                    status=CrmProcurementAnnouncementRecipient.STATUS_PENDING,
                    ignore_reason="",
                    ignored_at=None,
                    converted_opportunity_id="",
                )
            else:
                item.save(update_fields=["process_status"])
    return JsonResponse({"item": serialize_procurement_announcement(item, include_content=True, compact=False, request=request)})


def _procurement_pool_queryset(pool_stage: str):
    return CrmProcurementAnnouncement.objects.filter(pool_stage=pool_stage).order_by("-released_time", "announcement_id")


def _procurement_search_query(search: str) -> Q:
    normalized = str(search or "").strip()
    if not normalized:
        return Q()
    query = Q()
    for field_name in [
        "announcement_id",
        "title",
        "project_code",
        "project_name",
        "purchaser_org_name",
        "bid_supplier_org_name",
        "first_ann_type_name",
        "second_ann_type_name",
        "province_name",
        "city_name",
        "subscription_name",
        "purchase_way_name",
        "content",
    ]:
        query |= Q(**{f"{field_name}__icontains": normalized})
    return query


def _active_lecai_opportunity_announcement_ids(request, announcement_ids: set[str] | None = None) -> set[str]:
    qs = (
        CrmOpportunity.objects
        .filter(deleted_at__isnull=True, lead_source="乐采")
        .exclude(lecai_announcement_id="")
    )
    if announcement_ids is not None:
        if not announcement_ids:
            return set()
        qs = qs.filter(lecai_announcement_id__in=announcement_ids)
    if request is not None:
        qs = _filter_opportunity_queryset_for_crm(request, qs)
    return {
        str(value or "").strip()
        for value in qs.values_list("lecai_announcement_id", flat=True).distinct()
        if str(value or "").strip()
    }


def _procurement_pool_page(
    pool_stage: str,
    *,
    request=None,
    offset: int = 0,
    limit: int = CRM_PROCUREMENT_POOL_INITIAL_LIMIT,
    search: str = "",
    title_search: str = "",
    process_status: str = "",
    first_ann_type: str = "",
    second_ann_type: str = "",
    province: str = "",
    related_user_id: str = "",
    pending_user_id: str = "",
    released_date: str = "",
    released_year: str = "",
    released_month: str = "",
    released_day: str = "",
    count_only: bool = False,
    my_pending: bool = False,
) -> dict:
    normalized_stage = _normalize_opportunity_stage(pool_stage, default="")
    normalized_title_search = str(title_search or "").strip()
    normalized_process_status = str(process_status or "").strip()
    normalized_first_ann_type = str(first_ann_type or "").strip()
    normalized_second_ann_type = str(second_ann_type or "").strip()
    normalized_province = str(province or "").strip()
    normalized_related_user_id = str(related_user_id or "").strip()
    normalized_pending_user_id = str(pending_user_id or "").strip()
    normalized_released_date = str(released_date or "").strip()
    normalized_released_year = str(released_year or "").strip()
    normalized_released_month = str(released_month or "").strip()
    normalized_released_day = str(released_day or "").strip()
    if my_pending:
        normalized_process_status = CrmProcurementAnnouncement.PROCESS_PENDING
        context = _crm_request_context(request) if request is not None else {}
        normalized_pending_user_id = str(context.get("user_id") or "").strip()
    valid_first_ann_types = {"采购预告", "采购公告", "采购结果"}
    valid_process_statuses = {
        CrmProcurementAnnouncement.PROCESS_PENDING,
        CrmProcurementAnnouncement.PROCESS_CONVERTED,
        CrmProcurementAnnouncement.PROCESS_INVALID,
    }
    safe_offset = max(0, int(offset or 0))
    safe_limit = max(1, min(300, int(limit or CRM_PROCUREMENT_POOL_PAGE_LIMIT)))
    qs = CrmProcurementAnnouncement.objects.all()
    if normalized_stage in OPPORTUNITY_SYSTEM_STAGES:
        qs = qs.filter(pool_stage=normalized_stage)
    else:
        qs = qs.filter(pool_stage__in=OPPORTUNITY_SYSTEM_STAGES)
    if request is not None:
        qs = _filter_procurement_queryset_for_crm(request, qs)
    search_query = _procurement_search_query(search)
    if search_query:
        qs = qs.filter(search_query)
    if normalized_title_search:
        qs = qs.filter(title__icontains=normalized_title_search)

    # These filters define the user's actual working scope. Apply them before
    # building counts/options so "我的待处理" does not scan the whole visible pool.
    if normalized_province:
        qs = qs.filter(province_name=normalized_province)
    if normalized_related_user_id:
        qs = qs.filter(_json_list_intersects_query(qs, "related_user_ids", {normalized_related_user_id}))
    if my_pending and not normalized_pending_user_id:
        qs = qs.none()
    elif normalized_pending_user_id:
        qs = qs.filter(_json_list_intersects_query(qs, "pending_user_ids", {normalized_pending_user_id}))
    if normalized_released_date:
        try:
            qs = qs.filter(released_time__date=datetime.strptime(normalized_released_date, "%Y-%m-%d").date())
        except ValueError:
            pass
    else:
        released_year_value = _int_or_none(normalized_released_year)
        released_month_value = _int_or_none(normalized_released_month)
        released_day_value = _int_or_none(normalized_released_day)
        if released_year_value and 1900 <= released_year_value <= 2200:
            qs = qs.filter(released_time__year=released_year_value)
        if released_month_value and 1 <= released_month_value <= 12:
            qs = qs.filter(released_time__month=released_month_value)
        if released_day_value and 1 <= released_day_value <= 31:
            qs = qs.filter(released_time__day=released_day_value)

    filtered_scope_qs = qs

    if count_only:
        count_qs = filtered_scope_qs
        if normalized_first_ann_type in valid_first_ann_types:
            count_qs = count_qs.filter(first_ann_type_name=normalized_first_ann_type)
        if normalized_second_ann_type:
            count_qs = count_qs.filter(second_ann_type_name=normalized_second_ann_type)
        if normalized_process_status in valid_process_statuses:
            count_qs = count_qs.filter(process_status=normalized_process_status)
            if normalized_process_status == CrmProcurementAnnouncement.PROCESS_CONVERTED:
                converted_ids = set(count_qs.values_list("announcement_id", flat=True))
                active_ids = _active_lecai_opportunity_announcement_ids(request, converted_ids)
                count_qs = count_qs.filter(announcement_id__in=active_ids) if active_ids else count_qs.none()
        return {
            "items": [],
            "total": count_qs.count(),
            "offset": safe_offset,
            "limit": safe_limit,
            "statusCounts": {},
            "typeStatusCounts": {},
            "filterOptions": {},
        }

    filter_options_qs = filtered_scope_qs
    if normalized_process_status in valid_process_statuses:
        filter_options_qs = filter_options_qs.filter(process_status=normalized_process_status)
    second_filter_options_qs = filter_options_qs
    if normalized_first_ann_type in valid_first_ann_types:
        second_filter_options_qs = second_filter_options_qs.filter(first_ann_type_name=normalized_first_ann_type)
    filter_options = {
        "firstAnnTypes": [
            value for value in filter_options_qs.exclude(first_ann_type_name="").values_list("first_ann_type_name", flat=True).distinct().order_by("first_ann_type_name")
        ],
        "secondAnnTypes": [
            value for value in second_filter_options_qs.exclude(second_ann_type_name="").values_list("second_ann_type_name", flat=True).distinct().order_by("second_ann_type_name")
        ],
        "provinces": [row["name"] for row in get_region_snapshot().items if row["level"] == "province"],
        "relatedUsers": [],
        "pendingUsers": [],
        "releasedYears": [
            str(value.year) for value in filter_options_qs.exclude(released_time__isnull=True).dates("released_time", "year", order="DESC")
        ],
    }
    related_user_options = []
    related_seen = set()
    for related_ids, related_names in filter_options_qs.exclude(related_user_ids=[]).values_list("related_user_ids", "related_user_names"):
        ids = _procurement_list_field(related_ids)
        names = _procurement_list_field(related_names)
        for index, user_id in enumerate(ids):
            if not user_id or user_id in related_seen:
                continue
            related_seen.add(user_id)
            related_user_options.append({
                "userId": user_id,
                "name": names[index] if index < len(names) else user_id,
            })
    related_user_options.sort(key=lambda row: (str(row.get("name") or ""), str(row.get("userId") or "")))
    filter_options["relatedUsers"] = related_user_options
    pending_user_options = []
    pending_seen = set()
    for pending_ids, pending_names in filter_options_qs.exclude(pending_user_ids=[]).values_list("pending_user_ids", "pending_user_names"):
        ids = _procurement_list_field(pending_ids)
        names = _procurement_list_field(pending_names)
        for index, user_id in enumerate(ids):
            if not user_id or user_id in pending_seen:
                continue
            pending_seen.add(user_id)
            pending_user_options.append({
                "userId": user_id,
                "name": names[index] if index < len(names) else user_id,
            })
    pending_user_options.sort(key=lambda row: (str(row.get("name") or ""), str(row.get("userId") or "")))
    filter_options["pendingUsers"] = pending_user_options
    search_metadata = employee_search_metadata(related_seen | pending_seen)
    for option in related_user_options + pending_user_options:
        option.update(search_metadata.get(option["userId"], {}))
    status_counts = {
        CrmProcurementAnnouncement.PROCESS_PENDING: 0,
        CrmProcurementAnnouncement.PROCESS_CONVERTED: 0,
        CrmProcurementAnnouncement.PROCESS_INVALID: 0,
    }
    type_status_counts = {
        ann_type: {
            CrmProcurementAnnouncement.PROCESS_PENDING: 0,
            CrmProcurementAnnouncement.PROCESS_CONVERTED: 0,
            CrmProcurementAnnouncement.PROCESS_INVALID: 0,
        }
        for ann_type in valid_first_ann_types
    }
    converted_announcement_ids = set(
        qs.filter(process_status=CrmProcurementAnnouncement.PROCESS_CONVERTED)
        .values_list("announcement_id", flat=True)
    )
    active_converted_announcement_ids = _active_lecai_opportunity_announcement_ids(request, converted_announcement_ids)
    count_qs = qs.exclude(process_status=CrmProcurementAnnouncement.PROCESS_CONVERTED)
    if active_converted_announcement_ids:
        count_qs = count_qs | qs.filter(
            process_status=CrmProcurementAnnouncement.PROCESS_CONVERTED,
            announcement_id__in=active_converted_announcement_ids,
        )
    for row in count_qs.values("process_status").annotate(total=Count("announcement_id")):
        status = str(row.get("process_status") or CrmProcurementAnnouncement.PROCESS_PENDING).strip() or CrmProcurementAnnouncement.PROCESS_PENDING
        if status in status_counts:
            status_counts[status] = int(row.get("total") or 0)
    for row in count_qs.values("first_ann_type_name", "process_status").annotate(total=Count("announcement_id")):
        ann_type = str(row.get("first_ann_type_name") or "").strip()
        status = str(row.get("process_status") or CrmProcurementAnnouncement.PROCESS_PENDING).strip() or CrmProcurementAnnouncement.PROCESS_PENDING
        if ann_type in type_status_counts and status in type_status_counts[ann_type]:
            type_status_counts[ann_type][status] = int(row.get("total") or 0)
    qs = filtered_scope_qs
    if normalized_first_ann_type in valid_first_ann_types:
        qs = qs.filter(first_ann_type_name=normalized_first_ann_type)
    if normalized_second_ann_type:
        qs = qs.filter(second_ann_type_name=normalized_second_ann_type)
    if normalized_process_status in valid_process_statuses:
        qs = qs.filter(process_status=normalized_process_status)
        if normalized_process_status == CrmProcurementAnnouncement.PROCESS_CONVERTED:
            qs = qs.filter(announcement_id__in=active_converted_announcement_ids) if active_converted_announcement_ids else qs.none()
    qs = qs.order_by("-released_time", "announcement_id")
    total = qs.count()
    rows = list(qs[safe_offset:safe_offset + safe_limit])
    return {
        "items": [serialize_procurement_announcement(item, compact=True, request=request) for item in rows],
        "total": total,
        "offset": safe_offset,
        "limit": safe_limit,
        "statusCounts": status_counts,
        "typeStatusCounts": type_status_counts,
        "filterOptions": filter_options,
    }


@require_GET
def procurement_announcements_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    stage = _str(request.GET, "stage") or _str(request.GET, "poolStage")
    offset = _int_or_none(request.GET.get("offset")) or 0
    limit = _int_or_none(request.GET.get("limit")) or CRM_PROCUREMENT_POOL_PAGE_LIMIT
    search = _str(request.GET, "search") or _str(request.GET, "q")
    title_search = _str(request.GET, "titleSearch")
    process_status = _str(request.GET, "processStatus")
    first_ann_type = _str(request.GET, "firstAnnType")
    second_ann_type = _str(request.GET, "secondAnnType")
    province = _str(request.GET, "province")
    related_user_id = _str(request.GET, "relatedUserId")
    pending_user_id = _str(request.GET, "pendingUserId")
    released_date = _str(request.GET, "releasedDate")
    released_year = _str(request.GET, "releasedYear")
    released_month = _str(request.GET, "releasedMonth")
    released_day = _str(request.GET, "releasedDay")
    count_only = request.GET.get("countOnly") in {"1", "true", "yes"}
    my_pending = _truthy_query_param(request.GET.get("myPending"))
    return JsonResponse(_procurement_pool_page(
        stage,
        request=request,
        offset=offset,
        limit=limit,
        search=search,
        title_search=title_search,
        process_status=process_status,
        first_ann_type=first_ann_type,
        second_ann_type=second_ann_type,
        province=province,
        related_user_id=related_user_id,
        pending_user_id=pending_user_id,
        released_date=released_date,
        released_year=released_year,
        released_month=released_month,
        released_day=released_day,
        count_only=count_only,
        my_pending=my_pending,
    ))


def _procurement_rule_settings_payload(item: CrmProcurementRuleSetting, request) -> dict:
    keywords = {
        key: "、".join(procurement_keyword_list((item.keywords or {}).get(key)))
        for key in PROCUREMENT_RULE_KEYS
    }
    enabled = {
        key: bool((item.enabled or {}).get(key, PROCUREMENT_DEFAULT_ENABLED[key]))
        for key in PROCUREMENT_RULE_KEYS
    }
    api_key_masked = f"****{item.api_key_tail}" if item.api_key_tail else ""
    return {
        "keywords": keywords,
        "enabled": enabled,
        "apiKeyConfigured": bool(item.api_key_ciphertext),
        "apiKeyMasked": api_key_masked,
        "canEdit": bool(_crm_request_context(request)["is_admin"]),
        "revision": str(int(item.revision or 1)),
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "lastSync": {
            "status": item.sync_status or "never",
            "lastStartedAt": item.last_sync_started_at.isoformat() if item.last_sync_started_at else "",
            "lastFinishedAt": item.last_sync_finished_at.isoformat() if item.last_sync_finished_at else "",
            "lastSuccessAt": item.last_sync_success_at.isoformat() if item.last_sync_success_at else "",
            "lastError": item.last_sync_error,
            "stats": item.last_sync_stats if isinstance(item.last_sync_stats, dict) else {},
        },
    }


def _normalize_procurement_rule_settings(data: dict) -> tuple[dict, dict]:
    raw_keywords = data.get("keywords")
    raw_enabled = data.get("enabled")
    if not isinstance(raw_keywords, dict) or not isinstance(raw_enabled, dict):
        raise ValueError("关键词或启用状态格式错误")
    keywords = {}
    enabled = {}
    for key in PROCUREMENT_RULE_KEYS:
        normalized_values = procurement_keyword_list(raw_keywords.get(key))
        if len(normalized_values) > 500:
            raise ValueError("单个栏目最多填写 500 个关键词")
        normalized_text = "、".join(normalized_values)
        if len(normalized_text) > 20000:
            raise ValueError("单个栏目关键词内容过长")
        keywords[key] = normalized_text
        value = raw_enabled.get(key, PROCUREMENT_DEFAULT_ENABLED[key])
        if not isinstance(value, bool):
            raise ValueError("关键词启用状态格式错误")
        enabled[key] = value
    return keywords, enabled


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def procurement_settings(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if _context_is_solution_only(_crm_request_context(request)):
        return _crm_record_forbidden()
    item = get_or_create_procurement_settings()
    if request.method == "GET":
        return JsonResponse(_procurement_rule_settings_payload(item, request))

    denied = _ensure_crm_admin(request)
    if denied is not None:
        return denied
    data = _body(request)
    expected_revision = str(data.get("revision") or "").strip()
    if not expected_revision:
        return JsonResponse({"error": "缺少情报设置版本，请刷新后重新编辑"}, status=400)
    try:
        keywords, enabled = _normalize_procurement_rule_settings(data)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    new_api_key = str(data.get("apiKey") or "").strip()
    if len(new_api_key) > 512:
        return JsonResponse({"error": "接口密钥过长"}, status=400)

    with transaction.atomic():
        item = CrmProcurementRuleSetting.objects.select_for_update().get(pk=item.pk)
        current_revision = str(int(item.revision or 1))
        if expected_revision != current_revision:
            return JsonResponse({
                "error": "情报设置已被其他人修改，请刷新后重新编辑",
                "code": "REVISION_CONFLICT",
                "revision": current_revision,
            }, status=409)
        item.keywords = keywords
        item.enabled = enabled
        if new_api_key:
            try:
                item.api_key_ciphertext = encrypt_api_key(new_api_key)
            except ProcurementCredentialError as exc:
                return JsonResponse({"error": str(exc)}, status=503)
            item.api_key_tail = new_api_key[-4:]
        actor_user_id = _actor(request)
        item.updated_by = Employee.objects.filter(user_id=actor_user_id).first() if actor_user_id else None
        item.revision = max(1, int(item.revision or 1)) + 1
        item.save()
    return JsonResponse(_procurement_rule_settings_payload(item, request))


def _procurement_rule_profile_by_user_id(user_id: str) -> dict | None:
    normalized_user_id = str(user_id or "").strip()
    if not normalized_user_id:
        return None
    return next(
        (
            profile
            for profile in _crm_enabled_employee_profiles()
            if str(profile.get("userId") or "").strip() == normalized_user_id
        ),
        None,
    )


def _procurement_rule_target(request, requested_user_id: str = "") -> tuple[Employee | None, JsonResponse | None]:
    context = _crm_request_context(request)
    current_user_id = str(context.get("user_id") or "").strip()
    target_user_id = str(requested_user_id or current_user_id).strip()
    if not target_user_id:
        return None, JsonResponse({"error": "当前账号缺少有效人员编号"}, status=400)
    if target_user_id != current_user_id and not context["is_admin"]:
        return None, _crm_record_forbidden()
    if target_user_id not in _crm_enabled_salesperson_user_ids():
        return None, JsonResponse({"error": "该人员不在当前招采情报接收范围内"}, status=404)
    employee = Employee.objects.filter(
        user_id=target_user_id,
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).first()
    if employee is None:
        return None, JsonResponse({"error": "人员不存在或已离职"}, status=404)
    return employee, None


def _procurement_user_rule_payload(
    user: Employee,
    rule: CrmProcurementUserRule | None,
    template: CrmProcurementRuleSetting,
    request,
) -> dict:
    from .sales_territories import assigned_provinces
    provinces = assigned_provinces(user.user_id)
    use_custom = rule is not None and rule.mode == CrmProcurementUserRule.MODE_CUSTOM
    source_keywords = rule.keywords if use_custom else template.keywords
    source_enabled = rule.enabled if use_custom else template.enabled
    profile = _procurement_rule_profile_by_user_id(user.user_id) or {
        "userId": user.user_id,
        "name": user.name or user.user_id,
        "departments": [],
    }
    context = _crm_request_context(request)
    current_user_id = str(context.get("user_id") or "").strip()
    return {
        "user": profile,
        "mode": "custom" if use_custom else "template",
        "keywords": {
            key: "、".join(procurement_keyword_list((source_keywords or {}).get(key)))
            for key in PROCUREMENT_RULE_KEYS
        },
        "enabled": {
            key: bool((source_enabled or {}).get(key, PROCUREMENT_DEFAULT_ENABLED[key]))
            for key in PROCUREMENT_RULE_KEYS
        },
        "preferredProvinces": [row['name'] for row in provinces],
        "preferredProvinceCodes": [row['code'] for row in provinces],
        "preferredProvinceSource": "sales-territories",
        "revision": str(int(rule.revision or 1)) if rule is not None else "0",
        "updatedAt": rule.updated_at.isoformat() if rule is not None and rule.updated_at else "",
        "templateRevision": str(int(template.revision or 1)),
        "templateUpdatedAt": template.updated_at.isoformat() if template.updated_at else "",
        "templateKeywords": {
            key: "、".join(procurement_keyword_list((template.keywords or {}).get(key)))
            for key in PROCUREMENT_RULE_KEYS
        },
        "templateEnabled": {
            key: bool((template.enabled or {}).get(key, PROCUREMENT_DEFAULT_ENABLED[key]))
            for key in PROCUREMENT_RULE_KEYS
        },
        "canEdit": bool(context["is_admin"] or current_user_id == str(user.user_id)),
        "canManageUsers": bool(context["is_admin"]),
    }


@require_GET
def procurement_rule_users(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_crm_admin(request)
    if denied is not None:
        return denied
    profiles = _crm_enabled_employee_profiles()
    rules = CrmProcurementUserRule.objects.in_bulk(
        [str(profile.get("userId") or "").strip() for profile in profiles]
    )
    return JsonResponse({
        "items": [
            {
                **profile,
                "mode": (
                    str(rules[str(profile.get("userId") or "").strip()].mode or "template")
                    if str(profile.get("userId") or "").strip() in rules
                    else "template"
                ),
                "ruleRevision": str(int(rules[str(profile.get("userId") or "").strip()].revision or 1))
                if str(profile.get("userId") or "").strip() in rules
                else "0",
                "ruleUpdatedAt": rules[str(profile.get("userId") or "").strip()].updated_at.isoformat()
                if str(profile.get("userId") or "").strip() in rules
                and rules[str(profile.get("userId") or "").strip()].updated_at
                else "",
            }
            for profile in profiles
        ],
    })


def _next_procurement_user_rule_revision(user_id: str) -> int:
    normalized_user_id = str(user_id or "").strip()
    evaluation_revision = (
        CrmProcurementAnnouncementRuleEvaluation.objects
        .filter(user_id=normalized_user_id)
        .aggregate(max_revision=Max("rule_revision"))
        .get("max_revision")
        or 0
    )
    recipient_revision = (
        CrmProcurementAnnouncementRecipient.objects
        .filter(user_id=normalized_user_id)
        .aggregate(max_revision=Max("rule_revision"))
        .get("max_revision")
        or 0
    )
    return max(int(evaluation_revision), int(recipient_revision)) + 1


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def procurement_user_rule(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if _context_is_solution_only(_crm_request_context(request)):
        return _crm_record_forbidden()
    data = _body(request) if request.method == "PUT" else {}
    requested_user_id = (
        _str(data, "userId")
        if request.method == "PUT"
        else _str(request.GET, "userId")
    )
    target, target_error = _procurement_rule_target(request, requested_user_id)
    if target_error is not None:
        return target_error
    template = get_or_create_procurement_settings()
    rule = CrmProcurementUserRule.objects.filter(user=target).first()
    if request.method == "GET":
        return JsonResponse(_procurement_user_rule_payload(target, rule, template, request))

    mode = _str(data, "mode").lower()
    if mode not in {"template", "custom"}:
        return JsonResponse({"error": "个人规则模式不正确"}, status=400)
    expected_revision = str(data.get("revision") if data.get("revision") is not None else "").strip()
    if not expected_revision:
        return JsonResponse({"error": "缺少个人规则版本，请刷新后重新编辑"}, status=400)
    keywords = enabled = None
    if mode == "custom":
        try:
            keywords, enabled = _normalize_procurement_rule_settings(data)
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)

    with transaction.atomic():
        target = Employee.objects.select_for_update().get(user_id=target.user_id)
        rule = CrmProcurementUserRule.objects.select_for_update().filter(user=target).first()
        current_revision = str(int(rule.revision or 1)) if rule is not None else "0"
        if expected_revision != current_revision:
            return JsonResponse({
                "error": "个人规则已被其他人修改，请刷新后重新编辑",
                "code": "REVISION_CONFLICT",
                "revision": current_revision,
            }, status=409)
        actor_user_id = _actor(request)
        updated_by = Employee.objects.filter(user_id=actor_user_id).first() if actor_user_id else None
        # Ignore any client-supplied provinces, including older clients. These
        # columns are a snapshot only; matching always reads current territories.
        from .sales_territories import assigned_provinces
        preferred_provinces = [row['name'] for row in assigned_provinces(target.user_id)]
        if mode == "template":
            if rule is not None:
                rule.mode = "template"
                rule.keywords = {}
                rule.enabled = {}
                rule.preferred_provinces = []
                rule.revision = max(
                    int(rule.revision or 1) + 1,
                    _next_procurement_user_rule_revision(target.user_id),
                )
                rule.updated_by = updated_by
                rule.save()
        else:
            if rule is None:
                rule = CrmProcurementUserRule.objects.create(
                    user=target,
                    mode=CrmProcurementUserRule.MODE_CUSTOM,
                    keywords=keywords,
                    enabled=enabled,
                    preferred_provinces=preferred_provinces,
                    revision=_next_procurement_user_rule_revision(target.user_id),
                    updated_by=updated_by,
                )
            else:
                rule.mode = CrmProcurementUserRule.MODE_CUSTOM
                rule.keywords = keywords
                rule.enabled = enabled
                rule.preferred_provinces = preferred_provinces
                rule.revision = max(
                    int(rule.revision or 1) + 1,
                    _next_procurement_user_rule_revision(target.user_id),
                )
                rule.updated_by = updated_by
                rule.save()
    return JsonResponse(_procurement_user_rule_payload(target, rule, template, request))


def _strict_procurement_replay_date(data: dict, key: str, label: str):
    value = str(data.get(key) or "").strip()
    if not value:
        raise ProcurementReplayError(f"请选择{label}")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ProcurementReplayError(f"{label}格式不正确，请使用 YYYY-MM-DD") from exc
    if parsed.isoformat() != value:
        raise ProcurementReplayError(f"{label}格式不正确，请使用 YYYY-MM-DD")
    return parsed


@csrf_exempt
@require_http_methods(["POST"])
def procurement_rule_replay(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if _context_is_solution_only(_crm_request_context(request)):
        return _crm_record_forbidden()
    data = _body(request)
    target, target_error = _procurement_rule_target(request, _str(data, "userId"))
    if target_error is not None:
        return target_error
    try:
        start_date = _strict_procurement_replay_date(data, "startDate", "开始日期")
        end_date = _strict_procurement_replay_date(data, "endDate", "结束日期")
        payload = replay_archived_announcements_for_user(target, start_date, end_date)
    except ProcurementReplayError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    return JsonResponse(payload)


@require_GET
def procurement_processing_report(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    context = _crm_request_context(request)
    employees = _crm_enabled_employee_profiles() if context["is_admin"] else _crm_visible_employee_profiles(request)
    crm_user_ids = {
        str(employee.get("userId") or "").strip()
        for employee in employees
        if str(employee.get("userId") or "").strip()
    }
    stats_by_user_id = {
        user_id: {"assignedCount": 0, "processedCount": 0, "pendingCount": 0}
        for user_id in crm_user_ids
    }
    if crm_user_ids:
        rows = CrmProcurementAnnouncement.objects.values_list(
            "process_status",
            "related_user_ids",
            "pending_user_ids",
        )
        for process_status, related_user_ids, pending_user_ids in rows.iterator(chunk_size=1000):
            related_ids = {
                str(user_id or "").strip()
                for user_id in _procurement_list_field(related_user_ids)
                if str(user_id or "").strip() in crm_user_ids
            }
            pending_ids = {
                str(user_id or "").strip()
                for user_id in _procurement_list_field(pending_user_ids)
                if str(user_id or "").strip() in crm_user_ids
            }
            assigned_ids = related_ids | pending_ids
            active_pending_ids = (
                pending_ids
                if process_status == CrmProcurementAnnouncement.PROCESS_PENDING
                else set()
            )
            for user_id in assigned_ids:
                stats_by_user_id[user_id]["assignedCount"] += 1
            for user_id in active_pending_ids:
                stats_by_user_id[user_id]["pendingCount"] += 1
        for user_id, stats in stats_by_user_id.items():
            stats["processedCount"] = max(0, stats["assignedCount"] - stats["pendingCount"])
    return JsonResponse({
        "items": [
            {"userId": user_id, **stats}
            for user_id, stats in sorted(stats_by_user_id.items())
        ]
    })


def serialize_integrator(item: CrmOpportunityIntegrator) -> dict:
    return {
        "id": item.integrator_id,
        "opportunityId": item.opportunity_id,
        "name": item.name,
        "ability": item.ability,
        "accept": item.accept,
        "vote": item.vote,
    }


def serialize_competitor(item: CrmOpportunityCompetitor) -> dict:
    return {
        "id": item.competitor_id,
        "opportunityId": item.opportunity_id,
        "vendor": item.vendor,
        "detail": item.detail,
    }


def _crm_product_is_eliminated(product) -> bool:
    if product is None:
        return False
    if isinstance(product, dict):
        return bool(product.get("isEliminated"))
    text = " ".join([
        str(product.label or ""),
        str(product.abbr or ""),
        str(product.comments or ""),
    ])
    return int(product.phase or 0) == 5 or "淘汰" in text


def serialize_crm_product_catalog_item(item: CableProduct) -> dict:
    return {
        "id": item.id,
        "productId": item.product_archive_id,
        "label": item.label,
        "brand": item.product_brand,
        "model": item.product_model,
        "abbr": item.abbr,
        "kingdeeCode": item.kingdee_code,
        "productThumb": product_thumb_url(item),
        "categoryA": item.category_a,
        "categoryB": item.category_b,
        "quantityUnit": item.quantity_unit,
        "unitPrice": float(item.unit_price or 0),
        "salespersonPrice": float(item.unit_price or 0),
        "isEliminated": _crm_product_is_eliminated(item),
    }


def _visit_list_response_cache_key(request) -> str:
    return _crm_default_response_cache_key(
        request,
        prefix=CRM_VISIT_LIST_CACHE_PREFIX,
        module="visits",
        version=_visit_cache_version(),
        params={"statsOnly": "0", "includeDeleted": "0", "customerId": ""},
    )


def _visit_stats_response_cache_key(request) -> str:
    return _crm_default_response_cache_key(
        request,
        prefix=CRM_VISIT_LIST_CACHE_PREFIX,
        module="visit_stats",
        version=_visit_cache_version(),
        params={"statsOnly": "1", "includeDeleted": "0", "customerId": "", "statsScope": "customer_day_visits_v3"},
    )


def _build_visit_list_response(request) -> dict:
    qs = _filter_visit_queryset_for_crm(request, CrmVisit.objects.filter(deleted_at__isnull=True))
    visits = list(qs)
    _attach_crm_department_rows(visits, lambda item: item.visitor_user_id, include_employee_search=True)
    return {"items": serialize_visits(visits, request)}


def _build_visit_stats_response(request) -> dict:
    qs = _filter_visit_stats_queryset_for_crm(
        request,
        CrmVisit.objects.filter(deleted_at__isnull=True),
        include_all=True,
    )
    visit_stats = list(qs)
    _attach_crm_department_rows(visit_stats, lambda item: item.visitor_user_id, include_employee_search=True)
    return {
        "items": [_serialize_visit_stat(item) for item in visit_stats],
        "visitStatsEmployees": _crm_visible_employee_profiles(request),
    }


def _warm_visit_default_cache_for_request(request) -> list[dict]:
    result = []
    list_key = _visit_list_response_cache_key(request)
    list_payload = _build_visit_list_response(request)
    _set_cached_response_payload(list_key, list_payload)
    result.append({
        "module": "visits",
        "cacheKey": list_key,
        "total": len(list_payload.get("items") or []),
    })

    stats_key = _visit_stats_response_cache_key(request)
    stats_payload = _build_visit_stats_response(request)
    _set_cached_response_payload(stats_key, stats_payload)
    result.append({
        "module": "visitStats",
        "cacheKey": stats_key,
        "total": len(stats_payload.get("items") or []),
    })
    return result


def _opportunity_list_response_cache_key(request) -> str:
    return _crm_default_response_cache_key(
        request,
        prefix=CRM_OPPORTUNITY_LIST_CACHE_PREFIX,
        module="opportunities",
        version=_opportunity_cache_version(),
        params={"includeDeleted": "0", "onlyDeleted": "0", "customerId": "", "procurementSplit": "1", "payload": "10"},
    )


def _opportunity_board_response_cache_key(request) -> str:
    return _crm_default_response_cache_key(
        request,
        prefix=CRM_OPPORTUNITY_LIST_CACHE_PREFIX,
        module="opportunity_board",
        version=_opportunity_cache_version(),
        params={"includeDeleted": "0", "onlyDeleted": "0", "customerId": "", "view": "board", "payload": "13"},
    )


def _opportunity_board_queryset(queryset):
    return queryset.only(
        "opportunity_id",
        "name",
        "customer_id",
        "customer_name",
        "signing_customer_id",
        "signing_customer_name",
        "stage",
        "status",
        "owner",
        "owner_user_id",
        "solution_owner_name",
        "solution_owner_user_id",
        "participant_user_ids",
        "dealer_customer_id",
        "dealer_customer_name",
        "dealer_customer_province",
        "dealer_customer_city",
        "probability",
        "lead_source",
        "lecai_announcement_id",
        "expected_close_date",
        "contract_no",
        "order_time",
        "contract_signing_date",
        "contract_type",
        "signing_company",
        "auxiliary_expenses",
        "contract_details",
        "our_amount",
        "total_amount",
        "project_time",
        "expected_completion_start_date",
        "expected_completion_end_date",
        "deadline_must_finish",
        "bid_time",
        "win_record",
        "created_by",
        "project_situation",
        "bid_control_level",
        "bid_score_level",
        "bid_strategy",
        "order_type",
        "cable_included",
        "cable_participatable",
        "cable_not_participate_reason",
        "updated_at",
        "customer__customer_id",
        "customer__province",
        "customer__city",
        "signing_customer__customer_id",
        "signing_customer__province",
        "signing_customer__city",
    )


def _opportunity_list_lite_queryset(queryset):
    return queryset.only(
        "opportunity_id",
        "name",
        "customer_id",
        "customer_name",
        "signing_customer_id",
        "signing_customer_name",
        "stage",
        "status",
        "owner",
        "owner_user_id",
        "solution_owner_name",
        "solution_owner_user_id",
        "participant_user_ids",
        "probability",
        "lead_source",
        "lecai_announcement_id",
        "expected_close_date",
        "contract_no",
        "order_time",
        "contract_signing_date",
        "contract_type",
        "signing_company",
        "auxiliary_expenses",
        "contract_details",
        "last_follow_time",
        "our_amount",
        "total_amount",
        "project_time",
        "expected_completion_start_date",
        "expected_completion_end_date",
        "deadline_must_finish",
        "stage_desc",
        "overview",
        "purchase_need",
        "key_person",
        "bid_time",
        "project_situation",
        "bid_control_level",
        "bid_score_level",
        "bid_strategy",
        "order_type",
        "integration_work_types",
        "integration_engineering_area",
        "integration_wiring_classrooms",
        "integration_equipment_classrooms",
        "integration_furniture_classrooms",
        "deleted_at",
        "created_at",
        "updated_at",
        "customer__customer_id",
        "customer__province",
        "customer__city",
        "signing_customer__customer_id",
        "signing_customer__province",
        "signing_customer__city",
    )


def _crm_employee_directory_cache_key(context: dict) -> str:
    payload = {
        "module": "employee_directory",
        "searchSchema": 2,
        "orgRevision": CrmOrganizationSyncState.objects.filter(state_key="auth-organization").values_list("org_revision", flat=True).first() or 0,
        "version": _opportunity_cache_version(),
        "customerVersion": _customer_cache_version(),
        "userId": context["user_id"],
        "permission": context["permission"],
        "isAdmin": context["is_admin"],
        "hasOpportunityReadOnlyPermission": context["has_opportunity_readonly_permission"],
        "canViewAllOpportunities": context["can_view_all_opportunities"],
        "canViewAllVisits": context["can_view_all_visits"],
        "accessibleUserIds": sorted(context["accessible_user_ids"]),
        "accessibleDepartmentIds": sorted(context["accessible_department_ids"]),
        "enabledDepartmentIds": sorted(context["enabled_department_ids"]),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return f"{CRM_OPPORTUNITY_LIST_CACHE_PREFIX}:employee-directory:{digest}"


def _build_opportunity_list_response(request) -> dict:
    qs = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.select_related("customer", "signing_customer").filter(deleted_at__isnull=True),
    )
    opportunities = list(qs)
    _attach_crm_department_rows(opportunities, lambda item: item.owner_user_id)
    _attach_opportunity_business_users(opportunities)
    _prefetch_opportunity_stars(opportunities, request)
    opportunity_ids = [item.opportunity_id for item in opportunities]
    integrators = CrmOpportunityIntegrator.objects.filter(opportunity_id__in=opportunity_ids)
    competitors = CrmOpportunityCompetitor.objects.filter(opportunity_id__in=opportunity_ids)
    return {
        "items": [serialize_opportunity(item, request) for item in opportunities],
        "opportunityIntegrators": [serialize_integrator(item) for item in integrators],
        "opportunityCompetitors": [serialize_competitor(item) for item in competitors],
    }


def _attach_opportunity_board_card_data(opportunities):
    creator_names = dict(Employee.objects.filter(
        pk__in={item.created_by for item in opportunities if item.created_by},
    ).values_list("pk", "name"))
    bid_date_histories = _opportunity_bid_date_histories([
        item.pk for item in opportunities if _normalize_opportunity_stage(item.stage) == "挂网投标" and not item.lecai_announcement_id
    ])
    won_ids = [item.pk for item in opportunities if item.stage == "中标待签" and not item.lecai_announcement_id]
    origin_stages = {}
    if won_ids:
        for item_id, origin in CrmOpportunityBoardDraft.objects.filter(
            promoted_to_id__in=won_ids, source_updated_at__isnull=True,
        ).order_by("promoted_at").values_list("promoted_to_id", "fields__boardOriginStage"):
            origin_stages.setdefault(item_id, origin)
    for item in opportunities:
        item.board_creator_name = creator_names.get(item.created_by, "")
        item.board_bid_date_history = bid_date_histories.get(item.pk, [])
        item.board_origin_stage = origin_stages.get(item.pk) or ""


def _build_opportunity_board_response(request) -> dict:
    qs = _filter_opportunity_queryset_for_crm(
        request,
        _opportunity_board_queryset(
            CrmOpportunity.objects.select_related("customer", "signing_customer").filter(deleted_at__isnull=True)
        ),
    )
    opportunities = list(qs)
    _attach_crm_department_rows(opportunities, lambda item: item.owner_user_id)
    _attach_opportunity_business_users(opportunities)
    _prefetch_opportunity_stars(opportunities, request)
    _attach_opportunity_board_card_data(opportunities)
    opportunity_ids = [item.opportunity_id for item in opportunities]
    integrators = (
        CrmOpportunityIntegrator.objects
        .filter(opportunity_id__in=opportunity_ids)
        .exclude(name="")
        .only("integrator_id", "opportunity_id", "name")
    )
    return {
        "items": [serialize_opportunity_board(item, request) for item in opportunities],
        "opportunityIntegrators": [serialize_integrator_board(item) for item in integrators],
        "opportunityCompetitors": [],
        "view": "board",
    }


def _warm_opportunity_default_cache_for_request(request) -> dict:
    list_cache_key = _opportunity_list_response_cache_key(request)
    list_payload = _build_opportunity_list_response(request)
    _set_cached_response_payload(list_cache_key, list_payload)
    board_cache_key = _opportunity_board_response_cache_key(request)
    board_payload = _build_opportunity_board_response(request)
    _set_cached_response_payload(board_cache_key, board_payload)
    return {
        "module": "opportunities",
        "cacheKey": list_cache_key,
        "boardCacheKey": board_cache_key,
        "total": len(list_payload.get("items") or []),
    }


def _dashboard_directory(context, is_company_wide):
    if context.get("permission") == CRM_PERMISSION_ATTENDANCE:
        return {"actorId": context["user_id"], "companyAllowed": False, "departments": [], "people": []}
    if is_company_wide:
        profiles = _crm_enabled_employee_profiles()
    else:
        user_ids = set(context.get("accessible_user_ids") or ()) | {context.get("user_id")}
        employees = list(Employee.objects.filter(
            user_id__in=user_ids - {None, ""}, status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).only("user_id", "name").order_by("name", "user_id"))
        departments_by_user = _crm_enabled_department_rows_for_user_ids([item.user_id for item in employees])
        profiles = [
            {"userId": item.user_id, "name": item.name, "departments": departments_by_user.get(item.user_id, [])}
            for item in employees
        ]
    departments = {}
    people = []
    for profile in profiles:
        for row in profile.get("departments") or []:
            department_id = str(row.get("deptId") or row["id"])
            department = departments.setdefault(department_id, {"id": department_id, "name": row["name"], "userIds": []})
            department["userIds"].append(profile["userId"])
        people.append({"id": profile["userId"], "name": profile["name"]})
    return {
        "actorId": context["user_id"], "companyAllowed": is_company_wide,
        "departments": sorted(departments.values(), key=lambda row: (row["name"], row["id"])),
        "people": people,
    }


def _dashboard_visit_groups(directory, mode, scope_id, year):
    people = {item["id"]: item["name"] for item in directory["people"]}
    if not people:
        return []
    if mode == "person":
        return [
            {"id": scope_id, "year": year, "label": people[scope_id], "userIds": {scope_id}},
            {"id": "peer-average", "year": year, "label": "其他在岗销售同事均值",
             "userIds": set(people) - {scope_id}, "average": True},
        ]
    if mode == "department":
        return [
            {"id": item["id"], "year": year, "label": item["name"], "userIds": set(item["userIds"]), "average": True}
            for item in sorted(directory["departments"], key=lambda item: item["id"] != scope_id)
        ]
    return [
        {"id": str(value), "year": value, "label": f"{value}年", "userIds": set(people), "average": True}
        for value in range(year, max(1999, year - 3), -1)
    ]


@require_GET
def crm_dashboard(request):
    from .expense_settings import expense_tree
    from .workbench_personal import _allocated_billing_amount, _customer_channels, _solution_tree

    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied

    beijing_now = datetime.now(ZoneInfo("Asia/Shanghai"))
    requested_year = _int(request.GET.get("year"), beijing_now.year)
    if requested_year < 2000 or requested_year > 2100:
        return JsonResponse({"error": "看板年份不正确"}, status=400)

    context = _crm_request_context(request)
    attendance_only = context.get("permission") == CRM_PERMISSION_ATTENDANCE
    is_company_wide = bool(
        context.get("is_admin")
        or (context.get("can_view_all_opportunities") and context.get("can_view_all_visits"))
    )
    directory = _dashboard_directory(context, is_company_wide)
    scope_mode = request.GET.get("mode", "")
    scope_id = request.GET.get("scopeId", "")
    if scope_mode not in ("", "company", "department", "person") or (
        bool(scope_id) != (scope_mode in ("department", "person"))
    ) or any(len(request.GET.getlist(key)) > 1 for key in ("mode", "scopeId")):
        return JsonResponse({"error": "看板查看范围不正确"}, status=400)
    selected_users = None
    scope_label = "公司全部数据" if is_company_wide else "当前账号可见范围"
    if scope_mode == "company" and not directory["companyAllowed"]:
        return JsonResponse({"error": "当前账号无权查看公司范围"}, status=403)
    if scope_mode in ("department", "person"):
        options = directory["departments"] if scope_mode == "department" else directory["people"]
        selection = next((item for item in options if item["id"] == scope_id), None)
        if selection is None:
            return JsonResponse({"error": "当前账号无权查看此范围"}, status=403)
        selected_users = set(selection.get("userIds", [scope_id]))
        scope_label = selection["name"]

    if attendance_only:
        opportunities = []
        customers = []
        contracts = []
        invoices = []
        payments = []
        shipments = []
        expenses = []
        solution_records = []
        solution_products = []
        solution_products_error = ""
    else:
        opportunity_qs = _filter_opportunity_queryset_for_crm(
            request,
            CrmOpportunity.objects.filter(deleted_at__isnull=True),
        ).only(
            "opportunity_id",
            "stage",
            "status",
            "owner",
            "owner_user_id",
            "our_amount",
            "project_time",
            "expected_close_date",
            "order_time",
            "contract_signing_date",
            "created_at",
        )
        if selected_users is not None:
            opportunity_qs = opportunity_qs.filter(owner_user_id__in=selected_users)
        opportunities = list(opportunity_qs)
        for item in opportunities:
            item._dashboard_stage = _normalize_opportunity_stage(item.stage, default=item.stage or "")
        _attach_crm_department_rows(opportunities, lambda item: item.owner_user_id)

        customer_qs = _filter_customer_management_queryset_for_crm(
            request,
            CrmCustomer.objects.filter(deleted_at__isnull=True),
        ).only("customer_id", "category_level1_id", "category_level1", "category_level2_id", "category_level2", "created_at")
        visible_customer_ids = customer_qs.order_by().values("pk")
        customers = list(customer_qs if selected_users is None else customer_qs.filter(owner_user_id__in=selected_users))

        contract_qs = _shipment_visible_contract_queryset(
            request,
            CrmContract.objects.filter(deleted_at__isnull=True),
        ).only(
            "contract_id",
            "signing_date",
            "contract_amount",
            "status",
            "created_at",
        )
        if selected_users is not None:
            contract_qs = contract_qs.filter(
                Q(owner_user_id__in=selected_users)
                | Q(owner_user_id="", opportunity_id__in=opportunity_qs.order_by().values("pk"))
                | Q(owner_user_id="", opportunity__isnull=True, created_by__in=selected_users),
            )
        contracts = list(contract_qs)
        invoices = list(CrmInvoiceApplication.objects.filter(
            customer_id__in=visible_customer_ids,
        ).exclude(status=CrmInvoiceApplication.STATUS_VOID).only(
            "application_id",
            "invoice_date",
            "total_amount",
            "customer_id",
            "contract_items",
            "status",
            "created_at",
        ))
        payments = list(CrmPaymentRecord.objects.filter(
            customer_id__in=visible_customer_ids,
        ).exclude(status=CrmPaymentRecord.STATUS_VOID).only(
            "record_id",
            "payment_date",
            "total_amount",
            "customer_id",
            "contract_items",
            "status",
            "created_at",
        ))
        if selected_users is not None:
            contract_ids = {item.pk for item in contracts}
            customer_ids = {item.pk for item in customers}

            def selected_billing(rows):
                for row in rows:
                    if not row.contract_items and row.customer_id not in customer_ids:
                        continue
                    if row.contract_items and not any(
                        isinstance(item, dict)
                        and str(item.get("contractId") or item.get("contract_id") or item.get("id") or "") in contract_ids
                        for item in row.contract_items
                    ):
                        continue
                    amount = _allocated_billing_amount(row, contract_ids, customer_ids)
                    if amount is not None:
                        row.total_amount = amount
                        yield row

            invoices = list(selected_billing(invoices))
            payments = list(selected_billing(payments))
        shipments = list(_shipment_visible_queryset(
            request,
            CrmShipmentRecord.objects.filter(status=CrmShipmentRecord.STATUS_ACTIVE),
        ).filter(contract_id__in=contract_qs.order_by().values("pk")).only(
            "shipment_id",
            "shipment_date",
            "status",
            "created_at",
        ))
        expense_qs = _expense_visible_queryset(
            request,
            CrmExpenseRecord.objects.all(),
        ).only(
            "expense_id",
            "expense_type",
            "expense_date",
            "total_amount",
            "created_at",
        )
        if selected_users is None:
            expenses = list(expense_qs)
        else:
            allocation_match = Q(allocations__salesperson_user_id__in=selected_users) | Q(
                allocations__salesperson_user_id="", allocations__contract_id__in=contract_ids,
            ) | Q(allocations__salesperson_user_id="", allocations__contract_id__isnull=True,
                  allocations__customer_id__in=customer_ids)
            rows = expense_qs.filter(allocation_match | Q(created_by__in=selected_users)).only(
                "expense_id", "expense_type", "expense_date", "total_amount", "created_at", "created_by",
            ).prefetch_related("allocations")
            expenses = []
            for row in rows:
                allocations = list(row.allocations.all())
                if allocations:
                    amounts = [item.amount for item in allocations if item.salesperson_user_id in selected_users or (
                        not item.salesperson_user_id and (item.contract_id in contract_ids or (
                            item.contract_id is None and item.customer_id in customer_ids
                        ))
                    )]
                    if not amounts:
                        continue
                    row.total_amount = sum(amounts, Decimal("0"))
                elif row.created_by not in selected_users:
                    continue
                expenses.append(row)
        try:
            solution_records = fetch_mall_solution_products([
                item.opportunity_id for item in opportunities
            ])
            solution_products = normalize_solution_product_records(solution_records)
            solution_products_error = ""
        except MallSolutionProductsError as exc:
            logger.warning("Mall solution products unavailable for CRM dashboard: %s", exc)
            solution_records = []
            solution_products = []
            solution_products_error = str(exc)

    visit_qs = _filter_visit_stats_queryset_for_crm(
        request,
        CrmVisit.objects.filter(deleted_at__isnull=True),
        include_all=True,
    ).only(
        "visit_id",
        "customer_id",
        "customer_name",
        "visitor",
        "visitor_user_id",
        "participant_user_ids",
        "participants",
        "start_time",
        "created_at",
    )
    visits = list(visit_qs)
    _attach_crm_department_rows(visits, lambda item: item.visitor_user_id, include_employee_search=True)

    payload = build_crm_dashboard_payload(
        year=requested_year,
        current_year=beijing_now.year,
        generated_at=beijing_now.isoformat(),
        scope_label=scope_label,
        is_company_wide=is_company_wide and selected_users is None,
        opportunities=opportunities,
        customers=customers,
        visits=visits,
        contracts=contracts,
        invoices=invoices,
        payments=payments,
        shipments=shipments,
        expenses=expenses,
        solution_products=solution_products,
        solution_products_error=solution_products_error,
        visit_user_ids=selected_users,
        visit_comparison_groups=_dashboard_visit_groups(directory, scope_mode, scope_id, requested_year),
    )
    payload["scope"].update(mode=scope_mode or ("company" if is_company_wide else "visible"), id=scope_id)
    payload["scopeDirectory"] = directory
    if not attendance_only:
        tree = expense_tree(payload["salesExpenses"]["rows"])
        if tree is not None:
            payload["salesExpenses"]["tree"] = tree
    payload["channels"]["tree"] = _customer_channels(
        customers, date(requested_year, 1, 1), min(date(requested_year, 12, 31), beijing_now.date()),
    ) if not attendance_only else []
    if solution_records:
        from .dashboard import _opportunity_year

        signed_ids = {
            item.opportunity_id for item in opportunities
            if item._dashboard_stage == "已签合同" and item.status != "失败/放弃" and _opportunity_year(item) == requested_year
        }
        payload["products"]["tree"] = _solution_tree(solution_records, signed_ids)
    return JsonResponse(payload)


def warm_crm_default_cache_for_user(user_id: str) -> dict:
    request = _crm_cache_request(user_id)
    context = _crm_request_context(request)
    if not context["can_access_crm"]:
        return {"userId": str(user_id or "").strip(), "skipped": True, "reason": "no_crm_access", "modules": []}
    if context["permission"] == CRM_PERMISSION_ATTENDANCE or _context_is_opportunity_readonly_only(context):
        modules = _warm_visit_default_cache_for_request(request)
        if _context_has_opportunity_readonly_access(context):
            modules.append(_warm_opportunity_default_cache_for_request(request))
        return {
            "userId": context["user_id"],
            "skipped": False,
            "modules": modules,
        }
    if context["permission"] == CRM_PERMISSION_OPPORTUNITY:
        return {
            "userId": context["user_id"],
            "skipped": False,
            "modules": [_warm_opportunity_default_cache_for_request(request)],
        }
    modules = [_warm_customer_default_cache_for_request(request)]
    modules.extend(_warm_visit_default_cache_for_request(request))
    modules.append(_warm_opportunity_default_cache_for_request(request))
    return {
        "userId": context["user_id"],
        "skipped": False,
        "modules": modules,
    }


def _crm_accessible_user_ids_for_warmup() -> list[str]:
    result = []
    for user_id in Employee.objects.filter(
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).values_list("user_id", flat=True):
        normalized_user_id = str(user_id or "").strip()
        if not normalized_user_id:
            continue
        scope = get_user_crm_scope(normalized_user_id)
        if scope["can_access_crm"]:
            result.append(normalized_user_id)
    return sorted(dict.fromkeys(result))


def warm_crm_default_caches(
    user_ids: list[str] | None = None,
    *,
    all_users: bool = False,
    fallback_all: bool = False,
) -> dict:
    if all_users:
        target_user_ids = _crm_accessible_user_ids_for_warmup()
    else:
        target_user_ids = [
            str(item or "").strip()
            for item in (user_ids if user_ids is not None else [])
            if str(item or "").strip()
        ]
        if not target_user_ids and fallback_all:
            target_user_ids = _crm_accessible_user_ids_for_warmup()
    target_user_ids = sorted(dict.fromkeys(target_user_ids))
    results = []
    for target_user_id in target_user_ids:
        try:
            results.append(warm_crm_default_cache_for_user(target_user_id))
        except Exception as exc:
            results.append({
                "userId": target_user_id,
                "skipped": True,
                "reason": str(exc),
                "modules": [],
            })
    warmed = sum(1 for item in results if not item.get("skipped"))
    return {
        "requested": len(target_user_ids),
        "warmed": warmed,
        "skipped": len(results) - warmed,
        "results": results,
    }


@require_GET
def crm_state(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    include_deleted = request.GET.get("includeDeleted") in {"1", "true", "yes"}
    customers_qs = CrmCustomer.objects.all() if include_deleted else CrmCustomer.objects.filter(deleted_at__isnull=True)
    customers_qs = _filter_customer_management_queryset_for_crm(request, customers_qs)
    customers = list(customers_qs)
    dealer_customers = list(_filter_customer_queryset_for_crm(
        request,
        CrmCustomer.objects.filter(category_level1="经销商", deleted_at__isnull=True),
    ))
    customer_ids = [item.customer_id for item in customers]
    opportunity_qs = (
        CrmOpportunity.objects.select_related("customer", "signing_customer").all()
        if include_deleted
        else CrmOpportunity.objects.select_related("customer", "signing_customer").filter(deleted_at__isnull=True)
    )
    opportunities = list(_filter_opportunity_queryset_for_crm(request, opportunity_qs))
    _prefetch_opportunity_stars(opportunities, request)
    opportunity_ids = [item.opportunity_id for item in opportunities]
    contacts = CrmCustomerContact.objects.filter(customer_id__in=customer_ids)
    visits = _filter_visit_queryset_for_crm(request, CrmVisit.objects.all())
    visit_stats = _filter_visit_stats_queryset_for_crm(request, CrmVisit.objects.all(), include_all=True)
    integrators = CrmOpportunityIntegrator.objects.filter(opportunity_id__in=opportunity_ids)
    competitors = CrmOpportunityCompetitor.objects.filter(opportunity_id__in=opportunity_ids)
    user_department_ids = _current_user_crm_accessible_department_ids(request)
    enabled_department_ids = get_crm_enabled_department_ids()
    customer_category_map = _customer_category_map_for_items([*customers, *dealer_customers])
    visits = list(visits)
    visit_stats = list(visit_stats)
    _attach_crm_department_rows(customers, lambda item: item.owner_user_id)
    _attach_crm_department_rows(dealer_customers, lambda item: item.owner_user_id)
    _attach_crm_department_rows(visits, lambda item: item.visitor_user_id, include_employee_search=True)
    _attach_crm_department_rows(visit_stats, lambda item: item.visitor_user_id, include_employee_search=True)
    _attach_crm_department_rows(opportunities, lambda item: item.owner_user_id)
    _attach_opportunity_business_users(opportunities)
    return JsonResponse({
        "customers": [serialize_customer_for_request(item, request, customer_category_map) for item in customers],
        "dealerCustomers": [serialize_customer(item, customer_category_map) for item in dealer_customers],
        "customerContacts": [serialize_contact(item) for item in contacts],
        "visits": serialize_visits(visits, request),
        "visitStats": [_serialize_visit_stat(item) for item in visit_stats],
        "visitStatsEmployees": _crm_visible_employee_profiles(request),
        "opportunities": [serialize_opportunity(item, request) for item in opportunities],
        "opportunityIntegrators": [serialize_integrator(item) for item in integrators],
        "opportunityCompetitors": [serialize_competitor(item) for item in competitors],
        "crmDepartments": _departments_payload(user_department_ids),
        "enabledCrmDepartments": _departments_payload(enabled_department_ids),
        "crmEditableOwnerNames": sorted(_current_user_crm_accessible_names(request)),
    })


@require_GET
def crm_dealers(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    limit = _positive_int_query_param(request.GET.get("limit"), 50, maximum=200)
    lite = not _falsey_query_param(request.GET.get("lite"))
    dealers = CrmCustomer.objects.filter(category_level1="经销商", deleted_at__isnull=True)
    dealers = _filter_customer_queryset_for_crm(request, dealers)
    dealers = _apply_customer_list_filters(dealers, request.GET)
    rows_qs = dealers.order_by("name", "customer_id")
    if lite:
        rows_qs = rows_qs.only(*CUSTOMER_REFERENCE_ONLY_FIELDS)
    rows = list(rows_qs[:limit])
    category_map = _customer_category_map_for_items(rows)
    serializer = (lambda item: serialize_customer_reference(item, category_map)) if lite else lambda item: serialize_customer(item, category_map)
    return JsonResponse({
        "items": [serializer(item) for item in rows],
        "total": dealers.count(),
        "limit": limit,
        "lite": lite,
    })


@require_GET
def crm_product_catalog(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    q = _str(request.GET, "q").strip()
    product_domain = _str(request.GET, "productDomain").strip()
    product_name = _str(request.GET, "name").strip()
    product_model = _str(request.GET, "model").strip()
    product_kingdee = _str(request.GET, "kingdeeCode").strip()
    lifecycle = _str(request.GET, "lifecycle").strip()
    category_a = _str(request.GET, "categoryA").strip()
    category_b = _str(request.GET, "categoryB").strip()
    exclude_eliminated = _truthy_query_param(request.GET.get("excludeEliminated"))
    page = _positive_int_query_param(request.GET.get("page"), 1, maximum=100000)
    page_size = _positive_int_query_param(request.GET.get("pageSize"), 20, maximum=100)
    try:
        payload = fetch_product_catalog({
            "q": q,
            "productDomain": product_domain,
            "name": product_name,
            "model": product_model,
            "kingdeeCode": product_kingdee,
            "lifecycle": lifecycle,
            "categoryA": category_a,
            "categoryB": category_b,
            "excludeEliminated": "1" if exclude_eliminated else "0",
            "page": page,
            "pageSize": page_size,
        })
    except ProductCatalogError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status_code)
    return JsonResponse(payload)


@require_GET
def crm_product_image(request, product_archive_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    try:
        raw, content_type = fetch_product_image(
            int(product_archive_id),
            variant=request.GET.get("variant") or "thumbnail",
        )
    except (TypeError, ValueError):
        return JsonResponse({"error": "产品编号不正确"}, status=400)
    except ProductCatalogError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status_code)
    response = HttpResponse(raw, content_type=content_type)
    response["Content-Length"] = str(len(raw))
    response["Cache-Control"] = "private, max-age=300"
    return response


@require_GET
def crm_current_permission(request):
    from .sales_management import management_scope
    from .workbench_historical import can_record
    if not settings.CRM_ORGANIZATION_SYNC_BACKGROUND:
        try:
            sync_result = refresh_auth_organization_snapshot()
            if sync_result.get("refreshed"):
                invalidate_crm_sales_org_scope_cache()
        except AuthOrgClientError:
            pass
    context = _crm_request_context(request)
    user_id = context["user_id"]
    permission = context["permission"]
    user_department_ids = context["accessible_department_ids"]
    enabled_department_ids = context["enabled_department_ids"]
    opportunity_readonly_only = _context_is_opportunity_readonly_only(context)
    solution_only = _context_is_solution_only(context)
    attendance_only = bool(
        context["has_attendance_permission"]
        and not context["has_opportunity_readonly_permission"]
        and not context["can_manage_crm"]
        and permission != CRM_PERMISSION_USER
    )
    return JsonResponse({
        "permission": permission,
        "permissionLabel": CRM_PERMISSION_LABELS.get(permission, ""),
        "canAccessCrm": context["can_access_crm"],
        "canManageCrm": context["can_manage_crm"],
        "canCreateOpportunityByStage": True,
        "canRecordHistoricalContracts": can_record(request, context),
        "canManageSalesOrg": management_scope(request, crm_context=context)["canManage"],
        "hasAttendancePermission": context["has_attendance_permission"],
        "hasOpportunityReadOnlyPermission": context["has_opportunity_readonly_permission"],
        "hasSolutionPermission": bool(context.get("has_solution_permission")),
        "canViewAllOpportunities": context["can_view_all_opportunities"],
        "canViewAllVisits": context["can_view_all_visits"],
        "accessibleUserIds": sorted(context["accessible_user_ids"]),
        "attendanceOnly": attendance_only,
        "opportunityReadOnly": opportunity_readonly_only,
        "solutionOnly": solution_only,
        "isSystemAdmin": request_is_system_admin(request),
        "canUseSystemAdmin": request_can_use_system_admin(request),
        "isProxying": bool(getattr(request, "auth_is_proxy", False)),
        "crmDepartments": _departments_payload(user_department_ids),
        "enabledCrmDepartments": _departments_payload(enabled_department_ids),
        "crmEditableOwnerNames": sorted(_current_user_crm_accessible_names(request)),
    })


@require_GET
def company_entities_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    try:
        payload = {key: request.GET[key] for key in ("keyword", "q", "limit", "offset", "directoryRevision") if key in request.GET}
        if "limit" in payload:
            return JsonResponse(list_company_entities(payload))
        items = []
        initial_offset = None
        while True:
            data = list_company_entities({**payload, "limit": 100})
            if not isinstance(data.get("items"), list) or not data.get("directoryRevision"):
                raise PlatformCompanyDirectoryError("平台主体列表格式错误")
            offset = data.get("offset", 0)
            if type(offset) is not int:
                raise PlatformCompanyDirectoryError("平台主体分页格式错误")
            if initial_offset is None:
                initial_offset = offset
            items.extend(data["items"])
            payload["directoryRevision"] = data["directoryRevision"]
            payload["offset"] = offset + len(data["items"])
            if payload["offset"] >= data["total"]:
                break
            if not data["items"]:
                raise PlatformCompanyDirectoryError("平台主体分页不完整，请重新加载")
        return JsonResponse({"ok": True, "items": items, "total": data["total"], "count": len(items), "offset": initial_offset,
                             "directoryRevision": payload["directoryRevision"]})
    except PlatformCompanyDirectoryError as exc:
        return company_directory_error_response(exc)


@require_GET
def company_entity_item(request, entity_id: int):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    try:
        entity = get_company_entity(entity_id)
        if entity is None:
            return JsonResponse({"ok": False, "code": "COMPANY_ENTITY_NOT_FOUND", "error": "公司主体不存在"}, status=404)
        return JsonResponse({"ok": True, "item": _serialize_company_entity(entity)})
    except PlatformCompanyDirectoryError as exc:
        return company_directory_error_response(exc)


@require_GET
def crm_history(request, module: str, target_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    normalized_module = str(module or "").strip()
    normalized_target_id = str(target_id or "").strip()
    if normalized_module == CrmHistoryLog.MODULE_CUSTOMER:
        normalized_target_id = resolve_customer_id(normalized_target_id)
    if normalized_module not in {
        CrmHistoryLog.MODULE_CUSTOMER,
        CrmHistoryLog.MODULE_VISIT,
        CrmHistoryLog.MODULE_OPPORTUNITY,
        CrmHistoryLog.MODULE_COMPANY_ENTITY,
    }:
        return JsonResponse({"error": "历史记录模块不存在"}, status=404)
    if not _crm_history_target_visible(request, normalized_module, normalized_target_id):
        return JsonResponse({"error": "记录不存在或无权查看"}, status=404)
    rows = CrmHistoryLog.objects.filter(module=normalized_module, target_id=normalized_target_id)[:200]
    personnel_rows = []
    if normalized_module == CrmHistoryLog.MODULE_CUSTOMER:
        customer = CrmCustomer.objects.get(pk=normalized_target_id)
        personnel_rows = customer_personnel_history_rows(customer)
    return JsonResponse({"items": personnel_rows + [serialize_crm_history(item) for item in rows]})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_permissions_collection(request):
    denied = _ensure_crm_admin(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        revision = _configuration_revision_value(CRM_CONFIGURATION_PERMISSIONS)
        return JsonResponse({
            "items": list_crm_permission_rules(),
            "revision": revision,
        })
    data = _body(request)
    items = data.get("items", [])
    if not isinstance(items, list):
        return JsonResponse({"error": "权限数据格式错误"}, status=400)
    try:
        sync_result = refresh_auth_organization_snapshot(force=True)
        invalidate_crm_sales_org_scope_cache()
    except AuthOrgClientError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status_code)
    org_conflict = _org_revision_conflict(data, sync_result.get("orgRevision"))
    if org_conflict is not None:
        return org_conflict
    with transaction.atomic():
        snapshot_revision = CrmOrganizationSyncState.objects.select_for_update().filter(
            state_key=CrmOrganizationSyncState.AUTH_STATE_KEY,
        ).values_list("org_revision", flat=True).first()
        org_conflict = _org_revision_conflict(data, snapshot_revision)
        if org_conflict is not None:
            return org_conflict
        revision_state, conflict = _lock_configuration_revision(
            data,
            CRM_CONFIGURATION_PERMISSIONS,
            "权限配置",
        )
        if conflict is not None:
            return conflict
        request._crm_request_context = None
        denied = _ensure_crm_admin(request)
        if denied is not None:
            return denied
        try:
            saved_items = replace_crm_permission_rules(
                items,
                actor_user_id=_actor(request),
            )
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        next_revision = _advance_configuration_revision(revision_state)
    _bump_crm_default_cache_versions()
    return JsonResponse({
        "ok": True,
        "items": saved_items,
        "revision": next_revision,
        "orgRevision": sync_result.get("orgRevision"),
    })


@require_GET
def crm_permission_directory(request):
    denied = _ensure_crm_admin(request)
    if denied is not None:
        return denied
    try:
        department_rows, all_employees, org_revision = get_auth_organization_snapshot()
    except AuthOrgClientError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status_code)
    departments = build_auth_department_tree(department_rows)
    employees = [
        employee
        for employee in all_employees
        if str(employee.get("status") or "").strip() == Employee.STATUS_ACTIVE
        and str(employee.get("accountStatus") or employee.get("account_status") or "").strip()
        == Employee.ACCOUNT_ENABLED
    ]

    return JsonResponse({
        "departments": departments,
        "roles": [],
        "employees": employees,
        "enabledDepartmentIds": [str(item["deptId"]) for item in _departments_payload(get_crm_enabled_department_ids())],
        "directorySource": "auth",
        "orgRevision": org_revision,
    })


@require_GET
def crm_employee_directory(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    context = _crm_request_context(request)
    cache_key = _crm_employee_directory_cache_key(context)
    cached = _cached_response_payload(cache_key)
    if cached is not None:
        return JsonResponse({**cached, "cacheHit": True})
    department_ids = (
        context["enabled_department_ids"]
        if context["can_view_all_visits"]
        else context["accessible_department_ids"]
    )
    enabled_department_ids = get_crm_enabled_department_ids()
    queryset = Employee.objects.filter(
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).order_by("name", "user_id")
    transfer_employees = list(_filter_employees_by_crm_departments(queryset, enabled_department_ids))
    payload = {
        "items": _crm_visible_employee_profiles(request),
        "crmDepartments": _departments_payload(department_ids),
        "enabledCrmDepartments": _departments_payload(enabled_department_ids),
        "crmEditableOwnerNames": sorted(_current_user_crm_accessible_names(request)),
        "crmTransferEmployees": _serialize_employee_profiles_for_crm(transfer_employees, enabled_department_ids),
        "visitParticipantEmployees": _crm_enabled_employee_profiles(),
        "opportunityFilterEmployees": _crm_opportunity_filter_employee_profiles(request),
        "solutionEmployees": _crm_solution_employee_profiles(),
    }
    _cache_set(cache_key, json.dumps(payload, ensure_ascii=False, separators=(",", ":")), ttl=CRM_DIRECTORY_CACHE_TTL)
    return JsonResponse(payload)


def _salesperson_planned_regions_map(department_ids: set[int]) -> dict[tuple[int, str], list[str]]:
    from .sales_territories import assignment_map
    directory = get_region_snapshot()
    assignments = assignment_map(directory)
    scope = build_crm_sales_org_scope()
    return {(department_id, user_id): [directory.by_code[code]['name']
            for code in assignments.get(user_id, [])
            if code in directory.by_code and directory.by_code[code]['level'] == 'province']
            for department_id in department_ids
            for user_id in scope['department_user_ids'].get(department_id, set())}


def _crm_sales_org_people_payload(settings_items: list[dict]) -> list[dict]:
    user_ids: set[str] = set()
    for region in settings_items:
        if not isinstance(region, dict):
            continue
        supervisor_user_id = str(
            region.get("supervisorUserId") or region.get("supervisor_user_id") or ""
        ).strip()
        if supervisor_user_id:
            user_ids.add(supervisor_user_id)
        departments = region.get("departments") if isinstance(region.get("departments"), list) else []
        for department in departments:
            if not isinstance(department, dict):
                continue
            mentors = (
                department.get("memberMentors")
                if isinstance(department.get("memberMentors"), dict)
                else {}
            )
            user_ids.update(
                str(mentor_user_id or "").strip()
                for mentor_user_id in mentors.values()
                if str(mentor_user_id or "").strip()
            )
            business_users = (
                department.get("memberBusinessUsers")
                if isinstance(department.get("memberBusinessUsers"), dict)
                else {}
            )
            user_ids.update(
                str(business_user_id or "").strip()
                for business_user_id in business_users.values()
                if str(business_user_id or "").strip()
            )
    if not user_ids:
        return []
    return [
        {"userId": employee.user_id, "name": employee.name or employee.user_id,
         "pinyin": employee.pinyin, "pinyinInitials": employee.pinyin_initials}
        for employee in Employee.objects.filter(
            user_id__in=user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).order_by("name", "user_id")
    ]


def _crm_salesperson_info_payload(request) -> dict:
    sales_org_revision = _configuration_revision_value(CRM_CONFIGURATION_SALES_ORG)
    context = _crm_request_context(request)
    visible_department_ids = (
        set(context["enabled_department_ids"])
        if context["is_admin"]
        else set(context["accessible_department_ids"])
    )
    sales_org_settings = get_crm_sales_org_setting_items_for_department_ids(visible_department_ids)
    sales_org_people = _crm_sales_org_people_payload(sales_org_settings)
    departments = _departments_payload(visible_department_ids)
    employees = _crm_visible_employee_profiles(request)
    if not visible_department_ids:
        return {
            "departments": [],
            "employees": [],
            "stats": [],
            "summary": {"departmentCount": 0, "employeeCount": 0, "customerCount": 0},
            "canEditPlannedRegions": False,
            "salesOrgSettings": sales_org_settings,
            "salesOrgPeople": sales_org_people,
            "salesOrgSettingsConfigured": crm_sales_org_is_configured(),
            "salesOrgRevision": sales_org_revision,
        }
    planned_region_map = _salesperson_planned_regions_map(visible_department_ids)

    employee_department_ids = {
        str(employee.get("userId") or "").strip(): [
            department_id
            for department_id in (
                _int_or_none(department.get("deptId") or department.get("id"))
                for department in employee.get("departments", [])
            )
            if department_id in visible_department_ids
        ]
        for employee in employees
        if str(employee.get("userId") or "").strip()
    }
    customer_rows = (
        CrmCustomer.objects.filter(deleted_at__isnull=True)
        .exclude(owner_user_id="")
        .filter(owner_user_id__in=set(employee_department_ids))
        .values("owner_user_id", "province", "city")
        .annotate(count=Count("customer_id"))
        .order_by()
    )
    stats_map: dict[tuple[int, str], dict] = {}
    total_customers = 0
    for row in customer_rows:
        owner_user_id = str(row.get("owner_user_id") or "").strip()
        if not owner_user_id:
            continue
        count = int(row.get("count") or 0)
        total_customers += count
        for department_id in employee_department_ids.get(owner_user_id, [])[:1]:
            key = (int(department_id), owner_user_id)
            item = stats_map.setdefault(key, {
                "departmentId": str(department_id),
                "ownerUserId": owner_user_id,
                "total": 0,
                "provinceMap": {},
            })
            item["total"] += count
            province = str(row.get("province") or "").strip() or "未填写省份"
            raw_city = str(row.get("city") or "").strip()
            city = raw_city or _default_region_city(province) or "未填写城市"
            province_item = item["provinceMap"].setdefault(province, {
                "province": province,
                "count": 0,
                "cityMap": {},
            })
            province_item["count"] += count
            province_item["cityMap"][city] = province_item["cityMap"].get(city, 0) + count

    for employee in employees:
        owner_user_id = str(employee.get("userId") or "").strip()
        if not owner_user_id:
            continue
        for department in employee.get("departments", []):
            department_id = _int_or_none(department.get("deptId") or department.get("id"))
            if department_id not in visible_department_ids:
                continue
            stats_map.setdefault((int(department_id), owner_user_id), {
                "departmentId": str(department_id),
                "ownerUserId": owner_user_id,
                "total": 0,
                "provinceMap": {},
            })

    stats = []
    for item in stats_map.values():
        provinces = []
        for province_item in item.pop("provinceMap").values():
            cities = [
                {"city": city, "count": city_count}
                for city, city_count in province_item.pop("cityMap").items()
            ]
            cities.sort(key=lambda value: (-value["count"], value["city"]))
            province_item["cities"] = cities
            provinces.append(province_item)
        provinces.sort(key=lambda value: (-value["count"], value["province"]))
        item["provinces"] = provinces
        item["plannedProvinces"] = planned_region_map.get((int(item["departmentId"]), str(item["ownerUserId"])), [])
        stats.append(item)
    stats.sort(key=lambda value: (value["departmentId"], value["ownerUserId"]))

    return {
        "departments": departments,
        "employees": employees,
        "stats": stats,
        "summary": {
            "departmentCount": len(departments),
            "employeeCount": len(employees),
            "customerCount": total_customers,
        },
        "canEditPlannedRegions": False,
        "salesOrgSettings": sales_org_settings,
        "salesOrgPeople": sales_org_people,
        "salesOrgSettingsConfigured": crm_sales_org_is_configured(),
        "salesOrgRevision": sales_org_revision,
    }


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_salesperson_info(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    if request.method == "POST":
        return JsonResponse({"error": "请在设置中的区域分配维护规划区域"}, status=405)

    return JsonResponse(_crm_salesperson_info_payload(request))


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_sales_org_settings(request):
    from .sales_management import management_scope, deny_unless_manager, merge_settings, settings_payload
    scope = management_scope(request)
    denied = deny_unless_manager(scope)
    if denied is not None:
        return denied
    if request.method == "POST":
        try:
            sync_result = refresh_auth_organization_snapshot(force=True)
            invalidate_crm_sales_org_scope_cache()
            directory_snapshot = get_auth_organization_snapshot()
        except AuthOrgClientError as exc:
            return JsonResponse({"error": str(exc)}, status=exc.status_code)
        data = _body(request)
        if "salesOrgSettings" not in data:
            return JsonResponse({"error": "销售组织数据格式错误"}, status=400)
        org_conflict = _org_revision_conflict(data, sync_result.get("orgRevision"))
        if org_conflict is not None:
            return org_conflict
        org_conflict = _org_revision_conflict(data, directory_snapshot[2])
        if org_conflict is not None:
            return org_conflict
        with transaction.atomic():
            sync_state = CrmOrganizationSyncState.objects.select_for_update().first()
            if sync_state is not None:
                org_conflict = _org_revision_conflict(data, sync_state.org_revision)
                if org_conflict is not None:
                    return org_conflict
            revision_state, conflict = _lock_configuration_revision(
                data,
                CRM_CONFIGURATION_SALES_ORG,
                "销售组织",
            )
            if conflict is not None:
                return conflict
            invalidate_crm_sales_org_scope_cache()
            scope = management_scope(request)
            denied = deny_unless_manager(scope)
            if denied is not None:
                return denied
            try:
                merged = merge_settings(data.get("salesOrgSettings"), scope)
                preserved = None if scope['isAdmin'] else {
                    d['id'] for r in merged for d in r['departments'] if d['id'] not in scope['departmentKeys']
                }
                replace_crm_sales_org_settings(merged, actor_user_id=_actor(request), preserved_department_keys=preserved)
            except PermissionError as exc:
                return JsonResponse({"error": str(exc)}, status=403)
            except ValueError as exc:
                return JsonResponse({"error": str(exc)}, status=400)
            _advance_configuration_revision(revision_state)
        _bump_crm_default_cache_versions()
        request._crm_request_context = get_user_crm_scope(
            get_request_permission_user_id(request),
            system_admin_access=request_can_use_system_admin(request),
        )
    try:
        return JsonResponse(settings_payload(request, directory_snapshot if request.method == 'POST' else None))
    except AuthOrgClientError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status_code)


DEFAULT_CRM_ATTENDANCE_TIME = ""
DEFAULT_CRM_ATTENDANCE_TEMPLATE_KEY = "default"
DEFAULT_CRM_ATTENDANCE_TEMPLATE_NAME = "默认分组"


def _default_attendance_group_template():
    template = CrmAttendanceGroupTemplate.objects.filter(is_default=True).first()
    if template is not None:
        return template
    template = CrmAttendanceGroupTemplate.objects.filter(
        template_key=DEFAULT_CRM_ATTENDANCE_TEMPLATE_KEY,
    ).first()
    if template is not None:
        return template
    return CrmAttendanceGroupTemplate.objects.exclude(
        template_key__in=[CrmAttendanceGroupTemplate.SYSTEM_NO_ATTENDANCE_KEY,
                          CrmAttendanceGroupTemplate.SYSTEM_NOT_ATTENDING_KEY],
    ).first()


def _attendance_group_department_ids(request) -> set[int]:
    if crm_sales_org_is_configured():
        return {
            int(row["deptId"])
            for row in get_crm_sales_org_department_rows()
        }
    legacy_department_ids = get_legacy_crm_enabled_department_ids()
    if legacy_department_ids:
        return legacy_department_ids
    context_department_ids = {
        int(department_id)
        for department_id in _crm_request_context(request)["enabled_department_ids"]
        if _int_or_none(department_id) is not None
    }
    return set(
        Department.objects.filter(dept_id__in=context_department_ids)
        .values_list("dept_id", flat=True)
    )


def _attendance_group_employee_ids(department_ids: set[int]) -> set[str]:
    if not department_ids:
        return set()
    if crm_sales_org_is_configured():
        return get_crm_sales_org_user_ids_for_department_ids(department_ids)
    return {
        str(user_id)
        for user_id in DepartmentEmployee.objects.filter(
            department_id__in=department_ids,
            employee__status=Employee.STATUS_ACTIVE,
            employee__account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("employee_id", flat=True)
    }


def _attendance_group_departments_payload(department_ids: set[int]) -> list[dict]:
    if not department_ids:
        return []
    if crm_sales_org_is_configured():
        return get_crm_sales_org_department_rows(department_ids)
    order_map = get_crm_enabled_department_order()
    departments = list(Department.objects.filter(dept_id__in=department_ids))
    departments.sort(key=lambda item: (
        order_map.get(int(item.dept_id), 10_000_000),
        str(item.name or ""),
        int(item.dept_id),
    ))
    return [
        {
            "deptId": department.dept_id,
            "id": str(department.dept_id),
            "name": department.name,
            "parentDeptId": department.parent_dept_id,
            "managerUserId": str(department.manager_user_id or "").strip(),
            "sortOrder": order_map.get(int(department.dept_id), 10_000_000),
        }
        for department in departments
    ]


def _attendance_group_default_year(request) -> int:
    year = _int(request.GET.get("year"), timezone.localdate().year)
    return max(2000, min(2100, year))


def _attendance_group_month_from_request(request):
    raw = str(request.GET.get("month") or "").strip()
    if not raw:
        return None
    month = _int(raw, 0)
    return month if 1 <= month <= 12 else None


def _attendance_group_is_template_only(data: dict) -> bool:
    return _bool_value(data.get("templateOnly"), False)


def _attendance_group_time_ranges_payload(value: str) -> list[dict]:
    return [
        {
            "start": f"{start // 60:02d}:{start % 60:02d}",
            "end": f"{end // 60:02d}:{end % 60:02d}",
        }
        for start, end in _attendance_time_ranges(value)
    ]


def _attendance_group_template_payload(template: CrmAttendanceGroupTemplate | None = None) -> dict:
    attendance_time = template.attendance_time if template is not None else DEFAULT_CRM_ATTENDANCE_TIME
    non_attendance_time = template.non_attendance_time if template is not None else ""
    return {
        "id": str(template.id) if template is not None else "",
        "templateKey": template.template_key if template is not None else DEFAULT_CRM_ATTENDANCE_TEMPLATE_KEY,
        "name": template.name if template is not None else DEFAULT_CRM_ATTENDANCE_TEMPLATE_NAME,
        "isDefault": bool(template.is_default) if template is not None else True,
        "isBuiltin": bool(template is not None and template.is_builtin),
        "excludeFromVisitStats": bool(template is not None and template.exclude_from_visit_stats),
        "attendanceTimeRanges": _attendance_group_time_ranges_payload(attendance_time),
        "nonAttendanceTimeRanges": _attendance_group_time_ranges_payload(non_attendance_time),
        "attendanceTime": attendance_time,
        "nonAttendanceTime": non_attendance_time,
        "requiredVisitCount": int(template.required_visit_count if template is not None else 0),
        "createdAt": template.created_at.isoformat() if template is not None and template.created_at else "",
        "updatedAt": template.updated_at.isoformat() if template is not None and template.updated_at else "",
    }


def _serialize_attendance_group_setting_row(
    relation: DepartmentEmployee,
    setting,
    template: dict | None = None,
    fallback_setting: CrmAttendanceGroupSetting | None = None,
    year: int | None = None,
    month: int | None = None,
    template_mode: bool = False,
) -> dict:
    department = relation.department
    employee = relation.employee
    manager_user_id = str(department.manager_user_id or "").strip()
    source = fallback_setting if template_mode else setting
    row_template = fallback_setting
    default_template = template or _attendance_group_template_payload(None)
    attendance_group = row_template.attendance_group if row_template is not None else None
    uses_implicit_default_group = bool(
        template_mode
        and row_template is None
        and default_template.get("id")
    )
    attendance_group_id = (
        str(attendance_group.id)
        if attendance_group is not None
        else (str(default_template["id"]) if uses_implicit_default_group else "")
    )
    attendance_group_name = (
        str(attendance_group.name or "")
        if attendance_group is not None
        else (str(default_template["name"]) if uses_implicit_default_group else "")
    )
    return {
        "id": str(source.id) if source is not None else f"{year or ''}:{month or ''}:{department.dept_id}:{employee.user_id}",
        "year": year,
        "month": month,
        "configured": source is not None,
        "departmentId": str(department.dept_id),
        "department": department.name,
        "departmentManagerUserId": manager_user_id,
        "userId": employee.user_id,
        "employeeId": employee.user_id,
        "pinyin": employee.pinyin,
        "pinyinInitials": employee.pinyin_initials,
        "businessperson": employee.name,
        "salesperson": employee.name,
        "isDepartmentManager": bool(manager_user_id and str(employee.user_id) == manager_user_id),
        "attendanceEnabled": source.attendance_enabled if source is not None else True,
        "attendanceTime": source.attendance_time if source is not None else (default_template["attendanceTime"] if template_mode else ""),
        "nonAttendanceTime": source.non_attendance_time if source is not None else (default_template["nonAttendanceTime"] if template_mode else ""),
        "requiredVisitCount": int(source.required_visit_count if source is not None else (default_template["requiredVisitCount"] if template_mode else 0)),
        "attendanceGroupId": attendance_group_id,
        "attendanceGroupName": attendance_group_name,
        "hasAttendanceGroup": bool(attendance_group_id),
        "hasLegacyCustomSetting": bool(row_template is not None and attendance_group is None),
        "hasPersonalTemplate": row_template is not None,
        "templateAttendanceEnabled": row_template.attendance_enabled if row_template is not None else True,
        "templateAttendanceTime": row_template.attendance_time if row_template is not None else default_template["attendanceTime"],
        "templateNonAttendanceTime": row_template.non_attendance_time if row_template is not None else default_template["nonAttendanceTime"],
        "templateRequiredVisitCount": int(row_template.required_visit_count if row_template is not None else default_template["requiredVisitCount"]),
        "updatedAt": source.updated_at.isoformat() if source is not None and source.updated_at else "",
    }


def _attendance_group_month_summary(year: int, employee_ids: set[str]) -> list[dict]:
    from .attendance_management import valid_month_records
    valid_settings = valid_month_records(year, employee_ids)
    month_settings = list(
        valid_settings
        .values("month", "employee_id", "required_visit_count")
    )
    visit_counts: dict[tuple[int, str], int] = {}
    counted_visits: set[str] = set()
    visits = CrmVisit.objects.filter(
        deleted_at__isnull=True,
        start_time__gte=f"{year}-01-01",
        start_time__lt=f"{year + 1}-01-01",
    )
    for row in (
        visits.filter(participant_query(visits, employee_ids))
        .values("visitor_user_id", "participant_user_ids", "start_time", "customer_id", "customer_name", "visit_id")
    ):
        start_text = visit_local_date(row.get("start_time"))
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start_text):
            continue
        month = _int(start_text[5:7], 0)
        if 1 <= month <= 12:
            for person in visit_participants(row):
                user_id = person["userId"]
                count_key = daily_customer_visit_key(row, user_id)
                if user_id not in employee_ids or count_key in counted_visits:
                    continue
                counted_visits.add(count_key)
                key = (month, user_id)
                visit_counts[key] = visit_counts.get(key, 0) + 1
    target_counts_by_month = {month: {"unrequired": 0, "achieved": 0, "underachieved": 0} for month in range(1, 13)}
    for setting in month_settings:
        month = int(setting.get("month") or 0)
        user_id = str(setting.get("employee_id") or "").strip()
        if not (1 <= month <= 12) or not user_id:
            continue
        required_count = int(setting.get("required_visit_count") or 0)
        if required_count <= 0:
            target_counts_by_month[month]["unrequired"] += 1
            continue
        if visit_counts.get((month, user_id), 0) >= required_count:
            target_counts_by_month[month]["achieved"] += 1
        else:
            target_counts_by_month[month]["underachieved"] += 1
    rows = (
        valid_settings
        .values("month")
        .annotate(
            configured_count=Count("id"),
            updated_at=Max("updated_at"),
            min_required_visit_count=Min("required_visit_count"),
            max_required_visit_count=Max("required_visit_count"),
        )
    )
    by_month = {int(row["month"]): row for row in rows}
    result = []
    for month in range(1, 13):
        row = by_month.get(month) or {}
        target_counts = target_counts_by_month.get(month) or {}
        result.append({
            "year": year,
            "month": month,
            "configured": bool(row),
            "configuredCount": int(row.get("configured_count") or 0),
            "unrequiredCount": int(target_counts.get("unrequired") or 0),
            "achievedCount": int(target_counts.get("achieved") or 0),
            "underachievedCount": int(target_counts.get("underachieved") or 0),
            "minRequiredVisitCount": int(row.get("min_required_visit_count") or 0),
            "maxRequiredVisitCount": int(row.get("max_required_visit_count") or 0),
            "updatedAt": row.get("updated_at").isoformat() if row.get("updated_at") else "",
        })
    return result


def _attendance_group_settings_payload(request, *, year: int | None = None, month: int | None = None, template_mode: bool = False) -> dict:
    year = year or _attendance_group_default_year(request)
    revision = _configuration_revision_value(CRM_CONFIGURATION_ATTENDANCE_GROUPS)
    ensure_crm_sales_org_departments_materialized()
    department_ids = _attendance_group_department_ids(request)
    employee_ids = _attendance_group_employee_ids(department_ids)
    departments = _attendance_group_departments_payload(department_ids)
    template = _attendance_group_template_payload(
        _default_attendance_group_template()
    )
    attendance_groups = _attendance_group_templates_payload()["items"]
    if month is None and not template_mode:
        return {
            "year": year,
            "months": _attendance_group_month_summary(year, employee_ids),
            "items": [],
            "departments": departments,
            "template": template,
            "attendanceGroups": attendance_groups,
            "revision": revision,
        }
    if not department_ids or not employee_ids:
        return {
            "year": year,
            "month": month,
            "items": [],
            "departments": departments,
            "template": template,
            "attendanceGroups": attendance_groups,
            "templateMode": template_mode,
            "revision": revision,
        }
    ordered_department_ids = [int(item["deptId"]) for item in departments]
    department_order = {dept_id: index for index, dept_id in enumerate(ordered_department_ids)}
    relations = list(
        DepartmentEmployee.objects.select_related("department", "employee")
        .filter(
            department_id__in=department_ids,
            employee_id__in=employee_ids,
            employee__status=Employee.STATUS_ACTIVE,
            employee__account_status=Employee.ACCOUNT_ENABLED,
        )
        .order_by("employee_id", "department_id")
    )
    if crm_sales_org_is_configured():
        primary_relation_by_employee = {}
        for relation in relations:
            primary_relation_by_employee.setdefault(str(relation.employee_id), relation)
        relations = list(primary_relation_by_employee.values())
    relations.sort(key=lambda item: (
        department_order.get(int(item.department_id), 10_000_000),
        0 if str(item.employee_id) == str(item.department.manager_user_id or "").strip() else 1,
        item.employee.name,
        item.employee_id,
    ))
    settings = {} if template_mode else {
        (int(item.department_id), str(item.employee_id)): item
        for item in CrmAttendanceGroupMonthSetting.objects.filter(department_id__in=department_ids, year=year, month=month)
    }
    fallback_settings = {
        (int(item.department_id), str(item.employee_id)): item
        for item in CrmAttendanceGroupSetting.objects.select_related("attendance_group").filter(
            department_id__in=department_ids,
        )
    }
    relation_rows = [
        _serialize_attendance_group_setting_row(
            relation,
            settings.get((int(relation.department_id), str(relation.employee_id))),
            template,
            fallback_settings.get((int(relation.department_id), str(relation.employee_id))),
            year,
            month,
            template_mode,
        )
        for relation in relations
    ]
    from crm_api.models import CrmAttendanceConfigurationVersion
    if CrmAttendanceConfigurationVersion.objects.exists():
        from .attendance_management import RuleBook, month_start
        effective_month = month_start() if template_mode else date(year, month, 1)
        book = RuleBook(effective_month)
        for row in relation_rows:
            key = (int(row["departmentId"]), row["userId"])
            rule = book.rule(*key, fallback_settings.get(key))
            row.update({"attendanceGroupId": rule.get("attendanceGroupId", ""),
                        "attendanceGroupName": rule.get("attendanceGroupName", ""),
                        "templateAttendanceTime": rule.get("attendanceTime", ""),
                        "templateNonAttendanceTime": rule.get("nonAttendanceTime", ""),
                        "templateRequiredVisitCount": rule.get("requiredVisitCount", 0)})
            if template_mode or not row["configured"]:
                row.update({field: rule.get(field, 0 if field == "requiredVisitCount" else "")
                            for field in ("attendanceTime", "nonAttendanceTime", "requiredVisitCount")})
    if not template_mode:
        from .attendance_management import MonthlyRules
        monthly_rules = MonthlyRules(date(year, month, 1), employee_ids)
        for row in relation_rows:
            rule = monthly_rules.resolve(row["departmentId"], row["userId"])
            row.update({field: rule.get(field) for field in (
                "attendanceGroupId", "attendanceGroupName", "attendanceTime", "nonAttendanceTime",
                "requiredVisitCount", "attendanceEnabled", "isBuiltinGroup", "isCustom", "configured", "excludeFromVisitStats",
            )})
            row["noAttendance"] = bool(rule.get("isBuiltinGroup"))
    return {
        "year": year,
        "month": month,
        "items": relation_rows,
        "departments": departments,
        "template": template,
        "attendanceGroups": attendance_groups,
        "templateMode": template_mode,
        "revision": revision,
    }


def _validate_attendance_time(value: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        return ""
    if re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", normalized):
        return f"{normalized}-17:30"
    ranges = []
    for item in re.split(r"[;；,，\n]+", normalized):
        chunk = item.strip()
        if not chunk:
            continue
        match = re.fullmatch(
            r"((?:[01]\d|2[0-3]):[0-5]\d)\s*(?:-|~|至|到)\s*((?:[01]\d|2[0-3]):[0-5]\d|24:00)",
            chunk,
        )
        if not match:
            return ""
        ranges.append(f"{match.group(1)}-{match.group(2)}")
    if not ranges:
        return ""
    return ";".join(ranges)[:255]


def _attendance_group_template_name(data: dict, template: CrmAttendanceGroupTemplate | None = None):
    name = str(data.get("name", template.name if template is not None else "") or "").strip()
    if not name:
        return "", JsonResponse({"error": "分组名称不能为空"}, status=400)
    if len(name) > 64:
        return "", JsonResponse({"error": "分组名称不能超过64个字符"}, status=400)
    return name, None


def _attendance_group_template_time_value(
    data: dict,
    ranges_key: str,
    legacy_key: str,
    label: str,
    fallback: str = "",
):
    if ranges_key in data:
        raw_ranges = data.get(ranges_key)
        if raw_ranges is None:
            raw_ranges = []
        if not isinstance(raw_ranges, list):
            return "", JsonResponse({"error": f"{label}数据格式错误"}, status=400)
        ranges = []
        for item in raw_ranges:
            if not isinstance(item, dict):
                return "", JsonResponse({"error": f"{label}数据格式错误"}, status=400)
            start = str(item.get("start") or item.get("startTime") or item.get("from") or "").strip()
            end = str(item.get("end") or item.get("endTime") or item.get("to") or "").strip()
            if not (
                re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start)
                and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", end)
            ):
                return "", JsonResponse({"error": f"{label}需填写有效的开始和结束时间"}, status=400)
            start_hour, start_minute = [int(part) for part in start.split(":")]
            end_hour, end_minute = [int(part) for part in end.split(":")]
            if end_hour * 60 + end_minute <= start_hour * 60 + start_minute:
                return "", JsonResponse({"error": f"{label}结束时间必须晚于开始时间"}, status=400)
            ranges.append(f"{start}-{end}")
        normalized = ";".join(ranges)
    else:
        raw = str(data.get(legacy_key, fallback) or "").strip()
        normalized = _validate_attendance_time(raw) if raw else ""
        if raw and not normalized:
            return "", JsonResponse({"error": f"{label}格式错误"}, status=400)
        chunks = [item for item in normalized.split(";") if item]
        if len(_attendance_time_ranges(normalized)) != len(chunks):
            return "", JsonResponse({"error": f"{label}结束时间必须晚于开始时间"}, status=400)
    if len(normalized) > 255:
        return "", JsonResponse({"error": f"{label}内容过长"}, status=400)
    return normalized, None


def _attendance_group_template_values(data: dict, template: CrmAttendanceGroupTemplate | None = None):
    if template is not None and template.is_builtin:
        return None, _builtin_attendance_group_readonly_error()
    name, error = _attendance_group_template_name(data, template)
    if error is not None:
        return None, error
    attendance_time, error = _attendance_group_template_time_value(
        data,
        "attendanceTimeRanges",
        "attendanceTime",
        "考勤时间段",
        template.attendance_time if template is not None else "",
    )
    if error is not None:
        return None, error
    non_attendance_time, error = _attendance_group_template_time_value(
        data,
        "nonAttendanceTimeRanges",
        "nonAttendanceTime",
        "非考勤时间段",
        template.non_attendance_time if template is not None else "",
    )
    if error is not None:
        return None, error
    required_visit_count = max(0, min(
        999,
        _int(
            data.get(
                "requiredVisitCount",
                template.required_visit_count if template is not None else 0,
            ),
            0,
        ),
    ))
    return {
        "name": name,
        "attendance_time": attendance_time,
        "non_attendance_time": non_attendance_time,
        "required_visit_count": required_visit_count,
    }, None


def _builtin_attendance_group_readonly_error():
    return JsonResponse({
        "error": "系统内置考勤分组不能修改或删除",
        "code": "ATTENDANCE_GROUP_BUILTIN_READONLY",
    }, status=400)


def _attendance_group_templates_payload(revision: str | None = None) -> dict:
    templates = list(CrmAttendanceGroupTemplate.objects.all())
    default_template = next((item for item in templates if item.is_default), None)
    if default_template is None:
        default_template = next(
            (item for item in templates if item.template_key == DEFAULT_CRM_ATTENDANCE_TEMPLATE_KEY),
            None,
        )
    items = []
    for template in templates:
        payload = _attendance_group_template_payload(template)
        payload["isDefault"] = bool(default_template and template.pk == default_template.pk)
        items.append(payload)
    return {
        "items": items,
        "defaultTemplateId": str(default_template.id) if default_template is not None else "",
        "revision": revision or _configuration_revision_value(CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES),
    }


def _attendance_group_template_name_conflict(name: str, exclude_id: int | None = None) -> bool:
    queryset = CrmAttendanceGroupTemplate.objects.filter(name__iexact=name)
    if exclude_id is not None:
        queryset = queryset.exclude(pk=exclude_id)
    return queryset.exists()


def _invalidate_attendance_group_template_caches() -> None:
    _cache_delete_pattern("crm:attendance:abnormal:summary:v1:*")
    _invalidate_attendance_calendar_result_cache()


def _sync_attendance_group_settings_from_template(
    template: CrmAttendanceGroupTemplate,
    actor_user_id: str,
) -> int:
    return (
        CrmAttendanceGroupSetting.objects
        .filter(attendance_group_id=template.pk)
        .exclude(
            attendance_time=template.attendance_time,
            non_attendance_time=template.non_attendance_time,
            required_visit_count=template.required_visit_count,
        )
        .update(
            attendance_time=template.attendance_time,
            non_attendance_time=template.non_attendance_time,
            required_visit_count=template.required_visit_count,
            updated_by=actor_user_id,
            updated_at=timezone.now(),
        )
    )


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_attendance_group_templates(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        return JsonResponse(_attendance_group_templates_payload())
    if not _crm_request_context(request)["is_admin"]:
        return JsonResponse({"error": "当前账号仅可查看考勤分组，不能编辑"}, status=403)

    data = _body(request)
    values, error = _attendance_group_template_values(data)
    if error is not None:
        return error
    actor_user_id = _actor(request)
    with transaction.atomic():
        revision_state, conflict = _lock_configuration_revision(
            data,
            CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES,
            "考勤分组",
        )
        if conflict is not None:
            return conflict
        list(CrmAttendanceGroupTemplate.objects.select_for_update().values_list("id", flat=True))
        if _attendance_group_template_name_conflict(values["name"]):
            return JsonResponse({
                "error": "分组名称已存在",
                "code": "ATTENDANCE_TEMPLATE_NAME_CONFLICT",
            }, status=409)
        has_default = CrmAttendanceGroupTemplate.objects.filter(is_default=True).exists()
        template = CrmAttendanceGroupTemplate.objects.create(
            template_key=f"attendance-template-{uuid.uuid4().hex}",
            is_default=not has_default,
            created_by=actor_user_id,
            updated_by=actor_user_id,
            **values,
        )
        next_revision = _advance_configuration_revision(revision_state)
    _invalidate_attendance_group_template_caches()
    return JsonResponse({
        "ok": True,
        "item": _attendance_group_template_payload(template),
        **_attendance_group_templates_payload(next_revision),
    }, status=201)


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
def crm_attendance_group_template_item(request, template_id: int):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    template = CrmAttendanceGroupTemplate.objects.filter(pk=template_id).first()
    if template is None:
        return JsonResponse({"error": "考勤分组不存在"}, status=404)
    if request.method == "GET":
        return JsonResponse({
            "item": _attendance_group_template_payload(template),
            "revision": _configuration_revision_value(CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES),
        })
    if not _crm_request_context(request)["is_admin"]:
        return JsonResponse({"error": "当前账号仅可查看考勤分组，不能编辑"}, status=403)

    data = _body(request)
    values = None
    if request.method == "PUT":
        values, error = _attendance_group_template_values(data, template)
        if error is not None:
            return error
    actor_user_id = _actor(request)
    with transaction.atomic():
        revision_state, conflict = _lock_configuration_revision(
            data,
            CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES,
            "考勤分组",
        )
        if conflict is not None:
            return conflict
        template = CrmAttendanceGroupTemplate.objects.select_for_update().filter(pk=template_id).first()
        if template is None:
            return JsonResponse({"error": "考勤分组不存在"}, status=404)
        if template.is_builtin:
            return _builtin_attendance_group_readonly_error()
        if request.method == "DELETE":
            default_template = _default_attendance_group_template()
            if default_template is not None and default_template.pk == template.pk:
                return JsonResponse({"error": "默认分组不能删除，请先将其他分组设为默认"}, status=400)
            referenced_count = CrmAttendanceGroupSetting.objects.filter(
                attendance_group_id=template.pk,
            ).count()
            if referenced_count:
                return JsonResponse({
                    "error": f"该考勤分组仍有{referenced_count}名人员使用，不能删除",
                    "code": "ATTENDANCE_GROUP_IN_USE",
                    "referencedCount": referenced_count,
                }, status=409)
            deleted_id = str(template.id)
            template.delete()
            next_revision = _advance_configuration_revision(revision_state)
        else:
            if _attendance_group_template_name_conflict(values["name"], exclude_id=template.id):
                return JsonResponse({
                    "error": "分组名称已存在",
                    "code": "ATTENDANCE_TEMPLATE_NAME_CONFLICT",
                }, status=409)
            from .attendance_management import remember_legacy_group_update
            remember_legacy_group_update(template, values, actor_user_id)
            for field, value in values.items():
                setattr(template, field, value)
            template.updated_by = actor_user_id
            template.save()
            _sync_attendance_group_settings_from_template(template, actor_user_id)
            next_revision = _advance_configuration_revision(revision_state)
    _invalidate_attendance_group_template_caches()
    if request.method == "DELETE":
        return JsonResponse({
            "ok": True,
            "deletedId": deleted_id,
            **_attendance_group_templates_payload(next_revision),
        })
    return JsonResponse({
        "ok": True,
        "item": _attendance_group_template_payload(template),
        **_attendance_group_templates_payload(next_revision),
    })


@csrf_exempt
@require_http_methods(["POST"])
def crm_attendance_group_template_set_default(request, template_id: int):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    if not _crm_request_context(request)["is_admin"]:
        return JsonResponse({"error": "当前账号仅可查看考勤分组，不能编辑"}, status=403)

    data = _body(request)
    actor_user_id = _actor(request)
    with transaction.atomic():
        revision_state, conflict = _lock_configuration_revision(
            data,
            CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES,
            "考勤分组",
        )
        if conflict is not None:
            return conflict
        templates = list(CrmAttendanceGroupTemplate.objects.select_for_update())
        template = next((item for item in templates if item.pk == template_id), None)
        if template is None:
            return JsonResponse({"error": "考勤分组不存在"}, status=404)
        now = timezone.now()
        CrmAttendanceGroupTemplate.objects.exclude(pk=template.pk).filter(is_default=True).update(
            is_default=False,
            updated_by=actor_user_id,
            updated_at=now,
        )
        template.is_default = True
        template.updated_by = actor_user_id
        template.save(update_fields=["is_default", "updated_by", "updated_at"])
        next_revision = _advance_configuration_revision(revision_state)
    _invalidate_attendance_group_template_caches()
    return JsonResponse({
        "ok": True,
        "item": _attendance_group_template_payload(template),
        **_attendance_group_templates_payload(next_revision),
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_attendance_group_settings(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        year = _attendance_group_default_year(request)
        month = _attendance_group_month_from_request(request)
        template_mode = _bool_value(request.GET.get("templateOnly"), False)
        return JsonResponse(_attendance_group_settings_payload(request, year=year, month=month, template_mode=template_mode))
    if not _crm_request_context(request)["is_admin"]:
        return JsonResponse({"error": "当前账号仅可查看考勤组设置，不能编辑"}, status=403)

    data = _body(request)
    items = data.get("items", [])
    if not isinstance(items, list):
        return JsonResponse({"error": "考勤组设置数据格式错误"}, status=400)
    year = max(2000, min(2100, _int(data.get("year"), timezone.localdate().year)))
    month = _int(data.get("month"), 0)
    template_only = _attendance_group_is_template_only(data)
    if not template_only and not (1 <= month <= 12):
        return JsonResponse({"error": "缺少有效年月"}, status=400)
    department_ids = _attendance_group_department_ids(request)
    employee_ids = _attendance_group_employee_ids(department_ids)
    actor_user_id = _actor(request)
    with transaction.atomic():
        revision_state, conflict = _lock_configuration_revision(
            data,
            CRM_CONFIGURATION_ATTENDANCE_GROUPS,
            "考勤组设置",
        )
        if conflict is not None:
            return conflict
        template_data = data.get("template")
        template_revision_state = None
        if isinstance(template_data, dict):
            template_revision_state, _ = (
                CrmConfigurationRevision.objects.select_for_update().get_or_create(
                    key=CRM_CONFIGURATION_ATTENDANCE_GROUP_TEMPLATES,
                    defaults={"revision": 1},
                )
            )
            template = _default_attendance_group_template()
            created = template is None
            if template is None:
                template = CrmAttendanceGroupTemplate(
                    template_key=DEFAULT_CRM_ATTENDANCE_TEMPLATE_KEY,
                    name=DEFAULT_CRM_ATTENDANCE_TEMPLATE_NAME,
                    is_default=True,
                    created_by=actor_user_id,
                )
            template_values, template_error = _attendance_group_template_values(
                {**template_data, "name": template.name},
                template,
            )
            if template_error is not None:
                return template_error
            from .attendance_management import remember_legacy_group_update
            remember_legacy_group_update(template, template_values, actor_user_id)
            for field, value in template_values.items():
                setattr(template, field, value)
            template.updated_by = actor_user_id
            if created and not template.created_by:
                template.created_by = actor_user_id
            template.save()
            _sync_attendance_group_settings_from_template(template, actor_user_id)
        attendance_groups_by_id = {
            str(group.id): group
            for group in CrmAttendanceGroupTemplate.objects.all()
        }
        for row in items:
            if not isinstance(row, dict):
                continue
            department_id = _int_or_none(row.get("departmentId", row.get("deptId")))
            employee_id = str(row.get("userId") or row.get("employeeId") or "").strip()
            if not employee_id:
                return JsonResponse({"error": "考勤组设置缺少业务员"}, status=400)
            employee = Employee.objects.filter(
                user_id=employee_id,
                status=Employee.STATUS_ACTIVE,
                account_status=Employee.ACCOUNT_ENABLED,
            ).first()
            if employee is None:
                return JsonResponse({"error": "考勤组设置业务员不存在或已停用"}, status=400)
            if department_id is None:
                return JsonResponse({"error": "考勤组设置缺少部门"}, status=400)
            if int(department_id) not in department_ids or employee_id not in employee_ids:
                return _crm_record_forbidden()
            relation = (
                DepartmentEmployee.objects.select_related("department", "employee")
                .filter(
                    department_id=department_id,
                    employee_id=employee_id,
                    employee__status=Employee.STATUS_ACTIVE,
                    employee__account_status=Employee.ACCOUNT_ENABLED,
                )
                .first()
            )
            if relation is None:
                return JsonResponse({"error": "业务员不属于所选部门"}, status=400)
            attendance_group_supplied = "attendanceGroupId" in row
            attendance_group_id = str(row.get("attendanceGroupId") or "").strip()
            if template_only and not attendance_group_supplied:
                # Older clients can submit individual time ranges without a group
                # field. A linked built-in rule still supplies its fixed values.
                existing_builtin_id = CrmAttendanceGroupSetting.objects.filter(
                    department_id=department_id, employee_id=employee_id,
                    attendance_group__template_key=CrmAttendanceGroupTemplate.SYSTEM_NO_ATTENDANCE_KEY,
                ).values_list("attendance_group_id", flat=True).first()
                if existing_builtin_id is not None:
                    attendance_group_id = str(existing_builtin_id)
            if template_only and attendance_group_supplied and not attendance_group_id:
                # Legacy personnel settings intentionally have no group link.
                # The current UI submits every visible row, so an unchanged
                # empty selection must preserve those historical values.
                continue
            attendance_group = None
            if attendance_group_id:
                attendance_group = attendance_groups_by_id.get(attendance_group_id)
                if attendance_group is None:
                    return JsonResponse({"error": "所选考勤分组不存在，请刷新后重试"}, status=400)
                attendance_time = attendance_group.attendance_time
                non_attendance_time = attendance_group.non_attendance_time
                required_visit_count = int(attendance_group.required_visit_count or 0)
            else:
                attendance_time_raw = str(row.get("attendanceTime") or "").strip()
                attendance_time = _validate_attendance_time(attendance_time_raw) if attendance_time_raw else ""
                if attendance_time_raw and not attendance_time:
                    return JsonResponse({"error": "考勤时间段格式错误"}, status=400)
                non_attendance_time_raw = str(row.get("nonAttendanceTime") or "").strip()
                non_attendance_time = _validate_attendance_time(non_attendance_time_raw) if non_attendance_time_raw else ""
                if non_attendance_time_raw and not non_attendance_time:
                    return JsonResponse({"error": "非考勤时间段格式错误"}, status=400)
                required_visit_count = max(0, min(999, _int(row.get("requiredVisitCount"), 0)))
            setting_model = CrmAttendanceGroupSetting if template_only else CrmAttendanceGroupMonthSetting
            lookup = {
                "department_id": department_id,
                "employee_id": employee_id,
            }
            if not template_only:
                lookup.update({"year": year, "month": month})
            setting, created = setting_model.objects.get_or_create(
                **lookup,
                defaults={
                    "department_name": relation.department.name,
                    "employee_name": relation.employee.name,
                    "created_by": actor_user_id,
                },
            )
            attendance_enabled = _bool_value(row.get("attendanceEnabled"), True)
            if template_only:
                from .attendance_management import remember_legacy_person_update
                remember_legacy_person_update(setting, attendance_group.pk if attendance_group else None, {
                    "attendanceTime": attendance_time, "nonAttendanceTime": non_attendance_time,
                    "requiredVisitCount": required_visit_count, "attendanceEnabled": attendance_enabled,
                }, actor_user_id, newly_created=created)
            else:
                setting.rule_source = "manual"
                from .attendance_management import MonthlyRules
                monthly_rule = MonthlyRules(date(year, month, 1), [employee_id]).resolve(department_id, employee_id)
                setting.roster_generation = monthly_rule["rosterGeneration"]
                setting.group_id_snapshot = str(attendance_group.pk) if attendance_group else monthly_rule["attendanceGroupId"]
                setting.group_name = attendance_group.name if attendance_group else monthly_rule["attendanceGroupName"]
            setting.department_name = relation.department.name
            setting.employee_name = employee.name
            setting.attendance_enabled = attendance_enabled
            setting.attendance_time = attendance_time
            setting.non_attendance_time = non_attendance_time
            setting.required_visit_count = required_visit_count
            if template_only and attendance_group_supplied:
                setting.attendance_group = attendance_group
            setting.updated_by = actor_user_id
            if created and not setting.created_by:
                setting.created_by = actor_user_id
            setting.save()
        next_revision = _advance_configuration_revision(revision_state)
        if template_revision_state is not None:
            _advance_configuration_revision(template_revision_state)
    if template_only:
        _cache_delete_pattern("crm:attendance:abnormal:summary:v1:*")
        _invalidate_attendance_calendar_result_cache()
        payload = _attendance_group_settings_payload(request, year=year, month=None, template_mode=True)
        payload["revision"] = next_revision
        return JsonResponse({"ok": True, **payload})
    month_key = f"{year}-{month:02d}"
    _cache_delete_pattern(f"crm:attendance:abnormal:summary:v1:{month_key}:*")
    _invalidate_attendance_calendar_result_cache(month_key)
    payload = _attendance_group_settings_payload(request, year=year, month=month)
    payload["revision"] = next_revision
    return JsonResponse({"ok": True, **payload})


@require_GET
def crm_visit_attendance(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    visitor_user_id = _str(request.GET, "visitorUserId").strip()
    target_date = _str(request.GET, "date").strip()
    if not visitor_user_id or not target_date:
        return JsonResponse({"error": "缺少 visitorUserId 或 date"}, status=400)
    if not _can_view_attendance_for_user(request, visitor_user_id):
        return _crm_record_forbidden()
    try:
        parsed_date = datetime.strptime(target_date, "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({"error": "date 必须为 YYYY-MM-DD"}, status=400)
    rows = list(
        DingTalkAttendanceRecord.objects.filter(
            user_id=visitor_user_id,
            record_date=parsed_date,
            **_valid_attendance_record_query(),
        ).order_by("actual_check_time", "record_id")
    )
    day_start = timezone.make_aware(datetime.combine(parsed_date, datetime.min.time()), timezone.get_current_timezone())
    day_end = timezone.make_aware(datetime.combine(parsed_date, datetime.max.time().replace(microsecond=0)), timezone.get_current_timezone())
    leave_rows = list(
        DingTalkLeaveRecord.objects.filter(
            user_id=visitor_user_id,
            start_time__lte=day_end,
            end_time__gte=day_start,
        ).order_by("start_time", "end_time", "id")
    )
    return JsonResponse({
        "items": [_serialize_attendance_record(item) for item in rows],
        "leaves": [_serialize_leave_record(item) for item in leave_rows],
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_visit_attendance_abnormal(request):
    from .attendance_management import no_attendance_user_ids
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied

    data = _body(request) if request.method == "POST" else {}
    visitor_user_id = _str(data, "visitorUserId", _str(request.GET, "visitorUserId")).strip()
    if not visitor_user_id:
        return JsonResponse({"error": "缺少 visitorUserId"}, status=400)
    if not _can_view_attendance_for_user(request, visitor_user_id):
        return _crm_record_forbidden()
    if visitor_user_id not in _crm_enabled_salesperson_user_ids():
        if request.method == "POST":
            return JsonResponse({"error": "该人员不在 CRM 业务员范围内"}, status=400)
        return JsonResponse({"items": [], "source": "database"})
    finalize_locked_attendance_abnormal_records()

    if request.method == "POST":
        date_text = _str(data, "date").strip()
        action = _str(data, "action").strip() or "review"
        remark_text = _str(data, "remark").strip()
        review_status = _str(data, "reviewStatus").strip()
        if not date_text:
            return JsonResponse({"error": "缺少 date"}, status=400)
        if action not in {"remark", "review"}:
            return JsonResponse({"error": "操作类型无效"}, status=400)
        valid_review_statuses = {
            CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_ABNORMAL,
            CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_NORMAL,
        }
        if action == "review" and review_status not in valid_review_statuses:
            return JsonResponse({"error": "确认状态无效"}, status=400)
        try:
            parsed_date = datetime.strptime(date_text, "%Y-%m-%d").date()
        except ValueError:
            return JsonResponse({"error": "date 必须为 YYYY-MM-DD"}, status=400)
        if visitor_user_id in no_attendance_user_ids([visitor_user_id], parsed_date.year, parsed_date.month):
            return JsonResponse({"error": "该人员当月为无考勤，不进行异常判断或确认"}, status=400)
        employee = Employee.objects.filter(user_id=visitor_user_id).first()
        if employee is None:
            return JsonResponse({"error": "未找到人员"}, status=404)
        if _date_before_employee_attendance_start(parsed_date, employee):
            return JsonResponse({"error": "该日期早于员工入职时间，不纳入异常统计"}, status=400)
        actor_user_id = get_request_permission_user_id(request) or _actor(request)
        with transaction.atomic():
            record = (
                CrmAttendanceAbnormalRecord.objects
                .select_for_update()
                .filter(employee=employee, year=parsed_date.year, month=parsed_date.month, day=parsed_date.day)
                .first()
            )
            actor_review = _attendance_abnormal_review_actor(request, visitor_user_id, record)
            can_remark = _attendance_abnormal_can_remark(request, visitor_user_id, record, parsed_date)
            remark_actor = _attendance_abnormal_remark_actor(request, visitor_user_id)
            if action == "remark" and _attendance_abnormal_is_remark_locked(parsed_date) and not can_remark:
                return JsonResponse({"error": "该异常说明已锁定，无法修改"}, status=400)
            if action == "remark" and not can_remark:
                return JsonResponse({"error": "无权修改该人员异常说明"}, status=403)
            if action == "review" and not actor_review["canReview"]:
                return JsonResponse({"error": "无权修改该人员异常确认"}, status=403)
            if action == "review" and (record is None or not str(record.remark or "").strip()):
                return JsonResponse({"error": "请先填写并保存异常说明"}, status=400)
            created = False
            if record is None:
                record = CrmAttendanceAbnormalRecord.objects.create(
                    employee=employee,
                    abnormal_date=parsed_date,
                    year=parsed_date.year,
                    month=parsed_date.month,
                    day=parsed_date.day,
                    is_abnormal=True,
                    review_status=CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING,
                    created_by=actor_user_id,
                    updated_by=actor_user_id,
                )
                created = True

            before_status = str(record.review_status or CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING)
            before_remark = str(record.remark or "")
            status_changed = action == "review" and before_status != review_status
            remark_changed = action == "remark" and before_remark != remark_text
            record.abnormal_date = parsed_date
            record.updated_by = actor_user_id
            update_fields = ["abnormal_date", "updated_by", "updated_at"]
            if action == "review":
                record.review_status = review_status
                update_fields.append("review_status")
            if action == "remark":
                record.remark = remark_text
                update_fields.append("remark")
            if status_changed:
                record.reviewed_by = actor_review["userId"]
                record.reviewed_by_name = actor_review["name"]
                record.reviewer_role = actor_review["role"]
                record.reviewer_level = actor_review["level"]
                record.reviewed_at = timezone.now()
                update_fields.extend(["reviewed_by", "reviewed_by_name", "reviewer_role", "reviewer_level", "reviewed_at"])
            record.save(update_fields=update_fields)

            if status_changed or remark_changed:
                change_type = (
                    CrmAttendanceAbnormalRecordHistory.CHANGE_TYPE_STATUS
                    if status_changed
                    else CrmAttendanceAbnormalRecordHistory.CHANGE_TYPE_REMARK
                )
                CrmAttendanceAbnormalRecordHistory.objects.create(
                    record=record,
                    employee=employee,
                    abnormal_date=parsed_date,
                    change_type=change_type,
                    before_status=before_status,
                    after_status=str(record.review_status or CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING),
                    before_remark=before_remark,
                    after_remark=str(record.remark or ""),
                    actor_user_id=actor_review["userId"] if status_changed else remark_actor["userId"],
                    actor_name=actor_review["name"] if status_changed else remark_actor["name"],
                    actor_role=actor_review["role"] if status_changed else remark_actor["role"],
                    actor_level=actor_review["level"] if status_changed else 0,
                )
            histories = list(record.histories.all()[:20])
        _invalidate_attendance_calendar_result_cache(parsed_date.strftime("%Y-%m"))
        if action == "review":
            _cache_delete_pattern(f"crm:attendance:abnormal:summary:v1:{parsed_date.strftime('%Y-%m')}:*")
        return JsonResponse({
            "ok": True,
            "item": _serialize_attendance_abnormal_record(
                record,
                can_review=actor_review["canReview"],
                can_remark=can_remark,
                histories=histories,
            ),
            "created": created,
        })

    month = _str(request.GET, "month").strip()
    if not month:
        return JsonResponse({"error": "缺少 month"}, status=400)
    try:
        first_day = datetime.strptime(f"{month}-01", "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({"error": "month 必须为 YYYY-MM"}, status=400)
    next_month = (first_day.replace(day=28) + timedelta(days=4)).replace(day=1)
    last_day = next_month - timedelta(days=1)
    employee = Employee.objects.filter(user_id=visitor_user_id).only("user_id", "create_time").first()
    effective_first_day = _attendance_effective_first_day(first_day, employee)
    if visitor_user_id in no_attendance_user_ids([visitor_user_id], first_day.year, first_day.month):
        return JsonResponse({"items": [], "source": "database", "noAttendance": True})
    records = list(CrmAttendanceAbnormalRecord.objects.filter(
        employee_id=visitor_user_id,
        abnormal_date__gte=effective_first_day,
        abnormal_date__lte=last_day,
        is_abnormal=True,
    ).order_by("abnormal_date"))
    histories_by_record_id = {}
    if records:
        for history in CrmAttendanceAbnormalRecordHistory.objects.filter(
            record_id__in=[item.id for item in records],
        ).order_by("-created_at", "-id"):
            bucket = histories_by_record_id.setdefault(history.record_id, [])
            if len(bucket) < 20:
                bucket.append(history)
    return JsonResponse({
        "items": [
            _serialize_attendance_abnormal_record(
                item,
                can_review=_attendance_abnormal_review_actor(request, visitor_user_id, item)["canReview"],
                can_remark=_attendance_abnormal_can_remark(request, visitor_user_id, item),
                histories=histories_by_record_id.get(item.id, []),
            )
            for item in records
        ],
        "source": "database",
    })


@require_GET
def crm_visit_attendance_abnormal_summary(request):
    from .attendance_management import no_attendance_user_ids
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    finalize_locked_attendance_abnormal_records()

    month = _str(request.GET, "month").strip()
    raw_user_ids = []
    raw_user_ids.extend(request.GET.getlist("userIds"))
    raw_user_ids.extend(request.GET.getlist("userIds[]"))
    raw_user_ids.extend(str(_str(request.GET, "userIds")).split(","))
    user_ids = []
    seen_user_ids = set()
    for value in raw_user_ids:
        user_id = str(value or "").strip()
        if not user_id or user_id in seen_user_ids:
            continue
        seen_user_ids.add(user_id)
        user_ids.append(user_id)
    if not month:
        return JsonResponse({"error": "缺少 month"}, status=400)
    crm_salesperson_user_ids = _crm_enabled_salesperson_user_ids()
    user_ids = [user_id for user_id in user_ids if user_id in crm_salesperson_user_ids]
    context = _crm_request_context(request)
    if not context["can_view_all_visits"]:
        accessible_user_ids = set(context["accessible_user_ids"])
        user_ids = [user_id for user_id in user_ids if user_id in accessible_user_ids]
    if not user_ids:
        return JsonResponse({"items": [], "source": "database"})
    try:
        first_day = datetime.strptime(f"{month}-01", "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({"error": "month 必须为 YYYY-MM"}, status=400)
    next_month = (first_day.replace(day=28) + timedelta(days=4)).replace(day=1)
    last_day = next_month - timedelta(days=1)
    exempt_ids = no_attendance_user_ids(user_ids, first_day.year, first_day.month)
    employees_by_id = Employee.objects.in_bulk(user_ids, field_name="user_id")
    effective_first_day_by_user = {
        user_id: _attendance_effective_first_day(first_day, employees_by_id.get(user_id))
        for user_id in user_ids
    }
    system_counts = {}
    pending_counts = {}
    confirmed_abnormal_counts = {}
    for record in CrmAttendanceAbnormalRecord.objects.filter(
        employee_id__in=[user_id for user_id in user_ids if user_id not in exempt_ids],
        abnormal_date__gte=first_day,
        abnormal_date__lte=last_day,
        is_abnormal=True,
    ).only("employee_id", "abnormal_date", "review_status"):
        user_id = str(record.employee_id or "").strip()
        if record.abnormal_date < effective_first_day_by_user.get(user_id, first_day):
            continue
        system_counts[user_id] = system_counts.get(user_id, 0) + 1
        review_status = str(record.review_status or CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING)
        if review_status == CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING:
            pending_counts[user_id] = pending_counts.get(user_id, 0) + 1
        if review_status == CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_ABNORMAL:
            confirmed_abnormal_counts[user_id] = confirmed_abnormal_counts.get(user_id, 0) + 1
    return JsonResponse({
        "items": [
            {
                "userId": user_id,
                "noAttendance": user_id in exempt_ids,
                "count": system_counts.get(user_id, 0),
                "systemCount": system_counts.get(user_id, 0),
                "pendingCount": pending_counts.get(user_id, 0),
                "confirmedAbnormalCount": confirmed_abnormal_counts.get(user_id, 0),
            }
            for user_id in user_ids
        ],
        "source": "database",
        "errors": {},
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_visit_sync_today_attendance(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    context = _crm_request_context(request)
    if request.method == "POST" and not (context["is_admin"] or context["has_attendance_permission"]):
        return JsonResponse({"error": "只有考勤管理员可以触发全量考勤同步"}, status=403)

    today = timezone.localdate()
    today_text = today.strftime("%Y-%m-%d")
    cooldown_key = f"crm:attendance:sync_today:cooldown:{today_text}"
    running_key = f"crm:attendance:sync_today:running:{today_text}"
    cooldown_seconds = max(60, CRM_TODAY_ATTENDANCE_SYNC_COOLDOWN)
    cached_cooldown = _cache_get(cooldown_key)
    running_started = str(time.time())
    running_cached = _cache_get(running_key)

    if request.method == "GET":
        if running_cached:
            cached_state = _attendance_sync_state_from_cache(cached_cooldown, cooldown_seconds)
            running_state = _attendance_sync_state_from_running_key(running_cached, cooldown_seconds)
            return JsonResponse({
                "ok": True,
                "status": "running",
                "date": today_text,
                "cooldownSeconds": cooldown_seconds,
                **(cached_state or running_state),
            })
        if cached_cooldown:
            return JsonResponse({
                "ok": True,
                "status": "throttled",
                "date": today_text,
                "cooldownSeconds": cooldown_seconds,
                **_attendance_sync_state_from_cache(cached_cooldown, cooldown_seconds),
            })
        return JsonResponse({
            "ok": True,
            "status": "idle",
            "date": today_text,
            "cooldownSeconds": cooldown_seconds,
            "triggeredAt": "",
            "remainingSeconds": 0,
        })

    if not _cache_add(running_key, running_started, ttl=120):
        running_cached = _cache_get(running_key)
        return JsonResponse({
            "ok": True,
            "status": "running",
            "date": today_text,
            "cooldownSeconds": cooldown_seconds,
            **(
                _attendance_sync_state_from_cache(cached_cooldown, cooldown_seconds)
                or _attendance_sync_state_from_running_key(running_cached, cooldown_seconds)
            ),
        })
    if cached_cooldown:
        _cache_delete(running_key)
        return JsonResponse({
            "ok": True,
            "status": "throttled",
            "date": today_text,
            "cooldownSeconds": cooldown_seconds,
            **_attendance_sync_state_from_cache(cached_cooldown, cooldown_seconds),
        })

    acquired = _CRM_TODAY_ATTENDANCE_SYNC_LOCK.acquire(blocking=False)
    if not acquired:
        _cache_delete(running_key)
        return JsonResponse({
            "ok": True,
            "status": "running",
            "date": today_text,
            "cooldownSeconds": cooldown_seconds,
            **_attendance_sync_state_from_cache(cached_cooldown, cooldown_seconds),
        })
    try:
        triggered_at = timezone.now().isoformat()
        _cache_set(cooldown_key, json.dumps({
            "triggeredAt": triggered_at,
            "date": today_text,
        }, ensure_ascii=False), ttl=cooldown_seconds)
        result = _run_today_attendance_and_leave_sync(today)
        return JsonResponse({
            "ok": True,
            "status": "synced",
            "cooldownSeconds": cooldown_seconds,
            "triggeredAt": triggered_at,
            "remainingSeconds": cooldown_seconds,
            **result,
        })
    except Exception as exc:
        return JsonResponse({
            "ok": False,
            "status": "failed",
            "date": today_text,
            "error": str(exc),
        }, status=500)
    finally:
        _cache_delete(running_key)
        _CRM_TODAY_ATTENDANCE_SYNC_LOCK.release()


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_visit_sync_user_today_attendance(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied

    data = _body(request) if request.method == "POST" else {}
    visitor_user_id = _str(data, "visitorUserId", _str(request.GET, "visitorUserId")).strip()
    if not visitor_user_id:
        return JsonResponse({"error": "缺少 visitorUserId"}, status=400)
    if not _can_view_attendance_for_user(request, visitor_user_id):
        return _crm_record_forbidden()
    context = _crm_request_context(request)
    current_user_id = str(context.get("user_id") or "").strip()
    if request.method == "POST" and not (
        context["is_admin"]
        or context["has_attendance_permission"]
        or visitor_user_id == current_user_id
    ):
        return JsonResponse({"error": "只能同步自己的考勤"}, status=403)

    today = timezone.localdate()
    today_text = today.strftime("%Y-%m-%d")
    cooldown_seconds = max(60, CRM_USER_TODAY_ATTENDANCE_SYNC_COOLDOWN)
    cooldown_key = f"crm:attendance:sync_user_today:cooldown:{today_text}:{visitor_user_id}"
    running_key = f"crm:attendance:sync_user_today:running:{today_text}:{visitor_user_id}"
    done_key = f"crm:attendance:sync_user_today:done:{today_text}:{visitor_user_id}"
    cached_cooldown = _cache_get(cooldown_key)
    running_cached = _cache_get(running_key)
    done_cached = _cache_get(done_key)

    if request.method == "GET":
        if running_cached:
            cached_state = _attendance_sync_state_from_cache(cached_cooldown, cooldown_seconds)
            running_state = _attendance_sync_state_from_running_key(running_cached, cooldown_seconds)
            return JsonResponse({
                "ok": True,
                "status": "running",
                "date": today_text,
                "userId": visitor_user_id,
                "cooldownSeconds": cooldown_seconds,
                **(cached_state or running_state),
            })
        if done_cached:
            done_payload = _attendance_sync_payload_from_cache(done_cached, cooldown_seconds)
            return JsonResponse({
                "ok": done_payload.get("status") != "failed",
                "date": today_text,
                "userId": visitor_user_id,
                "cooldownSeconds": cooldown_seconds,
                **done_payload,
            })
        if cached_cooldown:
            return JsonResponse({
                "ok": True,
                "status": "throttled",
                "date": today_text,
                "userId": visitor_user_id,
                "cooldownSeconds": cooldown_seconds,
                **_attendance_sync_state_from_cache(cached_cooldown, cooldown_seconds),
            })
        return JsonResponse({
            "ok": True,
            "status": "idle",
            "date": today_text,
            "userId": visitor_user_id,
            "cooldownSeconds": cooldown_seconds,
            "triggeredAt": "",
            "remainingSeconds": 0,
        })

    if running_cached:
        cached_state = _attendance_sync_state_from_cache(cached_cooldown, cooldown_seconds)
        running_state = _attendance_sync_state_from_running_key(running_cached, cooldown_seconds)
        return JsonResponse({
            "ok": True,
            "status": "running",
            "date": today_text,
            "userId": visitor_user_id,
            "cooldownSeconds": cooldown_seconds,
            **(cached_state or running_state),
        })
    if cached_cooldown:
        return JsonResponse({
            "ok": True,
            "status": "throttled",
            "date": today_text,
            "userId": visitor_user_id,
            "cooldownSeconds": cooldown_seconds,
            **_attendance_sync_state_from_cache(cached_cooldown, cooldown_seconds),
        })

    running_started = str(time.time())
    if not _cache_add(running_key, running_started, ttl=120):
        running_cached = _cache_get(running_key)
        return JsonResponse({
            "ok": True,
            "status": "running",
            "date": today_text,
            "userId": visitor_user_id,
            "cooldownSeconds": cooldown_seconds,
            **_attendance_sync_state_from_running_key(running_cached, cooldown_seconds),
        })

    triggered_at = timezone.now().isoformat()
    _cache_delete(done_key)
    _cache_set(cooldown_key, json.dumps({
        "triggeredAt": triggered_at,
        "date": today_text,
        "userId": visitor_user_id,
    }, ensure_ascii=False), ttl=cooldown_seconds)
    try:
        result = _run_user_today_attendance_and_leave_sync(today, visitor_user_id)
        done_payload = {
            "status": "synced",
            "triggeredAt": triggered_at,
            "completedAt": timezone.now().isoformat(),
            **result,
        }
        _cache_set(done_key, json.dumps(done_payload, ensure_ascii=False), ttl=cooldown_seconds)
        return JsonResponse({
            "ok": True,
            "status": "synced",
            "date": today_text,
            "userId": visitor_user_id,
            "cooldownSeconds": cooldown_seconds,
            "remainingSeconds": cooldown_seconds,
            **done_payload,
        })
    except Exception as exc:
        failed_payload = {
            "status": "failed",
            "triggeredAt": triggered_at,
            "completedAt": timezone.now().isoformat(),
            "error": str(exc),
        }
        _cache_set(done_key, json.dumps(failed_payload, ensure_ascii=False), ttl=cooldown_seconds)
        return JsonResponse({"ok": False, **failed_payload}, status=500)
    finally:
        _cache_delete(running_key)


@require_GET
def crm_visit_non_workdays(request):
    from .attendance_management import no_attendance_user_ids
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    if "visitorUserIds" in request.GET:
        from .attendance_schedule import batch_non_workdays
        return batch_non_workdays(request)
    visitor_user_id = _str(request.GET, "visitorUserId").strip()
    month = _str(request.GET, "month").strip()
    if not visitor_user_id or not month:
        return JsonResponse({"error": "缺少 visitorUserId 或 month"}, status=400)
    if not _can_view_attendance_for_user(request, visitor_user_id):
        return _crm_record_forbidden()
    try:
        first_day = datetime.strptime(f"{month}-01", "%Y-%m-%d").date()
    except ValueError:
        return JsonResponse({"error": "month 必须为 YYYY-MM"}, status=400)
    next_month = (first_day.replace(day=28) + timedelta(days=4)).replace(day=1)
    last_day = next_month - timedelta(days=1)
    if visitor_user_id in no_attendance_user_ids([visitor_user_id], first_day.year, first_day.month):
        return JsonResponse({"items": [], "abnormalItems": [],
                             "attendanceItems": _calendar_attendance_duration_items(visitor_user_id, first_day, last_day), "leaveItems": [],
                             "noAttendance": True, "source": "attendance_settings"})
    employee = Employee.objects.filter(user_id=visitor_user_id).only("user_id", "create_time").first()
    effective_first_day = _attendance_effective_first_day(first_day, employee)
    result_cache_key = f"crm:attendance:calendar:v9:{visitor_user_id}:{month}:{effective_first_day.isoformat()}"
    cached_result = _cache_get(result_cache_key)
    if cached_result:
        try:
            return JsonResponse(json.loads(cached_result))
        except (TypeError, ValueError):
            pass

    try:
        rest_days, scheduled_days = _calendar_rest_days_for_user_month(visitor_user_id, month, first_day, last_day)
        items = sorted(rest_days)
        attendance_items = _cached_calendar_attendance_duration_items(visitor_user_id, month, first_day, last_day)
        leave_items = _cached_calendar_leave_duration_items(visitor_user_id, month, first_day, last_day, rest_days)
        abnormal_items = _calendar_attendance_abnormal_dates(
            visitor_user_id,
            first_day,
            last_day,
            next_month,
            rest_days,
            attendance_items,
            leave_items,
            effective_first_day,
        )
        abnormal_item_dates = set(abnormal_items)
        abnormal_records_by_date = {
            item.abnormal_date.isoformat(): item
            for item in CrmAttendanceAbnormalRecord.objects.filter(
                employee_id=visitor_user_id,
                abnormal_date__gte=effective_first_day,
                abnormal_date__lte=last_day,
            ).only(
                "abnormal_date",
                "is_abnormal",
                "review_status",
                "remark",
                "reviewed_by",
                "reviewed_by_name",
                "reviewed_at",
                "reviewer_role",
                "reviewer_level",
                "updated_at",
            )
        }
        effective_abnormal_dates = set()
        for date_text in abnormal_item_dates:
            record = abnormal_records_by_date.get(date_text)
            if record is not None and record.review_status == CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_NORMAL:
                continue
            effective_abnormal_dates.add(date_text)
        for date_text, record in abnormal_records_by_date.items():
            if record.review_status == CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_ABNORMAL:
                effective_abnormal_dates.add(date_text)
        calendar_abnormal_dates = set(abnormal_item_dates) | {
            date_text
            for date_text, record in abnormal_records_by_date.items()
            if record.review_status == CrmAttendanceAbnormalRecord.REVIEW_STATUS_CONFIRMED_ABNORMAL
        }
        sorted_abnormal_items = sorted(calendar_abnormal_dates)
        result = {
            "items": items,
            "abnormalItems": [
                {
                    "date": date_text,
                    "remark": abnormal_records_by_date.get(date_text).remark if abnormal_records_by_date.get(date_text) else "",
                    "systemIsAbnormal": date_text in abnormal_item_dates,
                    "effectiveAbnormal": date_text in effective_abnormal_dates,
                    "reviewStatus": (
                        abnormal_records_by_date.get(date_text).review_status
                        if abnormal_records_by_date.get(date_text)
                        else CrmAttendanceAbnormalRecord.REVIEW_STATUS_PENDING
                    ),
                }
                for date_text in sorted_abnormal_items
            ],
            "attendanceItems": attendance_items,
            "leaveItems": leave_items,
            "source": "dingtalk",
        }
        _cache_set(
            result_cache_key,
            json.dumps(result, ensure_ascii=False, separators=(",", ":")),
            ttl=CRM_ATTENDANCE_CALENDAR_CACHE_TTL,
        )
        return JsonResponse(result)
    except DingTalkAPIError as exc:
        return JsonResponse({
            "items": [],
            "abnormalItems": [],
            "attendanceItems": [],
            "leaveItems": [],
            "source": "dingtalk",
            "error": str(exc),
            "detail": exc.detail if isinstance(exc.detail, dict) else None,
        })


from .customer_categories import (
    UNCLASSIFIED_NAME, is_unclassified_category, protect_unclassified_categories,
    unclassified_category_id,
)


DEFAULT_CRM_CUSTOMER_CATEGORIES = [
    {
        "id": "cat-school",
        "name": "学校",
        "children": [
            ("cat-school-undergraduate", "本科院校"),
            ("cat-school-vocational-college", "高职"),
            ("cat-school-open-university", "开放大学"),
            ("cat-school-senior-university", "老年大学"),
            ("cat-school-party-school", "党校"),
            ("cat-school-technician-college", "技师学院"),
            ("cat-school-technical-school", "技工学校"),
            ("cat-school-secondary-vocational", "中职学校"),
            ("cat-school-special-education", "特殊教育学校"),
            ("cat-school-specialized", "专门学校"),
            ("cat-school-youth-palace", "少年宫"),
            ("cat-school-senior-high", "普通高中"),
            ("cat-school-junior-high", "初级中学"),
            ("cat-school-primary", "小学"),
            ("cat-school-preschool", "幼儿园"),
        ],
    },
    {
        "id": "cat-dealer",
        "name": "经销商",
        "children": [
            ("cat-dealer-core", "核心经销商"),
            ("cat-dealer-important", "重要经销商"),
            ("cat-dealer-ordinary", "普通经销商"),
        ],
    },
    {
        "id": "cat-management-department",
        "name": "管理部门",
        "children": [
            ("cat-management-ministry", "教育部"),
            ("cat-management-province", "教育厅"),
            ("cat-terminal-bureau", "教育局"),
            ("cat-management-equipment-center", "装备中心"),
            ("cat-management-street", "街道"),
            ("cat-management-human-resources", "人社部门"),
            ("cat-management-party-school", "党校管理部门"),
            ("cat-management-youth-palace", "少年宫管理部门"),
            ("cat-management-senior-university", "老年大学管理部门"),
        ],
    },
    {
        "id": "cat-terminal",
        "name": "大客户",
        "children": [
            ("cat-terminal-school", "运营商"),
            ("cat-terminal-state-owned", "大国企"),
            ("cat-terminal-strategic-partner", "战略合作企业"),
            ("cat-terminal-custom-partner", "定制合作企业"),
            ("cat-terminal-foreign-trade", "外贸客户"),
        ],
    },
    {
        "id": "cat-channel",
        "name": "友商",
        "children": [
            ("cat-channel-dealer", "强用户友商"),
            ("cat-channel-integrator", "弱用户友商"),
        ],
    },
]


for _category_root in DEFAULT_CRM_CUSTOMER_CATEGORIES:
    _category_root["children"].append((unclassified_category_id(_category_root["id"]), UNCLASSIFIED_NAME))


DEFAULT_CRM_CUSTOMER_CATEGORY_DESCRIPTIONS = {
    "cat-school-vocational-college": "高等职业院校 / 大专",
    "cat-school-open-university": "原电大",
    "cat-school-party-school": "行政学院",
    "cat-school-technical-school": "技校",
    "cat-school-secondary-vocational": "中专、职业中专、职高",
    "cat-school-special-education": "盲校、聋校、培智学校",
    "cat-school-specialized": "原工读学校",
    "cat-school-youth-palace": "青少年活动中心",
    "cat-school-senior-high": "普高",
    "cat-school-junior-high": "初中",
    "cat-school-preschool": "学前教育",
}


def _ensure_default_customer_categories() -> None:
    if CrmCustomerCategory.objects.exists():
        return
    with transaction.atomic():
        for root_index, root in enumerate(DEFAULT_CRM_CUSTOMER_CATEGORIES):
            parent, _ = CrmCustomerCategory.objects.get_or_create(
                category_id=root["id"],
                defaults={
                    "name": root["name"],
                    "sort_order": root_index,
                    "created_by": "system",
                    "updated_by": "system",
                },
            )
            for child_index, (child_id, child_name) in enumerate(root["children"]):
                CrmCustomerCategory.objects.get_or_create(
                    category_id=child_id,
                    defaults={
                        "name": child_name,
                        "description": DEFAULT_CRM_CUSTOMER_CATEGORY_DESCRIPTIONS.get(child_id, ""),
                        "parent": parent,
                        "sort_order": child_index,
                        "created_by": "system",
                        "updated_by": "system",
                    },
                )


def _customer_category_count_maps() -> tuple[dict[str, int], dict[str, int]]:
    level1_counts = {
        str(row["category_level1_id"] or ""): int(row["count"] or 0)
        for row in CrmCustomer.objects.filter(deleted_at__isnull=True).exclude(category_level1_id="").values("category_level1_id").annotate(count=Count("customer_id"))
    }
    level2_counts = {
        str(row["category_level2_id"] or ""): int(row["count"] or 0)
        for row in CrmCustomer.objects.filter(deleted_at__isnull=True).exclude(category_level2_id="").values("category_level2_id").annotate(count=Count("customer_id"))
    }
    return level1_counts, level2_counts


def _serialize_customer_category(
    item: CrmCustomerCategory,
    children_by_parent: dict[str, list[CrmCustomerCategory]],
    level1_counts: dict[str, int],
    level2_counts: dict[str, int],
) -> dict:
    children = children_by_parent.get(str(item.category_id), [])
    return {
        "id": item.category_id,
        "name": item.name,
        "description": item.description,
        "parentId": str(item.parent_id or ""),
        "sortOrder": int(item.sort_order or 0),
        "customerCount": int(level1_counts.get(str(item.category_id), 0)),
        "children": [
            {
                "id": child.category_id,
                "name": child.name,
                "description": child.description,
                "parentId": str(child.parent_id or ""),
                "sortOrder": int(child.sort_order or 0),
                "customerCount": int(level2_counts.get(str(child.category_id), 0)),
                "isSystem": is_unclassified_category(child.pk, child.name, item.pk),
                "selectableForNew": not is_unclassified_category(child.pk, child.name, item.pk),
                "children": [],
                "createdAt": child.created_at.isoformat() if child.created_at else "",
                "updatedAt": child.updated_at.isoformat() if child.updated_at else "",
            }
            for child in children
        ],
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
    }


def _customer_category_tree_payload() -> list[dict]:
    rows = list(CrmCustomerCategory.objects.all().order_by("parent_id", "sort_order", "created_at", "category_id"))
    level1_counts, level2_counts = _customer_category_count_maps()
    children_by_parent: dict[str, list[CrmCustomerCategory]] = {}
    roots = []
    for item in rows:
        parent_id = str(item.parent_id or "")
        if not parent_id:
            roots.append(item)
            continue
        children_by_parent.setdefault(parent_id, []).append(item)
    roots.sort(key=lambda item: (int(item.sort_order or 0), item.created_at or timezone.now(), item.category_id))
    return [_serialize_customer_category(item, children_by_parent, level1_counts, level2_counts) for item in roots]


def _normalize_customer_category_id(value, prefix: str, seen_ids: set[str]) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        normalized = _id(prefix)
    if len(normalized) > 64:
        raise ValueError("分类ID长度不能超过64个字符")
    if normalized in seen_ids:
        raise ValueError("分类ID重复")
    seen_ids.add(normalized)
    return normalized


def _normalize_customer_category_payload(items) -> list[dict]:
    if not isinstance(items, list):
        raise ValueError("分类数据格式错误")
    seen_ids: set[str] = set()
    root_names: set[str] = set()
    normalized_items = []
    for index, raw_item in enumerate(items):
        if not isinstance(raw_item, dict):
            raise ValueError("一级分类数据格式错误")
        name = str(raw_item.get("name") or "").strip()
        if not name:
            raise ValueError("一级分类名称不能为空")
        if len(name) > 128:
            raise ValueError("一级分类名称不能超过128个字符")
        if name in root_names:
            raise ValueError(f"一级分类名称重复：{name}")
        root_names.add(name)
        children = raw_item.get("children", [])
        if not isinstance(children, list):
            raise ValueError(f"一级分类「{name}」的二级分类数据格式错误")
        child_names: set[str] = set()
        normalized_children = []
        for child_index, raw_child in enumerate(children):
            if not isinstance(raw_child, dict):
                raise ValueError("二级分类数据格式错误")
            child_name = str(raw_child.get("name") or "").strip()
            if not child_name:
                raise ValueError("二级分类名称不能为空")
            if len(child_name) > 128:
                raise ValueError("二级分类名称不能超过128个字符")
            if child_name in child_names:
                raise ValueError(f"二级分类名称重复：{child_name}")
            child_names.add(child_name)
            normalized_children.append({
                "id": _normalize_customer_category_id(raw_child.get("id") or raw_child.get("categoryId"), "cust-cat-child", seen_ids),
                "name": child_name,
                "description": str(raw_child.get("description") or "").strip()[:255] if "description" in raw_child else None,
                "sortOrder": child_index,
            })
        normalized_items.append({
            "id": _normalize_customer_category_id(raw_item.get("id") or raw_item.get("categoryId"), "cust-cat", seen_ids),
            "name": name,
            "description": str(raw_item.get("description") or "").strip()[:255] if "description" in raw_item else None,
            "sortOrder": index,
            "children": normalized_children,
        })
    return normalized_items


def _resolve_customer_category_fields(
    level1_id: str,
    level2_id: str,
    level1_name: str = "",
    level2_name: str = "",
) -> dict:
    normalized_level1_id = str(level1_id or "").strip()
    normalized_level2_id = str(level2_id or "").strip()
    normalized_level1_name = str(level1_name or "").strip()
    normalized_level2_name = str(level2_name or "").strip()
    level1 = None
    if normalized_level1_id:
        level1 = CrmCustomerCategory.objects.filter(
            category_id=normalized_level1_id,
            parent_id__isnull=True,
        ).first()
    if level1 is None and normalized_level1_name:
        level1 = CrmCustomerCategory.objects.filter(
            name=normalized_level1_name,
            parent_id__isnull=True,
        ).order_by("sort_order", "created_at", "category_id").first()
    if level1 is None:
        return {
            "category_level1_id": "",
            "category_level2_id": "",
            "category_level1": normalized_level1_name,
            "category_level2": normalized_level2_name,
        }

    level2 = None
    if normalized_level2_id:
        level2 = CrmCustomerCategory.objects.filter(
            category_id=normalized_level2_id,
            parent_id=level1.category_id,
        ).first()
    if level2 is None and normalized_level2_name:
        level2 = CrmCustomerCategory.objects.filter(
            name=normalized_level2_name,
            parent_id=level1.category_id,
        ).order_by("sort_order", "created_at", "category_id").first()
    return {
        "category_level1_id": level1.category_id,
        "category_level2_id": level2.category_id if level2 is not None else "",
        "category_level1": level1.name,
        "category_level2": level2.name if level2 is not None else normalized_level2_name,
    }


def _sync_customers_from_category_tree() -> None:
    categories = {
        category.category_id: category
        for category in CrmCustomerCategory.objects.all().only("category_id", "name", "parent_id")
    }
    updates = []
    rows = CrmCustomer.objects.exclude(category_level1_id="").only(
        "customer_id",
        "category_level1",
        "category_level2",
        "category_level1_id",
        "category_level2_id",
    )
    for customer in rows:
        level1_id = str(customer.category_level1_id or "")
        level2_id = str(customer.category_level2_id or "")
        level1 = categories.get(level1_id)
        level2 = categories.get(level2_id)
        if level1 is None or level1.parent_id:
            next_level1_id = ""
            next_level2_id = ""
            next_level1_name = customer.category_level1
            next_level2_name = customer.category_level2
        else:
            next_level1_id = level1.category_id
            next_level1_name = level1.name
            if level2 is not None and str(level2.parent_id or "") == str(level1.category_id):
                next_level2_id = level2.category_id
                next_level2_name = level2.name
            else:
                next_level2_id = ""
                next_level2_name = customer.category_level2
        if (
            customer.category_level1_id != next_level1_id
            or customer.category_level2_id != next_level2_id
            or customer.category_level1 != next_level1_name
            or customer.category_level2 != next_level2_name
        ):
            customer.category_level1_id = next_level1_id
            customer.category_level2_id = next_level2_id
            customer.category_level1 = next_level1_name
            customer.category_level2 = next_level2_name
            updates.append(customer)
    if updates:
        CrmCustomer.objects.bulk_update(
            updates,
            ["category_level1_id", "category_level2_id", "category_level1", "category_level2"],
        )


from .regions_api import crm_regions


def _crm_region_tree_payload():
    return get_region_snapshot().compatibility_tree()


@csrf_exempt
@require_http_methods(["GET", "POST"])
def crm_customer_categories(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        _ensure_default_customer_categories()
        revision = _configuration_revision_value(CRM_CONFIGURATION_CUSTOMER_CATEGORIES)
        return JsonResponse({
            "items": _customer_category_tree_payload(),
            "revision": revision,
        })
    if not _crm_request_context(request)["is_admin"]:
        return JsonResponse({"error": "当前账号不能修改客户分类"}, status=403)

    data = _body(request)
    try:
        items = _normalize_customer_category_payload(data.get("items"))
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    actor_user_id = _actor(request)
    incoming_ids = {
        row["id"]
        for row in items
    }
    for row in items:
        incoming_ids.update(child["id"] for child in row["children"])

    with transaction.atomic():
        revision_state, conflict = _lock_configuration_revision(
            data,
            CRM_CONFIGURATION_CUSTOMER_CATEGORIES,
            "客户分类",
        )
        if conflict is not None:
            return conflict
        try:
            items = protect_unclassified_categories(items, list(CrmCustomerCategory.objects.select_for_update()))
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        incoming_ids = {row["id"] for row in items}
        incoming_ids.update(child["id"] for row in items for child in row["children"])
        if incoming_ids:
            CrmCustomerCategory.objects.exclude(category_id__in=incoming_ids).delete()
        else:
            CrmCustomerCategory.objects.all().delete()
        existing = {
            item.category_id: item
            for item in CrmCustomerCategory.objects.filter(category_id__in=incoming_ids)
        }
        for row in items:
            item = existing.get(row["id"]) or CrmCustomerCategory(category_id=row["id"])
            item.name = row["name"]
            if row.get("description") is not None:
                item.description = row["description"]
            item.parent = None
            item.sort_order = row["sortOrder"]
            if not item.created_by:
                item.created_by = actor_user_id
            item.updated_by = actor_user_id
            item.save()
            existing[row["id"]] = item

        for row in items:
            parent = existing[row["id"]]
            for child in row["children"]:
                item = existing.get(child["id"]) or CrmCustomerCategory(category_id=child["id"])
                item.name = child["name"]
                if child.get("description") is not None:
                    item.description = child["description"]
                item.parent = parent
                item.sort_order = child["sortOrder"]
                if not item.created_by:
                    item.created_by = actor_user_id
                item.updated_by = actor_user_id
                item.save()
                existing[child["id"]] = item

        _sync_customers_from_category_tree()
        next_revision = _advance_configuration_revision(revision_state)

    _bump_customer_list_cache_version()
    return JsonResponse({
        "ok": True,
        "items": _customer_category_tree_payload(),
        "revision": next_revision,
    })


def _apply_customer(item: CrmCustomer, data: dict, request) -> CrmCustomer:
    before_personnel = personnel_snapshot(item)
    before_current = current_customer_personnel(item)
    if not item._state.adding:
        retain_customer_personnel(item, reason="编辑前保留原人员信息")
    # Keep the exact saved name when locked, including historical whitespace.
    if not item.business_info_locked:
        item.name = _str(data, "name", item.name).strip()
    for key, field in (
        ("taxNumber", "tax_number"), ("bankName", "bank_name"),
        ("bankAccount", "bank_account"), ("businessAddress", "business_address"),
        ("businessPhone", "business_phone"),
    ):
        current = getattr(item, field)
        value = _str(data, key, current).strip()
        if not item.business_info_locked or value != current.strip():
            setattr(item, field, value)
    item.industry = _str(data, "industry", item.industry)
    previous_category_fields = (
        item.category_level1_id,
        item.category_level2_id,
        item.category_level1,
        item.category_level2,
    )
    requested_category_fields = (
        _str(data, "categoryLevel1Id", item.category_level1_id),
        _str(data, "categoryLevel2Id", item.category_level2_id),
        _str(data, "categoryLevel1", item.category_level1),
        _str(data, "categoryLevel2", item.category_level2),
    )
    if item._state.adding or requested_category_fields != previous_category_fields:
        category_fields = _resolve_customer_category_fields(*requested_category_fields)
    else:
        category_fields = {
            "category_level1_id": item.category_level1_id,
            "category_level2_id": item.category_level2_id,
            "category_level1": item.category_level1,
            "category_level2": item.category_level2,
        }
    item.category_level1_id = category_fields["category_level1_id"]
    item.category_level2_id = category_fields["category_level2_id"]
    item.category_level1 = category_fields["category_level1"]
    item.category_level2 = category_fields["category_level2"]
    from .country_directory import bind_customer_country, get_country_snapshot
    item.address_scope = _str(data, "addressScope", item.address_scope)
    item.country_code = _str(data, "countryCode", item.country_code)
    if item.address_scope == "overseas":
        get_country_snapshot()
    bind_customer_country(item)
    region_values = tuple(_str(data, key, getattr(item, key)) for key in ("province", "city", "district")) if item.address_scope == "domestic" else ("", "", "")
    previous_regions = (item.province, item.city, item.district)
    if region_values[:2] != previous_regions[:2] and "district" not in data:
        region_values = (*region_values[:2], "")
    # Old unresolved values can remain when editing unrelated information.
    if item._state.adding or region_values != previous_regions:
        region_values = normalize_region_names(*region_values, strict=True)
    item.province, item.city, item.district = region_values
    item.address = _str(data, "address", item.address)
    item.contact = _str(data, "contact", item.contact)
    item.phone = _str(data, "phone", item.phone)
    item.level = _str(data, "level", item.level)
    item.remark = _str(data, "remark", item.remark)
    item.follow_status = _str(data, "followStatus", item.follow_status)
    item.last_follow_time = _str(data, "lastFollowTime", item.last_follow_time)
    owner_user_id = _str(data, "ownerUserId", item.owner_user_id).strip()
    owner_name = _str(data, "owner", item.owner).strip()
    owner_employee = _resolve_employee(owner_user_id, owner_name)
    if before_personnel["owner_user_id"] and not before_current["ownerUserId"] and not owner_user_id and not owner_name:
        # A hidden, pending owner is not an instruction to release the customer
        # into the public pool. Keep that assignment until a valid handover.
        owner_user_id = before_personnel["owner_user_id"]
        owner_name = before_personnel["owner"]
    item.owner_user_id = str(owner_employee.user_id) if owner_employee is not None else owner_user_id
    item.owner = str(owner_employee.name) if owner_employee is not None else owner_name

    participant_names, participant_user_ids = _resolve_participant_identity(
        data.get("participants", item.participants),
        data.get("participantUserIds", item.participant_user_ids),
    )
    item.participants = participant_names
    item.participant_user_ids = participant_user_ids
    if hasattr(item, "_current_personnel"):
        del item._current_personnel
    item.location = _dict(data.get("location", item.location)) if item.address_scope == "domestic" else {}
    if not item.created_by:
        item.created_by = _actor(request)
    return item


def _validate_customer_category_required(item: CrmCustomer, previous_category_fields=None):
    current_category_fields = (
        item.category_level1_id,
        item.category_level2_id,
        item.category_level1,
        item.category_level2,
    )
    if (
        previous_category_fields is not None
        and current_category_fields == previous_category_fields
        and str(item.category_level1 or "").strip()
        and str(item.category_level2 or "").strip()
    ):
        return None
    missing = []
    if not str(item.category_level1_id or "").strip():
        missing.append("客户一级分类")
    if not str(item.category_level2_id or "").strip():
        missing.append("客户二级分类")
    if missing:
        return JsonResponse({"error": f"{'、'.join(missing)}不能为空"}, status=400)
    if is_unclassified_category(item.category_level2_id, item.category_level2, item.category_level1_id):
        return JsonResponse({"error": "请选择明确的客户二级分类，未分类仅用于历史客户整理"}, status=400)
    return None


def _validate_customer_required_fields(item: CrmCustomer):
    missing = []
    if item.address_scope == "overseas":
        if not item.country_code or not item.country_name:
            missing.append("国家")
    else:
        if not str(item.province or "").strip():
            missing.append("省份")
        if not str(item.city or "").strip() and not _default_region_city(item.province):
            missing.append("城市")
    if missing:
        return JsonResponse({"error": f"{'、'.join(missing)}不能为空"}, status=400)
    for value, label in (
        (item.last_follow_time, "最后跟进时间"),
        (item.last_visit_date, "最后拜访日期"),
    ):
        if str(value or "").strip() and _parse_crm_datetime_text(value) is None:
            return JsonResponse({"error": f"{label}格式不正确"}, status=400)
    return _model_field_validation(item, "客户")


def _validate_visit_fields(item: CrmVisit) -> JsonResponse | None:
    start_time = _parse_crm_datetime_text(item.start_time)
    if start_time is None:
        return JsonResponse({"error": "拜访开始时间格式不正确"}, status=400)
    if str(item.end_time or "").strip():
        end_time = _parse_crm_datetime_text(item.end_time)
        if end_time is None:
            return JsonResponse({"error": "拜访结束时间格式不正确"}, status=400)
        if end_time <= start_time:
            return JsonResponse({"error": "拜访结束时间必须晚于开始时间"}, status=400)
    if len(_list(item.contacts)) > 100:
        return JsonResponse({"error": "拜访联系人最多100人"}, status=400)
    if len(_list(item.photos)) > 20:
        return JsonResponse({"error": "单次拜访最多上传20张照片"}, status=400)
    photo_error = next((photo.get("storeError") for photo in _list(item.photos)
                        if isinstance(photo, dict) and photo.get("storeError")), None)
    if photo_error:
        return JsonResponse({"error": photo_error}, status=400)
    return _model_field_validation(item, "拜访")


@csrf_exempt
@require_http_methods(["GET", "POST"])
def customers_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        include_deleted = _truthy_query_param(request.GET.get("includeDeleted"))
        only_deleted = _truthy_query_param(request.GET.get("onlyDeleted"))
        lite = _truthy_query_param(request.GET.get("lite"))
        paginated = request.GET.get("page") is not None or request.GET.get("pageSize") is not None
        ids_only = _truthy_query_param(request.GET.get("idsOnly"))
        options_only = _truthy_query_param(request.GET.get("optionsOnly"))
        include_meta = not _falsey_query_param(request.GET.get("includeMeta"))
        cache_key = str(request.GET.get("listCacheKey") or "").strip()
        page = _positive_int_query_param(request.GET.get("page"), 1, maximum=100_000)
        page_size = _positive_int_query_param(request.GET.get("pageSize"), 20, maximum=200)
        qs = CrmCustomer.objects.filter(merge_alias__isnull=True)
        if only_deleted:
            qs = qs.filter(deleted_at__isnull=False)
        elif not include_deleted:
            qs = qs.filter(deleted_at__isnull=True)
        qs = _filter_customer_management_queryset_for_crm(request, qs)
        qs = _apply_customer_ownership_filter(qs, request.GET)
        context = _crm_request_context(request)
        if options_only:
            option_type = str(request.GET.get("optionType") or "").strip()
            option_scope = str(request.GET.get("scope") or "").strip()
            filtered_qs = _apply_customer_list_filters(qs, request.GET)
            if option_type == "customerName":
                if _truthy_query_param(request.GET.get("duplicate")):
                    duplicate_items = _customer_name_duplicate_options(
                        request.GET.get("optionSearch") or request.GET.get("nameSearch") or request.GET.get("name") or "",
                        exclude_customer_id=request.GET.get("excludeCustomerId") or request.GET.get("excludeId") or "",
                        limit=_positive_int_query_param(request.GET.get("limit"), 5, maximum=10),
                        queryset=qs,
                    )
                    return JsonResponse({
                        "items": [],
                        "total": qs.exclude(name="").count(),
                        "filterOptions": {"customers": duplicate_items},
                        "crmDepartments": [] if not include_meta else _departments_payload(context["accessible_department_ids"]),
                        "enabledCrmDepartments": [] if not include_meta else _departments_payload(context["enabled_department_ids"]),
                        "crmEditableOwnerNames": [] if not include_meta else sorted(context["accessible_names"]),
                    })
                if option_scope == "all":
                    keyword = request.GET.get("optionSearch") or request.GET.get("nameSearch") or ""
                    return JsonResponse({
                        "items": [],
                        "total": qs.exclude(name="").count(),
                        "filterOptions": {
                            "customers": _customer_name_reference_options(
                                qs,
                                keyword,
                                limit=CUSTOMER_NAME_OPTION_LIMIT if keyword else 20,
                            ),
                        },
                        "crmDepartments": [] if not include_meta else _departments_payload(context["accessible_department_ids"]),
                        "enabledCrmDepartments": [] if not include_meta else _departments_payload(context["enabled_department_ids"]),
                        "crmEditableOwnerNames": [] if not include_meta else sorted(context["accessible_names"]),
                    })
                return JsonResponse({
                    "items": [],
                    "total": filtered_qs.count(),
                    "filterOptions": {
                        "customers": _customer_name_options(
                            filtered_qs,
                            request.GET.get("optionSearch") or request.GET.get("nameSearch") or "",
                        ),
                    },
                    "crmDepartments": [] if not include_meta else _departments_payload(context["accessible_department_ids"]),
                    "enabledCrmDepartments": [] if not include_meta else _departments_payload(context["enabled_department_ids"]),
                    "crmEditableOwnerNames": [] if not include_meta else sorted(context["accessible_names"]),
                })
            return JsonResponse({"items": [], "total": filtered_qs.count(), "filterOptions": {}})
        if paginated or ids_only:
            computed_cache_key = _customer_list_cache_key(
                request,
                request.GET,
                include_deleted=include_deleted,
                only_deleted=only_deleted,
            )
            if cache_key and cache_key != computed_cache_key:
                cache_key = ""
            cache_key = cache_key or computed_cache_key
            cached = _customer_cached_payload(cache_key)
            if cached is not None:
                cached_filter_options = cached.get("filterOptions") if isinstance(cached.get("filterOptions"), dict) else None
                meta_payload = {
                    "filterOptions": cached_filter_options or _customer_filter_options(
                        qs,
                        request,
                        selected_department=str(request.GET.get("department") or ""),
                    ),
                    "crmDepartments": _departments_payload(context["accessible_department_ids"]),
                    "enabledCrmDepartments": _departments_payload(context["enabled_department_ids"]),
                    "crmEditableOwnerNames": sorted(context["accessible_names"]),
                } if include_meta else None
                if ids_only:
                    return JsonResponse({
                        "ids": cached["ids"],
                        "total": int(cached.get("total") or len(cached["ids"])),
                        "summary": cached.get("summary") or None,
                        "filterOptions": meta_payload["filterOptions"] if meta_payload else None,
                        "listCacheKey": cache_key,
                        "cacheHit": True,
                        "crmDepartments": meta_payload["crmDepartments"] if meta_payload else [],
                        "enabledCrmDepartments": meta_payload["enabledCrmDepartments"] if meta_payload else [],
                        "crmEditableOwnerNames": meta_payload["crmEditableOwnerNames"] if meta_payload else [],
                    })
                return _customer_light_response(
                    request,
                    cache_key=cache_key,
                    cached=cached,
                    page=page,
                    page_size=page_size,
                    meta=meta_payload,
                )
            filtered_qs = _apply_customer_list_filters(qs, request.GET)
            ordered_ids = list(filtered_qs.order_by(*_customer_list_ordering(request.GET)).values_list("customer_id", flat=True))
            total = len(ordered_ids)
            summary = _customer_list_summary(filtered_qs)
            filter_options = _customer_filter_options(
                qs,
                request,
                selected_department=str(request.GET.get("department") or ""),
            ) if include_meta else None
            cached_payload = {
                "ids": ordered_ids,
                "total": total,
                "summary": summary,
            }
            _set_customer_cached_payload(cache_key, cached_payload)
            if ids_only:
                return JsonResponse({
                    "ids": ordered_ids,
                    "total": total,
                    "summary": summary,
                    "filterOptions": filter_options,
                    "listCacheKey": cache_key,
                    "cacheHit": False,
                    "crmDepartments": [] if not include_meta else _departments_payload(context["accessible_department_ids"]),
                    "enabledCrmDepartments": [] if not include_meta else _departments_payload(context["enabled_department_ids"]),
                    "crmEditableOwnerNames": [] if not include_meta else sorted(context["accessible_names"]),
                })
            start = (page - 1) * page_size
            end = start + page_size
            page_items = _customer_rows_by_ids_for_page(request, ordered_ids[start:end])
            _attach_crm_department_rows(page_items, lambda item: item.owner_user_id)
            category_map = _customer_category_map_for_items(page_items)
            return JsonResponse({
                "items": [serialize_customer_for_request(item, request, category_map) for item in page_items],
                "total": total,
                "page": page,
                "pageSize": page_size,
                "summary": summary,
                "filterOptions": filter_options,
                "listCacheKey": cache_key,
                "cacheHit": False,
                "crmDepartments": [] if not include_meta else _departments_payload(context["accessible_department_ids"]),
                "enabledCrmDepartments": [] if not include_meta else _departments_payload(context["enabled_department_ids"]),
                "crmEditableOwnerNames": [] if not include_meta else sorted(context["accessible_names"]),
            })
        reference = _truthy_query_param(request.GET.get("reference"))
        if reference:
            if request.GET.get("referenceScope") == "opportunity":
                qs = _filter_customer_queryset_for_crm(
                    request,
                    qs.filter(deleted_at__isnull=True),
                )
            limit = _positive_int_query_param(request.GET.get("limit"), 50, maximum=100)
            filtered_qs = _apply_customer_list_filters(qs, request.GET)
            rows = list(filtered_qs.only(*CUSTOMER_REFERENCE_ONLY_FIELDS).order_by("name", "customer_id")[:limit])
            _attach_crm_department_rows(rows, lambda item: item.owner_user_id)
            category_map = _customer_category_map_for_items(rows)
            return JsonResponse({
                "items": [serialize_customer_reference(item, category_map) for item in rows],
                "total": filtered_qs.count(),
                "crmDepartments": [] if not include_meta else _departments_payload(context["accessible_department_ids"]),
                "enabledCrmDepartments": [] if not include_meta else _departments_payload(context["enabled_department_ids"]),
                "crmEditableOwnerNames": [] if not include_meta else sorted(context["accessible_names"]),
            })
        rows = list(qs.annotate(registry_source=F("registry_profile__source")) if not lite else qs)
        _attach_crm_department_rows(rows, lambda item: item.owner_user_id)
        category_map = _customer_category_map_for_items(rows)
        serializer = (lambda item: serialize_customer_reference(item, category_map)) if lite else lambda item: serialize_customer_for_request(item, request, category_map)
        return JsonResponse({
            "items": [serializer(item) for item in rows],
            "crmDepartments": _departments_payload(context["accessible_department_ids"]),
            "enabledCrmDepartments": _departments_payload(context["enabled_department_ids"]),
            "crmEditableOwnerNames": sorted(context["accessible_names"]),
        })
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    data = _body(request)
    _ensure_default_customer_categories()
    customer_id = _str(data, "id") or _id("cust")
    if resolve_customer_id(customer_id) != customer_id:
        return JsonResponse({"error": "该客户编号已合并，请刷新后使用保留的客户", "code": "CUSTOMER_MERGED"}, status=409)
    item = CrmCustomer(customer_id=customer_id)
    _apply_customer(item, data, request)
    if not item.name:
        return JsonResponse({"error": "客户名称不能为空"}, status=400)
    denied_category = _validate_customer_category_required(item)
    if denied_category is not None:
        return denied_category
    denied_required = _validate_customer_required_fields(item)
    if denied_required is not None:
        return denied_required
    duplicate = _find_duplicate_customer_by_name(item.name)
    if duplicate is not None:
        return JsonResponse({"error": f"客户名称已存在：{duplicate.name}"}, status=400)
    denied_assignment = _validate_customer_assignment_identity(request, item)
    if denied_assignment is not None:
        return denied_assignment
    try:
        with transaction.atomic():
            item.save()
            _replace_customer_name_key(item)
            save_profile(item, data, request)
    except RegistryError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status)
    except IntegrityError:
        return JsonResponse({"error": "客户名称已存在"}, status=409)
    after = _customer_history_snapshot(item)
    _record_crm_history(
        request,
        CrmHistoryLog.MODULE_CUSTOMER,
        item.customer_id,
        item.name,
        "create",
        _history_summary(f"新增客户「{item.name}」", _history_create_lines(after, CUSTOMER_HISTORY_FIELDS)),
    )
    _bump_customer_list_cache_version()
    return JsonResponse({"item": {**serialize_customer_for_request(item, request), "registryProfile": serialize_profile(item)}}, status=201)


@csrf_exempt
@require_http_methods(["GET", "POST", "DELETE"])
@transaction.atomic
def customer_item(request, customer_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    original_customer_id = customer_id
    customer_id = resolve_customer_id(customer_id)
    customer_queryset = _filter_customer_management_queryset_for_crm(
        request,
        CrmCustomer.objects.filter(customer_id=customer_id),
    )
    if request.method != "GET":
        # Lock the base rows, not the DISTINCT permission query (PostgreSQL
        # forbids FOR UPDATE with DISTINCT). Recheck editing rights below.
        customer_queryset = CrmCustomer.objects.select_for_update().filter(pk__in=customer_queryset.values("pk"))
    item = customer_queryset.first()
    if item is None:
        return JsonResponse({"error": "客户不存在"}, status=404)
    if original_customer_id != customer_id and request.method != "GET":
        return JsonResponse({"error": "该客户已合并，请刷新后编辑保留的客户", "code": "CUSTOMER_MERGED", "customerId": customer_id}, status=409)
    if request.method == "GET":
        return JsonResponse({"item": {**serialize_customer_for_request(item, request), "registryProfile": serialize_profile(item)}})
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    if request.method == "DELETE":
        if not _can_edit_customer(request, item):
            return _crm_record_forbidden()
        before = _customer_history_snapshot(item)
        item.deleted_at = timezone.now()
        with transaction.atomic():
            item.save(update_fields=["deleted_at", "updated_at"])
            CrmCustomerNameKey.objects.filter(customer_id=item.customer_id).delete()
        after = _customer_history_snapshot(item)
        _record_crm_history(
            request,
            CrmHistoryLog.MODULE_CUSTOMER,
            item.customer_id,
            item.name,
            "delete",
            _history_summary(f"删除客户「{item.name}」", _history_diff_lines(before, after, CUSTOMER_HISTORY_FIELDS)),
        )
        _bump_customer_list_cache_version()
        return JsonResponse({"item": serialize_customer_for_request(item, request)})
    data = _body(request)
    if data.get("locationOnly") is True:
        return _update_customer_map_location(request, item, data)
    _ensure_default_customer_categories()
    if data.get("categoryOnly") is True:
        if not _can_edit_customer(request, item):
            return _crm_record_forbidden()
        if not str(data.get("updatedAt") or "").strip():
            return JsonResponse({"error": "请刷新客户列表后重试"}, status=400)
        conflict = _record_revision_conflict(data, item, "客户")
        if conflict is not None:
            return conflict
        before = _customer_history_snapshot(item)
        category_fields = _resolve_customer_category_fields(
            data.get("categoryLevel1Id"), data.get("categoryLevel2Id"),
        )
        for field, value in category_fields.items():
            setattr(item, field, value)
        denied_category = _validate_customer_category_required(item)
        if denied_category is not None:
            return denied_category
        item.save(update_fields=[*category_fields, "updated_at"])
        after = _customer_history_snapshot(item)
        _record_crm_history(
            request, CrmHistoryLog.MODULE_CUSTOMER, item.customer_id, item.name, "update",
            _history_summary(f"编辑客户「{item.name}」分类", _history_diff_lines(before, after, CUSTOMER_HISTORY_FIELDS)),
        )
        _bump_crm_default_cache_versions()
        return JsonResponse({"item": serialize_customer_for_request(item, request)})
    conflict = _record_revision_conflict(data, item, "客户")
    if conflict is not None:
        return conflict
    is_restore = data.get("restore") is True and item.deleted_at is not None
    before = _customer_history_snapshot(item)
    previous_category_fields = (
        item.category_level1_id,
        item.category_level2_id,
        item.category_level1,
        item.category_level2,
    )
    before_personnel = personnel_snapshot(item)
    can_edit_owner = _can_edit_customer_owner(request, item)
    if not _can_edit_customer(request, item):
        return _crm_record_forbidden()
    if data.get("restore") is True:
        item.deleted_at = None
    business_info_only = data.get("businessInfoOnly") is True
    try:
        assert_business_info_unchanged(item, data)
    except RegistryError as exc:
        return JsonResponse({"error": str(exc), "code": getattr(exc, "code", "")}, status=exc.status)
    _apply_customer(item, data, request)
    if not can_edit_owner:
        _preserve_customer_owner_fields_for_participant(request, item, before, can_edit_owner=can_edit_owner)
    else:
        _merge_customer_owner_change_participants(item, before, data.get("removedParticipantUserIds"))
    if not item.name:
        return JsonResponse({"error": "客户名称不能为空"}, status=400)
    if not business_info_only:
        denied_category = _validate_customer_category_required(item, previous_category_fields)
        if denied_category is not None:
            return denied_category
        denied_required = _validate_customer_required_fields(item)
        if denied_required is not None:
            return denied_required
    else:
        scope_changed = before["addressScope"] != ("国外" if item.address_scope == "overseas" else "国内")
        denied_model = _validate_customer_required_fields(item) if scope_changed else _model_field_validation(item, "客户")
        if denied_model is not None:
            return denied_model
    duplicate = _find_duplicate_customer_by_name(item.name, item.customer_id)
    if duplicate is not None:
        return JsonResponse({"error": f"客户名称已存在：{duplicate.name}"}, status=400)
    if can_edit_owner and not (
        item.owner_user_id == before.get("ownerUserId")
        and item.owner_user_id
        and not current_customer_personnel(item)["ownerUserId"]
    ):
        denied_assignment = _validate_customer_assignment_identity(request, item)
        if denied_assignment is not None:
            return denied_assignment
    if not _can_edit_customer(request, item):
        return _crm_record_forbidden()
    try:
        with transaction.atomic():
            retain_customer_personnel(item, previous=before_personnel, reason="客户人员变更")
            item.save()
            _replace_customer_name_key(item)
            save_profile(item, data, request, previous_name=before["name"])
            if before["name"] != item.name:
                from .customer_names import sync_customer_references
                sync_customer_references(item)
    except RegistryError as exc:
        return JsonResponse({"error": str(exc)}, status=exc.status)
    except IntegrityError:
        return JsonResponse({"error": "客户名称已存在"}, status=409)
    after = _customer_history_snapshot(item)
    change_lines = _history_diff_lines(before, after, CUSTOMER_HISTORY_FIELDS)
    _record_crm_history(
        request,
        CrmHistoryLog.MODULE_CUSTOMER,
        item.customer_id,
        item.name,
        "restore" if is_restore else "update",
        _history_summary(f"{'恢复' if is_restore else '编辑'}客户「{item.name}」", change_lines),
    )
    _bump_crm_default_cache_versions()
    return JsonResponse({"item": {**serialize_customer_for_request(item, request), "registryProfile": serialize_profile(item)}})


def _update_customer_map_location(request, item: CrmCustomer, data: dict):
    if item.deleted_at is not None:
        return JsonResponse({"error": "客户不存在"}, status=404)
    if not _can_edit_customer(request, item):
        return _crm_record_forbidden()
    if item.address_scope != "domestic":
        return JsonResponse({"error": "当前客户类型不支持地图定位"}, status=400)
    if not str(data.get("updatedAt") or "").strip():
        return JsonResponse({"error": "请刷新客户列表后重试"}, status=400)
    conflict = _record_revision_conflict(data, item, "客户")
    if conflict is not None:
        return conflict
    raw = _dict(data.get("location"))
    longitude, latitude = (_float_or_none(str(raw.get(axis, ""))) for axis in ("lng", "lat"))
    if longitude is None or latitude is None or not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
        return JsonResponse({"error": "请输入有效的经纬度"}, status=400)
    address_key = "|".join(part.strip() for part in (
        item.province_code or item.province, item.city_code or item.city, item.district_code or item.district, item.address,
    ))
    location = {
        "lng": longitude, "lat": latitude, "source": "manual", "addressKey": address_key,
        "label": item.name, "precision": "人工标注",
    }
    if item.location != location:
        item.location = location
        item.save(update_fields=["location", "updated_at"])
        _record_crm_history(
            request, CrmHistoryLog.MODULE_CUSTOMER, item.customer_id, item.name, "update",
            f"更新客户「{item.name}」地图位置",
        )
        _bump_crm_default_cache_versions()
    return JsonResponse({"item": serialize_customer_for_request(item, request)})


@csrf_exempt
@require_http_methods(["POST"])
def customer_bulk_transfer(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied

    data = _body(request)
    raw_ids = data.get("customerIds", [])
    if not isinstance(raw_ids, list):
        return JsonResponse({"error": "客户数据格式错误"}, status=400)

    customer_ids = []
    seen_ids = set()
    for raw_id in raw_ids:
        customer_id = str(raw_id or "").strip()
        if customer_id and customer_id not in seen_ids:
            customer_ids.append(customer_id)
            seen_ids.add(customer_id)

    if not customer_ids:
        return JsonResponse({"error": "请选择要移交的客户"}, status=400)

    owner_user_id = _str(data, "ownerUserId").strip()
    employee = Employee.objects.filter(
        user_id=owner_user_id,
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).first() if owner_user_id else None
    if employee is None:
        return JsonResponse({"error": "请选择有效业务员"}, status=400)
    if not _employee_has_enabled_crm_department(employee, _crm_request_context(request)["enabled_department_ids"]):
        return JsonResponse({"error": "接收业务员未启用CRM"}, status=403)

    with transaction.atomic():
        now = timezone.now()
        scoped_qs = _filter_customer_management_queryset_for_crm(
            request,
            CrmCustomer.objects.filter(customer_id__in=customer_ids),
        )
        scoped_qs = CrmCustomer.objects.select_for_update().filter(pk__in=scoped_qs.values("pk")).order_by("customer_id")
        scoped_ids = set(scoped_qs.values_list("customer_id", flat=True))
        if scoped_ids != set(customer_ids):
            return JsonResponse({"error": "包含无权限或未启用部门客户，无法移交"}, status=403)
        if not all(_can_edit_customer_owner(request, item) for item in scoped_qs):
            return _customer_owner_forbidden()
        scoped_items = list(scoped_qs)
        before_by_id = {
            item.customer_id: _customer_history_snapshot(item)
            for item in scoped_items
        }
        updated_items = []
        for item in scoped_items:
            before = before_by_id.get(item.customer_id, {})
            before_personnel = personnel_snapshot(item)
            item.owner = employee.name
            item.owner_user_id = employee.user_id
            _merge_customer_owner_change_participants(item, before, [])
            retain_customer_personnel(item, previous=before_personnel, reason="客户批量交接")
            item.updated_at = now
            item.save(update_fields=[
                "owner",
                "owner_user_id",
                "participants",
                "participant_user_ids",
                "historical_personnel",
                "updated_at",
            ])
            updated_items.append(item)
        updated_count = len(updated_items)
        for updated_item in updated_items:
            _record_crm_history(
                request,
                CrmHistoryLog.MODULE_CUSTOMER,
                updated_item.customer_id,
                updated_item.name,
                "transfer",
                _history_summary(
                    f"批量移交客户「{updated_item.name}」",
                    _history_diff_lines(before_by_id.get(updated_item.customer_id, {}), _customer_history_snapshot(updated_item), CUSTOMER_TRANSFER_HISTORY_FIELDS),
                ),
            )

    _bump_customer_list_cache_version()
    category_map = _customer_category_map_for_items(updated_items)
    return JsonResponse({
        "ok": True,
        "updatedCount": updated_count,
        "owner": employee.name,
        "ownerUserId": employee.user_id,
        **_crm_record_department_payload(employee.user_id),
        "items": [serialize_customer_for_request(item, request, category_map) for item in updated_items],
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def customer_contacts(request, customer_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    original_customer_id = customer_id
    customer_id = resolve_customer_id(customer_id)
    customer = _filter_customer_management_queryset_for_crm(
        request,
        CrmCustomer.objects.filter(customer_id=customer_id),
    ).first()
    if customer is None:
        return JsonResponse({"error": "客户不存在"}, status=404)
    if original_customer_id != customer_id and request.method != "GET":
        return JsonResponse({"error": "该客户已合并，请刷新后编辑保留的客户", "code": "CUSTOMER_MERGED", "customerId": customer_id}, status=409)
    contact_queryset = customer.contacts.all()
    if request.method == "GET":
        revision = _queryset_revision(contact_queryset)
        return JsonResponse({
            "items": [serialize_contact(item) for item in contact_queryset],
            "revision": revision,
        })
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    if not _can_edit_customer(request, customer):
        return _crm_record_forbidden()
    data = _body(request)
    contacts = data.get("items", data.get("contacts", []))
    if not isinstance(contacts, list):
        return JsonResponse({"error": "联系人数据格式错误"}, status=400)
    if len(contacts) > 100:
        return JsonResponse({"error": "每个客户最多保存100位联系人"}, status=400)
    for row in contacts:
        if not isinstance(row, dict):
            return JsonResponse({"error": "联系人数据格式错误"}, status=400)
        if len(_str(row, "name")) > 128 or len(_str(row, "phone")) > 64 or len(_str(row, "wechat")) > 128 or len(_str(row, "position")) > 128 or len(_str(row, "remark")) > 255:
            return JsonResponse({"error": "联系人字段长度超出限制"}, status=400)
    delete_ids = data.get("deleteIds", data.get("deletedIds", []))
    if delete_ids in (None, ""):
        delete_ids = []
    if not isinstance(delete_ids, list):
        return JsonResponse({"error": "联系人删除数据格式错误"}, status=400)
    delete_ids = [str(item or "").strip() for item in delete_ids if str(item or "").strip()]
    with transaction.atomic():
        customer = CrmCustomer.objects.select_for_update().filter(customer_id=customer.customer_id).first()
        if customer is None:
            return JsonResponse({"error": "客户不存在"}, status=404)
        if not _can_edit_customer(request, customer):
            return _crm_record_forbidden()
        current_revision = _queryset_revision(customer.contacts.all())
        expected_revision = str(data.get("revision") or "").strip()
        if not expected_revision:
            return JsonResponse({
                "error": "缺少客户联系人版本，请刷新后重新编辑",
                "code": "REVISION_REQUIRED",
                "revision": current_revision,
            }, status=400)
        if expected_revision != current_revision:
            return JsonResponse({
                "error": "客户联系人已被其他人修改，请刷新后重新编辑",
                "code": "REVISION_CONFLICT",
                "revision": current_revision,
            }, status=409)
        # Desktop customer editors also retain a customer version. Check it under
        # the same lock before advancing it through this contact-only update.
        # Older contact/phone clients can continue omitting updatedAt.
        conflict = _record_revision_conflict(data, customer, "客户")
        if conflict is not None:
            return conflict
        existing_before = {item.contact_id: _contact_history_snapshot(item) for item in customer.contacts.all()}
        if delete_ids:
            from ..models import CrmWorkLogContactResolution
            from .worklog_entries import contact_key, legacy_contact_key

            deleted_contacts = list(customer.contacts.filter(contact_id__in=delete_ids))
            if deleted_contacts:
                for contact in deleted_contacts:
                    snapshot = {"customerContactId": contact.contact_id, "name": contact.name, "phone": contact.phone}
                    for key in {contact_key(snapshot), legacy_contact_key(snapshot)}:
                        CrmWorkLogContactResolution.objects.filter(customer=customer, source_key=key).delete()
                        CrmWorkLogContactResolution.objects.create(customer=customer, source_key=key)
                customer.contacts.filter(contact_id__in=[contact.pk for contact in deleted_contacts]).update(deleted_at=timezone.now())
        existing = {item.contact_id: item for item in customer.contacts.all()}
        for index, row in enumerate(contacts):
            name = _str(row, "name").strip()
            if not name:
                continue
            contact_id = _str(row, "id").strip() or _id("ct")
            if contact_id in delete_ids:
                continue
            contact = existing.get(contact_id)
            if contact is None:
                while CrmCustomerContact.all_objects.filter(contact_id=contact_id).exists():
                    contact_id = _id("ct")
                contact = CrmCustomerContact(contact_id=contact_id, customer=customer)
                existing[contact_id] = contact
            contact.name = name
            contact.phone = _str(row, "phone")
            contact.wechat = _str(row, "wechat")
            contact.position = _str(row, "position")
            if "remark" in row:
                contact.remark = _str(row, "remark")
            contact.sort_order = index
            contact.save()
        saved_items = list(customer.contacts.all())
        primary_contact = saved_items[0] if saved_items else None
        customer.contact = primary_contact.name if primary_contact is not None else ""
        customer.phone = primary_contact.phone if primary_contact is not None else ""
        customer.save(update_fields=["contact", "phone", "updated_at"])
        saved_customer = {
            "id": customer.customer_id,
            "contact": customer.contact,
            "phone": customer.phone,
            "updatedAt": customer.updated_at.isoformat(),
        }
        saved_revision = _queryset_revision(customer.contacts.all())
        after_by_id = {item.contact_id: _contact_history_snapshot(item) for item in saved_items}
        change_lines = _child_history_diff_lines(
            list(existing_before.values()),
            list(after_by_id.values()),
            "联系人",
            CONTACT_HISTORY_FIELDS,
        )
        _record_crm_history(
            request,
            CrmHistoryLog.MODULE_CUSTOMER,
            customer.customer_id,
            customer.name,
            "contacts",
            _history_summary(f"更新客户「{customer.name}」联系人", change_lines),
        )
    _bump_customer_list_cache_version()
    return JsonResponse({
        "items": [serialize_contact(item) for item in saved_items],
        "revision": saved_revision,
        "customer": saved_customer,
    })


def _set_visit_participants(item: CrmVisit, data: dict, request):
    raw = data.get("participantUserIds", [])
    if not isinstance(raw, list) or len(raw) > 200 or any(not isinstance(value, str) or not value.strip() for value in raw):
        return JsonResponse({"error": "请选择有效的拜访人员"}, status=400)
    ids = list(dict.fromkeys([item.visitor_user_id, *[value.strip() for value in raw]]))
    allowed_ids = set(_filter_employees_by_crm_departments(
        Employee.objects.filter(status=Employee.STATUS_ACTIVE, account_status=Employee.ACCOUNT_ENABLED),
        _crm_request_context(request)["enabled_department_ids"],
    ).values_list("user_id", flat=True))
    if any(user_id not in allowed_ids for user_id in ids):
        return JsonResponse({"error": "拜访人员必须是当前已启用的在职CRM人员"}, status=400)
    names = dict(Employee.objects.filter(user_id__in=ids).values_list("user_id", "name"))
    item.participant_user_ids = ids
    item.participants = [names[user_id] for user_id in ids]
    return None


def _apply_visit(item: CrmVisit, data: dict, request) -> CrmVisit:
    customer_id = _str(data, "customerId", item.customer_id or "")
    if not item._state.adding and customer_id == str(item.customer_id or ""):
        # Original visitors can maintain their record after a customer handover.
        customer = item.customer
    elif item._state.adding:
        from .visit_customers import activity_customers
        customer = activity_customers(request).filter(pk=customer_id).first() if customer_id else None
    else:
        customer = _filter_customer_management_queryset_for_crm(
            request,
            CrmCustomer.objects.filter(customer_id=customer_id, deleted_at__isnull=True),
        ).first() if customer_id else None
    item.customer = customer
    item.customer_name = customer.name if item._state.adding and customer else _str(data, "customerName", customer.name if customer else item.customer_name)
    if item._state.adding:
        visitor_user_id = _str(data, "visitorUserId", item.visitor_user_id).strip()
        visitor_name = _str(data, "visitor", item.visitor).strip()
        visitor_employee = _resolve_employee(visitor_user_id, visitor_name)
        item.visitor_user_id = str(visitor_employee.user_id) if visitor_employee is not None else visitor_user_id
        item.visitor = str(visitor_employee.name) if visitor_employee is not None else visitor_name
    item.purpose = _str(data, "purpose", item.purpose)
    item.start_time = visit_local_time(_str(data, "startTime", item.start_time))
    item.end_time = visit_local_time(_str(data, "endTime", item.end_time))
    province = _str(data, "province", customer.province if customer else item.province)
    city = _str(data, "city", customer.city if customer else item.city)
    district = _str(data, "district", customer.district if customer else item.district)
    item.province, item.city, item.district = normalize_region_names(province, city, district)
    item.address = _str(data, "address", item.address)
    item.summary = _str(data, "summary", item.summary)
    item.result = _str(data, "result", item.result)
    item.remark = _str(data, "remark", item.remark)
    item.contacts = _list(data.get("contacts", item.contacts))
    if "photos" in data:
        item.photos = _localize_visit_photos(data["photos"], item=item, request=request)
    item.location = _dict(data.get("location", item.location))
    _enrich_visit_location(item)
    if item._state.adding and not item.created_by:
        item.created_by = _actor(request)
    return item


@csrf_exempt
@require_http_methods(["GET", "POST"])
def visits_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        include_deleted = request.GET.get("includeDeleted") in {"1", "true", "yes"}
        only_deleted = _truthy_query_param(request.GET.get("onlyDeleted"))
        customer_id = _str(request.GET, "customerId").strip()
        stats_only = request.GET.get("statsOnly") in {"1", "true", "yes"}
        paginated = request.GET.get("page") is not None or request.GET.get("pageSize") is not None
        include_meta = not _falsey_query_param(request.GET.get("includeMeta"))
        cache_key = str(request.GET.get("listCacheKey") or "").strip()
        page = _positive_int_query_param(request.GET.get("page"), 1, maximum=100_000)
        page_size = _positive_int_query_param(request.GET.get("pageSize"), 20, maximum=200)
        if stats_only:
            filtered_stats = any(str(request.GET.get(key) or "").strip() for key in (
                "visitorUserId",
                "visitor",
                "department",
                "province",
                "city",
                "year",
                "month",
                "day",
                "q",
                "search",
            )) or _truthy_query_param(request.GET.get("emptyResult"))
            if not filtered_stats and not customer_id and not include_deleted:
                cache_key = _visit_stats_response_cache_key(request)
                cached = _cached_response_payload(cache_key)
                if cached is not None:
                    return JsonResponse({**cached, "cacheHit": True})
            stats_source = CrmVisit.objects.all() if include_deleted else CrmVisit.objects.filter(deleted_at__isnull=True)
            qs = _filter_visit_stats_queryset_for_crm(request, stats_source, include_all=not customer_id)
            if customer_id:
                qs = qs.filter(customer_id=customer_id)
            if filtered_stats:
                qs = _apply_visit_list_filters(qs, request.GET)
            visit_stats = list(qs)
            _attach_crm_department_rows(visit_stats, lambda item: item.visitor_user_id, include_employee_search=True)
            payload = {
                "items": [_serialize_visit_stat(item) for item in visit_stats],
                "visitStatsEmployees": _crm_visible_employee_profiles(request),
            }
            if not filtered_stats and not customer_id and not include_deleted:
                _set_cached_response_payload(cache_key, payload)
            return JsonResponse(payload)
        if paginated:
            if only_deleted:
                qs = CrmVisit.objects.filter(deleted_at__isnull=False)
            else:
                qs = CrmVisit.objects.all() if include_deleted else CrmVisit.objects.filter(deleted_at__isnull=True)
            qs = _filter_visit_queryset_for_crm(request, qs)
            context = _crm_request_context(request)
            computed_cache_key = _visit_list_cache_key(request, request.GET, include_deleted=include_deleted, only_deleted=only_deleted)
            if cache_key and cache_key != computed_cache_key:
                cache_key = ""
            cache_key = cache_key or computed_cache_key
            cached = _visit_cached_payload(cache_key)
            meta_payload = {
                "filterOptions": _visit_filter_options(
                    qs,
                    request,
                    selected_department=str(request.GET.get("department") or ""),
                ),
                "crmDepartments": _departments_payload(context["accessible_department_ids"]),
                "enabledCrmDepartments": _departments_payload(context["enabled_department_ids"]),
            } if include_meta else None
            if cached is not None:
                return _visit_light_response(
                    request,
                    cache_key=cache_key,
                    cached=cached,
                    page=page,
                    page_size=page_size,
                    meta=meta_payload,
                )
            cached_payload = _build_visit_cached_payload(request.GET, qs)
            _set_visit_cached_payload(cache_key, cached_payload)
            return _visit_light_response(
                request,
                cache_key=cache_key,
                cached=cached_payload,
                page=page,
                page_size=page_size,
                meta=meta_payload,
            )
        if not customer_id and not include_deleted:
            cache_key = _visit_list_response_cache_key(request)
            cached = _cached_response_payload(cache_key)
            if cached is not None:
                return JsonResponse({**cached, "cacheHit": True})
        qs = CrmVisit.objects.all() if include_deleted else CrmVisit.objects.filter(deleted_at__isnull=True)
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        qs = _filter_visit_queryset_for_crm(request, qs)
        visits = list(qs)
        _attach_crm_department_rows(visits, lambda item: item.visitor_user_id, include_employee_search=True)
        payload = {"items": serialize_visits(visits, request)}
        if not customer_id and not include_deleted:
            _set_cached_response_payload(cache_key, payload)
        return JsonResponse(payload)
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    data = _body(request)
    visit_id, submission_key = _visit_create_identity(data, request)
    existing_submission = _existing_visit_for_submission(data, request, visit_id, submission_key)
    if existing_submission is not None:
        return _deduplicated_visit_response(existing_submission, request)
    item = CrmVisit(visit_id=visit_id)
    _apply_visit(item, data, request)
    if not item.visitor or not item.start_time:
        return JsonResponse({"error": "拜访人和拜访时间不能为空"}, status=400)
    if item.customer is None:
        return JsonResponse({"error": "请选择有效客户"}, status=400)
    denied_fields = _validate_visit_fields(item)
    if denied_fields is not None:
        return denied_fields
    denied_owner = _validate_record_owner_identity(item.visitor_user_id)
    if denied_owner is not None:
        return JsonResponse({"error": "拜访人缺少员工ID"}, status=400)
    if not _is_mobile_request(request):
        return JsonResponse({"error": "新增拜访只能在手机端提交"}, status=403)
    if not _has_visit_location(item):
        return JsonResponse({"error": "新增拜访必须通过手机端获取定位"}, status=400)
    if not _has_visit_photo(item.photos):
        return JsonResponse({"error": "新增拜访必须通过手机端拍摄签到凭证"}, status=400)
    if item.visitor_user_id != str(_crm_request_context(request).get("user_id") or "").strip():
        return JsonResponse({"error": "只能登记当前登录人的拜访"}, status=403)
    if not _crm_employee_has_enabled_department_user_id(item.visitor_user_id, _crm_request_context(request)["enabled_department_ids"]):
        return JsonResponse({"error": "拜访人未启用CRM"}, status=403)
    denied_participants = _set_visit_participants(item, data, request)
    if denied_participants is not None:
        return denied_participants
    if not _can_edit_visit(request, item):
        return _crm_record_forbidden()
    try:
        with transaction.atomic():
            item.save(force_insert=True)
            _sync_customer_derived_metrics({item.customer_id})
            after = _visit_history_snapshot(item)
            _record_crm_history(
                request,
                CrmHistoryLog.MODULE_VISIT,
                item.visit_id,
                item.customer_name,
                "create",
                _history_summary(f"登记拜访「{item.customer_name or item.visitor}」", _history_create_lines(after, VISIT_HISTORY_FIELDS)),
            )
    except IntegrityError:
        existing_submission = _existing_visit_for_submission(data, request, visit_id, submission_key)
        if existing_submission is None:
            raise
        return _deduplicated_visit_response(existing_submission, request)
    if _customer_related_visit_changed(item):
        _bump_customer_list_cache_version()
    _invalidate_visit_attendance_result(item)
    _bump_visit_list_cache_version()
    return JsonResponse({"item": serialize_visit(item, request)}, status=201)


@csrf_exempt
@require_http_methods(["GET", "POST", "DELETE"])
def visit_item(request, visit_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _filter_visit_queryset_for_crm(request, CrmVisit.objects.filter(visit_id=visit_id)).first()
    if item is None:
        return JsonResponse({"error": "拜访记录不存在"}, status=404)
    if request.method == "GET":
        return JsonResponse({"item": serialize_visit(item, request)})
    denied = _ensure_not_opportunity_readonly(request)
    if denied is not None:
        return denied
    if request.method == "DELETE":
        if not _can_edit_visit(request, item):
            return _crm_record_forbidden()
        before = _visit_history_snapshot(item)
        item.deleted_at = timezone.now()
        item.save(update_fields=["deleted_at", "updated_at"])
        _sync_customer_derived_metrics({item.customer_id})
        after = _visit_history_snapshot(item)
        _record_crm_history(
            request,
            CrmHistoryLog.MODULE_VISIT,
            item.visit_id,
            item.customer_name,
            "delete",
            _history_summary(f"删除拜访记录「{item.customer_name or item.visitor}」", _history_diff_lines(before, after, VISIT_HISTORY_FIELDS)),
        )
        if _customer_related_visit_changed(item, before):
            _bump_customer_list_cache_version()
        _invalidate_visit_attendance_result(item, before)
        _bump_visit_list_cache_version()
        return JsonResponse({"item": serialize_visit(item, request)})
    data = _body(request)
    conflict = _record_revision_conflict(data, item, "拜访")
    if conflict is not None:
        return conflict
    is_restore = data.get("restore") is True and item.deleted_at is not None
    only_result_changed = set(data.keys()).issubset({"result"}) or set(data.keys()).issubset({"result", "id"})
    before = _visit_history_snapshot(item)
    if not _can_edit_visit(request, item):
        return _crm_record_forbidden()
    if (
        ("visitorUserId" in data and _str(data, "visitorUserId").strip() != item.visitor_user_id)
        or ("visitor" in data and _str(data, "visitor").strip() != item.visitor)
    ):
        return JsonResponse({"error": "历史拜访的拜访人不能修改"}, status=400)
    if "participantUserIds" in data and data["participantUserIds"] != [person["userId"] for person in visit_participants(item) if person["userId"]]:
        return JsonResponse({"error": "历史拜访的同行人员不能修改"}, status=400)
    customer_id = _str(data, "customerId", item.customer_id or "").strip()
    if customer_id != str(item.customer_id or ""):
        customer = _filter_customer_management_queryset_for_crm(
            request, CrmCustomer.objects.filter(customer_id=customer_id, deleted_at__isnull=True),
        ).first()
        if customer is None or not _can_edit_customer(request, customer):
            return _crm_record_forbidden()
    if data.get("restore") is True:
        item.deleted_at = None
    _apply_visit(item, data, request)
    denied_fields = _validate_visit_fields(item)
    if denied_fields is not None:
        return denied_fields
    if not _can_edit_visit(request, item):
        return _crm_record_forbidden()
    item.save()
    _sync_customer_derived_metrics({before.get("customerId"), item.customer_id})
    if is_restore:
        summary = f"恢复拜访记录「{item.customer_name or item.visitor}」"
        action = "restore"
    elif only_result_changed:
        summary = f"编辑拜访结果「{item.customer_name or item.visitor}」"
        action = "update_result"
    else:
        summary = f"编辑拜访记录「{item.customer_name or item.visitor}」"
        action = "update"
    after = _visit_history_snapshot(item)
    change_lines = _history_diff_lines(before, after, VISIT_HISTORY_FIELDS)
    _record_crm_history(
        request,
        CrmHistoryLog.MODULE_VISIT,
        item.visit_id,
        item.customer_name,
        action,
        _history_summary(summary, change_lines),
    )
    if _customer_related_visit_changed(item, before):
        _bump_customer_list_cache_version()
    _invalidate_visit_attendance_result(item, before)
    _bump_visit_list_cache_version()
    return JsonResponse({"item": serialize_visit(item, request)})


def _apply_opportunity(item: CrmOpportunity, data: dict, request) -> CrmOpportunity:
    # Import provenance is maintained by audited jobs, never by form payloads.
    imported_details = {
        key: deepcopy(item.contract_details[key])
        for key in ("statistics_import", "signed_order_reconciliation", "signed_order_customer_roles")
        if isinstance(item.contract_details, dict) and key in item.contract_details
    }
    item._deadline_must_finish_provided = _bool_value_is_explicit(data.get("deadlineMustFinish"))
    current_customer_id = str(item.customer_id or "").strip()
    customer_id = _str(data, "customerId", item.customer_id or "").strip()
    customer_queryset = CrmCustomer.objects.filter(customer_id=customer_id, deleted_at__isnull=True)
    customer = _filter_customer_queryset_for_crm(
        request,
        customer_queryset,
    ).first() if customer_id else None
    if (
        customer is None
        and customer_id
        and customer_id == current_customer_id
        and not item._state.adding
        and _is_assigned_opportunity_business_user(request, item)
    ):
        customer = customer_queryset.first()
    item.customer = customer
    if customer is not None and (item._state.adding or customer_id != current_customer_id):
        item.customer_name = customer.name
    elif "customerName" in data:
        item.customer_name = _str(data, "customerName", item.customer_name).strip()[:255]
    if "signingCustomerId" in data:
        signing_customer_id = _str(data, "signingCustomerId", "").strip()
        if signing_customer_id:
            active_signing_customer_queryset = CrmCustomer.objects.filter(
                customer_id=signing_customer_id,
                deleted_at__isnull=True,
            )
            signing_customer = _filter_customer_queryset_for_crm(
                request,
                active_signing_customer_queryset,
            ).first()
            keeps_existing_signing_customer = bool(
                not item._state.adding
                and signing_customer_id == str(item.signing_customer_id or "").strip()
            )
            if (
                signing_customer is None
                and keeps_existing_signing_customer
            ):
                # Full-form saves must preserve an existing relation after its
                # customer is hidden or soft-deleted. New selections still use
                # the active, permission-scoped queryset above.
                signing_customer = CrmCustomer.objects.filter(
                    customer_id=signing_customer_id,
                ).first()
            if signing_customer is None:
                raise ValueError("请选择有效的签订单位")
            item.signing_customer = signing_customer
            if item._state.adding or not keeps_existing_signing_customer:
                item.signing_customer_name = signing_customer.name
        else:
            item.signing_customer = None
            item.signing_customer_name = ""
    if "dealerCustomerId" in data:
        dealer_customer_id = _str(data, "dealerCustomerId", "").strip()
        if dealer_customer_id:
            dealer_queryset = CrmCustomer.objects.filter(
                customer_id=dealer_customer_id,
                category_level1="经销商",
                deleted_at__isnull=True,
            )
            dealer_customer = _filter_customer_queryset_for_crm(request, dealer_queryset).first()
            if dealer_customer is None and dealer_customer_id == str(item.dealer_customer_id or "").strip() and not item._state.adding:
                # Historical purchasers can be schools or other customer types.
                # Preserve the existing relation on full-form saves without
                # permitting a new selection outside the dealer directory.
                dealer_customer = CrmCustomer.objects.filter(
                    customer_id=dealer_customer_id, deleted_at__isnull=True,
                ).first()
            if dealer_customer is None:
                raise ValueError("请选择有效的经销商用户")
            item.dealer_customer_id = dealer_customer.customer_id
            item.dealer_customer_name = dealer_customer.name
            item.dealer_customer_province = dealer_customer.province
            item.dealer_customer_city = dealer_customer.city
        else:
            item.dealer_customer_id = ""
            item.dealer_customer_name = ""
            item.dealer_customer_province = ""
            item.dealer_customer_city = ""
    item.name = _str(data, "name", item.name)
    requested_stage = _str(data, "stage", item.stage or "在跟线索")
    if _legacy_failed_stage_requested(requested_stage):
        item.stage = _normalize_opportunity_stage(item.stage, default="在跟线索")
        item.status = OPPORTUNITY_STATUS_FAILED
    else:
        item.stage = _normalize_opportunity_stage(requested_stage)
        item.status = _normalize_opportunity_status(
            data.get("status", item.status),
            default=_normalize_opportunity_status(item.status),
        )
    owner_user_id = _str(data, "ownerUserId", item.owner_user_id).strip()
    owner_name = _str(data, "owner", item.owner).strip()
    owner_employee = _resolve_employee(owner_user_id, owner_name)
    item.owner_user_id = str(owner_employee.user_id) if owner_employee is not None else owner_user_id
    item.owner = str(owner_employee.name) if owner_employee is not None else owner_name

    previous_solution_owner_user_id = str(item.solution_owner_user_id or "").strip()
    solution_owner_user_id = _str(data, "solutionOwnerUserId", previous_solution_owner_user_id).strip()
    can_change_solution_owner = item._state.adding or _can_edit_opportunity_solution_owner(request, item)
    if not can_change_solution_owner or solution_owner_user_id == previous_solution_owner_user_id:
        pass
    elif solution_owner_user_id:
        solution_employee = Employee.objects.filter(
            user_id=solution_owner_user_id,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).first()
        if solution_employee is None or solution_owner_user_id not in get_crm_permission_user_ids(CRM_PERMISSION_SOLUTION):
            raise ValueError("请选择有效的方案人员")
        item.solution_owner_user_id = str(solution_employee.user_id)
        item.solution_owner_name = str(solution_employee.name or solution_employee.user_id)
    else:
        item.solution_owner_user_id = ""
        item.solution_owner_name = ""

    participant_names, participant_user_ids = _resolve_participant_identity(
        data.get("participants", item.participants),
        data.get("participantUserIds", item.participant_user_ids),
    )
    item.participants = participant_names
    item.participant_user_ids = participant_user_ids
    item.amount = _decimal(data.get("amount", data.get("totalAmount", item.amount)))
    item.probability = _int(data.get("probability", item.probability))
    item.lead_source = _str(data, "leadSource", item.lead_source)
    item.lecai_announcement_id = _str(data, "lecaiAnnouncementId", item.lecai_announcement_id)
    item.source = _str(data, "source", item.source)
    item.competitor = _str(data, "competitor", item.competitor)
    item.expected_close_date = _str(data, "expectedCloseDate", item.expected_close_date)
    item.contract_no = _normalize_contract_number_text(
        data.get("contractNo", item.contract_no),
        strict=True,
    )
    item.order_time = _str(data, "orderTime", item.order_time)
    item.contract_signing_date = _str(data, "contractSigningDate", item.contract_signing_date)
    raw_contract_type = _str(data, "contractType", item.contract_type).strip()
    legacy_modified_standard = raw_contract_type in OPPORTUNITY_CONTRACT_TYPE_ALIASES
    item.contract_type = OPPORTUNITY_CONTRACT_TYPE_ALIASES.get(raw_contract_type, raw_contract_type)
    item.signing_company = _str(data, "signingCompany", item.signing_company).strip()
    if "auxiliaryExpenses" in data:
        item.auxiliary_expenses = _normalize_opportunity_auxiliary_expenses(
            data.get("auxiliaryExpenses"),
            strict=True,
        )
    if "contractDetails" in data:
        item.contract_details = _normalize_opportunity_contract_details(
            data.get("contractDetails"),
            strict=True,
        )
    elif legacy_modified_standard:
        item.contract_details = _normalize_opportunity_contract_details(item.contract_details)
    if item.contract_type == "标准合同":
        item.contract_details = _normalize_opportunity_contract_details(item.contract_details)
        has_template_changes = bool(item.contract_details.get("sectionOverrides"))
        item.contract_details["templateMode"] = "modified" if has_template_changes else "template"
    if imported_details:
        item.contract_details = {**item.contract_details, **imported_details}
    item.last_follow_time = _str(data, "lastFollowTime", item.last_follow_time)
    our_amount = _decimal(data.get("ourAmount", item.our_amount))
    if our_amount != item.our_amount:
        item.special_price_quote = {}
    item.our_amount = our_amount
    item.total_amount = _decimal(data.get("totalAmount", item.total_amount or item.amount))
    item.project_time = _str(data, "projectTime", item.project_time)
    item.expected_completion_start_date = _str(data, "expectedCompletionStartDate", item.expected_completion_start_date)
    item.expected_completion_end_date = _str(data, "expectedCompletionEndDate", item.expected_completion_end_date)
    item.deadline_must_finish = _bool_value(data.get("deadlineMustFinish", item.deadline_must_finish), item.deadline_must_finish)
    item.stage_desc = _str(data, "stageDesc", item.stage_desc)
    item.overview = _str(data, "overview", item.overview)
    item.purchase_need = _str(data, "purchaseNeed", item.purchase_need)
    item.classroom_count = _str(data, "classroomCount", item.classroom_count)
    item.can_participate = _str(data, "canParticipate", item.can_participate)
    item.cannot_participate = _str(data, "cannotParticipate", item.cannot_participate)
    item.key_person = _str(data, "keyPerson", item.key_person)
    item.bid_time = _str(data, "bidTime", item.bid_time)
    item.bid_remark = _str(data, "bidRemark", item.bid_remark)
    item.win_record = _sanitize_crm_rich_text_html(_str(data, "winRecord", item.win_record))
    if "contractAttachment" in data:
        item.contract_attachment = _serialize_contract_attachments(data.get("contractAttachment"))
    item.contract_info = _sanitize_crm_rich_text_html(_str(data, "contractInfo", item.contract_info))
    item.failure_reason = _sanitize_crm_rich_text_html(_str(data, "failureReason", item.failure_reason))
    item.project_situation = _normalize_opportunity_project_situation(data.get("projectSituation", item.project_situation))
    item.bid_control_level = _normalize_opportunity_bid_control_level(data.get("bidControlLevel", item.bid_control_level))
    item.bid_score_level = _normalize_opportunity_bid_score_level(data.get("bidScoreLevel", item.bid_score_level))
    item.bid_strategy = _str(data, "bidStrategy", item.bid_strategy)
    item.order_type = _normalize_opportunity_order_type(data.get("orderType", item.order_type))
    if item.order_type == "项目销售":
        item.integration_work_types = _normalize_opportunity_integration_work_types(
            data.get("integrationWorkTypes", item.integration_work_types)
        )
        item.integration_engineering_area = _str(data, "integrationEngineeringArea", item.integration_engineering_area)
        item.integration_wiring_classrooms = _str(data, "integrationWiringClassrooms", item.integration_wiring_classrooms)
        item.integration_equipment_classrooms = _str(data, "integrationEquipmentClassrooms", item.integration_equipment_classrooms)
        item.integration_furniture_classrooms = _str(data, "integrationFurnitureClassrooms", item.integration_furniture_classrooms)
        selected_work_types = set(item.integration_work_types)
        if "工程" not in selected_work_types:
            item.integration_engineering_area = ""
        if "布线" not in selected_work_types:
            item.integration_wiring_classrooms = ""
        if "设备" not in selected_work_types:
            item.integration_equipment_classrooms = ""
        if "家具" not in selected_work_types:
            item.integration_furniture_classrooms = ""
    else:
        item.integration_work_types = []
        item.integration_engineering_area = ""
        item.integration_wiring_classrooms = ""
        item.integration_equipment_classrooms = ""
        item.integration_furniture_classrooms = ""
        item.expected_completion_start_date = ""
        item.expected_completion_end_date = ""
        item.deadline_must_finish = False
    if "cableIncluded" in data:
        item.cable_included = _normalize_opportunity_cable_included(data.get("cableIncluded"), default="")
        if item.cable_included == "有需求":
            item.cable_participatable = _normalize_opportunity_cable_participatable(data.get("cableParticipatable"), default="")
            item.cable_not_participate_reason = _str(data, "cableNotParticipateReason", item.cable_not_participate_reason)
            if item.cable_participatable != "不可以":
                item.cable_not_participate_reason = ""
        else:
            item.cable_participatable = ""
            item.cable_not_participate_reason = ""
    if not item.created_by:
        item.created_by = _actor(request)
    return item


def _sync_lecai_procurement_status_for_opportunity(item: CrmOpportunity) -> None:
    announcement_id = str(item.lecai_announcement_id or "").strip()
    if str(item.lead_source or "").strip() != "乐采" or not announcement_id:
        return
    procurement_item = (
        CrmProcurementAnnouncement.objects.select_for_update()
        .filter(announcement_id=announcement_id)
        .first()
    )
    if procurement_item is None:
        return
    owner_user_id = str(item.owner_user_id or "").strip()
    pending_ids = _procurement_list_field(procurement_item.pending_user_ids) or _procurement_list_field(procurement_item.related_user_ids)
    pending_names = _procurement_list_field(procurement_item.pending_user_names) or _procurement_list_field(procurement_item.related_user_names)
    next_pending = [
        {"id": row_id, "name": pending_names[index] if index < len(pending_names) else row_id}
        for index, row_id in enumerate(pending_ids)
        if str(row_id or "").strip() and str(row_id or "").strip() != owner_user_id
    ]
    procurement_item.pending_user_ids = [row["id"] for row in next_pending]
    procurement_item.pending_user_names = [row["name"] for row in next_pending]
    procurement_item.process_status = (
        CrmProcurementAnnouncement.PROCESS_PENDING
        if procurement_item.pending_user_ids
        else CrmProcurementAnnouncement.PROCESS_CONVERTED
    )
    procurement_item.save(update_fields=["pending_user_ids", "pending_user_names", "process_status"])
    if owner_user_id:
        recipient, _created = CrmProcurementAnnouncementRecipient.objects.get_or_create(
            announcement=procurement_item,
            user_id=owner_user_id,
            defaults={
                "user_name": str(item.owner or owner_user_id).strip(),
                "rule_mode": CrmProcurementAnnouncementRecipient.RULE_LEGACY,
            },
        )
        recipient.user_name = recipient.user_name or str(item.owner or owner_user_id).strip()
        recipient.status = CrmProcurementAnnouncementRecipient.STATUS_CONVERTED
        recipient.ignore_reason = ""
        recipient.ignored_at = None
        recipient.converted_opportunity_id = str(item.opportunity_id or "")
        recipient.save(update_fields=[
            "user_name",
            "status",
            "ignore_reason",
            "ignored_at",
            "converted_opportunity_id",
            "updated_at",
        ])
    # The archive remains the source-of-truth copy. Once any salesperson has
    # converted the announcement, remove its shared working-pool row so nobody
    # else can convert the same upstream opportunity.
    procurement_item.delete()


def _validate_lecai_procurement_operation_for_opportunity(request, item: CrmOpportunity) -> JsonResponse | None:
    announcement_id = str(item.lecai_announcement_id or "").strip()
    if str(item.lead_source or "").strip() != "乐采" or not announcement_id:
        return None
    _acquire_procurement_write_lock()
    # Opportunity creation calls this inside transaction.atomic(). Locking the
    # source row serializes two users attempting to convert the same notice.
    procurement_item = (
        CrmProcurementAnnouncement.objects.select_for_update()
        .filter(announcement_id=announcement_id)
        .first()
    )
    if procurement_item is None:
        return JsonResponse({"error": "乐采线索不存在"}, status=404)
    if not _can_operate_procurement_announcement(request, procurement_item):
        return _crm_record_forbidden()
    return None


def _apply_opportunity_cable_payload(item: CrmOpportunity, data: dict) -> JsonResponse | None:
    cable_included = _normalize_opportunity_cable_included(data.get("cableIncluded"), default="")
    if not cable_included:
        return JsonResponse({"error": "项目是否有线缆需求不能为空"}, status=400)

    item.cable_included = cable_included
    if cable_included == "无需求":
        item.cable_participatable = ""
        item.cable_not_participate_reason = ""
        return None

    cable_participatable = _normalize_opportunity_cable_participatable(data.get("cableParticipatable"), default="")
    if not cable_participatable:
        return JsonResponse({"error": "我方是否可以参与不能为空"}, status=400)
    item.cable_participatable = cable_participatable

    if cable_participatable == "不可以":
        reason = _str(data, "cableNotParticipateReason").strip()
        if not reason:
            return JsonResponse({"error": "不可以参与原因不能为空"}, status=400)
        item.cable_not_participate_reason = reason
    else:
        item.cable_not_participate_reason = ""
    return None


def _legacy_signed_value_remains_missing(item: CrmOpportunity, baseline: dict | None, field_name: str) -> bool:
    if baseline is None:
        return False
    before_value = baseline.get(field_name)
    after_value = getattr(item, field_name)
    if isinstance(before_value, (list, tuple, set, dict)) or isinstance(after_value, (list, tuple, set, dict)):
        return not before_value and not after_value
    return not str(before_value or "").strip() and not str(after_value or "").strip()


def _signed_contract_legacy_validation_baseline(request, item: CrmOpportunity) -> dict | None:
    if _normalize_opportunity_stage(item.stage, default="") != "已签合同":
        return None
    if not (_is_crm_admin_request(request) or _is_assigned_opportunity_business_user(request, item)):
        return None
    fields = (
        "project_time",
        "stage_desc",
        "overview",
        "purchase_need",
        "classroom_count",
        "can_participate",
        "cannot_participate",
        "order_type",
        "integration_work_types",
        "expected_completion_start_date",
        "expected_completion_end_date",
        "integration_engineering_area",
        "integration_wiring_classrooms",
        "integration_equipment_classrooms",
        "integration_furniture_classrooms",
        "our_amount",
        "total_amount",
        "contract_info",
    )
    return {field_name: deepcopy(getattr(item, field_name)) for field_name in fields}


def _validate_opportunity_core_required(
    item: CrmOpportunity, *, legacy_baseline: dict | None = None, board_create: bool = False,
):
    missing = []
    for field_name, label in (
        ("project_time", "项目月份"),
    ):
        value = getattr(item, field_name)
        if not str(value or "").strip():
            if not _legacy_signed_value_remains_missing(item, legacy_baseline, field_name):
                missing.append(label)
    if not board_create and _normalize_opportunity_stage(item.stage, default="") in OPPORTUNITY_BID_INFO_STAGES:
        for value, label in (
            (item.project_situation, "项目情况"),
            (item.bid_control_level, "控标情况"),
            (item.bid_score_level, "控标评分"),
            (item.bid_strategy, "投标策略"),
        ):
            if not str(value or "").strip():
                missing.append(label)
    if missing:
        return JsonResponse({"error": f"{'、'.join(missing)}不能为空"}, status=400)
    if item.project_time and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", str(item.project_time or "").strip()):
        return JsonResponse({"error": "项目月份格式不正确"}, status=400)
    if _normalize_opportunity_stage(item.stage, default="") not in OPPORTUNITY_STAGE_CHOICES:
        return JsonResponse({"error": "商机阶段不合法"}, status=400)
    if _normalize_opportunity_status(item.status, default="") not in OPPORTUNITY_STATUS_CHOICES:
        return JsonResponse({"error": "商机状态不合法"}, status=400)
    if not 0 <= int(item.probability or 0) <= 100:
        return JsonResponse({"error": "商机概率必须在0到100之间"}, status=400)
    if Decimal(item.our_amount or 0) <= 0:
        return JsonResponse({"error": "我方金额必须大于0"}, status=400)
    if Decimal(item.total_amount or 0) <= 0:
        return JsonResponse({"error": "项目总金额必须大于0"}, status=400)
    if Decimal(item.our_amount or 0) > Decimal(item.total_amount or 0):
        legacy_amount_pair_preserved = bool(
            legacy_baseline is not None
            and Decimal(legacy_baseline.get("our_amount") or 0) > Decimal(legacy_baseline.get("total_amount") or 0)
            and Decimal(item.our_amount or 0) == Decimal(legacy_baseline.get("our_amount") or 0)
            and Decimal(item.total_amount or 0) == Decimal(legacy_baseline.get("total_amount") or 0)
        )
        if not legacy_amount_pair_preserved:
            return JsonResponse({"error": "我方金额不能大于项目总金额"}, status=400)
    max_amount = Decimal("999999999999.99")
    if Decimal(item.our_amount or 0) > max_amount or Decimal(item.total_amount or 0) > max_amount:
        return JsonResponse({"error": "商机金额超出系统允许范围"}, status=400)
    if item.contract_type and item.contract_type not in OPPORTUNITY_CONTRACT_TYPE_CHOICES:
        return JsonResponse({"error": "合同种类不合法"}, status=400)
    if item.signing_company and find_company_entity(item.signing_company) is None:
        return JsonResponse({"error": "签订公司不合法"}, status=400)
    for value, label in (
        (item.expected_close_date, "预计成交日期"),
        (item.order_time, "订单时间"),
        (item.contract_signing_date, "签订日期"),
        (item.expected_completion_start_date, "预计完成开始日期"),
        (item.expected_completion_end_date, "预计完成结束日期"),
    ):
        denied_date = _validate_crm_date_text(value, label)
        if denied_date is not None:
            return denied_date
    if str(item.bid_time or "").strip():
        denied_bid_date = _validate_crm_date_text(item.bid_time, "投标时间")
        if denied_bid_date is not None:
            return denied_bid_date
    if (
        item.expected_completion_start_date
        and item.expected_completion_end_date
        and item.expected_completion_end_date < item.expected_completion_start_date
    ):
        return JsonResponse({"error": "预计完成结束日期必须晚于开始日期"}, status=400)
    return _model_field_validation(item, "商机")


def _validate_opportunity_board_create_fields(data: dict) -> None:
    stage = _str(data, "stage").strip()
    status = _str(data, "status", OPPORTUNITY_STATUS_ACTIVE).strip()
    if stage not in OPPORTUNITY_BOARD_CREATE_STAGES:
        raise ValueError("该阶段不能在商机看板直接新增")
    if status not in OPPORTUNITY_STATUS_CHOICES or (status == OPPORTUNITY_STATUS_FAILED and stage != "在跟线索"):
        raise ValueError("商机状态不合法")
    order_type = _str(data, "orderType").strip()
    if (stage != "在跟线索" or order_type) and order_type not in OPPORTUNITY_ORDER_TYPE_CHOICES:
        raise ValueError("请选择有效的业务属性")
    project_situation = _str(data, "projectSituation").strip()
    if project_situation and project_situation not in OPPORTUNITY_PROJECT_SITUATION_CHOICES:
        raise ValueError("请选择有效的项目情况")


def _apply_opportunity_board_create(item: CrmOpportunity) -> None:
    item.name = item.name.strip()
    if not all(amount.is_finite() for amount in (item.amount, item.our_amount, item.total_amount)):
        raise ValueError("商机金额格式不正确")
    if item.stage != "中标待签":
        return
    if not item.contract_details.get("delivery", {}).get("date"):
        raise ValueError("交付时间不能为空")
    if item.signing_customer_id:
        item.contract_details["buyerSourceId"] = item.signing_customer_id
        if not item.contract_details["buyerName"]:
            item.contract_details["buyerName"] = item.signing_customer_name


def _validate_opportunity_bid_required(item: CrmOpportunity):
    if str(item.stage or "").strip() != "挂网投标":
        return None
    missing = []
    if not str(item.bid_time or "").strip():
        missing.append("投标时间")
    if missing:
        return JsonResponse({"error": f"{'、'.join(missing)}不能为空"}, status=400)
    return None


def _validate_opportunity_project_info_required(item: CrmOpportunity, *, legacy_baseline: dict | None = None):
    if str(item.stage or "").strip() not in {"挂网投标", "中标待签", "待审合同", "已签合同"}:
        return None
    missing = []
    for field_name, label in (
        ("purchase_need", "项目采购需求内容"),
        ("classroom_count", "涉及教室间数"),
        ("can_participate", "我方可以参与产品"),
        ("cannot_participate", "不能参与产品及原因"),
    ):
        if not str(getattr(item, field_name) or "").strip():
            if not _legacy_signed_value_remains_missing(item, legacy_baseline, field_name):
                missing.append(label)
    if missing:
        return JsonResponse({"error": f"{'、'.join(missing)}不能为空"}, status=400)
    return None


def _validate_opportunity_integration_required(item: CrmOpportunity, *, legacy_baseline: dict | None = None):
    if _normalize_opportunity_order_type(item.order_type) != "项目销售":
        return None
    work_types = _normalize_opportunity_integration_work_types(item.integration_work_types)
    legacy_was_integration = bool(
        legacy_baseline is not None
        and _normalize_opportunity_order_type(legacy_baseline.get("order_type")) == "项目销售"
    )
    legacy_work_types = (
        _normalize_opportunity_integration_work_types(legacy_baseline.get("integration_work_types"))
        if legacy_was_integration
        else []
    )
    missing = []
    if not work_types:
        if not (legacy_was_integration and not legacy_work_types):
            missing.append("项目销售内容")
    elif tuple(work_types) not in OPPORTUNITY_INTEGRATION_WORK_TYPE_PRESETS:
        return JsonResponse({"error": "项目销售内容请选择有效搭配"}, status=400)
    if not str(item.expected_completion_start_date or "").strip() and not (
        legacy_was_integration
        and _legacy_signed_value_remains_missing(item, legacy_baseline, "expected_completion_start_date")
    ):
        missing.append("预计完成开始日期")
    if not str(item.expected_completion_end_date or "").strip() and not (
        legacy_was_integration
        and _legacy_signed_value_remains_missing(item, legacy_baseline, "expected_completion_end_date")
    ):
        missing.append("预计完成结束日期")
    if (
        hasattr(item, "_deadline_must_finish_provided")
        and not item._deadline_must_finish_provided
        and not legacy_was_integration
    ):
        missing.append("是否期限内必须完成")
    requirements = {
        "工程": ("工程施工面积", "integration_engineering_area"),
        "布线": ("布线教室", "integration_wiring_classrooms"),
        "设备": ("设备教室", "integration_equipment_classrooms"),
        "家具": ("家具教室", "integration_furniture_classrooms"),
    }
    for work_type in work_types:
        label, field_name = requirements[work_type]
        value = getattr(item, field_name)
        if not str(value or "").strip():
            if not (
                work_type in legacy_work_types
                and _legacy_signed_value_remains_missing(item, legacy_baseline, field_name)
            ):
                missing.append(label)
    if missing:
        return JsonResponse({"error": f"{'、'.join(missing)}不能为空"}, status=400)
    return None


def _validate_opportunity_win_required(item: CrmOpportunity):
    if str(item.stage or "").strip() != "中标待签":
        return None
    if not _contract_info_has_content(item.win_record):
        return JsonResponse({"error": "中标记录不能为空"}, status=400)
    return None


def _validate_opportunity_contract_required(item: CrmOpportunity, *, legacy_baseline: dict | None = None):
    # Contracts are stored in CrmContract and saved through the independent
    # contract APIs. Opportunity saves must not require or validate the old
    # embedded contract record anymore.
    return None


def _validate_manual_opportunity_stage_change(before_stage: str, after_stage: str, stage_reason: str = "") -> JsonResponse | None:
    before = _normalize_opportunity_stage(before_stage, default="")
    after = _normalize_opportunity_stage(after_stage, default="")
    if after in OPPORTUNITY_SYSTEM_STAGES and before != after:
        return JsonResponse({"error": f"{after}由系统自动填入，不能人工调整到{after}"}, status=400)
    if after == "已签合同" and before != after:
        return JsonResponse({"error": "已签合同必须由对应商务或CRM管理员在待审合同阶段审核通过"}, status=400)
    if before == "已签合同" and after != before:
        return JsonResponse({"error": "已签合同后不能调整商机阶段"}, status=400)
    return None


def _validate_opportunity_failure_required(item: CrmOpportunity, stage_reason: str = "") -> JsonResponse | None:
    if _normalize_opportunity_status(item.status) != OPPORTUNITY_STATUS_FAILED:
        return None
    if _normalize_opportunity_stage(item.stage, default="") in OPPORTUNITY_SUCCESS_STAGES:
        return JsonResponse({"error": "中标待签、待审合同、已签合同阶段已事实成功，不能失败/放弃"}, status=400)
    if not _contract_info_has_content(item.failure_reason) and not str(stage_reason or "").strip():
        return JsonResponse({"error": "商机失败或放弃时必须填写原因"}, status=400)
    return None


def _replace_opportunity_children(item: CrmOpportunity, data: dict) -> None:
    if isinstance(data.get("integrators"), list):
        if len(data["integrators"]) > 100:
            raise ValueError("经销商最多100条")
        next_integrators = []
        for index, row in enumerate(data["integrators"]):
            if not isinstance(row, dict):
                continue
            fields = {
                "integrator_id": _str(row, "id") or _id("int"),
                "name": _str(row, "name"),
                "ability": _str(row, "ability"),
                "accept": _str(row, "accept"),
                "vote": _str(row, "vote"),
                "sort_order": index,
            }
            if not any(fields[key] for key in ("name", "ability", "accept", "vote")):
                continue
            if len(fields["name"]) > 255 or any(len(fields[key]) > 64 for key in ("ability", "accept", "vote")):
                raise ValueError("经销商字段长度超出限制")
            next_integrators.append(fields)
        item.integrators.all().delete()
        for row in next_integrators:
            CrmOpportunityIntegrator.objects.create(
                integrator_id=row["integrator_id"],
                opportunity=item,
                name=row["name"],
                ability=row["ability"],
                accept=row["accept"],
                vote=row["vote"],
                sort_order=row["sort_order"],
            )
    if isinstance(data.get("competitors"), list):
        if len(data["competitors"]) > 100:
            raise ValueError("竞品最多100条")
        next_competitors = []
        for index, row in enumerate(data["competitors"]):
            if not isinstance(row, dict):
                continue
            fields = {
                "competitor_id": _str(row, "id") or _id("comp"),
                "vendor": _str(row, "vendor"),
                "detail": _str(row, "detail"),
                "sort_order": index,
            }
            if not (fields["vendor"] or fields["detail"]):
                continue
            if len(fields["vendor"]) > 255:
                raise ValueError("竞品名称不能超过255个字符")
            next_competitors.append(fields)
        item.competitors.all().delete()
        for row in next_competitors:
            CrmOpportunityCompetitor.objects.create(
                competitor_id=row["competitor_id"],
                opportunity=item,
                vendor=row["vendor"],
                detail=row["detail"],
                sort_order=row["sort_order"],
            )


def _other_business_year(value) -> int | None:
    try:
        year = int(value)
    except (TypeError, ValueError):
        return None
    return year if CRM_OTHER_BUSINESS_MIN_YEAR <= year <= CRM_OTHER_BUSINESS_MAX_YEAR else None


def _other_business_type(value) -> str | None:
    normalized = str(value or CrmOtherBusinessYear.BUSINESS_TYPE_OTHER).strip().lower()
    return normalized if normalized in CRM_OTHER_BUSINESS_TYPE_LABELS else None


def _other_business_amounts(value) -> dict[int, Decimal]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("月份金额格式错误") from exc
    if not isinstance(value, dict):
        raise ValueError("月份金额格式错误")
    maximum = Decimal("99999999999999.99")
    amounts: dict[int, Decimal] = {}
    for month, _field_name in CRM_OTHER_BUSINESS_MONTH_FIELDS:
        raw_value = value.get(str(month), value.get(f"{month:02d}", value.get(month, 0)))
        try:
            amount = Decimal(str(raw_value or 0)).quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(f"{month}月金额格式错误") from exc
        if amount < 0 or amount > maximum:
            raise ValueError(f"{month}月金额超出允许范围")
        amounts[month] = amount
    return amounts


def _other_business_contributor_user_ids() -> tuple[str, ...]:
    configured_user_ids = [
        str(user_id or "").strip()
        for user_id, _name in CRM_OTHER_BUSINESS_CONTRIBUTORS
        if str(user_id or "").strip()
    ]
    current_user_ids = {
        str(user_id)
        for user_id in Employee.objects.filter(
            user_id__in=configured_user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("user_id", flat=True)
    }
    return tuple(user_id for user_id in configured_user_ids if user_id in current_user_ids)


def _other_business_record_amounts(record) -> dict[int, Decimal]:
    return {
        month: Decimal(str(getattr(record, field_name, 0) or 0)) if record is not None else Decimal("0")
        for month, field_name in CRM_OTHER_BUSINESS_MONTH_FIELDS
    }


def _other_business_live_amounts(
    business_type: str,
    year: int,
    *,
    for_update: bool = False,
) -> tuple[dict[int, Decimal], dict[str, CrmOtherBusinessContributorYear]]:
    queryset = CrmOtherBusinessContributorYear.objects.filter(
        business_type=business_type,
        year=year,
        employee_id__in=_other_business_contributor_user_ids(),
    )
    if for_update:
        queryset = queryset.select_for_update()
    records = {str(item.employee_id): item for item in queryset}
    live_amounts = {month: Decimal("0") for month, _field_name in CRM_OTHER_BUSINESS_MONTH_FIELDS}
    for item in records.values():
        for month, field_name in CRM_OTHER_BUSINESS_MONTH_FIELDS:
            live_amounts[month] += Decimal(str(getattr(item, field_name, 0) or 0))
    return live_amounts, records


def _ensure_other_business_access(request, *, admin_only: bool = False) -> JsonResponse | None:
    context = _crm_request_context(request)
    if context["is_admin"]:
        return None
    user_id = str(get_request_permission_user_id(request) or _actor(request) or "").strip()
    if not admin_only and user_id in _other_business_contributor_user_ids():
        return None
    if admin_only:
        return JsonResponse({"error": "只有CRM管理员可以管理附件"}, status=403)
    return JsonResponse({"error": "只有CRM管理员或指定填报人员可以查看此数据"}, status=403)


def _serialize_other_business_year(
    record: CrmOtherBusinessYear | None,
    year: int,
    business_type: str,
    request,
) -> dict:
    live_amounts, contributor_records = _other_business_live_amounts(business_type, year)
    contributor_user_ids = _other_business_contributor_user_ids()
    context = _crm_request_context(request)
    actor_user_id = str(get_request_permission_user_id(request) or _actor(request) or "").strip()
    contributors = []
    for user_id, fallback_name in CRM_OTHER_BUSINESS_CONTRIBUTORS:
        if user_id not in contributor_user_ids:
            continue
        contributor_record = contributor_records.get(user_id)
        contributor_amounts = _other_business_record_amounts(contributor_record)
        contributors.append({
            "userId": user_id,
            "name": fallback_name,
            "monthlyAmounts": {
                str(month): float(contributor_amounts[month])
                for month, _field_name in CRM_OTHER_BUSINESS_MONTH_FIELDS
            },
            "totalAmount": float(sum(contributor_amounts.values(), Decimal("0"))),
            "revision": str(contributor_record.revision if contributor_record is not None else 0),
            "canEdit": bool(context["is_admin"] or actor_user_id == user_id),
            "updatedAt": (
                contributor_record.updated_at.isoformat()
                if contributor_record is not None and contributor_record.updated_at
                else ""
            ),
            "updatedBy": contributor_record.updated_by if contributor_record is not None else "",
        })
    attachment = None
    if record is not None and record.attachment_path:
        attachment = {
            "name": record.attachment_name,
            "size": int(record.attachment_size or 0),
            "contentType": record.attachment_content_type,
            "uploadedAt": record.attachment_uploaded_at.isoformat() if record.attachment_uploaded_at else "",
            "uploadedBy": record.attachment_uploaded_by,
        }
    return {
        "businessType": business_type,
        "businessTypeLabel": CRM_OTHER_BUSINESS_TYPE_LABELS[business_type],
        "year": year,
        "monthlyAmounts": {
            str(month): float(live_amounts[month])
            for month, _field_name in CRM_OTHER_BUSINESS_MONTH_FIELDS
        },
        "totalAmount": float(sum(live_amounts.values(), Decimal("0"))),
        "contributors": contributors,
        "canEditAttachment": bool(context["is_admin"]),
        "attachment": attachment,
        "revision": str(record.revision if record is not None else 0),
        "updatedAt": record.updated_at.isoformat() if record is not None and record.updated_at else "",
        "updatedBy": record.updated_by if record is not None else "",
    }


def _other_business_uploaded_file_error(uploaded) -> str:
    file_size = int(getattr(uploaded, "size", 0) or 0)
    if file_size <= 0:
        return "附件内容为空"
    if file_size > CRM_CONTRACT_ATTACHMENT_MAX_SIZE:
        return "附件不能超过10MB"
    extension = Path(str(uploaded.name or "")).suffix.lower()
    if extension not in CRM_CONTRACT_ATTACHMENT_ALLOWED_EXTENSIONS:
        return "附件文件类型不支持"
    content_type = str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip().lower()
    if content_type and content_type not in CRM_CONTRACT_ATTACHMENT_ALLOWED_CONTENT_TYPES:
        return "附件文件类型不支持"
    return ""


@csrf_exempt
@require_http_methods(["GET", "POST"])
def opportunity_other_business(request):
    denied = _ensure_other_business_access(request)
    if denied is not None:
        return denied
    data = request.POST if request.method == "POST" and request.POST else (_body(request) if request.method == "POST" else request.GET)
    year = _other_business_year(data.get("year"))
    if year is None:
        return JsonResponse({"error": "年份格式错误"}, status=400)
    business_type = _other_business_type(data.get("businessType"))
    if business_type is None:
        return JsonResponse({"error": "业务类型错误"}, status=400)
    if request.method == "GET":
        record = CrmOtherBusinessYear.objects.filter(business_type=business_type, year=year).first()
        return JsonResponse(_serialize_other_business_year(record, year, business_type, request))

    action = str(data.get("action") or "save_attachment").strip().lower()
    action = {
        "savecontributor": "save_contributor",
        "saveattachment": "save_attachment",
    }.get(action, action)
    if action not in {"save_contributor", "save_attachment"}:
        return JsonResponse({"error": "操作类型错误"}, status=400)

    if action == "save_contributor":
        if request.FILES:
            return JsonResponse({"error": "人员金额保存不接受附件"}, status=400)
        contributor_user_id = str(data.get("contributorUserId") or "").strip()
        if contributor_user_id not in _other_business_contributor_user_ids():
            return JsonResponse({"error": "填报人员错误"}, status=400)
        context = _crm_request_context(request)
        actor_user_id = str(get_request_permission_user_id(request) or _actor(request) or "").strip()
        if not context["is_admin"] and actor_user_id != contributor_user_id:
            return JsonResponse({"error": "只能填写本人的金额"}, status=403)
        contributor_employee = Employee.objects.filter(
            user_id=contributor_user_id,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).first()
        if contributor_employee is None:
            return JsonResponse({"error": "填报人员账号不存在、已离职或已禁用"}, status=409)
        try:
            amounts = _other_business_amounts(data.get("monthlyAmounts", {}))
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
        expected_contributor_revision = str(data.get("contributorRevision") or "0").strip()
        actor = _actor(request)
        try:
            with transaction.atomic():
                record = CrmOtherBusinessYear.objects.select_for_update().filter(
                    business_type=business_type,
                    year=year,
                ).first()
                if record is None:
                    record = CrmOtherBusinessYear.objects.create(
                        business_type=business_type,
                        year=year,
                        created_by=actor,
                    )
                contributor_record = CrmOtherBusinessContributorYear.objects.select_for_update().filter(
                    business_type=business_type,
                    year=year,
                    employee_id=contributor_user_id,
                ).first()
                current_contributor_revision = str(
                    contributor_record.revision if contributor_record is not None else 0
                )
                if expected_contributor_revision != current_contributor_revision:
                    return JsonResponse({
                        "error": f"{contributor_employee.name}的数据已被修改，请刷新后重试",
                        "contributorRevision": current_contributor_revision,
                    }, status=409)
                contributor_created = contributor_record is None
                if contributor_record is None:
                    contributor_record = CrmOtherBusinessContributorYear(
                        business_type=business_type,
                        year=year,
                        employee=contributor_employee,
                        created_by=actor,
                    )
                for month, field_name in CRM_OTHER_BUSINESS_MONTH_FIELDS:
                    setattr(contributor_record, field_name, amounts[month])
                contributor_record.updated_by = actor
                contributor_record.revision = int(current_contributor_revision) + 1
                contributor_record.save()

                live_amounts, _records = _other_business_live_amounts(
                    business_type,
                    year,
                    for_update=True,
                )
                for month, field_name in CRM_OTHER_BUSINESS_MONTH_FIELDS:
                    setattr(record, field_name, live_amounts[month])
                record.updated_by = actor
                record.revision = int(record.revision or 0) + 1
                record.save()
        except IntegrityError:
            return JsonResponse({"error": "人员金额保存失败，请重试"}, status=500)
        return JsonResponse(
            _serialize_other_business_year(record, year, business_type, request),
            status=201 if contributor_created else 200,
        )

    denied = _ensure_other_business_access(request, admin_only=True)
    if denied is not None:
        return denied
    uploaded_files = request.FILES.getlist("attachment")
    if not uploaded_files:
        return JsonResponse({"error": "请选择要上传的附件"}, status=400)
    if len(uploaded_files) > 1:
        return JsonResponse({"error": "每个年份只能上传一个附件"}, status=400)
    uploaded = uploaded_files[0] if uploaded_files else None
    if uploaded is not None:
        upload_error = _other_business_uploaded_file_error(uploaded)
        if upload_error:
            return JsonResponse({"error": upload_error}, status=400)

    expected_revision = str(data.get("revision") or "0").strip()
    actor = _actor(request)
    new_disk_path: Path | None = None
    try:
        with transaction.atomic():
            record = CrmOtherBusinessYear.objects.select_for_update().filter(
                business_type=business_type,
                year=year,
            ).first()
            current_revision = str(record.revision if record is not None else 0)
            if expected_revision != current_revision:
                return JsonResponse({
                    "error": f"{CRM_OTHER_BUSINESS_TYPE_LABELS[business_type]}数据已被修改，请刷新后重试",
                    "revision": current_revision,
                }, status=409)
            created = record is None
            if record is None:
                record = CrmOtherBusinessYear(business_type=business_type, year=year, created_by=actor)
            old_attachment_path = str(record.attachment_path or "")
            if uploaded is not None:
                target_dir = _other_business_attachment_root() / business_type / str(year)
                target_dir.mkdir(parents=True, exist_ok=True)
                original_name = Path(str(uploaded.name or "附件")).name or "附件"
                suffix = re.sub(r"[^A-Za-z0-9.]", "", Path(original_name).suffix)[:16]
                safe_stem = _safe_filename_part(Path(original_name).stem, "file")
                new_disk_path = target_dir / f"{uuid.uuid4().hex}_{safe_stem}{suffix}"
                with new_disk_path.open("wb") as target:
                    for chunk in uploaded.chunks():
                        target.write(chunk)
                record.attachment_name = original_name
                record.attachment_path = new_disk_path.relative_to(_other_business_attachment_files_root()).as_posix()
                record.attachment_size = int(getattr(uploaded, "size", 0) or 0)
                record.attachment_content_type = str(getattr(uploaded, "content_type", "") or "")[:128]
                record.attachment_uploaded_at = timezone.now()
                record.attachment_uploaded_by = actor

            record.updated_by = actor
            record.revision = int(current_revision) + 1
            record.save()
            if uploaded is not None and old_attachment_path and old_attachment_path != record.attachment_path:
                transaction.on_commit(lambda path=old_attachment_path: _delete_other_business_attachment(path))
    except (IntegrityError, OSError):
        if new_disk_path is not None:
            _delete_other_business_attachment(new_disk_path.relative_to(_other_business_attachment_files_root()).as_posix())
        return JsonResponse({"error": "其他业务保存失败，请重试"}, status=500)
    return JsonResponse(
        _serialize_other_business_year(record, year, business_type, request),
        status=201 if created else 200,
    )


@csrf_exempt
@require_GET
def opportunity_other_business_attachment(request, year: int):
    denied = _ensure_other_business_access(request)
    if denied is not None:
        return denied
    normalized_year = _other_business_year(year)
    if normalized_year is None:
        return JsonResponse({"error": "年份格式错误"}, status=400)
    business_type = _other_business_type(request.GET.get("businessType"))
    if business_type is None:
        return JsonResponse({"error": "业务类型错误"}, status=400)
    record = CrmOtherBusinessYear.objects.filter(
        business_type=business_type,
        year=normalized_year,
    ).first()
    if record is None or not record.attachment_path:
        return JsonResponse({"error": "附件不存在"}, status=404)
    disk_path = _other_business_attachment_disk_path(record.attachment_path)
    if disk_path is None or not disk_path.exists() or not disk_path.is_file():
        return JsonResponse({"error": "附件不存在"}, status=404)
    filename = record.attachment_name or disk_path.name
    content_type = record.attachment_content_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return FileResponse(disk_path.open("rb"), as_attachment=True, filename=filename, content_type=content_type)


@csrf_exempt
@require_http_methods(["POST"])
def opportunity_contract_attachment_upload(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    opportunity_id = str(request.POST.get("opportunityId") or "").strip()
    historical_request_id = request.POST.get("historicalRequestId")
    historical_scope = ""
    if historical_request_id is not None:
        from .workbench_historical import RECEIPT, issue_upload_receipt, upload_scope

        if opportunity_id and not opportunity_id.startswith("new-"):
            return JsonResponse({"error": "补录合同附件不能关联既有商机"}, status=400)
        try:
            historical_scope = upload_scope(request, historical_request_id)
        except ValueError as error:
            return JsonResponse({"error": str(error)}, status=getattr(error, "status", 400))
    _cleanup_orphan_contract_attachments()
    if opportunity_id and not opportunity_id.startswith("new-"):
        item = _filter_opportunity_queryset_for_crm(
            request,
            CrmOpportunity.objects.filter(opportunity_id=opportunity_id, deleted_at__isnull=True),
        ).first()
        if item is None:
            return JsonResponse({"error": "商机不存在"}, status=404)
        if not _can_edit_opportunity(request, item):
            return _crm_record_forbidden()
    else:
        denied = _ensure_not_opportunity_readonly(request)
        if denied is not None:
            return denied

    uploaded_files = request.FILES.getlist("files") or request.FILES.getlist("file")
    if not uploaded_files:
        return JsonResponse({"error": "请选择要上传的合同文件"}, status=400)
    if len(uploaded_files) > CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_REQUEST:
        return JsonResponse({"error": f"一次最多上传{CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_REQUEST}个合同文件"}, status=400)
    for uploaded in uploaded_files:
        file_size = int(getattr(uploaded, "size", 0) or 0)
        if file_size <= 0:
            return JsonResponse({"error": f"合同文件「{uploaded.name}」内容为空"}, status=400)
        if file_size > CRM_CONTRACT_ATTACHMENT_MAX_SIZE:
            return JsonResponse({"error": f"合同文件「{uploaded.name}」不能超过10MB"}, status=400)
        extension = Path(str(uploaded.name or "")).suffix.lower()
        if extension not in CRM_CONTRACT_ATTACHMENT_ALLOWED_EXTENSIONS:
            return JsonResponse({"error": f"合同文件「{uploaded.name}」的文件类型不支持"}, status=400)
        content_type = str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip().lower()
        if content_type and content_type not in CRM_CONTRACT_ATTACHMENT_ALLOWED_CONTENT_TYPES:
            return JsonResponse({"error": f"合同文件「{uploaded.name}」的文件类型不支持"}, status=400)

    scope = historical_scope or (_safe_filename_part(opportunity_id, "") if opportunity_id and not opportunity_id.startswith("new-") else "")
    if not scope:
        scope = f"draft-{_safe_filename_part(_actor(request), 'user')}"
    scope_root = _contract_attachment_root() / scope
    existing_files = [path for path in scope_root.rglob("*") if path.is_file()] if scope_root.exists() else []
    existing_size = sum(path.stat().st_size for path in existing_files)
    incoming_size = sum(int(getattr(uploaded, "size", 0) or 0) for uploaded in uploaded_files)
    if len(existing_files) + len(uploaded_files) > CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY:
        return JsonResponse({"error": f"每个商机最多保留{CRM_CONTRACT_ATTACHMENT_MAX_FILES_PER_OPPORTUNITY}个合同文件"}, status=400)
    if existing_size + incoming_size > CRM_CONTRACT_ATTACHMENT_MAX_TOTAL_SIZE:
        return JsonResponse({"error": "每个商机的合同文件总容量不能超过100MB"}, status=400)
    month = timezone.localdate().strftime("%Y%m")
    target_dir = _contract_attachment_root() / scope / month
    target_dir.mkdir(parents=True, exist_ok=True)

    now = timezone.now().isoformat()
    actor = _actor(request)
    attachments = []
    for uploaded in uploaded_files:
        original_name = Path(str(uploaded.name or "合同文件")).name or "合同文件"
        suffix = re.sub(r"[^A-Za-z0-9.]", "", Path(original_name).suffix)[:16]
        safe_stem = _safe_filename_part(Path(original_name).stem, "file")
        stored_name = f"{uuid.uuid4().hex}_{safe_stem}{suffix}"
        output_path = target_dir / stored_name
        with output_path.open("wb") as target:
            for chunk in uploaded.chunks():
                target.write(chunk)
        relative_path = str(output_path.relative_to(_contract_attachment_files_root())).replace(os.sep, "/")
        attachment = {
            "id": f"contract-file-{uuid.uuid4().hex[:12]}",
            "name": original_name,
            "path": relative_path,
            "size": int(getattr(uploaded, "size", 0) or 0),
            "uploadedAt": now,
            "uploadedBy": actor,
        }
        if historical_scope:
            attachment[RECEIPT] = issue_upload_receipt(historical_scope, attachment)
        attachments.append(attachment)
    return JsonResponse({"items": attachments}, status=201)


@csrf_exempt
@require_GET
def opportunity_contract_attachment_download(request, opportunity_id: str, attachment_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.filter(opportunity_id=opportunity_id),
    ).first()
    if item is None:
        return JsonResponse({"error": "商机不存在"}, status=404)
    attachments = _opportunity_contract_attachments(item)
    attachment = next((row for row in attachments if str(row.get("id") or "") == str(attachment_id or "")), None)
    if attachment is None:
        return JsonResponse({"error": "合同文件不存在"}, status=404)
    disk_path = _contract_attachment_disk_path(attachment.get("path"))
    if disk_path is None or not disk_path.exists() or not disk_path.is_file():
        return JsonResponse({"error": "合同文件不存在"}, status=404)
    filename = str(attachment.get("name") or disk_path.name)
    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return FileResponse(disk_path.open("rb"), as_attachment=True, filename=filename, content_type=content_type)


def _opportunity_export_filtered_items(
    request,
    params,
    *,
    include_failed: bool = False,
    include_integrators: bool = False,
) -> list[CrmOpportunity]:
    prefetch_fields = []
    if include_integrators:
        prefetch_fields.append("integrators")
    qs = (
        CrmOpportunity.objects
        .select_related("customer")
        .prefetch_related(*prefetch_fields)
        .filter(deleted_at__isnull=True)
    )
    if not include_failed:
        qs = qs.exclude(status=OPPORTUNITY_STATUS_FAILED)
    customer_id = _str(params, "customerId").strip()
    lead_source = _str(params, "leadSource").strip()
    lecai_announcement_id = _str(params, "lecaiAnnouncementId").strip()
    year = _str(params, "year").strip()
    months = _opportunity_export_month_values(_str(params, "months").strip() or _str(params, "month").strip())
    province = _str(params, "province").strip()
    owner = _str(params, "owner").strip()
    order_type = _str(params, "orderType").strip()
    stage = _str(params, "stage").strip()
    stages_raw = _str(params, "stages").strip()
    project_situations = _opportunity_project_situations_from_param(
        _str(params, "projectSituations").strip() or _str(params, "projectSituation").strip()
    )
    name = _str(params, "name").strip()
    customer_name = _str(params, "customerName").strip()
    search = _str(params, "q").strip() or _str(params, "search").strip()
    department = _str(params, "department").strip() or _str(params, "dept").strip()
    business_user_id = _str(params, "businessUserId").strip() or _str(params, "business_user_id").strip()
    business_user = _str(params, "businessUser").strip() or _str(params, "business").strip()
    starred = _truthy_query_param(params.get("starred"))
    integration_work_preset = _opportunity_integration_work_preset_key(
        _str(params, "integrationWorkPreset").strip()
    )
    has_integration_work_preset_filter = bool(_str(params, "integrationWorkPreset").strip())

    if customer_id:
        qs = qs.filter(customer_id=customer_id)
    if lead_source:
        qs = qs.filter(lead_source=lead_source)
    if lecai_announcement_id:
        qs = qs.filter(lecai_announcement_id=lecai_announcement_id)
    if year:
        qs = qs.filter(
            Q(project_time__startswith=year)
            | (Q(project_time="") & Q(expected_close_date__startswith=year))
        )
    if province:
        qs = qs.filter(province_query([province], prefix="customer__"))
    if owner:
        qs = qs.filter(owner=owner)
    if order_type:
        qs = qs.filter(order_type=order_type)
    if project_situations:
        qs = qs.filter(project_situation__in=project_situations)
    if stages_raw:
        stage_values = [
            _normalize_opportunity_stage(value, default="")
            for value in re.split(r"[,，;；|]", stages_raw)
            if str(value or "").strip()
        ]
        stage_values = [value for value in _unique_strings(stage_values) if value]
        if "__none__" in stage_values:
            qs = qs.none()
        elif stage_values:
            qs = qs.filter(stage__in=stage_values)
    elif stage:
        qs = qs.filter(stage=_normalize_opportunity_stage(stage, default=""))
    if name:
        qs = qs.filter(name__icontains=name)
    if customer_name:
        qs = qs.filter(customer_name__icontains=customer_name)
    if search:
        qs = qs.filter(Q(name__icontains=search) | Q(customer_name__icontains=search))
    if starred:
        star_user_id = _opportunity_star_user_id(request)
        if star_user_id:
            starred_ids = CrmOpportunityStar.objects.filter(user_id=star_user_id).values_list("opportunity_id", flat=True)
            qs = qs.filter(opportunity_id__in=starred_ids)
        else:
            qs = qs.none()

    items = list(_filter_opportunity_queryset_for_crm(request, qs))
    if months:
        items = [
            item for item in items
            if _opportunity_export_month_value(item) in months
        ]
    if has_integration_work_preset_filter:
        if not integration_work_preset:
            items = []
        else:
            items = [
                item for item in items
                if _normalize_opportunity_order_type(item.order_type) == "项目销售"
                and _opportunity_integration_work_preset_key(item.integration_work_types) == integration_work_preset
            ]
    _attach_crm_department_rows(items, lambda item: item.owner_user_id)
    if department:
        items = [
            item for item in items
            if department in {
                str(row.get("name") or "").strip()
                for row in getattr(item, "_crm_departments", [])
                if str(row.get("name") or "").strip()
            }
        ]
    if business_user_id or business_user:
        business_rows_by_owner = _opportunity_business_rows_by_owner()
        business_user_name_by_id = {}
        if business_user:
            all_business_user_ids = {
                row_business_user_id
                for rows in business_rows_by_owner.values()
                for _department_name, row_business_user_id in rows
                if row_business_user_id
            }
            business_user_name_by_id = {
                employee.user_id: employee.name or employee.user_id
                for employee in Employee.objects.filter(
                    user_id__in=all_business_user_ids,
                    status=Employee.STATUS_ACTIVE,
                    account_status=Employee.ACCOUNT_ENABLED,
                )
            }

        def matches_business(item: CrmOpportunity) -> bool:
            row_business_user_id = _opportunity_business_user_id(item, business_rows_by_owner)
            if business_user_id and row_business_user_id != business_user_id:
                return False
            if business_user:
                label = str(business_user_name_by_id.get(row_business_user_id) or row_business_user_id or "").strip()
                if business_user not in {row_business_user_id, label}:
                    return False
            return True

        items = [item for item in items if matches_business(item)]
    items.sort(key=lambda item: (
        str(_normalize_opportunity_stage(item.stage) or ""),
        str(item.project_time or item.expected_close_date or ""),
        str(item.name or ""),
        str(item.opportunity_id or ""),
    ))
    return items


def _opportunity_business_rows_by_owner() -> dict[str, list[tuple[str, str]]]:
    raw_rows: list[tuple[str, str, str]] = []
    referenced_user_ids: set[str] = set()
    for region in get_crm_sales_org_setting_items():
        if not isinstance(region, dict):
            continue
        departments = region.get("departments") if isinstance(region.get("departments"), list) else []
        for department in departments:
            if not isinstance(department, dict):
                continue
            department_name = str(department.get("name") or "").strip()
            business_users = department.get("memberBusinessUsers") if isinstance(department.get("memberBusinessUsers"), dict) else {}
            for owner_user_id, business_user_id in business_users.items():
                owner_user_id = str(owner_user_id or "").strip()
                business_user_id = str(business_user_id or "").strip()
                if owner_user_id and business_user_id and owner_user_id != business_user_id:
                    raw_rows.append((owner_user_id, department_name, business_user_id))
                    referenced_user_ids.update((owner_user_id, business_user_id))
    current_user_ids = {
        str(user_id)
        for user_id in Employee.objects.filter(
            user_id__in=referenced_user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("user_id", flat=True)
    }
    rows_by_owner: dict[str, list[tuple[str, str]]] = {}
    for owner_user_id, department_name, business_user_id in raw_rows:
        if owner_user_id in current_user_ids and business_user_id in current_user_ids:
            rows_by_owner.setdefault(owner_user_id, []).append((department_name, business_user_id))
    return rows_by_owner


def _opportunity_owner_user_ids_for_business_user(business_user_id: str) -> set[str]:
    normalized_business_user_id = str(business_user_id or "").strip()
    if not normalized_business_user_id:
        return set()
    return {
        owner_user_id
        for owner_user_id, rows in _opportunity_business_rows_by_owner().items()
        if any(row_business_user_id == normalized_business_user_id for _department_name, row_business_user_id in rows)
    }


def _opportunity_business_user_id(
    item: CrmOpportunity,
    business_rows_by_owner: dict[str, list[tuple[str, str]]] | None = None,
) -> str:
    if business_rows_by_owner is None:
        prefetched_business_user_id = getattr(item, "_crm_business_user_id", None)
        if prefetched_business_user_id is not None:
            return str(prefetched_business_user_id or "").strip()
    owner_user_id = str(item.owner_user_id or "").strip()
    if not owner_user_id:
        return ""
    rows_by_owner = business_rows_by_owner if business_rows_by_owner is not None else _opportunity_business_rows_by_owner()
    business_rows = rows_by_owner.get(owner_user_id, [])
    if not business_rows:
        return ""
    department_rows = getattr(item, "_crm_departments", None)
    if department_rows is None:
        department_rows = _crm_enabled_department_rows_for_user(owner_user_id)
    department_names = {
        str(row.get("name") or "").strip()
        for row in department_rows
        if str(row.get("name") or "").strip()
    }
    fallback_business_user_id = ""
    for department_name, business_user_id in business_rows:
        if not fallback_business_user_id:
            fallback_business_user_id = business_user_id
        if not department_names or department_name in department_names:
            return business_user_id
    return fallback_business_user_id


def _attach_opportunity_business_users(items) -> None:
    item_list = list(items or [])
    if not item_list:
        return
    business_rows_by_owner = _opportunity_business_rows_by_owner()
    business_user_ids = {
        business_user_id
        for rows in business_rows_by_owner.values()
        for _department_name, business_user_id in rows
        if business_user_id
    }
    business_user_names = {
        str(user_id): str(name or "").strip()
        for user_id, name in Employee.objects.filter(
            user_id__in=business_user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        ).values_list("user_id", "name")
    }
    for item in item_list:
        business_user_id = _opportunity_business_user_id(item, business_rows_by_owner)
        item._crm_business_user_id = business_user_id
        item._crm_business_user_name = business_user_names.get(business_user_id, "")


def _opportunity_business_user_payload(item: CrmOpportunity) -> dict:
    business_user_id = _opportunity_business_user_id(item)
    business_user_name = getattr(item, "_crm_business_user_name", None)
    if business_user_name is None:
        business_user_name = (
            Employee.objects.filter(
                user_id=business_user_id,
                status=Employee.STATUS_ACTIVE,
                account_status=Employee.ACCOUNT_ENABLED,
            ).values_list("name", flat=True).first()
            if business_user_id
            else ""
        )
    business_user_name = str(business_user_name or "").strip()
    item._crm_business_user_id = business_user_id
    item._crm_business_user_name = business_user_name
    return {
        "businessUserId": business_user_id,
        "businessUserName": business_user_name,
        "businessUser": {
            "userId": business_user_id,
            "name": business_user_name,
        } if business_user_id else None,
    }


def _opportunity_integration_work_preset_key(value) -> str:
    if isinstance(value, str):
        normalized_types = _normalize_opportunity_integration_work_types(re.split(r"[+＋,，、\s]+", value))
    else:
        normalized_types = _normalize_opportunity_integration_work_types(value)
    key = tuple(normalized_types)
    return "+".join(key) if key in OPPORTUNITY_INTEGRATION_WORK_TYPE_PRESETS else ""


def _opportunity_integration_work_preset_display(item: CrmOpportunity) -> str:
    if _normalize_opportunity_order_type(item.order_type) != "项目销售":
        return "-"
    return _opportunity_integration_work_preset_key(item.integration_work_types) or "-"


def _opportunity_export_month_values(raw_value: str) -> set[str]:
    values = set()
    for value in re.split(r"[,，;；|]", str(raw_value or "")):
        normalized = str(value or "").strip().zfill(2)
        if re.match(r"^(0[1-9]|1[0-2])$", normalized):
            values.add(normalized)
    return values


def _opportunity_export_month_value(item: CrmOpportunity) -> str:
    date_text = str(item.project_time or item.expected_close_date or "").strip()
    match = re.match(r"^\d{4}-(\d{1,2})", date_text)
    if match:
        normalized = str(match.group(1) or "").zfill(2)
        if re.match(r"^(0[1-9]|1[0-2])$", normalized):
            return normalized
    return ""


def _opportunity_project_situation_export(value: str) -> str:
    normalized = _normalize_opportunity_project_situation(value)
    if normalized == "主动项目":
        return "主动"
    if normalized == "被动项目":
        return "被动"
    return normalized


def _solution_products_export_project_values(item: CrmOpportunity) -> list:
    return [
        item.name,
        _normalize_opportunity_stage(item.stage),
        float(item.our_amount or 0),
        float(item.total_amount or 0),
        item.owner,
        item.customer_name,
        _opportunity_project_situation_export(item.project_situation),
        _normalize_opportunity_order_type(item.order_type),
    ]


def _solution_products_export_rows(
    items: list[CrmOpportunity],
    products_by_opportunity: dict[str, list[dict]],
) -> list[list]:
    rows = []
    for item in items:
        products = products_by_opportunity.get(item.opportunity_id, [])
        if not products:
            continue
        for index, product in enumerate(products):
            project_values = _solution_products_export_project_values(item) if index == 0 else ["", "", "", "", "", "", "", ""]
            product_values = [
                product.get("productName") or "",
                product.get("productAbbr") or "",
                product.get("productModel") or "",
                product.get("kingdeeCode") or "",
                product.get("quantity") or 0,
            ]
            rows.append(project_values + product_values)
    return rows


def _solution_products_unassigned_export_rows(
    items: list[CrmOpportunity],
    products_by_opportunity: dict[str, list[dict]],
) -> list[list]:
    return [
        _solution_products_export_project_values(item)
        for item in items
        if not products_by_opportunity.get(item.opportunity_id)
    ]


def _solution_product_export_stage_columns(params) -> list[str]:
    stages_raw = _str(params, "stages").strip()
    if stages_raw:
        raw_values = [str(value or "").strip() for value in re.split(r"[,，;；|]", stages_raw)]
        if "__none__" in raw_values:
            return []
        selected = {
            _normalize_opportunity_stage(value, default="")
            for value in raw_values
            if value
        }
        return [stage for stage in OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER if stage in selected]
    stage = _normalize_opportunity_stage(_str(params, "stage").strip(), default="")
    if stage:
        return [stage] if stage in OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER else []
    return list(OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER)


def _solution_product_summary_export_rows(
    items: list[CrmOpportunity],
    stage_columns: list[str],
    products_by_opportunity: dict[str, list[dict]],
) -> list[list]:
    if not stage_columns:
        return []
    stage_set = set(stage_columns)
    product_rows: list[tuple[CrmOpportunity, dict, str]] = []
    for item in items:
        stage = _normalize_opportunity_stage(item.stage)
        if stage not in stage_set:
            continue
        for product in products_by_opportunity.get(item.opportunity_id, []):
            product_rows.append((item, product, stage))
    groups: dict[tuple, dict] = {}
    for _item, product, stage in product_rows:
        category_a = str(product.get("categoryA") or "").strip()
        category_b = str(product.get("categoryB") or "").strip()
        key = (
            category_a,
            category_b,
            str(product.get("productKey") or ""),
            str(product.get("productName") or "").strip(),
            str(product.get("productAbbr") or "").strip(),
            str(product.get("productModel") or "").strip(),
            str(product.get("kingdeeCode") or "").strip(),
        )
        if key not in groups:
            groups[key] = {
                "categoryA": category_a,
                "categoryB": category_b,
                "productKey": key[2],
                "productName": key[3],
                "productAbbr": key[4],
                "isEliminated": bool(product.get("isEliminated")),
                "productModel": key[5],
                "kingdeeCode": key[6],
                "stageQuantities": {stage_name: 0.0 for stage_name in stage_columns},
            }
        groups[key]["stageQuantities"][stage] += float(product.get("quantity") or 0)

    items_for_export = []
    for item in groups.values():
        total = sum(float(item["stageQuantities"].get(stage, 0) or 0) for stage in stage_columns)
        if total <= 0:
            continue
        items_for_export.append({**item, "quantity": total})
    items_for_export.sort(key=lambda item: (
        str(item.get("categoryA") or ""),
        str(item.get("categoryB") or ""),
        -float(item.get("quantity") or 0),
        str(item.get("productName") or ""),
        str(item.get("productAbbr") or ""),
        str(item.get("productModel") or ""),
        str(item.get("productKey") or ""),
    ))
    return [
        [
            item["categoryA"],
            item["categoryB"],
            item["productName"],
            item["productAbbr"],
            "淘汰产品" if item["isEliminated"] else "-",
            item["productModel"],
            item["kingdeeCode"],
            *[float(item["stageQuantities"].get(stage, 0) or 0) for stage in stage_columns],
            float(item["quantity"] or 0),
        ]
        for item in items_for_export
    ]


def _opportunity_export_department_names(item: CrmOpportunity) -> str:
    names = [
        str(row.get("name") or "").strip()
        for row in getattr(item, "_crm_departments", [])
        if str(row.get("name") or "").strip()
    ]
    return "、".join(_unique_strings(names)) or ""


def _opportunity_export_province(item: CrmOpportunity) -> str:
    return str(getattr(item.customer, "province", "") or "").strip() or "-"


def _opportunity_export_project_time(item: CrmOpportunity) -> str:
    return str(item.project_time or item.expected_close_date or "").strip()[:7]


def _opportunity_export_integrator_names(item: CrmOpportunity) -> str:
    names = [
        str(row.name or "").strip()
        for row in item.integrators.all()
        if str(row.name or "").strip()
    ]
    return "、".join(_unique_strings(names))


def _opportunity_list_export_rows(
    items: list[CrmOpportunity],
    *,
    include_integrators: bool = False,
) -> list[list]:
    rows = []
    for index, item in enumerate(items, start=1):
        probability = int(item.probability or 0)
        our_amount = float(item.our_amount or 0)
        total_amount = float(item.total_amount or 0)
        row = [
            index,
            item.name,
            str(item.contract_no or "").strip() or "-",
            item.customer_name,
            _normalize_opportunity_stage(item.stage),
            _opportunity_export_department_names(item) or "-",
            item.owner or "-",
            _opportunity_project_situation_export(item.project_situation) or "-",
            _normalize_opportunity_order_type(item.order_type),
            _opportunity_integration_work_preset_display(item),
            _opportunity_export_province(item),
            _opportunity_export_project_time(item) or "-",
            total_amount,
            our_amount,
            probability / 100,
            our_amount * (probability / 100),
            item.purchase_need or "",
        ]
        if include_integrators:
            row.insert(4, _opportunity_export_integrator_names(item) or "-")
        rows.append(row)
    return rows


@require_GET
def opportunities_export(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        return JsonResponse({"error": "缺少 openpyxl，无法导出 Excel"}, status=500)

    include_integrators = _truthy_query_param(request.GET.get("includeDealers"))
    headers = [
        "序号",
        "商机名称",
        "合同编号",
        "客户名称",
        "阶段",
        "部门",
        "业务员",
        "主被动",
        "订单类型",
        "项目销售内容",
        "省份",
        "项目时间",
        "项目总金额",
        "我方金额",
        "成功率",
        "权重金额",
        "采购需求",
    ]
    widths = [8, 34, 22, 28, 14, 18, 14, 10, 14, 20, 14, 14, 16, 16, 10, 16, 36]
    if include_integrators:
        headers.insert(4, "经销商")
        widths.insert(4, 28)
    items = _opportunity_export_filtered_items(
        request,
        request.GET,
        include_failed=True,
        include_integrators=include_integrators,
    )

    wb = Workbook()
    ws = wb.active
    ws.title = "商机列表"
    ws.append(headers)
    for row in _opportunity_list_export_rows(items, include_integrators=include_integrators):
        ws.append(row)

    header_fill = PatternFill("solid", fgColor="EAF2FF")
    for cell in ws[1]:
        cell.font = Font(bold=True, color="1F2937")
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width
    contract_no_index = headers.index("合同编号")
    amount_indexes = [headers.index(name) for name in ("项目总金额", "我方金额", "权重金额")]
    probability_index = headers.index("成功率")
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        row[contract_no_index].data_type = "s"
        row[contract_no_index].number_format = '@'
        for column_index in amount_indexes:
            row[column_index].number_format = '#,##0.00'
        row[probability_index].number_format = '0%'
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    buffer = BytesIO()
    wb.save(buffer)
    filename = f"商机列表导出_{timezone.localtime().strftime('%Y%m%d_%H%M%S')}.xlsx"
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
    return response


def _solution_product_detail(item: CrmOpportunity, product: dict) -> dict:
    return {
        "opportunityId": item.opportunity_id,
        "projectName": item.name,
        "stage": _normalize_opportunity_stage(item.stage),
        "status": _normalize_opportunity_status(item.status),
        "ourAmount": float(item.our_amount or 0),
        "totalAmount": float(item.total_amount or 0),
        "owner": item.owner,
        "customerName": item.customer_name,
        "projectSituation": _opportunity_project_situation_export(item.project_situation),
        "orderType": _normalize_opportunity_order_type(item.order_type),
        **product,
    }


def _solution_products_for_items(items: list[CrmOpportunity]) -> dict[str, list[dict]]:
    records = fetch_mall_solution_products(
        [item.opportunity_id for item in items],
        include_all_current_solutions=True,
    )
    return solution_products_by_opportunity(records)


@require_GET
def solution_products_stats(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    product_key = str(request.GET.get("productKey") or "").strip()
    if not product_key:
        product_archive_id = _int_or_none(request.GET.get("productId"))
        if product_archive_id:
            product_key = f"archive:{product_archive_id}"
    opportunity_items = _opportunity_export_filtered_items(request, request.GET)
    try:
        products_by_opportunity = _solution_products_for_items(opportunity_items)
    except MallSolutionProductsError as exc:
        logger.warning("Mall solution product statistics lookup failed: %s", exc)
        return JsonResponse({"error": str(exc)}, status=502)

    if product_key:
        detail_rows = [
            _solution_product_detail(item, product)
            for item in opportunity_items
            for product in products_by_opportunity.get(item.opportunity_id, [])
            if product.get("productKey") == product_key
        ]
        return JsonResponse({"items": detail_rows, "total": len(detail_rows)})

    grouped: dict[str, dict] = {}
    for item in opportunity_items:
        stage = _normalize_opportunity_stage(item.stage)
        if stage not in OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER:
            continue
        for product in products_by_opportunity.get(item.opportunity_id, []):
            key = str(product.get("productKey") or "").strip()
            if not key:
                continue
            if key not in grouped:
                grouped[key] = {
                    **product,
                    "stageQuantities": {
                        stage_name: 0.0
                        for stage_name in OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER
                    },
                    "stageAmounts": {
                        stage_name: 0.0
                        for stage_name in OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER
                    },
                    "stageLineCounts": {
                        stage_name: 0
                        for stage_name in OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER
                    },
                }
            grouped[key]["stageQuantities"][stage] += float(product.get("quantity") or 0)
            grouped[key]["stageAmounts"][stage] += float(product.get("lineAmount") or 0)
            grouped[key]["stageLineCounts"][stage] += 1

    items = []
    for product in grouped.values():
        stage_quantities = product["stageQuantities"]
        stage_amounts = product["stageAmounts"]
        stage_line_counts = product["stageLineCounts"]
        quantity = sum(stage_quantities.values())
        line_amount = sum(stage_amounts.values())
        items.append({
            **product,
            "solutionPenetrationQuantity": stage_quantities.get("方案渗透", 0),
            "preBidPreparationQuantity": stage_quantities.get("标前准备", 0),
            "tenderOnlineQuantity": stage_quantities.get("挂网投标", 0),
            "winningConfirmationQuantity": stage_quantities.get("中标待签", 0),
            "quantity": quantity,
            "lineAmount": line_amount,
            "lineCount": sum(stage_line_counts.values()),
        })
    items.sort(key=lambda item: (
        -float(item.get("quantity") or 0),
        str(item.get("productName") or ""),
        str(item.get("productAbbr") or ""),
        str(item.get("productModel") or ""),
        str(item.get("productKey") or ""),
    ))
    return JsonResponse({
        "items": items,
        "summary": {
            "productCount": len(items),
            "quantity": sum(item["quantity"] for item in items),
            "lineAmount": sum(item["lineAmount"] for item in items),
            "lineCount": sum(item["lineCount"] for item in items),
            "stageAmounts": {
                stage: sum(float(item["stageAmounts"].get(stage) or 0) for item in items)
                for stage in OPPORTUNITY_SOLUTION_PRODUCT_STATS_STAGE_ORDER
            },
        },
    })


@require_GET
def solution_products_export(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        return JsonResponse({"error": "缺少 openpyxl，无法导出 Excel"}, status=500)

    project_headers = ["项目名称", "项目阶段", "我方金额", "总金额", "业务员", "终端用户", "主被动", "产品集成"]
    product_headers = ["产品名称", "产品简称", "产品型号", "金蝶代码", "数量"]
    product_sheet_headers = project_headers + product_headers
    stage_columns = _solution_product_export_stage_columns(request.GET)
    summary_headers = ["类型一", "类型二", "产品名称", "产品简称", "是否淘汰", "产品型号", "金蝶代码", *stage_columns, "总和"]
    items = _opportunity_export_filtered_items(request, request.GET)
    try:
        products_by_opportunity = _solution_products_for_items(items)
    except MallSolutionProductsError as exc:
        logger.warning("Mall solution product export lookup failed: %s", exc)
        return JsonResponse({"error": str(exc)}, status=502)
    wb = Workbook()
    summary_ws = wb.active
    summary_ws.title = "产品明细"
    summary_ws.append(summary_headers)
    for row in _solution_product_summary_export_rows(items, stage_columns, products_by_opportunity):
        summary_ws.append(row)

    ws = wb.create_sheet("方案产品表")
    ws.append(product_sheet_headers)
    for row in _solution_products_export_rows(items, products_by_opportunity):
        ws.append(row)

    unassigned_ws = wb.create_sheet("无方案产品项目")
    unassigned_ws.append(project_headers)
    for row in _solution_products_unassigned_export_rows(items, products_by_opportunity):
        unassigned_ws.append(row)

    header_fill = PatternFill("solid", fgColor="EAF2FF")

    def style_export_sheet(
        sheet,
        widths: list[int],
        *,
        amount_columns: tuple[int, ...] = (),
        quantity_columns: tuple[int, ...] = (),
    ) -> None:
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="1F2937")
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for index, width in enumerate(widths, start=1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)
            for column_index in amount_columns:
                if column_index <= len(row) and isinstance(row[column_index - 1].value, (int, float)):
                    row[column_index - 1].number_format = '#,##0.00'
            for column_index in quantity_columns:
                if column_index > len(row):
                    continue
                quantity_cell = row[column_index - 1]
                if isinstance(quantity_cell.value, (int, float)):
                    quantity_cell.number_format = '0.###'
        sheet.freeze_panes = "A2"

    summary_quantity_columns = tuple(range(8, 8 + len(stage_columns) + 1))
    style_export_sheet(
        summary_ws,
        [18, 22, 24, 24, 12, 22, 18, *([12] * len(stage_columns)), 12],
        quantity_columns=summary_quantity_columns,
    )
    style_export_sheet(
        ws,
        [32, 14, 14, 14, 12, 28, 10, 14, 24, 24, 22, 18, 10],
        amount_columns=(3, 4),
        quantity_columns=(13,),
    )
    style_export_sheet(unassigned_ws, [32, 14, 14, 14, 12, 28, 10, 14], amount_columns=(3, 4))

    buffer = BytesIO()
    wb.save(buffer)
    filename = f"方案产品导出_{timezone.localtime().strftime('%Y%m%d_%H%M%S')}.xlsx"
    response = HttpResponse(
        buffer.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename)}"
    return response


@require_GET
def opportunity_mall_amounts(request):
    from .special_prices import active_quote, project_amounts

    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied

    opportunity_id = _str(request.GET, "opportunityId").strip()
    if "opportunityId" in request.GET and not opportunity_id:
        return JsonResponse({"error": "商机标识不能为空"}, status=400)
    source_queryset = CrmOpportunity.objects.filter(deleted_at__isnull=True)
    if opportunity_id:
        source_queryset = source_queryset.filter(opportunity_id=opportunity_id)
    visible = _filter_opportunity_queryset_for_crm(request, source_queryset)
    visible_opportunity_ids = list(visible.values_list("opportunity_id", flat=True))
    if opportunity_id and not visible_opportunity_ids:
        return JsonResponse({"error": "商机不存在或当前账号无权访问"}, status=404)
    try:
        items = fetch_mall_opportunity_amounts(visible_opportunity_ids)
    except MallOpportunityAmountError as exc:
        logger.warning("Mall opportunity amount lookup failed: %s", exc)
        return JsonResponse({"error": str(exc)}, status=502)
    by_id = {item["opportunityId"]: item for item in items}
    for item_id, quote, amount in visible.exclude(special_price_quote={}).values_list("pk", "special_price_quote", "our_amount"):
        quote = active_quote(quote, amount)
        if quote:
            by_id[item_id] = project_amounts(quote, by_id.get(item_id, {"opportunityId": item_id}))
    return JsonResponse({"items": list(by_id.values())})


@csrf_exempt
@require_http_methods(["GET", "POST"])
def opportunities_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        include_deleted = request.GET.get("includeDeleted") in {"1", "true", "yes"}
        only_deleted = request.GET.get("onlyDeleted") in {"1", "true", "yes"}
        count_only = request.GET.get("countOnly") in {"1", "true", "yes"}
        customer_id = _str(request.GET, "customerId").strip()
        lead_source = _str(request.GET, "leadSource").strip()
        lecai_announcement_id = _str(request.GET, "lecaiAnnouncementId").strip()
        year = _str(request.GET, "year").strip()
        keyword = _str(request.GET, "q").strip()
        view_mode = _str(request.GET, "view").strip().lower()
        include_stage_history = request.GET.get("includeStageHistory") in {"1", "true", "yes"}
        board_view = view_mode == "board"
        list_lite_view = view_mode == "list-lite"
        has_extra_filter = bool(lead_source or lecai_announcement_id or year or count_only or keyword or include_stage_history)
        can_use_default_cache = not include_deleted and not only_deleted and not customer_id and not has_extra_filter and not list_lite_view
        if board_view and can_use_default_cache:
            cache_key = _opportunity_board_response_cache_key(request)
            cached = _cached_response_payload(cache_key)
            if cached is not None:
                return JsonResponse({**cached, "cacheHit": True})
            payload = _build_opportunity_board_response(request)
            _set_cached_response_payload(cache_key, payload)
            return JsonResponse(payload)
        if can_use_default_cache:
            cache_key = _opportunity_list_response_cache_key(request)
            cached = _cached_response_payload(cache_key)
            if cached is not None:
                return JsonResponse({**cached, "cacheHit": True})
        qs = CrmOpportunity.objects.select_related("customer", "signing_customer").all()
        if only_deleted:
            qs = qs.filter(deleted_at__isnull=False)
        elif not include_deleted:
            qs = qs.filter(deleted_at__isnull=True)
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        if lead_source:
            qs = qs.filter(lead_source=lead_source)
        if lecai_announcement_id:
            qs = qs.filter(lecai_announcement_id=lecai_announcement_id)
        if year:
            qs = qs.filter(
                Q(project_time__startswith=year)
                | (Q(project_time="") & Q(expected_close_date__startswith=year))
            )
        if keyword:
            qs = qs.filter(
                Q(opportunity_id__icontains=keyword)
                | Q(name__icontains=keyword)
                | Q(customer_name__icontains=keyword)
                | Q(owner__icontains=keyword)
                | Q(stage__icontains=keyword)
                | Q(status__icontains=keyword)
            )
        if board_view:
            qs = _opportunity_board_queryset(qs)
        elif list_lite_view:
            qs = _opportunity_list_lite_queryset(qs)
        if count_only:
            return JsonResponse({
                "total": _filter_opportunity_queryset_for_crm(request, qs).count(),
            })
        filtered_qs = _filter_opportunity_queryset_for_crm(request, qs)
        pagination_requested = list_lite_view and (
            request.GET.get("page") is not None or request.GET.get("pageSize") is not None
        )
        page = _positive_int_query_param(request.GET.get("page"), 1, maximum=100000) if pagination_requested else 1
        page_size = _positive_int_query_param(request.GET.get("pageSize"), 20, maximum=100) if pagination_requested else 0
        total = filtered_qs.count() if pagination_requested else None
        if pagination_requested:
            filtered_qs = filtered_qs[(page - 1) * page_size: page * page_size]
        opportunities = list(filtered_qs)
        _attach_crm_department_rows(opportunities, lambda item: item.owner_user_id)
        _attach_opportunity_business_users(opportunities)
        _prefetch_opportunity_stars(opportunities, request)
        opportunity_ids = [item.opportunity_id for item in opportunities]
        if board_view:
            _attach_opportunity_board_card_data(opportunities)
            integrators = (
                CrmOpportunityIntegrator.objects
                .filter(opportunity_id__in=opportunity_ids)
                .exclude(name="")
                .only("integrator_id", "opportunity_id", "name")
            )
            payload = {
                "items": [serialize_opportunity_board(item, request) for item in opportunities],
                "opportunityIntegrators": [serialize_integrator_board(item) for item in integrators],
                "opportunityCompetitors": [],
                "view": "board",
            }
        elif list_lite_view:
            integrators = CrmOpportunityIntegrator.objects.filter(opportunity_id__in=opportunity_ids)
            competitors = CrmOpportunityCompetitor.objects.filter(opportunity_id__in=opportunity_ids)
            payload = {
                "items": [serialize_opportunity_list_lite(item, request) for item in opportunities],
                "opportunityIntegrators": [serialize_integrator(item) for item in integrators],
                "opportunityCompetitors": [serialize_competitor(item) for item in competitors],
                "view": "list-lite",
            }
            if pagination_requested:
                total_pages = max(1, (total + page_size - 1) // page_size)
                payload.update({
                    "total": total,
                    "page": page,
                    "pageSize": page_size,
                    "totalPages": total_pages,
                    "hasNext": page < total_pages,
                })
        else:
            integrators = CrmOpportunityIntegrator.objects.filter(opportunity_id__in=opportunity_ids)
            competitors = CrmOpportunityCompetitor.objects.filter(opportunity_id__in=opportunity_ids)
            payload = {
                "items": [serialize_opportunity(item, request) for item in opportunities],
                "opportunityIntegrators": [serialize_integrator(item) for item in integrators],
                "opportunityCompetitors": [serialize_competitor(item) for item in competitors],
            }
        if include_stage_history:
            entry_times = _opportunity_scheme_penetration_entry_times(opportunity_ids)
            for item in payload["items"]:
                item["schemePenetrationAt"] = entry_times.get(item["id"], "")
        if can_use_default_cache:
            _set_cached_response_payload(cache_key, payload)
        return JsonResponse(payload)
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    data = _body(request)
    if data.get("createMode") == "stage":
        return JsonResponse({"error": "请先在商机看板创建和保存草稿"}, status=400)
    return _create_opportunity(request, data)


def _create_opportunity(request, data: dict, *, board_create: bool = False):
    stage_reason = _str(data, "stageReason").strip()
    status_reason = _str(data, "statusReason").strip()
    if not status_reason and _legacy_failed_stage_requested(data.get("stage")):
        status_reason = stage_reason
    item = CrmOpportunity(opportunity_id=(_str(data, "id") if not board_create else "") or _id("opp"))
    try:
        with transaction.atomic():
            if board_create:
                _validate_opportunity_board_create_fields(data)
            _apply_opportunity(item, data, request)
            if board_create:
                _apply_opportunity_board_create(item)
            if item.status == OPPORTUNITY_STATUS_FAILED and status_reason and not _contract_info_has_content(item.failure_reason):
                item.failure_reason = _sanitize_crm_rich_text_html(status_reason)
            if not item.name:
                return JsonResponse({"error": "商机名称不能为空"}, status=400)
            if item.customer is None:
                return JsonResponse({"error": "请选择有效客户"}, status=400)
            denied_core_required = _validate_opportunity_core_required(item, board_create=board_create)
            if denied_core_required is not None:
                return denied_core_required
            denied_manual_stage = _validate_manual_opportunity_stage_change("", item.stage)
            if denied_manual_stage is not None:
                return denied_manual_stage
            denied_bid_required = _validate_opportunity_bid_required(item)
            if denied_bid_required is not None:
                return denied_bid_required
            if not board_create:
                denied_project_info_required = _validate_opportunity_project_info_required(item)
                if denied_project_info_required is not None:
                    return denied_project_info_required
                denied_integration_required = _validate_opportunity_integration_required(item)
                if denied_integration_required is not None:
                    return denied_integration_required
                denied_win_required = _validate_opportunity_win_required(item)
                if denied_win_required is not None:
                    return denied_win_required
            denied_contract_required = _validate_opportunity_contract_required(item)
            if denied_contract_required is not None:
                return denied_contract_required
            denied_failure_required = _validate_opportunity_failure_required(item, status_reason)
            if denied_failure_required is not None:
                return denied_failure_required
            denied_owner = _validate_record_owner_identity(item.owner_user_id)
            if denied_owner is not None:
                return denied_owner
            if not _crm_employee_has_enabled_department_user_id(item.owner_user_id, _crm_request_context(request)["enabled_department_ids"]):
                return JsonResponse({"error": "业务员未启用CRM"}, status=403)
            if not _record_owner_is_accessible(request, item.owner, item.owner_user_id):
                return _opportunity_owner_forbidden()
            denied_lecai_operation = _validate_lecai_procurement_operation_for_opportunity(request, item)
            if denied_lecai_operation is not None:
                return denied_lecai_operation
            item.save(force_insert=board_create)
            _sync_lecai_procurement_status_for_opportunity(item)
            _replace_opportunity_children(item, data)
            _sync_customer_derived_metrics({item.customer_id})
            after = _opportunity_history_snapshot(item, include_children=True)
            change_lines = _history_create_lines(after, OPPORTUNITY_HISTORY_FIELDS)
            change_lines.extend(_child_history_added_line("经销商", row) for row in after.get("integrators", []))
            change_lines.extend(_child_history_added_line("竞品", row) for row in after.get("competitors", []))
            _record_crm_history(
                request,
                CrmHistoryLog.MODULE_OPPORTUNITY,
                item.opportunity_id,
                item.name,
                "create",
                _history_summary(f"新增商机「{item.name}」", change_lines),
            )
            _bump_customer_list_cache_version()
            _bump_opportunity_list_cache_version()
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    return JsonResponse({
        "item": serialize_opportunity(item, request),
        "integrators": [serialize_integrator(row) for row in item.integrators.all()],
        "competitors": [serialize_competitor(row) for row in item.competitors.all()],
    }, status=201)


def _contract_status_for_opportunity(item: CrmOpportunity) -> str:
    stage = _normalize_opportunity_stage(item.stage, default="")
    return "已签订" if stage == "已签合同" else "待审核"


def _contract_required_value(value) -> bool:
    return value is not None and str(value).strip() != ""


def _validate_crm_contract_lock_required(
    *,
    details: dict,
    contract_no: str,
    contract_type: str,
    seller_name: str,
    signing_date: str,
    buyer_name: str,
    contract_amount_raw,
    owner_user_id: str = "",
    business_user_id: str = "",
    require_attachments: bool = True,
    require_assigned_people: bool = False,
    error_prefix: str = "锁单前以下合同信息不能为空",
) -> None:
    missing = []

    required_text = (
        (contract_no, "合同编号"),
        (contract_type, "合同种类"),
        (buyer_name, "甲方（买方）"),
        (seller_name, "乙方（卖方）"),
        (signing_date, "签订日期"),
        (details.get("amountUppercase"), "总金额（大写）"),
    )
    missing.extend(label for value, label in required_text if not _contract_required_value(value))
    warranty_status = str(details.get("warrantyStatus") or "").strip()
    if warranty_status not in {"无", "有"}:
        missing.append("质保情况")
    elif warranty_status == "有" and not _contract_required_value(details.get("warrantyYears")):
        missing.append("质保年限")
    if not _contract_required_value(contract_amount_raw):
        missing.append("合同金额")
    if details.get("amountUppercaseReviewed") is not True:
        missing.append("总金额（大写）审核")

    attachments = details.get("attachments") if isinstance(details.get("attachments"), list) else []
    if require_attachments and not attachments:
        missing.append("双方盖章版合同附件")
    if require_assigned_people and not _contract_required_value(owner_user_id):
        missing.append("业务员")
    if require_assigned_people and not _contract_required_value(business_user_id):
        missing.append("商务")

    buyer_type = str(details.get("buyerType") or "").strip()
    if not _contract_required_value(buyer_type):
        missing.append("甲方来源")
    if buyer_type in {"终端用户", "经销商"} and not _contract_required_value(details.get("buyerSourceId")):
        missing.append("甲方来源客户")

    business_info_fields = (
        ("name", "名称"),
        ("taxNumber", "税号"),
        ("bankName", "开户行"),
        ("bankAccount", "账号"),
    )
    for party_key, party_label in (("buyerBusinessInfo", "甲方工商信息"), ("sellerBusinessInfo", "乙方工商信息")):
        info = details.get(party_key) if isinstance(details.get(party_key), dict) else {}
        for field_key, field_label in business_info_fields:
            if not _contract_required_value(info.get(field_key)):
                missing.append(f"{party_label}{field_label}")

    product_lines = details.get("productLines") if isinstance(details.get("productLines"), list) else []
    if not product_lines:
        missing.append("产品明细")
    for index, line in enumerate(product_lines, start=1):
        if not isinstance(line, dict):
            missing.append(f"第{index}条产品明细")
            continue
        for field_key, field_label in (
            ("productName", "产品名称"),
            ("specModel", "规格型号"),
            ("unit", "单位"),
            ("quantity", "数量"),
            ("salePrice", "含税单价"),
            ("taxRate", "税率"),
            ("brandModel", "品牌型号"),
            ("remark", "备注"),
        ):
            if not _contract_required_value(line.get(field_key)):
                missing.append(f"第{index}条{field_label}")

    payment = details.get("payment") if isinstance(details.get("payment"), dict) else {}
    if str(payment.get("mode") or "standard").strip() == "manual":
        if not _contract_required_value(payment.get("manualTerm")):
            missing.append("付款条款")
    elif not _contract_required_value(payment.get("advancePercent")):
        missing.append("预付款比例")

    delivery = details.get("delivery") if isinstance(details.get("delivery"), dict) else {}
    if not _contract_required_value(delivery.get("standardLeadDays")):
        missing.append("交货时间")
    if not _contract_required_value(delivery.get("address")):
        missing.append("交货地点")

    clauses = details.get("clauses") if isinstance(details.get("clauses"), dict) else {}
    clause_labels = {
        "quality": "质量与技术标准",
        "invoice": "发票开具",
        "custodySignoff": "保管权交接与签收",
        "ownershipTransfer": "货物物权交接",
        "breach": "违约责任",
        "forceMajeure": "不可抗力声明",
        "dispute": "纠纷解决方式",
        "other": "其他约定",
    }
    for key, label in clause_labels.items():
        if not _contract_required_value(clauses.get(key)):
            missing.append(label)

    if missing:
        # Preserve the first occurrence while keeping the response readable for
        # a form that has many empty fields.
        unique_missing = list(dict.fromkeys(missing))
        raise ValueError(f"{error_prefix}：{'、'.join(unique_missing)}")


def _contract_details_payload(value) -> dict:
    try:
        return _normalize_opportunity_contract_details(value)
    except (TypeError, ValueError):
        return _opportunity_contract_details_default()


def _ensure_contract_product_line_ids(details: dict) -> dict:
    product_lines = details.get("productLines") if isinstance(details.get("productLines"), list) else []
    seen = set()
    for line in product_lines:
        if not isinstance(line, dict):
            continue
        line_id = str(line.get("id") or "").strip()
        if not line_id or line_id in seen:
            line_id = f"contract-line-{uuid.uuid4().hex[:16]}"
            line["id"] = line_id
        seen.add(line_id)
    details["productLines"] = product_lines
    return details


def _contract_workflow_stage_for_item(item: CrmContract) -> str:
    stage = str(getattr(item, "workflow_stage", "") or "").strip()
    return stage if stage in CRM_CONTRACT_WORKFLOW_STAGES else "合同"


def _contract_split_products_from_details(details: dict) -> list[dict]:
    rows = []
    for line in details.get("productLines", []):
        if not isinstance(line, dict):
            continue
        rows.append({
            "id": f"split-line-{uuid.uuid4().hex[:16]}",
            "sourceContractLineId": str(line.get("id") or "").strip(),
            "productId": line.get("productId", ""),
            "kingdeeCode": str(line.get("kingdeeCode") or line.get("productCode") or "").strip(),
            "productName": str(line.get("productName") or "").strip(),
            "specModel": str(line.get("specModel") or "").strip(),
            "brandModel": str(line.get("brandModel") or "").strip(),
            "unit": str(line.get("unit") or "").strip(),
            "perUnitQuantity": 1,
            "quantity": line.get("quantity", 1),
            "remark": str(line.get("remark") or "").strip(),
        })
    return rows


def _normalize_contract_split_product_lines(value, details: dict, *, strict: bool) -> list[dict]:
    if not isinstance(value, list):
        if strict:
            raise ValueError("拆单产品格式不正确")
        return []
    if len(value) > CRM_CONTRACT_MAX_SPLIT_PRODUCT_LINES:
        if strict:
            raise ValueError(f"拆单产品最多{CRM_CONTRACT_MAX_SPLIT_PRODUCT_LINES}条")
        value = value[:CRM_CONTRACT_MAX_SPLIT_PRODUCT_LINES]
    contract_lines = {
        str(line.get("id") or "").strip(): line
        for line in details.get("productLines", [])
        if isinstance(line, dict) and str(line.get("id") or "").strip()
    }
    contract_line_ids = set(contract_lines)
    allowed_fields = {
        "id", "sourceContractLineId", "productId", "kingdeeCode", "productName",
        "specModel", "brandModel", "unit", "perUnitQuantity", "quantity", "remark",
    }
    seen_ids = set()
    normalized = []
    for index, raw_line in enumerate(value, start=1):
        if not isinstance(raw_line, dict):
            if strict:
                raise ValueError(f"第{index}条拆单产品格式不正确")
            continue
        _reject_contract_detail_unknown_keys(raw_line, allowed_fields, f"第{index}条拆单产品", strict=strict)
        line_id = _normalize_contract_detail_text(raw_line.get("id"), f"第{index}条拆单产品ID", 128, strict=strict)
        if not line_id:
            line_id = f"split-line-{uuid.uuid4().hex[:16]}"
        if line_id in seen_ids:
            if strict:
                raise ValueError("拆单产品ID不能重复")
            continue
        seen_ids.add(line_id)
        source_line_id = _normalize_contract_detail_text(
            raw_line.get("sourceContractLineId"),
            f"第{index}条拆单产品对应合同产品",
            128,
            strict=strict,
        )
        if strict and source_line_id not in contract_line_ids:
            raise ValueError(f"第{index}条拆单产品请选择对应合同产品")
        product_name = _normalize_contract_detail_text(
            raw_line.get("productName"),
            f"第{index}条拆单产品名称",
            255,
            strict=strict,
        )
        if strict and not product_name:
            raise ValueError(f"第{index}条拆单产品名称不能为空")
        unit = _normalize_contract_detail_text(raw_line.get("unit"), f"第{index}条拆单产品单位", 32, strict=strict)
        if strict and not unit:
            raise ValueError(f"第{index}条拆单产品单位不能为空")
        has_per_unit_quantity = raw_line.get("perUnitQuantity") not in (None, "")
        per_unit_quantity = _normalize_contract_detail_number(
            raw_line.get("perUnitQuantity"),
            f"第{index}条拆单产品单件用量",
            strict=strict if has_per_unit_quantity else False,
            maximum=Decimal("999999999"),
            decimal_places=3,
        )
        if has_per_unit_quantity:
            if per_unit_quantity == "" or Decimal(str(per_unit_quantity)) <= 0:
                if strict:
                    raise ValueError(f"第{index}条拆单产品单件用量必须大于0")
                continue
            source_quantity = _normalize_contract_detail_number(
                contract_lines.get(source_line_id, {}).get("quantity"),
                f"第{index}条拆单产品对应合同产品数量",
                strict=strict,
                maximum=Decimal("999999999"),
                decimal_places=3,
            )
            if source_quantity == "" or Decimal(str(source_quantity)) <= 0:
                if strict:
                    raise ValueError(f"第{index}条拆单产品对应合同产品数量必须大于0")
                continue
            actual_quantity = Decimal(str(source_quantity)) * Decimal(str(per_unit_quantity))
            if actual_quantity > Decimal("999999999"):
                if strict:
                    raise ValueError(f"第{index}条拆单产品实际数量超出允许范围")
                continue
            quantity = float(actual_quantity.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP))
        else:
            quantity = _normalize_contract_detail_number(
                raw_line.get("quantity"),
                f"第{index}条拆单产品数量",
                strict=strict,
                maximum=Decimal("999999999"),
                decimal_places=3,
            )
            if strict and (quantity == "" or Decimal(str(quantity)) <= 0):
                raise ValueError(f"第{index}条拆单产品数量必须大于0")
            # Legacy rows only stored the actual quantity. Keep them unchanged
            # until the user explicitly confirms a per-unit split quantity.
            per_unit_quantity = ""
        normalized.append({
            "id": line_id,
            "sourceContractLineId": source_line_id,
            "productId": _normalize_contract_detail_number(
                raw_line.get("productId"),
                f"第{index}条拆单产品来源产品ID",
                strict=strict,
                maximum=Decimal("9223372036854775807"),
                integer=True,
                allow_negative=True,
            ),
            "kingdeeCode": _normalize_contract_detail_text(raw_line.get("kingdeeCode"), f"第{index}条拆单产品金蝶代码", 128, strict=strict),
            "productName": product_name,
            "specModel": _normalize_contract_detail_text(raw_line.get("specModel"), f"第{index}条拆单产品规格型号", 255, strict=strict),
            "brandModel": _normalize_contract_detail_text(raw_line.get("brandModel"), f"第{index}条拆单产品品牌型号", 255, strict=strict),
            "unit": unit,
            "perUnitQuantity": per_unit_quantity,
            "quantity": quantity,
            "remark": _normalize_contract_detail_text(raw_line.get("remark"), f"第{index}条拆单产品备注", 2000, strict=strict),
        })
    if strict and not normalized:
        raise ValueError("请至少保留一条拆单产品")
    return normalized


def _validate_contract_products_against_shipments(item: CrmContract, details: dict) -> None:
    if not item.pk:
        return
    shipped_rows = CrmShipmentItem.objects.filter(
        shipment__contract=item,
        shipment__status=CrmShipmentRecord.STATUS_ACTIVE,
    ).values("product_line_id").annotate(total=Sum("shipped_quantity"))
    shipped_by_line = {
        str(row["product_line_id"]): Decimal(row["total"] or 0)
        for row in shipped_rows
    }
    if not shipped_by_line:
        return
    current_lines = {
        str(line.get("id") or "").strip(): line
        for line in details.get("productLines", [])
        if isinstance(line, dict) and str(line.get("id") or "").strip()
    }
    for line_id, shipped_quantity in shipped_by_line.items():
        line = current_lines.get(line_id)
        if line is None:
            raise ValueError("已有发货记录的合同产品不能删除")
        contract_quantity = _decimal(line.get("quantity"))
        if contract_quantity < shipped_quantity:
            product_name = str(line.get("productName") or "该产品").strip()
            raise ValueError(f"{product_name}已有发货数量{shipped_quantity:g}，合同数量不能低于已发数量")


def _can_edit_direct_contract(request, item: CrmContract) -> bool:
    if _is_crm_admin_request(request):
        return True
    user_id = str(get_request_permission_user_id(request) or "").strip()
    owner_user_id = str(item.owner_user_id or "").strip()
    assigned_user_id = owner_user_id or str(item.created_by or "").strip()
    return bool(user_id and user_id == assigned_user_id)


def _direct_contract_visible(request, item: CrmContract) -> bool:
    return _can_edit_direct_contract(request, item)


def serialize_crm_contract(item: CrmContract, request=None) -> dict:
    opportunity = item.opportunity
    contract_type, details = _normalize_contract_type_with_details(item.contract_type, item.details)
    product_lines = details.get("productLines") if isinstance(details.get("productLines"), list) else []
    contract_source = str(item.contract_source or "").strip()
    if contract_source not in CRM_CONTRACT_SOURCE_CHOICES:
        contract_source = "绑定商机" if opportunity is not None else "直接新增"
    if opportunity is not None:
        customer = opportunity.customer
        customer_business_info = {
            "name": customer.name if customer else "",
            "taxNumber": customer.tax_number if customer else "",
            "bankName": customer.bank_name if customer else "",
            "bankAccount": customer.bank_account if customer else "",
            "address": customer.business_address if customer else "",
            "phone": customer.business_phone if customer else "",
        }
        if item.assigned_people_initialized:
            business_user_id = item.business_user_id
            business_user_name = item.business_user_name
            owner = item.owner
            owner_user_id = item.owner_user_id
        else:
            business_user_id = _opportunity_business_user_id(opportunity)
            business_user_name = getattr(opportunity, "_crm_business_user_name", None)
            if business_user_name is None and business_user_id:
                business_user_name = Employee.objects.filter(
                    user_id=business_user_id,
                    status=Employee.STATUS_ACTIVE,
                    account_status=Employee.ACCOUNT_ENABLED,
                ).values_list("name", flat=True).first()
            owner = opportunity.owner
            owner_user_id = opportunity.owner_user_id
        can_edit = bool(request is not None and _can_edit_opportunity(request, opportunity))
        opportunity_name = str(opportunity.name or "").strip()
        name = item.project_name or opportunity_name
        customer_id = opportunity.customer_id or ""
        customer_name = customer.name if customer else opportunity.customer_name
        customer_province = opportunity.customer.province if customer else ""
        customer_city = opportunity.customer.city if customer else ""
        dealer_customer_id = opportunity.dealer_customer_id
        dealer_customer_name = opportunity.dealer_customer_name
        dealer_customer_province = opportunity.dealer_customer_province
        dealer_customer_city = opportunity.dealer_customer_city
        stage = _normalize_opportunity_stage(opportunity.stage)
        department = _crm_record_department_payload_for_item(opportunity, opportunity.owner_user_id).get("department", "")
        project_total_amount = item.project_total_amount or 0
    else:
        customer_business_info = item.customer_business_info if isinstance(item.customer_business_info, dict) else {}
        if not any(str(value or "").strip() for value in customer_business_info.values()):
            customer_business_info = details.get("buyerBusinessInfo") if isinstance(details.get("buyerBusinessInfo"), dict) else {}
        business_user_id = item.business_user_id
        business_user_name = item.business_user_name
        opportunity_name = ""
        can_edit = bool(request is not None and _can_edit_direct_contract(request, item))
        name = item.project_name or details.get("projectName") or ""
        customer_id = item.customer_id or ""
        customer_name = item.customer_name or details.get("customerName") or ""
        customer_province = item.customer_province or details.get("customerProvince") or ""
        customer_city = item.customer_city or details.get("customerCity") or ""
        dealer_customer_id = ""
        dealer_customer_name = ""
        dealer_customer_province = ""
        dealer_customer_city = ""
        stage = ""
        department = ""
        owner = item.owner
        owner_user_id = item.owner_user_id
        project_total_amount = item.project_total_amount or 0
    state = _managed_contract_state(item)
    can_edit = can_edit and not _contract_under_business_review(item)
    workflow = getattr(item, "workbench_workflow", None)
    board_fields = {}
    if workflow is not None and workflow.board_draft_id:
        from .opportunity_board import _draft_expired
        from .workbench_direct_contracts import field_payload

        board_fields["boardDirect"] = field_payload(workflow.board_draft)
        if state == "draft":
            can_edit = can_edit and get_request_permission_user_id(request) == workflow.board_draft.created_by and not _draft_expired(workflow.board_draft)
    return {
        "id": item.contract_id,
        "contractId": item.contract_id,
        "opportunityId": opportunity.opportunity_id if opportunity is not None else "",
        "opportunityName": opportunity_name,
        "contractSource": contract_source,
        "name": name,
        "customerId": customer_id,
        "customerName": customer_name,
        "customerBusinessInfo": customer_business_info,
        "customerProvince": customer_province,
        "customerCity": customer_city,
        "dealerCustomerId": dealer_customer_id,
        "dealerCustomerName": dealer_customer_name,
        "dealerCustomerProvince": dealer_customer_province,
        "dealerCustomerCity": dealer_customer_city,
        "stage": stage,
        # Keep the old response key for clients that still read it, but expose
        # only the active two-step contract workflow through both names.
        "contractStage": _contract_workflow_stage_for_item(item),
        "contractWorkflowStage": _contract_workflow_stage_for_item(item),
        "contractLocked": bool(item.contract_locked_at),
        "contractLockedAt": item.contract_locked_at.isoformat() if item.contract_locked_at else "",
        "contractLockedBy": item.contract_locked_by,
        "contractLockedByName": item.contract_locked_by_name,
        "splitProductLines": _normalize_contract_split_product_lines(item.split_product_lines, details, strict=False),
        "department": department,
        "owner": owner,
        "ownerUserId": owner_user_id,
        "businessUserId": business_user_id,
        "businessUserName": str(business_user_name or "").strip(),
        "contractNo": item.contract_no,
        "contractType": contract_type,
        # New records use sellerName. Keep signingCompany as a compatibility
        # alias for existing project/PDF integrations.
        "signingCompany": item.signing_company or item.seller_name,
        "signingDate": item.signing_date,
        "contractSigningDate": item.signing_date,
        "buyerName": item.buyer_name,
        "sellerName": item.seller_name or item.signing_company,
        "contractAmount": float(item.contract_amount or 0),
        "ourAmount": float(item.contract_amount or 0),
        "projectTotalAmount": float(project_total_amount),
        "totalAmount": float(project_total_amount),
        "productCount": len(product_lines),
        "contractAttachment": _contract_attachments_from_value(details.get("attachments")),
        "status": item.status or "待审核",
        "contractDetails": details,
        "auxiliaryExpenses": _normalize_opportunity_auxiliary_expenses(item.auxiliary_expenses),
        "details": details,
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "canEdit": can_edit and state not in {"pending", "approved", "voidPending", "void"},
        "canEditContractDetails": can_edit and state in {None, "draft"},
        **board_fields,
    }


def _contract_opportunity_for_request(request, opportunity_id: str):
    return _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.select_related("customer", "signing_customer").filter(
            opportunity_id=opportunity_id,
            deleted_at__isnull=True,
        ),
    ).first()


def _apply_crm_contract_assigned_people(item: CrmContract, data: dict, opportunity: CrmOpportunity | None):
    if opportunity is not None and not item.assigned_people_initialized:
        default_owner_user_id = str(opportunity.owner_user_id or "").strip()
        default_business_user_id = _opportunity_business_user_id(opportunity)
    else:
        default_owner_user_id = str(item.owner_user_id or "").strip()
        default_business_user_id = str(item.business_user_id or "").strip()

    owner_user_id = _str(data, "ownerUserId", default_owner_user_id).strip()[:64]
    business_user_id = _str(data, "businessUserId", default_business_user_id).strip()[:64]
    selected_user_ids = {value for value in (owner_user_id, business_user_id) if value}
    selected_people = {
        employee.user_id: employee
        for employee in Employee.objects.filter(
            user_id__in=selected_user_ids,
            status=Employee.STATUS_ACTIVE,
            account_status=Employee.ACCOUNT_ENABLED,
        )
    }
    if owner_user_id and owner_user_id not in selected_people:
        raise ValueError("业务员不存在、已离职或已禁用")
    if business_user_id and business_user_id not in selected_people:
        raise ValueError("商务不存在、已离职或已禁用")
    item.owner_user_id = owner_user_id
    item.owner = str(selected_people[owner_user_id].name if owner_user_id else "").strip()[:255]
    item.business_user_id = business_user_id
    item.business_user_name = str(
        selected_people[business_user_id].name if business_user_id else ""
    ).strip()[:255]
    item.assigned_people_initialized = True


def _apply_crm_contract(item: CrmContract, data: dict, opportunity: CrmOpportunity, request, *, is_new=False, board_direct=False):
    raw_source = _str(data, "contractSource", getattr(item, "contract_source", "绑定商机")).strip()
    contract_source = raw_source or ("绑定商机" if opportunity is not None else "直接新增")
    if contract_source not in CRM_CONTRACT_SOURCE_CHOICES:
        raise ValueError("合同来源不合法")
    if contract_source == "绑定商机" and opportunity is None:
        raise ValueError("绑定商机来源必须选择商机")
    if contract_source == "直接新增":
        opportunity = None
    item.contract_source = contract_source
    item.opportunity = opportunity
    details_value = data.get("contractDetails", data.get("details", item.details))
    try:
        details = _ensure_contract_product_line_ids(
            _normalize_opportunity_contract_details(details_value, strict=False),
        )
        auxiliary_expenses = _normalize_opportunity_auxiliary_expenses(
            data.get("auxiliaryExpenses", item.auxiliary_expenses),
            strict=False,
        )
    except ValueError as exc:
        raise ValueError(str(exc)) from exc

    contract_no = _normalize_contract_number_text(
        _str(data, "contractNo", details.get("contractNo", item.contract_no)),
        strict=True,
    )
    details["contractNo"] = contract_no
    contract_amount = _decimal(
        data.get("contractAmount", data.get("ourAmount", item.contract_amount)),
    )
    project_total_amount = _decimal(
        data.get(
            "projectTotalAmount",
            data.get(
                "totalAmount",
                item.project_total_amount if not is_new else (opportunity.total_amount if opportunity is not None else 0),
            ),
        ),
    )
    if not contract_amount.is_finite() or contract_amount < 0:
        raise ValueError("我方合同金额格式不正确")
    if not project_total_amount.is_finite() or project_total_amount < 0:
        raise ValueError("项目总金额格式不正确")
    item.contract_no = contract_no
    raw_contract_type = _str(data, "contractType", item.contract_type).strip()[:32]
    contract_type = OPPORTUNITY_CONTRACT_TYPE_ALIASES.get(raw_contract_type, raw_contract_type)
    if not contract_type and is_new:
        contract_type = "标准合同"
    if contract_type and contract_type not in OPPORTUNITY_CONTRACT_TYPE_CHOICES:
        raise ValueError("合同种类不合法")
    if contract_type != "非标合同":
        has_template_changes = bool(details.get("sectionOverrides"))
        contract_type = "标准合同"
        details["templateMode"] = "modified" if has_template_changes else "template"
    item.contract_type = contract_type
    if opportunity is not None:
        item.project_name = (
            _str(data, "projectName", data.get("name", item.project_name)).strip()
            or str(opportunity.name or "").strip()
        )[:255]
        item.customer_id = str(opportunity.customer_id or "").strip()[:64]
        item.customer_name = str(opportunity.customer_name or "").strip()[:255]
        customer = opportunity.customer
        item.customer_business_info = {
            "name": customer.name if customer else "",
            "taxNumber": customer.tax_number if customer else "",
            "bankName": customer.bank_name if customer else "",
            "bankAccount": customer.bank_account if customer else "",
            "address": customer.business_address if customer else "",
            "phone": customer.business_phone if customer else "",
        }
        item.customer_province = str(customer.province if customer else "").strip()[:64]
        item.customer_city = str(customer.city if customer else "").strip()[:64]
    else:
        item.project_name = _str(data, "projectName", data.get("name", item.project_name)).strip()[:255]
        item.customer_id = _str(
            data,
            "customerId",
            item.customer_id or details.get("buyerSourceId", ""),
        ).strip()[:64]
        item.customer_name = _str(
            data,
            "customerName",
            item.customer_name or details.get("buyerName", ""),
        ).strip()[:255]
        raw_business_info = data.get(
            "customerBusinessInfo",
            item.customer_business_info or details.get("buyerBusinessInfo", {}),
        )
        item.customer_business_info = _normalize_contract_business_info(
            raw_business_info,
            "客户工商信息",
            strict=False,
        )
        item.customer_province = _str(data, "customerProvince", item.customer_province).strip()[:64]
        item.customer_city = _str(data, "customerCity", item.customer_city).strip()[:64]
    _apply_crm_contract_assigned_people(item, data, opportunity)
    if not item.project_name:
        raise ValueError("项目名称不能为空")
    seller_name = _str(
        data,
        "sellerName",
        details.get("sellerName", item.seller_name or item.signing_company),
    ).strip()[:255]
    legacy_signing_company = _str(
        data,
        "signingCompany",
        item.signing_company or seller_name,
    ).strip()[:128]
    item.signing_company = (seller_name or legacy_signing_company)[:128]
    item.signing_date = _str(data, "signingDate", data.get("contractSigningDate", item.signing_date)).strip()[:32]
    item.buyer_name = _str(
        data,
        "buyerName",
        details.get("buyerName", item.buyer_name),
    ).strip()[:255]
    if not item.buyer_name and is_new and opportunity is not None and opportunity.customer is not None:
        item.buyer_name = str(
            opportunity.customer.name
            or opportunity.customer.name
            or opportunity.customer_name
            or "",
        ).strip()[:255]
    item.seller_name = seller_name or legacy_signing_company
    if item.buyer_name:
        details["buyerName"] = item.buyer_name
    if item.seller_name:
        details["sellerName"] = item.seller_name
    item.contract_amount = contract_amount
    item.project_total_amount = project_total_amount
    requested_status = _str(data, "status", item.status or "待审核").strip()
    item.status = requested_status if requested_status in {"待审核", "已签订", "已作废"} else "待审核"
    if board_direct:
        from .workbench_direct_contracts import validate_attachment_paths

        validate_attachment_paths(request, details, item.details)
    _validate_contract_products_against_shipments(item, details)
    item.details = details
    item.auxiliary_expenses = auxiliary_expenses
    if is_new:
        item.created_by = str(_crm_request_context(request).get("user_id") or "").strip()


def _contract_visible_queryset(request, queryset=None):
    queryset = queryset if queryset is not None else CrmContract.objects.all()
    visible_opportunities = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.filter(deleted_at__isnull=True),
    )
    current_user_id = get_request_permission_user_id(request)
    direct_visibility = Q(pk__in=[])
    if current_user_id:
        direct_visibility = Q(opportunity__isnull=True) & (
            Q(owner_user_id=current_user_id) | Q(owner_user_id="", created_by=current_user_id)
        )
    if _is_crm_admin_request(request):
        direct_visibility = Q(opportunity__isnull=True)
    return queryset.filter(deleted_at__isnull=True).filter(
        Q(opportunity_id__in=visible_opportunities.values("opportunity_id")) | direct_visibility,
    )


def _contract_under_business_review(item: CrmContract) -> bool:
    from .workbench_contracts import submitted_contract_reference

    submitted = submitted_contract_reference(item.opportunity)
    return submitted is not None and item.pk == submitted[0]


def _managed_contract_state(item: CrmContract) -> str | None:
    workflow = getattr(item, "workbench_workflow", None)
    return workflow.state if workflow is not None else None


def _managed_contract_fulfillment_locked(item: CrmContract) -> bool:
    state = _managed_contract_state(item)
    return item.status == "已作废" or bool(state is not None and (state != "signed" or item.status != "已签订"))


@csrf_exempt
@require_http_methods(["GET", "POST"])
def contracts_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        qs = _contract_visible_queryset(request, CrmContract.objects.select_related("opportunity", "opportunity__customer", "workbench_workflow"))
        params = request.GET
        keyword = _str(params, "q").strip()
        status = _str(params, "status").strip()
        project_name = _str(params, "projectName").strip()
        customer_name = _str(params, "customerName").strip()
        dealer_customer_name = _str(params, "dealerCustomerName").strip()
        contract_no = _str(params, "contractNo").strip()
        contract_type = _str(params, "contractType").strip()
        seller_name = _str(params, "sellerName").strip()
        signing_date = _str(params, "signingDate").strip()
        contract_amount_raw = _str(params, "contractAmount").strip()
        project_total_amount_raw = _str(params, "projectTotalAmount").strip()
        product_count_raw = _str(params, "productCount").strip()
        opportunity_id = _str(params, "opportunityId").strip()
        owner = _str(params, "owner").strip()
        business_user = _str(params, "businessUser").strip()
        workflow_stage = _str(params, "workflowStage").strip()
        numeric_filters = {}
        for parameter, raw_value, label in (
            ("contractAmount", contract_amount_raw, "合同金额"),
            ("projectTotalAmount", project_total_amount_raw, "项目总金额"),
        ):
            if not raw_value:
                continue
            try:
                normalized_value = Decimal(raw_value)
            except (InvalidOperation, TypeError, ValueError):
                return JsonResponse({"error": f"{label}筛选值格式不正确"}, status=400)
            if (
                not normalized_value.is_finite()
                or normalized_value < 0
                or normalized_value > OPPORTUNITY_CONTRACT_DETAIL_MAX_AMOUNT
            ):
                return JsonResponse({"error": f"{label}筛选值格式不正确"}, status=400)
            numeric_filters[parameter] = normalized_value
        product_count = None
        if product_count_raw:
            if not re.fullmatch(r"\d+", product_count_raw):
                return JsonResponse({"error": "产品数量筛选值必须是非负整数"}, status=400)
            product_count = int(product_count_raw)
        if keyword:
            qs = qs.filter(
                Q(contract_no__icontains=keyword)
                | Q(opportunity__name__icontains=keyword)
                | Q(opportunity__customer_name__icontains=keyword)
                | Q(buyer_name__icontains=keyword)
                | Q(signing_company__icontains=keyword)
                | Q(seller_name__icontains=keyword)
                | Q(owner__icontains=keyword)
                | Q(business_user_name__icontains=keyword)
            )
        if status:
            qs = qs.filter(status=status)
        if project_name:
            qs = qs.filter(
                Q(project_name__icontains=project_name)
                | Q(project_name="", opportunity__name__icontains=project_name)
                | Q(
                    project_name="",
                    opportunity__isnull=True,
                    details__projectName__icontains=project_name,
                ),
            )
        if customer_name:
            qs = qs.filter(
                Q(opportunity__isnull=False, opportunity__customer_name__icontains=customer_name)
                | Q(opportunity__isnull=True, customer_name__icontains=customer_name)
                | Q(
                    opportunity__isnull=True,
                    customer_name="",
                    details__customerName__icontains=customer_name,
                ),
            )
        if dealer_customer_name:
            qs = qs.filter(
                opportunity__dealer_customer_name__icontains=dealer_customer_name,
            )
        if contract_no:
            qs = qs.filter(contract_no__icontains=contract_no)
        if contract_type:
            qs = qs.filter(contract_type__icontains=contract_type)
        if seller_name:
            qs = qs.filter(
                Q(seller_name__icontains=seller_name)
                | Q(seller_name="", signing_company__icontains=seller_name),
            )
        if signing_date:
            qs = qs.filter(signing_date__icontains=signing_date)
        if "contractAmount" in numeric_filters:
            qs = qs.filter(contract_amount=numeric_filters["contractAmount"])
        if "projectTotalAmount" in numeric_filters:
            qs = qs.filter(project_total_amount=numeric_filters["projectTotalAmount"])
        if opportunity_id:
            qs = qs.filter(opportunity_id=opportunity_id)
        if owner:
            stored_owner_match = Q(owner__icontains=owner) | Q(owner_user_id__icontains=owner)
            opportunity_owner_match = (
                Q(opportunity__owner__icontains=owner)
                | Q(opportunity__owner_user_id__icontains=owner)
            )
            qs = qs.filter(
                (Q(opportunity__isnull=True) & stored_owner_match)
                | (Q(opportunity__isnull=False, assigned_people_initialized=True) & stored_owner_match)
                | (Q(opportunity__isnull=False, assigned_people_initialized=False) & opportunity_owner_match),
            )
        if business_user:
            stored_business_match = (
                Q(business_user_name__icontains=business_user)
                | Q(business_user_id__icontains=business_user)
            )
            business_rows_by_owner = _opportunity_business_rows_by_owner()
            derived_business_user_ids = {
                business_user_id
                for rows in business_rows_by_owner.values()
                for _department_name, business_user_id in rows
                if business_user_id
            }
            normalized_business_user = business_user.casefold()
            matching_derived_business_user_ids = {
                business_user_id
                for business_user_id in derived_business_user_ids
                if normalized_business_user in business_user_id.casefold()
            }
            matching_derived_business_user_ids.update(
                Employee.objects.filter(
                    user_id__in=derived_business_user_ids,
                    name__icontains=business_user,
                    status=Employee.STATUS_ACTIVE,
                    account_status=Employee.ACCOUNT_ENABLED,
                ).values_list("user_id", flat=True),
            )
            matching_derived_owner_user_ids = {
                owner_user_id for owner_user_id in business_rows_by_owner
                if _opportunity_business_user_id(
                    SimpleNamespace(owner_user_id=owner_user_id),
                    business_rows_by_owner,
                ) in matching_derived_business_user_ids
            }
            qs = qs.filter(
                ((Q(opportunity__isnull=True) | Q(assigned_people_initialized=True)) & stored_business_match)
                | Q(
                    opportunity__isnull=False,
                    assigned_people_initialized=False,
                    opportunity__owner_user_id__in=matching_derived_owner_user_ids,
                ),
            )
        if workflow_stage:
            workflow_stage_filter = Q(workflow_stage__iexact=workflow_stage)
            if workflow_stage == "合同":
                workflow_stage_filter |= ~Q(workflow_stage__in=CRM_CONTRACT_WORKFLOW_STAGES)
            qs = qs.filter(workflow_stage_filter)
        page = max(1, _int(params.get("page"), 1))
        page_size = min(100, max(1, _int(params.get("pageSize"), 20)))
        if product_count is None:
            total = qs.count()
            rows = list(qs[(page - 1) * page_size:page * page_size])
        else:
            matching_rows = [
                row
                for row in qs
                if len(_contract_details_payload(row.details).get("productLines", [])) == product_count
            ]
            total = len(matching_rows)
            rows = matching_rows[(page - 1) * page_size:page * page_size]
        _attach_opportunity_business_users([row.opportunity for row in rows if row.opportunity is not None])
        return JsonResponse({
            "items": [serialize_crm_contract(row, request) for row in rows],
            "total": total,
            "page": page,
            "pageSize": page_size,
            "totalPages": max(1, (total + page_size - 1) // page_size),
        })

    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    data = _body(request)
    contract_source = _str(data, "contractSource", "绑定商机").strip() or "绑定商机"
    board_direct = "boardDirect" in data
    if board_direct:
        from . import workbench_direct_contracts

        try:
            data = workbench_direct_contracts.create_payload(request, data)
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=getattr(exc, "status", 400))
    opportunity_id = _str(data, "opportunityId").strip()
    opportunity = None
    if contract_source == "绑定商机":
        opportunity = _contract_opportunity_for_request(request, opportunity_id)
        if opportunity is None:
            return JsonResponse({"error": "请选择有权限访问的项目"}, status=404)
        if not _can_edit_opportunity(request, opportunity):
            return _crm_record_forbidden()
    elif contract_source != "直接新增":
        return JsonResponse({"error": "合同来源不合法"}, status=400)
    item = CrmContract(
        contract_id=_id("contract"),
        opportunity=opportunity,
        status="待审核",
        contract_source=contract_source,
        created_by=str(_crm_request_context(request).get("user_id") or "").strip(),
    )
    try:
        with transaction.atomic():
            _apply_crm_contract(item, data, opportunity, request, is_new=True, board_direct=board_direct)
            if board_direct:
                workbench_direct_contracts.save_contract(request, item, data)
            else:
                item.save()
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=getattr(exc, "status", 400))
    except Exception:
        logger.exception("CRM contract create failed: opportunity_id=%s source=%s", opportunity_id, contract_source)
        return JsonResponse({"error": "合同保存失败，请联系管理员查看日志"}, status=500)
    _bump_opportunity_list_cache_version()
    return JsonResponse({
        "item": serialize_crm_contract(item, request),
        "opportunity": serialize_opportunity(opportunity, request) if opportunity is not None else None,
    }, status=201)


@csrf_exempt
@require_http_methods(["GET", "PUT", "POST", "DELETE"])
def contract_item(request, contract_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = CrmContract.objects.select_related(
        "opportunity",
        "opportunity__customer",
        "opportunity__signing_customer",
        "workbench_workflow",
    ).filter(
        contract_id=contract_id,
        deleted_at__isnull=True,
    ).first()
    if item is None:
        return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
    if item.opportunity is not None:
        if item.opportunity.deleted_at is not None or _contract_opportunity_for_request(request, item.opportunity_id) is None:
            return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
    elif not _direct_contract_visible(request, item):
        return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
    if request.method == "GET":
        if item.opportunity is not None:
            _attach_opportunity_business_users([item.opportunity])
        return JsonResponse({"item": serialize_crm_contract(item, request)})
    if request.method == "DELETE":
        if not (_can_edit_opportunity(request, item.opportunity) if item.opportunity is not None else _can_edit_direct_contract(request, item)):
            return _crm_record_forbidden()
        with transaction.atomic():
            item = CrmContract.objects.select_for_update().get(
                contract_id=contract_id,
                deleted_at__isnull=True,
            )
            if _contract_under_business_review(item):
                return JsonResponse({"error": "合同已提交商务审核，审核期间不能删除"}, status=409)
            if _managed_contract_state(item) is not None:
                return JsonResponse({"error": "合同已有办理记录，请通过合同工作流处理"}, status=409)
            if _contract_workflow_stage_for_item(item) == "拆单":
                return JsonResponse({"error": "合同已锁单，不能删除"}, status=409)
            if item.shipment_records.exists():
                return JsonResponse({"error": "合同已有发货流水，不能删除"}, status=409)
            item.deleted_at = timezone.now()
            item.save(update_fields=["deleted_at", "updated_at"])
        return JsonResponse({"item": serialize_crm_contract(item, request)})
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    if not (_can_edit_opportunity(request, item.opportunity) if item.opportunity is not None else _can_edit_direct_contract(request, item)):
        return _crm_record_forbidden()
    data = _body(request)
    action = _str(data, "action").strip()
    history_action = ""
    history_summary = ""
    try:
        with transaction.atomic():
            item = CrmContract.objects.select_for_update().get(
                contract_id=contract_id,
                deleted_at__isnull=True,
            )
            if _contract_under_business_review(item):
                return JsonResponse({"error": "合同已提交商务审核，审核期间不能修改"}, status=409)
            state = _managed_contract_state(item)
            if state not in {None, "draft", "signed"}:
                return JsonResponse({"error": "当前合同办理状态不能修改资料，请通过合同工作流处理"}, status=409)
            if state == "draft" and (
                action == "lock_contract" or _str(data, "status", item.status).strip() != item.status
                or _str(data, "contractSource", item.contract_source).strip() != item.contract_source
            ):
                return JsonResponse({"error": "请通过合同工作流更新合同状态或锁定合同"}, status=409)
            if state == "signed" and not action:
                return JsonResponse({"error": "合同已签订，正文不能修改"}, status=409)
            conflict = _record_revision_conflict(data, item, "合同")
            if conflict is not None:
                return conflict
            workflow_stage = _contract_workflow_stage_for_item(item)
            if action == "lock_contract":
                if workflow_stage == "拆单" or item.contract_locked_at:
                    return JsonResponse({"error": "合同已经锁单"}, status=409)
                if state != "signed":
                    _apply_crm_contract(item, data, item.opportunity, request)
                _validate_crm_contract_lock_required(
                    details=item.details,
                    contract_no=item.contract_no,
                    contract_type=item.contract_type,
                    seller_name=item.seller_name,
                    signing_date=item.signing_date,
                    buyer_name=item.buyer_name,
                    contract_amount_raw=item.contract_amount,
                    owner_user_id=item.owner_user_id,
                    business_user_id=item.business_user_id,
                    require_attachments=False,
                    require_assigned_people=True,
                    error_prefix="锁单前以下合同信息不能为空",
                )
                actor_user_id, actor_name = _actor_profile(request)
                item.workflow_stage = "拆单"
                item.contract_locked_at = timezone.now()
                item.contract_locked_by = actor_user_id
                item.contract_locked_by_name = actor_name
                item.split_product_lines = _contract_split_products_from_details(item.details)
                item.save()
                history_action = "锁单"
                history_summary = f"合同已锁定并进入拆单，共生成{len(item.split_product_lines)}条拆单产品"
            elif action == "unlock_contract":
                if not _is_crm_admin_request(request):
                    return JsonResponse({"error": "只有CRM管理员及以上可以解锁合同"}, status=403)
                if workflow_stage != "拆单" or not item.contract_locked_at:
                    return JsonResponse({"error": "合同当前未锁定"}, status=409)
                item.workflow_stage = "合同"
                item.contract_locked_at = None
                item.contract_locked_by = ""
                item.contract_locked_by_name = ""
                item.save(update_fields=[
                    "workflow_stage",
                    "contract_locked_at",
                    "contract_locked_by",
                    "contract_locked_by_name",
                    "updated_at",
                ])
                history_action = "解锁"
                history_summary = "合同已解锁，可重新编辑合同信息"
            elif action == "save_split_products":
                if workflow_stage != "拆单" or not item.contract_locked_at:
                    return JsonResponse({"error": "请先完成合同锁单"}, status=409)
                item.split_product_lines = _normalize_contract_split_product_lines(
                    data.get("splitProductLines"),
                    _contract_details_payload(item.details),
                    strict=True,
                )
                item.save(update_fields=["split_product_lines", "updated_at"])
                history_action = "编辑拆单"
                history_summary = f"保存拆单产品，共{len(item.split_product_lines)}条"
            elif action == "save_contract_attachments":
                if workflow_stage != "拆单" or not item.contract_locked_at:
                    return JsonResponse({"error": "合同尚未锁单，请通过合同编辑保存附件"}, status=409)
                details = _contract_details_payload(item.details)
                details["attachments"] = _normalize_contract_detail_attachment_files(
                    data.get("attachments"),
                    "合同附件",
                    strict=True,
                )
                item.details = details
                item.save(update_fields=["details", "updated_at"])
                history_action = "更新合同附件"
                history_summary = f"合同锁单后更新附件，共{len(details['attachments'])}个"
            else:
                if action:
                    return JsonResponse({"error": "合同工作流操作不合法"}, status=400)
                if workflow_stage == "拆单" or item.contract_locked_at:
                    return JsonResponse({"error": "合同已锁单，除合同附件和拆单产品外不能修改"}, status=409)
                workflow = getattr(item, "workbench_workflow", None)
                if workflow is not None and workflow.board_draft_id:
                    from . import workbench_direct_contracts

                    data = workbench_direct_contracts.edit_payload(request, item, workflow, data)
                    _apply_crm_contract(item, data, item.opportunity, request, board_direct=True)
                    workbench_direct_contracts.save_contract(request, item, data, workflow)
                else:
                    if "boardDirect" in data:
                        return JsonResponse({"error": "请从商机看板新增直接合同"}, status=400)
                    _apply_crm_contract(item, data, item.opportunity, request)
                    item.save()
    except CrmContract.DoesNotExist:
        return JsonResponse({"error": "合同不存在或已被删除"}, status=404)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=getattr(exc, "status", 400))
    except Exception:
        logger.exception("CRM contract update failed: contract_id=%s", contract_id)
        return JsonResponse({"error": "合同保存失败，请联系管理员查看日志"}, status=500)
    _bump_opportunity_list_cache_version()
    if history_action:
        _record_crm_history(
            request,
            "contract",
            item.contract_id,
            item.project_name or item.contract_no,
            history_action,
            history_summary,
        )
    return JsonResponse({
        "item": serialize_crm_contract(item, request),
        "opportunity": serialize_opportunity(item.opportunity, request) if item.opportunity is not None else None,
    })


@csrf_exempt
@require_http_methods(["POST"])
def contract_finance(request, contract_id: str):
    """Update only one contract's payment or invoice records."""
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    item = CrmContract.objects.select_related(
        "opportunity",
        "opportunity__customer",
        "opportunity__signing_customer",
    ).filter(
        contract_id=contract_id,
        deleted_at__isnull=True,
    ).first()
    if item is None:
        return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
    if item.opportunity is not None:
        if item.opportunity.deleted_at is not None or _contract_opportunity_for_request(request, item.opportunity_id) is None:
            return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
        can_edit = _can_edit_opportunity(request, item.opportunity)
    else:
        can_edit = _can_edit_direct_contract(request, item)
    if not can_edit:
        return _crm_record_forbidden()
    data = _body(request)
    kind = _str(data, "kind").strip()
    if kind not in {"payment", "invoice"}:
        return JsonResponse({"error": "财务记录类型不合法"}, status=400)
    records = data.get("records")
    if not isinstance(records, list):
        return JsonResponse({"error": "财务记录格式不正确"}, status=400)
    try:
        with transaction.atomic():
            item = CrmContract.objects.select_for_update().filter(pk=contract_id, deleted_at__isnull=True).first()
            if item is None or not _contract_visible_queryset(request).filter(pk=contract_id).exists():
                return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
            if _managed_contract_fulfillment_locked(item):
                return JsonResponse({"error": "当前合同状态不能登记财务流水"}, status=409)
            details = deepcopy(item.details) if isinstance(item.details, dict) else {}
            finance = details.get("finance") if isinstance(details.get("finance"), dict) else {"payments": [], "invoices": []}
            finance = {
                "payments": list(finance.get("payments") or []) if isinstance(finance.get("payments"), list) else [],
                "invoices": list(finance.get("invoices") or []) if isinstance(finance.get("invoices"), list) else [],
            }
            finance[kind + "s"] = _normalize_contract_finance_records(
                records,
                "收款记录" if kind == "payment" else "开票记录",
                kind=kind,
                strict=True,
            )
            details["finance"] = finance
            item.details = details
            item.save(update_fields=["details", "updated_at"])
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        logger.exception("CRM contract finance update failed: contract_id=%s", contract_id)
        return JsonResponse({"error": "财务记录保存失败，请联系管理员查看日志"}, status=500)
    _bump_opportunity_list_cache_version()
    return JsonResponse({
        "item": serialize_crm_contract(item, request),
        "opportunity": serialize_opportunity(item.opportunity, request) if item.opportunity is not None else None,
    })


def _shipment_visible_contract_queryset(request, queryset=None):
    queryset = queryset if queryset is not None else CrmContract.objects.all()
    queryset = queryset.filter(deleted_at__isnull=True)
    visible_opportunities = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.filter(deleted_at__isnull=True),
    )
    direct_visibility = Q(
        opportunity__isnull=True,
        created_by=get_request_permission_user_id(request),
    )
    if _is_crm_admin_request(request):
        direct_visibility = Q(opportunity__isnull=True)
    return queryset.filter(
        Q(opportunity_id__in=visible_opportunities.values("opportunity_id"))
        | direct_visibility,
    ).distinct()


def _shipment_contract_can_edit(request, contract: CrmContract) -> bool:
    if contract.opportunity is not None:
        return _can_edit_opportunity(request, contract.opportunity)
    return _can_edit_direct_contract(request, contract)


def _shipment_product_lines(contract: CrmContract) -> list[dict]:
    details = _contract_details_payload(contract.details)
    product_lines = details.get("productLines") if isinstance(details.get("productLines"), list) else []
    return [line for line in product_lines if isinstance(line, dict)]


def _shipment_active_totals(contract_ids, *, excluding_shipment_id: str = "") -> dict:
    query = CrmShipmentItem.objects.filter(
        shipment__contract_id__in=list(contract_ids),
        shipment__status=CrmShipmentRecord.STATUS_ACTIVE,
    )
    if excluding_shipment_id:
        query = query.exclude(shipment_id=excluding_shipment_id)
    rows = query.values("shipment__contract_id", "product_line_id").annotate(
        total=Sum("shipped_quantity"),
    )
    return {
        (str(row["shipment__contract_id"]), str(row["product_line_id"])): Decimal(row["total"] or 0)
        for row in rows
    }


def _shipment_decimal_payload(value: Decimal) -> float:
    return float(Decimal(value or 0).quantize(Decimal("0.01")))


def _shipment_contract_summary(
    contract: CrmContract,
    request,
    totals: dict,
    statistics: dict,
) -> dict:
    base = serialize_crm_contract(contract, request)
    product_rows = []
    total_quantity = Decimal("0.00")
    shipped_quantity = Decimal("0.00")
    for index, line in enumerate(_shipment_product_lines(contract)):
        line_id = str(line.get("id") or "").strip()
        if not line_id:
            line_id = f"legacy-contract-line-{index + 1}"
        quantity = max(Decimal("0.00"), _decimal(line.get("quantity")))
        shipped = max(Decimal("0.00"), totals.get((str(contract.contract_id), line_id), Decimal("0.00")))
        remaining = max(Decimal("0.00"), quantity - shipped)
        total_quantity += quantity
        shipped_quantity += min(quantity, shipped)
        product_rows.append({
            "productLineId": line_id,
            "productId": line.get("productId"),
            "kingdeeCode": str(line.get("kingdeeCode") or "").strip(),
            "productName": str(line.get("productName") or "").strip(),
            "specModel": str(line.get("specModel") or "").strip(),
            "brandModel": str(line.get("brandModel") or "").strip(),
            "unit": str(line.get("unit") or "").strip(),
            "contractQuantity": _shipment_decimal_payload(quantity),
            "shippedQuantity": _shipment_decimal_payload(shipped),
            "remainingQuantity": _shipment_decimal_payload(remaining),
            "fullyShipped": bool(quantity > 0 and remaining <= 0),
        })
    remaining_quantity = max(Decimal("0.00"), total_quantity - shipped_quantity)
    has_products = bool(product_rows)
    fully_shipped = bool(has_products and total_quantity > 0 and remaining_quantity <= 0)
    status = "已发完" if fully_shipped else "待发货" if has_products else "未配置产品"
    stats = statistics.get(str(contract.contract_id), {})
    return {
        **base,
        "shipmentStatus": status,
        "hasProducts": has_products,
        "fullyShipped": fully_shipped,
        "canShip": bool(
            base.get("canEdit")
            and str(contract.status or "") != "已作废"
            and has_products
            and remaining_quantity > 0
        ),
        "totalProductQuantity": _shipment_decimal_payload(total_quantity),
        "shippedProductQuantity": _shipment_decimal_payload(shipped_quantity),
        "remainingProductQuantity": _shipment_decimal_payload(remaining_quantity),
        "shipmentCount": int(stats.get("count") or 0),
        "lastShipmentDate": str(stats.get("last_date") or ""),
        "shipmentProducts": product_rows,
    }


def _shipment_visible_queryset(request, queryset=None):
    queryset = queryset if queryset is not None else CrmShipmentRecord.objects.all()
    visible_contracts = _shipment_visible_contract_queryset(
        request,
        CrmContract.objects.filter(deleted_at__isnull=True),
    )
    return queryset.filter(contract_id__in=visible_contracts.values("contract_id")).distinct()


def _shipment_creator_name(request, user_id: str) -> str:
    normalized = str(user_id or "").strip()
    if not normalized:
        return ""
    cache = getattr(request, "_crm_shipment_creator_names", None)
    if cache is None:
        cache = {}
        request._crm_shipment_creator_names = cache
    if normalized not in cache:
        cache[normalized] = str(
            Employee.objects.filter(user_id=normalized).values_list("name", flat=True).first()
            or normalized
        ).strip()
    return cache[normalized]


def _shipment_attachment_disk_path(path: str) -> Path | None:
    relative_path = str(path or "").strip().replace("\\", "/").lstrip("/")
    if not relative_path:
        return None
    root = (settings.BASE_DIR / "files" / CRM_SHIPMENT_ATTACHMENT_DIR).resolve()
    candidate = (settings.BASE_DIR / "files" / relative_path).resolve()
    if candidate != root and root not in candidate.parents:
        return None
    return candidate


def _serialize_shipment_attachment(value, shipment_id: str) -> dict:
    if not isinstance(value, dict):
        return {}
    attachment_id = str(value.get("id") or "").strip()
    payload = {
        "id": attachment_id,
        "name": str(value.get("name") or "").strip(),
        "path": str(value.get("path") or "").strip(),
        "size": int(value.get("size") or 0),
        "contentType": str(value.get("contentType") or value.get("content_type") or "").strip(),
        "uploadedAt": str(value.get("uploadedAt") or "").strip(),
        "uploadedBy": str(value.get("uploadedBy") or "").strip(),
    }
    if attachment_id and payload["path"]:
        payload["url"] = f"/api/crm/shipments/{shipment_id}/attachments/{attachment_id}"
    return payload


def serialize_crm_shipment(item: CrmShipmentRecord, request=None) -> dict:
    contract = item.contract
    can_edit = bool(
        request is not None
        and item.status == CrmShipmentRecord.STATUS_ACTIVE
        and _shipment_contract_can_edit(request, contract)
    )
    return {
        "id": item.shipment_id,
        "shipmentId": item.shipment_id,
        "contractId": item.contract_id,
        "contractNo": item.contract_no or contract.contract_no or "",
        "projectName": item.project_name or contract.project_name or "",
        "customerName": item.customer_name or contract.customer_name or "",
        "shipmentDate": item.shipment_date or "",
        "logisticsCompany": item.logistics_company or "",
        "trackingNo": item.tracking_no or "",
        "deliveryAddress": item.delivery_address or "",
        "note": item.note or "",
        "attachments": [
            _serialize_shipment_attachment(row, str(item.shipment_id))
            for row in (item.attachments if isinstance(item.attachments, list) else [])
            if isinstance(row, dict)
        ],
        "status": item.status or CrmShipmentRecord.STATUS_ACTIVE,
        "items": [
            {
                "id": row.item_id,
                "itemId": row.item_id,
                "productLineId": row.product_line_id,
                "productId": row.product_archive_id,
                "kingdeeCode": row.kingdee_code or "",
                "productName": row.product_name or "",
                "specModel": row.spec_model or "",
                "brandModel": row.brand_model or "",
                "unit": row.unit or "",
                "contractQuantity": _shipment_decimal_payload(row.contract_quantity_snapshot),
                "shippedQuantity": _shipment_decimal_payload(row.shipped_quantity),
            }
            for row in item.items.all()
        ],
        "totalQuantity": _shipment_decimal_payload(sum(
            (Decimal(row.shipped_quantity or 0) for row in item.items.all()),
            Decimal("0.00"),
        )),
        "createdBy": item.created_by or "",
        "createdByName": _shipment_creator_name(request, item.created_by) if request is not None else item.created_by or "",
        "updatedBy": item.updated_by or "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "canEdit": can_edit,
    }


def _shipment_text(data: dict, key: str, fallback: str, label: str, max_length: int) -> str:
    value = str(data.get(key, fallback) or "").strip()
    if len(value) > max_length:
        raise ValueError(f"{label}不能超过{max_length}个字符")
    return value


def _shipment_payload_values(
    request,
    data: dict,
    contract: CrmContract,
    shipment: CrmShipmentRecord | None = None,
) -> dict:
    shipment_date = _shipment_text(
        data,
        "shipmentDate",
        getattr(shipment, "shipment_date", timezone.localdate().isoformat()),
        "发货日期",
        32,
    )
    if not shipment_date:
        raise ValueError("请选择发货日期")
    try:
        datetime.strptime(shipment_date, "%Y-%m-%d")
    except ValueError:
        raise ValueError("发货日期格式不正确")
    raw_items = data.get("items")
    if raw_items is None and shipment is not None:
        raw_items = [
            {"productLineId": row.product_line_id, "quantity": row.shipped_quantity}
            for row in shipment.items.all()
        ]
    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("请至少选择一个发货产品")
    if len(raw_items) > 100:
        raise ValueError("单次发货最多选择100项产品")

    product_lines = _shipment_product_lines(contract)
    products = {
        str(line.get("id") or "").strip(): line
        for line in product_lines
        if str(line.get("id") or "").strip()
    }
    shipped_totals = _shipment_active_totals(
        [contract.contract_id],
        excluding_shipment_id=shipment.shipment_id if shipment is not None else "",
    )
    seen = set()
    normalized_items = []
    for index, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            raise ValueError("发货产品格式不正确")
        line_id = str(raw.get("productLineId") or raw.get("product_line_id") or "").strip()
        if not line_id or line_id not in products:
            raise ValueError(f"第{index + 1}项发货产品不存在或已被合同移除")
        if line_id in seen:
            raise ValueError("同一合同产品不能重复发货")
        seen.add(line_id)
        line = products[line_id]
        quantity = _invoice_amount(
            raw.get("quantity", raw.get("shippedQuantity")),
            f"第{index + 1}项发货数量",
            allow_blank=False,
        )
        if quantity <= 0:
            raise ValueError(f"第{index + 1}项发货数量必须大于0")
        contract_quantity = max(Decimal("0.00"), _decimal(line.get("quantity")))
        already_shipped = shipped_totals.get((str(contract.contract_id), line_id), Decimal("0.00"))
        remaining = max(Decimal("0.00"), contract_quantity - already_shipped)
        if quantity > remaining:
            product_name = str(line.get("productName") or f"第{index + 1}项产品").strip()
            raise ValueError(f"{product_name}本次发货数量超过待发数量{remaining:g}")
        product_archive_id = line.get("productId")
        try:
            product_archive_id = int(product_archive_id) if product_archive_id not in (None, "") else None
        except (TypeError, ValueError):
            product_archive_id = None
        normalized_items.append({
            "item_id": _id("shipment-item"),
            "product_line_id": line_id,
            "product_archive_id": product_archive_id,
            "kingdee_code": str(line.get("kingdeeCode") or "").strip()[:128],
            "product_name": str(line.get("productName") or "").strip()[:255],
            "spec_model": str(line.get("specModel") or "").strip()[:255],
            "brand_model": str(line.get("brandModel") or "").strip()[:255],
            "unit": str(line.get("unit") or "").strip()[:32],
            "contract_quantity_snapshot": contract_quantity,
            "shipped_quantity": quantity,
            "sort_order": index,
        })
    return {
        "shipment_date": shipment_date,
        "logistics_company": _shipment_text(data, "logisticsCompany", getattr(shipment, "logistics_company", ""), "物流公司", 128),
        "tracking_no": _shipment_text(data, "trackingNo", getattr(shipment, "tracking_no", ""), "物流单号", 128),
        "delivery_address": _shipment_text(data, "deliveryAddress", getattr(shipment, "delivery_address", ""), "收货地址", 2000),
        "note": _shipment_text(data, "note", getattr(shipment, "note", ""), "发货说明", 5000),
        "items": normalized_items,
    }


def _shipment_replace_items(shipment: CrmShipmentRecord, rows: list[dict]) -> None:
    shipment.items.all().delete()
    CrmShipmentItem.objects.bulk_create([
        CrmShipmentItem(shipment=shipment, **row) for row in rows
    ])


@csrf_exempt
@require_http_methods(["GET"])
def shipment_contracts_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    queryset = _shipment_visible_contract_queryset(
        request,
        CrmContract.objects.select_related("opportunity", "opportunity__customer"),
    )
    keyword = str(request.GET.get("q") or "").strip()
    if keyword:
        queryset = queryset.filter(
            Q(contract_no__icontains=keyword)
            | Q(project_name__icontains=keyword)
            | Q(customer_name__icontains=keyword)
            | Q(opportunity__name__icontains=keyword)
            | Q(opportunity__customer_name__icontains=keyword)
        )
    page = max(1, _int(request.GET.get("page"), 1))
    page_size = min(100, max(1, _int(request.GET.get("pageSize"), 20)))
    total = queryset.count()
    contracts = list(queryset[(page - 1) * page_size:page * page_size])
    _attach_opportunity_business_users([row.opportunity for row in contracts if row.opportunity is not None])
    contract_ids = [row.contract_id for row in contracts]
    totals = _shipment_active_totals(contract_ids)
    statistics = {
        str(row["contract_id"]): {
            "count": row["count"],
            "last_date": row["last_date"],
        }
        for row in CrmShipmentRecord.objects.filter(
            contract_id__in=contract_ids,
            status=CrmShipmentRecord.STATUS_ACTIVE,
        ).values("contract_id").annotate(count=Count("shipment_id"), last_date=Max("shipment_date"))
    }
    return JsonResponse({
        "items": [_shipment_contract_summary(row, request, totals, statistics) for row in contracts],
        "total": total,
        "page": page,
        "pageSize": page_size,
        "totalPages": max(1, (total + page_size - 1) // page_size),
    })


@csrf_exempt
@require_http_methods(["GET", "POST"])
def shipments_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        queryset = _shipment_visible_queryset(
            request,
            CrmShipmentRecord.objects.select_related(
                "contract", "contract__opportunity", "contract__opportunity__customer",
            ).prefetch_related("items"),
        )
        keyword = str(request.GET.get("q") or "").strip()
        status = str(request.GET.get("status") or "").strip()
        contract_id = str(request.GET.get("contractId") or "").strip()
        if keyword:
            queryset = queryset.filter(
                Q(tracking_no__icontains=keyword)
                | Q(contract_no__icontains=keyword)
                | Q(project_name__icontains=keyword)
                | Q(customer_name__icontains=keyword)
                | Q(items__product_name__icontains=keyword)
            ).distinct()
        if status:
            queryset = queryset.filter(status=status)
        if contract_id:
            queryset = queryset.filter(contract_id=contract_id)
        page = max(1, _int(request.GET.get("page"), 1))
        page_size = min(100, max(1, _int(request.GET.get("pageSize"), 20)))
        total = queryset.count()
        rows = list(queryset[(page - 1) * page_size:page * page_size])
        return JsonResponse({
            "items": [serialize_crm_shipment(row, request) for row in rows],
            "total": total,
            "page": page,
            "pageSize": page_size,
            "totalPages": max(1, (total + page_size - 1) // page_size),
        })

    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    data = _body(request)
    contract_id = str(data.get("contractId") or "").strip()
    if not contract_id:
        return JsonResponse({"error": "请选择合同"}, status=400)
    try:
        with transaction.atomic():
            contract = CrmContract.objects.select_for_update().filter(
                contract_id=contract_id,
                deleted_at__isnull=True,
            ).first()
            if contract is None or not _shipment_visible_contract_queryset(
                request,
                CrmContract.objects.filter(contract_id=contract_id),
            ).exists():
                return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
            if not _shipment_contract_can_edit(request, contract):
                return _crm_record_forbidden()
            if _managed_contract_fulfillment_locked(contract):
                raise ValueError("已作废合同不能登记发货" if contract.status == "已作废" else "当前合同状态不能登记发货")
            values = _shipment_payload_values(request, data, contract)
            item = CrmShipmentRecord.objects.create(
                shipment_id=_id("shipment"),
                contract=contract,
                contract_no=str(contract.contract_no or "").strip(),
                project_name=str(contract.project_name or getattr(contract.opportunity, "name", "") or "").strip(),
                customer_name=str(contract.customer_name or getattr(contract.opportunity, "customer_name", "") or "").strip(),
                shipment_date=values["shipment_date"],
                logistics_company=values["logistics_company"],
                tracking_no=values["tracking_no"],
                delivery_address=values["delivery_address"],
                note=values["note"],
                attachments=[],
                status=CrmShipmentRecord.STATUS_ACTIVE,
                created_by=_actor(request),
                updated_by=_actor(request),
            )
            _shipment_replace_items(item, values["items"])
    except ValueError as exc:
        return JsonResponse({"error": str(exc), "code": "SHIPMENT_VALIDATION_ERROR"}, status=400)
    except Exception:
        logger.exception("CRM shipment create failed: contract_id=%s", contract_id)
        return JsonResponse({"error": "发货记录保存失败，请联系管理员查看日志"}, status=500)
    item = CrmShipmentRecord.objects.select_related(
        "contract", "contract__opportunity", "contract__opportunity__customer",
    ).prefetch_related("items").get(pk=item.pk)
    return JsonResponse({"item": serialize_crm_shipment(item, request)}, status=201)


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
def shipment_item(request, shipment_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _shipment_visible_queryset(
        request,
        CrmShipmentRecord.objects.select_related(
            "contract", "contract__opportunity", "contract__opportunity__customer",
        ).prefetch_related("items"),
    ).filter(shipment_id=shipment_id).first()
    if item is None:
        return JsonResponse({"error": "发货记录不存在或当前账号无权查看"}, status=404)
    if request.method == "GET":
        return JsonResponse({"item": serialize_crm_shipment(item, request)})
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    if not _shipment_contract_can_edit(request, item.contract):
        return _crm_record_forbidden()
    if item.status != CrmShipmentRecord.STATUS_ACTIVE:
        return JsonResponse({"error": "已作废发货记录不能修改"}, status=409)
    data = _body(request)
    if request.method == "PUT" and str(data.get("contractId") or item.contract_id).strip() != str(item.contract_id):
        return JsonResponse({"error": "已保存的发货记录不能更换合同"}, status=400)
    try:
        with transaction.atomic():
            contract = CrmContract.objects.select_for_update().get(contract_id=item.contract_id)
            locked = CrmShipmentRecord.objects.select_for_update().prefetch_related("items").get(
                shipment_id=shipment_id,
            )
            if locked.status != CrmShipmentRecord.STATUS_ACTIVE:
                return JsonResponse({"error": "发货记录已作废"}, status=409)
            if request.method == "DELETE":
                locked.status = CrmShipmentRecord.STATUS_VOID
                locked.updated_by = _actor(request)
                locked.save(update_fields=["status", "updated_by", "updated_at"])
            else:
                conflict = _record_revision_conflict(data, locked, "发货记录")
                if conflict is not None:
                    return conflict
                values = _shipment_payload_values(request, data, contract, locked)
                locked.shipment_date = values["shipment_date"]
                locked.logistics_company = values["logistics_company"]
                locked.tracking_no = values["tracking_no"]
                locked.delivery_address = values["delivery_address"]
                locked.note = values["note"]
                locked.updated_by = _actor(request)
                locked.save()
                _shipment_replace_items(locked, values["items"])
            item = locked
    except CrmContract.DoesNotExist:
        return JsonResponse({"error": "关联合同不存在"}, status=404)
    except ValueError as exc:
        return JsonResponse({"error": str(exc), "code": "SHIPMENT_VALIDATION_ERROR"}, status=400)
    except Exception:
        logger.exception("CRM shipment update failed: shipment_id=%s", shipment_id)
        return JsonResponse({"error": "发货记录保存失败，请联系管理员查看日志"}, status=500)
    item = CrmShipmentRecord.objects.select_related(
        "contract", "contract__opportunity", "contract__opportunity__customer",
    ).prefetch_related("items").get(pk=item.pk)
    return JsonResponse({
        "item": serialize_crm_shipment(item, request),
        "voided": item.status == CrmShipmentRecord.STATUS_VOID,
    })


@csrf_exempt
@require_http_methods(["GET", "POST", "DELETE"])
def shipment_record_attachment(request, shipment_id: str, attachment_id: str = ""):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _shipment_visible_queryset(
        request,
        CrmShipmentRecord.objects.select_related(
            "contract", "contract__opportunity", "contract__opportunity__customer",
        ).prefetch_related("items"),
    ).filter(shipment_id=shipment_id).first()
    if item is None:
        return JsonResponse({"error": "发货记录不存在或当前账号无权查看"}, status=404)
    attachments = [
        _serialize_shipment_attachment(row, shipment_id)
        for row in (item.attachments if isinstance(item.attachments, list) else [])
        if isinstance(row, dict)
    ]
    if request.method == "GET" and not attachment_id:
        return JsonResponse({"items": attachments})
    attachment = next((row for row in attachments if row.get("id") == str(attachment_id or "")), None)
    if request.method == "GET":
        if attachment is None:
            return JsonResponse({"error": "发货附件不存在"}, status=404)
        disk_path = _shipment_attachment_disk_path(attachment.get("path"))
        if disk_path is None or not disk_path.exists() or not disk_path.is_file():
            return JsonResponse({"error": "发货附件不存在"}, status=404)
        filename = attachment.get("name") or disk_path.name
        content_type = attachment.get("contentType") or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(disk_path.open("rb"), as_attachment=True, filename=filename, content_type=content_type)
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    if not _shipment_contract_can_edit(request, item.contract):
        return _crm_record_forbidden()
    if item.status != CrmShipmentRecord.STATUS_ACTIVE:
        return JsonResponse({"error": "已作废发货记录不能修改附件"}, status=409)
    if request.method == "DELETE":
        if attachment is None:
            return JsonResponse({"error": "发货附件不存在"}, status=404)
        with transaction.atomic():
            locked = CrmShipmentRecord.objects.select_for_update().filter(
                shipment_id=shipment_id,
                status=CrmShipmentRecord.STATUS_ACTIVE,
            ).first()
            if locked is None:
                return JsonResponse({"error": "发货记录不存在或已作废"}, status=409)
            current_attachments = [
                _serialize_shipment_attachment(row, shipment_id)
                for row in (locked.attachments if isinstance(locked.attachments, list) else [])
                if isinstance(row, dict)
            ]
            attachment = next((row for row in current_attachments if row.get("id") == attachment_id), None)
            if attachment is None:
                return JsonResponse({"error": "发货附件不存在"}, status=404)
            locked.attachments = [
                {key: value for key, value in row.items() if key != "url"}
                for row in current_attachments
                if row.get("id") != attachment_id
            ]
            locked.updated_by = _actor(request)
            locked.save(update_fields=["attachments", "updated_by", "updated_at"])
        disk_path = _shipment_attachment_disk_path(attachment.get("path"))
        if disk_path is not None:
            try:
                disk_path.unlink(missing_ok=True)
            except OSError:
                logger.warning("CRM shipment attachment delete failed: path=%s", disk_path)
        return JsonResponse({"deleted": True, "id": attachment_id})

    uploaded_files = request.FILES.getlist("files") or request.FILES.getlist("file")
    if not uploaded_files:
        return JsonResponse({"error": "请选择要上传的发货附件"}, status=400)
    if len(uploaded_files) > CRM_SHIPMENT_ATTACHMENT_MAX_FILES_PER_REQUEST:
        return JsonResponse({"error": f"单次最多上传{CRM_SHIPMENT_ATTACHMENT_MAX_FILES_PER_REQUEST}个附件"}, status=400)
    if len(attachments) + len(uploaded_files) > CRM_SHIPMENT_ATTACHMENT_MAX_FILES_PER_RECORD:
        return JsonResponse({"error": f"单笔发货最多保留{CRM_SHIPMENT_ATTACHMENT_MAX_FILES_PER_RECORD}个附件"}, status=400)
    existing_total = sum(int(row.get("size") or 0) for row in attachments)
    incoming_total = 0
    for uploaded in uploaded_files:
        file_size = int(getattr(uploaded, "size", 0) or 0)
        if file_size <= 0:
            return JsonResponse({"error": f"附件「{uploaded.name}」内容为空"}, status=400)
        if file_size > INVOICE_ATTACHMENT_MAX_SIZE:
            return JsonResponse({"error": f"附件「{uploaded.name}」不能超过10MB"}, status=400)
        original_name = Path(str(uploaded.name or "发货附件")).name or "发货附件"
        extension = Path(original_name).suffix.lower()
        if extension not in INVOICE_ATTACHMENT_ALLOWED_EXTENSIONS:
            return JsonResponse({"error": f"附件「{original_name}」的文件类型不支持"}, status=400)
        content_type = str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip().lower()
        if content_type and content_type not in INVOICE_ATTACHMENT_ALLOWED_CONTENT_TYPES:
            return JsonResponse({"error": f"附件「{original_name}」的文件类型不支持"}, status=400)
        incoming_total += file_size
    if existing_total + incoming_total > CRM_SHIPMENT_ATTACHMENT_MAX_TOTAL_SIZE:
        return JsonResponse({"error": "单笔发货附件总容量不能超过100MB"}, status=400)

    target_dir = settings.BASE_DIR / "files" / CRM_SHIPMENT_ATTACHMENT_DIR / _safe_filename_part(shipment_id, "shipment")
    target_dir.mkdir(parents=True, exist_ok=True)
    created_paths = []
    new_attachments = []
    now = timezone.now().isoformat()
    actor = _actor(request)
    try:
        for uploaded in uploaded_files:
            original_name = Path(str(uploaded.name or "发货附件")).name or "发货附件"
            extension = re.sub(r"[^A-Za-z0-9.]", "", Path(original_name).suffix)[:16]
            stored_name = f"{uuid.uuid4().hex}_{_safe_filename_part(Path(original_name).stem, 'shipment')}{extension}"
            output_path = target_dir / stored_name
            with output_path.open("wb") as target:
                for chunk in uploaded.chunks():
                    target.write(chunk)
            created_paths.append(output_path)
            relative_path = str(output_path.relative_to(settings.BASE_DIR / "files")).replace(os.sep, "/")
            new_attachments.append({
                "id": f"shipment-file-{uuid.uuid4().hex[:12]}",
                "name": original_name,
                "path": relative_path,
                "size": int(getattr(uploaded, "size", 0) or 0),
                "contentType": str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip().lower()
                or mimetypes.guess_type(original_name)[0]
                or "application/octet-stream",
                "uploadedAt": now,
                "uploadedBy": actor,
            })
        with transaction.atomic():
            locked = CrmShipmentRecord.objects.select_for_update().filter(
                shipment_id=shipment_id,
                status=CrmShipmentRecord.STATUS_ACTIVE,
            ).first()
            if locked is None:
                raise LookupError("发货记录不存在或已作废")
            current_attachments = [
                {key: value for key, value in row.items() if key != "url"}
                for row in (locked.attachments if isinstance(locked.attachments, list) else [])
                if isinstance(row, dict)
            ]
            if len(current_attachments) + len(new_attachments) > CRM_SHIPMENT_ATTACHMENT_MAX_FILES_PER_RECORD:
                raise ValueError(f"单笔发货最多保留{CRM_SHIPMENT_ATTACHMENT_MAX_FILES_PER_RECORD}个附件")
            if sum(int(row.get("size") or 0) for row in current_attachments) + incoming_total > CRM_SHIPMENT_ATTACHMENT_MAX_TOTAL_SIZE:
                raise ValueError("单笔发货附件总容量不能超过100MB")
            locked.attachments = current_attachments + new_attachments
            locked.updated_by = actor
            locked.save(update_fields=["attachments", "updated_by", "updated_at"])
            item = locked
    except ValueError as exc:
        for output_path in created_paths:
            output_path.unlink(missing_ok=True)
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        for output_path in created_paths:
            output_path.unlink(missing_ok=True)
        logger.exception("CRM shipment attachment upload failed: shipment_id=%s", shipment_id)
        return JsonResponse({"error": "发货附件上传失败，请联系管理员查看日志"}, status=500)
    return JsonResponse({
        "items": [_serialize_shipment_attachment(row, shipment_id) for row in new_attachments],
        "attachments": [
            _serialize_shipment_attachment(row, shipment_id)
            for row in (item.attachments if isinstance(item.attachments, list) else [])
        ],
    }, status=201)


INVOICE_BUSINESS_INFO_FIELDS = (
    ("name", "name", "客户名称", 255),
    ("taxNumber", "tax_number", "税号", 64),
    ("bankName", "bank_name", "开户行", 255),
    ("bankAccount", "bank_account", "账号", 64),
    ("address", "business_address", "地址", 512),
    ("phone", "business_phone", "电话", 64),
)
INVOICE_ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024
INVOICE_ATTACHMENT_ALLOWED_EXTENSIONS = CRM_CONTRACT_ATTACHMENT_ALLOWED_EXTENSIONS
INVOICE_ATTACHMENT_ALLOWED_CONTENT_TYPES = CRM_CONTRACT_ATTACHMENT_ALLOWED_CONTENT_TYPES


class _InvoiceConflict(ValueError):
    """A recoverable conflict that the UI can present as a warning (HTTP 409)."""


def _invoice_business_info(customer: CrmCustomer, value=None, *, require_complete: bool = False) -> dict:
    """Return a stable camelCase snapshot of the customer's invoicing details."""
    source = value if isinstance(value, dict) else {}
    result = {}
    missing = []
    for payload_key, model_field, label, max_length in INVOICE_BUSINESS_INFO_FIELDS:
        aliases = (payload_key, model_field)
        raw = next((source.get(key) for key in aliases if source.get(key) is not None), None)
        if raw is None:
            raw = getattr(customer, model_field, "")
        normalized = str(raw or "").strip()
        if len(normalized) > max_length:
            raise ValueError(f"{label}不能超过{max_length}个字符")
        if require_complete and not normalized:
            missing.append(label)
        result[payload_key] = normalized
    if missing:
        raise ValueError(f"请补全客户工商信息：{'、'.join(missing)}")
    return result


def _invoice_company_info(entity: PlatformCompanyEntity) -> dict:
    return {
        "companyName": str(entity.company_name or "").strip(),
        "taxNumber": str(entity.tax_number or "").strip(),
        "bankName": str(entity.bank_name or "").strip(),
        "bankAccount": str(entity.bank_account or "").strip(),
        "address": str(entity.address or "").strip(),
        "phone": str(entity.phone or "").strip(),
    }


def _invoice_amount(value, label: str, *, allow_blank: bool = True) -> Decimal:
    if value in (None, "") and allow_blank:
        return Decimal("0.00")
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{label}格式不正确")
    if not amount.is_finite() or amount < 0:
        raise ValueError(f"{label}必须是非负数")
    if amount.as_tuple().exponent < -2:
        raise ValueError(f"{label}最多保留两位小数")
    if amount > Decimal("999999999999.99"):
        raise ValueError(f"{label}超出允许范围")
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _invoice_legacy_finance_totals(contract: CrmContract) -> tuple[Decimal, Decimal]:
    """Return (issued, pending) totals from the legacy contract JSON records."""
    details = contract.details if isinstance(contract.details, dict) else {}
    finance = details.get("finance") if isinstance(details.get("finance"), dict) else {}
    issued = Decimal("0.00")
    pending = Decimal("0.00")
    for record in finance.get("invoices") or []:
        if not isinstance(record, dict):
            continue
        try:
            amount = _invoice_amount(record.get("amount"), "历史开票金额")
        except ValueError:
            continue
        status = str(record.get("status") or "").strip()
        if status in {"已作废", "作废", "void", "cancelled", "canceled"}:
            continue
        if status in {"申请开票", "待财务开票", "待商务交接", "pending"}:
            pending += amount
        else:
            # Legacy completed records used several labels (including blank).
            issued += amount
    return issued, pending


def _invoice_application_contract_amounts(customer_id: str, *, exclude_application_id: str = "") -> dict[str, tuple[Decimal, Decimal]]:
    """Return amounts reserved by invoice applications, keyed by contract id."""
    totals: dict[str, list[Decimal]] = {}
    query = CrmInvoiceApplication.objects.filter(
        customer_id=customer_id,
    ).exclude(status=CrmInvoiceApplication.STATUS_VOID)
    if exclude_application_id:
        query = query.exclude(application_id=exclude_application_id)
    for application in query.only("status", "contract_items"):
        status = str(application.status or "").strip()
        for row in application.contract_items if isinstance(application.contract_items, list) else []:
            if not isinstance(row, dict):
                continue
            contract_id = str(row.get("contractId") or row.get("contract_id") or "").strip()
            if not contract_id:
                continue
            try:
                amount = _invoice_amount(row.get("amount"), "开票金额")
            except ValueError:
                continue
            bucket = totals.setdefault(contract_id, [Decimal("0.00"), Decimal("0.00")])
            if status == CrmInvoiceApplication.STATUS_ISSUED:
                bucket[0] += amount
            else:
                bucket[1] += amount
    return {contract_id: (values[0], values[1]) for contract_id, values in totals.items()}


def _invoice_contract_balances(contracts, customer_id: str, *, exclude_application_id: str = "") -> dict[str, dict[str, Decimal]]:
    application_totals = _invoice_application_contract_amounts(
        customer_id,
        exclude_application_id=exclude_application_id,
    )
    balances = {}
    for contract in contracts:
        issued, pending = _invoice_legacy_finance_totals(contract)
        app_issued, app_pending = application_totals.get(str(contract.contract_id), (Decimal("0.00"), Decimal("0.00")))
        issued += app_issued
        pending += app_pending
        total = Decimal(contract.contract_amount or 0).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        balances[str(contract.contract_id)] = {
            "contractAmount": total,
            "historicalInvoicedAmount": issued,
            "pendingAmount": pending,
            "remainingAmount": max(Decimal("0.00"), total - issued - pending),
        }
    return balances


def _invoice_visible_contracts(request, customer_id: str, *, for_update: bool = False):
    visible_opportunities = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.filter(customer_id=customer_id, deleted_at__isnull=True),
    )
    queryset = CrmContract.objects.select_related("opportunity", "opportunity__customer").filter(
        Q(
            opportunity_id__in=visible_opportunities.values("opportunity_id"),
            opportunity__deleted_at__isnull=True,
        )
        | Q(opportunity__isnull=True, customer_id=customer_id),
        deleted_at__isnull=True,
    )
    queryset = queryset.select_for_update(of=("self",)).prefetch_related("workbench_workflow") if for_update else queryset.select_related("workbench_workflow")
    # An invoice application reserves money and therefore requires edit
    # access to every opportunity behind the selected contract.
    return [contract for contract in queryset if not _managed_contract_fulfillment_locked(contract) and _can_edit_finance_contract(request, contract)]


def _can_edit_finance_contract(request, contract: CrmContract) -> bool:
    if contract.opportunity_id and contract.opportunity is not None:
        return _can_edit_opportunity(request, contract.opportunity)
    customer = _filter_customer_management_queryset_for_crm(
        request,
        CrmCustomer.objects.filter(customer_id=contract.customer_id, deleted_at__isnull=True),
    ).first()
    return bool(customer and _can_edit_customer(request, customer))


def _invoice_editable_for_request(request, item: CrmInvoiceApplication) -> bool:
    if _is_crm_admin_request(request):
        return True
    contract_ids = [
        str(row.get("contractId") or row.get("contract_id") or "").strip()
        for row in (item.contract_items if isinstance(item.contract_items, list) else [])
        if isinstance(row, dict)
    ]
    if not contract_ids:
        customer = item.customer
        return bool(customer and _can_edit_customer(request, customer))
    contracts = CrmContract.objects.select_related("opportunity").filter(
        contract_id__in=contract_ids,
        deleted_at__isnull=True,
        opportunity__deleted_at__isnull=True,
    )
    return bool(contracts.exists() and all(_can_edit_finance_contract(request, contract) for contract in contracts))


def _serialize_invoice_attachment(value) -> dict:
    if not isinstance(value, dict):
        return {}
    return {
        "id": str(value.get("id") or "").strip(),
        "name": str(value.get("name") or "").strip(),
        "path": str(value.get("path") or "").strip(),
        "size": int(value.get("size") or 0),
        "contentType": str(value.get("contentType") or value.get("content_type") or "").strip(),
        "uploadedAt": str(value.get("uploadedAt") or "").strip(),
        "uploadedBy": str(value.get("uploadedBy") or "").strip(),
    }


def serialize_crm_invoice_application(item: CrmInvoiceApplication, request=None) -> dict:
    customer = item.customer
    lines = []
    raw_lines = item.contract_items if isinstance(item.contract_items, list) else []
    contracts_by_id = {}
    if raw_lines:
        contracts_by_id = {
            str(contract.contract_id): contract
            for contract in CrmContract.objects.select_related("opportunity").filter(
                contract_id__in=[
                    str(row.get("contractId") or row.get("contract_id") or "").strip()
                    for row in raw_lines if isinstance(row, dict)
                ],
            )
        }
    balances = _invoice_contract_balances(
        list(contracts_by_id.values()),
        str(item.customer_id or ""),
        exclude_application_id=str(item.application_id),
    ) if contracts_by_id and item.customer_id else {}
    all_balances = _invoice_contract_balances(
        list(contracts_by_id.values()),
        str(item.customer_id or ""),
    ) if contracts_by_id and item.customer_id else {}
    for row in raw_lines:
        if not isinstance(row, dict):
            continue
        contract_id = str(row.get("contractId") or row.get("contract_id") or "").strip()
        contract = contracts_by_id.get(contract_id)
        balance = balances.get(contract_id, {})
        all_balance = all_balances.get(contract_id, balance)
        amount = _invoice_amount(row.get("amount"), "开票金额")
        lines.append({
            "contractId": contract_id,
            "contractName": str(row.get("contractName") or getattr(getattr(contract, "opportunity", None), "name", "") or "").strip(),
            "contractNo": str(row.get("contractNo") or getattr(contract, "contract_no", "") or "").strip(),
            "contractAmount": float(balance.get("contractAmount", row.get("contractAmount") or 0)),
            "historicalInvoicedAmount": float(all_balance.get("historicalInvoicedAmount", row.get("historicalInvoicedAmount") or 0)),
            "historicalBeforeAmount": float(balance.get("historicalInvoicedAmount", row.get("historicalInvoicedAmount") or 0)),
            "pendingAmount": float(balance.get("pendingAmount", row.get("pendingAmount") or 0)),
            "remainingAmount": float(balance.get("remainingAmount", row.get("remainingAmount") or 0)),
            "amount": float(amount),
        })
    customer_info = item.customer_business_info if isinstance(item.customer_business_info, dict) else {}
    company_info = item.company_business_info if isinstance(item.company_business_info, dict) else {}
    payload = {
        "id": item.application_id,
        "applicationId": item.application_id,
        "customerId": item.customer_id or "",
        "customerName": item.customer_name or getattr(customer, "name", "") or "",
        "customerBusinessInfo": customer_info,
        "companyEntityId": item.company_entity_id or "",
        "companyName": item.company_name or "",
        "companyBusinessInfo": company_info,
        "contracts": lines,
        "contractItems": lines,
        "nonContractAmount": float(item.non_contract_amount or 0),
        "totalAmount": float(item.total_amount or 0),
        "invoiceType": item.invoice_type or "",
        "note": item.note or "",
        "status": item.status or CrmInvoiceApplication.STATUS_APPLICATION,
        "invoiceNumber": item.invoice_number or "",
        "invoiceDate": item.invoice_date or "",
        "attachment": _serialize_invoice_attachment(item.attachment),
        "createdBy": item.created_by or "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "canEdit": bool(request is not None and _invoice_editable_for_request(request, item)),
    }
    if request is not None and payload["attachment"].get("path"):
        payload["attachment"]["url"] = f"/api/crm/invoice-applications/{item.application_id}/attachment"
    return payload


def _invoice_customer_for_request(request, customer_id: str, *, for_update: bool = False):
    queryset = _filter_customer_management_queryset_for_crm(
        request,
        CrmCustomer.objects.filter(customer_id=customer_id, deleted_at__isnull=True),
    )
    if not for_update:
        return queryset.first()
    customer_pk = queryset.values_list("pk", flat=True).first()
    if customer_pk is None:
        return None
    return CrmCustomer.objects.select_for_update().filter(pk=customer_pk, deleted_at__isnull=True).first()


def _invoice_status(value, *, direct_issue: bool = False) -> str:
    if direct_issue:
        return CrmInvoiceApplication.STATUS_ISSUED
    normalized = str(value or "").strip()
    aliases = {
        "开票申请": CrmInvoiceApplication.STATUS_APPLICATION,
        "申请": CrmInvoiceApplication.STATUS_APPLICATION,
        "已开票": CrmInvoiceApplication.STATUS_ISSUED,
        "开票登记": CrmInvoiceApplication.STATUS_ISSUED,
        "作废": CrmInvoiceApplication.STATUS_VOID,
        "已作废": CrmInvoiceApplication.STATUS_VOID,
    }
    return aliases.get(normalized, normalized or CrmInvoiceApplication.STATUS_APPLICATION)


def _invoice_validate_status_fields(data: dict, status: str) -> tuple[str, str, dict]:
    invoice_number = str(data.get("invoiceNumber") or data.get("invoice_number") or "").strip()
    invoice_date = str(data.get("invoiceDate") or data.get("invoice_date") or "").strip()
    attachment = data.get("attachment") if isinstance(data.get("attachment"), dict) else None
    if len(invoice_number) > 128:
        raise ValueError("发票号不能超过128个字符")
    if invoice_date:
        try:
            datetime.strptime(invoice_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("开票日期格式不正确")
    if status == CrmInvoiceApplication.STATUS_ISSUED and not invoice_date:
        raise ValueError("已开票阶段必须填写开票日期")
    return invoice_number, invoice_date, attachment


def _invoice_normalize_contract_items(raw_items, customer_id: str, contracts, balances: dict) -> list[dict]:
    if raw_items is None:
        raw_items = []
    if not isinstance(raw_items, list):
        raise ValueError("合同开票明细格式不正确")
    contracts_by_id = {str(contract.contract_id): contract for contract in contracts}
    normalized = []
    seen_ids = set()
    for row in raw_items:
        if not isinstance(row, dict):
            raise ValueError("合同开票明细格式不正确")
        contract_id = str(row.get("contractId") or row.get("contract_id") or row.get("id") or "").strip()
        if not contract_id:
            raise ValueError("合同开票明细缺少合同")
        if contract_id in seen_ids:
            raise ValueError("同一合同不能重复添加")
        contract = contracts_by_id.get(contract_id)
        contract_customer_id = (
            str(getattr(contract.opportunity, "customer_id", "") or "")
            if contract and contract.opportunity_id
            else str(getattr(contract, "customer_id", "") or "")
        )
        if contract is None or contract_customer_id != str(customer_id):
            raise ValueError("合同不存在、已删除或不属于所选客户")
        amount = _invoice_amount(row.get("amount"), "合同开票金额")
        balance = balances.get(contract_id) or {}
        remaining = balance.get("remainingAmount", Decimal("0.00"))
        if amount > remaining:
            raise ValueError(
                f"合同「{contract.contract_no or contract.project_name or getattr(contract.opportunity, 'name', '')}」可开票余额不足，最多可开{remaining:.2f}元"
            )
        seen_ids.add(contract_id)
        normalized.append({
            "contractId": contract_id,
            "contractName": str(contract.project_name or getattr(contract.opportunity, "name", "") or "").strip(),
            "contractNo": str(contract.contract_no or "").strip(),
            "contractAmount": float(balance.get("contractAmount", contract.contract_amount or 0)),
            "historicalInvoicedAmount": float(balance.get("historicalInvoicedAmount", 0)),
            "pendingAmount": float(balance.get("pendingAmount", 0)),
            "remainingAmount": float(remaining),
            "amount": float(amount),
        })
    return normalized


def _invoice_pending_conflict(customer_id: str, contract_ids: set[str], *, exclude_application_id: str = ""):
    if not contract_ids:
        return None
    query = CrmInvoiceApplication.objects.filter(
        customer_id=customer_id,
        status=CrmInvoiceApplication.STATUS_APPLICATION,
    )
    if exclude_application_id:
        query = query.exclude(application_id=exclude_application_id)
    for application in query.only("application_id", "contract_items"):
        existing_ids = {
            str(row.get("contractId") or row.get("contract_id") or "").strip()
            for row in (application.contract_items if isinstance(application.contract_items, list) else [])
            if isinstance(row, dict)
        }
        overlap = sorted(contract_ids & existing_ids)
        if overlap:
            return application, overlap
    return None


def _invoice_number_conflict(invoice_number: str, *, exclude_application_id: str = ""):
    if not invoice_number:
        return None
    query = CrmInvoiceApplication.objects.filter(invoice_number=invoice_number).exclude(
        status=CrmInvoiceApplication.STATUS_VOID,
    )
    if exclude_application_id:
        query = query.exclude(application_id=exclude_application_id)
    return query.first()


def _invoice_non_contract_pending_conflict(customer_id: str, amount: Decimal, *, exclude_application_id: str = ""):
    if amount <= 0:
        return None
    query = CrmInvoiceApplication.objects.filter(
        customer_id=customer_id,
        status=CrmInvoiceApplication.STATUS_APPLICATION,
    )
    if exclude_application_id:
        query = query.exclude(application_id=exclude_application_id)
    for application in query.only("application_id", "contract_items", "non_contract_amount"):
        has_contract_amount = any(
            _invoice_amount(row.get("amount"), "合同开票金额") > 0
            for row in (application.contract_items if isinstance(application.contract_items, list) else [])
            if isinstance(row, dict)
        )
        if not has_contract_amount and _invoice_amount(application.non_contract_amount, "非合同开票金额") == amount:
            return application
    return None


def _invoice_apply_payload(request, data: dict, item: CrmInvoiceApplication | None = None):
    current_customer_id = str(getattr(item, "customer_id", "") or "").strip() if item else ""
    customer_id = str(data.get("customerId") or data.get("customer_id") or current_customer_id).strip()
    if not customer_id:
        raise ValueError("请选择客户")
    customer = _invoice_customer_for_request(request, customer_id, for_update=True)
    if customer is None:
        raise LookupError("客户不存在或当前账号无权查看")

    entity_id = data.get("companyEntityId", data.get("company_entity_id", getattr(item, "company_entity_id", None)))
    try:
        entity_id = int(entity_id) if entity_id not in (None, "") else 0
    except (TypeError, ValueError):
        entity_id = 0
    entity = get_company_entity(entity_id) if entity_id else None
    if entity is None:
        raise ValueError("请选择我司主体")

    customer_info = _invoice_business_info(
        customer,
        data.get("customerBusinessInfo", data.get("customer_business_info"))
        if "customerBusinessInfo" in data or "customer_business_info" in data
        else (getattr(item, "customer_business_info", None) if item else None),
        require_complete=True,
    )
    status = _invoice_status(data.get("status", getattr(item, "status", "")), direct_issue=bool(data.get("directIssue")))
    if status not in {
        CrmInvoiceApplication.STATUS_APPLICATION,
        CrmInvoiceApplication.STATUS_ISSUED,
        CrmInvoiceApplication.STATUS_VOID,
    }:
        raise ValueError("发票阶段不合法")
    invoice_number, invoice_date, attachment = _invoice_validate_status_fields(data, status)

    visible_contracts = list(_invoice_visible_contracts(request, customer_id, for_update=True))
    editable_contracts = [contract for contract in visible_contracts if _can_edit_finance_contract(request, contract)]
    contract_ids_requested = {
        str(row.get("contractId") or row.get("contract_id") or row.get("id") or "").strip()
        for row in (data.get("contractItems", data.get("contracts")) or [])
        if isinstance(row, dict)
    }
    missing_contract_ids = contract_ids_requested - {str(contract.contract_id) for contract in editable_contracts}
    if missing_contract_ids:
        raise LookupError("合同不存在、已删除或当前账号无权查看")
    # Lock this customer's applications before calculating balances to prevent
    # two concurrent requests from reserving the same contract remainder.
    list(
        CrmInvoiceApplication.objects.select_for_update().filter(customer_id=customer_id).values_list("application_id", flat=True)
    )
    balances = _invoice_contract_balances(
        visible_contracts,
        customer_id,
        exclude_application_id=str(getattr(item, "application_id", "") or ""),
    )
    normalized_items = _invoice_normalize_contract_items(
        data.get("contractItems", data.get("contracts"))
        if "contractItems" in data or "contracts" in data
        else (item.contract_items if item else []),
        customer_id,
        editable_contracts,
        balances,
    )
    if not normalized_items and not _can_edit_customer(request, customer):
        raise PermissionError("当前账号无权为该客户创建非合同开票申请")
    contract_amount = sum((_invoice_amount(row.get("amount"), "合同开票金额") for row in normalized_items), Decimal("0.00"))
    non_contract_amount = _invoice_amount(
        data.get("nonContractAmount", data.get("non_contract_amount", getattr(item, "non_contract_amount", 0))),
        "非合同开票金额",
    )
    total_amount = (contract_amount + non_contract_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if status != CrmInvoiceApplication.STATUS_VOID and total_amount <= 0:
        raise ValueError("请填写合同开票金额或非合同开票金额")
    pending_conflict = _invoice_pending_conflict(
        customer_id,
        {str(row.get("contractId")) for row in normalized_items if _invoice_amount(row.get("amount"), "合同开票金额") > 0},
        exclude_application_id=str(getattr(item, "application_id", "") or ""),
    )
    if pending_conflict and status != CrmInvoiceApplication.STATUS_VOID:
        conflict_item, overlap = pending_conflict
        raise _InvoiceConflict(f"该客户已有未开票申请（{conflict_item.application_id}），合同不能重复登记：{'、'.join(overlap)}")
    if status != CrmInvoiceApplication.STATUS_VOID:
        requested_positive_ids = {
            str(row.get("contractId"))
            for row in normalized_items
            if _invoice_amount(row.get("amount"), "合同开票金额") > 0
        }
        legacy_pending_ids = {
            str(contract.contract_id)
            for contract in visible_contracts
            if _invoice_legacy_finance_totals(contract)[1] > 0
        }
        legacy_overlap = sorted(requested_positive_ids & legacy_pending_ids)
        if legacy_overlap:
            raise _InvoiceConflict(f"合同已有旧版未开票记录，不能重复登记：{'、'.join(legacy_overlap)}")
    if status != CrmInvoiceApplication.STATUS_VOID and not any(
        _invoice_amount(row.get("amount"), "合同开票金额") > 0 for row in normalized_items
    ):
        non_contract_conflict = _invoice_non_contract_pending_conflict(
            customer_id,
            non_contract_amount,
            exclude_application_id=str(getattr(item, "application_id", "") or ""),
        )
        if non_contract_conflict:
            raise _InvoiceConflict(f"该客户已有相同金额的未开票申请（{non_contract_conflict.application_id}），请先处理原申请")
    if status != CrmInvoiceApplication.STATUS_VOID:
        number_conflict = _invoice_number_conflict(invoice_number, exclude_application_id=str(getattr(item, "application_id", "") or ""))
        if number_conflict:
            raise _InvoiceConflict(f"发票号已登记在申请{number_conflict.application_id}中")
    invoice_type = str(
        data.get("invoiceType")
        or data.get("invoice_type")
        or getattr(item, "invoice_type", "")
        or ""
    ).strip()[:64]
    if status != CrmInvoiceApplication.STATUS_VOID and not invoice_type:
        raise ValueError("请选择发票类型")
    return {
        "customer": customer,
        "customer_name": str(getattr(customer, "name", "") or "").strip(),
        "entity": entity,
        "customer_info": customer_info,
        "company_info": _invoice_company_info(entity),
        "items": normalized_items,
        "non_contract_amount": non_contract_amount,
        "total_amount": total_amount,
        "invoice_type": invoice_type,
        "note": str(data.get("note") if data.get("note") is not None else getattr(item, "note", "") or "").strip(),
        "status": status,
        "invoice_number": invoice_number,
        "invoice_date": invoice_date,
        "attachment": attachment if attachment is not None else (getattr(item, "attachment", {}) if item else {}),
    }


@csrf_exempt
@require_http_methods(["GET", "POST"])
def invoice_applications_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        qs = CrmInvoiceApplication.objects.select_related("customer").exclude(
            status=CrmInvoiceApplication.STATUS_VOID,
        )
        visible_customers = _filter_customer_management_queryset_for_crm(
            request,
            CrmCustomer.objects.filter(deleted_at__isnull=True),
        )
        qs = qs.filter(customer_id__in=visible_customers.values("customer_id"))
        params = request.GET
        customer_id = _str(params, "customerId").strip()
        status = _invoice_status(_str(params, "status").strip()) if _str(params, "status").strip() else ""
        keyword = _str(params, "q").strip()
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        if status:
            qs = qs.filter(status=status)
        if keyword:
            qs = qs.filter(
                Q(application_id__icontains=keyword)
                | Q(customer_name__icontains=keyword)
                | Q(company_name__icontains=keyword)
                | Q(invoice_number__icontains=keyword)
                | Q(note__icontains=keyword)
            )
        page = max(1, _int(params.get("page"), 1))
        page_size = min(100, max(1, _int(params.get("pageSize"), 20)))
        total = qs.count()
        rows = list(qs[(page - 1) * page_size:page * page_size])
        creator_ids = {str(row.created_by or "").strip() for row in rows if str(row.created_by or "").strip()}
        request._crm_expense_creator_names = {
            str(user_id): str(name or "").strip()
            for user_id, name in Employee.objects.filter(user_id__in=creator_ids).values_list("user_id", "name")
        }
        return JsonResponse({
            "items": [serialize_crm_invoice_application(row, request) for row in rows],
            "total": total,
            "page": page,
            "pageSize": page_size,
            "totalPages": max(1, (total + page_size - 1) // page_size),
        })
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    data = _body(request)
    requested_status = _invoice_status(data.get("status"), direct_issue=bool(data.get("directIssue")))
    if requested_status != CrmInvoiceApplication.STATUS_APPLICATION:
        return JsonResponse({"error": "新增记录只能保存为待开票，请保存后使用“去开票”完成登记"}, status=400)
    try:
        with transaction.atomic():
            values = _invoice_apply_payload(request, data)
            item = CrmInvoiceApplication.objects.create(
                application_id=_id("invoice-app"),
                customer=values["customer"],
                customer_name=values["customer_name"],
                customer_business_info=values["customer_info"],
                company_entity_id=values["entity"].id,
                company_name=values["company_info"]["companyName"],
                company_business_info=values["company_info"],
                contract_items=values["items"],
                non_contract_amount=values["non_contract_amount"],
                total_amount=values["total_amount"],
                invoice_type=values["invoice_type"],
                note=values["note"],
                status=values["status"],
                invoice_number=values["invoice_number"],
                invoice_date=values["invoice_date"],
                attachment=values["attachment"],
                created_by=_actor(request),
                updated_by=_actor(request),
            )
    except LookupError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except PermissionError as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except _InvoiceConflict as exc:
        return JsonResponse({"error": str(exc), "code": "INVOICE_CONFLICT"}, status=409)
    except ValueError as exc:
        return JsonResponse({"error": str(exc), "code": "INVOICE_VALIDATION_ERROR"}, status=400)
    except IntegrityError:
        return JsonResponse({"error": "发票号已被其他申请登记", "code": "INVOICE_NUMBER_CONFLICT"}, status=409)
    except PlatformCompanyDirectoryError as exc:
        return company_directory_error_response(exc)
    except Exception:
        logger.exception("CRM invoice application create failed")
        return JsonResponse({"error": "发票申请保存失败，请联系管理员查看日志"}, status=500)
    return JsonResponse({"item": serialize_crm_invoice_application(item, request)}, status=201)


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def invoice_application_item(request, application_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = CrmInvoiceApplication.objects.select_related("customer").filter(
        application_id=application_id,
    ).first()
    if item is None or _invoice_customer_for_request(request, str(item.customer_id or "")) is None:
        return JsonResponse({"error": "发票申请不存在或当前账号无权查看"}, status=404)
    if request.method == "GET":
        return JsonResponse({"item": serialize_crm_invoice_application(item, request)})
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    if not _invoice_editable_for_request(request, item):
        return _crm_record_forbidden()
    data = _body(request)
    requested_status = _invoice_status(
        data.get("status", item.status),
        direct_issue=bool(data.get("directIssue")),
    )
    if requested_status != item.status and requested_status != CrmInvoiceApplication.STATUS_VOID:
        return JsonResponse({"error": "开票状态不能在编辑中切换，请使用“去开票”完成登记"}, status=400)
    conflict = _record_revision_conflict(data, item, "发票申请")
    if conflict is not None:
        return conflict
    try:
        with transaction.atomic():
            locked = CrmInvoiceApplication.objects.select_for_update(of=("self",)).select_related("customer").filter(
                application_id=application_id,
            ).first()
            if locked is None:
                return JsonResponse({"error": "发票申请不存在"}, status=404)
            values = _invoice_apply_payload(request, data, locked)
            locked.customer = values["customer"]
            locked.customer_name = values["customer_name"]
            locked.customer_business_info = values["customer_info"]
            locked.company_entity_id = values["entity"].id
            locked.company_name = values["company_info"]["companyName"]
            locked.company_business_info = values["company_info"]
            locked.contract_items = values["items"]
            locked.non_contract_amount = values["non_contract_amount"]
            locked.total_amount = values["total_amount"]
            locked.invoice_type = values["invoice_type"]
            locked.note = values["note"]
            locked.status = values["status"]
            locked.invoice_number = values["invoice_number"]
            locked.invoice_date = values["invoice_date"]
            locked.attachment = values["attachment"]
            locked.updated_by = _actor(request)
            locked.save()
            item = locked
    except LookupError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except PermissionError as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except _InvoiceConflict as exc:
        return JsonResponse({"error": str(exc), "code": "INVOICE_CONFLICT"}, status=409)
    except ValueError as exc:
        return JsonResponse({"error": str(exc), "code": "INVOICE_VALIDATION_ERROR"}, status=400)
    except IntegrityError:
        return JsonResponse({"error": "发票号已被其他申请登记", "code": "INVOICE_NUMBER_CONFLICT"}, status=409)
    except PlatformCompanyDirectoryError as exc:
        return company_directory_error_response(exc)
    except Exception:
        logger.exception("CRM invoice application update failed: application_id=%s", application_id)
        return JsonResponse({"error": "发票申请保存失败，请联系管理员查看日志"}, status=500)
    return JsonResponse({"item": serialize_crm_invoice_application(item, request)})


class _PaymentConflict(ValueError):
    """A recoverable receipt conflict that the UI can present as HTTP 409."""


def _payment_legacy_finance_totals(contract: CrmContract) -> tuple[Decimal, Decimal]:
    """Return (received, pending) totals from legacy contract JSON records."""
    details = contract.details if isinstance(contract.details, dict) else {}
    finance = details.get("finance") if isinstance(details.get("finance"), dict) else {}
    received = Decimal("0.00")
    pending = Decimal("0.00")
    for record in finance.get("payments") or []:
        if not isinstance(record, dict):
            continue
        try:
            amount = _invoice_amount(record.get("amount"), "历史收款金额")
        except ValueError:
            continue
        status = str(record.get("status") or "").strip()
        if status in {"已作废", "作废", "void", "cancelled", "canceled"}:
            continue
        if status in {"已完成", "已收款", "商务确认", "confirmed", "completed"}:
            received += amount
        else:
            pending += amount
    return received, pending


def _payment_record_contract_amounts(customer_id: str, *, exclude_record_id: str = "") -> dict[str, tuple[Decimal, Decimal]]:
    totals: dict[str, list[Decimal]] = {}
    query = CrmPaymentRecord.objects.filter(customer_id=customer_id).exclude(status=CrmPaymentRecord.STATUS_VOID)
    if exclude_record_id:
        query = query.exclude(record_id=exclude_record_id)
    for record in query.only("status", "contract_items"):
        for row in record.contract_items if isinstance(record.contract_items, list) else []:
            if not isinstance(row, dict):
                continue
            contract_id = str(row.get("contractId") or row.get("contract_id") or "").strip()
            if not contract_id:
                continue
            try:
                amount = _invoice_amount(row.get("amount"), "收款金额")
            except ValueError:
                continue
            bucket = totals.setdefault(contract_id, [Decimal("0.00"), Decimal("0.00")])
            if record.status == CrmPaymentRecord.STATUS_RECEIVED:
                bucket[0] += amount
            else:
                bucket[1] += amount
    return {contract_id: (values[0], values[1]) for contract_id, values in totals.items()}


def _payment_contract_balances(contracts, customer_id: str, *, exclude_record_id: str = "") -> dict[str, dict[str, Decimal]]:
    record_totals = _payment_record_contract_amounts(customer_id, exclude_record_id=exclude_record_id)
    balances = {}
    for contract in contracts:
        received, pending = _payment_legacy_finance_totals(contract)
        record_received, record_pending = record_totals.get(
            str(contract.contract_id),
            (Decimal("0.00"), Decimal("0.00")),
        )
        received += record_received
        pending += record_pending
        total = Decimal(contract.contract_amount or 0).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        balances[str(contract.contract_id)] = {
            "contractAmount": total,
            "historicalReceivedAmount": received,
            "pendingAmount": pending,
            "remainingAmount": max(Decimal("0.00"), total - received - pending),
        }
    return balances


def _payment_editable_for_request(request, item: CrmPaymentRecord) -> bool:
    if _is_crm_admin_request(request):
        return True
    contract_ids = [
        str(row.get("contractId") or row.get("contract_id") or "").strip()
        for row in (item.contract_items if isinstance(item.contract_items, list) else [])
        if isinstance(row, dict)
    ]
    if not contract_ids:
        return bool(item.customer and _can_edit_customer(request, item.customer))
    contracts = CrmContract.objects.select_related("opportunity").filter(
        contract_id__in=contract_ids,
        deleted_at__isnull=True,
        opportunity__deleted_at__isnull=True,
    )
    return bool(contracts.exists() and all(_can_edit_finance_contract(request, contract) for contract in contracts))


def serialize_crm_payment_record(item: CrmPaymentRecord, request=None) -> dict:
    customer = item.customer
    raw_lines = item.contract_items if isinstance(item.contract_items, list) else []
    contracts_by_id = {
        str(contract.contract_id): contract
        for contract in CrmContract.objects.select_related("opportunity").filter(
            contract_id__in=[
                str(row.get("contractId") or row.get("contract_id") or "").strip()
                for row in raw_lines if isinstance(row, dict)
            ],
        )
    } if raw_lines else {}
    editable_balances = _payment_contract_balances(
        list(contracts_by_id.values()),
        str(item.customer_id or ""),
        exclude_record_id=str(item.record_id),
    ) if contracts_by_id and item.customer_id else {}
    all_balances = _payment_contract_balances(
        list(contracts_by_id.values()),
        str(item.customer_id or ""),
    ) if contracts_by_id and item.customer_id else {}
    lines = []
    for row in raw_lines:
        if not isinstance(row, dict):
            continue
        contract_id = str(row.get("contractId") or row.get("contract_id") or "").strip()
        contract = contracts_by_id.get(contract_id)
        editable_balance = editable_balances.get(contract_id, {})
        all_balance = all_balances.get(contract_id, editable_balance)
        amount = _invoice_amount(row.get("amount"), "收款金额")
        lines.append({
            "contractId": contract_id,
            "contractName": str(row.get("contractName") or getattr(getattr(contract, "opportunity", None), "name", "") or "").strip(),
            "contractNo": str(row.get("contractNo") or getattr(contract, "contract_no", "") or "").strip(),
            "contractAmount": float(editable_balance.get("contractAmount", row.get("contractAmount") or 0)),
            "historicalReceivedAmount": float(all_balance.get("historicalReceivedAmount", row.get("historicalReceivedAmount") or 0)),
            "historicalBeforeAmount": float(editable_balance.get("historicalReceivedAmount", row.get("historicalReceivedAmount") or 0)),
            "pendingAmount": float(editable_balance.get("pendingAmount", row.get("pendingAmount") or 0)),
            "remainingAmount": float(editable_balance.get("remainingAmount", row.get("remainingAmount") or 0)),
            "amount": float(amount),
        })
    customer_info = item.customer_business_info if isinstance(item.customer_business_info, dict) else {}
    company_info = item.company_business_info if isinstance(item.company_business_info, dict) else {}
    attachment = _serialize_invoice_attachment(item.attachment)
    if attachment.get("path"):
        attachment["url"] = f"/api/crm/payment-records/{item.record_id}/attachment"
    else:
        attachment = {}
    return {
        "id": item.record_id,
        "recordId": item.record_id,
        "customerId": item.customer_id or "",
        "customerName": item.customer_name or getattr(customer, "name", "") or "",
        "customerBusinessInfo": customer_info,
        "companyEntityId": item.company_entity_id or "",
        "companyName": item.company_name or "",
        "companyBusinessInfo": company_info,
        "contracts": lines,
        "contractItems": lines,
        "nonContractAmount": float(item.non_contract_amount or 0),
        "totalAmount": float(item.total_amount or 0),
        "paymentMethod": item.payment_method or "",
        "note": item.note or "",
        "status": item.status or CrmPaymentRecord.STATUS_RECEIVED,
        "paymentNumber": item.payment_number or "",
        "paymentDate": item.payment_date or "",
        "attachment": attachment,
        "createdBy": item.created_by or "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "canEdit": bool(request is not None and _payment_editable_for_request(request, item)),
    }


def _payment_status(value, *, direct_receive: bool = False) -> str:
    normalized = str(value or "").strip()
    if normalized in {"作废", "已作废"}:
        return CrmPaymentRecord.STATUS_VOID
    return CrmPaymentRecord.STATUS_RECEIVED


def _payment_validate_status_fields(data: dict, item: CrmPaymentRecord | None, status: str) -> tuple[str, str, str]:
    payment_method = str(
        data.get("paymentMethod")
        or data.get("payment_method")
        or getattr(item, "payment_method", "")
        or ""
    ).strip()[:64]
    payment_number = str(
        data.get("paymentNumber")
        or data.get("payment_number")
        or getattr(item, "payment_number", "")
        or ""
    ).strip()
    payment_date = str(
        data.get("paymentDate")
        or data.get("payment_date")
        or getattr(item, "payment_date", "")
        or ""
    ).strip()
    if len(payment_number) > 128:
        raise ValueError("收款凭证号不能超过128个字符")
    if payment_date:
        try:
            datetime.strptime(payment_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("收款日期格式不正确")
    if status != CrmPaymentRecord.STATUS_VOID and not payment_method:
        raise ValueError("请选择收款方式")
    if status == CrmPaymentRecord.STATUS_RECEIVED and not payment_date:
        payment_date = timezone.localdate().isoformat()
    return payment_method, payment_number, payment_date


def _payment_normalize_contract_items(raw_items, customer_id: str, contracts, balances: dict) -> list[dict]:
    if raw_items is None:
        raw_items = []
    if not isinstance(raw_items, list):
        raise ValueError("合同收款明细格式不正确")
    contracts_by_id = {str(contract.contract_id): contract for contract in contracts}
    normalized = []
    seen_ids = set()
    for row in raw_items:
        if not isinstance(row, dict):
            raise ValueError("合同收款明细格式不正确")
        contract_id = str(row.get("contractId") or row.get("contract_id") or row.get("id") or "").strip()
        if not contract_id:
            raise ValueError("合同收款明细缺少合同")
        if contract_id in seen_ids:
            raise ValueError("同一合同不能重复添加")
        contract = contracts_by_id.get(contract_id)
        contract_customer_id = (
            str(getattr(contract.opportunity, "customer_id", "") or "")
            if contract and contract.opportunity_id
            else str(getattr(contract, "customer_id", "") or "")
        )
        if contract is None or contract_customer_id != str(customer_id):
            raise ValueError("合同不存在、已删除或不属于所选客户")
        amount = _invoice_amount(row.get("amount"), "合同收款金额")
        balance = balances.get(contract_id) or {}
        remaining = balance.get("remainingAmount", Decimal("0.00"))
        if amount > remaining:
            raise ValueError(
                f"合同「{contract.contract_no or contract.project_name or getattr(contract.opportunity, 'name', '')}」可收余额不足，最多可收{remaining:.2f}元"
            )
        seen_ids.add(contract_id)
        normalized.append({
            "contractId": contract_id,
            "contractName": str(contract.project_name or getattr(contract.opportunity, "name", "") or "").strip(),
            "contractNo": str(contract.contract_no or "").strip(),
            "contractAmount": float(balance.get("contractAmount", contract.contract_amount or 0)),
            "historicalReceivedAmount": float(balance.get("historicalReceivedAmount", 0)),
            "pendingAmount": float(balance.get("pendingAmount", 0)),
            "remainingAmount": float(remaining),
            "amount": float(amount),
        })
    return normalized


def _payment_pending_conflict(customer_id: str, contract_ids: set[str], *, exclude_record_id: str = ""):
    if not contract_ids:
        return None
    query = CrmPaymentRecord.objects.filter(customer_id=customer_id, status=CrmPaymentRecord.STATUS_REGISTERED)
    if exclude_record_id:
        query = query.exclude(record_id=exclude_record_id)
    for record in query.only("record_id", "contract_items"):
        existing_ids = {
            str(row.get("contractId") or row.get("contract_id") or "").strip()
            for row in (record.contract_items if isinstance(record.contract_items, list) else [])
            if isinstance(row, dict)
        }
        overlap = sorted(contract_ids & existing_ids)
        if overlap:
            return record, overlap
    return None


def _payment_number_conflict(payment_number: str, *, exclude_record_id: str = ""):
    if not payment_number:
        return None
    query = CrmPaymentRecord.objects.filter(payment_number=payment_number).exclude(status=CrmPaymentRecord.STATUS_VOID)
    if exclude_record_id:
        query = query.exclude(record_id=exclude_record_id)
    return query.first()


def _payment_non_contract_pending_conflict(customer_id: str, amount: Decimal, *, exclude_record_id: str = ""):
    if amount <= 0:
        return None
    query = CrmPaymentRecord.objects.filter(customer_id=customer_id, status=CrmPaymentRecord.STATUS_REGISTERED)
    if exclude_record_id:
        query = query.exclude(record_id=exclude_record_id)
    for record in query.only("record_id", "contract_items", "non_contract_amount"):
        has_contract_amount = any(
            _invoice_amount(row.get("amount"), "合同收款金额") > 0
            for row in (record.contract_items if isinstance(record.contract_items, list) else [])
            if isinstance(row, dict)
        )
        if not has_contract_amount and _invoice_amount(record.non_contract_amount, "非合同收款金额") == amount:
            return record
    return None


def _payment_apply_payload(request, data: dict, item: CrmPaymentRecord | None = None):
    current_customer_id = str(getattr(item, "customer_id", "") or "").strip() if item else ""
    customer_id = str(data.get("customerId") or data.get("customer_id") or current_customer_id).strip()
    if not customer_id:
        raise ValueError("请选择客户")
    customer = _invoice_customer_for_request(request, customer_id, for_update=True)
    if customer is None:
        raise LookupError("客户不存在或当前账号无权查看")

    entity_id = data.get("companyEntityId", data.get("company_entity_id", getattr(item, "company_entity_id", None)))
    try:
        entity_id = int(entity_id) if entity_id not in (None, "") else 0
    except (TypeError, ValueError):
        entity_id = 0
    entity = get_company_entity(entity_id) if entity_id else None
    if entity is None:
        raise ValueError("请选择我司主体")

    customer_info = _invoice_business_info(
        customer,
        data.get("customerBusinessInfo", data.get("customer_business_info"))
        if "customerBusinessInfo" in data or "customer_business_info" in data
        else (getattr(item, "customer_business_info", None) if item else None),
        require_complete=True,
    )
    status = _payment_status(
        data.get("status", getattr(item, "status", "")),
        direct_receive=bool(data.get("directReceive")),
    )
    if status not in {CrmPaymentRecord.STATUS_RECEIVED, CrmPaymentRecord.STATUS_VOID}:
        raise ValueError("收款状态不合法")
    payment_method, payment_number, payment_date = _payment_validate_status_fields(data, item, status)

    visible_contracts = list(_invoice_visible_contracts(request, customer_id, for_update=True))
    editable_contracts = [contract for contract in visible_contracts if _can_edit_finance_contract(request, contract)]
    requested_rows = data.get("contractItems", data.get("contracts"))
    contract_ids_requested = {
        str(row.get("contractId") or row.get("contract_id") or row.get("id") or "").strip()
        for row in (requested_rows or [])
        if isinstance(row, dict)
    }
    missing_contract_ids = contract_ids_requested - {str(contract.contract_id) for contract in editable_contracts}
    if missing_contract_ids:
        raise LookupError("合同不存在、已删除或当前账号无权查看")
    list(
        CrmPaymentRecord.objects.select_for_update().filter(customer_id=customer_id).values_list("record_id", flat=True)
    )
    exclude_record_id = str(getattr(item, "record_id", "") or "")
    balances = _payment_contract_balances(
        visible_contracts,
        customer_id,
        exclude_record_id=exclude_record_id,
    )
    normalized_items = _payment_normalize_contract_items(
        requested_rows if requested_rows is not None else (item.contract_items if item else []),
        customer_id,
        editable_contracts,
        balances,
    )
    if not normalized_items and not _can_edit_customer(request, customer):
        raise PermissionError("当前账号无权为该客户登记非合同收款")
    contract_amount = sum((_invoice_amount(row.get("amount"), "合同收款金额") for row in normalized_items), Decimal("0.00"))
    non_contract_amount = _invoice_amount(
        data.get("nonContractAmount", data.get("non_contract_amount", getattr(item, "non_contract_amount", 0))),
        "非合同收款金额",
    )
    total_amount = (contract_amount + non_contract_amount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if status != CrmPaymentRecord.STATUS_VOID and total_amount <= 0:
        raise ValueError("请填写合同收款金额或非合同收款金额")

    positive_contract_ids = {
        str(row.get("contractId"))
        for row in normalized_items
        if _invoice_amount(row.get("amount"), "合同收款金额") > 0
    }
    pending_conflict = _payment_pending_conflict(
        customer_id,
        positive_contract_ids,
        exclude_record_id=exclude_record_id,
    )
    if pending_conflict and status != CrmPaymentRecord.STATUS_VOID:
        conflict_record, overlap = pending_conflict
        raise _PaymentConflict(
            f"该客户已有待确认收款记录（{conflict_record.record_id}），合同不能重复登记：{'、'.join(overlap)}"
        )
    if status != CrmPaymentRecord.STATUS_VOID:
        legacy_pending_ids = {
            str(contract.contract_id)
            for contract in visible_contracts
            if _payment_legacy_finance_totals(contract)[1] > 0
        }
        legacy_overlap = sorted(positive_contract_ids & legacy_pending_ids)
        if legacy_overlap:
            raise _PaymentConflict(f"合同已有旧版待确认收款记录，不能重复登记：{'、'.join(legacy_overlap)}")
    if status != CrmPaymentRecord.STATUS_VOID and not positive_contract_ids:
        non_contract_conflict = _payment_non_contract_pending_conflict(
            customer_id,
            non_contract_amount,
            exclude_record_id=exclude_record_id,
        )
        if non_contract_conflict:
            raise _PaymentConflict(
                f"该客户已有相同金额的待确认收款记录（{non_contract_conflict.record_id}），请先处理原记录"
            )
    if status != CrmPaymentRecord.STATUS_VOID:
        number_conflict = _payment_number_conflict(payment_number, exclude_record_id=exclude_record_id)
        if number_conflict:
            raise _PaymentConflict(f"收款凭证号已登记在记录{number_conflict.record_id}中")
    return {
        "customer": customer,
        "customer_name": str(getattr(customer, "name", "") or "").strip(),
        "entity": entity,
        "customer_info": customer_info,
        "company_info": _invoice_company_info(entity),
        "items": normalized_items,
        "non_contract_amount": non_contract_amount,
        "total_amount": total_amount,
        "payment_method": payment_method,
        "note": str(data.get("note") if data.get("note") is not None else getattr(item, "note", "") or "").strip(),
        "status": status,
        "payment_number": payment_number,
        "payment_date": payment_date,
    }


@csrf_exempt
@require_http_methods(["GET", "POST"])
def payment_records_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        qs = CrmPaymentRecord.objects.select_related("customer").exclude(
            status=CrmPaymentRecord.STATUS_VOID,
        )
        visible_customers = _filter_customer_management_queryset_for_crm(
            request,
            CrmCustomer.objects.filter(deleted_at__isnull=True),
        )
        qs = qs.filter(customer_id__in=visible_customers.values("customer_id"))
        params = request.GET
        customer_id = _str(params, "customerId").strip()
        status = _payment_status(_str(params, "status").strip()) if _str(params, "status").strip() else ""
        keyword = _str(params, "q").strip()
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        if status:
            qs = qs.filter(status=status)
        if keyword:
            qs = qs.filter(
                Q(record_id__icontains=keyword)
                | Q(customer_name__icontains=keyword)
                | Q(company_name__icontains=keyword)
                | Q(payment_number__icontains=keyword)
                | Q(note__icontains=keyword)
            )
        page = max(1, _int(params.get("page"), 1))
        page_size = min(100, max(1, _int(params.get("pageSize"), 20)))
        total = qs.count()
        rows = list(qs[(page - 1) * page_size:page * page_size])
        return JsonResponse({
            "items": [serialize_crm_payment_record(row, request) for row in rows],
            "total": total,
            "page": page,
            "pageSize": page_size,
            "totalPages": max(1, (total + page_size - 1) // page_size),
        })
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    try:
        with transaction.atomic():
            values = _payment_apply_payload(request, _body(request))
            item = CrmPaymentRecord.objects.create(
                record_id=_id("payment-record"),
                customer=values["customer"],
                customer_name=values["customer_name"],
                customer_business_info=values["customer_info"],
                company_entity_id=values["entity"].id,
                company_name=values["company_info"]["companyName"],
                company_business_info=values["company_info"],
                contract_items=values["items"],
                non_contract_amount=values["non_contract_amount"],
                total_amount=values["total_amount"],
                payment_method=values["payment_method"],
                note=values["note"],
                status=values["status"],
                payment_number=values["payment_number"],
                payment_date=values["payment_date"],
                attachment={},
                created_by=_actor(request),
                updated_by=_actor(request),
            )
    except LookupError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except PermissionError as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except _PaymentConflict as exc:
        return JsonResponse({"error": str(exc), "code": "PAYMENT_CONFLICT"}, status=409)
    except ValueError as exc:
        return JsonResponse({"error": str(exc), "code": "PAYMENT_VALIDATION_ERROR"}, status=400)
    except IntegrityError:
        return JsonResponse({"error": "收款凭证号已被其他记录使用", "code": "PAYMENT_NUMBER_CONFLICT"}, status=409)
    except PlatformCompanyDirectoryError as exc:
        return company_directory_error_response(exc)
    except Exception:
        logger.exception("CRM payment record create failed")
        return JsonResponse({"error": "收款记录保存失败，请联系管理员查看日志"}, status=500)
    return JsonResponse({"item": serialize_crm_payment_record(item, request)}, status=201)


@csrf_exempt
@require_http_methods(["GET", "PUT"])
def payment_record_item(request, record_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = CrmPaymentRecord.objects.select_related("customer").filter(record_id=record_id).first()
    if item is None or _invoice_customer_for_request(request, str(item.customer_id or "")) is None:
        return JsonResponse({"error": "收款记录不存在或当前账号无权查看"}, status=404)
    if request.method == "GET":
        return JsonResponse({"item": serialize_crm_payment_record(item, request)})
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    if not _payment_editable_for_request(request, item):
        return _crm_record_forbidden()
    data = _body(request)
    conflict = _record_revision_conflict(data, item, "收款记录")
    if conflict is not None:
        return conflict
    try:
        with transaction.atomic():
            locked = CrmPaymentRecord.objects.select_for_update(of=("self",)).select_related("customer").filter(
                record_id=record_id,
            ).first()
            if locked is None:
                return JsonResponse({"error": "收款记录不存在"}, status=404)
            values = _payment_apply_payload(request, data, locked)
            locked.customer = values["customer"]
            locked.customer_name = values["customer_name"]
            locked.customer_business_info = values["customer_info"]
            locked.company_entity_id = values["entity"].id
            locked.company_name = values["company_info"]["companyName"]
            locked.company_business_info = values["company_info"]
            locked.contract_items = values["items"]
            locked.non_contract_amount = values["non_contract_amount"]
            locked.total_amount = values["total_amount"]
            locked.payment_method = values["payment_method"]
            locked.note = values["note"]
            locked.status = values["status"]
            locked.payment_number = values["payment_number"]
            locked.payment_date = values["payment_date"]
            locked.updated_by = _actor(request)
            locked.save()
            item = locked
    except LookupError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except PermissionError as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except _PaymentConflict as exc:
        return JsonResponse({"error": str(exc), "code": "PAYMENT_CONFLICT"}, status=409)
    except ValueError as exc:
        return JsonResponse({"error": str(exc), "code": "PAYMENT_VALIDATION_ERROR"}, status=400)
    except IntegrityError:
        return JsonResponse({"error": "收款凭证号已被其他记录使用", "code": "PAYMENT_NUMBER_CONFLICT"}, status=409)
    except PlatformCompanyDirectoryError as exc:
        return company_directory_error_response(exc)
    except Exception:
        logger.exception("CRM payment record update failed: record_id=%s", record_id)
        return JsonResponse({"error": "收款记录保存失败，请联系管理员查看日志"}, status=500)
    return JsonResponse({"item": serialize_crm_payment_record(item, request)})


def _invoice_attachment_disk_path(path: str) -> Path | None:
    relative_path = str(path or "").strip().replace("\\", "/").lstrip("/")
    if not relative_path:
        return None
    root = (settings.BASE_DIR / "files" / CRM_INVOICE_ATTACHMENT_DIR).resolve()
    candidate = (settings.BASE_DIR / "files" / relative_path).resolve()
    if candidate != root and root not in candidate.parents:
        return None
    return candidate


def _payment_attachment_disk_path(path: str) -> Path | None:
    relative_path = str(path or "").strip().replace("\\", "/").lstrip("/")
    if not relative_path:
        return None
    root = (settings.BASE_DIR / "files" / CRM_PAYMENT_ATTACHMENT_DIR).resolve()
    candidate = (settings.BASE_DIR / "files" / relative_path).resolve()
    if candidate != root and root not in candidate.parents:
        return None
    return candidate


@csrf_exempt
@require_http_methods(["GET", "POST"])
def payment_record_attachment(request, record_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = CrmPaymentRecord.objects.select_related("customer").filter(
        record_id=record_id,
    ).first()
    if item is None or _invoice_customer_for_request(request, str(item.customer_id or "")) is None:
        return JsonResponse({"error": "收款记录不存在或当前账号无权查看"}, status=404)
    attachment = _serialize_invoice_attachment(item.attachment)
    if request.method == "GET":
        disk_path = _payment_attachment_disk_path(attachment.get("path"))
        if disk_path is None or not disk_path.exists() or not disk_path.is_file():
            return JsonResponse({"error": "收款附件不存在"}, status=404)
        filename = attachment.get("name") or disk_path.name
        content_type = attachment.get("contentType") or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(disk_path.open("rb"), as_attachment=True, filename=filename, content_type=content_type)
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    if not _payment_editable_for_request(request, item):
        return _crm_record_forbidden()
    uploaded = request.FILES.get("file") or request.FILES.get("attachment")
    if uploaded is None:
        return JsonResponse({"error": "请选择要上传的收款附件"}, status=400)
    file_size = int(getattr(uploaded, "size", 0) or 0)
    if file_size <= 0:
        return JsonResponse({"error": "收款附件内容为空"}, status=400)
    if file_size > INVOICE_ATTACHMENT_MAX_SIZE:
        return JsonResponse({"error": "收款附件不能超过10MB"}, status=400)
    original_name = Path(str(uploaded.name or "收款附件")).name or "收款附件"
    extension = Path(original_name).suffix.lower()
    if extension not in INVOICE_ATTACHMENT_ALLOWED_EXTENSIONS:
        return JsonResponse({"error": "收款附件的文件类型不支持"}, status=400)
    content_type = str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip().lower()
    if content_type and content_type not in INVOICE_ATTACHMENT_ALLOWED_CONTENT_TYPES:
        return JsonResponse({"error": "收款附件的文件类型不支持"}, status=400)
    target_dir = settings.BASE_DIR / "files" / CRM_PAYMENT_ATTACHMENT_DIR / _safe_filename_part(record_id, "payment")
    target_dir.mkdir(parents=True, exist_ok=True)
    old_path = _payment_attachment_disk_path(attachment.get("path"))
    stored_name = f"{uuid.uuid4().hex}_{_safe_filename_part(Path(original_name).stem, 'payment')}{re.sub(r'[^A-Za-z0-9.]', '', extension)[:16]}"
    output_path = target_dir / stored_name
    with output_path.open("wb") as target:
        for chunk in uploaded.chunks():
            target.write(chunk)
    relative_path = str(output_path.relative_to(settings.BASE_DIR / "files")).replace(os.sep, "/")
    metadata = {
        "id": f"payment-file-{uuid.uuid4().hex[:12]}",
        "name": original_name,
        "path": relative_path,
        "size": file_size,
        "contentType": content_type or mimetypes.guess_type(original_name)[0] or "application/octet-stream",
        "uploadedAt": timezone.now().isoformat(),
        "uploadedBy": _actor(request),
    }
    try:
        with transaction.atomic():
            locked = CrmPaymentRecord.objects.select_for_update(of=("self",)).select_related(
                "customer",
            ).filter(record_id=record_id).first()
            if locked is None:
                output_path.unlink(missing_ok=True)
                return JsonResponse({"error": "收款记录不存在"}, status=404)
            locked.attachment = metadata
            locked.updated_by = _actor(request)
            locked.save(update_fields=["attachment", "updated_by", "updated_at"])
            item = locked
    except Exception:
        output_path.unlink(missing_ok=True)
        logger.exception("CRM payment attachment upload failed: record_id=%s", record_id)
        return JsonResponse({"error": "收款附件上传失败，请联系管理员查看日志"}, status=500)
    if old_path and old_path != output_path:
        try:
            old_path.unlink(missing_ok=True)
        except OSError:
            pass
    return JsonResponse({
        "attachment": {**metadata, "url": f"/api/crm/payment-records/{record_id}/attachment"},
        "item": serialize_crm_payment_record(item, request),
    }, status=201)


@csrf_exempt
@require_http_methods(["GET", "POST"])
def invoice_application_attachment(request, application_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = CrmInvoiceApplication.objects.select_related("customer").filter(
        application_id=application_id,
    ).first()
    if item is None or _invoice_customer_for_request(request, str(item.customer_id or "")) is None:
        return JsonResponse({"error": "发票申请不存在或当前账号无权查看"}, status=404)
    attachment = _serialize_invoice_attachment(item.attachment)
    if request.method == "GET":
        disk_path = _invoice_attachment_disk_path(attachment.get("path"))
        if disk_path is None or not disk_path.exists() or not disk_path.is_file():
            return JsonResponse({"error": "发票附件不存在"}, status=404)
        filename = attachment.get("name") or disk_path.name
        content_type = attachment.get("contentType") or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(disk_path.open("rb"), as_attachment=True, filename=filename, content_type=content_type)
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    if not _invoice_editable_for_request(request, item):
        return _crm_record_forbidden()
    issue_action = str(request.POST.get("action") or "").strip() == "issue"
    if not issue_action and item.status != CrmInvoiceApplication.STATUS_ISSUED:
        return JsonResponse({"error": "待开票记录请使用“去开票”上传附件并完成登记"}, status=400)
    invoice_number = str(request.POST.get("invoiceNumber") or request.POST.get("invoice_number") or "").strip()
    if len(invoice_number) > 128:
        return JsonResponse({"error": "发票号不能超过128个字符"}, status=400)
    uploaded = request.FILES.get("file") or request.FILES.get("attachment")
    if uploaded is None:
        return JsonResponse({"error": "请选择要上传的发票附件"}, status=400)
    file_size = int(getattr(uploaded, "size", 0) or 0)
    if file_size <= 0:
        return JsonResponse({"error": "发票附件内容为空"}, status=400)
    if file_size > INVOICE_ATTACHMENT_MAX_SIZE:
        return JsonResponse({"error": "发票附件不能超过10MB"}, status=400)
    original_name = Path(str(uploaded.name or "发票附件")).name or "发票附件"
    extension = Path(original_name).suffix.lower()
    if extension not in INVOICE_ATTACHMENT_ALLOWED_EXTENSIONS:
        return JsonResponse({"error": "发票附件的文件类型不支持"}, status=400)
    content_type = str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip().lower()
    if content_type and content_type not in INVOICE_ATTACHMENT_ALLOWED_CONTENT_TYPES:
        return JsonResponse({"error": "发票附件的文件类型不支持"}, status=400)
    target_dir = settings.BASE_DIR / "files" / CRM_INVOICE_ATTACHMENT_DIR / _safe_filename_part(application_id, "application")
    target_dir.mkdir(parents=True, exist_ok=True)
    old_path = _invoice_attachment_disk_path(attachment.get("path"))
    stored_name = f"{uuid.uuid4().hex}_{_safe_filename_part(Path(original_name).stem, 'invoice')}{re.sub(r'[^A-Za-z0-9.]', '', extension)[:16]}"
    output_path = target_dir / stored_name
    with output_path.open("wb") as target:
        for chunk in uploaded.chunks():
            target.write(chunk)
    relative_path = str(output_path.relative_to(settings.BASE_DIR / "files")).replace(os.sep, "/")
    now = timezone.now().isoformat()
    metadata = {
        "id": f"invoice-file-{uuid.uuid4().hex[:12]}",
        "name": original_name,
        "path": relative_path,
        "size": file_size,
        "contentType": content_type or mimetypes.guess_type(original_name)[0] or "application/octet-stream",
        "uploadedAt": now,
        "uploadedBy": _actor(request),
    }
    try:
        with transaction.atomic():
            locked = CrmInvoiceApplication.objects.select_for_update(of=("self",)).select_related(
                "customer",
            ).filter(application_id=application_id).first()
            if locked is None:
                output_path.unlink(missing_ok=True)
                return JsonResponse({"error": "发票申请不存在"}, status=404)
            if issue_action:
                if locked.status != CrmInvoiceApplication.STATUS_APPLICATION:
                    output_path.unlink(missing_ok=True)
                    return JsonResponse({"error": "该记录已完成开票，不能重复登记"}, status=409)
                number_conflict = _invoice_number_conflict(
                    invoice_number,
                    exclude_application_id=application_id,
                )
                if number_conflict:
                    output_path.unlink(missing_ok=True)
                    return JsonResponse({"error": f"发票号已登记在申请{number_conflict.application_id}中"}, status=409)
                locked.status = CrmInvoiceApplication.STATUS_ISSUED
                locked.invoice_number = invoice_number
                locked.invoice_date = timezone.localdate().isoformat()
            locked.attachment = metadata
            locked.updated_by = _actor(request)
            update_fields = ["attachment", "updated_by", "updated_at"]
            if issue_action:
                update_fields.extend(["status", "invoice_number", "invoice_date"])
            locked.save(update_fields=update_fields)
            item = locked
    except IntegrityError:
        output_path.unlink(missing_ok=True)
        return JsonResponse({"error": "发票号已被其他申请登记"}, status=409)
    if old_path and old_path != output_path:
        try:
            old_path.unlink(missing_ok=True)
        except OSError:
            pass
    return JsonResponse({
        "attachment": {**metadata, "url": f"/api/crm/invoice-applications/{application_id}/attachment"},
        "item": serialize_crm_invoice_application(item, request),
    }, status=201)


EXPENSE_LEVEL_LABELS = {
    CrmExpenseAllocation.LEVEL_SALESPERSON: "业务员",
    CrmExpenseAllocation.LEVEL_CUSTOMER: "客户",
    CrmExpenseAllocation.LEVEL_CONTRACT: "合同",
}


def _expense_visible_queryset(request, queryset=None):
    queryset = queryset if queryset is not None else CrmExpenseRecord.objects.all()
    queryset = queryset.filter(deleted_at__isnull=True)
    context = _crm_request_context(request)
    if context["is_admin"]:
        return queryset.distinct()
    accessible_user_ids = {
        str(user_id or "").strip()
        for user_id in context.get("accessible_user_ids", set())
        if str(user_id or "").strip()
    }
    current_user_id = str(context.get("user_id") or _actor(request) or "").strip()
    if current_user_id:
        accessible_user_ids.add(current_user_id)
    if not accessible_user_ids:
        return queryset.none()
    return queryset.filter(
        Q(created_by__in=accessible_user_ids)
        | Q(allocations__salesperson_user_id__in=accessible_user_ids),
    ).distinct()


def _expense_editable_for_request(request, item: CrmExpenseRecord) -> bool:
    if item.pk.startswith(CrmExpenseRecord.BORROWING_WRITEOFF_PREFIX):
        return False
    context = _crm_request_context(request)
    if context["is_admin"]:
        return True
    accessible_user_ids = {
        str(user_id or "").strip()
        for user_id in context.get("accessible_user_ids", set())
        if str(user_id or "").strip()
    }
    current_user_id = str(context.get("user_id") or _actor(request) or "").strip()
    if current_user_id:
        accessible_user_ids.add(current_user_id)
    if str(item.created_by or "").strip() in accessible_user_ids:
        return True
    return any(
        str(row.salesperson_user_id or "").strip() in accessible_user_ids
        for row in item.allocations.all()
    )


def _expense_attachment_disk_path(path: str) -> Path | None:
    relative_path = str(path or "").strip().replace("\\", "/").lstrip("/")
    if not relative_path:
        return None
    root = (settings.BASE_DIR / "files" / CRM_EXPENSE_ATTACHMENT_DIR).resolve()
    candidate = (settings.BASE_DIR / "files" / relative_path).resolve()
    if candidate != root and root not in candidate.parents:
        return None
    return candidate


def _serialize_expense_attachment(value, expense_id: str) -> dict:
    if not isinstance(value, dict):
        return {}
    attachment_id = str(value.get("id") or "").strip()
    payload = {
        "id": attachment_id,
        "name": str(value.get("name") or "").strip(),
        "path": str(value.get("path") or "").strip(),
        "size": int(value.get("size") or 0),
        "contentType": str(value.get("contentType") or value.get("content_type") or "").strip(),
        "uploadedAt": str(value.get("uploadedAt") or "").strip(),
        "uploadedBy": str(value.get("uploadedBy") or "").strip(),
    }
    if attachment_id and payload["path"]:
        payload["url"] = f"/api/crm/expense-records/{expense_id}/attachments/{attachment_id}"
    return payload


def serialize_crm_expense_record(item: CrmExpenseRecord, request=None) -> dict:
    allocations = list(item.allocations.all())
    allocated_amount = sum((Decimal(row.amount or 0) for row in allocations), Decimal("0.00"))
    total_amount = Decimal(item.total_amount or 0)
    creator_name = ""
    if item.created_by:
        creator_cache = getattr(request, "_crm_expense_creator_names", None) if request is not None else None
        if creator_cache is None:
            creator_cache = {}
            if request is not None:
                request._crm_expense_creator_names = creator_cache
        if item.created_by not in creator_cache:
            creator_cache[item.created_by] = str(
                Employee.objects.filter(user_id=item.created_by).values_list("name", flat=True).first() or ""
            ).strip()
        creator_name = creator_cache[item.created_by]
    return {
        "id": item.expense_id,
        "expenseId": item.expense_id,
        "name": item.name or "",
        "expenseType": item.expense_type or "",
        "expenseDate": item.expense_date or "",
        "companyEntityId": item.company_entity_id or "",
        "companyName": item.company_name or "",
        "totalAmount": float(total_amount),
        "allocatedAmount": float(allocated_amount),
        "remainingAmount": float(max(Decimal("0.00"), total_amount - allocated_amount)),
        "status": item.status or CrmExpenseRecord.STATUS_PENDING,
        "note": item.note or "",
        "attachments": [
            _serialize_expense_attachment(row, str(item.expense_id))
            for row in (item.attachments if isinstance(item.attachments, list) else [])
            if isinstance(row, dict)
        ],
        "allocations": [
            {
                "id": row.allocation_id,
                "allocationId": row.allocation_id,
                "targetLevel": row.target_level,
                "targetLevelLabel": EXPENSE_LEVEL_LABELS.get(row.target_level, row.target_level),
                "targetId": (
                    row.salesperson_user_id
                    if row.target_level == CrmExpenseAllocation.LEVEL_SALESPERSON
                    else str(row.customer_id or "")
                    if row.target_level == CrmExpenseAllocation.LEVEL_CUSTOMER
                    else str(row.contract_id or "")
                ),
                "salespersonUserId": row.salesperson_user_id or "",
                "salespersonName": row.salesperson_name or "",
                "customerId": row.customer_id or "",
                "customerName": row.customer_name or "",
                "contractId": row.contract_id or "",
                "contractNo": row.contract_no or "",
                "projectName": row.project_name or "",
                "amount": float(row.amount or 0),
            }
            for row in allocations
        ],
        "createdBy": item.created_by or "",
        "createdByName": creator_name or item.created_by or "",
        "updatedBy": item.updated_by or "",
        "createdAt": item.created_at.isoformat() if item.created_at else "",
        "updatedAt": item.updated_at.isoformat() if item.updated_at else "",
        "canEdit": bool(request is not None and _expense_editable_for_request(request, item)),
    }


def _expense_salesperson_target(request, user_id: str) -> tuple[str, str]:
    normalized_user_id = str(user_id or "").strip()
    if not normalized_user_id:
        raise ValueError("请选择业务员")
    context = _crm_request_context(request)
    if not context["is_admin"] and normalized_user_id not in context.get("accessible_user_ids", set()):
        raise PermissionError("当前账号无权选择该业务员")
    enabled_user_ids = _crm_enabled_salesperson_user_ids()
    if enabled_user_ids and normalized_user_id not in enabled_user_ids:
        raise LookupError("该人员不在CRM业务员范围内")
    employee = Employee.objects.filter(
        user_id=normalized_user_id,
        status=Employee.STATUS_ACTIVE,
        account_status=Employee.ACCOUNT_ENABLED,
    ).only("user_id", "name").first()
    if employee is None:
        raise LookupError("业务员不存在或已离职")
    return normalized_user_id, str(employee.name or normalized_user_id).strip()


def _expense_customer_target(request, customer_id: str) -> CrmCustomer:
    normalized_customer_id = str(customer_id or "").strip()
    if not normalized_customer_id:
        raise ValueError("请选择客户")
    customer = _filter_customer_management_queryset_for_crm(
        request,
        CrmCustomer.objects.filter(customer_id=normalized_customer_id, deleted_at__isnull=True),
    ).first()
    if customer is None:
        raise LookupError("客户不存在或当前账号无权查看")
    return customer


def _expense_contract_target(request, contract_id: str) -> CrmContract:
    normalized_contract_id = str(contract_id or "").strip()
    if not normalized_contract_id:
        raise ValueError("请选择合同")
    contract = CrmContract.objects.select_related(
        "opportunity", "opportunity__customer",
    ).filter(contract_id=normalized_contract_id, deleted_at__isnull=True).first()
    if contract is None:
        raise LookupError("合同不存在或已删除")
    if contract.opportunity_id:
        is_visible = _filter_opportunity_queryset_for_crm(
            request,
            CrmOpportunity.objects.filter(
                opportunity_id=contract.opportunity_id,
                deleted_at__isnull=True,
            ),
        ).exists()
    else:
        is_visible = _direct_contract_visible(request, contract)
    if not is_visible:
        raise PermissionError("当前账号无权选择该合同")
    return contract


def _expense_contract_customer(contract: CrmContract) -> CrmCustomer | None:
    if contract.opportunity_id and contract.opportunity is not None:
        return contract.opportunity.customer
    customer_id = str(contract.customer_id or "").strip()
    return CrmCustomer.objects.filter(customer_id=customer_id, deleted_at__isnull=True).first() if customer_id else None


def _expense_employee_name(user_id: str, fallback: str = "") -> str:
    normalized_user_id = str(user_id or "").strip()
    if not normalized_user_id:
        return str(fallback or "").strip()
    return str(
        Employee.objects.filter(user_id=normalized_user_id).values_list("name", flat=True).first()
        or fallback
        or normalized_user_id
    ).strip()


def _expense_normalize_allocations(request, raw_rows) -> tuple[list[dict], Decimal, str]:
    if raw_rows is None:
        raw_rows = []
    if not isinstance(raw_rows, list):
        raise ValueError("分摊明细格式不正确")
    if len(raw_rows) > 200:
        raise ValueError("单笔费用最多添加200条分摊明细")
    normalized = []
    seen_targets = set()
    total = Decimal("0.00")
    for index, raw in enumerate(raw_rows):
        if not isinstance(raw, dict):
            raise ValueError("分摊明细格式不正确")
        level = str(raw.get("targetLevel") or raw.get("target_level") or "").strip()
        if level not in EXPENSE_LEVEL_LABELS:
            raise ValueError("分摊精度不正确")
        target_id = str(
            raw.get("targetId")
            or raw.get("target_id")
            or raw.get("salespersonUserId")
            or raw.get("salesperson_user_id")
            or raw.get("customerId")
            or raw.get("customer_id")
            or raw.get("contractId")
            or raw.get("contract_id")
            or ""
        ).strip()
        amount = _invoice_amount(raw.get("amount"), "分摊金额", allow_blank=False)
        if amount <= 0:
            raise ValueError("分摊金额必须大于0")
        values = {
            "allocation_id": _id("expense-allocation"),
            "target_level": level,
            "salesperson_user_id": "",
            "salesperson_name": "",
            "customer": None,
            "customer_name": "",
            "contract": None,
            "contract_no": "",
            "project_name": "",
            "amount": amount,
            "sort_order": index,
        }
        if level == CrmExpenseAllocation.LEVEL_SALESPERSON:
            salesperson_id, salesperson_name = _expense_salesperson_target(request, target_id)
            values.update(salesperson_user_id=salesperson_id, salesperson_name=salesperson_name)
            identity = (level, salesperson_id)
        elif level == CrmExpenseAllocation.LEVEL_CUSTOMER:
            customer = _expense_customer_target(request, target_id)
            values.update(
                salesperson_user_id=str(customer.owner_user_id or "").strip(),
                salesperson_name=str(customer.owner or "").strip() or _expense_employee_name(customer.owner_user_id),
                customer=customer,
                customer_name=str(customer.name or "").strip(),
            )
            identity = (level, str(customer.customer_id))
        else:
            contract = _expense_contract_target(request, target_id)
            customer = _expense_contract_customer(contract)
            opportunity = contract.opportunity
            salesperson_id = str(
                getattr(opportunity, "owner_user_id", "")
                or getattr(customer, "owner_user_id", "")
                or contract.created_by
                or ""
            ).strip()
            salesperson_name = str(
                getattr(opportunity, "owner", "")
                or getattr(customer, "owner", "")
                or ""
            ).strip() or _expense_employee_name(salesperson_id)
            values.update(
                salesperson_user_id=salesperson_id,
                salesperson_name=salesperson_name,
                customer=customer,
                customer_name=str(
                    getattr(customer, "name", "")
                    or contract.customer_name
                    or ""
                ).strip(),
                contract=contract,
                contract_no=str(contract.contract_no or "").strip(),
                project_name=str(
                    contract.project_name
                    or getattr(opportunity, "name", "")
                    or ""
                ).strip(),
            )
            identity = (level, str(contract.contract_id))
        if identity in seen_targets:
            raise ValueError(f"同一{EXPENSE_LEVEL_LABELS[level]}不能重复分摊")
        seen_targets.add(identity)
        total += amount
        normalized.append(values)
    status = CrmExpenseRecord.STATUS_PENDING
    if total > 0:
        status = CrmExpenseRecord.STATUS_ARCHIVED if all(
            row["target_level"] == CrmExpenseAllocation.LEVEL_CONTRACT for row in normalized
        ) else CrmExpenseRecord.STATUS_ALLOCATING
    return normalized, total.quantize(Decimal("0.01")), status


def _expense_apply_payload(request, data: dict, item: CrmExpenseRecord | None = None) -> dict:
    name = str(data.get("name", getattr(item, "name", "")) or "").strip()
    if not name:
        raise ValueError("请填写费用名称")
    if len(name) > 255:
        raise ValueError("费用名称不能超过255个字符")
    expense_type = str(data.get("expenseType", data.get("expense_type", getattr(item, "expense_type", "其他"))) or "其他").strip()
    if len(expense_type) > 64:
        raise ValueError("费用类型不能超过64个字符")
    expense_date = str(data.get("expenseDate", data.get("expense_date", getattr(item, "expense_date", ""))) or "").strip()
    if not expense_date:
        raise ValueError("请选择费用日期")
    try:
        datetime.strptime(expense_date, "%Y-%m-%d")
    except ValueError:
        raise ValueError("费用日期格式不正确")
    entity_id = data.get("companyEntityId", data.get("company_entity_id", getattr(item, "company_entity_id", None)))
    try:
        entity_id = int(entity_id) if entity_id not in (None, "") else 0
    except (TypeError, ValueError):
        entity_id = 0
    entity = get_company_entity(entity_id) if entity_id else None
    if entity is None:
        raise ValueError("请选择我司主体")
    total_amount = _invoice_amount(
        data.get("totalAmount", data.get("total_amount", getattr(item, "total_amount", 0))),
        "费用总金额",
        allow_blank=False,
    )
    if total_amount <= 0:
        raise ValueError("费用总金额必须大于0")
    raw_allocations = data.get("allocations") if "allocations" in data else (
        list(item.allocations.values()) if item is not None else []
    )
    allocations, allocated_amount, status = _expense_normalize_allocations(request, raw_allocations)
    if allocated_amount > total_amount:
        raise ValueError(f"分摊金额合计不能超过费用总金额，当前超出{allocated_amount - total_amount:.2f}元")
    if allocated_amount != total_amount:
        status = CrmExpenseRecord.STATUS_ALLOCATING if allocated_amount > 0 else CrmExpenseRecord.STATUS_PENDING
    elif not all(row["target_level"] == CrmExpenseAllocation.LEVEL_CONTRACT for row in allocations):
        status = CrmExpenseRecord.STATUS_ALLOCATING
    else:
        status = CrmExpenseRecord.STATUS_ARCHIVED
    return {
        "name": name,
        "expense_type": expense_type or "其他",
        "expense_date": expense_date,
        "entity": entity,
        "company_name": str(entity.company_name or "").strip(),
        "total_amount": total_amount,
        "note": str(data.get("note", getattr(item, "note", "")) or "").strip(),
        "allocations": allocations,
        "status": status,
    }


def _expense_replace_allocations(item: CrmExpenseRecord, rows: list[dict]) -> None:
    item.allocations.all().delete()
    CrmExpenseAllocation.objects.bulk_create([
        CrmExpenseAllocation(expense=item, **row) for row in rows
    ])


@csrf_exempt
@require_http_methods(["GET", "POST"])
def expense_records_collection(request):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    if request.method == "GET":
        qs = _expense_visible_queryset(
            request,
            CrmExpenseRecord.objects.prefetch_related(
                "allocations", "allocations__customer", "allocations__contract",
            ),
        )
        status = str(request.GET.get("status") or "").strip()
        keyword = str(request.GET.get("q") or "").strip()
        if status:
            qs = qs.filter(status=status)
        if keyword:
            qs = qs.filter(
                Q(expense_id__icontains=keyword)
                | Q(name__icontains=keyword)
                | Q(expense_type__icontains=keyword)
                | Q(company_name__icontains=keyword)
                | Q(note__icontains=keyword)
                | Q(allocations__salesperson_name__icontains=keyword)
                | Q(allocations__customer_name__icontains=keyword)
                | Q(allocations__contract_no__icontains=keyword)
                | Q(allocations__project_name__icontains=keyword)
            ).distinct()
        page = max(1, _int(request.GET.get("page"), 1))
        page_size = min(100, max(1, _int(request.GET.get("pageSize"), 20)))
        total = qs.count()
        rows = list(qs[(page - 1) * page_size:page * page_size])
        return JsonResponse({
            "items": [serialize_crm_expense_record(row, request) for row in rows],
            "total": total,
            "page": page,
            "pageSize": page_size,
            "totalPages": max(1, (total + page_size - 1) // page_size),
        })
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    try:
        with transaction.atomic():
            values = _expense_apply_payload(request, _body(request))
            item = CrmExpenseRecord.objects.create(
                expense_id=_id("expense-record"),
                name=values["name"],
                expense_type=values["expense_type"],
                expense_date=values["expense_date"],
                company_entity_id=values["entity"].id,
                company_name=values["company_name"],
                total_amount=values["total_amount"],
                note=values["note"],
                attachments=[],
                status=values["status"],
                created_by=_actor(request),
                updated_by=_actor(request),
            )
            _expense_replace_allocations(item, values["allocations"])
    except LookupError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except PermissionError as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except ValueError as exc:
        return JsonResponse({"error": str(exc), "code": "EXPENSE_VALIDATION_ERROR"}, status=400)
    except PlatformCompanyDirectoryError as exc:
        return company_directory_error_response(exc)
    except Exception:
        logger.exception("CRM expense record create failed")
        return JsonResponse({"error": "费用记录保存失败，请联系管理员查看日志"}, status=500)
    item = CrmExpenseRecord.objects.prefetch_related("allocations").get(pk=item.pk)
    return JsonResponse({"item": serialize_crm_expense_record(item, request)}, status=201)


@csrf_exempt
@require_http_methods(["GET", "PUT", "DELETE"])
def expense_record_item(request, expense_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _expense_visible_queryset(
        request,
        CrmExpenseRecord.objects.prefetch_related("allocations"),
    ).filter(expense_id=expense_id).first()
    if item is None:
        return JsonResponse({"error": "费用记录不存在或当前账号无权查看"}, status=404)
    if request.method == "GET":
        return JsonResponse({"item": serialize_crm_expense_record(item, request)})
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    if not _expense_editable_for_request(request, item):
        return _crm_record_forbidden()
    if request.method == "DELETE":
        item.deleted_at = timezone.now()
        item.updated_by = _actor(request)
        item.save(update_fields=["deleted_at", "updated_by", "updated_at"])
        return JsonResponse({"deleted": True, "id": expense_id})
    data = _body(request)
    conflict = _record_revision_conflict(data, item, "费用记录")
    if conflict is not None:
        return conflict
    try:
        with transaction.atomic():
            locked = CrmExpenseRecord.objects.select_for_update(of=("self",)).select_related(
            ).prefetch_related("allocations").filter(
                expense_id=expense_id,
                deleted_at__isnull=True,
            ).first()
            if locked is None:
                return JsonResponse({"error": "费用记录不存在"}, status=404)
            values = _expense_apply_payload(request, data, locked)
            locked.name = values["name"]
            locked.expense_type = values["expense_type"]
            locked.expense_date = values["expense_date"]
            locked.company_entity_id = values["entity"].id
            locked.company_name = values["company_name"]
            locked.total_amount = values["total_amount"]
            locked.note = values["note"]
            locked.status = values["status"]
            locked.updated_by = _actor(request)
            locked.save()
            _expense_replace_allocations(locked, values["allocations"])
            item = locked
    except LookupError as exc:
        return JsonResponse({"error": str(exc)}, status=404)
    except PermissionError as exc:
        return JsonResponse({"error": str(exc)}, status=403)
    except ValueError as exc:
        return JsonResponse({"error": str(exc), "code": "EXPENSE_VALIDATION_ERROR"}, status=400)
    except PlatformCompanyDirectoryError as exc:
        return company_directory_error_response(exc)
    except Exception:
        logger.exception("CRM expense record update failed: expense_id=%s", expense_id)
        return JsonResponse({"error": "费用记录保存失败，请联系管理员查看日志"}, status=500)
    item = CrmExpenseRecord.objects.prefetch_related("allocations").get(pk=item.pk)
    return JsonResponse({"item": serialize_crm_expense_record(item, request)})


@csrf_exempt
@require_http_methods(["GET", "POST", "DELETE"])
def expense_record_attachment(request, expense_id: str, attachment_id: str = ""):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _expense_visible_queryset(
        request,
        CrmExpenseRecord.objects.prefetch_related("allocations"),
    ).filter(expense_id=expense_id).first()
    if item is None:
        return JsonResponse({"error": "费用记录不存在或当前账号无权查看"}, status=404)
    attachments = [
        _serialize_expense_attachment(row, expense_id)
        for row in (item.attachments if isinstance(item.attachments, list) else [])
        if isinstance(row, dict)
    ]
    if request.method == "GET" and not attachment_id:
        return JsonResponse({"items": attachments})
    attachment = next((row for row in attachments if row.get("id") == str(attachment_id or "")), None)
    if request.method == "GET":
        if attachment is None:
            return JsonResponse({"error": "费用附件不存在"}, status=404)
        disk_path = _expense_attachment_disk_path(attachment.get("path"))
        if disk_path is None or not disk_path.exists() or not disk_path.is_file():
            return JsonResponse({"error": "费用附件不存在"}, status=404)
        filename = attachment.get("name") or disk_path.name
        content_type = attachment.get("contentType") or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        return FileResponse(disk_path.open("rb"), as_attachment=True, filename=filename, content_type=content_type)
    denied = _ensure_not_limited_opportunity_role(request)
    if denied is not None:
        return denied
    if not _expense_editable_for_request(request, item):
        return _crm_record_forbidden()
    if request.method == "DELETE":
        if attachment is None:
            return JsonResponse({"error": "费用附件不存在"}, status=404)
        with transaction.atomic():
            locked = CrmExpenseRecord.objects.select_for_update(of=("self",)).filter(
                expense_id=expense_id,
                deleted_at__isnull=True,
            ).first()
            if locked is None:
                return JsonResponse({"error": "费用记录不存在"}, status=404)
            current_attachments = [
                _serialize_expense_attachment(row, expense_id)
                for row in (locked.attachments if isinstance(locked.attachments, list) else [])
                if isinstance(row, dict)
            ]
            attachment = next((row for row in current_attachments if row.get("id") == attachment_id), None)
            if attachment is None:
                return JsonResponse({"error": "费用附件不存在"}, status=404)
            next_attachments = [row for row in current_attachments if row.get("id") != attachment_id]
            locked.attachments = [{key: value for key, value in row.items() if key != "url"} for row in next_attachments]
            locked.updated_by = _actor(request)
            locked.save(update_fields=["attachments", "updated_by", "updated_at"])
        disk_path = _expense_attachment_disk_path(attachment.get("path"))
        if disk_path is not None:
            try:
                disk_path.unlink(missing_ok=True)
            except OSError:
                logger.warning("CRM expense attachment delete failed: path=%s", disk_path)
        return JsonResponse({"deleted": True, "id": attachment_id})

    uploaded_files = request.FILES.getlist("files") or request.FILES.getlist("file")
    if not uploaded_files:
        return JsonResponse({"error": "请选择要上传的费用附件"}, status=400)
    if len(uploaded_files) > CRM_EXPENSE_ATTACHMENT_MAX_FILES_PER_REQUEST:
        return JsonResponse({"error": f"单次最多上传{CRM_EXPENSE_ATTACHMENT_MAX_FILES_PER_REQUEST}个附件"}, status=400)
    if len(attachments) + len(uploaded_files) > CRM_EXPENSE_ATTACHMENT_MAX_FILES_PER_RECORD:
        return JsonResponse({"error": f"单笔费用最多保留{CRM_EXPENSE_ATTACHMENT_MAX_FILES_PER_RECORD}个附件"}, status=400)
    existing_total = sum(int(row.get("size") or 0) for row in attachments)
    incoming_total = 0
    for uploaded in uploaded_files:
        file_size = int(getattr(uploaded, "size", 0) or 0)
        if file_size <= 0:
            return JsonResponse({"error": f"附件「{uploaded.name}」内容为空"}, status=400)
        if file_size > INVOICE_ATTACHMENT_MAX_SIZE:
            return JsonResponse({"error": f"附件「{uploaded.name}」不能超过10MB"}, status=400)
        original_name = Path(str(uploaded.name or "费用附件")).name or "费用附件"
        extension = Path(original_name).suffix.lower()
        if extension not in INVOICE_ATTACHMENT_ALLOWED_EXTENSIONS:
            return JsonResponse({"error": f"附件「{original_name}」的文件类型不支持"}, status=400)
        content_type = str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip().lower()
        if content_type and content_type not in INVOICE_ATTACHMENT_ALLOWED_CONTENT_TYPES:
            return JsonResponse({"error": f"附件「{original_name}」的文件类型不支持"}, status=400)
        incoming_total += file_size
    if existing_total + incoming_total > CRM_EXPENSE_ATTACHMENT_MAX_TOTAL_SIZE:
        return JsonResponse({"error": "单笔费用附件总容量不能超过100MB"}, status=400)

    target_dir = settings.BASE_DIR / "files" / CRM_EXPENSE_ATTACHMENT_DIR / _safe_filename_part(expense_id, "expense")
    target_dir.mkdir(parents=True, exist_ok=True)
    created_paths = []
    new_attachments = []
    now = timezone.now().isoformat()
    actor = _actor(request)
    try:
        for uploaded in uploaded_files:
            original_name = Path(str(uploaded.name or "费用附件")).name or "费用附件"
            extension = re.sub(r"[^A-Za-z0-9.]", "", Path(original_name).suffix)[:16]
            stored_name = f"{uuid.uuid4().hex}_{_safe_filename_part(Path(original_name).stem, 'expense')}{extension}"
            output_path = target_dir / stored_name
            with output_path.open("wb") as target:
                for chunk in uploaded.chunks():
                    target.write(chunk)
            created_paths.append(output_path)
            relative_path = str(output_path.relative_to(settings.BASE_DIR / "files")).replace(os.sep, "/")
            new_attachments.append({
                "id": f"expense-file-{uuid.uuid4().hex[:12]}",
                "name": original_name,
                "path": relative_path,
                "size": int(getattr(uploaded, "size", 0) or 0),
                "contentType": str(getattr(uploaded, "content_type", "") or "").split(";", 1)[0].strip().lower()
                or mimetypes.guess_type(original_name)[0]
                or "application/octet-stream",
                "uploadedAt": now,
                "uploadedBy": actor,
            })
        with transaction.atomic():
            locked = CrmExpenseRecord.objects.select_for_update(of=("self",)).filter(
                expense_id=expense_id,
                deleted_at__isnull=True,
            ).first()
            if locked is None:
                raise LookupError("费用记录不存在")
            current_attachments = [
                {key: value for key, value in row.items() if key != "url"}
                for row in (locked.attachments if isinstance(locked.attachments, list) else [])
                if isinstance(row, dict)
            ]
            if len(current_attachments) + len(new_attachments) > CRM_EXPENSE_ATTACHMENT_MAX_FILES_PER_RECORD:
                raise ValueError(f"单笔费用最多保留{CRM_EXPENSE_ATTACHMENT_MAX_FILES_PER_RECORD}个附件")
            if sum(int(row.get("size") or 0) for row in current_attachments) + incoming_total > CRM_EXPENSE_ATTACHMENT_MAX_TOTAL_SIZE:
                raise ValueError("单笔费用附件总容量不能超过100MB")
            locked.attachments = current_attachments + new_attachments
            locked.updated_by = actor
            locked.save(update_fields=["attachments", "updated_by", "updated_at"])
            item = locked
    except ValueError as exc:
        for output_path in created_paths:
            output_path.unlink(missing_ok=True)
        return JsonResponse({"error": str(exc)}, status=400)
    except Exception:
        for output_path in created_paths:
            output_path.unlink(missing_ok=True)
        logger.exception("CRM expense attachment upload failed: expense_id=%s", expense_id)
        return JsonResponse({"error": "费用附件上传失败，请联系管理员查看日志"}, status=500)
    return JsonResponse({
        "items": [_serialize_expense_attachment(row, expense_id) for row in new_attachments],
        "attachments": [
            _serialize_expense_attachment(row, expense_id)
            for row in (item.attachments if isinstance(item.attachments, list) else [])
        ],
    }, status=201)


@require_GET
def opportunity_solution_products(request, opportunity_id: str):
    from .special_prices import active_quote, project_products

    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.filter(opportunity_id=opportunity_id, deleted_at__isnull=True),
    ).first()
    if item is None:
        return JsonResponse({"error": "商机不存在"}, status=404)
    try:
        record = fetch_mall_solution_product(item.opportunity_id)
    except MallSolutionProductsError as exc:
        logger.warning("Mall solution product lookup failed for %s: %s", item.opportunity_id, exc)
        return JsonResponse({"error": str(exc)}, status=502)
    products = [
        normalize_solution_product(
            row,
            opportunity_id=item.opportunity_id,
            solution=record.get("solution"),
        )
        for row in record.get("products") or []
    ]
    solution, products, special_pricing = project_products(
        active_quote(item.special_price_quote, item.our_amount), record.get("solution"), products,
    )
    return JsonResponse({
        "opportunityId": item.opportunity_id,
        "solution": solution,
        "products": products,
        "items": products,
        **({"specialPricing": special_pricing} if special_pricing else {}),
        "projectDetailUrl": record.get("projectDetailUrl") or "",
    })


@csrf_exempt
@require_http_methods(["GET", "POST", "DELETE"])
def opportunity_item(request, opportunity_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.select_related("customer", "signing_customer").filter(
            opportunity_id=opportunity_id,
        ),
    ).first()
    if item is None:
        return JsonResponse({"error": "商机不存在"}, status=404)
    if request.method == "GET":
        from .workbench_contracts import submitted_contract_reference

        payload = serialize_opportunity(item, request)
        payload["contractReviewSubmitted"] = payload["canContractReview"] and submitted_contract_reference(item) is not None
        return JsonResponse({
            "item": payload,
            "integrators": [serialize_integrator(row) for row in item.integrators.all()],
            "competitors": [serialize_competitor(row) for row in item.competitors.all()],
        })
    if request.method == "DELETE":
        if not _can_delete_opportunity(request, item):
            return _crm_record_forbidden()
        before = _opportunity_history_snapshot(item, include_children=True)
        item.deleted_at = timezone.now()
        item.save(update_fields=["deleted_at", "updated_at"])
        _sync_customer_derived_metrics({item.customer_id})
        after = _opportunity_history_snapshot(item, include_children=True)
        change_lines = _history_diff_lines(before, after, OPPORTUNITY_HISTORY_FIELDS)
        _record_crm_history(
            request,
            CrmHistoryLog.MODULE_OPPORTUNITY,
            item.opportunity_id,
            item.name,
            "delete",
            _history_summary(f"删除商机「{item.name}」", change_lines),
        )
        if _customer_related_opportunity_changed(item, before):
            _bump_customer_list_cache_version()
        _bump_opportunity_list_cache_version()
        return JsonResponse({"item": serialize_opportunity(item, request)})
    return _update_opportunity(request, item, _body(request))


def _update_opportunity(request, item: CrmOpportunity, data: dict, *, board_edit: bool = False):
    stage_reason = _str(data, "stageReason").strip()
    status_reason = _str(data, "statusReason").strip()
    if not status_reason and _legacy_failed_stage_requested(data.get("stage")):
        status_reason = stage_reason
    removed_attachment_paths: set[str] = set()
    try:
        with transaction.atomic():
            # Joining nullable customer relations here makes PostgreSQL reject
            # FOR UPDATE because the nullable side is represented by an outer
            # join. Lock only the opportunity row; snapshots load relations as
            # needed after the lock has been acquired.
            item = CrmOpportunity.objects.select_for_update().filter(pk=item.pk).first()
            if item is None:
                return JsonResponse({"error": "商机不存在"}, status=404)
            conflict = _record_revision_conflict(data, item, "商机")
            if conflict is not None:
                return conflict
            is_restore = data.get("restore") is True and item.deleted_at is not None
            solution_authorization_only = _is_opportunity_solution_authorization_only(request, item)
            if is_restore and (
                _context_is_solution_only(_crm_request_context(request))
                or solution_authorization_only
            ):
                return _crm_record_forbidden()
            before = _opportunity_history_snapshot(item, include_children=True)
            before_attachment_paths = _opportunity_contract_attachment_paths(item)
            legacy_validation_baseline = _signed_contract_legacy_validation_baseline(request, item)
            can_edit_owner = _can_edit_opportunity_owner(request, item)
            can_edit_solution_owner = _can_edit_opportunity_solution_owner(request, item)
            if not _can_edit_opportunity(request, item):
                return _crm_record_forbidden()
            if data.get("restore") is True:
                item.deleted_at = None
            _apply_opportunity(item, data, request)
            if item.status == OPPORTUNITY_STATUS_FAILED and status_reason and not _contract_info_has_content(item.failure_reason):
                item.failure_reason = _sanitize_crm_rich_text_html(status_reason)
            if not can_edit_owner:
                _preserve_opportunity_owner_fields_for_participant(request, item, before, can_edit_owner=can_edit_owner)
            if not can_edit_solution_owner:
                _preserve_opportunity_solution_owner_fields(item, before)
            if solution_authorization_only:
                _preserve_opportunity_customer_fields(item, before)
                _preserve_opportunity_procurement_source_fields(item, before)
            if not item.name:
                return JsonResponse({"error": "商机名称不能为空"}, status=400)
            if item.customer is None:
                return JsonResponse({"error": "请选择有效客户"}, status=400)
            denied_core_required = _validate_opportunity_core_required(
                item,
                legacy_baseline=legacy_validation_baseline,
                board_create=board_edit,
            )
            if denied_core_required is not None:
                return denied_core_required
            denied_manual_stage = _validate_manual_opportunity_stage_change(before.get("stage"), item.stage, stage_reason)
            if denied_manual_stage is not None:
                return denied_manual_stage
            if not board_edit:
                denied_bid_required = _validate_opportunity_bid_required(item)
                if denied_bid_required is not None:
                    return denied_bid_required
                denied_project_info_required = _validate_opportunity_project_info_required(
                    item, legacy_baseline=legacy_validation_baseline,
                )
                if denied_project_info_required is not None:
                    return denied_project_info_required
                denied_integration_required = _validate_opportunity_integration_required(
                    item, legacy_baseline=legacy_validation_baseline,
                )
                if denied_integration_required is not None:
                    return denied_integration_required
                denied_win_required = _validate_opportunity_win_required(item)
                if denied_win_required is not None:
                    return denied_win_required
            denied_contract_required = _validate_opportunity_contract_required(
                item,
                legacy_baseline=legacy_validation_baseline,
            )
            if denied_contract_required is not None:
                return denied_contract_required
            denied_failure_required = _validate_opportunity_failure_required(item, status_reason)
            if denied_failure_required is not None:
                return denied_failure_required
            denied_owner = _validate_record_owner_identity(item.owner_user_id)
            if denied_owner is not None:
                return denied_owner
            if not _crm_employee_has_enabled_department_user_id(item.owner_user_id, _crm_request_context(request)["enabled_department_ids"]):
                return JsonResponse({"error": "业务员未启用CRM"}, status=403)
            if can_edit_owner and not _record_owner_is_accessible(request, item.owner, item.owner_user_id):
                return _opportunity_owner_forbidden()
            if not _can_edit_opportunity(request, item):
                return _crm_record_forbidden()
            item.save()
            if not solution_authorization_only:
                _sync_lecai_procurement_status_for_opportunity(item)
            _replace_opportunity_children(item, data)
            _sync_customer_derived_metrics({before.get("customerId"), item.customer_id})
            after = _opportunity_history_snapshot(item, include_children=True)
            removed_attachment_paths = before_attachment_paths - _opportunity_contract_attachment_paths(item)
            change_lines = _history_diff_lines(before, after, OPPORTUNITY_HISTORY_FIELDS)
            change_lines.extend(_child_history_diff_lines(before.get("integrators", []), after.get("integrators", []), "经销商", INTEGRATOR_HISTORY_FIELDS))
            change_lines.extend(_child_history_diff_lines(before.get("competitors", []), after.get("competitors", []), "竞品", COMPETITOR_HISTORY_FIELDS))
            if before.get("stage") != after.get("stage") and stage_reason:
                change_lines.append(f"【阶段变更原因】{stage_reason}")
            if before.get("opportunityStatus") != after.get("opportunityStatus") and status_reason:
                change_lines.append(f"【状态变更原因】{status_reason}")
            _record_crm_history(
                request,
                CrmHistoryLog.MODULE_OPPORTUNITY,
                item.opportunity_id,
                item.name,
                "restore" if is_restore else "update",
                _history_summary(f"{'恢复' if is_restore else '编辑'}商机「{item.name}」", change_lines),
            )
            if _customer_related_opportunity_changed(item, before):
                _bump_customer_list_cache_version()
            _bump_opportunity_list_cache_version()
    except ValueError as error:
        return JsonResponse({"error": str(error)}, status=400)
    _delete_contract_attachment_paths(removed_attachment_paths)
    payload = serialize_opportunity(item, request)
    if board_edit or (item.stage in ("挂网投标", "中标待签") and not item.lecai_announcement_id):
        _attach_opportunity_board_card_data([item])
        payload.update(creatorName=item.board_creator_name, bidDateHistory=item.board_bid_date_history, boardOriginStage=item.board_origin_stage)
        if item.stage in ("挂网投标", "中标待签"):
            payload.update(hasWinRecord=_contract_info_has_content(item.win_record), winRecordText=_rich_text_history_label(item.win_record))
    return JsonResponse({
        "item": payload,
        "integrators": [serialize_integrator(row) for row in item.integrators.all()],
        "competitors": [serialize_competitor(row) for row in item.competitors.all()],
    })


@csrf_exempt
@require_http_methods(["POST"])
def opportunity_cable(request, opportunity_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.select_related("customer", "signing_customer").filter(
            opportunity_id=opportunity_id,
            deleted_at__isnull=True,
        ),
    ).first()
    if item is None:
        return JsonResponse({"error": "商机不存在"}, status=404)
    if not _can_edit_opportunity(request, item):
        return _crm_record_forbidden()

    data = _body(request)
    conflict = _record_revision_conflict(data, item, "商机")
    if conflict is not None:
        return conflict
    before = _opportunity_history_snapshot(item)
    denied = _apply_opportunity_cable_payload(item, data)
    if denied is not None:
        return denied
    item.save(update_fields=[
        "cable_included",
        "cable_participatable",
        "cable_not_participate_reason",
        "updated_at",
    ])
    after = _opportunity_history_snapshot(item)
    change_lines = _history_diff_lines(before, after, [
        ("cableIncluded", "项目是否有线缆需求"),
        ("cableParticipatable", "线缆我方是否可参与"),
        ("cableNotParticipateReason", "线缆不可参与原因"),
    ])
    if change_lines:
        _record_crm_history(
            request,
            CrmHistoryLog.MODULE_OPPORTUNITY,
            item.opportunity_id,
            item.name,
            "update_cable",
            _history_summary(f"编辑商机线缆「{item.name}」", change_lines),
        )
    _bump_opportunity_list_cache_version()
    return JsonResponse({"item": serialize_opportunity(item, request)})


@csrf_exempt
@require_http_methods(["POST"])
def opportunity_stage(request, opportunity_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.select_related("customer", "signing_customer").filter(
            opportunity_id=opportunity_id,
            deleted_at__isnull=True,
        ),
    ).first()
    if item is None:
        return JsonResponse({"error": "商机不存在"}, status=404)
    if not _can_edit_opportunity(request, item):
        return _crm_record_forbidden()
    data = _body(request)
    conflict = _record_revision_conflict(data, item, "商机")
    if conflict is not None:
        return conflict
    stage_reason = _str(data, "stageReason").strip()
    status_reason = _str(data, "statusReason").strip()
    if not status_reason and _legacy_failed_stage_requested(data.get("stage")):
        status_reason = stage_reason
    before = _opportunity_history_snapshot(item)
    before_attachment_paths = _opportunity_contract_attachment_paths(item)
    requested_stage = _str(data, "stage", item.stage)
    if _legacy_failed_stage_requested(requested_stage):
        item.stage = _normalize_opportunity_stage(item.stage, default="在跟线索")
        item.status = OPPORTUNITY_STATUS_FAILED
    else:
        item.stage = _normalize_opportunity_stage(requested_stage)
        item.status = _normalize_opportunity_status(
            data.get("status", item.status),
            default=_normalize_opportunity_status(item.status),
        )
    update_fields = ["stage", "status", "updated_at"]
    denied_manual_stage = _validate_manual_opportunity_stage_change(before.get("stage"), item.stage, stage_reason)
    if denied_manual_stage is not None:
        return denied_manual_stage
    if "stageDesc" in data:
        item.stage_desc = _str(data, "stageDesc", item.stage_desc)
        update_fields.append("stage_desc")
    if "bidTime" in data:
        item.bid_time = _str(data, "bidTime", item.bid_time)
        update_fields.append("bid_time")
    if "bidRemark" in data:
        item.bid_remark = _str(data, "bidRemark", item.bid_remark)
        update_fields.append("bid_remark")
    if "winRecord" in data:
        item.win_record = _sanitize_crm_rich_text_html(_str(data, "winRecord", item.win_record))
        update_fields.append("win_record")
    if "contractAttachment" in data:
        item.contract_attachment = _serialize_contract_attachments(data.get("contractAttachment"))
        update_fields.append("contract_attachment")
    if "contractInfo" in data:
        item.contract_info = _sanitize_crm_rich_text_html(_str(data, "contractInfo", item.contract_info))
        update_fields.append("contract_info")
    if "failureReason" in data:
        item.failure_reason = _sanitize_crm_rich_text_html(_str(data, "failureReason", item.failure_reason))
        update_fields.append("failure_reason")
    if item.status == OPPORTUNITY_STATUS_FAILED and status_reason and not _contract_info_has_content(item.failure_reason):
        item.failure_reason = _sanitize_crm_rich_text_html(status_reason)
        if "failure_reason" not in update_fields:
            update_fields.append("failure_reason")
    denied_core_required = _validate_opportunity_core_required(item)
    if denied_core_required is not None:
        return denied_core_required
    denied_bid_required = _validate_opportunity_bid_required(item)
    if denied_bid_required is not None:
        return denied_bid_required
    denied_project_info_required = _validate_opportunity_project_info_required(item)
    if denied_project_info_required is not None:
        return denied_project_info_required
    denied_integration_required = _validate_opportunity_integration_required(item)
    if denied_integration_required is not None:
        return denied_integration_required
    denied_win_required = _validate_opportunity_win_required(item)
    if denied_win_required is not None:
        return denied_win_required
    denied_contract_required = _validate_opportunity_contract_required(item)
    if denied_contract_required is not None:
        return denied_contract_required
    denied_failure_required = _validate_opportunity_failure_required(item, status_reason)
    if denied_failure_required is not None:
        return denied_failure_required
    item.save(update_fields=update_fields)
    removed_attachment_paths = before_attachment_paths - _opportunity_contract_attachment_paths(item)
    _delete_contract_attachment_paths(removed_attachment_paths)
    _sync_customer_derived_metrics({item.customer_id})
    after = _opportunity_history_snapshot(item)
    stage_summary = _history_summary(
        f"调整商机阶段/状态「{item.name}」",
        [*_history_diff_lines(before, after, [
            ("stage", "商机阶段"),
            ("opportunityStatus", "商机状态"),
            ("stageDesc", "当前阶段描述"),
            ("winRecord", "中标记录"),
            ("contractInfo", "合同记录"),
            ("failureReason", "失败放弃说明"),
        ]),
        *([f"【阶段变更原因】{stage_reason}"] if before.get("stage") != after.get("stage") and stage_reason else []),
        *([f"【状态变更原因】{status_reason}"] if before.get("opportunityStatus") != after.get("opportunityStatus") and status_reason else []),
        ],
    )
    _record_crm_history(
        request,
        CrmHistoryLog.MODULE_OPPORTUNITY,
        item.opportunity_id,
        item.name,
        "stage",
        stage_summary,
    )
    _bump_opportunity_list_cache_version()
    if _customer_related_opportunity_changed(item, before):
        _bump_customer_list_cache_version()
    return JsonResponse({"item": serialize_opportunity(item, request)})


@csrf_exempt
@require_http_methods(["POST"])
def opportunity_contract_review(request, opportunity_id: str):
    from .workbench_contracts import submitted_contract_reference

    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    data = _body(request)
    if "ourAmount" not in data or "totalAmount" not in data:
        return JsonResponse({"error": "我方金额、项目总金额不能为空"}, status=400)
    our_amount = _decimal(data.get("ourAmount"))
    total_amount = _decimal(data.get("totalAmount"))
    if not our_amount.is_finite() or not total_amount.is_finite():
        return JsonResponse({"error": "合同金额格式不正确"}, status=400)
    try:
        contract_no = (
            _normalize_contract_number_text(data.get("contractNo"), strict=True)
            if "contractNo" in data
            else None
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    with transaction.atomic():
        item = (
            CrmOpportunity.objects
            .select_for_update()
            .filter(opportunity_id=opportunity_id, deleted_at__isnull=True)
            .first()
        )
        if item is None:
            return JsonResponse({"error": "商机不存在"}, status=404)
        if not (_is_crm_admin_request(request) or _is_assigned_opportunity_business_user(request, item)):
            return _crm_record_forbidden()
        current_stage = _normalize_opportunity_stage(item.stage, default="")
        if current_stage == "已签合同":
            return JsonResponse({"error": "该商机已完成合同审核，请刷新页面"}, status=409)
        if current_stage != "待审合同":
            return JsonResponse({"error": "只有待审合同阶段可以进行商务审核"}, status=400)
        submitted = submitted_contract_reference(item)
        submitted_contract = None
        if submitted is not None:
            submitted_contract = CrmContract.objects.select_for_update().filter(
                pk=submitted[0], opportunity=item, deleted_at__isnull=True, status="待审核",
            ).first()
            if submitted_contract is None or submitted_contract.updated_at.isoformat() != submitted[1]:
                return JsonResponse({"error": "送审合同版本已变化，请核对后重新提交"}, status=409)
            if _managed_contract_state(submitted_contract) not in {None, "signed"}:
                return JsonResponse({"error": "当前合同状态不能完成商务审核"}, status=409)
            if (
                contract_no != submitted_contract.contract_no
                or our_amount != submitted_contract.contract_amount
                or total_amount != item.total_amount
            ):
                return JsonResponse({"error": "审核金额和合同编号必须与送审合同一致"}, status=409)
        if not str(contract_no if contract_no is not None else item.contract_no or "").strip():
            return JsonResponse({"error": "合同编号不能为空"}, status=400)
        if "orderTime" in data:
            order_time = _str(data, "orderTime").strip()
            denied_date = _validate_crm_date_text(order_time, "订单时间")
            if denied_date is not None:
                return denied_date
        before = _opportunity_history_snapshot(item)
        update_fields = {
            "our_amount",
            "total_amount",
            "amount",
            "stage",
            "status",
            "updated_at",
        }
        if "customerId" in data:
            customer_id = _str(data, "customerId", "").strip()
            current_customer_id = str(item.customer_id or "").strip()
            if not customer_id:
                return JsonResponse({"error": "请选择有效客户"}, status=400)
            if customer_id != current_customer_id:
                customer = _filter_customer_management_queryset_for_crm(
                    request,
                    CrmCustomer.objects.filter(
                        customer_id=customer_id,
                        deleted_at__isnull=True,
                    ),
                ).first()
                if customer is None:
                    return JsonResponse({"error": "请选择有效客户"}, status=400)
                item.customer = customer
                item.customer_name = customer.name
                update_fields.update({"customer", "customer_name"})
            elif "customerName" in data:
                item.customer_name = _str(data, "customerName", item.customer_name).strip()[:255]
                update_fields.add("customer_name")
        elif "customerName" in data:
            item.customer_name = _str(data, "customerName", item.customer_name).strip()[:255]
            update_fields.add("customer_name")

        if "signingCustomerId" in data:
            signing_customer_id = _str(data, "signingCustomerId", "").strip()
            if signing_customer_id:
                signing_customer_queryset = CrmCustomer.objects.filter(
                    customer_id=signing_customer_id,
                    deleted_at__isnull=True,
                )
                signing_customer = _filter_customer_management_queryset_for_crm(
                    request,
                    signing_customer_queryset,
                ).first()
                keeps_existing_signing_customer = (
                    signing_customer_id == str(item.signing_customer_id or "").strip()
                )
                if signing_customer is None and keeps_existing_signing_customer:
                    signing_customer = CrmCustomer.objects.filter(customer_id=signing_customer_id).first()
                if signing_customer is None:
                    return JsonResponse({"error": "请选择有效的签订单位"}, status=400)
                item.signing_customer = signing_customer
                if not keeps_existing_signing_customer:
                    item.signing_customer_name = signing_customer.name
            else:
                item.signing_customer = None
                item.signing_customer_name = ""
            update_fields.update({"signing_customer", "signing_customer_name"})

        if "dealerCustomerId" in data:
            dealer_customer_id = _str(data, "dealerCustomerId", "").strip()
            current_dealer_customer_id = str(item.dealer_customer_id or "").strip()
            if dealer_customer_id and dealer_customer_id != current_dealer_customer_id:
                dealer_queryset = CrmCustomer.objects.filter(
                    customer_id=dealer_customer_id,
                    category_level1="经销商",
                    deleted_at__isnull=True,
                )
                dealer_customer = _filter_customer_management_queryset_for_crm(
                    request,
                    dealer_queryset,
                ).first()
                if dealer_customer is None:
                    return JsonResponse({"error": "请选择有效的经销商用户"}, status=400)
                item.dealer_customer_id = dealer_customer.customer_id
                item.dealer_customer_name = dealer_customer.name
                item.dealer_customer_province = dealer_customer.province
                item.dealer_customer_city = dealer_customer.city
            elif not dealer_customer_id:
                item.dealer_customer_id = ""
                item.dealer_customer_name = ""
                item.dealer_customer_province = ""
                item.dealer_customer_city = ""
            update_fields.update({
                "dealer_customer_id",
                "dealer_customer_name",
                "dealer_customer_province",
                "dealer_customer_city",
            })

        if contract_no is not None:
            item.contract_no = contract_no
            update_fields.add("contract_no")
        if "orderTime" in data:
            item.order_time = order_time
            update_fields.add("order_time")
        item.our_amount = our_amount
        item.total_amount = total_amount
        item.amount = total_amount
        item.stage = "已签合同"
        item.status = OPPORTUNITY_STATUS_ACTIVE
        item.save(update_fields=update_fields)
        if submitted_contract is not None:
            submitted_contract.status = "已签订"
            submitted_contract.save(update_fields=["status", "updated_at"])
            _record_crm_history(request, "contract", submitted_contract.pk, submitted_contract.project_name, "contract_review", "商务审核通过")
        _sync_customer_derived_metrics({before.get("customerId"), item.customer_id})
        after = _opportunity_history_snapshot(item)
        change_lines = _history_diff_lines(before, after, [
            ("stage", "商机阶段"),
            ("customerName", "客户名称"),
            ("signingCustomerName", "签订单位"),
            ("signingCustomerArea", "签订单位省市区域"),
            ("dealerCustomerName", "经销商用户"),
            ("dealerCustomerArea", "经销商省市区域"),
            ("contractNo", "合同编号"),
            ("orderTime", "订单时间"),
            ("ourAmount", "我方金额"),
            ("totalAmount", "项目总金额"),
        ])
        _record_crm_history(
            request,
            CrmHistoryLog.MODULE_OPPORTUNITY,
            item.opportunity_id,
            item.name,
            "contract_review",
            _history_summary(f"商务审核通过「{item.name}」", change_lines),
        )
        _bump_opportunity_list_cache_version()
        if _customer_related_opportunity_changed(item, before):
            _bump_customer_list_cache_version()

    return JsonResponse({"item": serialize_opportunity(item, request)})


def _contract_pdf_preview_response(request, pdf_payload: dict, seller: dict, filename_stem: str):
    try:
        pdf_content = build_contract_pdf(pdf_payload, seller)
    except Exception:
        logger.exception("CRM contract PDF generation failed")
        return JsonResponse({"error": "合同PDF生成失败"}, status=500)

    safe_filename_stem = re.sub(r"[\r\n/\\]+", "-", str(filename_stem or "").strip()).strip()[:120] or "销售合同"
    filename = f"{safe_filename_stem}-合同预览.pdf"
    preview_id = uuid.uuid4().hex
    preview_root = Path(settings.MEDIA_ROOT) / "crm_contract_pdf_previews"
    preview_path = preview_root / f"{preview_id}.pdf"
    temporary_path = preview_root / f".{preview_id}.tmp"
    try:
        preview_root.mkdir(parents=True, exist_ok=True)
        cutoff = time.time() - CRM_CONTRACT_PDF_PREVIEW_MAX_AGE
        for stale_path in preview_root.glob("*.pdf"):
            try:
                if stale_path.stat().st_mtime < cutoff:
                    stale_path.unlink(missing_ok=True)
            except OSError:
                continue
        temporary_path.write_bytes(pdf_content)
        os.replace(temporary_path, preview_path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        return JsonResponse({"error": "合同PDF预览文件生成失败"}, status=500)

    user_id = get_request_permission_user_id(request) or _crm_request_context(request).get("user_id", "")
    preview_token = signing.dumps(
        {
            "previewId": preview_id,
            "userId": str(user_id or "").strip(),
            "filename": filename,
        },
        salt=CRM_CONTRACT_PDF_PREVIEW_SIGNING_SALT,
        compress=True,
    )
    response = JsonResponse({
        "previewUrl": f"/api/crm/contract-pdf-previews/{quote(preview_token, safe='')}",
        "filename": filename,
        "expiresIn": CRM_CONTRACT_PDF_PREVIEW_MAX_AGE,
    })
    response["Cache-Control"] = "no-store"
    return response


@csrf_exempt
@require_http_methods(["POST"])
def contract_pdf_preview(request, contract_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = CrmContract.objects.select_related("opportunity", "opportunity__customer").filter(
        contract_id=contract_id,
        deleted_at__isnull=True,
    ).first()
    if item is None:
        return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
    if item.opportunity is not None:
        if item.opportunity.deleted_at is not None or _contract_opportunity_for_request(request, item.opportunity_id) is None:
            return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)
    elif not _direct_contract_visible(request, item):
        return JsonResponse({"error": "合同不存在或当前账号无权查看"}, status=404)

    data = _body(request)
    raw_contract_type = str(data.get("contractType", item.contract_type) or "").strip()
    contract_type = OPPORTUNITY_CONTRACT_TYPE_ALIASES.get(raw_contract_type, raw_contract_type)
    if contract_type != "标准合同":
        return JsonResponse({"error": "只有标准合同可以预览或导出"}, status=400)
    try:
        contract_details = _normalize_opportunity_contract_details(
            data.get("contractDetails", item.details),
            strict=True,
        )
        auxiliary_expenses = _normalize_opportunity_auxiliary_expenses(
            data.get("auxiliaryExpenses", item.auxiliary_expenses),
            strict=True,
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    our_amount = _decimal(data.get("ourAmount", data.get("contractAmount", item.contract_amount)))
    if not our_amount.is_finite() or our_amount < 0:
        return JsonResponse({"error": "合同金额格式不正确"}, status=400)
    signing_company = str(
        data.get("sellerName", data.get("signingCompany", item.seller_name or item.signing_company))
        or ""
    ).strip()
    seller_item = find_company_entity(signing_company)
    seller = _serialize_company_entity(seller_item) if seller_item is not None else {
        "companyName": signing_company,
        "taxNumber": "",
        "bankName": "",
        "bankAccount": "",
        "address": "",
        "phone": "",
    }
    seller_business_info = contract_details.get("sellerBusinessInfo")
    if isinstance(seller_business_info, dict) and any(str(value or "").strip() for value in seller_business_info.values()):
        seller = {
            "companyName": str(seller_business_info.get("name") or signing_company).strip(),
            "taxNumber": str(seller_business_info.get("taxNumber") or "").strip(),
            "bankName": str(seller_business_info.get("bankName") or "").strip(),
            "bankAccount": str(seller_business_info.get("bankAccount") or "").strip(),
            "address": str(seller_business_info.get("address") or "").strip(),
            "phone": str(seller_business_info.get("phone") or "").strip(),
        }
    opportunity = item.opportunity
    pdf_payload = {
        "name": str(data.get("name", item.project_name or (opportunity.name if opportunity else "")) or "").strip(),
        "customerName": str(data.get("customerName", item.customer_name or (opportunity.customer_name if opportunity else "")) or "").strip(),
        "dealerCustomerName": str(data.get("dealerCustomerName", opportunity.dealer_customer_name if opportunity else "") or "").strip(),
        "ourAmount": our_amount,
        "contractSigningDate": str(data.get("contractSigningDate", item.signing_date) or "").strip(),
        "contractType": contract_type,
        "signingCompany": signing_company,
        "sellerName": signing_company,
        "auxiliaryExpenses": auxiliary_expenses,
        "contractDetails": contract_details,
    }
    contract_no = str(contract_details.get("contractNo") or item.contract_no or "").strip()
    filename_stem = contract_no or str(item.project_name or "销售合同").strip() or "销售合同"
    return _contract_pdf_preview_response(request, pdf_payload, seller, filename_stem)


@csrf_exempt
@require_http_methods(["POST"])
def opportunity_contract_pdf_preview(request, opportunity_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.filter(
            opportunity_id=opportunity_id,
            deleted_at__isnull=True,
        ),
    ).first()
    if item is None:
        return JsonResponse({"error": "商机不存在或当前账号无权查看"}, status=404)
    if _normalize_opportunity_stage(item.stage, default="") not in {"待审合同", "已签合同"}:
        return JsonResponse({"error": "只有待审合同或已签合同阶段可以预览合同"}, status=400)

    data = _body(request)
    try:
        contract_details = _normalize_opportunity_contract_details(
            data.get("contractDetails", item.contract_details),
            strict=True,
        )
        auxiliary_expenses = _normalize_opportunity_auxiliary_expenses(
            data.get("auxiliaryExpenses", item.auxiliary_expenses),
            strict=True,
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    our_amount = _decimal(data.get("ourAmount", item.our_amount))
    if not our_amount.is_finite() or our_amount < 0:
        return JsonResponse({"error": "我方合同金额格式不正确"}, status=400)
    signing_company = str(
        data.get("sellerName", data.get("signingCompany", item.signing_company))
        or ""
    ).strip()
    seller_item = find_company_entity(signing_company)
    seller = _serialize_company_entity(seller_item) if seller_item is not None else {
        "companyName": signing_company,
        "taxNumber": "",
        "bankName": "",
        "bankAccount": "",
        "address": "",
        "phone": "",
    }
    pdf_payload = {
        "name": str(data.get("name", item.name) or "").strip(),
        "customerName": str(data.get("customerName", item.customer_name) or "").strip(),
        "dealerCustomerName": str(data.get("dealerCustomerName", item.dealer_customer_name) or "").strip(),
        "ourAmount": our_amount,
        "contractSigningDate": str(data.get("contractSigningDate", item.contract_signing_date) or "").strip(),
        "contractType": str(data.get("contractType", item.contract_type) or "").strip(),
        "signingCompany": signing_company,
        "sellerName": signing_company,
        "auxiliaryExpenses": auxiliary_expenses,
        "contractDetails": contract_details,
    }
    contract_no = str(contract_details.get("contractNo") or "").strip()
    filename_stem = contract_no or str(item.name or "销售合同").strip() or "销售合同"
    return _contract_pdf_preview_response(request, pdf_payload, seller, filename_stem)


@require_GET
def opportunity_contract_pdf_preview_file(request, preview_token: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    try:
        payload = signing.loads(
            str(preview_token or "").strip(),
            salt=CRM_CONTRACT_PDF_PREVIEW_SIGNING_SALT,
            max_age=CRM_CONTRACT_PDF_PREVIEW_MAX_AGE,
        )
    except (signing.BadSignature, signing.SignatureExpired):
        return JsonResponse({"error": "合同PDF预览已失效，请重新生成"}, status=403)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "合同PDF预览链接无效"}, status=403)

    preview_id = str(payload.get("previewId") or "").strip()
    signed_user_id = str(payload.get("userId") or "").strip()
    current_user_id = str(
        get_request_permission_user_id(request) or _crm_request_context(request).get("user_id", "") or ""
    ).strip()
    if not re.fullmatch(r"[0-9a-f]{32}", preview_id) or not current_user_id or signed_user_id != current_user_id:
        return JsonResponse({"error": "无权访问该合同PDF预览"}, status=403)

    preview_path = Path(settings.MEDIA_ROOT) / "crm_contract_pdf_previews" / f"{preview_id}.pdf"
    if not preview_path.is_file():
        return JsonResponse({"error": "合同PDF预览已失效，请重新生成"}, status=404)
    filename = str(payload.get("filename") or "销售合同预览.pdf").replace("\r", "").replace("\n", "")
    disposition = "attachment" if str(request.GET.get("download") or "").strip() == "1" else "inline"
    response = FileResponse(preview_path.open("rb"), content_type="application/pdf")
    response["Content-Disposition"] = (
        f"{disposition}; filename=contract-preview.pdf; filename*=UTF-8''{quote(filename)}"
    )
    response["Cache-Control"] = "private, no-store, no-transform"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@csrf_exempt
@require_http_methods(["POST"])
def opportunity_star(request, opportunity_id: str):
    denied = _ensure_crm_access(request)
    if denied is not None:
        return denied
    item = _filter_opportunity_queryset_for_crm(
        request,
        CrmOpportunity.objects.select_related("customer", "signing_customer").filter(
            opportunity_id=opportunity_id,
            deleted_at__isnull=True,
        ),
    ).first()
    if item is None:
        return JsonResponse({"error": "商机不存在"}, status=404)
    if not _can_edit_opportunity(request, item):
        return _crm_record_forbidden()
    data = _body(request)
    user_id = _opportunity_star_user_id(request)
    if not user_id:
        return JsonResponse({"error": "缺少当前用户"}, status=401)
    starred = bool(data.get("starred"))
    if starred:
        CrmOpportunityStar.objects.get_or_create(opportunity=item, user_id=user_id)
    else:
        CrmOpportunityStar.objects.filter(opportunity=item, user_id=user_id).delete()
    _bump_opportunity_star_cache_version(user_id)
    return JsonResponse({"item": serialize_opportunity(item, request)})
