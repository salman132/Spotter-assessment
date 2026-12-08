"""Human-facing map page for a route plan (spec §8). It consumes the public API only."""

import base64
import hashlib
from pathlib import Path
from typing import Final

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.cache import get_conditional_response

from apps.core.views import allow_methods

TEMPLATES: Final = Path(__file__).resolve().parent / "templates" / "route_plans"
LEAFLET_BASE: Final = "https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4"
LEAFLET_JS_SRI: Final = "sha384-NElt3Op+9NBMCYaef5HxeJmU4Xeard/Lku8ek6hoPTvYkQPh3zLIrJP7KiRocsxO"
LEAFLET_CSS_SRI: Final = "sha384-c6Rcwz4e4CITMbu/NBmnNS8yN2sC3cUElMEMfP3vqqKFp7GOYaaBBCqmaWBjmkjb"
SCRIPT: Final = (TEMPLATES / "map.js").read_text(encoding="utf-8")
STYLE: Final = (TEMPLATES / "map.css").read_text(encoding="utf-8")


def _sha256(content: str) -> str:
    return "sha256-" + base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()


SCRIPT_HASH: Final = _sha256(SCRIPT)
STYLE_HASH: Final = _sha256(STYLE)

# The page's own CSP (01 §14): pinned library origin, map tiles, the API itself, and the
# exact inline script and style by hash — no 'unsafe-inline'.
CONTENT_SECURITY_POLICY: Final = "; ".join(
    [
        "default-src 'none'",
        f"script-src https://cdnjs.cloudflare.com '{SCRIPT_HASH}'",
        f"style-src https://cdnjs.cloudflare.com '{STYLE_HASH}'",
        "img-src https://tile.openstreetmap.org https://cdnjs.cloudflare.com data:",
        "connect-src 'self'",
        "form-action 'self'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
    ]
)


@allow_methods("GET", "HEAD")
def map_page(request: HttpRequest) -> HttpResponse:
    response = render(
        request,
        "route_plans/map.html",
        {
            "leaflet_js": f"{LEAFLET_BASE}/leaflet.min.js",
            "leaflet_js_sri": LEAFLET_JS_SRI,
            "leaflet_css": f"{LEAFLET_BASE}/leaflet.min.css",
            "leaflet_css_sri": LEAFLET_CSS_SRI,
            "script": SCRIPT,
            "style": STYLE,
        },
    )
    response["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    # OpenStreetMap tiles require a Referer from web pages (tile usage policy); send only the
    # origin. API responses keep no-referrer (01 §14).
    response["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # Revalidate on every load: an unchanged page costs a 304, and a new release shows at once
    # instead of after a cached copy expires. The page never echoes the query, so it is the
    # same for every route and one ETag covers them all.
    response["Cache-Control"] = "no-cache"
    response["ETag"] = '"' + hashlib.sha256(response.content).hexdigest()[:32] + '"'
    conditional = get_conditional_response(request, etag=response["ETag"], response=response)
    if conditional is None or conditional is response:
        return response
    # A 304 must carry the page's own policy: browsers store its headers over the cached copy's.
    for header in ("Content-Security-Policy", "Referrer-Policy"):
        conditional[header] = response[header]
    return conditional
