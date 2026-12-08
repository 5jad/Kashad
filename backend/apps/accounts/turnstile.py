import logging

import httpx
from django.conf import settings

log = logging.getLogger(__name__)
VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def verify(token: str | None, ip: str | None) -> bool:
    """True when Cloudflare accepts the token. Skipped when no secret is configured (dev)."""
    secret = settings.TURNSTILE_SECRET_KEY
    if not secret:
        return True
    if not token:
        return False
    try:
        resp = httpx.post(
            VERIFY_URL, data={"secret": secret, "response": token, "remoteip": ip or ""}, timeout=5
        )
        return bool(resp.json().get("success"))
    except (httpx.HTTPError, ValueError):
        log.exception("turnstile verification failed")
        return False
