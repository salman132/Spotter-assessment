from django.conf import settings
from django.core.management import call_command
from django.test import override_settings


def test_service_name_and_versions_are_configured() -> None:
    assert settings.SERVICE_NAME == "route-planner"
    assert settings.ORS_PROFILE == "driving-hgv"
    assert settings.ORS_BASE_URL == "https://api.heigit.org"
    assert settings.ALGORITHM_VERSION == 1


@override_settings(ORS_API_KEY="test-key")  # the missing-key warning has its own tests
def test_django_system_checks_pass() -> None:
    call_command("check", fail_level="WARNING")


def test_production_refuses_the_development_secret_key() -> None:
    import os
    import subprocess
    import sys

    env = {**os.environ, "ENVIRONMENT": "production", "DJANGO_SETTINGS_MODULE": "config.settings"}
    env.pop("DJANGO_SECRET_KEY", None)
    result = subprocess.run(
        [sys.executable, "-c", "import django; django.setup()"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert "DJANGO_SECRET_KEY" in result.stderr


def test_debug_trace_is_forced_off_in_production() -> None:
    import os
    import subprocess
    import sys

    env = {
        **os.environ,
        "ENVIRONMENT": "production",
        "DJANGO_SECRET_KEY": "x" * 50,
        "DEBUG_TRACE_ENABLED": "true",
        "DJANGO_SETTINGS_MODULE": "config.settings",
    }
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from django.conf import settings; print(settings.DEBUG_TRACE_ENABLED)",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "False"
