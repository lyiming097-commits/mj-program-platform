from django.urls import path

from .views import (
    ProductCatalogAPIView,
    ProductCatalogMetaAPIView,
    ProductCatalogNodesAPIView,
    ProductCatalogRefreshAPIView,
)


urlpatterns = [
    path("meta", ProductCatalogMetaAPIView.as_view(), name="product-catalog-meta"),
    path("products", ProductCatalogAPIView.as_view(), name="product-catalog-products"),
    path("nodes", ProductCatalogNodesAPIView.as_view(), name="product-catalog-nodes"),
    path("refresh", ProductCatalogRefreshAPIView.as_view(), name="product-catalog-refresh"),
]
