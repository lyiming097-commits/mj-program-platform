from django.urls import path
from .views import AttachmentView

urlpatterns = [
    path("", AttachmentView.as_view()),
    path("<uuid:pk>", AttachmentView.as_view()),
]
