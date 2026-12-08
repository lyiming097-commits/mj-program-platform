from django.urls import path
from .views import RunView, PreviewView, ConfirmView

urlpatterns = [
    path("", RunView.as_view()),
    path("preview", PreviewView.as_view()),
    path("<uuid:pk>", RunView.as_view()),
    path("<uuid:pk>/confirm", ConfirmView.as_view()),
]
