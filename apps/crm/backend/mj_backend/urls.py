from django.http import JsonResponse
from django.urls import include, path

from crm_api.crm.views import visit_photo_download


def health(request):
    return JsonResponse({"ok": True, "service": "crm-backend"})


urlpatterns = [
    path("api/health/", health, name="health"),
    path("api/", include("crm_api.crm_urls")),
    path("images/<path:media_path>", visit_photo_download, name="crm_visit_photo_download"),
]
