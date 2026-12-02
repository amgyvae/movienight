from django.contrib.auth import get_user_model

from apps.core.constants import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, TTL_USER_LANGUAGE
from apps.core.redis import redis_client, make_key


def language_key(user_id: int) -> str:
    return make_key('user', 'lang', user_id)


def get_user_language(user_id: int) -> str:
    """Language from Redis; if key not exists, we get from DB and set it to Redis"""
    client = redis_client()
    cached = client.get(language_key(user_id))
    if cached in SUPPORTED_LANGUAGES:
        return cached
    stored = (
        get_user_model()
        .objects.filter(pk=user_id)
        .values_list('preferred_language', flat=True)
        .first()
    )
    language = stored if stored in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE
    client.set(language_key(user_id), language, ex=TTL_USER_LANGUAGE)
    return language


def set_user_language(user_id: int, language: str) -> None:
    """Call after saving preferred_language in DB"""
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f'Unsupported language: {language}')
    redis_client().set(language_key(user_id), language, ex=TTL_USER_LANGUAGE)
    

def language_from_header(header: str) -> str:
    """Get Accept-Language ('ru-Ru,ru;q=0.9,en;q=0.8') and return first supported language"""
    candidates: list[tuple[float, str]] = []
    for part in header.split(','):
        piece = part.strip()
        if not piece:
            continue
        code, _, params = piece.partition(';')
        quality = 1.0
        if params.strip().startswith('q='):
            try:
                quality = float(params.strip()[2:])
            except ValueError:
                quality = 0.0
        candidates.append((quality, code.split('-')[0].lower()))
    for _quality, code in sorted(candidates, key=lambda item: item[0], reverse=True):
        if code in SUPPORTED_LANGUAGES:
            return code
    return DEFAULT_LANGUAGE