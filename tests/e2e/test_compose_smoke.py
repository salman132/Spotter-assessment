"""End-to-end smoke test against the running Docker Compose stack (02 §13.6).

Runs only when E2E_BASE_URL is set (CI starts the stack with the routing-provider stub).
"""

import os

import httpx
import pytest

BASE_URL = os.environ.get("E2E_BASE_URL", "")
pytestmark = pytest.mark.skipif(not BASE_URL, reason="E2E_BASE_URL is not set")

PARAMS = {"start": "37.7749,-122.4194", "finish": "40.7128,-74.006"}


def test_stack_is_ready() -> None:
    response = httpx.get(f"{BASE_URL}/ready", timeout=10)
    assert response.status_code == 200, response.text
    assert set(response.json()["data"]["checks"].values()) == {"ok"}


def test_stack_answers_route_plan_then_cache_hit_then_304() -> None:
    with httpx.Client(base_url=BASE_URL, timeout=30) as client:
        first = client.get("/api/v1/route-plans/", params=PARAMS)
        assert first.status_code == 200, first.text
        body = first.json()
        assert body["data"]["summary"]["stops"] >= 4  # SF → NYC needs several stops
        assert first.headers["X-Cache"] in {"MISS", "HIT"}

        second = client.get("/api/v1/route-plans/", params=PARAMS)
        assert second.headers["X-Cache"] == "HIT"
        assert second.content == first.content

        revalidated = client.get(
            "/api/v1/route-plans/", params=PARAMS, headers={"If-None-Match": first.headers["ETag"]}
        )
        assert revalidated.status_code == 304
        assert revalidated.headers["X-Service"] == "route-planner"


def test_container_does_not_leak_debug_pages() -> None:
    response = httpx.get(f"{BASE_URL}/does-not-exist", timeout=10)
    assert response.status_code == 404
    assert response.headers["Content-Type"] == "application/json"
