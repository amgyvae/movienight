from django.db.models import Q

from apps.core.cache import get_or_set, invalidate
from apps.core.constants import TTL_FRIENDS_LIST
from apps.core.redis import make_key
from apps.users.models import Friendship


def friends_key(user_id: int) -> str:
    """Cache key of the friend id list of a user."""
    return make_key('users', 'friends', user_id)


def get_friend_ids(user_id: int) -> list[int]:
    """Return ids of the user's accepted friends (cached for TTL_FRIENDS_LIST seconds)."""

    def load() -> list[int]:
        rows = Friendship.objects.filter(
            Q(from_user_id=user_id) | Q(to_user_id=user_id),
            status=Friendship.STATUS_ACCEPTED,
        ).values_list('from_user_id', 'to_user_id')
        return [b if a == user_id else a for a, b in rows]

    return get_or_set(friends_key(user_id), TTL_FRIENDS_LIST, load)


def invalidate_friends(*user_ids: int) -> None:
    """Remove the cached friend lists of the given users."""
    invalidate(*(friends_key(user_id) for user_id in user_ids))
