from django.urls import path
from . import views

urlpatterns = [
    path('', views.HomeView.as_view(), name='home'),
    path('vehicles/', views.vehicle_list, name='vehicle_list'),
    path('vehicles/add/', views.vehicle_create, name='vehicle_create'),
    path('vehicles/<int:id>/', views.vehicle_detail, name='vehicle_detail'),
    path('vehicles/<int:id>/service/add/', views.service_log_create, name='service_log_create'),
    path('my-reservations/', views.my_reservations, name='my_reservations'),
    path('reservations/add/', views.reservation_create, name='reservation_create'),
    # Serwis API (JSON)
    path('api/vehicles/', views.api_vehicle_list, name='api_vehicle_list'),
    path('api/vehicles/<int:id>/', views.api_vehicle_detail, name='api_vehicle_detail'),
]
