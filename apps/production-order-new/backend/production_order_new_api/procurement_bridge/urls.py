from django.urls import path
from .views import internal
urlpatterns=[
    *[path(action,internal,{'action':action}) for action in ('capabilities','releases','changes','receipts','intake-events')],
    path('releases/<uuid:release_id>',internal,{'action':'releases'}),
    path('releases/<uuid:release_id>/attachments/<str:attachment_id>/content',internal,{'action':'attachment'}),
]
