from django.urls import path
from .views import Preparation
urlpatterns=[path('lines/<uuid:pk>/prepare',Preparation.as_view())]
