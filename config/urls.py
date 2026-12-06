from django.urls import URLPattern, URLResolver, re_path

from apps.core.views import not_found

urlpatterns: list[URLPattern | URLResolver] = [
    # Must stay last: every unknown URL gets the JSON error contract, in every environment.
    re_path(r"^.*$", not_found),
]

handler404 = "apps.core.views.not_found"
handler500 = "apps.core.views.server_error"
