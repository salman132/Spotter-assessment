import base64
import hashlib
import re

from django.test import Client

from apps.route_plans import web


def test_map_page_returns_html_with_its_own_csp(client: Client) -> None:
    response = client.get("/map/", {"start": "chicago, il", "finish": "39.7392,-104.9903"})
    csp = response["Content-Security-Policy"]
    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/html")
    assert "default-src 'none'" in csp
    assert "https://cdnjs.cloudflare.com" in csp
    assert "https://tile.openstreetmap.org" in csp
    assert "connect-src 'self'" in csp
    assert "unsafe-inline" not in csp
    assert response["Cache-Control"] == "public, max-age=300, must-revalidate"


def test_inline_script_hash_in_csp_matches_the_page(client: Client) -> None:
    response = client.get("/map/")
    html = response.content.decode()
    script = re.search(r"<script>(.*?)</script>", html, re.DOTALL)
    assert script is not None
    digest = base64.b64encode(hashlib.sha256(script.group(1).encode()).digest()).decode()
    assert f"'sha256-{digest}'" in response["Content-Security-Policy"]
    assert f"sha256-{digest}" == web.SCRIPT_HASH


def test_map_page_pins_leaflet_with_subresource_integrity(client: Client) -> None:
    html = client.get("/map/").content.decode()
    assert (
        'integrity="sha384-NElt3Op+9NBMCYaef5HxeJmU4Xeard/Lku8ek6hoPTvYkQPh3zLIrJP7KiRocsxO"'
        in html
    )
    assert "leaflet/1.9.4/leaflet.min.js" in html


def test_map_page_has_correlation_headers(client: Client) -> None:
    response = client.get("/map/")
    assert response["X-Service"] == "route-planner"
    assert response["X-Request-ID"]


def test_map_page_never_echoes_query_values(client: Client) -> None:
    html = client.get("/map/", {"start": "<script>alert(1)</script>"}).content.decode()
    assert "alert(1)" not in html


def test_map_page_rejects_post(client: Client) -> None:
    assert client.post("/map/").status_code == 405


def test_map_page_sends_its_origin_to_the_tile_server(client: Client) -> None:
    # OpenStreetMap's tile usage policy requires a Referer from web pages; the API keeps
    # no-referrer, the map page sends only its origin (never the path or query).
    assert client.get("/map/")["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert client.get("/nope/")["Referrer-Policy"] == "no-referrer"


def test_map_inputs_offer_station_town_suggestions(client: Client) -> None:
    html = client.get("/map/").content.decode()
    assert '<datalist id="places">' in html
    assert html.count('list="places"') == 2
    assert "/api/v1/places/" in html


def test_map_page_has_a_journey_stepper_and_replay_control(client: Client) -> None:
    html = client.get("/map/").content.decode()
    assert '<ol id="steps" class="stepper"' in html
    assert '<button id="replay" type="button" hidden>' in html
    assert "prefers-reduced-motion" in html


def test_map_page_uses_a_side_panel_workspace(client: Client) -> None:
    html = client.get("/map/").content.decode()
    assert '<aside class="panel"' in html
    for element in ("summary", "kpis", "progress", "steps"):
        assert f'id="{element}"' in html


def test_map_page_shows_a_live_fuel_gauge(client: Client) -> None:
    html = client.get("/map/").content.decode()
    assert 'id="fuel-level"' in html
    assert 'id="fuel-bar"' in html


def test_map_page_styles_leg_distance_labels_and_structured_popups(client: Client) -> None:
    html = client.get("/map/").content.decode()
    assert ".leg-label" in html
    assert ".pop-next" in html
