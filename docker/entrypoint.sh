#!/usr/bin/env bash
# Wait for PostgreSQL, apply migrations, load (or re-verify) reference data, then serve.
set -euo pipefail

for attempt in $(seq 1 30); do
  if python manage.py check --database default --fail-level ERROR >/dev/null 2>&1; then
    break
  fi
  echo "waiting for the database (${attempt}/30)"
  sleep 2
done

python manage.py migrate --noinput
# Idempotent: imports only when the files changed, and always re-mirrors the dataset version.
python manage.py import_fuel_stations

exec "$@"
