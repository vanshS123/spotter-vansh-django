from django.urls import path

from .views import HealthCheckView, MapView, RouteOptimizeView

app_name = "route_optimizer"

urlpatterns = [
    path("route/optimize/", RouteOptimizeView.as_view(), name="route-optimize"),
    path("health/",         HealthCheckView.as_view(),   name="health-check"),
]
