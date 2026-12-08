from django.urls import path

from .management_views import ProductDetailView, ProductExportView, ProductListView


urlpatterns = [
    path("products", ProductListView.as_view()),
    path("products/<int:pk>", ProductDetailView.as_view()),
    path("products/<int:pk>/export", ProductExportView.as_view()),
]
