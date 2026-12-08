"""Stable document-area identities shared by version trees and file workspaces."""
from .exceptions import DomainError

MATERIAL_AREA_CHOICES = (("production", "生产资料"), ("development", "开发资料"))
DEFAULT_MAIN_AREAS = {"structure": "production", "circuit": "production", "firmware": "production", "schematic": "development"}


def require_independent_material_creation(product_source):
    if product_source == "archive":
        raise DomainError(
            "产品档案的主干和资料夹请到“系统设置 → 权限分配 → 版本主干读写权限”统一新增",
            code="ARCHIVE_MATERIAL_TOP_LEVEL_MANAGED", status_code=403,
        )


def material_area(data, default=None):
    area = data.get("materialArea", default)
    if (area is not None or "materialArea" in data) and (not isinstance(area, str) or area not in dict(MATERIAL_AREA_CHOICES)):
        raise DomainError("资料区无效", code="MATERIAL_AREA_INVALID")
    return area


def check_material_area(actual, data):
    requested = material_area(data)
    if requested is not None and requested != actual:
        raise DomainError("内容不属于当前资料区", code="MATERIAL_AREA_MISMATCH", status_code=404)
