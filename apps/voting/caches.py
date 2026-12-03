from collections.abc import Iterable

from django.core.cache import cache
from django.db import transaction
from django.db.models import Count, Q

from apps.voting.models import Candidate, Vote, VotingSession


def invalidate_room_card(room_id: int) -> None:
    """Use the rooms accessor when the rooms API is installed."""
    try:
        from apps.rooms.caches import RoomCardCacheAccessor
    except ModuleNotFoundError as error:
        if error.name != "apps.rooms.caches":
            raise
        return

    RoomCardCacheAccessor.delete(room_id)


class VoteTallyCacheAccessor:
    """Cache the net score of each candidate, rebuilding missing scores from votes."""

    TIMEOUT = 60 * 60

    @staticmethod
    def make_key(candidate_id: int) -> str:
        return f"voting:tally:{candidate_id}"

    @classmethod
    def get_many(cls, session_id: int, candidate_ids: Iterable[int]) -> dict[int, int]:
        keys = {
            candidate_id: cls.make_key(candidate_id) for candidate_id in candidate_ids
        }
        cached = cache.get_many(keys.values())
        missing = [
            candidate_id for candidate_id, key in keys.items() if key not in cached
        ]
        if missing:
            with transaction.atomic():
                session = (
                    VotingSession.objects.select_for_update()
                    .filter(pk=session_id)
                    .first()
                )
                if session is not None:
                    candidates = Candidate.objects.filter(
                        session=session, pk__in=missing
                    )
                    candidates = candidates.annotate(
                        likes=Count("votes", filter=Q(votes__value=Vote.VALUE_LIKE)),
                        dislikes=Count(
                            "votes", filter=Q(votes__value=Vote.VALUE_DISLIKE)
                        ),
                    )
                    rebuilt = {
                        keys[row.pk]: row.likes - row.dislikes for row in candidates
                    }
                    cache.set_many(rebuilt, timeout=cls.TIMEOUT)
                    cached.update(rebuilt)
        return {candidate_id: cached.get(key, 0) for candidate_id, key in keys.items()}

    @classmethod
    def delete_many(cls, candidate_ids: Iterable[int]) -> None:
        cache.delete_many(
            [cls.make_key(candidate_id) for candidate_id in candidate_ids]
        )


class FinalizeLockCacheAccessor:
    """Gate duplicate tasks while the database lock guards completion."""

    TIMEOUT = 60

    @classmethod
    def acquire(cls, session_id: int) -> bool:
        # Let the lease expire so a slow worker cannot delete a newer worker's key.
        return cache.add(f"voting:finalize:{session_id}", True, timeout=cls.TIMEOUT)
