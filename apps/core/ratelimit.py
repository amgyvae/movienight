from collections.abc import Callable
from functools import wraps
from typing import Any

from django.core.cache import cache
from django.utils.translation import gettext
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.status import HTTP_401_UNAUTHORIZED, HTTP_429_TOO_MANY_REQUESTS

KEY_PREFIX = "rate_limit"

SCOPE_USER = "user"
SCOPE_IP = "ip"
SCOPE_USER_OR_IP = "user_or_ip"
SCOPES = (SCOPE_USER, SCOPE_IP, SCOPE_USER_OR_IP)

PERIOD_SECOND = "second"
PERIOD_MINUTE = "minute"
PERIOD_SECONDS = {
    PERIOD_SECOND: 1,
    PERIOD_MINUTE: 60,
}


def get_client_ip(request: DRFRequest) -> str:
    """Return the IP address of the client."""
    return request.META.get("REMOTE_ADDR", "unknown")


def get_identifier(request: DRFRequest, scope: str) -> str | None:
    """Return who is counted: the user or the IP. None means login is needed."""
    user = request.user
    is_authenticated: bool = bool(user and user.is_authenticated)

    if scope == SCOPE_USER:
        return f"user:{user.id}" if is_authenticated else None
    if scope == SCOPE_IP:
        return f"ip:{get_client_ip(request)}"
    if is_authenticated:
        return f"user:{user.id}"
    return f"ip:{get_client_ip(request)}"


def rate_limit(scope: str, limit: int, period: str = PERIOD_MINUTE) -> Callable:
    """Allow not more than `limit` requests per `period` for one user or IP."""
    if scope not in SCOPES:
        raise ValueError(f"Unknown rate limit scope: {scope}")
    if period not in PERIOD_SECONDS:
        raise ValueError(f"Unknown rate limit period: {period}")
    window_seconds: int = PERIOD_SECONDS[period]

    def decorator(func: Callable) -> Callable:
        """Wrap the view method."""

        @wraps(func)
        def wrapper(
            self: Any,
            request: DRFRequest,
            *args: Any,
            **kwargs: Any,
        ) -> DRFResponse:
            """Count the request in Redis and stop it when the limit is reached."""
            identifier: str | None = get_identifier(request, scope)
            if identifier is None:
                return DRFResponse(
                    data={"detail": gettext("Authentication is required.")},
                    status=HTTP_401_UNAUTHORIZED,
                )

            key: str = f"{KEY_PREFIX}:{func.__qualname__}:{identifier}"
            cache.add(key, 0, timeout=window_seconds)
            try:
                requests_count: int = cache.incr(key)
            except ValueError:
                # The key expired between add() and incr(): start a new window.
                cache.set(key, 1, timeout=window_seconds)
                requests_count = 1

            if requests_count > limit:
                return DRFResponse(
                    data={"detail": gettext("Too many requests. Try again later.")},
                    status=HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(window_seconds)},
                )
            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator
