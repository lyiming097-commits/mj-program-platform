from django.urls import re_path
from .views import Internal
urlpatterns=[re_path(r'^(?P<action>execution-register|progress|master-progress|materials/read|materials/availability|warehouse-command)$',Internal.as_view())]
