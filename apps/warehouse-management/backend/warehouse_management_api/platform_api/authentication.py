from __future__ import annotations

from dataclasses import dataclass

from rest_framework.authentication import BaseAuthentication


@dataclass(frozen=True)
class ExternalPrincipal:
    """Read-only identity projected from the platform auth middleware."""

    user_id: str
    name: str = ""
    actor_user_id: str = ""
    actor_name: str = ""
    is_proxy: bool = False
    can_use_system_admin: bool = False

    @property
    def is_authenticated(self) -> bool:
        return bool(self.user_id)

    @property
    def pk(self) -> str:
        return self.user_id


def raw_request(request):
    return getattr(request, "_request", request)


def principal_from_request(request) -> ExternalPrincipal | None:
    source = raw_request(request)
    user_id = str(getattr(source, "auth_user_id", "") or "").strip()
    if not user_id:
        return None
    return ExternalPrincipal(
        user_id=user_id,
        name=str(getattr(source, "auth_user_name", "") or "").strip(),
        actor_user_id=str(getattr(source, "auth_actor_user_id", "") or "").strip(),
        actor_name=str(getattr(source, "auth_actor_name", "") or "").strip(),
        is_proxy=bool(getattr(source, "auth_is_proxy", False)),
        can_use_system_admin=bool(getattr(source, "auth_can_use_system_admin", False)),
    )


class PlatformAuthentication(BaseAuthentication):
    """Adapt the existing platform middleware identity to DRF."""

    def authenticate(self, request):
        principal = principal_from_request(request)
        if principal is None:
            return None
        claims = getattr(raw_request(request), "auth_token_claims", None)
        return principal, claims

    def authenticate_header(self, request) -> str:
        return "Bearer"
