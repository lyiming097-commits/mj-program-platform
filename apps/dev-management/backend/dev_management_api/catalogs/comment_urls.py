from django.urls import include, re_path
from rest_framework.routers import DefaultRouter

from .comment_views import ProductCommentViewSet


router = DefaultRouter(trailing_slash=False)
router.register("", ProductCommentViewSet, basename="product-comment")

urlpatterns = [
    re_path(r"^product-comments/?", include(router.urls)),
]
