import secrets
import time

from django.core.cache import cache

from apps.users.models import User


class PreferredLanguageCacheAccessor:
    """Gets, sets and deletes the preferred language of a user in Redis."""

    KEY_PREFIX = "preferred_language"
    TIMEOUT = 60 * 60 * 24  # 24 hours

    @classmethod
    def make_key(cls, user_id: int) -> str:
        """preferred_language:<user_id>"""
        return f"{cls.KEY_PREFIX}:{user_id}"

    @classmethod
    def get(cls, user_id: int) -> str | None:
        """Return the language from Redis. If it is not there, from the database."""
        language: str | None = cache.get(cls.make_key(user_id))
        if language is None:
            language = (
                User.objects.filter(id=user_id)
                .values_list("preferred_language", flat=True)
                .first()
            )
            if language is not None:
                cls.set(user_id, language)
        return language

    @classmethod
    def set(cls, user_id: int, language: str) -> None:
        """Save the language in Redis."""
        cache.set(cls.make_key(user_id), language, timeout=cls.TIMEOUT)

    @classmethod
    def delete(cls, user_id: int) -> None:
        """Delete the language from Redis."""
        cache.delete(cls.make_key(user_id))


class OneTimePasswordCacheAccessor:
    """Keeps the one time password (OTP) for email verification in Redis."""

    KEY_PREFIX = "otp"
    TIMEOUT = 60 * 5  # 5 minutes
    CODE_LENGTH = 6
    DIGITS = "0123456789"

    @classmethod
    def make_key(cls, user_id: int) -> str:
        """otp:<user_id>"""
        return f"{cls.KEY_PREFIX}:{user_id}"

    @classmethod
    def create(cls, user_id: int) -> str:
        """Generate a new code, save it in Redis and return it."""
        code: str = "".join(secrets.choice(cls.DIGITS) for _ in range(cls.CODE_LENGTH))
        cache.set(cls.make_key(user_id), code, timeout=cls.TIMEOUT)
        return code

    @classmethod
    def delete(cls, user_id: int) -> None:
        """Forget the code, for example when the email could not be queued."""
        cache.delete(cls.make_key(user_id))

    @classmethod
    def get(cls, user_id: int) -> str | None:
        """Return the saved code or None if it has expired."""
        return cache.get(cls.make_key(user_id))

    @classmethod
    def check(cls, user_id: int, code: str) -> bool:
        """Compare the code with the saved one. A correct code is deleted."""
        saved_code: str | None = cls.get(user_id)
        # Bytes, not str: compare_digest fails on non-ASCII strings.
        if saved_code is None or not secrets.compare_digest(
            saved_code.encode(), code.encode()
        ):
            return False
        cache.delete(cls.make_key(user_id))
        return True


class TokenBlacklistCacheAccessor:
    """Keeps refresh tokens that were used for logout in Redis."""

    KEY_PREFIX = "token_blacklist"

    @classmethod
    def make_key(cls, jti: str) -> str:
        """token_blacklist:<jti>"""
        return f"{cls.KEY_PREFIX}:{jti}"

    @classmethod
    def add(cls, jti: str, expires_at: int) -> None:
        """Block the token until it expires by itself."""
        timeout: int = expires_at - int(time.time())
        if timeout > 0:
            cache.set(cls.make_key(jti), True, timeout=timeout)

    @classmethod
    def contains(cls, jti: str) -> bool:
        """Return True if the token is blocked."""
        return cache.get(cls.make_key(jti)) is not None
