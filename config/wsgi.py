import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

from apps.core.logging import ensure_request_record_logger  # noqa: E402  # needs Django set up

ensure_request_record_logger()
