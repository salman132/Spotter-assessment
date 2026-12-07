import pytest

from apps.route_plans.api import views
from tests.api.wiring import Wiring


@pytest.fixture
def wiring(monkeypatch: pytest.MonkeyPatch) -> Wiring:
    wiring = Wiring()
    monkeypatch.setattr(views, "build_representation_service", wiring.service)
    return wiring
