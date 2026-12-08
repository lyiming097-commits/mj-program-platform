"""Project-scoped requirement creation and additive association mutations."""
from django.db import transaction

from ..access.permission_service import request_can_manage_project
from ..catalogs.archive_links import scope_key
from ..requirements.archive_classification import (
    archive_kind, classification_writer, software_links,
)
from ..requirements.services import RequirementService
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError
from ..software_defects.services import SoftwareDefectService
from .locking import lock_project
from .products import project_product_records, project_products_payload
from .services import ProjectService


def require_management(project, request):
    if not request_can_manage_project(raw_request(request), project):
        raise DomainError("无权管理该项目的需求", code="PROJECT_MANAGEMENT_FORBIDDEN", status_code=403)


def requirement_management(project, request, context, *, kind):
    """Read eligibility in batches; writes still validate the live product again."""
    can_manage = request_can_manage_project(raw_request(request), project)
    result = {"canManage": can_manage, "createProducts": [],
              "stage": ProjectService._requirement_stage_for_project(project)}
    if not can_manage:
        return result
    products = project_products_payload(project, context)
    custom_kinds = {row.custom_product_id: row.custom_product.tree.product_type
                    for row in project_product_records(project) if row.custom_product_id}
    software_keys = set(software_links().values_list("scope_key", flat=True))
    for product in products:
        if product["productIsActive"] is not True or product["productIsDeleted"]:
            continue
        if product["productSource"] == "custom":
            product_kind = custom_kinds.get(product["customProductId"])
        else:
            product_kind = "software" if scope_key({
                "productScopeLevel": "product", "productArchiveId": product["productArchiveId"],
            }) in software_keys else "hardware"
        if product_kind == kind:
            result["createProducts"].append(product)
    # Unknown catalog state must not masquerade as an empty eligible set.
    if any(row["productIsActive"] is None and row["productIsDeleted"] is not True for row in products):
        result["error"] = "产品目录暂不可用，请刷新后重试"
    return result


@transaction.atomic
@classification_writer
def create_project_requirement(*, project, data, request, kind):
    project = lock_project(project.pk)
    require_management(project, request)
    source = data.get("product_source", "custom" if kind == "software" else "archive")
    product_id = data.get("custom_scope_node_id") if source == "custom" else data.get("product_archive_id")
    expected_level = "customProduct" if source == "custom" else "product"
    if not product_id or data.get("product_scope_level", expected_level) != expected_level:
        raise DomainError("请选择当前项目的有效产品", code="PROJECT_REQUIREMENT_PRODUCT_REQUIRED")
    records = project_product_records(project)
    record = next((row for row in records if row.product_source == source and (
        row.custom_product_id if source == "custom" else row.product_archive_id
    ) == product_id), None)
    if record is None:
        raise DomainError("需求产品不属于当前项目", code="PROJECT_REQUIREMENT_PRODUCT_OUT_OF_SCOPE", status_code=403)
    service = SoftwareDefectService if kind == "software" else RequirementService
    actual_kind = record.custom_product.tree.product_type if source == "custom" else archive_kind({
        "product_source": "archive", "product_scope_level": "product", "product_archive_id": product_id,
    })
    if actual_kind != kind:
        raise DomainError("该产品不支持所选需求类型", code="PROJECT_REQUIREMENT_PRODUCT_TYPE_MISMATCH", status_code=409)
    # Ordinary creation validates the live product, visibility and all form fields.
    item = service.create(data=data, request=request)
    if kind == "software":
        ProjectService.link_software_defect(project=project, defect=item, request=request)
    else:
        ProjectService.link_requirement(project=project, requirement=item, request=request)
    return item, project


@transaction.atomic
def set_project_requirements(*, project, ids, request, kind, mode="replace"):
    project = lock_project(project.pk)
    require_management(project, request)
    field = "softwareDefectIds" if kind == "software" else "requirementIds"
    if mode == "append":
        links = project.software_defect_links if kind == "software" else project.requirement_links
        key = "software_defect_id" if kind == "software" else "requirement_id"
        ids = list(dict.fromkeys([*links.values_list(key, flat=True), *ids]))
    return ProjectService.update(project=project, data={field: ids}, request=request)
