from django.urls import include, path

from product_archive.views import health, product_archive_file_download
from product_archive.catalog_images import product_catalog_original_image
from product_archive.internal_prices import product_price_lookup
from product_archive.internal_materials import product_catalog_materials
from product_archive.internal_products import product_catalog_products_sync
from product_archive.internal_catalog import (
    cable_catalog_health,
    cable_catalog_product_image,
    cable_catalog_products,
    product_catalog_boms,
    product_catalog_categories,
    product_catalog_category_detail,
    product_catalog_category_file,
    product_catalog_category_video,
    product_catalog_product_asset,
    product_catalog_product_detail,
    product_catalog_product_video,
    product_catalog_products,
)


urlpatterns = [
    path("api/internal/product-catalog/products/sync/", product_catalog_products_sync, name="product_catalog_products_sync"),
    path("api/internal/product-catalog/materials/", product_catalog_materials, name="product_catalog_materials"),
    path("api/internal/product-catalog/prices/lookup/", product_price_lookup, name="product_price_lookup"),
    path(
        "api/internal/product-catalog/products/<int:product_id>/image-original/",
        product_catalog_original_image,
        name="product_catalog_original_image",
    ),
    path("api/health/", health, name="health"),
    path("api/internal/product-catalog/health/", cable_catalog_health, name="product_catalog_health"),
    path("api/internal/product-catalog/cables/", cable_catalog_products, name="product_catalog_cables"),
    path("api/internal/product-catalog/products/", product_catalog_products, name="product_catalog_products"),
    path("api/internal/product-catalog/categories/", product_catalog_categories, name="product_catalog_categories"),
    path("api/internal/product-catalog/categories/<int:category_id>/", product_catalog_category_detail, name="product_catalog_category_detail"),
    path("api/internal/product-catalog/categories/<int:category_id>/media/video/", product_catalog_category_video, name="product_catalog_category_video"),
    path("api/internal/product-catalog/categories/<int:category_id>/media/videos/<str:video_id>/", product_catalog_category_video, name="product_catalog_category_playlist_video"),
    path("api/internal/product-catalog/categories/<int:category_id>/media/files/<str:file_id>/", product_catalog_category_file, name="product_catalog_category_file"),
    path(
        "api/internal/product-catalog/products/<int:product_id>/detail/",
        product_catalog_product_detail,
        name="product_catalog_product_detail",
    ),
    path(
        "api/internal/product-catalog/products/<int:product_id>/video/",
        product_catalog_product_video,
        name="product_catalog_product_video",
    ),
    path(
        "api/internal/product-catalog/products/<int:product_id>/asset/",
        product_catalog_product_asset,
        name="product_catalog_product_asset",
    ),
    path("api/internal/product-catalog/boms/", product_catalog_boms, name="product_catalog_boms"),
    path(
        "api/internal/product-catalog/products/<int:product_id>/image/",
        cable_catalog_product_image,
        name="product_catalog_product_image",
    ),
    path("api/product-archive/", include("product_archive.urls")),
    path(
        "files/product_archive/<path:relative_path>",
        product_archive_file_download,
        name="product_archive_file_download",
    ),
]


handler404 = "product_archive.views.json_not_found"
