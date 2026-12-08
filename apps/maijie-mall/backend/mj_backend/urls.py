from django.urls import include, path

from maijie_mall_api.views import health, health_live, health_ready, media_file


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/health/live", health_live, name="health-live"),
    path("api/health/ready", health_ready, name="health-ready"),
    path("api/maijie-mall/", include("maijie_mall_api.urls")),
    path("api/internal/maijie-mall/", include("maijie_mall_api.internal_urls")),
    path("maijie-mall-media/<path:path>", media_file, name="maijie-mall-media"),
]
