from uuid import uuid4

from .authentication import raw_request
from ..application.actor import Actor
from ..application.errors import DomainError


def actor_from_request(request):
    source = raw_request(request)
    user_id = str(getattr(source, "auth_user_id", "") or "").strip()
    if not user_id:
        raise DomainError("需要登录", code="MISSING_AUTH_TOKEN", status_code=401)
    name = str(getattr(source, "auth_user_name", "") or "")
    return Actor(user_id, name, str(getattr(source, "auth_actor_user_id", "") or user_id),
                 str(getattr(source, "auth_actor_name", "") or name),
                 str(source.headers.get("X-Request-Id", "") or uuid4().hex)[:64])
