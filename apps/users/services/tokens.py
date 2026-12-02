import time

from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.redis import make_key, redis_client


def blacklist_key(jti: str) -> str:
    """Redis key of a blacklisted token."""
    return make_key('users', 'jwt_blacklist', jti)


def blacklist_refresh(token: RefreshToken) -> None:
    """Reject the refresh token for the rest of its lifetime."""
    ttl = int(token['exp']) - int(time.time())
    if ttl > 0:
        redis_client().set(blacklist_key(token['jti']), '1', ex=ttl)


def is_blacklisted(jti: str) -> bool:
    """Check whether the refresh token was rejected earlier."""
    return redis_client().exists(blacklist_key(jti)) == 1
