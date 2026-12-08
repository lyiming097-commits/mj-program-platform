from django.urls import path
from . import views


urlpatterns = [
    path('health/', views.health, name='app-health'),
    path('health/live', views.health_live, name='app-health-live'),
    path('health/ready', views.health_ready, name='app-health-ready'),
    path('session/', views.session, name='session'),
    path('directory/employees', views.employee_directory, name='employee-directory'),
]
