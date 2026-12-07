# syntax=docker/dockerfile:1.7

# ---- builder: resolve and install locked dependencies with uv -------------------------
FROM python:3.13-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.11.25 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# ---- runtime: slim image, non-root, only the virtualenv and the application ---------------
FROM python:3.13-slim AS runtime

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_SETTINGS_MODULE=config.settings \
    ENVIRONMENT=production

RUN groupadd --system app && useradd --system --gid app --home /app app

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --chown=root:root manage.py ./
COPY --chown=root:root config ./config
COPY --chown=root:root apps ./apps
COPY --chown=root:root data/fuel-prices-for-be-assessment.csv data/station_locations.csv data/us_boundary.geojson ./data/
COPY --chown=root:root docker/entrypoint.sh docker/gunicorn.conf.py ./docker/

RUN python -m compileall -q apps config && chmod 0755 docker/entrypoint.sh

USER app
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/live', timeout=2).status == 200 else 1)"]

ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["gunicorn", "config.wsgi", "-c", "docker/gunicorn.conf.py"]
