from django.conf import settings
from django.core.management import call_command


def test_service_name_and_versions_are_configured() -> None:
    assert settings.SERVICE_NAME == "route-planner"
    assert settings.ORS_PROFILE == "driving-hgv"
    assert settings.ORS_BASE_URL == "https://api.heigit.org"
    assert settings.ALGORITHM_VERSION == 1


def test_django_system_checks_pass() -> None:
    call_command("check", fail_level="WARNING")
