"""Shared authentication and request-security helpers for platform Apps."""

from .client import AuthIntrospectionError, extract_request_auth_token, introspect_auth_token
from .middleware import (
    AuthTokenMiddleware,
    authentication_error_response,
    validate_introspection_identity,
)
from .security import SameOriginWriteMiddleware

__all__ = [
    "AuthIntrospectionError",
    "AuthTokenMiddleware",
    "SameOriginWriteMiddleware",
    "authentication_error_response",
    "extract_request_auth_token",
    "introspect_auth_token",
    "validate_introspection_identity",
]
