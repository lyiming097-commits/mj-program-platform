from django.urls import path, re_path
from .views import ReturnView, ReturnAction

urlpatterns = [
    path("", ReturnView.as_view()),
    path("<uuid:pk>", ReturnView.as_view()),
    re_path(
        r"^(?P<pk>[0-9a-f-]{36})/(?P<operation>cancel|logistics|resolutions)$",
        ReturnAction.as_view(),
    ),
]
