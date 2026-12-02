from collections.abc import Callable

from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import AccessToken

from django.http import HttpRequest, HttpResponse
from django.utils import translation

from apps.core.language import get_user_language, language_from_header

BEARER_PREFIX = "Bearer "


class LanguageMiddleware:
    """Chooses the language: user (Redis) -> Accept-Language -> english."""
    
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response
        
    def __call__(self, request: HttpRequest) -> HttpResponse:
        language = self.resolve_language(request)
        translation.activate(language)
        request.LANGUAGE_CODE = language
        try:
            response = self.get_response(request)
        finally:
            translation.deactivate()
        response['Content-Language'] = language
        return response

    def resolve_language(self, request: HttpRequest) -> str:
        user_id = self.get_user_id(request)
        if user_id is not None:
            return get_user_language(user_id)
        return language_from_header(request.META.get('HTTP_ACCEPT_LANGUAGE', ''))
    
    @staticmethod
    def get_user_id(request: HttpRequest) -> int | None:
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated: # session (admin)
            return user.pk
        header = request.META.get('HTTP_AUTORIZATION', '')
        if not header.startswith(BEARER_PREFIX):
            return None
        try:
            token = AccessToken(header[len(BEARER_PREFIX)])
            return int(token[api_settings.USER_ID_CLAIM])
        except (TokenError, KeyError, ValueError):
            return None