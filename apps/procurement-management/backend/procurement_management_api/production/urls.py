from django.urls import path
from .views import ProductionView, ManualCompletionView

urlpatterns = [
    path("", ProductionView.as_view()),
    path("<uuid:pk>", ProductionView.as_view()),
    path('<uuid:pk>/manual-completion', ManualCompletionView.as_view()),
]
