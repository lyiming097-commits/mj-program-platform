from django.db import transaction
from ..shared.services import get_locked, touch
from ..shared.errors import require
from ..shared.serializers import wire
from ..audit.services import log
from ..models import AppConfigurationRevision
from .models import ProgressView, UserWorkspacePreference


@transaction.atomic
def save_view(ctx, data, pk=None):
    ctx.require_business()
    if pk:
        obj = get_locked(
            ProgressView.objects.filter(user_id=ctx.user_id),
            pk,
            data["expectedVersion"],
        )
    else:
        obj = ProgressView(user_id=ctx.user_id, created_by_user_id=ctx.user_id)
    obj.name, obj.configuration = data["name"], wire(data["configuration"])
    if pk:
        touch(obj, ctx)
    else:
        obj.save()
    log(ctx, obj, "save_personal_view")
    return obj


@transaction.atomic
def save_preference(ctx, data):
    ctx.require_business()
    # Serialize first creation too; no last-write-wins upsert. Older development
    # databases may predate the marker row created by migration 0003, so repair
    # that state here instead of turning the first account switch into a 500.
    marker, _ = AppConfigurationRevision.objects.get_or_create(
        key="workspace-preferences"
    )
    AppConfigurationRevision.objects.select_for_update(no_key=True).get(
        pk=marker.pk
    )
    obj = UserWorkspacePreference.objects.filter(
        user_id=ctx.user_id, workspace=data["workspace"]
    ).first()
    if obj:
        from ..shared.services import check_version

        check_version(obj, data["expectedVersion"])
    else:
        require(
            data["expectedVersion"] == 0,
            "个人工作区配置已变化",
            code="VERSION_CONFLICT",
            status=409,
        )
        obj = UserWorkspacePreference(
            user_id=ctx.user_id,
            workspace=data["workspace"],
            created_by_user_id=ctx.user_id,
        )
    obj.configuration = wire(data["configuration"])
    if obj._state.adding:
        obj.save()
    else:
        touch(obj, ctx)
    return obj


@transaction.atomic
def delete_view(ctx, pk, data):
    ctx.require_business()
    obj = get_locked(
        ProgressView.objects.filter(user_id=ctx.user_id), pk, data["expectedVersion"]
    )
    log(ctx, obj, "delete_personal_view")
    obj.delete()
