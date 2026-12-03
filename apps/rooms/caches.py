from typing import Any, Optional

from django.conf import settings
from django.core.cache import cache
from django.utils import translation


class RoomCardCacheAccessor:
    """Keeps the room card in Redis. Members ask for it every few seconds."""

    KEY_PREFIX = "room_card"
    TIMEOUT = 60 * 5  # 5 minutes

    @classmethod
    def make_key(cls, room_id: int, language: str) -> str:
        """room_card:<room_id>:<language>"""
        return f"{cls.KEY_PREFIX}:{room_id}:{language}"

    @classmethod
    def get(cls, room_id: int) -> Optional[dict[str, Any]]:
        """Return the saved card in the active language or None."""
        return cache.get(cls.make_key(room_id, translation.get_language()))

    @classmethod
    def set(cls, room_id: int, data: dict[str, Any]) -> None:
        """Save the card in the active language."""
        cache.set(
            cls.make_key(room_id, translation.get_language()),
            data,
            timeout=cls.TIMEOUT,
        )

    @classmethod
    def delete(cls, room_id: int) -> None:
        """Delete the card in every language after the room or its members changed."""
        keys: list[str] = [
            cls.make_key(room_id, language) for language, _ in settings.LANGUAGES
        ]
        cache.delete_many(keys)


class JoinAttemptsCacheAccessor:
    """Counts wrong room codes, so nobody can guess a code."""

    KEY_PREFIX = "room_join_fails"
    TIMEOUT = 60 * 10  # 10 minutes
    MAX_FAILS = 10

    @classmethod
    def make_key(cls, user_id: int) -> str:
        """room_join_fails:<user_id>"""
        return f"{cls.KEY_PREFIX}:{user_id}"

    @classmethod
    def is_blocked(cls, user_id: int) -> bool:
        """True if the user made too many mistakes."""
        return cache.get(cls.make_key(user_id), 0) >= cls.MAX_FAILS

    @classmethod
    def add_fail(cls, user_id: int) -> None:
        """Count one more wrong code."""
        cache.add(cls.make_key(user_id), 0, timeout=cls.TIMEOUT)
        cache.incr(cls.make_key(user_id))

    @classmethod
    def reset(cls, user_id: int) -> None:
        """Forget the mistakes after a correct code."""
        cache.delete(cls.make_key(user_id))
