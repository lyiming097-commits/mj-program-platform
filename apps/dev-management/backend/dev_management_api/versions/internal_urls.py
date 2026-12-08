from django.urls import path

from .internal_views import product_attachment_download, product_attachment_preview, product_version_list


urlpatterns = [
    path(
        "products/<int:product_archive_id>/main-branches/<str:main_kind>/versions",
        product_version_list, name="internal-product-main-versions",
    ),
    path(
        "products/<int:product_archive_id>/main-branches/<str:main_kind>/versions/<int:version_id>/attachments/<int:attachment_id>/preview",
        product_attachment_preview, name="internal-product-main-attachment-preview",
    ),
    path(
        "products/<int:product_archive_id>/main-branches/<str:main_kind>/versions/<int:version_id>/attachments/<int:attachment_id>/download",
        product_attachment_download, name="internal-product-main-attachment-download",
    ),
    path("products/<int:product_archive_id>/versions", product_version_list, name="internal-product-versions"),
    path(
        "products/<int:product_archive_id>/versions/<int:version_id>/attachments/<int:attachment_id>/preview",
        product_attachment_preview,
        name="internal-product-version-attachment-preview",
    ),
    path(
        "products/<int:product_archive_id>/versions/<int:version_id>/attachments/<int:attachment_id>/download",
        product_attachment_download,
        name="internal-product-version-attachment-download",
    ),
]
