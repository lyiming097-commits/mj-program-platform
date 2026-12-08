from django.urls import path
from .views import CapabilitiesView, RulesView, DirectoryView, PeopleView

urlpatterns = [
    path("me", CapabilitiesView.as_view()),
    path("rules", RulesView.as_view()),
    path("directory", DirectoryView.as_view()),
    path("people", PeopleView.as_view()),
]
