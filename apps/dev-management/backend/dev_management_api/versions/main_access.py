"""Independent default-main authorization. Application roles never override it."""
from django.db import connection
from django.db.models import Q

from .models import MaterialDefinition, VersionBranch, VersionMainPermissionPolicy, VersionMainPermissionManagement
from ..shared.authentication import raw_request
from ..shared.exceptions import DomainError


def user_id(request):
    return str(getattr(raw_request(request), "auth_user_id", "") or "").strip()


def is_system_admin(request):
    return getattr(raw_request(request), "auth_can_use_system_admin", False) is True


def access_for_user(identity):
    policies = {row.main_kind: row for row in VersionMainPermissionPolicy.objects.all()}
    management = VersionMainPermissionManagement.objects.filter(key="default_mains").first()
    manage = bool(identity and management and identity in management.managers)
    result = {}
    for definition in MaterialDefinition.objects.all():
        kind = definition.pk
        row = policies.get(kind)
        # Deleted definitions retain read ACL solely for historical audit snapshots.
        write = bool(identity and row and identity in row.writers)
        result[kind] = {
            "read": bool(write or (identity and row and identity in row.readers)),
            "write": write and definition.is_active and definition.deleted_at is None,
            "manage": manage,
        }
    return result


def main_access(request):
    # Cache only for this request; revocations take effect on the next request.
    source = raw_request(request)
    if not hasattr(source, "_version_main_access"):
        source._version_main_access = access_for_user(user_id(source))
    return source._version_main_access


def has_main_access(request, action="read"):
    return any(item[action] for item in main_access(request).values())


def can_configure(request, kind):
    return is_system_admin(request) or main_access(request).get(kind, {}).get("manage", False)


def branch_kinds(request):
    source = raw_request(request)
    if hasattr(source, "_version_branch_kinds"):
        return source._version_branch_kinds
    rows = {row["id"]: row for row in VersionBranch.objects.all().values(
        "id", "parent_branch_id", "base_version__branch_id", "default_main_kind", "product_source", "product_archive_id", "custom_product_id", "branch_type", "material_area",
    )}
    result = {}
    for identity in rows:
        pending, seen, current = [], set(), identity
        kind = "__invalid__"
        while current in rows and current not in seen:
            if current in result:
                kind = result[current]
                break
            seen.add(current)
            pending.append(current)
            row = rows[current]
            if row["branch_type"] == "main" and (row["parent_branch_id"] is not None or row["base_version__branch_id"] is not None):
                break
            parent = rows.get(row["parent_branch_id"])
            if parent and any(row[key] != parent[key] for key in ("product_source", "product_archive_id", "custom_product_id", "material_area")):
                break
            if parent and row["base_version__branch_id"] != parent["id"]:
                break
            if row["default_main_kind"]:
                if row["branch_type"] == "main" and row["parent_branch_id"] is None and row["product_source"] == "archive":
                    kind = row["default_main_kind"]
                break
            if row["branch_type"] == "main" and row["parent_branch_id"] is None:
                kind = None
                break
            current = row["parent_branch_id"]
        for branch_id in pending:
            result[branch_id] = kind
    source._version_branch_kinds = result
    return result


def branch_kind(request, branch):
    kinds = branch_kinds(request)
    if branch.pk not in kinds:
        source = raw_request(request)
        del source._version_branch_kinds
        kinds = branch_kinds(request)
    return kinds.get(branch.pk, "__invalid__")


def can_write_branch(request, branch):
    kind = branch_kind(request, branch)
    if kind:
        return main_access(request).get(kind, {}).get("write", False)
    from ..access.permission_service import request_has_permission
    return request_has_permission(raw_request(request), "version.manage")


def require_branch_write(request, branch):
    if request is None:
        raise DomainError("版本写入需要操作身份", code="VERSION_MAIN_WRITE_FORBIDDEN", status_code=403)
    # Initialization can adopt an ordinary main while a request waits for its
    # root lock. Never authorize a write with the pre-lock ancestry snapshot.
    raw_request(request).__dict__.pop("_version_branch_kinds", None)
    kind = branch_kind(request, branch)
    if kind:
        policies = VersionMainPermissionPolicy.objects
        if connection.in_atomic_block:
            policies = policies.select_for_update()
        policy = policies.filter(main_kind=kind).first()
        identity = user_id(request)
        if not policy or identity not in (policy.readers + policy.writers):
            raise DomainError("版本线不存在", code="HTTP_404", status_code=404)
        if identity not in policy.writers:
            raise DomainError("没有该版本线的写入权限", code="VERSION_MAIN_WRITE_FORBIDDEN", status_code=403)
        if not MaterialDefinition.objects.filter(pk=kind, is_active=True, deleted_at__isnull=True).exists():
            raise DomainError("默认项已停用，只能查看历史内容", code="MATERIAL_DEFINITION_INACTIVE", status_code=409)
        return
    if not can_write_branch(request, branch):
        raise DomainError("没有该版本线的写入权限", code="VERSION_MAIN_WRITE_FORBIDDEN", status_code=403)


def scope_branches(request, queryset, legacy_scope):
    queryset = queryset.filter(deleted_at__isnull=True)
    kinds = branch_kinds(request)
    protected = [identity for identity, kind in kinds.items() if kind]
    allowed = [identity for identity in protected if main_access(request).get(kinds[identity], {}).get("read", False)]
    return queryset.filter(Q(pk__in=allowed) | Q(pk__in=legacy_scope(queryset.exclude(pk__in=protected)).values("pk")))


def scope_versions(request, queryset, legacy_scope):
    queryset = queryset.filter(deleted_at__isnull=True, branch__deleted_at__isnull=True)
    kinds = branch_kinds(request)
    protected = [identity for identity, kind in kinds.items() if kind]
    allowed = [identity for identity in protected if main_access(request).get(kinds[identity], {}).get("read", False)]
    return queryset.filter(Q(branch_id__in=allowed) | Q(pk__in=legacy_scope(queryset.exclude(branch_id__in=protected)).values("pk")))


def branch_access(request, branch):
    kind = branch_kind(request, branch)
    if kind:
        source = raw_request(request)
        if not hasattr(source, "_material_definitions"):
            source._material_definitions = {row.pk: row for row in MaterialDefinition.objects.all()}
        definition = source._material_definitions.get(kind)
        metadata = ({"definitionId": kind, "kind": definition.kind, "materialArea": definition.material_area,
                     "sortOrder": definition.sort_order, "isActive": definition.is_active} if definition else {})
        return {**main_access(request).get(kind, {"read": False, "write": False}), "mainKind": kind, **metadata}
    return {"read": True, "write": can_write_branch(request, branch), "mainKind": None}


def attachment_kinds(request):
    source = raw_request(request)
    if not hasattr(source, "_version_attachment_kinds"):
        from ..attachments.models import VersionAttachment
        kinds, result = branch_kinds(request), {}
        for identity, branch_id in VersionAttachment.objects.exclude(attachment_id=None).values_list(
            "attachment_id", "version_log__branch_id",
        ):
            kind = kinds.get(branch_id, "__invalid__")
            if kind:
                result.setdefault(identity, set()).add(kind)
        from ..attachments.models import DevelopmentMaterialAttachment
        for identity, kind in DevelopmentMaterialAttachment.objects.filter(workspace__definition__isnull=False).values_list("attachment_id", "workspace__definition_id"):
            result.setdefault(identity, set()).add(kind)
        source._version_attachment_kinds = result
    return source._version_attachment_kinds


def invalidate_attachment_access(request):
    if request is not None:
        source = raw_request(request)
        source.__dict__.pop("_version_attachment_kinds", None)


def protected_attachment_allowed(request, attachment, *, write=False):
    if request is None:
        return True  # Only serializers without a HTTP request use this compatibility path.
    return all(main_access(request).get(kind, {}).get("write" if write else "read", False)
               for kind in attachment_kinds(request).get(attachment.pk, ()))


def attachment_content_url(request, attachment):
    if request is not None and attachment_kinds(request).get(attachment.pk):
        return f"/api/dev-management/attachments/{attachment.pk}/download"
    return attachment.url


def can_read_branch(request, branch):
    kind = branch_kind(request, branch)
    if kind:
        return main_access(request).get(kind, {}).get("read", False)
    from ..access.permission_service import scope_version_branch_queryset
    return scope_version_branch_queryset(raw_request(request), VersionBranch.objects.filter(pk=branch.pk)).exists()


def inactive_branch_ids():
    pending = set(VersionBranch.objects.filter(default_main_kind__in=MaterialDefinition.objects.filter(is_active=False).values("pk")).values_list("pk", flat=True))
    result = set(pending)
    while pending:
        pending = set(VersionBranch.objects.filter(parent_branch_id__in=pending).values_list("pk", flat=True)) - result
        result.update(pending)
    return result
