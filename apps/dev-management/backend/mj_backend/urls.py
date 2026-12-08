from dev_management_api.projects.tasks import internal_weekly_reports_maintain
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

from dev_management_api.platform_api.views import HealthAPIView, HealthLiveAPIView, HealthReadyAPIView
from dev_management_api.catalogs.views import internal_product_catalog_refresh
from dev_management_api.attachments.views import internal_version_attachment_purge


urlpatterns = [
    path("internal/dev-management/weekly-reports/maintain", internal_weekly_reports_maintain),
    path("api/health/", HealthAPIView.as_view(), name="health"),
    path("api/health/live", HealthLiveAPIView.as_view(), name="health-live"),
    path("api/health/ready", HealthReadyAPIView.as_view(), name="health-ready"),
    path("api/dev-management/", include("dev_management_api.urls")),
    path(
        "internal/dev-management/v1/",
        include("dev_management_api.requirements.mall_urls"),
    ),
    path(
        "internal/dev-management/v1/",
        include("dev_management_api.versions.internal_urls"),
    ),
    path(
        "internal/dev-management/product-catalog/refresh",
        internal_product_catalog_refresh,
        name="internal-product-catalog-refresh",
    ),
    path(
        "internal/dev-management/version-attachments/purge",
        internal_version_attachment_purge,
        name="internal-version-attachment-purge",
    ),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
