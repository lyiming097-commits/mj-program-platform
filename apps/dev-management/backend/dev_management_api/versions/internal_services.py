"""Read-only, product-scoped queries. No catalog calls or initialization."""

from django.core.paginator import EmptyPage, Paginator
from django.db.models import F, Prefetch

from ..attachments.models import VersionAttachment
from ..shared.exceptions import DomainError
from .internal_serializers import InternalBranchSerializer, InternalVersionSerializer
from .models import VersionBranch, VersionLog
from .services import VersionService


MAX_ID = 2**63 - 1


def validate_id(value):
    if type(value) is not int or not 1 <= value <= MAX_ID:
        raise DomainError("ID 必须为有效的正整数", code="INVALID_REQUEST", status_code=400)
    return value


def available_attachment_links():
    return VersionAttachment.objects.filter(
        retention_deleted_at__isnull=True,
        retention_purged_at__isnull=True,
        attachment__isnull=False,
        attachment__deleted_at__isnull=True,
    ).select_related("attachment").order_by("sort_order", "id")


def _positive_parameter(params, name, default, maximum):
    values = params.getlist(name)
    if not values:
        return default
    value = values[0]
    if (
        len(values) != 1 or len(value) > 19 or not value.isascii()
        or not value.isdecimal() or not 1 <= int(value) <= maximum
    ):
        raise DomainError(f"{name} 参数无效", code="INVALID_REQUEST", status_code=400)
    return int(value)


def main_branch_ids(product_archive_id, main_kind):
    """Resolve the stable default main and all descendants, including inactive ones."""
    from .models import MaterialDefinition
    if not MaterialDefinition.objects.filter(pk=main_kind, kind="main", deleted_at__isnull=True).exists():
        raise DomainError("主干类型无效", code="INVALID_REQUEST", status_code=400)
    rows = list(VersionBranch.objects.filter(
        product_source=VersionBranch.PRODUCT_SOURCE_ARCHIVE,
        product_archive_id=product_archive_id,
        deleted_at__isnull=True,
    ).values("id", "parent_branch_id", "default_main_kind"))
    children = {}
    pending = []
    for row in rows:
        children.setdefault(row["parent_branch_id"], []).append(row["id"])
        if row["default_main_kind"] == main_kind:
            pending.append(row["id"])
    result = set()
    while pending:
        branch_id = pending.pop()
        if branch_id not in result:
            result.add(branch_id)
            pending.extend(children.get(branch_id, ()))
    return result


def product_versions(product_archive_id, params, *, main_kind=None):
    validate_id(product_archive_id)
    page = _positive_parameter(params, "page", 1, MAX_ID)
    page_size = _positive_parameter(params, "pageSize", 20, 100)
    inactive_values = params.getlist("includeInactive")
    if len(inactive_values) > 1 or (inactive_values and inactive_values[0] not in {"true", "false"}):
        raise DomainError("includeInactive 必须为 true 或 false", code="INVALID_REQUEST", status_code=400)
    include_inactive = not inactive_values or inactive_values[0] == "true"
    branches = VersionService.branch_queryset({
        "productSource": VersionBranch.PRODUCT_SOURCE_ARCHIVE,
        "productArchiveId": product_archive_id,
        "includeInactive": "true" if include_inactive else "false",
    })
    versions = VersionLog.objects.filter(
        deleted_at__isnull=True,
        branch__deleted_at__isnull=True,
        branch__product_source=VersionBranch.PRODUCT_SOURCE_ARCHIVE,
        branch__product_archive_id=product_archive_id,
    ).select_related("branch").prefetch_related(
        "verifications",
        Prefetch("attachment_links", queryset=available_attachment_links(), to_attr="available_attachment_links"),
    ).order_by(F("release_date").desc(nulls_last=True), "-id")
    if not include_inactive:
        versions = versions.filter(branch__status=VersionBranch.STATUS_ACTIVE)
    if main_kind is not None:
        branch_ids = main_branch_ids(product_archive_id, main_kind)
        branches = branches.filter(pk__in=branch_ids)
        versions = versions.filter(branch_id__in=branch_ids)
    paginator = Paginator(versions, page_size)
    try:
        current_page = paginator.page(page)
    except EmptyPage as exc:
        raise DomainError("page 超出可用页数", code="INVALID_PAGE", status_code=400) from exc
    return {
        **({"mainKind": main_kind} if main_kind is not None else {}),
        "productArchiveId": product_archive_id,
        "branches": InternalBranchSerializer(branches, many=True).data,
        "items": InternalVersionSerializer(current_page.object_list, many=True).data,
        "page": page,
        "pageSize": page_size,
        "total": paginator.count,
        "totalPages": paginator.num_pages,
    }


def product_version_attachment(product_archive_id, version_id, attachment_id, *, main_kind=None):
    for value in (product_archive_id, version_id, attachment_id):
        validate_id(value)
    links = available_attachment_links()
    if main_kind is not None:
        links = links.filter(version_log__branch_id__in=main_branch_ids(product_archive_id, main_kind))
    link = links.filter(
        version_log_id=version_id,
        version_log__deleted_at__isnull=True,
        version_log__branch__deleted_at__isnull=True,
        version_log__branch__product_source=VersionBranch.PRODUCT_SOURCE_ARCHIVE,
        version_log__branch__product_archive_id=product_archive_id,
        attachment_id=attachment_id,
    ).first()
    if link is None:
        raise DomainError("版本附件不存在或已不可读取", code="ATTACHMENT_NOT_FOUND", status_code=404)
    return link.attachment
