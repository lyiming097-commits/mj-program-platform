from django.urls import include, re_path
from rest_framework.routers import DefaultRouter

from .custom_views import CustomProductNodeViewSet, CustomProductTreeViewSet


tree_router = DefaultRouter(trailing_slash=False)
tree_router.register("", CustomProductTreeViewSet, basename="custom-product-tree")

node_router = DefaultRouter(trailing_slash=False)
node_router.register("", CustomProductNodeViewSet, basename="custom-product-node")

urlpatterns = [
    re_path(r"^custom-product-trees/?", include(tree_router.urls)),
    re_path(r"^custom-product-nodes/?", include(node_router.urls)),
]
