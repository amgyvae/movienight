"""Redis progress, import leases and cached taste profiles."""

from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from redis import Redis

CACHE_TTL = 3600
LOCK_TTL = 3600


def get_redis_connection():
    return Redis.from_url(settings.REDIS_URL)


def progress_key(job_id):
    return f"preferences:import-progress:{job_id}"


def profile_key(user_id):
    return f"preferences:taste:{user_id}"


def lock_key(user_id):
    return f"movienight:preferences:import-lock:{user_id}"


def acquire_import_lock(user_id):
    token = uuid4().hex
    acquired = get_redis_connection().set(
        lock_key(user_id), token, nx=True, ex=LOCK_TTL
    )
    return token if acquired else None


def refresh_import_lock(user_id, token):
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


def release_import_lock(user_id, token):
    get_redis_connection().eval(
        "if redis.call('get', KEYS[1]) == ARGV[1] then "
        "return redis.call('del', KEYS[1]) else return 0 end",
        1,
        lock_key(user_id),
        token,
    )


def publish_progress(job):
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
