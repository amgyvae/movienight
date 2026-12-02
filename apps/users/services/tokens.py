import time

from rest_framework_simplejwt.tokens import RefreshToken

from apps.core.redis import make_key, redis_client


def blacklist_refresh(token: RefreshToken) -> None:
    """Rejecting refresh-token until lifes."""
    ttl = int(token['exp']) - int(time.time())
    if ttl > 0:
        redis_client().set(make_key('users', 'jwt_blacklist', token['jti']), '1', ex=ttl)
        
        
def is_blacklisted(jti: str) -> bool:
    return redis_client().exists(make_key('users', 'jwt_blacklist', jti)) == 1