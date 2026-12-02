import os

from .base import *  # noqa: F403

DEBUG = True
SECRET_KEY = os.getenv("DAYFLOW_SECRET_KEY") or "dayflow-insecure-local-development-key"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
