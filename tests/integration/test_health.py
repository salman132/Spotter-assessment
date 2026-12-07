import pytest
import redis
from django.test import Client

pytestmark = [pytest.mark.integration, pytest.mark.django_db]


@pytest.fixture
def reference_data() -> None:
    from decimal import Decimal

    from django.core.management import call_command

    from apps.fuel_stations.models import FuelDataset, FuelStation

    call_command("import_us_boundary")
    FuelStation.objects.create(
        opis_id=1,
        name="S",
        address="I-1",
        city="T",
        state="TX",
        rack_id=1,
        retail_price=Decimal("3.1"),
        latitude=30.0,
        longitude=-97.0,
        location_source="gazetteer-place",
        location_precision="town",
    )
    FuelDataset.objects.filter(pk=1).update(station_count=1)


def test_live_is_200_and_no_store(client: Client) -> None:
    response = client.get("/live")
    assert response.status_code == 200
    assert response["Cache-Control"] == "no-store"
    assert response.json()["data"] == {"status": "live"}
    assert response["X-Service"] == "route-planner"


def test_ready_is_200_when_db_and_redis_up(client: Client, reference_data: None) -> None:
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["data"]["checks"] == {
        "database": "ok",
        "redis": "ok",
        "redis_eviction_policy": "ok",
        "dataset_version_mirror": "ok",
        "reference_data": "ok",
    }


def test_ready_is_503_when_redis_down(client: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> redis.Redis:
        raise redis.ConnectionError("down")

    monkeypatch.setattr("apps.core.health.get_redis", broken)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"
    assert response["Cache-Control"] == "no-store"


def test_health_reports_degraded_checks_without_failing(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> redis.Redis:
        raise redis.ConnectionError("down")

    monkeypatch.setattr("apps.core.health.get_redis", broken)
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "degraded"
    assert data["checks"]["redis"] == "unavailable"


def test_metrics_exposes_prometheus_text(client: Client) -> None:
    client.get("/live")
    response = client.get("/metrics")
    assert response.status_code == 200
    assert b"django_http_requests_total" in response.content
    assert response["Cache-Control"] == "no-store"


def test_ready_reports_missing_reference_data(client: Client) -> None:
    response = client.get("/ready")
    assert response.status_code == 503
    assert "reference_data" in response.json()["message"]
