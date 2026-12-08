from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import AttachmentViewSet, attachment_preview_script_asset


router = DefaultRouter(trailing_slash=False)
router.register("", AttachmentViewSet, basename="attachment")
urlpatterns = [
    path(
        "preview-assets/<str:token>.js",
        attachment_preview_script_asset,
        name="attachment-preview-script-asset",
    ),
    *router.urls,
]
