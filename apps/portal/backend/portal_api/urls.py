from django.urls import path

from .views import (
    portal_health,
    portal_modules,
    portal_session,
)


urlpatterns = [
    path("portal/health", portal_health, name="portal_health"),
    path("portal/session", portal_session, name="portal_session"),
    path("portal/modules", portal_modules, name="portal_modules"),
]
