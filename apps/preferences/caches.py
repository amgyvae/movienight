"""Redis progress, import leases and cached taste profiles."""

from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from redis import Redis

from apps.preferences.models import ImportJob

CACHE_TTL = 3600
LOCK_TTL = 3600


def get_redis_connection() -> Redis:
    """Return a Redis client for the atomic lock commands."""
    return Redis.from_url(settings.REDIS_URL)


def progress_key(job_id: int) -> str:
    """Redis key of the import progress."""
    return f"preferences:import-progress:{job_id}"


def profile_key(user_id: int) -> str:
    """Redis key of the cached taste profile."""
    return f"preferences:taste:{user_id}"


def lock_key(user_id: int) -> str:
    """Redis key of the import lock of the user."""
    return f"movienight:preferences:import-lock:{user_id}"


def acquire_import_lock(user_id: int) -> str | None:
    """Take the import lock; return its token or None when it is busy."""
    token = uuid4().hex
    acquired = get_redis_connection().set(
        lock_key(user_id), token, nx=True, ex=LOCK_TTL
    )
    return token if acquired else None


def refresh_import_lock(user_id: int, token: str) -> bool:
    """Prolong the lock when the token is still ours."""
    return bool(
        get_redis_connection().eval(
            "if redis.call('get', KEYS[1]) == ARGV[1] then "
            "return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end",
            1,
            lock_key(user_id),
            token,
            LOCK_TTL,
        )
    )


def release_import_lock(user_id: int, token: str) -> None:
    """Release the lock only when the token is still ours."""
    get_redis_connection().eval(
        "if redis.call('get', KEYS[1]) == ARGV[1] then "
        "return redis.call('del', KEYS[1]) else return 0 end",
        1,
        lock_key(user_id),
        token,
    )


def publish_progress(job: ImportJob) -> dict[str, int | str]:
    """Save the progress of the job in Redis and return it."""
    data = {
        "id": job.pk,
        "status": job.status,
        "total": job.total,
        "matched": job.matched,
        "failed": job.failed,
        "processed": job.matched + job.failed,
    }
    cache.set(progress_key(job.pk), data, timeout=CACHE_TTL)
    return data
