"""Serialize tree mutations on the root main, before locking versions or files."""
from django.db import connection

from .models import VersionBranch
from ..shared.exceptions import DomainError


def _root_id(branch_id, *, include_deleted=False):
    seen = set()
    child = None
    while branch_id and branch_id not in seen:
        seen.add(branch_id)
        row = VersionBranch.objects.filter(pk=branch_id).values(
            "id", "branch_type", "parent_branch_id", "base_version_id",
            "base_version__branch_id", "product_source", "product_archive_id",
            "custom_product_id", "material_area", "deleted_at",
        ).first()
        if row is None or (row["deleted_at"] is not None and not include_deleted):
            raise DomainError("版本线不存在或已删除", code="VERSION_BRANCH_NOT_FOUND", status_code=404)
        if child and (
            child["base_version__branch_id"] != row["id"]
            or any(child[key] != row[key] for key in ("product_source", "product_archive_id", "custom_product_id", "material_area"))
        ):
            break
        if row["branch_type"] == VersionBranch.TYPE_MAIN:
            if row["parent_branch_id"] is None and row["base_version_id"] is None:
                return row["id"]
            break
        child = row
        branch_id = row["parent_branch_id"]
    raise DomainError("版本线层级或来源关系异常", code="VERSION_MAIN_DELETE_CONFLICT", status_code=409)


def lock_branch_roots(branch_ids, *, include_deleted=False):
    if not connection.in_atomic_block:
        raise RuntimeError("Root branch locks require a transaction")
    branch_ids = sorted(set(branch_ids))
    roots = sorted({_root_id(identity, include_deleted=include_deleted) for identity in branch_ids})
    list(VersionBranch.objects.select_for_update(of=("self",)).filter(pk__in=roots).order_by("pk"))
    # A delete may have committed while this transaction was waiting for its root.
    for identity in branch_ids:
        if _root_id(identity, include_deleted=include_deleted) not in roots:
            raise DomainError("版本线层级已变化，请刷新", code="VERSION_MAIN_DELETE_CONFLICT", status_code=409)
    return roots


def lock_branch(branch_id):
    lock_branch_roots([branch_id])
    branch = VersionBranch.objects.select_for_update(of=("self",)).select_related(
        "parent_branch", "base_version", "custom_product__tree",
    ).filter(pk=branch_id, deleted_at__isnull=True).first()
    if branch is None:
        raise DomainError("版本线不存在或已删除", code="VERSION_BRANCH_NOT_FOUND", status_code=404)
    return branch
