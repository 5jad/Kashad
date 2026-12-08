from django.core.cache import cache

from .errors import ApiError


def hit(key: str, *, limit: int, window_seconds: int) -> None:
    """Fixed-window counter in the cache. Raises 429 once `limit` is passed."""
    cache_key = f"rl:{key}"
    added = cache.add(cache_key, 1, timeout=window_seconds)
    count = 1 if added else cache.incr(cache_key)
    if count > limit:
        raise ApiError(429, "rate_limited", "محاولات كثيرة، حاول بعد قليل.")


def reset(key: str) -> None:
    cache.delete(f"rl:{key}")
