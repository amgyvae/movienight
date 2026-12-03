from typing import Any, Optional

from django.conf import settings
from django.core.cache import cache
from django.utils import translation


class RoomCardCacheAccessor:
    KEY_PREFIX = "room_card"
    TIMEOUT = 60 * 5

    @classmethod
    def make_key(cls, room_id: int, language: str) -> str:
        return f"{cls.KEY_PREFIX}:{room_id}:{language}"

    @classmethod
    def get(cls, room_id: int) -> Optional[dict[str, Any]]:
        return cache.get(cls.make_key(room_id, translation.get_language()))

    @classmethod
    def set(cls, room_id: int, data: dict[str, Any]) -> None:
        cache.set(
            cls.make_key(room_id, translation.get_language()),
            data,
            timeout=cls.TIMEOUT,
        )

    @classmethod
    def delete(cls, room_id: int) -> None:
        keys: list[str] = [
            cls.make_key(room_id, language) for language, _ in settings.LANGUAGES
        ]
        cache.delete_many(keys)


class JoinAttemptsCacheAccessor:
    KEY_PREFIX = "room_join_fails"
    TIMEOUT = 60 * 10
    MAX_FAILS = 10

    @classmethod
    def make_key(cls, user_id: int) -> str:
        return f"{cls.KEY_PREFIX}:{user_id}"

    @classmethod
    def is_blocked(cls, user_id: int) -> bool:
        return cache.get(cls.make_key(user_id), 0) >= cls.MAX_FAILS

    @classmethod
    def add_fail(cls, user_id: int) -> None:
        cache.add(cls.make_key(user_id), 0, timeout=cls.TIMEOUT)
        cache.incr(cls.make_key(user_id))

    @classmethod
    def reset(cls, user_id: int) -> None:
        cache.delete(cls.make_key(user_id))
