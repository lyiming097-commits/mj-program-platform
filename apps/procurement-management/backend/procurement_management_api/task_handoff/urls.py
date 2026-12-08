from django.urls import path
from .views import Dispatch, State, Control, Directory

urlpatterns = [
    path('directory',Directory.as_view()),
    path('<str:kind>/<uuid:pk>/dispatch', Dispatch.as_view()),
    path('<str:kind>/<uuid:pk>/dispatches', State.as_view()),
    path('<str:kind>/<uuid:pk>/<str:action>', Control.as_view()),
]
