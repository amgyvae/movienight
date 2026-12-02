from django.contrib.auth import get_user_model

from apps.core.constants import DEFAULT_LANGUAGE, SUPPORTED_LANGUAGES, TTL_USER_LANGUAGE
from apps.core.redis import make_key, redis_client


def language_key(user_id: int) -> str:
    """Redis key of the user's language."""
    return make_key('users', 'lang', user_id)


def get_user_language(user_id: int) -> str:
    """Return the language from Redis; if the key is missing, read the DB and cache it."""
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
    """Cache the language. Call it after preferred_language is saved in the DB."""
    if language not in SUPPORTED_LANGUAGES:
        raise ValueError(f'Unsupported language: {language}')
    redis_client().set(language_key(user_id), language, ex=TTL_USER_LANGUAGE)


def language_from_header(header: str) -> str:
    """Parse Accept-Language ('ru-RU,ru;q=0.9,en;q=0.8') and return the first supported language."""
    candidates: list[tuple[float, str]] = []
    for part in header.split(','):
        piece = part.strip()
        if not piece:
            continue
        code, _unused, params = piece.partition(';')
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
