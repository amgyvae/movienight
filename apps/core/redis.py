from functools import lru_cache

from redis import Redis

from django.conf import settings

from apps.core.constants import REDIS_KEY_PREFIX


@lru_cache(maxsize=1)
def redis_client() -> Redis:
    """Return the single Redis client shared by the whole process."""
    return Redis.from_url(settings.REDIS_URL, decode_responses=True)


def make_key(*parts: object) -> str:
    """Build a namespaced key: make_key('users', 'otp', 42) -> 'movienight:users:otp:42'."""
    return ':'.join((REDIS_KEY_PREFIX, *(str(part) for part in parts)))
