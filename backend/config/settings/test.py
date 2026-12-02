from .base import *  # noqa: F403

SECRET_KEY = "dayflow-isolated-test-key-only-long-enough-for-jwt"
ALLOWED_HOSTS = ["testserver"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
