"""A tiny stand-in for the routing provider, used only by the Compose smoke test in CI.

Directions always return the recorded San Francisco → New York truck route; geocoding
returns one US result. No real API key is needed.
"""

import json
from collections.abc import Callable, Iterable
from pathlib import Path
from wsgiref.simple_server import make_server

ROUTE = json.loads((Path(__file__).parent / "route.json").read_text())
StartResponse = Callable[[str, list[tuple[str, str]]], object]


def _json(start_response: StartResponse, body: object) -> Iterable[bytes]:
    payload = json.dumps(body).encode()
    start_response(
        "200 OK", [("Content-Type", "application/json"), ("Content-Length", str(len(payload)))]
    )
    return [payload]


def app(environ: dict[str, object], start_response: StartResponse) -> Iterable[bytes]:
    path = str(environ.get("PATH_INFO", ""))
    if path.startswith("/openrouteservice/v2/directions/"):
        return _json(
            start_response,
            {
                "routes": [
                    {
                        "summary": {
                            "distance": ROUTE["distance_m"],
                            "duration": ROUTE["duration_s"],
                        },
                        "bbox": ROUTE["bbox"],
                        "geometry": ROUTE["polyline"],
                    }
                ]
            },
        )
    if path == "/pelias/v1/search":
        return _json(
            start_response,
            {
                "features": [
                    {
                        "geometry": {"coordinates": [-87.66063, 41.87897]},
                        "properties": {
                            "label": "Chicago, IL, USA",
                            "country_a": "USA",
                            "region_a": "IL",
                        },
                    }
                ]
            },
        )
    start_response("404 Not Found", [("Content-Type", "application/json")])
    return [b'{"error": "not found"}']


if __name__ == "__main__":
    make_server("0.0.0.0", 8080, app).serve_forever()  # noqa: S104  # container-internal stub
