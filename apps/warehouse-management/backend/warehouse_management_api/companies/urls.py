from rest_framework.routers import SimpleRouter
from .views import WarehouseCompanyViewSet

router = SimpleRouter(trailing_slash=False)
router.register('companies', WarehouseCompanyViewSet, basename='companies')
urlpatterns = router.urls
