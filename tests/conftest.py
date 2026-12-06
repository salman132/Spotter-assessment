"""Shared pytest configuration."""

from typing import Any

import pytest


@pytest.fixture(autouse=True)
def _test_urls(settings: Any) -> None:
    settings.ROOT_URLCONF = "tests.urls"
