from django.urls import path
from .views import Internal
urlpatterns=[
    path('capabilities',Internal.as_view(),{'action':'capabilities'}),
    path('catalog-products',Internal.as_view(),{'action':'catalog-products'}),
    path('orders/<uuid:source_order_id>',Internal.as_view(),{'action':'progress'}),
    *[path('orders/<uuid:source_order_id>/'+action,Internal.as_view(),{'action':action}) for action in ('lines','intake-returns','events')],
]
