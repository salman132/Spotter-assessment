import pytest
from django.core.management import CommandError, call_command
from django.db import OperationalError

pytestmark = [pytest.mark.integration, pytest.mark.django_db]


def test_returns_when_the_database_accepts_connections(capsys: pytest.CaptureFixture[str]) -> None:
    call_command("wait_for_database", "--attempts=2", "--interval=0")
    assert "database is ready" in capsys.readouterr().out


def test_fails_after_the_last_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(self: object) -> None:
        raise OperationalError("connection refused")

    monkeypatch.setattr(
        "django.db.backends.base.base.BaseDatabaseWrapper.ensure_connection", refuse
    )
    with pytest.raises(CommandError, match="not reachable after 3 attempts"):
        call_command("wait_for_database", "--attempts=3", "--interval=0")
