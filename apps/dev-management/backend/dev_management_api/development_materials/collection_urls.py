from django.urls import re_path
from .views import MaterialCollectionsView, MaterialCollectionView

urlpatterns = [
    re_path(r"^$", MaterialCollectionsView.as_view()),
    re_path(r"^(?P<pk>\d+)/?$", MaterialCollectionView.as_view()),
]
