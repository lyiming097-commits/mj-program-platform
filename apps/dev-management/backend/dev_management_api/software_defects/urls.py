from rest_framework.routers import DefaultRouter

from .views import SoftwareDefectViewSet


router = DefaultRouter(trailing_slash=False)
router.register("", SoftwareDefectViewSet, basename="software-defect")
urlpatterns = router.urls
