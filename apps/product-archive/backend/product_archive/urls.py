from .domains import api as domain_api
from .price_review_selection import price_review_submit
from django.urls import path
from . import bom_split

from . import views
from . import commodity_views
from . import category_media
from . import development_versions
from . import price_modifications
from . import price_releases
from . import price_submissions
from . import price_workflow
from . import price_change_flows
from . import price_change_products
from . import product_list_views


urlpatterns = [
    path("domains/", domain_api.module_list),
    path("domains/<slug:slug>/<path:resource_path>", domain_api.dispatch),
    path("bom-product-references/", bom_split.product_references),
    path("price-change-settings/", price_change_flows.settings),
    path("price-change-flows/", price_change_flows.flows),
    path("price-change-flows/<int:pk>/", price_change_flows.detail),
    path("price-change-flows/<int:pk>/actions/", price_change_flows.action),
    path("price-change-products/", price_change_products.products),
    path("price-change-products/<int:pk>/", price_change_products.detail),
    path("price-change-products/<int:pk>/actions/", price_change_products.action),
    path("price-workflow/review/<int:pk>/", price_review_submit, name="product_archive_price_review_submit"),
    path("price-workflow/settings/", price_workflow.price_workflow_settings),
    path("price-workflow/queue/", price_workflow.price_workflow_queue),
    path("price-workflow/queue/<int:pk>/", price_workflow.price_workflow_queue_detail),
    path("price-workflow/advance/", price_workflow.price_workflow_advance),
    path("price-submissions/", price_submissions.price_submission_list, name="product_archive_price_submissions"),
    path("price-releases/pending/", price_releases.price_release_pending, name="product_archive_price_release_pending"),
    path("price-releases/", price_releases.price_release_list, name="product_archive_price_releases"),
    path("price-releases/<int:pk>/", price_releases.price_release_detail, name="product_archive_price_release"),
    path("price-modifications/", price_modifications.price_modification_list, name="product_archive_price_modifications"),
    path("products/<int:pk>/price-modification/", price_modifications.price_modification_detail, name="product_archive_price_modification"),
    path("products/<int:pk>/development-versions/availability/", development_versions.version_availability, name="product_archive_development_availability"),
    path("products/<int:pk>/development-versions/<str:main_kind>/", development_versions.version_list, name="product_archive_development_versions"),
    path("products/<int:pk>/development-versions/<str:main_kind>/<int:version_id>/attachments/<int:attachment_id>/preview/", development_versions.version_attachment, name="product_archive_development_preview"),
    path("products/<int:pk>/development-versions/<str:main_kind>/<int:version_id>/attachments/<int:attachment_id>/download/", development_versions.version_attachment, {"download": True}, name="product_archive_development_download"),
    path("health/", views.health, name="product_archive_health"),
    path("files/upload/", views.product_archive_file_upload, name="product_archive_file_upload"),
    path("files/discard/", views.product_archive_file_discard, name="product_archive_file_discard"),
    path("bootstrap/", views.bootstrap, name="product_archive_bootstrap"),
    path("categories/deletion-preview/", views.category_deletion_preview, name="product_archive_category_deletion_preview"),
    path("replace-all/", views.replace_all, name="product_archive_replace_all"),
    path("product-field-permissions/", views.product_field_permissions, name="product_archive_product_field_permissions"),
    path("product-field-permissions/directory/", views.product_field_permission_directory, name="product_archive_product_field_permission_directory"),
    path("price-factor-defaults/", views.price_factor_defaults, name="product_archive_price_factor_defaults"),
    path("price-review-preferences/", views.price_review_preferences, name="product_archive_price_review_preferences"),
    path("product-list-preferences/", views.product_list_preferences, name="product_archive_product_list_preferences"),
    path("product-list-views/", product_list_views.product_list_views, name="product_archive_product_list_views"),
    path("product-thumbnails/", views.product_thumbnails, name="product_archive_product_thumbnails"),
    path("products/", views.products, name="product_archive_products"),
    path("products/export/", views.products_export, name="product_archive_products_export"),
    path("products/<int:pk>/images/download/", views.product_images_download, name="product_archive_product_images_download"),
    path("products/<int:pk>/image/", views.product_image_variant, name="product_archive_product_image_variant"),
    path("products/<int:pk>/bom-price-history/", views.product_bom_price_history, name="product_archive_product_bom_price_history"),
    path("products/<int:pk>/bom-price-history/read/", views.product_bom_price_history_read, name="product_archive_product_bom_price_history_read"),
    path("products/<int:pk>/bom-price-history/<int:change_id>/notes/", views.product_bom_price_history_notes, name="product_archive_product_bom_price_history_notes"),
    path("products/<int:pk>/", views.product_detail, name="product_archive_product_detail"),
    path("commodities/", commodity_views.commodities, name="product_archive_commodities"),
    path("commodities/<int:pk>/", commodity_views.commodity_detail, name="product_archive_commodity_detail"),
    path("parameters/", views.parameters, name="product_archive_parameters"),
    path("parameters/<str:code>/", views.parameter_detail, name="product_archive_parameter_detail"),
    path("parameters/<str:code>/bindings/", views.shared_parameter_relation, name="product_archive_parameter_relation"),
    path("parameter-bindings/", views.shared_parameter_bindings, name="product_archive_parameter_bindings"),
    path("sensitive-words/", views.sensitive_words, name="product_archive_sensitive_words"),
    path("sensitive-words/<int:pk>/", views.sensitive_word_detail, name="product_archive_sensitive_word_detail"),
    path("base-bom/", bom_split.route(views.base_bom_materials), name="product_archive_base_bom_materials"),
    path("base-bom/import-template/", bom_split.route(views.base_bom_import_template), name="product_archive_base_bom_import_template"),
    path("base-bom/import/", bom_split.route(views.base_bom_import), name="product_archive_base_bom_import"),
    path("base-bom/<int:pk>/", bom_split.route(views.base_bom_material_detail), name="product_archive_base_bom_material_detail"),
    path("base-bom/<int:pk>/restore/", bom_split.route(views.base_bom_material_restore), name="product_archive_base_bom_material_restore"),
    path("bom-permissions/", bom_split.route(views.bom_permissions), name="product_archive_bom_permissions"),
    path("bom-groups/", bom_split.route(views.bom_groups), name="product_archive_bom_groups"),
    path("standard-bom/", bom_split.route(views.standard_bom), name="product_archive_standard_bom"),
    path("standard-bom/export/", bom_split.route(views.standard_bom_export), name="product_archive_standard_bom_export"),
    path("standard-bom/import-template/", bom_split.route(views.standard_bom_import_template), name="product_archive_standard_bom_import_template"),
    path("standard-bom/import/", bom_split.route(views.standard_bom_import), name="product_archive_standard_bom_import"),
    path("product-bom-bindings/", bom_split.route(views.product_bom_bindings), name="product_archive_product_bom_bindings"),
    path("product-bom-combinations/", bom_split.route(views.product_bom_combinations), name="product_archive_product_bom_combinations"),
    path("product-bom-combinations/<int:pk>/", bom_split.route(views.product_bom_combination_detail), name="product_archive_product_bom_combination_detail"),
    path("product-parameters/", views.product_parameters, name="product_archive_product_parameters"),
    path("product-parameter-bindings/", views.product_parameter_bindings, name="product_archive_product_parameter_bindings"),
    path("product-parameters/<str:code>/", views.product_parameter_detail, name="product_archive_product_parameter_detail"),
    path("product-parameters/<str:code>/promote/", views.promote_product_parameter, name="product_archive_promote_product_parameter"),
    path("certificates/", views.certificates, name="product_archive_certificates"),
    path("certificate-bindings/", views.certificate_bindings, name="product_archive_certificate_bindings"),
    path("certificates/<str:code>/", views.certificate_detail, name="product_archive_certificate_detail"),
    path("categories/", views.categories, name="product_archive_categories"),
    path("categories/by-key/<str:category_key>/media/", category_media.category_media_by_key, name="product_archive_category_media_by_key"),
    path("categories/<int:category_id>/media/", category_media.category_media, name="product_archive_category_media"),
    path("categories/<int:category_id>/media/video/", category_media.category_video, name="product_archive_category_video"),
    path("categories/<int:category_id>/media/videos/<str:video_id>/", category_media.category_video, name="product_archive_category_playlist_video"),
    path("categories/<int:category_id>/media/files/<str:file_id>/", category_media.category_file, name="product_archive_category_file"),
    path("history/", views.history, name="product_archive_history"),
]
