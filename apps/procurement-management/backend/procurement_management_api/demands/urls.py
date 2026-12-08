from django.urls import path
from .views import DemandView

urlpatterns = [
    path("", DemandView.as_view()),
    path("<uuid:pk>", DemandView.as_view()),
]
