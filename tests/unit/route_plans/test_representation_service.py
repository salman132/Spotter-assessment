import hashlib
from datetime import UTC, datetime, timedelta

import pytest

from apps.route_plans.api.representation import (
    InMemoryRepresentationStore,
    RoutePlanRenderer,
    RoutePlanRepresentationService,
)
from apps.route_plans.domain.dto import RoutePlan, RoutePlanQuery
from tests.unit.route_plans.fakes import FakeVersions
from tests.unit.route_plans.plans import QUERY, sample_plan

NOW = datetime(2026, 12, 7, 10, 0, 0, tzinfo=UTC)


class CountingPlanner:
    def __init__(self) -> None:
        self.calls = 0

    def plan(self, query: RoutePlanQuery) -> RoutePlan:
        self.calls += 1
        return sample_plan()


def make(
    store: InMemoryRepresentationStore | None = None,
) -> tuple[RoutePlanRepresentationService, CountingPlanner]:
    planner = CountingPlanner()
    service = RoutePlanRepresentationService(
        planner=planner,
        store=store or InMemoryRepresentationStore(),
        versions=FakeVersions(3),
        renderer=RoutePlanRenderer(),
        clock=lambda: NOW,
    )
    return service, planner


def test_etag_is_quoted_sha256_prefix_of_body() -> None:
    service, _ = make()
    result = service.get(QUERY, if_none_match=None, if_modified_since=None)
    assert (
        result.representation.etag
        == '"' + hashlib.sha256(result.representation.body).hexdigest()[:32] + '"'
    )
    assert result.cache == "MISS"
    assert result.dataset_version == 3


def test_second_request_is_a_hit_without_planning() -> None:
    service, planner = make()
    first = service.get(QUERY, if_none_match=None, if_modified_since=None)
    second = service.get(QUERY, if_none_match=None, if_modified_since=None)
    assert planner.calls == 1
    assert second.cache == "HIT"
    assert second.representation == first.representation


def test_if_none_match_returns_not_modified_without_planning() -> None:
    service, planner = make()
    etag = service.get(QUERY, if_none_match=None, if_modified_since=None).representation.etag
    result = service.get(QUERY, if_none_match=f'W/"other", {etag}', if_modified_since=None)
    assert result.not_modified is True
    assert planner.calls == 1


@pytest.mark.parametrize("header", ['"different"', "*"])
def test_if_none_match_variants(header: str) -> None:
    service, _ = make()
    service.get(QUERY, if_none_match=None, if_modified_since=None)
    result = service.get(QUERY, if_none_match=header, if_modified_since=None)
    assert result.not_modified is (header == "*")


def test_if_modified_since_after_generation_returns_not_modified() -> None:
    service, _ = make()
    service.get(QUERY, if_none_match=None, if_modified_since=None)
    assert service.get(QUERY, if_none_match=None, if_modified_since=NOW).not_modified is True
    assert (
        service.get(
            QUERY, if_none_match=None, if_modified_since=NOW - timedelta(seconds=1)
        ).not_modified
        is False
    )


def test_if_none_match_takes_precedence_over_if_modified_since() -> None:
    service, _ = make()
    service.get(QUERY, if_none_match=None, if_modified_since=None)
    result = service.get(QUERY, if_none_match='"nope"', if_modified_since=NOW)
    assert result.not_modified is False


def test_last_modified_is_the_generation_time_in_whole_seconds() -> None:
    service, _ = make()
    assert (
        service.get(QUERY, if_none_match=None, if_modified_since=None).representation.last_modified
        == NOW
    )
