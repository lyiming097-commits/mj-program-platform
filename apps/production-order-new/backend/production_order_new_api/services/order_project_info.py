"""The final order's project snapshot; source CRM records remain independently owned."""
import re
from datetime import date

WORK_FIELDS = {
    "工程": ("integrationEngineeringArea", "工程施工面积"),
    "布线": ("integrationWiringClassrooms", "布线教室"),
    "设备": ("integrationEquipmentClassrooms", "设备教室"),
    "家具": ("integrationFurnitureClassrooms", "家具教室"),
}
PRESETS = {"工程+设备+家具", "工程+设备", "工程+家具", "布线+设备", "布线+家具", "工程"}
REQUIRED = {"customerId": "终端用户", "projectTime": "项目时间"}
# Preserve historical snapshots without requiring fields removed from the order form.
LEGACY_SNAPSHOT_KEYS = {"purchaseNeed", "classroomCount", "canParticipate", "cannotParticipate"}
STRING_KEYS = {*REQUIRED, "orderType", "totalAmount", "customerName", "dealerCustomerId", "dealerCustomerName",
               "solutionOwnerUserId", "solutionOwnerName", "expectedCompletionStartDate", "expectedCompletionEndDate",
               *(key for key, _ in WORK_FIELDS.values()), *LEGACY_SNAPSHOT_KEYS}


def normalize_project_info(value, *, strict=True):
    if not isinstance(value, dict):
        raise ValueError("订单项目资料格式不正确")
    result = {"version": 1}
    for key in sorted(STRING_KEYS):
        raw = value.get(key)
        if strict and (isinstance(raw, (dict, list, bool)) or len(str(raw or "")) > 10000):
            raise ValueError("订单项目资料字段格式不正确")
        result[key] = str(raw if raw is not None else "").strip()
    for key in ("participants", "participantUserIds", "integrationWorkTypes"):
        raw = value.get(key, [])
        if strict and (not isinstance(raw, list) or len(raw) > 200 or any(not isinstance(item, str) or len(item) > 256 for item in raw)):
            raise ValueError("订单项目资料选项格式不正确")
        result[key] = [str(item).strip() for item in raw if str(item).strip()] if isinstance(raw, list) else []
    result["deadlineMustFinish"] = value.get("deadlineMustFinish") if isinstance(value.get("deadlineMustFinish"), bool) else None
    if not strict:
        return result
    if value.get("version") != 1 or isinstance(value.get("version"), bool):
        raise ValueError("订单项目资料版本不正确，请刷新后重试")
    for key, label in REQUIRED.items():
        if not result[key]:
            raise ValueError(f"请填写{label}")
    if result["orderType"] not in {"产品销售", "项目销售"}:
        raise ValueError("请选择订单类型")
    month = result["projectTime"]
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month) or month.startswith("0000"):
        raise ValueError("项目时间须为有效年月")
    return result
