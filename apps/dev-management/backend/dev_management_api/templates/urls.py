from rest_framework.routers import DefaultRouter

from .views import TemplateViewSet


router = DefaultRouter(trailing_slash=False)
router.register("", TemplateViewSet, basename="template")
urlpatterns = router.urls
