from django.urls import path
from drf_spectacular.views import SpectacularAPIView

from apps.route_plans.api.views import RoutePlanView

urlpatterns = [
    path("route-plans/", RoutePlanView.as_view(), name="route-plans"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
]
