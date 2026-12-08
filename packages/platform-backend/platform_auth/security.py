from __future__ import annotations

from urllib.parse import urlsplit

from django.conf import settings
from django.http import JsonResponse

from .client import AUTH_COOKIE_NAME, extract_bearer_token


UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def normalized_origin(value: str) -> str:
    try:
        parsed = urlsplit(str(value or "").strip())
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        return ""
    if parsed.scheme.lower() not in {"http", "https"} or not hostname:
        return ""
    scheme = parsed.scheme.lower()
    default_port = 443 if scheme == "https" else 80
    authority = hostname.lower()
    if ":" in authority:
        authority = f"[{authority}]"
    if port and port != default_port:
        authority = f"{authority}:{port}"
    return f"{scheme}://{authority}"


class SameOriginWriteMiddleware:
    protected_prefixes = ("/api/",)
    excluded_prefixes: tuple[str, ...] = ()
    allow_trusted_origins = False

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not self._is_protected(request):
            return self.get_response(request)

        # Bearer credentials are explicit and are not susceptible to cookie CSRF.
        if extract_bearer_token(request.headers.get("Authorization")):
            return self.get_response(request)

        fetch_site = str(request.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if fetch_site == "cross-site":
            return self._reject()

        source = str(request.headers.get("Origin") or "").strip()
        if not source:
            source = str(request.headers.get("Referer") or "").strip()
        if source:
            if normalized_origin(source) not in self._allowed_origins(request):
                return self._reject()
            return self.get_response(request)

        if fetch_site == "same-origin":
            return self.get_response(request)

        # Embedded webviews can report same-site for requests whose explicit
        # Origin/Referer is still an exact allowed origin. Without that
        # affirmative source evidence, same-site alone is not sufficient.
        if fetch_site == "same-site":
            return self._reject()

        # Cookie authentication requires affirmative same-origin browser evidence.
        if str(request.COOKIES.get(AUTH_COOKIE_NAME) or "").strip() or fetch_site:
            return self._reject()
        return self.get_response(request)

    def _is_protected(self, request) -> bool:
        path = str(request.path or "")
        return (
            request.method.upper() in UNSAFE_METHODS
            and any(path.startswith(prefix) for prefix in self.protected_prefixes)
            and not any(path.startswith(prefix) for prefix in self.excluded_prefixes)
        )

    def _allowed_origins(self, request) -> set[str]:
        scheme = "https" if request.is_secure() else "http"
        origins = {normalized_origin(f"{scheme}://{request.get_host()}")}
        if self.allow_trusted_origins:
            origins.update(
                origin
                for origin in (
                    normalized_origin(value)
                    for value in getattr(settings, "CSRF_TRUSTED_ORIGINS", ())
                )
                if origin
            )
        return origins

    @staticmethod
    def _reject() -> JsonResponse:
        return JsonResponse(
            {
                "ok": False,
                "code": "CROSS_ORIGIN_WRITE_BLOCKED",
                "error": "Cross-origin write request is not allowed",
            },
            status=403,
        )
