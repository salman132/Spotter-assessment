"""Test-only URL configuration: probe views plus the real routes."""

from django.http import HttpRequest, HttpResponse
from django.urls import path
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from config.urls import urlpatterns as project_urlpatterns


class ProbeQuerySerializer(serializers.Serializer[dict[str, object]]):
    count = serializers.IntegerField(min_value=1, max_value=5)


class ProbeView(APIView):
    def get(self, request: Request) -> Response:
        serializer = ProbeQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response({"ok": True})


class BoomView(APIView):
    def get(self, request: Request) -> Response:
        raise RuntimeError("secret internal detail")


urlpatterns = [
    path("api/v1/_probe/", ProbeView.as_view()),
    path("api/v1/_boom/", BoomView.as_view()),
    *project_urlpatterns,
]


class CacheOutcomeView(APIView):
    def get(self, request: Request) -> Response:
        from apps.core.context import set_cache_outcome

        set_cache_outcome("HIT")
        return Response({"ok": True})


class NotFoundInsideView(APIView):
    def get(self, request: Request) -> Response:
        from django.http import Http404

        raise Http404


def plain_boom(request: HttpRequest) -> HttpResponse:
    raise RuntimeError("plain secret")


urlpatterns = [
    path("api/v1/_cache/", CacheOutcomeView.as_view()),
    path("api/v1/_http404/", NotFoundInsideView.as_view()),
    path("_plain_boom", plain_boom),
    *urlpatterns,
]

handler400 = "apps.core.views.bad_request"
handler404 = "apps.core.views.not_found"
handler500 = "apps.core.views.server_error"
