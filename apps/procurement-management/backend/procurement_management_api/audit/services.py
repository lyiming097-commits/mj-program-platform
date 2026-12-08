from .models import BusinessAction
from ..shared.serializers import wire


def log(ctx, obj, action, detail=None, *, object_type=None):
    from ..settings.timing import on_business_action
    on_business_action(ctx, obj, action, detail)
    return BusinessAction.objects.create(
        ledger_id=getattr(obj, "ledger_id", None),
        object_type=object_type or obj._meta.model_name,
        object_id=obj.pk,
        action=action,
        effective_user_id=ctx.user_id,
        actor_user_id=ctx.actor_user_id,
        is_proxy=ctx.is_proxy,
        detail=wire(detail or {}),
        created_by_user_id=ctx.user_id,
    )
