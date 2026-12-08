from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import env

DEBUG = False
SECRET_KEY = env("SECRET_KEY")  # no default: refuse to start without it
if SECRET_KEY == "dev-insecure-change-me" or len(SECRET_KEY) < 8:
    raise ImproperlyConfigured("Set a real SECRET_KEY for production (long and random).")

# Cloudflare terminates TLS; the tunnel forwards plain HTTP with X-Forwarded-Proto.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# HTTPS redirect and HSTS are enforced at Cloudflare ("Always Use HTTPS" + HSTS in SSL/TLS settings).
# The tunnel hop to Django is plain HTTP inside the server, so Django must not redirect it.
SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008"]
