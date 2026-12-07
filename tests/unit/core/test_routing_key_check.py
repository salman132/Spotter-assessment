from django.test import override_settings

from apps.core.checks import routing_key_check


@override_settings(ORS_API_KEY="", ORS_BASE_URL="https://api.heigit.org")
def test_missing_routing_key_warns_at_startup() -> None:
    messages = routing_key_check(None)
    assert [m.id for m in messages] == ["core.W001"]
    assert "ORS_API_KEY" in messages[0].msg


@override_settings(ORS_API_KEY="", ORS_BASE_URL="http://ors-stub:8080")
def test_stub_provider_needs_no_key() -> None:
    assert routing_key_check(None) == []


@override_settings(ORS_API_KEY="test-key", ORS_BASE_URL="https://api.heigit.org")
def test_configured_key_passes() -> None:
    assert routing_key_check(None) == []
