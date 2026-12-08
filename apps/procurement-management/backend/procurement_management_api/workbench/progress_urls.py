from django.urls import path
from .views import ProgressViewCollection, ProgressConfigView

urlpatterns = [
    path("", ProgressViewCollection.as_view()),
    path("configuration", ProgressConfigView.as_view()),
    path("<uuid:pk>", ProgressViewCollection.as_view()),
]
