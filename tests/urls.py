"""Test-only URL configuration: probe views plus the real routes."""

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
