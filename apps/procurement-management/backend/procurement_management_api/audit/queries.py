from ..attachments.permissions import target
from .models import BusinessAction


def object_history(ctx, kind, pk):
    obj = target(ctx, kind, pk)
    return BusinessAction.objects.filter(
        object_type=obj._meta.model_name, object_id=obj.pk
    ).order_by("-created_at", "-id")
