from rest_framework.routers import DefaultRouter

from .views import RequirementViewSet


router = DefaultRouter(trailing_slash=False)
router.register("", RequirementViewSet, basename="requirement")
urlpatterns = router.urls
