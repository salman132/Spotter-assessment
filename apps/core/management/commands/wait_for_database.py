"""Block until PostgreSQL accepts a real connection (used by the container entrypoint)."""

import time
from argparse import ArgumentParser
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, connection


class Command(BaseCommand):
    help = "Wait until the default database accepts connections, or fail."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("--attempts", type=int, default=30)
        parser.add_argument("--interval", type=float, default=2.0)

    def handle(self, *args: Any, **options: Any) -> None:
        attempts: int = options["attempts"]
        for attempt in range(1, attempts + 1):
            try:
                connection.ensure_connection()
            except OperationalError as exc:
                self.stdout.write(
                    f"waiting for the database ({attempt}/{attempts}): {type(exc).__name__}"
                )
                time.sleep(options["interval"])
                continue
            self.stdout.write("database is ready")
            return
        raise CommandError(f"The database was not reachable after {attempts} attempts.")
