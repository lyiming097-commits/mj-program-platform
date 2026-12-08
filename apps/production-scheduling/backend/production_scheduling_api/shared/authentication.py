from dataclasses import dataclass
from rest_framework.authentication import BaseAuthentication


def raw_request(request):
    return getattr(request, "_request", request)


@dataclass(frozen=True)
class Principal:
    user_id: str

    @property
    def is_authenticated(self):
        return bool(self.user_id)


class PlatformAuthentication(BaseAuthentication):
    def authenticate(self, request):
        user_id = str(getattr(raw_request(request), "auth_user_id", "") or "")
        return (Principal(user_id), None) if user_id else None

    def authenticate_header(self, request):
        return "Bearer"
