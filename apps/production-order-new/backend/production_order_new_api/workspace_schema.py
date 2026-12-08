from __future__ import annotations

from copy import deepcopy
import math


WORKSPACE_SCHEMA_VERSION = 1
WORKSPACE_MAX_BYTES = 8 * 1024 * 1024
WORKSPACE_MAX_DEPTH = 64

# These fields form the stable state contract for the independent Vue client.
CORE_LIST_FIELDS = (
    "orders",
    "shipments",
    "invoices",
    "payments",
    "expenses",
    "bonusSettlements",
    "workshopTasks",
    "taskTickets",
    "customers",
)
CORE_OBJECT_FIELDS = ("settings",)

# Legacy fields remain accepted so existing persisted workspaces can be upgraded
# without a destructive migration. New clients should only use the core fields.
LEGACY_LIST_FIELDS = (
    "expenseSubjectOptions",
    "orderExpenseCategoryOptions",
    "invoiceAttributeOptions",
    "paymentAttributeOptions",
    "logisticsModeOptions",
    "paymentMethodOptions",
    "invoiceTypeOptions",
    "paymentTermsOptions",
    "contractProductTypeOptions",
    "contractFeeOwnerOptions",
    "contractPaymentTermOptions",
    "productBrandOptions",
    "contractReviewCategoryOptions",
    "nonOrderShipmentContentModeOptions",
    "unloadRequirementOptions",
    "upstairsRequirementOptions",
    "installationRequirementOptions",
    "shippingFeeOwnerOptions",
    "internalOrderAttributeOptions",
    "arrivalPackageStatusOptions",
    "logisticsTickets",
    "urgeTickets",
    "nonOrderShipmentRecords",
    "financeOperationTasks",
    "paymentReceipts",
    "orderExpenseTasks",
    "fullExecutionSteps",
    "splitLibraryCategories",
)
LEGACY_OBJECT_FIELDS = (
    "contractFeeBudgetDefaults",
    "productLibraryServiceDefaults",
    "standardContractConfig",
    "contractApprovalConfig",
    "contractVoidConfig",
    "nonOrderFinanceRecords",
    "workshopScheduleState",
    "workshopExpectedFinishPreviewPlans",
    "workshopCompletionRatioSettings",
    "workshopCapacitySettings",
    "shipmentTimeFilterConfig",
    "splitCatalog",
)
LEGACY_NUMBER_FIELDS = (
    "salesRewardRate",
    "ownProductRewardRate",
    "netProfitRewardRate",
)

WORKSPACE_LIST_FIELDS = frozenset(CORE_LIST_FIELDS + LEGACY_LIST_FIELDS)
WORKSPACE_OBJECT_FIELDS = frozenset(CORE_OBJECT_FIELDS + LEGACY_OBJECT_FIELDS)
WORKSPACE_NUMBER_FIELDS = frozenset(LEGACY_NUMBER_FIELDS)
WORKSPACE_FIELDS = frozenset(
    {"schemaVersion"}
    | WORKSPACE_LIST_FIELDS
    | WORKSPACE_OBJECT_FIELDS
    | WORKSPACE_NUMBER_FIELDS
)
CORE_REQUIRED_FIELDS = ("schemaVersion",) + CORE_LIST_FIELDS + CORE_OBJECT_FIELDS


def _validate_json_text(value: str) -> None:
    if "\x00" in value:
        raise ValueError("工作区 JSON 字符串不能包含 NUL 字符")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("工作区 JSON 字符串包含无效 Unicode") from exc


def _is_finite_json_number(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return False


def _validate_json_tree(value) -> None:
    seen_containers: set[int] = set()
    stack = [(value, 0)]

    while stack:
        current, depth = stack.pop()
        if depth > WORKSPACE_MAX_DEPTH:
            raise ValueError(f"工作区 JSON 层级不能超过 {WORKSPACE_MAX_DEPTH} 层")

        if isinstance(current, dict):
            identity = id(current)
            if identity in seen_containers:
                raise ValueError("工作区数据不能包含循环或共享 JSON 容器")
            seen_containers.add(identity)
            for key, item in current.items():
                if not isinstance(key, str):
                    raise ValueError("工作区 JSON 对象键必须是字符串")
                _validate_json_text(key)
                stack.append((item, depth + 1))
            continue

        if isinstance(current, list):
            identity = id(current)
            if identity in seen_containers:
                raise ValueError("工作区数据不能包含循环或共享 JSON 容器")
            seen_containers.add(identity)
            stack.extend((item, depth + 1) for item in current)
            continue

        if isinstance(current, str):
            _validate_json_text(current)
        elif current is None or isinstance(current, bool):
            continue
        elif isinstance(current, (int, float)):
            if not _is_finite_json_number(current):
                raise ValueError("工作区 JSON 数字必须是有限且可安全表示的值")
        else:
            raise ValueError("工作区数据只能包含标准 JSON 值")


def default_workspace_data() -> dict:
    return {
        "schemaVersion": WORKSPACE_SCHEMA_VERSION,
        **{field: [] for field in CORE_LIST_FIELDS},
        **{field: {} for field in CORE_OBJECT_FIELDS},
    }


def normalize_workspace_data(value: dict | None) -> dict:
    normalized = default_workspace_data()
    if isinstance(value, dict):
        normalized.update(deepcopy(value))
    normalized["schemaVersion"] = WORKSPACE_SCHEMA_VERSION
    return normalized


def validate_workspace_data(value, *, partial: bool = False) -> dict:
    if not isinstance(value, dict):
        raise ValueError("工作区数据必须是对象")
    if partial and not value:
        raise ValueError("工作区局部更新不能为空")

    _validate_json_tree(value)

    unknown = sorted(set(value) - WORKSPACE_FIELDS)
    if unknown:
        raise ValueError(f"工作区包含未知字段：{'、'.join(unknown[:5])}")

    schema_version = value.get("schemaVersion")
    if not partial and (
        isinstance(schema_version, bool)
        or schema_version != WORKSPACE_SCHEMA_VERSION
    ):
        raise ValueError("工作区数据版本不受支持")
    if "schemaVersion" in value and (
        isinstance(schema_version, bool)
        or schema_version != WORKSPACE_SCHEMA_VERSION
    ):
        raise ValueError("工作区数据版本不受支持")

    for field in WORKSPACE_LIST_FIELDS:
        if field in value and not isinstance(value[field], list):
            raise ValueError(f"工作区字段 {field} 必须是数组")
    for field in CORE_LIST_FIELDS:
        if field in value and any(not isinstance(item, dict) for item in value[field]):
            raise ValueError(f"工作区字段 {field} 的数组项必须是对象")
    for field in WORKSPACE_OBJECT_FIELDS:
        if field in value and not isinstance(value[field], dict):
            raise ValueError(f"工作区字段 {field} 必须是对象")
    for field in WORKSPACE_NUMBER_FIELDS:
        item = value.get(field)
        if field in value and not _is_finite_json_number(item):
            raise ValueError(f"工作区字段 {field} 必须是有限数字")
    return deepcopy(value)


def workspace_json_schema() -> dict:
    properties = {
        "schemaVersion": {
            "type": "integer",
            "const": WORKSPACE_SCHEMA_VERSION,
            "default": WORKSPACE_SCHEMA_VERSION,
        },
    }
    for field in CORE_LIST_FIELDS:
        properties[field] = {
            "type": "array",
            "items": {"type": "object"},
            "default": [],
        }
    for field in CORE_OBJECT_FIELDS:
        properties[field] = {"type": "object", "default": {}}
    for field in LEGACY_LIST_FIELDS:
        properties[field] = {
            "type": "array",
            "items": {},
            "deprecated": True,
        }
    for field in LEGACY_OBJECT_FIELDS:
        properties[field] = {"type": "object", "deprecated": True}
    for field in LEGACY_NUMBER_FIELDS:
        properties[field] = {"type": "number", "deprecated": True}

    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:maijie:production-order-new:workspace:v1",
        "title": "Production Order Workspace",
        "type": "object",
        "required": list(CORE_REQUIRED_FIELDS),
        "additionalProperties": False,
        "properties": properties,
    }
