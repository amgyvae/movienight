from collections.abc import Callable
from typing import Any

from django.core.cache import cache


def get_or_set(key: str, ttl: int, factory: Callable[[], Any]) -> Any:
    """Return the cached value or compute it with factory() and cache it for ttl seconds."""
    value = cache.get(key)
    if value is None:
        value = factory()
        cache.set(key, value, ttl)
    return value


def invalidate(*keys: str) -> None:
    """Delete one or more keys from the cache."""
    cache.delete_many(keys)
