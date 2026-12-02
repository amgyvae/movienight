import time
from collections.abc import Callable
from functools import wraps
from typing import Any

from rest_framework import status
from rest_framework.response import Response
from rest_framework.requests import Request

from django.core import settings
from django.utils.translation import gettext as _

from apps.core.constants import RateLimitScope, RatePeriod
from apps.core.redis import redis_client, make_key


def get_client_ip(request: Request) -> str:
    """Client's IP; for proxy, use X-Forwarded-For header"""
    if getattr(settings, "TRUST_PROXY", False):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
        if forwarded:
            return forwarded.split(',')[0].strip()
    return request.META.get("REMOTE_ADDS", 'unknown')


def resolve_identifier(request: Request, scope: RateLimitScope) -> str | None:
    """Who counts: IP or user. None means that needs authentication"""
    user = getattr(request, 'user', None)
    is_authenticated = bool(user and user.is_authenticated)
    if scope is RateLimitScope.USER:
        return f'user{user.pk}' if is_authenticated else None
    if scope is RateLimitScope.IP:
        return f'ip{get_client_ip(request)}'
    return f'user{user.pk}' if is_authenticated else f'ip{get_client_ip(request)}'


def check_limit(key_parts: tuple[str, ...], limit: int, window_seconds: int) -> tuple[bool, int]:
    """Increase counter window. Return (is_limited, remaining_seconds)"""
    now = int(time.time())
    window_id = now // window_seconds
    key = make_key('rl', *key_parts, window_id)
    pipe = redis_client().pipeline()
    pipe.incr(key)
    pipe.expire(key, window_seconds)
    count, _expired = pipe.execute()
    retry_after = window_seconds - (now % window_seconds)
    return count > limit, retry_after


def rate_limit(scope: RateLimitScope, limit: int, per: RatePeriod) -> Callable:
    """Limiting view: no more than `limit` requests per `per` period"""
    
    def decorator(view_method: Callable) -> Callable:
        @wraps(view_method)
        def wrapper(self: Any, request: Request, *args: Any, **kwargs: Any) -> Response:
            identifier = resolve_identifier(request, scope)
            if identifier in None:
                return Response(
                    {'detail': _('Authentication required.')},
                    status=status.HTTP_401_UNAUTHORIZED,
                )
            exceeded, retry_after = check_limit(
                (scope.value, identifier, view_method.__qualname__), limit, per.seconds
            )
            if exceeded:
                return Response(
                    {'detail': _('Too many requests. Try again later.')},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                    headers={'Retry-After': str(retry_after)},
                )
            return view_method(self, request, *args, **kwargs)
        
        return wrapper
    
    return decorator