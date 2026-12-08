from django.urls import path
from .views import Internal
urlpatterns=[path('<str:action>',Internal.as_view())]
