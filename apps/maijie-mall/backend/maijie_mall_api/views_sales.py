from .lectern_lengths import validate_lectern_lengths
from .working_drafts import check_draft_revision, draft_revision
from .classroom_categories import (
    PROJECT_SALES_DEFAULT_CATEGORIES, GROUP_ALIASES, CHILD_ALIASES,
    normalize_classroom_categories as _normalize_project_classroom_categories,
    classroom_item_category,
)
import hashlib
import io
import json
import logging
import re
import unicodedata
import uuid
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

from django.conf import settings
from django.db import transaction
from django.db.models import Case, Count, Exists, F, IntegerField, Max, OuterRef, Q, Subquery, Sum, Value, When
from django.http import HttpResponse
from django.utils import timezone

from .api_utils import (
    ApiError, api_view, audit, body, can_access_all_temp_products, can_manage, clean_text,
    current_user, date_or_none, decimal_or_none, int_or_none, json_value, method, ok,
    permission_codes, quantity_or_default, require_permission,
)
from .models import (
    AppUser, Customer, Opportunity, PresalesRecord, Product, Solution, SolutionItem,
    SolutionTemplate, SolutionTemplateWorkingDraft, SolutionWorkingDraft, TempProduct,
)
from .pricing import product_solution_price_override, user_price_preference
from .crm_source import (
    CrmPermissionDenied, CrmSourceError, crm_sync_access_denied,
    fetch_crm_customers, fetch_crm_opportunity_detail,
    sync_crm_opportunities,
)
from .crm_writeback import CrmWritebackError, sync_opportunity_to_crm
from .opportunity_matching import (
    canonical_crm_opportunity_for_legacy_alias,
    is_legacy_excel_crm_source,
)
from .org_client import AuthOrgError, organization_user, organization_users
from .task_sync import sync_presales_record_to_task
from .search_utils import filter_queryset_search
from .solution_direct_import import apply_direct_import_payload_defaults
from .solution_import_matching import (
    ImportProductMatcher, identity_normalize as _excel_identity_normalize,
    link_import_temp_products,
)
from .temp_product_compat import effective_archive_parameters, image_urls
from .serializers import (
    OPPORTUNITY_SUMMARY_FIELDS,
    opportunity_out,
    opportunity_summary_out,
    product_out,
    solution_item_out,
    solution_out,
    temp_product_optional_product_map,
    temp_product_out,
)


logger = logging.getLogger(__name__)


STAGES = [
    ("new", "线索池"), ("following", "在跟线索"), ("confirmed", "确认商机"),
    ("solution_design", "方案渗透"), ("bidding", "招标攻坚"), ("bid_won", "中标确认"),
    ("contract_signed", "合同签订"), ("lost", "失败/放弃"), ("paused", "暂停"),
]
PRESALES_WORKFLOW_NODES = (
    {"key": "presales_apply", "label": "售前申请", "owner": "销售"},
    {"key": "requirement_confirm", "label": "需求确认", "owner": "销售 / 售前"},
    {"key": "solution_design", "label": "方案设计", "owner": "售前"},
    {"key": "quotation_review", "label": "报价评审", "owner": "销售 / 主管"},
    {"key": "delivery_handover", "label": "交付移交", "owner": "销售 / 交付"},
)
PRESALES_NODE_KEYS = {node["key"] for node in PRESALES_WORKFLOW_NODES}
PRESALES_ATTACHMENT_TYPES = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
PRESALES_ATTACHMENT_LIMIT = 30 * 1024 * 1024
OPPORTUNITY_FIELDS = (
    "name", "customer_name", "stage", "order_type", "key_contact", "project_overview",
    "requirement_description", "current_stage_description", "our_situation", "our_products",
    "cannot_participate_reason", "competitor_info", "dealer_info", "is_favorite", "is_pinned",
)
CRM_WRITEBACK_FIELDS = set(OPPORTUNITY_FIELDS) - {"is_favorite", "is_pinned"} | {
    "owner_user_id", "project_start_date", "project_end_date", "expected_close_date",
    "expected_amount", "our_amount", "success_rate",
}
PRODUCT_ORDER_TYPES = {"产品销售", "产品业务", "产品订单"}
OPPORTUNITY_ORDER_TYPES = {"产品销售", "项目销售"}
# Product-sales exports use the salesperson quote terminology throughout. Keep
# the key/label pairs in one place so the selectable fields and workbook
# headers cannot drift apart again.
PRODUCT_SALES_EXPORT_FIELDS = (
    ("index", "序号"),
    ("product_name", "产品名称"),
    ("parameter", "参数"),
    ("model", "型号"),
    ("brand", "品牌"),
    ("product_ownership", "产品属性"),
    ("unit", "单位"),
    ("quantity", "数量"),
    ("a1_unit_price", "A1单价"),
    ("recommended_factory_price", "推荐出厂价"),
    ("auxiliary_fee", "辅助费用"),
    ("cost_subtotal", "成本小计"),
    ("actual_factory_price", "业务员报价"),
    ("sales_margin_rate", "业务员毛利率"),
    ("image", "图片"),
    ("remark", "备注"),
    ("kingdee_code", "金蝶代码"),
    ("customization", "定制内容"),
)
# Product-sales quotes have no separate project budget price. Their final
# salesperson quote is exported through the same compact budget columns used
# by project-sales exports.
PRODUCT_SALES_MINIMAL_EXPORT_FIELDS = (
    ("index", "序号"),
    ("product_name", "设备名称"),
    ("parameter", "参数"),
    ("quantity", "数量"),
    ("unit", "单位"),
    ("brand", "品牌"),
    ("salesperson_unit_price", "报价单价"),
    ("salesperson_total_price", "报价总价"),
    ("image", "图片"),
    ("model", "型号"),
)
# Import templates follow the project-sales convention: the export includes
# the display-only sequence number, while imported rows rebuild it in order.
PRODUCT_SALES_IMPORT_FIELDS = (
    *PRODUCT_SALES_MINIMAL_EXPORT_FIELDS[1:],
    ("customization", "定制内容"),
    ("customization_image", "定制图片"),
)
PRODUCT_SALES_DIRECT_IMPORT_FIELDS = (
    *PRODUCT_SALES_IMPORT_FIELDS[:5],
    ("kingdee_code", "金蝶代码"),
    ("a1", "A1单价"),
    *PRODUCT_SALES_IMPORT_FIELDS[5:],
)
AUXILIARY_FEE_KEYS = ("freight", "unloading", "upstairs", "installation", "debugging")
AUXILIARY_FEE_LABELS = dict(zip(AUXILIARY_FEE_KEYS, ("运费", "卸货费", "搬楼费", "安装费", "调试费")))
AUXILIARY_FEE_LABELS["cooperation"] = "合作费"
SERVICE_AUXILIARY_KEYS = ("installation", "debugging")
OWN_PRODUCT_BRAND_KEYWORDS = ("迈杰", "优学", "宝诺", "定制")

_EXCEL_PARAMETER_PREFIX_RE = re.compile(
    r"^\s*(?:\d{1,3}\s*[.．、:：)）-](?!\d)\s*|[\uFF08(\u3010\[]\s*\d{1,3}\s*[\uFF09)\u3011\]]\s*)"
)
_EXCEL_PARAMETER_MARKER_RE = re.compile(
    r"(?:^|(?<=[\r\n;；:：\s]))(?:\d{1,3}\s*[.．、:：)）-](?!\d)\s*|[\uFF08(\u3010\[]\s*\d{1,3}\s*[\uFF09)\u3011\]]\s*)"
)
_EXCEL_PARAMETER_LABEL_PREFIX_RE = re.compile(r"^\s*参数\s*\d{1,3}\s*[:：]\s*")
_EXCEL_PARAMETER_LABEL_MARKER_RE = re.compile(
    r"(?:^|[\r\n;；/／\s])(?P<prefix>参数\s*\d{1,3}\s*[:：]\s*)"
)


def _product_ownership_from_brand(value):
    brand = str(value or "").strip()
    return "自有" if any(keyword in brand for keyword in OWN_PRODUCT_BRAND_KEYWORDS) else "外购"


def _strip_excel_parameter_prefix(value):
    item = _EXCEL_PARAMETER_LABEL_PREFIX_RE.sub("", str(value or ""), count=1)
    return _EXCEL_PARAMETER_PREFIX_RE.sub("", item, count=1).rstrip(";； ").strip()


def _split_excel_parameter_items(value):
    source = str(value or "").strip()
    if not source:
        return []
    items = []
    for line in re.split(r"\r?\n+", source):
        text = line.strip()
        if not text:
            continue
        label_matches = list(_EXCEL_PARAMETER_LABEL_MARKER_RE.finditer(text))
        label_prefix = text[:label_matches[0].start("prefix")].strip() if label_matches else ""
        if label_matches and (not label_prefix or label_prefix.endswith(("：", ":"))):
            for index, match in enumerate(label_matches):
                start = match.start("prefix")
                end = (
                    label_matches[index + 1].start("prefix")
                    if index + 1 < len(label_matches)
                    else len(text)
                )
                item = _strip_excel_parameter_prefix(text[start:end])
                if index + 1 < len(label_matches):
                    item = item.rstrip("/／ ").strip()
                if item:
                    items.append(item)
            continue
        matches = list(_EXCEL_PARAMETER_MARKER_RE.finditer(text))
        prefix = text[:matches[0].start()].strip() if matches else ""
        if matches and (not prefix or prefix.endswith(("：", ":"))):
            for index, match in enumerate(matches):
                end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
                item = _strip_excel_parameter_prefix(text[match.start():end])
                if index + 1 < len(matches):
                    item = item.rstrip("/／ ").strip()
                if item:
                    items.append(item)
            continue
        item = _strip_excel_parameter_prefix(text)
        if item:
            items.append(item)
    return items


def _number_excel_parameter_text(values):
    sources = values if isinstance(values, (list, tuple)) else [values]
    items = []
    for value in sources:
        items.extend(_split_excel_parameter_items(value))
    return "\n".join(f"{index}.{item}" for index, item in enumerate(items, start=1))


def _parameter_item_match_identity(value):
    return "".join(
        character
        for character in unicodedata.normalize("NFKC", str(value or "")).casefold()
        if not character.isspace() and not unicodedata.category(character).startswith("P")
    )


def _parameter_match_identity(values):
    sources = values if isinstance(values, (list, tuple)) else [values]
    items = []
    for value in sources:
        items.extend(_split_excel_parameter_items(value))
    return tuple(sorted(
        identity
        for item in items
        if (identity := _parameter_item_match_identity(item))
    ))


def _catalogue_parameter_match_type(catalogue_item, excel_parameter):
    excel_identity = _parameter_match_identity(excel_parameter)
    if not excel_identity or catalogue_item is None:
        return None
    rows = effective_archive_parameters(
        getattr(catalogue_item, "archive_parameters", []),
        getattr(catalogue_item, "specs", ""),
    )
    for parameter_type in ("scheme", "tender", "bid"):
        archive_identity = _parameter_match_identity([
            row.get(parameter_type, "")
            for row in rows
            if isinstance(row, dict) and str(row.get(parameter_type, "")).strip()
        ])
        if archive_identity and archive_identity == excel_identity:
            return parameter_type
    return None


def _normalize_quote_targets(value):
    """Keep only the numeric target values used by the classroom quote overview."""
    if not isinstance(value, dict):
        return {}
    result = {}
    for group_key in ("salesperson", "dealer", "budget"):
        source = value.get(group_key)
        if not isinstance(source, dict):
            continue
        group = {}
        fields = ("amount", "margin") if group_key != "budget" else ("amount",)
        for field in fields:
            raw = source.get(field)
            number = decimal_or_none(raw)
            group[field] = float(number) if number is not None else None
        if group_key == "salesperson" and "auxiliary_amount" in source:
            auxiliary_amount = decimal_or_none(source.get("auxiliary_amount"))
            group["auxiliary_amount"] = (
                float(max(auxiliary_amount, Decimal("0"))) if auxiliary_amount is not None else None
            )
        result[group_key] = group
    if "classroom_count" in value:
        classroom_count = int_or_none(value.get("classroom_count"))
        if classroom_count is not None:
            result["classroom_count"] = max(classroom_count, 1)
    if "fee" in value:
        fee = decimal_or_none(value.get("fee"))
        result["fee"] = float(max(fee, Decimal("0"))) if fee is not None else None
    return result


def _normalize_auxiliary_fees(value):
    """Normalize editable logistics/service fees before they enter a version."""
    if not value or not isinstance(value, dict):
        return {"mode": "manual", "items": []}
    if value.get("mode") == "manual":
        source_items = value.get("items", [])
        if not isinstance(source_items, list):
            raise ApiError("辅助费用明细格式无效", 422, "VALIDATION_ERROR")
        result = {"mode": "manual", "items": []}
        identities = set()
        for index, row in enumerate(source_items, 1):
            if not isinstance(row, dict):
                raise ApiError("辅助费用明细格式无效", 422, "VALIDATION_ERROR")
            key = row.get("key") if row.get("key") in AUXILIARY_FEE_LABELS else "other"
            name = AUXILIARY_FEE_LABELS.get(key) or clean_text(row.get("name"), 100)
            if not name:
                raise ApiError(f"请填写第 {index} 项辅助费用的名称", 422, "VALIDATION_ERROR")
            try:
                amount = decimal_or_none(row.get("amount"))
                if amount is not None:
                    if not amount.is_finite() or amount < 0:
                        raise ValueError
                    amount = amount.quantize(Decimal("0.01"))
            except (InvalidOperation, TypeError, ValueError):
                raise ApiError(f"第 {index} 项辅助费用金额无效", 422, "VALIDATION_ERROR")
            identity = clean_text(row.get("id"), 64) or f"fee-{index}"
            suffix = 1
            while identity in identities:
                identity = f"fee-{index}-{suffix}"
                suffix += 1
            identities.add(identity)
            result["items"].append({
                "id": identity, "key": key, "name": name,
                "amount": float(amount) if amount is not None else None,
                "enabled": True, "responsibility": "solution",
            })
        return result
    distance = decimal_or_none(value.get("distanceKm", value.get("distance_km")))
    freight_unit_price = decimal_or_none(value.get("freightUnitPrice", value.get("freight_unit_price")))
    result = {
        "distanceKm": float(max(distance, Decimal("0"))) if distance is not None else None,
        "freightUnitPrice": float(max(freight_unit_price, Decimal("0"))) if freight_unit_price is not None else None,
        "pricing": {},
        "items": [],
    }
    source_pricing = value.get("pricing") if isinstance(value.get("pricing"), dict) else {}
    for key in ("unloading", "upstairs"):
        source = source_pricing.get(key) if isinstance(source_pricing.get(key), dict) else {}
        fallback = value.get(key) if isinstance(value.get(key), dict) else {}
        basis = str(source.get("basis", source.get("mode", fallback.get("basis", fallback.get("mode", "volume"))))).strip().lower()
        if basis not in {"weight", "volume"}:
            basis = "volume"
        weight_price = decimal_or_none(source.get("weightUnitPrice", source.get("weight_unit_price", fallback.get("weightUnitPrice", fallback.get("weight_unit_price")))))
        volume_price = decimal_or_none(source.get("volumeUnitPrice", source.get("volume_unit_price", fallback.get("volumeUnitPrice", fallback.get("volume_unit_price")))))
        pricing = {
            "basis": basis,
            "weightUnitPrice": float(max(weight_price, Decimal("0"))) if weight_price is not None else None,
            "volumeUnitPrice": float(max(volume_price, Decimal("0"))) if volume_price is not None else None,
        }
        if key == "upstairs":
            floors = int_or_none(source.get("floors", fallback.get("floors")))
            pricing["floors"] = max(floors or 1, 1)
        result["pricing"][key] = pricing
    source_items = value.get("items") if isinstance(value.get("items"), list) else []
    source_map = {str(row.get("key")): row for row in source_items if isinstance(row, dict) and row.get("key")}
    for key in AUXILIARY_FEE_KEYS:
        source = source_map.get(key)
        if source is None and isinstance(value.get(key), dict):
            source = value[key]
        source = source or {}
        result["items"].append({
            "key": key,
            # Fee types are always included; responsibility controls who bears
            # the amount and an amount of zero naturally makes an unused fee free.
            "enabled": True,
            "responsibility": "solution" if source.get("responsibility") == "solution" else "customer",
            # Amount is derived from pricing settings or product service fees.
            # Never accept a client-provided summary as a manual price source.
            "amount": 0,
            "note": clean_text(source.get("note"), 500),
        })
    source_selections = value.get("serviceSelections", value.get("service_selections"))
    if isinstance(source_selections, dict):
        result["serviceSelections"] = {}
        for identity, source in source_selections.items():
            if not isinstance(source, dict):
                continue
            normalized_selection = {}
            for key in SERVICE_AUXILIARY_KEYS:
                entry = source.get(key)
                if not isinstance(entry, dict):
                    continue
                unit_amount = decimal_or_none(entry.get("unitAmount", entry.get("unit_amount")))
                total_amount = decimal_or_none(entry.get("totalAmount", entry.get("total_amount")))
                product_id = int_or_none(entry.get("productId", entry.get("product_id")))
                normalized_selection[key] = {
                    "selected": str(entry.get("selected", entry.get("enabled", False))).strip().casefold() in {"1", "true", "yes", "y", "是", "有"},
                    "unitAmount": float(max(unit_amount, Decimal("0"))) if unit_amount is not None else None,
                    "totalAmount": float(max(total_amount, Decimal("0"))) if total_amount is not None else None,
                    "productId": product_id,
                    "productName": clean_text(entry.get("productName", entry.get("product_name")), 255),
                }
            if normalized_selection:
                result["serviceSelections"][str(identity)] = normalized_selection
    return result


def _service_selection_unit_amount(item, key, selection):
    if isinstance(selection, dict):
        raw = selection.get("unitAmount", selection.get("unit_amount"))
        amount = decimal_or_none(raw)
        if amount is not None:
            return max(amount, Decimal("0"))
    product = getattr(item, "product", None)
    if product is not None:
        amount = getattr(product, f"{key}_fee", None)
        if amount is not None:
            return max(amount, Decimal("0"))
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    for name in (f"{key}_fee", f"{key}Fee"):
        amount = decimal_or_none(snapshot.get(name))
        if amount is not None:
            return max(amount, Decimal("0"))
    return Decimal("0")


def _measurement_number(value):
    if value is None or value == "":
        return Decimal("0")
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return Decimal(match.group(0)) if match else Decimal("0")


def _snapshot_measurement(snapshot, kind):
    snapshot = snapshot if isinstance(snapshot, dict) else {}
    containers = [
        snapshot,
        snapshot.get("archive_parameters"), snapshot.get("archiveParameters"),
        snapshot.get("parameters"), snapshot.get("product_parameters"),
        snapshot.get("productParameters"), snapshot.get("product_archive"),
        snapshot.get("productArchive"), snapshot.get("attrs"),
        snapshot.get("attributes"), snapshot.get("base_info"), snapshot.get("baseInfo"),
    ]
    names = (
        ("weight_kg", "gross_weight_kg", "net_weight_kg", "weight", "gross_weight", "grossWeight", "netWeight")
        if kind == "weight" else
        ("volume_m3", "package_volume_m3", "volume", "package_volume", "volumeM3")
    )
    normalized_names = {re.sub(r"[^a-z0-9]", "", name.lower()) for name in names}
    for container in containers:
        if not isinstance(container, (dict, list)):
            continue
        if isinstance(container, dict):
            for name in names:
                value = container.get(name)
                if value is not None and value != "":
                    return _measurement_number(value)
            rows = container.values()
        else:
            rows = container
        for value in rows:
            if not isinstance(value, dict):
                continue
            key = re.sub(
                r"[^a-z0-9]", "",
                str(value.get("key") or value.get("name") or value.get("label") or value.get("field") or "").lower(),
            )
            if key in normalized_names:
                return _measurement_number(
                    value.get("value", value.get("text", value.get("content", value.get("val"))))
                )
    if kind == "volume":
        for container in containers:
            if not isinstance(container, dict):
                continue
            package_size = container.get("packageSize", container.get("package_size"))
            if not isinstance(package_size, dict):
                continue
            value = package_size.get("volumeM3", package_size.get("volume_m3", package_size.get("volume")))
            if value is not None and value != "":
                return _measurement_number(value)
    return Decimal("0")


def _service_selection_total(
    solution,
    normalized,
    key,
    responsibility="solution",
    solution_items=None,
):
    fee = next((item for item in normalized.get("items", []) if item.get("key") == key), None) or {}
    if fee.get("responsibility") != responsibility:
        return Decimal("0")
    selections = normalized.get("serviceSelections") if isinstance(normalized.get("serviceSelections"), dict) else {}
    total = Decimal("0")
    is_product_business = _is_product_order_type(_solution_order_type(solution))
    items = (
        solution.items.select_related("product").all()
        if solution_items is None
        else solution_items
    )
    for item in items:
        selection = selections.get(str(item.lineage_key), {})
        unit_amount = _service_selection_unit_amount(item, key, selection.get(key))
        if unit_amount <= 0:
            continue
        multiplier = Decimal(str(item.quantity or 0))
        if not is_product_business:
            multiplier *= Decimal(str(_classroom_count(solution, item.classroom_type)))
        total += unit_amount * multiplier
    return total.quantize(Decimal("0.01"))


def _apply_automatic_auxiliary_amounts(solution, normalized, solution_items=None):
    if normalized.get("mode") == "manual":
        return normalized
    amounts = {key: Decimal("0") for key in AUXILIARY_FEE_KEYS}
    if _is_product_order_type(_solution_order_type(solution)):
        solution_items = (
            list(solution.items.select_related("product").all())
            if solution_items is None
            else solution_items
        )
        total_weight = sum(
            (_snapshot_measurement(item.snapshot_json, "weight") * Decimal(str(item.quantity or 0)) for item in solution_items),
            Decimal("0"),
        )
        total_volume = sum(
            (_snapshot_measurement(item.snapshot_json, "volume") * Decimal(str(item.quantity or 0)) for item in solution_items),
            Decimal("0"),
        )
        freight_price = decimal_or_none(normalized.get("freightUnitPrice"))
        if freight_price is not None:
            distance = decimal_or_none(normalized.get("distanceKm")) or Decimal("0")
            amounts["freight"] = total_volume * max(freight_price, Decimal("0")) * max(distance, Decimal("0"))
        for key in ("unloading", "upstairs"):
            pricing = normalized.get("pricing", {}).get(key) or {}
            basis = "weight" if pricing.get("basis") == "weight" else "volume"
            unit_price = decimal_or_none(pricing.get("weightUnitPrice" if basis == "weight" else "volumeUnitPrice"))
            if unit_price is None:
                continue
            metric = total_weight if basis == "weight" else total_volume
            floors = Decimal(str(max(int_or_none(pricing.get("floors")) or 1, 1))) if key == "upstairs" else Decimal("1")
            amounts[key] = metric * max(unit_price, Decimal("0")) * floors
        for key in SERVICE_AUXILIARY_KEYS:
            amounts[key] = (
                _service_selection_total(
                    solution,
                    normalized,
                    key,
                    "solution",
                    solution_items,
                )
                + _service_selection_total(
                    solution,
                    normalized,
                    key,
                    "customer",
                    solution_items,
                )
            )
    for row in normalized.get("items", []):
        key = row.get("key")
        if key in amounts:
            row["amount"] = float(max(amounts[key], Decimal("0")).quantize(Decimal("0.01")))
    return normalized


def _auxiliary_solution_total(value, solution=None, solution_items=None):
    normalized = _normalize_auxiliary_fees(value)
    # Project sales now accepts manual scheme-level fees. Legacy automatic
    # project payloads were never applicable and must not change old totals.
    if (solution is not None and not _is_product_order_type(_solution_order_type(solution))
            and normalized.get("mode") != "manual"):
        return Decimal("0.00")
    if solution is not None:
        normalized = _apply_automatic_auxiliary_amounts(
            solution,
            normalized,
            solution_items=solution_items,
        )
    total = Decimal("0")
    for row in normalized["items"]:
        if not row.get("enabled") or row.get("responsibility") != "solution":
            continue
        total += Decimal(str(row.get("amount") or 0))
    return total.quantize(Decimal("0.01"))


def _is_product_order_type(value):
    return str(value or "").strip() in PRODUCT_ORDER_TYPES


def _solution_order_type(solution):
    snapshot = solution.opportunity_snapshot if isinstance(solution.opportunity_snapshot, dict) else {}
    if solution.opportunity.source_opportunity_id:
        return str(solution.opportunity.order_type or snapshot.get("order_type") or "").strip()
    return str(snapshot.get("order_type") or solution.opportunity.order_type or "").strip()


@api_view
def customers(request):
    user = current_user(request)
    if request.method == "GET":
        try:
            sync_crm_opportunities(request, user)
            items = fetch_crm_customers(request)
        except CrmSourceError as exc:
            raise ApiError(str(exc), 502, "CRM_SOURCE_UNAVAILABLE") from exc
        counts = {
            row["source_customer_id"]: row["count"]
            for row in Opportunity.objects.filter(
                source_customer_id__in=[item["id"] for item in items],
                is_deleted=False,
            ).values("source_customer_id").annotate(count=Count("id"))
        }
        return ok([{**item, "count": counts.get(item["id"], 0)} for item in items])

    query = Customer.objects.filter(is_deleted=False).select_related("owner", "department")
    if not can_manage(user):
        query = query.filter(owner=user)
    if request.method == "POST":
        payload = body(request)
        name = clean_text(payload.get("name"), 200)
        if not name:
            raise ApiError("客户名称不能为空", 422)
        item, _ = Customer.objects.get_or_create(name=name, owner=user, is_deleted=False, defaults={"created_by": user})
        return ok({"id": item.id, "name": item.name, "owner_id": item.owner_id}, "客户已保存", 201)
    if request.method == "DELETE":
        name = request.GET.get("name", "").strip()
        target = query.filter(name=name).first()
        if not target:
            raise ApiError("客户不存在", 404, "NOT_FOUND")
        if Opportunity.objects.filter(customer_name=name, is_deleted=False).exists():
            raise ApiError("客户仍有关联商机，不能删除", 409, "CUSTOMER_IN_USE")
        target.is_deleted = True
        target.save(update_fields=["is_deleted", "updated_at"])
        return ok(None, "客户已删除")
    raise ApiError("请求方法不受支持", 405)


def _active_opportunity_owner(auth_user_id):
    normalized_user_id = str(auth_user_id or "").strip()
    if not normalized_user_id:
        raise ApiError("请选择负责人", 422, "OWNER_REQUIRED")
    try:
        employee, _revision = organization_user(normalized_user_id)
    except AuthOrgError as exc:
        raise ApiError(str(exc), 503, "AUTH_ORG_UNAVAILABLE") from exc
    if not employee:
        raise ApiError("所选负责人已离职、停用或不存在，请重新选择", 422, "INVALID_OWNER")
    owner, _ = AppUser.objects.update_or_create(
        auth_user_id=normalized_user_id,
        defaults={
            "name": str(employee.get("name") or employee.get("rawName") or normalized_user_id).strip()[:80],
            "avatar_url": str(employee.get("avatarUrl") or "").strip(),
            "status": "active",
        },
    )
    return owner


def _can_change_opportunity_owner(item, user):
    return bool(
        can_manage(user)
        or item.owner_id == user.id
        or item.created_by_id == user.id
    )


def _ensure_opportunity_creator_visibility(item):
    creator = item.created_by
    if not creator:
        return
    creator_user_id = str(creator.auth_user_id or "").strip()
    participants = [
        str(value or "").strip()
        for value in (item.participants or [])
        if str(value or "").strip()
    ]
    participant_names = [
        str(value or "").strip()
        for value in (item.participant_names or [])
        if str(value or "").strip()
    ]
    if creator_user_id and creator_user_id not in participants:
        participants.append(creator_user_id)
    if creator.name and creator.name not in participant_names:
        participant_names.append(creator.name)
    item.participants = participants
    item.participant_names = participant_names


def _sync_local_opportunity_to_crm(item):
    try:
        sync_opportunity_to_crm(item)
    except CrmWritebackError as exc:
        logger.warning("Mall project %s could not sync to CRM: %s", item.id, exc)
        return str(exc)
    item.crm_synced_at = timezone.now()
    item.save(update_fields=["crm_synced_at", "updated_at"])
    return ""


def _apply_opportunity(item, payload, user, *, allow_owner_change=False):
    for field in OPPORTUNITY_FIELDS:
        if field in payload:
            value = payload[field]
            if field in {"is_favorite", "is_pinned"}:
                value = bool(value)
            else:
                value = str(value or "").strip()
            setattr(item, field, value)
    if "owner_user_id" in payload:
        requested_owner_user_id = str(payload.get("owner_user_id") or "").strip()
        current_owner_user_id = str(getattr(item.owner, "auth_user_id", "") or "").strip()
        if requested_owner_user_id != current_owner_user_id:
            if not allow_owner_change:
                raise ApiError("只有项目创建者、当前负责人或管理员可以更改负责人", 403, "OWNER_CHANGE_FORBIDDEN")
            item.owner = _active_opportunity_owner(requested_owner_user_id)
    elif "owner_id" in payload:
        owner_id = int_or_none(payload["owner_id"])
        if owner_id and (can_manage(user) or owner_id == user.id):
            item.owner_id = owner_id
    if "department_id" in payload:
        item.department_id = int_or_none(payload["department_id"])
    if "participants" in payload:
        item.participants = json_value(payload["participants"], [])
    for field in ("project_start_date", "project_end_date", "expected_close_date"):
        if field in payload:
            setattr(item, field, date_or_none(payload[field]))
    for field in ("expected_amount", "our_amount"):
        if field in payload:
            setattr(item, field, decimal_or_none(payload[field]))
    for field in ("success_rate", "classroom_count"):
        if field in payload:
            setattr(item, field, int_or_none(payload[field]))
    if not item.name or not item.customer_name:
        raise ApiError("商机名称和客户名称不能为空", 422)
    if "order_type" in payload and item.order_type not in OPPORTUNITY_ORDER_TYPES:
        raise ApiError("订单类型只能选择产品销售或项目销售", 422)
    if item.stage not in dict(STAGES):
        raise ApiError("商机阶段无效", 422)


@api_view
def opportunities(request, opportunity_id=None, action=None, record_id=None, sub_action=None):
    user = current_user(request)
    if action == "owner-directory":
        require_permission(request, "opportunity.edit")
        method(request, "GET")
        try:
            employees, revision = organization_users()
        except AuthOrgError as exc:
            raise ApiError(str(exc), 503, "AUTH_ORG_UNAVAILABLE") from exc
        return ok({
            "items": [{
                "user_id": str(employee.get("userId") or "").strip(),
                "name": str(employee.get("name") or employee.get("rawName") or employee.get("userId") or "").strip(),
                "avatar_url": str(employee.get("avatarUrl") or "").strip(),
                "pinyin_initials": str(employee.get("pinyinInitials") or "").strip(),
                "departments": employee.get("departments") if isinstance(employee.get("departments"), list) else [],
            } for employee in employees if str(employee.get("userId") or "").strip()],
            "orgRevision": revision,
        })
    crm_snapshot_ids = None
    crm_syncing = False
    if request.method == "GET" and action != "stages":
        try:
            sync_result = sync_crm_opportunities(request, user, background=True)
            if isinstance(sync_result, tuple):
                crm_snapshot_ids, crm_syncing = sync_result
            else:
                crm_snapshot_ids = sync_result
        except CrmSourceError as exc:
            raise ApiError(str(exc), 502, "CRM_SOURCE_UNAVAILABLE") from exc
    visible_solution = Solution.objects.filter(
        opportunity_id=OuterRef("pk"),
        is_deleted=False,
        review_status="approved",
    )
    personal_draft_solution = Solution.objects.filter(
        opportunity_id=OuterRef("pk"),
        is_deleted=False,
        version_no=0,
        created_by=user,
        working_drafts__user=user,
    )
    query = Opportunity.objects.filter(is_deleted=False).select_related("owner", "department").annotate(
        solution_count=Case(
            When(Exists(visible_solution), then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        ),
        solution_id=Subquery(
            visible_solution.order_by(
                "-is_current",
                F("total_amount").desc(nulls_last=True),
                "-version_no",
                "-id",
            ).values("id")[:1],
        ),
        personal_draft_solution_id=Subquery(
            personal_draft_solution.order_by("-working_drafts__updated_at", "-updated_at", "-id").values("id")[:1],
        ),
    )
    if crm_snapshot_ids is not None:
        # System administrators audit the complete mall dataset, including
        # imported local projects whose source owner could not be resolved.
        # Other users keep the CRM-scoped visibility rules below.
        if not user.can_use_system_admin:
            # CRM snapshots define externally visible projects. Mall-local and
            # imported projects continue to use owner/participant permissions.
            local_ids = _local_visible_opportunity_ids(user, local_only=True)
            query = query.filter(Q(id__in=crm_snapshot_ids) | Q(id__in=local_ids))
    elif not can_manage(user):
        query = query.filter(id__in=_local_visible_opportunity_ids(user))

    if action == "stages":
        method(request, "GET")
        return ok([{"value": value, "label": label} for value, label in STAGES])

    if action and action.startswith("presales"):
        opportunity = query.filter(pk=opportunity_id).first()
        if not opportunity:
            raise ApiError("商机不存在或无权访问", 404, "NOT_FOUND")
        return _presales(request, opportunity, action, record_id, sub_action)

    if request.method == "GET":
        if opportunity_id:
            item = query.filter(pk=opportunity_id).first()
            if not item:
                raise ApiError("商机不存在或无权访问", 404, "NOT_FOUND")
            result = opportunity_out(item, True)
            if item.source_opportunity_id and request.GET.get("view", "").strip().lower() != "summary":
                try:
                    result["crm_detail"] = fetch_crm_opportunity_detail(request, item.source_opportunity_id)
                except CrmSourceError:
                    result["crm_detail"] = {
                        "item": deepcopy(item.crm_raw_snapshot or {}),
                        "integrators": [],
                        "competitors": [],
                        "contacts": [],
                        "source": "snapshot",
                    }
            return ok(result)
        scope = request.GET.get("scope", "all").strip().lower()
        if scope not in {"all", "mine"}:
            raise ApiError("项目范围无效", 422, "INVALID_PROJECT_SCOPE")
        if scope == "mine":
            # "我的项目" is an ownership view, not a visibility view. Creators,
            # participants and administrators can still find other accessible
            # projects under "全部项目", but they must not widen this list.
            query = query.filter(owner=user)
        keyword = request.GET.get("keyword", "").strip()
        if keyword:
            query = filter_queryset_search(query, keyword, ("name", "customer_name"))
        if request.GET.get("stage"):
            query = query.filter(stage=request.GET["stage"])
        if request.GET.get("owner_id"):
            query = query.filter(owner_id=request.GET["owner_id"])
        query = query.order_by("-is_pinned", "-updated_at", "-id")
        paginated = "page" in request.GET or "page_size" in request.GET
        page = max(int(request.GET.get("page", 1)), 1) if paginated else 1
        page_size = min(max(int(request.GET.get("page_size", 20)), 1), 1000) if paginated else 0
        total = query.count()
        summary_view = request.GET.get("view", "").strip().lower() == "summary"
        page_query = query[(page - 1) * page_size:page * page_size] if paginated else query
        if not paginated:
            page_size = total
        serializer = opportunity_out
        if summary_view:
            page_query = (
                page_query.select_related(None)
                .select_related("owner")
                .only(*OPPORTUNITY_SUMMARY_FIELDS, "source_opportunity_id", "crm_owner_name", "crm_owner_override_id", "owner__name")
            )
            serializer = opportunity_summary_out
        return ok({
            "items": [serializer(item) for item in page_query],
            "total": total,
            "page": page,
            "page_size": page_size,
            "paginated": paginated,
            "syncing": crm_syncing,
        })

    payload = body(request)
    if request.method == "POST":
        item = Opportunity(
            owner=user,
            created_by=user,
            linked_crm_opportunity_id=f"mall-{uuid.uuid4().hex}",
        )
        _apply_opportunity(item, payload, user, allow_owner_change=True)
        if item.order_type not in OPPORTUNITY_ORDER_TYPES:
            raise ApiError("请选择订单类型", 422)
        _ensure_opportunity_creator_visibility(item)
        item.save()
        Customer.objects.get_or_create(
            name=item.customer_name,
            owner=item.owner or user,
            is_deleted=False,
            defaults={"created_by": user},
        )
        audit(request, object_type="opportunity", object_id=item.id, action="create", after=opportunity_out(item, True), summary=f"创建商机 {item.name}")
        crm_sync_warning = _sync_local_opportunity_to_crm(item)
        result = opportunity_out(item, True)
        result["crm_sync_warning"] = crm_sync_warning
        return ok(result, "商机已创建" if not crm_sync_warning else "商机已创建，CRM 同步暂未完成", 201)

    item = query.filter(pk=opportunity_id).first()
    if not item:
        raise ApiError("商机不存在或无权访问", 404, "NOT_FOUND")
    before = opportunity_out(item, True)
    if request.method == "PUT":
        if item.source_opportunity_id:
            raise ApiError(
                "CRM 来源商机请在 CRM 中修改",
                409,
                "CRM_SOURCE_READ_ONLY",
            )
        if action == "stage":
            payload = {"stage": payload.get("stage")}
        owner_change_requested = "owner_user_id" in payload
        _apply_opportunity(
            item,
            payload,
            user,
            allow_owner_change=(not owner_change_requested or _can_change_opportunity_owner(item, user)),
        )
        _ensure_opportunity_creator_visibility(item)
        if not item.linked_crm_opportunity_id:
            item.linked_crm_opportunity_id = f"mall-{uuid.uuid4().hex}"
        item.save()
        audit(request, object_type="opportunity", object_id=item.id, action="stage_change" if action == "stage" else "update", before=before, after=opportunity_out(item, True), summary=f"更新商机 {item.name}")
        crm_sync_warning = _sync_local_opportunity_to_crm(item) if set(payload) & CRM_WRITEBACK_FIELDS else ""
        return ok({"crm_sync_warning": crm_sync_warning}, "商机已更新" if not crm_sync_warning else "商机已更新，CRM 同步暂未完成")
    if request.method == "DELETE":
        # A project delete is intentionally narrower than the general
        # opportunity permission: only the user who created a local mall
        # project may remove it. CRM snapshots, legacy rows without a creator,
        # and projects created by another user are always protected.
        is_creator_owned_local = (
            not item.source_opportunity_id
            and item.created_by_id == user.id
        )
        if not is_creator_owned_local:
            raise ApiError("只能删除自己在商城创建的项目", 403, "OPPORTUNITY_DELETE_FORBIDDEN")
        item.is_deleted = True
        item.save(update_fields=["is_deleted", "updated_at"])
        audit(request, object_type="opportunity", object_id=item.id, action="delete", before=before, summary=f"删除商机 {item.name}")
        return ok(None, "商机已删除")
    raise ApiError("请求方法不受支持", 405)


def _record_out(item):
    payload = item.payload or {}
    workflow_node = str(payload.get("node_key") or payload.get("workflow_node") or "").strip()
    if workflow_node not in PRESALES_NODE_KEYS:
        workflow_node = PRESALES_WORKFLOW_NODES[0]["key"]
    return {
        **payload,
        "id": item.id,
        "kind": item.kind,
        "status": item.status,
        "workflow_node": workflow_node,
        "reference_id": int_or_none(payload.get("task_id") or payload.get("reference_id")),
        "created_by": item.created_by_id,
        "created_by_name": item.created_by.name if item.created_by else None,
        "created_at": item.created_at.isoformat(),
        "updated_at": item.updated_at.isoformat(),
    }


def _save_presales_file(opportunity, uploaded, folder="attachments"):
    content_type = str(uploaded.content_type or "").lower()
    suffix = PRESALES_ATTACHMENT_TYPES.get(content_type)
    if not suffix:
        raise ApiError("不支持的附件类型", 422, "UNSUPPORTED_FILE_TYPE")
    if uploaded.size > PRESALES_ATTACHMENT_LIMIT:
        raise ApiError("附件大小不能超过 30MB", 422, "FILE_TOO_LARGE")
    relative = Path("opportunities") / str(opportunity.id) / folder / f"{uuid.uuid4().hex}{suffix}"
    destination = Path(settings.MEDIA_ROOT) / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as output:
        for chunk in uploaded.chunks():
            output.write(chunk)
    return {
        "filename": Path(uploaded.name).name[:200],
        "size": uploaded.size,
        "content_type": content_type,
        "url": f"{settings.MEDIA_URL}{relative.as_posix()}",
    }


def _presales_progress_out(opportunity):
    nodes = [{
        **definition,
        "status": "pending",
        "counts": {"pending": 0, "doing": 0, "done": 0},
        "tasks": [],
        "messages": [],
        "reminders": [],
        "attachments": [],
    } for definition in PRESALES_WORKFLOW_NODES]
    nodes_by_key = {node["key"]: node for node in nodes}
    grouped = {"tasks": [], "messages": [], "reminders": [], "attachments": []}
    collection_by_kind = {
        "task": "tasks",
        "message": "messages",
        "reminder": "reminders",
        "attachment": "attachments",
    }

    records = opportunity.presales_records.select_related("created_by").order_by("created_at")
    for item in records:
        collection = collection_by_kind.get(item.kind)
        if not collection:
            continue
        record = _record_out(item)
        grouped[collection].append(record)
        nodes_by_key[record["workflow_node"]][collection].append(record)

    for node in nodes:
        for task in node["tasks"]:
            status = task.get("status")
            bucket = status if status in {"pending", "doing", "done"} else "doing"
            node["counts"][bucket] += 1
        task_count = len(node["tasks"])
        if task_count and node["counts"]["done"] == task_count:
            node["status"] = "done"
        elif node["counts"]["doing"] or node["counts"]["done"]:
            node["status"] = "doing"

    done_count = sum(node["status"] == "done" for node in nodes)
    total_count = len(nodes)
    return {
        "opportunity_id": opportunity.id,
        "presales_completed": bool(opportunity.presales_completed),
        "completed": bool(opportunity.presales_completed),
        "done_count": done_count,
        "total_count": total_count,
        "progress_percent": round(done_count / total_count * 100) if total_count else 0,
        "nodes": nodes,
        **grouped,
    }


def _presales(request, opportunity, action, record_id, sub_action):
    user = current_user(request)
    if request.method == "GET" and action == "presales-progress":
        return ok(_presales_progress_out(opportunity))
    if request.method == "GET" and action == "presales-assignees":
        users = AppUser.objects.filter(status="active").order_by("name")
        return ok([{"id": item.id, "user_id": item.auth_user_id, "name": item.name} for item in users])

    payload = dict(request.POST.items()) if request.content_type and "multipart/form-data" in request.content_type else body(request)
    kind_map = {
        "presales-tasks": "task", "presales-messages": "message", "presales-reminders": "reminder",
        "presales-reminders-form": "reminder", "presales-attachments": "attachment",
    }
    if request.method == "POST" and action in kind_map and not record_id:
        if action == "presales-attachments":
            uploaded = request.FILES.get("file")
            if not uploaded:
                raise ApiError("请选择附件", 422)
            payload.update(_save_presales_file(opportunity, uploaded))
        if action == "presales-reminders-form":
            history = [{
                "action": "remind",
                "operator": user.name,
                "time": timezone.now().isoformat(),
            }]
            uploaded = request.FILES.get("reminder_file")
            if uploaded:
                history[0]["reminder_material"] = _save_presales_file(opportunity, uploaded, "reminders")
            payload["history"] = history
        if kind_map[action] == "task":
            payload["history"] = [{
                "action": "create",
                "operator": user.name,
                "time": timezone.now().isoformat(),
                "status": "pending",
            }]
        item = PresalesRecord.objects.create(opportunity=opportunity, kind=kind_map[action], payload=payload, created_by=user)
        if item.kind == "task":
            sync_presales_record_to_task(item)
        return ok(_record_out(item), "售前记录已保存", 201)
    if request.method == "POST" and record_id:
        item = opportunity.presales_records.get(pk=record_id)
        expected_kind = kind_map.get(action)
        if expected_kind and item.kind != expected_kind:
            raise ApiError("售前记录不存在", 404, "NOT_FOUND")
        if action == "presales-reminders" and sub_action == "complete":
            item.status = "done"
        elif action == "presales-tasks":
            item.status = {"start": "doing", "complete": "done", "reject": "doing", "redo": "doing"}.get(sub_action, sub_action or item.status)
        item_payload = {**(item.payload or {}), **payload}
        if item.kind == "reminder" and sub_action == "complete":
            completion = {
                "action": "complete_reminder",
                "operator": user.name,
                "time": timezone.now().isoformat(),
                "completion_text": clean_text(payload.get("completion_text"), 800),
            }
            uploaded = request.FILES.get("completion_file")
            if uploaded:
                completion["completion_material"] = _save_presales_file(opportunity, uploaded, "reminders")
            history = list(item_payload.get("history") or [])
            history.append(completion)
            item_payload["history"] = history
        if item.kind == "task":
            if sub_action == "reject":
                item_payload["reject_count"] = int(item_payload.get("reject_count") or 0) + 1
            elif sub_action == "redo":
                item_payload["redo_count"] = int(item_payload.get("redo_count") or 0) + 1
            history = list(item_payload.get("history") or [])
            history.append({
                "action": sub_action or "update",
                "operator": user.name,
                "time": timezone.now().isoformat(),
                "status": item.status,
                **payload,
            })
            item_payload["history"] = history
        item.payload = item_payload
        item.save()
        if item.kind == "task":
            sync_presales_record_to_task(item)
            progress = _presales_progress_out(opportunity)
            completed = progress["done_count"] == progress["total_count"]
            opportunity.presales_completed = completed
            opportunity.save(update_fields=["presales_completed", "updated_at"])
        return ok(_record_out(item), "售前进度已更新")
    raise ApiError("请求方法不受支持", 405)


def _classroom_count(solution, classroom_type):
    configs = solution.classroom_configs or {}
    config = configs.get(classroom_type or "未分组", {})
    raw_count = config.get("count", 1) if isinstance(config, dict) else config
    try:
        return max(int(raw_count or 1), 1)
    except (TypeError, ValueError):
        return 1


def _normalize_classroom_numbers(value, count):
    room_count = max(int_or_none(count) or 1, 1)
    if isinstance(value, (list, tuple)):
        values = list(value)
    elif value in (None, ""):
        values = []
    else:
        values = re.split(r"[、,，;；\r\n]+", str(value))
    normalized = [clean_text(item, 100) for item in values]
    return (normalized + [""] * room_count)[:room_count]


def _classroom_numbers(solution, classroom_type):
    configs = solution.classroom_configs or {}
    config = configs.get(classroom_type or "未分组", {})
    values = config.get("numbers", []) if isinstance(config, dict) else []
    return _normalize_classroom_numbers(values, _classroom_count(solution, classroom_type))


def _solution_item_effective_brand(item):
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    is_custom_option_product = bool(snapshot.get("custom_option_product"))
    match_resolution = snapshot.get("manual_match_resolution")
    retained_fields = {
        str(field)
        for field in (
            match_resolution.get("retained_fields", [])
            if isinstance(match_resolution, dict)
            else []
        )
    }
    if item.product and not is_custom_option_product and "brand" not in retained_fields:
        return item.product.brand or snapshot.get("brand", "")
    return snapshot.get("brand", "")


def _solution_item_export_product_name(item):
    name = _solution_item_export_base_name(item)
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    if snapshot.get("price_status") == "pending" or snapshot.get("custom_option_product"):
        return f"{name}（参考价格，待核价）"
    return name


def _solution_item_export_base_name(item):
    """Return the product-archive full name used by Excel quote exports."""
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    product = getattr(item, "product", None)
    match_resolution = snapshot.get("manual_match_resolution")
    retained_fields = {
        str(field)
        for field in (
            match_resolution.get("retained_fields", [])
            if isinstance(match_resolution, dict)
            else []
        )
    }
    if snapshot.get("custom_option_product") or "name" in retained_fields:
        return snapshot.get("name") or snapshot.get("full_name") or ""
    if product:
        return (
            product.full_name
            or product.name
            or snapshot.get("full_name")
            or snapshot.get("name")
            or ""
        )
    return (
        snapshot.get("full_name")
        or snapshot.get("name")
        or getattr(item, "product_name", "")
        or ""
    )


def _solution_item_export_kingdee_code(item):
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    product = getattr(item, "product", None)
    if product and not snapshot.get("custom_option_product"):
        return str(product.kingdee_code or snapshot.get("kingdee_code") or "").strip()
    return str(snapshot.get("kingdee_code") or "").strip()


def _solution_own_product_a1_total(solution):
    total = Decimal("0")
    is_product_business = _is_product_order_type(_solution_order_type(solution))
    for item in solution.items.select_related("product").all():
        if _product_ownership_from_brand(_solution_item_effective_brand(item)) != "自有":
            continue
        a1_unit = item.a1_unit_price
        if a1_unit is None:
            a1_unit = item.cost_price or Decimal("0")
        classroom_count = 1 if is_product_business else _classroom_count(solution, item.classroom_type)
        total += a1_unit * (item.quantity or Decimal("0")) * classroom_count
    return total.quantize(Decimal("0.01"))


def _refresh_opportunity_solution_totals(
    opportunity,
    *,
    amount_overrides=None,
    own_product_a1_overrides=None,
):
    amount_overrides = amount_overrides or {}
    own_product_a1_overrides = own_product_a1_overrides or {}
    current_solutions = list(Solution.objects.filter(
        opportunity=opportunity,
        is_deleted=False,
        review_status="approved",
        is_current=True,
    ).prefetch_related("items__product"))
    if current_solutions:
        opportunity.solution_amount = sum((
            amount_overrides.get(row.id, _solution_actual_factory_total(row))
            for row in current_solutions
        ), Decimal("0")).quantize(Decimal("0.01"))
        opportunity.own_product_a1_total = sum((
            own_product_a1_overrides.get(row.id, _solution_own_product_a1_total(row))
            for row in current_solutions
        ), Decimal("0")).quantize(Decimal("0.01"))
    else:
        opportunity.solution_amount = None
        opportunity.own_product_a1_total = None
    opportunity.save(update_fields=["solution_amount", "own_product_a1_total", "updated_at"])


def _store_current_solution_amount(solution, amount, own_product_a1_total=None):
    if solution.is_deleted or solution.review_status != "approved" or not solution.is_current:
        return
    own_total = (
        _solution_own_product_a1_total(solution)
        if own_product_a1_total is None
        else own_product_a1_total.quantize(Decimal("0.01"))
    )
    _refresh_opportunity_solution_totals(
        solution.opportunity,
        amount_overrides={solution.id: amount.quantize(Decimal("0.01"))},
        own_product_a1_overrides={solution.id: own_total},
    )


def _is_excel_import_item(item):
    snapshot = item.get("snapshot_json") if isinstance(item, dict) else getattr(item, "snapshot_json", None)
    return isinstance(snapshot, dict) and (
        snapshot.get("import_source") == "excel"
        or isinstance(snapshot.get("manual_match_resolution"), dict)
    )


def _solution_pricing_override(item, key):
    snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
    overrides = snapshot.get("pricing_overrides")
    if not isinstance(overrides, dict):
        return None
    return decimal_or_none(overrides.get(key))


def _project_proposed_bid_unit(item, actual_factory_price):
    explicit_price = _solution_pricing_override(item, "proposed_bid_unit_price")
    if explicit_price is not None:
        return explicit_price
    if item.bid_unit_price is not None and item.bid_unit_price > 0:
        return item.bid_unit_price
    margin = item.dealer_margin_rate or Decimal("0")
    if actual_factory_price <= 0 or margin >= 100:
        return actual_factory_price
    return actual_factory_price / (Decimal("1") - margin / Decimal("100"))


def _solution_actual_factory_total(solution):
    total = Decimal("0")
    is_product_business = _is_product_order_type(_solution_order_type(solution))
    for item in solution.items.all():
        actual_factory_price = item.actual_factory_unit_price
        if actual_factory_price is None:
            actual_factory_price = Decimal("0") if _is_excel_import_item(item) else item.dealer_unit_price
        if actual_factory_price is None:
            actual_factory_price = item.unit_price or Decimal("0")
        classroom_count = 1 if is_product_business else _classroom_count(solution, item.classroom_type)
        total += actual_factory_price * item.quantity * classroom_count
    return (total + _auxiliary_solution_total(solution.auxiliary_fees, solution)).quantize(Decimal("0.01"))


def _recalculate(solution, *, preserve_item_inputs=False):
    a1_total = Decimal("0")
    own_product_a1_total = Decimal("0")
    dealer_total = Decimal("0")
    actual_factory_total = Decimal("0")
    bid_total = Decimal("0")
    is_product_business = _is_product_order_type(_solution_order_type(solution))
    for item in solution.items.select_related("product").all():
        a1_unit = item.a1_unit_price
        if a1_unit is None:
            a1_unit = item.cost_price or Decimal("0")
        dealer_unit = item.dealer_unit_price
        if dealer_unit is None:
            dealer_unit = (item.unit_price or Decimal("0")) * (item.discount or Decimal("1"))
        imported = _is_excel_import_item(item)
        actual_factory_price = item.actual_factory_unit_price
        if actual_factory_price is None:
            actual_factory_price = Decimal("0") if imported else dealer_unit
        bid_unit = (
            item.bid_unit_price if item.bid_unit_price is not None else dealer_unit
        ) if is_product_business else _project_proposed_bid_unit(item, actual_factory_price)
        # Imported workbooks intentionally leave omitted input fields empty.
        # Keep those nulls on the saved version while still using zero for the
        # aggregate calculation below.  Regular solution rows retain the
        # historical fallbacks.
        subtotal = bid_unit * item.quantity
        if preserve_item_inputs:
            # A single-row completion must not fill other rows' missing inputs
            # or advance their revision timestamps through legacy defaults.
            if abs(subtotal) > Decimal("9999999999.99"):
                raise ApiError("补录后的产品金额超出范围", 422, "INVALID_ROW_VALUE")
            if item.subtotal != subtotal:
                SolutionItem.objects.filter(pk=item.pk).update(subtotal=subtotal)
        else:
            if item.a1_unit_price is not None or (not imported and item.cost_price is not None):
                item.a1_unit_price = a1_unit
            if not (imported and item.dealer_unit_price is None):
                item.dealer_unit_price = dealer_unit
            if not (imported and item.bid_unit_price is None):
                item.bid_unit_price = bid_unit
            item.subtotal = subtotal
            item.save(update_fields=[
                "a1_unit_price", "dealer_unit_price", "bid_unit_price", "subtotal", "updated_at",
            ])
        classroom_count = 1 if is_product_business else _classroom_count(solution, item.classroom_type)
        multiplier = item.quantity * classroom_count
        a1_total += a1_unit * multiplier
        if _product_ownership_from_brand(_solution_item_effective_brand(item)) == "自有":
            own_product_a1_total += a1_unit * multiplier
        dealer_total += dealer_unit * multiplier
        actual_factory_total += actual_factory_price * multiplier
        # 中标价直接按明细最终金额维护，不再叠加额外尾差字段。
        bid_total += bid_unit * multiplier

    def margin_rate(base, sell):
        if not sell:
            return Decimal("0")
        return ((sell - base) / sell * Decimal("100")).quantize(Decimal("0.0001"))

    solution.a1_total = a1_total.quantize(Decimal("0.01"))
    solution.dealer_total = dealer_total.quantize(Decimal("0.01"))
    solution.bid_adjusted_total = bid_total.quantize(Decimal("0.01"))
    raw_auxiliary_fees = solution.auxiliary_fees
    solution.auxiliary_fees = _apply_automatic_auxiliary_amounts(
        solution,
        _normalize_auxiliary_fees(raw_auxiliary_fees),
    )
    own_auxiliary_total = _auxiliary_solution_total(solution.auxiliary_fees, solution)
    solution.total_cost = solution.a1_total + own_auxiliary_total
    # Product sales uses the salesperson quote as the displayed commercial
    # amount. Project sales keeps the tender/dealer total semantics.
    base_total = (
        actual_factory_total
        if is_product_business
        else solution.bid_adjusted_total if solution.bid_price is not None else solution.dealer_total
    )
    solution.total_amount = base_total + own_auxiliary_total
    if is_product_business or solution.auxiliary_fees.get("mode") == "manual":
        # Product sales calls the editable quote "业务员报价". Auxiliary costs
        # belong in the cost subtotal while the displayed quote remains the
        # actual factory/quote amount.
        solution.sales_margin_rate = margin_rate(solution.total_cost, actual_factory_total)
    else:
        solution.sales_margin_rate = margin_rate(solution.a1_total, solution.dealer_total)
    solution.dealer_margin_rate = margin_rate(solution.dealer_total, solution.bid_price or solution.bid_adjusted_total)
    solution.budget_discount_rate = margin_rate(solution.bid_price or solution.bid_adjusted_total, solution.budget_price)
    total_fields = [
        "a1_total", "dealer_total", "bid_adjusted_total", "total_amount", "total_cost",
        "sales_margin_rate", "dealer_margin_rate", "budget_discount_rate", "auxiliary_fees",
    ]
    if preserve_item_inputs:
        for field in total_fields:
            value = getattr(solution, field)
            if isinstance(value, Decimal) and abs(value) > (Decimal("9999999999.9999") if field.endswith("rate") else Decimal("999999999999.99")):
                raise ApiError("补录后的方案金额或毛利率超出范围", 422, "INVALID_ROW_VALUE")
        # Preserve the version's statistics date; the row and audit record carry
        # the correction time.
        Solution.objects.filter(pk=solution.pk).update(**{field: getattr(solution, field) for field in total_fields})
    else:
        solution.save(update_fields=[*total_fields, "updated_at"])
    # The opportunity projection is the total shown outside the solution
    # editor, so it must use the same scheme-borne auxiliary charges as the
    # saved solution total. Customer-borne charges remain excluded.
    _store_current_solution_amount(
        solution,
        actual_factory_total + _auxiliary_solution_total(solution.auxiliary_fees, solution),
        own_product_a1_total,
    )


def _local_visible_opportunity_ids(user, *, local_only=False):
    query = Opportunity.objects.filter(is_deleted=False)
    if local_only:
        query = query.filter(
            Q(source_opportunity_id__isnull=True) | Q(source_opportunity_id=""),
            created_by__isnull=False,
        )
    if can_manage(user):
        return list(query.values_list("id", flat=True))
    auth_user_id = str(user.auth_user_id or "")
    return [
        opportunity_id
        for opportunity_id, owner_id, created_by_id, participants in query.values_list(
            "id", "owner_id", "created_by_id", "participants",
        )
        if owner_id == user.id or created_by_id == user.id or auth_user_id in (participants or [])
    ]


def _crm_visible_opportunity_ids(request, user):
    if crm_sync_access_denied(request):
        return _local_visible_opportunity_ids(user)
    try:
        sync_result = sync_crm_opportunities(request, user, background=True)
    except CrmPermissionDenied:
        return _local_visible_opportunity_ids(user)
    except CrmSourceError as exc:
        raise ApiError(str(exc), 502, "CRM_SOURCE_UNAVAILABLE") from exc
    crm_ids = sync_result[0] if isinstance(sync_result, tuple) else sync_result
    if crm_ids is None:
        # The first refresh is still running. Local ownership is an immediate,
        # conservative fallback until the user's CRM visibility snapshot exists.
        return _local_visible_opportunity_ids(user)
    local_ids = _local_visible_opportunity_ids(user, local_only=True)
    return list(set(crm_ids) | set(local_ids))


def _require_solution_opportunity(request, user, opportunity_id):
    query = Opportunity.objects.filter(is_deleted=False)
    if not can_manage(user):
        try:
            visible_ids = _crm_visible_opportunity_ids(request, user)
        except ApiError as exc:
            if exc.code != "CRM_SOURCE_UNAVAILABLE":
                raise
            visible_ids = _local_visible_opportunity_ids(user)
        query = query.filter(id__in=visible_ids)
    opportunity = query.filter(pk=opportunity_id).first()
    if not opportunity:
        raise ApiError("商机不存在或无权访问", 404, "NOT_FOUND")
    return opportunity


def _crm_visible_solutions(request, user):
    if user.can_use_system_admin or "solution.review" in permission_codes(user):
        return Solution.objects.filter(is_deleted=False).select_related(
            "opportunity", "opportunity__owner", "created_by", "submitted_by", "reviewed_by", "base_version",
        )
    return Solution.objects.filter(
        is_deleted=False,
        opportunity_id__in=_crm_visible_opportunity_ids(request, user),
    ).filter(
        Q(review_status="approved") | Q(created_by=user),
    ).select_related("opportunity", "opportunity__owner", "created_by", "submitted_by", "reviewed_by", "base_version")


def _is_private_solution_workspace(solution, user):
    """Return whether a solution is an unsaved, owner-only V0 workspace."""
    return bool(
        solution
        and solution.version_no == 0
        and solution.created_by_id != user.id
    )


def _solution_owner_ids(solution):
    """Return users allowed to delete a solution they created in the mall."""
    owner_ids = {
        value for value in (
            getattr(solution, "created_by_id", None),
            getattr(getattr(solution, "opportunity", None), "created_by_id", None),
        ) if value
    }
    if getattr(solution, "repository_id", None):
        base_owner_id = Solution.objects.filter(
            repository_id=solution.repository_id,
            version_no=0,
            is_deleted=False,
        ).values_list("created_by_id", flat=True).first()
        if base_owner_id:
            owner_ids.add(base_owner_id)
    return owner_ids


def _project_detail_url(opportunity, solution=None):
    base = str(getattr(settings, "MALL_PUBLIC_BASE_URL", "") or "").rstrip("/")
    path = f"/#/opportunity/{opportunity.id}/solution"
    if solution is not None:
        path += f"/{solution.id}"
    return f"{base}{path}"


def _crm_solution_opportunity(source_id):
    opportunity = Opportunity.objects.filter(
        source_opportunity_id=source_id,
        is_deleted=False,
    ).select_related("owner", "department").first()
    if opportunity is not None or not is_legacy_excel_crm_source(source_id):
        return opportunity

    legacy = Opportunity.objects.filter(
        source_opportunity_id=source_id,
        is_deleted=True,
    ).select_related("owner").first()
    if legacy is None:
        return None

    candidates = list(Opportunity.objects.filter(
        name=legacy.name,
        customer_name=legacy.customer_name,
        source_opportunity_id__isnull=False,
        is_deleted=False,
    ).select_related("owner", "department"))
    return canonical_crm_opportunity_for_legacy_alias(legacy, candidates)


@api_view
def crm_solution_products(request, source_opportunity_id):
    """Expose the approved solution products for CRM by its source opportunity id."""
    method(request, "GET")
    user = current_user(request)
    if not user.can_use_system_admin and "opportunity.menu" not in permission_codes(user):
        raise ApiError("无权限读取项目方案", 403, "FORBIDDEN")

    source_id = str(source_opportunity_id or "").strip()
    if not source_id:
        raise ApiError("CRM 商机标识不能为空", 422, "VALIDATION_ERROR")
    opportunity = _crm_solution_opportunity(source_id)
    if not opportunity:
        raise ApiError("对应的商城项目不存在", 404, "NOT_FOUND")

    linked_opportunity_query = Q(opportunity=opportunity) | Q(
        opportunity__linked_crm_opportunity_id=source_id,
        opportunity__is_deleted=False,
    )
    solution = Solution.objects.filter(
        linked_opportunity_query,
        is_deleted=False,
        review_status="approved",
    ).select_related("opportunity").prefetch_related("items__product").order_by(
        "-is_current",
        F("total_amount").desc(nulls_last=True),
        "-version_no",
        "-id",
    ).first()
    products = []
    if solution:
        for item in solution.items.all().order_by("classroom_type", "sort_order", "id"):
            row = solution_item_out(item)
            row["product"] = product_out(item.product, show_sensitive=False) if item.product else None
            products.append(row)

    project_opportunity = solution.opportunity if solution else opportunity
    project_url = _project_detail_url(project_opportunity, solution)
    opportunity_payload = opportunity_out(opportunity, False)
    opportunity_payload["project_detail_url"] = project_url
    own_product_a1_total = Opportunity.objects.filter(
        Q(id=opportunity.id) | Q(linked_crm_opportunity_id=source_id),
        is_deleted=False,
    ).aggregate(total=Sum("own_product_a1_total"))["total"]
    own_product_a1_total = float(own_product_a1_total) if own_product_a1_total is not None else None
    opportunity_payload["own_product_a1_total"] = own_product_a1_total
    solution_payload = solution_out(solution, False) if solution else None
    if solution_payload is not None:
        solution_payload["source_opportunity_id"] = source_id
        solution_payload["own_product_a1_total"] = own_product_a1_total
    return ok({
        "opportunity": opportunity_payload,
        "solution": solution_payload,
        "products": products,
        "own_product_a1_total": own_product_a1_total,
        "project_detail_url": project_url,
        "project_url": project_url,
    })


def _solution_diff(left, right):
    changes = []

    def add(section, field, label, before, after):
        if before == after:
            return
        change_type = "modified"
        if before in (None, "", [], {}):
            change_type = "added"
        elif after in (None, "", [], {}):
            change_type = "removed"
        changes.append({
            "section": section, "field": field, "label": label,
            "before": before, "after": after, "change_type": change_type,
        })

    fields = (
        ("name", "方案名称"), ("remark", "方案备注"), ("discount", "总折扣"),
        ("a1_total", "A1合计"), ("dealer_total", "经销商价合计"),
        ("bid_price", "中标总价"), ("budget_price", "预算总价"),
        ("bid_adjusted_total", "调整后中标合计"), ("sales_margin_rate", "业务员毛利率"),
        ("auxiliary_fees", "辅助费用"),
        ("dealer_margin_rate", "经销商毛利率"), ("budget_discount_rate", "预算折扣率"),
        ("classroom_configs", "教室配置"), ("quote_targets", "报价目标"),
    )
    for field, label in fields:
        before = getattr(left, field, None) if left else None
        after = getattr(right, field, None)
        if isinstance(before, Decimal):
            before = str(before)
        if isinstance(after, Decimal):
            after = str(after)
        add("方案", field, label, before, after)

    opportunity_fields = (
        ("name", "商机名称"), ("customer_name", "终端客户"), ("stage", "商机阶段"),
        ("crm_status", "商机状态"),
        ("owner_name", "商机负责人"), ("participant_names", "参与人员"),
        ("expected_amount", "商机金额"), ("our_amount", "我方金额"),
        ("expected_close_date", "预计成交日"), ("project_start_date", "预计完工开始"),
        ("project_end_date", "预计完工结束"), ("requirement_description", "采购需求"),
        ("project_overview", "商机概况"), ("our_products", "可参与产品"),
        ("competitor_info", "竞品情况"),
        ("bid_time", "投标时间"), ("bid_remark", "投标备注"),
        ("bid_strategy", "投标策略"), ("contract_info", "合同信息"),
    )
    left_opportunity = left.opportunity_snapshot or {} if left else {}
    right_opportunity = right.opportunity_snapshot or {}
    for field, label in opportunity_fields:
        add("商机资料", f"opportunity.{field}", label, left_opportunity.get(field), right_opportunity.get(field))

    left_items = {str(item.lineage_key): solution_item_out(item) for item in left.items.all()} if left else {}
    right_items = {str(item.lineage_key): solution_item_out(item) for item in right.items.all()}
    item_fields = (
        ("product_name", "商品"), ("classroom_type", "教室"), ("quantity", "数量"),
        ("a0_unit_price", "A0单价"), ("bom_unit_price", "BOM价"),
        ("a1_unit_price", "A1单价"), ("dealer_unit_price", "经销商单价"),
        ("actual_factory_unit_price", "实际出厂价"), ("dealer_margin_rate", "经销商毛利率"),
        ("budget_audit_margin_rate", "预算审计余量"),
        ("bid_unit_price", "调整后中标单价"), ("bid_adjustment", "尾差调整"), ("remark", "备注"),
    )
    for key in sorted(set(left_items) | set(right_items)):
        before_item, after_item = left_items.get(key), right_items.get(key)
        label = (after_item or before_item or {}).get("product_name") or "商品"
        if before_item is None:
            add("商品", key, label, None, after_item)
        elif after_item is None:
            add("商品", key, label, before_item, None)
        else:
            for field, field_label in item_fields:
                add("商品", f"{key}.{field}", f"{label} · {field_label}", before_item.get(field), after_item.get(field))
    return changes


def _opportunity_snapshot(opportunity):
    return deepcopy(opportunity_out(opportunity, True))


def _unresolved_solution_match_counts(raw_items):
    product_count = 0
    parameter_count = 0
    for row in raw_items:
        if not isinstance(row, dict):
            continue
        snapshot = json_value(row.get("snapshot_json"), {})
        if not isinstance(snapshot, dict):
            continue
        if snapshot.get("import_unmatched"):
            product_count += 1
        if snapshot.get("import_parameter_unmatched"):
            parameter_count += 1
    return product_count, parameter_count


def _create_solution_version(request, base, payload, user):
    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        raise ApiError("方案版本必须包含商品快照", 422, "VALIDATION_ERROR")
    if len(raw_items) > 5000:
        raise ApiError("单个方案版本最多包含 5000 条商品", 422, "VALIDATION_ERROR")
    product_unmatched, parameter_unmatched = _unresolved_solution_match_counts(raw_items)
    if product_unmatched or parameter_unmatched:
        details = []
        if product_unmatched:
            details.append(f"{product_unmatched} 项等待商品匹配")
        if parameter_unmatched:
            details.append(f"{parameter_unmatched} 项等待参数匹配")
        raise ApiError(
            f"请先完成全部匹配后再保存为新版本：{'，'.join(details)}",
            422,
            "SOLUTION_MATCH_INCOMPLETE",
        )
    change_description = clean_text(payload.get("change_description"), 1000)
    if not change_description:
        raise ApiError("请填写版本说明", 422, "VALIDATION_ERROR")
    classroom_configs = json_value(payload.get("classroom_configs"), {})
    if not isinstance(classroom_configs, dict):
        raise ApiError("教室配置格式无效", 422, "VALIDATION_ERROR")
    from .solution_word_attachments import validate_config_attachments
    validate_config_attachments(request, base, classroom_configs)
    quote_units = json_value(payload.get("quote_units"), [])
    if not isinstance(quote_units, list):
        raise ApiError("报价单位格式无效", 422, "VALIDATION_ERROR")
    allowed_quote_units = {"迈杰", "优学", "宝诺"}
    quote_units = list(dict.fromkeys(
        str(value).strip() for value in quote_units if str(value).strip() in allowed_quote_units
    ))[:1]
    is_product_business = _is_product_order_type(base.opportunity.order_type)
    apply_direct_import_payload_defaults(payload, is_product_business=is_product_business)
    quote_targets = _normalize_quote_targets(payload.get("quote_targets"))
    if is_product_business:
        quote_targets.pop("dealer", None)
        quote_targets.pop("budget", None)
    with transaction.atomic():
        from .solution_public_fees import lock_repository, public_fee_state
        lock_repository(base)
        from .project_product_prices import assert_product_rows_current
        assert_product_rows_current(base, raw_items)
        locked = Solution.objects.filter(repository_id=base.repository_id)
        fee_state = public_fee_state(base)
        auxiliary_fees = (fee_state["auxiliary_fees"] if fee_state["revision"]
                          else _normalize_auxiliary_fees(payload.get("auxiliary_fees")))
        from .solution_admin_prices import normalize_payload_prices, price_snapshot
        previous_rows = [price_snapshot(item) for item in base.items.select_related("product")]
        previous_draft = SolutionWorkingDraft.objects.filter(solution=base, user=user).first()
        if previous_draft:
            previous_rows.extend((previous_draft.payload or {}).get("items") or [])
        validate_lectern_lengths(raw_items, previous_rows)
        normalize_payload_prices(payload, user, previous_rows)
        next_version = (Solution.objects.filter(repository_id=base.repository_id).aggregate(value=Max("version_no"))["value"] or 0) + 1
        from .solution_anomalies import invalidate_reviews
        invalidate_reviews(locked.values_list("id", flat=True))
        Solution.objects.filter(
            repository_id=base.repository_id,
            is_current=True,
        ).update(is_current=False)
        discount = decimal_or_none(payload.get("discount"))
        version = Solution.objects.create(
            opportunity=base.opportunity,
            repository_id=base.repository_id,
            version_no=next_version,
            base_version=base,
            name=clean_text(payload.get("name") or base.name, 200),
            discount=base.discount if discount is None else discount,
            bid_price=None if is_product_business else decimal_or_none(payload.get("bid_price")),
            budget_price=None if is_product_business else decimal_or_none(payload.get("budget_price")),
            classroom_configs=classroom_configs,
            quote_units=quote_units,
            quote_targets=quote_targets,
            auxiliary_fees=auxiliary_fees,
            remark=clean_text(payload.get("remark"), 5000),
            change_description=change_description,
            review_status="approved",
            is_current=True,
            reviewed_at=timezone.now(),
            review_comment="保存后自动通过",
            created_by=user,
            opportunity_snapshot=_opportunity_snapshot(base.opportunity),
        )
        product_ids = {int(row["product_id"]) for row in raw_items if isinstance(row, dict) and row.get("product_id")}
        products = {product.id: product for product in Product.objects.filter(id__in=product_ids, is_deleted=False)}
        rows = []
        lineage_keys = set()
        for index, row in enumerate(raw_items):
            if not isinstance(row, dict):
                raise ApiError(f"第 {index + 1} 条商品格式无效", 422, "VALIDATION_ERROR")
            product_id = int_or_none(row.get("product_id"))
            try:
                lineage_key = uuid.UUID(str(row.get("lineage_key"))) if row.get("lineage_key") else uuid.uuid4()
            except (TypeError, ValueError, AttributeError) as exc:
                raise ApiError(f"第 {index + 1} 条商品版本标识无效", 422, "VALIDATION_ERROR") from exc
            if lineage_key in lineage_keys:
                raise ApiError(f"第 {index + 1} 条商品版本标识重复", 422, "VALIDATION_ERROR")
            lineage_keys.add(lineage_key)
            snapshot = json_value(row.get("snapshot_json"), {})
            if not isinstance(snapshot, dict):
                raise ApiError(f"第 {index + 1} 条商品快照无效", 422, "VALIDATION_ERROR")
            imported = _is_excel_import_item({"snapshot_json": snapshot})
            a1_unit_price = decimal_or_none(row.get("a1_unit_price"))
            if a1_unit_price is None and not imported:
                a1_unit_price = decimal_or_none(row.get("cost_price"))
            dealer_unit_price = decimal_or_none(row.get("dealer_unit_price"))
            actual_factory_unit_price = decimal_or_none(row.get("actual_factory_unit_price"))
            if actual_factory_unit_price is None and not imported:
                snapshot_salesperson_price = decimal_or_none(snapshot.get("salesperson_price"))
                actual_factory_unit_price = (
                    snapshot_salesperson_price
                    if snapshot_salesperson_price is not None
                    else a1_unit_price
                    if a1_unit_price is not None
                    else dealer_unit_price
                )
            dealer_margin_rate = decimal_or_none(row.get("dealer_margin_rate"))
            if dealer_margin_rate is None and not imported:
                dealer_margin_rate = Decimal("0")
            budget_audit_margin_rate = decimal_or_none(row.get("budget_audit_margin_rate"))
            if budget_audit_margin_rate is None and not imported:
                budget_audit_margin_rate = Decimal("0")
            rows.append(SolutionItem(
                solution=version, product=products.get(product_id), lineage_key=lineage_key,
                snapshot_json=snapshot, quantity=quantity_or_default(row.get("quantity"), allow_zero=True),
                unit_price=decimal_or_none(row.get("unit_price")), discount=decimal_or_none(row.get("discount")) or Decimal("1"),
                cost_price=decimal_or_none(row.get("cost_price")), remark=clean_text(row.get("remark"), 2000),
                sort_order=int(row.get("sort_order") or index), classroom_type=clean_text(row.get("classroom_type") or "默认教室", 100),
                a1_unit_price=a1_unit_price,
                a0_unit_price=decimal_or_none(row.get("a0_unit_price")),
                bom_unit_price=decimal_or_none(row.get("bom_unit_price")),
                dealer_unit_price=dealer_unit_price,
                actual_factory_unit_price=actual_factory_unit_price,
                # These model columns historically are non-null.  Imported
                # rows keep omission state in ``snapshot_json._excel_import``
                # so the editor can render an empty cell while the database
                # remains compatible with existing versions.
                dealer_margin_rate=dealer_margin_rate if dealer_margin_rate is not None else Decimal("0"),
                budget_audit_margin_rate=budget_audit_margin_rate if budget_audit_margin_rate is not None else Decimal("0"),
                bid_unit_price=decimal_or_none(row.get("bid_unit_price")),
                bid_adjustment=decimal_or_none(row.get("bid_adjustment")) or Decimal("0"),
            ))
        SolutionItem.objects.bulk_create(rows)
        _recalculate(version)
        from .solution_anomalies import inherit_role_notes
        inherit_role_notes(version)
        audit(request, object_type="solution", object_id=version.id, action="create_version",
              before={"base_version_id": base.id, "base_version_no": base.version_no},
              after=solution_out(version, True), summary=f"保存并生效方案 V{version.version_no}")
    return version


@api_view
def solution_working_draft(request, solution_id):
    user = current_user(request)
    solution = _crm_visible_solutions(request, user).filter(pk=solution_id).first()
    # A version-0 solution is a private workspace until its first saved
    # version.  Even system administrators must not read another user's
    # unsaved workspace through a guessed URL.
    if _is_private_solution_workspace(solution, user):
        solution = None
    if not solution:
        raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
    if request.method == "GET":
        draft = SolutionWorkingDraft.objects.select_related("user", "updated_by").filter(
            solution=solution,
            user=user,
        ).first()
        if not draft:
            return ok(None)
        editor = draft.updated_by or draft.user
        return ok({
            "payload": draft.payload or {},
            "revision": draft_revision(draft),
            "updated_at": draft.updated_at.isoformat(),
            "updated_by": editor.name or editor.auth_user_id,
        })
    require_permission(request, "solution.edit")
    if request.method == "PUT":
        payload = body(request)
        if not isinstance(payload, dict):
            raise ApiError("工作草稿格式无效", 422, "VALIDATION_ERROR")
        expected_revision = payload.pop("_draft_revision", None)
        for personal_state_key in (
            "pricingVariable",
            "pricingVariables",
            "pricingDirection",
            "batchColumnEditEnabled",
            "selectedBatchColumn",
            "frozenSolutionColumns",
            "visibleSolutionColumns",
        ):
            payload.pop(personal_state_key, None)
        raw_items = payload.get("items")
        if not isinstance(raw_items, list):
            raise ApiError("工作草稿必须包含商品清单", 422, "VALIDATION_ERROR")
        if len(raw_items) > 5000:
            raise ApiError("工作草稿最多包含 5000 条商品", 422, "VALIDATION_ERROR")
        for index, row in enumerate(raw_items):
            if not isinstance(row, dict):
                raise ApiError(f"第 {index + 1} 条商品格式无效", 422, "VALIDATION_ERROR")
            row["quantity"] = float(quantity_or_default(row.get("quantity"), allow_zero=True))
        apply_direct_import_payload_defaults(
            payload, is_product_business=_is_product_order_type(solution.opportunity.order_type),
        )
        with transaction.atomic():
            Solution.objects.select_for_update().only("id").get(pk=solution.pk)
            from .project_product_prices import assert_product_rows_current
            assert_product_rows_current(solution, raw_items)
            from .models import SolutionAuxiliaryFees
            if SolutionAuxiliaryFees.objects.filter(repository_id=solution.repository_id).exists():
                payload.pop("auxiliaryFees", None)
                payload.pop("auxiliary_fees", None)
            draft = SolutionWorkingDraft.objects.filter(solution=solution, user=user).first()
            check_draft_revision(draft, expected_revision)
            from .solution_word_attachments import attachments_from_configs, audit_attachment_changes, validate_attachment_map
            previous_attachments = (draft.payload or {}).get("roomWordAttachments", {}) if draft else attachments_from_configs(solution.classroom_configs)
            if "roomWordAttachments" not in payload:
                payload["roomWordAttachments"] = deepcopy(previous_attachments)
            payload["roomWordAttachments"] = validate_attachment_map(request, "solution", solution, payload["roomWordAttachments"])
            audit_attachment_changes(request, "solution", solution.pk, previous_attachments, payload["roomWordAttachments"])
            from .solution_admin_prices import normalize_payload_prices, price_snapshot
            previous_rows = [price_snapshot(item) for item in solution.items.select_related("product")]
            if draft:
                previous_rows.extend((draft.payload or {}).get("items") or [])
            validate_lectern_lengths(raw_items, previous_rows)
            normalize_payload_prices(payload, user, previous_rows)
            if draft:
                draft.payload = payload
                draft.updated_by = user
                draft.is_shared = False
                draft.revision += 1
                draft.save(update_fields=["payload", "updated_by", "is_shared", "revision", "updated_at"])
            else:
                draft = SolutionWorkingDraft.objects.create(
                    solution=solution,
                    user=user,
                    updated_by=user,
                    is_shared=False,
                    payload=payload,
                )
        from .solution_a1_prices import price_updates
        return ok({
            "revision": draft_revision(draft),
            "price_updates": price_updates(payload),
            "updated_at": draft.updated_at.isoformat(),
            "updated_by": user.name or user.auth_user_id,
        }, "个人工作草稿已自动保存")
    if request.method == "DELETE":
        with transaction.atomic():
            Solution.objects.select_for_update().only("id").get(pk=solution.pk)
            draft = SolutionWorkingDraft.objects.filter(solution=solution, user=user).first()
            check_draft_revision(draft, body(request).get("_draft_revision"))
            if draft:
                draft.delete()
        return ok(None, "工作草稿已清除")
    raise ApiError("请求方法不受支持", 405)


def _require_mutable_draft(solution):
    if solution.review_status != "draft":
        raise ApiError(
            "该版本已进入审核流程，不能原地修改，请从此版本保存为新版本",
            409,
            "IMMUTABLE_SOLUTION_VERSION",
        )


@api_view
def solutions(request, solution_id=None, action=None, classroom_name=None):
    user = current_user(request)
    can_review = user.can_use_system_admin or "solution.review" in permission_codes(user)
    if action in {"review", "review-list"} and not can_review:
        raise ApiError("无权限审核方案版本", 403, "FORBIDDEN")
    # Creation validates the target project independently below; other actions
    # use the visible-solution scope.
    query = None if request.method == "POST" and not solution_id else _crm_visible_solutions(request, user)
    if request.method == "GET":
        if action == "review-list":
            pending = query.filter(review_status="pending").order_by("submitted_at", "id")
            return ok([solution_out(item) for item in pending])
        if action == "compare":
            left = query.filter(pk=request.GET.get("left_id")).first()
            right = query.filter(pk=request.GET.get("right_id")).first()
            if _is_private_solution_workspace(left, user):
                left = None
            if _is_private_solution_workspace(right, user):
                right = None
            if not left or not right:
                raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
            return ok({"left": solution_out(left, True), "right": solution_out(right, True)})
        if action == "diff" and solution_id:
            right = query.prefetch_related("items").filter(pk=solution_id).first()
            if _is_private_solution_workspace(right, user):
                right = None
            if not right:
                raise ApiError("方案版本不存在或无权访问", 404, "NOT_FOUND")
            left_id = request.GET.get("base_id") or right.base_version_id
            left = query.prefetch_related("items").filter(pk=left_id, repository_id=right.repository_id).first() if left_id else None
            if _is_private_solution_workspace(left, user):
                left = None
            return ok({
                "base": solution_out(left) if left else None,
                "version": solution_out(right),
                "changes": _solution_diff(left, right),
            })
        if action == "versions" and solution_id:
            anchor = query.filter(pk=solution_id).first()
            if _is_private_solution_workspace(anchor, user):
                anchor = None
            if not anchor:
                raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
            versions = Solution.objects.filter(
                repository_id=anchor.repository_id,
                is_deleted=False,
                version_no__gt=0,
            ).filter(
                Q(review_status="approved") | Q(created_by=user),
            ).select_related(
                "opportunity", "opportunity__owner", "created_by", "submitted_by", "reviewed_by", "base_version",
            ).order_by("-version_no")
            return ok([solution_out(item) for item in versions])
        if solution_id:
            item = query.filter(pk=solution_id).first()
            if _is_private_solution_workspace(item, user):
                item = None
            if not item:
                raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
            return ok(solution_out(item, True))
        if request.GET.get("opportunity_id"):
            query = query.filter(opportunity_id=request.GET["opportunity_id"])
        result = []
        for repository_id in query.values_list("repository_id", flat=True).distinct():
            versions = Solution.objects.filter(
                repository_id=repository_id,
                is_deleted=False,
                version_no__gt=0,
            ).filter(
                Q(review_status="approved") | Q(created_by=user),
            )
            effective = versions.filter(review_status="approved", is_current=True).order_by("-version_no").first()
            selected = effective or versions.order_by("-version_no").first()
            # Keep an unsaved V0 workspace visible only to its creator.  This
            # lets the owner resume after leaving the editor while preserving
            # the rule that an unversioned solution is invisible to everyone
            # else until the first explicit save.
            if not selected:
                selected = query.filter(
                    repository_id=repository_id,
                    version_no=0,
                    created_by=user,
                ).order_by("-updated_at", "-id").first()
            if selected:
                row = solution_out(selected)
                row["version_count"] = versions.filter(version_no__gt=0).count()
                latest_version_no = versions.aggregate(value=Max("version_no"))["value"]
                row["latest_version_no"] = selected.version_no if latest_version_no is None else latest_version_no
                row["pending_count"] = versions.filter(review_status="pending").count()
                result.append(row)
        return ok(sorted(result, key=lambda row: row.get("updated_at") or "", reverse=True))
    payload = body(request) if request.content_type == "application/json" else {}
    if request.method == "POST" and not solution_id:
        require_permission(request, "solution.edit")
        opportunity = _require_solution_opportunity(request, user, payload.get("opportunity_id"))
        if opportunity.is_history:
            raise ApiError("历史商机不支持新建方案", 409, "HISTORY_OPPORTUNITY")
        require_permission(request, "solution.edit")
        # Only an approved solution represents a created project solution. Draft,
        # pending, and rejected versions must not block creating a new one.
        existing = Solution.objects.filter(
            opportunity=opportunity, is_deleted=False, review_status="approved",
        ).order_by("-version_no").first()
        if existing:
            raise ApiError("该商机已经有方案，请从现有版本继续编辑", 409, "SOLUTION_EXISTS")
        saved_repositories = Solution.objects.filter(
            is_deleted=False,
            version_no__gt=0,
        ).values("repository_id")
        workspace = Solution.objects.filter(
            opportunity=opportunity,
            created_by=user,
            is_deleted=False,
            version_no=0,
        ).exclude(
            repository_id__in=saved_repositories,
        ).order_by("-updated_at", "-id").first()
        if workspace:
            name = clean_text(payload.get("name"), 200)
            if name and name != workspace.name:
                workspace.name = name
                workspace.save(update_fields=["name", "updated_at"])
            return ok(solution_out(workspace, True), "继续编辑未保存方案", 201)
        item = Solution.objects.create(
            opportunity=opportunity, name=clean_text(payload.get("name") or "新方案", 200),
            created_by=user, version_no=0, review_status="draft",
            opportunity_snapshot=_opportunity_snapshot(opportunity),
        )
        audit(request, object_type="solution", object_id=item.id, action="create", after=solution_out(item, True), summary=f"创建方案 {item.name}")
        return ok(solution_out(item, True), "方案已创建", 201)
    item = query.filter(pk=solution_id).first()
    if _is_private_solution_workspace(item, user):
        item = None
    if not item:
        raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
    if request.method == "POST" and action == "versions":
        require_permission(request, "solution.edit")
        with transaction.atomic():
            from .solution_public_fees import lock_repository
            lock_repository(item)
            Solution.objects.select_for_update().get(pk=item.pk)
            draft = SolutionWorkingDraft.objects.filter(solution=item, user=user).first()
            check_draft_revision(draft, payload.get("_draft_revision"))
            version = _create_solution_version(request, item, payload, user)
            SolutionWorkingDraft.objects.filter(solution=item, user=user).delete()
        return ok(solution_out(version, True), f"方案 V{version.version_no} 已保存并生效", 201)
    if request.method == "POST" and action == "submit":
        require_permission(request, "solution.edit")
        if item.review_status not in {"draft", "rejected"}:
            raise ApiError("只有草稿或被驳回版本可以提交", 409, "INVALID_VERSION_STATUS")
        if item.created_by_id != user.id and not can_review:
            raise ApiError("只能提交自己创建的方案版本", 403, "FORBIDDEN")
        item.review_status = "pending"
        item.submitted_by = user
        item.submitted_at = timezone.now()
        item.reviewed_by = None
        item.reviewed_at = None
        item.review_comment = ""
        item.save(update_fields=["review_status", "submitted_by", "submitted_at", "reviewed_by", "reviewed_at", "review_comment", "updated_at"])
        audit(request, object_type="solution", object_id=item.id, action="submit_version", after=solution_out(item), summary=f"提交方案 V{item.version_no} 审核")
        return ok(solution_out(item), "方案版本已提交审核")
    if request.method == "POST" and action == "review":
        reviewer = require_permission(request, "solution.review")
        decision = clean_text(payload.get("decision"), 20)
        comment = clean_text(payload.get("comment"), 2000)
        if decision not in {"approve", "reject"}:
            raise ApiError("审核结论无效", 422, "VALIDATION_ERROR")
        if decision == "reject" and not comment:
            raise ApiError("驳回时必须填写原因", 422, "VALIDATION_ERROR")
        with transaction.atomic():
            item = Solution.objects.select_for_update().get(pk=item.pk)
            if item.review_status != "pending":
                raise ApiError("该版本已被其他人处理，请刷新后查看", 409, "INVALID_VERSION_STATUS")
            if decision == "approve":
                from .solution_anomalies import invalidate_reviews
                previous = Solution.objects.filter(repository_id=item.repository_id, is_current=True).exclude(pk=item.pk)
                invalidate_reviews(previous.values_list("id", flat=True))
                previous.update(is_current=False)
                item.review_status = "approved"
                item.is_current = True
            else:
                item.review_status = "rejected"
                item.is_current = False
            item.reviewed_by = reviewer
            item.reviewed_at = timezone.now()
            item.review_comment = comment
            item.save(update_fields=["review_status", "is_current", "reviewed_by", "reviewed_at", "review_comment", "updated_at"])
            if decision == "approve":
                _store_current_solution_amount(item, _solution_actual_factory_total(item))
        audit(request, object_type="solution", object_id=item.id, action=f"{decision}_version", after=solution_out(item), summary=f"{'通过' if decision == 'approve' else '驳回'}方案 V{item.version_no}")
        return ok(solution_out(item), "审核已通过" if decision == "approve" else "版本已驳回")
    if request.method == "POST" and action == "copy":
        require_permission(request, "solution.edit")
        clone = _create_solution_version(request, item, {
            "name": clean_text(payload.get("name") or item.name, 200),
            "discount": item.discount,
            "bid_price": item.bid_price,
            "budget_price": item.budget_price,
            "classroom_configs": deepcopy(item.classroom_configs),
            "quote_units": deepcopy(item.quote_units),
            "quote_targets": deepcopy(item.quote_targets),
            "auxiliary_fees": deepcopy(item.auxiliary_fees),
            "remark": item.remark,
            "change_description": clean_text(payload.get("change_description") or f"基于 V{item.version_no} 派生", 1000),
            "items": [{
                "product_id": source.product_id,
                "lineage_key": str(source.lineage_key),
                "snapshot_json": deepcopy(source.snapshot_json),
                "quantity": source.quantity,
                "unit_price": source.unit_price,
                "discount": source.discount,
                "cost_price": source.cost_price,
                "a1_unit_price": source.a1_unit_price,
                "a0_unit_price": source.a0_unit_price,
                "bom_unit_price": source.bom_unit_price,
                "dealer_unit_price": source.dealer_unit_price,
                "actual_factory_unit_price": source.actual_factory_unit_price,
                "dealer_margin_rate": source.dealer_margin_rate,
                "budget_audit_margin_rate": source.budget_audit_margin_rate,
                "bid_unit_price": source.bid_unit_price,
                "bid_adjustment": source.bid_adjustment,
                "remark": source.remark,
                "sort_order": source.sort_order,
                "classroom_type": source.classroom_type,
            } for source in item.items.all()],
        }, user)
        return ok({"id": clone.id, "solution": solution_out(clone, True)}, "方案已复制", 201)
    if request.method == "PUT":
        require_permission(request, "solution.edit")
        _require_mutable_draft(item)
        with transaction.atomic():
            before = solution_out(item, True)
            for field in ("name", "status", "remark", "change_description"):
                if field in payload:
                    setattr(item, field, str(payload[field] or ""))
            for field in ("discount", "bid_price", "budget_price"):
                if field in payload:
                    setattr(
                        item,
                        field,
                        None if field in {"bid_price", "budget_price"}
                        and _is_product_order_type(item.opportunity.order_type)
                        else decimal_or_none(payload[field]),
                    )
            if "classroom_configs" in payload:
                item.classroom_configs = json_value(payload["classroom_configs"], {})
                if not isinstance(item.classroom_configs, dict):
                    raise ApiError("教室配置格式无效", 422, "VALIDATION_ERROR")
                from .solution_word_attachments import validate_config_attachments
                validate_config_attachments(request, item, item.classroom_configs)
            if "quote_targets" in payload:
                item.quote_targets = _normalize_quote_targets(payload["quote_targets"])
                if _is_product_order_type(item.opportunity.order_type):
                    item.quote_targets.pop("dealer", None)
                    item.quote_targets.pop("budget", None)
            if "auxiliary_fees" in payload:
                from .solution_public_fees import public_fee_state
                fee_state = public_fee_state(item)
                item.auxiliary_fees = (fee_state["auxiliary_fees"] if fee_state["revision"]
                                       else _normalize_auxiliary_fees(payload["auxiliary_fees"]))
            item.save()
            _recalculate(item)
        classroom_only = set(payload) == {"classroom_configs"}
        audit_action = "update"
        audit_summary = f"更新方案 {item.name}"
        if classroom_only:
            before_classrooms = set((before.get("classroom_configs") or {}).keys())
            after_classrooms = set((item.classroom_configs or {}).keys())
            added_classrooms = sorted(after_classrooms - before_classrooms)
            removed_classrooms = sorted(before_classrooms - after_classrooms)
            if added_classrooms:
                audit_action = "create_classroom"
                audit_summary = f"新建教室 {'、'.join(added_classrooms)}"
            elif removed_classrooms:
                audit_action = "delete_classroom"
                audit_summary = f"删除教室 {'、'.join(removed_classrooms)}"
            else:
                audit_action = "update_classroom"
                audit_summary = "更新教室数量配置"
        audit(
            request,
            object_type="solution",
            object_id=item.id,
            action=audit_action,
            before=before,
            after=solution_out(item, True),
            summary=audit_summary,
        )
        return ok(None, "方案已更新")
    if request.method == "DELETE" and classroom_name is not None:
        require_permission(request, "solution.edit")
        _require_mutable_draft(item)
        deleted_items = [solution_item_out(row) for row in item.items.filter(classroom_type=classroom_name)]
        item.items.filter(classroom_type=classroom_name).delete()
        configs = dict(item.classroom_configs or {})
        configs.pop(classroom_name, None)
        item.classroom_configs = configs
        item.save(update_fields=["classroom_configs", "updated_at"])
        _recalculate(item)
        audit(
            request,
            object_type="solution",
            object_id=item.id,
            action="delete_classroom",
            before={"classroom": classroom_name, "items": deleted_items},
            after={"classroom_configs": item.classroom_configs},
            summary=f"删除教室 {classroom_name}",
        )
        return ok(None, "教室已删除")
    if request.method == "DELETE":
        if not can_review and user.id not in _solution_owner_ids(item):
            raise ApiError("只能删除自己在商城创建的方案，或由方案管理员删除", 403, "FORBIDDEN")
        versions = Solution.objects.filter(repository_id=item.repository_id, is_deleted=False)
        before = {
            "repository_id": str(item.repository_id),
            "versions": [solution_out(version) for version in versions.order_by("version_no")],
        }
        from .solution_anomalies import invalidate_reviews
        invalidate_reviews(versions.values_list("id", flat=True))
        deleted_count = versions.update(is_deleted=True, is_current=False, updated_at=timezone.now())
        _refresh_opportunity_solution_totals(item.opportunity)
        audit(
            request,
            object_type="solution",
            object_id=item.id,
            action="delete",
            before=before,
            after={"is_deleted": True, "deleted_version_count": deleted_count},
            summary=f"删除方案 {item.name} 及其 {deleted_count} 个版本",
        )
        return ok(None, "方案已删除")
    raise ApiError("请求方法不受支持", 405)


@api_view
def solution_items(request, item_id=None):
    user = current_user(request)
    payload = body(request)
    solution_query = _crm_visible_solutions(request, user)
    if request.method == "POST":
        solution = solution_query.filter(pk=payload.get("solution_id")).first()
        if _is_private_solution_workspace(solution, user):
            solution = None
        if not solution:
            raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
        require_permission(request, "solution.edit")
        _require_mutable_draft(solution)
        product = Product.objects.prefetch_related("media", "attributes").filter(pk=payload.get("product_id"), is_deleted=False).first()
        product_snapshot = product_out(product, True) if product else {}
        snapshot_override = json_value(payload.get("snapshot_json"), {})
        if not isinstance(snapshot_override, dict):
            raise ApiError("商品快照格式无效", 422, "VALIDATION_ERROR")
        snapshot = {**product_snapshot, **snapshot_override}
        validate_lectern_lengths([{"product_id": product.pk if product else None, "snapshot_json": snapshot}])
        if product_snapshot.get("cost_price") is not None:
            snapshot["cost_price"] = product_snapshot["cost_price"]
        if product is not None:
            snapshot["salesperson_price"] = product_snapshot.get("salesperson_price")
        mall_price_override = None
        if product is not None and payload.get("mall_price_context") is True:
            price_preference, price_preference_configured = user_price_preference(user)
            mall_price_override = product_solution_price_override(
                product,
                price_preference,
                configured=price_preference_configured,
            )
            if mall_price_override:
                option_price_delta = decimal_or_none(
                    snapshot.get("option_display_price_delta")
                    if snapshot.get("option_display_price_delta") is not None
                    else snapshot.get("option_price_delta")
                ) or Decimal("0")
                mall_price_override = {
                    **mall_price_override,
                    "price": float(
                        (Decimal(str(mall_price_override["price"])) + option_price_delta)
                        .quantize(Decimal("0.01"))
                    ),
                }
                snapshot["mall_solution_price_source"] = {
                    "price_type": mall_price_override["price_type"],
                    "price_label": mall_price_override["price_label"],
                    "adjustment": mall_price_override["adjustment"],
                    "price": mall_price_override["price"],
                }
        from .solution_a1_prices import can_edit_a1, row_a1_values, visible_temp_products
        a1_row = {**payload, "product_id": product.pk if product else None, "snapshot_json": snapshot}
        a1_values = row_a1_values(
            a1_row, product=product,
            temporary=visible_temp_products(user, [a1_row]).get(str(snapshot.get("temp_product_id"))),
            allowed=can_edit_a1(user), strict=True,
        )
        a1_unit_price = a1_values["a1_unit_price"]
        dealer_unit_price = decimal_or_none(payload.get("dealer_unit_price"))
        if mall_price_override and mall_price_override["field"] == "dealer_unit_price":
            dealer_unit_price = Decimal(str(mall_price_override["price"]))
        if dealer_unit_price is None:
            dealer_unit_price = decimal_or_none(snapshot.get("dealer_price"))
        if dealer_unit_price is None:
            dealer_unit_price = (decimal_or_none(payload.get("unit_price")) or decimal_or_none(snapshot.get("guide_price")) or Decimal("0")) * (decimal_or_none(payload.get("discount")) or Decimal("1"))
        bid_unit_price = decimal_or_none(payload.get("bid_unit_price")) or dealer_unit_price
        actual_factory_unit_price = decimal_or_none(payload.get("actual_factory_unit_price"))
        if mall_price_override and mall_price_override["field"] == "actual_factory_unit_price":
            actual_factory_unit_price = Decimal(str(mall_price_override["price"]))
        if actual_factory_unit_price is None:
            snapshot_salesperson_price = decimal_or_none(snapshot.get("salesperson_price"))
            actual_factory_unit_price = (
                snapshot_salesperson_price
                if snapshot_salesperson_price is not None
                else a1_unit_price
                if a1_unit_price is not None
                else dealer_unit_price
            )
        item = SolutionItem.objects.create(
            solution=solution,
            product=product,
            snapshot_json=snapshot,
            quantity=quantity_or_default(payload.get("quantity"), allow_zero=True),
            unit_price=decimal_or_none(payload.get("unit_price")) or decimal_or_none(snapshot.get("guide_price")),
            discount=decimal_or_none(payload.get("discount")) or Decimal("1"),
            cost_price=a1_values["cost_price"],
            a1_unit_price=a1_unit_price,
            **_solution_item_admin_price_values(payload, user, product, snapshot=snapshot),
            dealer_unit_price=dealer_unit_price,
            actual_factory_unit_price=actual_factory_unit_price,
            dealer_margin_rate=decimal_or_none(payload.get("dealer_margin_rate")) or Decimal("0"),
            budget_audit_margin_rate=decimal_or_none(payload.get("budget_audit_margin_rate")) or Decimal("0"),
            bid_unit_price=bid_unit_price,
            bid_adjustment=decimal_or_none(payload.get("bid_adjustment")) or Decimal("0"),
            remark=str(payload.get("remark") or ""),
            sort_order=int(payload.get("sort_order") or 0),
            classroom_type=str(payload.get("classroom_type") or "默认教室"),
        )
        _recalculate(solution)
        audit(
            request,
            object_type="solution",
            object_id=solution.id,
            action="create_item",
            after=solution_item_out(item),
            summary=f"添加商品 {solution_item_out(item)['product_name']} 到 {item.classroom_type}",
        )
        return ok(solution_item_out(item), "商品已加入方案", 201)
    item = SolutionItem.objects.select_related("solution", "solution__opportunity").filter(
        pk=item_id,
        solution__in=solution_query,
    ).first()
    if not item:
        raise ApiError("方案行不存在或无权访问", 404, "NOT_FOUND")
    solution = item.solution
    if _is_private_solution_workspace(solution, user):
        raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
    if request.method == "PUT":
        require_permission(request, "solution.edit")
        _require_mutable_draft(solution)
        with transaction.atomic():
            item = SolutionItem.objects.select_for_update(of=("self",)).select_related("product").get(pk=item.pk)
            before = solution_item_out(item)
            from .solution_a1_prices import can_edit_a1, row_a1_values
            a1_values = row_a1_values(
                {**payload, "product_id": item.product_id, "snapshot_json": item.snapshot_json},
                product=item.product, previous=before, allowed=can_edit_a1(user), strict=True,
            )
            if "quantity" in payload:
                item.quantity = quantity_or_default(payload["quantity"], allow_zero=True)
            if "sort_order" in payload:
                item.sort_order = int(payload["sort_order"] or 0)
            for field in (
                "unit_price", "discount", "subtotal",
                "dealer_unit_price", "actual_factory_unit_price", "dealer_margin_rate",
                "budget_audit_margin_rate", "bid_unit_price", "bid_adjustment",
            ):
                if field in payload:
                    setattr(item, field, decimal_or_none(payload[field]))
            for field, value in a1_values.items():
                setattr(item, field, value)
            for field in ("remark", "classroom_type"):
                if field in payload:
                    setattr(item, field, str(payload[field] or ""))
            if "snapshot_json" in payload:
                snapshot = json_value(payload["snapshot_json"], {})
                validate_lectern_lengths(
                    [{"id": item.pk, "product_id": item.product_id, "snapshot_json": snapshot}],
                    [{"id": item.pk, "product_id": item.product_id, "snapshot_json": item.snapshot_json}],
                )
                item.snapshot_json = snapshot
            if not can_edit_a1(user):
                item.snapshot_json = {**(item.snapshot_json or {}),
                    "a1_price": float(item.a1_unit_price) if item.a1_unit_price is not None else None,
                    "cost_price": float(item.cost_price) if item.cost_price is not None else None}
            private_values = _solution_item_admin_price_values(
                payload, user, item.product, snapshot=item.snapshot_json, previous=before,
            )
            for field, value in private_values.items():
                setattr(item, field, value)
            item.save()
            _recalculate(solution)
            after = solution_item_out(item)
        audit(
            request,
            object_type="solution",
            object_id=solution.id,
            action="update_item",
            before=before,
            after=after,
            summary=f"修改商品 {after['product_name']}",
        )
        return ok(solution_item_out(item), "方案行已更新")
    if request.method == "DELETE":
        require_permission(request, "solution.edit")
        _require_mutable_draft(solution)
        before = solution_item_out(item)
        item.delete()
        _recalculate(solution)
        audit(
            request,
            object_type="solution",
            object_id=solution.id,
            action="delete_item",
            before=before,
            summary=f"删除商品 {before['product_name']}",
        )
        return ok(None, "方案行已删除")
    raise ApiError("请求方法不受支持", 405)


def _solution_item_admin_price_values(payload, user, product, *, snapshot, previous=None):
    from .solution_admin_prices import row_price_values, without_admin_prices
    if not isinstance(snapshot, dict):
        raise ApiError("商品快照格式无效", 422, "VALIDATION_ERROR")
    allowed = can_manage(user)
    values = row_price_values(
        {**payload, "product_id": product.id if product else None, "snapshot_json": snapshot},
        product=product, previous=previous, can_edit=allowed,
    )
    if not allowed:
        cleaned = without_admin_prices(snapshot)
        snapshot.clear()
        snapshot.update(cleaned)
    return values


def _excel_normalize(value):
    """Normalize sheet/header text while keeping the user's product names intact."""
    return re.sub(r"[\s\u3000:_：、,，/\\()（）\[\]【】]+", "", str(value or "").strip()).lower()


def _excel_text(value, max_length=None):
    if value is None:
        return ""
    text = str(value).strip()
    # Exports prefix formula-sensitive text with an apostrophe. Strip only that
    # exact safety escape so export -> import does not mutate the user's text.
    if len(text) > 1 and text[0] == "'" and text[1] in "=+-@":
        text = text[1:]
    return text[:max_length] if max_length else text


def _excel_decimal(value):
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return Decimal("1") if value else Decimal("0")
    text = str(value).strip().replace(",", "").replace("，", "").replace("¥", "").replace("￥", "")
    if text.endswith("%"):
        text = text[:-1].strip()
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        return Decimal(match.group(0))
    except (InvalidOperation, ValueError):
        return None


def _excel_int(value, default=1):
    number = _excel_decimal(value)
    if number is None:
        return default
    return max(int(number), 1)


def _excel_quantity(value, default=1):
    number = _excel_decimal(value)
    if number is None:
        number = Decimal(str(default))
    if not number.is_finite() or number < 0:
        raise ApiError("产品数量不能小于 0", 422, "INVALID_EXCEL")
    return float(quantity_or_default(number, allow_zero=True))


def _merge_imported_project_equipment_items(items):
    """Merge equivalent repeated equipment rows without discarding row data."""
    merged = []
    by_signature = {}
    merged_count = 0
    for item in items:
        snapshot = item.get("snapshot_json") if isinstance(item.get("snapshot_json"), dict) else {}
        category = snapshot.get("classroom_category") if isinstance(snapshot.get("classroom_category"), dict) else {}
        name = _excel_identity_normalize(
            snapshot.get("import_original_name") or item.get("product_name") or snapshot.get("name")
        )
        model = _excel_identity_normalize(snapshot.get("model"))
        if category.get("group_key") not in {"equipment", "special-equipment"} or not name or not model:
            merged.append(item)
            continue

        comparable = deepcopy(item)
        for field in ("id", "quantity", "sort_order", "lineage_key", "product_name"):
            comparable.pop(field, None)
        comparable_snapshot = comparable.get("snapshot_json")
        if isinstance(comparable_snapshot, dict):
            comparable_snapshot.pop("import_original_name", None)
            for field in ("name", "full_name"):
                if field in comparable_snapshot:
                    comparable_snapshot[field] = _excel_identity_normalize(comparable_snapshot[field])
            if "model" in comparable_snapshot:
                comparable_snapshot["model"] = model
            import_meta = comparable_snapshot.get("_excel_import")
            if isinstance(import_meta, dict):
                import_meta.pop("source_row", None)
                import_meta.pop("source_rows", None)
        signature = (
            _excel_identity_normalize(item.get("classroom_type")),
            str(category.get("group_key") or ""),
            str(category.get("child_key") or ""),
            name,
            model,
            json.dumps(comparable, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str),
        )
        existing = by_signature.get(signature)
        if existing is None:
            by_signature[signature] = item
            merged.append(item)
            continue

        existing["quantity"] = float(
            Decimal(str(existing.get("quantity") or 0))
            + Decimal(str(item.get("quantity") or 0))
        )
        existing_snapshot = existing.get("snapshot_json")
        existing_meta = (
            existing_snapshot.get("_excel_import")
            if isinstance(existing_snapshot, dict)
            and isinstance(existing_snapshot.get("_excel_import"), dict)
            else None
        )
        incoming_meta = snapshot.get("_excel_import") if isinstance(snapshot.get("_excel_import"), dict) else {}
        if existing_meta is not None:
            source_rows = existing_meta.setdefault(
                "source_rows",
                [existing_meta.get("source_row")] if existing_meta.get("source_row") is not None else [],
            )
            for source_row in incoming_meta.get("source_rows") or [incoming_meta.get("source_row")]:
                if source_row is not None and source_row not in source_rows:
                    source_rows.append(source_row)
        merged_count += 1

    for index, item in enumerate(merged):
        item["sort_order"] = index
    return merged, merged_count


def _excel_sheet_rows(workbook, aliases, required_label):
    """Find a header row in a standard/exported sheet and return its rows."""
    normalized_aliases = {
        field: {_excel_normalize(alias) for alias in names}
        for field, names in aliases.items()
    }
    candidate = None
    for sheet in workbook.worksheets:
        title = _excel_normalize(sheet.title)
        if required_label and _excel_normalize(required_label) not in title:
            continue
        rows = list(sheet.iter_rows(values_only=True))
        for row_index, row in enumerate(rows[:20]):
            header_map = {}
            for column_index, value in enumerate(row):
                normalized = _excel_normalize(value)
                if not normalized:
                    continue
                for field, names in normalized_aliases.items():
                    if normalized in names and field not in header_map:
                        header_map[field] = column_index
                        break
            if "name" in header_map or (required_label == "教室清单" and "classroom_name" in header_map):
                candidate = (sheet, rows, row_index, header_map)
                break
        if candidate:
            break
    if not candidate:
        return None
    sheet, rows, row_index, header_map = candidate
    return sheet, rows[row_index + 1:], header_map, row_index


PROJECT_SALES_EXCEL_HEADERS = (
    "序号", "设备名称", "参数", "数量", "单位", "品牌", "预算单价", "预算总价", "图片", "型号",
)
PROJECT_SALES_FULL_EXCEL_HEADERS = (
    "序号", "设备名称", "参数", "型号", "品牌", "产品属性",
    "单间数量", "总数量", "单位", "A1单价", "推荐出厂价", "业务员报价", "业务员毛利率",
    "经销商毛利率", "经销商拟中标价", "预算审计余量", "拟预算价", "拟预算合计", "图片", "备注",
    "金蝶代码",
)
PROJECT_SALES_FULL_CLASSROOM_HEADERS = (
    "序号", "教室名称", "教室数量", "教室号",
    "单间成本价", "单间出厂价", "业务员成本金额", "业务员出货金额", "业务员毛利润", "业务员毛利率",
    "经销商成本金额", "经销商拟投标金额", "经销商毛利润", "经销商毛利率",
    "预算拟投标金额", "预算折扣率", "单间预算价", "预算价合计",
)
PROJECT_SALES_IMPORT_HEADERS = (
    *PROJECT_SALES_EXCEL_HEADERS[1:],
    "定制内容", "定制图片",
)
PROJECT_SALES_DIRECT_IMPORT_HEADERS = (
    *PROJECT_SALES_IMPORT_HEADERS[:5],
    "金蝶代码",
    "A1单价",
    *PROJECT_SALES_IMPORT_HEADERS[5:],
)
PROJECT_SALES_SUMMARY_SHEETS = {"产品汇总清单", "教室列表清单", "辅助费用"}
PROJECT_SALES_CLASSROOM_NAME_NOTE = (
    "提示：各教室页 A1、对应工作表标签及“教室列表清单”中的教室名称须保持一致"
)
PROJECT_SALES_FIXED_ITEMS = {
    "线材附件": "wiring-accessories",
    "安装调试": "installation-debugging",
}


DIRECT_SOLUTION_IMPORT_PERMISSION = "solution.direct_import"


def can_use_direct_solution_import(user):
    """Return whether the user may bypass catalogue matching for Excel imports."""
    if user is None:
        return False
    if user.can_use_system_admin:
        return True
    return DIRECT_SOLUTION_IMPORT_PERMISSION in set(permission_codes(user))


def _excel_direct_reference_prices(entries):
    """Resolve code-based reference prices without binding direct rows to products."""
    from .price_lookup import lookup_prices
    from .product_source import ProductSourceError
    requested = set()
    for entry in entries:
        code = _excel_text(_excel_cell(entry["row"], entry["header"], "kingdee_code"))
        if code:
            requested.add(code)
    if not requested:
        return {}

    try:
        return lookup_prices(sorted(requested))
    except ProductSourceError as exc:
        raise ApiError(str(exc), 502, "PRICE_LOOKUP_FAILED") from exc


def _excel_project_category_key(level, code, name, parent_key=""):
    normalized_name = _excel_normalize(name)
    group_keys = GROUP_ALIASES
    child_keys = {_excel_normalize(name): key for name, key in CHILD_ALIASES.items()}
    if level == "child" and normalized_name == _excel_normalize("未分类"):
        return ""
    known = group_keys.get(str(name or "").strip()) if level == "group" else child_keys.get(normalized_name)
    if known:
        return known
    identity = f"{level}|{parent_key}|{_excel_normalize(code)}|{normalized_name}"
    return f"import-{level}-{uuid.uuid5(uuid.NAMESPACE_URL, identity).hex[:12]}"


def _excel_project_category_label(value):
    text = _excel_text(value, 200)
    if not text:
        return None
    child_match = re.match(r"^\s*(\d+(?:[.]\d+)+)\s*[、，,．]?\s*(\D.*?)\s*$", text)
    if child_match:
        return "child", child_match.group(1), child_match.group(2).strip()
    group_match = re.match(r"^\s*([一二三四五六七八九十百]+[、，,．.])\s*(.+?)\s*$", text)
    if group_match:
        name = group_match.group(2).strip()
        if name in {"装修", "环境设备"}:
            name = "环境建设"
        return "group", group_match.group(1), name
    return None


def _excel_package_cell_images(content):
    """Read Excel/WPS in-cell images that openpyxl does not expose.

    WPS stores pasted cell images in ``xl/cellimages.xml`` and references them
    from worksheet ``DISPIMG`` formulas. In data-only mode those cells appear
    empty, so read the package relationships directly and return one payload
    per worksheet row.
    """
    import posixpath
    from openpyxl.utils.cell import column_index_from_string
    from xml.etree import ElementTree
    from zipfile import BadZipFile, ZipFile

    def local_name(value):
        return str(value or "").rsplit("}", 1)[-1]

    def attribute(element, name):
        return next((value for key, value in element.attrib.items() if local_name(key) == name), "")

    def archive_path(source, target):
        value = str(target or "").replace("\\", "/")
        if value.startswith("/"):
            return value.lstrip("/")
        return posixpath.normpath(posixpath.join(posixpath.dirname(source), value))

    try:
        package = ZipFile(io.BytesIO(content))
    except (BadZipFile, OSError, TypeError, ValueError):
        return {}
    with package:
        names = set(package.namelist())
        cell_images_path = "xl/cellimages.xml"
        cell_images_rels_path = "xl/_rels/cellimages.xml.rels"
        if cell_images_path not in names or cell_images_rels_path not in names:
            return {}

        try:
            relationships_root = ElementTree.fromstring(package.read(cell_images_rels_path))
            image_root = ElementTree.fromstring(package.read(cell_images_path))
            workbook_root = ElementTree.fromstring(package.read("xl/workbook.xml"))
            workbook_rels_root = ElementTree.fromstring(package.read("xl/_rels/workbook.xml.rels"))
        except (ElementTree.ParseError, KeyError, OSError, ValueError):
            return {}

        image_relationships = {
            relation.attrib.get("Id", ""): archive_path(cell_images_path, relation.attrib.get("Target", ""))
            for relation in relationships_root
            if relation.attrib.get("Id") and relation.attrib.get("Target")
        }
        image_ids = {}
        for picture in (node for node in image_root.iter() if local_name(node.tag) == "pic"):
            properties = next((node for node in picture.iter() if local_name(node.tag) == "cNvPr"), None)
            blip = next((node for node in picture.iter() if local_name(node.tag) == "blip"), None)
            relationship_id = attribute(blip, "embed") if blip is not None else ""
            media_path = image_relationships.get(relationship_id, "")
            if properties is None or not media_path:
                continue
            for image_id in (properties.attrib.get("name"), properties.attrib.get("descr"), properties.attrib.get("title")):
                if image_id:
                    image_ids[str(image_id).strip()] = media_path
        if not image_ids:
            return {}

        workbook_relationships = {
            relation.attrib.get("Id", ""): archive_path("xl/workbook.xml", relation.attrib.get("Target", ""))
            for relation in workbook_rels_root
            if relation.attrib.get("Id") and relation.attrib.get("Target")
        }
        worksheet_paths = {}
        for sheet in (node for node in workbook_root.iter() if local_name(node.tag) == "sheet"):
            relation_id = attribute(sheet, "id")
            worksheet_path = workbook_relationships.get(relation_id, "")
            if worksheet_path:
                worksheet_paths[str(sheet.attrib.get("name") or "")] = worksheet_path

        result = {}
        formula_pattern = re.compile(r"(?:DISPIMG|IMAGE)\s*\(\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
        for sheet_name, worksheet_path in worksheet_paths.items():
            if worksheet_path not in names:
                continue
            try:
                worksheet_root = ElementTree.fromstring(package.read(worksheet_path))
            except (ElementTree.ParseError, KeyError, OSError, ValueError):
                continue
            row_images = {}
            for cell in (node for node in worksheet_root.iter() if local_name(node.tag) == "c"):
                formula = next((node.text or "" for node in cell if local_name(node.tag) == "f"), "")
                match = formula_pattern.search(formula)
                if not match:
                    continue
                image_id = match.group(1).strip()
                media_path = image_ids.get(image_id)
                coordinate = str(cell.attrib.get("r") or "")
                coordinate_match = re.fullmatch(r"([A-Za-z]+)(\d+)", coordinate)
                if not media_path or not coordinate_match or media_path not in names:
                    continue
                row_number = int(coordinate_match.group(2))
                column_number = column_index_from_string(coordinate_match.group(1))
                payload = {
                    "content": package.read(media_path),
                    "filename": posixpath.basename(media_path),
                }
                row_images[(row_number, column_number)] = payload
                row_images.setdefault(row_number, payload)
            if row_images:
                result[sheet_name] = row_images
        return result


def _excel_customization_image_columns(header_row):
    """Return zero-based columns named 定制图片, 定制图片1, 定制图片2, ..."""
    columns = []
    for index, value in enumerate(header_row or ()):
        normalized = re.sub(r"\s+", "", str(value or "").strip()).casefold()
        match = re.fullmatch(r"定制图片(\d*)", normalized)
        if match:
            order = int(match.group(1) or 1)
            columns.append((order, index))
    return [index for _, index in sorted(columns, key=lambda row: (row[0], row[1]))]


def _excel_sheet_embedded_images(sheet, package_cell_images=None):
    """Index normal and WPS in-cell images by both row and exact coordinate."""
    embedded = dict((package_cell_images or {}).get(sheet.title) or {})
    for image in getattr(sheet, "_images", []):
        marker = getattr(getattr(image, "anchor", None), "_from", None)
        if marker is None:
            continue
        row_number = int(marker.row) + 1
        column_number = int(marker.col) + 1
        embedded[(row_number, column_number)] = image
        embedded.setdefault(row_number, image)
    return embedded


def _excel_project_sheet_rows(workbook, package_cell_images=None):
    """Parse the project-sales workbook produced by the classroom exporter.

    Every non-summary worksheet is one classroom. The first cell names the
    classroom, the second row contains the fixed export header, and subsequent
    merged rows carry the first/second-level category context for product rows.
    """
    aliases = {
        "sequence": {"序号"},
        "name": {"设备名称"},
        "kingdee_code": {"金蝶代码"},
        "parameter": {"参数"},
        "quantity": {"数量", "单间数量"},
        "total_quantity": {"总数量"},
        "unit": {"单位"},
        "brand": {"品牌"},
        "product_attribute": {"产品属性"},
        "customization": {"定制属性", "定制内容", "定制"},
        "a1": {"A1单价", "A1价格"},
        "a0": {"A0单价", "A0价格"},
        "bom": {"BOM单价", "BOM价", "BOM价格"},
        "recommended": {"推荐出厂价", "推荐价"},
        "actual": {"业务员报价", "实际出厂价", "报价单价"},
        "sales_margin": {"业务员毛利率"},
        "dealer_margin": {"经销商毛利率"},
        "dealer_bid": {"经销商拟中标价", "拟中标价"},
        "budget_margin": {"预算审计余量"},
        "budget": {"预算单价", "拟预算价"},
        "budget_total": {"预算总价", "拟预算合计"},
        "image": {"图片"},
        "model": {"型号"},
        "remark": {"备注", "说明"},
    }
    normalized_aliases = {
        field: {_excel_normalize(alias) for alias in names}
        for field, names in aliases.items()
    }
    # New import templates do not expose a sequence column. Keep accepting the
    # old/exported ten-column workbook so files already in circulation remain
    # importable; sort_order is always rebuilt from the parsed row order.
    required_fields = {
        "name", "parameter", "quantity", "unit", "brand",
        "budget", "budget_total", "image", "model",
    }
    parsed_sheets = []
    invalid_nonempty_sheets = []

    for sheet in workbook.worksheets:
        if str(sheet.title or "").strip() in PROJECT_SALES_SUMMARY_SHEETS:
            continue
        rows = list(sheet.iter_rows(values_only=True))
        if not any(any(value not in (None, "") for value in row) for row in rows):
            continue
        header_index = None
        header_map = {}
        for candidate_index, row in enumerate(rows[:10]):
            candidate_map = {}
            for column_index, value in enumerate(row):
                normalized = _excel_normalize(value)
                for field, names in normalized_aliases.items():
                    if normalized in names and field not in candidate_map:
                        candidate_map[field] = column_index
                        break
            if required_fields.issubset(candidate_map):
                header_index = candidate_index
                header_map = candidate_map
                break
        if header_index is None:
            invalid_nonempty_sheets.append(sheet.title)
            continue

        classroom_name = _excel_text(rows[0][0] if rows and rows[0] else None, 100) or _excel_text(sheet.title, 100)
        if not classroom_name:
            classroom_name = "默认教室"
        categories = []
        current_group = None
        current_child = None
        entries = []
        fixed_items = set()
        embedded_images = _excel_sheet_embedded_images(sheet, package_cell_images)
        customization_image_columns = _excel_customization_image_columns(rows[header_index])

        for excel_row_number, raw_row in enumerate(rows[header_index + 1:], start=header_index + 2):
            if not raw_row or not any(value not in (None, "") for value in raw_row):
                continue
            nonempty_values = [value for value in raw_row if value not in (None, "")]
            category_label = _excel_project_category_label(nonempty_values[0]) if len(nonempty_values) == 1 else None
            if category_label:
                level, code, name = category_label
                if level == "group":
                    key = _excel_project_category_key(level, code, name)
                    current_group = next((group for group in categories if group["key"] == key), None)
                    if current_group is None:
                        current_group = {"key": key, "code": code, "name": name, "children": []}
                        categories.append(current_group)
                    current_child = None
                elif current_group is not None:
                    key = _excel_project_category_key(level, code, name, current_group["key"])
                    current_child = next((child for child in current_group["children"] if child["key"] == key), None)
                    if current_child is None:
                        current_child = {"key": key, "code": code, "name": name}
                        current_group["children"].append(current_child)
                continue
            product_name = _excel_text(_excel_cell(raw_row, header_map, "name"), 200)
            if not product_name:
                continue
            if _excel_normalize(product_name) in {"合计", "总计"}:
                continue
            missing_category = current_group is None or (
                current_group.get("key") in {"equipment", "special-equipment"} and current_child is None
            )
            if missing_category:
                raise ApiError(
                    f"工作表“{sheet.title}”第 {excel_row_number} 行产品“{product_name}”缺少分类；"
                    "请使用项目销售标准 Excel 模板，并将产品填写在对应分类行下",
                    422,
                    "MISSING_PROJECT_CATEGORY",
                )
            category = None
            if current_group is not None:
                category = {
                    "group_key": current_group["key"],
                    "group_name": current_group["name"],
                    "child_key": current_child["key"] if current_child else "",
                    "child_name": current_child["name"] if current_child else "",
                }
            fixed_key = PROJECT_SALES_FIXED_ITEMS.get(product_name)
            if fixed_key:
                fixed_items.add(fixed_key)
            entries.append({
                "row": raw_row,
                "header": header_map,
                "classroom": classroom_name,
                "classroom_count": 1,
                "category": category,
                "fixed_key": fixed_key,
                "embedded_image": (
                    embedded_images.get((excel_row_number, header_map["image"] + 1))
                ),
                "customization_images": [
                    {
                        "column": column_index,
                        "value": raw_row[column_index] if column_index < len(raw_row) else None,
                        "image": embedded_images.get((excel_row_number, column_index + 1)),
                    }
                    for column_index in customization_image_columns
                ],
                "source_row": excel_row_number,
                "source_sheet": sheet.title,
            })
        parsed_sheets.append({
            "classroom": classroom_name,
            "sheet_title": str(sheet.title or "").strip(),
            "categories": _normalize_project_classroom_categories(categories),
            "entries": entries,
            "deleted_fixed_items": [
                key for key in PROJECT_SALES_FIXED_ITEMS.values() if key not in fixed_items
            ],
        })

    if not parsed_sheets:
        return None
    if invalid_nonempty_sheets:
        names = "、".join(invalid_nonempty_sheets[:5])
        raise ApiError(f"工作表“{names}”不符合项目销售导入格式", 422, "INVALID_EXCEL")
    classroom_names = [sheet["classroom"] for sheet in parsed_sheets]
    duplicates = sorted({name for name in classroom_names if classroom_names.count(name) > 1})
    if duplicates:
        raise ApiError(f"教室名称重复：{'、'.join(duplicates)}", 422, "INVALID_EXCEL")
    return parsed_sheets


def _excel_project_classroom_configs(workbook, project_sheets):
    """Read room quantities and numbers without treating summary rows as products.

    Only classrooms established by real classroom worksheets can receive a
    quantity. The sequence fallback supports exported worksheet names that had
    to be shortened or sanitized for Excel.
    """
    summary_sheet = next(
        (
            sheet for sheet in workbook.worksheets
            if str(sheet.title or "").strip() == "教室列表清单"
        ),
        None,
    )
    if summary_sheet is None:
        return {}

    aliases = {
        "sequence": {"序号"},
        "classroom_name": {"教室名称", "教室"},
        "classroom_count": {"教室数量", "教室数", "数量"},
        "classroom_numbers": {"教室号", "教室编号"},
    }
    normalized_aliases = {
        field: {_excel_normalize(alias) for alias in names}
        for field, names in aliases.items()
    }
    rows = list(summary_sheet.iter_rows(values_only=True))
    header_index = None
    header_map = {}
    for candidate_index, row in enumerate(rows[:20]):
        candidate_map = {}
        for column_index, value in enumerate(row):
            normalized = _excel_normalize(value)
            for field, names in normalized_aliases.items():
                if normalized in names and field not in candidate_map:
                    candidate_map[field] = column_index
                    break
        if {"classroom_name", "classroom_count"}.issubset(candidate_map):
            header_index = candidate_index
            header_map = candidate_map
            break
    if header_index is None:
        raise ApiError(
            "工作表“教室列表清单”缺少“教室名称”或“教室数量”表头",
            422,
            "INVALID_EXCEL",
        )

    count_rows = []
    seen_names = set()
    for raw_row in rows[header_index + 1:]:
        if not raw_row or not any(value not in (None, "") for value in raw_row):
            continue
        name = _excel_text(_excel_cell(raw_row, header_map, "classroom_name"), 100)
        if not name or _excel_normalize(name) in {"合计", "总计"}:
            continue
        normalized_name = _excel_identity_normalize(name)
        if normalized_name in seen_names:
            raise ApiError(f"教室列表清单中的教室名称重复：{name}", 422, "INVALID_EXCEL")
        seen_names.add(normalized_name)
        sequence_number = _excel_decimal(_excel_cell(raw_row, header_map, "sequence"))
        sequence = int(sequence_number) if sequence_number is not None and sequence_number >= 1 else None
        count = _excel_int(_excel_cell(raw_row, header_map, "classroom_count"), 1)
        count_rows.append({
            "normalized_name": normalized_name,
            "count": count,
            "numbers": _normalize_classroom_numbers(
                _excel_cell(raw_row, header_map, "classroom_numbers"),
                count,
            ),
            "sequence": sequence,
        })

    room_by_name = {
        _excel_identity_normalize(sheet["classroom"]): sheet["classroom"]
        for sheet in project_sheets
    }
    room_by_sheet_title = {
        _excel_identity_normalize(sheet.get("sheet_title")): sheet["classroom"]
        for sheet in project_sheets
        if sheet.get("sheet_title")
    }
    result = {}
    for row_index, count_row in enumerate(count_rows):
        room = room_by_name.get(count_row["normalized_name"])
        if room is None:
            room = room_by_sheet_title.get(count_row["normalized_name"])
        if (
            room is None
            and len(count_rows) == len(project_sheets)
            and count_row["sequence"] is not None
        ):
            sequence_index = count_row["sequence"] - 1
            if 0 <= sequence_index < len(project_sheets):
                room = project_sheets[sequence_index]["classroom"]
        if room is None and len(count_rows) == len(project_sheets):
            room = project_sheets[row_index]["classroom"]
        if room is not None and room not in result:
            result[room] = {
                "count": count_row["count"],
                "numbers": count_row["numbers"],
            }
    return result


def _excel_cell(row, header_map, field):
    index = header_map.get(field)
    if index is None or index >= len(row):
        return None
    return row[index]


_EXCEL_IMPORT_MEDIA_FOLDERS = ("products/temp/", "solutions/customization/")


def _excel_import_media_relative_path(url):
    from urllib.parse import unquote, urlsplit

    path = unquote(urlsplit(str(url or "")).path)
    media_path = urlsplit(str(settings.MEDIA_URL or "")).path.rstrip("/") + "/"
    for prefix in dict.fromkeys((media_path, "/media/", "/maijie-mall-media/")):
        if prefix and path.startswith(prefix):
            relative = path[len(prefix):].lstrip("/")
            if any(relative.startswith(folder) for folder in _EXCEL_IMPORT_MEDIA_FOLDERS):
                return relative
    return ""


def _excel_import_media_urls(value):
    """Collect locally managed import media URLs from a nested snapshot."""
    result = set()
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, dict):
            stack.extend(current.values())
        elif isinstance(current, (list, tuple, set)):
            stack.extend(current)
        elif isinstance(current, str):
            # image_url can itself be a serialized JSON array, so finding an
            # exact managed URL inside the string is intentional here.
            media_path = str(settings.MEDIA_URL or "").rstrip("/") + "/"
            candidates = re.findall(r"(?:https?://[^\s\"']+|/[^\s\"']+)", current)
            for candidate in candidates or [current]:
                if _excel_import_media_relative_path(candidate):
                    normalized = candidate
                    if candidate.startswith(("http://", "https://")):
                        from urllib.parse import urlsplit

                        normalized = urlsplit(candidate).path
                    if normalized.startswith(media_path):
                        normalized = f"{media_path}{normalized[len(media_path):]}"
                    result.add(normalized)
    return result


def _excel_import_media_references(candidates, value):
    if not candidates:
        return set()
    serialized = str(value or "")
    return {url for url in candidates if url in serialized}


def _excel_import_media_referenced_elsewhere(candidates, current_draft_id):
    """Return candidate URLs still referenced outside the overwritten draft."""
    if not candidates:
        return set()
    remaining = set(candidates)
    sources = (
        SolutionWorkingDraft.objects.exclude(pk=current_draft_id).values_list("payload", flat=True),
        SolutionItem.objects.values_list("snapshot_json", flat=True),
        SolutionTemplate.objects.values_list("payload", flat=True),
        SolutionTemplateWorkingDraft.objects.values_list("payload", flat=True),
        TempProduct.objects.values_list("image_url", flat=True),
    )
    for values in sources:
        for value in values.iterator(chunk_size=500):
            remaining -= _excel_import_media_references(remaining, value)
            if not remaining:
                return set(candidates)
    return set(candidates) - remaining


class _ExcelImportMediaTracker:
    """Make filesystem writes follow the success/failure of an Excel import."""

    def __init__(self):
        self.batch_id = uuid.uuid4().hex
        self.created_paths = set()
        self.cached_attachments = {}
        self.committed = False

    def persist(self, content, extension, folder, source_name, label):
        digest = hashlib.sha256(content).hexdigest()
        cache_key = (folder, digest, extension)
        cached = self.cached_attachments.get(cache_key)
        if cached:
            return {**cached, "name": source_name or cached["name"]}

        # Keep one copy per import batch. Rows in the same workbook share it,
        # while a failed concurrent import can only remove its own files.
        relative = Path(folder) / f"{digest}-{self.batch_id}{extension}"
        root = Path(settings.MEDIA_ROOT).resolve()
        destination = (root / relative).resolve()
        try:
            destination.relative_to(root)
        except ValueError as exc:
            raise ApiError("导入图片保存路径无效", 422, "INVALID_EXCEL_IMAGE") from exc
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            with destination.open("xb") as output:
                self.created_paths.add(destination)
                output.write(content)
        except FileExistsError:
            pass
        except OSError:
            destination.unlink(missing_ok=True)
            self.created_paths.discard(destination)
            raise

        attachment = {
            "name": source_name or f"{label}{extension}",
            "url": f"{str(settings.MEDIA_URL).rstrip('/')}/{relative.as_posix()}",
            "size": len(content),
            "sha256": digest,
        }
        self.cached_attachments[cache_key] = attachment
        return dict(attachment)

    def rollback(self):
        if self.committed:
            return
        for path in self.created_paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        self.created_paths.clear()

    def commit(self, previous_payload, current_payload, current_draft_id):
        self.committed = True
        try:
            old_urls = _excel_import_media_urls(previous_payload)
            orphan_candidates = old_urls - _excel_import_media_urls(current_payload)
            referenced = _excel_import_media_referenced_elsewhere(orphan_candidates, current_draft_id)
            root = Path(settings.MEDIA_ROOT).resolve()
            for url in orphan_candidates - referenced:
                relative = _excel_import_media_relative_path(url)
                if not relative:
                    continue
                path = (root / relative).resolve()
                try:
                    path.relative_to(root)
                    path.unlink(missing_ok=True)
                except (OSError, ValueError):
                    pass
        except Exception:
            # The draft has committed successfully; an orphan cleanup failure
            # must not turn that completed import into an apparent failure.
            logger.exception("Failed to clean replaced Excel import media")


def _track_excel_import_media(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        tracker = _ExcelImportMediaTracker()
        request._excel_import_media_tracker = tracker
        try:
            response = view(request, *args, **kwargs)
            if not tracker.committed:
                tracker.rollback()
            return response
        except BaseException:
            tracker.rollback()
            raise
        finally:
            try:
                del request._excel_import_media_tracker
            except AttributeError:
                pass

    return wrapped


def _excel_embedded_image_content(image, entry, label="图片"):
    if image is None:
        return None
    if isinstance(image, dict):
        content = image.get("content") or b""
        source_name = str(image.get("filename") or "")
    else:
        try:
            content = image._data()
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
            raise ApiError(
                f"工作表“{entry.get('source_sheet') or ''}”第 {entry.get('source_row') or '-'} 行的{label}无法读取",
                422,
                "INVALID_EXCEL_IMAGE",
            ) from exc
        source_name = str(getattr(image, "path", "") or "")
    extension = ""
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        extension = ".png"
    elif content.startswith(b"\xff\xd8\xff"):
        extension = ".jpg"
    elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        extension = ".webp"
    if not extension:
        raise ApiError(
            f"工作表“{entry.get('source_sheet') or ''}”第 {entry.get('source_row') or '-'} 行的{label}仅支持 PNG、JPG 或 WebP",
            422,
            "UNSUPPORTED_FILE_TYPE",
        )
    return content, extension, Path(source_name).name


def _excel_persist_embedded_image(image, entry, folder, label="图片", tracker=None):
    parsed = _excel_embedded_image_content(image, entry, label)
    if parsed is None:
        return None
    content, extension, source_name = parsed
    tracker = tracker or _ExcelImportMediaTracker()
    return tracker.persist(content, extension, folder, source_name, label)


def _excel_project_import_image(entry, tracker=None):
    """Persist one unresolved product image from an imported workbook."""
    raw_url = _excel_text(_excel_cell(entry["row"], entry["header"], "image"), 500)
    if raw_url.startswith(("/", "http://", "https://")):
        return raw_url
    persisted = _excel_persist_embedded_image(
        entry.get("embedded_image"), entry, "products/temp", "图片", tracker,
    )
    return persisted["url"] if persisted else ""


def _excel_import_customization_images(entry, tracker=None):
    attachments = []
    for position, source in enumerate(entry.get("customization_images") or [], 1):
        raw_url = _excel_text(source.get("value"), 1000)
        if raw_url.startswith(("/", "http://", "https://")):
            from urllib.parse import unquote, urlsplit

            filename = Path(unquote(urlsplit(raw_url).path)).name or f"定制图片{position}"
            attachments.append({"name": filename, "url": raw_url, "size": 0})
            continue
        persisted = _excel_persist_embedded_image(
            source.get("image"), entry, "solutions/customization", f"定制图片{position}", tracker,
        )
        if persisted:
            attachments.append(persisted)
    return attachments


def _solution_import_base_payload(solution, user):
    draft = SolutionWorkingDraft.objects.filter(solution=solution, user=user).first()
    if draft and isinstance(draft.payload, dict):
        return deepcopy(draft.payload)
    detail = solution_out(solution, True)
    configs = detail.get("classroom_configs") if isinstance(detail.get("classroom_configs"), dict) else {}
    room_counts = {
        str(name): max(int_or_none(value.get("count")) or 1, 1)
        for name, value in configs.items()
        if str(name).strip() and isinstance(value, dict)
    }
    room_numbers = {
        str(name): _normalize_classroom_numbers(value.get("numbers"), room_counts.get(str(name), 1))
        for name, value in configs.items()
        if str(name).strip() and isinstance(value, dict)
    }
    return {
        "name": detail.get("name") or "",
        "remark": detail.get("remark") or "",
        "items": detail.get("items") or [],
        "extraClassrooms": [],
        "roomDiscounts": {
            str(name): value.get("discount", 1)
            for name, value in configs.items()
            if str(name).strip() and isinstance(value, dict)
        },
        "roomCounts": room_counts,
        "roomNumbers": room_numbers,
        "roomDesignDocuments": {
            str(name): deepcopy(config.get("design_documents") or {})
            for name, config in configs.items() if isinstance(config, dict)
        },
        "roomWordAttachments": {
            str(name): deepcopy(config.get("word_attachments") or [])
            for name, config in configs.items() if isinstance(config, dict) and config.get("word_attachments")
        },
        "bidPriceInput": detail.get("bid_price"),
        "budgetPriceInput": detail.get("budget_price"),
        "proposalDiscountPercent": float(detail.get("discount") or 1) * 100,
        "quoteTargets": detail.get("quote_targets") or {},
        "quoteUnits": detail.get("quote_units") or [],
        "auxiliaryFees": detail.get("auxiliary_fees") or {},
    }


@api_view
@_track_excel_import_media
def import_solution(request, solution_id):
    """Import product/classroom rows into the current user's solution draft."""
    method(request, "POST")
    user = current_user(request)
    solution = _crm_visible_solutions(request, user).filter(pk=solution_id).first()
    if _is_private_solution_workspace(solution, user):
        solution = None
    if not solution:
        raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
    require_permission(request, "solution.edit")
    import_mode = clean_text(request.POST.get("import_mode") or "match", 20).lower()
    if import_mode not in {"match", "direct"}:
        raise ApiError("方案 Excel 导入模式无效", 422, "VALIDATION_ERROR")
    if import_mode == "direct" and not can_use_direct_solution_import(user):
        raise ApiError("无权使用方案 Excel 直接录入模式", 403, "FORBIDDEN")
    if solution.review_status == "pending":
        raise ApiError("该版本正在审核，不能导入 Excel", 409, "IMMUTABLE_SOLUTION_VERSION")
    media_tracker = request._excel_import_media_tracker
    uploaded = request.FILES.get("file") or request.FILES.get("excel")

    previous_payload = {}
    with transaction.atomic():
        from .solution_public_fees import lock_repository, public_fee_state, save_public_fees
        lock_repository(solution)
        Solution.objects.select_for_update().only("id").get(pk=solution.pk)
        base_payload, import_stats = _parse_solution_excel(
            uploaded, user, _is_product_order_type(_solution_order_type(solution)),
            _solution_import_base_payload(solution, user), media_tracker, import_mode=import_mode,
        )
        if import_stats.pop("auxiliary_fees_imported", False):
            raw_revision = request.POST.get("auxiliary_fees_revision", "0")
            try:
                fee_revision = int(raw_revision)
            except (TypeError, ValueError):
                raise ApiError("请读取最新辅助费用后再导入", 422, "INVALID_FEE_REVISION")
            save_public_fees(request, solution, base_payload["auxiliaryFees"], fee_revision, user)
        fee_state = public_fee_state(solution)
        if fee_state["revision"]:
            base_payload.pop("auxiliaryFees", None)
        draft = SolutionWorkingDraft.objects.select_for_update().filter(solution=solution, user=user).first()
        check_draft_revision(draft, request.POST.get("_draft_revision"))
        if draft:
            previous_payload = deepcopy(draft.payload) if isinstance(draft.payload, dict) else {}
            draft.payload = base_payload
            draft.updated_by = user
            draft.is_shared = False
            draft.revision += 1
            draft.save(update_fields=["payload", "updated_by", "is_shared", "revision", "updated_at"])
        else:
            draft = SolutionWorkingDraft.objects.create(
                solution=solution,
                user=user,
                updated_by=user,
                is_shared=False,
                payload=base_payload,
            )
        audit(
            request,
            object_type="solution",
            object_id=solution.id,
            action="import_excel",
            after={"temp_created_ids": import_stats["temp_created_ids"], "filename": _excel_text(uploaded.name, 200), **{
                key: value for key, value in import_stats.items() if key.endswith("_count")
            }},
            summary=f"导入方案 Excel {uploaded.name}",
        )
    media_tracker.commit(previous_payload, base_payload, draft.id)

    return ok({"payload": base_payload, "revision": draft_revision(draft), "public_auxiliary_fees": fee_state, **import_stats}, "方案 Excel 已导入工作草稿")


def _parse_solution_excel(
    uploaded,
    user,
    is_product_business,
    base_payload,
    media_tracker,
    *,
    import_mode="match",
):
    """Build the same editable payload for solution drafts and solution templates."""
    import_mode = str(import_mode or "match").strip().lower()
    if import_mode not in {"match", "direct"}:
        raise ApiError("方案 Excel 导入模式无效", 422, "VALIDATION_ERROR")
    if import_mode == "direct" and not can_use_direct_solution_import(user):
        raise ApiError("无权使用方案 Excel 直接录入模式", 403, "FORBIDDEN")
    direct_mode = import_mode == "direct"
    if not uploaded:
        raise ApiError("请选择要导入的 Excel 文件", 422, "VALIDATION_ERROR")
    if uploaded.size > 200 * 1024 * 1024:
        raise ApiError("Excel 文件不能超过 200MB", 422, "FILE_TOO_LARGE")
    suffix = Path(str(uploaded.name or "")).suffix.lower()
    if suffix != ".xlsx":
        raise ApiError("当前仅支持 .xlsx 文件，请使用标准 Excel 模板", 422, "UNSUPPORTED_FILE_TYPE")

    from openpyxl import load_workbook
    from openpyxl.utils.exceptions import InvalidFileException
    from zipfile import BadZipFile

    try:
        uploaded.seek(0)
        excel_content = uploaded.read()
        package_cell_images = _excel_package_cell_images(excel_content)
        # Normal worksheet mode is required to retain embedded images. The
        # The upload has a bounded size, so the extra workbook memory is
        # bounded and unresolved rows can carry their image into temp-product
        # creation.
        workbook = load_workbook(io.BytesIO(excel_content), read_only=False, data_only=True)
    except (BadZipFile, InvalidFileException, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        raise ApiError("Excel 文件无法读取，请使用 .xlsx 格式的标准模板", 422, "INVALID_EXCEL") from exc

    product_aliases = {
        "name": {"产品名称", "商品名称", "设备名称", "商品", "产品", "名称"},
        "kingdee_code": {"金蝶代码"},
        "parameter": {"参数"},
        "model": {"型号", "产品型号"},
        "brand": {"品牌"},
        "unit": {"单位", "数量单位"},
        "image": {"图片"},
        "product_attribute": {"产品属性"},
        "classroom": {"教室", "教室名称"},
        "classroom_count": {"教室数", "教室数量", "涉及教室数"},
        "quantity": {"数量", "单间数量", "产品数量"},
        "total_quantity": {"总数量"},
        "a1": {"a1单价", "a1合计", "a1价格"},
        "a0": {"a0单价", "a0价格"},
        "bom": {"bom单价", "bom价", "bom价格"},
        "recommended": {"推荐出厂价", "经销商单价", "推荐价"},
        "actual": {"实际出厂价", "业务员报价", "报价单价"},
        "sales_margin": {"业务员毛利率"},
        "dealer_margin": {"经销商毛利率"},
        "dealer_bid": {"经销商拟中标价", "拟中标价"},
        "budget_margin": {"预算审计余量"},
        "budget": {"拟预算价"},
        "adjustment": {"尾差调整"},
        "cost_subtotal": {"成本小计", "成本合计"},
        "subtotal": {"方案小计", "中标小计", "报价总价"},
        "remark": {"备注", "说明"},
        "option_details": {"选购详情", "选配详情"},
        "customization": {"定制内容", "定制属性", "定制"},
    }
    project_sheets = _excel_project_sheet_rows(workbook, package_cell_images) if not is_product_business else None
    project_classroom_configs = (
        _excel_project_classroom_configs(workbook, project_sheets)
        if project_sheets else {}
    )
    product_sheet = None if project_sheets else _excel_sheet_rows(workbook, product_aliases, "产品清单")
    if not project_sheets and not product_sheet:
        message = (
            "Excel 中没有符合项目销售格式的教室工作表"
            if not is_product_business else
            "Excel 中缺少“产品清单”工作表或表头"
        )
        raise ApiError(message, 422, "INVALID_EXCEL")
    classroom_aliases = {
        "classroom_name": {"教室名称", "教室"},
        "classroom_count": {"教室数量", "教室数", "数量"},
        "classroom_numbers": {"教室号", "教室编号"},
    }
    classroom_sheet = None if project_sheets else _excel_sheet_rows(workbook, classroom_aliases, "教室清单")
    if not is_product_business and not project_sheets and not classroom_sheet:
        raise ApiError("项目销售方案必须同时提供“教室清单”工作表", 422, "INVALID_EXCEL")

    parsed_entries = []
    project_room_categories = {}
    project_deleted_fixed_items = {}
    if project_sheets:
        for sheet in project_sheets:
            parsed_entries.extend(sheet["entries"])
            project_room_categories[sheet["classroom"]] = sheet["categories"]
            project_deleted_fixed_items[sheet["classroom"]] = sheet["deleted_fixed_items"]
    else:
        product_sheet_object, product_rows, product_header, product_header_index = product_sheet
        embedded_images = _excel_sheet_embedded_images(product_sheet_object, package_cell_images)
        header_row = tuple(
            product_sheet_object.cell(row=product_header_index + 1, column=column).value
            for column in range(1, product_sheet_object.max_column + 1)
        )
        customization_image_columns = _excel_customization_image_columns(header_row)
        for source_row, raw_row in enumerate(product_rows, 1):
            if not raw_row or not any(value not in (None, "") for value in raw_row):
                continue
            name = _excel_text(_excel_cell(raw_row, product_header, "name"), 200)
            if not name or _excel_normalize(name) in {"合计", "总计"}:
                continue
            excel_row_number = product_header_index + source_row + 1
            image_column = product_header.get("image")
            parsed_entries.append({
                "row": raw_row,
                "header": product_header,
                "classroom": "",
                "classroom_count": None,
                "category": None,
                "fixed_key": None,
                "source_row": source_row,
                "excel_row_number": excel_row_number,
                "source_sheet": product_sheet_object.title,
                "embedded_image": (
                    embedded_images.get((excel_row_number, image_column + 1))
                    if image_column is not None else (
                        None if customization_image_columns else embedded_images.get(excel_row_number)
                    )
                ),
                "customization_images": [
                    {
                        "column": column_index,
                        "value": raw_row[column_index] if column_index < len(raw_row) else None,
                        "image": embedded_images.get((excel_row_number, column_index + 1)),
                    }
                    for column_index in customization_image_columns
                ],
            })
    if len(parsed_entries) > 5000:
        raise ApiError("单个方案最多导入 5000 条产品", 422, "VALIDATION_ERROR")
    if not parsed_entries and not project_sheets:
        raise ApiError("Excel 中没有可导入的产品行", 422, "VALIDATION_ERROR")

    direct_reference_prices = _excel_direct_reference_prices(parsed_entries) if direct_mode else {}
    if direct_mode:
        # Direct rows retain their Excel identity. Reference prices use exact
        # codes; no name/model catalogue binding occurs.
        products = []
        visible_temp_products = []
    else:
        # All three import endpoints call the parser inside their save
        # transaction. Serialize imports by this owner before reading temp
        # products, so concurrent uploads cannot create duplicate fingerprints.
        AppUser.objects.select_for_update().only("id").get(pk=user.pk)
        products = list(Product.objects.filter(is_deleted=False).select_related(
            "category", "category__parent", "category__parent__parent", "category__parent__parent__parent", "mall_catalog",
        ).prefetch_related("media", "attributes"))
        temp_product_query = TempProduct.objects.filter(converted=False).exclude(
            conversion_status="converted",
        ).select_related(
            "created_by", "conversion_requested_by", "conversion_reviewed_by",
            "target_category", "target_category__parent", "target_category__parent__parent", "target_category__parent__parent__parent",
        )
        if not can_access_all_temp_products(user):
            temp_product_query = temp_product_query.filter(created_by=user)
        visible_temp_products = list(temp_product_query)
    optional_temp_product_map = temp_product_optional_product_map(visible_temp_products)
    # Imported copies are resolved by full fingerprint, rather than competing
    # with maintained catalogue entries merely because they share a name.
    matcher = ImportProductMatcher(products, [item for item in visible_temp_products if not item.import_fingerprint])

    def first_number(entry, *fields):
        for field in fields:
            value = _excel_decimal(_excel_cell(entry["row"], entry["header"], field))
            if value is not None:
                return value
        return None

    imported_items = []
    unmatched = []
    ambiguous = []
    parameter_unmatched = []
    matched_count = 0
    name_matched_count = 0
    model_matched_count = 0
    temp_reused_count = 0
    a1_matched_count = 0
    from .solution_a1_prices import can_edit_a1
    a1_allowed = can_edit_a1(user)
    a1_ignored_count = 0
    for index, entry in enumerate(parsed_entries):
        raw_row = entry["row"]
        row_header = entry["header"]
        original_name = _excel_text(_excel_cell(raw_row, row_header, "name"), 200)
        kingdee_code = _excel_text(_excel_cell(raw_row, row_header, "kingdee_code"))
        model = _excel_text(_excel_cell(raw_row, row_header, "model"), 200)
        fixed_key = entry.get("fixed_key")
        candidates, match_source, match_method = (
            ([], None, None) if fixed_key or direct_mode
            else matcher.match(original_name, model)
        )
        product = candidates[0] if len(candidates) == 1 and match_source == "product" else None
        temp_product = candidates[0] if len(candidates) == 1 and match_source == "temp" else None
        catalogue_item = product or temp_product
        status = "fixed" if fixed_key else (
            "direct" if direct_mode else
            ("matched" if catalogue_item else ("ambiguous" if len(candidates) > 1 else "unmatched"))
        )
        if status == "matched":
            matched_count += 1
            name_matched_count += int(match_method == "name")
            model_matched_count += int(match_method == "model")
            temp_reused_count += int(temp_product is not None)
        if status == "unmatched":
            unmatched.append({
                "sheet": entry.get("source_sheet") or "",
                "row": entry.get("source_row") or index + 1,
                "name": original_name,
                "model": model,
                "reason": "name_not_found_and_no_model" if not model else "name_and_model_not_found",
            })
        elif status == "ambiguous":
            ambiguous.append({
                "sheet": entry.get("source_sheet") or "",
                "row": entry.get("source_row") or index + 1,
                "name": original_name,
                "model": model,
                "candidate_count": len(candidates),
            })

        if product:
            snapshot = product_out(product, False, show_sensitive=False)
        elif temp_product:
            snapshot = temp_product_out(
                temp_product,
                optional_product_map=optional_temp_product_map,
            )
            snapshot["temp_product_id"] = temp_product.id
            snapshot["temp_product_type"] = temp_product.product_type
        else:
            snapshot = {}
        snapshot.update({
            "name": catalogue_item.name if catalogue_item else original_name,
            "full_name": (catalogue_item.full_name if catalogue_item else original_name),
            "model": catalogue_item.model if catalogue_item else (model or ("定制" if fixed_key else "")),
            "brand": catalogue_item.brand if catalogue_item else (_excel_text(_excel_cell(raw_row, row_header, "brand"), 100) or ("定制" if fixed_key else "")),
            "unit": catalogue_item.unit if catalogue_item else (_excel_text(_excel_cell(raw_row, row_header, "unit"), 32) or ("项" if fixed_key else "台")),
            "import_source": "excel",
            "import_original_name": original_name,
            "import_match_status": status,
            "import_match_method": match_method,
            "import_unmatched": status not in {"matched", "fixed", "direct"},
            "import_direct": direct_mode,
        })
        if kingdee_code and (direct_mode or not catalogue_item):
            snapshot["kingdee_code"] = kingdee_code
        if status in {"unmatched", "ambiguous"}:
            snapshot["import_auto_temp_reason"] = "multiple_candidates" if status == "ambiguous" else "no_unique_match"
            snapshot["import_candidate_count"] = len(candidates)
        if entry.get("category"):
            snapshot["classroom_category"] = classroom_item_category(
                {**snapshot, "classroom_category": entry["category"]}, original_name,
            )
        if fixed_key:
            snapshot["classroom_fixed_item"] = fixed_key
            snapshot["manual_pricing"] = True
        parameter = _excel_text(_excel_cell(raw_row, row_header, "parameter"), 10000)
        if fixed_key:
            # An imported fixed row is still user-authored. Preserve even an
            # intentionally empty parameter; the built-in wording is only the
            # fallback for rows created from scratch inside the solution.
            snapshot["project_parameter"] = parameter
        elif parameter and not catalogue_item:
            snapshot["archive_parameters"] = [{
                "scheme": parameter,
                "tender": parameter,
                "bid": parameter,
            }]
        elif parameter and catalogue_item:
            parameter_match_type = _catalogue_parameter_match_type(catalogue_item, parameter)
            if parameter_match_type is None:
                snapshot["import_parameter_unmatched"] = True
                snapshot["import_original_parameter"] = parameter
                parameter_unmatched.append({
                    "sheet": entry.get("source_sheet") or "",
                    "row": entry.get("source_row") or index + 1,
                    "name": original_name,
                    "model": model,
                })
            else:
                snapshot["import_parameter_resolution"] = {
                    "version": 2,
                    "source": "item_selection",
                    "selected_items": _split_excel_parameter_items(parameter),
                    "compared_parameter_type": parameter_match_type,
                    "excel_parameter": parameter,
                }
        if not catalogue_item and not fixed_key:
            imported_image = _excel_project_import_image(entry, media_tracker)
            if imported_image:
                snapshot["image_url"] = imported_image
                snapshot["image_urls"] = [imported_image]
        excel_a1 = first_number(entry, "a1")
        direct_admin_prices = {}
        if direct_mode:
            for field, column in (("a0_unit_price", "a0"), ("bom_unit_price", "bom")):
                text = _excel_text(_excel_cell(raw_row, row_header, column))
                if text:
                    if not can_manage(user):
                        raise ApiError("无权导入 A0/BOM 单价", 403, "PRICE_FIELD_FORBIDDEN")
                    from .project_product_prices import parse_number
                    direct_admin_prices[field] = parse_number(text, "A0/BOM 单价")
        reference_prices = direct_reference_prices.get(kingdee_code) if direct_mode else None
        matched_a1 = (
            reference_prices
            if direct_mode and (not a1_allowed or not _excel_text(_excel_cell(raw_row, row_header, "a1")))
            else None
        )
        if matched_a1 and matched_a1["prices"]["a1_price"] is None:
            matched_a1 = None
        excel_recommended = first_number(entry, "recommended")
        excel_actual = first_number(entry, "actual")
        actual = excel_actual
        dealer_bid = first_number(entry, "dealer_bid")
        budget_input = first_number(entry, "budget")
        excel_budget_margin = first_number(entry, "budget_margin")
        budget_margin = excel_budget_margin
        adjustment = first_number(entry, "adjustment")
        excel_dealer_margin = first_number(entry, "dealer_margin")
        dealer_margin = excel_dealer_margin

        # Catalogue entries supply cost and reference prices. The salesperson
        # quote belongs to this solution: retain an Excel quote (including 0)
        # and use the catalogue default only when that quote is omitted.
        if catalogue_item:
            archive_a1 = _excel_decimal(getattr(catalogue_item, "a1_price", None))
            if archive_a1 is None:
                archive_a1 = _excel_decimal(getattr(catalogue_item, "cost_price", None))
            archive_salesperson = _excel_decimal(getattr(catalogue_item, "salesperson_price", None))
            if archive_salesperson is None:
                archive_salesperson = archive_a1
            archive_recommended = _excel_decimal(getattr(catalogue_item, "dealer_price", None))
            if archive_recommended is None:
                archive_recommended = _excel_decimal(getattr(catalogue_item, "guide_price", None))
            a1 = archive_a1
            actual = excel_actual if excel_actual is not None else archive_salesperson
            recommended = archive_recommended
        else:
            a1 = matched_a1["prices"]["a1_price"] if matched_a1 else (excel_a1 if a1_allowed else None)
            archive_salesperson = None
            recommended = excel_recommended
        if not a1_allowed and excel_a1 is not None and excel_a1 != a1:
            a1_ignored_count += 1
        quantity = _excel_quantity(
            _excel_cell(raw_row, row_header, "quantity"),
            default=_excel_quantity(_excel_cell(raw_row, row_header, "total_quantity"), 1),
        )
        # Keep omitted user-entered values as null.  The editor can then show
        # an empty input instead of silently inventing a quote from another
        # column.  Formula-derived values are calculated by the normal quote
        # helpers after the user chooses an anchor value.
        bid = dealer_bid
        budget = budget_input
        if not is_product_business and not direct_mode:
            # Each pricing pair has one anchor.  A directly entered price wins
            # over an uploaded rate; when only a rate is present, derive the
            # price from the preceding anchor.  This prevents contradictory
            # price/rate cells from being imported as-is.
            if bid is not None:
                if actual is not None and bid > 0:
                    dealer_margin = ((bid - actual) / bid * Decimal("100")).quantize(Decimal("0.0001"))
            elif dealer_margin is not None and actual is not None and dealer_margin < 100:
                bid = actual / (Decimal("1") - dealer_margin / Decimal("100"))
            if budget is not None:
                if bid is not None and budget > 0:
                    budget_margin = ((budget - bid) / budget * Decimal("100")).quantize(Decimal("0.0001"))
            elif budget_margin is not None and bid is not None and budget_margin < 100:
                budget = bid / (Decimal("1") - budget_margin / Decimal("100"))
        snapshot["guide_price"] = (
            float(_excel_decimal(getattr(catalogue_item, "guide_price", None)))
            if catalogue_item and _excel_decimal(getattr(catalogue_item, "guide_price", None)) is not None
            else (float(recommended) if recommended is not None else None)
        )
        snapshot["a1_price"] = float(a1) if a1 is not None else None
        snapshot["salesperson_price"] = (
            float(archive_salesperson) if archive_salesperson is not None else None
        )
        snapshot["dealer_price"] = float(recommended) if recommended is not None else None
        snapshot["_excel_import"] = {
            "matched": status == "matched",
            "source_sheet": entry.get("source_sheet") or "",
            "source_row": entry.get("source_row") or index + 1,
            "provided_fields": [
                field for field, value in (
                    ("a1", excel_a1), ("recommended", excel_recommended),
                    ("actual", excel_actual), ("dealer_margin", excel_dealer_margin),
                    ("dealer_bid", dealer_bid), ("budget_margin", excel_budget_margin),
                    ("budget", budget_input),
                ) if value is not None
            ],
            "catalogue_price_source": "temp_product" if temp_product else ("product_archive" if product else "excel"),
        }
        if matched_a1:
            a1_matched_count += 1
            snapshot["_excel_import"]["provided_fields"].append("a1")
            snapshot["_excel_import"]["a1_price_source"] = matched_a1["source"]
        if reference_prices:
            from .price_lookup import ROW_FIELDS, SOURCE_KEY, signed_source
            snapshot[SOURCE_KEY] = {
                field: signed_source(reference_prices["source"], field, reference_prices["prices"][key])
                for field, key in ROW_FIELDS.items()
                if reference_prices["prices"].get(key) is not None and (field != "a1_unit_price" or matched_a1)
                and field not in direct_admin_prices
            }
        option_details = _excel_text(_excel_cell(raw_row, row_header, "option_details"), 2000)
        if option_details:
            snapshot["option_summary"] = option_details
        product_attribute = _excel_text(_excel_cell(raw_row, row_header, "product_attribute"), 200)
        if product_attribute:
            snapshot["product_attribute"] = product_attribute
        customization = _excel_text(_excel_cell(raw_row, row_header, "customization"), 2000)
        if _excel_normalize(customization) in {"无", "否", "未定制", "不定制"}:
            customization = ""
        customization_images = _excel_import_customization_images(entry, media_tracker)
        if customization or customization_images:
            snapshot["quote_customization"] = {
                "enabled": True,
                "content": customization,
                "attachments": customization_images,
            }
        pricing_overrides = {}
        if not is_product_business and dealer_bid is not None:
            pricing_overrides["proposed_bid_unit_price"] = float(dealer_bid)
        if budget_input is not None:
            pricing_overrides["proposed_budget_unit_price"] = float(budget)
        if pricing_overrides:
            snapshot["pricing_overrides"] = pricing_overrides
        classroom = entry.get("classroom") or _excel_text(_excel_cell(raw_row, row_header, "classroom"), 100)
        classroom = classroom or "默认教室"
        imported_items.append({
            "id": f"import-{uuid.uuid4().hex}",
            "product_id": product.id if product else None,
            "product_name": snapshot["name"],
            "snapshot_json": snapshot,
            "quantity": quantity,
            "unit_price": float(recommended) if recommended is not None else None,
            "discount": 1,
            "cost_price": float(a1) if a1 is not None else None,
            "a1_unit_price": float(a1) if a1 is not None else None,
            **({field: (str(reference_prices["prices"][key]) if reference_prices["prices"][key] is not None else None)
                for field, key in (("a0_unit_price", "a0_price"), ("bom_unit_price", "bom_price"))}
               if reference_prices else {}),
            **{field: str(value) for field, value in direct_admin_prices.items()},
            "dealer_unit_price": float(recommended) if recommended is not None else None,
            "actual_factory_unit_price": float(actual) if actual is not None else None,
            "dealer_margin_rate": float(dealer_margin) if dealer_margin is not None else None,
            "budget_audit_margin_rate": float(budget_margin) if budget_margin is not None else None,
            "bid_unit_price": float(bid) if bid is not None else None,
            "bid_adjustment": float(adjustment or Decimal("0")),
            "remark": _excel_text(_excel_cell(raw_row, row_header, "remark"), 2000),
            "sort_order": index,
            "classroom_type": classroom,
            "lineage_key": str(uuid.uuid4()),
        })

    temp_created_ids, generated_temp_reused = link_import_temp_products(imported_items, user) if not direct_mode else ([], 0)
    auto_temp_count = len(unmatched) + len(ambiguous)
    matched_count += auto_temp_count
    temp_reused_count += generated_temp_reused

    room_counts = {}
    room_numbers = {}
    if project_sheets:
        room_counts = {
            sheet["classroom"]: project_classroom_configs.get(sheet["classroom"], {}).get("count", 1)
            for sheet in project_sheets
        }
        room_numbers = {
            name: _normalize_classroom_numbers(
                project_classroom_configs.get(name, {}).get("numbers"),
                count,
            )
            for name, count in room_counts.items()
        }
    elif classroom_sheet:
        _, classroom_rows, classroom_header, _ = classroom_sheet
        for raw_row in classroom_rows:
            if not raw_row or not any(value not in (None, "") for value in raw_row):
                continue
            name = _excel_text(_excel_cell(raw_row, classroom_header, "classroom_name"), 100)
            if not name or _excel_normalize(name) in {"合计", "总计"}:
                continue
            count = _excel_int(_excel_cell(raw_row, classroom_header, "classroom_count"), 1)
            room_counts[name] = count
            room_numbers[name] = _normalize_classroom_numbers(
                _excel_cell(raw_row, classroom_header, "classroom_numbers"),
                count,
            )
    if not is_product_business:
        for entry, raw_item in zip(parsed_entries, imported_items):
            room = raw_item["classroom_type"] or "默认教室"
            room_count = entry.get("classroom_count")
            if room_count is None:
                room_count = _excel_int(_excel_cell(entry["row"], entry["header"], "classroom_count"), 1)
            room_counts.setdefault(room, max(int(room_count or 1), 1))
            room_numbers.setdefault(room, _normalize_classroom_numbers([], room_counts[room]))
        if direct_mode:
            # Direct entry is intentionally row-preserving.  The caller chose
            # to use the workbook as the source of truth, so duplicate
            # name/model rows must remain separate instead of being merged by
            # the matching-mode convenience rule.
            merged_count = 0
        else:
            imported_items, merged_count = _merge_imported_project_equipment_items(imported_items)
    else:
        merged_count = 0
    base_payload["items"] = imported_items
    auxiliary_fees_imported = False
    if not is_product_business:
        from .solution_auxiliary_excel import read_auxiliary_fee_sheet

        imported_fees = read_auxiliary_fee_sheet(workbook)
        if imported_fees is not None:
            base_payload["auxiliaryFees"] = imported_fees
            auxiliary_fees_imported = True
    if direct_mode:
        apply_direct_import_payload_defaults(base_payload, is_product_business=is_product_business)
    base_payload["roomCounts"] = room_counts if not is_product_business else {}
    base_payload["roomNumbers"] = room_numbers if not is_product_business else {}
    base_payload["roomDesignDocuments"] = {
        name: documents for name, documents in (base_payload.get("roomDesignDocuments") or {}).items()
        if name in room_counts
    } if not is_product_business else {}
    base_payload["roomWordAttachments"] = {
        name: files for name, files in (base_payload.get("roomWordAttachments") or {}).items()
        if name == "未分组"
    } if is_product_business else {
        name: files for name, files in (base_payload.get("roomWordAttachments") or {}).items()
        if name in room_counts
    }
    base_payload["roomDiscounts"] = {
        name: (base_payload.get("roomDiscounts") or {}).get(name, 1)
        for name in room_counts
    }
    existing_names = {item["classroom_type"] for item in imported_items if item.get("classroom_type")}
    base_payload["extraClassrooms"] = [{"name": name} for name in room_counts if name not in existing_names]
    if project_sheets:
        base_payload["roomCategoryConfigs"] = project_room_categories
        base_payload["roomDeletedFixedItems"] = project_deleted_fixed_items
    base_payload["importedAt"] = timezone.now().isoformat()
    base_payload["importSource"] = _excel_text(uploaded.name, 200)
    base_payload["importMode"] = import_mode
    from .solution_admin_prices import normalize_payload_prices
    # These rows are built entirely on the server. Preserve reference A0/BOM
    # for non-admin importers while the response still hides private fields.
    normalize_payload_prices(base_payload, user, previous_rows=deepcopy(imported_items))
    return base_payload, {
        "auxiliary_fees_imported": auxiliary_fees_imported,
        "matched_count": matched_count,
        "name_matched_count": name_matched_count,
        "model_matched_count": model_matched_count,
        "temp_created_count": len(temp_created_ids),
        "temp_reused_count": temp_reused_count,
        "auto_temp_count": auto_temp_count,
        "ambiguous_temp_count": len(ambiguous),
        "temp_created_ids": temp_created_ids,
        "a1_matched_count": a1_matched_count,
        "a1_ignored_count": a1_ignored_count,
        "unmatched_count": 0,
        "ambiguous_count": 0,
        "parameter_unmatched_count": len(parameter_unmatched),
        "merged_count": merged_count,
        "unmatched_items": [],
        "ambiguous_items": [],
        "auto_temp_items": (unmatched + ambiguous)[:100],
        "parameter_unmatched_items": parameter_unmatched[:100],
    }


@api_view
def solution_import_template(request):
    """Download the blank Excel workbook used when creating a solution."""
    method(request, "GET")
    require_permission(request, "solution.edit")
    business_type = clean_text(request.GET.get("business_type"), 20).lower()
    if business_type not in {"product", "project"}:
        raise ApiError("请选择产品销售或项目销售模板", 422, "VALIDATION_ERROR")
    import_mode = clean_text(request.GET.get("import_mode") or "match", 20).lower()
    if import_mode not in {"match", "direct"}:
        raise ApiError("方案 Excel 导入模式无效", 422, "VALIDATION_ERROR")
    user = current_user(request)
    if import_mode == "direct" and not can_use_direct_solution_import(user):
        raise ApiError("无权使用方案 Excel 直接录入模式", 403, "FORBIDDEN")

    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    workbook = Workbook()
    workbook.remove(workbook.active)
    thin = Side(style="thin", color="D9E2F0")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    title_font = Font(name="Microsoft YaHei", size=13, bold=True, color="1E3A8A")
    note_font = Font(name="Microsoft YaHei", size=10, color="64748B")
    header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="1E3A8A")
    header_fill = PatternFill("solid", fgColor="DBEAFE")

    def add_sheet(title, headers, note):
        sheet = workbook.create_sheet(title)
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        sheet.cell(row=1, column=1, value=title).font = title_font
        sheet.cell(row=1, column=1).alignment = Alignment(horizontal="left", vertical="center")
        sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=len(headers))
        sheet.cell(row=2, column=1, value=note).font = note_font
        sheet.cell(row=2, column=1).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        for column, header in enumerate(headers, 1):
            cell = sheet.cell(row=3, column=column, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            width = 14
            if header in {"产品名称", "参数", "选购详情", "定制内容", "备注"}:
                width = 24
            elif header in {"教室", "教室名称"}:
                width = 18
            elif header in {"型号", "经销商拟中标价", "实际出厂价", "业务员报价"}:
                width = 16
            sheet.column_dimensions[cell.column_letter].width = width
        sheet.freeze_panes = "A4"
        sheet.row_dimensions[1].height = 25
        sheet.row_dimensions[2].height = 30
        sheet.row_dimensions[3].height = 28
        sheet.auto_filter.ref = f"A3:{sheet.cell(row=3, column=len(headers)).coordinate}"
        return sheet

    def add_product_sheet():
        """Create the product-sales import sheet in the export-compatible layout."""
        fields = PRODUCT_SALES_DIRECT_IMPORT_FIELDS if import_mode == "direct" else PRODUCT_SALES_IMPORT_FIELDS
        headers = [label for _, label in fields]
        sheet = workbook.create_sheet("产品清单")
        sheet.sheet_view.showGridLines = False
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        title_cell = sheet.cell(row=1, column=1, value="产品清单")
        title_cell.font = Font(name="Microsoft YaHei", size=15, bold=True, color="FFFFFF")
        title_cell.fill = PatternFill("solid", fgColor="4472C4")
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        title_cell.comment = Comment(
            (
                "直接录入模式不会匹配商城商品，按表格中的名称、型号、参数、A1单价和报价直接录入；"
                "按完整金蝶代码先查产品档案，未命中再查兜底库；缺价留空，已填A1（含0）保持不变。"
                "报价总价由数量和报价单价自动计算，序号会按导入顺序重建。"
                if import_mode == "direct" else
                "导入时产品名称和型号需要与商城产品一致；报价总价由数量和报价单价自动计算，序号会按导入顺序重建。"
            ),
            "迈杰商城",
        )
        for column, header in enumerate(headers, 1):
            cell = sheet.cell(row=2, column=column, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        widths = [26, 54, 12, 11, 13, 22, 14, 16, 16, 14, 18, 28, 18] if import_mode == "direct" else [26, 54, 12, 11, 13, 16, 16, 14, 18, 28, 18]
        for column, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(column)].width = width
        for column in range(1, len(headers) + 1):
            cell = sheet.cell(row=3, column=column)
            if headers[column - 1] == "金蝶代码":
                cell.number_format = "@"
                sheet.column_dimensions[cell.column_letter].number_format = "@"
            cell.border = border
            cell.alignment = Alignment(
                horizontal="left" if column in {1, 2} else "center",
                vertical="center",
                wrap_text=column in {1, 2},
            )
        sheet.freeze_panes = "A3"
        sheet.auto_filter.ref = f"A2:{sheet.cell(row=2, column=len(headers)).coordinate}"
        sheet.row_dimensions[1].height = 28
        sheet.row_dimensions[2].height = 30
        sheet.row_dimensions[3].height = 42
        return sheet

    def add_project_sheet():
        sheet = workbook.create_sheet("教室1")
        headers = PROJECT_SALES_DIRECT_IMPORT_HEADERS if import_mode == "direct" else PROJECT_SALES_IMPORT_HEADERS
        sheet.sheet_view.showGridLines = False
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        title_cell = sheet.cell(row=1, column=1, value="教室1")
        title_cell.font = Font(name="Microsoft YaHei", size=15, bold=True, color="FFFFFF")
        title_cell.fill = PatternFill("solid", fgColor="4472C4")
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        title_cell.comment = Comment(
            (
                "直接录入模式不会匹配商城商品，按表格中的名称、型号、参数、A1单价和预算直接录入；"
                "按完整金蝶代码先查产品档案，未命中再查兜底库；缺价留空，已填A1（含0）保持不变。"
                f"复制此工作表可新增教室；{PROJECT_SALES_CLASSROOM_NAME_NOTE.removeprefix('提示：')}。"
                if import_mode == "direct" else
                f"复制此工作表可新增教室；{PROJECT_SALES_CLASSROOM_NAME_NOTE.removeprefix('提示：')}。"
            ),
            "迈杰商城",
        )
        for column, header in enumerate(headers, 1):
            cell = sheet.cell(row=2, column=column, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        category_fill = PatternFill("solid", fgColor="E5E7EB")
        child_category_fill = PatternFill("solid", fgColor="F1F3F5")

        def append_category(category, *, child=False):
            row_number = sheet.max_row + 1
            sheet.merge_cells(
                start_row=row_number, start_column=1,
                end_row=row_number, end_column=len(headers),
            )
            cell = sheet.cell(row=row_number, column=1, value=f"{category['code']}{category['name']}")
            cell.fill = child_category_fill if child else category_fill
            cell.font = Font(
                name="Microsoft YaHei", size=10 if child else 11, bold=True,
                color="374151" if child else "1F2937",
            )
            cell.alignment = Alignment(horizontal="left", vertical="center")
            cell.border = border
            sheet.row_dimensions[row_number].height = 22 if child else 24

        def append_input_row():
            row_number = sheet.max_row + 1
            for column in range(1, len(headers) + 1):
                cell = sheet.cell(row=row_number, column=column)
                if headers[column - 1] == "金蝶代码":
                    cell.number_format = "@"
                    sheet.column_dimensions[cell.column_letter].number_format = "@"
                cell.border = border
                cell.font = Font(name="Microsoft YaHei", size=10, color="1F2937")
                cell.alignment = Alignment(
                    horizontal="left" if column in {1, 2} else "center",
                    vertical="center",
                    wrap_text=column in {1, 2, 9, 10},
                )
            sheet.row_dimensions[row_number].height = 34

        for category in PROJECT_SALES_DEFAULT_CATEGORIES:
            append_category(category)
            if not category["children"]:
                append_input_row()
            for child in category["children"]:
                append_category(child, child=True)
                append_input_row()

        widths = [26, 54, 10, 9, 13, 22, 14, 14, 15, 14, 18, 28, 18] if import_mode == "direct" else [26, 54, 10, 9, 13, 14, 15, 14, 18, 28, 18]
        for column, width in enumerate(widths, 1):
            sheet.column_dimensions[sheet.cell(row=2, column=column).column_letter].width = width
        sheet.freeze_panes = "A3"
        sheet.row_dimensions[1].height = 28
        sheet.row_dimensions[2].height = 30
        sheet.auto_filter.ref = f"A2:{sheet.cell(row=2, column=len(headers)).coordinate}"
        return sheet

    def add_project_classroom_count_sheet():
        headers = ("序号", "教室名称", "教室数量", "教室号")
        sheet = workbook.create_sheet("教室列表清单")
        sheet.sheet_view.showGridLines = False
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        title_cell = sheet.cell(row=1, column=1, value="教室列表清单")
        title_cell.font = Font(name="Microsoft YaHei", size=15, bold=True, color="FFFFFF")
        title_cell.fill = PatternFill("solid", fgColor="4472C4")
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        title_cell.comment = Comment(
            "这里只维护各教室的数量和教室号；多个教室号请用顿号分隔，产品请填写在同名教室工作表中。"
            f"{PROJECT_SALES_CLASSROOM_NAME_NOTE}。",
            "迈杰商城",
        )
        for column, header in enumerate(headers, 1):
            cell = sheet.cell(row=2, column=column, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center")
        for column, value in enumerate((1, "教室1", 1, ""), 1):
            cell = sheet.cell(row=3, column=column, value=value)
            cell.border = border
            cell.font = Font(name="Microsoft YaHei", size=10, color="1F2937")
            cell.alignment = Alignment(horizontal="center", vertical="center")
        sheet.column_dimensions["A"].width = 10
        sheet.column_dimensions["B"].width = 24
        sheet.column_dimensions["C"].width = 14
        sheet.column_dimensions["D"].width = 32
        sheet.freeze_panes = "A3"
        sheet.auto_filter.ref = "A2:D3"
        sheet.row_dimensions[1].height = 28
        sheet.row_dimensions[2].height = 30
        sheet.row_dimensions[3].height = 26
        return sheet

    if business_type == "product":
        add_product_sheet()
        filename = "迈杰商城-产品销售方案模板.xlsx"
    else:
        add_project_sheet()
        add_project_classroom_count_sheet()
        filename = "迈杰商城-项目销售方案模板.xlsx"

    stream = io.BytesIO()
    workbook.save(stream)
    response = HttpResponse(
        stream.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        f'attachment; filename="solution-import-template.xlsx"; '
        f"filename*=UTF-8''{quote(filename, safe='')}"
    )
    return response


@api_view
def export_solution(request, solution_id):
    user = current_user(request)
    solution = _crm_visible_solutions(request, user).prefetch_related("items").filter(pk=solution_id).first()
    if _is_private_solution_workspace(solution, user):
        solution = None
    if not solution:
        raise ApiError("方案不存在或无权访问", 404, "NOT_FOUND")
    require_permission(request, "solution.export")
    draft_payload = None
    if request.GET.get("sections") and str(request.GET.get("use_working_draft") or "").lower() in {"1", "true", "yes"}:
        draft = SolutionWorkingDraft.objects.filter(solution=solution, user=user).first()
        check_draft_revision(draft, request.GET.get("_draft_revision"))
        draft_payload = draft.payload if draft and isinstance(draft.payload, dict) else None
    return _export_solution_response(request, solution, draft_payload=draft_payload)


def _export_solution_response(request, solution, *, items=None, draft_payload=None):
    """Build Excel after the caller authorizes its solution or template."""
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    # Keep the original one-sheet export available for old bookmarks and API
    # consumers. The selectable list export is activated explicitly by the
    # `sections` query parameter used by the new UI.
    if not request.GET.get("sections"):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "方案报价"
        internal = request.GET.get("export_type", "customer") == "internal"
        headers = ["教室", "教室数", "商品", "型号", "单间数量", "单位", "A1单价", "经销商单价", "中标单价", "尾差调整", "中标小计"]
        if internal:
            headers += ["A1合计", "中标毛利"]
        sheet.append([solution.opportunity.customer_name, solution.name])
        sheet.append(headers)
        for item in solution.items.all():
            snapshot = item.snapshot_json or {}
            classroom_count = _classroom_count(solution, item.classroom_type)
            line_subtotal = (item.subtotal or 0) * classroom_count + (item.bid_adjustment or 0)
            row = [
                item.classroom_type, classroom_count, _solution_item_export_product_name(item), snapshot.get("model", ""),
                item.quantity, snapshot.get("unit", ""), float(item.a1_unit_price or item.cost_price or 0),
                float(item.dealer_unit_price or 0), float(item.bid_unit_price or 0),
                float(item.bid_adjustment or 0), float(line_subtotal),
            ]
            if internal:
                a1_total = (item.a1_unit_price or item.cost_price or 0) * item.quantity * classroom_count
                row += [float(a1_total), float(line_subtotal - a1_total)]
            sheet.append(row)
        sheet.append(["合计", float(solution.total_amount or 0)])
        stream = io.BytesIO()
        workbook.save(stream)
        response = HttpResponse(stream.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="solution-{solution.id}.xlsx"'
        return response

    def query_values(key):
        values = [str(value).strip() for value in request.GET.getlist(key) if str(value).strip()]
        if len(values) == 1 and "," in values[0]:
            values = [value.strip() for value in values[0].split(",") if value.strip()]
        return values

    raw_sections = {
        value.strip().lower()
        for value in str(request.GET.get("sections") or "").split(",")
        if value.strip()
    }
    sections = set()
    if raw_sections & {"products", "product", "product_list", "产品", "产品清单"}:
        sections.add("products")
    if raw_sections & {"classrooms", "classroom", "classroom_list", "rooms", "教室", "教室清单"}:
        sections.add("classrooms")
    if not sections:
        raise ApiError("至少选择一项导出内容", 422, "VALIDATION_ERROR")

    is_product_business = _is_product_order_type(_solution_order_type(solution))
    product_field_mode = "full"
    if is_product_business:
        requested_product_field_mode = str(request.GET.get("product_field_mode") or "").strip().lower()
        # Keep old API consumers that still send product_fields on the full
        # export path, while the current UI explicitly sends the selected
        # minimal/full mode.
        product_field_mode = requested_product_field_mode or (
            "full" if "product_fields" in request.GET else "minimal"
        )
        if product_field_mode not in {"minimal", "full"}:
            raise ApiError(
                "产品销售导出字段只能选择最小字段（仅业务员报价）或完整字段（含成本价）",
                422,
                "VALIDATION_ERROR",
            )
    if is_product_business:
        sections.discard("classrooms")
    else:
        # The dedicated project-sales branch below exports one worksheet per
        # classroom; section and field selectors are intentionally ignored.
        sections = {"products", "classrooms"}
    if not sections:
        raise ApiError("产品销售方案没有可导出的教室清单", 422, "VALIDATION_ERROR")

    # Project-sales exports always contain the complete classroom workbook.
    # Keep the legacy row/scope filters only for product-sales API consumers.
    selected_classrooms = set(query_values("classroom")) if is_product_business else set()
    item_ids_param = request.GET.get("item_ids") if is_product_business else None
    selected_item_ids = None
    if item_ids_param is not None:
        selected_item_ids = set()
        for value in query_values("item_ids"):
            try:
                selected_item_ids.add(int(value))
            except (TypeError, ValueError):
                continue

    persistent_solution = solution
    if items is None:
        items = list(solution.items.all().order_by("sort_order", "id"))

    # The editor keeps unsaved changes in a per-user working draft. When the
    # new UI explicitly asks for the current workspace, project those rows into
    # lightweight objects for export without mutating the persisted version.
    if draft_payload is not None:
        raw_draft_items = draft_payload.get("items") if draft_payload else None
        if isinstance(raw_draft_items, list):
            product_ids = set()
            for row in raw_draft_items:
                try:
                    if isinstance(row, dict) and row.get("product_id"):
                        product_ids.add(int(row["product_id"]))
                except (TypeError, ValueError):
                    continue
            products = {
                product.id: product
                for product in Product.objects.filter(id__in=product_ids, is_deleted=False)
            }
            projected_items = []
            for index, row in enumerate(raw_draft_items):
                if not isinstance(row, dict):
                    continue
                product_id = None
                try:
                    product_id = int(row.get("product_id")) if row.get("product_id") else None
                except (TypeError, ValueError):
                    product_id = None
                projected_items.append(SimpleNamespace(
                    id=row.get("id", f"draft-{index}"),
                    lineage_key=row.get("lineage_key") or row.get("lineageKey") or f"draft-{index}",
                    product_id=product_id,
                    product=products.get(product_id),
                    snapshot_json=row.get("snapshot_json") if isinstance(row.get("snapshot_json"), dict) else {},
                    quantity=row.get("quantity") or 0,
                    unit_price=row.get("unit_price"),
                    discount=row.get("discount"),
                    cost_price=row.get("cost_price"),
                    a1_unit_price=row.get("a1_unit_price"),
                    dealer_unit_price=row.get("dealer_unit_price"),
                    actual_factory_unit_price=row.get("actual_factory_unit_price"),
                    dealer_margin_rate=row.get("dealer_margin_rate") or 0,
                    budget_audit_margin_rate=row.get("budget_audit_margin_rate") or 0,
                    bid_unit_price=row.get("bid_unit_price"),
                    bid_adjustment=row.get("bid_adjustment") or 0,
                    remark=row.get("remark") or "",
                    sort_order=row.get("sort_order", index),
                    classroom_type=row.get("classroom_type") or "未分组",
                ))
            items = projected_items
            draft_room_counts = draft_payload.get("roomCounts") if isinstance(draft_payload.get("roomCounts"), dict) else {}
            draft_room_numbers = draft_payload.get("roomNumbers") if isinstance(draft_payload.get("roomNumbers"), dict) else {}
            draft_room_categories = (
                draft_payload.get("roomCategoryConfigs")
                if isinstance(draft_payload.get("roomCategoryConfigs"), dict)
                else {}
            )
            draft_deleted_fixed_items = (
                draft_payload.get("roomDeletedFixedItems")
                if isinstance(draft_payload.get("roomDeletedFixedItems"), dict)
                else {}
            )
            persisted_configs = (
                persistent_solution.classroom_configs
                if isinstance(persistent_solution.classroom_configs, dict)
                else {}
            )
            draft_classroom_names = []
            for source in (draft_room_counts, draft_room_numbers, draft_room_categories, draft_deleted_fixed_items):
                for raw_name in source:
                    name = str(raw_name).strip()
                    if name and name not in draft_classroom_names:
                        draft_classroom_names.append(name)
            extra_classrooms = draft_payload.get("extraClassrooms")
            if isinstance(extra_classrooms, list):
                for row in extra_classrooms:
                    raw_name = row.get("name") if isinstance(row, dict) else row
                    name = str(raw_name or "").strip()
                    if name and name not in draft_classroom_names:
                        draft_classroom_names.append(name)
            for item in items:
                name = item.classroom_type or "未分组"
                if name not in draft_classroom_names:
                    draft_classroom_names.append(name)
            draft_classroom_configs = {}
            for name in draft_classroom_names:
                persisted = persisted_configs.get(name)
                config = deepcopy(persisted) if isinstance(persisted, dict) else {}
                config["count"] = draft_room_counts.get(name, config.get("count", 1))
                config["numbers"] = _normalize_classroom_numbers(
                    draft_room_numbers.get(name, config.get("numbers")),
                    config["count"],
                )
                if isinstance(draft_room_categories.get(name), list):
                    config["categories"] = deepcopy(draft_room_categories[name])
                if isinstance(draft_deleted_fixed_items.get(name), list):
                    config["deleted_fixed_items"] = deepcopy(draft_deleted_fixed_items[name])
                draft_classroom_configs[name] = config
            solution = SimpleNamespace(
                id=persistent_solution.id,
                name=str(draft_payload.get("name") or persistent_solution.name),
                opportunity=persistent_solution.opportunity,
                classroom_configs=draft_classroom_configs,
                quote_units=draft_payload.get(
                    "quoteUnits",
                    draft_payload.get("quote_units", persistent_solution.quote_units),
                ),
                auxiliary_fees=persistent_solution.auxiliary_fees,
            )
    # Keep the unfiltered workspace rows for fee allocation. A caller may
    # select a subset of classrooms/rows for display, but the configured fee
    # amount still belongs to the complete solution workspace.
    fee_items = list(items)
    if selected_item_ids is not None:
        items = [item for item in items if item.id in selected_item_ids]
    if selected_classrooms:
        items = [item for item in items if (item.classroom_type or "未分组") in selected_classrooms]

    if is_product_business:
        children_by_bundle = {}
        for item in items:
            snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
            bundle_key = str(snapshot.get("option_bundle_key") or "")
            if snapshot.get("option_component") and bundle_key:
                children_by_bundle.setdefault(bundle_key, []).append(item)
        ordered_items = []
        for item in items:
            snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
            if snapshot.get("option_component"):
                continue
            ordered_items.append(item)
            bundle_key = str(snapshot.get("option_bundle_key") or "")
            if bundle_key:
                ordered_items.extend(children_by_bundle.pop(bundle_key, []))
        for children in children_by_bundle.values():
            ordered_items.extend(children)
        items = ordered_items

    def requested_field_indices(query_key, field_keys, field_labels):
        """Resolve an optional field selection while keeping old API calls compatible."""
        if query_key not in request.GET:
            return list(range(len(field_keys)))
        requested = query_values(query_key)
        aliases = {
            str(key).strip().lower(): index
            for index, key in enumerate(field_keys)
        }
        aliases.update({
            str(label).strip().lower(): index
            for index, label in enumerate(field_labels)
        })
        selected = []
        for value in requested:
            index = aliases.get(str(value).strip().lower())
            if index is not None and index not in selected:
                selected.append(index)
        if not selected:
            raise ApiError(f"{query_key} 至少选择一个字段", 422, "VALIDATION_ERROR")
        return selected

    def decimal_value(value):
        if value is None or value == "":
            return Decimal("0")
        try:
            return Decimal(str(value))
        except (TypeError, ValueError, ArithmeticError):
            return Decimal("0")

    def money(value):
        return float(decimal_value(value).quantize(Decimal("0.01")))

    def optional_money(value):
        """Keep intentionally omitted imported price cells empty in Excel."""
        return None if value is None else money(value)

    def rate(value):
        return float(decimal_value(value).quantize(Decimal("0.01")))

    def pricing_override(item, key):
        snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
        overrides = snapshot.get("pricing_overrides")
        if not isinstance(overrides, dict):
            return None
        value = overrides.get(key)
        if value in (None, ""):
            return None
        try:
            return Decimal(str(value))
        except (TypeError, ValueError, ArithmeticError):
            return None

    def proposed_budget_unit(item):
        explicit_budget = pricing_override(item, "proposed_budget_unit_price")
        if explicit_budget is not None:
            return explicit_budget.quantize(Decimal("0.01"))
        explicit_bid = pricing_override(item, "proposed_bid_unit_price")
        bid = explicit_bid if explicit_bid is not None else decimal_value(
            item.bid_unit_price or item.dealer_unit_price or item.unit_price
        )
        margin = decimal_value(item.budget_audit_margin_rate)
        if bid <= 0 or margin >= 100:
            return bid.quantize(Decimal("0.01"))
        return (bid / (Decimal("1") - margin / Decimal("100"))).quantize(Decimal("0.01"))

    def measurement_number(value):
        if value is None or value == "":
            return Decimal("0")
        if isinstance(value, (int, float, Decimal)):
            return decimal_value(value)
        match = re.search(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
        return decimal_value(match.group(0)) if match else Decimal("0")

    def snapshot_measurement(snapshot, kind):
        snapshot = snapshot if isinstance(snapshot, dict) else {}
        containers = [
            snapshot,
            snapshot.get("archive_parameters"), snapshot.get("archiveParameters"),
            snapshot.get("parameters"), snapshot.get("product_parameters"),
            snapshot.get("productParameters"), snapshot.get("product_archive"),
            snapshot.get("productArchive"), snapshot.get("attrs"),
            snapshot.get("attributes"), snapshot.get("base_info"), snapshot.get("baseInfo"),
        ]
        names = (
            ("weight_kg", "gross_weight_kg", "net_weight_kg", "weight", "gross_weight", "grossWeight", "netWeight")
            if kind == "weight" else
            ("volume_m3", "package_volume_m3", "volume", "package_volume", "volumeM3")
        )
        normalized_names = {
            re.sub(r"[^a-z0-9]", "", name.lower())
            for name in names
        }
        for container in containers:
            if not isinstance(container, (dict, list)):
                continue
            if isinstance(container, dict):
                for name in names:
                    value = container.get(name)
                    if value is not None and value != "":
                        return measurement_number(value)
                rows = container.values()
            else:
                rows = container
            for value in rows:
                if not isinstance(value, dict):
                    continue
                key = re.sub(
                    r"[^a-z0-9]", "",
                    str(value.get("key") or value.get("name") or value.get("label") or value.get("field") or "").lower(),
                )
                if key in normalized_names:
                    return measurement_number(
                        value.get("value", value.get("text", value.get("content", value.get("val"))))
                    )
        if kind == "volume":
            for container in containers:
                if not isinstance(container, dict):
                    continue
                package_size = container.get("packageSize", container.get("package_size"))
                if not isinstance(package_size, dict):
                    continue
                value = package_size.get("volumeM3", package_size.get("volume_m3", package_size.get("volume")))
                if value is not None and value != "":
                    return measurement_number(value)
        return Decimal("0")

    auxiliary_source = _normalize_auxiliary_fees(
        getattr(solution, "auxiliary_fees", getattr(persistent_solution, "auxiliary_fees", {}))
    )
    manual_auxiliary = auxiliary_source.get("mode") == "manual"
    manual_auxiliary_total = _auxiliary_solution_total(auxiliary_source) if manual_auxiliary and is_product_business else Decimal("0")
    auxiliary_items = {
        row.get("key"): row
        for row in auxiliary_source.get("items", [])
        if isinstance(row, dict) and row.get("key")
    }
    def configured_auxiliary_unit(item, key):
        fee = auxiliary_items.get(key) or {}
        if not fee.get("enabled") or fee.get("responsibility") != "solution":
            return Decimal("0")
        pricing = auxiliary_source.get("pricing", {}).get(key) or {}
        if key == "freight":
            unit_price = auxiliary_source.get("freightUnitPrice")
            metric = snapshot_measurement(item.snapshot_json, "volume")
            multiplier = decimal_value(auxiliary_source.get("distanceKm"))
        else:
            basis = "weight" if pricing.get("basis") == "weight" else "volume"
            unit_price = pricing.get("weightUnitPrice" if basis == "weight" else "volumeUnitPrice")
            metric = snapshot_measurement(item.snapshot_json, basis)
            multiplier = decimal_value(pricing.get("floors")) if key == "upstairs" else Decimal("1")
            if key == "upstairs" and multiplier < 1:
                multiplier = Decimal("1")
        if unit_price is not None and unit_price != "":
            return max(metric * decimal_value(unit_price) * multiplier, Decimal("0"))
        return Decimal("0")

    def product_logistics_auxiliary_unit(item):
        if not is_product_business:
            return Decimal("0")
        if manual_auxiliary:
            return Decimal("0")
        return sum(
            (configured_auxiliary_unit(item, key) for key in ("freight", "unloading", "upstairs")),
            Decimal("0"),
        )

    def service_selection_unit(item, key):
        if not is_product_business:
            return Decimal("0")
        selections = auxiliary_source.get("serviceSelections")
        if not isinstance(selections, dict):
            selections = {}
        identity = str(getattr(item, "lineage_key", getattr(item, "id", "")))
        entry = selections.get(identity, {})
        if not isinstance(entry, dict):
            return Decimal("0")
        selection = entry.get(key)
        if isinstance(selection, dict):
            unit_amount = decimal_value(selection.get("unitAmount", selection.get("unit_amount")))
            if unit_amount > 0:
                return unit_amount
        product = getattr(item, "product", None)
        if product is not None:
            return max(decimal_value(getattr(product, f"{key}_fee", None)), Decimal("0"))
        snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
        return max(decimal_value(snapshot.get(f"{key}_fee", snapshot.get(f"{key}Fee"))), Decimal("0"))

    def product_service_auxiliary_unit(item):
        if manual_auxiliary:
            return Decimal("0")
        return sum(
            (
                service_selection_unit(item, key)
                for key in ("installation", "debugging")
                if auxiliary_items.get(key, {}).get("enabled")
                and auxiliary_items.get(key, {}).get("responsibility") == "solution"
            ),
            Decimal("0"),
        )

    service_auxiliary_total = sum(
        service_selection_unit(item, key) * decimal_value(item.quantity)
        for item in fee_items
        for key in ("installation", "debugging")
        if auxiliary_items.get(key, {}).get("enabled")
        and auxiliary_items.get(key, {}).get("responsibility") == "solution"
    )

    def option_summary(snapshot):
        groups = snapshot.get("option_selection") if isinstance(snapshot, dict) else None
        if not isinstance(groups, list) or not groups:
            return str((snapshot or {}).get("option_summary") or "")
        rendered_groups = []
        for group in groups:
            if not isinstance(group, dict):
                continue
            products = group.get("products") if isinstance(group.get("products"), list) else []
            labels = []
            for option in products:
                if not isinstance(option, dict):
                    continue
                label = str(option.get("label") or option.get("name") or "").strip()
                if not label:
                    continue
                quantity = decimal_value(option.get("quantity"))
                suffix = f" ×{quantity.normalize()}" if quantity > 1 else ""
                labels.append(f"{label}{suffix}")
            group_label = str(group.get("label") or "").strip()
            if labels:
                joined_labels = "、".join(labels)
                rendered_groups.append(f"{group_label}：{joined_labels}" if group_label else joined_labels)
        return "；".join(rendered_groups)

    def customization_data(snapshot):
        customization = (snapshot or {}).get("quote_customization") or (snapshot or {}).get("customization") or {}
        if not isinstance(customization, dict) or not customization.get("enabled"):
            return {}
        return customization

    def customization_content(snapshot):
        return str(customization_data(snapshot).get("content") or "").strip()

    def customization_images(snapshot):
        customization = customization_data(snapshot)
        attachments = customization.get("attachments") if isinstance(customization.get("attachments"), list) else []
        image_extensions = {".png", ".jpg", ".jpeg", ".webp"}
        result = []
        for attachment in attachments:
            if not isinstance(attachment, dict) or not attachment.get("url"):
                continue
            source_names = (attachment.get("name"), attachment.get("url"))
            if any(
                Path(str(value or "").split("?", 1)[0].split("#", 1)[0]).suffix.lower()
                in image_extensions
                for value in source_names
            ):
                result.append(attachment)
        return result

    customization_image_count = max(
        [len(customization_images(item.snapshot_json)) for item in items] or [0]
    )
    customization_image_count = max(customization_image_count, 1)
    customization_image_headers = [
        "定制图片" if customization_image_count == 1 else f"定制图片{index}"
        for index in range(1, customization_image_count + 1)
    ]
    customization_headers = ["定制内容", *customization_image_headers]

    def customization_image_bytes(attachment):
        from urllib.parse import unquote, urlsplit

        path = unquote(urlsplit(str((attachment or {}).get("url") or "")).path)
        media_path = urlsplit(str(settings.MEDIA_URL or "")).path.rstrip("/") + "/"
        prefixes = [media_path, "/media/", "/maijie-mall-media/"]
        root = Path(settings.MEDIA_ROOT).resolve()
        for prefix in dict.fromkeys(prefixes):
            if not prefix or not path.startswith(prefix):
                continue
            candidate = (root / path[len(prefix):].lstrip("/")).resolve()
            try:
                candidate.relative_to(root)
            except ValueError:
                return None
            if candidate.is_file() and candidate.stat().st_size <= 30 * 1024 * 1024:
                return candidate.read_bytes()
        return None

    parameter_type = str(request.GET.get("parameter_type") or "scheme").strip().lower()
    parameter_labels = {"scheme": "方案参数", "tender": "招标参数", "bid": "投标参数"}
    if parameter_type not in parameter_labels:
        raise ApiError("参数类型只能选择方案参数、招标参数或投标参数", 422, "VALIDATION_ERROR")

    def archive_parameter_text(item):
        snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
        resolution = snapshot.get("import_parameter_resolution")
        if isinstance(resolution, dict) and "selected_items" in resolution:
            selected_items = resolution.get("selected_items")
            return _number_excel_parameter_text(selected_items if isinstance(selected_items, list) else [])
        rows = snapshot.get("archive_parameters", snapshot.get("archiveParameters"))
        product = getattr(item, "product", None)
        if not rows and product is not None:
            rows = getattr(product, "archive_parameters", [])
        if isinstance(rows, dict):
            rows = [rows]
        values = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            value = str(row.get(parameter_type) or "").strip()
            if value:
                values.append(value)
        return _number_excel_parameter_text(values)

    if not is_product_business:
        from openpyxl.drawing.image import Image as WorksheetImage
        from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
        from openpyxl.drawing.xdr import XDRPositiveSize2D
        from openpyxl.utils.units import pixels_to_EMU

        from .product_source import ProductSourceError, request_product_image
        from .solution_auxiliary_excel import write_auxiliary_fee_sheet

        project_field_mode = str(request.GET.get("project_field_mode") or "minimal").strip().lower()
        if project_field_mode not in {"minimal", "full"}:
            raise ApiError(
                "项目销售导出字段只能选择最小字段（仅预算价）或完整字段（含成本价）",
                422,
                "VALIDATION_ERROR",
            )
        full_project_fields = project_field_mode == "full"
        project_field_filename_suffix = "（含成本价）" if full_project_fields else "（仅预算价）"
        project_headers = [
            *(PROJECT_SALES_FULL_EXCEL_HEADERS if full_project_fields else PROJECT_SALES_EXCEL_HEADERS),
            *customization_headers,
        ]
        fixed_parameters = {
            "wiring-accessories": "设备安装、连接、系统集成过程中所需附件、线材等",
            "installation-debugging": (
                "1.包含显示设备、讲台、电脑、等设备运费及安装调试；\n"
                "2.设备接入配合管理、技术衔接、软硬件联调、中控系统接入控制、技术汇总移交及培训。"
            ),
        }
        minimal_classroom_category_columns = [
            ("equipment", "单间设备金额", "设备总金额"),
            ("furniture", "单间家具金额", "家具总金额"),
            ("environment", "单间装修金额", "装修总金额"),
            ("system-integration", "单间服务金额", "服务总金额"),
        ]

        def normalized_category_groups(raw_groups):
            return _normalize_project_classroom_categories(raw_groups)

        def item_category(item):
            return classroom_item_category(item.snapshot_json, getattr(item, "product_name", ""))

        def category_label(category):
            return f"{category.get('code') or ''}{category.get('name') or ''}".strip()

        def project_parameter_text(item):
            snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
            fixed_key = str(snapshot.get("classroom_fixed_item") or "").strip()
            if fixed_key and "project_parameter" in snapshot:
                return _number_excel_parameter_text(snapshot.get("project_parameter"))
            if fixed_key in fixed_parameters:
                return _number_excel_parameter_text(fixed_parameters[fixed_key])
            return archive_parameter_text(item)

        def safe_excel_text(value):
            if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
                return f"'{value}"
            return value

        def project_actual_unit(item):
            return decimal_value(
                item.actual_factory_unit_price
                if item.actual_factory_unit_price is not None
                else item.dealer_unit_price
            )

        def project_proposed_bid_unit(item):
            explicit_bid = pricing_override(item, "proposed_bid_unit_price")
            if explicit_bid is not None:
                return explicit_bid.quantize(Decimal("0.01"))
            if item.bid_unit_price is not None:
                return decimal_value(item.bid_unit_price).quantize(Decimal("0.01"))
            actual = project_actual_unit(item)
            margin = decimal_value(item.dealer_margin_rate)
            if actual <= 0 or margin >= 100:
                return actual.quantize(Decimal("0.01"))
            return (actual / (Decimal("1") - margin / Decimal("100"))).quantize(Decimal("0.01"))

        def project_product_ownership(snapshot):
            snapshot = snapshot if isinstance(snapshot, dict) else {}
            return _product_ownership_from_brand(snapshot.get("brand"))

        def project_customization_text(snapshot):
            return customization_content(snapshot)

        image_cache = {}
        image_streams = []
        project_width_map = {
            "序号": 8, "设备名称": 26, "参数": 54, "型号": 18, "品牌": 13,
            "产品属性": 11, "单间数量": 11, "总数量": 11, "数量": 10, "单位": 9,
            "A1单价": 13, "推荐出厂价": 14, "业务员报价": 14, "业务员毛利率": 13,
            "经销商毛利率": 13, "经销商拟中标价": 15, "预算审计余量": 13,
            "拟预算价": 14, "拟预算合计": 16, "预算单价": 14, "预算总价": 15,
            "图片": 14, "备注": 24, "金蝶代码": 20, "定制内容": 28,
        }
        product_sheet_widths = [
            18 if header.startswith("定制图片") else project_width_map.get(header, 13)
            for header in project_headers
        ]
        project_column_numbers = {
            header: index for index, header in enumerate(project_headers, 1)
        }
        project_column_letters = {
            header: get_column_letter(index) for header, index in project_column_numbers.items()
        }
        project_image_column = project_column_numbers["图片"]
        project_money_headers = {
            "预算单价", "预算总价", "A1单价", "推荐出厂价", "业务员报价",
            "经销商拟中标价", "拟预算价", "拟预算合计",
        }
        project_rate_headers = {"业务员毛利率", "经销商毛利率", "预算审计余量"}
        project_wrapped_headers = {"设备名称", "参数", "型号", "定制内容", "备注"}

        def add_centered_cell_image(sheet, image_content, row_number, column_number):
            image_stream = io.BytesIO(image_content)
            image = WorksheetImage(image_stream)
            source_width = max(float(image.width or 1), 1)
            source_height = max(float(image.height or 1), 1)
            scale = min(72 / source_width, 54 / source_height)
            image_width = max(round(source_width * scale), 1)
            image_height = max(round(source_height * scale), 1)

            column_letter = get_column_letter(column_number)
            column_width = float(product_sheet_widths[column_number - 1])
            cell_width = max(round(column_width * 7 + 5), image_width)
            row_height_points = float(sheet.row_dimensions[row_number].height or 42)
            cell_height = max(round(row_height_points * 4 / 3), image_height)
            marker = AnchorMarker(
                col=column_number - 1,
                row=row_number - 1,
                colOff=pixels_to_EMU(max((cell_width - image_width) / 2, 0)),
                rowOff=pixels_to_EMU(max((cell_height - image_height) / 2, 0)),
            )
            image.anchor = OneCellAnchor(
                _from=marker,
                ext=XDRPositiveSize2D(
                    cx=pixels_to_EMU(image_width),
                    cy=pixels_to_EMU(image_height),
                ),
            )
            sheet.add_image(image)
            image_streams.append(image_stream)

        def local_image_bytes(url):
            from urllib.parse import unquote, urlsplit

            path = unquote(urlsplit(str(url or "")).path)
            prefixes = [str(settings.MEDIA_URL or "").rstrip("/") + "/", "/media/", "/maijie-mall-media/"]
            root = Path(settings.MEDIA_ROOT).resolve()
            for prefix in dict.fromkeys(prefixes):
                if not prefix or not path.startswith(prefix):
                    continue
                candidate = (root / path[len(prefix):].lstrip("/")).resolve()
                try:
                    candidate.relative_to(root)
                except ValueError:
                    return None
                if candidate.is_file() and candidate.stat().st_size <= 10 * 1024 * 1024:
                    return candidate.read_bytes()
            return None

        def product_image_bytes(item):
            product = getattr(item, "product", None)
            snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
            archive_id = getattr(product, "product_archive_id", None) if product is not None else None
            temp_product_id = int_or_none(snapshot.get("temp_product_id"))
            cache_key = (
                f"archive:{archive_id}" if archive_id else
                f"temp:{temp_product_id}" if temp_product_id else
                None
            )
            if cache_key and cache_key in image_cache:
                return image_cache[cache_key]
            content = None
            if archive_id:
                try:
                    content = request_product_image(archive_id, variant="thumbnail", slot="cover").get("body")
                except (ProductSourceError, OSError, ValueError):
                    content = None
            if not content:
                candidate_sources = [
                    snapshot.get("image_preview_url"),
                    snapshot.get("image_url"),
                    snapshot.get("image_urls"),
                ]
                if temp_product_id:
                    candidate_sources.append(
                        TempProduct.objects.filter(pk=temp_product_id)
                        .values_list("image_url", flat=True)
                        .first()
                    )
                if product is not None:
                    try:
                        candidate_sources.extend(
                            media.url for media in product.media.all()
                            if media.type == "image"
                        )
                    except (AttributeError, TypeError):
                        pass
                for source in candidate_sources:
                    for candidate in image_urls(source):
                        content = local_image_bytes(candidate)
                        if content:
                            break
                    if content:
                        break
            if cache_key:
                image_cache[cache_key] = content
            return content

        def unique_sheet_name(raw_name, used_names):
            base = re.sub(r"[\\/*?:\[\]]", " ", str(raw_name or "")).strip() or "未命名教室"
            base = base[:31]
            candidate = base
            index = 2
            while candidate.casefold() in used_names:
                suffix = f"-{index}"
                candidate = f"{base[:31 - len(suffix)]}{suffix}"
                index += 1
            used_names.add(candidate.casefold())
            return candidate

        def excel_sheet_ref(sheet_name):
            return f"'{str(sheet_name).replace(chr(39), chr(39) * 2)}'"

        def excel_cell_ref(sheet_name, column, row_number):
            column_letter = get_column_letter(column) if isinstance(column, int) else str(column)
            return f"{excel_sheet_ref(sheet_name)}!${column_letter}${row_number}"

        def sum_refs_formula(references):
            references = [reference for reference in references if reference]
            return f"=SUM({','.join(references)})" if references else "=0"

        def sum_range_formula(sheet_name, column, row_numbers):
            if not row_numbers:
                return "=0"
            column_letter = get_column_letter(column) if isinstance(column, int) else str(column)
            first_row = min(row_numbers)
            last_row = max(row_numbers)
            sheet_ref = excel_sheet_ref(sheet_name)
            return f"=SUM({sheet_ref}!${column_letter}${first_row}:${column_letter}${last_row})"

        def sumproduct_range_formula(sheet_name, value_column, quantity_column, row_numbers):
            if not row_numbers:
                return "=0"
            value_letter = get_column_letter(value_column) if isinstance(value_column, int) else str(value_column)
            quantity_letter = get_column_letter(quantity_column) if isinstance(quantity_column, int) else str(quantity_column)
            first_row = min(row_numbers)
            last_row = max(row_numbers)
            sheet_ref = excel_sheet_ref(sheet_name)
            return (
                f"=SUMPRODUCT({sheet_ref}!${value_letter}${first_row}:${value_letter}${last_row},"
                f"{sheet_ref}!${quantity_letter}${first_row}:${quantity_letter}${last_row})"
            )

        def weighted_average_formula(value_refs, quantity_refs):
            if not value_refs or len(value_refs) != len(quantity_refs):
                return "=0"
            weighted_terms = "+".join(
                f"({value_ref}*{quantity_ref})"
                for value_ref, quantity_ref in zip(value_refs, quantity_refs)
            )
            return f"=IFERROR(({weighted_terms})/SUM({','.join(quantity_refs)}),0)"

        thin_side = Side(style="thin", color="D7DEE8")
        cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)
        category_fill = PatternFill("solid", fgColor="E5E7EB")
        child_category_fill = PatternFill("solid", fgColor="F1F3F5")
        header_fill = PatternFill("solid", fgColor="D9E2F3")
        project_workbook = Workbook()
        project_workbook.remove(project_workbook.active)
        project_workbook.calculation.calcMode = "auto"
        project_workbook.calculation.fullCalcOnLoad = True
        project_workbook.calculation.forceFullCalc = True
        project_workbook.calculation.calcOnSave = True
        classroom_configs = solution.classroom_configs if isinstance(solution.classroom_configs, dict) else {}
        classroom_names = []
        for item in items:
            name = str(item.classroom_type or "未分组").strip() or "未分组"
            if name not in classroom_names:
                classroom_names.append(name)
        for name in classroom_configs:
            normalized_name = str(name or "").strip()
            if normalized_name and normalized_name not in classroom_names:
                classroom_names.append(normalized_name)
        if not classroom_names:
            classroom_names = ["教室清单"]

        def initialize_product_sheet(sheet, title, *, show_classroom_name_note=False):
            sheet.sheet_view.showGridLines = False
            sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(project_headers))
            title_cell = sheet.cell(row=1, column=1, value=safe_excel_text(title))
            title_cell.font = Font(name="Microsoft YaHei", size=15, bold=True, color="FFFFFF")
            title_cell.fill = PatternFill("solid", fgColor="4472C4")
            title_cell.alignment = Alignment(horizontal="center", vertical="center")
            if show_classroom_name_note:
                title_cell.comment = Comment(PROJECT_SALES_CLASSROOM_NAME_NOTE, "迈杰商城")
            for column, header in enumerate(project_headers, 1):
                cell = sheet.cell(row=2, column=column, value=header)
                cell.fill = header_fill
                cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="1F2937")
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = cell_border

        def append_category_row(sheet, category, *, child=False):
            row_number = sheet.max_row + 1
            sheet.merge_cells(
                start_row=row_number, start_column=1,
                end_row=row_number, end_column=len(project_headers),
            )
            cell = sheet.cell(row=row_number, column=1, value=safe_excel_text(category_label(category)))
            cell.fill = child_category_fill if child else category_fill
            cell.font = Font(
                name="Microsoft YaHei", size=10 if child else 11,
                bold=True, color="374151" if child else "1F2937",
            )
            cell.alignment = Alignment(horizontal="left", vertical="center")
            cell.border = cell_border
            sheet.row_dimensions[row_number].height = 22 if child else 24

        def append_product_row(
            sheet,
            item,
            sequence,
            *,
            quantity_override=None,
            single_quantity_override=None,
            summary=False,
            room_count_ref=None,
        ):
            snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
            product = getattr(item, "product", None)
            fixed_key = str(snapshot.get("classroom_fixed_item") or "").strip()
            quantity = float(decimal_value(item.quantity if quantity_override is None else quantity_override))
            budget_unit = proposed_budget_unit(item)
            product_name = _solution_item_export_product_name(item)
            model = getattr(product, "model", "") or snapshot.get("model", "")
            brand = getattr(product, "brand", "") or snapshot.get("brand", "")
            unit = "项" if fixed_key in fixed_parameters else (getattr(product, "unit", "") or snapshot.get("unit", ""))
            row_number = sheet.max_row + 1
            if full_project_fields:
                single_quantity = (
                    float(decimal_value(single_quantity_override))
                    if single_quantity_override is not None else
                    float(decimal_value(item.quantity))
                )
                total_quantity = (
                    quantity if summary else
                    f"={project_column_letters['单间数量']}{row_number}*{room_count_ref}" if room_count_ref else
                    quantity * _classroom_count(solution, item.classroom_type or "未分组")
                )
                a1_unit = decimal_value(
                    item.a1_unit_price if item.a1_unit_price is not None else item.cost_price
                )
                dealer_unit = decimal_value(item.dealer_unit_price)
                actual_unit = project_actual_unit(item)
                bid_unit = project_proposed_bid_unit(item)
                a1_column = project_column_letters["A1单价"]
                actual_column = project_column_letters["业务员报价"]
                dealer_bid_column = project_column_letters["经销商拟中标价"]
                budget_column = project_column_letters["拟预算价"]
                total_quantity_column = project_column_letters["总数量"]
                row = [
                    sequence, product_name, project_parameter_text(item), model, brand,
                    project_product_ownership(snapshot), single_quantity, total_quantity, unit,
                    money(a1_unit), money(dealer_unit), money(actual_unit),
                    f"=IFERROR(({actual_column}{row_number}-{a1_column}{row_number})/{actual_column}{row_number}*100,0)",
                    f"=IFERROR(({dealer_bid_column}{row_number}-{actual_column}{row_number})/{dealer_bid_column}{row_number}*100,0)",
                    money(bid_unit),
                    f"=IFERROR(({budget_column}{row_number}-{dealer_bid_column}{row_number})/{budget_column}{row_number}*100,0)",
                    money(budget_unit), f"={budget_column}{row_number}*{total_quantity_column}{row_number}",
                    "", str(item.remark or ""), _solution_item_export_kingdee_code(item), project_customization_text(snapshot),
                    *([""] * customization_image_count),
                ]
            else:
                row = [
                    sequence, product_name, project_parameter_text(item), quantity, unit, brand,
                    money(budget_unit), f"=D{row_number}*G{row_number}", "", model,
                    project_customization_text(snapshot), *([""] * customization_image_count),
                ]
            for column, value in enumerate(row, 1):
                cell_value = value if isinstance(value, str) and value.startswith("=") else safe_excel_text(value)
                cell = sheet.cell(row=row_number, column=column, value=cell_value)
                cell.border = cell_border
                cell.font = Font(name="Microsoft YaHei", size=10, color="1F2937")
                header = project_headers[column - 1]
                cell.alignment = Alignment(
                    horizontal="left" if header in {"设备名称", "参数"} else "center",
                    vertical="center", wrap_text=header in project_wrapped_headers,
                )
                if header in project_money_headers:
                    cell.number_format = '#,##0.00'
                elif header in project_rate_headers:
                    cell.number_format = '0.00"%"'
            image_content = product_image_bytes(item)
            if image_content:
                try:
                    sheet.row_dimensions[row_number].height = 42
                    add_centered_cell_image(sheet, image_content, row_number, project_image_column)
                except (OSError, ValueError, TypeError):
                    sheet.row_dimensions[row_number].height = 34
            else:
                sheet.row_dimensions[row_number].height = 34
            for position, attachment in enumerate(customization_images(snapshot)):
                if position >= customization_image_count:
                    break
                image_content = customization_image_bytes(attachment)
                if not image_content:
                    continue
                try:
                    sheet.row_dimensions[row_number].height = max(
                        sheet.row_dimensions[row_number].height or 34,
                        42,
                    )
                    add_centered_cell_image(
                        sheet,
                        image_content,
                        row_number,
                        project_column_numbers[customization_image_headers[position]],
                    )
                except (OSError, ValueError, TypeError):
                    continue
            return row_number

        def finalize_product_sheet(sheet):
            sheet.freeze_panes = "A3"
            sheet.row_dimensions[1].height = 28
            sheet.row_dimensions[2].height = 30
            for column, width in enumerate(product_sheet_widths, 1):
                sheet.column_dimensions[get_column_letter(column)].width = width
            sheet.print_title_rows = "1:2"
            sheet.sheet_properties.pageSetUpPr.fitToPage = True
            sheet.page_setup.orientation = "landscape"
            sheet.page_setup.fitToWidth = 1
            sheet.page_setup.fitToHeight = 0
            sheet.sheet_view.zoomScale = 85

        def append_classroom_total_row(sheet, product_rows):
            budget_header = "拟预算合计" if full_project_fields else "预算总价"
            budget_column = project_column_numbers[budget_header]
            total_by_header = {
                budget_header: sum_range_formula(sheet.title, budget_column, product_rows),
            }
            row_number = sheet.max_row + 1
            for column, header in enumerate(project_headers, 1):
                value = "合计" if column == 1 else total_by_header.get(header, "")
                cell = sheet.cell(row=row_number, column=column, value=value)
                cell.fill = PatternFill("solid", fgColor="EFF6FF")
                cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="1D4ED8")
                cell.border = cell_border
                cell.alignment = Alignment(horizontal="center", vertical="center")
                if header in project_money_headers:
                    cell.number_format = '#,##0.00'
            sheet.row_dimensions[row_number].height = 24
            return row_number

        used_sheet_names = {name.casefold() for name in PROJECT_SALES_SUMMARY_SHEETS}
        classroom_list_row_numbers = {
            classroom_name: index + 3
            for index, classroom_name in enumerate(classroom_names)
        }
        classroom_excel_refs = {}
        item_excel_refs = {}

        def item_excel_key(item):
            primary_key = getattr(item, "pk", None)
            return ("pk", primary_key) if primary_key is not None else ("object", id(item))

        for classroom_name in classroom_names:
            sheet = project_workbook.create_sheet(unique_sheet_name(classroom_name, used_sheet_names))
            room_items = [item for item in items if (item.classroom_type or "未分组") == classroom_name]
            room_config = classroom_configs.get(classroom_name)
            room_config = room_config if isinstance(room_config, dict) else {}
            category_groups = normalized_category_groups(room_config.get("categories"))
            categorized_items = [(item, item_category(item)) for item in room_items]
            initialize_product_sheet(sheet, classroom_name, show_classroom_name_note=True)
            room_count_ref = excel_cell_ref(
                "教室列表清单", "C", classroom_list_row_numbers[classroom_name]
            )
            product_rows = []
            category_product_rows = {}

            def append_tracked_product(item, sequence, group_key):
                row_number = append_product_row(
                    sheet,
                    item,
                    sequence,
                    room_count_ref=room_count_ref,
                )
                product_rows.append(row_number)
                category_product_rows.setdefault(group_key, []).append(row_number)
                item_excel_refs[item_excel_key(item)] = {
                    "sheet": sheet.title,
                    "row": row_number,
                    "classroom": classroom_name,
                    "room_count_ref": room_count_ref,
                }

            for group in category_groups:
                group_items = [
                    (item, category) for item, category in categorized_items
                    if category["group_key"] == group["key"]
                ]
                child_keys = {child["key"] for child in group["children"]}
                direct_items = [
                    item for item, category in group_items
                    if not category["child_key"] or category["child_key"] not in child_keys
                ]
                populated_children = [
                    (child, [item for item, category in group_items if category["child_key"] == child["key"]])
                    for child in group["children"]
                ]
                populated_children = [(child, child_items) for child, child_items in populated_children if child_items]
                if not direct_items and not populated_children:
                    continue
                append_category_row(sheet, group)
                if direct_items and group["children"]:
                    # Keep parent/unmatched rows importable without inventing a child category.
                    append_category_row(sheet, {"code": f"{category_groups.index(group) + 1}.0", "name": "未分类"}, child=True)
                for sequence, item in enumerate(direct_items, 1):
                    append_tracked_product(item, sequence, group["key"])
                for child, child_items in populated_children:
                    append_category_row(sheet, child, child=True)
                    for sequence, item in enumerate(child_items, 1):
                        append_tracked_product(item, sequence, group["key"])
            total_row = append_classroom_total_row(sheet, product_rows)
            classroom_excel_refs[classroom_name] = {
                "sheet": sheet.title,
                "product_rows": product_rows,
                "category_rows": category_product_rows,
                "total_row": total_row,
                "room_count_ref": room_count_ref,
            }
            finalize_product_sheet(sheet)

        def summary_identity(item):
            snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
            product_id = getattr(item, "product_id", None)
            product = getattr(item, "product", None)
            product_identity = (
                ("product", product_id)
                if product_id else
                ("snapshot", str(snapshot.get("name") or "").strip(), str(snapshot.get("model") or "").strip())
            )
            customization = snapshot.get("quote_customization")
            if not isinstance(customization, dict) or not customization.get("enabled"):
                customization_identity = ("standard",)
            else:
                attachments = customization.get("attachments") if isinstance(customization.get("attachments"), list) else []

                def attachment_identity(file):
                    digest = str(file.get("sha256") or "").strip().lower()
                    if not digest:
                        content = customization_image_bytes(file)
                        if content:
                            digest = hashlib.sha256(content).hexdigest()
                    if digest:
                        return ("sha256", digest)
                    return (
                        "location",
                        str(file.get("name") or "").strip(),
                        str(file.get("url") or "").strip(),
                    )

                customization_identity = (
                    str(customization.get("content") or "").strip(),
                    tuple(sorted(
                        attachment_identity(file)
                        for file in attachments if isinstance(file, dict)
                    )),
                )
            actual_unit = (
                item.actual_factory_unit_price
                if item.actual_factory_unit_price is not None else item.dealer_unit_price
            )
            identity = (
                product_identity,
                str(decimal_value(item.a1_unit_price if item.a1_unit_price is not None else item.cost_price)),
                str(decimal_value(item.dealer_unit_price)),
                str(decimal_value(actual_unit)),
                str(decimal_value(item.dealer_margin_rate)),
                str(decimal_value(item.budget_audit_margin_rate)),
                str(proposed_budget_unit(item)),
                project_parameter_text(item),
                customization_identity,
                getattr(product, "unit", "") or snapshot.get("unit", ""),
            )
            if full_project_fields:
                identity += (str(item.remark or ""),)
            return identity

        summary_groups = {}
        for item in items:
            key = summary_identity(item)
            if key not in summary_groups:
                summary_groups[key] = {
                    "item": item,
                    "items": [],
                    "quantity": 0,
                    "single_quantity": 0,
                }
            summary_groups[key]["items"].append(item)
            summary_groups[key]["single_quantity"] += float(decimal_value(item.quantity))
            summary_groups[key]["quantity"] += float(decimal_value(item.quantity)) * _classroom_count(
                solution, item.classroom_type or "未分组"
            )

        summary_sheet = project_workbook.create_sheet("产品汇总清单")
        initialize_product_sheet(summary_sheet, "产品汇总清单")
        for sequence, group in enumerate(summary_groups.values(), 1):
            summary_row = append_product_row(
                summary_sheet,
                group["item"],
                sequence,
                quantity_override=group["quantity"],
                single_quantity_override=group["single_quantity"],
                summary=True,
            )
            sources = [
                item_excel_refs[item_excel_key(item)]
                for item in group["items"]
                if item_excel_key(item) in item_excel_refs
            ]

            def source_refs(header):
                column = project_column_numbers[header]
                return [excel_cell_ref(source["sheet"], column, source["row"]) for source in sources]

            if full_project_fields:
                total_quantity_refs = source_refs("总数量")
                a1_column = project_column_letters["A1单价"]
                actual_column = project_column_letters["业务员报价"]
                dealer_bid_column = project_column_letters["经销商拟中标价"]
                budget_column = project_column_letters["拟预算价"]
                summary_formulas = {
                    "单间数量": sum_refs_formula(source_refs("单间数量")),
                    "总数量": sum_refs_formula(total_quantity_refs),
                    "A1单价": weighted_average_formula(source_refs("A1单价"), total_quantity_refs),
                    "推荐出厂价": weighted_average_formula(source_refs("推荐出厂价"), total_quantity_refs),
                    "业务员报价": weighted_average_formula(source_refs("业务员报价"), total_quantity_refs),
                    "经销商拟中标价": weighted_average_formula(source_refs("经销商拟中标价"), total_quantity_refs),
                    "拟预算价": weighted_average_formula(source_refs("拟预算价"), total_quantity_refs),
                    "拟预算合计": sum_refs_formula(source_refs("拟预算合计")),
                    "业务员毛利率": (
                        f"=IFERROR(({actual_column}{summary_row}-{a1_column}{summary_row})/"
                        f"{actual_column}{summary_row}*100,0)"
                    ),
                    "经销商毛利率": (
                        f"=IFERROR(({dealer_bid_column}{summary_row}-{actual_column}{summary_row})/"
                        f"{dealer_bid_column}{summary_row}*100,0)"
                    ),
                    "预算审计余量": (
                        f"=IFERROR(({budget_column}{summary_row}-{dealer_bid_column}{summary_row})/"
                        f"{budget_column}{summary_row}*100,0)"
                    ),
                }
            else:
                quantity_terms = [
                    f"{quantity_ref}*{source['room_count_ref']}"
                    for quantity_ref, source in zip(source_refs("数量"), sources)
                ]
                amount_terms = [
                    f"{amount_ref}*{source['room_count_ref']}"
                    for amount_ref, source in zip(source_refs("预算总价"), sources)
                ]
                summary_formulas = {
                    "数量": sum_refs_formula(quantity_terms),
                    "预算总价": sum_refs_formula(amount_terms),
                    "预算单价": f"=IFERROR(H{summary_row}/D{summary_row},0)",
                }
            for header, formula in summary_formulas.items():
                summary_sheet.cell(
                    row=summary_row,
                    column=project_column_numbers[header],
                    value=formula,
                )
        total_row_number = summary_sheet.max_row + 1
        first_summary_row = 3
        last_summary_row = total_row_number - 1
        auxiliary_total_ref = write_auxiliary_fee_sheet(project_workbook, auxiliary_source)
        auxiliary_cost_expression = f"-{auxiliary_total_ref}" if auxiliary_total_ref != "0" else ""

        def summary_column_formula(header, *, weighted=False, quantity_header="总数量"):
            if last_summary_row < first_summary_row:
                return "=0"
            value_letter = get_column_letter(project_column_numbers[header])
            if not weighted:
                return f"=SUM({value_letter}{first_summary_row}:{value_letter}{last_summary_row})"
            quantity_letter = get_column_letter(project_column_numbers[quantity_header])
            return (
                f"=SUMPRODUCT({value_letter}{first_summary_row}:{value_letter}{last_summary_row},"
                f"{quantity_letter}{first_summary_row}:{quantity_letter}{last_summary_row})"
            )

        if full_project_fields:
            a1_column = project_column_letters["A1单价"]
            actual_column = project_column_letters["业务员报价"]
            dealer_bid_column = project_column_letters["经销商拟中标价"]
            budget_column = project_column_letters["拟预算价"]
            total_by_header = {
                "总数量": summary_column_formula("总数量"),
                "A1单价": summary_column_formula("A1单价", weighted=True),
                "推荐出厂价": summary_column_formula("推荐出厂价", weighted=True),
                "业务员报价": summary_column_formula("业务员报价", weighted=True),
                "业务员毛利率": (
                    f"=IFERROR(({actual_column}{total_row_number}-{a1_column}{total_row_number}{auxiliary_cost_expression})/"
                    f"{actual_column}{total_row_number}*100,0)"
                ),
                "经销商毛利率": (
                    f"=IFERROR(({dealer_bid_column}{total_row_number}-{actual_column}{total_row_number})/"
                    f"{dealer_bid_column}{total_row_number}*100,0)"
                ),
                "经销商拟中标价": summary_column_formula("经销商拟中标价", weighted=True),
                "预算审计余量": (
                    f"=IFERROR(({budget_column}{total_row_number}-{dealer_bid_column}{total_row_number})/"
                    f"{budget_column}{total_row_number}*100,0)"
                ),
                "拟预算价": summary_column_formula("拟预算价", weighted=True),
                "拟预算合计": summary_column_formula("拟预算合计"),
            }
            total_values = ["合计"] + [
                total_by_header.get(header, "") for header in project_headers[1:]
            ]
        else:
            total_by_header = {
                "数量": summary_column_formula("数量"),
                "预算总价": summary_column_formula("预算总价"),
            }
            total_values = ["合计"] + [
                total_by_header.get(header, "") for header in project_headers[1:]
            ]
        for column, value in enumerate(total_values, 1):
            cell = summary_sheet.cell(row=total_row_number, column=column, value=value)
            cell.fill = PatternFill("solid", fgColor="EFF6FF")
            cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="1D4ED8")
            cell.border = cell_border
            cell.alignment = Alignment(horizontal="center", vertical="center")
            header = project_headers[column - 1]
            if header in project_money_headers:
                cell.number_format = '#,##0.00'
            elif header in project_rate_headers:
                cell.number_format = '0.00"%"'
        finalize_product_sheet(summary_sheet)

        classroom_rows = []
        for index, classroom_name in enumerate(classroom_names, 1):
            room_count = _classroom_count(solution, classroom_name)
            classroom_number_text = "、".join(value for value in _classroom_numbers(solution, classroom_name) if value)
            excel_row = index + 2
            room_ref = classroom_excel_refs[classroom_name]
            room_sheet_name = room_ref["sheet"]
            product_rows = room_ref["product_rows"]
            if full_project_fields:
                single_a1 = sumproduct_range_formula(
                    room_sheet_name,
                    project_column_numbers["A1单价"],
                    project_column_numbers["单间数量"],
                    product_rows,
                )
                single_actual = sumproduct_range_formula(
                    room_sheet_name,
                    project_column_numbers["业务员报价"],
                    project_column_numbers["单间数量"],
                    product_rows,
                )
                single_bid = sumproduct_range_formula(
                    room_sheet_name,
                    project_column_numbers["经销商拟中标价"],
                    project_column_numbers["单间数量"],
                    product_rows,
                )
                single_budget = sumproduct_range_formula(
                    room_sheet_name,
                    project_column_numbers["拟预算价"],
                    project_column_numbers["单间数量"],
                    product_rows,
                )
                classroom_rows.append([
                    index, classroom_name, room_count, classroom_number_text,
                    single_a1, single_actual,
                    f"=E{excel_row}*C{excel_row}", f"=F{excel_row}*C{excel_row}",
                    f"=H{excel_row}-G{excel_row}",
                    f"=IFERROR(I{excel_row}/H{excel_row}*100,0)",
                    f"=H{excel_row}", f"={single_bid[1:]}*C{excel_row}",
                    f"=L{excel_row}-K{excel_row}",
                    f"=IFERROR(M{excel_row}/L{excel_row}*100,0)",
                    f"=L{excel_row}",
                    f"=IFERROR(O{excel_row}/R{excel_row}*100,0)",
                    single_budget, f"=Q{excel_row}*C{excel_row}",
                ])
            else:
                category_budget_values = []
                for pair_index, (key, _single_header, _total_header) in enumerate(
                    minimal_classroom_category_columns
                ):
                    single_column = 7 + pair_index * 2
                    single_category_budget = sum_range_formula(
                        room_sheet_name,
                        project_column_numbers["预算总价"],
                        (room_ref["category_rows"].get("equipment", []) + room_ref["category_rows"].get("special-equipment", []))
                        if key == "equipment" else room_ref["category_rows"].get(key, []),
                    )
                    category_budget_values.extend([
                        single_category_budget,
                        f"={get_column_letter(single_column)}{excel_row}*C{excel_row}",
                    ])
                single_budget = excel_cell_ref(
                    room_sheet_name,
                    project_column_numbers["预算总价"],
                    room_ref["total_row"],
                )
                classroom_rows.append([
                    index, classroom_name, room_count, classroom_number_text,
                    f"={single_budget}", f"=E{excel_row}*C{excel_row}",
                    *category_budget_values,
                ])

        classroom_headers = list(PROJECT_SALES_FULL_CLASSROOM_HEADERS) if full_project_fields else [
            "序号", "教室名称", "教室数量", "教室号", "单间预算价", "预算价合计",
            *[
                header
                for _key, single_header, total_header in minimal_classroom_category_columns
                for header in (single_header, total_header)
            ],
        ]
        classroom_rate_headers = {"业务员毛利率", "经销商毛利率", "预算折扣率"}
        classroom_count_headers = {"序号", "教室数量"}
        classroom_sheet = project_workbook.create_sheet("教室列表清单")
        classroom_sheet.sheet_view.showGridLines = False
        classroom_sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(classroom_headers))
        title_cell = classroom_sheet.cell(row=1, column=1, value="教室列表清单")
        title_cell.font = Font(name="Microsoft YaHei", size=15, bold=True, color="FFFFFF")
        title_cell.fill = PatternFill("solid", fgColor="4472C4")
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        title_cell.comment = Comment(PROJECT_SALES_CLASSROOM_NAME_NOTE, "迈杰商城")
        for column, header in enumerate(classroom_headers, 1):
            cell = classroom_sheet.cell(row=2, column=column, value=header)
            cell.fill = header_fill
            cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="1F2937")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = cell_border
        for row_number, row in enumerate(classroom_rows, 3):
            for column, value in enumerate(row, 1):
                cell_value = value if isinstance(value, str) and value.startswith("=") else safe_excel_text(value)
                cell = classroom_sheet.cell(row=row_number, column=column, value=cell_value)
                cell.border = cell_border
                cell.font = Font(name="Microsoft YaHei", size=10, color="1F2937")
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=column == 2)
                header = classroom_headers[column - 1]
                if header in classroom_rate_headers:
                    cell.number_format = '0.00"%"'
                elif header not in classroom_count_headers and header not in {"教室名称", "教室号"}:
                    cell.number_format = '#,##0.00'
            classroom_sheet.row_dimensions[row_number].height = 26
        total_row_number = 3 + len(classroom_rows)
        first_classroom_row = 3
        last_classroom_row = total_row_number - 1
        classroom_totals = ["合计", ""] + ["" for _ in range(len(classroom_headers) - 2)]
        for column, header in enumerate(classroom_headers, 1):
            if column <= 2 or header in classroom_rate_headers or header == "教室号":
                continue
            column_letter = get_column_letter(column)
            classroom_totals[column - 1] = (
                f"=SUM({column_letter}{first_classroom_row}:{column_letter}{last_classroom_row})"
            )
        if full_project_fields:
            if auxiliary_total_ref != "0":
                # Fees belong to the whole scheme, never to each classroom.
                cost_index = classroom_headers.index("业务员成本金额")
                classroom_totals[cost_index] += f"+{auxiliary_total_ref}"
                classroom_totals[classroom_headers.index("业务员毛利润")] = (
                    f"=H{total_row_number}-G{total_row_number}"
                )
            classroom_totals[classroom_headers.index("业务员毛利率")] = (
                f"=IFERROR((H{total_row_number}-G{total_row_number})/H{total_row_number}*100,0)"
            )
            classroom_totals[classroom_headers.index("经销商毛利率")] = (
                f"=IFERROR((L{total_row_number}-K{total_row_number})/L{total_row_number}*100,0)"
            )
            classroom_totals[classroom_headers.index("预算折扣率")] = (
                f"=IFERROR(O{total_row_number}/R{total_row_number}*100,0)"
            )
        for column, value in enumerate(classroom_totals, 1):
            cell = classroom_sheet.cell(row=total_row_number, column=column, value=value)
            cell.fill = PatternFill("solid", fgColor="EFF6FF")
            cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="1D4ED8")
            cell.border = cell_border
            cell.alignment = Alignment(horizontal="center", vertical="center")
            header = classroom_headers[column - 1]
            if header in classroom_rate_headers:
                cell.number_format = '0.00"%"'
            elif header not in classroom_count_headers and header not in {"教室名称", "教室号"}:
                cell.number_format = '#,##0.00'
        list_widths = (
            [8, 22, 11, 30, 14, 14, 16, 16, 15, 13, 16, 17, 15, 13, 17, 13, 16, 16]
            if full_project_fields else
            [8, 22, 11, 30, 16, 18, 16, 16, 16, 16, 16, 16, 16, 16]
        )
        for column, width in enumerate(list_widths, 1):
            classroom_sheet.column_dimensions[get_column_letter(column)].width = width
        classroom_sheet.freeze_panes = "A3"
        classroom_sheet.row_dimensions[1].height = 28
        classroom_sheet.row_dimensions[2].height = 30
        classroom_sheet.print_title_rows = "1:2"
        classroom_sheet.sheet_properties.pageSetUpPr.fitToPage = True
        classroom_sheet.page_setup.orientation = "landscape"
        classroom_sheet.page_setup.fitToWidth = 1
        classroom_sheet.page_setup.fitToHeight = 0
        classroom_sheet.sheet_view.zoomScale = 85

        stream = io.BytesIO()
        project_workbook.save(stream)
        response = HttpResponse(stream.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = (
            f'attachment; filename="solution-{solution.id}-classrooms-{project_field_mode}.xlsx"; '
            f"filename*=UTF-8''{quote(f'{solution.name}-教室清单{project_field_filename_suffix}.xlsx', safe='')}"
        )
        return response

    def item_row(item, index):
        snapshot = item.snapshot_json or {}
        classroom = item.classroom_type or "未分组"
        classroom_count = 1 if is_product_business else _classroom_count(solution, classroom)
        quantity_decimal = decimal_value(item.quantity)
        total_quantity_decimal = quantity_decimal * classroom_count
        quantity = float(quantity_decimal)
        total_quantity = float(total_quantity_decimal)
        a1_unit = decimal_value(item.a1_unit_price if item.a1_unit_price is not None else item.cost_price)
        dealer_unit = decimal_value(item.dealer_unit_price)
        if is_product_business:
            actual_unit = decimal_or_none(item.actual_factory_unit_price)
        else:
            actual_unit = decimal_value(
                item.actual_factory_unit_price
                if item.actual_factory_unit_price is not None
                else dealer_unit
            )
        bid_unit = decimal_value(item.bid_unit_price or dealer_unit)
        budget_unit = proposed_budget_unit(item)
        bid_total = bid_unit * total_quantity_decimal + decimal_value(item.bid_adjustment)
        resolution = snapshot.get("manual_match_resolution")
        retained_fields = {
            str(field) for field in resolution.get("retained_fields", [])
        } if isinstance(resolution, dict) and isinstance(resolution.get("retained_fields"), list) else set()
        product_name = _solution_item_export_product_name(item)
        model = (
            snapshot.get("model", "")
            if "model" in retained_fields or not item.product
            else item.product.model or snapshot.get("model", "")
        )
        brand = (
            snapshot.get("brand", "")
            if "brand" in retained_fields or not item.product
            else item.product.brand or snapshot.get("brand", "")
        )
        unit = (
            snapshot.get("unit", "")
            if "unit" in retained_fields or not item.product
            else item.product.unit or snapshot.get("unit", "")
        )
        if is_product_business and product_field_mode == "minimal":
            return [
                index,
                product_name,
                archive_parameter_text(item),
                quantity,
                unit,
                brand,
                optional_money(actual_unit),
                None,
                "",
                model,
                customization_content(snapshot),
                *([""] * customization_image_count),
            ]
        if is_product_business:
            auxiliary_unit = product_logistics_auxiliary_unit(item) + product_service_auxiliary_unit(item)
            cost_subtotal_unit = a1_unit + auxiliary_unit
            return [
                index,
                product_name,
                archive_parameter_text(item),
                model,
                brand,
                _product_ownership_from_brand(brand),
                unit,
                quantity,
                float(a1_unit),
                float(dealer_unit),
                float(auxiliary_unit),
                float(cost_subtotal_unit * total_quantity_decimal),
                float(actual_unit) if actual_unit is not None else None,
                float((actual_unit - cost_subtotal_unit) / actual_unit * Decimal("100")) if actual_unit else None,
                "",
                str(item.remark or ""),
                _solution_item_export_kingdee_code(item),
                customization_content(snapshot),
            ]
        base = [
            index,
            product_name,
            model,
            brand,
            unit,
            quantity,
            total_quantity,
            money(a1_unit),
            money(dealer_unit),
            money(actual_unit),
            rate((actual_unit - a1_unit) / actual_unit * Decimal("100") if actual_unit else 0),
            money(budget_unit),
            money(item.bid_adjustment),
            money(bid_total),
            option_summary(snapshot),
            customization_content(snapshot),
            str(item.remark or ""),
        ]
        return [
            index, classroom, classroom_count,
            base[1], base[2], base[3], base[4], base[5], base[6], base[7], base[8], base[9], base[10],
            rate(item.dealer_margin_rate), money(bid_unit), rate(item.budget_audit_margin_rate), base[11], base[12], base[13],
            base[14], base[15], base[16],
        ]

    def style_sheet(sheet, title, headers, rows, total_row=None):
        def safe_excel_value(value):
            if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
                return f"'{value}"
            return value

        sheet.sheet_view.showGridLines = False
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        title_cell = sheet.cell(row=1, column=1, value=safe_excel_value(title))
        title_cell.font = Font(name="Microsoft YaHei", size=14, bold=True, color="FFFFFF")
        title_cell.fill = PatternFill("solid", fgColor="2563EB")
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        header_fill = PatternFill("solid", fgColor="DBEAFE")
        header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="1E3A8A")
        border = Border(
            left=Side(style="thin", color="E2E8F0"),
            right=Side(style="thin", color="E2E8F0"),
            top=Side(style="thin", color="E2E8F0"),
            bottom=Side(style="thin", color="E2E8F0"),
        )
        for column, header in enumerate(headers, 1):
            cell = sheet.cell(row=2, column=column, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border
        for row_index, row in enumerate(rows, 3):
            for column, value in enumerate(row, 1):
                cell = sheet.cell(row=row_index, column=column, value=safe_excel_value(value))
                cell.border = border
                header = headers[column - 1]
                cell.alignment = Alignment(
                    horizontal="center",
                    vertical="center",
                    wrap_text=header in {"产品名称", "参数", "教室", "教室名称", "定制内容", "备注"},
                )
                if isinstance(value, (int, float)):
                    if header in {"业务员毛利率", "经销商毛利率", "预算审计余量"}:
                        cell.number_format = '0.00"%"'
                    elif header not in {"序号", "教室数", "教室数量", "产品种类", "单间数量", "总数量", "数量"}:
                        cell.number_format = '#,##0.00'
        if total_row is not None:
            row_index = 3 + len(rows)
            for column, value in enumerate(total_row, 1):
                cell = sheet.cell(row=row_index, column=column, value=safe_excel_value(value))
                cell.fill = PatternFill("solid", fgColor="EFF6FF")
                cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="1D4ED8")
                cell.border = border
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                header = headers[column - 1]
                if isinstance(value, (int, float)):
                    if header in {"业务员毛利率", "经销商毛利率", "预算审计余量"}:
                        cell.number_format = '0.00"%"'
                    elif header not in {"序号", "教室数", "教室数量", "产品种类", "单间数量", "总数量", "数量"}:
                        cell.number_format = '#,##0.00'
        sheet.freeze_panes = "A3"
        sheet.auto_filter.ref = f"A2:{chr(64 + min(len(headers), 26))}{2 + len(rows)}" if len(headers) <= 26 else None
        sheet.row_dimensions[1].height = 26
        sheet.row_dimensions[2].height = 28
        widths = {
            "产品名称": 24, "教室": 18, "教室名称": 18, "型号": 16, "品牌": 12,
            "产品属性": 13, "参数": 42, "定制内容": 32, "图片": 18, "备注": 24, "金蝶代码": 20,
        }
        for column, header in enumerate(headers, 1):
            width = 18 if header.startswith("定制图片") else widths.get(header, 13)
            sheet.column_dimensions[get_column_letter(column)].width = width

    def style_product_minimal_sheet(sheet, title, headers, rows, total_row):
        """Render product-sales minimal exports with the project-sales layout."""
        def safe_excel_value(value):
            if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
                return f"'{value}"
            return value

        sheet.sheet_view.showGridLines = False
        sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        title_cell = sheet.cell(row=1, column=1, value=safe_excel_value(title))
        title_cell.font = Font(name="Microsoft YaHei", size=15, bold=True, color="FFFFFF")
        title_cell.fill = PatternFill("solid", fgColor="4472C4")
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        header_fill = PatternFill("solid", fgColor="D9E2F3")
        header_font = Font(name="Microsoft YaHei", size=10, bold=True, color="1F2937")
        border = Border(
            left=Side(style="thin", color="D7DEE8"),
            right=Side(style="thin", color="D7DEE8"),
            top=Side(style="thin", color="D7DEE8"),
            bottom=Side(style="thin", color="D7DEE8"),
        )
        for column, header in enumerate(headers, 1):
            cell = sheet.cell(row=2, column=column, value=header)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border
        left_headers = {"设备名称", "参数", "定制内容"}
        money_headers = {"报价单价", "报价总价"}
        for row_number, row in enumerate(rows, 3):
            for column, value in enumerate(row, 1):
                cell = sheet.cell(row=row_number, column=column, value=safe_excel_value(value))
                cell.border = border
                header = headers[column - 1]
                cell.alignment = Alignment(
                    horizontal="left" if header in left_headers else "center",
                    vertical="center",
                    wrap_text=header in left_headers,
                )
                if header in money_headers:
                    cell.number_format = '#,##0.00'
            sheet.row_dimensions[row_number].height = 42
        total_row_number = 3 + len(rows)
        for column, value in enumerate(total_row, 1):
            cell = sheet.cell(row=total_row_number, column=column, value=safe_excel_value(value))
            cell.fill = PatternFill("solid", fgColor="EFF6FF")
            cell.font = Font(name="Microsoft YaHei", size=10, bold=True, color="1D4ED8")
            cell.border = border
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if headers[column - 1] in money_headers:
                cell.number_format = '#,##0.00'
        sheet.freeze_panes = "A3"
        sheet.auto_filter.ref = f"A2:{get_column_letter(len(headers))}{2 + len(rows)}"
        sheet.row_dimensions[1].height = 28
        sheet.row_dimensions[2].height = 30
        sheet.row_dimensions[total_row_number].height = 24
        widths = {
            "序号": 8, "设备名称": 26, "参数": 54, "数量": 12, "单位": 11,
            "品牌": 13, "报价单价": 16, "报价总价": 16, "图片": 14,
            "型号": 18, "定制内容": 28,
        }
        for column, header in enumerate(headers, 1):
            width = 18 if header.startswith("定制图片") else widths.get(header, 13)
            sheet.column_dimensions[get_column_letter(column)].width = width

    def product_export_image_helpers(column_widths=None):
        """Return image helpers lazily so full exports do not fetch media."""
        from openpyxl.drawing.image import Image as WorksheetImage
        from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
        from openpyxl.drawing.xdr import XDRPositiveSize2D
        from openpyxl.utils.units import pixels_to_EMU
        from urllib.parse import unquote, urlsplit

        from .product_source import ProductSourceError, request_product_image

        image_cache = {}
        image_streams = []
        image_cell_widths = list(column_widths or [8, 26, 54, 12, 11, 13, 16, 16, 14, 18])

        def local_image_bytes(url):
            path = unquote(urlsplit(str(url or "")).path)
            prefixes = [
                str(settings.MEDIA_URL or "").rstrip("/") + "/",
                "/media/",
                "/maijie-mall-media/",
            ]
            root = Path(settings.MEDIA_ROOT).resolve()
            for prefix in dict.fromkeys(prefixes):
                if not prefix or not path.startswith(prefix):
                    continue
                candidate = (root / path[len(prefix):].lstrip("/")).resolve()
                try:
                    candidate.relative_to(root)
                except ValueError:
                    return None
                if candidate.is_file() and candidate.stat().st_size <= 10 * 1024 * 1024:
                    return candidate.read_bytes()
            return None

        def image_bytes(item):
            product = getattr(item, "product", None)
            snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
            archive_id = getattr(product, "product_archive_id", None) if product is not None else None
            temp_product_id = int_or_none(snapshot.get("temp_product_id"))
            cache_key = (
                f"archive:{archive_id}" if archive_id else
                f"temp:{temp_product_id}" if temp_product_id else
                None
            )
            if cache_key and cache_key in image_cache:
                return image_cache[cache_key]
            content = None
            if archive_id:
                try:
                    content = request_product_image(archive_id, variant="thumbnail", slot="cover").get("body")
                except (ProductSourceError, OSError, ValueError):
                    content = None
            if not content:
                candidate_sources = [
                    snapshot.get("image_preview_url"),
                    snapshot.get("image_url"),
                    snapshot.get("image_urls"),
                ]
                if temp_product_id:
                    candidate_sources.append(
                        TempProduct.objects.filter(pk=temp_product_id)
                        .values_list("image_url", flat=True)
                        .first()
                    )
                if product is not None:
                    try:
                        candidate_sources.extend(
                            media.url for media in product.media.all()
                            if media.type == "image"
                        )
                    except (AttributeError, TypeError):
                        pass
                for source in candidate_sources:
                    for candidate in image_urls(source):
                        content = local_image_bytes(candidate)
                        if content:
                            break
                    if content:
                        break
            if cache_key:
                image_cache[cache_key] = content
            return content

        def add_image(sheet, content, row_number, column_number):
            image_stream = io.BytesIO(content)
            image = WorksheetImage(image_stream)
            source_width = max(float(image.width or 1), 1)
            source_height = max(float(image.height or 1), 1)
            scale = min(72 / source_width, 54 / source_height)
            image_width = max(round(source_width * scale), 1)
            image_height = max(round(source_height * scale), 1)
            width = image_cell_widths[column_number - 1] if column_number <= len(image_cell_widths) else 13
            cell_width = max(round(width * 7 + 5), image_width)
            cell_height = max(round(42 * 4 / 3), image_height)
            marker = AnchorMarker(
                col=column_number - 1,
                row=row_number - 1,
                colOff=pixels_to_EMU(max((cell_width - image_width) / 2, 0)),
                rowOff=pixels_to_EMU(max((cell_height - image_height) / 2, 0)),
            )
            image.anchor = OneCellAnchor(
                _from=marker,
                ext=XDRPositiveSize2D(
                    cx=pixels_to_EMU(image_width),
                    cy=pixels_to_EMU(image_height),
                ),
            )
            sheet.add_image(image)
            image_streams.append(image_stream)

        return image_bytes, add_image

    workbook = Workbook()
    workbook.calculation.calcMode = "auto"
    workbook.calculation.fullCalcOnLoad = True
    workbook.calculation.forceFullCalc = True
    default_sheet = workbook.active
    workbook.remove(default_sheet)

    if is_product_business and product_field_mode == "minimal":
        minimal_headers = [
            *[label for _, label in PRODUCT_SALES_MINIMAL_EXPORT_FIELDS],
            *customization_headers,
        ]
        minimal_rows = [item_row(item, index) for index, item in enumerate(items, 1)]
        minimal_total = ["合计"] + ["" for _ in range(len(minimal_headers) - 1)]
        minimal_sheet = workbook.create_sheet("产品清单")
        style_product_minimal_sheet(
            minimal_sheet,
            "产品清单",
            minimal_headers,
            minimal_rows,
            minimal_total,
        )
        first_data_row = 3
        last_data_row = first_data_row + len(minimal_rows) - 1
        total_row = last_data_row + 1
        minimal_columns = {
            header: get_column_letter(index)
            for index, header in enumerate(minimal_headers, 1)
        }
        for row_number in range(first_data_row, last_data_row + 1):
            minimal_sheet.cell(
                row=row_number,
                column=minimal_headers.index("报价总价") + 1,
                value=(
                    f"={minimal_columns['数量']}{row_number}*"
                    f"{minimal_columns['报价单价']}{row_number}"
                ),
            ).number_format = '#,##0.00'
        minimal_sheet.cell(
            row=total_row,
            column=minimal_headers.index("报价总价") + 1,
            value=(
                f"=SUM({minimal_columns['报价总价']}{first_data_row}:"
                f"{minimal_columns['报价总价']}{last_data_row})"
                if minimal_rows else "=0"
            ),
        ).number_format = '#,##0.00'
        image_bytes, add_image = product_export_image_helpers(
            [8, 26, 54, 12, 11, 13, 16, 16, 14, 18, 28]
            + [18] * customization_image_count
        )
        image_column = minimal_headers.index("图片") + 1
        for row_number, item in enumerate(items, first_data_row):
            content = image_bytes(item)
            if content:
                try:
                    add_image(minimal_sheet, content, row_number, image_column)
                except (OSError, ValueError, TypeError):
                    continue
            snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
            for position, attachment in enumerate(customization_images(snapshot)):
                if position >= customization_image_count:
                    break
                content = customization_image_bytes(attachment)
                if not content:
                    continue
                try:
                    add_image(
                        minimal_sheet,
                        content,
                        row_number,
                        minimal_headers.index(customization_image_headers[position]) + 1,
                    )
                except (OSError, ValueError, TypeError):
                    continue
        # The minimal product-sales workbook is complete at this point. The
        # existing product branch below remains the backwards-compatible full
        # export path (including legacy product_fields selections).
        sections.discard("products")

    if "products" in sections:
        product_headers_full = [
            "序号", "产品名称", "型号", "品牌", "单位", "数量", "总数量", "A1单价", "推荐出厂价",
            "实际出厂价", "业务员毛利率", "拟预算价", "尾差调整", "中标小计", "选购详情", "定制内容", "备注",
        ]
        if is_product_business:
            product_headers_full = [label for _, label in PRODUCT_SALES_EXPORT_FIELDS]
        else:
            product_headers_full = [
                "序号", "教室", "教室数", "产品名称", "型号", "品牌", "单位", "单间数量", "总数量", "A1单价",
                "推荐出厂价", "实际出厂价", "业务员毛利率", "经销商毛利率", "经销商拟中标价", "预算审计余量", "拟预算价", "尾差调整", "中标小计", "选购详情", "定制内容", "备注",
            ]
        product_rows = [item_row(item, index) for index, item in enumerate(items, 1)]
        totals = ["合计"] + ["" for _ in range(len(product_headers_full) - 1)]
        if product_rows:
            quantity_column = (
                product_headers_full.index("数量") + 1
                if is_product_business
                else 8
            )
            totals[quantity_column - 1] = sum(row[quantity_column - 1] for row in product_rows)
            a1_total = Decimal("0")
            dealer_total = Decimal("0")
            actual_total = Decimal("0")
            bid_total = Decimal("0")
            budget_total = Decimal("0")
            adjustment_total = Decimal("0")
            logistics_auxiliary_total = Decimal("0")
            for item in items:
                classroom_count = 1 if is_product_business else _classroom_count(solution, item.classroom_type)
                quantity = decimal_value(item.quantity) * classroom_count
                a1_total += decimal_value(item.a1_unit_price if item.a1_unit_price is not None else item.cost_price) * quantity
                dealer_total += decimal_value(item.dealer_unit_price) * quantity
                actual_total += decimal_value(item.actual_factory_unit_price) * quantity
                bid_total += decimal_value(item.bid_unit_price or item.dealer_unit_price) * quantity
                budget_total += proposed_budget_unit(item) * quantity
                adjustment_total += decimal_value(item.bid_adjustment)
                logistics_auxiliary_total += product_logistics_auxiliary_unit(item) * quantity
            auxiliary_total = manual_auxiliary_total if manual_auxiliary else logistics_auxiliary_total + service_auxiliary_total
            cost_total = a1_total + auxiliary_total
            salesperson_profit = actual_total - cost_total
            total_values = {
                "A1单价": money(a1_total), "推荐出厂价": money(dealer_total),
                "实际出厂价": money(actual_total), "业务员报价": money(actual_total),
                "辅助费用": money(auxiliary_total), "成本小计": money(cost_total),
                "经销商拟中标价": money(bid_total), "拟预算价": money(budget_total),
                "尾差调整": money(adjustment_total), "中标小计": money(bid_total + adjustment_total), "方案小计": money(bid_total + adjustment_total),
                "业务员毛利率": float(salesperson_profit / actual_total * Decimal("100")) if actual_total else None,
                "经销商毛利率": rate((bid_total - actual_total) / bid_total * Decimal("100") if bid_total else 0),
                "预算审计余量": rate((budget_total - bid_total) / budget_total * Decimal("100") if budget_total else 0),
            }
            for header, value in total_values.items():
                if header in product_headers_full:
                    totals[product_headers_full.index(header)] = value
        if not product_rows:
            totals = ["合计"] + ["" for _ in range(len(product_headers_full) - 1)]
            if manual_auxiliary:
                for header in ("辅助费用", "成本小计"):
                    if header in product_headers_full:
                        totals[product_headers_full.index(header)] = money(manual_auxiliary_total)
        if not is_product_business:
            # A project product sheet exposes the classroom as a row context;
            # classroom totals are provided on the separate classroom sheet.
            totals[1] = ""
            totals[2] = ""
            totals[3] = ""
        product_field_keys = (
            [key for key, _ in PRODUCT_SALES_EXPORT_FIELDS] if is_product_business else [
                "index", "classroom", "classroom_count", "product_name", "model", "brand", "unit", "quantity",
                "total_quantity", "a1_unit_price", "recommended_factory_price", "actual_factory_price", "sales_margin_rate",
                "dealer_margin_rate", "dealer_bid_price", "budget_audit_margin_rate", "proposed_budget_price", "adjustment",
                "subtotal", "option_details", "customization", "remark",
            ]
        )
        product_indices = requested_field_indices("product_fields", product_field_keys, product_headers_full)
        if is_product_business:
            customization_index = product_field_keys.index("customization")
            if customization_index not in product_indices:
                product_indices.append(customization_index)
        product_headers = [product_headers_full[index] for index in product_indices]
        product_rows = [[row[index] for index in product_indices] for row in product_rows]
        totals = [totals[index] for index in product_indices]
        if is_product_business:
            product_headers.extend(customization_image_headers)
            for row in product_rows:
                row.extend([""] * customization_image_count)
            totals.extend([""] * customization_image_count)
        sheet = workbook.create_sheet("产品清单")
        if not is_product_business:
            style_sheet(sheet, "项目报价单", product_headers, product_rows, totals)
        else:
            # Cost subtotal is a row amount, whereas A1, auxiliary fees and
            # salesperson quotes are unit amounts. Refer to editable cells;
            # hidden inputs retain their exported values as numeric literals.
            style_sheet(sheet, "产品报价单", product_headers, product_rows, totals)
            first_data_row = 3
            last_data_row = first_data_row + len(product_rows) - 1
            total_row = last_data_row + 1
            columns = {header: get_column_letter(index) for index, header in enumerate(product_headers, 1)}
            price_headers = {"A1单价", "推荐出厂价", "辅助费用", "成本小计", "业务员报价"}

            def input_expression(header, row_number, value):
                if header in columns:
                    return f"{columns[header]}{row_number}"
                return format(decimal_value(value), "f")

            def sum_expressions(expressions):
                return f"SUM({','.join(expressions)})" if expressions else "0"

            cost_expressions = []
            quote_expressions = []
            quantities = []
            for row_number, item in enumerate(items, first_data_row):
                quantities.append(decimal_value(item.quantity))
                quantity_expression = input_expression("数量", row_number, item.quantity)
                a1_expression = input_expression(
                    "A1单价", row_number,
                    item.a1_unit_price if item.a1_unit_price is not None else item.cost_price,
                )
                auxiliary_expression = input_expression(
                    "辅助费用", row_number,
                    product_logistics_auxiliary_unit(item) + product_service_auxiliary_unit(item),
                )
                cost_expression = f"({a1_expression}+{auxiliary_expression})*{quantity_expression}"
                quote_expression = (
                    f"{input_expression('业务员报价', row_number, item.actual_factory_unit_price)}*{quantity_expression}"
                )
                cost_expressions.append(cost_expression)
                quote_expressions.append(quote_expression)
                if "成本小计" in columns:
                    sheet.cell(
                        row=row_number,
                        column=product_headers.index("成本小计") + 1,
                        value=f"={cost_expression}",
                    )
                if "业务员毛利率" in columns:
                    cost_reference = input_expression("成本小计", row_number, 0) if "成本小计" in columns else cost_expression
                    sheet.cell(
                        row=row_number,
                        column=product_headers.index("业务员毛利率") + 1,
                        value=f"=IFERROR(({quote_expression}-{cost_reference})/({quote_expression})*100,0)",
                    )

            if product_rows:
                quantity_letter = columns.get("数量")
                for header in (price_headers - {"成本小计"}) & set(columns):
                    value_letter = columns[header]
                    formula = (
                        f"SUMPRODUCT({value_letter}{first_data_row}:{value_letter}{last_data_row},{quantity_letter}{first_data_row}:{quantity_letter}{last_data_row})"
                        if quantity_letter else
                        sum_expressions([
                            f"{value_letter}{row_number}*{format(quantity, 'f')}"
                            for row_number, quantity in enumerate(quantities, first_data_row)
                        ])
                    )
                    sheet.cell(
                        row=total_row,
                        column=product_headers.index(header) + 1,
                        value=f"={formula}",
                    )
                if "数量" in columns:
                    sheet.cell(
                        row=total_row,
                        column=product_headers.index("数量") + 1,
                        value=f"=SUM({columns['数量']}{first_data_row}:{columns['数量']}{last_data_row})",
                    )
                if manual_auxiliary and "辅助费用" in columns:
                    sheet.cell(
                        row=total_row, column=product_headers.index("辅助费用") + 1,
                        value=money(manual_auxiliary_total),
                    )

            cost_total_expression = (
                f"SUM({columns['成本小计']}{first_data_row}:{columns['成本小计']}{last_data_row})"
                if product_rows and "成本小计" in columns else
                sum_expressions(cost_expressions)
            )
            if manual_auxiliary:
                fee_expression = input_expression("辅助费用", total_row, manual_auxiliary_total)
                cost_total_expression += f"+{fee_expression}"
            if "成本小计" in columns:
                sheet.cell(
                    row=total_row, column=product_headers.index("成本小计") + 1,
                    value=f"={cost_total_expression}",
                )
            if "业务员毛利率" in columns:
                quote_total_reference = (
                    f"{columns['业务员报价']}{total_row}" if "业务员报价" in columns else
                    sum_expressions(quote_expressions)
                )
                cost_total_reference = (
                    f"{columns['成本小计']}{total_row}" if "成本小计" in columns else
                    f"({cost_total_expression})"
                )
                sheet.cell(
                    row=total_row, column=product_headers.index("业务员毛利率") + 1,
                    value=f"=IFERROR(({quote_total_reference}-{cost_total_reference})/{quote_total_reference}*100,0)",
                )

            currency_headers = price_headers
            for row_number in range(first_data_row, total_row + 1):
                for header in currency_headers & set(columns):
                    sheet.cell(row=row_number, column=product_headers.index(header) + 1).number_format = '¥#,##0.00'
                if "业务员毛利率" in columns:
                    sheet.cell(row=row_number, column=product_headers.index("业务员毛利率") + 1).number_format = '0.00"%"'

            full_column_width_map = {
                "序号": 8, "产品名称": 24, "参数": 42, "型号": 16, "品牌": 12,
                "产品属性": 13, "单位": 13, "数量": 13, "A1单价": 14,
                "推荐出厂价": 14, "辅助费用": 14, "成本小计": 14, "业务员报价": 14,
                "业务员毛利率": 14, "定制内容": 32, "图片": 18, "备注": 24, "金蝶代码": 20,
            }
            full_column_widths = [
                18 if header.startswith("定制图片") else full_column_width_map.get(header, 13)
                for header in product_headers
            ]
            image_bytes, add_image = product_export_image_helpers(full_column_widths)
            if "图片" in columns:
                # Keep full product-sales exports consistent with the minimal
                # export: images are embedded in the worksheet and centered
                # inside their cells instead of being emitted as URLs.
                image_column = product_headers.index("图片") + 1
                for row_number, item in enumerate(items, first_data_row):
                    content = image_bytes(item)
                    if not content:
                        continue
                    try:
                        add_image(sheet, content, row_number, image_column)
                        sheet.row_dimensions[row_number].height = max(
                            sheet.row_dimensions[row_number].height or 15,
                            42,
                        )
                    except (OSError, ValueError, TypeError):
                        continue

            for row_number, item in enumerate(items, first_data_row):
                snapshot = item.snapshot_json if isinstance(item.snapshot_json, dict) else {}
                for position, attachment in enumerate(customization_images(snapshot)):
                    if position >= customization_image_count:
                        break
                    content = customization_image_bytes(attachment)
                    if not content:
                        continue
                    try:
                        add_image(
                            sheet,
                            content,
                            row_number,
                            product_headers.index(customization_image_headers[position]) + 1,
                        )
                        sheet.row_dimensions[row_number].height = max(
                            sheet.row_dimensions[row_number].height or 15,
                            42,
                        )
                    except (OSError, ValueError, TypeError):
                        continue

    if "classrooms" in sections:
        classroom_names = []
        configs = solution.classroom_configs if isinstance(solution.classroom_configs, dict) else {}
        for name in configs:
            if selected_classrooms and name not in selected_classrooms:
                continue
            if name not in classroom_names:
                classroom_names.append(name)
        for item in items:
            name = item.classroom_type or "未分组"
            if selected_classrooms and name not in selected_classrooms:
                continue
            if name not in classroom_names:
                classroom_names.append(name)
        classroom_rows = []
        for index, name in enumerate(classroom_names, 1):
            room_items = [item for item in items if (item.classroom_type or "未分组") == name]
            room_count = _classroom_count(solution, name)
            product_quantity = sum((decimal_value(item.quantity) for item in room_items), Decimal("0"))
            total_quantity = product_quantity * room_count
            a1_total = sum(decimal_value(item.a1_unit_price or item.cost_price) * decimal_value(item.quantity) * room_count for item in room_items)
            actual_total = sum(
                decimal_value(
                    item.actual_factory_unit_price
                    if item.actual_factory_unit_price is not None
                    else item.dealer_unit_price
                ) * decimal_value(item.quantity) * room_count
                for item in room_items
            )
            bid_total = sum(decimal_value(item.bid_unit_price or item.dealer_unit_price) * decimal_value(item.quantity) * room_count + decimal_value(item.bid_adjustment) for item in room_items)
            budget_total = sum(proposed_budget_unit(item) * decimal_value(item.quantity) * room_count for item in room_items)
            classroom_rows.append([
                index, name, room_count, len(room_items), float(product_quantity), float(total_quantity),
                money(a1_total), money(actual_total), money(bid_total), money(budget_total), money(bid_total),
            ])
        classroom_headers_full = ["序号", "教室名称", "教室数量", "产品种类", "单间数量", "总数量", "A1合计", "实际出厂价合计", "经销商拟中标价合计", "拟预算价合计", "中标小计"]
        totals = ["合计"] + ["" for _ in range(len(classroom_headers_full) - 1)]
        if classroom_rows:
            for column in (3, 4, 5, 6):
                totals[column - 1] = sum(float(row[column - 1] or 0) for row in classroom_rows)
            for column in (7, 8, 9, 10, 11):
                totals[column - 1] = round(sum(float(row[column - 1] or 0) for row in classroom_rows), 2)
        classroom_field_keys = [
            "index", "classroom_name", "classroom_count", "product_types", "per_room_quantity", "total_quantity",
            "a1_total", "actual_factory_total", "dealer_bid_total", "proposed_budget_total", "subtotal",
        ]
        classroom_indices = requested_field_indices("classroom_fields", classroom_field_keys, classroom_headers_full)
        classroom_headers = [classroom_headers_full[index] for index in classroom_indices]
        classroom_rows = [[row[index] for index in classroom_indices] for row in classroom_rows]
        totals = [totals[index] for index in classroom_indices]
        sheet = workbook.create_sheet("教室清单")
        style_sheet(sheet, "方案教室清单", classroom_headers, classroom_rows, totals)

    stream = io.BytesIO()
    workbook.save(stream)
    response = HttpResponse(stream.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if is_product_business:
        product_filename_suffix = (
            "（含成本价）"
            if product_field_mode == "full"
            else "（仅业务员报价）"
        )
        filename = f"{solution.name}-清单{product_filename_suffix}.xlsx"
    else:
        filename = f"{solution.name}-清单.xlsx"
    ascii_filename = (
        f"solution-{solution.id}-lists-{product_field_mode}.xlsx"
        if is_product_business
        else f"solution-{solution.id}-lists.xlsx"
    )
    response["Content-Disposition"] = (
        f'attachment; filename="{ascii_filename}"; '
        f"filename*=UTF-8''{quote(filename, safe='')}"
    )
    return response
