from django.urls import path, re_path
from .views import proxy

urlpatterns = [
    re_path(r"^(?P<resource>.*)$", proxy, name="school-proxy"),
]
