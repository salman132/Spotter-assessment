"""gunicorn settings: threaded workers suit the I/O-bound request path (DB, Redis, HTTP)."""

import multiprocessing
import os

bind = "0.0.0.0:8000"
worker_class = "gthread"
workers = int(os.environ.get("WEB_CONCURRENCY", min(4, multiprocessing.cpu_count() * 2 + 1)))
threads = int(os.environ.get("WEB_THREADS", "4"))
timeout = 30  # above the 10 s routing deadline and the 2 s statement timeout
graceful_timeout = 20
keepalive = 5
max_requests = 1000
max_requests_jitter = 100
accesslog = None  # one structured request record per request is emitted by the app (01 §6)
errorlog = "-"
loglevel = "warning"
control_socket_disable = True  # not used; /app is read-only for the non-root user
