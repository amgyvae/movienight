from collections import defaultdict

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone, translation
from django.utils.module_loading import module_has_submodule
from django.utils.translation import gettext

from apps import preferences
from apps.movies.models import Movie
from apps.preferences.models import TasteProfile, UserRating, WatchlistItem
from apps.rooms.models import Room, RoomMember
from apps.voting.caches import FinalizeLockCacheAccessor, invalidate_room_card
from apps.voting.models import (
    Candidate,
    Result,
    Vote,
    VotingSession,
    localized_movie_title,
)

CANDIDATES_PER_ROUND = 10
MOVIE_POOL_SIZE = 300


def _group_genre_weights(user_ids: list[int]) -> dict[int, float]:
    totals = defaultdict(float)
    uncached = []
    accessor = None
    if module_has_submodule(preferences, "caches"):
        from apps.preferences import caches

        accessor = getattr(caches, "TasteProfileCacheAccessor", None)

    for user_id in user_ids:
        profile = accessor.get(user_id) if accessor else None
        if not profile:
            uncached.append(user_id)
            continue
        for genre_id, weight in profile.items():
            totals[int(genre_id)] += weight

    rows = TasteProfile.objects.filter(
        user_id__in=uncached, genre_id__isnull=False
    ).values_list("genre_id", "weight")
    for genre_id, weight in rows:
        totals[genre_id] += weight
    return {genre_id: weight / len(user_ids) for genre_id, weight in totals.items()}


@shared_task
def generate_candidates(session_id: int) -> int:
    """Choose new, unseen movies and activate the round."""
    session = VotingSession.objects.filter(
        pk=session_id, status=VotingSession.STATUS_PREPARING
    ).first()
    if session is None:
        return 0

    user_ids = list(
        RoomMember.objects.filter(room_id=session.room_id).values_list(
            "user_id", flat=True
        )
    )
    ratings = UserRating.objects.filter(user_id__in=user_ids).values("movie_id")
    watched = WatchlistItem.objects.filter(
        user_id__in=user_ids, is_watched=True
    ).values("movie_id")
    earlier_candidates = Candidate.objects.filter(
        session__room_id=session.room_id, session__round_number__lt=session.round_number
    ).values("movie_id")
    weights = _group_genre_weights(user_ids)
    movie_pool = (
        Movie.objects.exclude(pk__in=ratings)
        .exclude(pk__in=watched)
        .exclude(pk__in=earlier_candidates)
        .prefetch_related("genres")
        .order_by("-popularity", "-tmdb_rating", "pk")[:MOVIE_POOL_SIZE]
    )
    ranked = []
    for movie in movie_pool if user_ids else ():
        genres = list(movie.genres.all())
        if genres:
            score = sum(weights.get(genre.pk, 0.0) for genre in genres) / len(genres)
            ranked.append((score, movie))
    ranked.sort(
        key=lambda item: (
            -item[0],
            -item[1].popularity,
            -item[1].tmdb_rating,
            item[1].pk,
        )
    )
    candidates = [
        Candidate(session=session, movie=movie, group_score=round(score, 3), position=i)
        for i, (score, movie) in enumerate(ranked[:CANDIDATES_PER_ROUND], start=1)
    ]

    with transaction.atomic():
        room = Room.objects.select_for_update().filter(pk=session.room_id).first()
        locked = (
            VotingSession.objects.select_for_update()
            .filter(pk=session_id, status=VotingSession.STATUS_PREPARING)
            .first()
        )
        if room is None or locked is None:
            return 0
        if candidates:
            Candidate.objects.bulk_create(candidates)
            locked.status = VotingSession.STATUS_ACTIVE
            locked.save(update_fields=("status", "updated_at"))
        else:
            _complete_session(locked)
            room.status = (
                Room.STATUS_FINISHED
                if locked.round_number >= VotingSession.MAX_ROUNDS
                else Room.STATUS_OPEN
            )
            room.save(update_fields=("status", "updated_at"))
            transaction.on_commit(
                lambda: notify_voting_result.delay(session_id, no_candidates=True)
            )
        transaction.on_commit(lambda: invalidate_room_card(room.pk), robust=True)
    return len(candidates)


def _complete_session(session: VotingSession) -> None:
    session.status = VotingSession.STATUS_FINISHED
    session.finished_at = timezone.now()
    session.save(update_fields=("status", "finished_at", "updated_at"))


@shared_task
def finalize_session(session_id: int, *, expired_only: bool = False) -> int | None:
    """Finish once and start the next round if no movie received a like."""
    room_id = (
        VotingSession.objects.filter(pk=session_id)
        .values_list("room_id", flat=True)
        .first()
    )
    if room_id is None:
        return None

    with transaction.atomic():
        room = Room.objects.select_for_update().filter(pk=room_id).first()
        session = (
            VotingSession.objects.select_for_update()
            .filter(pk=session_id, status=VotingSession.STATUS_ACTIVE)
            .first()
        )
        if room is None or session is None:
            return None
        if expired_only and session.expires_at > timezone.now():
            return None
        if not FinalizeLockCacheAccessor.acquire(session_id):
            return None

        candidates = session.candidates.annotate(
            likes=Count("votes", filter=Q(votes__value=Vote.VALUE_LIKE)),
            dislikes=Count("votes", filter=Q(votes__value=Vote.VALUE_DISLIKE)),
        )
        winner = (
            candidates.filter(likes__gt=0)
            .alias(score=F("likes") - F("dislikes"))
            .order_by("-score", "-likes", "-group_score", "position", "pk")
            .first()
        )
        _complete_session(session)
        if winner is None and session.round_number < VotingSession.MAX_ROUNDS:
            VotingSession.start(room)
            return None
        if winner is not None:
            Result.objects.create(
                session=session, movie_id=winner.movie_id, likes_count=winner.likes
            )
        room.status = Room.STATUS_FINISHED
        room.save(update_fields=("status", "updated_at"))
        transaction.on_commit(lambda: invalidate_room_card(room_id), robust=True)
        transaction.on_commit(lambda: notify_voting_result.delay(session_id))
    return winner.movie_id if winner is not None else None


@shared_task
def notify_voting_result(session_id: int, *, no_candidates: bool = False) -> int:
    """Email each member in their preferred language."""
    session = VotingSession.objects.select_related("room").filter(pk=session_id).first()
    if session is None:
        return 0
    result = Result.objects.select_related("movie").filter(session=session).first()
    members = RoomMember.objects.filter(room_id=session.room_id).select_related("user")
    sent = 0
    for member in members:
        language = member.user.preferred_language
        with translation.override(language):
            if result is None:
                subject = gettext("No movie was chosen")
                if no_candidates:
                    message = gettext("No movies were available for voting.")
                else:
                    message = gettext(
                        "No winner was found after %(rounds)s voting rounds."
                    ) % {"rounds": VotingSession.MAX_ROUNDS}
            else:
                subject = gettext("Tonight we watch")
                message = gettext(
                    'The room "%(room)s" has chosen: %(title)s (%(year)s).'
                ) % {
                    "room": session.room.name,
                    "title": localized_movie_title(result.movie, language),
                    "year": result.movie.year,
                }
        sent += send_mail(
            subject, message, settings.DEFAULT_FROM_EMAIL, [member.user.email]
        )
    return sent


@shared_task
def finalize_expired_sessions() -> int:
    """Schedule completion for active rounds whose deadline has passed."""
    session_ids = list(
        VotingSession.objects.filter(
            status=VotingSession.STATUS_ACTIVE, expires_at__lte=timezone.now()
        ).values_list("pk", flat=True)
    )
    for session_id in session_ids:
        finalize_session.delay(session_id, expired_only=True)
    return len(session_ids)
