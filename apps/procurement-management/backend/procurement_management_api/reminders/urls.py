from django.urls import path
from .views import Collection, Complete, Detail, Export, Options, Summary

urlpatterns = [
    path("", Collection.as_view()),
    path("summary", Summary.as_view()),
    path("options", Options.as_view()),
    path("export", Export.as_view()),
    path("<uuid:pk>", Detail.as_view()),
    path("<uuid:pk>/complete", Complete.as_view()),
]
