from django.urls import path

from .views import HealthAPIView, HealthLiveAPIView, HealthReadyAPIView, MetadataAPIView, SessionAPIView


urlpatterns = [
    path("health/", HealthAPIView.as_view(), name="app-health"),
    path("health/live", HealthLiveAPIView.as_view(), name="app-health-live"),
    path("health/ready", HealthReadyAPIView.as_view(), name="app-health-ready"),
    path("session/", SessionAPIView.as_view(), name="session"),
    path("metadata", MetadataAPIView.as_view(), name="metadata"),
]
