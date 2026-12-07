from django.http import HttpRequest, HttpResponse
from django.urls import URLPattern, URLResolver, include, path, re_path
from django_prometheus import exports

from apps.core import health
from apps.core.views import allow_methods, not_found


@allow_methods("GET", "HEAD")
def metrics(request: HttpRequest) -> HttpResponse:
    response: HttpResponse = exports.ExportToDjangoView(request)
    response["Cache-Control"] = "no-store"
    return response


urlpatterns: list[URLPattern | URLResolver] = [
    path("live", health.live),
    path("ready", health.ready),
    path("health", health.health),
    path("metrics", metrics),
    path("api/v1/", include("apps.route_plans.api.urls")),
    # Must stay last: every unknown URL gets the JSON error contract, in every environment.
    re_path(r"^.*$", not_found),
]

handler400 = "apps.core.views.bad_request"
handler404 = "apps.core.views.not_found"
handler500 = "apps.core.views.server_error"
