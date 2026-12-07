from django.urls import path

from apps.route_plans.api.views import RoutePlanView

urlpatterns = [path("route-plans/", RoutePlanView.as_view(), name="route-plans")]
