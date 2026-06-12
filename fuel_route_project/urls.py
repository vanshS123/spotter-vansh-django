from django.contrib import admin
from django.urls import path, include
from django.views.defaults import page_not_found

from route_optimizer.views import MapView

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/",   include("route_optimizer.urls")),
    path("map/",   MapView.as_view(), name="map"),
    path("",       MapView.as_view(), name="home"),
    path("favicon.ico", lambda r: page_not_found(r, None)),
]
