import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

SECRET_KEY = os.environ["DAYFLOW_SECRET_KEY"]
ALLOWED_HOSTS = [
    host.strip() for host in os.environ["DAYFLOW_ALLOWED_HOSTS"].split(",")
]
if len(SECRET_KEY) < 50 or not all(ALLOWED_HOSTS) or "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Set a strong secret key and explicit allowed hosts.")
if not os.environ.get("DAYFLOW_DATABASE_PASSWORD"):
    raise ImproperlyConfigured("Set the production database password.")

SECURE_SSL_REDIRECT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = 3600
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_SECURE = True
