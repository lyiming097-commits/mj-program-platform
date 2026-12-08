from django.db import transaction
from ..models import AppConfigurationRevision
from ..permissions import _validate_permission_targets
from ..shared.errors import require
from .models import BusinessRoleRule


@transaction.atomic
def replace_rules(ctx, data):
    require(
        str(data["orgRevision"]) == str(ctx.org_revision),
        "组织目录已更新，请重新核对",
        code="ORG_REVISION_CONFLICT",
        status=409,
    )
    revision, _ = AppConfigurationRevision.objects.get_or_create(key="business-roles")
    revision = AppConfigurationRevision.objects.select_for_update().get(pk=revision.pk)
    require(
        str(revision.revision) == str(data["revision"]),
        "业务角色权限配置已更新",
        code="REVISION_CONFLICT",
        status=409,
    )
    normalized, seen = [], set()
    for item in data["items"]:
        key = (item["role"], item["scopeType"], item["targetId"])
        require(key not in seen, "业务角色权限规则重复")
        seen.add(key)
        normalized.append(
            {
                "role": item["role"],
                "scope_type": item["scopeType"],
                "target_id": item["targetId"],
                "target_name": "",
                "sort_order": item["sortOrder"],
            }
        )
    try:
        _validate_permission_targets(
            normalized, departments=ctx.departments, employees=ctx.employees
        )
    except ValueError as exc:
        require(False, str(exc))
    BusinessRoleRule.objects.all().delete()
    BusinessRoleRule.objects.bulk_create(
        [BusinessRoleRule(**x, created_by_user_id=ctx.user_id) for x in normalized]
    )
    revision.revision += 1
    revision.save()
    # Configuration IDs use bigint and are not object UUIDs.
    from ..audit.models import BusinessAction

    BusinessAction.objects.create(
        object_type="business_roles",
        action="replace",
        effective_user_id=ctx.user_id,
        actor_user_id=ctx.actor_user_id,
        is_proxy=ctx.is_proxy,
        detail={
            "revision": str(revision.revision),
            "orgRevision": str(ctx.org_revision),
            "rules": normalized,
        },
        created_by_user_id=ctx.user_id,
    )
    return revision
