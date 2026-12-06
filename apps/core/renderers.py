"""JSON renderer backed by orjson."""

from collections.abc import Mapping

from rest_framework.renderers import BaseRenderer

from apps.core.envelope import dumps


class JsonRenderer(BaseRenderer):
    media_type = "application/json"
    format = "json"
    charset = None

    def render(
        self,
        data: object,
        accepted_media_type: str | None = None,
        renderer_context: Mapping[str, object] | None = None,
    ) -> bytes:
        return b"" if data is None else dumps(data)
