"""Manual project grading, including read-only projection of legacy combinations."""
from .services import DomainValidationError


PROJECT_IMPORTANCE_LEVELS = ("常规", "特殊", "重要")
PROJECT_AMOUNT_LEVELS = ("小", "中", "大")
PRESALES_PROJECT_LEVELS = tuple(
    f"{importance}，金额{amount}"
    for importance in PROJECT_IMPORTANCE_LEVELS for amount in PROJECT_AMOUNT_LEVELS
)
LEVEL_FIELDS = ("projectImportanceLevel", "projectAmountLevel")


def project_level_fields(info):
    info = info if isinstance(info, dict) else {}
    if any(key in info for key in LEVEL_FIELDS):
        importance = info.get(LEVEL_FIELDS[0]) or ""
        amount = info.get(LEVEL_FIELDS[1]) or ""
    else:
        level = info.get("projectLevel") or ""
        importance, amount = level.split("，金额") if level in PRESALES_PROJECT_LEVELS else ("", "")
    return {LEVEL_FIELDS[0]: importance, LEVEL_FIELDS[1]: amount,
            "projectLevel": f"{importance}，金额{amount}" if importance and amount else ""}


def project_level_label(info, *, empty="未填写"):
    parts = project_level_fields(info)
    importance, amount = (parts[key] for key in LEVEL_FIELDS)
    if not importance and not amount:
        return empty
    return f"{importance or '重要等级待完善'}，金额{amount or '待完善'}"


def _choice(value, choices, label):
    if value is None:
        return ""
    if not isinstance(value, str) or (value.strip() and value.strip() not in choices):
        raise DomainValidationError(f"请选择有效的{label}", code="INVALID_PROJECT_LEVEL")
    return value.strip()


def normalize_project_levels(value, previous=None):
    previous = project_level_fields(previous)
    legacy = (_choice(value["projectLevel"], PRESALES_PROJECT_LEVELS, "项目等级")
              if "projectLevel" in value else None)
    if any(key in value for key in LEVEL_FIELDS):
        parts = {key: _choice(value.get(key, previous[key]), choices, label)
                 for key, choices, label in zip(LEVEL_FIELDS,
                     (PROJECT_IMPORTANCE_LEVELS, PROJECT_AMOUNT_LEVELS), ("重要等级", "金额等级"))}
        result = project_level_fields(parts)
        if legacy is not None and legacy != result["projectLevel"]:
            raise DomainValidationError("项目等级与重要等级、金额等级不一致，请重新核对",
                                        code="CONFLICTING_PROJECT_LEVEL")
        return result
    # An unchanged old empty combination must not erase a partially filled grade.
    if legacy is None or legacy == previous["projectLevel"]:
        return previous
    return project_level_fields({"projectLevel": legacy})
