from django.urls import path
from drf_spectacular.views import SpectacularAPIView

from apps.route_plans.api.places import PlacesView
from apps.route_plans.api.views import RoutePlanView

urlpatterns = [
    path("route-plans/", RoutePlanView.as_view(), name="route-plans"),
    path("places/", PlacesView.as_view(), name="places"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
]
