from typing import Callable, Optional

from django.http import HttpRequest, HttpResponse
from django.utils import translation
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from apps.users.caches import PreferredLanguageCacheAccessor

AUTH_HEADER_PREFIX = "Bearer "


class UserLanguageMiddleware:
    """Turns on the preferred language of the user from the JWT token."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        language: Optional[str] = self.get_user_language(request)
        if language:
            translation.activate(language)
            request.LANGUAGE_CODE = language
        return self.get_response(request)

    def get_user_language(self, request: HttpRequest) -> Optional[str]:
        """Return the preferred language of the user from Redis, or None."""
        header: str = request.headers.get("Authorization", "")
        if not header.startswith(AUTH_HEADER_PREFIX):
            return None
        try:
            token: AccessToken = AccessToken(header[len(AUTH_HEADER_PREFIX) :])
        except TokenError:
            return None
        return PreferredLanguageCacheAccessor.get(user_id=token["user_id"])
