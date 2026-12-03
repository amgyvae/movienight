from functools import wraps

from django.utils.translation import gettext
from rest_framework.response import Response
from rest_framework.status import HTTP_401_UNAUTHORIZED, HTTP_429_TOO_MANY_REQUESTS

from apps.voting.caches import VotingCache

PERIOD_SECOND = "second"
PERIOD_MINUTE = "minute"
SCOPE_USER = "user"
SCOPE_USER_OR_IP = "user_or_ip"
WINDOW_SECONDS = {
    PERIOD_SECOND: 1,
    PERIOD_MINUTE: 60,
}


def rate_limit(scope, limit, period=PERIOD_MINUTE):
    if scope not in (SCOPE_USER, SCOPE_USER_OR_IP):
        raise ValueError(f"Unknown rate limit scope: {scope}")
    if period not in WINDOW_SECONDS:
        raise ValueError(f"Unknown rate limit period: {period}")
    if limit < 1:
        raise ValueError("Rate limit must be positive.")
    window = WINDOW_SECONDS[period]

    def decorator(view_method):
        @wraps(view_method)
        def wrapped(view, request, *args, **kwargs):
            user = request.user
            authenticated = bool(user and user.is_authenticated)
            if scope == SCOPE_USER and not authenticated:
                return Response(
                    {"detail": gettext("Authentication is required.")},
                    status=HTTP_401_UNAUTHORIZED,
                )
            if authenticated:
                identifier = f"user:{user.pk}"
            else:
                identifier = f"ip:{request.META.get('REMOTE_ADDR', 'unknown')}"
            key = (
                f"movienight:ratelimit:{view_method.__module__}."
                f"{view_method.__qualname__}:{identifier}"
            )
            count = VotingCache.client().eval(
                "local count = redis.call('incr', KEYS[1]); "
                "if count == 1 then redis.call('expire', KEYS[1], ARGV[1]); "
                "end; return count",
                1,
                key,
                window,
            )
            if count > limit:
                return Response(
                    {"detail": gettext("Too many requests. Try again later.")},
                    status=HTTP_429_TOO_MANY_REQUESTS,
                    headers={"Retry-After": str(window)},
                )
            return view_method(view, request, *args, **kwargs)

        return wrapped

    return decorator
