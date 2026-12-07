#!/usr/bin/env bash
# Wait for PostgreSQL, apply migrations, load (or re-verify) reference data, then serve.
set -euo pipefail

# Opens a real connection; exits non-zero (stopping the container) if PostgreSQL never answers.
python manage.py wait_for_database --attempts=30 --interval=2

python manage.py migrate --noinput
# Idempotent: imports only when the files changed, and always re-mirrors the dataset version.
python manage.py import_fuel_stations

exec "$@"
