from django.urls import path
from . import api, domain

urlpatterns = [
    path('bom-permission-directory/', api.permission_directory),
    path('bom-module/capabilities/', api.capabilities),
    path('products/', api.products), path('products/<int:pk>/', api.products),
    path('base-bom/import/', api.retired_binding),
    path('product-bom-bindings/', api.retired_binding),
    path('product-bom-bindings/<int:pk>/', api.retired_binding),
    path('base-bom/', api.endpoint(domain.base_bom_materials)),
    path('base-bom/import-template/', api.endpoint(domain.base_bom_import_template)),
    path('base-bom/<int:pk>/', api.endpoint(domain.base_bom_material_detail)),
    path('base-bom/<int:pk>/restore/', api.endpoint(domain.base_bom_material_restore)),
    path('standard-bom/', api.endpoint(domain.standard_bom)),
    path('standard-bom/export/', api.endpoint(domain.standard_bom_export)),
    path('standard-bom/import-template/', api.endpoint(domain.standard_bom_import_template)),
    path('standard-bom/import/', api.endpoint(domain.standard_bom_import)),
    path('product-bom-combinations/', api.endpoint(domain.product_bom_combinations)),
    path('product-bom-combinations/<int:pk>/', api.endpoint(domain.product_bom_combination_detail)),
    path('bom-permissions/', api.endpoint(domain.bom_permissions)),
    path('bom-groups/', api.endpoint(domain.bom_groups)), path('bom-history/', api.history),
]
