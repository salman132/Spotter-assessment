from pathlib import Path
from typing import Any

import yaml

COMPOSE = Path(__file__).resolve().parents[1] / "docker-compose.yml"


def services() -> dict[str, Any]:
    document: dict[str, Any] = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    found: dict[str, Any] = document["services"]
    return found


def test_redis_healthcheck_receives_the_configured_password() -> None:
    redis = services()["redis"]
    assert redis["environment"]["REDISCLI_AUTH"] == "${REDIS_PASSWORD:-route_planner}"
    assert "-a" not in " ".join(redis["healthcheck"]["test"])


def test_database_and_redis_are_only_published_on_loopback() -> None:
    for name in ("db", "redis"):
        for port in services()[name]["ports"]:
            assert port.startswith("127.0.0.1:"), (name, port)


def test_web_waits_for_a_real_database_connection_and_restarts_on_failure() -> None:
    web = services()["web"]
    assert web["restart"] == "on-failure"
    entrypoint = (COMPOSE.parent / "docker" / "entrypoint.sh").read_text(encoding="utf-8")
    assert "wait_for_database" in entrypoint
    assert "manage.py check" not in entrypoint


def test_debug_trace_is_disabled_in_compose_production() -> None:
    assert services()["web"]["environment"]["DEBUG_TRACE_ENABLED"] == "false"
